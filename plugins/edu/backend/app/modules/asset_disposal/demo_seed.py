"""资产管理一期演示数据。

依赖 inventory 演示种子先创建共享物料。所有资产状态和业务流水均通过公开
Service 生成；固定位置编号、资产编号和关联业务记录用于保证重复执行幂等。
"""

from __future__ import annotations

import base64
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.framework.catalog import collect_catalog
from app.framework.datetime_local import local_now
from app.modules.asset_disposal.models import AssetDisposal
from app.modules.asset_disposal.schemas import DisposalComplete, RepairToDisposal
from app.modules.asset_disposal.service import SCENE_DEVICE, service as disposal_service
from app.modules.department.models import SysDepartment
from app.modules.inventory.constants import GENERAL_WAREHOUSE_NO, STOCK_AVAILABLE
from app.modules.inventory.models import InvStockBalance, InvWarehouse, MdItem
from app.modules.inventory_requisition.models import InvMaterialRequisition
from app.modules.inventory_requisition.schemas import (
    RequisitionCreate,
    RequisitionDecision,
    RequisitionIssue,
    RequisitionLineCreate,
)
from app.modules.inventory_requisition.service import service as requisition_service
from app.modules.file.service import service as file_service
from app.modules.location.schemas import LocationCreate
from app.modules.location.service import service as location_service
from app.modules.repair_order.models import LogRepairOrder
from app.modules.repair_order.schemas import RepairOrderCreate
from app.modules.repair_order.service import SCENE_REPORT, service as repair_service
from app.modules.user_profile.models import SysUser

from app.modules.asset_management.models import AssetRegister
from app.modules.asset_management.schemas import (
    AssetRegisterCreate,
    AssetRegisterTransfer,
    AssetRegistrationConfirm,
)
from app.modules.asset_management.service import service as asset_service

DEMO_ORDER = 60
DEMO_REMARK = "演示：资产管理一期业务流程"
DEMO_REQUISITION_PURPOSE = "演示：实训室开课耗材领用"
DEMO_REPAIR_PHOTO = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

LOCATION_SPECS = (
    ("AS-DEMO-CAMPUS", "演示校园", "campus"),
    ("AS-DEMO-BLDG-1", "实训教学楼", "building"),
    ("AS-DEMO-LAB-301", "智能制造实训室 301", "room"),
    ("AS-DEMO-DORM-A201", "A栋 201 宿舍", "room"),
    ("AS-DEMO-WH", "后勤资产暂存区", "room"),
    ("AS-DEMO-OFFICE", "后勤科办公室", "room"),
)

REQUIRED_ITEM_NOS = {
    "desk": "WL-DEMO-TRAIN-DESK",
    "chair": "WL-DEMO-TRAIN-CHAIR",
    "bed": "WL-DEMO-DORM-BED",
    "dorm_desk": "WL-DEMO-DORM-DESK",
    "projector": "WL-DEMO-PROJ",
    "aircon": "WL-DEMO-AIRCON",
    "computer": "WL-DEMO-COMPUTER",
    "copy_paper": "WL-DEMO-A4",
    "pen": "WL-DEMO-PEN",
    "disinfectant": "WL-DEMO-DISINF",
}


def _actor(ctx, account: SysUser) -> AuthenticatedUser:
    permissions = [item.key for item in collect_catalog().permissions]
    return AuthenticatedUser(
        auth_user_id=account.auth_user_id,
        tenant_id=ctx.tenant.id,
        tenant_no=ctx.tenant.tenant_no,
        tenant_schema=ctx.schema,
        user_id=account.id,
        org_id=account.org_id,
        org_ids=[account.org_id],
        org_access_mode_code="all",
        display_name=account.display_name,
        data_scope_code="all",
        permissions=permissions,
        permission_scopes={key: "all" for key in permissions},
    )


async def _locations(actor: AuthenticatedUser) -> dict[str, UUID]:
    locations = await location_service.choices(actor, "md_location:manage", actor.org_id)
    existing = {row["location_no"]: row for row in locations["items"]}
    result = {}
    for location_no, location_name, location_type_code in LOCATION_SPECS:
        row = existing.get(location_no)
        if row is not None:
            if not row["is_selectable"]:
                raise RuntimeError(f"请在位置信息中启用演示位置：{location_no}")
            result[location_no] = UUID(row["id"])
            continue
        created = await location_service.save(
            LocationCreate(
                org_id=actor.org_id,
                location_no=location_no,
                location_name=location_name,
                location_type_code=location_type_code,
                latitude=Decimal("27.2389"),
                longitude=Decimal("111.4677"),
                remark=DEMO_REMARK,
            ),
            actor,
        )
        result[location_no] = UUID(created["id"])
    return result


