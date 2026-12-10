from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response

from app.auth.dependencies import (
    get_current_user,
    require_any_permissions,
    require_permissions,
)
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response

from .timetable_excel import (
    XLSX_MEDIA_TYPE,
    build_timetable_export,
    build_timetable_import_template,
)
from .timetable_service import timetable_service
from .timetable_inspection_schemas import InspectionRegisterQuery


router = APIRouter(prefix="/timetable")


@router.get("/published")
async def published_timetable(
    on_date: date | None = None,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule:view"])
    ),
) -> dict[str, Any]:
    return success_response(await timetable_service.published_workspace(current_user,on_date))


@router.get("/published/mobile")
async def mobile_published_timetable(
    view: str = Query(pattern="^(class|teacher)$"),
    resource_no: str | None = Query(default=None, max_length=64),
    org_no: str | None = Query(default=None, max_length=64),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """小程序查询当前学期已发布课表；教师不传 resource_no 时查看本人课表。"""

    return success_response(
        await timetable_service.mobile_published_timetable(view, resource_no, org_no, current_user)
    )


@router.get("/published/mobile/daily")
async def mobile_daily_timetable(
    date_: date = Query(alias="date"),
    view: str = Query(pattern="^(class|teacher)$"),
    resource_no: str | None = Query(default=None, max_length=64),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    from .mobile_timetable_service import mobile_daily_timetable as read_daily
    return success_response(await read_daily(current_user, day=date_, view=view, resource_no=resource_no))


@router.get("/offering/candidates")
async def offering_candidates(
    org_id: UUID | None = Query(default=None),
    class_id: str | None = Query(default=None),
    term_id: str | None = Query(default=None),
    course_id: str | None = Query(default=None),
    exclude_teacher_id: str | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule:view"])
    ),
) -> dict[str, Any]:
    """开课计划表单的**级联候选**：按已选条件收窄课程与教师。

    开课计划有 11 个字段（学期/班级/授课对象/课程/主讲/协助/场地/授课方式…），
    若全部给全量下拉，用户要自己在 23 门课、16 位教师里判断哪些组合合法 ——
    这正是「界面看起来很乱」的根源。这里把过滤放服务端，前端只管按顺序选。

    - 选了 ``class_id`` ⇒ 课程只返回该班专业（含方向组）开设的；
    - 教师带「本学期已排 N 节」，便于避开超负荷；
    - ``exclude_teacher_id`` ⇒ 主讲/协助互斥。
    """
    return success_response(
        await timetable_service.offering_candidates(
            org_id=org_id,
            class_id=class_id,
            term_id=term_id,
            course_id=course_id,
            exclude_teacher_id=exclude_teacher_id,
            current_user=current_user,
        )
    )


@router.get("/published/calendar")
async def published_calendar(
    date_from: date, date_to: date, org_id: UUID,
    view: str = Query(pattern="^(class|teacher|room)$"),
    resource_id: str = Query(min_length=1, max_length=64),
    current_user: AuthenticatedUser = Depends(require_permissions(["education:schedule:view"])),
) -> dict[str, Any]:
    return success_response(await timetable_service.published_calendar(
        date_from, date_to, view, resource_id, current_user, org_id=org_id))


@router.get("/published/daily")
async def published_daily_timetable(
    date_: date = Query(alias="date"),
    view: str = Query(pattern="^(class|teacher|room)$"),
    resource_id: str = Query(min_length=1, max_length=64),
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule:view"])
    ),
) -> dict[str, Any]:
    """按**真实日期**查已发布课表：常态课次 + 已批准的调课/代课/改自习叠加。

    周课表（``/published``）只按 ``weekday`` 排期，看不出某一天谁请假、谁代的课；
    这里把 ``edu_sched_change`` 落在当天的已批准单据叠上去，
    每节课带 ``occurrence_code``：``regular`` / ``moved_out`` / ``moved_in`` /
    ``substituted`` / ``self_study``，前端据此高亮标注。
    """
    return success_response(
        await timetable_service.published_daily_timetable(date_, view, resource_id, current_user)
    )


@router.get("/published/weekly-changes")
async def published_weekly_changes(
    week_start: date = Query(...),
    view: str = Query(pattern="^(class|teacher)$"),
    resource_id: str = Query(min_length=1, max_length=64),
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule:view"])
    ),
) -> dict[str, Any]:
    """周课表用的「本周变更标注」。

    课次本身仍走 ``/published``；这里只返回本周内的调课 / 代课 / 改自习标注，
    按 ``weekday`` 归集，前端在周课表的每个格子里叠加标签
    （``week_start`` 会自动对齐到该周的周一）。
    """
    return success_response(
        await timetable_service.published_weekly_changes(
            week_start, view, resource_id, current_user
        )
    )


