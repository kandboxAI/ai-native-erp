"""教育学费（L3 教育向）HTTP 接口，挂在 ``education`` 路由下，完整路径 ``/api/education/fee``。

- L2 通用引擎接口在 ``app/modules/ar/api.py``（``/api/ar/*``）。
- 本文件提供带学生/班级/专业维度的报表与「学期批量出账」「缴费登记」，全部经 L2 公开服务写 ``ar_`` 表。

权限：
- 读 → ``education:fee:view``（受数据范围收窄）；汇总/进度另需 ``ar_report:view``；
- 学期出账 → ``education:fee:plan``；
- 登记缴费 → **``ar_payment:manage``**（需求 87：仅财务有权登记）；
- 导出 → 在读权限之上再叠加 ``ar_report:export``（需求 85 / 87 · 缺口 F-3）。
"""

from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response
from app.framework.export.attachment_headers import binary_attachment_disposition
from app.framework.export.limits import DEFAULT_EXPORT_ROWS, MAX_EXPORT_ROWS
from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE

from .fee_export import EXPORT_TYPES, export_fee
from .fee_schemas import (
    ArrearsQuery,
    FeePaymentAllocate,
    FeePaymentCreate,
    FeePaymentQuery,
    FeeProgressQuery,
    FeeStandardWithScopeCreate,
    FeeStandardWithScopeQuery,
    FeeStandardWithScopeUpdate,
    StudentBillQuery,
    TermBillIssue, MonthBillIssue,
)
from .fee_service import service

router = APIRouter(prefix="/fee", tags=["education:fee"])


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_permissions(["education:fee:view"]))):
    return success_response(await service.options(user))


@router.get("/standard-choices")
async def standard_choices(
    bill_date: date, term_id: UUID | None = None,
    month: date | None = None, org_id: UUID | None = None,
    keyword: str = Query(default="", max_length=128),
    page: int = Query(default=1, ge=1), page_size: int = Query(default=20, ge=1, le=100),
    user: AuthenticatedUser = Depends(require_permissions(["education:fee:plan"])),
):
    return success_response(await service.standard_choices(user, term_id=term_id, bill_date=bill_date,
        month=month, org_id=org_id, keyword=keyword, page=page, page_size=page_size))


@router.get("/standards")
async def fee_standard_list(
    query: FeeStandardWithScopeQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_standard:list"])),
):
    """收费标准列表（含教育适用范围）。"""
    return success_response(await service.fee_standard_list(query, user))


@router.post("/standards")
async def fee_standard_create(
    body: FeeStandardWithScopeCreate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_standard:manage"])),
):
    raise AppException("请到学年收费安排中新增项目，日期由学年和学期自动确定", 409)


@router.get("/standards/{fee_standard_id}")
async def fee_standard_detail(
    fee_standard_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_standard:list"])),
):
    return success_response(await service.fee_standard_detail(fee_standard_id, user))


@router.delete("/standards/{fee_standard_id}")
async def fee_standard_delete(fee_standard_id: UUID, user: AuthenticatedUser = Depends(require_permissions(["ar_fee_standard:manage"]))):
    return success_response(await service.fee_standard_delete(fee_standard_id, user))


@router.put("/standards/{fee_standard_id}")
async def fee_standard_update(
    fee_standard_id: UUID,
    body: FeeStandardWithScopeUpdate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_fee_standard:manage"])),
):
    raise AppException("请到学年收费安排中编辑项目，并核对未出账部分", 409)


@router.get("/bills")
async def student_fee_list(
    query: StudentBillQuery = Query(),
    user: AuthenticatedUser = Depends(require_permissions(["education:fee:view"])),
):
    return success_response(await service.student_fee_list(query, user))


@router.get("/dashboard-summary")
async def fee_dashboard_summary(
    user: AuthenticatedUser = Depends(require_permissions(["education:fee:view", "ar_report:view"])),
):
    """经营看板学费单汇总：已收与未结余额，按双权限的数据范围收窄。"""
    return success_response(await service.dashboard_summary(user))


