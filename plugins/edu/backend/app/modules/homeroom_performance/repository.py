from datetime import timedelta
from sqlalchemy import func, or_, text
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope, register_related_scope
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.datetime_local import local_now, format_display_datetime
from app.modules.education.models import EduClass, EduTeacher, EduClassHeadTeacher
from app.modules.education.organization_rules import ORG_TYPE_CAMPUS, SCHOOL_LEVEL_TYPES, organization_tree, school_choices, school_family_ids
from app.modules.education.scope import head_teacher_class_ids
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg
from app.modules.user_profile.models import SysUser
from app.modules.homeroom_ledger.models import EduHomeroomLedger as Ledger
from .models import EduHomeroomPerformance as Performance, EduHomeroomPerformanceGradeRule as GradeRule
from .schemas import CATEGORY_LABELS, CATEGORY_OPTIONS, RULE_CATEGORIES, month_end_exclusive

register_related_scope("edu_homeroom_performance",lambda t,u:t.class_id.in_(head_teacher_class_ids(u)))

def class_query(user,action):
    key="homeroom_performance:"+action
    scope=resolve_effective_data_scope(user,key)
    stmt=select(EduClass).where(*scoped_conditions(EduClass,user,key,data_scope="organization" if scope=="self" else scope))
    if scope=="related":stmt=stmt.where(EduClass.id.in_(head_teacher_class_ids(user)))
    return stmt

def query(user,action):
    return select(Performance).where(Performance.deleted_at.is_(None),*scoped_conditions(Performance,user,"homeroom_performance:"+action),
        Performance.class_id.in_(class_query(user,action).with_only_columns(EduClass.id)))

async def actor(session,user):
    row=await session.get(SysUser,user.user_id)
    if not row or row.deleted_at or not row.is_active: raise AppException("当前账号不可用",403)

async def covered_org_ids(session, org_id):
    """学校包含其校区；直接选校区时只覆盖该校区。"""
    org=await session.get(SysOrg, org_id)
    if org is None or org.deleted_at is not None or not org.is_active:
        return None, set()
    if org.org_type_code in SCHOOL_LEVEL_TYPES:
        return org, await school_family_ids(session, org.id)
    return org, {org.id}

async def options(session,user,action):
    classes=(await session.exec(class_query(user,action).order_by(EduClass.class_name,EduClass.id))).all()
    org_ids={c.org_id for c in classes}
    orgs=list((await session.exec(select(SysOrg).where(SysOrg.id.in_(org_ids),SysOrg.deleted_at.is_(None),SysOrg.is_active).order_by(SysOrg.org_name,SysOrg.id))).all()) if org_ids else []
    organizations,school_of=school_choices(await organization_tree(session,orgs) if orgs else [])
    months=(await session.exec(query(user,action).with_only_columns(Performance.month).distinct().order_by(Performance.month.desc()))).all() if action=="list" else []
    current=local_now().date().strftime("%Y-%m")
    return {"organizations":organizations,
        "classes":[{"value":str(c.id),"label":c.class_name,"org_id":school_of.get(str(c.org_id),str(c.org_id))} for c in classes],
        "months":sorted({m.strftime("%Y-%m") for m in months}|{current},reverse=True),"current_month":current,
        "categories":CATEGORY_OPTIONS,"quant_weight":0.6,"routine_weight":0.4,"base_score":100}

