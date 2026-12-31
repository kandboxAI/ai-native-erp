from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel, Field

from app.auth.dependencies import get_current_user, require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.core.response import success_response
from app.framework.harness_context import is_model_request
from app.framework.harness_http import FileUpload
from app.modules.file.service import DOCUMENT_TYPES, DOCUMENT_MAX_BYTES

from . import scoped_service as service
from . import bank_service, bank_schemas, bank_archive_service
from . import employee_self_service
from .viewer_context import MiniViewerProfile, coerce_mini_viewer
from .employee_self_schemas import BindingBody
from .employee_self_api import router as employee_self_router
from . import project_task_service, project_collaboration, project_team_service
from . import project_spec_service as spec
from .project_spec_schemas import RequirementBody
from . import project_template_service
from . import project_plan_service as plans
from .project_plan_schemas import ApplyDraft, DraftUpload, CreateDraft, PatchDraft, Ref, ReviseDraft
from .project_template_schemas import TemplateBody
from .project_task_schemas import TaskMove, ScheduleShift
from . import milestone_service
from .milestone_schemas import MilestoneAction, MilestoneBody
from .project_task_schemas import ProjectTaskBody, ProjectTaskPatch, SubtaskCompletion, SubtaskCreate, TaskComment
from . import daily_report_service
from .daily_report_schemas import DailyReportBody, LinkedTaskStatusBody, ReportConfirmation
from . import project_progress_service

router = APIRouter(prefix="/api/mini", tags=["经营"])
router.include_router(employee_self_router)
_guard = [Depends(require_permissions(["mini:access"]))]
_project_finance_guard = [Depends(require_permissions(["mini:access", "mini:project:finance:view"]))]
_self_or_admin = [Depends(require_any_permissions(["mini:access", "mini:reimbursement:self"]))]
_daily_guard = [Depends(require_any_permissions(["mini:access", "mini:daily_report:self"]))]
_task_guard = [Depends(require_any_permissions(["mini:access", "mini:task:self"]))]


@router.get("/daily-reports/options", dependencies=_daily_guard)
async def daily_report_options(user=Depends(get_current_user)):
    return success_response(await daily_report_service.options(user))


@router.get("/daily-reports", dependencies=_daily_guard)
async def daily_reports(
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    mine: bool = False, org_id: UUID | None = None, project_id: UUID | None = None,
    start_date: date | None = None, end_date: date | None = None,
    keyword: str | None = Query(None, max_length=128), user=Depends(get_current_user),
):
    return success_response(await daily_report_service.list_reports(user, page=page, page_size=page_size,
        mine=mine, org_id=org_id, project_id=project_id, start_date=start_date, end_date=end_date, keyword=keyword))


@router.post("/daily-reports", dependencies=_daily_guard)
async def create_daily_report(body: DailyReportBody, user=Depends(get_current_user)):
    return success_response(await daily_report_service.analyze_report(user, None, body))


@router.get("/daily-reports/previous-plan", dependencies=_daily_guard, summary="上一份本人已提交日报中的明日计划")
async def previous_daily_plan(report_date: date, exclude_id: UUID | None = None, user=Depends(get_current_user)):
    return success_response(await daily_report_service.previous_plan(user, report_date, exclude_id))


@router.get("/daily-reports/{report_id}", dependencies=_daily_guard)
async def get_daily_report(report_id: UUID, user=Depends(get_current_user)):
    return success_response(await daily_report_service.get_report(user, report_id))


@router.put("/daily-reports/{report_id}", dependencies=_daily_guard)
async def update_daily_report(report_id: UUID, body: DailyReportBody, user=Depends(get_current_user)):
    return success_response(await daily_report_service.analyze_report(user, report_id, body))


@router.post("/daily-reports/{report_id}/confirm", dependencies=_daily_guard)
async def confirm_daily_report(report_id: UUID, body: ReportConfirmation | None = None, user=Depends(get_current_user)):
    return success_response(await daily_report_service.confirm_report(user, report_id, body))


@router.patch("/daily-reports/tasks/{task_id}", dependencies=_daily_guard)
async def update_daily_report_task_status(task_id: UUID, body: LinkedTaskStatusBody, user=Depends(get_current_user)):
    return success_response(await daily_report_service.update_task_status(user, task_id, body.status_code))


async def business_user(
    user: AuthenticatedUser = Depends(get_current_user),
    org_id: UUID | None = Query(default=None),
):
    if resolve_effective_data_scope(user, "mini:access") not in {"all", "organization", "department"}:
        raise AppException(message="本插件组织核算尚不支持本人或关联关系范围，请配置组织范围", status_code=403)
    if org_id is not None:
        ensure_org_access(user, org_id, "mini:access")
    return service.BusinessScope(user, org_id)


def _org(user):
    return user


async def task_user(
    user: AuthenticatedUser = Depends(get_current_user),
    org_id: UUID | None = Query(default=None),
):
    if "mini:access" in user.permissions:
        try:
            scope = resolve_effective_data_scope(user, "mini:access")
        except AppException:
            scope = None
        if scope in {"all", "organization", "department"}:
            if org_id is not None:
                ensure_org_access(user, org_id, "mini:access")
            return service.BusinessScope(user, org_id)
    if "mini:task:self" not in user.permissions:
        raise AppException(message="无权查看任务", status_code=403)
    return service.BusinessScope(user, None)


async def mini_viewer(user: AuthenticatedUser = Depends(get_current_user)) -> MiniViewerProfile:
    profile = await employee_self_service.describe_viewer(user)
    return coerce_mini_viewer({**profile, "user": user})


def admin_scope(viewer, org_id: UUID | None):
    if viewer["mode"] != "admin":
        raise AppException(message="无权执行该操作", status_code=403)
    if org_id is not None:
        ensure_org_access(viewer["user"], org_id, "mini:access")
    return service.BusinessScope(viewer["user"], org_id)


def _viewer_payload(viewer) -> dict:
    return {
        "mode": viewer["mode"],
        "employee_id": str(viewer["employee_id"]) if viewer["employee_id"] else None,
        "employee_name": viewer["employee_name"],
        "org_id": str(viewer["org_id"]) if viewer["org_id"] else None,
        "org_name": viewer["org_name"],
    }


class OrganizationBody(BaseModel):
    org_id: UUID | None = None


class EmployeeTransferBody(BaseModel):
    target_org_id: UUID
    effective_on: date
    social_plan_id: UUID
    preview: bool = True
    preview_key: str | None = None


@router.post("/employees/{employee_id}/transfer", dependencies=_guard)
async def transfer_employee(employee_id: UUID, body: EmployeeTransferBody, user=Depends(business_user)):
    from .transfer_service import transfer
    return success_response(await transfer(user, employee_id, body.target_org_id,
                                           body.effective_on, body.social_plan_id, preview=body.preview,
                                           preview_key=body.preview_key))


