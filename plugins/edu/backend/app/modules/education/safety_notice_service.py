"""校方认可安排后自动下发；AI只生成公共提醒，不接触人员和学校自由文本。"""
import json
import logging
import re
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx

from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_date_end, local_date_start
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.notification_center.service import notify, supplement_notification, retry_failed_notification
from app.modules.user_profile.public import user_display_names

from . import safety_home_checkins as checkins, safety_notice_repository as repo
from .safety_notice_models import EduHoliday as Holiday, EduSafetyNoticeBatch as Batch
from .safety_notice_schemas import HolidayInput, SafetyTemplateInput
from .safety_notice_content import PERIODIC_MODES, holiday_dates, next_periodic, render
from .student_portrait_llm import portrait_client_config, portrait_request_options

logger = logging.getLogger(__name__)
SCENE = "education.holiday.safety"
ERROR_SCENE = "education.holiday.safety_exception"


PLAN_FIELDS = ("title_template", "school_duty_phone", "publisher_name", "notice_kind_key", "send_mode_key", "holiday_start_date", "holiday_end_date", "return_date",
    "schedule_start_date", "schedule_end_date", "send_weekday", "send_month_day", "send_time", "holiday_start_offset", "holiday_end_offset",
    "return_offset", "can_receive_student", "can_receive_guardian", "is_home_checkin_required")


def holiday_item(row, class_ids, batches=()):
    zone = ZoneInfo(row.school_timezone)
    return {"id": row.id, "org_id": row.org_id, "holiday_name": row.holiday_name,
        **{key: getattr(row, key, None) for key in PLAN_FIELDS},
        "school_timezone": row.school_timezone, "notify_at": row.notify_at.astimezone(zone).isoformat(),
        "version_no": row.version_no, "class_ids": class_ids, "is_active": row.is_active,
        "safety_content": row.safety_content,
        "batches": [{"id": b.id, "version_no": b.version_no, "class_name": b.class_name_snapshot,
                     "notification_id": b.notification_id, "error_note": b.error_note,
                     "has_home_checkin": bool(has_home_checkin)} for b, has_home_checkin in batches]}


def target_fields(student_ids, guardian_student_ids):
    return {"student_target_ids": student_ids, "guardian_student_target_ids": guardian_student_ids}


async def validate_targets(session, payload):
    selected = set(payload.student_target_ids or ()) | set(payload.guardian_student_target_ids or ())
    if selected:
        day = utc_now().astimezone(ZoneInfo(payload.school_timezone)).date()
        students = await repo.target_students(session, payload.org_id, payload.class_ids, day)
        if not selected.issubset({student[1] for student in students}):
            raise AppException("指定学生已不在所选班级，请调整收件名单", 403)


def filter_audience(audience, row, student_ids, guardian_student_ids):
    student_ids = None if student_ids is None else set(student_ids)
    guardian_student_ids = None if guardian_student_ids is None else set(guardian_student_ids)
    return [
        person for person in audience
        if (
            row.can_receive_guardian and (guardian_student_ids is None or person["student_id"] in guardian_student_ids)
            if person["is_guardian"] else
            row.can_receive_student and (student_ids is None or person["student_id"] in student_ids)
        )
    ]


