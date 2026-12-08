"""独立学费导入、分配、汇总；初始值不可被收款更新覆盖。"""
import hashlib
from types import SimpleNamespace
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4
from app.auth.scope_filters import resolve_effective_data_scope, resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from . import fee_ledger_repository as repo
from . import fee_ledger_audit as audit
from .fee_ledger_repository import Student, Bill, Receipt, Allocation, Batch
from .fee_ledger_rules import ZERO, Debt, allocate_oldest, validate_opening
from .fee_ledger_excel import parse, identity, fingerprint
VIEW = 'education:fee-ledger:view'
MANAGE = 'education:fee-ledger:manage'

def organization(user, write=False):
    key = MANAGE if write else VIEW
    if VIEW not in user.permissions or key not in user.permissions:
        raise AppException('没有独立学费台账权限', 403)
    if resolve_effective_data_scope(user, key) not in {'all', 'organization'}:
        raise AppException('台账需配置本单位财务数据范围', 403)
    return resolve_write_org_id(user, user.org_id, key)

def stamp(user):
    return dict(created_by=user.user_id, updated_by=user.user_id)

def remove(obj,user):
    if isinstance(obj,Allocation):
        obj.reversed_at=utc_now();obj.reversed_by=user.user_id
    else:
        obj.status_code='voided';obj.voided_at=utc_now();obj.voided_by=user.user_id
    obj.updated_at=utc_now();obj.updated_by=user.user_id


def debt(b, allocations):
    items = [a for a in allocations if a.bill_id == b.id]
    return Debt(b.id, b.period_start_snapshot, b.initial_arrears_amount, b.initial_work_study_amount, sum((a.ordinary_amount for a in items), ZERO), sum((a.work_study_amount for a in items), ZERO))

def bill_row(b, state):
    ordinary, work = debt(b, state['allocations']).balances()
    person = next((s for s in state['students'] if s.id == b.student_id))
    term = next((t for t in state['terms'] if t.id == b.term_id), None)
    paid = b.initial_arrears_amount - ordinary - work
    return dict(id=b.id, student_id=b.student_id, name=person.name_snapshot, identity_masked=person.identity_no_masked, term_id=b.term_id, term_name=term.term_name if term else '', class_name=b.class_name_snapshot, source=b.source_snapshot, initial_due=b.initial_due_amount, initial_paid=b.initial_paid_amount, initial_arrears=b.initial_arrears_amount, initial_work_study=b.initial_work_study_amount, new_paid=paid, paid=b.initial_paid_amount + paid, arrears=ordinary + work, work_study=work, ordinary_arrears=ordinary, cutoff_date=b.cutoff_date, version_no=b.version_no, status='已结清' if ordinary + work == 0 else '部分缴费' if b.initial_paid_amount + paid > 0 else '未缴费')

def receipt_row(r, state):
    p = next((s for s in state['students'] if s.id == r.student_id))
    return dict(id=r.id, student_id=r.student_id, name=p.name_snapshot, identity_masked=p.identity_no_masked, received_date=r.received_date, amount=r.amount, unallocated=r.unallocated_amount, source_no=r.source_no, version_no=r.version_no,pay_method=r.pay_method_name_snapshot or r.source_snapshot.get('收款方式') or r.source_snapshot.get('支付方式') or '',bank_name=r.bank_name_snapshot if r.bank_name_snapshot is not None else r.source_snapshot.get('银行',''),remark=r.remark or '',source={**r.source_snapshot, **{label: getattr(r, key) for key, label in {'source_due_amount_snapshot': '原表应缴金额', 'source_item_due_amount_snapshot': '原表明细应缴', 'source_waiver_amount_snapshot': '原表明细减免', 'source_refunded_amount_snapshot': '原表已退金额'}.items() if getattr(r, key) is not None}}, allocations=[dict(bill_id=a.bill_id, trigger_key=a.trigger_key, term_name=next((t.term_name for t in state['terms'] if t.id == next((b.term_id for b in state['bills'] if b.id == a.bill_id))), ''), ordinary=a.ordinary_amount, work_study=a.work_study_amount, amount=a.ordinary_amount + a.work_study_amount) for a in state['allocations'] if a.receipt_id == r.id])