@router.delete("/records/{resource}/{record_id}", dependencies=_guard)
async def delete_record(resource: str, record_id: UUID, user=Depends(business_user)):
    from .deletion_service import delete_record as delete_business_record
    return success_response(await delete_business_record(user, resource, record_id))


@router.get("/organizations", dependencies=_guard)
async def organizations(user=Depends(business_user)):
    return success_response(await service.organizations(user))


class SettingBody(OrganizationBody):
    daily_wage_mode_code: str
    standard_days: float
    overtime_multiplier: float
    tax_threshold: float


class PlanBody(OrganizationBody):
    plan_name: str
    pension_employer_rate: float = 0
    pension_employee_rate: float = 0
    unemployment_employer_rate: float = 0
    unemployment_employee_rate: float = 0
    injury_employer_rate: float = 0
    medical_employer_rate: float = 0
    medical_employee_rate: float = 0
    housing_employer_rate: float = 0
    housing_employee_rate: float = 0


class AttendanceRow(BaseModel):
    employee_id: UUID | None = None
    employee_no: str | None = None
    expected_days: float = 0
    actual_days: float = 0
    overtime_days: float = 0


class AttendanceBody(OrganizationBody):
    period_month: str
    rows: list[AttendanceRow]


class SalaryBody(OrganizationBody):
    employee_id: UUID
    social_plan_id: UUID | None = None
    social_base: float = 0
    base_amount: float
    performance_amount: float = 0
    valid_from: str
    valid_to: str | None = None


class MonthBody(OrganizationBody):
    period_month: str


class ContributionBody(BaseModel):
    reason: str = Field(min_length=1, max_length=200)
    pension_employer_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    pension_employee_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    unemployment_employer_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    unemployment_employee_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    injury_employer_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    medical_employer_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    medical_employee_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    housing_employer_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    housing_employee_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)


class PayslipBody(OrganizationBody):
    contributions: ContributionBody | None = None
    project_id: UUID | None = None
    task_name: str | None = None
    bonus_amount: float | None = None
    software_amount: float | None = None
    travel_amount: float | None = None
    other_amount: float | None = None
    adjust_amount: float | None = None
    tax_amount: float | None = Field(default=None, ge=0)
    other_deduction_amount: float | None = None


@router.get("/status", dependencies=_guard)
async def status(user: AuthenticatedUser = Depends(business_user)):
    return success_response({"plugin_key": "mini", "status": "ready", "scope": "authorized"})


class EmployeeBody(OrganizationBody):
    party_id: UUID | None = None
    personnel_type_code: str = "internal"
    project_id: UUID | None = None
    employee_no: str
    full_name: str
    employment_status_code: str = "active"
    hire_date: str | None = None
    bank_name: str | None = None
    account_no_masked: str | None = None
    flex_form: dict | None = None


@router.get("/employees", dependencies=_guard)
async def employees(personnel_type_code: str = "internal", user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.employees(_org(user), personnel_type_code))


@router.post("/employees", dependencies=_guard)
async def create_employee(body: EmployeeBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.save_employee(_org(user), user.user_id, None, body.model_dump()))


@router.put("/employees/{employee_id}", dependencies=_guard)
async def update_employee(employee_id: UUID, body: EmployeeBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.save_employee(_org(user), user.user_id, employee_id, body.model_dump()))


@router.get("/pay-setting", dependencies=_guard)
async def read_setting(user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.read_setting(_org(user), user.user_id))


@router.put("/pay-setting", dependencies=_guard)
async def write_setting(body: SettingBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.write_setting(_org(user), user.user_id, body.model_dump()))


@router.get("/social-plans", dependencies=_guard)
async def social_plans(user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.social_plans(_org(user)))


@router.post("/social-plans", dependencies=_guard)
async def create_plan(body: PlanBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.write_plan(_org(user), user.user_id, None, body.model_dump()))


@router.put("/social-plans/{plan_id}", dependencies=_guard)
async def update_plan(plan_id: UUID, body: PlanBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.write_plan(_org(user), user.user_id, plan_id, body.model_dump()))


@router.get("/attendance", dependencies=_guard)
async def attendance(period_month: str, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.attendance(_org(user), period_month))


@router.put("/attendance", dependencies=_guard)
async def save_attendance(body: AttendanceBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.save_attendance(_org(user), user.user_id, body.period_month, [row.model_dump() for row in body.rows]))


@router.get("/salaries", dependencies=_guard)
async def salaries(user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.salaries(_org(user)))


@router.post("/salaries", dependencies=_guard)
async def add_salary(body: SalaryBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.add_salary(_org(user), user.user_id, body.model_dump()))


@router.post("/payrolls/calculate", dependencies=_guard)
async def calculate(body: MonthBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.calculate(_org(user), user.user_id, body.period_month))


@router.get("/viewer", dependencies=_self_or_admin)
async def viewer(profile=Depends(mini_viewer)):
    return success_response(_viewer_payload(profile))


@router.get("/payrolls", dependencies=_self_or_admin)
async def payrolls(period_month: str, profile=Depends(mini_viewer)):
    if profile["mode"] == "self":
        return success_response(await service.self_payroll_lines(profile, period_month))
    return success_response(await service.payroll_lines(admin_scope(profile, None), period_month))


@router.put("/payslips/{payslip_id}", dependencies=_guard)
async def update_payslip(payslip_id: UUID, body: PayslipBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.update_line(_org(user), user.user_id, payslip_id, body.model_dump(exclude_unset=True)))


@router.get("/software-claims", dependencies=_self_or_admin)
async def software_claims(
    period_month: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    org_id: UUID | None = Query(default=None),
    profile=Depends(mini_viewer),
):
    if profile["mode"] == "self":
        return success_response(await service.self_page_software_claims(
            profile, period_month, page=page, page_size=page_size))
    return success_response(await service.page_software_claims(
        admin_scope(profile, org_id), period_month, page=page, page_size=page_size))


@router.post("/payrolls/close", dependencies=_guard)
async def close_payroll(body: MonthBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.close_payroll(_org(user), user.user_id, body.period_month))


@router.get("/payrolls/export", dependencies=_guard)
async def export_payroll(period_month: str, user: AuthenticatedUser = Depends(business_user)):
    return success_response({"filename": f"payroll-{period_month}.csv", "content": await service.export_csv(_org(user), period_month)})


class ProgressEdit(BaseModel):
    revision: int = Field(ge=1)
    summary_text: str = Field(min_length=1, max_length=30000)
    finalize: bool = False


class ProgressQuestion(BaseModel):
    period: Literal["recent", "this_week", "last_week"] = "recent"
    question: str | None = Field(default=None, max_length=200)


class ProjectBody(OrganizationBody):
    knowledge_permissions: project_team_service.Permissions | None = None
    create_knowledge_base: bool = False
    is_knowledge_review_exempt: bool | None = None
    knowledge_base_id: UUID | None = None
    project_name: str = Field(min_length=1, max_length=128, pattern=r"\S")
    manager_employee_id: UUID | None = None
    phase_name: str | None = Field(default=None, max_length=64)
    priority_code: str = "normal"
    description: str | None = Field(default=None, max_length=10000)
    goal: str | None = Field(default=None, max_length=2000)
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    actual_start_date: date | None = None
    actual_end_date: date | None = None
    customer_name: str | None = None
    status_code: str = "active"
    pipeline_amount: float = 0
    member_employee_ids: list[UUID] | None = None
    flex_form: dict | None = None


