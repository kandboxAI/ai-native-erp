"""报销读取契约：本人、授权科室范围或工作流候选人；不依赖角色名。"""
from decimal import Decimal
from sqlalchemy import func, or_, and_, false
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, alive_condition
from app.modules.user_profile.models import SysUser
from app.modules.department.models import SysDepartment
from app.modules.workflow.models import WfInstance, WfTask, WfTaskCandidate
from .reimbursement_models import FinReimbursement as Claim, FinReimbursementPayment as Payment

REVIEW_PERMISSIONS = ('finance_reimbursement:review', 'finance_reimbursement:final_review', 'finance_reimbursement:leader_review')
PAYMENT_TODO = 'finance_reimbursement.payment'


def unpaid_amount_query():
    return select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.reimbursement_id == Claim.id, alive_condition(Payment)).scalar_subquery()


def payment_sources(user):
    if not {'finance_reimbursement:pay', 'finance_reimbursement:list'} <= set(user.permissions):
        return select(Claim.id).where(false())
    return select(Claim.id).where(*scoped_conditions(Claim, user, 'finance_reimbursement:pay'),
        Claim.status_code == 'approved', unpaid_amount_query() < Claim.amount)


async def payment_todo_rows(session, user):
    from app.modules.todo.lifecycle_service import pending_source_ids
    return list((await session.exec(select(Claim).where(
        *scoped_conditions(Claim, user, 'finance_reimbursement:pay'),
        or_(Claim.id.in_(payment_sources(user)), Claim.id.in_(pending_source_ids((PAYMENT_TODO,))))
    ).order_by(Claim.id).with_for_update())).all())


def read_condition(user):
    access = [Claim.applicant_user_id == user.user_id]
    for key in ('finance_reimbursement:view_all', 'finance_reimbursement:pay', *REVIEW_PERMISSIONS):
        if key in user.permissions:
            access.append(and_(*scoped_conditions(Claim, user, key)))
    return and_(alive_condition(Claim), or_(*access))


async def get(session, identity, user=None, lock=False):
    q = select(Claim).where(Claim.id == identity, read_condition(user) if user else alive_condition(Claim))
    if lock:
        q = q.with_for_update()
    return (await session.exec(q)).one_or_none()


async def page(session, user, keyword, status_code, payment_status, page, page_size, year=None, only_mine=False, only_pending_review=False):
    paid = select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.reimbursement_id == Claim.id, alive_condition(Payment)).scalar_subquery()
    q = select(Claim, paid.label('paid_amount')).where(read_condition(user))
    if only_mine:
        q = q.where(Claim.applicant_user_id == user.user_id)
    if only_pending_review:
        keys = [key for key in REVIEW_PERMISSIONS if key in user.permissions]
        if 'workflow_task:complete' not in user.permissions or not keys:
            q = q.where(false())
        else:
            pending_instances = select(WfTask.instance_id).join(WfTaskCandidate, WfTaskCandidate.task_id == WfTask.id).where(
                WfTaskCandidate.user_id == user.user_id, WfTask.status_code == 'pending',
                WfTask.assignee_type_code == 'permission', WfTask.assignee_value.in_(keys))
            q = q.where(Claim.status_code == 'pending', Claim.wf_instance_id.in_(pending_instances), Claim.applicant_user_id != user.user_id)
    if keyword:
        q = q.where(or_(Claim.title.contains(keyword, autoescape=True), Claim.applicant_name_snapshot.contains(keyword, autoescape=True), Claim.department_name_snapshot.contains(keyword, autoescape=True)))
    if status_code:
        q = q.where(Claim.status_code == status_code)
    if payment_status == 'unpaid': q = q.where(Claim.status_code == 'approved', paid == 0)
    elif payment_status == 'partial': q = q.where(paid > 0, paid < Claim.amount)
    elif payment_status == 'paid': q = q.where(paid >= Claim.amount)
    elif payment_status == 'has_payment': q = q.where(paid > 0)
    elif payment_status == 'outstanding': q = q.where(Claim.status_code == 'approved', paid < Claim.amount)
    if year:
        from datetime import date
        q = q.where(Claim.id.in_(select(Payment.reimbursement_id).where(Payment.paid_date >= date(year, 1, 1), Payment.paid_date < date(year+1, 1, 1), alive_condition(Payment))))
    total = (await session.exec(select(func.count()).select_from(q.subquery()))).one()
    rows = (await session.exec(q.order_by(Claim.created_at.desc(), Claim.id.desc()).offset((page-1)*page_size).limit(page_size))).all()
    return rows, total


async def applicant(session, user_id):
    row = (await session.exec(select(SysUser).where(SysUser.id == user_id, alive_condition(SysUser), SysUser.is_active.is_(True)))).one_or_none()
    department = await session.get(SysDepartment, row.department_id) if row and row.department_id else None
    return row, department


async def payments(session, identity):
    return list((await session.exec(select(Payment).where(Payment.reimbursement_id == identity, alive_condition(Payment)).order_by(Payment.created_at, Payment.id))).all())


async def request_payment(session, request_no):
    return (await session.exec(select(Payment).where(Payment.request_no == str(request_no)))).one_or_none()


async def payable(session, identity, user):
    return (await session.exec(select(Claim.id).where(Claim.id == identity,
        *scoped_conditions(Claim, user, 'finance_reimbursement:pay')))).first() is not None


async def active_tasks(session, row, user):
    # 仅查询本单当前实例的候选人契约，具体办理仍由工作流公开服务复核。
    return list((await session.exec(select(WfTask).join(WfTaskCandidate, WfTaskCandidate.task_id == WfTask.id).where(
        WfTask.instance_id == row.wf_instance_id, WfTask.status_code == 'pending', WfTaskCandidate.user_id == user.user_id))).all())


async def reviewable_tasks(session, row, user):
    result = []
    for task in await active_tasks(session, row, user):
        keys = (task.assignee_value,) if task.assignee_type_code == 'permission' else REVIEW_PERMISSIONS
        for key in keys:
            if key not in user.permissions or key not in REVIEW_PERMISSIONS:
                continue
            if (await session.exec(select(Claim.id).where(Claim.id == row.id, *scoped_conditions(Claim, user, key)))).first():
                result.append(task)
                break
    return result


async def instances(session, identity):
    return list((await session.exec(select(WfInstance).where(WfInstance.business_type_code == 'finance_reimbursement',
        WfInstance.business_id == identity).order_by(WfInstance.started_at, WfInstance.id))).all())


async def dashboard_data(session, user):
    # 经营看板公开读取契约：采用看板权限的组织范围，只读取正式报销及实际付款。
    conditions = scoped_conditions(Claim, user, 'finance_demo:list')
    claims = list((await session.exec(select(Claim).where(*conditions))).all())
    payments_ = list((await session.exec(select(Payment).join(Claim, Claim.id == Payment.reimbursement_id).where(*conditions, alive_condition(Payment), Claim.status_code == 'approved'))).all())
    return claims, payments_
