from uuid import UUID
from sqlalchemy import or_, func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession


async def issued_fee_lines(session, org_id, bill_ids):
    """仅本次已出账且仍需缴费的同组织学生账单，不读取其他历史欠费。"""
    from app.modules.ar.models import ArBill, ArBillLine, ArFeeItem
    from app.modules.masterdata.models import MdPerson
    from .fee_models import EduFeeBill
    from .models import EduStudent
    if not bill_ids:
        return []
    remaining = ArBillLine.amount_snapshot - ArBillLine.adjusted_amount - ArBillLine.paid_amount
    query = select(EduStudent.id, EduStudent.student_no, MdPerson.full_name, ArBill.id,
        ArBill.due_date, ArBillLine.fee_item_id, ArFeeItem.item_name, remaining).select_from(ArBill).join(
        EduFeeBill, EduFeeBill.bill_id == ArBill.id).join(EduStudent, EduStudent.id == EduFeeBill.student_id).outerjoin(
        MdPerson, (MdPerson.party_id == EduStudent.party_id) & MdPerson.deleted_at.is_(None)).join(
        ArBillLine, ArBillLine.bill_id == ArBill.id).join(ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id).where(
        ArBill.id.in_(bill_ids), ArBill.org_id == org_id, EduFeeBill.org_id == org_id,
        EduStudent.org_id == org_id, ArBillLine.org_id == org_id, ArFeeItem.org_id == org_id,
        EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True),
        ArBill.currency_code == 'CNY', ArBill.status_code.in_(['unpaid', 'partially_paid']), ArBill.balance_amount > 0, remaining > 0,
    ).order_by(EduStudent.id, ArBill.id, ArBillLine.line_no)
    return (await session.exec(query)).all()


async def issued_fee_recipient_ids(session, org_id, student_id, day):
    """明确学生ID及当前有效监护关系；不按同名、手机号或角色匹配。"""
    from app.modules.masterdata.models import MdPerson
    from .models import EduStudent, EduGuardian, EduStudentGuardian
    from .scope import _open
    own = (await session.exec(select(MdPerson.user_id).join(EduStudent, EduStudent.party_id == MdPerson.party_id).where(
        EduStudent.id == student_id, EduStudent.org_id == org_id, EduStudent.deleted_at.is_(None),
        EduStudent.is_active.is_(True), MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None)))).all()
    parents = (await session.exec(select(MdPerson.user_id).join(EduGuardian, EduGuardian.party_id == MdPerson.party_id).join(
        EduStudentGuardian, EduStudentGuardian.guardian_id == EduGuardian.id).join(
        EduStudent, EduStudent.party_id == EduStudentGuardian.student_party_id).where(
        EduStudent.id == student_id, EduStudent.org_id == org_id, EduStudentGuardian.org_id == org_id,
        EduGuardian.org_id == org_id, _open(EduStudentGuardian, day),
        EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True),
        EduGuardian.deleted_at.is_(None), MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None)))).all()
    return sorted(set(own) | set(parents), key=str)


async def issued_fee_head_teacher_ids(session, org_id, class_ids, day):
    from app.modules.masterdata.models import MdPerson
    from .models import EduClass, EduClassHeadTeacher, EduTeacher
    from .scope import _open
    if not class_ids:
        return []
    return (await session.exec(select(EduClassHeadTeacher.class_id, MdPerson.user_id).join(
        EduClass, EduClass.id == EduClassHeadTeacher.class_id).join(
        EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
        EduClassHeadTeacher.class_id.in_(class_ids), EduClassHeadTeacher.org_id == org_id,
        EduClass.org_id == org_id, EduTeacher.org_id == org_id, _open(EduClassHeadTeacher, day),
        EduClass.deleted_at.is_(None), EduClass.is_active.is_(True), EduTeacher.deleted_at.is_(None),
        EduTeacher.is_active.is_(True), MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None)))).all()

async def fee_reminder_user_ids(session: AsyncSession, student_ref: str, student_name: str) -> list[UUID]:
    """学生本人账号与监护人账号（按在校身份与监护关系，不按角色）。"""
    from app.modules.education.models import EduGuardian, EduStudent, EduStudentGuardian
    from app.modules.masterdata.models import MdPerson

    try:
        student_condition = EduStudent.id == UUID(str(student_ref))
    except ValueError:
        student_condition = MdPerson.full_name == student_name.strip()
    party_ids = (
        await session.exec(
            select(EduStudent.party_id)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
            .where(student_condition, EduStudent.deleted_at.is_(None))
        )
    ).all()
    if not party_ids:
        return []
    guardian_party_ids = select(EduGuardian.party_id).join(
        EduStudentGuardian, EduStudentGuardian.guardian_id == EduGuardian.id
    ).where(
        EduStudentGuardian.student_party_id.in_(party_ids),
        EduGuardian.deleted_at.is_(None),
        or_(EduStudentGuardian.valid_to.is_(None), EduStudentGuardian.valid_to > func.current_date()),
    )
    rows = (
        await session.exec(
            select(MdPerson.user_id).where(
                MdPerson.user_id.is_not(None),
                MdPerson.deleted_at.is_(None),
                or_(MdPerson.party_id.in_(party_ids), MdPerson.party_id.in_(guardian_party_ids)),
            )
        )
    ).all()
    return [row for row in rows if row]


