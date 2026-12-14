from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response

from .grade_excel import build_grade_template
from .grade_schemas import (
    ExamListQuery,
    ExamWrite,
    ScoreCorrection,
    ScoreItemConfigWrite,
    ScoreLevelRulesWrite,
    ScoresWrite,
    ScoreSheetCreate,
    ScoreSheetListQuery,
    ScoreSheetReview,
)
from .grade_service import PERM_CONFIG, PERM_ENTRY, PERM_MOBILE, PERM_REVIEW, PERM_VIEW, grade_service

router = APIRouter(prefix="/grades")
from .exam_register_api import router as register_router
router.include_router(register_router)
MOBILE_SHEET_VIEW = require_permissions([PERM_VIEW, PERM_MOBILE])


@router.get("/options", summary="考试成绩筛选选项", description="读取当前账号可见的学期、班级、课程、考试等成绩查询选项；沿用成绩查看权限和数据范围。")
async def options(current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW]))):
    return success_response(await grade_service.options(current_user))


@router.post("/exams/list", summary="考试列表", description="按学期和考试类型查询当前账号可见的考试，供学生成绩、分数和成绩单查询使用。")
async def list_exams(payload: ExamListQuery, current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW]))):
    return success_response(await grade_service.list_exams(payload, current_user))


@router.post("/exams", summary="新增考试")
async def create_exam(payload: ExamWrite, current_user: AuthenticatedUser = Depends(require_permissions([PERM_CONFIG]))):
    return success_response(await grade_service.save_exam(payload, current_user))


@router.put("/exams/{exam_id}", summary="修改考试")
async def update_exam(exam_id: str, payload: ExamWrite, current_user: AuthenticatedUser = Depends(require_permissions([PERM_CONFIG]))):
    return success_response(await grade_service.save_exam(payload, current_user, exam_id))


@router.delete("/exams/{exam_id}", summary="删除考试")
async def delete_exam(exam_id: str, current_user: AuthenticatedUser = Depends(require_permissions([PERM_CONFIG]))):
    return success_response(await grade_service.delete_exam(exam_id, current_user))


@router.post(
    "/sheets/list",
    summary="学生考试成绩单列表",
    description=(
        "查询学生成绩、考试分数时，先按学期、班级、课程或考试筛选成绩单，支持分页。"
        "keyword 匹配成绩单编号、班级名称或编号、课程名称、考试名称，不匹配学生姓名。"
        "列表不含学生个人分数；使用返回的成绩单 id 调用 GET /api/education/grades/sheets/{sheet_id} 读取明细。"
        "仅查询已发布成绩时传 status_code=published；沿用当前账号的成绩查看权限和数据范围。"
    ),
)
async def list_sheets(payload: ScoreSheetListQuery, current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW]))):
    return success_response(await grade_service.list_sheets(payload, current_user))


@router.post("/sheets", summary="新增成绩单")
async def create_sheet(payload: ScoreSheetCreate, current_user: AuthenticatedUser = Depends(require_permissions([PERM_ENTRY]))):
    return success_response(await grade_service.create_sheet(payload, current_user))


@router.get("/mobile/sheets/options")
async def mobile_sheet_options(current_user: AuthenticatedUser = Depends(MOBILE_SHEET_VIEW)):
    return success_response(await grade_service.mobile_published_filters(current_user))


@router.post("/mobile/sheets/list", summary="移动端已发布学生成绩单列表", description="按学期、班级、课程或考试分页查询已发布成绩单；使用返回的 id 读取移动端成绩单明细。")
async def mobile_sheet_list(payload: ScoreSheetListQuery, current_user: AuthenticatedUser = Depends(MOBILE_SHEET_VIEW)):
    return success_response(await grade_service.list_sheets(payload.model_copy(update={"status_code": "published"}), current_user))


@router.get("/mobile/sheets/{sheet_id}", summary="移动端已发布学生成绩明细", description="按成绩单 id 读取已发布成绩单的学生姓名、学号、分数和排名；沿用移动端成绩权限和数据范围。")
async def mobile_sheet_detail(sheet_id: str, current_user: AuthenticatedUser = Depends(MOBILE_SHEET_VIEW)):
    return success_response(await grade_service.mobile_published_detail(sheet_id, current_user))


# ───────── 需求 6：成绩分项与占比配置（卷面 / 课堂表现等构成类型） ─────────


@router.get("/sheets/{sheet_id}/score-items")
async def score_item_configs(sheet_id: str, current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW]))):
    return success_response(await grade_service.item_configs(sheet_id, current_user))


@router.put("/sheets/{sheet_id}/score-items", summary="修改成绩单计分项")
async def save_score_item_configs(
    sheet_id: str,
    payload: ScoreItemConfigWrite,
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_ENTRY])),
):
    """只保存这张成绩单的分项配置。"""
    return success_response(await grade_service.save_item_configs(sheet_id, payload, current_user))


