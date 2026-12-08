"""教务报表接口：``GET /api/education/report``（JSON）与 ``/report/export``（XLSX）。

与前端约定（``web/src/views/education/reports/index.vue`` + ``web/mock``）：

- 请求 ``?type=<report_type>``，返回 ``{columns: string[], rows: any[][]}``；
- 支持 ``term_id`` / ``class_id`` / ``exam_id`` / ``start`` / ``end`` / ``status`` 过滤参数；
- 权限：路由层放行「教务列表 **或** 学费查看」，具体闸门在服务层按报表类型判定——
  - 非学费类报表 → **``education:list``**；
  - 学费类报表（``student-fee`` / ``program-fee``）→ **``education:fee:view`` + ``ar_report:view``**（需求 88），
    导出时额外需要 **``ar_report:export``**。

  说明：财务室账号只有 ``ar_*`` / ``education:fee:*``，没有 ``education:list``；
  若路由层硬性要求 ``education:list``，财务打开收费报表会被整层 403。
"""

from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.auth.dependencies import require_any_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE, build_xlsx_bytes

from .report_service import REPORT_TYPES, service

router = APIRouter(prefix="/report", tags=["education:report"])

PERM_LIST = "education:list"
PERM_FEE_VIEW = "education:fee:view"

# 报表类型 → 中文名（用于导出文件名与工作表标题）
REPORT_LABELS: dict[str, str] = {
    "absent": "缺勤明细",
    "monthly-attendance": "月度考勤统计",
    "batch-attendance": "班级考勤汇总",
    "course-assessment": "课程考核成绩",
    "final-grades": "期末成绩汇总",
    "plan-status": "考试计划进度",
    "student-fee": "学生缴费明细",
    "program-fee": "专业缴费汇总",
    "contact": "家校联系方式",
}


def _filters(
    term_id: str | None,
    class_id: str | None,
    exam_id: str | None,
    start: date | None,
    end: date | None,
    status: str | None,
) -> dict[str, Any]:
    return {
        "term_id": term_id,
        "class_id": class_id,
        "exam_id": exam_id,
        "start": start,
        "end": end,
        "status": status,
    }


@router.get("")
async def education_report(
    type: str = Query(..., description="报表类型", examples=["student-fee"]),
    term_id: str | None = Query(default=None),
    class_id: str | None = Query(default=None),
    exam_id: str | None = Query(default=None),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    status: str | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(
        require_any_permissions([PERM_LIST, PERM_FEE_VIEW])
    ),
) -> dict[str, Any]:
    data = await service.report(type, current_user, **_filters(term_id, class_id, exam_id, start, end, status))
    return success_response(data)


@router.get("/export")
async def export_education_report(
    type: str = Query(..., description="报表类型"),
    term_id: str | None = Query(default=None),
    class_id: str | None = Query(default=None),
    exam_id: str | None = Query(default=None),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    status: str | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(
        require_any_permissions([PERM_LIST, PERM_FEE_VIEW])
    ),
) -> Response:
    data = await service.report(
        type,
        current_user,
        export=True,
        **_filters(term_id, class_id, exam_id, start, end, status),
    )
    columns: list[str] = list(data.get("columns") or [])
    rows: list[list[Any]] = list(data.get("rows") or [])
    records = [dict(zip(columns, row)) for row in rows]

    label = REPORT_LABELS.get(type, "教务报表")
    content = build_xlsx_bytes(records, sheet_title=label[:31])
    filename = quote(f"{label}-{date.today().isoformat()}.xlsx")
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


__all__ = ["router", "REPORT_LABELS", "REPORT_TYPES"]
