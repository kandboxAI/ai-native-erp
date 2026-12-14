from sqlalchemy import func, or_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, format_display_datetime
from app.framework.db.models import utc_now
from app.modules.education.models import EduStudent, EduClass, EduClassMember
from app.modules.education.scope import _open
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as file_service

from .models import EduAnonymousReport as Report, EduAnonymousReportAction as Action

# 照片统一使用文件模块（file-attachment-design.md）；文件接口不返回上传人，不会因附件泄露举报人
BUSINESS_TYPE = "edu_safe_anonymous_report"
SCENE_PHOTO = "anonymous_report_photo"
register_file_scene(SCENE_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=3)


async def require_student(session, user):
    # 只接受本人学生身份，监护关系中的子女不能用于匿名上报。
    if user.party_id is None or user.org_id is None:
        raise AppException("仅绑定本人学生档案的账号可以匿名上报", 403)
    row = (await session.exec(select(EduStudent, MdPerson.full_name)
        .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .where(EduStudent.party_id == user.party_id, EduStudent.org_id == user.org_id,
               EduStudent.deleted_at.is_(None), EduStudent.is_active, MdPerson.deleted_at.is_(None)))).first()
    if row is None:
        raise AppException("仅学生本人可匿名上报或查看本人上报记录", 403)
    return row


async def report_query(session, user, action, student=False):
    if student:
        person, _ = await require_student(session, user)
        return select(Report).where(Report.student_id == person.id, Report.org_id == person.org_id)
    return select(Report).where(*scoped_conditions(Report, user, f"anonymous_report:{action}"))


async def require_report(session, report_id, user, action, student=False, lock=False):
    stmt = (await report_query(session, user, action, student)).where(Report.id == report_id)
    row = (await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None:
        raise AppException("上报记录不存在或无权访问", 404)
    return row


async def item(session, row, user, full=False, student=False):
    data = {k: getattr(row, k) for k in ("category", "area", "location", "description", "status", "process_note", "version")}
    data.update(id=str(row.id), reported_at=format_display_datetime(row.created_at))
    # 身份权限的数据范围也要独立检查，不能通过 detail 的宽范围绕过。
    if not student and "anonymous_report:identity" in user.permissions:
        visible = (await session.exec(select(Report.id).where(Report.id == row.id,
            *scoped_conditions(Report, user, "anonymous_report:identity")))).first()
        if visible:
            data.update(reporter_name=row.reporter_name, reporter_student=row.reporter_student, reporter_class=row.reporter_class)
    if full:
        actions = (await session.exec(select(Action).where(Action.report_id == row.id).order_by(Action.created_at, Action.id))).all()
        data["photos"] = (await file_service.items_for_business(session, BUSINESS_TYPE, [row.id]))[row.id]
        data["actions"] = [{"from_status": a.from_status, "to_status": a.to_status, "note": a.note,
            "created_at": format_display_datetime(a.created_at), **({} if student else {"actor_name": a.actor_name})} for a in actions]
    return data


async def create(session, body, user):
    student, name = await require_student(session, user)
    cls = (await session.exec(select(EduClass.class_name).join(EduClassMember, EduClassMember.class_id == EduClass.id)
        .where(EduClassMember.student_id == student.id, EduClass.org_id == student.org_id,
               EduClassMember.org_id == student.org_id, EduClass.deleted_at.is_(None),
               _open(EduClassMember, local_now().date())).order_by(EduClassMember.valid_from.desc(), EduClass.id))).first()
    row = Report(org_id=student.org_id, student_id=student.id, reporter_name=name,
        reporter_student=student.student_no, reporter_class=cls or "", created_by=user.user_id,
        **body.model_dump(exclude={"photo_ids"}))
    session.add(row)
    await session.flush()
    await file_service.bind(session, body.photo_ids, user=user, org_id=row.org_id, scene_code=SCENE_PHOTO,
        business_type_code=BUSINESS_TYPE, business_id=row.id)
    await session.flush()
    return await item(session, row, user, full=True, student=True)


async def list_reports(session, params, user, student=False):
    stmt = await report_query(session, user, "list", student)
    if params.keyword:
        term = f"%{params.keyword}%"
        stmt = stmt.where(or_(Report.location.ilike(term), Report.description.ilike(term), Report.area.ilike(term)))
    for col, val in ((Report.category, params.category), (Report.status, params.status)):
        if val is not None:
            stmt = stmt.where(col == val)
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (await session.exec(stmt.order_by(Report.created_at.desc(), Report.id.desc())
        .offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    return {"items": [await item(session, r, user, student=student) for r in rows], "total": total,
            "page": params.page, "page_size": params.page_size}


async def detail(session, report_id, user, student=False):
    return await item(session, await require_report(session, report_id, user, "detail", student), user, full=True, student=student)


async def process(session, report_id, body, user):
    row = await require_report(session, report_id, user, "process", lock=True)
    if row.version != body.expected_version:
        raise AppException("记录已更新，请刷新后重试", 409)
    if row.status == "已办结":
        raise AppException("已办结记录不能再次处理", 409)
    actor = await session.get(SysUser, user.user_id)
    if actor is None or actor.deleted_at or not actor.is_active:
        raise AppException("当前账号不可用", 403)
    session.add(Action(org_id=row.org_id, report_id=row.id, from_status=row.status, to_status=body.status,
        note=body.process_note, actor_name=actor.display_name, created_by=user.user_id))
    row.status = body.status
    row.process_note = body.process_note
    row.version += 1
    row.updated_at = utc_now()
    row.updated_by = user.user_id
    session.add(row)
    await session.flush()
    return await item(session, row, user, full=True)


async def _can_read_report_files(session, user, report_id) -> bool:
    """匿名举报照片：与举报单的查看权限一致（举报学生本人，或有详情权限且在数据范围内的处理人）。"""
    if "anonymous_report:detail" in user.permissions:
        stmt = (await report_query(session, user, "detail")).where(Report.id == report_id)
        if (await session.exec(stmt)).first() is not None:
            return True
    try:
        stmt = (await report_query(session, user, "detail", student=True)).where(Report.id == report_id)
    except AppException:
        return False
    return (await session.exec(stmt)).first() is not None


register_file_access(BUSINESS_TYPE, _can_read_report_files)