@router.post("/term-bills")
async def issue_term_bills(
    body: TermBillIssue,
    user: AuthenticatedUser = Depends(require_permissions(["education:fee:plan"])),
):
    raise AppException("旧学期出账入口已停用，请到学年收费安排生成本期账单", 409)


@router.post("/month-bills")
async def issue_month_bills(
    body: MonthBillIssue,
    user: AuthenticatedUser = Depends(require_permissions(["education:fee:plan"])),
):
    raise AppException("旧月度出账入口已停用，请到学年收费安排选择收费月份", 409)


@router.get("/payments")
async def payment_record_list(
    query: FeePaymentQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["education:fee:view"])),
):
    return success_response(await service.payment_record_list(query, user))


@router.post("/payments")
async def register_payment(
    body: FeePaymentCreate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:manage"])),
):
    """财务登记缴费记录（需求 87：登记区分线下/线上，由 ``pay_method_code`` 派生）。"""
    return success_response(await service.register_payment(body, user))


@router.get("/payments/{payment_id}/allocation-plan")
async def payment_allocation_plan(
    payment_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:list"])),
):
    """需求 87 收尾：手工核销视图——收款余额 / 可核销账单明细 / 已核销记录。

    登记缴费时关掉「自动核销」后收款整笔挂在预收余额上（账单已收金额为 0），
    财务在这里把余额核到具体明细上；核错了可冲回。
    """
    return success_response(await service.payment_allocation_plan(payment_id, user))


@router.post("/payments/{payment_id}/allocations")
async def allocate_payment(
    payment_id: UUID,
    body: FeePaymentAllocate,
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:manage"])),
):
    """手工核销：``items`` 为 ``[{bill_line_id, amount}]``，合计不得超过收款未核销余额。"""
    return success_response(await service.allocate_payment(payment_id, body, user))


@router.post("/allocations/{allocation_id}/reverse")
async def reverse_allocation(
    allocation_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["ar_payment:manage"])),
):
    """冲回一条核销（不删记录，写冲回时间；收款余额回到预收）。"""
    return success_response(await service.reverse_allocation(allocation_id, user))


@router.get("/progress")
async def fee_progress(
    query: FeeProgressQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["education:fee:view", "ar_report:view"])),
):
    """班级/学校维度收费进度（需求 85）。汇总口径需 ``ar_report:view``，避免任课教师看到收费总额。"""
    return success_response(await service.fee_progress(user, query))


@router.get("/term-plans")
async def term_plans(
    user: AuthenticatedUser = Depends(require_permissions(["education:fee:view", "ar_report:view"])),
):
    """学期出账看板（收费计划）：需 ``education:fee:view`` + ``ar_report:view`` 汇总双闸门。"""
    return success_response(await service.term_plans(user))


@router.get("/arrears")
async def arrears_list(
    query: ArrearsQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["education:fee:view"])),
):
    """欠费名单（需求 88：班主任仅本班，数据范围由 ``ar_bill`` 的 ``related`` 规则收窄）。"""
    return success_response(await service.arrears_list(query, user))


@router.get("/class-fee-status")
async def class_fee_status(
    class_id: UUID | None = None,
    user: AuthenticatedUser = Depends(require_any_permissions(["education:fee:class-status", "education:fee:view"])),
):
    """需求 88：班主任在小程序上查看本班学生的缴费 / 欠费状态。

    - 班级范围由**后端按班主任身份反查**（``edu_class_head_teacher``），不接受前端指定他班；
      担任多个班的班主任可用 ``class_id`` 在本人班级内切换。
    - **不返回任何金额**，只有状态与人数汇总（班主任不得查看收费总额）。
    """
    return success_response(await service.class_fee_status(user, class_id))