async def list_holidays(
    session, user, org_id, page, page_size, status="all", *,
    class_id=None, created_from=None, created_to=None,
):
    ensure_org_access(user, org_id, repo.scope_permission(user))
    if created_from and created_to and created_from > created_to:
        raise AppException("创建起始日期不能晚于结束日期")
    # 按北京时间筛选，结束日期包含当天。
    created_after = local_date_start(created_from) if created_from else None
    created_before = local_date_end(created_to) if created_to else None
    rows, total = await repo.page(
        session, user, org_id, page, page_size, status,
        class_id=class_id, created_after=created_after, created_before=created_before,
    )
    items = [holiday_item(row, [c.id for c in await repo.holiday_classes(session, row, user)], await repo.batches(session, row.id, user)) for row in rows]
    creator_names = await user_display_names(session, {row.created_by for row in rows if row.created_by})
    for row, item in zip(rows, items):
        item["created_by_name"] = creator_names.get(row.created_by)
        item["created_at"] = format_display_datetime(row.created_at)
        if row.notice_kind_key != "general":
            start, end, _ = holiday_dates(row)
            item["holiday_date_range"] = (start, end)
        item["can_edit"] = await repo.can_edit(session, row, user)
        if item["can_edit"]:
            item.update(target_fields(*await repo.targets(session, row)))
    templates = [item.model_dump(include={"template_key", "template_name", "title_template", "standard_content"})
                 for item in await repo.templates(session, org_id)]
    return {"items": items, "total": total, "templates": templates}



async def save_template(session, payload: SafetyTemplateInput, user):
    ensure_org_access(user, payload.org_id, repo.MANAGE)
    if payload.org_id not in {o["value"] for o in (await repo.options(session, user))["orgs"]}:
        raise AppException("无权维护该组织模板", 403)
    await repo.save_template(session, payload, user)
    return {"saved": True}


async def delete_template(session, org_id, template_key, user):
    ensure_org_access(user, org_id, repo.MANAGE)
    row = await repo.template(session, org_id, template_key, user)
    if row is None:
        raise AppException("模板不存在或不在授权范围内", 404)
    # 通知保存的是复制的正文，删除模板不影响已有草稿、计划及已发通知。
    await repo.delete_template(session, row)
    return {"deleted": True}


def plan_time(payload, now):
    if payload.send_mode_key == "once":
        return payload.notify_at
    if payload.send_mode_key in PERIODIC_MODES:
        planned = next_periodic(payload, now)
        if planned is None:
            raise AppException("生效日期范围内没有可发送的时间")
        return planned
    return now


async def save_holiday(session, payload: HolidayInput, user):
    ensure_org_access(user, payload.org_id, repo.scope_permission(user))
    await repo.validate_classes(session, payload, user)
    await validate_targets(session, payload)
    if payload.is_active and not (payload.safety_content or "").strip():
        raise AppException("启用发送计划前请填写通知正文")
    row = await repo.holiday(session, payload.id, user, lock=True) if payload.id else None
    if payload.id and row is None:
        raise AppException("通知不存在或不在授权范围内", 404)
    if row is not None:
        await repo.ensure_editable(session, row, user)
        if row.org_id != payload.org_id:
            raise AppException("不能变更通知所属组织")
    now = utc_now()
    fields = payload.model_dump(exclude={"id", "class_ids", "notify_at", "student_target_ids", "guardian_student_target_ids"})
    selections = (payload.student_target_ids, payload.guardian_student_target_ids)
    targets_changed = selections != (await repo.targets(session, row) if row else (None, None))
    old_classes = {c.id for c in await repo.holiday_classes(session, row)} if row else set()
    changed = row is None or targets_changed or any(getattr(row, key, value) != value for key, value in fields.items() if key != "is_active") or old_classes != set(payload.class_ids)
    planned = plan_time(payload, now) if changed or row is None else row.notify_at
    if payload.send_mode_key == "once":
        changed = changed or row is None or row.notify_at != payload.notify_at
        planned = payload.notify_at
        if payload.is_active and planned <= now:
            raise AppException("定时发送时间必须晚于当前时间")
    if row is None:
        row = Holiday(**fields, notify_at=planned, created_by=user.user_id)
    else:
        if changed:
            row.version_no += 1
        for key, value in fields.items():
            setattr(row, key, value)
    row.notify_at = planned
    # 编辑只保存草稿，发送和启用计划使用独立动作。
    row.is_active = False
    if row.safety_content:
        render(row)
    row.updated_by, row.updated_at = user.user_id, now
    await repo.save(session, row)
    await repo.set_classes(session, row, payload.class_ids, user.user_id)
    if targets_changed:
        await repo.set_targets(session, row, *selections, user.user_id)
    return {**holiday_item(row, payload.class_ids, await repo.batches(session, row.id)), **target_fields(*selections)}


