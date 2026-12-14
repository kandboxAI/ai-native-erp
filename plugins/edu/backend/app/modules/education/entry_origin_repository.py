"""首次来源SQL/持久化；Service负责规则及事务边界。"""

from sqlmodel import select

from app.auth.scope_filters import scoped_conditions

from .entry_origin_models import EduScheduleEntryOrigin
from .models import EduCourseOffering, EduScheduleEntry, EduSchedulePlan, EduTerm


class EntryOriginRepository:
    async def context(self, session, user, permission, org_id, entry_id, *, lock=False):
        rows = await self.contexts(session, user, permission, org_id, (entry_id,), lock=lock)
        return rows[0] if rows else None

    async def contexts(self, session, user, permission, org_id, entry_ids, *, lock=False):
        statement = select(
            EduScheduleEntry.id.label("entry_id"), EduScheduleEntry.plan_id,
            EduScheduleEntry.offering_id, EduSchedulePlan.term_id,
            EduSchedulePlan.status_code, EduSchedulePlan.published_at,
            EduSchedulePlan.published_by, EduSchedulePlan.is_current,
            EduTerm.start_date, EduTerm.end_date,
            EduCourseOffering.term_id.label("offering_term_id"),
        ).join(EduSchedulePlan, EduSchedulePlan.id == EduScheduleEntry.plan_id).join(
            EduTerm, EduTerm.id == EduSchedulePlan.term_id,
        ).join(EduCourseOffering, EduCourseOffering.id == EduScheduleEntry.offering_id).where(
            EduScheduleEntry.id.in_(entry_ids),
            *(condition for model in (EduScheduleEntry, EduSchedulePlan, EduTerm, EduCourseOffering)
              for condition in (model.org_id == org_id, *scoped_conditions(model, user, permission))),
        )
        if lock:
            statement = statement.with_for_update()
        return tuple((await session.exec(statement.order_by(EduScheduleEntry.id))).all())

    async def origins(self, session, user, permission, org_id, entry_ids, *, limit=100001, lock=False):
        model = EduScheduleEntryOrigin
        statement = select(model.id, model.plan_id, model.entry_id, model.planned_date,
            model.origin_entry_id, model.origin_date).where(
            model.org_id == org_id, model.entry_id.in_(entry_ids),
            *scoped_conditions(model, user, permission),
        ).order_by(model.entry_id, model.planned_date).limit(limit)
        if lock:
            statement = statement.with_for_update()
        return tuple((await session.exec(statement)).all())

    async def origin(self, session, user, permission, org_id, entry_id, planned_date, *, lock=False):
        # Column projections prevent dirty ORM state from masquerading as stored evidence.
        model = EduScheduleEntryOrigin
        statement = select(
            model.id, model.plan_id, model.entry_id, model.planned_date,
            model.origin_entry_id, model.origin_date,
        ).where(model.org_id == org_id, model.entry_id == entry_id,
                model.planned_date == planned_date, *scoped_conditions(model, user, permission))
        if lock:
            statement = statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def add(self, session, rows):
        session.add_all(rows)
        await session.flush()


repository = EntryOriginRepository()
