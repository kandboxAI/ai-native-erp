from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, desc, func, or_, update
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.framework.db.tenant import require_tenant_schema

from app.modules.education.models import EduClass, EduClassMember, EduStudent
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg
from app.modules.user_profile.models import SysUser
from app.modules.education.organization_rules import ORG_TYPE_CAMPUS, SCHOOL_LEVEL_TYPES

from .models import CanteenDish, CanteenDishRating, CanteenSale, CanteenSubmission, CanteenSurvey, CanteenSurveyDish
from .schemas import AnalyticsQuery, DishListQuery, SurveyListQuery


def _organization_coverage():
    """学校覆盖自身和有效下属校区；校区只覆盖自身，不经过其他学校。"""
    coverage = select(
        SysOrg.id.label("survey_org_id"), SysOrg.id.label("student_org_id"),
        SysOrg.org_type_code.in_(tuple(SCHOOL_LEVEL_TYPES)).label("include_campuses"),
    ).where(
        SysOrg.is_active.is_(True), SysOrg.deleted_at.is_(None),
        SysOrg.org_type_code.in_((*SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS)),
    ).cte("taste_survey_org_coverage", recursive=True)
    # UNION, rather than UNION ALL, also terminates safely for a malformed cycle.
    return coverage.union(
        select(coverage.c.survey_org_id, SysOrg.id, coverage.c.include_campuses)
        .select_from(coverage).join(SysOrg, SysOrg.parent_id == coverage.c.student_org_id)
        .where(coverage.c.include_campuses.is_(True), SysOrg.org_type_code == ORG_TYPE_CAMPUS,
               SysOrg.is_active.is_(True), SysOrg.deleted_at.is_(None))
    )


def _active_student_account_conditions():
    return [
        EduStudent.status_code == "enrolled", EduStudent.is_active.is_(True), EduStudent.deleted_at.is_(None),
        MdPerson.deleted_at.is_(None), SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
        SysUser.org_id == EduStudent.org_id,
    ]


