"""核验的范围查询和持久化；不另建点名、请假或家校通知流程。"""

from sqlalchemy import func, or_
from sqlmodel import select

from app.auth.scope_filters import register_related_scope, scoped_conditions
from app.auth.repository import repository as authorization_repository
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.datetime_local import format_display_datetime, local_now
from app.modules.masterdata.models import MdPerson
from app.modules.notification_center.models import NtfNotification, NtfRecipient
from app.modules.user_profile.models import SysUser

from . import attendance_repository as attendance
from .attendance_review_models import EduAttendanceRecordHistory as History
from .attendance_review_models import EduAttendanceReview as Review
from .attendance_review_models import EduAttendanceReviewLog as ReviewLog
from .attendance_review_rules import ABNORMAL_CODES, has_conflict
from .family_contact_models import EduFamilyContact
from .models import EduAttendanceRecord, EduAttendanceSession, EduClass, EduClassHeadTeacher, EduTeacher
from .scope import head_teacher_class_ids

LIST = "attendance:review:list"
HANDLE = "attendance:review:handle"
ASSIGN = "attendance:review:assign"
REOPEN = "attendance:review:reopen"

register_related_scope(
    Review.__tablename__,
    lambda table, user: or_(table.assignee_user_id == user.user_id, table.class_id.in_(head_teacher_class_ids(user))),
)


def has_permission(user, permission):
    return permission in user.permissions or "*:*:*" in user.permissions


def touch(review, actor):
    review.version_no += 1
    review.updated_at, review.updated_by = utc_now(), actor


def append_log(session, review, action, note, actor):
    session.add(ReviewLog(
        org_id=review.org_id, review_id=review.id, version_no=review.version_no,
        action_code=action, status_code=review.status_code,
        assignee_user_id=review.assignee_user_id, note=note, created_by=actor,
    ))


async def record_history(session, record, parent, actor, code, remark, *, correction=False):
    """同一登记人重复提交相同结果不增加历史；旧记录先保存已有结果。调用方持有班级锁。"""
    mine = (await session.exec(select(History).where(
        History.record_id == record.id, History.created_by == actor,
    ).order_by(History.created_at.desc(), History.id.desc()).limit(1))).first()
    if mine and mine.attendance_status_code == code and (mine.remark or "") == (remark or "") and (not correction or mine.source_code == "correction"):
        return mine
    source = "correction" if correction else await history_source(session, parent, actor)
    row = History(org_id=record.org_id, record_id=record.id, source_code=source,
        attendance_status_code=code, remark=remark, created_by=actor)
    session.add(row)
    await session.flush()
    return row


async def history_source(session, parent, actor):
    is_head = (await session.exec(select(EduClassHeadTeacher.id)
            .join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
                EduClassHeadTeacher.class_id == parent.class_id,
                EduClassHeadTeacher.org_id == parent.org_id,
                EduTeacher.org_id == parent.org_id,
                EduClassHeadTeacher.valid_from <= parent.session_date,
                or_(EduClassHeadTeacher.valid_to.is_(None), EduClassHeadTeacher.valid_to > parent.session_date),
                EduTeacher.deleted_at.is_(None), MdPerson.deleted_at.is_(None), MdPerson.user_id == actor,
            ).limit(1))).first()
    if is_head:
        return "homeroom"
    teacher = (await session.exec(select(EduTeacher.id).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
        EduTeacher.org_id == parent.org_id, EduTeacher.deleted_at.is_(None),
        MdPerson.deleted_at.is_(None), MdPerson.user_id == actor,
    ).limit(1))).first()
    return "teacher" if teacher else "manual"


async def capture_registrations(session, parent, registrations, actor, originals):
    """按场次批量读取历史，避免全班正常点名逐个查询来源和旧登记。"""
    ids = [record.id for record, _ in registrations]
    histories = (await session.exec(select(History).where(History.record_id.in_(ids))
        .order_by(History.created_at.desc(), History.id.desc()))).all()
    seen, mine = set(), {}
    for row in histories:
        seen.add(row.record_id)
        if row.created_by == actor:
            mine.setdefault(row.record_id, row)
    source = await history_source(session, parent, actor)
    for record, mark in registrations:
        if record.id not in seen and record.id in originals:
            session.add(History(record_id=record.id, org_id=record.org_id, source_code="legacy", **originals[record.id]))
        old = mine.get(record.id)
        if old and old.attendance_status_code == mark.attendance_status_code and (old.remark or "") == (mark.remark or ""):
            continue
        session.add(History(record_id=record.id, org_id=record.org_id, source_code=source,
            attendance_status_code=mark.attendance_status_code, remark=mark.remark, created_by=actor))
    await session.flush()


