from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import scoped_conditions
from app.modules.organization.models import SysOrg

from app.modules.location.public import register_consumer

from .catalog import PERM_CREATE, PERM_VIEW_ALL, PERM_LIST, PERM_EXPORT, PERM_DELETE
from .models import LeadershipMealLeader, LeadershipMealRecord, LeadershipMealFood
from .schemas import LeadershipMealQuery


class LeadershipMealRepository:
    async def org_for_create(self, session, current_user):
        # 仅校验当前填报权限范围内组织的有效性，不读取学校名称等组织详情。
        return (await session.exec(select(SysOrg.id).where(
            SysOrg.id == current_user.org_id, SysOrg.is_active.is_(True),
            *scoped_conditions(SysOrg, current_user, PERM_CREATE),
        ))).first()

    async def save_foods(self, session, row, foods, current_user):
        result = [LeadershipMealFood(
            org_id=row.org_id, record_id=row.id, recipe_id=food.get("recipe_id"),
            food_name_snapshot=food["food_name_snapshot"], sort_no=index,
            created_by=current_user.user_id, updated_by=current_user.user_id,
        ) for index, food in enumerate(foods)]
        for food in result:
            session.add(food)
        await session.flush()
        return result

    async def foods_for_records(self, session, rows):
        if not rows:
            return {}
        foods = (await session.exec(select(LeadershipMealFood).where(or_(*[
            (LeadershipMealFood.record_id == row.id) & (LeadershipMealFood.org_id == row.org_id)
            for row in rows
        ])).order_by(LeadershipMealFood.record_id, LeadershipMealFood.sort_no))).all()
        result = {}
        for food in foods:
            result.setdefault(food.record_id, []).append(food)
        return result

    async def save_leaders(self, session, row, accounts, current_user):
        leaders = [LeadershipMealLeader(
            org_id=row.org_id, record_id=row.id, user_id=account["user_id"],
            user_name_snapshot=account["display_name"], sort_no=index,
            created_by=current_user.user_id, updated_by=current_user.user_id,
        ) for index, account in enumerate(accounts)]
        for leader in leaders:
            session.add(leader)
        await session.flush()
        return leaders

    async def leaders_for_records(self, session, rows):
        # 调用方先取得已授权的父记录；组织同时匹配，不能独立按任意记录 ID 搜索人员。
        if not rows:
            return {}
        conditions = or_(*[
            (LeadershipMealLeader.record_id == row.id) & (LeadershipMealLeader.org_id == row.org_id)
            for row in rows
        ])
        leaders = (await session.exec(select(LeadershipMealLeader).where(conditions).order_by(
            LeadershipMealLeader.record_id, LeadershipMealLeader.sort_no,
        ))).all()
        result = {}
        for leader in leaders:
            result.setdefault(leader.record_id, []).append(leader)
        return result

    async def location_referenced(self, session: AsyncSession, location_id: UUID) -> bool:
        # 历史及软删除记录也保留位置关联，禁止删除或改变组织归属。
        statement = select(LeadershipMealRecord.id).where(
            LeadershipMealRecord.location_id == location_id,
        ).limit(1)
        return (await session.exec(statement)).first() is not None

    @staticmethod
    def _visible_conditions(current_user: AuthenticatedUser) -> list[Any]:
        """按真实查看权限和范围过滤；普通查看保留本人、当前组织限制。"""
        conditions = scoped_conditions(LeadershipMealRecord, current_user, PERM_LIST)
        if PERM_VIEW_ALL in current_user.permissions:
            return [*conditions, *scoped_conditions(LeadershipMealRecord, current_user, PERM_VIEW_ALL)]
        return [
            *conditions,
            LeadershipMealRecord.org_id == current_user.org_id,
            LeadershipMealRecord.created_by == current_user.user_id,
        ]

    def _query_conditions(
        self, query: LeadershipMealQuery, current_user: AuthenticatedUser
    ) -> list[Any]:
        conditions = self._visible_conditions(current_user)
        if query.service_date:
            conditions.append(LeadershipMealRecord.service_date == query.service_date)
        if query.date_from:
            conditions.append(LeadershipMealRecord.service_date >= query.date_from)
        if query.date_to:
            conditions.append(LeadershipMealRecord.service_date <= query.date_to)
        if query.meal_type_code:
            conditions.append(LeadershipMealRecord.meal_type_code == query.meal_type_code)
        if query.keyword:
            conditions.append(or_(*[
                column.icontains(query.keyword, autoescape=True)
                for column in (
                    LeadershipMealRecord.leader_names,
                    LeadershipMealRecord.reporter_name_snapshot,
                    LeadershipMealRecord.food_names_snapshot,
                    LeadershipMealRecord.dining_summary,
                    LeadershipMealRecord.issues,
                )
            ]))
        return conditions

    @staticmethod
    def _ordered_statement(conditions):
        return select(LeadershipMealRecord).where(*conditions).order_by(
            LeadershipMealRecord.service_date.desc(),
            LeadershipMealRecord.submitted_at.desc(),
            LeadershipMealRecord.id.desc(),
        )

    async def export_records(
        self, session: AsyncSession, query: LeadershipMealQuery,
        current_user: AuthenticatedUser, *, limit: int,
    ) -> list[LeadershipMealRecord]:
        statement = self._ordered_statement([
            *self._query_conditions(query, current_user),
            *scoped_conditions(LeadershipMealRecord, current_user, PERM_EXPORT),
        ])
        return list((await session.exec(statement.limit(limit))).all())

    async def duplicate_exists(
        self,
        session: AsyncSession,
        *,
        org_id: UUID,
        user_id: UUID,
        service_date: date,
        meal_type_code: str,
    ) -> bool:
        statement = select(LeadershipMealRecord.id).where(
            LeadershipMealRecord.org_id == org_id,
            LeadershipMealRecord.created_by == user_id,
            LeadershipMealRecord.service_date == service_date,
            LeadershipMealRecord.meal_type_code == meal_type_code,
            LeadershipMealRecord.deleted_at.is_(None),
        )
        return (await session.exec(statement)).first() is not None

    async def save_record(self, session: AsyncSession, row: LeadershipMealRecord) -> LeadershipMealRecord:
        session.add(row)
        await session.flush()
        return row

    async def list_records(
        self,
        session: AsyncSession,
        query: LeadershipMealQuery,
        current_user: AuthenticatedUser,
    ) -> tuple[list[LeadershipMealRecord], int]:
        conditions = self._query_conditions(query, current_user)
        total = int(
            (
                await session.exec(
                    select(func.count(LeadershipMealRecord.id)).where(*conditions)
                )
            ).one()
            or 0
        )
        rows = list(
            (
                await session.exec(
                    self._ordered_statement(conditions)
                    .limit(query.page_size)
                    .offset((query.page - 1) * query.page_size)
                )
            ).all()
        )
        return rows, total

    async def record(
        self,
        session: AsyncSession,
        record_id: UUID,
        current_user: AuthenticatedUser,
        *,
        for_delete: bool = False,
    ) -> LeadershipMealRecord | None:
        conditions: list[Any] = [LeadershipMealRecord.id == record_id]
        if for_delete:
            conditions.extend(scoped_conditions(LeadershipMealRecord, current_user, PERM_DELETE))
        else:
            conditions.extend(self._visible_conditions(current_user))
        statement = select(LeadershipMealRecord).where(*conditions)
        if for_delete:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def submitted_meal_types(
        self,
        session: AsyncSession,
        day: date,
        current_user: AuthenticatedUser,
    ) -> set[str]:
        conditions = self._visible_conditions(current_user)
        conditions.append(LeadershipMealRecord.service_date == day)
        rows = (
            await session.exec(
                select(LeadershipMealRecord.meal_type_code).where(*conditions)
            )
        ).all()
        return set(rows)


repository = LeadershipMealRepository()

register_consumer(
    "leadership_meal", table_name=LeadershipMealRecord.__tablename__,
    reference=repository.location_referenced, permissions=(PERM_CREATE,),
)