@router.get(
    "/sheets/{sheet_id}",
    summary="学生考试成绩单明细",
    description=(
        "使用成绩单列表返回的 id 读取学生成绩；scores 包含 student_id、student_no、student_name、"
        "score_value、score_level_code、rank、is_absent 和分项得分 item_values。"
        "按姓名查询某学生成绩时，在当前账号可见的成绩单明细中核对 student_name；"
        "重名时结合班级、学号确认，不把姓名当作学号筛选。沿用成绩查看权限和数据范围。"
    ),
)
async def sheet_detail(sheet_id: str, current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW]))):
    return success_response(await grade_service.detail(sheet_id, current_user))


@router.get("/sheets/{sheet_id}/history")
async def sheet_score_history(
    sheet_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW])),
):
    return success_response(await grade_service.score_history(sheet_id, current_user, page=page, page_size=page_size))


@router.post("/sheets/{sheet_id}/save", summary="保存成绩单")
async def save_scores(sheet_id: str, payload: ScoresWrite, current_user: AuthenticatedUser = Depends(require_permissions([PERM_ENTRY]))):
    return success_response(await grade_service.save_scores(sheet_id, payload, current_user, submit=False))


@router.get("/sheets/{sheet_id}/export")
async def export_scores(sheet_id: str, current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW,"education:grade:export"]))):
    return Response(content=await grade_service.export_scores(sheet_id,current_user),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":"attachment; filename=student-scores.xlsx"})


@router.post("/sheets/{sheet_id}/submit", summary="提交成绩单审核")
async def submit_scores(sheet_id: str, payload: ScoresWrite, current_user: AuthenticatedUser = Depends(require_permissions([PERM_ENTRY]))):
    return success_response(await grade_service.save_scores(sheet_id, payload, current_user, submit=True))


@router.post("/sheets/{sheet_id}/review", summary="审核成绩单")
async def review_sheet(sheet_id: str, payload: ScoreSheetReview, current_user: AuthenticatedUser = Depends(require_permissions([PERM_REVIEW]))):
    return success_response(await grade_service.review(sheet_id, True, payload.reason, current_user))


@router.post("/sheets/{sheet_id}/return", summary="退回成绩单")
async def return_sheet(sheet_id: str, payload: ScoreSheetReview, current_user: AuthenticatedUser = Depends(require_permissions([PERM_REVIEW]))):
    return success_response(await grade_service.review(sheet_id, False, payload.reason, current_user))


@router.post("/sheets/{sheet_id}/withdraw", summary="撤回成绩单")
async def withdraw_sheet(sheet_id: str, payload: ScoreSheetReview, current_user: AuthenticatedUser = Depends(require_permissions([PERM_REVIEW]))):
    return success_response(await grade_service.withdraw(sheet_id, payload.reason, current_user))


@router.post("/sheets/{sheet_id}/correct", summary="更正已发布成绩")
async def correct_score(sheet_id: str, payload: ScoreCorrection, current_user: AuthenticatedUser = Depends(require_permissions([PERM_REVIEW]))):
    return success_response(await grade_service.correct_score(sheet_id, payload, current_user))


@router.get("/import/template")
async def download_template(current_user: AuthenticatedUser = Depends(require_permissions([PERM_ENTRY]))):
    del current_user
    return Response(
        content=build_grade_template(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=grade-import-template.xlsx"},
    )


@router.post("/import", summary="导入考试成绩")
async def import_grades(
    exam_id: UUID = Form(...),
    file: UploadFile = File(...),
    overwrite: bool = Form(False),
    current_user: AuthenticatedUser = Depends(require_permissions([PERM_ENTRY])),
):
    """Excel 导入成绩。

    ``overwrite=False``（默认，**增量导入**）：只写入 Excel 里出现的那些学生，
    成绩单上其他学生已有的成绩**原样保留**。教师分批录入时必须用这个模式。

    ``overwrite=True``（**全表覆盖**）：以本次 Excel 为准，把成绩单上没出现的学生成绩清空。
    只在教师确实重新导出了完整名单（转专业/退课的学生要从表里删掉）时使用。
    """
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise AppException("仅支持.xlsx格式的Excel文件")
    content = await file.read()
    if not content or len(content) > 10 * 1024 * 1024:
        raise AppException("Excel文件不能为空且不能超过10MB")
    return success_response(
        await grade_service.import_workbook(
            exam_id, content, file.filename or "成绩表.xlsx", current_user, overwrite=overwrite
        )
    )


@router.get("/rules")
async def score_level_rules(current_user: AuthenticatedUser = Depends(require_permissions([PERM_VIEW]))):
    return success_response(await grade_service.get_rules(current_user))


@router.put("/rules", summary="修改成绩管理规则")
async def update_score_level_rules(payload: ScoreLevelRulesWrite, current_user: AuthenticatedUser = Depends(require_permissions([PERM_CONFIG]))):
    return success_response(await grade_service.save_rules(payload, current_user))


@router.get("/mobile")
async def mobile_results(student_id: UUID | None = None, current_user: AuthenticatedUser = Depends(require_permissions([PERM_MOBILE]))):
    return success_response(await grade_service.mobile_results(current_user, student_id))


__all__ = ["router"]
