"""审批完成后的报销付款待办，由付款余额驱动生命周期。"""
from decimal import Decimal
from app.core.exceptions import AppException
from app.modules.todo import lifecycle_service as lifecycle
from app.modules.todo.registry import TodoType
from app.modules.todo.targets import authorized_web_target
from . import reimbursement_repository as repo


async def sync_payment_todo(session, row, actor_id=None):
    # 审批回调和付款动作均已持有报销单行锁，待办与业务在同一事务内变更。
    await session.flush()
    paid = sum((p.amount for p in await repo.payments(session, row.id)), Decimal('0'))
    remaining = row.amount - paid
    active = row.status_code == 'approved' and remaining > 0
    recipients = set()
    if active:
        for user_id, user in (await lifecycle.recipient_contexts(session)).items():
            if {'finance_reimbursement:pay', 'finance_reimbursement:list'} <= set(user.permissions) and await repo.payable(session, row.id, user):
                recipients.add(user_id)
    await lifecycle.sync_source(session, type_key=repo.PAYMENT_TODO, row=row, active=active, user_ids=recipients,
        title=f'报销待付款 · {row.title}',
        summary=f'{row.applicant_name_snapshot} · {row.department_name_snapshot or "未填写科室"} · 审批已通过，待付款 ¥{remaining:.2f}',
        completion_status='completed' if row.status_code == 'approved' else 'cancelled', actor_id=actor_id)


async def prepare(session, user):
    if not {'finance_reimbursement:pay', 'finance_reimbursement:list'} <= set(user.permissions): return
    if not await lifecycle.tables_available(session, repo.Claim.__tablename__, repo.Payment.__tablename__): return
    rows = await repo.payment_todo_rows(session, user)
    for row in rows:
        await sync_payment_todo(session, row)
    if rows: await session.commit()


async def sources(session, user):
    if not await lifecycle.tables_available(session, repo.Claim.__tablename__, repo.Payment.__tablename__):
        return lifecycle.empty_sources()
    return repo.payment_sources(user)


async def present(session, todo, user):
    if not {'finance_reimbursement:pay', 'finance_reimbursement:list'} <= set(user.permissions): return None
    row = await repo.get(session, todo.source_id, user)
    if row is None or row.org_id != todo.org_id or row.status_code != 'approved' or not await repo.payable(session, row.id, user): return None
    remaining = row.amount - sum((p.amount for p in await repo.payments(session, row.id)), Decimal('0'))
    if remaining <= 0: return None
    web = await authorized_web_target(session, user, repo.PAYMENT_TODO, row.id)
    return {'summary': f'{row.applicant_name_snapshot} · 审批已通过，待付款 ¥{remaining:.2f}',
        'targets': {'miniapp': f'/pages/reimbursement-detail/index?id={row.id}', **({'web': web} if web else {})}, 'open_label': '登记付款', 'actions': [],
        'web_unavailable_reason': '' if web else '当前账号没有费用报销菜单，请联系管理员核对授权'}


async def execute(*_):
    raise AppException('请进入报销详情登记实际付款', 409)


TODO_TYPES = [TodoType(repo.PAYMENT_TODO, '报销待付款', present, execute, sources, prepare=prepare)]