async def generate(session,user,org_id,start):
    scope=resolve_effective_data_scope(user,"homeroom_performance:generate")
    if scope in ("related","self"):raise AppException("月度生成需要本组织或全部数据范围，不能只生成个人班级参与全校排名",403)
    org, family=await covered_org_ids(session, org_id)
    allowed=(await session.exec(class_query(user,"generate").where(EduClass.org_id.in_(family)))).all() if family else []
    if not org or not allowed:raise AppException("组织不存在或无权生成该组织考核",403)
    # 同组织月份串行，保证并发生成名单不会重复或覆盖已维护信息。
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":f"homeroom_performance:{org.id}:{start}"})
    end=month_end_exclusive(start)
    day=min(local_now().date(), end-timedelta(days=1))
    people=(await session.exec(select(EduClassHeadTeacher.class_id,EduTeacher.id,MdPerson.full_name,EduClassHeadTeacher.category_code)
        .join(EduTeacher,EduTeacher.id==EduClassHeadTeacher.teacher_id).join(MdPerson,MdPerson.party_id==EduTeacher.party_id)
        .where(EduClassHeadTeacher.class_id.in_([c.id for c in allowed]),EduClassHeadTeacher.org_id.in_(family),EduTeacher.org_id.in_(family),
            EduTeacher.deleted_at.is_(None),MdPerson.deleted_at.is_(None),EduClassHeadTeacher.valid_from<=day,
            or_(EduClassHeadTeacher.valid_to.is_(None),EduClassHeadTeacher.valid_to>start))
        .order_by(EduClassHeadTeacher.valid_from.desc(),EduClassHeadTeacher.id.desc()))).all()
    heads={};categories={}
    # 取统计日之前当月最新一段任职的类别；保留当月历任教师展示，不读取未来安排。
    for cid,tid,name,category in people:
        heads.setdefault(cid,{})[tid]=name
        categories.setdefault(cid,category)
    if not heads:raise AppException("该组织当月没有有效班主任任职，无法生成考核名单",422)
    created=0
    for cls in allowed:
        if cls.id not in heads:continue
        teachers=heads[cls.id]
        stmt=insert(Performance).values(org_id=cls.org_id,month=start,class_id=cls.id,class_no=cls.class_no,class_name=cls.class_name,
            teacher_id=next(iter(teachers)),teacher="、".join(teachers.values()),category=categories[cls.id],remark="",version=1,
            created_by=user.user_id,updated_by=user.user_id)
        # 唯一索引只覆盖未删除行，冲突目标必须带上同样的条件，否则 PostgreSQL 报 42P10。
        stmt=stmt.on_conflict_do_nothing(
            index_elements=[Performance.org_id,Performance.month,Performance.class_id],
            index_where=text("deleted_at is null"),
        ).returning(Performance.id)
        if (await session.execute(stmt)).scalar_one_or_none():created+=1
    total=(await session.exec(select(func.count()).select_from(Performance).where(Performance.org_id.in_(family),Performance.month==start,Performance.deleted_at.is_(None)))).one()
    return {"month":str(start)[:7],"org_id":str(org.id),"created":created,"total":total}

async def visible_rows(session,user,action,start=None,org_id=None):
    stmt=query(user,action)
    if start:stmt=stmt.where(Performance.month==start)
    if org_id:
        _org, family=await covered_org_ids(session, org_id)
        stmt=stmt.where(Performance.org_id.in_(family or {org_id}))
    return (await session.exec(stmt)).all()

async def cohort(session,start,org_ids):
    rows=(await session.exec(select(Performance).where(Performance.month==start,Performance.org_id.in_(org_ids),Performance.deleted_at.is_(None)))).all()
    summary=(await session.exec(select(Ledger.org_id,Ledger.class_id,Ledger.bucket,Ledger.item_key,func.sum(Ledger.score))
        .where(Ledger.org_id.in_(org_ids),Ledger.date>=start,Ledger.date<month_end_exclusive(start),Ledger.deleted_at.is_(None))
        .group_by(Ledger.org_id,Ledger.class_id,Ledger.bucket,Ledger.item_key))).all()
    aggregates={}
    for org,cid,bucket,key,value in summary:aggregates.setdefault((org,cid),{})[(bucket,key)]=value
    return rows,aggregates

async def require_record(session,user,rid,action,lock=False):
    stmt=query(user,action).where(Performance.id==rid)
    row=(await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if not row:raise AppException("绩效考核不存在或无权访问",404)
    return row

def item(row,scores):
    return {"id":str(row.id),"org_id":str(row.org_id),"month":str(row.month)[:7],"class_id":str(row.class_id),
        "class_name":row.class_name,"class_no":row.class_no,"teacher":row.teacher,"teacher_ids":[str(row.teacher_id)],
        "category":row.category,"category_label":CATEGORY_LABELS.get(row.category,row.category),"remark":row.remark,"version":row.version,
        "created_at":format_display_datetime(row.created_at),"updated_at":format_display_datetime(row.updated_at),**scores[row.id]}

async def sources(session,row):
    return (await session.exec(select(Ledger).where(Ledger.org_id==row.org_id,Ledger.class_id==row.class_id,
        Ledger.date>=row.month,Ledger.date<month_end_exclusive(row.month),Ledger.deleted_at.is_(None))
        .order_by(Ledger.date.desc(),Ledger.created_at.desc(),Ledger.id))).all()

async def update(session,row,user,body):
    if row.version!=body.expected_version:raise AppException("考核信息已更新，请刷新后重试",409)
    row.remark=body.remark
    row.version+=1;row.updated_by=user.user_id;row.updated_at=utc_now()
    session.add(row);await session.flush()

async def snapshot(session):
    await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))

