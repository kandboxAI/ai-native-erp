"""从已确认银行流水核对项目收支，始终不新增资金流水。"""
from collections import defaultdict

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from . import project_settlement_repository as repo, repository, scoped_service, social_repository
from .models import ProjectSettlement, SampleCashEntry


async def options(db, org, entry):
    income = entry.direction_code == "income"
    totals, candidates = await repo.choices(db, org, income, entry.amount)
    grouped = defaultdict(list)
    for target, key, day, note in candidates:
        grouped[target].append(dict(id=key, date=day, name=note, same_day=day == entry.occurred_on))
    result = []
    for key, project_id, name, contract, total in await repo.targets(db, org, income):
        if entry.project_id and project_id != entry.project_id:
            continue
        items = sorted(grouped[key], key=lambda r: (r["same_day"], r["date"]), reverse=True)
        remaining = total - totals.get(key, 0) if income else None
        result.append(dict(id=key, project_id=project_id, project_name=name, contract_no=contract,
                           remaining=str(remaining) if income else None, candidates=items,
                           can_create=not any(r["same_day"] for r in items)
                           and (not income or remaining >= entry.amount)))
    return result


async def reconcile(scope, entry_id, *, body=None, undo=None):
    if is_model_request():
        raise AppException("请在收支流水页面核对项目收支", 403)
    org = await scoped_service.owner(scope, SampleCashEntry, entry_id)
    await scoped_service.require_project_finance(scope, org)
    write = body is not None or undo is not None
    async with get_session_context() as db:
        if write:
            await social_repository.lock_org(db, org)
        entry = await repo.bank_entry(db, org, entry_id, write)
        if not entry:
            raise AppException("请选择已确认且没有其他业务来源的银行流水", 409)
        links = await repo.active_links(db, org, entry_id=entry.id)
        if links:
            link = links[0]
            if body:
                raise AppException("流水已关联项目，请刷新", 409)
            if not undo:
                record = await repo.linked_record(db, org, link)
                if not record:
                    raise AppException("项目记录不存在或已变更，请核对", 409)
                if link.receipt_id:
                    contract = await repository.get_contract(db, org, record.contract_id)
                    if not contract:
                        raise AppException("合同已变更，请核对", 409)
                    description = contract.contract_no
                else:
                    description = record.cost_name
                return dict(link_id=link.id, is_generated=link.is_generated, record_name=description, targets=[])
            if link.id != undo:
                raise AppException("关联已变化，请刷新后重试", 409)
            now = utc_now()
            if link.is_generated:
                record = await repo.linked_record(db, org, link)
                if not record or record.amount != entry.amount:
                    raise AppException("项目收支记录已变化，请人工核对", 409)
                record.deleted_at, record.deleted_by = now, scope.user_id
                record.updated_at, record.updated_by = now, scope.user_id
            link.deleted_at, link.deleted_by = now, scope.user_id
            link.updated_at, link.updated_by = now, scope.user_id
            await db.commit()
            return dict(unlinked=True)
        if undo:
            raise AppException("该关联已撤销，请刷新", 409)
        income = entry.direction_code == "income"
        if not income and (not any(e.id == entry.id for e, *_ in await social_repository.bank_expenses(db, org))
                           or any(a.cash_entry_id == entry.id for a in await social_repository.allocations(db, org))):
            raise AppException("该支出已被报销或薪酬占用，不能重复计入项目", 409)
        targets = await options(db, org, entry)
        if not body:
            return dict(targets=targets)
        target = next((item for item in targets if item["id"] == body.target_id), None)
        if not body.confirmed or not target:
            raise AppException("请选择当前组织的项目或人民币合同并确认", 422)
        record_id = body.existing_id
        if record_id:
            if not any(r["id"] == record_id for r in target["candidates"]):
                raise AppException("所选项目记录已核对或金额不符，请刷新", 409)
        else:
            if not target["can_create"]:
                raise AppException("已有同日同额记录或超过合同应收，请核对已有记录", 409)
            if income:
                record = await repository.add_receipt(db, org, target["id"], dict(
                    received_on=entry.occurred_on, amount=entry.amount), scope.user_id)
            else:
                if not body.cost_name:
                    raise AppException("请填写直接成本名称", 422)
                record = await repository.add_cost(db, org, target["id"], dict(
                    cost_name=body.cost_name, occurred_on=entry.occurred_on, amount=entry.amount), scope.user_id)
            record_id = record.id
        link = ProjectSettlement(org_id=org, project_id=target["project_id"], cash_entry_id=entry.id,
                                 receipt_id=record_id if income else None, cost_id=None if income else record_id,
                                 is_generated=not body.existing_id, created_by=scope.user_id, updated_by=scope.user_id)
        await repo.save(db, link)
        await db.commit()
        return dict(link_id=link.id)


async def finance_summary(scope, project_id):
    detail = await scoped_service.project_detail(scope, project_id)
    result = {key: detail[key] for key in (
        "received_cny", "receivable_cny", "receivable_usd", "labor_cost", "direct_cost",
        "bank_received_cny", "bank_direct_cost", "gross_profit_cny")}
    return {**result, "project_id": str(project_id),
            "note": "累计已登记金额。银行核对的回款和成本已计入对应总额。毛利按人民币回款减人力和直接成本计算，美元另列。"}
