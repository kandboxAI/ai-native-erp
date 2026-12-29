"""HTTP应用层的多组织编排：授权查询范围与单组织业务事务分开。"""
from dataclasses import dataclass
from uuid import UUID
import csv
import io
from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context

@dataclass(frozen=True)
class BusinessScope:
    user: AuthenticatedUser
    selected_org_id: UUID | None = None
    @property
    def user_id(self):
        return self.user.user_id

PROJECT_FINANCE_PERMISSION = "mini:project:finance:view"
PROJECT_FINANCIAL_FIELDS = {
    "pipeline_amount", "labor_cost", "direct_cost", "received_cny",
    "receivable_cny", "receivable_usd", "gross_profit_cny", "contracts", "costs",
    "bank_received_cny", "bank_direct_cost",
}

from . import access_repository as repo
from . import project_task_repository
from . import service as business
from . import models
from .viewer_context import MiniViewerProfile, coerce_mini_viewer, require_self_actor


async def project_finance_org_ids(scope):
    if PROJECT_FINANCE_PERMISSION not in scope.user.permissions:
        return set()
    return {row["id"] for row in await organizations(scope, PROJECT_FINANCE_PERMISSION)}


async def require_project_finance(scope, org_id):
    if org_id not in await project_finance_org_ids(scope):
        raise AppException(message="无权查看或维护该组织的项目费用与成本", status_code=403)


def project_payload(value, can_view_financial):
    return {
        **{key: item for key, item in value.items() if can_view_financial or key not in PROJECT_FINANCIAL_FIELDS},
        "can_view_financial": can_view_financial,
    }


async def organizations(scope, permission="mini:access"):
    async with get_session_context() as session:
        return await repo.organizations(session, scope.user, scope.selected_org_id, permission)

async def owner(scope, model, identity):
    async with get_session_context() as session:
        org = await repo.record_org(session, scope.user, model, UUID(str(identity)), scope.selected_org_id)
    if org is None:
        raise AppException(message="记录不存在或不在当前授权数据范围内", status_code=404)
    return org

async def new_org(scope, requested=None):
    selected = UUID(str(requested)) if requested else scope.selected_org_id
    if requested and scope.selected_org_id is not None and selected != scope.selected_org_id:
        raise AppException(message="表单组织与请求筛选组织不一致", status_code=422)
    if selected is not None:
        ensure_org_access(scope.user, selected, "mini:access")
        async with get_session_context() as session:
            found = await repo.organizations(session, scope.user, selected)
        if not found:
            raise AppException(message="所属组织不存在或不可访问", status_code=403)
        return selected
    choices = await organizations(scope)
    if len(choices) == 1:
        return choices[0]["id"]
    raise AppException(message="请选择本次操作的所属组织", status_code=422)

def tagged(value, org):
    if isinstance(value, list):
        return [tagged(row, org) for row in value]
    if isinstance(value, dict):
        nested = {**value}
        for key in ["contracts", "costs", "setting", "plans", "brackets", "receipts", "lines"]:
            if key in nested:
                nested[key] = tagged(nested[key], org)
        return {**nested, "org_id": str(org["id"]), "org_name": org["org_name"]}
    return value

READ_LISTS = {"employees", "attendance", "salaries", "projects", "loans", "reimbursements", "fixed_costs", "social_plans", "social_bases", "social_bills"}
# (业务模型, 位置参数中记录id的下标)；嵌套动作按父单据自身归属办理。
RECORDS = {
    "save_employee": (models.SampleEmployee, 1), "write_plan": (models.SampleSocialPlan, 1),
    "update_line": (models.SamplePayslip, 1), "save_project": (models.SampleProject, 1),
    "project_detail": (models.SampleProject, 0), "add_contract": (models.SampleProject, 1),
    "add_plan": (models.SampleContract, 1), "add_project_receipt": (models.SampleContract, 1),
    "add_project_cost": (models.SampleProject, 1), "repay_loan": (models.SampleLoan, 1),
    "loan_repayments": (models.SampleLoan, 0), "reimbursement_action": (models.SampleReimbursement, 1), "add_reimbursement_files": (models.SampleReimbursement, 1),
    "social_bill_detail": (models.SocialBill, 0),
    "charge_fixed_cost": (models.SampleFixedCost, 1),
}
REFERENCES = {
    "save_social_basis": (models.SampleEmployee, "employee_id"),
    "add_salary": (models.SampleEmployee, "employee_id"),
    "add_cash_entry": (models.SampleAccount, "account_id"),
    "save_cash_checkpoint": (models.SampleAccount, "account_id"), "create_fixed_cost": (models.SampleAccount, "account_id"),
}

