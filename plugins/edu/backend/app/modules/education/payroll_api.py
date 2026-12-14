"""教师薪酬与工资核算 HTTP 接口，完整路径 ``/api/education/payroll``。

需求 84 后半段：「结合教师入职时间、薪酬标准、考勤与课时标准，由系统自动核算教师工资
（直接算出结果），与教务科相关需求联动。」

权限
----
- ``education:payroll:view`` 查看工资单 / 薪酬标准 / 扣款规则；
- ``education:payroll:standard`` 维护薪酬标准与扣款规则（新增 / 修改 / 删除）；
- ``education:payroll:calculate`` 执行核算；
- ``education:payroll:review`` 提交与审批工资单；
- ``education:payroll:export`` 导出工资表。
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.framework.export.attachment_headers import binary_attachment_disposition
from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE

from .payroll_schemas import (
    DeductRuleWrite,
    PayrollCalculateRequest,
    PayrollReview,
    PayrollSheetQuery,
    SalaryStandardQuery,
    SalaryStandardWrite,
)
from .payroll_service import (
    PERM_CALCULATE,
    PERM_EXPORT,
    PERM_REVIEW,
    PERM_STANDARD,
    PERM_VIEW,
    payroll_service as service,
)
from app.core.response import success_response

router = APIRouter(prefix="/payroll", tags=["education:payroll"])


# ══════════════════════ 薪酬标准 ══════════════════════


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW]))):
    """下拉选项：已配薪酬标准的教师、工资单状态。"""
    return success_response(await service.options(user))


@router.get("/salary-standards")
async def salary_standards(
    query: SalaryStandardQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions([PERM_STANDARD])),
):
    """薪酬标准列表。"""
    return success_response(await service.list_standards(query, user))


@router.post("/salary-standards")
async def create_salary_standard(
    payload: SalaryStandardWrite,
    user: AuthenticatedUser = Depends(require_permissions([PERM_STANDARD])),
):
    """新增薪酬标准；自动关闭该教师上一条标准的失效日期（调薪语义）。"""
    return success_response(await service.save_standard(payload, user))


@router.put("/salary-standards/{standard_id}")
async def update_salary_standard(
    standard_id: str,
    payload: SalaryStandardWrite,
    user: AuthenticatedUser = Depends(require_permissions([PERM_STANDARD])),
):
    """修改薪酬标准（生效日期不可改；调薪请新增一条）。"""
    return success_response(await service.save_standard(payload, user, standard_id))


@router.delete("/salary-standards/{standard_id}")
async def delete_salary_standard(
    standard_id: str,
    user: AuthenticatedUser = Depends(require_permissions([PERM_STANDARD])),
):
    """删除薪酬标准；已被工资单引用时拒绝。"""
    await service.delete_standard(standard_id, user)
    return success_response({"id": standard_id})


# ══════════════════════ 考勤扣款规则 ══════════════════════


@router.get("/deduct-rules")
async def deduct_rules(user: AuthenticatedUser = Depends(require_permissions([PERM_STANDARD]))):
    """考勤扣款规则列表。"""
    return success_response(await service.list_rules(user))


@router.post("/deduct-rules")
async def create_deduct_rule(
    payload: DeductRuleWrite,
    user: AuthenticatedUser = Depends(require_permissions([PERM_STANDARD])),
):
    """新增扣款规则。"""
    return success_response(await service.save_rule(payload, user))


@router.put("/deduct-rules/{rule_id}")
async def update_deduct_rule(
    rule_id: str,
    payload: DeductRuleWrite,
    user: AuthenticatedUser = Depends(require_permissions([PERM_STANDARD])),
):
    """修改扣款规则。"""
    return success_response(await service.save_rule(payload, user, rule_id))


@router.delete("/deduct-rules/{rule_id}")
async def delete_deduct_rule(
    rule_id: str,
    user: AuthenticatedUser = Depends(require_permissions([PERM_STANDARD])),
):
    """删除扣款规则。"""
    await service.delete_rule(rule_id, user)
    return success_response({"id": rule_id})


@router.post("/deduct-rules/ensure-defaults")
async def ensure_default_rules(user: AuthenticatedUser = Depends(require_permissions([PERM_STANDARD]))):
    """落默认扣款规则（幂等）：缺勤按天扣 / 忘打卡每次 50 元免 3 次 / 事假按课时 / 病假按天。"""
    created = await service.ensure_default_rules(user.org_id)
    return success_response({"created": created})


# ══════════════════════ 核算 ══════════════════════


@router.post("/calculate")
async def calculate(
    payload: PayrollCalculateRequest,
    user: AuthenticatedUser = Depends(require_permissions([PERM_CALCULATE])),
):
    """核算某期间工资。课时单价 = 月薪 ÷ 当期实际排课课次；扣款按规则逐条计算并留明细。"""
    return success_response(await service.calculate(payload, user))


@router.post("/sheets/list")
async def list_sheets(
    payload: PayrollSheetQuery,
    user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW])),
):
    return success_response(await service.list_sheets(payload, user))


@router.get("/sheets/summary")
async def sheets_summary(
    query: PayrollSheetQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW])),
):
    """期间汇总：总应发 / 总扣款 / 总实发 / 人均实发。"""
    return success_response(await service.summary(query, user))


@router.get("/sheets/{sheet_id}")
async def sheet_detail(
    sheet_id: str,
    user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW])),
):
    """工资单详情，含逐条扣款明细与可读的扣款说明。"""
    return success_response(await service.sheet_detail(sheet_id, user))


@router.post("/sheets/{sheet_id}/submit")
async def submit_sheet(
    sheet_id: str,
    user: AuthenticatedUser = Depends(require_permissions([PERM_REVIEW])),
):
    """提交工资单待审批。"""
    return success_response(await service.submit(sheet_id, user))


@router.post("/sheets/{sheet_id}/review")
async def review_sheet(
    sheet_id: str,
    payload: PayrollReview,
    user: AuthenticatedUser = Depends(require_permissions([PERM_REVIEW])),
):
    """审批工资单；通过后通知相关人员。"""
    return success_response(await service.review(sheet_id, payload, user))


@router.post("/sheets/{sheet_id}/void")
async def void_sheet(
    sheet_id: str,
    user: AuthenticatedUser = Depends(require_permissions([PERM_REVIEW])),
):
    """作废工资单（已审批通过的不可作废）。"""
    return success_response(await service.void_sheet(sheet_id, user))


@router.get("/export")
async def export_sheets(
    query: PayrollSheetQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions([PERM_EXPORT])),
) -> Response:
    """导出工资表 XLSX（列与列表展示一致，金额为真数字可求和）。"""
    filename, content = await service.export(query, user)
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": binary_attachment_disposition(filename, ".xlsx")},
    )