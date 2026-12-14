"""学费（L3 教育向）演示数据：收费项目与标准、学生账户与学期账单、抽样缴费。

**为什么放在教育模块**：``tuition`` / ``accommodation`` / ``textbook`` 这些
``ar_fee_item_type`` 取值是**教育行业的字典取值**，由 ``education/catalog.py`` 的
``DICT_ITEMS`` 登记；L2（``ar``）只提供行业无关的引擎。因此「教育收费项目」的
演示数据理应由 L3 写入，符合 ``erp-layered-architecture`` 的自上而下依赖方向。

数据效果（供前端「学费单 / 缴费记录 / 收费进度 / 收费报表」页看到真实数据）：
- 3 个学期收费项目及标准、生活费月度标准、1 个学校收款户；
- 每名在籍学生一个收费账户 + 一张学期账单（学费 + 住宿费 + 教材费三行明细）；
- 账单抽样登记缴费：全额 / 部分 / 未缴 / 少量，覆盖三种账单状态。

可重复执行：出账按来源幂等，缴费用确定性交易号幂等。
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlmodel import select

from app.core.exceptions import AppException
from app.modules.ar.models import ArAccount, ArBill, ArFeeItem, ArFeeStandard
from app.modules.ar.service import service as ar_service
from app.modules.masterdata.models import MdParty

from .fee_models import EduFeeBill
from .fee_schemas import TermBillItem
from .fee_service import service as fee_service
from .models import EduStudent, EduTerm

# (项目编号, 名称, 类型, 可退, 单价)
DEMO_FEE_ITEMS = (
    ("ARFI-DEMO-0001", "学费", "tuition", True, Decimal("4800.00")),
    ("ARFI-DEMO-0002", "住宿费", "accommodation", True, Decimal("1200.00")),
    ("ARFI-DEMO-0003", "教材费", "textbook", False, Decimal("640.00")),
)
SCHOOL_ACCOUNT_NO = "SK-DEMO-0001"
LIVING_FEE_ITEM_NO = "ARFI-DEMO-0004"
LIVING_FEE_AMOUNT = Decimal("650.00")

# 缴费抽样比例：每 4 人一轮
PAYMENT_CYCLE = (
    Decimal("1.00"),  # 全额缴清
    Decimal("0.60"),  # 部分缴纳
    Decimal("0.00"),  # 未缴
    Decimal("0.30"),  # 少量缴纳
)
PAY_METHODS = ("wechat", "alipay", "bank_transfer", "cash")


async def _first(session, model, **filters):
    query = select(model)
    for field, value in filters.items():
        query = query.where(getattr(model, field) == value)
    return (await session.exec(query)).first()


async def _upsert(session, model, keys: dict, values: dict, ctx, org_id: UUID):
    row = await _first(session, model, **keys)
    if row is None:
        row = model(**keys, **values)
        if hasattr(row, "org_id"):
            row.org_id = org_id
        if hasattr(row, "created_by"):
            row.created_by = ctx.admin_user_id
            row.updated_by = ctx.admin_user_id
    else:
        for field, value in values.items():
            setattr(row, field, value)
        if hasattr(row, "updated_by"):
            row.updated_by = ctx.admin_user_id
    session.add(row)
    await session.flush()
    return row


async def _current_term(session, org_id: UUID) -> EduTerm | None:
    query = (
        select(EduTerm)
        .where(
            EduTerm.org_id == org_id,
            EduTerm.is_current.is_(True),
            EduTerm.deleted_at.is_(None),
        )
        .order_by(EduTerm.created_at)
    )
    return (await session.exec(query)).first()


async def _demo_org_id(session, ctx) -> UUID:
    """演示数据所在组织：与演示班级一致（没班级时退回根组织）。"""
    from .models import EduClass

    row = (
        await session.exec(
            select(EduClass.org_id).where(EduClass.deleted_at.is_(None)).order_by(EduClass.created_at)
        )
    ).first()
    return row or ctx.root_org_id


async def _priced_standards(session, org_id: UUID):
    """仅取学期标准用于学期演示账单；月度生活费独立出账。"""
    rows = (
        await session.exec(
            select(ArFeeItem, ArFeeStandard)
            .join(ArFeeStandard, ArFeeStandard.fee_item_id == ArFeeItem.id)
            .where(
                ArFeeItem.org_id == org_id,
                ArFeeItem.deleted_at.is_(None),
                ArFeeStandard.deleted_at.is_(None),
                ArFeeStandard.billing_cycle_code == "term",
            )
            .order_by(ArFeeItem.item_no, ArFeeStandard.valid_from.desc())
        )
    ).all()
    seen: dict = {}
    for item, standard in rows:
        seen.setdefault(item.id, (item, standard))
    return [seen[key] for key in sorted(seen, key=lambda k: seen[k][0].item_no)]


async def seed_monthly_living_fee(session, ctx, org_id: UUID) -> None:
    """只补生活费项目及月度标准；保留已有项目配置和手工月度标准。"""
    item = await _first(session, ArFeeItem, item_no=LIVING_FEE_ITEM_NO)
    if item is None:
        item = await _first(session, ArFeeItem, org_id=org_id, item_name="生活费", deleted_at=None)
    if item is None:
        item = await _upsert(session, ArFeeItem, {"item_no": LIVING_FEE_ITEM_NO}, {
            "org_id": org_id, "item_name": "生活费", "item_type_code": "other",
            "is_refundable": True, "is_deposit": False, "is_active": True,
        }, ctx, org_id)
    if item.org_id != org_id or item.deleted_at is not None or not item.is_active:
        print("  fee: 生活费项目已停用、删除或属于其他组织，保留现有配置")
        return
    existing = await _first(session, ArFeeStandard, fee_item_id=item.id, deleted_at=None)
    if existing is not None and existing.billing_cycle_code != "month":
        print("  fee: 生活费已有非月度标准，保留现有配置，请财务核对")
    if existing is None:
        await _upsert(session, ArFeeStandard, {"fee_item_id": item.id, "standard_name": "生活费月度标准", "billing_cycle_code": "month"}, {
            "org_id": org_id, "price_model_code": "flat", "unit_price": LIVING_FEE_AMOUNT,
            "currency_code": "CNY",
            "valid_from": date(date.today().year, 1, 1),
        }, ctx, org_id)


async def seed_fee_master(session, ctx, org_id: UUID) -> None:
    """收费项目 / 收费标准 / 学校收款户（幂等）。"""
    party = await _first(session, MdParty, display_name=f"{ctx.tenant.tenant_name}（学校）")
    if party is None:
        party = MdParty(party_type_code="organization", display_name=f"{ctx.tenant.tenant_name}（学校）")
        session.add(party)
        await session.flush()

    await _upsert(
        session,
        ArAccount,
        {"org_id": org_id, "account_no": SCHOOL_ACCOUNT_NO},
        {
            "account_name": "学校收款户",
            "account_type_code": "general",
            "party_id": party.id,
            "currency_code": "CNY",
            "status_code": "active",
            "opened_on": date.today(),
        },
        ctx,
        org_id,
    )
    for item_no, item_name, item_type, refundable, unit_price in DEMO_FEE_ITEMS:
        # 收费项目编号在租户内唯一（uk_ar_fee_item_item_no），因此只按编号判存在
        item = await _upsert(
            session,
            ArFeeItem,
            {"item_no": item_no},
            {
                "org_id": org_id,
                "item_name": item_name,
                "item_type_code": item_type,
                "is_refundable": refundable,
                "is_deposit": False,
                "is_active": True,
            },
            ctx,
            org_id,
        )
        await _upsert(
            session,
            ArFeeStandard,
            {"fee_item_id": item.id, "standard_name": f"{item_name}标准价"},
            {
                "org_id": org_id,
                "price_model_code": "flat",
                "unit_price": unit_price,
                "currency_code": "CNY",
                "billing_cycle_code": "term",
                "valid_from": date(date.today().year, 1, 1),
            },
            ctx,
            org_id,
        )

    await seed_monthly_living_fee(session, ctx, org_id)

    # 学校收款户（财务视角的收款方账户）
    if await _first(session, ArAccount, org_id=org_id, account_no=SCHOOL_ACCOUNT_NO) is None:
        session.add(
            ArAccount(
                org_id=org_id,
                account_no=SCHOOL_ACCOUNT_NO,
                account_name="学校收款户",
                account_type_code="general",
                party_id=party.id,
                currency_code="CNY",
                status_code="active",
                opened_on=date.today(),
                created_by=ctx.admin_user_id,
                updated_by=ctx.admin_user_id,
            )
        )
        await session.flush()
    print(f"  fee: 学期收费项目及标准 {len(DEMO_FEE_ITEMS)} 项 + 生活费月度标准已检查 + 收款户 1 个")


async def seed_demo(session, ctx) -> None:
    org_id = await _demo_org_id(session, ctx)
    await seed_fee_master(session, ctx, org_id)
    term = await _current_term(session, org_id)
    if term is None:
        print("  skip 学期账单演示：当前学期不存在；收费项目和标准已补齐")
        return

    priced = await _priced_standards(session, org_id)
    items = [
        TermBillItem(
            fee_item_id=item.id,
            fee_standard_id=standard.id,
            unit_price=standard.unit_price,
            quantity=Decimal("1"),
            description=f"{item.item_name}·{term.term_name}",
        )
        for item, standard in priced
    ]
    bill_date = term.start_date if term.start_date <= date.today() else date.today()
    try:
        result = await fee_service.issue_term_bills(
            session,
            org_id=org_id,
            term=term,
            items=items,
            bill_date=bill_date,
            due_date=bill_date + timedelta(days=30),
            created_by=ctx.admin_user_id,
        )
    except AppException as exc:
        if exc.status_code != 409 or not exc.message.startswith("该学期已出账"):
            raise
        print(f"  fee: 学期 {term.term_name} 已出账，跳过重复开票")
    else:
        print(
            f"  fee: 学期 {term.term_name} 出账 {result['bill_count']} 张 / "
            f"计费 {result['charge_count']} 条 / 应收 {result['total_amount']}"
        )

    # ── 缴费抽样（确定性，可重复执行） ──
    bills = (
        await session.exec(
            select(ArBill, EduStudent.party_id)
            .join(EduFeeBill, EduFeeBill.bill_id == ArBill.id)
            .join(EduStudent, EduStudent.id == EduFeeBill.student_id)
            .where(ArBill.org_id == org_id, ArBill.status_code.not_in(("draft", "voided")))
            .order_by(ArBill.bill_no)
        )
    ).all()
    paid_count = 0
    for index, (bill, payer_party_id) in enumerate(bills):
        ratio = PAYMENT_CYCLE[index % len(PAYMENT_CYCLE)]
        if ratio <= 0:
            continue
        outstanding = Decimal(str(bill.balance_amount or 0))
        if outstanding <= 0:
            continue
        amount = min((Decimal(str(bill.total_amount)) * ratio).quantize(Decimal("0.01")), outstanding)
        if amount <= 0:
            continue
        await ar_service.record_payment(
            session,
            org_id=org_id,
            account_id=bill.account_id,
            amount=amount,
            pay_method_code=PAY_METHODS[index % len(PAY_METHODS)],
            payer_party_id=payer_party_id,
            payer_name=f"{bill.bill_no}-演示缴费",
            channel_trade_no=f"DEMO-{bill.bill_no}",
            auto_allocate=True,
            created_by=ctx.admin_user_id,
        )
        paid_count += 1
    if paid_count:
        print(f"  fee: 登记演示缴费 {paid_count} 笔")


__all__ = ["seed_demo"]