async def dashboard_summary(user):
    org=organization(user)
    async with get_session_context() as session:
        state=await repo.state(session,org)
        rows=[bill_row(b,state) for b in state['bills']]
    data=dict(bill_count=len(rows),paid_amount=sum((r['paid'] for r in rows),ZERO),
        balance_amount=sum((r['arrears'] for r in rows),ZERO),deferred_amount=sum((r['work_study'] for r in rows),ZERO),
        currency_code='CNY',period_label='全部学期',updated_at=utc_now())
    from .fee_snapshot import tuition_ledger_snapshot
    data['ai_snapshot']=tuition_ledger_snapshot(data,user)
    return data


def term_for(state, term_id):
    t = next((t for t in state['terms'] if t.id == term_id), None)
    if not t:
        raise AppException('请选择本单位有效学期', 422)
    return t

def enrich_row(row, state):
    person=next(p for p in state['students'] if p.id==row['student_id'])
    profile=state.get('profiles',{}).get(person.identity_no_hash,{})
    return {**row, 'class_name_snapshot': row.get('class_name'),
        'class_name':profile.get('class_name') or row.get('class_name') or row.get('source',{}).get('班级',''),
        'class_id':profile.get('class_id'), 'major_id':profile.get('major_id'),
        'major_name':profile.get('major_name') or row.get('source',{}).get('专业',''),
        'matched_student_id':profile.get('matched_student_id')}

async def options(user):
    org = organization(user)
    async with get_session_context() as session:
        data=await repo.profile_data(session,org,local_now().date())
        return dict(terms=[dict(id=t.id, name=t.term_name) for t in await repo.terms(session, org)],classes=data['classes'],majors=data['majors'])

def validate_statistics_date(value):
    if not value:
        raise AppException('请选择已缴金额统计日期',422)
    if value > local_now().date():
        raise AppException('已缴金额统计日期不能晚于今天。请选择原表“合计缴费金额”统计到的日期，不是付款截止日',422)

async def prepare(session, org, data, kind, term_id, cutoff, state):
    if kind == 'bill':
        term_for(state, term_id)
        validate_statistics_date(cutoff)
    for r in data['rows']:
        student = next((s for s in state['students'] if s.identity_no_hash == r['identity_hash']), None)
        problem = None
        if student and student.name_snapshot != r['name']:
            problem = '证件号已存在，但姓名不同，请核对原表'
        if kind == 'bill':
            if student and any((b.student_id == student.id and b.term_id == term_id for b in state['bills'])):
                problem = '该学生本学期已有账单，请在列表修改，不能覆盖初始信息'
            if student and r['paid']>0 and any(x.student_id==student.id and x.unallocated_amount>ZERO for x in state['receipts']):
                data['warnings'].append(f"{r['sheet']}第{r['row']}行：该学生已有未分配余额，将另行自动抵扣；请确认原表初始已缴未包含这部分余额")
        else:
            if not student:
                problem = '没有该证件对应的学期账单，请先导入账单'
            elif not any((b.student_id == student.id for b in state['bills'])):
                problem = '该学生没有有效账单，请先导入账单'
            else:
                conflicts = [b for b in state['bills'] if b.student_id == student.id and r['received_date'] < b.cutoff_date]
                if conflicts:
                    conflict = max(conflicts,key=lambda b:b.cutoff_date)
                    term = next((t.term_name for t in state['terms'] if t.id == conflict.term_id),'对应学期')
                    problem = f"收款日期 {r['received_date']:%Y-%m-%d} 早于{term}的已缴金额统计日期 {conflict.cutoff_date:%Y-%m-%d}，可能重复计入初始已缴。请核对账单统计日期或收款日期；统计日期不是付款截止日"
            if kind=='finance' and any(x.source_no==r['source_no'] for x in state['receipts']):
                problem='该缴费单号已经存在，不能重复导入'
            if kind=='cash' and any(x.source_no==r['source_no'] for x in state['receipts']):
                problem='该单据编号已经存在，不能重复导入'
            if student:
                changes, left = allocate_oldest(r['amount'], [debt(b, state['allocations']) for b in state['bills'] if b.student_id == student.id])
                r['allocation_preview'] = [dict(term_name=next((t.term_name for t in state['terms'] if t.id == next((b.term_id for b in state['bills'] if b.id == a['bill_id'])))), amount=a['ordinary_amount'] + a['work_study_amount']) for a in changes]
                r['unallocated'] = left
                state['allocations'].extend((SimpleNamespace(**a, receipt_id=None) for a in changes))
        if problem:
            data['errors'].append(dict(sheet=r['sheet'], row=r['row'], message=problem))
    if kind=='bill':
        proposed=[]
        for row in data['rows']:
            student=next((p for p in state['students'] if p.identity_no_hash==row['identity_hash']),None)
            if student and not any(b.student_id==student.id and b.term_id==term_id for b in state['bills']):
                virtual=SimpleNamespace(id=uuid4(),student_id=student.id,period_start_snapshot=term_for(state,term_id).start_date,initial_arrears_amount=row['arrears'],initial_work_study_amount=row['work_study'])
                proposed.append((row,virtual))
        simulated={**state,'bills':state['bills']+[v for _,v in proposed]}
        plans=balance_plan(simulated,{v.student_id for _,v in proposed})
        for row,v in proposed:
            links=[a for _,changes,_ in plans for a in changes if a['bill_id']==v.id]
            row['balance_applied']=sum((a['ordinary_amount']+a['work_study_amount'] for a in links),ZERO)
            row['after_balance_arrears']=row['arrears']-row['balance_applied']
    return data

