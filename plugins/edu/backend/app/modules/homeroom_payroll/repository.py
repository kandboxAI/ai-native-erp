from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import func, or_, text
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope, register_related_scope
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.datetime_local import local_now, format_display_datetime
from app.modules.education.models import EduClass
from app.modules.education.scope import head_teacher_class_ids
from app.modules.organization.models import SysOrg
from app.modules.user_profile.models import SysUser
from app.modules.homeroom_salary.models import EduHomeroomSalary as Salary
from app.modules.homeroom_performance import repository as performance_repo
from app.modules.homeroom_performance.calculation import calculate
from app.modules.homeroom_performance.schemas import CATEGORY_LABELS, CATEGORY_OPTIONS, month_start
from .models import EduHomeroomPayroll as Payroll, EduHomeroomPayrollRule as Rule

register_related_scope("edu_homeroom_allowance", lambda t,u: t.class_id.in_(head_teacher_class_ids(u)))

def class_query(user, action):
    key = "homeroom_payroll:" + action
    scope = resolve_effective_data_scope(user, key)
    stmt = select(EduClass).where(*scoped_conditions(EduClass, user, key, data_scope="organization" if scope == "self" else scope))
    if scope == "related": stmt = stmt.where(EduClass.id.in_(head_teacher_class_ids(user)))
    return stmt

def query(user, action):
    return select(Payroll).where(Payroll.deleted_at.is_(None),*scoped_conditions(Payroll, user, "homeroom_payroll:" + action),
        Payroll.class_id.in_(class_query(user, action).with_only_columns(EduClass.id)))

async def actor(session, user):
    row = await session.get(SysUser, user.user_id)
    if not row or row.deleted_at or not row.is_active: raise AppException("当前账号不可用", 403)

async def options(session, user, action):
    classes = (await session.exec(class_query(user, action).order_by(EduClass.class_name, EduClass.id))).all()
    orgs = (await session.exec(select(SysOrg).where(SysOrg.id.in_({c.org_id for c in classes}), SysOrg.deleted_at.is_(None), SysOrg.is_active).order_by(SysOrg.org_name))).all()
    months = (await session.exec(query(user, action).with_only_columns(Payroll.month).distinct())).all() if action == "list" else []
    current = local_now().strftime("%Y-%m")
    return {"organizations": [{"value":str(o.id),"label":o.org_name} for o in orgs],
        "classes": [{"value":str(c.id),"label":c.class_name,"org_id":str(c.org_id)} for c in classes],
        "categories": CATEGORY_OPTIONS, "current_month":current, "months":sorted({str(m)[:7] for m in months}|{current}, reverse=True)}

async def org_access(session, user, org_id, action):
    scope = resolve_effective_data_scope(user, "homeroom_payroll:" + action)
    if scope in ("self", "related"): raise AppException("此操作需要本组织或全部数据范围", 403)
    org = (await session.exec(select(SysOrg).where(SysOrg.id==org_id, SysOrg.deleted_at.is_(None), SysOrg.is_active))).first()
    allowed = (await session.exec(class_query(user, action).where(EduClass.org_id==org_id))).first()
    if not org or not allowed: raise AppException("学校不存在或无权操作", 403)

async def lock_key(session, key):
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key":key})

def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)

def rule_item(row=None):
    return {"a_amount":str(row.a_amount) if row else "1300.00", "b_amount":str(row.b_amount) if row else "1000.00",
        "c_amount":str(row.c_amount) if row else "700.00","version":row.version if row else 0}

async def rule(session, org_id, category_code="unassigned"):
    rows = (await session.exec(select(Rule).where(Rule.org_id == org_id,
        Rule.category_code.in_({category_code, "unassigned"}), Rule.deleted_at.is_(None)))).all()
    stored = {row.category_code: row for row in rows}
    exact = stored.get(category_code)
    result = rule_item(exact or stored.get("unassigned"))
    result.update(category_code=category_code, version=exact.version if exact else 0)
    return result