async def _confirm_registration(actor: AuthenticatedUser, asset: dict, management_mode: str) -> dict:
    if asset.get("registration_status_code") == "confirmed":
        return asset
    return await asset_service.confirm_registration(
        management_mode,
        UUID(asset["id"]),
        AssetRegistrationConfirm(expected_version=asset["version_no"]),
        actor,
    )


async def _location_assets(
    session: AsyncSession,
    actor: AuthenticatedUser,
    locations: dict[str, UUID],
    items: dict[str, MdItem],
    department_id: UUID,
) -> None:
    """家具演示也逐件编号；已有记录不覆盖，不再新增无编号数量台账。"""
    specs = [
        ("AS-DEMO-LAB-301", "desk", 55, "furniture"),
        ("AS-DEMO-LAB-301", "chair", 55, "furniture"),
        ("AS-DEMO-DORM-A201", "bed", 8, "dormitory_facility"),
        ("AS-DEMO-DORM-A201", "dorm_desk", 8, "dormitory_facility"),
        ("AS-DEMO-WH", "dorm_desk", 2, "dormitory_facility"),
    ]
    for location_no, item_key, quantity, asset_type in specs:
        for index in range(1, quantity + 1):
            asset, _ = await _register(session, actor, locations, items[item_key],
                asset_no=f"ZC-DEMO-{item_key.upper()}-{location_no}-{index:03}",
                serial_no="", location_no=location_no, amount="0.00",
                department_id=department_id, asset_type_code=asset_type)
            await _confirm_registration(actor, asset, "individual")


async def _register(
    session: AsyncSession,
    actor: AuthenticatedUser,
    locations: dict[str, UUID],
    item: MdItem,
    *,
    asset_no: str,
    serial_no: str,
    location_no: str,
    amount: str,
    department_id: UUID,
    asset_type_code: str = "equipment",
) -> tuple[dict, bool]:
    row = (
        await session.exec(
            select(AssetRegister).where(
                AssetRegister.org_id == actor.org_id,
                AssetRegister.asset_no == asset_no,
                AssetRegister.deleted_at.is_(None),
            )
        )
    ).first()
    await session.commit()
    if row is not None:
        return {
            "id": str(row.id),
            "asset_no": row.asset_no,
            "registration_status_code": row.registration_status_code,
            "version_no": row.version_no,
            "status_code": row.status_code,
            "location_id": str(row.location_id),
        }, False
    result = await asset_service.create_register(
        AssetRegisterCreate(
            org_id=actor.org_id,
            asset_no=asset_no,
            item_id=item.id,
            asset_type_code=asset_type_code,
            department_id=department_id,
            serial_no=serial_no,
            location_id=locations[location_no],
            custodian_user_id=actor.user_id,
            acquired_date=local_now().date() - timedelta(days=180),
            original_amount=Decimal(amount),
            remark=DEMO_REMARK,
        ),
        actor,
    )
    return result, True


async def _single_assets(
    session: AsyncSession,
    actor: AuthenticatedUser,
    locations: dict[str, UUID],
    items: dict[str, MdItem],
    department_id: UUID,
) -> None:
    projector, projector_created = await _register(
        session,
        actor,
        locations,
        items["projector"],
        department_id=department_id,
        asset_no="ZC-DEMO-PROJ-001",
        serial_no="DEMO-PROJ-2026-001",
        location_no="AS-DEMO-WH",
        amount="2600.00",
    )
    projector = await _confirm_registration(actor, projector, "individual")
    if projector_created:
        await asset_service.transfer_register(
            UUID(projector["id"]),
            AssetRegisterTransfer(
                expected_version=projector["version_no"],
                location_id=locations["AS-DEMO-LAB-301"],
                reason="演示：投影仪领用到实训室",
            ),
            actor,
        )

    aircon, _ = await _register(
        session,
        actor,
        locations,
        items["aircon"],
        department_id=department_id,
        asset_no="ZC-DEMO-AIR-001",
        serial_no="DEMO-AIR-2026-001",
        location_no="AS-DEMO-LAB-301",
        amount="3200.00",
    )
    aircon = await _confirm_registration(actor, aircon, "individual")
    await _ensure_processing_repair(session, actor, aircon, "空调制冷效果明显下降，室内温度无法达到设定值")

    computer, _ = await _register(
        session,
        actor,
        locations,
        items["computer"],
        department_id=department_id,
        asset_no="ZC-DEMO-PC-001",
        serial_no="DEMO-PC-2019-018",
        location_no="AS-DEMO-LAB-301",
        amount="4600.00",
    )
    computer = await _confirm_registration(actor, computer, "individual")
    await _ensure_disposed_from_repair(session, actor, computer)


