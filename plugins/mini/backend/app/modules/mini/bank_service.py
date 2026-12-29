"""银行流水导入。草案按创建人隔离，入账在单个事务中复查、认领并写入。"""
from collections import defaultdict
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request

from . import bank_archive_service as archives, bank_repository as repo, repository, scoped_service, service
from .cash_purpose_service import assigned, bank_details, clean, history, suggested_purpose
from .bank_parser import ZONE, digest, parse
from .models import BankBinding, BankDraft, BankLine


def human():
    if is_model_request():
        raise AppException("请在 ERP 收支流水页面操作", 403)


def receipt(draft, lines):
    return dict(id=str(draft.id), revision=draft.revision, count=len(lines))


async def stage(scope, body):
    org = await scoped_service.new_org(scope, body.org_id)
    key, masked, rows = await run_in_threadpool(parse, body.content_base64, org)
    audit = dict(org_id=org, created_by=scope.user_id, updated_by=scope.user_id)
    async with get_session_context() as db:
        draft = BankDraft(**audit, account_hash=key, account_no_masked=masked,
                          request_no=str(body.request_no) if body.request_no else None)
        try:
            await repo.save(db, draft)
        except IntegrityError:
            raise AppException("上传编号已使用，请先核对已有草案", 409) from None
        await repo.save(db, archives.create(draft, body))
        await history(db, org, rows)
        for row in rows:
            if suggestion := suggested_purpose(row):
                row["purpose"] = suggestion
        lines = [BankLine(**audit, draft_id=draft.id, **data) for data in rows]
        await repo.save(db, *lines)
        result = receipt(draft, lines)
        await db.commit()
        return result


async def lookup(scope, request_no):
    async with get_session_context() as db:
        draft = await repo.by_request(db, scope.user_id, request_no)
        if not draft:
            raise AppException("未找到本人的导入草案", 404)
        identity = draft.id
    org = await scoped_service.owner(scope, BankDraft, identity)
    async with get_session_context() as db:
        return receipt(*await load(db, scope, org, identity))


async def pending(scope):
    human()
    org = await scoped_service.new_org(scope)
    async with get_session_context() as db:
        return [dict(id=d.id, account=d.account_no_masked, created_at=d.created_at)
                for d in await repo.drafts(db, org, scope.user_id)]


async def load(db, scope, org, identity, revision=None):
    draft, lines = await repo.load(db, org, scope.user_id, identity, revision is not None)
    if not draft or not lines:
        raise AppException("未找到本人的导入草案，请核对组织", 404)
    if draft.account_id or (revision is not None and revision != draft.revision):
        raise AppException("草案已登记或版本已更新，请刷新", 409)
    return draft, lines


def direction(line):
    return "income" if line.amount > 0 else "expense"


def local(line):
    return line.occurred_at.astimezone(ZONE)


async def review(scope, identity, page):
    org = await scoped_service.owner(scope, BankDraft, identity)
    async with get_session_context() as db:
        draft, lines = await load(db, scope, org, identity)
        page_lines = lines[(page - 1) * 50:page * 50]
        posted = await repo.posted_hashes(db, org, page_lines)
        return {**receipt(draft, lines), "items": [
            dict(row_no=r.row_no, direction=direction(r), hint=r.hint, category_code=r.category_code,
                 needs_purpose=not assigned(r.purpose) and r.transaction_hash not in posted)
            for r in page_lines]}


def changes_by_row(lines, changes):
    valid = {line.row_no: line for line in lines}
    result = {}
    for item in changes:
        line = valid.get(item.row_no)
        if not line or item.row_no in result:
            raise AppException("行号无效或重复", 422)
        service._check_entry(direction(line), item.category_code, abs(line.amount))
        result[item.row_no] = item
    return result


async def revise(scope, identity, body):
    org = await scoped_service.owner(scope, BankDraft, identity)
    async with get_session_context() as db:
        draft, lines = await load(db, scope, org, identity, body.revision)
        changes = changes_by_row(lines, body.changes)
        now = utc_now()
        for line in lines:
            if item := changes.get(line.row_no):
                line.category_code = item.category_code
                if "purpose" in item.model_fields_set:
                    line.purpose = clean(item.purpose)
                line.updated_at, line.updated_by = now, scope.user_id
        draft.revision += 1
        draft.updated_at, draft.updated_by = now, scope.user_id
        result = receipt(draft, lines)
        await db.commit()
        return result


