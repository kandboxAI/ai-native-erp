"""培养方向SQL与持久化，业务规则由所属Service维护。"""

from sqlmodel import select
from sqlalchemy import update

from app.auth.scope_filters import scoped_conditions
from app.framework.db.models import utc_now

from .models import EduMajor
from .training_direction_models import EduTrainingDirection as Direction


class TrainingDirectionRepository:
    async def major(self, session, user, permission, org_id, major_id, *, lock=False):
        statement = select(EduMajor.id, EduMajor.is_active).where(
            EduMajor.id == major_id, EduMajor.org_id == org_id,
            *scoped_conditions(EduMajor, user, permission),
        )
        if lock:
            statement = statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def read(self, session, user, permission, org_id, direction_id, *, lock=False):
        statement = select(
            Direction.id, Direction.org_id, Direction.major_id, Direction.direction_no,
            Direction.direction_name, Direction.is_active, Direction.revision,
        ).where(Direction.id == direction_id, Direction.org_id == org_id,
                *scoped_conditions(Direction, user, permission))
        if lock:
            statement = statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def add(self, session, row):
        session.add(row)
        await session.flush()

    async def change(self, session, row, *, name, active, actor_id):
        # Revision predicate also protects a lost update on a competing writer.
        result = await session.exec(update(Direction).where(
            Direction.id == row.id, Direction.org_id == row.org_id,
            Direction.revision == row.revision,
        ).values(direction_name=name, is_active=active, revision=row.revision + 1,
                 updated_at=utc_now(), updated_by=actor_id).execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1


repository = TrainingDirectionRepository()
