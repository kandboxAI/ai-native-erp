"""只按授权范围派生可办理的采购、收货和验收待办。"""
from urllib.parse import urlencode

from app.framework.db.session import get_session_context
from app.framework.todos import TodoItem, TodoPage, TodoSource
from . import repository
from .public import active_sources
from .service import MANAGE, INSPECT, VIEW, balance, group


async def load(user, limit, *, keyword=""):
    items = []
    async with get_session_context() as session:
        for provider in active_sources(user):
            for permission in (MANAGE, INSPECT):
                if permission not in user.permissions:
                    continue
                rows = await provider.rows(session, user, permission, open_only=True, keyword=keyword)
                grouped = group(await repository.details(session, provider.key, [r.id for r in rows], user, permission))
                pending_groups = set()
                for row in rows:
                    lines = list(grouped[row.id].values())
                    summary = row.summary()
                    if summary["paused"]:
                        continue
                    label = ""
                    if lines:
                        order, line, batches = lines[-1]
                        _, pending, remaining, closed = balance(line, batches)
                        if permission == INSPECT and pending:
                            label = "待检验"
                        elif permission == MANAGE and (closed or remaining):
                            label = "待重新采购" if closed else "待收货"
                    elif permission == MANAGE:
                        label = "待采购" if summary["status"] == "in_progress" else "待下料"
                    if label == "待下料" and summary.get("cutting_operation_id"):
                        group_id = summary["cutting_operation_id"]
                        if group_id in pending_groups:
                            continue
                        pending_groups.add(group_id)
                    if label:
                        items.append(TodoItem(id=f"pur:{row.id}:{permission}", title=f"{row.number} · {summary['product']}",
                            description=label, arrived_at=summary["updated_at"],
                            path="/pur/cutting?" + urlencode({"number": row.number})))
    items.sort(key=lambda item: (item.timestamp(), item.id), reverse=True)
    return TodoPage(items[:limit], len(items))


async def search(user, keyword, limit):
    return await load(user, limit, keyword=keyword)


TODO_SOURCE = TodoSource("pur.cutting", (VIEW,), load, search)