async def preview(user, content, filename, kind, term_id=None, cutoff=None):
    org = organization(user, True)
    data = parse(content, filename, kind)
    async with get_session_context() as session:
        state = await repo.state(session, org)
        await prepare(session, org, data, kind, term_id, cutoff, state)
    return data | {'rows': [{k: v for k, v in r.items() if k not in {'identity_hash', 'fingerprint'}} for r in data['rows']]}

async def allocate_receipt(session, receipt, state, user):
    bills = [b for b in state['bills'] if b.student_id == receipt.student_id]
    changes, left = allocate_oldest(receipt.unallocated_amount, [debt(b, state['allocations']) for b in bills])
    for a in changes:
        obj = Allocation(org_id=receipt.org_id, receipt_id=receipt.id, **a, **stamp(user))
        await repo.add(session, obj)
        state['allocations'].append(obj)
    receipt.unallocated_amount = left
    receipt.updated_by = user.user_id
    await repo.add(session, receipt)

def balance_plan(state,student_ids):
    """只规划当前未分配金额，不改变已确认的历史分配或收款本金。"""
    allocations=list(state['allocations'])
    plans=[]
    for receipt in sorted((r for r in state['receipts'] if r.student_id in student_ids and r.unallocated_amount>ZERO),key=lambda r:(r.received_date,r.created_at,str(r.id))):
        changes,left=allocate_oldest(receipt.unallocated_amount,[debt(b,allocations) for b in state['bills'] if b.student_id==receipt.student_id])
        allocations.extend(SimpleNamespace(**a,receipt_id=receipt.id) for a in changes)
        plans.append((receipt,changes,left))
    return plans

async def apply_available_balances(session,state,student_ids,user):
    total=ZERO
    for receipt,changes,left in balance_plan(state,student_ids):
        if not changes:continue
        for a in changes:
            obj=Allocation(org_id=receipt.org_id,receipt_id=receipt.id,trigger_key='balance_apply',**a,**stamp(user))
            await repo.add(session,obj);state['allocations'].append(obj)
            total+=a['ordinary_amount']+a['work_study_amount']
        receipt.unallocated_amount=left;receipt.updated_by=user.user_id;receipt.updated_at=utc_now()
        await repo.add(session,receipt)
    return total

