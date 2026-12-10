from datetime import timedelta
from sqlalchemy import func, or_, text
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope, register_related_scope
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.datetime_local import local_now, format_display_datetime
from app.modules.education.models import EduClass, EduTeacher, EduClassHeadTeacher, EduClassMember, EduStudent, EduRegistration
from app.modules.education.scope import head_teacher_class_ids
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg
from app.modules.user_profile.models import SysUser
from app.modules.homeroom_performance.schemas import CATEGORY_LABELS, CATEGORY_OPTIONS, month_start, month_end_exclusive
from .models import EduHomeroomSalary as Salary, EduHomeroomSalaryRule as Rule
from .calculation import fees, population_counts

register_related_scope("edu_homeroom_base_allowance", lambda t,u: t.class_id.in_(head_teacher_class_ids(u)))

def class_query(user, action):
    key = "homeroom_salary:" + action
    scope = resolve_effective_data_scope(user, key)
    stmt = select(EduClass).where(*scoped_conditions(EduClass, user, key, data_scope="organization" if scope == "self" else scope))
    if scope == "related": stmt = stmt.where(EduClass.id.in_(head_teacher_class_ids(user)))
    return stmt

def query(user, action):
    return select(Salary).where(Salary.deleted_at.is_(None),*scoped_conditions(Salary, user, "homeroom_salary:" + action),
        Salary.class_id.in_(class_query(user, action).with_only_columns(EduClass.id)))

async def actor(session, user):
    row = await session.get(SysUser, user.user_id)
    if not row or row.deleted_at or not row.is_active: raise AppException("当前账号不可用", 403)

async def options(session, user, action):
    classes = (await session.exec(class_query(user, action).order_by(EduClass.class_name, EduClass.id))).all()
    orgs = (await session.exec(select(SysOrg).where(SysOrg.id.in_({c.org_id for c in classes}), SysOrg.deleted_at.is_(None), SysOrg.is_active).order_by(SysOrg.org_name))).all()
    months = (await session.exec(query(user, action).with_only_columns(Salary.month).distinct())).all() if action == "list" else []
    current = local_now().strftime("%Y-%m")
    return {"organizations": [{"value":str(o.id),"label":o.org_name} for o in orgs],
        "classes": [{"value":str(c.id),"label":c.class_name,"org_id":str(c.org_id)} for c in classes],
        "categories": CATEGORY_OPTIONS, "current_month":current, "months":sorted({str(m)[:7] for m in months}|{current}, reverse=True)}

async def org_access(session, user, org_id, action):
    scope = resolve_effective_data_scope(user, "homeroom_salary:" + action)
    if scope in ("self", "related"): raise AppException("此操作需要本组织或全部数据范围", 403)
    org = (await session.exec(select(SysOrg).where(SysOrg.id==org_id, SysOrg.deleted_at.is_(None), SysOrg.is_active))).first()
    allowed = (await session.exec(class_query(user, action).where(EduClass.org_id==org_id))).first()
    if not org or not allowed: raise AppException("学校不存在或无权操作", 403)

async def lock_key(session, key):
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key":key})

def rule_item(row=None):
    return {"threshold":row.threshold if row else 40,"minimum_fee":str(row.minimum_fee) if row else "3600.00",
        "extra_rate":str(row.extra_rate) if row else "60.00","student_rate":str(row.student_rate) if row else "20.00",
        "version":row.version if row else 0}

async def rule(session, org_id, category_code="unassigned"):
    rows = (await session.exec(select(Rule).where(Rule.org_id == org_id,
        Rule.category_code.in_({category_code, "unassigned"}), Rule.deleted_at.is_(None)))).all()
    stored = {row.category_code: row for row in rows}
    exact = stored.get(category_code)
    result = rule_item(exact or stored.get("unassigned"))
    result.update(category_code=category_code, version=exact.version if exact else 0)
    return result

