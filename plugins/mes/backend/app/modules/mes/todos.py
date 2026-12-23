"""询价交接待办由真实业务状态派生，不创建流程实例或发送通知。"""
from urllib.parse import urlencode

from app.framework.db.session import get_session_context
from app.framework.todos import TodoItem, TodoPage, TodoSource, todo_datetime
from .quotation_repository import repository
from .sales_order_repository import repository as orders


def quote_todos(row, progress, user, first_approvable, final_approvable):
    items = []
    title = f"{row.quote_no} · R{row.revision} · {row.title}"
    arrived = todo_datetime(row.updated_at or row.created_at)
    pending = (progress.get("pending") or 0) + (progress.get("returned") or 0)
    if row.status_code == "draft" and row.return_reason and "mes:quotation:manage" in user.permissions:
        items.append(("sales", "待补充询价资料", "sales"))
    if pending and "mes:quotation:price" in user.permissions and row.status_code in {
            "pending", "pricing", "review", "sales_adjustment", "final_review"}:
        items.append(("engineering", "报价退回修改" if row.return_reason or progress.get("returned") else "待工程报价",
            "engineering"))
    if row.status_code == "sales_adjustment" and row.submitted_by == user.user_id and "mes:quotation:manage" in user.permissions:
        items.append(("sales_adjustment", "复审退回业务补充" if row.return_reason else "待业务补充报价", "sales_adjustment"))
    if row.id in first_approvable:
        items.append(("review", "复审退回初审" if row.return_reason else "待报价初审", "review"))
    if row.id in final_approvable:
        items.append(("final_review", "待报价复审", "final_review"))
    return [TodoItem(
        id=f"mes.quotation:{row.id}:{key}",
        title=title,
        description=label,
        arrived_at=arrived,
        path="/mes/quotations?" + urlencode({"quote_id": str(row.id), "mode": mode}),
    ) for key, label, mode in items]


async def load(user, limit, *, keyword=""):
    async with get_session_context() as session:
        rows, _total = await repository.todos(session, user, limit, **({"keyword": keyword} if keyword else {}))
        progress = await repository.line_progress(session, [row.id for row in rows])
        first_approvable = await repository.approvable_ids(session, rows, user)
        final_approvable = await repository.approvable_ids(session, rows, user, stage="final_review")
        items = []
        for row in rows:
            items.extend(quote_todos(row, progress.get(row.id, {}), user, first_approvable, final_approvable))
        return TodoPage(items, len(items))


async def search(user, keyword, limit):
    return await load(user, limit, keyword=keyword)


TODO_SOURCE = TodoSource("mes.quotation", ("mes:quotation:list",), load, search)


def order_path(identifier, *, approve=False):
    params = {"order_id": str(identifier)}
    if approve:
        params["mode"] = "approve"
    return "/mes/sales-orders?" + urlencode(params)


async def load_orders(user, limit, *, keyword=""):
    async with get_session_context() as session:
        rows, total = await orders.pending_approvals(session, user, limit, keyword=keyword)
        return TodoPage([TodoItem(
            id=f"mes.sales_order:{row.id}:approve", title=f"客户订单 · {row.order_no}",
            description="待客户订单终审", arrived_at=todo_datetime(row.arrived_at),
            path=order_path(row.id, approve=True),
        ) for row in rows], total)


async def search_orders(user, keyword, limit):
    return await load_orders(user, limit, keyword=keyword)


TODO_SOURCES = (TODO_SOURCE, TodoSource("mes.sales_order", (
    "mes:sales_order:list", "mes:sales_order:final_approve"), load_orders, search_orders))