class ProjectFromTemplate(ProjectBody):
    template_updated_at: AwareDatetime
    planned_start_date: date


class FlexFieldBody(BaseModel):
    form_key: str
    field_key: str
    field_name: str
    value_type_code: str
    is_required: bool = False


class FlexFieldUpdate(BaseModel):
    field_name: str
    is_required: bool = False
    is_active: bool = True


@router.get("/flex-fields", dependencies=_guard)
async def flex_fields(form_key: str, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.flex_fields(user, form_key))


@router.post("/flex-fields", dependencies=_guard)
async def create_flex_field(body: FlexFieldBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.create_flex_field(user, body.model_dump()))


@router.put("/flex-fields/{field_id}", dependencies=_guard)
async def update_flex_field(field_id: UUID, body: FlexFieldUpdate, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.update_flex_field(user, field_id, body.model_dump()))


class ContractBody(OrganizationBody):
    contract_no: str
    currency_code: str = "CNY"
    total_amount: float


class ReceiptPlanBody(OrganizationBody):
    plan_month: str
    amount: float


class ReceiptBody(OrganizationBody):
    received_on: str
    amount: float
    remark: str | None = None


class ProjectCostBody(OrganizationBody):
    cost_name: str
    amount: float
    occurred_on: str


@router.get("/project-plan-drafts", dependencies=_guard)
async def draft_list(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                     user=Depends(business_user)):
    return success_response(await plans.catalog(user, page, page_size))


@router.post("/project-plan-drafts", dependencies=_guard,
             summary="根据合同、需求文档创建新项目计划草案，含任务分解 WBS、排期、里程碑和验收标准")
async def create_draft(body: CreateDraft, user=Depends(business_user)):
    """用户确认保存后只创建草案。每次使用新的 request_no，重试沿用原编号。
    plan.project.project_name 必填。requirements 用 ref、title、acceptance_criteria，tasks 用 ref、
    task_name、requirement_refs、predecessor_refs、estimated_hours，时间带时区。至少一项任务。
    仅传业务摘要，不上传原文或个人信息。关键疑问先向用户核实。成功或结果不确定时用
    GET /api/mini/project-plan-drafts/receipt 查询 request_no，用返回的 id 打开 MiniProject 的 draft_id。
    有 PDF、Office 原件时，需求可用 source_no=F1、F2 等对应文件顺序。获取草案 id 后先调用
    erp_upload_file 暂存用户同意的原件，再打开预览。不要将文件编码写入计划。
    已有草案调整时请用原 draft_id 调用 review 和 revise，不要再次创建。正式创建只能由用户在预览页面确认。"""
    if is_model_request() and not body.request_no:
        raise AppException(message="智能体创建草案必须指定唯一的 request_no", status_code=422)
    return success_response(await plans.save(user, body))


@router.get("/project-plan-drafts/receipt", dependencies=_guard, summary="用请求编号查询本人项目计划草案回执，打开草案预览")
async def draft_receipt(request_no: Ref, user=Depends(business_user)):
    """先查 GET /api/auth/menus，再 erp_open_page 打开 MiniProject，query 传 draft_id 为回执中的 id。"""
    return success_response(await plans.receipt(user, request_no))


@router.get("/project-plan-drafts/{draft_id}/version", dependencies=_guard)
async def draft_version(draft_id: UUID, user=Depends(business_user)):
    return success_response(await plans.version(user, draft_id))


@router.get("/project-plan-drafts/{draft_id}/review", dependencies=_guard,
            summary="对话修订前读取本人项目计划草案的版本、计划检查、工时和任务关联")
async def review_draft(draft_id: UUID, section: Literal["summary", "tasks", "requirements", "milestones"] = "summary",
                       page: int = Query(1, ge=1, le=400), user=Depends(business_user)):
    """从当前页面 draft_id 或原 request_no 回执获取草案编号。summary 返回 revision、错误、提醒和待确认数。
    其他 section 每页五项，按 has_more 翻页。仅含计划结构，正文和人员不返回。用原对话或用户提供的编号定位，
    信息不足先询问，不猜测。is_applied 为真时停止。修改调用同一草案 PATCH revise，之后重读校验。"""
    return success_response(await plans.review(user, draft_id, section, page))


@router.patch("/project-plan-drafts/{draft_id}/revise", dependencies=_guard,
              summary="对话修改原项目计划草案，调整需求和验收标准、任务工时及排期，解决待确认事项")
async def revise_draft(draft_id: UUID, body: ReviseDraft, user=Depends(business_user)):
    """先 GET 同一草案的 review，传其 revision。按 ref 局部合并，只传变更字段；新 ref 须提供完整新行。
    例如 requirements 传 [{"ref":"R1","acceptance_criteria":"用户确认的完整标准"}]，resolved_questions 传 [1]
    表示解决当前版本第 1 项。仅移除已回答事项，未决项不阻止创建。合并任务时显式 remove_tasks 并同步修正所有引用。
    必须经用户确认写入，之后重读 review 核对版本和错误。冲突时重新核对，不新建草案，不直接创建项目。"""
    return success_response(await plans.save(user, body, draft_id))


@router.get("/project-plan-drafts/{draft_id}", dependencies=_guard)
async def get_draft(draft_id: UUID, user=Depends(business_user)):
    return success_response(await plans.detail(user, draft_id))


@router.patch("/project-plan-drafts/{draft_id}", dependencies=_guard, summary="按内容版本替换指定完整区块，省略的区块不变")
async def patch_draft(draft_id: UUID, body: PatchDraft, user=Depends(business_user)):
    return success_response(await plans.save(user, body, draft_id))


@router.post("/project-plan-drafts/{draft_id}/validate", dependencies=_guard)
async def validate_draft(draft_id: UUID, user=Depends(business_user)):
    return success_response(await plans.detail(user, draft_id, validate_only=True))


@router.post("/project-plan-drafts/{draft_id}/sources", dependencies=_guard,
             summary="暂存本人项目草案原件，使用 erp_upload_file，body 传 source_no 和 kind_code，禁止模型手填文件编码")
@FileUpload(types={suffix: mime for mime, suffix in DOCUMENT_TYPES.items()}, max_bytes=DOCUMENT_MAX_BYTES,
            max_files=10, body_fields=("source_no", "kind_code"), with_metadata=True)
async def stage_draft_source(draft_id: UUID, body: DraftUpload, user=Depends(business_user)):
    return success_response(await plans.sources.stage(user, draft_id, body))


@router.post("/project-plan-drafts/{draft_id}/sources/{source_id}/retry", dependencies=_guard)
async def retry_source(draft_id: UUID, source_id: UUID, user=Depends(business_user)):
    await plans.sources.archive_one(user, draft_id, source_id)
    return success_response({"submitted": True})