async def discard(scope, identity, revision):
    human()
    org = await scoped_service.owner(scope, BankDraft, identity)
    async with get_session_context() as db:
        draft, lines = await load(db, scope, org, identity, revision)
        now = utc_now()
        await repo.remove_temporary_archive(db, draft)
        for row in [draft, *lines]:
            row.deleted_at, row.deleted_by = now, scope.user_id
        await db.commit()


def reconcile(draft, lines, account_id, banks, links, entries, posted):
    binding = next((b for b in links if b.account_hash == draft.account_hash), None)
    if binding and account_id and binding.account_id != account_id:
        raise AppException("银行账号已绑定其他账户，请刷新", 409)
    selected = binding.account_id if binding else account_id
    occupied = {b.account_id for b in links}
    options = {b.id: b for b in banks if b.id not in occupied or (binding and b.id == selected)}
    if selected and selected not in options:
        raise AppException("账户不可用或已绑定其他银行账号", 409)
    first, last = lines[0], lines[-1]
    opening = first.balance - first.amount
    known = {r.transaction_hash: r for r in posted}
    used = {r.entry_id for r in posted}
    candidates = defaultdict(list)
    for entry in entries:
        if entry.account_id == selected and entry.id not in used:
            candidates[entry.occurred_on, entry.direction_code, entry.amount].append(entry)
    items, warnings = [], []
    if selected and options[selected].opening_on > local(first).date():
        warnings.append("流水早于该账户的期初日期，请核对账户或重新选择导出区间。")
    if posted:
        latest = posted[-1]
        if first.occurred_at > latest.occurred_at and opening != latest.balance:
            warnings.append("本批期初与上批末笔余额不符，可能漏导，请补齐中间交易。")
        incoming = {l.transaction_hash for l in lines}
        if any(first.occurred_at <= r.occurred_at <= last.occurred_at and
               r.transaction_hash not in incoming for r in posted):
            warnings.append("本批范围内有已导入交易未出现在文件中，请核对导出条件。")
        if any(r.occurred_at <= latest.occurred_at and r.transaction_hash not in known for r in lines):
            warnings.append("存在与已登记时段重叠的新交易，请核对原始明细及历史余额。")
    for line in lines:
        previous = known.get(line.transaction_hash)
        duplicate = previous is not None
        supplement = duplicate and previous.archive_id is None
        matches = [] if duplicate else candidates[local(line).date(), direction(line), abs(line.amount)]
        items.append(dict(**bank_details(line), supplement=supplement, row_no=line.row_no, occurred_at=local(line).strftime("%Y-%m-%d %H:%M:%S"),
            amount=str(line.amount), balance=str(line.balance), hint=line.hint, purpose=assigned(line.purpose),
            counterparty=line.counterparty_masked, category_code=line.category_code, duplicate=duplicate,
            candidates=[dict(id=str(e.id), category_code=e.category_code, purpose=assigned(e.purpose), summary=e.summary or "")
                        for e in sorted(matches, key=lambda x: str(x.id))]))
    return {**receipt(draft, lines), "org_id": str(draft.org_id), "account": draft.account_no_masked,
            "account_id": str(selected) if selected else None, "bound": bool(binding),
            "accounts": [dict(id=str(b.id), name=b.account_name) for b in options.values()],
            "income": str(sum((r.amount for r in lines if r.amount > 0), Decimal("0.00"))),
            "expense": str(sum((-r.amount for r in lines if r.amount < 0), Decimal("0.00"))),
            "opening": str(opening), "closing": str(last.balance), "items": items, "warnings": warnings,
            "preview": digest(draft.id, draft.revision, selected, bool(binding), items, warnings)}


async def preview(scope, identity, account_id):
    human()
    org = await scoped_service.owner(scope, BankDraft, identity)
    async with get_session_context() as db:
        draft, lines = await load(db, scope, org, identity)
        ctx = await repo.context(db, org, draft.account_hash, local(lines[0]).date(), local(lines[-1]).date(), False)
        return reconcile(draft, lines, account_id, *ctx)


def decisions(lines, info, choices):
    changes = changes_by_row(lines, choices)
    used = set()
    if set(changes) != {r["row_no"] for r in info["items"] if not r["duplicate"]}:
        raise AppException("请核对每笔新增或待匹配的流水", 422)
    for row in info["items"]:
        if row["duplicate"]:
            continue
        match = changes[row["row_no"]].match
        if match != "new":
            if match in used or str(match) not in {m["id"] for m in row["candidates"]}:
                raise AppException("同一笔已有流水不能重复匹配，请重新核对", 422)
            used.add(match)
    return changes