async def delete_notice(session, holiday_id, user):
    row = await repo.holiday(session, holiday_id, user, lock=True)
    if row is None:
        raise AppException("通知不存在或不在授权范围内", 404)
    await repo.ensure_editable(session, row, user)
    row.is_active = False
    row.deleted_at, row.deleted_by = utc_now(), user.user_id
    row.updated_at, row.updated_by = row.deleted_at, user.user_id
    await repo.save(session, row)
    return {"deleted": True}


async def set_active(session, holiday_id, active, user):
    row = await repo.holiday(session, holiday_id, user, lock=True)
    if row is None:
        raise AppException("通知不存在或不在授权范围内", 404)
    await repo.ensure_editable(session, row, user)
    if active:
        await prepare_content(row)
        if row.send_mode_key == "immediate":
            raise AppException("立即发送通知请使用确认发送")
        if row.send_mode_key in PERIODIC_MODES and row.notify_at < utc_now():
            planned = next_periodic(row, utc_now())
            if planned is None:
                raise AppException("周期发送计划已结束")
            row.notify_at = planned
            row.version_no += 1
        elif row.send_mode_key == "once" and row.notify_at <= utc_now():
            raise AppException("定时发送时间已过，请重新设置")
        render(row)
    row.is_active = active
    row.updated_by, row.updated_at = user.user_id, utc_now()
    await repo.save(session, row)
    return holiday_item(row, [c.id for c in await repo.holiday_classes(session, row, user)], await repo.batches(session, row.id, user))


async def generate_safety_content(row, requirements):
    if not requirements.strip():
        raise AppException("请填写生成要求")
    key, base, model, timeout = portrait_client_config()
    general = row.notice_kind_key == "general"
    start, end = row.holiday_start_date, row.holiday_end_date
    facts = {} if general else {"month": start.month if start else utc_now().month,
             "holiday_days": max(1, (end - start).days + 1) if start and end else 1}
    prompt = "根据用户描述为学校学生与家长撰写通知正文。只使用描述中明确提供的事实，不编造日期、时间、地点、学校规定或联系方式；缺失的信息省略或提示待补充。提供月份和假期天数时，可结合描述补充安全提醒。不要标题，不输出姓名或联系方式。只返回JSON对象，唯一字段safety_content为不超过一千字的正文。"
    from app.modules.llm_gateway.privacy import redact_messages
    messages, _ = redact_messages([{"role": "user", "content": requirements}])
    facts["requirements"] = messages[0]["content"]
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, json={
            "model": model, **portrait_request_options(model), "temperature": 0.2,
            "response_format": {"type": "json_object"}, "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(facts, ensure_ascii=False)},
            ],
        })
    response.raise_for_status()
    try:
        content = json.loads(response.json()["choices"][0]["message"]["content"])["safety_content"]
        if not isinstance(content, str) or not content.strip() or len(content) > 1000 or re.search(r"\d{7,}|https?://", content):
            raise ValueError()
    except (ValueError, KeyError, IndexError, TypeError):
        raise AppException("AI生成内容格式无效", 502) from None
    return content.strip()


async def prepare_content(row):
    if (row.safety_content or "").strip():
        return
    raise AppException("请填写通知正文，或点击AI生成并填写生成要求")


