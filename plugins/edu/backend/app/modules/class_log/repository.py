"""班务日志持久化、操作范围及家长阅读范围。"""
from sqlalchemy import func, or_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope, register_related_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, format_display_datetime
from app.framework.db.models import utc_now
from app.modules.education.models import EduClass, EduClassMember, EduStudent
from app.modules.education.scope import head_teacher_class_ids, ward_party_ids, _open
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as file_service

from .models import EduClassLog, EduClassLogTodo
from .schemas import INTERVIEW_TYPES, LEAGUE_INTERVIEW, LOG_TYPES
from . import recording_repository

register_related_scope("edu_stu_class_log", lambda t, u: t.class_id.in_(head_teacher_class_ids(u)))

# 照片统一使用文件模块（file-attachment-design.md）
BUSINESS_TYPE = "edu_stu_class_log"
SCENE_PHOTO = "class_log_photo"
register_file_scene(SCENE_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=6)


def class_query(user, permission):
    # self 表示本人记录，选择班级时仍须是本人任班主任的班级。
    scope = resolve_effective_data_scope(user, permission)
    conditions = scoped_conditions(EduClass, user, permission, data_scope="related" if scope == "self" else scope)
    stmt = select(EduClass).where(*conditions)
    if scope in ("related", "self"):
        stmt = stmt.where(EduClass.id.in_(head_teacher_class_ids(user)))
    return stmt


async def require_class(session, class_id, user, permission):
    row = (await session.exec(class_query(user, permission).where(EduClass.id == class_id))).first()
    if row is None:
        raise AppException("班级不存在或无权操作该班级日志", 404)
    return row


async def options(session, user):
    classes = (await session.exec(class_query(user, "class_log:list").order_by(EduClass.class_name, EduClass.id))).all()
    actor = await session.get(SysUser, user.user_id)
    return {"classes": [{"value": str(c.id), "label": c.class_name, "org_id": str(c.org_id)} for c in classes],
            "recorder": actor.display_name if actor else "", "types": [
                kind for kind in LOG_TYPES if kind != LEAGUE_INTERVIEW or "class_log:league_interview" in user.permissions
            ]}


async def students(session, class_id, day, user):
    cls = await require_class(session, class_id, user, "class_log:list")
    return [{"value": str(sid), "label": name} for sid, name in (await session.exec(
        select(EduStudent.id, MdPerson.full_name).join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .join(EduClassMember, EduClassMember.student_id == EduStudent.id).where(
            EduClassMember.class_id == cls.id, _open(EduClassMember, day), EduClassMember.org_id == cls.org_id,
            EduStudent.org_id == cls.org_id, EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None))
        .distinct().order_by(MdPerson.full_name, EduStudent.id))).all()]


def query(user, permission, *columns):
    statement = select(*(columns or (EduClassLog,))).where(*scoped_conditions(EduClassLog, user, permission),
        EduClassLog.class_id.in_(class_query(user, permission).with_only_columns(EduClass.id)))
    if "class_log:league_interview" not in user.permissions:
        statement = statement.where(EduClassLog.log_type != LEAGUE_INTERVIEW)
    return statement


def parent_query(user):
    # 监护绑定以当前有效期为准，班级成员以日志发生日为准；个别学生日志不扩散到全班。
    wards = select(EduStudent.id).where(EduStudent.party_id.in_(ward_party_ids(user)),
        EduStudent.deleted_at.is_(None), EduStudent.org_id == EduClassLog.org_id).correlate(EduClassLog)
    members = select(EduClassMember.id).where(EduClassMember.student_id.in_(wards),
        EduClassMember.class_id == EduClassLog.class_id, EduClassMember.org_id == EduClassLog.org_id,
        _open(EduClassMember, EduClassLog.date)).correlate(EduClassLog).exists()
    return select(EduClassLog).where(EduClassLog.deleted_at.is_(None), EduClassLog.parent_visible.is_(True),
        or_(EduClassLog.student_id.in_(wards), (EduClassLog.student_id.is_(None) & members)))


