from sqlalchemy import or_, select
from app.auth.scope_filters import scoped_conditions
from .models import MesWorkOrder as Order, MesWorkOrderOperation as Task, MesCuttingLine


async def cutting_lines(session, tasks, *, lock=False):
    parents = {task.id: task.org_id for task in tasks if getattr(task, "purchase_source_key", None) == "bundle"}
    result = {}
    if parents:
        stmt = select(MesCuttingLine).where(MesCuttingLine.operation_id.in_(parents)).order_by(
            MesCuttingLine.operation_id, MesCuttingLine.sequence_no)
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        for line in (await session.execute(stmt)).scalars():
            if line.org_id == parents[line.operation_id]:
                result.setdefault(line.operation_id, []).append(line)
    return result


async def source_operations(session, org_id, source_ids):
    stmt = select(MesCuttingLine.id, MesCuttingLine.operation_id).where(
        MesCuttingLine.org_id == org_id, MesCuttingLine.id.in_(source_ids))
    return dict((await session.execute(stmt)).all())


def line_filter(condition):
    return select(MesCuttingLine.id).where(
        MesCuttingLine.operation_id == Task.id, MesCuttingLine.org_id == Task.org_id, condition).exists()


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
        stmt = stmt.where(or_(Task.id.in_(ids), line_filter(MesCuttingLine.id.in_(ids))))
    if keyword:
        word = f"%{keyword.strip()}%"
        stmt = stmt.where(or_(Order.work_order_no.ilike(word), Order.product_item_name_snapshot.ilike(word),
                              Order.product_item_no_snapshot.ilike(word), Task.purchase_material.ilike(word),
                              Task.purchase_specification.ilike(word), line_filter(or_(
                                  MesCuttingLine.material.ilike(word), MesCuttingLine.specification.ilike(word)))))
    if lock:
        stmt = stmt.where(*scoped_conditions(Task, user, "pur:order:list"))
        # MES 所有写操作先锁工单，再锁工序。合并采购按稳定顺序锁定多个父单。
        parents = stmt.with_only_columns(Order.id, maintain_column_froms=True)
        await session.execute(select(Order.id).where(Order.id.in_(parents)).order_by(Order.id).with_for_update())
        stmt = stmt.order_by(Order.id, Task.id).with_for_update(of=Task).execution_options(populate_existing=True)
    else:
        stmt = stmt.order_by(Task.updated_at.desc(), Task.id)
    return (await session.execute(stmt)).all()
