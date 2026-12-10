from uuid import UUID

from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.ids import uuid7
from app.framework.db.session import get_session_context
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as file_service
from app.modules.repair_order.service import register_progress_image_provider, service as repair_service
from app.modules.asset_management.service import service as asset_service
from app.modules.user_profile.public import business_assignee_options, business_assignee_reference

from .models import AssetDisposal
from .repository import repository

BUSINESS_TYPE = "asset_disposal"
SCENE_DEVICE = "asset_disposal_device"
SCENE_RESULT = "asset_disposal_result"
register_file_scene(SCENE_DEVICE, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=6)
register_file_scene(SCENE_RESULT, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=6)


def clean(value):
    return (value.strip() or None) if isinstance(value, str) else value


async def _repair_disposal_progress_images(session, repair_order_id, progress_rows):
    """将报废单设备照片投影到来源维修工单的“转报废”时间线。"""
    rows = await repository.history_by_repair(session, repair_order_id)
    if not rows:
        return {}
    progress_ids = {item.id for item in progress_rows}
    mapping = {row.id: row.source_repair_progress_id for row in rows if row.source_repair_progress_id in progress_ids}
    legacy = next((row for row in reversed(rows) if row.source_repair_progress_id is None), None)
    progress = next((item for item in reversed(progress_rows)
                     if item.event_type_code == "scrapped" and item.id not in mapping.values()), None)
    if legacy is not None and progress is not None:
        mapping[legacy.id] = progress.id
    images = await file_service.items_for_business(
        session,
        BUSINESS_TYPE,
        list(mapping),
        scene_code=SCENE_DEVICE,
    )
    return {progress_id: images.get(disposal_id, []) for disposal_id, progress_id in mapping.items()}


register_progress_image_provider(_repair_disposal_progress_images)