def rule_item(row=None):
    return {"a_count": row.a_count if row else 2, "c_count": row.c_count if row else 2, "version": row.version if row else 0}

async def rule(session, org_id, category_code="unassigned"):
    org = await session.get(SysOrg, org_id)
    parent = org.parent_id if org and org.org_type_code == ORG_TYPE_CAMPUS and org.parent_id else org_id
    rows = (await session.exec(select(GradeRule).where(GradeRule.org_id.in_({org_id, parent}),
        GradeRule.deleted_at.is_(None)))).all()
    stored = {(row.org_id, row.category_code): row for row in rows}
    exact = stored.get((org_id, category_code))
    source = exact or stored.get((parent, category_code)) or stored.get((org_id, "unassigned")) or stored.get((parent, "unassigned"))
    result = rule_item(source)
    # 继承值可以作为编辑起点；本类别尚无规则时必须以版本 0 新增，不能改写来源规则。
    result.update(category_code=category_code, version=exact.version if exact else 0)
    return result

async def grade_quotas(session, org_ids):
    """按组织与类别取名额；校区可继承学校同类别规则，最后兼容旧通用值。"""
    if not org_ids:
        return {}
    orgs = (await session.exec(select(SysOrg).where(SysOrg.id.in_(org_ids)))).all()
    school_of = {
        org.id: org.parent_id if org.org_type_code == ORG_TYPE_CAMPUS and org.parent_id else org.id
        for org in orgs
    }
    keys = set(school_of.values()) | set(org_ids)
    stored = {
        (row.org_id, row.category_code): (row.a_count, row.c_count)
        for row in (await session.exec(select(GradeRule).where(GradeRule.org_id.in_(keys), GradeRule.deleted_at.is_(None)))).all()
    }
    return {(oid, category): stored.get((oid, category)) or stored.get((school_of.get(oid, oid), category))
            or stored.get((oid, "unassigned")) or stored.get((school_of.get(oid, oid), "unassigned")) or (2, 2)
            for oid in org_ids for category in (*RULE_CATEGORIES, "unassigned")}

async def org_access(session, user, org_id, action):
    scope = resolve_effective_data_scope(user, "homeroom_performance:" + action)
    if scope in ("self", "related"):
        raise AppException("此操作需要本组织或全部数据范围", 403)
    org, family = await covered_org_ids(session, org_id)
    allowed = (await session.exec(class_query(user, action).where(EduClass.org_id.in_(family or {org_id})))).first() if family or org_id else None
    if not org or not allowed:
        raise AppException("学校不存在或无权操作", 403)

async def read_rule(session, user, org_id, action, category_code="full_time_first"):
    _org, family = await covered_org_ids(session, org_id)
    allowed = (await session.exec(class_query(user, action).where(EduClass.org_id.in_(family or {org_id})))).first()
    if not allowed:
        raise AppException("无权查看该学校考核准则", 403)
    return {"org_id": str(org_id), **await rule(session, org_id, category_code)}

async def save_rule(session, user, body):
    await org_access(session, user, body.org_id, "rules")
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": f"homeroom_performance_rule:{body.org_id}:{body.category_code}"})
    row = (await session.exec(select(GradeRule).where(GradeRule.org_id == body.org_id,
        GradeRule.category_code == body.category_code, GradeRule.deleted_at.is_(None)).with_for_update())).first()
    if (row.version if row else 0) != body.expected_version:
        raise AppException("考核准则已更新，请刷新后重试", 409)
    if row is None:
        row = GradeRule(org_id=body.org_id, category_code=body.category_code, created_by=user.user_id)
    else:
        row.version += 1
    row.a_count = body.a_count
    row.c_count = body.c_count
    row.updated_by = user.user_id
    row.updated_at = utc_now()
    session.add(row)
    await session.flush()
    return {"org_id": str(row.org_id), "category_code": row.category_code, **rule_item(row)}