async def read(scope, name, args):
    choices = await organizations(scope)
    if name == "projects":
        financial_orgs = await project_finance_org_ids(scope)
        results = []
        for org in choices:
            can_view = org["id"] in financial_orgs
            rows = await business.projects(org["id"], include_financial=can_view)
            results.extend(tagged(project_payload(row, can_view), org) for row in rows)
        if results:
            async with get_session_context() as session:
                counts = await project_task_repository.project_counts(session, scope)
            for row in results:
                row["task_count"], row["completed_task_count"] = counts.get(row["id"], (0, 0))
        return results
    values = [(org, await getattr(business, name)(org["id"], *args)) for org in choices]
    if name in READ_LISTS:
        return [row for org, result in values for row in tagged(result, org)]
    if name == "cash_ledger":
        from app.framework.harness_context import is_model_request
        from . import project_settlement_repository as settlement
        if not is_model_request() and PROJECT_FINANCE_PERMISSION in scope.user.permissions:
            allowed = await project_finance_org_ids(scope)
            async with get_session_context() as db:
                for org, result in values:
                    if org["id"] not in allowed:
                        continue
                    labels = await settlement.ledger_labels(db, org["id"])
                    for item in result["entries"]:
                        if item.get("bank"):
                            item["linked_project_name"] = labels.get(str(item["id"]))
                            item["can_match_project"] = bool(item["linked_project_name"] or not item["purpose_locked"])
        return {"purpose_options": [{"org_id": str(org["id"]), "purpose": label} for org, result in values for label in result.get("purpose_options", [])],
                **{key: [row for org, result in values for row in tagged(result[key], org)] for key in ["accounts", "entries", "checkpoints"]}, **{key: sum(result[key] for _, result in values) for key in ["month_income", "month_expense", "month_net"]}}
    if name == "payroll_lines":
        states = {result["status_code"] for _, result in values if result["status_code"]}
        return {"status_code": next(iter(states)) if len(states) == 1 else "mixed" if states else "",
                "batches": [{"id": result["payroll_id"], "org_id": str(org["id"]),
                             "org_name": org["org_name"], "status_code": result["status_code"]}
                            for org, result in values if result.get("payroll_id")],
                "lines": [{**row, "payroll_status_code": result["status_code"]} for org, result in values for row in tagged(result["lines"], org)]}
    if name == "software_claims":
        return [row for org, result in values for row in tagged(result, org)]
    if name == "export_csv":
        output = io.StringIO(); writer = csv.writer(output); wrote = False
        for org, value in values:
            rows = list(csv.reader(io.StringIO(value.lstrip("\ufeff"))))
            if not rows: continue
            if not wrote: writer.writerow(["所属组织", *rows[0]]); wrote = True
            writer.writerows([[org["org_name"], *row] for row in rows[1:]])
        return "\ufeff" + output.getvalue()
    raise RuntimeError("未声明的跨组织查询")

async def history(scope):
    async with get_session_context() as session:
        rows = await repo.history(session, scope.user, scope.selected_org_id)
        orgs = {str(row["id"]): row["org_name"] for row in await repo.organizations(session, scope.user)}
    return [{"id": str(row.id), "org_id": str(row.org_id), "org_name": orgs.get(str(row.org_id), ""), "sheet_name": row.sheet_name, "row_no": row.row_no, "source_name": row.source_name, "source_cells": row.source_cells, "handling_key": row.handling_key, "handling_note": row.handling_note} for row in rows]

async def invoke(name, scope, *args):
    if name in READ_LISTS | {"cash_ledger", "payroll_lines", "export_csv", "software_claims"}:
        return await read(scope, name, args)
    args = list(args)
    payload = args[-1] if args and isinstance(args[-1], dict) else None
    requested = payload.get("org_id") if payload else None
    if payload is not None:
        args[-1] = {key: value for key, value in payload.items() if key != "org_id"}
    if name in RECORDS and args[RECORDS[name][1]] is not None:
        model, index = RECORDS[name]
        org_id = await owner(scope, model, args[index])
    elif name in REFERENCES:
        model, key = REFERENCES[name]
        org_id = await owner(scope, model, payload[key])
    else:
        org_id = await new_org(scope, requested)
    if requested and UUID(str(requested)) != org_id:
        raise AppException(message="所属组织必须与关联记录一致，不能通过编辑移动历史数据", status_code=422)
    if name in {"project_detail", "add_contract", "add_plan", "add_project_receipt", "add_project_cost"}:
        await require_project_finance(scope, org_id)
    if name == "save_project":
        can_view_financial = org_id in await project_finance_org_ids(scope)
        if not can_view_financial and "pipeline_amount" in args[-1]:
            raise AppException(message="无权修改项目管道金额", status_code=403)
    if name in {"create_loan", "create_reimbursement"}:
        # 往来账归属和任职归属分别授权；筛选资金组织不能用于过滤往来对象的任职组织。
        counterparty_org = await owner(BusinessScope(scope.user), models.SampleEmployee, payload["employee_id"])
        person_argument = "counterparty_org_id" if name == "create_loan" else "claimant_org_id"
        result = await getattr(business, name)(org_id, *args, **{person_argument: counterparty_org}, **({"actor": scope.user} if name == "create_reimbursement" else {}))
    elif name == "save_project":
        result = await business.save_project(org_id, *args, actor=scope.user)
    elif name == "add_reimbursement_files":
        result = await business.add_reimbursement_files(org_id, *args, actor=scope.user)
    else:
        result = await getattr(business, name)(org_id, *args)
    if name == "project_detail":
        result = project_payload(result, True)
    elif name == "save_project":
        result = project_payload(result, can_view_financial)
    if isinstance(result, (dict, list)):
        matching = next((row for row in await organizations(scope) if row["id"] == org_id), {"id": org_id, "org_name": ""})
        return tagged(result, matching)
    return result

