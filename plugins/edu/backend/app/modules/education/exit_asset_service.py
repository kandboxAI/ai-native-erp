"""学生离校资产核查业务编排。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import status
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.file.service import (
    PHOTO_MAX_BYTES,
    register_file_access,
    register_file_scene,
    service as file_service,
)
from app.modules.inventory.stock_order.service import service as stock_order_service
from app.modules.workflow.runtime.service import workflow_runtime_service

from .dormitory_service import dormitory_service
from .exit_asset_models import EduGradAssetCheck, EduGradAssetCheckAction, EduGradAssetCheckLine
from .exit_asset_repository import exit_asset_repository as repo
from .exit_asset_schemas import (
    ExitAssetCheckInspection,
    ExitAssetCheckLineInput,
    ExitAssetCheckQuery,
)

BUSINESS_TYPE = "student_exit_asset_check"
FILE_BUSINESS_TYPE = "edu_grad_asset_check"
SCENE_PHOTO = "student_exit_asset_check_photo"

register_file_scene(SCENE_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=6)

DEFAULT_ITEMS = (
    ("key", "钥匙"),
    ("access_card", "门禁卡"),
    ("textbook", "教材"),
    ("tool", "工具"),
    ("uniform", "校服"),
)


class ExitAssetCheckService:
    @staticmethod
    def _name(user: AuthenticatedUser | None) -> str | None:
        if user is None:
            return None
        return (user.display_name or user.email or str(user.user_id)).strip()

    @staticmethod
    def _action(
        check: EduGradAssetCheck,
        event_code: str,
        user: AuthenticatedUser | None,
        note: str | None = None,
    ) -> EduGradAssetCheckAction:
        return EduGradAssetCheckAction(
            org_id=check.org_id,
            check_id=check.id,
            event_code=event_code,
            actor_user_id=user.user_id if user else None,
            actor_name_snapshot=ExitAssetCheckService._name(user),
            note=note,
            created_by=user.user_id if user else None,
        )

    async def _item(
        self,
        session: AsyncSession,
        check: EduGradAssetCheck,
        *,
        student_name: str | None = None,
        student_no: str | None = None,
    ) -> dict[str, Any]:
        if student_name is None or student_no is None:
            student = await repo.student(session, check.student_id)
            if student:
                student_no = student.student_no
                student_name = await repo.student_name(session, student)
        lines = await repo.lines(session, check.id)
        actions = await repo.actions(session, check.id)
        photos = (
            await file_service.items_for_business(
                session, FILE_BUSINESS_TYPE, [check.id], scene_code=SCENE_PHOTO
            )
        )[check.id]
        return {
            **check.model_dump(mode="json"),
            "student_name": student_name,
            "student_no": student_no,
            "lines": [line.model_dump(mode="json") for line in lines],
            "actions": [
                {
                    **row["EduGradAssetCheckAction"].model_dump(mode="json"),
                    "actor_name": row["actor_name"],
                }
                for row in actions
            ],
            "photos": photos,
        }

    async def list(self, query: ExitAssetCheckQuery, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            total, rows = await repo.list(session, query, user)
            items = [
                await self._item(
                    session,
                    check,
                    student_name=person.full_name,
                    student_no=student.student_no,
                )
                for check, student, person in rows
            ]
        return {"items": items, "total": total, "page": query.page, "page_size": query.page_size}

    async def detail(self, check_id: UUID, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            check = await repo.get(
                session, check_id, user, "student:exit:asset_check:view"
            )
            if check is None:
                raise AppException("离校资产核查单不存在或无权查看", status_code=404)
            return await self._item(session, check)

    async def create_for_exit(
        self,
        session: AsyncSession,
        *,
        exit_id: UUID,
        user: AuthenticatedUser,
    ) -> EduGradAssetCheck:
        existing = await repo.by_exit(session, exit_id)
        if existing is not None:
            return existing
        exit_record = await repo.exit_record(session, exit_id)
        if exit_record is None:
            raise AppException("离校申请不存在", status_code=404)
        student = await repo.student(session, exit_record.student_id)
        if student is None:
            raise AppException("学生不存在", status_code=404)
        current_class = await repo.current_class(session, student.id, local_now().date())
        assignment_row = await repo.active_assignment(session, student.id)
        assignment = assignment_row[0] if assignment_row else None
        room_text = None
        if assignment_row:
            _, bed, room = assignment_row
            room_text = f"{room.building} {room.room_no} {bed.bed_no}床"
        check = EduGradAssetCheck(
            org_id=student.org_id,
            exit_id=exit_record.id,
            student_id=student.id,
            class_id=current_class[1].id if current_class else None,
            class_name_snapshot=current_class[1].class_name if current_class else None,
            dorm_assignment_id=assignment.id if assignment else None,
            dorm_room_snapshot=room_text,
            has_dormitory_assignment=assignment is not None,
            created_by=user.user_id,
            updated_by=user.user_id,
        )
        session.add(check)
        await session.flush()
        for index, (category_code, name) in enumerate(DEFAULT_ITEMS):
            session.add(
                EduGradAssetCheckLine(
                    org_id=check.org_id,
                    check_id=check.id,
                    source_code="template",
                    category_code=category_code,
                    item_name_snapshot=name,
                    sort_no=index,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
            )
        lends = await stock_order_service.outstanding_lends_for_party(
            session, org_id=student.org_id, party_id=student.party_id
        )
        offset = len(DEFAULT_ITEMS)
        for index, lend in enumerate(lends):
            session.add(
                EduGradAssetCheckLine(
                    org_id=check.org_id,
                    check_id=check.id,
                    source_code="inventory_lend",
                    source_id=lend["source_line_id"],
                    category_code="inventory_item",
                    item_no_snapshot=lend["item_no"],
                    item_name_snapshot=lend["item_name"],
                    specification_snapshot=lend["specification"],
                    quantity=lend["quantity"],
                    unit_name_snapshot=lend["unit_code"],
                    is_blocking=True,
                    note=f"库存借出单 {lend['order_no']} 尚未归还",
                    sort_no=offset + index,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
            )
        if assignment is not None:
            session.add(
                EduGradAssetCheckLine(
                    org_id=check.org_id,
                    check_id=check.id,
                    source_code="dorm_shared",
                    category_code="dorm_shared",
                    item_name_snapshot="宿舍共享资产",
                    unit_name_snapshot="项",
                    sort_no=offset + len(lends),
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
            )
        session.add(self._action(check, "created", user, "提交离校申请时自动生成"))
        await session.flush()
        instance = await workflow_runtime_service.start(
            business_type_code=BUSINESS_TYPE,
            business_id=check.id,
            org_id=check.org_id,
            variables={"has_dormitory_assignment": check.has_dormitory_assignment},
            current_user=user,
            session=session,
            start_comment="提交离校资产核查班主任审批",
        )
        check.wf_instance_id = instance.id
        session.add(check)
        return check

    async def add_manual_line(
        self, check_id: UUID, body: ExitAssetCheckLineInput, user: AuthenticatedUser
    ) -> dict[str, Any]:
        if body.source_code != "manual" or body.id is not None:
            raise AppException("这里只能新增人工核查项目", status_code=400)
        async with get_session_context() as session, session.begin():
            check = await repo.get(
                session,
                check_id,
                user,
                "student:exit:asset_check:inspect",
                for_update=True,
            )
            if check is None:
                raise AppException("离校资产核查单不存在或无权办理", status_code=404)
            if check.status_code not in {"pending_inspection", "rectification_required"}:
                raise AppException("当前状态不能新增核查项目", status_code=409)
            lines = await repo.lines(session, check.id)
            row = EduGradAssetCheckLine(
                org_id=check.org_id,
                check_id=check.id,
                source_code="manual",
                category_code=body.category_code,
                item_name_snapshot=body.item_name_snapshot,
                item_no_snapshot=body.item_no_snapshot,
                specification_snapshot=body.specification_snapshot,
                quantity=body.quantity,
                unit_name_snapshot=body.unit_name_snapshot,
                note=body.note,
                sort_no=len(lines),
                created_by=user.user_id,
                updated_by=user.user_id,
            )
            session.add(row)
            check.version_no += 1
            check.updated_at = utc_now()
            check.updated_by = user.user_id
            session.add(check)
            await session.flush()
            result = await self._item(session, check)
        return result

    async def inspect(
        self, check_id: UUID, body: ExitAssetCheckInspection, user: AuthenticatedUser
    ) -> dict[str, Any]:
        async with get_session_context() as session, session.begin():
            check = await repo.get(
                session,
                check_id,
                user,
                "student:exit:asset_check:inspect",
                for_update=True,
            )
            if check is None:
                raise AppException("离校资产核查单不存在或无权办理", status_code=404)
            if check.version_no != body.expected_version:
                raise AppException("核查单已被其他人员修改，请刷新后重试", status_code=409)
            if check.status_code not in {"pending_inspection", "rectification_required"}:
                raise AppException("班主任尚未通过或核查单已结束", status_code=409)
            existing = await repo.lines(session, check.id)
            by_id = {line.id: line for line in existing}
            submitted_ids = {item.id for item in body.lines if item.id}
            if submitted_ids != set(by_id) or any(item.id is None for item in body.lines):
                raise AppException("核查清单已变化，请刷新后重试", status_code=409)
            student = await repo.student(session, check.student_id)
            if student is None:
                raise AppException("核查学生不存在", status_code=409)
            outstanding = await stock_order_service.outstanding_lends_for_party(
                session, org_id=check.org_id, party_id=student.party_id
            )
            outstanding_ids = {item["source_line_id"] for item in outstanding}
            now = utc_now()
            blockers = []
            for payload in body.lines:
                line = by_id[payload.id]
                if line.source_code != payload.source_code or line.source_id != payload.source_id:
                    raise AppException("核查项目来源不能修改", status_code=409)
                if line.source_code == "inventory_lend" and line.source_id in outstanding_ids:
                    if payload.result_code == "returned":
                        raise AppException(
                            f"{line.item_name_snapshot} 尚未在库存系统完成归还",
                            status_code=409,
                        )
                    line.is_blocking = True
                elif payload.result_code == "missing" or (
                    payload.result_code == "damaged"
                    and line.source_code != "dorm_shared"
                ):
                    line.is_blocking = True
                else:
                    line.is_blocking = payload.is_blocking
                line.result_code = payload.result_code
                line.note = payload.note
                line.inspected_at = now
                line.inspected_by = user.user_id
                line.updated_at = now
                line.updated_by = user.user_id
                session.add(line)
                if line.result_code == "pending" or line.is_blocking:
                    blockers.append(line.item_name_snapshot)
            if body.result_code != "rectification_required" and blockers:
                raise AppException(
                    f"仍有阻断项未处理：{'、'.join(blockers[:5])}", status_code=409
                )
            check.result_code = body.result_code
            check.inspection_note = body.inspection_note
            check.inspected_at = now
            check.inspected_by = user.user_id
            check.updated_at = now
            check.updated_by = user.user_id
            check.version_no += 1
            if body.result_code == "rectification_required":
                check.status_code = "rectification_required"
                session.add(self._action(check, "rectification_required", user, body.inspection_note))
            else:
                await self.require_assets_returned(session, check)
                if check.dorm_assignment_id:
                    await dormitory_service.checkout_from_student_exit(
                        session,
                        check.dorm_assignment_id,
                        user,
                        f"离校资产核查通过：{body.inspection_note or '无'}",
                    )
                check.status_code = "cleared"
                check.completed_at = now
                check.completed_by = user.user_id
                await repo.confirm_exit_tasks(
                    session,
                    check,
                    user.user_id,
                    "离校资产与宿舍核查已通过",
                )
                session.add(self._action(check, "cleared", user, body.inspection_note))
            session.add(check)
            await file_service.replace(
                session,
                body.photo_ids,
                user=user,
                org_id=check.org_id,
                scene_code=SCENE_PHOTO,
                business_type_code=FILE_BUSINESS_TYPE,
                business_id=check.id,
            )
            await session.flush()
            result = await self._item(session, check)
        return result

    async def cancel_for_exit(
        self, session: AsyncSession, exit_id: UUID, user: AuthenticatedUser
    ) -> None:
        check = await repo.by_exit(session, exit_id, for_update=True)
        if check is None or check.status_code == "cancelled":
            return
        if check.status_code == "cleared":
            raise AppException("离校资产核查已完成，不能直接撤销离校申请", status_code=409)
        await workflow_runtime_service.cancel_by_business(
            business_type_code=BUSINESS_TYPE,
            business_id=check.id,
            current_user=user,
            session=session,
        )
        check.status_code = "cancelled"
        check.updated_at = utc_now()
        check.updated_by = user.user_id
        session.add_all([check, self._action(check, "cancelled", user, "撤销离校申请")])

    async def require_cleared(self, session: AsyncSession, exit_id: UUID) -> None:
        check = await repo.by_exit(session, exit_id)
        if check is None or check.status_code != "cleared":
            raise AppException("离校资产核查尚未通过，不能完成离校", status_code=409)
        await self.require_assets_returned(session, check)
        if await repo.active_assignment(session, check.student_id) is not None:
            raise AppException("学生仍有在住床位，请先完成退宿，不能完成离校", status_code=409)

    async def require_assets_returned(self, session, check):
        student = await repo.student(session, check.student_id)
        if student is None:
            raise AppException("核查学生不存在", status_code=409)
        lends = await stock_order_service.outstanding_lends_for_party(session, org_id=check.org_id, party_id=student.party_id)
        if lends:
            raise AppException("学生仍有未归还库存借出物品，请先在库存系统完成归还", status_code=409)
        from app.modules.asset_management.service import service as assets
        user_id = await repo.student_user_id(session, student)
        if await assets.has_custody_for_user(session, org_id=check.org_id, user_id=user_id):
            raise AppException("学生仍有保管资产，请先通过资产交接完成归还或责任转移", status_code=409)


exit_asset_check_service = ExitAssetCheckService()


async def _can_read_files(session, user, check_id) -> bool:
    return (
        await repo.get(session, check_id, user, "student:exit:asset_check:view")
    ) is not None


register_file_access(FILE_BUSINESS_TYPE, _can_read_files)