async def seed_history(session, record):
    """兼容上线前的已确认记录，不伪造其教师/班主任来源。"""
    exists = (await session.exec(select(History.id).where(History.record_id == record.id).limit(1))).first()
    if exists is None:
        session.add(History(org_id=record.org_id, record_id=record.id, source_code="legacy",
            attendance_status_code=record.attendance_status_code, remark=record.remark,
            created_by=record.updated_by or record.created_by, created_at=record.updated_at))
        await session.flush()


async def evidence(session, record_id):
    rows = (await session.exec(select(History).where(History.record_id == record_id)
        .order_by(History.created_at.desc(), History.id.desc()))).all()
    return rows, has_conflict(rows)


async def head_assignee(session, class_id, org_id):
    # 复用家校模块的班主任身份解析，再校验账号有效和组织归属。
    from .family_notice import head_teacher_user_ids

    candidates = await head_teacher_user_ids(session, class_id)
    if not candidates:
        return None
    users = (await session.exec(select(SysUser.id).where(
        SysUser.id.in_(candidates), SysUser.org_id == org_id,
        SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
    ).order_by(SysUser.id))).all()
    for user_id in users:
        if await can_receive(session, user_id):
            return user_id
    return None


async def can_receive(session, user_id):
    """复用认证模块公开的授权查询契约，只读候选人的权限和范围，不按角色名判断。"""
    grants = await authorization_repository.get_grants(session, user_id)
    # self 范围不能保证系统生成或转派的核验单可见，必须使用组织或已登记的关系范围。
    return "attendance:list" in grants.permissions and all(permission in grants.permissions and grants.permission_scopes.get(permission) in {
        "all", "organization", "department", "related",
    } for permission in (LIST, HANDLE))


async def eligible_assignees(session, org_id):
    from app.modules.notification_center.repository import repository as notifications

    eligible = None
    for key in (LIST, HANDLE, "attendance:list"):
        permission = await notifications.permission_by_key(session, key)
        if permission is None or not permission.is_active:
            return []
        users = await notifications.user_ids_by_permission(session, permission.id, org_id)
        eligible = users if eligible is None else eligible & users
    if not eligible:
        return []
    return (await session.exec(select(SysUser).where(SysUser.id.in_(eligible), SysUser.org_id == org_id,
        SysUser.is_active.is_(True), SysUser.deleted_at.is_(None)).order_by(SysUser.display_name, SysUser.id))).all()


async def review_for_record(session, record_id):
    return (await session.exec(select(Review).where(Review.record_id == record_id)
        .with_for_update().execution_options(populate_existing=True))).first()


async def registration_basis(session, record_ids):
    histories = (await session.exec(select(History).where(History.record_id.in_(record_ids))
        .order_by(History.created_at.desc(), History.id.desc()))).all()
    grouped = {record_id: [] for record_id in record_ids}
    for row in histories:
        grouped[row.record_id].append(row)
    reviews = (await session.exec(select(Review).where(Review.record_id.in_(record_ids))
        .with_for_update().execution_options(populate_existing=True))).all()
    return grouped, {row.record_id: row for row in reviews}


async def assignable_user(session, user_id, org_id):
    assignee = (await session.exec(select(SysUser).where(SysUser.id == user_id,
        SysUser.org_id == org_id, SysUser.is_active.is_(True), SysUser.deleted_at.is_(None)))).first()
    if assignee is None:
        raise AppException("负责人必须是本组织的有效用户", status_code=422)
    if not await can_receive(session, assignee.id):
        raise AppException("负责人须拥有考勤入口、查询和处理核验权限，并配置组织或关联数据范围", status_code=422)
    return assignee


async def save_review(session, review, *, flush=False):
    session.add(review)
    if flush:
        await session.flush()


def review_statement(user, params, permission=LIST):
    stmt = attendance.record_statement(user, params, permission, scope_on_record=False).join(Review, Review.record_id == EduAttendanceRecord.id).where(
        Review.org_id == EduAttendanceRecord.org_id,
        Review.class_id == EduAttendanceSession.class_id,
        *scoped_conditions(Review, user, permission),
    ).add_columns(Review)
    if params.review_status_code:
        stmt = stmt.where(Review.status_code == params.review_status_code)
    if params.only_mine:
        stmt = stmt.where(Review.assignee_user_id == user.user_id)
        if params.review_status_code is None:
            stmt = stmt.where(Review.status_code != "closed")
    if params.only_overdue:
        stmt = stmt.where(Review.status_code != "closed", Review.due_at < utc_now())
    if params.only_unassigned:
        stmt = stmt.where(Review.assignee_user_id.is_(None), Review.status_code != "closed")
    if params.review_id:
        stmt = stmt.where(Review.id == params.review_id)
    return stmt


