"""招生申请/入学的收费只读契约；调用方已授权申请，核验招生本身登记，不读取财务。"""
from collections import defaultdict
from app.modules.masterdata.identity import active_id_cards, normalize_id_card
from . import ledger_repository as repo
from .ledger_service import ZERO


async def payment_statuses(session, applications, *, lock=False, settlement=False):
    applications = list(applications)
    if not applications:
        return {}
    keys = await repo.application_years(session, applications)
    by_id = {ident:(org,party,year) for ident,party,org,year in keys}
    if lock:
        for _,party,year in sorted(set(by_id.values()),key=lambda key:(str(key[2]),str(key[1]))):
            await repo.lock(session,f'{year}:{party}')
    ledgers = await repo.matched_ledgers(session, set(by_id.values()))
    ledger_by_key = {(r.org_id,r.party_id,r.academic_year_id):r for r in ledgers}
    cards = defaultdict(list)
    for party,number in await active_id_cards(session,{a.party_id for a in applications}):
        cards[party].append(number)
    results = {}
    for application in applications:
        values = cards[application.party_id]
        number = normalize_id_card(values[0]) if len(values)==1 else None
        ledger = ledger_by_key.get(by_id.get(application.id))
        result = dict(confirmed=False, registered=ledger is not None,
            identity_no_masked=f'{number[:3]}***********{number[-4:]}' if number else None,
            problem='请先补齐有效身份证号')
        results[application.id] = result
        if not number:
            if len(values)>1: result['problem']='存在多条有效身份证记录，请先核对人员资料'
            continue
        if ledger is None:
            result['problem'] = '尚未登记本学年的招生收费，请到招生核算登记'
            continue
        if ledger.tuition_due_amount <= ZERO:
            result['problem'] = '应收学费必须大于0，请先到招生核算填写应收学费'
            continue
        total = ledger.tuition_paid_amount+ledger.voucher_amount+ledger.policy_waiver_amount+ledger.teacher_offset_amount
        result['confirmed'] = total >= ledger.tuition_due_amount
        result['problem'] = None if result['confirmed'] else '招生登记的学费尚未缴清'
        if settlement and result['confirmed']:
            result['settlement_on'] = ledger.updated_at.date()
    return results


async def attach_enrollment(session, *, application, student, actor_id):
    """入学事务内由人员关联学生身份，不重建或搬迁收款。"""
    await repo.attach_student(session,application=application,student=student,actor_id=actor_id)
