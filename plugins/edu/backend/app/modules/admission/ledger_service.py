"""招生年度台账业务编排；金额不回写财务，不把历史佣金当作已付。"""
from decimal import Decimal
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.db.models import utc_now
from . import ledger_repository as repo
from .ledger_models import AdmStudentLedger
from .ledger_fields import FIELDS

ZERO = Decimal('0.00')
MONEY_FIELDS = ('tuition_standard_amount','voucher_amount','policy_waiver_amount','teacher_offset_amount',
    'recruitment_base_amount','recruitment_deduction_amount','homeroom_fee_amount','teacher_fee_deduction_amount')
TOTAL_FIELDS = (*MONEY_FIELDS, 'tuition_due_amount','waiver_total_amount','tuition_paid_amount','tuition_arrears_amount','uniform_paid_amount',
    'recruitment_fee_amount','actual_total_fee_amount','recruitment_paid_amount')


async def display_dictionaries(session):
    from app.modules.dictionary.service import service as dictionaries
    entries = await dictionaries.options_in_session(session, ['edu_student_status', 'md_gender'], include_inactive=True)
    result = {key: [dict(value=row['item_code'], label=row['item_name']) for row in rows]
        for key, rows in entries.items()}
    result.setdefault('edu_student_status', []).append(dict(value='applicant', label='未入学'))
    return result


async def options(session, user):
    data = await repo.options(session, user)
    data['dictionaries'] = await display_dictionaries(session)
    data['fields'] = FIELDS
    return data


RECORDED_FIELDS = ('tuition_paid_amount', 'uniform_paid_amount')


def tuition_due(standard, cycle):
    """按期收一倍学费标准，按年收两倍。"""
    return standard * (2 if cycle == 'year' else 1)


def fee_amounts(base, offset, homeroom, extra, policy):
    """招生老师费用为基数；实付扣招生老师抵扣；总费用为基数、班主任补贴与再抵扣之和。"""
    recruiter_paid = base - offset
    total = base + homeroom + extra
    return total, total - policy, recruiter_paid


def item(source):
    student, ledger = source['subject'], source['ledger']
    values = {key: getattr(ledger, key) if ledger else ZERO for key in MONEY_FIELDS}
    paid = {key: getattr(ledger, key) if ledger else ZERO for key in RECORDED_FIELDS}
    cycle = ledger.billing_cycle_code if ledger else 'term'
    due = tuition_due(values['tuition_standard_amount'], cycle)
    total, actual_total, recruiter_paid = fee_amounts(
        values['recruitment_base_amount'], values['teacher_offset_amount'], values['homeroom_fee_amount'],
        values['teacher_fee_deduction_amount'], values['recruitment_deduction_amount'])
    return dict(id=str(ledger.id) if ledger else None, student_id=str(student.id) if student.id else None, party_id=str(student.party_id), application_id=str(source['application_id']) if source['application_id'] else None, org_id=str(student.org_id),
        student_no=student.student_no or (ledger.student_no_snapshot if ledger else ''),
        student_name=ledger.student_name_snapshot if ledger else source['name'], gender_code=source['gender_code'],
        student_status_code=student.status_code, class_id=str(source['class_id']) if source['class_id'] else None,
        class_name=source['class_name'], major_name=source['major_name'],
        teacher_id=str(source['teacher_id']) if source['teacher_id'] else None, teacher_name=source['teacher_name'],
        billing_cycle_code=ledger.billing_cycle_code if ledger else 'term',
        remark=ledger.remark if ledger else None, version_no=ledger.version_no if ledger else 0,
        updated_at=ledger.updated_at if ledger else None, **values,
        tuition_paid_amount=paid['tuition_paid_amount'], uniform_paid_amount=paid['uniform_paid_amount'],
        tuition_due_amount=due,
        tuition_arrears_amount=due-values['voucher_amount']-values['policy_waiver_amount']-values['teacher_offset_amount']-paid['tuition_paid_amount'],
        waiver_total_amount=values['voucher_amount']+values['policy_waiver_amount']+values['teacher_offset_amount'],
        recruitment_fee_amount=total, actual_total_fee_amount=actual_total, recruitment_paid_amount=recruiter_paid)