async def read_rule(session, user, org_id, action, category_code="full_time_first"):
    # 读取只验证有该组织可见班级；修改规则另要求完整组织范围。
    cls = (await session.exec(class_query(user, action).where(EduClass.org_id==org_id))).first()
    if not cls: raise AppException("无权查看该学校计算准则",403)
    return {"org_id":str(org_id), **await rule(session,org_id,category_code)}

async def save_rule(session, user, body):
    await org_access(session,user,body.org_id,"rules")
    await lock_key(session,f"homeroom_salary_rule:{body.org_id}:{body.category_code}")
    row = (await session.exec(select(Rule).where(Rule.org_id==body.org_id,Rule.category_code==body.category_code,Rule.deleted_at.is_(None)).with_for_update())).first()
    if (row.version if row else 0) != body.expected_version: raise AppException("计算准则已更新，请刷新后重试",409)
    if row is None: row = Rule(org_id=body.org_id,category_code=body.category_code,created_by=user.user_id)
    else: row.version += 1
    for key in ("threshold","minimum_fee","extra_rate","student_rate"):setattr(row,key,getattr(body,key))
    row.updated_by=user.user_id;row.updated_at=utc_now();session.add(row);await session.flush()
    return {"org_id":str(row.org_id),"category_code":row.category_code,**rule_item(row)}

def count_day(start):
    return min(local_now().date(), month_end_exclusive(start)-timedelta(days=1))

async def population(session, org_id, class_id, day):
    # EXISTS/去重防止重叠任职、重复学籍或班级成员行扩大人数。
    eligible = select(EduRegistration.id).where(EduRegistration.student_id==EduStudent.id,
        EduRegistration.org_id==org_id,EduRegistration.deleted_at.is_(None),EduRegistration.status_code=="enrolled",
        EduRegistration.valid_from<=day,or_(EduRegistration.valid_to.is_(None),EduRegistration.valid_to>day)).exists()
    rows = (await session.exec(select(EduStudent.id,EduStudent.student_no,MdPerson.full_name,eligible.label("eligible"),EduStudent.is_work_study)
        .join(EduClassMember,EduClassMember.student_id==EduStudent.id).join(MdPerson,MdPerson.party_id==EduStudent.party_id)
        .where(EduClassMember.org_id==org_id,EduClassMember.class_id==class_id,EduStudent.org_id==org_id,
            EduStudent.deleted_at.is_(None),MdPerson.deleted_at.is_(None),EduClassMember.valid_from<=day,
            or_(EduClassMember.valid_to.is_(None),EduClassMember.valid_to>day)).distinct().order_by(EduStudent.student_no,EduStudent.id))).all()
    return population_counts((is_eligible, flagged) for _, _, _, is_eligible, flagged in rows)

def set_fees(row, snapshot):
    row.rule_snapshot=dict(snapshot)
    row.class_manage_fee,row.student_manage_fee,row.base_salary=fees(row.enrolled,row.work_study,snapshot)