async def preview_draft(session, payload, user):
    ensure_org_access(user, payload.org_id, repo.scope_permission(user))
    await repo.validate_classes(session, payload, user)
    await validate_targets(session, payload)
    if payload.id:
        existing = await repo.holiday(session, payload.id, user)
        if existing is None:
            raise AppException("通知不存在或不在授权范围内", 404)
        await repo.ensure_editable(session, existing, user)
    row = SimpleNamespace(**payload.model_dump(exclude={"notify_at"}), notify_at=plan_time(payload, utc_now()))
    await prepare_content(row)
    options = await repo.options(session, user)
    previews = []
    counts = {"account_count": 0, "no_account_count": 0}
    if row.is_home_checkin_required:
        counts.update(checkin_count=0, checkin_account_count=0)
    accounts = set()
    for item in options["classes"]:
        if item["value"] not in payload.class_ids:
            continue
        klass = SimpleNamespace(id=item["value"], org_id=payload.org_id, class_name=item["label"])
        day = utc_now().astimezone(ZoneInfo(row.school_timezone)).date()
        contacts = await repo.head_contacts(session, klass, day) if row.notice_kind_key != "general" else []
        title, body = render(row, contacts)
        previews.append({"class_name": klass.class_name, "title": title, "content": body, "error": None})
        audience = filter_audience(await repo.current_audience(session, klass, day), row,
                                   row.student_target_ids, row.guardian_student_target_ids)
        if row.student_target_ids is not None:
            previews[-1]["student_targets"] = [
                person["student_name_snapshot"] for person in audience if not person["is_guardian"]
            ]
        if row.guardian_student_target_ids is not None:
            names = {person["student_id"]: person["student_name_snapshot"] for person in audience if person["is_guardian"]}
            previews[-1]["guardian_targets"] = [f"{name}学生家长" for name in names.values()]
        if row.is_home_checkin_required:
            counts["checkin_count"] += len({person["student_id"] for person in audience})
            counts["checkin_account_count"] += len({person["student_id"] for person in audience if person["user_id"]})
        for person in audience:
            if person["user_id"]:
                accounts.add(person["user_id"])
            else:
                counts["no_account_count"] += 1
    counts["account_count"] = len(accounts)
    return {"previews": previews, "notify_at": row.notify_at, **counts}


async def preview(session, holiday_id, user):
    row = await repo.holiday(session, holiday_id, user, lock=True)
    if row is None:
        raise AppException("放假安排不存在或不在授权范围内", 404)
    await prepare_content(row)
    classes = await repo.holiday_classes(session, row, user)
    result = holiday_item(row, [c.id for c in classes], await repo.batches(session, row.id, user))
    result["previews"] = []
    for klass in classes:
        contacts = await repo.head_contacts(session, klass, utc_now().astimezone(ZoneInfo(row.school_timezone)).date()) if row.notice_kind_key != "general" else []
        title, content = render(row, contacts)
        result["previews"].append({"class_name": klass.class_name, "title": title, "content": content, "error": None})
    return result


async def record_error(session, row, batch, message):
    batch.error_note, batch.updated_at = message, utc_now()
    await repo.save(session, batch)
    await notify(session, scene_key=ERROR_SCENE, org_id=row.org_id,
        business_type_code="edu_sched_holiday", business_id=row.id,
        event_key=f"holiday.error:{batch.id}", source_module_code="student_affairs",
        payload={"title": "家校通知待处理", "content": f"{row.holiday_name}，{batch.class_name_snapshot}：{message}。请在家校通知中处理。"})