async def listing(session, user, query, *, export=False):
    await repo.snapshot(session)
    academic_year = await repo.year(session, query.academic_year_id, user, repo.LIST)
    sources = await repo.candidates(session, user, academic_year, repo.LIST, query)
    if export:
        allowed = {s['subject'].party_id for s in await repo.candidates(session, user, academic_year, repo.EXPORT, query)}
        sources = [s for s in sources if s['subject'].party_id in allowed]
    rows = [item(s) for s in sources]
    if query.owing_only:
        rows = [r for r in rows if r['tuition_arrears_amount'] is not None and r['tuition_arrears_amount'] > 0]
    for index, row in enumerate(rows, 1):
        row['row_no'] = index
    summary = {key: sum((r[key] for r in rows if r[key] is not None), ZERO) for key in TOTAL_FIELDS}
    summary.update(student_count=len(rows), unregistered_count=sum(r['id'] is None for r in rows))
    offset = (query.page-1)*query.page_size
    result = dict(items=rows if export else rows[offset:offset+query.page_size], total=len(rows), summary=summary,
        academic_year_id=str(academic_year.id), academic_year_name=academic_year.academic_year_no)
    return result


def version(row, expected):
    if (row.version_no if row else 0) != expected:
        raise AppException("核算数据已被修改，请刷新后重试", 409)


def audit(row, user):
    row.version_no += 1
    row.updated_at, row.updated_by = utc_now(), user.user_id


async def save(session, user, body):
    academic_year = await repo.year(session, body.academic_year_id, user, repo.SAVE)
    source = await repo.require_candidate(session, user, academic_year, body.student_id, repo.SAVE, party_id=body.party_id)
    await repo.lock(session, f'{body.academic_year_id}:{source["subject"].party_id}')
    source = await repo.require_candidate(session, user, academic_year, body.student_id, repo.SAVE, party_id=body.party_id)
    ledger = source['ledger']
    if ledger is not None:
        await repo.refresh(session, ledger)
    version(ledger, body.expected_version)
    if body.teacher_id:
        await repo.require_teacher(session, body.teacher_id, academic_year.org_id, user, repo.SAVE)
    elif not repo.manages(user, repo.SAVE):
        raise AppException("当前账号不能清除招生老师归属", 403)
    if ledger is None:
        ledger = AdmStudentLedger(org_id=source['subject'].org_id, party_id=source['subject'].party_id, student_id=source['subject'].id, application_id=source['application_id'],
            academic_year_id=body.academic_year_id, class_id=source['class_id'],
            student_name_snapshot=source['name'], student_no_snapshot=source['subject'].student_no,
            class_name_snapshot=source['class_name'], major_name_snapshot=source['major_name'],
            created_by=user.user_id, updated_by=user.user_id)
    else:
        audit(ledger, user)
    for key, value in body.model_dump(exclude={'academic_year_id','student_id','party_id','expected_version'}, exclude_unset=True).items():
        setattr(ledger, key, value)
    total, _, recruiter_paid = fee_amounts(
        ledger.recruitment_base_amount, ledger.teacher_offset_amount, ledger.homeroom_fee_amount,
        ledger.teacher_fee_deduction_amount, ledger.recruitment_deduction_amount)
    ledger.tuition_due_amount = tuition_due(ledger.tuition_standard_amount, ledger.billing_cycle_code)
    ledger.recruitment_fee_amount, ledger.recruitment_paid_amount = total, recruiter_paid
    await repo.persist(session, ledger)
    from .application_repository import release_registered_interest
    await release_registered_interest(session, org_id=ledger.org_id, party_id=ledger.party_id,
        academic_year_id=ledger.academic_year_id, actor_id=user.user_id)
    return dict(id=str(ledger.id), version_no=ledger.version_no)


async def run(method, user, *args, write=False, **kwargs):
    async with get_session_context() as session:
        result = await globals()[method](session, user, *args, **kwargs)
        if write:
            await session.commit()
        return result