async def release_bill_balances(session,state,bill_ids,user):
    links=[a for a in state['allocations'] if a.bill_id in bill_ids]
    if any(a.trigger_key!='balance_apply' for a in links):
        raise AppException('账单已关联新增收款，请先删除对应收款或撤回收款批次；自动余额抵扣可随账单撤回',409)
    for a in links:
        receipt=next((r for r in state['receipts'] if r.id==a.receipt_id),None)
        if receipt is None:raise AppException('余额来源收款状态异常，请先核对',409)
        receipt.unallocated_amount+=a.ordinary_amount+a.work_study_amount
        receipt.updated_by=user.user_id;receipt.updated_at=utc_now();await repo.add(session,receipt)
        remove(a,user);await repo.add(session,a)
    ids={a.id for a in links}
    state['allocations']=[a for a in state['allocations'] if a.id not in ids]

async def import_file(user, content, filename, kind, term_id=None, cutoff=None, confirm_suspected=False):
    org = organization(user, True)
    data = parse(content, filename, kind)
    async with get_session_context() as session:
        await repo.lock(session, org)
        state = await repo.state(session, org)
        await prepare(session, org, data, kind, term_id, cutoff, state)
        if data['errors']:
            raise AppException(f"导入尚有{len(data['errors'])}条错误，请重新预览并修正", 422)
        state = await repo.state(session, org)
        before=audit.snapshot(state,{p.id for p in state['students']})
        digest = hashlib.sha256(content).hexdigest()
        if any((b.file_digest == digest and b.kind_key == kind and (b.term_id == term_id) for b in await repo.rows(session, Batch, org))):
            raise AppException('该文件已经导入，不能重复提交', 409)
        batch = await repo.add(session, Batch(org_id=org, kind_key=kind, file_digest=digest, file_name_snapshot=filename[:255], term_id=term_id, cutoff_date=cutoff, **stamp(user)))
        affected=set()
        for r in data['rows']:
            student = next((s for s in state['students'] if s.identity_no_hash == r['identity_hash']), None)
            if student is None:
                student = await repo.add(session, Student(org_id=org, name_snapshot=r['name'], identity_no_hash=r['identity_hash'], identity_no_masked=r['identity_masked'], **stamp(user)))
                state['students'].append(student)
            affected.add(student.id)
            if kind == 'bill':
                term = term_for(state, term_id)
                bill = await repo.add(session, Bill(org_id=org, student_id=student.id, term_id=term_id, batch_id=batch.id, period_start_snapshot=term.start_date, cutoff_date=cutoff, initial_due_amount=r['due'], initial_paid_amount=r['paid'], initial_arrears_amount=r['arrears'], initial_work_study_amount=r['work_study'], class_name_snapshot=r['class_name'], source_snapshot=r['source'], **stamp(user)))
                state['bills'].append(bill)
                affected.add(student.id)
            else:
                receipt = await repo.add(session, Receipt(org_id=org, student_id=student.id, batch_id=batch.id, received_date=r['received_date'], amount=r['amount'], source_no=r['source_no'], fingerprint=r['fingerprint'], unallocated_amount=r['amount'], source_snapshot=r['source'], **r['source_amounts'], **stamp(user)))
                await allocate_receipt(session, receipt, state, user)
                state['receipts'].append(receipt)
        balance_applied=await apply_available_balances(session,state,affected,user) if kind=='bill' else ZERO
        await record_changes(session,user,org,before,affected,'import','导入学期账单' if kind=='bill' else '导入新增收款')
        await session.commit()
        return dict(batch_id=batch.id, count=len(data['rows']),balance_applied=balance_applied)