@router.get("/plans")
async def list_plans(
    term_id: str | None = None,
    current_user: AuthenticatedUser = Depends(require_permissions(["education:list"])),
) -> dict[str, Any]:
    return success_response(await timetable_service.list_plans(term_id, current_user))


@router.post("/plans")
async def save_plan(
    payload: dict[str, Any],
    current_user: AuthenticatedUser = Depends(
        require_any_permissions(["education:create", "education:update"])
    ),
) -> dict[str, Any]:
    return success_response(await timetable_service.save_plan(payload, current_user))


@router.delete("/plans/{plan_id}")
async def delete_plan(
    plan_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions(["education:delete"])),
) -> dict[str, Any]:
    return success_response(await timetable_service.delete_plan(plan_id, current_user))


@router.post("/plans/{plan_id}/copy")
async def copy_plan(
    plan_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions(["education:create"])),
) -> dict[str, Any]:
    return success_response(await timetable_service.copy_plan(plan_id, current_user))


@router.post("/plans/{plan_id}/validate")
async def validate_plan(
    plan_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions(["education:list"])),
) -> dict[str, Any]:
    return success_response(await timetable_service.validate_plan(plan_id, current_user))


@router.post("/plans/{plan_id}/publish")
async def publish_plan(
    plan_id: str,
    payload: dict[str, Any],
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule:publish"])
    ),
) -> dict[str, Any]:
    return success_response(
        await timetable_service.publish_plan(
            plan_id, bool(payload.get("confirm_soft")), current_user
        )
    )


@router.post("/plans/{plan_id}/withdraw")
async def withdraw_plan(
    plan_id: str,
    current_user: AuthenticatedUser = Depends(
        require_permissions(["education:schedule:publish"])
    ),
) -> dict[str, Any]:
    return success_response(await timetable_service.withdraw_plan(plan_id, current_user))


@router.get("/workspace")
async def timetable_workspace(
    plan_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions(["education:list"])),
) -> dict[str, Any]:
    return success_response(await timetable_service.workspace(plan_id, current_user))


@router.post("/entries")
async def save_entry(
    payload: dict[str, Any],
    current_user: AuthenticatedUser = Depends(
        require_any_permissions(["education:create", "education:update"])
    ),
) -> dict[str, Any]:
    return success_response(await timetable_service.save_entry(payload, current_user))


@router.delete("/entries/{entry_id}")
async def delete_entry(
    entry_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions(["education:delete"])),
) -> dict[str, Any]:
    return success_response(await timetable_service.delete_entry(entry_id, current_user))


@router.get("/import/template")
async def import_template(
    _: AuthenticatedUser = Depends(require_permissions(["education:import"])),
) -> Response:
    filename = quote("课表明细导入模板.xlsx")
    return Response(
        content=build_timetable_import_template(),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.post("/import")
async def import_timetable(
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(require_permissions(["education:import"])),
) -> dict[str, Any]:
    if not file.filename:
        raise AppException("请选择导入文件")
    return success_response(
        await timetable_service.import_file(await file.read(), file.filename, current_user)
    )


@router.get("/export")
async def export_timetable(
    plan_id: str,
    view: str,
    resource_id: str,
    current_user: AuthenticatedUser = Depends(require_permissions(["education:export"])),
) -> Response:
    workspace = await timetable_service.workspace(plan_id, current_user)
    option_key = {"class": "classes", "teacher": "teachers", "room": "rooms"}.get(view)
    if option_key is None:
        raise AppException("不支持的课表视图")
    resource = next(
        (row for row in workspace[option_key] if str(row["value"]) == resource_id),
        None,
    )
    if resource is None:
        raise AppException("请选择有效的查看对象")
    body = build_timetable_export(workspace, view, resource_id, resource["label"])
    filename = quote(f"{workspace['plan']['term_name']}-{resource['label']}周课表.xlsx")
    return Response(
        content=body,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


__all__ = ["router"]



@router.post("/inspection-register/export")
async def export_inspection_register(
    payload: InspectionRegisterQuery,
    current_user: AuthenticatedUser = Depends(require_permissions([
        "education:schedule:view", "education:teaching-check:stats"
    ])),
):
    from .timetable_inspection_service import export_inspection_register as export
    data = await export(current_user, payload)
    filename = f"教学检查登记表_{payload.date_from}_{payload.date_to}.xlsx"
    return Response(content=data,media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": "attachment; filename*=UTF-8''"+quote(filename)})
