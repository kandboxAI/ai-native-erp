"""经营用途仅补充银行收支，不产生流水或改变金额。"""
from collections import defaultdict
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from . import bank_repository as repo, social_repository, scoped_service
from .models import SampleCashEntry

KINDS = {"salary": "工资", "social": "社保", "housing": "公积金", "tax": "个税"}
SOURCES = {"payroll": "工资", "social_bill": "社保及公积金", "reimbursement": "员工报销",
           "loan": "借款", "loan_repayment": "还款", "fixed_cost": "固定成本"}


PENDING = "待指定用途"


def assigned(value):
    text = " ".join((value or "").split())
    return None if text in {"", PENDING, "未分类", "其他", "其他收入", "其他支出"} else text


def clean(value):
    text = assigned(value)
    if not text:
        return None
    if text.startswith(("=", "+", "-", "@")) or any(ord(c) < 32 for c in text):
        raise AppException("请填写普通用途名称", 422)
    return text


BANK_FIELDS = ("voucher_no", "counterparty_bank_no", "bank_summary", "bank_purpose", "bank_extra_masked")


def bank_details(line):
    return {key: getattr(line, key) for key in BANK_FIELDS}


def suggested_purpose(line):
    value = assigned(line.get("bank_purpose"))
    if not value and line.get("bank_summary") in {"借款", "还款"}:
        value = line["bank_summary"]
    if (value and len(value) <= 64 and "***" not in value and not any(ord(c) < 32 for c in value)
            and not value.startswith(("=", "+", "-", "@"))):
        return value
    return None


async def links(db, org):
    pay, claims, projects = await repo.linked_purposes(db, org)
    result = {identity: {"员工报销": None} for identity in claims}
    for identity, receipt_id in projects:
        result[identity] = {"项目回款" if receipt_id else "项目直接成本": None}
    for identity, kind, amount in pay:
        parts = result.setdefault(identity, {})
        label = KINDS[kind]
        parts[label] = parts.get(label, 0) + amount
    return result


def display(row, associations):
    parts = associations.get(row.id, {})
    labels = sorted(parts)
    if labels:
        if None not in parts.values() and sum(parts.values()) < row.amount:
            labels.append("部分未分配")
        return " / ".join(labels), True
    if row.source_type_code:
        return SOURCES.get(row.source_type_code, "关联业务"), True
    return assigned(row.purpose) or PENDING, False


async def history(db, org, rows):
    keys = {r["purpose_match_hash"] for r in rows if r.get("purpose_match_hash")}
    if not keys:
        return
    known = defaultdict(set)
    associated = await links(db, org)
    for key, identity, purpose in await repo.purpose_history(db, org, keys):
        if identity not in associated and (label := assigned(purpose)):
            known[key].add(label)
    for row in rows:
        choices = known.get(row.get("purpose_match_hash"))
        if choices and len(choices) == 1:
            row["purpose"] = next(iter(choices))


async def update(scope, body):
    if is_model_request():
        raise AppException("正式流水请在收支流水页面确认用途", 403)
    ids = set(body.entry_ids)
    if len(ids) != len(body.entry_ids):
        raise AppException("流水不能重复选择", 422)
    org = await scoped_service.owner(scope, SampleCashEntry, body.entry_ids[0])
    purpose = clean(body.purpose)
    async with get_session_context() as db:
        await social_repository.lock_org(db, org)
        entries = await repo.purpose_entries(db, org, ids)
        if len(entries) != len(ids):
            raise AppException("请仅选择同一组织的有效流水", 422)
        associated = await links(db, org)
        if any(display(row, associated)[1] for row in entries):
            raise AppException("已匹配业务的流水由关联业务确定用途，请刷新后重选", 409)
        for row in entries:
            row.purpose = purpose
            row.updated_at, row.updated_by = utc_now(), scope.user_id
        await db.commit()
        return {"count": len(ids)}
