"""第一阶段教育收费编排；全部 AR 写入经公开 Service，预测不产生应收。"""
from app.framework.datetime_local import local_now
from datetime import date, timedelta
from hashlib import sha256
from types import SimpleNamespace as NS
from uuid import UUID

from app.auth.scope_filters import resolve_write_org_id, ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.ar.service import service as ar
from app.modules.ar.repository import repository as ar_repo
from app.modules.ar.schemas import ChargeInput
from .fee_service import service as fees, _scope_matches
from .fee_repository import fee_repository
from .fee_models import EduFeeBill
from .fee_management_models import EduFeeIssueBatch, EduFeePlan, EduFeeArrangement, EduFeeOccurrence, EduFeeCheckout, EduFeeDeferral
from .fee_management_repository import repository as repo
from .fee_management_rules import calendar_warnings, money, periods, select_standard, outstanding_deferred, plan_waiver, waiver_matches
from .fee_standard_scope import specificity, target_ids, scope_rank

ZERO = money(0)


def require(user, permission, org_id):
    if permission not in user.permissions:
        raise AppException("缺少操作所需权限", 403)
    ensure_org_access(user, org_id, permission)


def dump(row):
    return row.model_dump(mode="json")


def summary(facts):
    totals = dict(gross_amount=ZERO, adjusted_amount=ZERO, grand_total=ZERO,
        paid_amount=ZERO, outstanding_amount=ZERO, deferred_amount=ZERO, work_study_amount=ZERO)
    for _, bill, line, item, occurrence in facts:
        gross, adjusted, paid = money(line.amount_snapshot), money(line.adjusted_amount), money(line.paid_amount)
        outstanding = gross - adjusted - paid
        deferred = outstanding_deferred(occurrence, outstanding, local_now().date())
        for key, value in (("gross_amount", gross), ("adjusted_amount", adjusted), ("grand_total", gross-adjusted),
                           ("paid_amount", paid), ("outstanding_amount", outstanding), ("deferred_amount", deferred)):
            totals[key] += value
        if occurrence and getattr(occurrence, "is_work_study_snapshot", getattr(occurrence, "is_work_study", False)):
            totals["work_study_amount"] += deferred
    totals["ordinary_outstanding_amount"] = totals["outstanding_amount"] - totals["deferred_amount"]
    return totals


def line_row(fact):
    _, bill, line, item, occurrence = fact
    balance = money(line.amount_snapshot) - money(line.adjusted_amount) - money(line.paid_amount)
    return dict(id=str(line.id), bill_id=str(bill.id), bill_no=bill.bill_no, item_name=item.item_name,
        period_start=line.service_start, period_end=line.service_end, due_date=bill.due_date,
        gross_amount=money(line.amount_snapshot), adjusted_amount=money(line.adjusted_amount),
        paid_amount=money(line.paid_amount), outstanding_amount=balance,
        deferred_amount=outstanding_deferred(occurrence, balance, local_now().date()),
        deferred_until=getattr(occurrence,"deferred_until_snapshot",getattr(occurrence,"deferred_until",None)),
        deferral_reason=getattr(occurrence,"reason",None),currency_code=bill.currency_code)


def issue_deferral(arrangement,student,rules,groups):
    net=money(arrangement.amount_snapshot-arrangement.waiver_amount) if arrangement.is_applicable else ZERO
    matched=[rule for rule in rules if rule.audience_key=='work_study' and student.is_work_study or
        rule.audience_key=='treatment' and student.id in groups.get(rule.treatment_group_id,{}).get('students',set())] if net>0 else []
    if len(matched)>1:raise AppException('本次收费学生同时命中多条缓缴设置，请调整勤工俭学对象或待遇名单',409)
    if matched:
        rule=matched[0]
        return dict(deferred_amount=net,deferred_until=rule.deferred_until,deferral_reason=rule.reason,is_work_study=bool(student.is_work_study))
    return dict(deferred_amount=min(net,money(arrangement.deferred_amount)),deferred_until=arrangement.deferred_until,
        deferral_reason=None,is_work_study=arrangement.is_work_study)


def batch_contents(members,arrangements):
    """按实际出账期间和关联项目汇总，撤回历史也保留原内容。"""
    by_id={a.id:(a,item) for a,_,item in arrangements}
    contents={};students=set()
    for occurrence in members:
        linked=by_id.get(occurrence.arrangement_id)
        if not linked:continue
        arrangement,item=linked
        students.add(arrangement.student_id)
        name=item.item_name if item else arrangement.standard_name_snapshot
        start,end=occurrence.period_start,occurrence.period_end
        label=f'{start} 至 {end-timedelta(days=1)}'
        if arrangement.billing_cycle_code=='month':label=f'{start.year}年{start.month}月'
        key=(name,start,end)
        if key not in contents:contents[key]=dict(item_name=name,period_label=label,period_start=start,period_end=end,student_count=0,amount=ZERO)
        contents[key]['student_count']+=1
        contents[key]['amount']+=money(occurrence.gross_amount_snapshot-occurrence.waiver_amount_snapshot)
    details=list(contents.values())
    return dict(item_names=list(dict.fromkeys(row['item_name'] for row in details)),
        period_labels=list(dict.fromkeys(row['period_label'] for row in details)),student_count=len(students),contents=details)


