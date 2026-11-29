"""MES 最小演示数据：只复用已有物料，不直接创建库存事实。"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256

from sqlmodel import select

from app.framework.db.models import utc_now
from app.modules.inventory.public import first_active_item
from app.modules.inventory.models import MdItem

from .archive_models import MesCustomer, MesProcess, MesProcessRequirement, MesProjectStage
from .models import MesWorkOrder, MesWorkOrderOperation
from .quotation_models import MesQuotation, MesQuotationEvent, MesQuotationLine
from .sales_order_models import MesSalesOrder, MesSalesOrderEvent, MesSalesOrderLine
from .models import MesProcessTemplate, MesProcessTemplateOperation

DEMO_ORDER = 80
DEMO_REMARK = "MES-DEMO"

EXCEPTION_DEMO_MARKER = "MES-EXCEPTION-DEMO-v1"
RELATION_DEMO_MARKER = "MES-RELATION-DEMO-v1"
EXCEPTION_DEMO_SCENARIOS = (
    ("MATERIAL", "【演示】铝合金毛坯待补料", "material_shortage", "pending", 8, False),
    ("EQUIPMENT", "【演示】CNC 主轴报警处理中", "equipment_failure", "in_progress", 4, True),
    ("QUALITY", "【演示】首件尺寸复测待确认", "quality_abnormal", "waiting_confirmation", 2, True),
    ("OVERDUE-MATERIAL", "【演示】关键材料补料已超时", "material_shortage", "pending", -2, True),
    ("OVERDUE-QUALITY", "【演示】表面毛刺整改已超时", "quality_abnormal", "in_progress", -1, True),
    ("CLOSED", "【演示】夹具定位异常已复核关闭", "other", "closed", -1, True),
)


async def _seed_relation_demo(session, ctx) -> None:
    """创建可追溯的客户、报价、销售单和工艺路线演示链路。"""
    item_rows = (
        await session.exec(
            select(MdItem).where(
                MdItem.item_no.in_(["WL-DEMO-TRAIN-DESK", "WL-DEMO-COMPUTER"]),
                MdItem.deleted_at.is_(None),
                MdItem.is_active.is_(True),
            )
        )
    ).all()
    items = {row.item_no: row for row in item_rows}
    if len(items) < 2:
        return

    now = utc_now()
    stage = (
        await session.exec(
            select(MesProjectStage).where(
                MesProjectStage.org_id == ctx.root_org_id,
                MesProjectStage.stage_no == "STG-DEMO-MACH",
                MesProjectStage.deleted_at.is_(None),
            )
        )
    ).first()
    if stage is None:
        stage = MesProjectStage(
            org_id=ctx.root_org_id,
            stage_no="STG-DEMO-MACH",
            stage_name="精密加工演示阶段",
            description="MES 关联演示数据的工艺阶段",
            created_by=ctx.admin_user_id,
            updated_by=ctx.admin_user_id,
            flex_form={"demo": True, "seed_key": RELATION_DEMO_MARKER},
        )
        session.add(stage)
        await session.flush()

    requirement = (
        await session.exec(
            select(MesProcessRequirement).where(
                MesProcessRequirement.org_id == ctx.root_org_id,
                MesProcessRequirement.requirement_no == "REQ-DEMO-STD",
                MesProcessRequirement.deleted_at.is_(None),
            )
        )
    ).first()
    if requirement is None:
        requirement = MesProcessRequirement(
            org_id=ctx.root_org_id,
            requirement_no="REQ-DEMO-STD",
            requirement_name="演示精加工标准",
            pricing_description="演示数据：精加工后进行外观和尺寸确认",
            description="MES 关联演示数据的工艺要求",
            created_by=ctx.admin_user_id,
            updated_by=ctx.admin_user_id,
            flex_form={"demo": True, "seed_key": RELATION_DEMO_MARKER},
        )
        session.add(requirement)
        await session.flush()

    process_specs = (
        ("PROC-DEMO-001", "铝合金支座精加工", "WL-DEMO-TRAIN-DESK"),
        ("PROC-DEMO-002", "电机安装板精加工", "WL-DEMO-COMPUTER"),
    )
    processes = {}
    for process_no, process_name, _item_no in process_specs:
        process = (
            await session.exec(
                select(MesProcess).where(
                    MesProcess.org_id == ctx.root_org_id,
                    MesProcess.process_no == process_no,
                    MesProcess.deleted_at.is_(None),
                )
            )
        ).first()
        if process is None:
            process = MesProcess(
                org_id=ctx.root_org_id,
                process_no=process_no,
                process_name=process_name,
                project_stage_id=stage.id,
                requirement_id=requirement.id,
                processing_type_code="in_house",
                is_quality_required=True,
                is_equipment_required=False,
                execution_kind_code="machining",
                description="MES 关联演示数据的可复用工艺档案",
                created_by=ctx.admin_user_id,
                updated_by=ctx.admin_user_id,
                flex_form={"demo": True, "seed_key": RELATION_DEMO_MARKER},
            )
            session.add(process)
            await session.flush()
        processes[process_no] = process

    template_specs = (
        ("TPL-DEMO-001", "铝合金支座演示路线", "WL-DEMO-TRAIN-DESK", "PROC-DEMO-001"),
        ("TPL-DEMO-002", "电机安装板演示路线", "WL-DEMO-COMPUTER", "PROC-DEMO-002"),
    )
    for template_no, template_name, item_no, process_no in template_specs:
        template = (
            await session.exec(
                select(MesProcessTemplate).where(
                    MesProcessTemplate.org_id == ctx.root_org_id,
                    MesProcessTemplate.template_no == template_no,
                    MesProcessTemplate.deleted_at.is_(None),
                )
            )
        ).first()
        if template is None:
            template = MesProcessTemplate(
                org_id=ctx.root_org_id,
                template_no=template_no,
                template_name=template_name,
                product_item_id=items[item_no].id,
                version_no=1,
                is_active=True,
                created_by=ctx.admin_user_id,
                updated_by=ctx.admin_user_id,
                flex_form={"demo": True, "seed_key": RELATION_DEMO_MARKER},
            )
            session.add(template)
            await session.flush()
            session.add(
                MesProcessTemplateOperation(
                    org_id=ctx.root_org_id,
                    template_id=template.id,
                    sequence_no=10,
                    operation_no="OP-010",
                    operation_name="CNC 精加工",
                    standard_minutes_per_unit=Decimal("12.5"),
                    process_id=processes[process_no].id,
                    requirement_id=requirement.id,
                    project_stage_id=stage.id,
                    stage_name_snapshot=stage.stage_name,
                    operation_description="演示工艺路线：完成基准面、孔位及外观确认",
                    work_center_name="演示加工中心",
                    workstation_name=f"演示工位-{template_no[-3:]}",
                    is_quality_required=True,
                    is_equipment_required_snapshot=False,
                    created_by=ctx.admin_user_id,
                    updated_by=ctx.admin_user_id,
                    flex_form={"demo": True, "seed_key": RELATION_DEMO_MARKER},
                )
            )

    customer_specs = (
        ("CUST-DEMO-001", "华南精密装备"),
        ("CUST-DEMO-002", "星河自动化"),
    )
    for index, (customer_no, customer_name) in enumerate(customer_specs, 1):
        customer = (
            await session.exec(
                select(MesCustomer).where(
                    MesCustomer.org_id == ctx.root_org_id,
                    MesCustomer.customer_no == customer_no,
                    MesCustomer.deleted_at.is_(None),
                )
            )
        ).first()
        if customer is None:
            customer = MesCustomer(
                org_id=ctx.root_org_id,
                customer_no=customer_no,
                customer_name=customer_name,
                reconciliation_mode_code="by_item",
                description="MES 关联演示客户；不代表真实客户资料",
                sort_no=index,
                created_by=ctx.admin_user_id,
                updated_by=ctx.admin_user_id,
                flex_form={"demo": True, "seed_key": RELATION_DEMO_MARKER},
            )
            session.add(customer)
            await session.flush()

        quote_no = f"BJ-DEMO-{index:03d}"
        quotation = (
            await session.exec(
                select(MesQuotation).where(
                    MesQuotation.org_id == ctx.root_org_id,
                    MesQuotation.quote_no == quote_no,
                    MesQuotation.revision == 1,
                    MesQuotation.deleted_at.is_(None),
                )
            )
        ).first()
        if quotation is not None:
            continue
        item_no = "WL-DEMO-TRAIN-DESK" if index == 1 else "WL-DEMO-COMPUTER"
        drawing_no = "CNC-DEMO-001" if index == 1 else "CNC-DEMO-002"
        unit_price = Decimal("128.00") if index == 1 else Decimal("186.00")
        quote_quantity = Decimal("100") if index == 1 else Decimal("60")
        quotation = MesQuotation(
            org_id=ctx.root_org_id,
            quote_no=quote_no,
            revision=1,
            version_no=5,
            title=f"{customer_name} · {drawing_no} 演示报价",
            customer_id=customer.id,
            customer_name_snapshot=customer.customer_name,
            currency="CNY",
            deadline=date.today() + timedelta(days=7),
            status_code="quoted",
            owner_user_id=ctx.admin_user_id,
            engineer_user_id=ctx.admin_user_id,
            note="【演示】报价已完成工程核价和最终审核，可用于创建客户订单。",
            created_by=ctx.admin_user_id,
            updated_by=ctx.admin_user_id,
            flex_form={"demo": True, "seed_key": RELATION_DEMO_MARKER},
        )
        session.add(quotation)
        await session.flush()
        line = MesQuotationLine(
            org_id=ctx.root_org_id,
            quotation_id=quotation.id,
            sequence_no=1,
            drawing_no=drawing_no,
            drawing_revision="A",
            description="铝合金精密加工件" if index == 1 else "电机安装精密板件",
            quantity=quote_quantity,
            unit_name="件",
            customer_material="6061-T6" if index == 1 else "45钢",
            quoted_material="6061-T6" if index == 1 else "45钢",
            weight_kg=Decimal("0.850") if index == 1 else Decimal("1.200"),
            unit_price=unit_price,
            lead_days=20 if index == 1 else 25,
            surface_treatment="本色阳极氧化" if index == 1 else "发黑",
            note="【演示】报价明细",
            engineering_note="【演示】已完成工程核价",
            created_by=ctx.admin_user_id,
            updated_by=ctx.admin_user_id,
            flex_form={"demo": True, "seed_key": RELATION_DEMO_MARKER},
        )
        session.add(line)
        await session.flush()
        for version_no, action in ((2, "submit"), (3, "finish"), (4, "approve"), (5, "final_approve")):
            session.add(
                MesQuotationEvent(
                    org_id=ctx.root_org_id,
                    quotation_id=quotation.id,
                    action_key=action,
                    version_no_snapshot=version_no,
                    note=f"【演示】{action}：保留报价流程关联记录",
                    created_by=ctx.admin_user_id,
                    created_at=now,
                )
            )

        order_no = f"SO-DEMO-{index:03d}"
        order = (
            await session.exec(
                select(MesSalesOrder).where(
                    MesSalesOrder.org_id == ctx.root_org_id,
                    MesSalesOrder.order_no == order_no,
                    MesSalesOrder.deleted_at.is_(None),
                )
            )
        ).first()
        if order is not None:
            continue
        order = MesSalesOrder(
            org_id=ctx.root_org_id,
            order_no=order_no,
            customer_id=customer.id,
            customer_name_snapshot=customer.customer_name,
            customer_po_no=f"PO-DEMO-{index:03d}",
            currency="CNY",
            status_code="approved",
            version_no=2,
            note="【演示】客户订单已确认并审核，尚未安排生产。",
            idempotency_key=f"{RELATION_DEMO_MARKER}:order:{index}",
            request_hash=sha256(f"{RELATION_DEMO_MARKER}:order:{index}".encode()).hexdigest(),
            created_by=ctx.admin_user_id,
            updated_by=ctx.admin_user_id,
            flex_form={"demo": True, "seed_key": RELATION_DEMO_MARKER},
        )
        session.add(order)
        await session.flush()
        order_quantity = Decimal("60") if index == 1 else Decimal("30")
        order_price = Decimal("120.00") if index == 1 else Decimal("175.00")
        order_line = MesSalesOrderLine(
            org_id=ctx.root_org_id,
            order_id=order.id,
            sequence_no=1,
            quotation_line_id=line.id,
            quote_no_snapshot=quotation.quote_no,
            quotation_revision_snapshot=quotation.revision,
            drawing_no_snapshot=line.drawing_no,
            drawing_revision_snapshot=line.drawing_revision,
            description_snapshot=line.description,
            material_snapshot=line.quoted_material,
            unit_name_snapshot=line.unit_name,
            quoted_quantity_snapshot=line.quantity,
            original_unit_price_snapshot=line.unit_price,
            quantity=order_quantity,
            unit_price=order_price,
            discount_rate=(order_price / line.unit_price).quantize(Decimal("0.0001")),
            due_date=date.today() + timedelta(days=30 + index * 5),
            adjustment_reason="【演示】按客户订单数量确认成交价",
            created_by=ctx.admin_user_id,
            updated_by=ctx.admin_user_id,
            flex_form={"demo": True, "seed_key": RELATION_DEMO_MARKER},
        )
        session.add(order_line)
        session.add_all(
            [
                MesSalesOrderEvent(
                    org_id=ctx.root_org_id,
                    order_id=order.id,
                    action_key="confirm",
                    note="【演示】客户确认成交",
                    created_by=ctx.admin_user_id,
                    created_at=now,
                ),
                MesSalesOrderEvent(
                    org_id=ctx.root_org_id,
                    order_id=order.id,
                    action_key="approve",
                    note="【演示】订单审核通过，待安排生产",
                    created_by=ctx.admin_user_id,
                    created_at=now,
                ),
            ]
        )
    await session.flush()


async def seed_exception_demo(session, *, org_id=None, work_order_no=None, apply=False, now=None):
    """独立显式演示入口；整批提交由调用方负责，不通过通知服务或生产状态机造数。"""
    from datetime import timedelta
    from hashlib import sha256
    from app.framework.db.models import utc_now
    from .exception_models import MesExceptionCase, MesExceptionEvent
    from .exception_demo_repository import exception_demo_repository as demo_repo
    now=now or utc_now()
    orders=await demo_repo.orders(session,org_id,work_order_no)
    if not orders: raise RuntimeError("没有可关联的 MES 演示工单；可显式用 --work-order-no 指定已确认的工单")
    organizations={row.org_id for row in orders}
    if len(organizations)!=1: raise RuntimeError("来源工单涉及多个组织，请用 --org-id 明确选择")
    org_id=orders[0].org_id
    users=await demo_repo.users(session,org_id)
    if not users: raise RuntimeError("来源组织没有活动租户用户，未写入")
    actor=next((row.created_by for row in orders if row.created_by in users),users[0])
    reviewer=next((identifier for identifier in users if identifier!=actor),None)
    numbers=[f"EX-DEMO-{entry[0]}" for entry in EXCEPTION_DEMO_SCENARIOS]
    existing=await demo_repo.existing(session,org_id,numbers)
    for row in existing.values():
        if not row.flex_form.get("demo") or row.flex_form.get("seed_key")!=EXCEPTION_DEMO_MARKER:
            raise RuntimeError(f"演示编号 {row.case_no} 已被其他记录占用；未覆盖")
    operations=await demo_repo.operations(session,org_id,[row.id for row in orders])
    result=dict(org_id=str(org_id),created=0,preserved=len(existing),skipped=[],items=[])
    for index,(key,title,kind,status,hours,assigned) in enumerate(EXCEPTION_DEMO_SCENARIOS):
        number=numbers[index]
        if number in existing: continue
        if status=="closed" and reviewer is None:
            result["skipped"].append("缺少第二名活动用户，跳过已关闭演示，不伪造本人复核")
            continue
        order=orders[index%len(orders)]
        row=MesExceptionCase(org_id=org_id,case_no=number,work_order_id=order.id,operation_id=operations.get(order.id),title=title,
            description=f"【演示】{EXCEPTION_DEMO_MARKER}；用于验证异常列表、责任处理及驾驶舱展示，不代表实际生产事故。",
            exception_type_code=kind,status_code=status,assigned_user_id=actor if assigned else None,due_at=now+timedelta(hours=hours),
            created_at=now-timedelta(hours=6),created_by=actor,updated_by=reviewer if status=="closed" else actor,
            idempotency_key=f"{EXCEPTION_DEMO_MARKER}:{org_id}:{key}",request_hash=sha256(f"{EXCEPTION_DEMO_MARKER}:{org_id}:{key}".encode()).hexdigest(),
            flex_form={"demo":True,"seed_key":EXCEPTION_DEMO_MARKER})
        records=[]
        def record(action,before,after,note,happened,by):
            records.append(MesExceptionEvent(org_id=org_id,case_id=row.id,action_code=action,from_status_code=before,to_status_code=after,
                note=f"【演示】{note}",assigned_user_id=row.assigned_user_id,due_at_snapshot=row.due_at,created_at=happened,created_by=by))
        record("created",None,"pending","登记制造异常",row.created_at,actor)
        if status in {"in_progress","waiting_confirmation","closed"}:
            record("start","pending","in_progress","已接手，检查影响范围与处理方案",now-timedelta(hours=5),actor)
            record("progress","in_progress","in_progress","已核对物料、设备或检验条件，保留处理进展",now-timedelta(hours=3),actor)
        if status in {"waiting_confirmation","closed"}:
            row.resolved_by=actor;row.resolved_at=now-timedelta(minutes=30)
            record("resolve","in_progress","waiting_confirmation","处理完成，复测结果符合要求，提交复核",row.resolved_at,actor)
        if status=="closed":
            row.closed_by=reviewer;row.closed_at=now-timedelta(minutes=15)
            record("approve","waiting_confirmation","closed","由另一名用户核对演示处理结果后关闭",row.closed_at,reviewer)
        row.version_no=len(records)
        row.updated_at=records[-1].created_at
        if apply:
            demo_repo.add(session,row);await session.flush()
            for entry in records: demo_repo.add(session,entry)
        result["created"]+=1
        result["items"].append(dict(case_no=number,title=title,status_code=status,work_order_no=order.work_order_no,events=len(records)))
    if apply: await session.flush()
    return result


async def seed_demo(session, ctx) -> None:
    await _seed_relation_demo(session, ctx)
    # JSONB 下标表达式需要显式转换为布尔值；直接与 True 比较会生成
    # ``jsonb = boolean``，PostgreSQL 无法执行。
    existing = (
        await session.exec(
            select(MesWorkOrder.id)
            .where(MesWorkOrder.flex_form["demo"].as_boolean() == True)  # noqa: E712
            .limit(1)
        )
    ).first()
    if existing is not None:
        return
    item = await first_active_item(session)
    if item is None:
        return
    work_order = MesWorkOrder(
        org_id=ctx.root_org_id,
        work_order_no="MO-DEMO-0001",
        product_item_id=item.id,
        product_item_no_snapshot=item.item_no,
        product_item_name_snapshot=item.item_name,
        unit_code=item.unit_code,
        planned_quantity=Decimal("10"),
        priority_code="normal",
        status_code="released",
        created_by=ctx.admin_user_id,
        updated_by=ctx.admin_user_id,
        flex_form={"demo": True, "remark": DEMO_REMARK},
    )
    session.add(work_order)
    await session.flush()
    session.add(
        MesWorkOrderOperation(
            org_id=ctx.root_org_id,
            work_order_id=work_order.id,
            operation_no="OP-010",
            operation_name_snapshot="装配报工演示",
            operation_description="手机端 Track-in、现场报工和 Track-out 演示任务",
            sequence_no=10,
            work_center_name_snapshot="演示装配车间",
            workstation_name_snapshot="演示工位 A",
            assigned_user_id=ctx.admin_user_id,
            planned_quantity=Decimal("10"),
            status_code="dispatched",
            priority_code="normal",
            created_by=ctx.admin_user_id,
            updated_by=ctx.admin_user_id,
        )
    )