async def listing(user, mode='bills', term_id=None, keyword='', class_name='', status='', page=1, page_size=20, student_id=None, class_id=None, major_id=None, amount_filter=''):
    org = organization(user)
    async with get_session_context() as session:
        state = await repo.state(session, org)
        state['profiles']=(await repo.profile_data(session,org,local_now().date()))['profiles']
        selected = [b for b in state['bills'] if (not term_id or b.term_id == term_id) and (not student_id or b.student_id == student_id)]
        bills = [enrich_row(bill_row(b, state),state) for b in sorted(selected, key=lambda b: (b.period_start_snapshot, str(b.id)), reverse=True)]
        bills = [b for b in bills if (not keyword or keyword in b['name'] or keyword in b['identity_masked']) and (not class_name or class_name in (b['class_name'] or '')) and (not class_id or b['class_id']==class_id) and (not major_id or b['major_id']==major_id) and (mode != 'bills' or not status or b['status'] == status)]
        if amount_filter not in {'','paid','arrears','work_study'}:raise AppException('金额筛选条件不正确',422)
        if amount_filter:bills=[b for b in bills if b[amount_filter]>ZERO]
        if mode == 'bills':
            items = bills
        elif mode == 'students':
            groups = {}
            for b in bills:
                p = groups.setdefault(b['student_id'], dict(student_id=b['student_id'], name=b['name'], identity_masked=b['identity_masked'], class_name=b['class_name'],major_name=b['major_name'],class_id=b['class_id'],major_id=b['major_id'], bill_count=0, initial_due=ZERO, initial_paid=ZERO, initial_arrears=ZERO, initial_work_study=ZERO, new_paid=ZERO, paid=ZERO, arrears=ZERO, work_study=ZERO, ordinary_arrears=ZERO))
                for k in ('initial_due', 'initial_paid', 'initial_arrears', 'initial_work_study', 'new_paid', 'paid', 'arrears', 'work_study', 'ordinary_arrears'):
                    p[k] += b[k]
                p['bill_count'] += 1
            items = list(groups.values())
            for p in items:
                p['status']='已结清' if p['arrears']==0 else '部分缴费' if p['paid']>0 else '未缴费'
                p['unallocated'] = sum((r.unallocated_amount for r in state['receipts'] if r.student_id == p['student_id']), ZERO)
            items=[p for p in items if not status or p['status']==status]
        elif mode == 'receipts':
            items = [enrich_row(receipt_row(r, state),state) for r in sorted(state['receipts'], key=lambda r: (r.received_date, str(r.id)), reverse=True) if not student_id or r.student_id == student_id]
            items = [r for r in items if (not keyword or keyword in r['name'] or keyword in (r['source_no'] or '')) and (not class_id or r['class_id']==class_id) and (not major_id or r['major_id']==major_id)]
            if term_id:
                ids = {b.id for b in state['bills'] if b.term_id == term_id}
                items = [r for r in items if any((a.receipt_id == r['id'] and a.bill_id in ids for a in state['allocations']))]
        else:
            raise AppException('查询类型不正确', 422)
        totals = {key: sum((b[key] for b in (items if mode=='students' else bills)), ZERO) for key in ('initial_due', 'initial_paid', 'initial_arrears', 'initial_work_study', 'new_paid', 'paid', 'arrears', 'work_study', 'ordinary_arrears')}
        if mode == 'receipts':
            term_bills = {b.id for b in state['bills'] if not term_id or b.term_id == term_id}
            receipt_ids = {r['id'] for r in items}
            bill_terms={b.id:b.term_id for b in state['bills']}
            for row in items:
                row['allocated_terms']=[dict(id=t.id,name=t.term_name) for t in sorted(state['terms'],key=lambda t:t.start_date) if t.id in {bill_terms[a['bill_id']] for a in row['allocations']}]
                links=[a for a in row['allocations'] if a['bill_id'] in term_bills]
                row['allocated_to_term']=sum((a['amount'] for a in links),ZERO)
                row['ordinary_to_term']=sum((a['ordinary'] for a in links),ZERO)
                row['work_study_to_term']=sum((a['work_study'] for a in links),ZERO)
            totals = dict(amount=sum((r['amount'] for r in items), ZERO), unallocated=sum((r['unallocated'] for r in items), ZERO),
                allocated=sum((r['allocated_to_term'] for r in items),ZERO),ordinary_allocated=sum((r['ordinary_to_term'] for r in items),ZERO),
                work_study_allocated=sum((r['work_study_to_term'] for r in items),ZERO),receipt_count=len(items),cross_term_count=sum(len(r['allocated_terms'])>1 for r in items))
        return dict(rows=items[(page - 1) * page_size:page * page_size], total=len(items), totals=totals)

