from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from fastapi import status
from pydantic import ValidationError

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import accessible_org_ids, ensure_org_access, has_all_organization_access, scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.modules.file.service import file_item, register_file_access, register_file_scene, service as file_service
from app.modules.notification_center.service import notify
from app.modules.asset_management.service import service as asset_service
from app.modules.user_profile.public import current_contact

from .integration import can_read_source_files, publish_change
from .models import LogRepairOrder, LogRepairProgress
from .repository import repository, touch
from .schemas import RepairOrderCreate, RepairOrderSubmit, RepairOrderItem, RepairOrderListQuery, RepairProgressItem, ReporterRepairOrderItem

logger = logging.getLogger(__name__)
TERMINAL_STATUSES = {"completed", "cancelled", "rejected", "scrapped"}
# 仅映射含义明确的资产字典值；通用“设备/器材”和租户自定义值由报修人选择。
ASSET_REPAIR_CATEGORIES = {"teaching_equipment": "teaching", "it_equipment": "it", "furniture": "furniture"}
ProgressImageProvider = Callable[
    [Any, UUID, list[LogRepairProgress]],
    Awaitable[dict[UUID, list[dict[str, Any]]]],
]
_progress_image_providers: list[ProgressImageProvider] = []


def register_progress_image_provider(provider: ProgressImageProvider) -> None:
    """注册其他业务模块为维修时间线补充附件的只读扩展。"""
    if provider not in _progress_image_providers:
        _progress_image_providers.append(provider)


def _forbidden(message: str) -> AppException:
    return AppException(message, status_code=status.HTTP_403_FORBIDDEN)


def _conflict(message: str) -> AppException:
    return AppException(message, status_code=status.HTTP_409_CONFLICT)


def ensure_transition(current: str, allowed: set[str], action: str) -> None:
    if current not in allowed:
        raise _conflict(f"当前状态不允许{action}")



# 附件统一使用文件模块（file-attachment-design.md）：业务类型取目标表名，场景按报修环节区分
BUSINESS_TYPE = "tkt_repair_order"
SCENE_REPORT = "repair_report"
SCENE_PROGRESS = "repair_progress"
SCENE_COMPLETION = "repair_completion"
REPAIR_IMAGE_MAX_BYTES = 10 * 1024 * 1024
for _scene in (SCENE_REPORT, SCENE_PROGRESS, SCENE_COMPLETION):
    register_file_scene(_scene, kinds={"image"}, max_bytes=REPAIR_IMAGE_MAX_BYTES, max_count=6)


