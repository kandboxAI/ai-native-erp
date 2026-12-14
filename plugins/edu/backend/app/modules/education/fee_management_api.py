"""学生聚合收费工作台。保留旧账单接口用于独立账单和存量调用。"""
from uuid import UUID
from app.core.exceptions import AppException
from typing import Literal
from fastapi import APIRouter, Depends, Query, File, Form, UploadFile
from fastapi.responses import Response
from app.auth.dependencies import require_permissions, require_any_permissions
from app.core.response import success_response
from .fee_management_schemas import StudentFeeQuery, PlanWithdraw, PlanRename, PlanCreate, ArrangementUpdate, ArrangementEnd, IssuePeriod, Checkout, RefundCreate, DeferralCreate, LineAdjustment
from .fee_management_service import service

router = APIRouter(prefix="/fee/management", tags=["education:fee"])

from .fee_treatment_schemas import TreatmentGroupSave, TreatmentGroupQuery, TreatmentStudentQuery, TreatmentMembersChange, TreatmentGroupName
from .fee_treatment_service import service as treatments


@router.get("/student-filter-options")
async def student_filter_options(user=Depends(require_permissions(["education:fee:view"]))):
    return success_response(await service.student_filter_options(user))


@router.get("/treatment-groups")
async def treatment_groups(params: TreatmentGroupQuery = Depends(), user=Depends(require_permissions(["ar_fee_standard:manage"]))):
    return success_response(await treatments.list_groups(params, user))


