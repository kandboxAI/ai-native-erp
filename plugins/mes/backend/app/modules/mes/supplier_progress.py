"""只向采购提供已授权工序的进度和已验收的结算数量。"""
from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.notification_center.service import notify
from app.modules.pur.public import reminder_days
from . import outsource_repository as repo
from .repository import repository

LOCAL = ZoneInfo("Asia/Shanghai")


def accepted(task, route):
    quantity = task.good_quantity
    if task.status_code != "completed":
        return None
    for op in route:
        if op.sequence_no <= task.sequence_no:
            continue
        if op.operation_name_snapshot.strip().upper() not in {"QA", "QC"}:
            break
        if op.status_code != "completed":
            return None
        quantity = min(quantity, op.good_quantity)
    return quantity


async def progress(session, user, *, settlement=False, **filters):
    rows = await repo.tracking(session, user, **filters)
    times = await repo.actual_times(session, [t.id for t, _, _ in rows])
    orders = {o.id for _, o, _ in rows}
    routes = defaultdict(list)
    for op in await repository.operations_for_orders(session, orders):
        routes[op.work_order_id].append(op)
    blocked = await repo.pending_changes(session, orders) if settlement else set()
    result = []
    for task, order, ticket in rows:
        sent, returned = times.get(task.id, (None, None))
        qty = accepted(task, routes[order.id])
        if settlement and (not returned or not qty or order.id in blocked or order.is_process_change_pending):
            continue
        stage = ("待发出" if not sent else "待回厂" if not returned else "已回厂待报工")
        if task.status_code == "completed":
            stage = "待 QA/QC" if qty is None else "已完成"
        elif task.status_code == "waiting_quality":
            stage = "待检验"
        elif task.status_code in {"pending", "dispatched"} and sent:
            stage = "待再次发出"
        entry = dict(id=ticket.id, supplier_id=ticket.supplier_id, supplier=ticket.supplier_name_snapshot,
            order_no=ticket.order_no, work_order_no=order.work_order_no, drawing=order.product_item_no_snapshot,
            operation=task.operation_name_snapshot, product=order.product_item_name_snapshot, quantity=task.planned_quantity,
            good=qty if qty is not None else task.good_quantity, unit=order.unit_code, expected_on=ticket.expected_on,
            sent_at=sent, returned_at=returned, stage=stage, paused=order.status_code=="paused" or task.status_code=="paused",
            outstanding=stage in {"待发出", "待回厂", "待再次发出"})
        if settlement:
            entry.update(quantity=qty, unit_price=ticket.unit_price, supply=ticket.supply_key)
            if ticket.supply_key == "agency":
                entry.update(material=ticket.agency_material_name + " " + ticket.agency_specification,
                    material_quantity=ticket.material_quantity, material_unit=ticket.agency_unit,
                    material_price=ticket.agency_unit_price)
        result.append(entry)
    return result


async def remind():
    today = utc_now().astimezone(LOCAL).date()
    async with get_session_context() as session:
        rows = await repo.tracking(session, end=today+timedelta(days=365))
        returned = await repo.returned_tasks(session, [t.id for t, _, _ in rows])
        configs = {}
        for task, order, ticket in rows:
            if task.id in returned or order.status_code == "paused" or task.status_code == "paused":
                continue
            if ticket.org_id not in configs:
                configs[ticket.org_id] = await reminder_days(session, ticket.org_id)
            days = (ticket.expected_on - today).days
            if days > configs[ticket.org_id].get(ticket.supplier_id, 3):
                continue
            when = "今日到期" if not days else f"逾期{-days}天" if days < 0 else f"还有{days}天到期"
            await notify(session, scene_key="mes.outsource.due", org_id=ticket.org_id,
                actors={"buyer":[ticket.created_by]}, payload={"order_no":ticket.order_no,
                "due":ticket.expected_on.isoformat(), "when":when},
                business_type_code="mes_outsource_order", business_id=ticket.id,
                event_key=f"mes.outsource.due:{ticket.id}:{today}", source_module_code="mes",
                redirect_url=f"/pur/tracking?number={ticket.order_no}&org={ticket.org_id}", created_by=None)
        await session.commit()