from sqlmodel import select as scalar_select

async def issued_fee_lines(session, org_id, bill_ids, *, include_voided=False):
    """仅本次已出账且仍需缴费的同组织学生账单，不读取其他历史欠费。"""
    from app.modules.ar.models import ArBill, ArBillLine, ArFeeItem
    from app.modules.masterdata.models import MdPerson
    from .fee_models import EduFeeBill
    from .models import EduStudent
    if not bill_ids:
        return []
    remaining = ArBillLine.amount_snapshot - ArBillLine.adjusted_amount - ArBillLine.paid_amount
    query = scalar_select(EduStudent.id, EduStudent.student_no, MdPerson.full_name, ArBill.id,
        ArBill.due_date, ArBillLine.fee_item_id, ArFeeItem.item_name, remaining).select_from(ArBill).join(
        EduFeeBill, EduFeeBill.bill_id == ArBill.id).join(EduStudent, EduStudent.id == EduFeeBill.student_id).outerjoin(
        MdPerson, (MdPerson.party_id == EduStudent.party_id) & MdPerson.deleted_at.is_(None)).join(
        ArBillLine, ArBillLine.bill_id == ArBill.id).join(ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id).where(
        ArBill.id.in_(bill_ids), ArBill.org_id == org_id, EduFeeBill.org_id == org_id,
        EduStudent.org_id == org_id, ArBillLine.org_id == org_id, ArFeeItem.org_id == org_id,
        EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True),
        ArBill.currency_code == 'CNY', ArBill.status_code.in_(['unpaid', 'partially_paid', 'voided'] if include_voided else ['unpaid', 'partially_paid']), ArBill.balance_amount > 0, remaining > 0,
    ).order_by(EduStudent.id, ArBill.id, ArBillLine.line_no)
    return (await session.exec(query)).all()

async def issued_fee_recipient_ids(session, org_id, student_id, day):
    """明确学生ID及当前有效监护关系；不按同名、手机号或角色匹配。"""
    from app.modules.masterdata.models import MdPerson
    from .models import EduStudent, EduGuardian, EduStudentGuardian
    from .scope import _open
    own = (await session.exec(scalar_select(MdPerson.user_id).join(EduStudent, EduStudent.party_id == MdPerson.party_id).where(
        EduStudent.id == student_id, EduStudent.org_id == org_id, EduStudent.deleted_at.is_(None),
        EduStudent.is_active.is_(True), MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None)))).all()
    parents = (await session.exec(scalar_select(MdPerson.user_id).join(EduGuardian, EduGuardian.party_id == MdPerson.party_id).join(
        EduStudentGuardian, EduStudentGuardian.guardian_id == EduGuardian.id).join(
        EduStudent, EduStudent.party_id == EduStudentGuardian.student_party_id).where(
        EduStudent.id == student_id, EduStudent.org_id == org_id, EduStudentGuardian.org_id == org_id,
        EduGuardian.org_id == org_id, _open(EduStudentGuardian, day),
        EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True),
        EduGuardian.deleted_at.is_(None), MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None)))).all()
    return sorted(set(own) | set(parents), key=str)

async def issued_fee_head_teacher_ids(session, org_id, class_ids, day):
    from app.modules.masterdata.models import MdPerson
    from .models import EduClass, EduClassHeadTeacher, EduTeacher
    from .scope import _open
    if not class_ids:
        return []
    return (await session.exec(scalar_select(EduClassHeadTeacher.class_id, MdPerson.user_id).join(
        EduClass, EduClass.id == EduClassHeadTeacher.class_id).join(
        EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id).join(MdPerson, MdPerson.party_id == EduTeacher.party_id).where(
        EduClassHeadTeacher.class_id.in_(class_ids), EduClassHeadTeacher.org_id == org_id,
        EduClass.org_id == org_id, EduTeacher.org_id == org_id, _open(EduClassHeadTeacher, day),
        EduClass.deleted_at.is_(None), EduClass.is_active.is_(True), EduTeacher.deleted_at.is_(None),
        EduTeacher.is_active.is_(True), MdPerson.deleted_at.is_(None), MdPerson.user_id.is_not(None)))).all()