async def dispatch_holiday(session, row, now, *, immediate=False):
    previous = await repo.batches(session, row.id)
    if now < row.notify_at and not immediate:
        return
    day = now.astimezone(ZoneInfo(row.school_timezone)).date()
    if row.send_mode_key in PERIODIC_MODES and day > row.notify_at.astimezone(ZoneInfo(row.school_timezone)).date():
        # 停机或暂停错过的周期不补发旧日期通知，直接等待下一期。
        planned = next_periodic(row, now)
        if planned:
            row.notify_at, row.version_no = planned, row.version_no + 1
        else:
            row.is_active = False
        await repo.save(session, row)
        return
    classes = await repo.holiday_classes(session, row)
    student_targets, guardian_targets = await repo.targets(session, row)
    checkin_required = getattr(row, "is_home_checkin_required", False)
    completed = bool(classes)
    for klass in classes:
        batch = next((b for b, _ in previous if b.class_id == klass.id and b.version_no == row.version_no), None)
        if batch and batch.notification_id:
            continue
        if batch is None:
            batch = await repo.save(session, Batch(org_id=row.org_id, holiday_id=row.id,
                version_no=row.version_no, class_id=klass.id, class_name_snapshot=klass.class_name))
        error = None
        if not (row.safety_content or "").strip():
            error = "通知正文为空，请填写正文或按要求手动生成"
        contacts = await repo.head_contacts(session, klass, day) if not error and row.notice_kind_key != "general" else []
        if error:
            completed = False
            await record_error(session, row, batch, error)
            continue
        audience = filter_audience(await repo.current_audience(session, klass, day), row, student_targets, guardian_targets)
        users = list(dict.fromkeys(a["user_id"] for a in audience if a["user_id"]))
        title, content = render(row, contacts)
        result = await notify(session, scene_key=SCENE, recipients=users, recipient_limit=users,
            org_id=row.org_id, business_type_code="edu_sched_holiday", business_id=row.id,
            event_key=f"holiday.safety:{row.id}:{row.version_no}:{klass.id}", source_module_code="student_affairs",
            record_without_recipients=True, requires_confirmation=False,
            payload={"title": title, "content": content,
                "class_id": str(klass.id), "class_name": klass.class_name, "holiday_id": str(row.id),
                "version_no": row.version_no, "can_receive_student": row.can_receive_student,
                "can_receive_guardian": row.can_receive_guardian,
                "has_student_targets": student_targets is not None, "has_guardian_targets": guardian_targets is not None,
                "has_home_checkin": checkin_required})
        if not result.notification_id:
            completed = False
            await record_error(session, row, batch, "家校通知场景未配置或未启用")
            continue
        batch.notification_id, batch.error_note, batch.updated_at = result.notification_id, None, now
        await repo.record_audience(session, batch, audience)
        await repo.save(session, batch)
        if checkin_required:
            await checkins.publish_roster(session, batch, audience, title)
    if completed:
        if row.send_mode_key in PERIODIC_MODES:
            planned = next_periodic(row, max(now, row.notify_at), inclusive=False)
            if planned:
                row.notify_at = planned
                row.version_no += 1
            else:
                row.is_active = False
        else:
            row.is_active = False
        await repo.save(session, row)


async def send_now(session, holiday_id, user):
    row = await repo.holiday(session, holiday_id, user, lock=True)
    if row is None:
        raise AppException("放假安排不存在或不在授权范围内", 404)
    await repo.ensure_editable(session, row, user)
    now = utc_now()
    if row.send_mode_key in PERIODIC_MODES:
        raise AppException("周期计划请启用定时发送；临时通知请另建，避免提前发送下一期")
    await prepare_content(row)
    classes = await repo.holiday_classes(session, row)
    await repo.validate_classes(session, SimpleNamespace(org_id=row.org_id, class_ids=[c.id for c in classes]), user)
    await dispatch_holiday(session, row, now, immediate=True)
    return holiday_item(row, [c.id for c in classes], await repo.batches(session, row.id, user))


async def run_safety_notices():
    from .schedule_lifecycle_repository import repository as lifecycle_repo
    now = utc_now()
    async with get_session_context() as session:
        if not await lifecycle_repo.available(session, "edu_safe_notice_audience"):
            return
        ids = await repo.candidates(session, now)
    for holiday_id in ids:
        try:
            async with get_session_context() as session:
                row = await repo.holiday(session, holiday_id, lock=True)
                if row and row.is_active:
                    await dispatch_holiday(session, row, now)
                    await session.commit()
        except Exception:
            logger.exception("放假安全通知处理失败，安排=%s", holiday_id)