async def _repair_for_asset(session: AsyncSession, asset_id: UUID) -> LogRepairOrder | None:
    row = (
        await session.exec(
            select(LogRepairOrder)
            .where(LogRepairOrder.asset_id == asset_id)
            .order_by(LogRepairOrder.created_at.desc())
            .limit(1)
        )
    ).first()
    await session.commit()
    return row


async def _create_repair(actor: AuthenticatedUser, asset: dict, fault: str):
    photo = await file_service.upload_bytes(
        scene_code=SCENE_REPORT,
        file_name="demo-repair-site.png",
        content_type="image/png",
        content=DEMO_REPAIR_PHOTO,
        user=actor,
    )
    return await repair_service.create(
        RepairOrderCreate(
            asset_id=UUID(asset["id"]),
            report_image_ids=[UUID(photo["id"])],
            device_name="演示设备",
            category_code="teaching",
            asset_no=asset["asset_no"],
            location_detail="资产台账登记位置",
            fault_description=fault,
            urgency_code="urgent",
            contact_name=actor.display_name or "管理员",
            contact_phone="",
        ).model_dump(),
        actor,
    )


async def _ensure_processing_repair(
    session: AsyncSession,
    actor: AuthenticatedUser,
    asset: dict,
    fault: str,
) -> None:
    repair = await _repair_for_asset(session, UUID(asset["id"]))
    if repair is None:
        created = await _create_repair(actor, asset, fault)
        await repair_service.accept(
            created.id,
            {
                "version_no": created.version_no,
                "handler_name": "后勤维修组",
                "expected_completed_at": None,
                "note": "演示：已受理，正在检查制冷系统",
            },
            actor,
        )
    elif repair.status_code == "pending":
        await repair_service.accept(
            repair.id,
            {
                "version_no": repair.version_no,
                "handler_name": "后勤维修组",
                "expected_completed_at": None,
                "note": "演示：已受理，正在检查制冷系统",
            },
            actor,
        )


async def _ensure_disposed_from_repair(
    session: AsyncSession,
    actor: AuthenticatedUser,
    asset: dict,
) -> None:
    asset_id = UUID(asset["id"])
    disposal = (
        await session.exec(
            select(AssetDisposal)
            .where(AssetDisposal.asset_id == asset_id)
            .order_by(AssetDisposal.created_at.desc())
            .limit(1)
        )
    ).first()
    await session.commit()
    if disposal is not None:
        if disposal.status_code == "pending_disposal":
            await disposal_service.complete(
                disposal.id,
                DisposalComplete(
                    expected_version=disposal.version,
                    disposal_method_code="recycle",
                    disposal_date=local_now().date(),
                    handler_name="后勤资产管理员",
                    disposal_note="演示：硬盘拆除销毁，其余部件交由合规回收单位处理",
                ),
                actor,
            )
        return

    repair = await _repair_for_asset(session, asset_id)
    if repair is None:
        created = await _create_repair(actor, asset, "主板多次维修后仍无法启动，已超过经济维修价值")
        repair_id = created.id
        repair_version = created.version_no
    elif repair.status_code in {"pending", "processing", "outsourced"}:
        repair_id = repair.id
        repair_version = repair.version_no
    else:
        return

    disposal_photo = await file_service.upload_bytes(
        scene_code=SCENE_DEVICE,
        file_name="demo-disposal-device.png",
        content_type="image/png",
        content=DEMO_REPAIR_PHOTO,
        user=actor,
    )
    created_disposal = await disposal_service.from_repair(
        repair_id,
        RepairToDisposal(
            version_no=repair_version,
            brand_model="教学台式机 i5/16GB/512GB",
            disposal_reason="演示：设备老化且主板故障，维修费用超过残值",
            assessment_note="后勤维修组鉴定：建议报废并按电子设备规范回收",
            remark=DEMO_REMARK,
            image_ids=[UUID(disposal_photo["id"])],
        ),
        actor,
    )
    await disposal_service.complete(
        UUID(created_disposal["id"]),
        DisposalComplete(
            expected_version=created_disposal["version_no"],
            disposal_method_code="recycle",
            disposal_date=local_now().date(),
            handler_name="后勤资产管理员",
            disposal_note="演示：硬盘拆除销毁，其余部件交由合规回收单位处理",
        ),
        actor,
    )