class AssetDisposalService:
    async def assignee_options(self, org_id, user, permission, keyword="", *, receiver=True):
        if permission not in user.permissions:
            raise AppException("无权选择报废业务人员", 403)
        async with get_session_context() as session:
            if org_id is None:
                context = await repository.actor_context(session, user.user_id)
                if not context:
                    raise AppException("当前账号不可用", 403)
                org_id = context[0].org_id
            return await business_assignee_options(session, user, org_id, permission,
                required_permissions=("asset_disposal:complete", "repair_order:handle") if receiver else ("asset_disposal:complete",),
                keyword=keyword, require_department=receiver)

    async def _receive(self, session, row, receiver_user_id, user, permission):
        receiver = await business_assignee_reference(session, user, row.org_id, permission, receiver_user_id,
            required_permissions=("asset_disposal:complete", "repair_order:handle"), require_department=True)
        row.receiver_user_id, row.receiver_name_snapshot = receiver["id"], receiver["name"]
        row.receiver_department_id = receiver["department_id"]
        row.receiver_department_name_snapshot = receiver["department_name"]
        if row.asset_id:
            row.custody_event_id, row.custody_asset_version_no = await asset_service.receive_for_disposal(
                session, asset_id=row.asset_id, org_id=row.org_id, receiver=receiver,
                source_id=row.id, source_no=row.disposal_no, user=user, permission=permission)

    def _number(self):
        return f"BF-{local_now():%Y%m%d}-{str(uuid7()).replace('-', '')[-8:].upper()}"

    async def _item(self, session, row):
        device = await file_service.items_for_business(session, BUSINESS_TYPE, [row.id], scene_code=SCENE_DEVICE)
        result = await file_service.items_for_business(session, BUSINESS_TYPE, [row.id], scene_code=SCENE_RESULT)
        return {
            "id": str(row.id), "org_id": str(row.org_id), "disposal_no": row.disposal_no,
            "asset_id": str(row.asset_id) if row.asset_id else None,
            "receiver_user_id": str(row.receiver_user_id) if row.receiver_user_id else None,
            "receiver_name": row.receiver_name_snapshot,
            "receiver_department_id": str(row.receiver_department_id) if row.receiver_department_id else None,
            "receiver_department_name": row.receiver_department_name_snapshot,
            "custody_event_id": str(row.custody_event_id) if row.custody_event_id else None,
            "handler_user_id": str(row.handler_user_id) if row.handler_user_id else None,
            "repair_order_id": str(row.source_repair_order_id) if row.source_repair_order_id else None,
            "source_repair_progress_id": str(row.source_repair_progress_id) if row.source_repair_progress_id else None,
            "source_repair_order_no": row.source_repair_order_no_snapshot,
            "applicant_name_snapshot": row.applicant_name_snapshot, "device_name": row.device_name_snapshot,
            "category_code": row.category_code, "asset_no": row.asset_no_snapshot, "brand_model": row.brand_model_snapshot,
            "department_name": row.department_name_snapshot, "location_detail": row.location_snapshot,
            "disposal_reason": row.disposal_reason, "assessment_note": row.assessment_note, "remark": row.remark,
            "status_code": row.status_code, "disposal_method_code": row.disposal_method_code,
            "disposal_date": row.disposal_date.isoformat() if row.disposal_date else None,
            "handler_name": row.handler_name_snapshot, "disposal_note": row.disposal_note,
            "disposed_at": row.disposed_at.isoformat() if row.disposed_at else None,
            "voided_at": row.voided_at.isoformat() if row.voided_at else None, "void_reason": row.void_reason,
            "version_no": row.version, "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat(),
            "device_images": device.get(row.id, []), "disposal_images": result.get(row.id, []),
        }

    async def create(self, body, user):
        async with get_session_context() as session, session.begin():
            if not body.image_ids:
                raise AppException("请至少上传 1 张设备照片", 422)
            context = await repository.actor_context(session, user.user_id)
            if not context: raise AppException("当前账号不可用", 403)
            account, department = context
            org_id = ensure_org_access(user, account.org_id, "asset_disposal:create")
            data = body.model_dump(exclude={"image_ids"})
            asset = None
            if data.get("asset_id") is not None:
                asset = await asset_service.reference(
                    session,
                    data["asset_id"],
                    None,
                    user=user,
                    permission="asset_disposal:create",
                    for_update=True,
                )
                if asset is None:
                    raise AppException("关联资产不存在或不属于当前组织", 400)
                if asset["status_code"] == "disposed":
                    raise AppException("该资产已经报废", 409)
                if asset["status_code"] == "maintenance":
                    raise AppException("该资产正在维修，请从原维修工单转报废", 409)
                org_id = ensure_org_access(user, UUID(asset["org_id"]), "asset_disposal:create")
            row = AssetDisposal(org_id=org_id, disposal_no=self._number(), applicant_name_snapshot=user.display_name or account.display_name,
                asset_id=data.get("asset_id"), device_name_snapshot=asset["item_name"] if asset else data["device_name"].strip(),
                category_code=data["category_code"], asset_no_snapshot=asset["asset_no"] if asset else clean(data["asset_no"]),
                brand_model_snapshot=clean(data["brand_model"]), department_name_snapshot=(asset["department_name"] if asset else None) or clean(data["department_name"]) or department,
                location_snapshot=asset["location_name"] if asset else data["location_detail"].strip(), disposal_reason=data["disposal_reason"].strip(),
                assessment_note=clean(data["assessment_note"]), remark=clean(data["remark"]), created_by=user.user_id, updated_by=user.user_id)
            await repository.add(session, row)
            await self._receive(session, row, body.receiver_user_id, user, "asset_disposal:create")
            await file_service.bind(session, body.image_ids, user=user, org_id=org_id, scene_code=SCENE_DEVICE, business_type_code=BUSINESS_TYPE, business_id=row.id)
            result = await self._item(session, row)
        return result

    async def from_repair(self, repair_id, body, user):
        async with get_session_context() as session, session.begin():
            if not body.image_ids:
                raise AppException("请至少上传 1 张设备照片", 422)
            if await repository.by_repair(session, repair_id, active_only=True): raise AppException("该维修工单已生成报废记录", 409)
            number = self._number()
            repair, _previous, progress_id = await repair_service.mark_for_disposal(session, repair_id, body.version_no, user, number, body.disposal_reason)
            location = " · ".join(filter(None, [repair.campus_name, repair.building_name, repair.room_name, repair.location_detail]))
            row = AssetDisposal(org_id=repair.org_id, disposal_no=number, source_repair_order_id=repair.id, source_repair_progress_id=progress_id, source_repair_order_no_snapshot=repair.order_no,
                asset_id=repair.asset_id,
                applicant_name_snapshot=user.display_name or "当前用户", device_name_snapshot=repair.device_name, category_code=repair.category_code,
                asset_no_snapshot=repair.asset_no, brand_model_snapshot=clean(body.brand_model), department_name_snapshot=repair.reporter_department_name_snapshot,
                location_snapshot=location, disposal_reason=body.disposal_reason.strip(), assessment_note=clean(body.assessment_note), remark=clean(body.remark),
                created_by=user.user_id, updated_by=user.user_id)
            await repository.add(session, row)
            await self._receive(session, row, body.receiver_user_id, user, "asset_disposal:create")
            await file_service.bind(session, body.image_ids, user=user, org_id=row.org_id, scene_code=SCENE_DEVICE, business_type_code=BUSINESS_TYPE, business_id=row.id)
            result = await self._item(session, row)
        return result

    async def list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repository.list(session, params, user)
            return {"items": [await self._item(session, row) for row in rows], "total": total, "page": params.page, "page_size": params.page_size}

    async def summary(self, user):
        async with get_session_context() as session: return await repository.summary(session, user)

    async def detail(self, row_id, user):
        async with get_session_context() as session:
            row = await repository.get(session, row_id, user, "asset_disposal:detail")
            if not row: raise AppException("报废处置记录不存在", 404)
            return await self._item(session, row)

    async def update(self, row_id, body, user):
        async with get_session_context() as session, session.begin():
            row = await repository.get(session, row_id, user, "asset_disposal:update", True)
            if not row: raise AppException("报废处置记录不存在", 404)
            self._check(row, body.expected_version, {"pending_disposal"})
            data = body.model_dump(exclude={"expected_version"})
            for source, target in {"device_name":"device_name_snapshot","asset_no":"asset_no_snapshot","brand_model":"brand_model_snapshot","department_name":"department_name_snapshot","location_detail":"location_snapshot"}.items():
                setattr(row, target, clean(data.pop(source)))
            for key, value in data.items(): setattr(row, key, clean(value))
            self._touch(row, user.user_id); await repository.save(session, row)
            result = await self._item(session, row)
        return result

    async def complete(self, row_id, body, user):
        async with get_session_context() as session, session.begin():
            row = await repository.get(session, row_id, user, "asset_disposal:complete", True)
            if not row: raise AppException("报废处置记录不存在", 404)
            self._check(row, body.expected_version, {"pending_disposal"})
            if not row.receiver_user_id or (row.asset_id and not row.custody_event_id):
                if body.receiver_user_id is None:
                    raise AppException("旧报废记录尚未办理后勤接收，请先选择后勤接收账号", 422)
                await self._receive(session, row, body.receiver_user_id, user, "asset_disposal:complete")
            handler = await business_assignee_reference(session, user, row.org_id, "asset_disposal:complete", body.handler_user_id,
                required_permissions=("asset_disposal:complete",))
            row.status_code="disposed"; row.disposal_method_code=body.disposal_method_code; row.disposal_date=body.disposal_date
            row.handler_user_id = handler["id"]
            row.handler_name_snapshot=handler["name"]; row.disposal_note=body.disposal_note.strip(); row.disposed_at=local_now(); row.disposed_by=user.user_id
            self._touch(row,user.user_id); await repository.save(session,row)
            if row.asset_id:
                await asset_service.finish_disposal_custody(session, asset_id=row.asset_id, org_id=row.org_id,
                    event_id=row.custody_event_id, asset_version_no=row.custody_asset_version_no,
                    source_id=row.id, source_no=row.disposal_no, user=user, permission="asset_disposal:complete")
            await file_service.bind(session, body.image_ids, user=user, org_id=row.org_id, scene_code=SCENE_RESULT, business_type_code=BUSINESS_TYPE, business_id=row.id)
            result = await self._item(session, row)
        return result

    async def void(self, row_id, body, user):
        async with get_session_context() as session, session.begin():
            row = await repository.get(session,row_id,user,"asset_disposal:void",True)
            if not row: raise AppException("报废处置记录不存在",404)
            self._check(row,body.expected_version,{"pending_disposal"})
            if row.custody_event_id:
                await asset_service.finish_disposal_custody(session, asset_id=row.asset_id, org_id=row.org_id,
                    event_id=row.custody_event_id, asset_version_no=row.custody_asset_version_no,
                    source_id=row.id, source_no=row.disposal_no, user=user, permission="asset_disposal:void", restore=True)
            row.status_code="voided"; row.voided_at=local_now(); row.voided_by=user.user_id; row.void_reason=body.reason.strip()
            self._touch(row,user.user_id); await repository.save(session,row)
            if row.source_repair_order_id:
                await repair_service.restore_from_disposal(session,row.source_repair_order_id,user,(row.flex_form or {}).get("source_repair_status_code"),row.disposal_no,
                    source_progress_id=row.source_repair_progress_id)
            result = await self._item(session, row)
        return result

    @staticmethod
    def _check(row, version, states):
        if row.version != version: raise AppException("记录已更新，请刷新后重试",409)
        if row.status_code not in states: raise AppException("当前状态不允许该操作",409)

    @staticmethod
    def _touch(row,user_id):
        row.version += 1; row.updated_at=local_now(); row.updated_by=user_id


service = AssetDisposalService()


async def _can_read(session, user, business_id):
    return bool(await repository.get(session, business_id, user, "asset_disposal:detail"))


register_file_access(BUSINESS_TYPE, _can_read)