async def receipt_detail(session, notification_id):
    items = []
    rows = await repo.receipt_rows(session, notification_id)
    for person, read_at, recipient_id in rows:
        items.append({"student_id": person.student_id, "student_name": person.student_name_snapshot,
            "recipient_name": person.recipient_name_snapshot, "is_guardian": person.is_guardian,
            "has_account": recipient_id is not None, "read_at": read_at.isoformat() if read_at else None})
    guardians = [p for p in items if p["is_guardian"]]
    students = [p for p in items if not p["is_guardian"]]
    parent_accounts = {(a.user_id, bool(read_at)) for a, read_at, rid in rows if a.is_guardian and rid}
    student_ids = {p["student_id"] for p in students}
    family_student_ids = {p["student_id"] for p in items}
    student_read_count = len({p["student_id"] for p in students if p["read_at"]})
    family_read_count = len({p["student_id"] for p in guardians if p["read_at"]})
    guardian_read_count = sum(read for _, read in parent_accounts)
    return {"items": items, "reading_summary": f"家长已读 {guardian_read_count}/{len(parent_accounts)} 个可用账号；学生已读 {student_read_count}/{len(student_ids)} 人；至少一位家长已读 {family_read_count}/{len(family_student_ids)} 名学生；家长未绑定或无账号 {sum(not p['has_account'] for p in guardians)} 条。",
        "reading_details": [{"context_name": p["student_name"], "recipient_name": p["recipient_name"],
            "audience_name": "家长" if p["is_guardian"] else "学生本人", "needs_followup": p["is_guardian"] and not p["read_at"],
            "status": "无可用账号" if not p["has_account"] else "已读" if p["read_at"] else "未读",
            "read_at": p["read_at"]} for p in items], "guardian_count": len(parent_accounts),
        "guardian_read_count": guardian_read_count,
        "student_count": len(student_ids), "student_read_count": student_read_count,
        "guardian_no_account_count": sum(not p["has_account"] for p in guardians),
        "student_no_account_count": sum(not p["has_account"] for p in students),
        "family_read_count": family_read_count}


async def resend_safety_notice(session, notification, user):
    batch = await repo.batch_for_notification(session, notification.id)
    if batch is None or batch.org_id != notification.org_id:
        raise AppException("放假通知批次不存在", 404)
    klass = await repo.klass(session, batch)
    if klass is None:
        raise AppException("原通知班级已停用或不存在", 409)
    row = await repo.holiday(session, batch.holiday_id)
    day = utc_now().astimezone(ZoneInfo(row.school_timezone)).date()
    audience = await repo.current_audience(session, klass, day)
    # 补发按当次实际发送的对象设置，不能随当前草稿改变历史收件范围。
    settings = notification.payload or {}
    student_targeted = settings.get("has_student_targets", False)
    guardian_targeted = settings.get("has_guardian_targets", False)
    sent_keys = await repo.batch_audience_keys(session, batch) if student_targeted or guardian_targeted else set()
    audience = filter_audience(
        audience,
        SimpleNamespace(can_receive_student=settings.get("can_receive_student", True),
                        can_receive_guardian=settings.get("can_receive_guardian", True)),
        [student_id for student_id, is_guardian in sent_keys if not is_guardian] if student_targeted else None,
        [student_id for student_id, is_guardian in sent_keys if is_guardian] if guardian_targeted else None,
    )
    users = list(dict.fromkeys(a["user_id"] for a in audience if a["user_id"]))
    added = await supplement_notification(session, notification, users, requires_confirmation=False, created_by=user.user_id)
    retried = await retry_failed_notification(session, notification, users, created_by=user.user_id)
    await repo.record_audience(session, batch, audience, user.user_id)
    if (notification.payload or {}).get("has_home_checkin") is True:
        await checkins.fill_missing_accounts(
            session, batch, audience, notification.title, user.user_id,
        )
    return {"added": added, "retried": retried, "bound": len(users)}
