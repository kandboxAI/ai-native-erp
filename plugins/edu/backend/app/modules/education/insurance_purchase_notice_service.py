from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now, to_local_datetime
from app.modules.notification_center.service import notify

from . import insurance_purchase_notice_repository as repository
from .family_notice import guardian_user_ids
from .insurance_policy_models import EduInsurancePurchaseNotice
from .insurance_policy_schemas import INSURANCE_TYPES
from .notification_family_scenes import INSURANCE_PURCHASE_NOTICE_SCENE

MANAGE = "student_insurance_notice:manage"
MOBILE = "student_insurance:mobile"
STATEMENT_KEY = "guardian_insurance_waiver_v1"
STATEMENT = "我作为该学生的监护人，确认自愿不购买所选年度的该项保险。"


def notice_summary(notice, class_name):
    return {
        "id": notice.id, "insurance_year": notice.insurance_year,
        "insurance_type_name": INSURANCE_TYPES[notice.insurance_type_code],
        "class_name": class_name, "closes_at": format_display_datetime(notice.closes_at),
        "purchase_instructions": notice.purchase_instructions,
        "is_open": to_local_datetime(notice.closes_at) > local_now(),
    }


async def options(session, user):
    return [{"id": class_id, "class_name": class_name, "org_name": org_name}
            for class_id, _, class_name, org_name in await repository.classes(session, user, MANAGE)]


async def publish(session, user, body):
    closes_at = to_local_datetime(body.closes_at)
    if closes_at <= local_now():
        raise AppException("截止时间必须晚于当前时间", status_code=422)
    classes = await repository.classes(session, user, MANAGE, class_ids=body.class_ids)
    if len(classes) != len(body.class_ids):
        raise AppException("部分班级不存在或无权发布通知，请重新选择", status_code=404)
    already_published = await repository.published_class_ids(
        session, body.class_ids, body.insurance_year, body.insurance_type_code,
    )
    students_by_class = await repository.class_students(session, body.class_ids - already_published)
    notice_ids = []
    covered_students = set()
    notification_count = empty_class_count = 0
    for class_id, org_id, class_name, _ in classes:
        if class_id in already_published:
            continue
        student_ids = students_by_class.get(class_id)
        if not student_ids:
            empty_class_count += 1
            continue
        notice = EduInsurancePurchaseNotice(
            org_id=org_id, class_id=class_id, insurance_year=body.insurance_year,
            insurance_type_code=body.insurance_type_code, closes_at=closes_at,
            purchase_instructions=body.purchase_instructions, created_by=user.user_id,
        )
        try:
            await repository.insert_notice(session, notice, student_ids, user.user_id)
        except IntegrityError as exc:
            await session.rollback()
            raise AppException("班级通知发布冲突，请刷新后重试", status_code=409) from exc
        notice_ids.append(notice.id)
        covered_students.update(student_ids)
        notification_count += await _notify_class(session, notice, class_name, student_ids, user.user_id)
    await session.commit()
    return {
        "notice_ids": notice_ids, "published_class_count": len(notice_ids),
        "student_count": len(covered_students), "notification_count": notification_count,
        "already_published_class_count": len(already_published), "empty_class_count": empty_class_count,
    }


async def _notify_class(session, notice, class_name, student_ids, actor):
    recipients = await guardian_user_ids(session, student_ids)
    delivery = await notify(
        session, scene_key=INSURANCE_PURCHASE_NOTICE_SCENE, recipients=recipients, recipient_limit=recipients,
        org_id=notice.org_id, business_type_code=notice.__tablename__, business_id=notice.id,
        event_key=f"{INSURANCE_PURCHASE_NOTICE_SCENE}:{notice.id}",
        redirect_url=f"/pages/insurance-purchase-notice/index?notice_id={notice.id}",
        source_module_code="student_affairs", created_by=actor,
        payload={
            "title": "保险购买通知",
            "content": (
                f"{class_name} · {notice.insurance_year} 年 · "
                f"{INSURANCE_TYPES[notice.insurance_type_code]}\n{notice.purchase_instructions}\n"
                f"如确认不购买，请在{format_display_datetime(notice.closes_at)}前打开通知提交。"
            ),
        },
    )
    return delivery.recipient_count


async def list_notices(session, user, page, page_size):
    rows, total = await repository.list_notices(session, user, MANAGE, page, page_size)
    return {"list": [notice_summary(notice, name) for notice, name in rows], "total": total}


async def results(session, user, notice_id, page, page_size):
    row = await repository.notice_detail(session, notice_id, user, MANAGE)
    if row is None:
        raise AppException("通知不存在或无权查看", status_code=404)
    notice, class_name = row
    rows, total = await repository.notice_students(session, notice, page=page, page_size=page_size)
    return {"total": total, "list": [
        {"student_id": target.student_id, "student_no": student_no, "student_name": name,
         "guardian_name": target.guardian_name_snapshot,
         "confirmed_at": format_display_datetime(target.confirmed_at), "statement": target.statement_snapshot}
        for target, student_no, name in rows
    ]}


async def family_notice(session, user, notice_id):
    rows = await repository.list_family_targets(session, user, MOBILE, notice_id)
    if not rows:
        raise AppException("通知不存在或无权查看", status_code=404)
    _, notice, class_name, _, _ = rows[0]
    summary = notice_summary(notice, class_name)
    return {
        "notice": summary, "statement_key": STATEMENT_KEY, "statement": STATEMENT,
        "students": [
            {"target_id": target.id, "student_name": name,
             "is_declined": target.confirmed_at is not None,
             "can_decline": summary["is_open"] and target.confirmed_at is None}
            for target, _, _, name, _ in rows
        ],
    }


async def confirm_waiver(session, user, target_id, body):
    row = await repository.target_for_confirmation(session, user, MOBILE, target_id)
    if row is None or row.guardian_id is None:
        raise AppException("仅当前有效监护人可确认该学生不购买", status_code=403)
    target, notice, _, _, guardian_id = row
    if target.confirmed_at is not None:
        return {"confirmed": True}
    now = local_now()
    if to_local_datetime(notice.closes_at) <= now:
        raise AppException("该通知的确认截止时间已过", status_code=409)
    if body.statement_key != STATEMENT_KEY:
        raise AppException("声明已更新，请重新打开通知", status_code=409)
    name = await repository.guardian_name(session, user.party_id)
    if not name:
        raise AppException("当前监护人信息不完整", status_code=403)
    await repository.record_waiver(
        session, target, guardian_id=guardian_id, name=name, statement=STATEMENT, now=now, actor=user.user_id,
    )
    await session.commit()
    return {"confirmed": True}