def review_item(review, names):
    return {
        "review_id": str(review.id), "record_id": str(review.record_id),
        "review_status_code": review.status_code, "issue_code": review.issue_code,
        "assignee_user_id": str(review.assignee_user_id) if review.assignee_user_id else None,
        "assignee_name": names.get(review.assignee_user_id), "due_at": format_display_datetime(review.due_at),
        "is_overdue": review.status_code != "closed" and review.due_at < utc_now(),
        "version_no": review.version_no, "conclusion_code": review.conclusion_code,
        "student_location": review.student_location, "is_location_confirmed": review.is_location_confirmed,
        "needs_parent_contact": review.needs_parent_contact, "contact_result": review.contact_result,
        "is_parent_contact_completed": review.is_parent_contact_completed,
        "close_note": review.close_note,
        "closed_at": format_display_datetime(review.closed_at) if review.closed_at else None,
    }


async def list_reviews(session, user, params):
    stmt = review_statement(user, params)
    subset = stmt.with_only_columns(Review.id.label("review_id"), Review.status_code.label("review_state"),
        Review.due_at.label("review_due_at"), EduAttendanceRecord.student_id.label("review_student_id")).subquery()
    counts = (await session.exec(select(
        func.count(), func.count().filter(subset.c.review_state != "closed"),
        func.count().filter((subset.c.review_state != "closed") & (subset.c.review_due_at < utc_now())),
        func.count().filter(subset.c.review_state == "closed"), func.count(func.distinct(subset.c.review_student_id)),
    ).select_from(subset))).one()
    total, pending, overdue, closed, students = counts
    pairs = (await session.exec(stmt.order_by(Review.created_at.desc(), Review.id)
        .offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
    ids = {row[-1].assignee_user_id for row in pairs} | {row[0].updated_by or row[0].created_by for row in pairs}
    names = await attendance.actors(session, ids - {None})
    return {"items": [{**attendance.record_item(*row[:-1], names), **review_item(row[-1], names)} for row in pairs],
        "total": total, "page": params.page, "page_size": params.page_size,
        "summary": {"pending_count": pending, "overdue_count": overdue, "closed_count": closed, "student_count": students}}


async def options(session, user):
    classes = (await session.exec(select(EduClass).where(*scoped_conditions(EduClass, user, LIST))
        .order_by(EduClass.class_name, EduClass.id))).all()
    result = {"classes": [{"value": str(row.id), "label": row.class_name} for row in classes]}
    for key, dictionary in {
        "statuses": "edu_attendance_review_status", "issues": "edu_attendance_review_issue",
        "conclusions": "edu_attendance_review_conclusion", "sources": "edu_attendance_record_source",
        "actions": "edu_attendance_review_action", "attendance_statuses": "edu_attendance_status",
    }.items():
        result[key] = await attendance.dictionaries(session, dictionary)
    return result


async def get_review(session, review_id, user, permission=LIST, *, lock=False):
    from .attendance_review_schemas import ReviewQuery

    # 先限制访问，再按与考勤写入相同的顺序锁班级，避免审批、登记、核验形成反向锁。
    pair = (await session.exec(review_statement(user, ReviewQuery(review_id=review_id), permission))).first()
    if pair is None:
        raise AppException("核验任务不存在或无权操作", status_code=404)
    if lock:
        await session.exec(select(EduClass.id).where(EduClass.id == pair[-1].class_id).with_for_update())
        await session.refresh(pair[0])
        await session.refresh(pair[1])
        await session.refresh(pair[-1], with_for_update=True)
        # 等锁期间可能已经被转派，取得锁后必须按最新负责人再次检查范围。
        pair = (await session.exec(review_statement(user, ReviewQuery(review_id=review_id), permission)
            .execution_options(populate_existing=True))).first()
        if pair is None:
            raise AppException("核验任务已变更或已无权操作，请刷新", status_code=404)
    return pair


async def family_evidence(session, record):
    """只读取已获核验权限的该条考勤通知及回执计数，不返回其他收件人信息。"""
    notification_ids = select(NtfNotification.id).where(
        NtfNotification.business_type_code == "edu_att_record",
        NtfNotification.business_id == record.id, NtfNotification.org_id == record.org_id,
    )
    recipients = (await session.exec(select(NtfRecipient).where(NtfRecipient.notification_id.in_(notification_ids)))).all()
    contacts = (await session.exec(select(EduFamilyContact).where(
        EduFamilyContact.notification_id.in_(notification_ids), EduFamilyContact.org_id == record.org_id,
        EduFamilyContact.deleted_at.is_(None),
    ).order_by(EduFamilyContact.created_at))).all()
    return {"recipient_count": len(recipients), "confirmed_count": sum(row.confirmed_at is not None for row in recipients),
        "contact_tasks": [{"id": str(row.id), "status_code": row.status_code, "reason_code": row.reason_code,
            "result_note": row.result_note} for row in contacts]}


async def detail(session, review_id, user):
    pair = await get_review(session, review_id, user)
    record, parent, _, _, _, _, review = pair
    histories, _ = await evidence(session, record.id)
    logs = (await session.exec(select(ReviewLog).where(ReviewLog.review_id == review.id)
        .order_by(ReviewLog.version_no))).all()
    names = await attendance.actors(session,
        ({row.created_by for row in [*histories, *logs]} | {review.assignee_user_id, record.updated_by}) - {None})
    # 请假仅按当前核验对象和同组织查询，不扩展到其他学生或全校请假数据。
    from app.modules.student_leave.models import EduLeaveRequest

    leaves = (await session.exec(select(EduLeaveRequest).where(
        EduLeaveRequest.student_id == record.student_id, EduLeaveRequest.org_id == record.org_id,
        EduLeaveRequest.from_at <= attendance.event_time(parent),
        EduLeaveRequest.to_at > attendance.event_time(parent),
    ).order_by(EduLeaveRequest.from_at.desc()))).all()
    from .attendance_review_schemas import ReviewQuery

    capabilities = {}
    for key, permission in {"can_handle": HANDLE, "can_assign": ASSIGN, "can_reopen": REOPEN}.items():
        capabilities[key] = has_permission(user, permission) and (await session.exec(
            review_statement(user, ReviewQuery(review_id=review_id), permission).limit(1))).first() is not None
    capabilities["can_handle"] = capabilities["can_handle"] and review.assignee_user_id == user.user_id
    assignees = []
    if capabilities["can_assign"]:
        assignees = await eligible_assignees(session, review.org_id)
    return {
        **attendance.record_item(*pair[:-1], names), **review_item(review, names),
        **capabilities,
        "histories": [{"id": str(row.id), "source_code": row.source_code,
            "attendance_status_code": row.attendance_status_code, "remark": row.remark,
            "actor_name": names.get(row.created_by), "created_at": format_display_datetime(row.created_at)} for row in histories],
        "logs": [{"action_code": row.action_code, "status_code": row.status_code, "note": row.note,
            "actor_name": names.get(row.created_by) or "系统", "created_at": format_display_datetime(row.created_at)} for row in logs],
        "leaves": [{"id": str(row.id), "status_code": row.status_code, "request_no": row.request_no,
            "from_at": format_display_datetime(row.from_at), "to_at": format_display_datetime(row.to_at),
            "returned_at": format_display_datetime(row.returned_at) if row.returned_at else None} for row in leaves],
        "family": await family_evidence(session, record),
        "assignees": [{"value": str(row.id), "label": row.display_name} for row in assignees],
    }


async def notification_candidates(session):
    return (await session.exec(select(Review).where(Review.status_code != "closed",
        or_(Review.is_notification_pending.is_(True), (Review.due_at < utc_now()) & Review.reminded_at.is_(None)))
        .order_by(Review.due_at, Review.id).limit(100).with_for_update(skip_locked=True))).all()


async def mark_notified(session, review, *, overdue):
    if overdue:
        review.reminded_at = utc_now()
    else:
        review.is_notification_pending = False
    session.add(review)


async def missing_records(session, after_id=None, limit=100):
    stmt = select(EduAttendanceRecord, EduAttendanceSession).join(EduAttendanceSession,
        EduAttendanceSession.id == EduAttendanceRecord.session_id).outerjoin(Review, Review.record_id == EduAttendanceRecord.id).where(
        Review.id.is_(None), EduAttendanceRecord.org_id == EduAttendanceSession.org_id,
        # 上线补偿只覆盖当日，避免自动把往年历史异常全部变成新待办。
        EduAttendanceSession.session_date == local_now().date(),
        EduAttendanceRecord.attendance_status_code.in_(ABNORMAL_CODES),
        func.coalesce(EduAttendanceSession.flex_form["status"].as_string(), "confirmed") == "confirmed",
    )
    if after_id:
        stmt = stmt.where(EduAttendanceRecord.id > after_id)
    return (await session.exec(stmt.order_by(EduAttendanceRecord.id).limit(limit))).all()


async def lock_missing_record(session, record, parent):
    await session.exec(select(EduClass.id).where(EduClass.id == parent.class_id).with_for_update())
    await session.refresh(record)
    await session.refresh(parent)