class FeeManagementService:
    async def options(self, user, org_id=None, keyword="", purpose="plan"):
        permission = "ar_fee_standard:manage" if purpose == "standard" else "education:fee:plan"
        if permission not in user.permissions:
            raise AppException("缺少操作权限", 403)
        async with get_session_context() as session:
            return await repo.options(session, user, permission, org_id, keyword)

    async def _student(self, session, ident, user, permission):
        row = await repo.student(session, ident, user, permission)
        if not row:
            raise AppException("学生不存在或无权操作", 404)
        return row

    async def student_filter_options(self,user):
        async with get_session_context() as session:
            return dict(classes=await repo.student_filter_options(session,user))

    async def students(self, params, user):
        async with get_session_context() as session:
            rows, total = await repo.students(session, params, user)
            ids = [student.id for student, _ in rows]
            facts = await repo.facts(session, ids, user, year_month=params.year_month)
            accounts = await repo.accounts(session, ids)
            payments = await repo.prepaid(session, [a.id for _, a in accounts], user, "education:fee:view")
            reserved = await repo.prepaid_reservations(session, [p.id for p in payments])
            class_labels = await repo.class_labels(session, ids)
            currencies = {bill.currency_code for _, bill, *_ in facts} | {p.currency_code for p in payments}
            if currencies - {"CNY"}:
                raise AppException("收费工作台当前仅支持人民币，请使用原应收入口分别查看其他币种", 409)
            result = []
            for student, name in rows:
                own = [row for row in facts if row[0] == student.id]
                account_ids = {a.id for sid, a in accounts if sid == student.id}
                prepaid = sum((max(ZERO, money(p.unallocated_amount)-money(reserved.get(p.id))) for p in payments if p.account_id in account_ids), ZERO)
                result.append(dict(id=str(student.id), student_id=str(student.id), student_no=student.student_no,
                    student_name=name or student.student_no, class_name=class_labels.get(student.id, ""), is_work_study=student.is_work_study,
                    prepaid_amount=prepaid, **summary(own)))
            return dict(items=result, total=total, page=params.page, page_size=params.page_size,
                amount_scope=f"{params.year_month} 服务期间" if params.year_month else "全部已出账期间")

    async def detail(self, student_id, user, year_month=None):
        async with get_session_context() as session:
            student, name = await self._student(session, student_id, user, "education:fee:view")
            facts = await repo.facts(session, [student_id], user)
            arrangements = await repo.arrangements(session, [student_id])
            terms = await repo.terms(session, student.org_id)
            academic_years = await repo.academic_years(session, student.org_id)
            occurred = await repo.occurrences(session, [a.id for a, _, _ in arrangements])
            occurred_keys = {(o.arrangement_id, o.period_start) for o in occurred}
            forecast, warnings = [], []
            for arrangement, plan, item in arrangements:
                if not plan.is_active:
                    continue
                sequence = periods(arrangement, terms, academic_years)
                warnings.extend(f"{item.item_name}：{reason}" for reason in
                    calendar_warnings(arrangement, terms, academic_years))
                for start, end, label in sequence:
                    if (arrangement.id, start) in occurred_keys:
                        continue
                    # 已有旧入口同项目同期间费用也不能再计为未来费用。
                    if any(line.fee_item_id == arrangement.fee_item_id and line.service_start and line.service_end
                        and line.service_start < end and line.service_end > start for _, _, line, _, _ in facts):
                        continue
                    forecast.append(dict(arrangement_id=str(arrangement.id), item_name=item.item_name,
                        period_label=label, period_start=start, period_end=end, gross_amount=arrangement.amount_snapshot if arrangement.is_applicable else ZERO,
                        waiver_amount=arrangement.waiver_amount if arrangement.is_applicable else ZERO,
                        amount=money(arrangement.amount_snapshot-arrangement.waiver_amount) if arrangement.is_applicable else ZERO,
                        basis="按已发布安排固定金额预测；月费排除纯假期月份，不按请假折算" if arrangement.is_applicable else "本项目不适用，不收费"))
            if not any(plan.is_active for _, plan, _ in arrangements):
                warnings.append("尚未建立个人收费安排，不能计算至毕业费用")
            accounts = await repo.accounts(session, [student_id])
            payments = await repo.prepaid(session, [a.id for _, a in accounts], user, "education:fee:view")
            currencies = {bill.currency_code for _, bill, *_ in facts} | {p.currency_code for p in payments} | {a.currency_code for a, _, _ in arrangements}
            if currencies - {"CNY"}:
                raise AppException("收费工作台当前仅支持人民币，请分别查看其他币种", 409)
            amounts = summary(facts)
            future = sum((x["amount"] for x in forecast), ZERO)
            reserved = await repo.prepaid_reservations(session, [p.id for p in payments])
            prepaid = sum((max(ZERO, money(p.unallocated_amount)-money(reserved.get(p.id))) for p in payments), ZERO)
            refunds = []
            sources = []
            if "ar_refund:manage" in user.permissions:
                refundable_facts = await repo.facts(session, [student_id], user, "ar_refund:manage")
                refundable_lines = {line.id for _, _, line, _, _ in refundable_facts}
                refundable_payments = {p.id for p in await repo.prepaid(session, [a.id for _, a in accounts], user, "ar_refund:manage")}
                for _, account in accounts:
                    require(user, "ar_refund:manage", account.org_id)
                    candidates = await ar.refundable_sources(session, account_id=account.id, org_id=account.org_id)
                    sources.extend(s for s in candidates if UUID(s["payment_id"]) in refundable_payments and
                        (s["bill_line_id"] is None or UUID(s["bill_line_id"]) in refundable_lines))
                    refunds.extend(await repo.refunds(session, account.id, user))
            from .fee_refund_repository import repository as refund_batches
            refund_links=dict(await refund_batches.links(session,[r.id for r in refunds])) if refunds else {}
            lines = [line_row(f) for f in facts]
            if year_month:
                lines = [x for x in lines if x["period_start"] and x["period_start"].strftime("%Y-%m") == year_month]
            # 费用按所属期间展示，补发或改价后新生成的记录也回到对应月份。
            forecast.sort(key=lambda row:(row['period_start'],row['item_name'],row['period_end'],row['arrangement_id']))
            lines.sort(key=lambda row:(row['period_start'] or date.max,row['item_name'],row['period_end'] or date.max,str(row.get('id',''))))
            from .collection_service import service as collections
            pending_collection=await collections.pending_student_collection(session,student,user)
            complete = not warnings
            return dict(student_id=str(student_id), student_name=name or student.student_no, student_no=student.student_no,
                is_work_study=bool(getattr(student, 'is_work_study', False)),
                summary=dict(**amounts, prepaid_amount=prepaid, future_amount=future,
                    lifetime_amount=amounts["grand_total"]+future if complete else None,
                    remaining_estimate=max(ZERO, amounts["outstanding_amount"]+future-prepaid) if complete else None),
                lines=lines, forecast=forecast, warnings=sorted(set(warnings)),
                arrangements=[dump(a) | dict(item_name=item.item_name, plan_name=plan.plan_name, is_active=plan.is_active and getattr(a, "is_active", True), plan_is_active=plan.is_active) for a, plan, item in arrangements],
                refundable_sources=sources, pending_collection=pending_collection, refunds=[dump(r) | dict(refund_batch_id=str(refund_links[r.id]) if r.id in refund_links else None) for r in refunds])

    async def defer(self, body, user):
        async with get_session_context() as session, session.begin():
            student, _ = await self._student(session, body.student_id, user, "education:fee:plan")
            require(user, "education:fee:plan", student.org_id)
            account_rows = await repo.accounts(session, [student.id])
            if not account_rows:
                raise AppException("收费账户不存在", 404)
            await ar_repo.account(session, account_rows[0][1].id, lock=True)
            facts = await repo.facts(session, [student.id], user, "education:fee:plan")
            fact = next((row for row in facts if row[2].id == body.bill_line_id), None)
            line=fact[2] if fact else None
            if line is None or body.amount > money(line.amount_snapshot-line.adjusted_amount-line.paid_amount):
                raise AppException("缓缴项目不可用或金额超过当前未收", 409)
            due_date=getattr(fact[1],'due_date',None)
            if body.amount and due_date and body.deferred_until<due_date:raise AppException('缓缴截止日不能早于本次缴费截止日',409)
            return dump(await repo.add(session, EduFeeDeferral(org_id=student.org_id, bill_line_id=line.id,
                deferred_amount_snapshot=body.amount, deferred_until=body.deferred_until,
                is_work_study=getattr(student, 'is_work_study', body.is_work_study), reason=body.reason, created_by=user.user_id)))

    async def adjust(self, body, user):
        async with get_session_context() as session, session.begin():
            student, _ = await self._student(session, body.student_id, user, "ar_adjustment:manage")
            require(user, "ar_adjustment:manage", student.org_id)
            facts = await repo.facts(session, [student.id], user, "ar_adjustment:manage")
            if body.bill_line_id not in {line.id for _, _, line, _, _ in facts}:
                raise AppException("费用明细不存在或不在调整范围", 403)
            adjustment = await ar.request_adjustment(session, org_id=student.org_id, bill_line_id=body.bill_line_id,
                adjustment_type_code="waiver", amount=body.amount, reason=body.reason, created_by=user.user_id)
            return dump(await ar.decide_adjustment(session, adjustment.id, approve=True, current_user=user))

    async def plans(self, user):
        async with get_session_context() as session:
            plans = await repo.plans(session, user)
            counts = await repo.plan_issue_counts(session, [p.id for p in plans])
            return dict(items=[dict(**dump(p), issued_count=counts.get(p.id, 0), can_delete=not counts.get(p.id, 0)) for p in plans])

    async def _plan_context(self, session, ident, user):
        plan = await repo.plan(session, ident, lock=True)
        if plan is None:
            raise AppException("收费计划不存在或已删除", 404)
        require(user, "education:fee:plan", plan.org_id)
        rows = await repo.arrangements(session, plan_id=plan.id)
        ids = {a.student_id for a, _, _ in rows}
        students = await repo.plan_students(session, list(ids), user)
        if ids != {s.id for s, _ in students} or any(s.org_id != plan.org_id for s, _ in students):
            raise AppException("计划包含不在当前操作范围的学生，不能查看或整体操作", 403)
        return plan, rows

    async def plan_detail(self, ident, user, keyword="", page=1, page_size=20):
        async with get_session_context() as session, session.begin():
            plan, rows = await self._plan_context(session, ident, user)
            occurrences = await repo.occurrences(session, [a.id for a, _, _ in rows], include_withdrawn=True)
            batches = await repo.issue_batches(session, plan.id)
            history = []
            def batch_row(batch, members):
                active = [o for o in members if o.withdrawn_at is None]
                return dict(**batch_contents(members,rows),batch_id=str(batch.id) if batch else None, is_legacy=batch is None,
                    created_at=batch.created_at if batch else None,
                    on_date=batch.on_date if batch else None,
                    bill_date=batch.bill_date if batch else None, due_date=batch.due_date if batch else None,
                    withdrawn_at=batch.withdrawn_at if batch else (members[0].withdrawn_at if members and not active else None),
                    withdrawal_reason=batch.withdrawal_reason if batch else (members[0].withdrawal_reason if members and not active else None),
                    count=len(members), amount=sum((money(o.gross_amount_snapshot-o.waiver_amount_snapshot) for o in members), ZERO),
                    active_count=len(active))
            for batch in batches:
                history.append(batch_row(batch, [o for o in occurrences if o.issue_batch_id == batch.id]))
            legacy = [o for o in occurrences if o.issue_batch_id is None]
            if legacy:
                history.append(batch_row(None, legacy))
            contents, total = await repo.plan_content(session, plan.id, keyword, page, page_size)
            labels = await repo.class_labels(session, [a.student_id for a, *_ in contents])
            return dict(plan=dump(plan), student_count=len({a.student_id for a, _, _ in rows}),
                arrangement_count=len(rows), can_delete=not any(o.bill_line_id or o.charge_id for o in occurrences),
                items=[dict(**dump(a), item_name=item_name, student_no=no, student_name=name or no,
                    class_name=labels.get(a.student_id, ""), payable_amount=money(a.amount_snapshot-a.waiver_amount) if a.is_applicable else ZERO)
                    for a, item_name, no, name in contents], total=total, page=page, page_size=page_size, batches=history)

    async def delete_plan(self, ident, user):
        async with get_session_context() as session, session.begin():
            plan, rows = await self._plan_context(session, ident, user)
            history = await repo.occurrences(session, [a.id for a, _, _ in rows], include_withdrawn=True)
            if any(o.bill_line_id or o.charge_id for o in history):
                raise AppException("该计划已有出账历史，不能删除；请在查看计划中撤回出错批次，或停用后续收费", 409)
            plan.is_active = False
            plan.deleted_at = utc_now()
            plan.deleted_by = plan.updated_by = user.user_id
            await repo.save(session, plan)
            return dict(id=str(plan.id), deleted=True)

    async def withdraw_plan_batch(self, ident, body, user):
        async with get_session_context() as session, session.begin():
            plan, rows = await self._plan_context(session, ident, user)
            require(user, "ar_bill:manage", plan.org_id)
            batch = await repo.batch(session, body.batch_id) if body.batch_id else None
            if body.batch_id and (batch is None or batch.plan_id != plan.id):
                raise AppException("出账批次不属于该计划", 404)
            if batch and batch.withdrawn_at:
                raise AppException("本批次已撤回，请刷新出账记录；本次未作变更", 409)
            occurrences = [o for o in await repo.occurrences(session, [a.id for a, _, _ in rows]) if o.issue_batch_id == body.batch_id]
            if not occurrences:
                raise AppException("该组没有可撤回的出账记录，请刷新后重试", 409)
            links = await repo.occurrence_bills(session, occurrences)
            if {o.bill_line_id for o in occurrences if o.bill_line_id} != {line_id for line_id, _ in links}:
                raise AppException("出账明细关联不完整，请先核对账单，本次未撤回", 409)
            async def pending_collections(locked_session):
                from .fee_year_repository import repository as year_repo
                pending = await year_repo.pending_collections(locked_session, [line_id for line_id, _ in links])
                if not pending:return []
                students = await repo.plan_students(locked_session, list(set(pending)), user)
                return [dict(student_name=name or student.student_no, bill_no="班主任待核实登记", reason="班主任已提交代收名单，请先核对处理；未正式入账也不能直接撤账") for student,name in students]
            result = await ar.withdraw_unpaid_bills(session, sorted({bill_id for _, bill_id in links}, key=str), body.reason, user, expected_line_ids=[line_id for line_id, _ in links], extra_blockers=pending_collections, is_preview=body.is_preview)
            if not body.is_preview:
                now = utc_now()
                for o in occurrences:
                    o.withdrawn_at, o.withdrawn_by, o.withdrawal_reason, o.updated_by = now, user.user_id, body.reason, user.user_id
                    await repo.save(session, o)
                if batch:
                    batch.withdrawn_at, batch.withdrawn_by, batch.withdrawal_reason, batch.updated_by = now, user.user_id, body.reason, user.user_id
                    await repo.save(session, batch)
            if not body.is_preview and links:
                from .fee_issue_notifications import notify_issued_fees
                student_by_arrangement = {a.id:a.student_id for a,_,_ in rows}
                class_by_student = {sid:(cid,name) for sid,cid,name in await repo.issue_classes(session,list(set(student_by_arrangement.values())))}
                bill_by_line = dict(links)
                by_class = {}
                for occurrence in occurrences:
                    classroom = class_by_student.get(student_by_arrangement[occurrence.arrangement_id])
                    bill_id = bill_by_line.get(occurrence.bill_line_id)
                    if classroom and bill_id and bill_id not in by_class.setdefault(classroom,[]):by_class[classroom].append(bill_id)
                await notify_issued_fees(session,org_id=plan.org_id,period_label=plan.plan_name,bill_ids=list(set(bill_by_line.values())),issued_by_class=by_class,created_by=user.user_id,is_withdrawal=True)
            return dict(**result, count=len(occurrences), amount=sum((money(o.gross_amount_snapshot-o.waiver_amount_snapshot) for o in occurrences), ZERO))

    async def stop_plan(self, ident, user):
        async with get_session_context() as session, session.begin():
            plan = await repo.plan(session, ident, lock=True)
            if plan is None:
                raise AppException("收费计划不存在", 404)
            require(user, "education:fee:plan", plan.org_id)
            rows = await repo.arrangements(session, plan_id=plan.id)
            for student_id in {row[0].student_id for row in rows}:
                await self._student(session, student_id, user, "education:fee:plan")
            plan.is_active, plan.updated_by = False, user.user_id
            return dump(await repo.save(session, plan))

    async def rename_plan(self, ident, body, user):
        async with get_session_context() as session, session.begin():
            plan = await repo.plan(session, ident, lock=True)
            if plan is None:
                raise AppException('收费计划不存在', 404)
            require(user, 'education:fee:plan', plan.org_id)
            rows = await repo.arrangements(session, plan_id=plan.id)
            for student_id in {row.student_id for row, _, _ in rows}:
                await self._student(session, student_id, user, 'education:fee:plan')
            plan.plan_name, plan.updated_by = body.plan_name, user.user_id
            return dump(await repo.save(session, plan))

    async def create_plan(self, body, user):
        async with get_session_context() as session, session.begin():
            org_id = resolve_write_org_id(user, body.org_id, "education:fee:plan")
            standards = await repo.standards(session, body.standard_ids, org_id, user)
            if {s.id for s, _ in standards} != set(body.standard_ids):
                raise AppException("收费标准不存在、项目停用或不在授权范围内", 403)
            waiver_rules = body.waiver_rules
            waiver_groups = {}
            if waiver_rules:
                require(user, 'ar_adjustment:manage', org_id)
                if any(r.fee_item_id not in {s.fee_item_id for s, _ in standards} for r in waiver_rules):
                    raise AppException('减免项目须属于本计划所选收费标准', 409)
                group_ids = {r.treatment_group_id for r in waiver_rules if r.audience_key == 'treatment'}
                waiver_groups = await repo.waiver_groups(session, user, org_id, group_ids) if group_ids else {}
                if set(waiver_groups) != group_ids:
                    raise AppException('减免待遇名单不存在或不在当前学校授权范围内', 403)
            if any(s.currency_code != "CNY" or s.price_model_code != "flat" for s, _ in standards):
                raise AppException("第一阶段收费计划只接受人民币固定金额标准", 409)
            if any(s.billing_cycle_code not in {"once", "month", "quarter", "year", "term", "academic_year"} for s, _ in standards):
                raise AppException("所选标准的收费周期尚未支持，请选择固定周期标准", 409)
            scopes = await fee_repository.standard_scopes(session, body.standard_ids)
            students = await repo.planning_students(session, body, user)
            if not students:
                raise AppException("所选范围没有可收费学生", 409)
            needs_residence = (any(getattr(item, 'item_type_code', None) == 'accommodation' for _, item in standards)
                or any(r.audience_key in {'day', 'boarding'} for r in waiver_rules))
            residences = await repo.student_residences(session, org_id, [s.id for s, *_ in students]) if needs_residence else {}
            await repo.lock_students(session, [student.id for student, *_ in students])
            existing = await repo.arrangements(session, [student.id for student, *_ in students])
            preview, unmatched = [], []
            selected_items = {s.fee_item_id for s, _ in standards}
            for student, person, cls, registration, class_major in students:
                pricing_class = cls
                if body.pricing_grade_level is not None:
                    pricing_class = NS(id=cls.id if cls else None, cohort=cls.cohort if cls else None,
                        grade_level=body.pricing_grade_level)
                for item_id in selected_items:
                    choices = []
                    for standard, item in standards:
                        if standard.fee_item_id != item_id or standard.valid_from > body.valid_from or (
                            standard.valid_to and standard.valid_to <= body.valid_from):
                            continue
                        scope = scopes.get(standard.id)
                        if not _scope_matches(scope, pricing_class, registration, class_major, student):
                            continue
                        if target_ids(scope, "student_id") and student.id not in target_ids(scope, "student_id"):
                            continue
                        if target_ids(scope, "class_id") and (not cls or cls.id not in target_ids(scope, "class_id")):
                            continue
                        choices.append((scope_rank(scope), (standard, item)))
                    chosen = select_standard(choices)
                    if not chosen:
                        if not body.is_scope_derived:
                            unmatched.append(dict(student_id=str(student.id), student_no=student.student_no, fee_item_id=str(item_id), item_name=next(item.item_name for standard, item in standards if standard.fee_item_id == item_id)))
                        continue
                    standard, item = chosen
                    applicable = not (getattr(item, 'item_type_code', None) == 'accommodation' and residences.get(student.id) == 'day')
                    matched_waivers = [r for r in waiver_rules if applicable and r.fee_item_id == item_id
                        and waiver_matches(r, student, residences, waiver_groups)]
                    if len(matched_waivers) > 1:
                        raise AppException(f'学生 {student.student_no} 的 {item.item_name} 命中多条减免规则，请调整待遇名单或减免规则', 409)
                    waiver = matched_waivers[0] if matched_waivers else None
                    waived = plan_waiver(standard.unit_price, waiver)
                    waiver_reason = None
                    if waiver:
                        method = {'amount': f'每期减免{waiver.value:.2f}元',
                            'percent': f'每期减免原价的{waiver.value}%', 'full': '每期全免'}[waiver.method_key]
                        audience = waiver_groups[waiver.treatment_group_id]['name'] if waiver.audience_key == 'treatment' else {
                            'work_study': '学生档案：勤工俭学', 'day': '学生档案：走读', 'boarding': '学生档案：寄宿'}[waiver.audience_key]
                        waiver_reason = f"{audience}：{method}；{waiver.reason.strip()}"
                    if not applicable:
                        waiver_reason = '学生档案住宿类型为走读，住宿费不适用'
                    if any(a.student_id == student.id and a.fee_item_id == item_id and plan.is_active and getattr(a, "is_active", True)
                        and a.valid_from < body.valid_to and a.valid_to > body.valid_from for a, plan, _ in existing):
                        raise AppException(f"学生 {student.student_no} 的 {item.item_name} 已有重叠收费安排", 409)
                    preview.append(dict(student=student, standard=standard, item=item, waiver_amount=waived, reason=waiver_reason, is_applicable=applicable,
                        display=dict(student_id=str(student.id), student_no=student.student_no,
                            student_name=person.full_name if person else student.student_no,
                            item_name=item.item_name, standard_name=standard.standard_name,
                            amount=money(standard.unit_price), waiver_amount=waived,
                            payable_amount=money(standard.unit_price)-waived if applicable else ZERO, waiver_reason=waiver_reason,
                            is_applicable=applicable, is_work_study=bool(getattr(student, 'is_work_study', False)),
                            billing_cycle_code=standard.billing_cycle_code)))
            if unmatched and not body.is_preview:
                raise AppException("存在未匹配标准的学生项目，请先核对试算结果并调整范围", 409)
            if not preview and not body.is_preview:
                raise AppException("所选标准未匹配到可收费学生，请核对入学年份、班级年级、专业和有效日期", 409)
            if not body.is_preview:
                plan = await repo.add(session, EduFeePlan(org_id=org_id, plan_name=body.plan_name.strip(),
                    valid_from=body.valid_from, valid_to=body.valid_to, pricing_grade_level=body.pricing_grade_level, created_by=user.user_id))
                for row in preview:
                    standard, student = row["standard"], row["student"]
                    await repo.add(session, EduFeeArrangement(org_id=org_id, plan_id=plan.id, student_id=student.id,
                        fee_item_id=standard.fee_item_id, fee_standard_id=standard.id,
                        standard_name_snapshot=standard.standard_name, billing_cycle_code=standard.billing_cycle_code,
                        amount_snapshot=money(standard.unit_price), waiver_amount=row['waiver_amount'], reason=row['reason'],
                        is_applicable=row['is_applicable'], is_work_study=bool(getattr(student, 'is_work_study', False)),
                        currency_code=standard.currency_code,
                        valid_from=body.valid_from, valid_to=body.valid_to, created_by=user.user_id))
            return dict(items=[row["display"] for row in preview], unmatched=unmatched,
                matched_student_count=len({row["student"].id for row in preview}),
                excluded_student_count=len(students)-len({row["student"].id for row in preview}),
                arrangement_count=len(preview), plan_id=str(plan.id) if not body.is_preview else None)

    async def update_arrangement(self, ident, body, user):
        async with get_session_context() as session, session.begin():
            row = await repo.arrangement(session, ident)
            if not row:
                raise AppException("个人安排不存在", 404)
            student, _ = await self._student(session, row.student_id, user, "education:fee:plan")
            require(user, "education:fee:plan", row.org_id)
            if body.waiver_amount:
                require(user, "ar_adjustment:manage", row.org_id)
            if await repo.occurrences(session, [row.id]):
                raise AppException("该安排已有出账，请先截止原安排，再为后续期间建立新安排", 409)
            row.amount_snapshot, row.waiver_amount = body.amount, body.waiver_amount
            row.deferred_amount, row.deferred_until = body.deferred_amount, body.deferred_until
            row.is_work_study, row.reason, row.updated_by = getattr(student, 'is_work_study', body.is_work_study), body.reason, user.user_id
            row.is_applicable = body.is_applicable
            await repo.save(session, row)
            return dump(row)

    async def issue(self, body, user):
        async with get_session_context() as session, session.begin():
            return await self.issue_in_session(session, body, user)

    async def issue_in_session(self, session, body, user):
        plan = await repo.plan(session, body.plan_id, lock=True)
        if plan is None or not plan.is_active:
            raise AppException("收费计划不存在或已停用", 404)
        require(user, "education:fee:plan", plan.org_id)
        if not plan.valid_from <= body.on_date < plan.valid_to:
            raise AppException("所选计费期间不在计划执行范围内", 409)
        rows = await repo.arrangements(session, plan_id=plan.id, lock=True)
        if body.arrangement_ids:
            requested = set(body.arrangement_ids)
            if not requested <= {a.id for a, _, _ in rows}:
                raise AppException("所选收费安排不属于该计划", 409)
            rows = [row for row in rows if row[0].id in requested]
        selected = set(body.student_ids)
        if selected and not selected <= {row[0].student_id for row in rows}:
            raise AppException("所选学生不属于该收费计划", 409)
        if selected:
            rows = [row for row in rows if row[0].student_id in selected]
        if body.class_ids:
            class_students = await repo.students_for_classes(session, body.class_ids, user, plan.org_id)
            rows = [row for row in rows if row[0].student_id in class_students]
        ids = {a.student_id for a, _, _ in rows}
        deferral_groups={}
        if body.deferrals:
            group_ids={rule.treatment_group_id for rule in body.deferrals if rule.treatment_group_id}
            if group_ids:
                if set(await repo.lock_issue_deferral_groups(session,user,plan.org_id,group_ids))!=group_ids:raise AppException('缓缴待遇名单不存在或不在本校操作范围',403)
                deferral_groups=await repo.waiver_groups(session,user,plan.org_id,group_ids)
                if set(deferral_groups)!=group_ids:raise AppException('缓缴待遇名单不存在或不在本校操作范围',403)
        student_labels = {};issue_students={}
        for ident in ids:
            student, name = await self._student(session, ident, user, "education:fee:plan")
            student_labels[ident] = (student.student_no, name or student.student_no)
            issue_students[ident]=student
        terms = await repo.terms(session, plan.org_id)
        academic_years = await repo.academic_years(session, plan.org_id)
        occurred = {(x.arrangement_id, x.period_start) for x in await repo.occurrences(session, [a.id for a, _, _ in rows])}
        facts = await repo.facts(session, list(ids), user, "education:fee:plan")
        result, skipped, groups = [], 0, {}
        issue_deferrals={}
        batch = None
        for arrangement, _, item in rows:
            for start, end, label in periods(arrangement, terms, academic_years):
                matches_month = body.service_month is not None and arrangement.billing_cycle_code == "month"
                if matches_month:
                    in_period = start.year == body.service_month.year and start.month == body.service_month.month
                else:
                    in_period = start <= body.on_date < end or arrangement.billing_cycle_code == "once" and arrangement.valid_from <= body.on_date < arrangement.valid_to
                if not in_period:
                    continue
                if (arrangement.id, start) in occurred or any(sid == arrangement.student_id and
                    line.fee_item_id == arrangement.fee_item_id and line.service_start and line.service_end
                    and line.service_start < end and line.service_end > start for sid, _, line, _, _ in facts):
                    skipped += 1
                    continue
                deferral=issue_deferral(arrangement,issue_students[arrangement.student_id],body.deferrals,deferral_groups)
                if arrangement.waiver_amount:
                    require(user, "ar_adjustment:manage", plan.org_id)
                if not body.is_preview and batch is None:
                    batch = await repo.add(session, EduFeeIssueBatch(org_id=plan.org_id, plan_id=plan.id,
                        on_date=body.on_date, bill_date=body.bill_date, due_date=body.due_date,
                        created_by=user.user_id, updated_by=user.user_id))
                entry = dict(student_id=str(arrangement.student_id), student_no=student_labels[arrangement.student_id][0],
                    student_name=student_labels[arrangement.student_id][1], item_name=item.item_name,
                    period_start=start, period_end=end, period_label=label,
                    gross_amount=arrangement.amount_snapshot, waiver_amount=arrangement.waiver_amount,
                    amount=money(arrangement.amount_snapshot-arrangement.waiver_amount),
                    **deferral)
                if not arrangement.is_applicable:
                    entry.update(gross_amount=ZERO, waiver_amount=ZERO, amount=ZERO, deferred_amount=ZERO, note="本项目不适用，不收费")
                    if not body.is_preview:
                        await repo.add(session, EduFeeOccurrence(org_id=plan.org_id, arrangement_id=arrangement.id, issue_batch_id=batch.id,
                            period_start=start, period_end=end, gross_amount_snapshot=ZERO, waiver_amount_snapshot=ZERO,
                            deferred_amount_snapshot=ZERO, is_applicable_snapshot=False, created_by=user.user_id))
                    result.append(entry)
                    continue
                if not body.is_preview:
                    student, _ = await self._student(session, arrangement.student_id, user, "education:fee:plan")
                    account = await fees.ensure_student_account(session, student, created_by=user.user_id)
                    occurrence = await repo.add(session, EduFeeOccurrence(org_id=plan.org_id, arrangement_id=arrangement.id, issue_batch_id=batch.id,
                        period_start=start, period_end=end, gross_amount_snapshot=arrangement.amount_snapshot,
                        waiver_amount_snapshot=arrangement.waiver_amount, deferred_amount_snapshot=deferral["deferred_amount"],
                        deferred_until_snapshot=deferral["deferred_until"], is_work_study_snapshot=deferral["is_work_study"], created_by=user.user_id))
                    if deferral["deferral_reason"]:issue_deferrals[occurrence.id]=deferral
                    charges = await ar.create_charges(session, org_id=plan.org_id, items=[ChargeInput(account_id=account.id,
                        fee_item_id=arrangement.fee_item_id, fee_standard_id=arrangement.fee_standard_id, quantity=1,
                        unit_price=arrangement.amount_snapshot, description=f"{plan.plan_name} / {label}", charge_date=body.bill_date,
                        service_start=start, service_end=end, source_type_code="edu_fee_plan", source_id=arrangement.id,
                        source_line_id=occurrence.id)], created_by=user.user_id)
                    groups.setdefault((start, end, label), []).append((charges[0], occurrence, arrangement, account))
                result.append(entry)
        issued_bill_ids, issued_by_class = [], {}
        class_map = {sid:(cid,name) for sid,cid,name in await repo.issue_classes(session,list(ids))} if groups else {}
        for (start, end, label), entries in groups.items():
            bills = await ar.issue_bills(session, org_id=plan.org_id, bill_date=body.bill_date,
                charge_ids=[charge.id for charge, *_ in entries], due_date=body.due_date,
                period_start=start, period_end=end, period_label=label, apply_prepaid=False, created_by=user.user_id)
            student_by_account = {account.id: arrangement.student_id for _, _, arrangement, account in entries}
            matching_terms = [t for t in terms if t.start_date and t.end_date
                and t.start_date <= start and t.end_date + timedelta(days=1) >= end]
            matched_term = matching_terms[0] if len(matching_terms) == 1 else None
            for bill in bills:
                issued_bill_ids.append(bill.id)
                classroom = class_map.get(student_by_account[bill.account_id])
                if classroom: issued_by_class.setdefault(classroom,[]).append(bill.id)
                await repo.add(session, EduFeeBill(bill_id=bill.id, org_id=plan.org_id,
                    student_id=student_by_account[bill.account_id], term_id=matched_term.id if matched_term else None,
                    academic_year_id=matched_term.academic_year_id if matched_term else None, created_by=user.user_id))
            for charge, occurrence, arrangement, _ in entries:
                occurrence.charge_id, occurrence.bill_line_id = charge.id, charge.bill_line_id
                await repo.save(session, occurrence)
                if occurrence.id in issue_deferrals:
                    rule=issue_deferrals[occurrence.id]
                    await repo.add(session,EduFeeDeferral(org_id=plan.org_id,bill_line_id=charge.bill_line_id,
                        deferred_amount_snapshot=rule['deferred_amount'],deferred_until=rule['deferred_until'],is_work_study=rule['is_work_study'],
                        reason=rule['deferral_reason'],created_by=user.user_id))
                if arrangement.waiver_amount:
                    adjustment = await ar.request_adjustment(session, org_id=plan.org_id, bill_line_id=occurrence.bill_line_id,
                        adjustment_type_code="waiver", amount=arrangement.waiver_amount,
                        reason=arrangement.reason or "个人收费安排核定减免", created_by=user.user_id)
                    await ar.decide_adjustment(session, adjustment.id, approve=True, current_user=user)
        if issued_bill_ids:
            from .fee_notification_repository import issued_fee_lines
            owed_ids = {row[3] for row in await issued_fee_lines(session, plan.org_id, issued_bill_ids)}
            issued_by_class = {key:[bill_id for bill_id in bill_ids if bill_id in owed_ids] for key,bill_ids in issued_by_class.items()}
            issued_by_class = {key:bill_ids for key,bill_ids in issued_by_class.items() if bill_ids}
            from .fee_issue_notifications import notify_issued_fees
            from .todo_types import publish_term_collection_todos
            label = body.period_label or (f"{plan.plan_name} · {body.service_month:%Y年%m月}" if body.service_month else plan.plan_name)
            await notify_issued_fees(session, org_id=plan.org_id, period_label=label, bill_ids=issued_bill_ids, issued_by_class=issued_by_class, created_by=user.user_id)
            await publish_term_collection_todos(session, org_id=plan.org_id, term_name=label, due_date=body.due_date, issued_by_class=issued_by_class, created_by=user.user_id)
        return dict(batch_id=str(batch.id) if batch else None, items=result, skipped_count=skipped, count=len(result), total_amount=sum((x["amount"] for x in result), ZERO),
            deferred_student_count=len({x['student_id'] for x in result if x['deferred_amount']>0}),total_deferred_amount=sum((x['deferred_amount'] for x in result),ZERO))

    async def end_arrangement(self, ident, body, user):
        async with get_session_context() as session, session.begin():
            row = await repo.arrangement(session, ident)
            if not row:
                raise AppException("个人收费安排不存在", 404)
            await self._student(session, row.student_id, user, "education:fee:plan")
            require(user, "education:fee:plan", row.org_id)
            occurrences = await repo.occurrences(session, [row.id])
            if not row.valid_from < body.valid_to <= row.valid_to or any(o.period_end > body.valid_to for o in occurrences):
                raise AppException("截止日须在安排有效期内，且不能截断已出账期间", 409)
            row.valid_to, row.updated_by = body.valid_to, user.user_id
            row.closure_reason = body.reason
            await repo.save(session, row)
            return dump(row)

    async def checkout(self, body, user):
        digest = sha256(body.model_dump_json().encode()).hexdigest()
        async with get_session_context() as session, session.begin():
            student, _ = await self._student(session, body.student_id, user, "ar_payment:manage")
            require(user, "ar_payment:manage", student.org_id)
            await repo.lock_students(session, [student.id])
            account = await fees.ensure_student_account(session, student, created_by=user.user_id)
            await ar_repo.account(session, account.id, lock=True)
            previous = await repo.checkout(session, str(body.request_id))
            if previous:
                if previous.student_id != student.id or previous.request_hash != digest:
                    raise AppException("缴费动作标识已使用，请刷新后重新登记", 409)
                return dump(previous)
            if body.channel_trade_no and await ar_repo.payment_by_trade_no(session, body.channel_trade_no):
                raise AppException("该交易流水已登记，请核对原收款", 409)
            facts = await repo.facts(session, [student.id], user, "ar_payment:manage")
            lines = {line.id: (bill, line) for _, bill, line, _, _ in facts}
            for item in body.items:
                if item.bill_line_id not in lines:
                    raise AppException("所选费用不属于当前学生或不在缴费操作范围", 403)
                bill, line = lines[item.bill_line_id]
                if bill.currency_code != "CNY" or item.amount > money(line.amount_snapshot-line.adjusted_amount-line.paid_amount):
                    raise AppException("费用余额已变化或币种不一致，请重新核对", 409)
            sources = await ar.refundable_sources(session, account_id=account.id, org_id=account.org_id)
            prepaid_available = {UUID(s["payment_id"]): money(s["refundable_amount"]) for s in sources if s["bill_line_id"] is None}
            allowed_payments = await repo.prepaid(session, [account.id], user, "ar_payment:manage")
            usable = [p for p in allowed_payments if p.currency_code == "CNY" and p.id in prepaid_available]
            if body.prepaid_amount > sum((prepaid_available[p.id] for p in usable), ZERO):
                raise AppException("预收余额不足或已被退款占用", 409)
            new_payment = None
            if body.amount:
                new_payment = await ar.record_payment(session, org_id=student.org_id, account_id=account.id, amount=body.amount,
                    pay_method_code=body.pay_method_code, paid_at=body.paid_at, payer_name=body.payer_name,
                    channel_trade_no=body.channel_trade_no, auto_allocate=False, created_by=user.user_id)
            pending = [[x.bill_line_id, money(x.amount)] for x in body.items]
            pools = []
            left = money(body.prepaid_amount)
            for payment in sorted(usable, key=lambda p: (p.paid_at, str(p.id))):
                take = min(left, prepaid_available[payment.id])
                if take:
                    pools.append((payment.id, take))
                    left -= take
            if new_payment:
                pools.append((new_payment.id, money(body.amount)))
            for payment_id, budget in pools:
                allocations = []
                for entry in pending:
                    take = min(budget, entry[1])
                    if take:
                        allocations.append(NS(bill_line_id=entry[0], amount=take))
                        budget -= take
                        entry[1] -= take
                if allocations:
                    await ar.apply_payment(session, payment_id=payment_id, allocations=allocations, created_by=user.user_id)
            action = await repo.add(session, EduFeeCheckout(org_id=student.org_id, request_key=str(body.request_id), request_hash=digest,
                student_id=student.id, payment_id=new_payment.id if new_payment else None,
                new_amount=body.amount, prepaid_amount=body.prepaid_amount, created_by=user.user_id))
            return dump(action)

    async def refund(self, body, user):
        async with get_session_context() as session, session.begin():
            student, _ = await self._student(session, body.student_id, user, "ar_refund:manage")
            require(user, "ar_refund:manage", student.org_id)
            if body.is_receivable_reduced:
                require(user, "ar_adjustment:manage", student.org_id)
                if await ar_repo.authorized_bill_line(session, body.bill_line_id, user, "ar_adjustment:manage") is None:
                    raise AppException("对应费用不在应收调整权限范围", 403)
            payment = await ar_repo.authorized_payment(session, body.payment_id, user, "ar_refund:manage")
            if payment is None:
                raise AppException("原收款不存在或不在退费范围", 403)
            account_rows = await repo.accounts(session, [student.id])
            if not account_rows:
                raise AppException("收费账户不存在", 404)
            account = account_rows[0][1]
            if body.bill_line_id:
                facts = await repo.facts(session, [student.id], user, "ar_refund:manage")
                if body.bill_line_id not in {line.id for _, _, line, _, _ in facts}:
                    raise AppException("费用明细不在退费操作范围", 403)
            return dump(await ar.request_refund(session, org_id=student.org_id, account_id=account.id,
                payment_id=body.payment_id, bill_line_id=body.bill_line_id, amount=body.amount,
                refund_method_code=body.refund_method_code, reason=body.reason, created_by=user.user_id,
                is_receivable_reduced=body.is_receivable_reduced))


service = FeeManagementService()