async def read_rule(session,user,org_id,action,category_code="full_time_first"):
    cls=(await session.exec(class_query(user,action).where(EduClass.org_id==org_id))).first()
    if not cls:raise AppException("无权查看该学校津贴设置",403)
    return {"org_id":str(org_id),**await rule(session,org_id,category_code)}

async def save_rule(session,user,body):
    await org_access(session,user,body.org_id,"rules")
    await lock_key(session,f"homeroom_payroll_rule:{body.org_id}:{body.category_code}")
    row=(await session.exec(select(Rule).where(Rule.org_id==body.org_id,Rule.category_code==body.category_code,Rule.deleted_at.is_(None)).with_for_update())).first()
    if (row.version if row else 0)!=body.expected_version:raise AppException("津贴设置已更新，请刷新后重试",409)
    if row is None:row=Rule(org_id=body.org_id,category_code=body.category_code,created_by=user.user_id)
    else:row.version+=1
    for key in ("a_amount","b_amount","c_amount"):setattr(row,key,getattr(body,key))
    row.updated_at=utc_now();row.updated_by=user.user_id;session.add(row);await session.flush()
    return {"org_id":str(row.org_id),"category_code":row.category_code,**rule_item(row)}

async def source_data(session,start,org_ids):
    # 排名必须沿用同组织同月份完整绩效名单，不能只计算工资表中的班级。
    performances,parts=await performance_repo.cohort(session,start,org_ids)
    scores=calculate(performances,parts,await performance_repo.grade_quotas(session,{p.org_id for p in performances}))
    perf={(p.org_id,p.class_id):(p,scores[p.id]) for p in performances}
    salaries={(s.org_id,s.class_id):s for s in (await session.exec(select(Salary).where(Salary.month==start,Salary.org_id.in_(org_ids),Salary.deleted_at.is_(None)))).all()}
    rules={(oid,category):await rule(session,oid,category) for oid,category in {(p.org_id,p.category) for p in performances}}
    return perf,salaries,rules

def set_sum(row):
    row.should_pay=money(row.base_salary+row.allowance+row.other_fee+row.bonus)

def capture(row,perf,salary,snapshot):
    performance,score=perf
    row.performance_id=performance.id;row.performance_version=performance.version
    row.salary_id=salary.id;row.salary_version=salary.version
    row.category=performance.category;row.teacher_id=performance.teacher_id;row.teacher=performance.teacher
    row.class_name=performance.class_name;row.class_no=performance.class_no
    row.base_salary=salary.base_salary
    row.total=money(score["total"]);row.rank=score["rank"];row.cohort_count=score["cohort_count"];row.grade=score["grade"]
    row.rule_snapshot=dict(snapshot);row.allowance=money(snapshot[row.grade.lower()+"_amount"])
    row.calculated_at=utc_now();set_sum(row)

async def generate(session,user,body):
    start=month_start(body.month);org=body.org_id
    await org_access(session,user,org,"generate")
    await lock_key(session,f"homeroom_payroll:{org}:{start}")
    allowed={c.id for c in (await session.exec(class_query(user,"generate").where(EduClass.org_id==org))).all()}
    perf,salaries,rules=await source_data(session,start,{org})
    keys={k for k in set(perf)|set(salaries) if k[1] in allowed}
    if not keys:raise AppException("当月尚无绩效考核和基本工资核算，请先生成两个来源页面的数据",422)
    missing=[]
    for key in sorted(keys,key=lambda k:str(k[1])):
        if key not in perf:missing.append(f"{salaries[key].class_name}：缺少绩效考核")
        if key not in salaries:missing.append(f"{perf[key][0].class_name}：缺少基本工资核算")
    if missing:raise AppException("来源未齐全，请先补齐："+"；".join(missing),422)
    existing=set((await session.exec(select(Payroll.class_id).where(Payroll.org_id==org,Payroll.month==start,Payroll.deleted_at.is_(None)))).all())
    created=0
    for key in keys:
        if key[1] in existing:continue
        row=Payroll(org_id=org,month=start,class_id=key[1],other_fee=Decimal(0),bonus=Decimal(0),created_by=user.user_id,updated_by=user.user_id)
        capture(row,perf[key],salaries[key],rules[(org,perf[key][0].category)]);session.add(row);created+=1
    await session.flush()
    total=(await session.exec(select(func.count()).select_from(Payroll).where(Payroll.org_id==org,Payroll.month==start))).one()
    return {"created":created,"total":total,"month":body.month}