@router.post("/project-plan-drafts/{draft_id}/apply", dependencies=_guard, summary="人工确认指定版本并一次性创建项目")
async def apply_draft(draft_id: UUID, body: ApplyDraft, user=Depends(business_user)):
    return success_response(await plans.apply(user, draft_id, body))


@router.delete("/project-plan-drafts/{draft_id}", dependencies=_guard)
async def discard_draft(draft_id: UUID, revision: int = Query(..., ge=1), user=Depends(business_user)):
    return success_response(await plans.discard(user, draft_id, revision))


@router.get("/project-templates", dependencies=_guard)
async def template_catalog(user=Depends(business_user)):
    return success_response(await project_template_service.catalog(user))


@router.get("/projects/{project_id}/template-draft", dependencies=_guard)
async def project_template_draft(project_id: UUID, user=Depends(business_user)):
    return success_response(await project_template_service.draft(user, project_id))


@router.get("/project-templates/{template_id}", dependencies=_guard)
async def get_template(template_id: UUID, user=Depends(business_user)):
    org_id = await service.new_org(user)
    return success_response(await project_template_service.detail(org_id, template_id))


@router.post("/project-templates", dependencies=_guard)
async def create_template(body: TemplateBody, user=Depends(business_user)):
    org_id = await service.new_org(user, body.org_id)
    return success_response(await project_template_service.save(org_id, user.user_id, None, body))


@router.put("/project-templates/{template_id}", dependencies=_guard)
async def update_template(template_id: UUID, body: TemplateBody, user=Depends(business_user)):
    org_id = await service.new_org(user, body.org_id)
    return success_response(await project_template_service.save(org_id, user.user_id, template_id, body))


@router.post("/project-templates/{template_id}/projects", dependencies=_guard)
async def create_from_template(template_id: UUID, body: ProjectFromTemplate, user=Depends(business_user)):
    payload = body.model_dump(exclude_unset=True)
    payload["template_id"] = template_id
    return success_response(await service.save_project(user, user.user_id, None, payload))


@router.get("/projects", dependencies=_guard)
async def project_list(user: AuthenticatedUser = Depends(business_user)):
    rows = await service.projects(_org(user))
    return success_response(await project_collaboration.annotate_projects(user.user, rows))


@router.get("/project-knowledge-options", dependencies=_guard)
async def project_knowledge_options(project_id: UUID | None = None, user=Depends(business_user)):
    return success_response(await project_collaboration.base_options(user, project_id))


@router.post("/projects", dependencies=_guard)
async def create_project(body: ProjectBody, user: AuthenticatedUser = Depends(business_user)):
    payload = body.model_dump(exclude={"pipeline_amount", "knowledge_base_id"} - body.model_fields_set)
    payload.setdefault("status_code", body.status_code)
    return success_response(await service.save_project(_org(user), user.user_id, None, payload))


@router.put("/projects/{project_id}", dependencies=_guard)
async def update_project(project_id: UUID, body: ProjectBody, user: AuthenticatedUser = Depends(business_user)):
    payload = body.model_dump(exclude={"pipeline_amount", "knowledge_base_id"} - body.model_fields_set)
    return success_response(await service.save_project(_org(user), user.user_id, project_id, payload))


@router.post("/projects/{project_id}/tasks/{task_id}/predecessors/{predecessor_id}", dependencies=_task_guard)
async def add_predecessor(project_id: UUID, task_id: UUID, predecessor_id: UUID, user=Depends(task_user)):
    await project_task_service.change_dependency(user, project_id, task_id, predecessor_id)
    return success_response()


@router.delete("/projects/{project_id}/tasks/{task_id}/predecessors/{predecessor_id}", dependencies=_task_guard)
async def remove_predecessor(project_id: UUID, task_id: UUID, predecessor_id: UUID, user=Depends(task_user)):
    await project_task_service.change_dependency(user, project_id, task_id, predecessor_id, remove=True)
    return success_response()


@router.get("/projects/{project_id}/specification", dependencies=_task_guard)
async def project_specification(project_id: UUID, user=Depends(task_user)):
    return success_response(await spec.specification(user, project_id))


@router.post("/projects/{project_id}/requirements", dependencies=_task_guard)
async def create_requirement(project_id: UUID, body: RequirementBody, user=Depends(task_user)):
    return success_response(await spec.change_requirement(user, project_id, None, body))


@router.post("/projects/{project_id}/requirements/{requirement_id}/tasks", dependencies=_task_guard)
async def create_requirement_task(project_id: UUID, requirement_id: UUID, updated_at: AwareDatetime,
                                  body: ProjectTaskBody, user=Depends(task_user)):
    return success_response(await project_task_service.save_task(
        user, project_id, None, body, requirement_id=requirement_id, requirement_version=updated_at))


@router.put("/projects/{project_id}/requirements/{requirement_id}", dependencies=_task_guard)
async def update_requirement(project_id: UUID, requirement_id: UUID, body: RequirementBody, user=Depends(task_user)):
    return success_response(await spec.change_requirement(user, project_id, requirement_id, body))


@router.delete("/projects/{project_id}/requirements/{requirement_id}", dependencies=_task_guard)
async def delete_requirement(project_id: UUID, requirement_id: UUID, updated_at: AwareDatetime, user=Depends(task_user)):
    return success_response(await spec.change_requirement(user, project_id, requirement_id, None, deleted_version=updated_at))


@router.get("/projects/{project_id}/gantt", dependencies=_task_guard)
async def project_gantt(project_id: UUID, user=Depends(task_user)):
    return success_response(await project_task_service.gantt(user, project_id))


@router.patch("/projects/{project_id}/gantt/{task_id}", dependencies=_task_guard)
async def shift_task_schedule(project_id: UUID, task_id: UUID, body: ScheduleShift, user=Depends(task_user)):
    await project_task_service.shift_schedule(user, project_id, task_id, body)
    return success_response()


@router.get("/projects/{project_id}/wbs", dependencies=_task_guard)
async def task_outline(project_id: UUID, user=Depends(task_user)):
    return success_response(await project_task_service.task_outline(user, project_id))


@router.post("/projects/{project_id}/wbs/{parent_id}/children", dependencies=_task_guard)
async def create_child_task(project_id: UUID, parent_id: UUID, body: ProjectTaskBody, user=Depends(task_user)):
    return success_response(await project_task_service.save_task(user, project_id, None, body, parent_id=parent_id))


@router.patch("/projects/{project_id}/wbs/{task_id}", dependencies=_task_guard)
async def move_project_task(project_id: UUID, task_id: UUID, body: TaskMove, user=Depends(task_user)):
    await project_task_service.move_task(user, project_id, task_id, body)
    return success_response({"id": str(task_id)})


@router.get("/projects/{project_id}/milestones", dependencies=_task_guard)
async def milestone_list(project_id: UUID, user=Depends(task_user)):
    return success_response(await milestone_service.timeline(user, project_id))


