from datetime import date
from sqlalchemy import func, or_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope, register_related_scope
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.datetime_local import local_now, format_display_datetime
from app.modules.education.models import EduClass, EduClassHeadTeacher, EduTeacher
from app.modules.education.scope import head_teacher_class_ids, _open
from app.modules.masterdata.models import MdPerson
from app.modules.department.models import SysDepartment
from app.modules.user_profile.models import SysUser
from .models import EduHomeroomLedger as Ledger
from .items import ITEMS, item_label

register_related_scope("edu_homeroom_ledger", lambda t,u: t.class_id.in_(head_teacher_class_ids(u)))

def class_query(user, action, active=False):
    key = "homeroom_ledger:"+action
    scope = resolve_effective_data_scope(user, key)
    stmt = select(EduClass).where(*scoped_conditions(EduClass, user, key, data_scope="organization" if scope == "self" else scope))
    if active: stmt = stmt.where(EduClass.is_active)
    if scope == "related": stmt = stmt.where(EduClass.id.in_(head_teacher_class_ids(user)))
    return stmt

async def actor(session, user, mobile=False):
    row = await session.get(SysUser, user.user_id)
    if row is None or row.deleted_at or not row.is_active: raise AppException("当前账号不可用",403)
    if mobile:
        dept = await session.get(SysDepartment, row.department_id) if row.department_id else None
        if not dept or dept.deleted_at or not dept.is_active or dept.org_id != row.org_id or dept.department_no != "students":
            raise AppException("督察记录手机端仅限当前所属学生科的账号使用",403)
    return row.display_name

async def options(session,user,action):
    classes = (await session.exec(class_query(user,action,active=action in ("create","update")).order_by(EduClass.class_name,EduClass.id))).all()
    return {"classes":[{"value":str(c.id),"label":c.class_name} for c in classes],
        "buckets":[{"value":"quant","label":"班级量化"},{"value":"routine","label":"常规工作"}],
        "items":{k:[{"key":key,"label":label} for key,label in fields] for k,fields in ITEMS.items()},
        "today":str(local_now().date()),"can_create":"homeroom_ledger:create" in user.permissions,
        "can_update":"homeroom_ledger:update" in user.permissions,"can_delete":"homeroom_ledger:delete" in user.permissions}

async def require_class(session,cid,user,action):
    cls = (await session.exec(class_query(user,action,active=True).where(EduClass.id==cid))).first()
    if cls is None: raise AppException("班级不存在、未启用或无权登记",404)
    return cls

async def teachers(session,cls,day):
    rows = (await session.exec(select(EduTeacher.id,MdPerson.full_name).join(EduClassHeadTeacher,EduClassHeadTeacher.teacher_id==EduTeacher.id)
        .join(MdPerson,MdPerson.party_id==EduTeacher.party_id).where(EduClassHeadTeacher.class_id==cls.id,
        EduClassHeadTeacher.org_id==cls.org_id,EduTeacher.org_id==cls.org_id,EduTeacher.deleted_at.is_(None),
        MdPerson.deleted_at.is_(None),_open(EduClassHeadTeacher,day)).distinct().order_by(EduTeacher.id))).all()
    if not rows: raise AppException("该班在登记日期没有有效班主任任职，请先维护班主任",422)
    return [str(tid) for tid,_ in rows], "、".join(name for _,name in rows)

def query(user,action):
    return select(Ledger).where(Ledger.deleted_at.is_(None),*scoped_conditions(Ledger,user,"homeroom_ledger:"+action),
        Ledger.class_id.in_(class_query(user,action).with_only_columns(EduClass.id)))

async def require_record(session,rid,user,action,lock=False):
    stmt=query(user,action).where(Ledger.id==rid)
    row=(await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None: raise AppException("督察记录不存在或无权操作",404)
    return row

def item(row):
    return {"id":str(row.id),"class_id":str(row.class_id),"class_name":row.class_name,"teacher":row.teacher,
        "teacher_ids":[str(row.teacher_id)],"date":str(row.date),"month":str(row.date)[:7],"bucket":row.bucket,
        "item_key":row.item_key,"item_label":row.item_label,"score":float(row.score),"note":row.note,
        "recorder":row.recorder,"source":row.source,"version":row.version,"request_id":str(row.request_id),
        "created_at":format_display_datetime(row.created_at),"updated_at":format_display_datetime(row.updated_at)}

async def listing(session,user,params):
    stmt=query(user,"list")
    if params.keyword:
        value="%"+params.keyword.strip()+"%"
        stmt=stmt.where(or_(Ledger.class_name.ilike(value),Ledger.teacher.ilike(value),Ledger.note.ilike(value)))
    for col,value in [(Ledger.class_id,params.class_id),(Ledger.bucket,params.bucket),(Ledger.item_key,params.item_key)]:
        if value is not None: stmt=stmt.where(col==value)
    if params.month:
        start=date.fromisoformat(params.month+"-01")
        if start.year==9999 and start.month==12: stmt=stmt.where(Ledger.date>=start)
        else:
            end=date(start.year+(start.month==12),1 if start.month==12 else start.month+1,1)
            stmt=stmt.where(Ledger.date>=start,Ledger.date<end)
    if params.date_from: stmt=stmt.where(Ledger.date>=params.date_from)
    if params.date_to: stmt=stmt.where(Ledger.date<=params.date_to)
    total=(await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows=(await session.exec(stmt.order_by(Ledger.date.desc(),Ledger.created_at.desc(),Ledger.id.desc()).offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    return {"items":[item(r) for r in rows],"total":total,"page":params.page,"page_size":params.page_size}

async def persist(session,user,body,cls,teacher_ids,teacher,recorder,source,row=None):
    values=body.model_dump(exclude={"expected_version","request_id"})
    if row:
        class_name = row.class_name if row.class_id == body.class_id and row.date == body.date else cls.class_name
        for k,v in values.items(): setattr(row,k,v)
        row.class_name,row.teacher_id,row.teacher,row.item_label=class_name,teacher_ids[0],teacher,item_label(body.bucket,body.item_key)
        row.version+=1;row.updated_at=utc_now();row.updated_by=user.user_id
        session.add(row);await session.flush();return row
    values.update(org_id=cls.org_id,class_name=cls.class_name,teacher_id=teacher_ids[0],teacher=teacher,item_label=item_label(body.bucket,body.item_key),
        recorder=recorder,source=source,request_id=body.request_id,created_by=user.user_id,updated_by=user.user_id)
    stmt=insert(Ledger).values(**values).on_conflict_do_nothing(index_elements=[Ledger.created_by,Ledger.request_id]).returning(Ledger.id)
    rid=(await session.execute(stmt)).scalar_one_or_none()
    if rid: return await session.get(Ledger,rid)
    existing=(await session.exec(select(Ledger).where(Ledger.created_by==user.user_id,Ledger.request_id==body.request_id))).first()
    if existing and existing.deleted_at is None and all(getattr(existing,k)==getattr(body,k) for k in ("class_id","date","bucket","item_key","score","note")):
        return existing
    raise AppException("本次登记已处理或内容已变化，请刷新后重新登记",409)

async def remove(session,row,user):
    row.deleted_at=row.updated_at=utc_now();row.deleted_by=row.updated_by=user.user_id;row.version+=1
    session.add(row);await session.flush()