async def require_record(session,user,rid,action,lock=False):
    stmt=query(user,action).where(Payroll.id==rid)
    row=(await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if not row:raise AppException("班主任工资核算不存在或无权访问",404)
    return row

def source_state(row,data):
    perf,salaries,rules=data;key=(row.org_id,row.class_id)
    if key not in perf or key not in salaries:return "来源缺失"
    p,score=perf[key];salary=salaries[key]
    changed=(row.salary_id!=salary.id or row.salary_version!=salary.version or row.performance_id!=p.id or row.performance_version!=p.version
        or row.grade!=score["grade"] or row.rank!=score["rank"] or row.cohort_count!=score["cohort_count"] or row.total!=money(score["total"])
        or row.category!=p.category or row.rule_snapshot!=rules[(row.org_id,p.category)])
    return "待同步" if changed else "已同步"

def item(row,data=None):
    result={k:str(getattr(row,k)) for k in ("id","org_id","class_id","salary_id","performance_id")}
    result.update({k:getattr(row,k) for k in ("class_name","class_no","teacher","category","grade","rank","cohort_count","remark","version","salary_version","performance_version")})
    result["category_label"] = CATEGORY_LABELS.get(row.category, row.category)
    result.update({k:float(getattr(row,k)) for k in ("base_salary","total","allowance","other_fee","bonus","should_pay")})
    result.update(actual_pay=float(row.should_pay),month=str(row.month)[:7],rule_snapshot=row.rule_snapshot,
        calculated_at=format_display_datetime(row.calculated_at),updated_at=format_display_datetime(row.updated_at),source_status=source_state(row,data) if data is not None else "未检查")
    return result

async def listing(session,user,params):
    start=month_start(params.month)
    stmt=query(user,"list").where(Payroll.month==start)
    for key in ("org_id","class_id","category","grade"):
        value=getattr(params,key)
        if value is not None:stmt=stmt.where(getattr(Payroll,key)==value)
    if params.keyword.strip():
        value="%"+params.keyword.strip().replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"
        stmt=stmt.where(or_(Payroll.class_name.ilike(value,escape="\\"),Payroll.teacher.ilike(value,escape="\\")))
    total=(await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows=(await session.exec(stmt.order_by(Payroll.class_no,Payroll.id).offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    data=await source_data(session,start,{r.org_id for r in rows}) if rows else None
    return {"items":[item(r,data) for r in rows],"total":total}

async def detail(session,row):
    data=await source_data(session,row.month,{row.org_id})
    return item(row,data)

def check_version(row,version):
    if row.version!=version:raise AppException("班主任工资核算已更新，请刷新后重试",409)

def audit(session,row,user):
    row.version+=1;row.updated_by=user.user_id;row.updated_at=utc_now();session.add(row)

async def update(session,row,user,body):
    check_version(row,body.expected_version)
    row.other_fee=body.other_fee;row.bonus=body.bonus;row.remark=body.remark
    set_sum(row);audit(session,row,user);await session.flush()
    return item(row)

async def recalculate(session,row,user,body):
    check_version(row,body.expected_version)
    perf,salaries,rules=await source_data(session,row.month,{row.org_id});key=(row.org_id,row.class_id)
    if key not in perf or key not in salaries:raise AppException("缺少同月绩效考核或基本工资核算，不能重新核算",422)
    # 只同步系统来源，人工费用、奖扣款和备注始终保留。
    capture(row,perf[key],salaries[key],rules[(row.org_id,perf[key][0].category)]);audit(session,row,user);await session.flush()
    return item(row)

async def snapshot(session):
    await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
