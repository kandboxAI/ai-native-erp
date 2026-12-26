from sqlalchemy import and_, exists, or_, select
from .models import MesOperationExecution as Execution, MesOutsourceCancellation as Cancellation
from .inventory_models import MesInventoryPosting as Posting
from app.auth.scope_filters import scoped_conditions
from .archive_models import MesProcess
from .models import MesWorkOrder as Order, MesWorkOrderOperation as Task, MesOutsourceOrder as Ticket
from .repository import external_process


async def suggested_process(session, org_id):
    rows = (await session.execute(select(MesProcess).where(
        MesProcess.org_id == org_id, MesProcess.deleted_at.is_(None), MesProcess.is_active.is_(True),
        MesProcess.process_name == "全工序委外", MesProcess.processing_type_code == "outsourced",
        MesProcess.execution_kind_code == "external", MesProcess.is_equipment_required.is_(False),
    ).limit(2))).scalars().all()
    if len(rows) == 1:
        return dict(process_id=rows[0].id, operation_name=rows[0].process_name, requirement_id=rows[0].requirement_id)


async def rows(session, user, identifier=None):
    stmt = select(Task, Order, Ticket).join(Order, Order.id == Task.work_order_id).outerjoin(
        Ticket, and_(Task.outsource_order_id == Ticket.id, Ticket.org_id == Task.org_id, Ticket.work_order_id == Order.id)
    ).where(*scoped_conditions(Task, user, "pur:order:list"), Order.deleted_at.is_(None),
        Task.org_id == Order.org_id, Task.purchase_kind_key.is_(None),
        Order.status_code.in_(["released", "in_progress", "paused", "completed"]),
        or_(Ticket.id.is_not(None), and_(external_process(), Task.status_code.in_(["pending", "dispatched"]),
            ~exists(select(Execution.id).where(Execution.operation_id == Task.id)),
            Order.status_code != "completed", Task.good_quantity + Task.scrap_quantity + Task.rework_quantity == 0)))
    if identifier:
        stmt = stmt.where(Task.id == identifier)
    return (await session.execute(stmt.order_by(Task.updated_at.desc(), Task.id))).all()


async def history(session, user):
    # 历史按来源工序授权，不能通过当前委外单关联，否则重下后会串单。
    stmt = select(Task, Order, Ticket, Cancellation).select_from(Cancellation).join(
        Task, Task.id == Cancellation.operation_id).join(Order, Order.id == Task.work_order_id).join(
        Ticket, Ticket.id == Cancellation.outsource_order_id).where(
        *scoped_conditions(Task, user, "pur:order:list"), Order.deleted_at.is_(None),
        Task.org_id == Order.org_id, Ticket.org_id == Task.org_id, Cancellation.org_id == Task.org_id,
        Ticket.work_order_id == Order.id).order_by(Cancellation.created_at.desc())
    return (await session.execute(stmt)).all()


async def has_activity(session, task):
    execution = exists(select(Execution.id).where(Execution.operation_id == task.id))
    posting = exists(select(Posting.id).where(Posting.operation_id == task.id))
    return (await session.execute(select(or_(execution, posting)))).scalar_one()


async def returned_tasks(session, ids):
    if not ids:
        return set()
    return set((await session.execute(select(Execution.operation_id).where(
        Execution.operation_id.in_(ids), Execution.status_code == "in_progress",
        Execution.segment_type_code == "external_return"))).scalars())


async def linked(session, task):
    return (await session.execute(select(Ticket).where(Ticket.id == task.outsource_order_id,
        Ticket.org_id == task.org_id, Ticket.work_order_id == task.work_order_id))).scalar_one()


async def tracking(session, user=None, *, org_id=None, supplier_id=None, start=None, end=None, manage=False):
    """user 为空仅供租户内定时提醒，收件人为本单采购人。"""
    stmt = select(Task, Order, Ticket).join(Order, Order.id == Task.work_order_id).join(
        Ticket, and_(Ticket.id == Task.outsource_order_id, Ticket.work_order_id == Order.id,
                     Ticket.org_id == Task.org_id)).where(
        Order.org_id == Task.org_id, Task.deleted_at.is_(None), Order.deleted_at.is_(None),
        Order.status_code.in_(["released", "in_progress", "paused", "completed"]))
    if user is not None:
        stmt = stmt.where(Task.org_id == org_id, *scoped_conditions(Task, user, "pur:order:list"))
    else:
        stmt = stmt.where(Task.status_code.in_(["pending", "dispatched", "in_progress", "paused"]),
                          Ticket.created_by.is_not(None))
    if supplier_id:
        stmt = stmt.where(Ticket.supplier_id == supplier_id)
    if start:
        stmt = stmt.where(Ticket.expected_on >= start)
    if end:
        stmt = stmt.where(Ticket.expected_on <= end)
    if manage:
        stmt = stmt.where(*scoped_conditions(Task, user, "pur:order:manage"))
        parents = stmt.with_only_columns(Order.id, maintain_column_froms=True)
        await session.execute(select(Order.id).where(Order.id.in_(parents)).order_by(Order.id).with_for_update())
    return (await session.execute(stmt.order_by(Ticket.expected_on, Ticket.id))).all()


def execution_times_query(ids):
    from .models import MesExecutionEvent as Event
    return select(Execution.operation_id, Execution.tracked_in_at, Execution.segment_type_code,
                  Event.created_at).outerjoin(Event, and_(Event.execution_id == Execution.id,
        Event.operation_id == Execution.operation_id, Event.org_id == Execution.org_id,
        Event.event_type_code == "phase_changed")).where(Execution.operation_id.in_(ids)).order_by(
            Execution.tracked_in_at, Execution.id, Event.created_at)


async def actual_times(session, ids):
    if not ids:
        return {}
    stmt = execution_times_query(ids)
    return {op: (sent, returned if segment == "external_return" else None)
            for op, sent, segment, returned in (await session.execute(stmt)).all()}


async def milestones(session, ids):
    """仅查询已授权工序，返工重发后只展示最新执行及该次有效报工。"""
    from sqlalchemy import func
    from .models import MesProductionReport as Report
    if not ids:
        return {}
    last_report = select(func.max(Report.reported_at)).where(
        Report.org_id == Execution.org_id, Report.operation_id == Execution.operation_id,
        Report.execution_id == Execution.id, Report.status_code == "posted",
    ).correlate(Execution).scalar_subquery()
    stmt = execution_times_query(ids).add_columns(Execution.status_code, last_report)
    return {
        op: dict(sent_at=sent, returned_at=returned if segment == "external_return" else None,
                 reported_at=reported, has_returned=segment == "external_return" and status == "in_progress")
        for op, sent, segment, returned, status, reported in (await session.execute(stmt)).all()
    }


async def pending_changes(session, ids):
    from .models import MesProductionReport as Report, MesProductionReportChange as Change
    if not ids:
        return set()
    stmt = select(Task.work_order_id).join(Report, Report.operation_id == Task.id).join(
        Change, Change.report_id == Report.id).where(Task.work_order_id.in_(ids),
        Change.status_code.in_(["draft", "submitted"]))
    return set((await session.execute(stmt)).scalars())