class CanteenRepository:
    async def lock_daily_meal(self, session: AsyncSession, org_id: UUID, day: date, meal: str) -> bool:
        """同租户餐次只允许一个后台进程创建，锁随事务结束释放。"""
        return bool((await session.exec(select(func.pg_try_advisory_xact_lock(
            func.hashtext(require_tenant_schema()),
            func.hashtext(f"canteen_survey:{org_id}:{day}:{meal}"),
        )))).one())

    async def save_survey(self, session: AsyncSession, row: CanteenSurvey) -> None:
        session.add(row)
        await session.flush()

    async def close_expired(self, session: AsyncSession, now: datetime) -> None:
        await session.exec(
            update(CanteenSurvey)
            .where(CanteenSurvey.status_code == "published", CanteenSurvey.end_at <= now, CanteenSurvey.deleted_at.is_(None))
            .values(status_code="closed", closed_at=now, updated_at=now)
        )

    async def student_user_ids(self, session: AsyncSession, org_id: UUID) -> list[UUID]:
        """调研学校/校区覆盖范围内，身份和当前账号归属一致的有效在校学生。"""
        coverage = _organization_coverage()
        rows = await session.exec(
            select(MdPerson.user_id)
            .select_from(EduStudent)
            .join(MdPerson, EduStudent.party_id == MdPerson.party_id)
            .join(SysUser, SysUser.id == MdPerson.user_id)
            .where(
                EduStudent.org_id.in_(select(coverage.c.student_org_id).where(coverage.c.survey_org_id == org_id)),
                *_active_student_account_conditions(),
            )
            .distinct()
        )
        return [user_id for user_id in rows.all() if user_id is not None]

    async def survey_covers_org(self, session: AsyncSession, survey_org_id: UUID, student_org_id: UUID) -> bool:
        coverage = _organization_coverage()
        row = (await session.exec(select(coverage.c.survey_org_id).where(
            coverage.c.survey_org_id == survey_org_id, coverage.c.student_org_id == student_org_id,
        ).limit(1))).first()
        return row is not None

    async def list_dishes(self, session: AsyncSession, params: DishListQuery, scope: list[Any]) -> tuple[list[CanteenDish], int]:
        conditions = list(scope)
        if params.org_id:
            conditions.append(CanteenDish.org_id == params.org_id)
        if params.keyword:
            value = f"%{params.keyword.strip()}%"
            conditions.append(or_(CanteenDish.dish_no.ilike(value), CanteenDish.dish_name.ilike(value)))
        if params.category_code:
            conditions.append(CanteenDish.category_code == params.category_code)
        if params.is_active is not None:
            conditions.append(CanteenDish.is_active.is_(params.is_active))
        total = int((await session.exec(select(func.count(CanteenDish.id)).where(*conditions))).one() or 0)
        rows = await session.exec(
            select(CanteenDish).where(*conditions).order_by(CanteenDish.dish_no).offset((params.page - 1) * params.page_size).limit(params.page_size)
        )
        return list(rows.all()), total

    async def all_active_dishes(self, session: AsyncSession, scope: list[Any]) -> list[CanteenDish]:
        return list((await session.exec(select(CanteenDish).where(*scope, CanteenDish.is_active.is_(True)).order_by(CanteenDish.dish_no))).all())

    async def organizations(self, session: AsyncSession, scope: list[Any]) -> list[SysOrg]:
        statement = (
            select(SysOrg)
            .where(
                *scope,
                SysOrg.is_active.is_(True),
                SysOrg.deleted_at.is_(None),
                SysOrg.org_type_code.in_((*SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS)),
            )
            .order_by(SysOrg.sort_no.nulls_last(), SysOrg.org_name)
        )
        return list((await session.exec(statement)).all())

    async def dish(self, session: AsyncSession, dish_id: UUID, scope: list[Any] | None = None) -> CanteenDish | None:
        return (await session.exec(select(CanteenDish).where(CanteenDish.id == dish_id, *(scope or [CanteenDish.deleted_at.is_(None)])))).first()

    async def dishes(self, session: AsyncSession, dish_ids: list[UUID]) -> list[CanteenDish]:
        if not dish_ids:
            return []
        return list((await session.exec(select(CanteenDish).where(CanteenDish.id.in_(dish_ids), CanteenDish.deleted_at.is_(None)))).all())

    async def recipe_dishes(
        self,
        session: AsyncSession,
        org_id: UUID,
        recipe_ids: set[UUID] | None = None,
        *,
        for_update: bool = False,
    ) -> list[CanteenDish]:
        statement = select(CanteenDish).where(
            CanteenDish.org_id == org_id,
            CanteenDish.recipe_id.is_not(None),
        )
        if recipe_ids is not None:
            if not recipe_ids:
                return []
            statement = statement.where(CanteenDish.recipe_id.in_(recipe_ids))
        if for_update:
            statement = statement.with_for_update()
        return list((await session.exec(statement)).all())

    async def dish_no_exists(self, session: AsyncSession, org_id: UUID, dish_no: str, exclude_id: UUID | None = None) -> bool:
        statement = select(CanteenDish.id).where(CanteenDish.org_id == org_id, CanteenDish.dish_no == dish_no, CanteenDish.deleted_at.is_(None))
        if exclude_id:
            statement = statement.where(CanteenDish.id != exclude_id)
        return (await session.exec(statement.limit(1))).first() is not None

    async def survey_exists(self, session: AsyncSession, org_id: UUID, day: date, meal: str, exclude_id: UUID | None = None) -> bool:
        statement = select(CanteenSurvey.id).where(
            CanteenSurvey.org_id == org_id, CanteenSurvey.service_date == day, CanteenSurvey.meal_type_code == meal, CanteenSurvey.deleted_at.is_(None)
        )
        if exclude_id:
            statement = statement.where(CanteenSurvey.id != exclude_id)
        return (await session.exec(statement.limit(1))).first() is not None

    async def list_surveys(self, session: AsyncSession, params: SurveyListQuery, scope: list[Any]) -> tuple[list[tuple[CanteenSurvey, int, int]], int]:
        conditions = list(scope)
        if params.date_from:
            conditions.append(CanteenSurvey.service_date >= params.date_from)
        if params.date_to:
            conditions.append(CanteenSurvey.service_date <= params.date_to)
        if params.meal_type_code:
            conditions.append(CanteenSurvey.meal_type_code == params.meal_type_code)
        if params.status_code:
            conditions.append(CanteenSurvey.status_code == params.status_code)
        if params.keyword:
            conditions.append(CanteenSurvey.title.ilike(f"%{params.keyword.strip()}%"))
        total = int((await session.exec(select(func.count(CanteenSurvey.id)).where(*conditions))).one() or 0)
        dish_count = select(func.count(CanteenSurveyDish.id)).where(CanteenSurveyDish.survey_id == CanteenSurvey.id).scalar_subquery()
        submission_count = select(func.count(CanteenSubmission.id)).where(CanteenSubmission.survey_id == CanteenSurvey.id).scalar_subquery()
        rows = await session.exec(
            select(CanteenSurvey, dish_count, submission_count)
            .where(*conditions)
            .order_by(desc(CanteenSurvey.service_date), desc(CanteenSurvey.created_at))
            .offset((params.page - 1) * params.page_size).limit(params.page_size)
        )
        return [(survey, int(dishes or 0), int(submissions or 0)) for survey, dishes, submissions in rows.all()], total

    async def survey(self, session: AsyncSession, survey_id: UUID, scope: list[Any] | None = None, for_update: bool = False) -> CanteenSurvey | None:
        statement = select(CanteenSurvey).where(CanteenSurvey.id == survey_id, *(scope or [CanteenSurvey.deleted_at.is_(None)]))
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def survey_by_token(self, session: AsyncSession, token: str) -> CanteenSurvey | None:
        return (await session.exec(select(CanteenSurvey).where(CanteenSurvey.qr_token == token, CanteenSurvey.deleted_at.is_(None)))).first()

    async def survey_dishes(self, session: AsyncSession, survey_id: UUID) -> list[CanteenSurveyDish]:
        return list((await session.exec(select(CanteenSurveyDish).where(CanteenSurveyDish.survey_id == survey_id).order_by(CanteenSurveyDish.sort_no))).all())

    async def replace_survey_dishes(self, session: AsyncSession, survey_id: UUID, rows: list[CanteenSurveyDish]) -> None:
        await session.exec(delete(CanteenSurveyDish).where(CanteenSurveyDish.survey_id == survey_id))
        for row in rows:
            row.survey_id = survey_id
            session.add(row)
        await session.flush()

    async def submissions(self, session: AsyncSession, survey_id: UUID) -> list[CanteenSubmission]:
        return list((await session.exec(select(CanteenSubmission).where(CanteenSubmission.survey_id == survey_id).order_by(CanteenSubmission.submitted_at))).all())

    async def has_submissions(self, session: AsyncSession, survey_id: UUID) -> bool:
        statement = select(CanteenSubmission.id).where(CanteenSubmission.survey_id == survey_id).limit(1)
        return (await session.exec(statement)).first() is not None

    async def ratings(self, session: AsyncSession, submission_ids: list[UUID]) -> list[CanteenDishRating]:
        if not submission_ids:
            return []
        return list((await session.exec(select(CanteenDishRating).where(CanteenDishRating.submission_id.in_(submission_ids)))).all())

    async def student_profiles(self, session: AsyncSession, student_ids: list[UUID]) -> dict[UUID, dict[str, str]]:
        if not student_ids:
            return {}
        rows = (
            await session.exec(
                select(EduStudent.id, EduStudent.student_no, MdPerson.full_name)
                .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
                .where(
                    EduStudent.id.in_(student_ids),
                    EduStudent.deleted_at.is_(None),
                    MdPerson.deleted_at.is_(None),
                )
            )
        ).all()
        return {
            student_id: {"student_no": student_no, "student_name": student_name}
            for student_id, student_no, student_name in rows
        }

    async def submission(self, session: AsyncSession, survey_id: UUID, student_id: UUID, for_update: bool = False) -> CanteenSubmission | None:
        statement = select(CanteenSubmission).where(CanteenSubmission.survey_id == survey_id, CanteenSubmission.student_id == student_id)
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def save_submission(self, session: AsyncSession, submission: CanteenSubmission, ratings: list[CanteenDishRating]) -> None:
        session.add(submission)
        await session.flush()
        await session.exec(delete(CanteenDishRating).where(CanteenDishRating.submission_id == submission.id))
        for rating in ratings:
            rating.submission_id = submission.id
            session.add(rating)
        await session.flush()

    async def student_context(
        self,
        session: AsyncSession,
        party_id: UUID | None,
        day: date,
        org_id: UUID | None,
        *, user_id: UUID,
    ):
        if not party_id or not org_id:
            return None
        student = (
            await session.exec(
                select(EduStudent)
                .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
                .join(SysUser, SysUser.id == MdPerson.user_id)
                .join(SysOrg, SysOrg.id == EduStudent.org_id)
                .where(
                    EduStudent.party_id == party_id,
                    EduStudent.org_id == org_id,
                    SysUser.id == user_id,
                    *_active_student_account_conditions(),
                    SysOrg.is_active.is_(True), SysOrg.deleted_at.is_(None),
                    SysOrg.org_type_code.in_((*SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS)),
                )
            )
        ).first()
        if not student:
            return None
        row = (
            await session.exec(
                select(EduClassMember, EduClass)
                .join(EduClass, EduClass.id == EduClassMember.class_id)
                .where(
                    EduClassMember.student_id == student.id,
                    EduClassMember.valid_from <= day,
                    or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > day),
                    EduClass.deleted_at.is_(None),
                )
                .order_by(EduClassMember.valid_from.desc())
                .limit(1)
            )
        ).first()
        return student, (row[1] if row else None)

    async def mobile_surveys(self, session: AsyncSession, org_id: UUID | None, student_id: UUID) -> list[tuple[CanteenSurvey, int, CanteenSubmission | None]]:
        if org_id is None:
            return []
        coverage = _organization_coverage()
        dish_count = select(func.count(CanteenSurveyDish.id)).where(CanteenSurveyDish.survey_id == CanteenSurvey.id).scalar_subquery()
        statement = (
            select(CanteenSurvey, dish_count, CanteenSubmission)
            .join(CanteenSubmission, (CanteenSubmission.survey_id == CanteenSurvey.id) & (CanteenSubmission.student_id == student_id), isouter=True)
            .where(CanteenSurvey.status_code.in_(["published", "closed"]), CanteenSurvey.deleted_at.is_(None))
            .order_by(desc(CanteenSurvey.service_date), desc(CanteenSurvey.start_at))
            .limit(100)
        )
        statement = statement.where(CanteenSurvey.org_id.in_(
            select(coverage.c.survey_org_id).where(coverage.c.student_org_id == org_id)
        ))
        return [(survey, int(count or 0), submission) for survey, count, submission in (await session.exec(statement)).all()]

    async def upsert_sale(self, session: AsyncSession, sale: CanteenSale) -> bool:
        existing = (
            await session.exec(
                select(CanteenSale).where(
                    CanteenSale.org_id == sale.org_id,
                    CanteenSale.service_date == sale.service_date,
                    CanteenSale.meal_type_code == sale.meal_type_code,
                    CanteenSale.dish_id == sale.dish_id,
                )
            )
        ).first()
        if existing:
            existing.supplied_quantity = sale.supplied_quantity
            existing.sold_quantity = sale.sold_quantity
            existing.remaining_quantity = sale.remaining_quantity
            existing.updated_by = sale.updated_by
            existing.updated_at = sale.updated_at
            session.add(existing)
            return False
        session.add(sale)
        return True

    async def list_sales(self, session: AsyncSession, query: AnalyticsQuery, scope: list[Any]) -> list[tuple[CanteenSale, CanteenDish]]:
        conditions = list(scope)
        if query.date_from:
            conditions.append(CanteenSale.service_date >= query.date_from)
        if query.date_to:
            conditions.append(CanteenSale.service_date <= query.date_to)
        if query.meal_type_code:
            conditions.append(CanteenSale.meal_type_code == query.meal_type_code)
        if query.dish_id:
            conditions.append(CanteenSale.dish_id == query.dish_id)
        rows = await session.exec(
            select(CanteenSale, CanteenDish).join(CanteenDish, CanteenDish.id == CanteenSale.dish_id).where(*conditions).order_by(desc(CanteenSale.service_date))
        )
        return list(rows.all())

    async def analytics_surveys(self, session: AsyncSession, query: AnalyticsQuery, scope: list[Any]) -> list[CanteenSurvey]:
        conditions = [*scope, CanteenSurvey.status_code.in_(["published", "closed"])]
        if query.date_from:
            conditions.append(CanteenSurvey.service_date >= query.date_from)
        if query.date_to:
            conditions.append(CanteenSurvey.service_date <= query.date_to)
        if query.meal_type_code:
            conditions.append(CanteenSurvey.meal_type_code == query.meal_type_code)
        if query.dish_id:
            conditions.append(CanteenSurvey.id.in_(select(CanteenSurveyDish.survey_id).where(CanteenSurveyDish.dish_id == query.dish_id)))
        return list((await session.exec(select(CanteenSurvey).where(*conditions).order_by(CanteenSurvey.service_date))).all())


repository = CanteenRepository()