@router.get("/bills/{row_id}")
async def student_bill_detail(
    row_id: UUID,
    user: AuthenticatedUser = Depends(require_permissions(["education:fee:view"])),
):
    return success_response(await service.student_bill_detail(row_id, user))


# ══════════════════════════════════════════════════════════════════════════
# 导出（需求 85 / 87 · 缺口 F-3）
# ══════════════════════════════════════════════════════════════════════════
# 一条路由按 ``type`` 分发：导出筛选条件与对应列表页**完全一致**（复用同一个查询模型），
# 因此「页面上看到的」与「导出的」必然同口径。


@router.get("/export/{kind}")
async def export_fee_list(
    kind: str,
    user: AuthenticatedUser = Depends(
        require_permissions(["education:fee:view", "ar_report:export"])
    ),
    term_id: UUID | None = Query(default=None, description="学期"),
    class_id: UUID | None = Query(default=None, description="班级"),
    major_id: UUID | None = Query(default=None, description="专业"),
    status_code: str | None = Query(default=None, max_length=64, description="账单状态；字典 ar_bill_status"),
    status_codes: str | None = Query(default=None, max_length=512, description="多个账单状态，字典 ar_bill_status，逗号分隔"),
    is_dashboard_scope: bool = Query(default=False, description="沿用经营看板的数据范围"),
    pay_method_code: str | None = Query(default=None, max_length=64, description="缴费方式；字典 ar_pay_method"),
    paid_at_start: str | None = Query(default=None, description="到账起；ISO 日期时间"),
    paid_at_end: str | None = Query(default=None, description="到账止；ISO 日期时间"),
    only_arrears: bool = Query(default=False, description="只看未结清"),
    only_deferred: bool = Query(default=False, description="只看核定缓缴且未缴清，含到期未缴"),
    keyword: str | None = Query(default=None, max_length=128),
    limit: int = Query(
        default=DEFAULT_EXPORT_ROWS, ge=1, le=MAX_EXPORT_ROWS, description="单次导出行上限"
    ),
) -> Response:
    """按导出类型下载 Excel：``bills`` / ``arrears`` / ``payments`` / ``progress`` / ``term-plans``。

    - 权限 = 列表读权限 ``education:fee:view`` + ``ar_report:export``
      （沿用 ``catalog_fee.py`` 的口径：不另建 ``education:fee:export``，避免经内置角色的
      「教育模块只读」自动落到任课教师身上）。
    - 被上限截断时返回 ``X-Export-Truncated: 1`` 与 ``X-Export-Total``，前端据此提示。
    """
    if kind not in EXPORT_TYPES:
        raise AppException(
            f"不支持的导出类型：{kind}；可选 {'/'.join(sorted(EXPORT_TYPES))}", 400
        )

    filters: dict[str, Any] = {
        "term_id": term_id,
        "class_id": class_id,
        "major_id": major_id,
        "keyword": keyword,
    }
    if kind in ("bills", "arrears"):
        filters["status_code"] = status_code
        filters["only_arrears"] = only_arrears
    if kind == "bills":
        from pydantic import ValidationError
        filters["status_codes"] = status_codes
        filters["is_dashboard_scope"] = is_dashboard_scope
        filters["only_deferred"] = only_deferred
        try:
            filters = StudentBillQuery.model_validate(filters).model_dump()
        except ValidationError:
            raise AppException("学费单筛选条件格式不正确", 422) from None
    if kind == "payments":
        filters["pay_method_code"] = pay_method_code
        filters["paid_at_start"] = paid_at_start
        filters["paid_at_end"] = paid_at_end

    result = await export_fee(kind, user, filters, limit=limit)
    headers = {"Content-Disposition": binary_attachment_disposition(result.filename, ".xlsx")}
    headers["X-Export-Rows"] = str(result.rows)
    headers["X-Export-Total"] = str(result.total)
    if result.truncated:
        headers["X-Export-Truncated"] = "1"
    return Response(content=result.content, media_type=XLSX_MEDIA_TYPE, headers=headers)
