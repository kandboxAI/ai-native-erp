"""应收与计费（L2 ``ar``）HTTP 接口。

路径前缀 ``/api/ar``，与 ``education/fee_api.py``（``/api/education/fee``）分属 L2 / L3：
- 本文件是**行业无关**的应收引擎接口（账户、收费项目/标准、计费明细、出账、收款、退费、调整、统计）；
- 带学生/班级/专业维度的报表在 L3 教育模块（``/api/education/fee/*``）。

路由声明顺序注意：``/options``、``/summary`` 必须排在 ``/{row_id}`` 之前，否则会被路径参数吞掉。
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .schemas import (
    AccountCreate,
    AccountQuery,
    AccountUpdate,
    AdjustmentCreate,
    AdjustmentQuery,
    ApprovalDecision,
    BillGenerate,
    BillQuery,
    BillVoid,
    ChargeBatchCreate,
    ChargeQuery,
    FeeItemCreate,
    FeeItemQuery,
    FeeItemUpdate,
    FeeStandardCreate,
    FeeStandardQuery,
    FeeStandardUpdate,
    PaymentAllocate,
    PaymentCreate,
    PaymentQuery,
    PaymentVoid,
    ReceivableQuery,
    RefundCreate,
    RefundQuery,
)
from .service import service

router = APIRouter(prefix="/api/ar", tags=["ar"])


# ── 收费账户 ────────────────────────────────────────────────────────────────
@router.get("/accounts/options")
async def account_options(
    keyword: str | None = None,
    user: AuthenticatedUser = Depends(require_permissions(["ar_account:list"])),
):
    return success_response(await service.account_options(user, keyword))


@router.get("/accounts/summary")
async def account_summary(user: AuthenticatedUser = Depends(require_permissions(["ar_account:list"]))):
    return success_response(await service.account_status_summary(user))


@router.get("/accounts")
async def account_list(
    query: AccountQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_account:list"])),
):
    return success_response(await service.account_list(query, user))


@router.post("/accounts")
async def account_create(
    body: AccountCreate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_account:manage"])),
):
    return success_response(await service.account_create(body, user))


@router.get("/accounts/{row_id}")
async def account_detail(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_account:list"])),
):
    return success_response(await service.account_detail(row_id, user))


@router.put("/accounts/{row_id}")
async def account_update(
    row_id: UUID,
    body: AccountUpdate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_account:manage"])),
):
    return success_response(await service.account_update(row_id, body, user))


# ── 收费项目 ────────────────────────────────────────────────────────────────
@router.get("/fee-items")
async def fee_item_list(
    query: FeeItemQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_item:list"])),
):
    return success_response(await service.fee_item_list(query, user))


@router.post("/fee-items")
async def fee_item_create(
    body: FeeItemCreate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_item:manage"])),
):
    return success_response(await service.fee_item_create(body, user))


@router.get("/fee-items/{row_id}")
async def fee_item_detail(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_item:list"])),
):
    return success_response(await service.fee_item_detail(row_id, user))


@router.put("/fee-items/{row_id}")
async def fee_item_update(
    row_id: UUID,
    body: FeeItemUpdate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_item:manage"])),
):
    return success_response(await service.fee_item_update(row_id, body, user))


# ── 收费标准 ────────────────────────────────────────────────────────────────
@router.get("/fee-standards")
async def fee_standard_list(
    query: FeeStandardQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_standard:list"])),
):
    return success_response(await service.fee_standard_list(query, user))


@router.post("/fee-standards")
async def fee_standard_create(
    body: FeeStandardCreate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_standard:manage"])),
):
    return success_response(await service.fee_standard_create(body, user))


@router.get("/fee-standards/{row_id}")
async def fee_standard_detail(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_standard:list"])),
):
    return success_response(await service.fee_standard_detail(row_id, user))


@router.put("/fee-standards/{row_id}")
async def fee_standard_update(
    row_id: UUID,
    body: FeeStandardUpdate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_standard:manage"])),
):
    return success_response(await service.fee_standard_update(row_id, body, user))


# ── 计费明细 ────────────────────────────────────────────────────────────────
@router.get("/charges")
async def charge_list(
    query: ChargeQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_charge:list"])),
):
    return success_response(await service.charge_list(query, user))


@router.post("/charges/batch")
async def charge_batch_create(
    body: ChargeBatchCreate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_charge:manage"])),
):
    return success_response(await service.charge_batch_create(body, user))


@router.post("/charges/{row_id}/cancel")
async def charge_cancel(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_charge:manage"])),
):
    return success_response(await service.charge_cancel(row_id, user))


# ── 账单 ────────────────────────────────────────────────────────────────────
@router.get("/bills/summary")
async def bill_summary(
    query: BillQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_bill:list"])),
):
    return success_response(await service.bill_status_summary(user, query))


@router.get("/bills")
async def bill_list(
    query: BillQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_bill:list"])),
):
    return success_response(await service.bill_list(query, user))


@router.post("/bills/generate")
async def bill_generate(
    body: BillGenerate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_bill:manage"])),
):
    return success_response(await service.bill_generate(body, user))


@router.post("/bills/{row_id}/void")
async def bill_void(
    row_id: UUID,
    body: BillVoid,
    user: AuthenticatedUser = Depends(require_permissions(["ar_bill:manage"])),
):
    return success_response(await service.bill_void(row_id, body, user))


@router.get("/bills/{row_id}")
async def bill_detail(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_bill:list"])),
):
    return success_response(await service.bill_detail(row_id, user))


# ── 收款 ────────────────────────────────────────────────────────────────────
@router.get("/payments")
async def payment_list(
    query: PaymentQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:list"])),
):
    return success_response(await service.payment_list(query, user))


@router.post("/payments")
async def payment_create(
    body: PaymentCreate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:manage"])),
):
    return success_response(await service.payment_create(body, user))


@router.post("/payments/{row_id}/void")
async def payment_void(
    row_id: UUID,
    body: PaymentVoid,
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:manage"])),
):
    return success_response(await service.payment_void(row_id, body.reason, user))


@router.get("/payments/{row_id}")
async def payment_detail(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:list"])),
):
    return success_response(await service.payment_detail(row_id, user))


@router.get("/payments/{row_id}/refund-sources")
async def payment_refund_sources(row_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["ar_refund:manage"]))):
    return success_response(await service.payment_refund_sources(row_id, user))


# ── 登记后手工核销（需求 87 收尾） ──────────────────────────────────────────
# 登记缴费时关掉「自动核销」后，收款会整笔挂在预收余额上（已收金额显示 0），
# 后续由财务在这里把余额核销到指定账单明细；核销错了可以冲回。
@router.get("/payments/{row_id}/allocation-plan")
async def payment_allocation_plan(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:list"])),
):
    """核销视图：收款余额 + 该账户下可核销的账单明细 + 已核销记录。"""
    return success_response(await service.allocation_plan(row_id, user))


@router.post("/payments/{row_id}/allocations")
async def payment_allocate(
    row_id: UUID,
    body: PaymentAllocate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:manage"])),
):
    """手工核销：`items` 为 `[{bill_line_id, amount}]`，合计不得超过收款未核销余额。"""
    return success_response(await service.allocate_payment(row_id, body.items, user))


@router.post("/allocations/{row_id}/reverse")
async def allocation_reverse(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:manage"])),
):
    """冲回一条核销（不删记录，写冲回时间）。"""
    return success_response(await service.allocation_reverse(row_id, user))


# ── 账单调整（减免/奖学抵扣/政策免除） ────────────────────────────────────────
@router.get("/adjustments")
async def adjustment_list(
    query: AdjustmentQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_adjustment:list"])),
):
    return success_response(await service.adjustment_list(query, user))


@router.post("/adjustments")
async def adjustment_create(
    body: AdjustmentCreate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_adjustment:manage"])),
):
    return success_response(await service.adjustment_create(body, user))


@router.post("/adjustments/{row_id}/decide")
async def adjustment_decide(
    row_id: UUID,
    body: ApprovalDecision,
    user: AuthenticatedUser = Depends(require_permissions(["ar_adjustment:manage"])),
):
    return success_response(await service.adjustment_decide(row_id, body, user))


# ── 退费 ────────────────────────────────────────────────────────────────────
@router.get("/refunds")
async def refund_list(
    query: RefundQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_refund:list"])),
):
    return success_response(await service.refund_list(query, user))


@router.post("/refunds")
async def refund_create(
    body: RefundCreate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_refund:manage"])),
):
    return success_response(await service.refund_create(body, user))


@router.post("/refunds/{row_id}/complete")
async def refund_complete(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_refund:manage"])),
):
    return success_response(await service.refund_complete(row_id, user))


@router.post("/refunds/{row_id}/void")
async def refund_void(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_refund:manage"])),
):
    return success_response(await service.refund_void(row_id, user))


# ── L2 统计 ─────────────────────────────────────────────────────────────────
@router.get("/summary")
async def receivable_summary(
    query: ReceivableQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_report:view"])),
):
    return success_response(await service.summary(user, query))


from app.modules.operation_log.policy import SensitiveAuditRule, register_sensitive_rule

for _route in router.routes:
    if not getattr(_route, "methods", None):
        continue
    _part = _route.path.removeprefix("/api/ar/").split("/")[0]
    _target = {"payments": "ar_payment", "refunds": "ar_refund", "adjustments": "ar_adjustment",
               "accounts": "ar_account", "allocations": "ar_payment"}.get(_part, "ar_bill")
    _label = {"ar_payment": "收款及核销", "ar_refund": "退费", "ar_adjustment": "账单调整",
              "ar_account": "收费账户", "ar_bill": "收费账单及配置"}[_target]
    register_sensitive_rule(SensitiveAuditRule(_route.path, frozenset(_route.methods), "ar", _target, _label))