async def batches(user):
    org = organization(user)
    async with get_session_context() as session:
        all_batches = await repo.rows(session, Batch, org, include_deleted=True)
        all_bills = await repo.rows(session, Bill, org, include_deleted=True)
        all_receipts = await repo.rows(session, Receipt, org, include_deleted=True)
        terms = await repo.terms(session, org)
        return [dict(id=b.id, kind=b.kind_key, file_name=b.file_name_snapshot, term_name=next((t.term_name for t in terms if t.id == b.term_id), ''), count=len({x.student_id for x in all_bills if x.batch_id == b.id}) if b.kind_key == 'bill' else sum((x.batch_id == b.id for x in all_receipts)), created_at=b.created_at, is_withdrawn=b.status_code == "voided") for b in sorted(all_batches, key=lambda b: b.created_at, reverse=True)]

async def withdraw(user, batch_id):
    org = organization(user, True)
    async with get_session_context() as session:
        await repo.lock(session, org)
        state = await repo.state(session, org)
        before=audit.snapshot(state,{p.id for p in state['students']})
        found = await repo.rows(session, Batch, org, id=batch_id)
        if not found:
            raise AppException('批次不存在或已撤回', 404)
        batch = found[0]
        if batch.kind_key == 'bill':
            bills = [b for b in state['bills'] if b.batch_id == batch.id]
            ids = {b.id for b in bills}
            await release_bill_balances(session,state,ids,user)
            objects = bills
        else:
            receipts = [r for r in state['receipts'] if r.batch_id == batch.id]
            ids = {r.id for r in receipts}
            objects = receipts + [a for a in state['allocations'] if a.receipt_id in ids]
        for obj in [batch, *objects]:
            remove(obj, user)
        await repo.save_all(session, [batch, *objects])
        affected={b.student_id for b in bills} if batch.kind_key=='bill' else {r.student_id for r in receipts}
        await record_changes(session,user,org,before,affected,'update','撤回账单导入批次' if batch.kind_key=='bill' else '撤回收款导入批次')
        await session.commit()

async def save_bill(user, body):
    org = organization(user, True)
    validate_statistics_date(body.cutoff_date)
    values = validate_opening(body.due, body.paid, body.arrears, body.work_study)
    async with get_session_context() as session:
        await repo.lock(session, org)
        state = await repo.state(session, org)
        before=audit.snapshot(state,{p.id for p in state['students']})
        term = term_for(state, body.term_id)
        if body.id:
            old = next((b for b in state['bills'] if b.id == body.id), None)
            if old is None:
                raise AppException('账单不存在', 404)
            if old.version_no != body.version_no:
                raise AppException('账单已被修改，请刷新后重试', 409)
            if old.term_id != body.term_id:
                raise AppException('修改账单不能改变所属学期', 422)
            person = next((p for p in state['students'] if p.id == old.student_id))
            if any(a.bill_id==old.id and a.trigger_key!='balance_apply' for a in state['allocations']):
                raise AppException('账单已有新增收款，不能修改初始金额；请先删除对应收款或撤回收款批次',409)
        else:
            ident, masked = identity(body.identity_no)
            person = next((p for p in state['students'] if p.identity_no_hash == ident), None)
            if person and person.name_snapshot != body.name:
                raise AppException('证件对应姓名不一致，请核对', 422)
            if person and any((b.student_id == person.id and b.term_id == term.id for b in state['bills'])):
                raise AppException('该学生本学期已有账单', 409)
            if not body.name.strip():
                raise AppException('请填写姓名', 422)
            if not person:
                person = await repo.add(session, Student(org_id=org, name_snapshot=body.name, identity_no_hash=ident, identity_no_masked=masked, **stamp(user)))
            old = None
        if old:
            await release_bill_balances(session,state,{old.id},user)
            state['bills']=[b for b in state['bills'] if b.id!=old.id]
            remove(old, user)
            await repo.add(session, old)
        obj = Bill(org_id=org, student_id=person.id, term_id=term.id, period_start_snapshot=term.start_date, batch_id=old.batch_id if old else None, cutoff_date=body.cutoff_date, initial_due_amount=values[0], initial_paid_amount=values[1], initial_arrears_amount=values[2], initial_work_study_amount=values[3], class_name_snapshot=body.class_name, source_snapshot={**(old.source_snapshot if old else {}), '专业': body.major, '已交学费金额':body.display_paid if body.display_paid is not None else (old.source_snapshot.get('已交学费金额','') if old else ''), '减免金额':body.display_waiver if body.display_waiver is not None else (old.source_snapshot.get('减免金额','') if old else ''), '备注1': body.remark}, version_no=old.version_no + 1 if old else 1, **stamp(user))
        await repo.add(session, obj)
        state['bills'].append(obj)
        balance_applied=await apply_available_balances(session,state,{person.id},user)
        await record_changes(session,user,org,before,{person.id},'update' if old else 'create','手动修改学期账单' if old else '手动新增学期账单')
        await session.commit()
        return dict(id=obj.id,balance_applied=balance_applied)

