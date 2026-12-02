"""tkt 的查询和持久化；不直接暴露给 AI 或其他插件。"""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.user_profile.models import SysUser

from .models import TktTicket, TktTicketAssignment, TktTicketComment, TktTicketEvent, TktTicketType


def _org_condition(model, user: AuthenticatedUser):
    if user.org_access_mode_code == "all":
        return None
    ids = [value for value in [*user.org_ids, user.org_id] if value is not None]
    if not ids:
        return model.org_id == None  # noqa: E711 - SQLAlchemy IS NULL condition
    return model.org_id.in_(set(ids))


class TicketRepository:
    async def list(self, session, query, user: AuthenticatedUser):
        conditions = [TktTicket.deleted_at.is_(None)]
        scope = _org_condition(TktTicket, user)
        if scope is not None:
            conditions.append(scope)
        if query.keyword:
            pattern = f"%{query.keyword.strip()}%"
            conditions.append(or_(TktTicket.ticket_no.ilike(pattern), TktTicket.title.ilike(pattern), TktTicket.description.ilike(pattern)))
        if query.status_code:
            conditions.append(TktTicket.status_code == query.status_code)
        if query.ticket_type_code:
            conditions.append(TktTicket.ticket_type_code == query.ticket_type_code)
        if query.priority_code:
            conditions.append(TktTicket.priority_code == query.priority_code)
        if query.owner_user_id:
            conditions.append(TktTicket.current_owner_user_id == query.owner_user_id)
        if query.mine:
            conditions.append(or_(TktTicket.requester_user_id == user.user_id, TktTicket.current_owner_user_id == user.user_id))
        total = (await session.exec(select(func.count()).select_from(select(TktTicket.id).where(*conditions).subquery()))).one()
        rows = (await session.exec(select(TktTicket).where(*conditions).order_by(TktTicket.updated_at.desc(), TktTicket.id.desc()).offset((query.page - 1) * query.page_size).limit(query.page_size))).all()
        return list(rows), total

    async def get(self, session, ticket_id: UUID, user: AuthenticatedUser, *, for_update: bool = False):
        conditions = [TktTicket.id == ticket_id, TktTicket.deleted_at.is_(None)]
        scope = _org_condition(TktTicket, user)
        if scope is not None:
            conditions.append(scope)
        stmt = select(TktTicket).where(*conditions)
        if for_update:
            stmt = stmt.with_for_update()
        return (await session.exec(stmt)).first()

    async def assignment_rows(self, session, ticket_id: UUID, *, active_only: bool = False):
        conditions = [TktTicketAssignment.ticket_id == ticket_id]
        if active_only:
            conditions.append(TktTicketAssignment.released_at.is_(None))
        return list((await session.exec(select(TktTicketAssignment).where(*conditions).order_by(TktTicketAssignment.role_code, TktTicketAssignment.id))).all())

    async def events(self, session, ticket_id: UUID):
        return list((await session.exec(select(TktTicketEvent).where(TktTicketEvent.ticket_id == ticket_id).order_by(TktTicketEvent.created_at.desc(), TktTicketEvent.id.desc()))).all())

    async def comments(self, session, ticket_id: UUID):
        return list((await session.exec(select(TktTicketComment).where(TktTicketComment.ticket_id == ticket_id).order_by(TktTicketComment.created_at.asc(), TktTicketComment.id.asc()))).all())

    async def users(self, session, user_ids: Iterable[UUID], org_id: UUID, *, for_update: bool = False):
        ids = set(user_ids)
        if not ids:
            return {}
        stmt = select(SysUser).where(SysUser.id.in_(ids), SysUser.org_id == org_id, SysUser.deleted_at.is_(None), SysUser.is_active.is_(True))
        if for_update:
            stmt = stmt.with_for_update()
        rows = (await session.exec(stmt)).all()
        return {row.id: row for row in rows}

    async def type_row(self, session, org_id: UUID, type_code: str):
        return (await session.exec(select(TktTicketType).where(TktTicketType.org_id == org_id, TktTicketType.type_code == type_code, TktTicketType.deleted_at.is_(None), TktTicketType.is_active.is_(True)))).first()

    async def type_rows(self, session, org_id: UUID):
        return list((await session.exec(select(TktTicketType).where(TktTicketType.org_id == org_id, TktTicketType.deleted_at.is_(None), TktTicketType.is_active.is_(True)).order_by(TktTicketType.type_name))).all())

    async def pending_user_ticket_ids(self, session, user_id: UUID, type_key: str):
        role = "owner" if type_key == "ticket.handling" else "reviewer"
        statuses = {"assigned", "in_progress"} if role == "owner" else {"pending_review"}
        rows = (await session.exec(select(TktTicketAssignment.ticket_id).join(TktTicket, TktTicket.id == TktTicketAssignment.ticket_id).where(
            TktTicketAssignment.user_id == user_id, TktTicketAssignment.role_code == role,
            TktTicketAssignment.released_at.is_(None), TktTicket.deleted_at.is_(None), TktTicket.status_code.in_(statuses),
        ).distinct())).all()
        return list(rows)

    async def has_assignment(self, session, ticket_id: UUID, user_id: UUID, roles: set[str] | None = None):
        conditions = [TktTicketAssignment.ticket_id == ticket_id, TktTicketAssignment.user_id == user_id, TktTicketAssignment.released_at.is_(None)]
        if roles:
            conditions.append(TktTicketAssignment.role_code.in_(roles))
        return (await session.exec(select(TktTicketAssignment.id).where(*conditions).limit(1))).first() is not None

    def add_event(self, session, ticket, *, event_type_code: str, user_id: UUID | None, note: str | None = None, from_status: str | None = None, to_status: str | None = None, source: str = "user", payload: dict | None = None):
        row = TktTicketEvent(
            org_id=ticket.org_id, ticket_id=ticket.id, event_type_code=event_type_code,
            from_status_code=from_status, to_status_code=to_status,
            actor_user_id=user_id, actor_name_snapshot=None, note=note,
            payload=payload or {}, event_source_code=source, created_by=user_id,
        )
        session.add(row)
        return row


repository = TicketRepository()


def require_ticket(ticket, message="工单不存在或无权查看"):
    if ticket is None:
        raise AppException(message, 404)
    return ticket
