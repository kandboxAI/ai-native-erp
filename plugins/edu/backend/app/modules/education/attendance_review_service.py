"""缺勤核验事务及通知编排，通知沿用通知中心的幂等投递能力。"""

from datetime import timedelta

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.notification_center.service import notify

from . import attendance_review_repository as repository
from .attendance_review_models import EduAttendanceReview as Review
from .attendance_review_rules import ABNORMAL_CODES, has_conflict, issue_of, validate_close


def require(user, permission):
    if not repository.has_permission(user, permission):
        raise AppException(f"缺少权限：{permission}", status_code=403)


async def sync_record(session, record, parent, actor=None, *, known_evidence=None, known_review=None, review_loaded=False):
    """与考勤/审批共用事务，只按已确认的事实建单，重算不重复建单。"""
    if repository.attendance.session_status(parent) != "confirmed":
        return
    rows, conflicting = known_evidence if known_evidence is not None else await repository.evidence(session, record.id)
    latest_id = rows[0].id if rows else None
    issue = issue_of(record.attendance_status_code, conflicting)
    review = known_review if review_loaded else await repository.review_for_record(session, record.id)
    if review is None:
        if issue is None:
            return
        assignee = await repository.head_assignee(session, parent.class_id, record.org_id)
        review = Review(org_id=record.org_id, record_id=record.id, class_id=parent.class_id,
            assignee_user_id=assignee, issue_code=issue,
            attendance_status_snapshot=record.attendance_status_code, source_history_id=latest_id,
            due_at=utc_now() + timedelta(hours=2), created_by=actor, updated_by=actor)
        await repository.save_review(session, review, flush=True)
        repository.append_log(session, review, "created", "已确认考勤生成核验任务" + ("，待学生科分派" if assignee is None else "，已分派班主任"), actor)
        return
    changed = (review.attendance_status_snapshot != record.attendance_status_code
        or review.source_history_id != latest_id or (issue is not None and review.issue_code != issue))
    if not changed:
        return
    review.attendance_status_snapshot, review.source_history_id = record.attendance_status_code, latest_id
    repository.touch(review, actor)
    if issue is None and review.status_code == "open":
        # 仅未开始人工核实的任务可以自动关闭；已跟进任务仍交给负责人确认。
        review.status_code, review.conclusion_code = "closed", "source_resolved"
        review.close_note = "已审批请假覆盖或考勤修正，原异常已消除"
        review.closed_at, review.closed_by = utc_now(), None
        review.is_notification_pending = False
        action, note = "auto_closed", review.close_note
    elif issue is not None and review.status_code == "closed":
        review.status_code, review.issue_code = "open", issue
        review.conclusion_code, review.close_note = None, None
        review.closed_at, review.closed_by = None, None
        review.is_location_confirmed, review.student_location = False, None
        review.contact_result = None
        review.is_parent_contact_completed = False
        review.due_at, review.reminded_at = utc_now() + timedelta(hours=2), None
        review.is_notification_pending = True
        action, note = "reopened", "考勤或登记依据变化，重新核实"
    else:
        if issue is not None:
            review.issue_code = issue
        action, note = "source_changed", "考勤或登记依据变化，请结合最新请假与登记复核"
    await repository.save_review(session, review)
    repository.append_log(session, review, action, note, actor)


async def sync_registrations(session, parent, registrations, actor):
    """批量核对全班；调用方已按既有点名流程持有班级锁。"""
    ids = [record.id for record, _ in registrations]
    grouped, by_record = await repository.registration_basis(session, ids)
    for record, _ in registrations:
        rows = grouped[record.id]
        await sync_record(session, record, parent, actor, known_evidence=(rows, has_conflict(rows)),
            known_review=by_record.get(record.id), review_loaded=True)