async def apply(scope, identity, body):
    human()
    if not body.confirmed or bool(body.account_id) == bool(body.account_name):
        raise AppException("请选择账户或填写新账户名称并确认", 422)
    org = await scoped_service.owner(scope, BankDraft, identity)
    try:
        async with get_session_context() as db:
            draft, lines = await load(db, scope, org, identity, body.revision)
            start, end = local(lines[0]).date(), local(lines[-1]).date()
            ctx = await repo.context(db, org, draft.account_hash, start, end, True)
            info = reconcile(draft, lines, body.account_id, *ctx)
            if body.preview != info["preview"] or info["account_id"] != (str(body.account_id) if body.account_id else None):
                raise AppException("对账结果已变更，请刷新后确认", 409)
            if info["warnings"]:
                raise AppException(info["warnings"][0], 409)
            changes = decisions(lines, info, body.choices)
            archive = await repo.draft_archive(db, draft)
            if archive is None:
                raise AppException("旧草案没有归档原件，请放弃后重新上传原表", 409)
            archives.unpack(archive)
            uid = scope.user_id
            account_id = body.account_id
            if not account_id:
                account = await repository.save_account(db, org, dict(account_name=body.account_name,
                    account_type_code="bank", opening_on=start, opening_balance=Decimal(info["opening"])), uid)
                account_id = account.id
            if not info["bound"]:
                await repo.save(db, BankBinding(org_id=org, account_id=account_id, account_hash=draft.account_hash,
                                               created_by=uid, updated_by=uid))
            created = 0
            targets = {row.transaction_hash: row for row in ctx[3]}
            entries = {entry.id: entry for entry in ctx[2] if entry.account_id == account_id}
            supplement = {row["row_no"] for row in info["items"] if row["supplement"]}
            matched_categories = {e.id: e.category_code for e in ctx[2]}
            for line in lines:
                if line.row_no in supplement:
                    original = targets[line.transaction_hash]
                    entry = entries.get(original.entry_id)
                    if entry is None:
                        raise AppException("原流水已变更，请刷新核对", 409)
                    original.archive_id, original.archive_row_no = archive.id, line.row_no
                    for key, value in bank_details(line).items():
                        if not getattr(original, key):
                            setattr(original, key, value)
                    original.updated_at, original.updated_by = utc_now(), uid
                    old_summary = f"银行导入 · {original.hint} · {original.counterparty_masked}".strip()
                    if entry.summary == old_summary and (line.bank_summary or line.bank_purpose):
                        entry.summary = (line.bank_summary or line.bank_purpose)[:255]
                        entry.updated_at, entry.updated_by = utc_now(), uid
                    continue
                if not (item := changes.get(line.row_no)):
                    continue
                if item.match == "new":
                    entry = await repository.add_entry(db, org, dict(account_id=account_id, occurred_on=local(line).date(),
                        direction_code=direction(line), category_code=item.category_code, amount=abs(line.amount),
                        purpose=clean(item.purpose) if "purpose" in item.model_fields_set else assigned(line.purpose),
                        summary=(line.bank_summary or line.bank_purpose or f"银行导入 · {line.hint}")[:255]), uid)
                    line.entry_id = entry.id
                    created += 1
                else:
                    line.entry_id = item.match
                line.archive_id, line.archive_row_no = archive.id, line.row_no
                line.category_code = matched_categories.get(line.entry_id, item.category_code)
                line.updated_at, line.updated_by = utc_now(), uid
            if not changes and not supplement:
                await repo.remove_temporary_archive(db, draft)
            draft.account_id = account_id
            draft.updated_at, draft.updated_by = utc_now(), uid
            checks = await repository.list_checkpoints(db, org)
            existing = next((c for c in checks if c.account_id == account_id and c.balance_on == end), None)
            if changes and not existing:
                await repository.save_checkpoint(db, org, dict(account_id=account_id, balance_on=end,
                    balance_kind_code="mid_month", amount=lines[-1].balance), uid)
            conflict = bool(existing and existing.amount != Decimal(info["closing"]))
            await db.commit()
            return dict(created=created, matched=len(changes) - created, supplemented=len(supplement),
                        skipped=len(lines) - len(changes) - len(supplement),
                        checkpoint_conflict=conflict)
    except IntegrityError:
        raise AppException("账户名称冲突或流水已被登记，请刷新核对", 409) from None