async def require_log(session, log_id, user, permission, lock=False, parent=False):
    stmt = (parent_query(user) if parent else query(user, permission)).where(EduClassLog.id == log_id)
    row = (await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None:
        raise AppException("班务日志不存在或无权查看", 404)
    return row


async def item(session, row, *, full=True, parent=False):
    photos = (await file_service.items_for_business(session, BUSINESS_TYPE, [row.id], scene_code=SCENE_PHOTO))[row.id]
    data = {"id": str(row.id), "date": row.date, "log_type": row.log_type, "title": row.title,
        "class_name": row.class_name, "student_name": row.student_name, "teacher": row.teacher,
        "content": row.parent_summary or row.content if parent else row.content,
        "parent_summary": row.parent_summary, "published_at": format_display_datetime(row.published_at),
        "photos": photos}
    if not parent:
        data.update(class_id=str(row.class_id), student_id=str(row.student_id) if row.student_id else None,
            version=row.version, parent_visible=row.parent_visible, can_use_in_portrait=row.can_use_in_portrait,
            created_at=format_display_datetime(row.created_at))
        from app.framework.harness_context import is_model_request
        if not is_model_request():
            data.update(portrait_summary=row.portrait_summary,
                portrait_summary_status_code=row.portrait_summary_status_code,
                portrait_summary_source_hash=row.portrait_summary_source_hash,
                portrait_summary_generated_at=format_display_datetime(row.portrait_summary_generated_at),
                portrait_summary_is_revised=bool(row.portrait_summary and not row.portrait_summary_model
                    and row.portrait_summary_status_code != "manual"),
                portrait_summary_error=row.portrait_summary_error)
            if full and row.log_type in INTERVIEW_TYPES and row.student_id:
                from .summary_rules import source_hash
                audio = await recording_repository.recordings_for_log(session, row)
                if not audio:
                    data.update(portrait_summary=row.content.strip(),
                        portrait_summary_status_code="manual" if row.content.strip() else "waiting_review",
                        portrait_summary_source_hash=source_hash(row, []),
                        portrait_summary_generated_at=None, portrait_summary_is_revised=False, portrait_summary_error="")
    return data


def filtered_query(params, user, parent=False):
    stmt = parent_query(user) if parent else query(user, "class_log:list")
    if params.keyword:
        term = f"%{params.keyword}%"
        # 家长搜索不匹配内部正文，避免通过搜索推断内部内容。
        stmt = stmt.where(or_(EduClassLog.title.ilike(term), EduClassLog.student_name.ilike(term), EduClassLog.teacher.ilike(term)))
    for column, value in ((EduClassLog.class_id, params.class_id), (EduClassLog.log_type, params.log_type)):
        if value is not None:
            stmt = stmt.where(column == value)
    if params.date_from:
        stmt = stmt.where(EduClassLog.date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(EduClassLog.date <= params.date_to)
    if not parent and params.status_code not in (None, "completed"):
        stmt = stmt.where(False)
    return stmt


async def list_logs(session, params, user, parent=False):
    stmt = filtered_query(params, user, parent)
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (await session.exec(stmt.order_by(EduClassLog.date.desc(), EduClassLog.created_at.desc(), EduClassLog.id.desc())
        .offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
    return {"items": [await item(session, r, full=False, parent=parent) for r in rows], "total": total,
        "page": params.page, "page_size": params.page_size}


async def detail(session, log_id, user):
    return await item(session, await require_log(session, log_id, user, "class_log:detail"))


async def recent_student_interviews(session, user, student_id, org_id, *, include_excluded=False):
    statement = query(
        user, "class_log:detail", EduClassLog.id, EduClassLog.date, EduClassLog.title,
    ).where(
        EduClassLog.student_id == student_id,
        EduClassLog.org_id == org_id,
        EduClassLog.log_type.in_(INTERVIEW_TYPES),
    ).order_by(EduClassLog.date.desc(), EduClassLog.created_at.desc(), EduClassLog.id.desc())
    if not include_excluded:
        statement = statement.where(EduClassLog.can_use_in_portrait.is_(True)).limit(20)
    rows = (await session.exec(statement)).all()
    return [{"id": str(log_id), "date": day.isoformat(), "title": title} for log_id, day, title in rows]


async def parent_detail(session, log_id, user):
    return await item(session, await require_log(session, log_id, user, None, parent=True), parent=True)


def check_version(row, expected):
    if expected is None or row.version != expected:
        raise AppException("记录已更新，请刷新后重试", 409)


def touch(row, user):
    row.version += 1
    row.updated_at = utc_now()
    row.updated_by = user.user_id


async def save(session, body, user, log_id=None):
    permission = "class_log:update" if log_id else "class_log:create"
    row = await require_log(session, log_id, user, permission, lock=True) if log_id else None
    if row and row.log_type == LEAGUE_INTERVIEW:
        from app.modules.education.league_repository import application_for_interview
        if await application_for_interview(session, row.id) and (
            body.log_type != row.log_type or body.student_id != row.student_id or body.class_id != row.class_id
        ):
            raise AppException("入团谈话记录不能变更类型、学生或班级", 409)
    if row:
        check_version(row, body.expected_version)
        if any(getattr(row, key) != getattr(body, key) for key in ("class_id", "student_id", "date", "log_type")):
            linked = (await session.exec(select(EduClassLogTodo.id).where(EduClassLogTodo.log_id == row.id))).first()
            if linked:
                raise AppException("已关联待办的记录不能变更班级、学生、日期或类型，请另建记录", 422)
    existing_recordings = await recording_repository.recordings_for_log(session, row) if row else []
    if existing_recordings and row.student_id != body.student_id:
        raise AppException("含录音的访谈不能变更关联学生，请新增访谈", 422)
    has_recording = bool(body.recordings or existing_recordings)
    if not body.content and not has_recording:
        raise AppException("请填写内容或上传访谈录音", 422)
    if has_recording and body.log_type not in INTERVIEW_TYPES:
        raise AppException("含录音的日志不能改为其他类型", 422)
    if has_recording and body.parent_visible and not body.parent_summary:
        raise AppException("发布录音访谈时请单独填写家长可见摘要", 422)
    if (body.parent_visible or (row and row.parent_visible != body.parent_visible)):
        if "class_log:publish" not in user.permissions:
            raise AppException("缺少权限：class_log:publish", 403)
        # 修改已发布内容同样要求发布权限及其数据范围。
        await require_class(session, body.class_id, user, "class_log:publish")
        if row:
            await require_log(session, row.id, user, "class_log:publish")
    cls = await require_class(session, body.class_id, user, permission)
    if row and (row.class_id != cls.id or row.org_id != cls.org_id):
        if existing_recordings:
            raise AppException("含录音的访谈不能变更所属班级，请单独新增记录", 422)
    student_name = ""
    if body.student_id:
        student = (await session.exec(select(EduStudent, MdPerson.full_name)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id).join(EduClassMember, EduClassMember.student_id == EduStudent.id)
            .where(EduStudent.id == body.student_id, EduStudent.org_id == cls.org_id, EduStudent.deleted_at.is_(None),
                MdPerson.deleted_at.is_(None), EduClassMember.org_id == cls.org_id, EduClassMember.class_id == cls.id,
                _open(EduClassMember, body.date)))).first()
        if not student:
            raise AppException("所选学生在日志日期不属于该班级", 422)
        student_name = student[1]
    if row is None:
        actor = await session.get(SysUser, user.user_id)
        if not actor or actor.deleted_at or not actor.is_active:
            raise AppException("记录人账号不可用", 403)
        row = EduClassLog(org_id=cls.org_id, class_id=cls.id, date=body.date, log_type=body.log_type,
            title=body.title, content=body.content, class_name=cls.class_name, teacher=actor.display_name, created_by=user.user_id)
        session.add(row)
        await session.flush()
    else:
        touch(row, user)
    was_visible = row.parent_visible
    if body.can_use_in_portrait is not None and row.can_use_in_portrait != body.can_use_in_portrait:
        row.can_use_in_portrait = body.can_use_in_portrait
        if body.student_id:
            from app.modules.education.student_portrait_scope_service import invalidate_sources
            await invalidate_sources(session, [body.student_id], cls.org_id, user.user_id)
    for key in ("date", "log_type", "title", "content", "parent_summary", "parent_visible", "student_id"):
        setattr(row, key, getattr(body, key))
    row.class_id, row.org_id, row.class_name, row.student_name = cls.id, cls.org_id, cls.class_name, student_name
    row.published_at = (row.published_at if was_visible else utc_now()) if body.parent_visible else None
    await file_service.replace(session, body.photo_ids, user=user, org_id=cls.org_id, scene_code=SCENE_PHOTO,
        business_type_code=BUSINESS_TYPE, business_id=row.id)
    await recording_repository.attach_recordings(session, row, body.recordings, user)
    from .summary_repository import queue
    await queue(session, row, user)
    session.add(row)
    await session.flush()
    data = await item(session, row)
    if body.parent_visible and not was_visible:
        data.update(await _send_household(session, row, user))
    return data


async def publish(session, log_id, body, user):
    row = await require_log(session, log_id, user, "class_log:publish", lock=True)
    check_version(row, body.expected_version)
    summary = body.parent_summary if body.parent_summary is not None else row.parent_summary
    if body.parent_visible and not summary and await recording_repository.recordings_for_log(session, row):
        raise AppException("发布录音访谈时请单独填写家长可见摘要", 422)
    turning_on = body.parent_visible and not row.parent_visible
    row.parent_visible = body.parent_visible
    row.published_at = utc_now() if body.parent_visible else None
    if body.parent_summary is not None:
        row.parent_summary = body.parent_summary
    touch(row, user)
    session.add(row)
    await session.flush()
    data = await item(session, row)
    if turning_on:
        data.update(await _send_household(session, row, user))
    return data


async def _send_household(session, row, user):
    from app.modules.education.family_notice import notice_of, notify_class_log
    notice, recipients = notice_of(await notify_class_log(session, row, user.user_id))
    return {"notice": notice, "recipients": recipients}


async def remove(session, log_id, version, user):
    row = await require_log(session, log_id, user, "class_log:delete", lock=True)
    if row.log_type == LEAGUE_INTERVIEW:
        from app.modules.education.league_repository import application_for_interview
        if await application_for_interview(session, row.id):
            raise AppException("已关联入团办理的谈话记录不能删除", 409)
    check_version(row, version)
    row.deleted_at, row.deleted_by = utc_now(), user.user_id
    row.parent_visible, row.published_at = False, None
    touch(row, user)
    session.add(row)
    return {"id": str(row.id)}


async def _can_read_class_log_files(session, user, log_id) -> bool:
    """班务日志照片：能查看该日志的教职工，或能在家长端看到该日志的监护人。"""
    if "class_log:detail" in user.permissions:
        if (await session.exec(query(user, "class_log:detail").where(EduClassLog.id == log_id))).first() is not None:
            return True
    if getattr(user, "is_guardian", False):
        return (await session.exec(parent_query(user).where(EduClassLog.id == log_id))).first() is not None
    return False


register_file_access(BUSINESS_TYPE, _can_read_class_log_files)

recordings = recording_repository.list_recordings
review_transcript = recording_repository.review

append_recording = recording_repository.append_recording

remove_recording = recording_repository.remove_recording

save_speaker_identities = recording_repository.save_identities


async def interview_student(session, body, user):
    """提纲只读取可创建班务日志班级中、业务日期有效的学生。"""
    cls = await require_class(session, body.class_id, user, "class_log:create")
    result = (await session.exec(select(EduStudent, MdPerson.full_name)
        .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
        .where(EduStudent.id == body.student_id, EduStudent.org_id == cls.org_id,
            EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
            EduClassMember.class_id == cls.id, EduClassMember.org_id == cls.org_id,
            _open(EduClassMember, body.date)))).first()
    if not result:
        raise AppException("所选学生在访谈日期不属于该班级，或无权访问", 404)
    student, name = result
    return {"student_id": student.id, "org_id": student.org_id, "redaction_names": [name, student.student_no]}
