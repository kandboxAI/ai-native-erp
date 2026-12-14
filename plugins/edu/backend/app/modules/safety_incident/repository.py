"""安全事件查询与原子持久化。"""
from sqlalchemy import func, or_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope, register_related_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, local_date_start, local_date_end, format_display_datetime, to_local_datetime
from app.framework.db.models import utc_now
from app.modules.education.models import EduClass, EduClassMember, EduStudent
from app.modules.education.scope import head_teacher_class_ids, _open
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as file_service

from .models import EduSafetyIncident, EduSafetyIncidentStudent, EduSafetyIncidentAction
from .schemas import HAZARD_TYPES, INCIDENT_TYPES, STATUSES

register_related_scope("edu_safe_incident", lambda t, u: t.class_id.in_(head_teacher_class_ids(u)))

# 照片统一使用文件模块（file-attachment-design.md）
BUSINESS_TYPE = "edu_safe_incident"
SCENE_PHOTO = "safety_incident_photo"
register_file_scene(SCENE_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=6)


def class_query(user, permission):
    scope = resolve_effective_data_scope(user, permission)
    # self 限制事件上报人；班级选择按可访问组织，不按班级的创建人。
    stmt = select(EduClass).where(*scoped_conditions(EduClass, user, permission,
        data_scope="organization" if scope == "self" else scope))
    if scope == "related":
        stmt = stmt.where(EduClass.id.in_(head_teacher_class_ids(user)))
    return stmt


async def require_class(session, class_id, user, permission):
    row = (await session.exec(class_query(user, permission).where(EduClass.id == class_id))).first()
    if row is None:
        raise AppException("班级不存在或无权操作该班级安全事件", 404)
    return row


async def actor_name(session, user):
    actor = await session.get(SysUser, user.user_id)
    if actor is None or actor.deleted_at or not actor.is_active:
        raise AppException("当前账号不可用", 403)
    return actor.display_name


async def options(session, user, permission="safety_incident:list"):
    classes = (await session.exec(class_query(user, permission).order_by(EduClass.class_name, EduClass.id))).all()
    return {"classes": [{"value": str(c.id), "label": c.class_name} for c in classes],
        "reporter": await actor_name(session, user), "types": HAZARD_TYPES if permission.startswith("student_hazard:") else INCIDENT_TYPES, "statuses": STATUSES}


async def class_students(session, cls, day):
    return (await session.exec(select(EduStudent.id, MdPerson.full_name)
        .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .join(EduClassMember, EduClassMember.student_id == EduStudent.id).where(
            EduClassMember.class_id == cls.id, EduClassMember.org_id == cls.org_id, _open(EduClassMember, day),
            EduStudent.org_id == cls.org_id, EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None))
        .distinct().order_by(MdPerson.full_name, EduStudent.id))).all()


async def students(session, class_id, day, user, permission="safety_incident:list"):
    cls = await require_class(session, class_id, user, permission)
    return [{"value": str(sid), "label": name} for sid, name in await class_students(session, cls, day)]


def query(user, permission):
    hazard = permission.startswith("student_hazard:")
    class_scope = EduSafetyIncident.class_id.in_(class_query(user, permission).with_only_columns(EduClass.id))
    if hazard and resolve_effective_data_scope(user, permission) != "related":
        class_scope = or_(EduSafetyIncident.class_id.is_(None), class_scope)
    return select(EduSafetyIncident).where(
        EduSafetyIncident.incident_kind_key == ("hazard" if hazard else "incident"),
        *scoped_conditions(EduSafetyIncident, user, permission), class_scope,
    )