async def flex_fields(scope, form_key: str):
    return await business.flex_fields(form_key)


async def create_flex_field(scope, payload: dict):
    return await business.create_flex_field(scope.user_id, payload)


async def update_flex_field(scope, field_id, payload: dict):
    return await business.update_flex_field(scope.user_id, field_id, payload)


def _page_args(page: int, page_size: int) -> tuple[int, int]:
    page = max(1, int(page or 1))
    page_size = min(100, max(1, int(page_size or 20)))
    return page, page_size


async def page_reimbursements(
    scope,
    *,
    page: int = 1,
    page_size: int = 20,
    keyword: str | None = None,
    status_code: str | None = None,
    occurred_month: str | None = None,
    is_unmatched: bool = False,
):
    """费用报销后端分页；跨授权组织一次查询。"""
    from datetime import date as date_cls
    page, page_size = _page_args(page, page_size)
    month = None
    if occurred_month:
        try:
            year, mon = occurred_month.split("-")
            month = date_cls(int(year), int(mon), 1)
        except (TypeError, ValueError):
            raise AppException(message="发生账期格式应为 YYYY-MM", status_code=422)
    choices = await organizations(scope)
    org_map = {org["id"]: org for org in choices}
    async with get_session_context() as session:
        from . import repository
        from .reimbursement_files import BUSINESS_TYPE as REIMBURSEMENT_FILES
        from app.modules.file.service import service as file_service
        total, rows = await repository.page_reimbursements(
            session, list(org_map), page=page, page_size=page_size, keyword=keyword,
            status_code=status_code, occurred_month=month, is_unmatched=is_unmatched)
        people = await repository.financial_person_names(session, [row.employee_id for row in rows])
        attachments = await file_service.items_for_business(session, REIMBURSEMENT_FILES, [row.id for row in rows])
        from app.framework.datetime_local import local_now
        from app.framework.harness_context import is_model_request
        today = local_now().date()
        items = []
        for row in rows:
            org = org_map.get(row.org_id, {"id": row.org_id, "org_name": ""})
            data = repository.dump_model(row)
            if is_model_request():
                data.pop("payment_note", None)
            if row.status_code == "paid" and not row.cash_entry_id and row.paid_on:
                data["unmatched_days"] = (today - row.paid_on).days
            items.append(tagged({
                **data,
                **people.get(row.employee_id, {}),
                "attachments": attachments.get(row.id, []),
            }, org))
        summary = await repository.reimbursement_totals(session, list(org_map), today)
        return {"items": items, "total": total, "page": page, "page_size": page_size, "summary": summary}


async def page_software_claims(scope, period_month: str, *, page: int = 1, page_size: int = 20):
    """软件报销后端分页；按工资月，跨授权组织一次查询。"""
    page, page_size = _page_args(page, page_size)
    choices = await organizations(scope)
    org_map = {org["id"]: org for org in choices}
    from . import software_claim_service as claims
    return await claims.admin_page(list(org_map), period_month, page=page, page_size=page_size, org_map=org_map)


def _occurred_month(occurred_month: str | None):
    from datetime import date as date_cls
    if not occurred_month:
        return None
    try:
        year, mon = occurred_month.split("-")
        return date_cls(int(year), int(mon), 1)
    except (TypeError, ValueError):
        raise AppException(message="发生账期格式应为 YYYY-MM", status_code=422)


async def _reimbursement_page(session, org_ids, rows_args):
    from . import repository
    from .reimbursement_files import BUSINESS_TYPE as REIMBURSEMENT_FILES
    from app.modules.file.service import service as file_service
    total, rows = await repository.page_reimbursements(session, org_ids, **rows_args)
    people = await repository.financial_person_names(session, [row.employee_id for row in rows])
    attachments = await file_service.items_for_business(session, REIMBURSEMENT_FILES, [row.id for row in rows])
    return total, rows, people, attachments