async def _material_requisition(
    session: AsyncSession,
    ctx,
    items: dict[str, MdItem],
) -> None:
    existing = (
        await session.exec(
            select(InvMaterialRequisition)
            .where(InvMaterialRequisition.purpose == DEMO_REQUISITION_PURPOSE)
            .order_by(InvMaterialRequisition.created_at.desc())
            .limit(1)
        )
    ).first()
    if existing is None:
        warehouse = (
            await session.exec(
                select(InvWarehouse)
                .join(InvStockBalance, InvStockBalance.warehouse_id == InvWarehouse.id)
                .where(
                    InvWarehouse.warehouse_no == GENERAL_WAREHOUSE_NO,
                    InvWarehouse.deleted_at.is_(None),
                    InvWarehouse.is_active.is_(True),
                    InvStockBalance.item_id == items["copy_paper"].id,
                    InvStockBalance.stock_status_code == STOCK_AVAILABLE,
                    InvStockBalance.quantity - InvStockBalance.reserved_quantity >= Decimal("5"),
                )
                .limit(1)
            )
        ).first()
        if warehouse is None:
            raise RuntimeError("资产演示领用数据需要总仓库中 A4 复印纸的可用库存")
        account = (
            await session.exec(
                select(SysUser)
                .where(
                    SysUser.org_id == warehouse.org_id,
                    SysUser.auth_user_id.is_not(None),
                    SysUser.is_active.is_(True),
                    SysUser.deleted_at.is_(None),
                )
                .order_by((SysUser.display_name == "后勤科演示").desc(), SysUser.created_at)
                .limit(1)
            )
        ).first()
        if account is None:
            raise RuntimeError("资产演示领用数据需要库存所属组织内的有效用户")
        applicant = _actor(ctx, account)
        await session.commit()
        created = await requisition_service.create(
            RequisitionCreate(
                purpose=DEMO_REQUISITION_PURPOSE,
                lines=[
                    RequisitionLineCreate(item_id=items["copy_paper"].id, warehouse_id=warehouse.id, quantity=Decimal("5")),
                    RequisitionLineCreate(item_id=items["pen"].id, warehouse_id=warehouse.id, quantity=Decimal("2")),
                    RequisitionLineCreate(item_id=items["disinfectant"].id, warehouse_id=warehouse.id, quantity=Decimal("3")),
                ],
            ),
            applicant,
        )
        requests = created["requests"]
    else:
        account = await session.get(SysUser, existing.applicant_user_id)
        if account is None or account.auth_user_id is None:
            raise RuntimeError("资产演示领用申请的申请人账号不可用")
        applicant = _actor(ctx, account)
        requests = [{
            "id": str(existing.id),
            "status_code": existing.status_code,
            "version_no": existing.version_no,
        }]
        await session.commit()

    for request in requests:
        if request["status_code"] == "submitted":
            request = await requisition_service.approve(
                UUID(request["id"]),
                RequisitionDecision(version_no=request["version_no"], note="演示：同意领用"),
                applicant,
            )
        if request["status_code"] == "approved":
            await requisition_service.issue(
                UUID(request["id"]),
                RequisitionIssue(version_no=request["version_no"], note="演示：已从总务仓库发放"),
                applicant,
            )


async def seed_demo(session: AsyncSession, ctx) -> None:
    account = await session.get(SysUser, ctx.admin_user_id)
    if account is None or account.auth_user_id is None:
        raise RuntimeError("资产演示数据需要有效的租户管理员账号")
    actor = _actor(ctx, account)

    default_department = (
        await session.exec(
            select(SysDepartment)
            .where(
                SysDepartment.org_id == actor.org_id,
                SysDepartment.department_no == "logistics",
                SysDepartment.deleted_at.is_(None),
                SysDepartment.is_active.is_(True),
            )
            .limit(1)
        )
    ).first()
    if default_department is None:
        raise RuntimeError("资产演示数据需要先由 system 演示种子创建根组织后勤科")

    item_rows = (
        await session.exec(
            select(MdItem).where(
                MdItem.item_no.in_(list(REQUIRED_ITEM_NOS.values())),
                MdItem.deleted_at.is_(None),
                MdItem.is_active.is_(True),
            )
        )
    ).all()
    by_no = {row.item_no: row for row in item_rows}
    missing = sorted(set(REQUIRED_ITEM_NOS.values()) - set(by_no))
    if missing:
        raise RuntimeError(f"请先运行 inventory 演示种子，缺少物料：{', '.join(missing)}")
    items = {key: by_no[item_no] for key, item_no in REQUIRED_ITEM_NOS.items()}
    await session.commit()

    locations = await _locations(actor)
    await _location_assets(session, actor, locations, items, default_department.id)
    await _single_assets(session, actor, locations, items, default_department.id)
    await _material_requisition(session, ctx, items)