async def require_incident(session, incident_id, user, permission, lock=False):
    stmt = query(user, permission).where(EduSafetyIncident.id == incident_id)
    row = (await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None:
        subject = "隐患" if permission.startswith("student_hazard:") else "安全事件"
        raise AppException(f"{subject}不存在或无权操作", 404)
    return row


async def item(session, row, full=True):
    people = (await session.exec(select(EduSafetyIncidentStudent).where(EduSafetyIncidentStudent.incident_id == row.id)
        .order_by(EduSafetyIncidentStudent.sort_no, EduSafetyIncidentStudent.id))).all()
    data = {"id": str(row.id), "class_id": str(row.class_id) if row.class_id else None, "class_name": row.class_name,
        "can_use_in_portrait": all(s.can_use_in_portrait for s in people), "student_ids": [str(s.student_id) for s in people], "student_names": [s.student_name for s in people],
        "happened_at": format_display_datetime(row.happened_at), "category": row.category, "title": row.title,
        "location": row.location, "description": row.description, "reporter": row.reporter, "status": row.status,
        "process_note": row.process_note, "parent_contacted": row.parent_contacted, "result": row.result,
        "version": row.version, "created_at": format_display_datetime(row.created_at)}
    if full:
        actions = (await session.exec(select(EduSafetyIncidentAction).where(EduSafetyIncidentAction.incident_id == row.id)
            .order_by(EduSafetyIncidentAction.created_at, EduSafetyIncidentAction.id))).all()
        data["photos"] = (await file_service.items_for_business(session, BUSINESS_TYPE, [row.id]))[row.id]
        data["actions"] = [{"id": str(a.id), "from_status": a.from_status, "to_status": a.to_status, "note": a.note,
            "parent_contacted": a.parent_contacted, "result": a.result, "actor_name": a.actor_name,
            "created_at": format_display_datetime(a.created_at)} for a in actions]
    return data


async def list_incidents(session, params, user, permission="safety_incident:list"):
    stmt = query(user, permission)
    if params.keyword:
        term = f"%{params.keyword}%"
        ids = select(EduSafetyIncidentStudent.incident_id).where(EduSafetyIncidentStudent.student_name.ilike(term))
        stmt = stmt.where(or_(EduSafetyIncident.title.ilike(term), EduSafetyIncident.location.ilike(term), EduSafetyIncident.id.in_(ids)))
    for column, value in ((EduSafetyIncident.class_id, params.class_id), (EduSafetyIncident.category, params.category), (EduSafetyIncident.status, params.status)):
        if value is not None:
            stmt = stmt.where(column == value)
    if params.open_only:
        stmt = stmt.where(EduSafetyIncident.status != "已处置")
    if params.date_from:
        stmt = stmt.where(EduSafetyIncident.happened_at >= local_date_start(params.date_from))
    if params.date_to:
        stmt = stmt.where(EduSafetyIncident.happened_at <= local_date_end(params.date_to))
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (await session.exec(stmt.order_by(EduSafetyIncident.happened_at.desc(), EduSafetyIncident.id.desc())
        .offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    return {"items": [await item(session, r, full=False) for r in rows], "total": total, "page": params.page, "page_size": params.page_size}


async def detail(session, incident_id, user, permission="safety_incident:detail"):
    return await item(session, await require_incident(session, incident_id, user, permission))


async def create(session, body, cls, student_names, reporter, user, *, org_id=None, kind="incident"):
    org_id = cls.org_id if cls else org_id
    row = EduSafetyIncident(org_id=org_id, class_id=cls.id if cls else None, class_name=cls.class_name if cls else "",
        incident_kind_key=kind, happened_at=body.happened_at,
        category=body.category, title=body.title, location=body.location, description=body.description, reporter=reporter,
        created_by=user.user_id, updated_by=user.user_id)
    session.add(row)
    await session.flush()
    for index, sid in enumerate(body.student_ids):
        session.add(EduSafetyIncidentStudent(org_id=org_id, incident_id=row.id, student_id=sid,
            student_name=student_names[sid], sort_no=index, can_use_in_portrait=body.can_use_in_portrait if body.can_use_in_portrait is not None else True))
    await file_service.bind(session, body.photo_ids, user=user, org_id=org_id, scene_code=SCENE_PHOTO,
        business_type_code=BUSINESS_TYPE, business_id=row.id)
    session.add(EduSafetyIncidentAction(org_id=org_id, incident_id=row.id, to_status="已上报", note="登记上报",
        actor_name=reporter, created_by=user.user_id))
    await session.flush()
    return await item(session, row)


async def process(session, row, body, actor, user):
    if body.can_use_in_portrait is not None:
        links = (await session.exec(select(EduSafetyIncidentStudent).where(
            EduSafetyIncidentStudent.incident_id == row.id, EduSafetyIncidentStudent.org_id == row.org_id).with_for_update())).all()
        changed = []
        for link in links:
            if link.can_use_in_portrait != body.can_use_in_portrait:
                link.can_use_in_portrait = body.can_use_in_portrait
                link.updated_at, link.updated_by = utc_now(), user.user_id
                session.add(link)
                changed.append(link.student_id)
        from app.modules.education.student_portrait_scope_service import invalidate_sources
        await invalidate_sources(session, changed, row.org_id, user.user_id)
    old_status = row.status
    row.status, row.process_note = body.to_status, body.note
    row.parent_contacted = row.parent_contacted or body.parent_contacted
    if body.to_status == "已处置":
        row.result = body.result
    row.version += 1
    row.updated_at, row.updated_by = utc_now(), user.user_id
    session.add(row)
    session.add(EduSafetyIncidentAction(org_id=row.org_id, incident_id=row.id, from_status=old_status,
        to_status=row.status, note=body.note, parent_contacted=row.parent_contacted, result=row.result,
        actor_name=actor, created_by=user.user_id))
    await session.flush()
    return await item(session, row)


async def _can_read_incident_files(session, user, incident_id) -> bool:
    """安全事件照片：能查看该事件详情的人（敏感，跟随事件权限与数据范围）。"""
    for permission in ("safety_incident:detail", "student_hazard:detail"):
        if permission in user.permissions:
            row = (await session.exec(query(user, permission).where(EduSafetyIncident.id == incident_id))).first()
            if row is not None:
                return True
    return False


register_file_access(BUSINESS_TYPE, _can_read_incident_files)
