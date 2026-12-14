"""待办读取契约：当前有效学生班级关系与班务日志范围交集。"""
from sqlmodel import select
from app.framework.datetime_local import local_now
from app.modules.education.models import EduStudent, EduClass, EduClassMember
from app.modules.education.scope import _open
from app.modules.masterdata.models import MdPerson
from .repository import class_query


def context_query(user, permission="class_log:list"):
    return (select(EduStudent, EduClass, MdPerson.full_name)
        .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
        .join(EduClass, EduClass.id == EduClassMember.class_id)
        .where(EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
            EduStudent.org_id == EduClass.org_id, EduClassMember.org_id == EduClass.org_id,
            _open(EduClassMember, local_now().date()),
            EduClass.id.in_(class_query(user, permission).with_only_columns(EduClass.id)))
        .order_by(EduClass.id))


def fee_student_ids(user):
    from app.modules.ar.models import ArBill, ArAccount
    from app.modules.education.fee_models import EduFeeBill
    from app.auth.scope_filters import scoped_conditions
    return select(EduFeeBill.student_id).join(ArBill, ArBill.id == EduFeeBill.bill_id).join(
        ArAccount, ArAccount.id == ArBill.account_id).where(
        EduFeeBill.org_id == ArBill.org_id, ArAccount.org_id == ArBill.org_id,
        ArAccount.deleted_at.is_(None), *scoped_conditions(ArBill, user, "education:fee:view"))


async def student_context(session, student_id, user, permission="class_log:list", *, is_fee=False, is_monthly=False):
    stmt = context_query(user, permission).where(EduStudent.id == student_id)
    if is_fee:
        stmt = stmt.where(EduStudent.id.in_(fee_student_ids(user)))
    if is_monthly:
        from .monthly_interview_repository import head_classes
        stmt = stmt.where(EduClass.id.in_(head_classes(user, local_now().date())),
                          EduClass.is_active.is_(True), EduStudent.is_active.is_(True))
    return (await session.exec(stmt)).first()


def source_ids(user, *, is_fee, is_monthly=False):
    if "class_log:list" not in user.permissions or (is_fee and "education:fee:view" not in user.permissions):
        return select(EduStudent.id).where(False)
    stmt = context_query(user).with_only_columns(EduStudent.id).order_by(None)
    if is_fee:
        stmt = stmt.where(EduStudent.id.in_(fee_student_ids(user)))
    if is_monthly:
        from .monthly_interview_repository import head_classes
        stmt = stmt.where(EduClass.id.in_(head_classes(user, local_now().date())),
                          EduClass.is_active.is_(True), EduStudent.is_active.is_(True))
    return stmt


async def has_outstanding_fees(session, student_id, user):
    return bool(await outstanding_bills(session, student_id, user))


async def outstanding_bills(session, student_id, user):
    """仅返回当前授权范围的有效欠费账单，金额用于待办摘要。"""
    from app.modules.ar.models import ArBill, ArAccount
    from app.modules.education.fee_models import EduFeeBill
    from app.auth.scope_filters import scoped_conditions
    stmt = select(ArBill).join(EduFeeBill, EduFeeBill.bill_id == ArBill.id).join(
        ArAccount, ArAccount.id == ArBill.account_id).where(
        EduFeeBill.student_id == student_id, EduFeeBill.org_id == ArBill.org_id,
        ArAccount.org_id == ArBill.org_id, ArAccount.deleted_at.is_(None), ArBill.balance_amount > 0,
        ArBill.status_code.not_in(["draft", "voided"]),
        *scoped_conditions(ArBill, user, "education:fee:view"),
    )
    return (await session.exec(stmt)).all()


async def link_log(session, todo, log_id, user_id=None):
    from .models import EduClassLogTodo
    session.add(EduClassLogTodo(org_id=todo.org_id, todo_id=todo.id, log_id=log_id,
        created_by=user_id, updated_by=user_id))
    await session.flush()


async def completed_log(session, todo, user):
    from .models import EduClassLog, EduClassLogTodo
    from .repository import query
    if "class_log:detail" not in user.permissions:
        return None
    return (await session.exec(query(user, "class_log:detail")
        .join(EduClassLogTodo, EduClassLogTodo.log_id == EduClassLog.id)
        .where(EduClassLogTodo.todo_id == todo.id, EduClassLogTodo.org_id == todo.org_id,
            EduClassLog.org_id == todo.org_id, EduClassLog.student_id == todo.source_id))).first()