@router.post("/projects/{project_id}/milestones", dependencies=_task_guard)
async def create_milestone(project_id: UUID, body: MilestoneBody, user=Depends(task_user)):
    return success_response(await milestone_service.save(user, project_id, None, body))


@router.put("/projects/{project_id}/milestones/{milestone_id}", dependencies=_task_guard)
async def update_milestone(project_id: UUID, milestone_id: UUID, body: MilestoneBody, user=Depends(task_user)):
    return success_response(await milestone_service.save(user, project_id, milestone_id, body))


@router.post("/projects/{project_id}/milestones/{milestone_id}/review", dependencies=_task_guard)
async def review_milestone(project_id: UUID, milestone_id: UUID, body: MilestoneAction, user=Depends(task_user)):
    await milestone_service.review(user, project_id, milestone_id, body)
    return success_response()


@router.delete("/projects/{project_id}/milestones/{milestone_id}", dependencies=_task_guard)
async def delete_milestone(project_id: UUID, milestone_id: UUID, updated_at: AwareDatetime, user=Depends(task_user)):
    await milestone_service.remove(user, project_id, milestone_id, updated_at)
    return success_response()


@router.get("/projects/{project_id}/profile", dependencies=_task_guard)
async def project_profile(project_id: UUID, user=Depends(task_user)):
    return success_response(await project_task_service.project_profile(user, project_id))


@router.post("/projects/{project_id}/progress-brief", dependencies=_task_guard)
async def project_progress_brief(project_id: UUID, body: ProgressQuestion, user=Depends(task_user)):
    return success_response(await project_progress_service.brief(user, project_id, body.question, body.period))


@router.get("/projects/{project_id}/progress-briefs", dependencies=_task_guard)
async def progress_history(project_id: UUID, kind: Literal["all", "analysis", "weekly", "final"] = "all",
                           page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50),
                           user=Depends(task_user)):
    return success_response(await project_progress_service.history(user, project_id, kind, page, page_size))


@router.get("/projects/{project_id}/progress-briefs/{brief_id}", dependencies=_task_guard)
async def progress_history_detail(project_id: UUID, brief_id: UUID, user=Depends(task_user)):
    return success_response(await project_progress_service.history_detail(user, project_id, brief_id))


@router.patch("/projects/{project_id}/progress-briefs/{brief_id}", dependencies=_task_guard)
async def save_progress(project_id: UUID, brief_id: UUID, body: ProgressEdit, user=Depends(task_user)):
    return success_response(await project_progress_service.save(user, project_id, brief_id, body))


@router.get("/projects/{project_id}", dependencies=_project_finance_guard)
async def project_detail(project_id: UUID, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.project_detail(_org(user), project_id))


@router.post("/projects/{project_id}/contracts", dependencies=_project_finance_guard)
async def create_contract(project_id: UUID, body: ContractBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.add_contract(_org(user), user.user_id, project_id, body.model_dump()))


@router.get("/projects/{project_id}/tasks", dependencies=_task_guard)
async def project_tasks(
    project_id: UUID, page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=200),
    status_code: str | None = Query(default=None, max_length=64),
    priority_code: str | None = Query(default=None, max_length=64),
    assignee_employee_id: UUID | None = None,
    tag: str | None = Query(default=None, max_length=32), user=Depends(task_user),
):
    return success_response(await project_task_service.list_tasks(
        user, project_id, page=page, page_size=page_size, keyword=keyword,
        status_code=status_code, priority_code=priority_code,
        assignee_employee_id=assignee_employee_id, tag=tag))


@router.get("/project-memberships", dependencies=_task_guard)
async def project_memberships(user=Depends(task_user)):
    return success_response(await project_task_service.project_memberships(user))


@router.get("/tasks/options", dependencies=_task_guard)
async def task_options(project_id: UUID | None = None, user=Depends(task_user)):
    return success_response(await project_task_service.task_options(user, project_id))


@router.get("/task-insights", dependencies=_task_guard, summary="项目进度、我的工作、今日待办及任务分析")
async def task_insights(project_id: UUID | None = None, task_id: UUID | None = None,
                        work_view: Literal["all", "mine", "today"] = "all", user=Depends(task_user)):
    """传 project_id 汇总项目任务状态及工时，完成率分母包含已取消。mine 限本人负责或参与，
    today 限其中上海时间今天到期及逾期的未完成未取消任务。传 task_id 和 project_id 时只查该任务，
    不应用 work_view。用 erp_open_page 打开授权菜单 MiniTask，query 可传 project_id、
    view（overview/list/board/wbs/gantt/calendar/milestones/materials/requirements）、status 和 task_id。项目汇总仅统计最末级任务。"""
    return success_response(await project_task_service.task_insights(user, project_id, task_id, work_view))


@router.get("/tasks", dependencies=_task_guard)
async def task_list(
    work_view: Literal["all", "mine", "today"] = "all",
    project_id: UUID | None = None, page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=200),
    status_code: str | None = Query(default=None, max_length=64),
    priority_code: str | None = Query(default=None, max_length=64),
    assignee_employee_id: UUID | None = None,
    tag: str | None = Query(default=None, max_length=32), user=Depends(task_user),
):
    return success_response(await project_task_service.list_tasks(
        user, project_id, page=page, page_size=page_size, keyword=keyword, work_view=work_view,
        status_code=status_code, priority_code=priority_code,
        assignee_employee_id=assignee_employee_id, tag=tag))


@router.get("/projects/{project_id}/tasks/{task_id}/collaboration", dependencies=_task_guard)
async def task_collaboration(project_id: UUID, task_id: UUID, before: UUID | None = None, user=Depends(task_user)):
    return success_response(await project_task_service.collaboration(user, project_id, task_id, before))


@router.post("/projects/{project_id}/tasks/{task_id}/comments", dependencies=_task_guard)
async def comment_on_task(project_id: UUID, task_id: UUID, body: TaskComment, user=Depends(task_user)):
    await project_task_service.comment(user, project_id, task_id, body)
    return success_response(None)


@router.post("/projects/{project_id}/tasks/{task_id}/subtasks", dependencies=_task_guard)
async def create_subtask(project_id: UUID, task_id: UUID, body: SubtaskCreate, user=Depends(task_user)):
    await project_task_service.create_subtask(user, project_id, task_id, body)
    return success_response(None)


@router.patch("/projects/{project_id}/tasks/{task_id}/subtasks/{subtask_id}", dependencies=_task_guard)
async def complete_subtask(project_id: UUID, task_id: UUID, subtask_id: UUID, body: SubtaskCompletion,
                           user=Depends(task_user)):
    await project_task_service.change_subtask(user, project_id, task_id, subtask_id, body)
    return success_response(None)


@router.delete("/projects/{project_id}/tasks/{task_id}/subtasks/{subtask_id}", dependencies=_task_guard)
async def delete_subtask(project_id: UUID, task_id: UUID, subtask_id: UUID, user=Depends(task_user)):
    await project_task_service.change_subtask(user, project_id, task_id, subtask_id, None)
    return success_response(None)


