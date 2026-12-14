"""独立学费台账持久化；所有查询带组织，不读取原AR资金表。"""
from sqlalchemy import text
from sqlmodel import select
from .models import EduTerm
from .fee_ledger_models import EduFeeLedgerStudent as Student, EduFeeLedgerBill as Bill, EduFeeLedgerReceipt as Receipt, EduFeeLedgerAllocation as Allocation, EduFeeLedgerBatch as Batch

async def rows(session, model, org, include_deleted=False, **filters):
    q = select(model).where(model.org_id == org)
    if not include_deleted:
        q = q.where(model.deleted_at.is_(None))
        if hasattr(model,"status_code"):q=q.where(model.status_code=="active")
        if hasattr(model,"reversed_at"):q=q.where(model.reversed_at.is_(None))
    for k, v in filters.items():
        q = q.where(getattr(model, k).in_(v) if isinstance(v, (set, list, tuple)) else getattr(model, k) == v)
    return list((await session.exec(q)).all())

async def terms(session, org):
    return list((await session.exec(select(EduTerm).where(EduTerm.org_id == org, EduTerm.deleted_at.is_(None)).order_by(EduTerm.start_date.desc()))).all())

async def lock(session, org):
    if session.get_bind().dialect.name == 'postgresql':
        await session.exec(text('SELECT pg_advisory_xact_lock(hashtextextended(:key,0))').bindparams(key=f'fee-ledger:{org}'))

async def add(session, obj):
    session.add(obj)
    await session.flush()
    return obj

async def save_all(session, items):
    session.add_all(items)
    await session.flush()

async def state(session, org):
    return dict(students=await rows(session, Student, org), bills=await rows(session, Bill, org), receipts=await rows(session, Receipt, org), allocations=await rows(session, Allocation, org), terms=await terms(session, org))


async def profile_data(session, org, on_date):
    """财务已授权组织的学生只读匹配：证件仅在内部转摘要，不返回明文或人员档案。"""
    from collections import defaultdict
    from sqlalchemy import or_
    from app.modules.masterdata.identity import active_id_cards
    from app.core.exceptions import AppException
    from .fee_ledger_excel import identity
    from .models import EduStudent, EduRegistration, EduClassMember, EduClass, EduMajor
    students = (await session.exec(select(EduStudent.id, EduStudent.party_id).where(
        EduStudent.org_id == org, EduStudent.deleted_at.is_(None)))).all()
    classes = (await session.exec(select(EduClass).where(EduClass.org_id == org,
        EduClass.deleted_at.is_(None)).order_by(EduClass.class_name, EduClass.id))).all()
    majors = (await session.exec(select(EduMajor).where(EduMajor.org_id == org,
        EduMajor.deleted_at.is_(None)).order_by(EduMajor.major_name, EduMajor.id))).all()
    class_cohorts={c.id:c.cohort for c in classes}
    class_map = {c.id:c.class_name for c in classes}; major_map = {m.id:m.major_name for m in majors}
    by_party = {party:sid for sid,party in students}; candidates = defaultdict(set)
    if by_party:
        for party, number in await active_id_cards(session, list(by_party)):
            try: digest,_ = identity(number)
            except AppException: continue
            candidates[digest].add(by_party[party])
    ids = {sid for values in candidates.values() if len(values)==1 for sid in values}
    memberships = (await session.exec(select(EduClassMember.student_id, EduClassMember.class_id).where(
        EduClassMember.org_id==org, EduClassMember.student_id.in_(ids),
        EduClassMember.valid_from<=on_date, or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to>on_date)))).all() if ids else []
    registrations = (await session.exec(select(EduRegistration.student_id, EduRegistration.major_id).where(
        EduRegistration.org_id==org, EduRegistration.student_id.in_(ids), EduRegistration.deleted_at.is_(None),
        EduRegistration.valid_from<=on_date, or_(EduRegistration.valid_to.is_(None), EduRegistration.valid_to>on_date)))).all() if ids else []
    student_classes=defaultdict(set); student_majors=defaultdict(set)
    for sid,cid in memberships:
        if cid in class_map: student_classes[sid].add(cid)
    for sid,mid in registrations:
        if mid in major_map: student_majors[sid].add(mid)
    profiles={}
    for digest, matches in candidates.items():
        if len(matches)!=1: continue
        sid=next(iter(matches)); cs=student_classes[sid]; ms=student_majors[sid]
        cid=next(iter(cs)) if len(cs)==1 else None; mid=next(iter(ms)) if len(ms)==1 else None
        profiles[digest]=dict(matched_student_id=sid,class_id=cid,class_name=class_map.get(cid),cohort=class_cohorts.get(cid),major_id=mid,major_name=major_map.get(mid))
    return dict(profiles=profiles,classes=[dict(id=c.id,name=c.class_name,cohort=c.cohort) for c in classes],majors=[dict(id=m.id,name=m.major_name) for m in majors])


async def academic_years(session,org):
    from .models import EduAcademicYear
    return list((await session.exec(select(EduAcademicYear).where(EduAcademicYear.org_id==org,
        EduAcademicYear.deleted_at.is_(None)).order_by(EduAcademicYear.start_date.desc()))).all())
