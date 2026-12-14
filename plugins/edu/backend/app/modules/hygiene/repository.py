from sqlalchemy import func, or_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope, register_related_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, format_display_datetime
from app.framework.db.models import utc_now
from app.modules.education.models import EduClass, EduTeacher, EduClassHeadTeacher, EduClassMember, EduStudent
from app.modules.education.scope import _open, head_teacher_class_ids
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as file_service

from .models import EduHygieneAssignment as Assignment, EduHygieneReport as Report

register_related_scope("edu_safe_hygiene_report", lambda t, u: t.class_id.in_(head_teacher_class_ids(u)))

# 照片统一使用文件模块（file-attachment-design.md）
BUSINESS_TYPE = "edu_safe_hygiene_report"
SCENE_PHOTO = "hygiene_photo"
register_file_scene(SCENE_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=6)


def teacher_classes(user):
    # 当前有效任职；不靠客户端角色或客户端传入的班级名称授权。
    teachers = select(EduTeacher.id).where(EduTeacher.party_id == user.party_id,
        EduTeacher.deleted_at.is_(None))
    classes = select(EduClassHeadTeacher.class_id).where(EduClassHeadTeacher.teacher_id.in_(teachers),
        _open(EduClassHeadTeacher, local_now().date()), EduClassHeadTeacher.org_id == EduClass.org_id).correlate(EduClass)
    return select(EduClass).where(EduClass.deleted_at.is_(None), EduClass.id.in_(classes))


def class_query(user, action):
    permission = f"hygiene:{action}"
    scope = resolve_effective_data_scope(user, permission)
    stmt = select(EduClass).where(*scoped_conditions(EduClass, user, permission,
        data_scope="related" if scope == "self" else scope))
    if scope in ("related", "self"):
        stmt = stmt.where(EduClass.id.in_(head_teacher_class_ids(user)))
    return stmt


async def require_teacher(session, user):
    if user.party_id is None or not (await session.exec(teacher_classes(user))).first():
        raise AppException("仅在任班主任可使用公共区卫生报备", 403)