@router.get("/projects/{project_id}/tasks/{task_id}", dependencies=_task_guard)
async def project_task_detail(project_id: UUID, task_id: UUID, user=Depends(task_user)):
    return success_response(await project_task_service.task_detail(user, project_id, task_id))


@router.post("/projects/{project_id}/tasks", dependencies=_task_guard, summary="在指定项目新建任务，需用户确认",
             description="使用当前项目 project_id，task_name 必填。计划时间带时区，负责人须为在职项目成员。"
                         "创建成功后可用 erp_open_page 打开 MiniTask，query 传 project_id 和 view=list。")
async def create_project_task(project_id: UUID, body: ProjectTaskBody, user=Depends(task_user)):
    return success_response(await project_task_service.save_task(user, project_id, None, body))


@router.put("/projects/{project_id}/tasks/{task_id}", dependencies=_task_guard)
async def update_project_task(project_id: UUID, task_id: UUID, body: ProjectTaskBody, user=Depends(task_user)):
    return success_response(await project_task_service.save_task(user, project_id, task_id, body))


@router.delete("/projects/{project_id}/tasks/{task_id}", dependencies=_task_guard)
async def delete_project_task(project_id: UUID, task_id: UUID, user=Depends(task_user)):
    return success_response(await project_task_service.delete_task(user, project_id, task_id))


@router.patch("/projects/{project_id}/tasks/{task_id}", dependencies=_task_guard)
async def patch_project_task(project_id: UUID, task_id: UUID, body: ProjectTaskPatch, user=Depends(task_user)):
    return success_response(await project_task_service.save_task(user, project_id, task_id, body))


@router.post("/contracts/{contract_id}/plans", dependencies=_project_finance_guard)
async def create_receipt_plan(contract_id: UUID, body: ReceiptPlanBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.add_plan(_org(user), user.user_id, contract_id, body.model_dump()))


@router.post("/contracts/{contract_id}/receipts", dependencies=_project_finance_guard)
async def create_receipt(contract_id: UUID, body: ReceiptBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.add_project_receipt(_org(user), user.user_id, contract_id, body.model_dump()))


@router.post("/projects/{project_id}/costs", dependencies=_project_finance_guard)
async def create_project_cost(project_id: UUID, body: ProjectCostBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.add_project_cost(_org(user), user.user_id, project_id, body.model_dump()))


class AccountBody(OrganizationBody):
    account_name: str
    account_type_code: str
    opening_balance: float = 0
    opening_on: str


class CashEntryBody(OrganizationBody):
    purpose: str | None = Field(default=None, max_length=64)
    account_id: UUID
    occurred_on: str
    direction_code: str
    category_code: str
    amount: float
    summary: str | None = None
    project_id: UUID | None = None


class CashImportRow(BaseModel):
    purpose: str | None = Field(default=None, max_length=64)
    account_name: str
    occurred_on: str
    direction_code: str
    category_code: str
    amount: float
    summary: str | None = None


class CashImportRows(OrganizationBody):
    rows: list[CashImportRow]


class CheckpointBody(OrganizationBody):
    account_id: UUID
    balance_on: str
    balance_kind_code: str
    amount: float


class LoanBody(OrganizationBody):
    employee_id: UUID
    debt_type_code: str = "employee_loan"
    account_id: UUID | None = None
    amount: float
    borrowed_on: str
    remark: str | None = None


class RepaymentBody(OrganizationBody):
    account_id: UUID
    amount: float
    repaid_on: str
    request_key: str | None = Field(default=None, min_length=1, max_length=64)


class ReimbursementBody(OrganizationBody):
    employee_id: UUID
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    subject: str = Field(min_length=1, max_length=128)
    occurred_on: str
    file_ids: list[UUID] = Field(default_factory=list, max_length=50)


class ReimbursementActionBody(OrganizationBody):
    action: Literal["submit", "reject", "approve", "pay"]
    paid_on: date | None = None
    payment_note: str | None = Field(default=None, max_length=200)
    account_id: UUID | None = None


class FixedCostBody(OrganizationBody):
    account_id: UUID
    cost_name: str
    category_code: str
    monthly_amount: float


_bank_archive_guard = [Depends(require_permissions(["mini:access", bank_archive_service.PERMISSION]))]


_finance_library_guard = [Depends(require_permissions([
    "mini:access", bank_archive_service.PERMISSION, "knowledge:authorization:manage"]))]


@router.get("/bank-knowledge", dependencies=_finance_library_guard, summary="查询本组织财务知识库 ID，未启用时为空")
async def bank_library(user=Depends(business_user)):
    return success_response(await bank_archive_service.library(user))


@router.post("/bank-knowledge", dependencies=_finance_library_guard, summary="启用本组织财务知识库")
async def create_bank_library(user=Depends(business_user)):
    return success_response(await bank_archive_service.library(user, create_base=True))


@router.post("/bank-archives/{entry_id}/knowledge", dependencies=_finance_library_guard, summary="提交整份流水原件至财务知识库")
async def share_bank_archive(entry_id: UUID, user=Depends(business_user)):
    return success_response(await bank_archive_service.share(user, entry_id))


@router.post("/bank-drafts/from-knowledge", dependencies=_finance_library_guard,
             summary="从本组织财务知识库的原始 XLSX 生成私有银行对账草案，文档草稿即可，无需等待审核发布")
async def bank_from_knowledge(body: bank_schemas.KnowledgeUpload, user=Depends(business_user)):
    """查询 bank-knowledge 获取财务库 base_id，用户确认后通过知识库上传工具上传原表。
    已有原件请复用。draft/idle 或 draft_saved_submit_unconfirmed 均可继续，无需重复上传或送审。
    只有 document_id 时先用 erp_knowledge_version_status 核实 version_id。
    请求体传 version_id 和本次唯一 UUID request_no，可选 org_id。成功或结果不明时用同一编号
    GET /api/mini/bank-drafts/receipt?request_no=...，用回执 id 调用 erp_open_page 打开 /mini/cash，
    query.bank_draft_id 传草案 id，交用户确认。422 时检查参数和 data 中的校验提示，勿推断为待审核。"""
    return success_response(await bank_service.stage_workbook(user, body))


@router.get("/bank-archives/{entry_id}/verify", dependencies=_bank_archive_guard,
            summary="按资金流水 ID 核验银行原件行号、交易日期、方向、金额及余额，仅返回脱敏核验结果")
async def verify_bank_archive(entry_id: UUID, user=Depends(business_user)):
    return success_response(await bank_archive_service.read(user, entry_id, verify=True))


@router.get("/bank-archives/{entry_id}/download", dependencies=_bank_archive_guard,
            summary="下载该笔资金流水对应的完整银行 XLSX 原件")
