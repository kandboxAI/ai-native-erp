"""来源关系的授权列投影；完整集合不按业务日期或旧状态预筛。"""

from sqlmodel import select

from app.auth.scope_filters import scoped_conditions

from .schedule_source_models import (
    EduScheduleApplicability as Applicability, EduSchedulePlanEffectivity as Effectivity,
)


class ScheduleSourceRepository:
    async def row(self, session, user, permission, org_id, model, row_id):
        # Never return ORM identities: pending dirty values are not stored evidence.
        statement = select(*model.__table__.columns).where(
            model.id == row_id, model.org_id == org_id, *scoped_conditions(model, user, permission),
        )
        return (await session.exec(statement)).one_or_none()

    async def applicability_peers(self, session, user, permission, org_id, term_id, class_id):
        model = Applicability
        statement = select(*model.__table__.columns).where(
            model.org_id == org_id, model.term_id == term_id, model.class_id == class_id,
            *scoped_conditions(model, user, permission),
        )
        return (await session.exec(statement)).all()

    async def effectivities(self, session, user, permission, org_id, applicability_id):
        # Query primary relationships first; an inner join could hide broken or
        # invisible approval/revision references and falsely appear complete.
        model = Effectivity
        statement = select(*model.__table__.columns).where(
            model.org_id == org_id, model.applicability_id == applicability_id,
            model.status_code == 'active',
            *scoped_conditions(model, user, permission),
        )
        return (await session.exec(statement)).all()


repository = ScheduleSourceRepository()