async def require_class(session, class_id, user, action, teacher=False, lock=False):
    stmt = (teacher_classes(user) if teacher else class_query(user, action)).where(EduClass.id == class_id)
    row = (await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None:
        raise AppException("班级不存在或无权访问该班卫生记录", 404)
    return row


async def assignment(session, class_id):
    return (await session.exec(select(Assignment).where(Assignment.class_id == class_id))).first()


async def options(session, user, action="list", teacher=False):
    classes = (await session.exec((teacher_classes(user) if teacher else class_query(user, action))
        .order_by(EduClass.class_name, EduClass.id))).all()
    assignments = (await session.exec(select(Assignment).where(Assignment.class_id.in_([c.id for c in classes])))).all()
    mapping = {a.class_id: a for a in assignments}
    return {"classes": [{"value": str(c.id), "label": c.class_name,
        "area": mapping[c.id].area if c.id in mapping else "",
        "assignment_version": mapping[c.id].version if c.id in mapping else None} for c in classes]}


async def students(session, cls, day):
    rows = (await session.exec(select(EduStudent.id, MdPerson.full_name)
        .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
        .where(EduClassMember.class_id == cls.id, EduClassMember.org_id == cls.org_id, _open(EduClassMember, day),
               EduStudent.org_id == cls.org_id, EduStudent.is_active, EduStudent.deleted_at.is_(None),
               MdPerson.deleted_at.is_(None)).distinct().order_by(MdPerson.full_name, EduStudent.id))).all()
    return [{"value": str(sid), "label": name} for sid, name in rows]


def report_query(user, action, teacher=False):
    if teacher:
        return select(Report).where(Report.deleted_at.is_(None),
            Report.class_id.in_(teacher_classes(user).with_only_columns(EduClass.id)))
    return select(Report).where(*scoped_conditions(Report, user, f"hygiene:{action}"),
        Report.class_id.in_(class_query(user, action).with_only_columns(EduClass.id)))


async def require_report(session, report_id, user, action, lock=False):
    stmt = report_query(user, action).where(Report.id == report_id)
    row = (await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None:
        raise AppException("卫生记录不存在或无权访问", 404)
    return row


async def item(session, row, full=True):
    data = {k: getattr(row, k) for k in ("class_name", "slot_key", "area", "duty_student", "reporter", "status", "source", "remark", "version")}
    data.update(id=str(row.id), class_id=str(row.class_id), date=str(row.date),
        duty_student_id=str(row.duty_student_id) if row.duty_student_id else None,
        reported_at=format_display_datetime(row.reported_at))
    photos = (await file_service.items_for_business(session, BUSINESS_TYPE, [row.id]))[row.id]
    data["photo_count"] = len(photos)
    if full:
        data["photos"] = photos
    return data


async def list_reports(session, params, user, teacher=False):
    stmt = report_query(user, "list", teacher)
    for col, val in ((Report.class_id, params.class_id), (Report.date, params.date), (Report.area, params.area),
                     (Report.slot_key, params.slot_key), (Report.status, params.status)):
        if val is not None:
            stmt = stmt.where(col == val)
    if params.keyword:
        term = f"%{params.keyword}%"
        stmt = stmt.where(or_(Report.area.ilike(term), Report.duty_student.ilike(term), Report.reporter.ilike(term)))
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (await session.exec(stmt.order_by(Report.date.desc(), Report.reported_at.desc(), Report.id.desc())
        .offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    return {"items": [await item(session, r, full=teacher) for r in rows], "total": total, "page": params.page, "page_size": params.page_size}


async def duplicate(session, body, report_id=None):
    stmt = select(Report.id).where(Report.class_id == body.class_id, Report.date == body.date,
        Report.slot_key == body.slot_key, Report.deleted_at.is_(None))
    if report_id:
        stmt = stmt.where(Report.id != report_id)
    return (await session.exec(stmt)).first() is not None


async def actor(session, user):
    row = await session.get(SysUser, user.user_id)
    if row is None or not row.is_active or row.deleted_at:
        raise AppException("当前账号不可用", 403)
    return row.display_name


async def persist(session, body, cls, area, student_name, reporter, status, reported_at, user, row=None, teacher=False):
    if row is None:
        row = Report(org_id=cls.org_id, class_id=cls.id, class_name=cls.class_name, date=body.date,
            slot_key=body.slot_key, area=area, reporter=reporter, status=status,
            source="mobile" if teacher else "pc", created_by=user.user_id, reported_at=reported_at)
    else:
        row.org_id, row.class_id, row.class_name = cls.org_id, cls.id, cls.class_name
        row.date, row.slot_key, row.area, row.status = body.date, body.slot_key, area, status
        row.version += 1
        row.updated_at, row.updated_by = utc_now(), user.user_id
    row.duty_student_id, row.duty_student, row.remark = body.duty_student_id, student_name, body.remark
    session.add(row)
    await session.flush()
    await file_service.replace(session, body.photo_ids, user=user, org_id=cls.org_id, scene_code=SCENE_PHOTO,
        business_type_code=BUSINESS_TYPE, business_id=row.id)
    await session.flush()
    return await item(session, row)


async def persist_assignment(session, cls, body, user, row=None):
    if row is None:
        row = Assignment(org_id=cls.org_id, class_id=cls.id, area=body.area, created_by=user.user_id)
    else:
        row.area, row.version = body.area, row.version + 1
        row.updated_at, row.updated_by = utc_now(), user.user_id
    session.add(row)
    await session.flush()
    return {"class_id": str(cls.id), "area": row.area, "version": row.version}


async def soft_delete(session, row, user):
    row.deleted_at, row.deleted_by = utc_now(), user.user_id
    row.updated_at, row.updated_by = utc_now(), user.user_id
    row.version += 1
    session.add(row)
    await session.flush()
    return {"id": str(row.id)}


async def _can_read_hygiene_files(session, user, report_id) -> bool:
    """卫生检查照片：能在管理端查看该记录的人，或该班班主任。"""
    for permission, teacher in (("hygiene:list", False), (None, True)):
        if permission is not None and permission not in user.permissions:
            continue
        stmt = report_query(user, "list", teacher).where(Report.id == report_id)
        if (await session.exec(stmt)).first() is not None:
            return True
    return False


register_file_access(BUSINESS_TYPE, _can_read_hygiene_files)