async def download_bank_archive(entry_id: UUID, user=Depends(business_user)):
    from urllib.parse import quote
    from fastapi import Response
    name, raw = await bank_archive_service.read(user, entry_id, verify=False)
    return Response(raw, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(name, safe=""),
                             "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/bank-drafts", dependencies=_guard, summary="暂存银行流水并生成私有对账草案")
@FileUpload(types={"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
            max_bytes=2 * 1024 * 1024, with_metadata=True, body_fields=("org_id",), receipt_path="/api/mini/bank-drafts/receipt")
async def stage_bank(body: bank_schemas.Upload, user=Depends(business_user)):
    """使用 erp_upload_file，path=/api/mini/bank-drafts，file_path 为原始 XLSX 路径，body 可传 org_id。禁止手填文件内容。
    工具自动查询回执，返回 id 后调用 review，按行号修订分类，再用 erp_open_page 打开 MiniCash，query.bank_draft_id 为回执 id。"""
    return success_response(await bank_service.stage(user, body))


@router.get("/bank-drafts/receipt", dependencies=_guard, summary="按客户端请求编号获取本人的导入草案编号、版本与笔数")
async def bank_receipt(request_no: UUID, user=Depends(business_user)):
    return success_response(await bank_service.lookup(user, request_no))


@router.get("/bank-drafts", dependencies=_guard)
async def list_bank(user=Depends(business_user)):
    return success_response(await bank_service.pending(user))


@router.get("/bank-drafts/{draft_id}/review", dependencies=_guard, summary="按原表行号查看脱敏用途提示及可选补充信息")
async def review_bank(draft_id: UUID, page: int = Query(1, ge=1, le=20), user=Depends(business_user)):
    """每页 50 笔。needs_purpose 为真表示草案未填用途。用途选填，不影响入账和统计。不要逐笔追问或猜测交易对象，仅在重大疑点影响结论时集中询问。"""
    return success_response(await bank_service.review(user, draft_id, page))


@router.patch("/bank-drafts/{draft_id}/revise", dependencies=_guard, summary="按用户说明修订银行流水草案用途")
async def revise_bank(draft_id: UUID, body: bank_schemas.Revision, user=Depends(business_user)):
    """使用 review 的 revision，changes 每项填 row_no、原 category_code 和简短用途 purpose（最多64字）。
    仅在用户指定或提示明确时建议，不写姓名、账号等信息，不用“其他”代替未知用途。
    不传 purpose 保留原建议，null 清空。修订后打开 MiniCash，query.bank_draft_id 为草案 id。由用户确认登记。"""
    return success_response(await bank_service.revise(user, draft_id, body))


@router.get("/bank-drafts/{draft_id}", dependencies=_guard)
async def preview_bank(draft_id: UUID, account_id: UUID | None = None, user=Depends(business_user)):
    return success_response(await bank_service.preview(user, draft_id, account_id))


@router.delete("/bank-drafts/{draft_id}", dependencies=_guard)
async def discard_bank(draft_id: UUID, revision: int = Query(ge=1), user=Depends(business_user)):
    await bank_service.discard(user, draft_id, revision)
    return success_response(None)


@router.post("/bank-drafts/{draft_id}/apply", dependencies=_guard)
async def confirm_bank(draft_id: UUID, body: bank_schemas.Confirmation, user=Depends(business_user)):
    return success_response(await bank_service.apply(user, draft_id, body))


@router.patch("/cash-entries/purpose", dependencies=_guard)
async def update_cash_purpose(body: bank_schemas.PurposeUpdate, user=Depends(business_user)):
    from .cash_purpose_service import update
    return success_response(await update(user, body))


@router.get("/projects/{project_id}/finance-summary", dependencies=_project_finance_guard,
            summary="项目经营汇总：累计合同回款、应收、人力成本、直接成本、银行已核对金额和毛利")
async def project_finance_summary(project_id: UUID, user=Depends(business_user)):
    """累计人民币口径，美元应收单列。银行已核对金额包含在已收与直接成本中，不能重复加总。"""
    from .project_settlement_service import finance_summary
    return success_response(await finance_summary(user, project_id))


@router.get("/cash-entries/{entry_id}/project", dependencies=_project_finance_guard)
async def project_cash_options(entry_id: UUID, user=Depends(business_user)):
    from .project_settlement_service import reconcile
    return success_response(await reconcile(user, entry_id))


@router.post("/cash-entries/{entry_id}/project", dependencies=_project_finance_guard)
async def project_cash_match(entry_id: UUID, body: bank_schemas.ProjectMatch, user=Depends(business_user)):
    from .project_settlement_service import reconcile
    return success_response(await reconcile(user, entry_id, body=body))


@router.delete("/cash-entries/{entry_id}/project/{link_id}", dependencies=_project_finance_guard)
async def project_cash_unlink(entry_id: UUID, link_id: UUID, user=Depends(business_user)):
    from .project_settlement_service import reconcile
    return success_response(await reconcile(user, entry_id, undo=link_id))


@router.get("/finance-insights", dependencies=_guard,
            summary="财务分析：按匹配用途汇总收支、账户期末账面余额、银行流水导入时间和最新交易日")
async def finance_insights(start: date, end: date, account_id: UUID | None = None, user=Depends(business_user)):
    """起止日均含，多组织请指定 org_id。净流入不代表利润，最新交易日不能证明流水完整。"""
    from .finance_service import insights
    return success_response(await insights(user, start, end, account_id))


@router.get("/cash-ledger", dependencies=_guard)
async def cash_ledger(period_month: str | None = None, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.cash_ledger(_org(user), period_month))


@router.post("/cash-accounts", dependencies=_guard)
async def create_cash_account(body: AccountBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.save_cash_account(_org(user), user.user_id, body.model_dump()))


@router.post("/cash-entries", dependencies=_guard)
async def create_cash_entry(body: CashEntryBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.add_cash_entry(_org(user), user.user_id, body.model_dump()))


@router.post("/cash-entries/import", dependencies=_guard)
async def import_cash_entries(body: CashImportRows, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.import_cash_entries(_org(user), user.user_id, [row.model_dump() for row in body.rows]))


@router.post("/cash-balances", dependencies=_guard)
async def create_cash_balance(body: CheckpointBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.save_cash_checkpoint(_org(user), user.user_id, body.model_dump()))


@router.get("/loans", dependencies=_guard)
async def loan_list(user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.loans(_org(user)))


@router.post("/loans", dependencies=_guard)
async def create_loan(body: LoanBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.create_loan(_org(user), user.user_id, body.model_dump()))


@router.post("/loans/{loan_id}/repayments", dependencies=_guard)
async def create_repayment(loan_id: UUID, body: RepaymentBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.repay_loan(_org(user), user.user_id, loan_id, body.model_dump()))


@router.get("/loans/{loan_id}/repayments", dependencies=_guard)
async def repayment_list(loan_id: UUID, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.loan_repayments(_org(user), loan_id))


@router.get("/reimbursements", dependencies=_self_or_admin)
async def reimbursement_list(
    is_unmatched: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = Query(default=None),
    status_code: str | None = Query(default=None),
    occurred_month: str | None = Query(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    org_id: UUID | None = Query(default=None),
    profile=Depends(mini_viewer),
):
    if profile["mode"] == "self":
        return success_response(await service.self_page_reimbursements(
            profile, page=page, page_size=page_size, keyword=keyword,
            status_code=status_code, occurred_month=occurred_month))
    return success_response(await service.page_reimbursements(
        admin_scope(profile, org_id), page=page, page_size=page_size, keyword=keyword,
        status_code=status_code, occurred_month=occurred_month, is_unmatched=is_unmatched))


@router.post("/reimbursements", dependencies=_self_or_admin)
async def create_reimbursement(body: ReimbursementBody, profile=Depends(mini_viewer), org_id: UUID | None = Query(default=None)):
    if profile["mode"] == "self":
        return success_response(await service.create_own_reimbursement(profile, body.model_dump()))
    return success_response(await service.create_reimbursement(admin_scope(profile, org_id), profile["user"].user_id, body.model_dump()))


@router.post("/reimbursements/{reimbursement_id}/actions", dependencies=_self_or_admin)
async def act_reimbursement(reimbursement_id: UUID, body: ReimbursementActionBody, profile=Depends(mini_viewer), org_id: UUID | None = Query(default=None)):
    if profile["mode"] == "self":
        if body.action != "submit":
            raise AppException(message="无权执行该操作", status_code=403)
        return success_response(await service.submit_own_reimbursement(profile, reimbursement_id))
    if is_model_request() and body.action != "submit":
        raise AppException("请在管理端审批及确认付款", 403)
    return success_response(await service.reimbursement_action(admin_scope(profile, org_id), profile["user"].user_id,
        reimbursement_id, body.action, body.account_id, body.paid_on, body.payment_note))


class ReimbursementMatch(BaseModel):
    cash_entry_id: UUID
    other_ids: list[UUID] = Field(default_factory=list, max_length=99)
    confirmed: bool = Field(strict=True)


@router.get("/reimbursements/{reimbursement_id}/settlement", dependencies=_guard)
async def reimbursement_options(reimbursement_id: UUID, user=Depends(business_user)):
    from .reimbursement_settlement_service import settle
    return success_response(await settle(user, reimbursement_id))


@router.post("/reimbursements/{reimbursement_id}/settlement", dependencies=_guard)
async def reimbursement_settle(reimbursement_id: UUID, body: ReimbursementMatch, user=Depends(business_user)):
    from .reimbursement_settlement_service import settle
    return success_response(await settle(user, reimbursement_id, body))


@router.get("/fixed-costs", dependencies=_guard)
async def fixed_cost_list(user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.fixed_costs(_org(user)))


@router.post("/fixed-costs", dependencies=_guard)
async def create_fixed_cost(body: FixedCostBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.create_fixed_cost(_org(user), user.user_id, body.model_dump()))


@router.post("/fixed-costs/{cost_id}/charges", dependencies=_guard)
async def charge_fixed_cost(cost_id: UUID, body: MonthBody, user: AuthenticatedUser = Depends(business_user)):
    return success_response(await service.charge_fixed_cost(_org(user), user.user_id, cost_id, body.period_month))


# 缴费基数和薪酬对账按当前组织授权。
class SocialBasisBody(OrganizationBody):
    employee_id: UUID
    social_plan_id: UUID
    social_base: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    housing_base: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    valid_from: str

@router.get("/social-bases", dependencies=_guard)
async def social_bases(user=Depends(business_user)):
    return success_response(await service.social_bases(_org(user)))

@router.post("/social-bases", dependencies=_guard)
async def save_social_basis(body: SocialBasisBody, user=Depends(business_user)):
    return success_response(await service.save_social_basis(_org(user), user.user_id, body.model_dump()))

class AllocationBody(BaseModel):
    kind_key: Literal["salary", "tax", "social", "housing"]
    payslip_id: UUID | None = None
    cash_entry_id: UUID
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    available: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    remaining: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    confirmed: bool = Field(strict=True)


@router.get("/payrolls/{payroll_id}/settlement", dependencies=_guard)
async def settlement(payroll_id: UUID, user=Depends(business_user)):
    from .payroll_settlement_service import reconcile
    return success_response(await reconcile(user, payroll_id))


@router.post("/payrolls/{payroll_id}/settlement", dependencies=_guard)
async def allocate(payroll_id: UUID, body: AllocationBody, user=Depends(business_user)):
    from .payroll_settlement_service import reconcile
    return success_response(await reconcile(user, payroll_id, body=body))


@router.delete("/payrolls/{payroll_id}/settlement/{allocation_id}", dependencies=_guard)
async def undo_allocation(payroll_id: UUID, allocation_id: UUID, user=Depends(business_user)):
    from .payroll_settlement_service import reconcile
    return success_response(await reconcile(user, payroll_id, undo=allocation_id))


class ReimbursementFilesBody(BaseModel):
    file_ids: list[UUID] = Field(min_length=1, max_length=50)


@router.post("/reimbursements/{reimbursement_id}/attachments", dependencies=_self_or_admin)
async def add_reimbursement_files(reimbursement_id: UUID, body: ReimbursementFilesBody,
                                  profile=Depends(mini_viewer), org_id: UUID | None = Query(default=None)):
    if profile["mode"] == "self":
        return success_response(await service.add_own_reimbursement_files(profile, reimbursement_id, body.model_dump()))
    return success_response(await service.add_reimbursement_files(admin_scope(profile, org_id), profile["user"].user_id, reimbursement_id, body.model_dump()))


@router.get("/employee-account-bindings", dependencies=_guard)
async def employee_account_bindings(user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await employee_self_service.bindings(user))


@router.get("/employee-account-options", dependencies=_guard)
async def employee_account_options(keyword: str = Query(default="", max_length=128), user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await employee_self_service.binding_accounts(user, keyword))


@router.put("/employee-account-bindings", dependencies=_guard)
async def employee_account_bind(body: BindingBody, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await employee_self_service.bind_account(user, body.user_id, body.employee_id, body.previous_user_id))


@router.delete("/employee-account-bindings/{user_id}", dependencies=_guard)
async def employee_account_unbind(user_id: UUID, employee_id: UUID, user: AuthenticatedUser = Depends(get_current_user)):
    return success_response(await employee_self_service.unbind_account(user, user_id, employee_id))


@router.get("/projects/{project_id}/collaboration", dependencies=_task_guard)
async def collaboration_overview(project_id: UUID, user=Depends(task_user)):
    return success_response(await project_collaboration.overview(user, project_id))


@router.get("/project-team-options", dependencies=_task_guard)
async def project_team_options(project_id: UUID | None = None, user=Depends(task_user)):
    return success_response(await project_team_service.options(user, project_id))


@router.put("/projects/{project_id}/knowledge-permissions", dependencies=_task_guard)
async def project_team_permissions(project_id: UUID, body: project_team_service.Permissions, user=Depends(task_user)):
    await project_team_service.update(user, project_id, body)
    return success_response()