async def apply_action(session, review_id, user, item):
    permission = {"assign": repository.ASSIGN, "reopen": repository.REOPEN}.get(item.action, repository.HANDLE)
    record, parent, _, _, _, _, review = await repository.get_review(session, review_id, user, permission, lock=True)
    if review.version_no != item.expected_version_no:
        raise AppException("核验任务已被其他人更新，请刷新后重试", status_code=409)
    if item.action != "reopen" and review.status_code == "closed":
        raise AppException("任务已关闭，请先重开再处理", status_code=409)
    if item.action == "reopen":
        if review.status_code != "closed":
            raise AppException("只有已关闭任务可以重开", status_code=409)
        review.status_code, review.conclusion_code, review.close_note = "open", None, None
        review.closed_at, review.closed_by = None, None
        review.is_location_confirmed, review.student_location, review.contact_result = False, None, None
        review.is_parent_contact_completed = False
        review.due_at, review.reminded_at = utc_now() + timedelta(hours=2), None
        review.is_notification_pending = True
    elif item.action == "assign":
        assignee = await repository.assignable_user(session, item.assignee_user_id, review.org_id)
        review.assignee_user_id = assignee.id
        review.is_notification_pending, review.reminded_at = True, None
    else:
        if review.assignee_user_id != user.user_id:
            raise AppException("请由当前负责人核实；需要接手时先转派任务", status_code=403)
        if item.student_location is not None:
            review.student_location = item.student_location
        review.is_location_confirmed = item.is_location_confirmed
        if item.needs_parent_contact is not None:
            review.needs_parent_contact = item.needs_parent_contact
        if item.action == "contact":
            review.contact_result = item.contact_result
            review.is_parent_contact_completed = item.is_parent_contact_completed
        review.status_code = "processing"
        if item.action == "close":
            # 既有联系任务、家长回执在详情展示，本轮核实仍须由负责人明确记录联系结果。
            validate_close(review, record, item)
            review.status_code, review.conclusion_code = "closed", item.conclusion_code
            review.close_note, review.closed_at, review.closed_by = item.note, utc_now(), user.user_id
            review.is_notification_pending = False
    repository.touch(review, user.user_id)
    await repository.save_review(session, review)
    pieces = [item.note]
    if item.student_location:
        pieces.append(f"学生去向：{item.student_location}；已核实安全：{'是' if item.is_location_confirmed else '否'}")
    if item.action == "contact":
        pieces.append(f"联系结果：{item.contact_result}")
        pieces.append(f"已完成家长沟通：{'是' if item.is_parent_contact_completed else '否'}")
    if item.needs_parent_contact is not None:
        pieces.append(f"要求联系家长：{'是' if item.needs_parent_contact else '否'}")
    if item.conclusion_code:
        conclusions = {row["value"]: row["label"] for row in await repository.attendance.dictionaries(session, "edu_attendance_review_conclusion")}
        pieces.append(f"结论：{conclusions.get(item.conclusion_code, '已处理')}")
    repository.append_log(session, review, item.action, "；".join(pieces), user.user_id)
    await session.flush()
    return {"review_id": str(review.id), "version_no": review.version_no}


async def send_pending_notifications(session):
    for review in await repository.notification_candidates(session):
        overdue = not review.is_notification_pending
        scene_key = "attendance.review_unassigned" if review.assignee_user_id is None else "attendance.unexcused_staff"
        event_key = f"attendance.review:{review.id}:{review.version_no}:{'overdue' if overdue else 'assigned'}"
        result = await notify(
            session, scene_key=scene_key,
            recipients=[review.assignee_user_id] if review.assignee_user_id else [],
            actors={"homeroom_teacher": [review.assignee_user_id]} if review.assignee_user_id else {},
            org_id=review.org_id, business_type_code="edu_att_review", business_id=review.id,
            event_key=event_key, source_module_code="student_affairs",
            redirect_url=f"/pages/attendance/index?review_id={review.id}",
            payload={"title": "缺勤核验已超期" if overdue else "缺勤待核实",
                "content": "有学生考勤异常需要核实，请查看核验详情并记录处理结果。" if review.assignee_user_id else "缺勤核验未找到有效班主任账号，请学生科分派负责人。"},
        )
        if result.created or result.skipped_reason == "duplicate_event":
            await repository.mark_notified(session, review, overdue=overdue)


class AttendanceReviewService:
    async def notify_parent(self, review_id, user):
        require(user, repository.HANDLE)
        async with get_session_context() as session:
            record, parent, _, _, _, _, review = await repository.get_review(session, review_id, user, repository.HANDLE, lock=True)
            if review.assignee_user_id != user.user_id or review.status_code == "closed":
                raise AppException("只有未关闭核验任务的负责人可以通知家长", status_code=403)
            if record.attendance_status_code not in ABNORMAL_CODES:
                raise AppException("当前考勤没有缺勤、迟到或早退，无需发送异常通知", status_code=409)
            data = await repository.attendance.notify_parent_record(session, record, parent, user.user_id)
            await session.commit()
            return data

    async def options(self, user):
        require(user, repository.LIST)
        async with get_session_context() as session:
            return await repository.options(session, user)

    async def list(self, user, params):
        require(user, repository.LIST)
        async with get_session_context() as session:
            return await repository.list_reviews(session, user, params)

    async def detail(self, review_id, user):
        require(user, repository.LIST)
        async with get_session_context() as session:
            return await repository.detail(session, review_id, user)

    async def act(self, review_id, user, item):
        permission = {"assign": repository.ASSIGN, "reopen": repository.REOPEN}.get(item.action, repository.HANDLE)
        require(user, permission)
        async with get_session_context() as session:
            data = await apply_action(session, review_id, user, item)
            await session.commit()
            return data


async def reconcile_attendance_reviews():
    """框架按已启用 EDU 的租户调度；存量分批补齐，每批独立提交，失败可重试。"""
    after_id = None
    while True:
        async with get_session_context() as session:
            pairs = await repository.missing_records(session, after_id)
            if not pairs:
                break
            # 班级锁与点名、请假同步同序；每批按班级排序，避免并发死锁。
            for record, parent in sorted(pairs, key=lambda pair: (str(pair[1].class_id), str(pair[0].id))):
                await repository.lock_missing_record(session, record, parent)
                await repository.seed_history(session, record)
                await sync_record(session, record, parent)
            after_id = max(record.id for record, _ in pairs)
            await session.commit()
    async with get_session_context() as session:
        await send_pending_notifications(session)
        await session.commit()


attendance_review_service = AttendanceReviewService()
