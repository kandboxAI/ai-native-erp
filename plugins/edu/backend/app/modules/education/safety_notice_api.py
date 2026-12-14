"""放假通知管理接口；写操作在完整动作完成后提交。"""
from datetime import date
from uuid import UUID
import httpx
from app.core.exceptions import AppException
from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import require_permissions, require_any_permissions
from app.core.response import success_response
from app.framework.db.session import get_session_context
from app.framework.datetime_local import local_now
from . import safety_notice_repository as repo, safety_notice_service as service
from .safety_home_checkins import statistics as home_checkin_statistics
from .safety_notice_schemas import HolidayInput, SafetyClassSelection, SafetyTemplateInput, SafetyGenerateInput, SafetyActiveInput
from app.auth.scope_filters import ensure_org_access

router = APIRouter(prefix="/safety-notices", tags=["家校通知"])
authorized = require_permissions([repo.MANAGE])
read_authorized = require_any_permissions([repo.VIEW, repo.PUBLISH, repo.MANAGE])
publish_authorized = require_any_permissions([repo.PUBLISH, repo.MANAGE])


@router.get("/options")
async def options(user=Depends(read_authorized)):
    async with get_session_context() as session:
        return success_response(await repo.options(session, user))


@router.post("/target-students")
async def target_students(payload: SafetyClassSelection, user=Depends(publish_authorized)):
    async with get_session_context() as session:
        ensure_org_access(user, payload.org_id, repo.scope_permission(user))
        await repo.validate_classes(session, payload, user)
        rows = await repo.target_students(session, payload.org_id, payload.class_ids, local_now().date())
        return success_response([
            {"class_id": class_id, "value": student_id, "label": name, "student_no": student_no}
            for class_id, student_id, name, _, student_no in rows
        ])


@router.get("")
async def listing(
    org_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str = Query("all", pattern="^(all|草稿|待发送|周期计划|已发送|发送失败|已暂停 / 已结束)$"),
    class_id: UUID | None = None,
    created_from: date | None = None,
    created_to: date | None = None,
    user=Depends(read_authorized),
):
    async with get_session_context() as session:
        return success_response(await service.list_holidays(
            session, user, org_id, page, page_size, status,
            class_id=class_id, created_from=created_from, created_to=created_to,
        ))


@router.put("/template")
async def template(payload: SafetyTemplateInput, user=Depends(authorized)):
    async with get_session_context() as session:
        result = await service.save_template(session, payload, user)
        await session.commit()
        return success_response(result)


@router.delete("/template/{template_key}")
async def delete_template(template_key: str, org_id: UUID, user=Depends(authorized)):
    async with get_session_context() as session:
        result = await service.delete_template(session, org_id, template_key, user)
        await session.commit()
        return success_response(result)


@router.post("/generate")
async def generate(payload: SafetyGenerateInput, user=Depends(publish_authorized)):
    ensure_org_access(user, payload.org_id, repo.scope_permission(user))
    try:
        content = await service.generate_safety_content(payload, payload.requirements)
    except httpx.HTTPError:
        raise AppException("AI生成失败，请稍后重试，原正文未修改", 502) from None
    return success_response({"safety_content": content})


@router.post("")
async def save(payload: HolidayInput, user=Depends(publish_authorized)):
    async with get_session_context() as session:
        result = await service.save_holiday(session, payload, user)
        await session.commit()
        return success_response(result)


@router.post("/preview")
async def preview_draft(payload: HolidayInput, user=Depends(publish_authorized)):
    async with get_session_context() as session:
        return success_response(await service.preview_draft(session, payload, user))


@router.get("/checkins/{notification_id}")
async def checkins(notification_id: UUID, user=Depends(read_authorized)):
    async with get_session_context() as session:
        return success_response(await home_checkin_statistics(session, notification_id, user))


@router.put("/{holiday_id}/active")
async def active(holiday_id: UUID, payload: SafetyActiveInput, user=Depends(publish_authorized)):
    async with get_session_context() as session:
        result = await service.set_active(session, holiday_id, payload.is_active, user)
        await session.commit()
        return success_response(result)


@router.post("/{holiday_id}/preview")
async def preview(holiday_id: UUID, user=Depends(read_authorized)):
    async with get_session_context() as session:
        result = await service.preview(session, holiday_id, user)
        await session.commit()
        return success_response(result)


@router.post("/{holiday_id}/send")
async def send(holiday_id: UUID, user=Depends(publish_authorized)):
    async with get_session_context() as session:
        result = await service.send_now(session, holiday_id, user)
        await session.commit()
        return success_response(result)


@router.delete("/{holiday_id}")
async def delete_notice(holiday_id: UUID, user=Depends(publish_authorized)):
    async with get_session_context() as session:
        result = await service.delete_notice(session, holiday_id, user)
        await session.commit()
        return success_response(result)