async def delete_bill(user, bill_id, version):
    org = organization(user, True)
    async with get_session_context() as session:
        await repo.lock(session, org)
        found = await repo.rows(session, Bill, org, id=bill_id)
        if not found:
            raise AppException('账单不存在', 404)
        b = found[0]
        if b.version_no != version:
            raise AppException('账单已修改，请刷新', 409)
        state=await repo.state(session,org)
        before=audit.snapshot(state,{b.student_id})
        await release_bill_balances(session,state,{b.id},user)
        remove(b, user)
        await repo.add(session, b)
        await record_changes(session,user,org,before,{b.student_id},'delete','手动删除学期账单')
        await session.commit()


async def record_changes(session,user,org,before,student_ids,action,operation):
    state=await repo.state(session,org)
    after=audit.snapshot(state,student_ids)
    audit.append(session,user,org,before,after,state,student_ids,action,operation)

async def operation_logs(user,student_id=None,actor=None,page=1,page_size=20):
    org=organization(user)
    async with get_session_context() as session:
        if student_id and not await repo.rows(session,Student,org,id=student_id):raise AppException('学生台账不存在或无权查看',404)
        return await audit.query(session,user,org,student_id,actor,page,page_size)

async def release_receipt(session,state,receipt,user):
    links=[a for a in state['allocations'] if a.receipt_id==receipt.id]
    for a in links:remove(a,user);await repo.add(session,a)
    state['allocations']=[a for a in state['allocations'] if a.receipt_id!=receipt.id]