@router.get("/treatment-groups/import-template")
async def treatment_import_template(user=Depends(require_permissions(["ar_fee_standard:manage"]))):
    from .import_excel import build_import_template, XLSX_MEDIA_TYPE
    return Response(build_import_template("feeTreatmentMembers"), media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": "attachment; filename=fee-treatment-members.xlsx"})


@router.get("/treatment-groups/{group_id}/students")
async def treatment_students(group_id: UUID, params: TreatmentStudentQuery = Depends(), user=Depends(require_permissions(["ar_fee_standard:manage"]))):
    return success_response(await treatments.students(group_id, params, user))


@router.post("/treatment-groups/{group_id}/members")
async def change_treatment_members(group_id: UUID, body: TreatmentMembersChange, user=Depends(require_permissions(["ar_fee_standard:manage"]))):
    return success_response(await treatments.change_members(group_id, body, user))


@router.patch("/treatment-groups/{group_id}/name")
async def rename_treatment_group(group_id: UUID, body: TreatmentGroupName, user=Depends(require_permissions(["ar_fee_standard:manage"]))):
    return success_response(await treatments.rename(group_id, body, user))


@router.post("/treatment-groups/{group_id}/import")
async def import_treatment_members(group_id: UUID, file: UploadFile = File(...), mode_key: Literal["add", "replace"] = Form("add"),
    user=Depends(require_permissions(["ar_fee_standard:manage"]))):
    from .import_excel import MAX_IMPORT_BYTES
    return success_response(await treatments.import_members(group_id, await file.read(MAX_IMPORT_BYTES + 1), file.filename or "", mode_key, user))


@router.post("/treatment-groups")
async def create_treatment_group(body: TreatmentGroupSave, user=Depends(require_permissions(["ar_fee_standard:manage"]))):
    return success_response(await treatments.save(body, user))


@router.put("/treatment-groups/{group_id}")
async def update_treatment_group(group_id: UUID, body: TreatmentGroupSave, user=Depends(require_permissions(["ar_fee_standard:manage"]))):
    return success_response(await treatments.save(body, user, group_id))


@router.get("/options")
async def options(org_id: UUID | None = None, keyword: str = Query(default="", max_length=128),
                  purpose: str = "plan", user=Depends(require_any_permissions(["education:fee:plan", "ar_fee_standard:manage"]))):
    return success_response(await service.options(user, org_id, keyword, purpose))


@router.get("/students")
async def students(query: StudentFeeQuery = Depends(), user=Depends(require_permissions(["education:fee:view"]))):
    return success_response(await service.students(query, user))


@router.get("/students/{student_id}")
async def detail(student_id: UUID, year_month: str | None = Query(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
                 user=Depends(require_permissions(["education:fee:view"]))):
    return success_response(await service.detail(student_id, user, year_month))


@router.get("/plans")
async def plans(user=Depends(require_permissions(["education:fee:plan"]))):
    return success_response(await service.plans(user))


@router.post("/plans")
async def create_plan(body: PlanCreate, user=Depends(require_permissions(["education:fee:plan"]))):
    raise AppException("请在学年收费安排中设置并确认项目，无需另建收费计划", 409)


@router.get("/plans/{plan_id}")
async def plan_detail(plan_id: UUID, keyword: str = Query(default="", max_length=128), page: int = Query(default=1, ge=1),
                      page_size: int = Query(default=20, ge=1, le=100), user=Depends(require_permissions(["education:fee:plan"]))):
    return success_response(await service.plan_detail(plan_id, user, keyword, page, page_size))


@router.delete("/plans/{plan_id}")
async def delete_plan(plan_id: UUID, user=Depends(require_permissions(["education:fee:plan"]))):
    return success_response(await service.delete_plan(plan_id, user))


@router.post("/plans/{plan_id}/withdraw")
async def withdraw_plan_batch(plan_id: UUID, body: PlanWithdraw, user=Depends(require_permissions(["education:fee:plan", "ar_bill:manage"]))):
    return success_response(await service.withdraw_plan_batch(plan_id, body, user))


@router.patch("/plans/{plan_id}/name")
async def rename_plan(plan_id: UUID, body: PlanRename, user=Depends(require_permissions(["education:fee:plan"]))):
    return success_response(await service.rename_plan(plan_id, body, user))


@router.post("/plans/{plan_id}/stop")
async def stop_plan(plan_id: UUID, user=Depends(require_permissions(["education:fee:plan"]))):
    return success_response(await service.stop_plan(plan_id, user))


@router.put("/arrangements/{arrangement_id}")
async def update_arrangement(arrangement_id: UUID, body: ArrangementUpdate, user=Depends(require_permissions(["education:fee:plan"]))):
    return success_response(await service.update_arrangement(arrangement_id, body, user))


@router.post("/issue")
async def issue(body: IssuePeriod, user=Depends(require_permissions(["education:fee:plan"]))):
    raise AppException("请到学年收费安排选择明确学期、月份或补充事项出账", 409)


@router.post("/arrangements/{arrangement_id}/end")
async def end_arrangement(arrangement_id: UUID, body: ArrangementEnd, user=Depends(require_permissions(["education:fee:plan"]))):
    return success_response(await service.end_arrangement(arrangement_id, body, user))


@router.post("/checkout")
async def checkout(body: Checkout, user=Depends(require_permissions(["ar_payment:manage"]))):
    return success_response(await service.checkout(body, user))


@router.post("/refunds")
async def refund(body: RefundCreate, user=Depends(require_permissions(["ar_refund:manage"]))):
    return success_response(await service.refund(body, user))


@router.post("/deferrals")
async def defer(body: DeferralCreate, user=Depends(require_permissions(["education:fee:plan"]))):
    return success_response(await service.defer(body, user))


@router.post("/adjustments")
async def adjust(body: LineAdjustment, user=Depends(require_permissions(["ar_adjustment:manage"]))):
    return success_response(await service.adjust(body, user))


from .fee_refund_schemas import BatchRefundCreate
from .fee_refund_service import service as refund_batches

@router.post('/refund-batches')
async def refund_batch(body:BatchRefundCreate,user=Depends(require_permissions(['ar_refund:manage']))):
    return success_response(await refund_batches.create(body,user))

@router.post('/refund-batches/{batch_id}/complete')
async def refund_batch_complete(batch_id:UUID,user=Depends(require_permissions(['ar_refund:manage']))):
    return success_response(await refund_batches.finish(batch_id,user))

@router.post('/refund-batches/{batch_id}/void')
async def refund_batch_void(batch_id:UUID,user=Depends(require_permissions(['ar_refund:manage']))):
    return success_response(await refund_batches.finish(batch_id,user,cancel=True))