def _self_viewer(viewer: MiniViewerProfile | dict) -> MiniViewerProfile:
    return coerce_mini_viewer(viewer)


async def self_page_reimbursements(viewer, *, page: int = 1, page_size: int = 20, keyword: str | None = None, status_code: str | None = None, occurred_month: str | None = None):
    """本人费用报销。忽略调用方组织筛选，只按绑定员工过滤。"""
    viewer = _self_viewer(viewer)
    page, page_size = _page_args(page, page_size)
    async with get_session_context() as session:
        from . import repository
        total, rows, people, attachments = await _reimbursement_page(session, None, {
            "page": page, "page_size": page_size, "keyword": keyword, "status_code": status_code,
            "occurred_month": _occurred_month(occurred_month), "employee_id": viewer.employee_id,
        })
        items = []
        for row in rows:
            org = {"id": row.org_id, "org_name": viewer.org_name if row.org_id == viewer.org_id else ""}
            items.append(tagged({
                **{k: v for k, v in repository.dump_model(row).items() if k not in {"payment_note", "cash_entry_id", "account_id"}},
                **people.get(row.employee_id, {}),
                "attachments": attachments.get(row.id, []),
            }, org))
        return {"items": items, "total": total, "page": page, "page_size": page_size}


async def create_own_reimbursement(viewer, payload: dict):
    """新建报销单固定为本人及绑定组织，忽略客户端传入的员工和组织。"""
    viewer = _self_viewer(viewer)
    actor = require_self_actor(viewer)
    body = {key: value for key, value in payload.items() if key != "org_id"}
    body["employee_id"] = viewer.employee_id
    return await business.create_reimbursement(
        viewer.org_id, actor.user_id, body, claimant_org_id=viewer.org_id, actor=actor)


async def _own_reimbursement_row(viewer: MiniViewerProfile, reimbursement_id):
    async with get_session_context() as session:
        from . import repository
        return await repository.get_employee_reimbursement(session, viewer.employee_id, reimbursement_id)


async def submit_own_reimbursement(viewer, reimbursement_id):
    viewer = _self_viewer(viewer)
    actor = require_self_actor(viewer)
    row = await _own_reimbursement_row(viewer, reimbursement_id)
    if row is None:
        raise AppException(message="报销单不存在", status_code=404)
    return await business.reimbursement_action(row.org_id, actor.user_id, reimbursement_id, "submit", None)


async def add_own_reimbursement_files(viewer, reimbursement_id, payload: dict):
    viewer = _self_viewer(viewer)
    actor = require_self_actor(viewer)
    row = await _own_reimbursement_row(viewer, reimbursement_id)
    if row is None:
        raise AppException(message="报销单不存在", status_code=404)
    return await business.add_reimbursement_files(
        row.org_id, actor.user_id, reimbursement_id, payload, actor=actor)


async def self_payroll_lines(viewer, month: str):
    """本人工资行。组织工资册状态保留，以便员工知道当月是否已封账。"""
    viewer = _self_viewer(viewer)
    result = await business.payroll_lines(viewer.org_id, month, employee_id=viewer.employee_id)
    lines = [row for row in result.get("lines", []) if str(row.get("employee_id")) == str(viewer.employee_id)]
    org = {"id": viewer.org_id, "org_name": viewer.org_name}
    batches = []
    if result.get("payroll_id"):
        batches.append({
            "id": result["payroll_id"], "org_id": str(viewer.org_id),
            "org_name": viewer.org_name, "status_code": result.get("status_code") or "",
        })
    return {"status_code": result.get("status_code") or "", "batches": batches, "lines": tagged(lines, org)}


async def self_page_software_claims(viewer, period_month: str, *, page: int = 1, page_size: int = 20):
    viewer = _self_viewer(viewer)
    page, page_size = _page_args(page, page_size)
    from . import software_claim_service as claims
    org = {"id": viewer.org_id, "org_name": viewer.org_name}
    return await claims.admin_page(
        [], period_month, page=page, page_size=page_size,
        org_map={viewer.org_id: org}, employee_id=viewer.employee_id)


_ALLOWED = READ_LISTS | set(RECORDS) | set(REFERENCES) | {"create_loan", "create_reimbursement", "read_setting", "write_setting", "save_cash_account", "import_cash_entries", "save_attendance", "calculate", "close_payroll", "cash_ledger", "payroll_lines", "export_csv", "software_claims"}
def __getattr__(name):
    if name not in _ALLOWED:
        raise AttributeError(name)
    async def call(scope, *args):
        return await invoke(name, scope, *args)
    return call