async def save_receipt(user,body):
    from .fee_ledger_rules import amount
    org=organization(user,True);value=amount(body.amount)
    if not body.pay_method.strip():raise AppException('请填写收款方式',422)
    if value<=ZERO:raise AppException('收款金额必须大于零',422)
    async with get_session_context() as session:
        await repo.lock(session,org);state=await repo.state(session,org)
        person=next((p for p in state['students'] if p.id==body.student_id),None)
        if not person or not any(b.student_id==person.id for b in state['bills']):raise AppException('请先建立该学生的学期账单',422)
        old=next((r for r in state['receipts'] if r.id==body.id),None) if body.id else None
        if body.id and old is None:raise AppException('收款不存在或已撤销',404)
        if old and old.student_id!=body.student_id:raise AppException('更正收款不能更换学生，请撤销原收款后重新登记',422)
        if old and old.version_no!=body.version_no:raise AppException('收款已修改，请刷新后重试',409)
        conflicts=[b for b in state['bills'] if b.student_id==person.id and body.received_date<b.cutoff_date]
        if conflicts:raise AppException(f"收款日期早于已缴金额统计日期 {max(b.cutoff_date for b in conflicts)}，请核对是否已包含在初始已缴",422)
        from .fee_ledger_excel import document_no
        no=document_no(body.source_no) or None
        batch=next(iter(await repo.rows(session,Batch,org,id=old.batch_id)),None) if old else None
        kind='finance' if batch and batch.kind_key=='finance' else 'cash'
        if not no:raise AppException('请填写单据编号',422)
        key=fingerprint(dict(identity_hash=person.identity_no_hash,source_no=no,received_date=body.received_date,amount=value),kind)
        if any(r.id!=body.id and ((kind=='finance' and r.source_no==no) or (kind=='cash' and r.source_no==no)) for r in state['receipts']):raise AppException('缴费单号重复' if kind=='finance' else '该单据编号已经存在',409)
        before=audit.snapshot(state,{person.id})
        if old:
            await release_receipt(session,state,old,user);receipt=old;receipt.version_no+=1
        else:
            batch=await repo.add(session,Batch(org_id=org,kind_key='manual_receipt',file_digest=hashlib.sha256(str(uuid4()).encode()).hexdigest(),file_name_snapshot='手工登记收款',**stamp(user)))
            receipt=Receipt(org_id=org,student_id=person.id,batch_id=batch.id,**stamp(user));state['receipts'].append(receipt)
        receipt.amount=value;receipt.unallocated_amount=value;receipt.received_date=body.received_date;receipt.source_no=no;receipt.fingerprint=key
        receipt.pay_method_name_snapshot=body.pay_method;receipt.bank_name_snapshot=body.bank_name;receipt.remark=body.remark
        receipt.updated_by=user.user_id;receipt.updated_at=utc_now();await repo.add(session,receipt)
        await allocate_receipt(session,receipt,state,user)
        await apply_available_balances(session,state,{person.id},user)
        await record_changes(session,user,org,before,{person.id},'update' if old else 'create','手动修改收款并重新分配' if old else '手动新增收款')
        await session.commit();return dict(id=receipt.id,version_no=receipt.version_no)

async def delete_receipt(user,receipt_id,version):
    org=organization(user,True)
    async with get_session_context() as session:
        await repo.lock(session,org);state=await repo.state(session,org)
        receipt=next((r for r in state['receipts'] if r.id==receipt_id),None)
        if not receipt:raise AppException('收款不存在或已撤销',404)
        if receipt.version_no!=version:raise AppException('收款已修改，请刷新后重试',409)
        before=audit.snapshot(state,{receipt.student_id})
        await release_receipt(session,state,receipt,user)
        remove(receipt,user);await repo.add(session,receipt)
        state['receipts']=[r for r in state['receipts'] if r.id!=receipt.id]
        batch=next((b for b in await repo.rows(session,Batch,org,id=receipt.batch_id)),None)
        if batch and batch.kind_key=='manual_receipt':remove(batch,user);await repo.add(session,batch)
        await apply_available_balances(session,state,{receipt.student_id},user)
        await record_changes(session,user,org,before,{receipt.student_id},'delete','手动删除收款并冲回分配')
        await session.commit()


async def statistics(user,term_id=None,dimension='class',grade_key='',class_id=None,class_key='',owing_only=False,keyword='',page=1,page_size=20):
    from . import fee_ledger_statistics as stats
    org=organization(user)
    async with get_session_context() as session:
        state=await repo.state(session,org)
        if term_id:term_for(state,term_id)
        profiles=await repo.profile_data(session,org,local_now().date())
        years=await repo.academic_years(session,org)
        year,label=stats.reference_year(state,years,term_id,local_now().date())
        items=stats.students(state,profiles,year,term_id)
        items=[i for i in items if (not grade_key or i['grade_key']==grade_key)
            and (not class_id or i['class_id']==class_id) and (not class_key or i['class_key']==class_key)
            and (not owing_only or i['is_owing']) and (not keyword or keyword in i['name'] or keyword in i['identity_masked'])]
        rows=sorted(items,key=lambda i:(stats.GRADE_ORDER.get(i['grade_key'],9),i['class_name'],i['name'],str(i['student_id']))) if dimension=='student' else stats.groups(items,dimension)
        return dict(rows=rows[(page-1)*page_size:page*page_size],total=len(rows),summary=stats.summary(items),
            grades=stats.groups(items,'grade'),reference_year=label)
