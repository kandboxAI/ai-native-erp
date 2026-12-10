"""工资导入持久化；工资查询必须带组织或本人账号条件。"""
from sqlalchemy import func
from sqlmodel import select
from .payslip_models import HrPayrollImport, HrPayrollImportColumn, HrPayrollSlip, HrPayrollSlipValue, HrPayrollImportSummary

async def rows(session, model, org_id=None, **filters):
    q = select(model).where(model.deleted_at.is_(None))
    if org_id is not None:
        q = q.where(model.org_id == org_id)
    for key, val in filters.items():
        q = q.where(getattr(model, key).in_(val) if isinstance(val, (list, set, tuple)) else getattr(model, key) == val)
    return list((await session.exec(q)).all())

async def batch(session, org_id, batch_id, lock=False):
    q = select(HrPayrollImport).where(HrPayrollImport.id == batch_id, HrPayrollImport.org_id == org_id, HrPayrollImport.deleted_at.is_(None))
    if lock:
        q = q.with_for_update()
    return (await session.exec(q)).first()

async def add(session, row):
    session.add(row)
    await session.flush()
    return row

async def add_all(session, values):
    session.add_all(values)
    await session.flush()

async def my_slips(session, user, month=None, batch_id=None, page=1, page_size=10):
    conditions = [HrPayrollSlip.user_id == user.user_id, HrPayrollSlip.sent_at.is_not(None), HrPayrollSlip.deleted_at.is_(None), HrPayrollImport.deleted_at.is_(None), HrPayrollImport.status_code == 'published']
    if month:
        conditions.append(HrPayrollImport.month == month)
    if batch_id:
        conditions.append(HrPayrollImport.id == batch_id)
    base = select(HrPayrollSlip, HrPayrollImport).join(HrPayrollImport, HrPayrollImport.id == HrPayrollSlip.import_id).where(*conditions)
    total = (await session.exec(select(func.count()).select_from(base.subquery()))).one()
    found = (await session.exec(base.order_by(HrPayrollImport.month.desc(), HrPayrollSlip.source_sheet_snapshot, HrPayrollSlip.id).offset((page - 1) * page_size).limit(page_size))).all()
    return (found, total)

async def own_slip(session, user, slip_id):
    return (await session.exec(select(HrPayrollSlip, HrPayrollImport).join(HrPayrollImport, HrPayrollImport.id == HrPayrollSlip.import_id).where(HrPayrollSlip.id == slip_id, HrPayrollSlip.user_id == user.user_id, HrPayrollSlip.sent_at.is_not(None), HrPayrollSlip.deleted_at.is_(None), HrPayrollImport.deleted_at.is_(None), HrPayrollImport.status_code == 'published'))).first()

async def lock_month(session, org_id, month):
    if session.get_bind().dialect.name == 'postgresql':
        from sqlalchemy import text
        await session.exec(text('SELECT pg_advisory_xact_lock(hashtextextended(:key,0))').bindparams(key=f'payroll:{org_id}:{month}'))


async def workload_teachers(session,org_id,keyword='',dispatch=None):
    from .models import EduTeacher
    from app.modules.masterdata.models import MdPerson
    q=select(EduTeacher,MdPerson.full_name).join(MdPerson,MdPerson.party_id==EduTeacher.party_id).where(
        EduTeacher.org_id==org_id,EduTeacher.deleted_at.is_(None),MdPerson.deleted_at.is_(None))
    if keyword:q=q.where((MdPerson.full_name.contains(keyword))|(EduTeacher.teacher_no.contains(keyword)))
    if dispatch is not None:q=q.where(EduTeacher.is_labor_dispatch==dispatch)
    return (await session.exec(q.order_by(EduTeacher.teacher_no,EduTeacher.id))).all()

async def workload_classes(session,org_id):
    from .models import EduClass
    return set((await session.exec(select(EduClass.id).where(EduClass.org_id==org_id,EduClass.deleted_at.is_(None)))).all())
