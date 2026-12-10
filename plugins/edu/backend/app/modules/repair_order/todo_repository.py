"""维修接单及原上报人验收的来源读取契约。"""
from sqlalchemy import false, or_
from sqlmodel import select

from app.auth.scope_filters import org_column_scope_condition
from app.core.exceptions import AppException
from app.modules.todo.lifecycle_service import pending_source_ids
from .models import LogRepairOrder as Order

HANDLING = "repair_order.handling"
ACCEPTANCE = "repair_order.acceptance"
TYPES = (HANDLING, ACCEPTANCE)


def visible_query(type_key, user):
    stmt = select(Order)
    permission = "repair_order:handle" if type_key == HANDLING else "repair_order:accept"
    if permission not in user.permissions:
        return stmt.where(false())
    if type_key == ACCEPTANCE:
        return stmt.where(Order.status_code == "pending_acceptance", Order.reporter_user_id == user.user_id)
    if "repair_order:detail" not in user.permissions:
        return stmt.where(false())
    try:
        stmt = stmt.where(Order.status_code == "pending")
        for key in (permission, "repair_order:detail"):
            scope = org_column_scope_condition(Order.org_id, user, key)
            if scope is not None:
                stmt = stmt.where(scope)
        return stmt
    except AppException as error:
        if error.status_code != 403:
            raise
        return stmt.where(false())


def source_ids(type_key, user):
    return visible_query(type_key, user).with_only_columns(Order.id)


async def visible(session, type_key, user, source_id, org_id):
    return (await session.exec(visible_query(type_key, user).where(Order.id == source_id, Order.org_id == org_id))).first()


async def sync_page(session, cursor, size=100):
    stmt = select(Order).where(or_(
        Order.status_code.in_(("pending", "pending_acceptance")), Order.id.in_(pending_source_ids(TYPES)),
    ))
    if cursor is not None:
        stmt = stmt.where(Order.id > cursor)
    return (await session.exec(stmt.order_by(Order.id).limit(size).with_for_update(skip_locked=True))).all()
