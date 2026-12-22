from sqlalchemy import or_, select
from app.auth.scope_filters import scoped_conditions
from .models import MesWorkOrder as Order, MesWorkOrderOperation as Task


async def demands(session, user, permission, *, ids=None, keyword="", lock=False, open_only=False):
    stmt = select(Task, Order).join(Order, Order.id == Task.work_order_id).where(
        *scoped_conditions(Task, user, permission), Order.deleted_at.is_(None),
        Task.org_id == Order.org_id, Task.purchase_kind_key.is_not(None),
        Order.status_code.in_(["released", "in_progress", "paused", "completed"]))
    if open_only:
        stmt = stmt.where(Order.status_code.in_(["released", "in_progress"]),
            Task.status_code.in_(["pending", "dispatched", "in_progress"]),
            *scoped_conditions(Task, user, "pur:order:list"))
    if ids is not None:
        stmt = stmt.where(Task.id.in_(ids))
    if keyword:
        word = f"%{keyword.strip()}%"
        stmt = stmt.where(or_(Order.work_order_no.ilike(word), Order.product_item_name_snapshot.ilike(word),
                              Order.product_item_no_snapshot.ilike(word)))
    if lock:
        stmt = stmt.where(*scoped_conditions(Task, user, "pur:order:list"))
        # MES 所有写操作先锁工单，再锁工序。合并采购按稳定顺序锁定多个父单。
        parents = stmt.with_only_columns(Order.id, maintain_column_froms=True)
        await session.execute(select(Order.id).where(Order.id.in_(parents)).order_by(Order.id).with_for_update())
        stmt = stmt.order_by(Order.id, Task.id).with_for_update(of=Task).execution_options(populate_existing=True)
    else:
        stmt = stmt.order_by(Task.updated_at.desc(), Task.id)
    return (await session.execute(stmt)).all()