class RepairOrderService:
    async def reference_for_business(self, session, order_id, *, org_id, user):
        """跨模块最小只读契约，调用方仍须校验自身业务权限和范围。"""
        if "repair_order:detail" not in user.permissions:
            raise _forbidden("关联维修工单需要查看维修工单详情权限")
        row = await repository.reference_for_business(session, order_id, scoped_conditions(LogRepairOrder, user, "repair_order:detail"))
        if row is None or row.org_id != org_id:
            raise AppException("维修工单不存在或与隐患不属于同一组织", status_code=404)
        ensure_org_access(user, row.org_id, "repair_order:detail")
        return {"id": str(row.id), "order_no": row.order_no, "status_code": row.status_code}

    async def _reporter(self, session, user):
        if "repair_order:create" not in user.permissions:
            raise _forbidden("无权上报维修工单")
        profile, _, org_name = await repository.reporter_context(session, user.user_id)
        if profile is None:
            raise _forbidden("当前账号不是有效的报修账号")
        org_id = ensure_org_access(user, profile.org_id, "repair_order:create")
        return org_id, org_name

    async def form_context(self, user):
        async with get_session_context() as session:
            _, org_name = await self._reporter(session, user)
            return {"contact": await current_contact(session, user), "campus_name": org_name or ""}

    async def asset_options(self, params, user):
        async with get_session_context() as session:
            org_id, _ = await self._reporter(session, user)
            result = await asset_service.reference_options(
                session, org_id=org_id, user=user, permission="repair_order:create",
                keyword=params.keyword or "", page=params.page, page_size=params.page_size,
            )
            result["items"] = [
                {"id": row["id"], "asset_no": row["asset_no"], "device_name": row["item_name"],
                 "category_code": ASSET_REPAIR_CATEGORIES.get(row["asset_type_code"]),
                 "location_detail": row["location_name"] or row["custody_location_note"] or ""}
                for row in result["items"]
            ]
            return result

    async def _sync_todos(self, session, row, user):
        from .todo_types import sync_todos
        await sync_todos(session, row, user)

    @staticmethod
    def _check_version(row: LogRepairOrder, version_no: int) -> None:
        if row.version_no != version_no:
            raise _conflict("工单已被其他人员更新，请刷新后重试")

    @staticmethod
    def _is_overdue(row: LogRepairOrder) -> bool:
        return bool(
            row.expected_completed_at
            and row.expected_completed_at < local_now()
            and row.status_code not in TERMINAL_STATUSES
        )

    async def _item(
        self, session, row: LogRepairOrder, *, user: AuthenticatedUser,
        with_progress: bool, hide_outsource_contacts: bool = False,
    ) -> RepairOrderItem:
        # 仅维修管理权限及其组织范围内可读取；本人报修/验收权限不包含外派联系方式。
        can_view_contacts = not hide_outsource_contacts and any(
            permission in user.permissions and (
                has_all_organization_access(user, permission)
                or row.org_id in accessible_org_ids(user)
            )
            for permission in ("repair_order:list", "repair_order:detail", "repair_order:handle")
        )
        logs = await repository.progress(session, row.id) if with_progress else []
        attachments = await file_service.list_for_business(session, BUSINESS_TYPE, [row.id]) if with_progress else []
        by_progress: dict[UUID, list[dict[str, Any]]] = {}
        for attachment in attachments:
            if attachment.business_sub_id:
                by_progress.setdefault(attachment.business_sub_id, []).append(file_item(attachment))
        for provider in _progress_image_providers:
            provided = await provider(session, row.id, logs)
            for progress_id, images in provided.items():
                existing_ids = {image["id"] for image in by_progress.get(progress_id, [])}
                by_progress.setdefault(progress_id, []).extend(
                    image for image in images if image["id"] not in existing_ids
                )
        completion_rows = [item for item in attachments if item.scene_code == SCENE_COMPLETION]
        if completion_rows:
            latest_bound_at = max(item.bound_at for item in completion_rows if item.bound_at is not None)
            completion_rows = [item for item in completion_rows if item.bound_at == latest_bound_at]
        item_type = RepairOrderItem if can_view_contacts else ReporterRepairOrderItem
        return item_type.model_validate(row).model_copy(
            update={
                **({} if can_view_contacts else {"outsource_person": None, "outsource_phone": None}),
                "overdue": self._is_overdue(row),
                "report_images": [
                    file_item(item) for item in attachments if item.scene_code == SCENE_REPORT
                ],
                "completion_images": [file_item(item) for item in completion_rows],
                "progress": [
                    RepairProgressItem.model_validate(item).model_copy(
                        update={
                            "images": by_progress.get(item.id, []),
                            # 历史外派事件的说明含联系人，报修侧仅保留状态进度。
                            **({"note": "工单已转外派维修"}
                               if not can_view_contacts and item.event_type_code == "outsourced" else {}),
                        }
                    )
                    for item in logs
                ],
            }
        )

    @staticmethod
    def _append_progress(
        session,
        row: LogRepairOrder,
        user: AuthenticatedUser,
        *,
        event_type: str,
        note: str,
        from_status: str | None = None,
        to_status: str | None = None,
    ) -> LogRepairProgress:
        progress = LogRepairProgress(
            org_id=row.org_id,
            order_id=row.id,
            event_type_code=event_type,
            from_status_code=from_status,
            to_status_code=to_status,
            note=note,
            operator_user_id=user.user_id,
            operator_name_snapshot=(user.display_name or "当前用户").strip(),
        )
        repository.add(session, progress)
        return progress

    async def _notify(
        self,
        session,
        row: LogRepairOrder,
        user: AuthenticatedUser,
        *,
        scene_key: str,
        title: str,
        content: str,
        event_suffix: str,
        submitted: bool = False,
    ) -> None:
        try:
            async with session.begin_nested():
                await notify(
                    session,
                    scene_key=scene_key,
                    actors={"reporter": [row.reporter_user_id]},
                    business_type_code=BUSINESS_TYPE,
                    business_id=row.id,
                    payload={"title": title, "content": content, "order_no": row.order_no},
                    org_id=row.org_id,
                    event_key=f"repair_order:{row.id}:{row.version_no}:{event_suffix}",
                    redirect_url=(
                        f"/pages/repair-handle/index?id={row.id}"
                        if submitted
                        else f"/pages/repair-detail/index?id={row.id}"
                    ),
                    source_module_code="ticket",
                    created_by=user.user_id,
                )
        except Exception:  # 通知失败不影响工单事务
            logger.warning("repair order notification failed", exc_info=True)

    async def create(self, payload: dict[str, Any], user: AuthenticatedUser) -> RepairOrderItem:
        async with get_session_context() as session:
            row = await self.create_in_session(session, payload, user)
            await publish_change(session, row, user)
            await session.commit()
            await session.refresh(row)
            return await self._item(session, row, user=user, with_progress=True)

    async def create_in_session(
        self, session, payload: dict[str, Any], user: AuthenticatedUser, *,
        permission: str = "repair_order:create", org_id: UUID | None = None,
        resolve_asset_no: bool = True,
    ) -> LogRepairOrder:
        """供已鉴权的业务来源调用；由调用方提交完整事务。"""
        if permission not in user.permissions:
            raise _forbidden("无权上报维修工单")
        sys_user, department_name, org_name = await repository.reporter_context(session, user.user_id)
        if sys_user is None:
            raise _forbidden("当前账号不是有效的教职员工账号")
        # 普通报修可按当前保管关系引用共享仓库发放的设备；业务来源指定组织时保持原契约。
        use_asset_org = permission == "repair_order:create" and org_id is None
        org_id = ensure_org_access(user, org_id or sys_user.org_id, permission)
        data = RepairOrderSubmit.model_validate(payload).model_dump()
        location_note = (data.pop("location_note") or "").strip()
        data["campus_name"] = (data.get("campus_name") or org_name or "").strip() or None
        asset = None
        if data.get("asset_id") is not None:
            asset = await asset_service.reference(
                session,
                data["asset_id"],
                None if use_asset_org else org_id,
                user=user,
                permission=permission,
                for_update=True,
            )
            if asset is None:
                raise AppException("关联资产不存在或不在当前数据范围", status_code=status.HTTP_400_BAD_REQUEST)
        elif resolve_asset_no and data.get("asset_no"):
            asset = await asset_service.reference_by_no(
                session,
                data["asset_no"],
                org_id,
                user=user,
                permission=permission,
            )
            if asset is not None:
                data["asset_id"] = UUID(asset["id"])
        if asset is not None:
            if asset["status_code"] == "pending_disposal":
                raise _conflict("资产正在报废处置中，不能重复报修")
            if asset["status_code"] == "disposed":
                raise _conflict("已报废资产不能提交维修")
            if asset.get("registration_status_code") != "confirmed":
                raise _conflict("资产尚未确认登记或已作废，不能提交维修")
            if use_asset_org:
                org_id = UUID(str(asset["org_id"]))
            data["device_name"] = asset["item_name"]
            data["asset_no"] = asset["asset_no"]
            location = (asset.get("custody_location_note") if asset.get("is_personal_custody")
                        else asset.get("location_name")) or ""
            data["location_detail"] = " / ".join(part for part in (location, location_note) if part)
            data["category_code"] = ASSET_REPAIR_CATEGORIES.get(asset.get("asset_type_code")) or data.get("category_code")
            data["campus_name"] = org_name if org_id == sys_user.org_id else None
            data["building_name"] = data["room_name"] = None
        if not data.get("contact_name") or not data.get("contact_phone"):
            contact = await current_contact(session, user)
            data["contact_name"] = data.get("contact_name") or contact["contact_name"]
            data["contact_phone"] = data.get("contact_phone") or contact["contact_phone"]
        for key, message in (
            ("device_name", "请选择资产设备，或填写设施名称"),
            ("category_code", "请选择设备类别"),
            ("location_detail", "请补充具体故障位置"),
            ("contact_name", "请补填联系人姓名"),
            ("contact_phone", "当前账号未维护联系电话，请补填本次联系电话"),
        ):
            if not data.get(key):
                raise AppException(message, status_code=422)
        try:
            data = RepairOrderCreate.model_validate(data).model_dump()
        except ValidationError as error:
            raise AppException("报修信息格式不正确，请检查位置长度和联系方式", status_code=422) from error
        report_image_ids = data.pop("report_image_ids")
        row = LogRepairOrder(
            **data,
            org_id=org_id,
            order_no=await repository.next_order_no(session),
            reporter_user_id=user.user_id,
            reporter_name_snapshot=(user.display_name or sys_user.display_name).strip(),
            reporter_department_name_snapshot=department_name,
            status_code="pending",
            processing_mode_code="internal",
            created_by=user.user_id,
            updated_by=user.user_id,
        )
        repository.add(session, row)
        await session.flush()
        if row.asset_id is not None:
            await asset_service.change_status_from_business(
                session,
                asset_id=row.asset_id,
                org_id=row.org_id,
                status_code="maintenance",
                source_type_code="repair_order",
                source_id=row.id,
                note=f"提交维修工单 {row.order_no}",
                user=user,
            )
        progress = self._append_progress(session, row, user, event_type="submitted", note="提交设备报修", to_status="pending")
        await file_service.bind(
            session,
            report_image_ids,
            user=user,
            org_id=row.org_id,
            business_type_code=BUSINESS_TYPE,
            business_id=row.id,
            business_sub_id=progress.id,
            scene_code=SCENE_REPORT,
        )
        await self._notify(
            session,
            row,
            user,
            scene_key="repair_order.submitted",
            title=f"新设备报修：{row.device_name}",
            content=f"{row.reporter_name_snapshot}提交了工单{row.order_no}，请及时受理。",
            event_suffix="submitted",
            submitted=True,
        )
        await self._sync_todos(session, row, user)
        return row

    async def list(self, params: RepairOrderListQuery, user: AuthenticatedUser, *, mine: bool) -> dict[str, Any]:
        async with get_session_context() as session:
            rows, total = await repository.list(session, params, user, mine=mine)
            return {
                "items": [(await self._item(session, row, user=user, with_progress=False)).model_dump(mode="json") for row in rows],
                "total": total,
                "page": params.page,
                "page_size": params.page_size,
            }

    async def detail(self, order_id: UUID, user: AuthenticatedUser) -> RepairOrderItem:
        if not {"repair_order:create", "repair_order:detail"}.intersection(user.permissions):
            raise _forbidden("无权查看维修工单")
        async with get_session_context() as session:
            row = await repository.get(session, order_id)
            if row is None:
                raise AppException("维修工单不存在", status_code=status.HTTP_404_NOT_FOUND)
            if "repair_order:detail" not in user.permissions and row.reporter_user_id != user.user_id:
                raise _forbidden("无权查看该维修工单")
            if "repair_order:detail" in user.permissions:
                ensure_org_access(user, row.org_id, "repair_order:detail")
            return await self._item(session, row, user=user, with_progress=True)

    async def linked_progress(self, session, order_id: UUID, org_id: UUID, user: AuthenticatedUser, *, permission: str) -> dict:
        """已按关联业务鉴权后的只读契约；不暴露联系人、电话、外派费用等字段。"""
        if permission not in user.permissions:
            raise _forbidden("无权查看维修进度")
        ensure_org_access(user, org_id, permission)
        row = await repository.get(session, order_id)
        if row is None or row.org_id != org_id:
            raise AppException("关联维修工单不存在", status_code=404)
        item = (await self._item(session, row, user=user, with_progress=True, hide_outsource_contacts=True)).model_dump(mode="json")
        keys = ("id", "order_no", "status_code", "version_no", "handler_name", "accepted_at",
                "expected_completed_at", "completed_at", "completion_note", "report_images", "completion_images", "progress")
        return {**{key: item[key] for key in keys}, "can_accept": (
            row.reporter_user_id == user.user_id and row.status_code == "pending_acceptance"
            and "repair_order:accept" in user.permissions
        )}

    async def linked_states(self, session, references: list[tuple[UUID, UUID]], user: AuthenticatedUser, *, permission: str) -> dict:
        """关联业务已过滤对象范围后的批量状态契约，仅返回进度摘要。"""
        if permission not in user.permissions:
            raise _forbidden("无权查看维修进度")
        for org_id in {item[1] for item in references}:
            ensure_org_access(user, org_id, permission)
        return {row.id: dict(row._mapping) for row in await repository.linked_states(session, references)}

    async def cancel(self, order_id: UUID, reason: str | None, user: AuthenticatedUser) -> RepairOrderItem:
        async with get_session_context() as session:
            row = await self._locked_owned(session, order_id, user)
            ensure_transition(row.status_code, {"pending"}, "撤销")
            previous = row.status_code
            row.status_code = "cancelled"
            row.cancelled_at = local_now()
            row.cancelled_by = user.user_id
            row.cancel_reason = (reason or "上报人撤销").strip()
            touch(row, user.user_id)
            if row.asset_id is not None:
                await asset_service.change_status_from_business(
                    session,
                    asset_id=row.asset_id,
                    org_id=row.org_id,
                    status_code="in_use",
                    source_type_code="repair_order",
                    source_id=row.id,
                    note=f"维修工单 {row.order_no} 已撤销",
                    user=user,
                    from_statuses={"maintenance"},
                )
            self._append_progress(session, row, user, event_type="cancelled", note=row.cancel_reason, from_status=previous, to_status="cancelled")
            await self._sync_todos(session, row, user)
            await publish_change(session, row, user)
            await session.commit()
            return await self._item(session, row, user=user, with_progress=True)

    async def accept(self, order_id: UUID, payload: dict[str, Any], user: AuthenticatedUser) -> RepairOrderItem:
        async with get_session_context() as session:
            row = await self._locked_managed(session, order_id, payload.pop("version_no"), user)
            ensure_transition(row.status_code, {"pending"}, "受理")
            previous = row.status_code
            row.status_code = "processing"
            row.handler_name = payload["handler_name"].strip()
            row.expected_completed_at = payload.get("expected_completed_at")
            row.accepted_by = user.user_id
            row.accepted_at = local_now()
            touch(row, user.user_id)
            note = (payload.get("note") or f"已受理，维修负责人：{row.handler_name}").strip()
            self._append_progress(session, row, user, event_type="accepted", note=note, from_status=previous, to_status=row.status_code)
            await self._notify_update(session, row, user, "工单已受理", note, "accepted")
            await self._sync_todos(session, row, user)
            await publish_change(session, row, user)
            await session.commit()
            return await self._item(session, row, user=user, with_progress=True)

    async def add_progress(self, order_id: UUID, payload: dict[str, Any], user: AuthenticatedUser) -> RepairOrderItem:
        async with get_session_context() as session:
            row = await self._locked_managed(session, order_id, payload.pop("version_no"), user)
            image_ids = payload.pop("image_ids", [])
            if not image_ids:
                raise AppException("请至少上传 1 张进度照片", status_code=422)
            ensure_transition(row.status_code, {"processing", "outsourced"}, "记录维修进度")
            if payload.get("expected_completed_at") is not None:
                row.expected_completed_at = payload["expected_completed_at"]
            touch(row, user.user_id)
            progress = self._append_progress(
                session,
                row,
                user,
                event_type="progress",
                note=payload["note"].strip(),
                from_status=row.status_code,
                to_status=row.status_code,
            )
            await file_service.bind(
                session,
                image_ids,
                user=user,
                org_id=row.org_id,
                business_type_code=BUSINESS_TYPE,
                business_id=row.id,
                business_sub_id=progress.id,
                scene_code=SCENE_PROGRESS,
            )
            await self._notify_update(session, row, user, "维修进度已更新", payload["note"].strip(), "progress")
            await self._sync_todos(session, row, user)
            await publish_change(session, row, user)
            await session.commit()
            return await self._item(session, row, user=user, with_progress=True)

    async def outsource(self, order_id: UUID, payload: dict[str, Any], user: AuthenticatedUser) -> RepairOrderItem:
        async with get_session_context() as session:
            row = await self._locked_managed(session, order_id, payload.pop("version_no"), user)
            ensure_transition(row.status_code, {"processing"}, "转外派维修")
            previous = row.status_code
            row.status_code = "outsourced"
            row.processing_mode_code = "external"
            row.outsource_unit = payload["outsource_unit"].strip()
            row.outsource_person = payload["outsource_person"].strip()
            row.outsource_phone = payload["outsource_phone"].strip()
            row.outsource_reason = payload["outsource_reason"].strip()
            row.outsource_cost = payload.get("outsource_cost")
            row.expected_completed_at = payload.get("expected_completed_at") or row.expected_completed_at
            row.outsourced_at = local_now()
            touch(row, user.user_id)
            note = f"已外派至{row.outsource_unit}，联系人：{row.outsource_person}。{row.outsource_reason}"
            self._append_progress(session, row, user, event_type="outsourced", note=note, from_status=previous, to_status=row.status_code)
            await self._notify_update(session, row, user, "工单已转外派维修", "工单已转外派维修，请关注后续维修进度。", "outsourced")
            await self._sync_todos(session, row, user)
            await publish_change(session, row, user)
            await session.commit()
            return await self._item(session, row, user=user, with_progress=True)

    async def submit_acceptance(self, order_id: UUID, payload: dict[str, Any], user: AuthenticatedUser) -> RepairOrderItem:
        async with get_session_context() as session:
            row = await self._locked_managed(session, order_id, payload.pop("version_no"), user)
            completion_image_ids = payload.pop("completion_image_ids")
            ensure_transition(row.status_code, {"processing", "outsourced"}, "提交验收")
            previous = row.status_code
            row.status_code = "pending_acceptance"
            row.completion_note = payload["completion_note"].strip()
            row.submitted_for_acceptance_at = local_now()
            touch(row, user.user_id)
            progress = self._append_progress(
                session,
                row,
                user,
                event_type="submitted_acceptance",
                note=row.completion_note,
                from_status=previous,
                to_status=row.status_code,
            )
            await file_service.bind(
                session,
                completion_image_ids,
                user=user,
                org_id=row.org_id,
                business_type_code=BUSINESS_TYPE,
                business_id=row.id,
                business_sub_id=progress.id,
                scene_code=SCENE_COMPLETION,
            )
            await self._notify_update(session, row, user, "维修已完成，请验收", row.completion_note, "pending_acceptance")
            await self._sync_todos(session, row, user)
            await publish_change(session, row, user)
            await session.commit()
            return await self._item(session, row, user=user, with_progress=True)

    async def reporter_decision(self, order_id: UUID, payload: dict[str, Any], user: AuthenticatedUser, *, approved: bool) -> RepairOrderItem:
        if "repair_order:accept" not in user.permissions:
            raise _forbidden("无权验收维修工单")
        async with get_session_context() as session:
            row = await self._locked_owned(session, order_id, user)
            self._check_version(row, payload["version_no"])
            ensure_transition(row.status_code, {"pending_acceptance"}, "验收")
            previous = row.status_code
            note = (payload.get("note") or ("上报人验收通过" if approved else "验收未通过，请继续维修")).strip()
            if not approved and not payload.get("note"):
                raise AppException("验收不通过时必须填写原因")
            if approved:
                row.status_code = "completed"
                row.completed_at = local_now()
                event_type = "accepted_result"
                if row.asset_id is not None:
                    await asset_service.change_status_from_business(
                        session,
                        asset_id=row.asset_id,
                        org_id=row.org_id,
                        status_code="in_use",
                        source_type_code="repair_order",
                        source_id=row.id,
                        note=f"维修工单 {row.order_no} 验收通过",
                        user=user,
                        from_statuses={"maintenance"},
                    )
            else:
                row.status_code = "outsourced" if row.processing_mode_code == "external" else "processing"
                row.submitted_for_acceptance_at = None
                event_type = "acceptance_rejected"
            touch(row, user.user_id)
            self._append_progress(session, row, user, event_type=event_type, note=note, from_status=previous, to_status=row.status_code)
            await self._notify(
                session,
                row,
                user,
                scene_key="repair_order.result",
                title=f"维修验收{'通过' if approved else '退回'}：{row.order_no}",
                content=note,
                event_suffix="reporter_accepted" if approved else "reporter_rejected",
                submitted=True,
            )
            await self._sync_todos(session, row, user)
            await publish_change(session, row, user)
            await session.commit()
            return await self._item(session, row, user=user, with_progress=True)

    async def reject_order(self, order_id: UUID, payload: dict[str, Any], user: AuthenticatedUser) -> RepairOrderItem:
        async with get_session_context() as session:
            row = await self._locked_managed(session, order_id, payload["version_no"], user)
            ensure_transition(row.status_code, {"pending"}, "驳回")
            previous = row.status_code
            row.status_code = "rejected"
            row.rejected_at = local_now()
            row.rejected_by = user.user_id
            row.reject_reason = payload["reason"].strip()
            touch(row, user.user_id)
            if row.asset_id is not None:
                await asset_service.change_status_from_business(
                    session,
                    asset_id=row.asset_id,
                    org_id=row.org_id,
                    status_code="in_use",
                    source_type_code="repair_order",
                    source_id=row.id,
                    note=f"维修工单 {row.order_no} 已驳回",
                    user=user,
                    from_statuses={"maintenance"},
                )
            self._append_progress(session, row, user, event_type="rejected", note=row.reject_reason, from_status=previous, to_status="rejected")
            await self._notify_update(session, row, user, "报修工单已驳回", row.reject_reason, "rejected")
            await self._sync_todos(session, row, user)
            await publish_change(session, row, user)
            await session.commit()
            return await self._item(session, row, user=user, with_progress=True)

    async def summary(self, user: AuthenticatedUser) -> dict[str, int]:
        async with get_session_context() as session:
            return await repository.summary(session, user)

    async def _locked_owned(self, session, order_id: UUID, user: AuthenticatedUser) -> LogRepairOrder:
        row = await repository.get(session, order_id, for_update=True)
        if row is None:
            raise AppException("维修工单不存在", status_code=status.HTTP_404_NOT_FOUND)
        if row.reporter_user_id != user.user_id:
            raise _forbidden("仅原上报人可以执行此操作")
        return row

    async def mark_for_disposal(self, session, order_id: UUID, version_no: int, user: AuthenticatedUser, disposal_no: str, reason: str):
        """供资产处置模块调用；在同一事务中结束维修流程并追加时间线。"""
        row = await self._locked_managed(session, order_id, version_no, user)
        ensure_transition(row.status_code, {"pending", "processing", "outsourced"}, "转报废处理")
        previous = row.status_code
        row.status_code = "scrapped"
        touch(row, user.user_id)
        note = f"设备转报废处理，报废单号：{disposal_no}。{reason.strip()}"
        progress = self._append_progress(session, row, user, event_type="scrapped", note=note, from_status=previous, to_status="scrapped")
        await session.flush()
        await self._notify_update(session, row, user, "维修工单已转报废处理", note, "scrapped")
        await self._sync_todos(session, row, user)
        await publish_change(session, row, user)
        return row, previous, progress.id

    async def restore_from_disposal(self, session, order_id: UUID, user: AuthenticatedUser, previous_status: str | None, disposal_no: str, *, source_progress_id: UUID | None = None):
        """处置单作废时恢复原维修流程；只接受由报废状态恢复。"""
        row = await repository.get(session, order_id, for_update=True)
        if row is None or row.status_code != "scrapped":
            return
        ensure_org_access(user, row.org_id, "repair_order:handle")
        if source_progress_id is not None:
            progress = await repository.disposal_source_progress(session, source_progress_id, row.id, row.org_id)
            if progress is None:
                raise _conflict("来源转报废进度不一致，不能自动恢复维修状态")
            previous_status = progress.from_status_code
        restored = previous_status if previous_status in {"pending", "processing", "outsourced"} else "processing"
        row.status_code = restored
        touch(row, user.user_id)
        note = f"关联报废处置单{disposal_no}已作废，维修工单恢复处理"
        self._append_progress(session, row, user, event_type="disposal_voided", note=note, from_status="scrapped", to_status=restored)
        await self._notify_update(session, row, user, "关联报废处理已作废", note, "disposal_voided")
        await self._sync_todos(session, row, user)
        await publish_change(session, row, user)

    async def _locked_managed(self, session, order_id: UUID, version_no: int, user: AuthenticatedUser) -> LogRepairOrder:
        if "repair_order:handle" not in user.permissions:
            raise _forbidden("无权处理维修工单")
        row = await repository.get(session, order_id, for_update=True)
        if row is None:
            raise AppException("维修工单不存在", status_code=status.HTTP_404_NOT_FOUND)
        ensure_org_access(user, row.org_id, "repair_order:handle")
        self._check_version(row, version_no)
        return row

    async def _notify_update(self, session, row, user, title: str, content: str, suffix: str) -> None:
        await self._notify(
            session,
            row,
            user,
            scene_key="repair_order.acceptance_requested" if suffix == "pending_acceptance" else "repair_order.updated",
            title=f"{title}：{row.order_no}",
            content=content,
            event_suffix=suffix,
        )


service = RepairOrderService()


async def _can_read_repair_files(session, user: AuthenticatedUser, order_id: UUID) -> bool:
    """报修附件：上报人本人，或有报修查看/处理权限且能访问该组织的人。"""
    row = await repository.get(session, order_id)
    if row is None:
        return False
    if row.reporter_user_id == user.user_id:
        return True
    for permission in ("repair_order:detail", "repair_order:list", "repair_order:handle"):
        if permission in user.permissions:
            try:
                ensure_org_access(user, row.org_id, permission)
                return True
            except AppException:
                continue
    return await can_read_source_files(session, user, order_id, row.org_id)


register_file_access(BUSINESS_TYPE, _can_read_repair_files)