async def generate(session,user,body):
    start=month_start(body.month);end=month_end_exclusive(start);org_id=body.org_id
    await org_access(session,user,org_id,"generate")
    await lock_key(session,f"homeroom_salary:{org_id}:{start}")
    classes=(await session.exec(class_query(user,"generate").where(EduClass.org_id==org_id))).all()
    day=count_day(start)
    heads=(await session.exec(select(EduClassHeadTeacher.class_id,EduTeacher.id,MdPerson.full_name,EduClassHeadTeacher.category_code)
        .join(EduTeacher,EduTeacher.id==EduClassHeadTeacher.teacher_id).join(MdPerson,MdPerson.party_id==EduTeacher.party_id)
        .where(EduClassHeadTeacher.class_id.in_([c.id for c in classes]),EduClassHeadTeacher.org_id==org_id,EduTeacher.org_id==org_id,
            EduTeacher.deleted_at.is_(None),MdPerson.deleted_at.is_(None),EduClassHeadTeacher.valid_from<=day,
            or_(EduClassHeadTeacher.valid_to.is_(None),EduClassHeadTeacher.valid_to>start))
        .order_by(EduClassHeadTeacher.valid_from.desc(),EduClassHeadTeacher.id.desc()))).all()
    teachers={};categories={}
    for cid,tid,name,category in heads:
        teachers.setdefault(cid,{})[str(tid)]=name
        categories.setdefault(cid,category)
    if not teachers:raise AppException("该学校当月没有有效班主任任职",422)
    existing=set((await session.exec(select(Salary.class_id).where(Salary.org_id==org_id,Salary.month==start,Salary.deleted_at.is_(None)))).all())
    snapshots={category: await rule(session,org_id,category) for category in set(categories.values())};created=0;day=count_day(start)
    for cls in classes:
        if cls.id not in teachers or cls.id in existing:continue
        total,enrolled,work_study=await population(session,org_id,cls.id,day)
        row=Salary(org_id=org_id,month=start,count_date=day,class_id=cls.id,class_no=cls.class_no,class_name=cls.class_name,
            teacher_id=next(iter(teachers[cls.id])),teacher="、".join(teachers[cls.id].values()),category=categories.get(cls.id,"unassigned"),
            class_size=total,enrolled=enrolled,work_study=work_study,created_by=user.user_id,updated_by=user.user_id)
        set_fees(row,snapshots[row.category]);session.add(row);created+=1
    await session.flush()
    total=(await session.exec(select(func.count()).select_from(Salary).where(Salary.org_id==org_id,Salary.month==start))).one()
    return {"created":created,"total":total,"month":body.month}

async def require_record(session,user,rid,action,lock=False):
    stmt=query(user,action).where(Salary.id==rid)
    row=(await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if not row:raise AppException("基本工资核算不存在或无权访问",404)
    return row

def item(row,detail=False):
    result={k:str(getattr(row,k)) for k in ("id","org_id","class_id")}
    result.update({k:getattr(row,k) for k in ("class_name","class_no","teacher","category","class_size","enrolled","work_study","remark","version")})
    result["category_label"] = CATEGORY_LABELS.get(row.category, row.category)
    result.update({k:float(getattr(row,k)) for k in ("class_manage_fee","student_manage_fee","base_salary")})
    result.update(month=str(row.month)[:7],count_date=str(row.count_date),updated_at=format_display_datetime(row.updated_at),rule_snapshot=row.rule_snapshot)
    return result

async def listing(session,user,params):
    stmt=query(user,"list").where(Salary.month==month_start(params.month))
    if params.org_id:stmt=stmt.where(Salary.org_id==params.org_id)
    if params.class_id:stmt=stmt.where(Salary.class_id==params.class_id)
    if params.category:stmt=stmt.where(Salary.category==params.category)
    if params.keyword.strip():
        value="%"+params.keyword.strip().replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"
        stmt=stmt.where(or_(Salary.class_name.ilike(value,escape="\\"),Salary.teacher.ilike(value,escape="\\")))
    total=(await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows=(await session.exec(stmt.order_by(Salary.class_no,Salary.id).offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    return {"items":[item(r) for r in rows],"total":total}

def check_version(row,version):
    if row.version!=version:raise AppException("核算记录已更新，请刷新后重试",409)

def audit(session,row,user):
    row.version+=1;row.updated_by=user.user_id;row.updated_at=utc_now();session.add(row)

async def update(session,row,user,body):
    check_version(row,body.expected_version)
    row.class_size=body.class_size;row.enrolled=body.enrolled;row.work_study=body.work_study;row.remark=body.remark
    set_fees(row,row.rule_snapshot);audit(session,row,user);await session.flush()
    return item(row,True)

async def recalculate(session,row,user,body):
    check_version(row,body.expected_version)
    # 明确保留人工核实人数，只套用最新计算准则。
    set_fees(row,await rule(session,row.org_id,row.category));audit(session,row,user);await session.flush()
    return item(row,True)

async def snapshot(session):
    await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
