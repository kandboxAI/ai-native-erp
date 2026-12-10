"""财务账单→班级聚合→班主任独立登记→财务确认原账单收款；不生成应收。"""
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
import json
from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.datetime_local import local_now
from app.modules.ar.schemas import AllocationInput
from app.modules.ar.service import money, service as ar_service
from app.modules.notification_center.repository import repository as notifications
from app.modules.todo import service as todos
from .collection_models import EduFeeCollection as Batch, EduFeeCollectionLine as Line, EduFeeCollectionAllocation as Link
from .collection_repository import repository as repo, VIEW, MANAGE, REVIEW, can_manage_all
from .todo_types import COLLECTION_REMINDER, term_issue_context

LABELS = {"submitted": "待财务核对", "returned": "已退回", "posted": "已入账"}
ZERO = money(0)


def source_period(source):
    """期间只来自原账单/明细/财务已有关联；不从收费标准或当前月份推造。"""
    line, bill, period, term = source.line, source.bill, source.period, source.term
    start = end = None
    incomplete = False
    for left, right in [(line.service_start, line.service_end), (bill.period_start, bill.period_end),
                        (period.period_start, period.period_end) if period else (None, None)]:
        if left is not None or right is not None:
            start, end = left, right
            incomplete = left is None or right is None or right <= left
            break
    label = (bill.period_label or (period.period_label if period else "") or "").strip()
    if incomplete:
        identity = ["bill", str(bill.id)]
        label = f"账单 {bill.bill_no}（期间信息不完整）"
    elif start and end:
        if term and start == term.start_date and end in {term.end_date, term.end_date + timedelta(days=1)}:
            end = term.end_date + timedelta(days=1)
            identity = ["term", str(term.id)]
            label = term.term_name
        else:
            identity = ["range", start.isoformat(), end.isoformat()]
            next_month = date(start.year + 1, 1, 1) if start.month == 12 and start.year < 9999 else (date(start.year, start.month + 1, 1) if start.month < 12 else None)
            if start.day == 1 and end == next_month:
                label = f"{start.year}年{start.month}月"
            elif start.month == 1 and start.day == 1 and end.month == 1 and end.day == 1 and end.year == start.year + 1:
                label = f"{start.year}年度"
            else:
                label = f"{label[:64]}（{start.isoformat()} 至 {(end-timedelta(days=1)).isoformat()}）" if label else f"{start.isoformat()} 至 {(end-timedelta(days=1)).isoformat()}"
    elif period:
        identity = ["financial_period", str(period.id)]
        label = label or period.period_label
    elif term and (not label or label == term.term_name):
        identity = ["term", str(term.id)]
        label, start, end = term.term_name, term.start_date, term.end_date + timedelta(days=1)
    elif label:
        identity = ["named", str(source.extension.term_id or ""), label]
    else:
        identity = ["bill", str(bill.id)]
        label = f"账单 {bill.bill_no}（未标明期间）"
    raw = [str(bill.org_id), str(line.fee_item_id), *identity]
    key = sha256(json.dumps(raw, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    today = date.today()
    current_month = bool(start and end and start.year == today.year and start.month == today.month and start.day == 1
                         and (end - timedelta(days=1)).month == today.month and (end-timedelta(days=1)).year == today.year)
    return {"key": key, "label": label[:128], "start": start, "end": end, "is_current_month": current_month}


def amounts(source):
    due = money(source.line.amount_snapshot - source.line.adjusted_amount)
    paid = money(source.line.paid_amount)
    return due, paid, max(money(due-paid), ZERO)


def group_sources(sources):
    groups = {}
    seen = set()
    for source in sources:
        if source.line.id in seen:
            continue
        seen.add(source.line.id)
        period = source_period(source)
        key = (source.line.fee_item_id, period["key"])
        if key not in groups:
            groups[key] = {"fee_item_id": source.line.fee_item_id, "item_name": source.item.item_name,
                **period, "sources": [], "latest_bill_date": source.bill.bill_date}
        groups[key]["sources"].append(source)
        groups[key]["latest_bill_date"] = max(groups[key]["latest_bill_date"], source.bill.bill_date)
    return groups


def plan_sources(student_amount, sources):
    if not sources:
        raise AppException("学生没有对应收费期间的账单，请联系财务出账", 409)
    if len({s.bill.account_id for s in sources}) != 1:
        raise AppException("学生账单涉及多个收费账户，请联系财务核对", 409)
    if student_amount > sum((amounts(s)[2] for s in sources), ZERO):
        raise AppException("本次实收超过原账单未缴金额，请刷新名单后核对", 409)
    remaining = money(student_amount)
    planned = []
    for source in sources:
        take = min(remaining, amounts(source)[2])
        planned.append((source, take))
        remaining = money(remaining-take)
    return planned


def source_problem(batch, line, links, sources):
    by_id = {s.line.id: s for s in sources}
    if not links or len(by_id) != len(links) or {x.bill_line_id for x in links} != set(by_id):
        return "原账单已失效或缺少关联，请重新登记"
    if money(sum((x.amount for x in links), ZERO)) != money(line.amount):
        return "登记金额与原账单分配不一致，请重新登记"
    if len({s.bill.account_id for s in sources}) != 1:
        return "原账单收费账户不一致，请联系财务核对"
    for link in links:
        source = by_id[link.bill_line_id]
        if source.student_id != line.student_id or source.line.fee_item_id != batch.fee_item_id or source.bill.org_id != batch.org_id:
            return "原账单不属于登记的学生或收费项目"
        if source_period(source)["key"] != batch.period_key_snapshot:
            return "原账单收费期间已变化，请重新登记"
        if amounts(source) != (money(link.receivable_amount_snapshot), money(link.paid_amount_snapshot), money(link.balance_amount_snapshot)):
            return "原账单金额已变化，请退回重新核对登记"
        if money(link.amount) < ZERO or money(link.amount) > amounts(source)[2]:
            return "登记核销金额超过原账单未缴金额"
    return None


def check_revision(batch, revision):
    if batch.revision != revision:
        raise AppException("名单已被修改，请重新打开后操作", 409)


def check_editable(batch):
    if batch.status_code != "returned":
        raise AppException("仅退回的登记可以修改后重新提交", 409)


class CollectionService:
    async def remind(self, body, user):
        async with get_session_context() as s:
            classroom = await repo.classroom(s, user, body.class_id, write=True)
            if not classroom:
                raise AppException("没有该班级的收款登记权限或班级已停用", 403)
            ensure_org_access(user, classroom.org_id, MANAGE)
            people = {student.id: person for student, person in await repo.roster(s, classroom)}
            if not body.student_ids <= people.keys():
                raise AppException("名单包含不在本班的学生，请刷新名单", 400)
            student_ids = sorted(body.student_ids)
            groups = group_sources(await repo.bill_rows(s, classroom.org_id, student_ids))
            group = groups.get((body.fee_item_id, body.period_key))
            balances = defaultdict(lambda: ZERO)
            for source in group["sources"] if group else []:
                balances[source.student_id] += amounts(source)[2]
            pending = await repo.submitted_student_ids(
                s, classroom.org_id, body.fee_item_id, body.period_key, student_ids,
            )
            eligible = [sid for sid in student_ids if balances[sid] > ZERO and sid not in pending]
            active_accounts = await notifications.active_user_ids(
                s, [people[sid].user_id for sid in eligible], classroom.org_id,
            )
            reminded = 0
            missing = 0
            today = local_now().date()
            for sid in eligible:
                recipient = people[sid].user_id
                if recipient not in active_accounts:
                    missing += 1
                    continue
                await todos.publish(
                    s, user_ids={recipient}, org_id=classroom.org_id,
                    todo_type_key=COLLECTION_REMINDER, source_id=sid,
                    dedup_key=f"{COLLECTION_REMINDER}:{sid}:{body.fee_item_id}:{body.period_key}:{today}",
                    title="班级缴费提醒",
                    summary=f"{group['item_name']} · {group['label']} · 提醒时未缴 ¥{balances[sid]:.2f}",
                    created_by=user.user_id, updated_by=user.user_id,
                )
                reminded += 1
            await s.commit()
            return {"reminded_count": reminded, "missing_account_count": missing,
                    "ineligible_count": len(student_ids) - len(eligible)}

    async def options(self, user, class_id=None, *, write=False, fee_item_id=None, period_key=None, issue_key=None):
        async with get_session_context() as s:
            issue_bill_ids = None
            if issue_key:
                class_id, issue_bill_ids = await term_issue_context(s, issue_key, user)
                write = True
            classes = await repo.classes(s, user, write=write)
            chosen = next((c for c in classes if c.id == class_id), None) if class_id else next(iter(classes), None)
            if class_id and not chosen:
                raise AppException("无权访问该班级", 403)
            if issue_key:
                classes = [chosen]
            roster = await repo.roster(s, chosen) if chosen else []
            sources = await repo.bill_rows(s, chosen.org_id, [student.id for student,person in roster]) if chosen else []
            groups = group_sources(sources)
            if issue_bill_ids is not None:
                groups = {
                    key: group for key, group in groups.items()
                    if any(source.bill.id in issue_bill_ids for source in group["sources"])
                }
            items = {g["fee_item_id"]: g["item_name"] for g in groups.values()}
            selected_item = fee_item_id if fee_item_id is not None else next(iter(sorted(items, key=lambda x: items[x])), None)
            if issue_key and (selected_item not in items or (fee_item_id is None and len(items) != 1)):
                selected_item = None
            periods = sorted([g for g in groups.values() if g["fee_item_id"] == selected_item],
                key=lambda g: (g["is_current_month"], g["start"] or date.min, g["latest_bill_date"]), reverse=True)
            selected = next((g for g in periods if g["key"] == period_key), None) if period_key else next(iter(periods), None)
            if issue_key and period_key is None and len(periods) != 1:
                selected = None
            if period_key and (not selected or selected_item != fee_item_id):
                # 不把已失效的旧选择静默换成本月或其他项目。
                selected = None
            by_student = defaultdict(list)
            for source in selected["sources"] if selected else []:
                by_student[source.student_id].append(source)
            pending = await repo.submitted_student_ids(
                s, chosen.org_id, selected_item, selected["key"], list(by_student),
            ) if chosen and selected else set()
            students = []
            for student, person in roster:
                rows = by_student[student.id]
                due = sum((amounts(r)[0] for r in rows), ZERO)
                paid = sum((amounts(r)[1] for r in rows), ZERO)
                balance = sum((amounts(r)[2] for r in rows), ZERO)
                students.append({"id": student.id, "name": person.full_name, "student_no": student.student_no,
                    "receivable_amount": due, "paid_amount": paid, "balance_amount": balance,
                    "bill_line_count": len(rows), "has_bill": bool(rows), "pending_review": student.id in pending})
            return {"classes": [{"id": c.id, "name": c.class_name} for c in classes], "class_id": chosen.id if chosen else None,
                "fee_items": [{"id": k, "name": v} for k,v in sorted(items.items(), key=lambda x:x[1])],
                "periods": [{k:g[k] for k in ("key", "label", "start", "end", "is_current_month")} for g in periods],
                "fee_item_id": selected_item, "period_key": selected["key"] if selected else None, "students": students,
                "pay_methods": [{"id": m.item_code, "name": m.item_name} for m in await repo.payment_methods(s)] if REVIEW in user.permissions else [],
                "can_manage": MANAGE in user.permissions, "can_review": REVIEW in user.permissions,
                "can_post": REVIEW in user.permissions and "ar_payment:manage" in user.permissions}

    def header(self, b):
        return {**b.model_dump(exclude={"flex_form", "deleted_at", "deleted_by"}),
            "period_key": b.period_key_snapshot, "period_label": b.period_label_snapshot or "历史登记（期间待核对）",
            "status_name": LABELS.get(b.status_code, b.status_code)}

    async def list(self, user, status_code=None, page=1, page_size=20):
        async with get_session_context() as s:
            rows, total = await repo.list(s, user, status_code, page, page_size)
            return {"items": [{**self.header(b), "class_name": c, "item_name": i} for b,c,i in rows], "total": total, "page": page, "page_size": page_size}

    async def require(self, s, user, batch_id, *, permission=VIEW, lock=False):
        b = await repo.batch(s, user, batch_id, permission=permission, lock=lock)
        if not b:
            raise AppException("名单不存在或无权访问", 404)
        ensure_org_access(user, b.org_id, permission)
        return b

    async def detail_data(self, s, b, user):
        result = self.header(b)
        result.update(await repo.names(s, b))
        rows = await repo.lines(s, b.id)
        all_links = await repo.batch_links(s, b.id)
        by_line = defaultdict(list)
        for link in all_links:
            by_line[link.line_id].append(link)
        sources = await repo.source_rows(s, b, [line.student_id for line,_,_ in rows], [link.bill_line_id for link in all_links])
        by_source = {source.line.id:source for source in sources}
        can_review = REVIEW in user.permissions and await repo.batch(s, user, b.id, permission=REVIEW) is not None
        result["lines"] = []
        has_problem = False
        for line, no, name in rows:
            links = by_line[line.id]
            original = [by_source[x.bill_line_id] for x in links if x.bill_line_id in by_source]
            problem = source_problem(b,line,links,original) if b.status_code != "posted" else None
            has_problem |= bool(problem)
            value = {**line.model_dump(exclude={"flex_form"}), "student_no":no, "student_name":name,
                "receivable_amount":sum((x.receivable_amount_snapshot for x in links),ZERO),
                "paid_amount":sum((x.paid_amount_snapshot for x in links),ZERO),
                "balance_amount":sum((x.balance_amount_snapshot for x in links),ZERO),
                "current_balance_amount":sum((amounts(x)[2] for x in original),ZERO),
                "bill_line_count":len(links), "problem":problem}
            if can_review:
                link_map={x.bill_line_id:x for x in links}
                value["bill_details"]=[{"bill_no":x.bill.bill_no,"bill_line_id":x.line.id,
                    "receivable_amount":amounts(x)[0],"paid_amount":amounts(x)[1],"balance_amount":amounts(x)[2],
                    "allocation_amount":link_map[x.line.id].amount} for x in original]
            result["lines"].append(value)
        result["can_edit"] = MANAGE in user.permissions and (b.created_by == user.user_id or can_manage_all(user)) and b.status_code == "returned" and await repo.classroom(s,user,b.class_id,write=True) is not None
        result["can_review"] = can_review and b.status_code == "submitted"
        result["can_post"] = result["can_review"] and "ar_payment:manage" in user.permissions and not has_problem
        result["has_bill_changes"] = has_problem
        return result

    async def detail(self,batch_id,user):
        async with get_session_context() as s:
            return await self.detail_data(s,await self.require(s,user,batch_id),user)

    async def submit(self,body,user,batch_id=None):
        async with get_session_context() as s:
            b=await self.require(s,user,batch_id,permission=MANAGE,lock=True) if batch_id else None
            if b:
                check_revision(b,body.revision); check_editable(b)
                if b.created_by != user.user_id and not can_manage_all(user):
                    raise AppException("只能修改本人登记的名单",403)
                if b.class_id != body.class_id or (b.period_key_snapshot and (b.fee_item_id != body.fee_item_id or b.period_key_snapshot != body.period_key)):
                    raise AppException("已提交登记的班级、项目和账单期间不可更改，请新建登记",400)
            classroom=await repo.classroom(s,user,body.class_id,write=True)
            if not classroom:
                raise AppException("没有该班级的收款登记权限或班级已停用",403)
            ensure_org_access(user,classroom.org_id,MANAGE)
            roster=await repo.roster(s,classroom)
            roster_ids={x.id for x,p in roster}
            if not {x.student_id for x in body.lines}.issubset(roster_ids):
                raise AppException("名单包含不在本班的学生，请刷新班级名单",400)
            if await repo.submitted_student_ids(
                s, classroom.org_id, body.fee_item_id, body.period_key, [row.student_id for row in body.lines],
            ):
                raise AppException("名单中有学生的同项目、同期间收款已提交，正在等待财务核对，请刷新名单",409)
            groups=group_sources(await repo.bill_rows(s,classroom.org_id,list(roster_ids)))
            group=groups.get((body.fee_item_id,body.period_key))
            if not group:
                raise AppException("没有对应项目和收费期间的财务账单，请联系财务出账后刷新",409)
            by_student=defaultdict(list)
            for source in group["sources"]:
                by_student[source.student_id].append(source)
            plans=[(student,plan_sources(student.amount,by_student[student.student_id])) for student in body.lines]
            if not b:
                b=Batch(org_id=classroom.org_id,class_id=body.class_id,fee_item_id=body.fee_item_id,created_by=user.user_id,status_code="submitted")
            else:
                b.revision+=1
            terms={x.extension.term_id for x in group["sources"]}
            periods={x.extension.billing_period_id for x in group["sources"]}
            b.term_id=next(iter(terms)) if len(terms)==1 else None
            b.billing_period_id=next(iter(periods)) if len(periods)==1 else None
            b.period_key_snapshot=group["key"]; b.period_label_snapshot=group["label"]
            b.period_start_snapshot=group["start"]; b.period_end_snapshot=group["end"]
            b.remark=body.remark; b.updated_by=user.user_id; b.updated_at=utc_now()
            await repo.add(s,b)
            await repo.clear_lines(s,b.id)
            for student,plan in plans:
                line=Line(**student.model_dump(),org_id=b.org_id,collection_id=b.id,created_by=user.user_id,updated_by=user.user_id)
                await repo.add(s,line)
                for source,take in plan:
                    due,paid,balance=amounts(source)
                    await repo.add(s,Link(org_id=b.org_id,line_id=line.id,bill_line_id=source.line.id,amount=take,
                        receivable_amount_snapshot=due,paid_amount_snapshot=paid,balance_amount_snapshot=balance,
                        created_by=user.user_id,updated_by=user.user_id))
            await self.mark_submitted(s, b)
            await repo.add(s, b)
            result=await self.detail_data(s,b,user)
            await s.commit()
            return result

    async def check_originals(self,s,b,*,lock=False):
        rows=await repo.lines(s,b.id)
        if not rows or not b.period_key_snapshot:
            raise AppException("名单缺少原账单关联，请退回重新登记",409)
        result=[]
        for line,no,name in sorted(rows,key=lambda row:str(row[0].student_id)):
            if lock:
                await repo.lock_account(s,b,line.student_id)
            links=await repo.links(s,line.id)
            sources=await repo.source_rows(s,b,[line.student_id],[x.bill_line_id for x in links],lock=lock)
            problem=source_problem(b,line,links,sources)
            if problem:
                raise AppException(f"{name}（{no}）：{problem}",409)
            result.append((line,links,sources))
        return result

    async def mark_submitted(self, s, b):
        originals = await self.check_originals(s, b, lock=True)
        if await repo.submitted_student_ids(
            s, b.org_id, b.fee_item_id, b.period_key_snapshot,
            [line.student_id for line, _, _ in originals], exclude_batch_id=b.id,
        ):
            raise AppException("名单中有学生的同项目、同期间收款已提交，正在等待财务核对，请刷新名单", 409)
        b.status_code = "submitted"
        b.submitted_at = utc_now()
        b.return_reason = ""

    async def return_batch(self, batch_id, body, user):
        async with get_session_context() as s:
            b = await self.require(s, user, batch_id, permission=REVIEW, lock=True)
            check_revision(b, body.revision)
            if b.status_code != "submitted" or not body.reason.strip():
                raise AppException("只能退回待核对名单，且必须填写原因", 400)
            b.status_code = "returned"
            b.return_reason = body.reason.strip()
            b.reviewed_by = user.user_id
            b.revision += 1
            b.updated_by = user.user_id
            b.updated_at = utc_now()
            await repo.add(s, b)
            await s.commit()
            return {"id": b.id, "status_code": b.status_code}

    async def pending_student_collection(self,session,student,user):
        if REVIEW not in user.permissions:return dict(amount=ZERO,batch_ids=[])
        rows=await repo.pending_for_student(session,user,student.org_id,student.id)
        return dict(amount=sum((money(amount) for _,amount in rows),ZERO),batch_ids=list(dict.fromkeys(str(ident) for ident,_ in rows)))

    async def post(self,batch_id,body,user):
        async with get_session_context() as s:
            b=await self.require(s,user,batch_id,permission=REVIEW,lock=True)
            ensure_org_access(user,b.org_id,"ar_payment:manage")
            if b.status_code=="posted":
                return {"id":b.id,"status_code":"posted"}
            check_revision(b,body.revision)
            if b.status_code!="submitted":
                raise AppException("只能确认待财务核对的名单",409)
            methods=await repo.payment_methods(s)
            if body.pay_method_code not in {m.item_code for m in methods}:
                raise AppException("请选择有效的收款方式",400)
            originals=await self.check_originals(s,b,lock=True)
            for line,links,sources in originals:
                allocations=[AllocationInput(bill_line_id=x.bill_line_id,amount=x.amount) for x in links if x.amount>0]
                payment=await ar_service.record_payment(s,org_id=b.org_id,account_id=sources[0].bill.account_id,
                    amount=line.amount,pay_method_code=body.pay_method_code,paid_at=utc_now(),
                    channel_trade_no=f"edu-collection:{line.id}",auto_allocate=False,allocations=allocations,created_by=user.user_id)
                line.payment_id=payment.id
                line.bill_line_id=allocations[0].bill_line_id if len(allocations)==1 else None
                line.updated_by=user.user_id
                await repo.add(s,line)
            b.status_code="posted"; b.posted_at=utc_now(); b.reviewed_by=user.user_id
            b.revision+=1; b.updated_by=user.user_id; b.updated_at=utc_now()
            await repo.add(s,b); await s.commit()
            return {"id":b.id,"status_code":"posted"}

service=CollectionService()
