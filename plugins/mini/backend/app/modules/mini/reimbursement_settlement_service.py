"""普通费用报销只核对已导入银行支出，允许同一员工合并转账。"""
from decimal import Decimal

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from . import repository, scoped_service, social_repository as finance
from .models import SampleReimbursement


def describe(entry):
    return dict(id=entry.id, amount=str(entry.amount), date=entry.occurred_on, account_id=entry.account_id)


async def settle(scope, identity, body=None):
    if is_model_request():
        raise AppException("请在管理端核对报销付款", 403)
    org = await scoped_service.owner(scope, SampleReimbursement, identity)
    async with get_session_context() as db:
        if body:
            await finance.lock_org(db, org)
        claim = await repository.get_reimbursement(db, org, identity)
        if claim is None:
            raise AppException("报销单不存在", 404)
        if claim.cash_entry_id or claim.status_code == "posted":
            if body:
                raise AppException("该报销单已关联支出，请刷新", 409)
            entry = await repository.reimbursement_entry(db, org, claim)
            if not entry:
                raise AppException("未找到原始支出记录", 404)
            account = await repository.get_account(db, org, entry.account_id)
            return dict(linked=dict(**describe(entry), account_name=account.account_name if account else "历史账户"))
        if claim.status_code not in {"pending_payment", "paid"}:
            raise AppException("只能核对已审批的报销单", 409)
        today = local_now().date()
        used = {a.cash_entry_id for a in await finance.allocations(db, org)}
        entries = {e.id: dict(**describe(e), hint=hint, counterparty=counterparty, account_name=name)
                   for e, hint, counterparty, name in await finance.bank_expenses(db, org)
                   if e.id not in used and e.occurred_on <= today}
        if not body:
            masks = await repository.bank_masks(db, [claim.employee_id])
            group = await repository.reimbursement_group(db, org, claim.employee_id)
            return dict(entries=list(entries.values()), account=masks.get(claim.employee_id, {}).get("account_no_masked", ""),
                        claims=[dict(id=r.id, subject=r.subject, amount=str(r.amount), paid_on=r.paid_on,
                                     account_id=r.account_id, occurred_on=r.occurred_on) for r in group])

        ids = [identity, *body.other_ids]
        entry = entries.get(body.cash_entry_id)
        if not body.confirmed or not entry or len(set(ids)) != len(ids):
            raise AppException("请重新选择未核对的银行支出及报销单", 409)
        rows = await repository.reimbursement_group(db, org, claim.employee_id, ids)
        if len(rows) != len(ids):
            raise AppException("仅可合并同一组织、同一员工尚未对账的已审批报销单", 409)
        if sum(r.amount for r in rows) != Decimal(entry["amount"]):
            raise AppException("报销合计与银行支出不一致，请核对金额", 422)
        for row in rows:
            if row.account_id and row.account_id != entry["account_id"]:
                raise AppException("登记的付款账户与银行支出不一致", 422)
            row.cash_entry_id = body.cash_entry_id
            row.account_id = entry["account_id"]
            row.paid_on = row.paid_on or entry["date"]
            row.status_code = "paid"
            row.updated_by, row.updated_at = scope.user_id, utc_now()
        await db.commit()
        return {"count": len(rows)}
