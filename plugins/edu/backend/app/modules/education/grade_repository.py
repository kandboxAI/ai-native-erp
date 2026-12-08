"""考试与成绩的数据访问（edu_exam、edu_exam_score_sheet、edu_exam_score、edu_exam_score_level_rule、edu_exam_score_history）。"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, false, func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import register_related_scope
from app.framework.datetime_local import local_now
from app.modules.masterdata.models import MdPerson

from .evaluation_support import (
    EvaluationRepositoryBase,
    alive,
    head_teacher_class_ids_subquery,
    taught_offering_ids_subquery,
    teacher_party_condition,
    valid_on,
)
from .grade_models import (
    EduExam,
    EduScore,
    EduScoreHistory,
    EduScoreItemConfig,
    EduScoreItemValue,
    EduScoreLevelRule,
    EduScoreSheet,
)
from .grade_schemas import ExamListQuery, ScoreSheetListQuery
from .scope import _open
from .models import (
    EduAcademicYear,
    EduClass,
    EduClassMajor,
    EduClassMember,
    EduCourse,
    EduCourseOffering,
    EduGuardian,
    EduMajor,
    EduRegistration,
    EduOfferingTeacher,
    EduStudent,
    EduStudentGuardian,
    EduTeacher,
    EduTerm,
)


def _score_sheet_related(table, user: AuthenticatedUser):
    """related 数据范围：本人登记、本人任课、本人任班主任的班级的成绩单。"""
    if user.party_id is None:
        return false()
    return or_(
        teacher_party_condition(table.teacher_id, user),
        table.offering_id.in_(taught_offering_ids_subquery(user)),
        table.offering_id.in_(
            select(EduCourseOffering.id).where(EduCourseOffering.class_id.in_(head_teacher_class_ids_subquery(user)))
        ),
    )


def _score_related(table, user: AuthenticatedUser):
    """related 数据范围：本人（学生）或本人监护的学生的成绩，以及本人可见成绩单上的成绩。"""
    if user.party_id is None:
        return false()
    own_students = select(EduStudent.id).where(EduStudent.party_id == user.party_id)
    return or_(
        table.student_id.in_(own_students),
        table.sheet_id.in_(select(EduScoreSheet.id).where(_score_sheet_related(EduScoreSheet, user))),
    )


register_related_scope("edu_exam_score_sheet", _score_sheet_related)
register_related_scope("edu_exam_score", _score_related)
# 分项配置挂在开课计划上，可见范围与成绩单一致（本人任课 / 本人登记 / 本人当班主任的班）。
register_related_scope(
    "edu_score_item_config",
    lambda t, u: or_(
        t.offering_id.in_(taught_offering_ids_subquery(u)),
        t.offering_id.in_(
            select(EduCourseOffering.id).where(
                EduCourseOffering.class_id.in_(head_teacher_class_ids_subquery(u))
            )
        ),
    ),
)
# 分项得分的可见范围跟随其所属成绩（沿用 _score_related，但表上的定位字段是 score_id）。
register_related_scope(
    "edu_score_item_value",
    lambda t, u: t.score_id.in_(select(EduScore.id).where(_score_related(EduScore, u))),
)


class GradeRepository(EvaluationRepositoryBase):
    async def exam_sheet_lead_teacher(self, session: AsyncSession, offering_id: UUID) -> UUID | None:
        """沿用排考原有当前未结束主讲口径，不推导考试日历史。"""
        from .repository import offering_teachers

        roles = await offering_teachers(session, {offering_id})
        return roles.get(offering_id, {}).get("lead")

    async def exam_sheet_teacher_exists(self, session: AsyncSession, teacher_id: UUID, org_id: UUID) -> bool:
        return (await session.exec(select(EduTeacher.id).where(
            EduTeacher.id == teacher_id, EduTeacher.org_id == org_id, *alive(EduTeacher)
        ))).first() is not None

    async def add_exam_sheet_scores(self, session: AsyncSession, sheet: EduScoreSheet,
                                    student_ids: list[UUID], user_id: UUID) -> None:
        for student_id in student_ids:
            session.add(EduScore(org_id=sheet.org_id, sheet_id=sheet.id, student_id=student_id,
                                 created_by=user_id, updated_by=user_id))
        await session.flush()

    # ───────── 考试 ─────────
    async def list_exams(self, session: AsyncSession, query: ExamListQuery, scope: list[Any]) -> list[EduExam]:
        conditions: list[Any] = [*alive(EduExam), *scope]
        if query.term_id:
            conditions.append(EduExam.term_id == query.term_id)
        if query.exam_type_code:
            conditions.append(EduExam.exam_type_code == query.exam_type_code)
        rows = await session.exec(select(EduExam).where(*conditions).order_by(EduExam.start_date.desc().nulls_last(), EduExam.created_at.desc()))
        return list(rows.all())

    async def exam(self, session: AsyncSession, exam_id: UUID, *, for_update: bool = False) -> EduExam | None:
        statement = select(EduExam).where(EduExam.id == exam_id, *alive(EduExam))
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def exam_has_sheets(self, session: AsyncSession, exam_id: UUID) -> bool:
        return (await session.exec(select(EduScoreSheet.id).where(EduScoreSheet.exam_id == exam_id).limit(1))).first() is not None

    async def term(self, session: AsyncSession, term_id: UUID) -> EduTerm | None:
        return (await session.exec(select(EduTerm).where(EduTerm.id == term_id, *alive(EduTerm)))).first()

    async def term_options(self, session: AsyncSession) -> list[tuple[EduTerm, str | None]]:
        rows = await session.exec(
            select(EduTerm, EduAcademicYear.academic_year_no)
            .join(EduAcademicYear, EduAcademicYear.id == EduTerm.academic_year_id, isouter=True)
            .where(*alive(EduTerm), EduTerm.is_active.is_(True))
            .order_by(EduTerm.is_current.desc(), EduTerm.start_date.desc())
        )
        return list(rows.all())

    # ───────── 等级规则 ─────────
    async def level_rules(self, session: AsyncSession, org_id: UUID | None, day: date) -> list[EduScoreLevelRule]:
        conditions: list[Any] = [*alive(EduScoreLevelRule), *valid_on(EduScoreLevelRule, day)]
        if org_id is not None:
            conditions.append(EduScoreLevelRule.org_id == org_id)
        rows = await session.exec(select(EduScoreLevelRule).where(*conditions).order_by(EduScoreLevelRule.max_score.desc()))
        return list(rows.all())

    async def replace_level_rules(
        self, session: AsyncSession, org_id: UUID, valid_from: date, rows: list[EduScoreLevelRule], user_id: UUID | None
    ) -> None:
        """新规则自 valid_from 起生效：当前规则在前一天失效；同日已建的规则作废。已发布成绩的等级不受影响。"""
        current = (
            await session.exec(
                select(EduScoreLevelRule).where(
                    EduScoreLevelRule.org_id == org_id,
                    *alive(EduScoreLevelRule),
                    or_(EduScoreLevelRule.valid_to.is_(None), EduScoreLevelRule.valid_to >= valid_from),
                )
            )
        ).all()
        for rule in current:
            if rule.valid_from >= valid_from:
                rule.deleted_at = local_now()
                rule.deleted_by = user_id
            else:
                rule.valid_to = valid_from - timedelta(days=1)
            rule.updated_by = user_id
            session.add(rule)
        await session.flush()
        for row in rows:
            session.add(row)
        await session.flush()

    # ───────── 开课计划 ─────────
    async def offering_options(self, session: AsyncSession, *, teacher_id: UUID | None, all_offerings: bool, org_scope: list[Any]):
        statement = (
            select(EduCourseOffering, EduTerm, EduClass, EduCourse)
            .join(EduTerm, EduTerm.id == EduCourseOffering.term_id)
            .join(EduClass, EduClass.id == EduCourseOffering.class_id)
            .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
            .where(*alive(EduCourseOffering), EduCourseOffering.status_code != "disabled", *org_scope)
        )
        if not all_offerings:
            if teacher_id is None:
                return []
            statement = statement.where(
                EduCourseOffering.id.in_(
                    select(EduOfferingTeacher.offering_id).where(EduOfferingTeacher.teacher_id == teacher_id, *alive(EduOfferingTeacher))
                )
            )
        rows = await session.exec(statement.order_by(EduTerm.start_date.desc(), EduClass.class_no, EduCourse.course_no))
        return list(rows.all())

    async def offering(self, session: AsyncSession, offering_id: UUID) -> EduCourseOffering | None:
        return (await session.exec(select(EduCourseOffering).where(EduCourseOffering.id == offering_id, *alive(EduCourseOffering)))).first()

    async def is_offering_teacher(self, session: AsyncSession, offering_id: UUID, teacher_id: UUID) -> bool:
        found = (
            await session.exec(
                select(EduOfferingTeacher.id).where(
                    EduOfferingTeacher.offering_id == offering_id,
                    EduOfferingTeacher.teacher_id == teacher_id,
                    *alive(EduOfferingTeacher),
                ).limit(1)
            )
        ).first()
        return found is not None

    async def offering_by_scope(self, session: AsyncSession, term_id: UUID, class_id: UUID, course_id: UUID) -> EduCourseOffering | None:
        return (
            await session.exec(
                select(EduCourseOffering).where(
                    EduCourseOffering.term_id == term_id,
                    EduCourseOffering.class_id == class_id,
                    EduCourseOffering.course_id == course_id,
                    *alive(EduCourseOffering),
                ).limit(1)
            )
        ).first()

    async def class_by_no(self, session: AsyncSession, class_no: str, org_id: UUID | None = None) -> EduClass | None:
        """按班级号取班级。org_id 必传：班级号只在租户内唯一，跨租户重名时
        不加约束会随机命中其它租户的同名班级（导入成绩会因此报“专业未配置”“找不到开课计划”）。"""
        conditions: list[Any] = [EduClass.class_no == class_no, *alive(EduClass)]
        if org_id is not None:
            conditions.append(EduClass.org_id == org_id)
        return (
            await session.exec(
                select(EduClass).where(*conditions).order_by(EduClass.created_at.desc(), EduClass.id).limit(1)
            )
        ).first()

    async def course_by_no(self, session: AsyncSession, course_no: str, org_id: UUID | None = None) -> EduCourse | None:
        conditions = [EduCourse.course_no == course_no, *alive(EduCourse)]
        if org_id is not None:
            conditions.append(EduCourse.org_id == org_id)
        return (
            await session.exec(
                select(EduCourse).where(*conditions).order_by(EduCourse.created_at.desc(), EduCourse.id).limit(1)
            )
        ).first()

    async def class_majors(self, session: AsyncSession, class_id: UUID) -> list[EduMajor]:
        """班级已关联的全部专业（主专业在前）。这是班级方向组，不是学生本人的专业。"""
        rows = await session.exec(
            select(EduMajor)
            .join(EduClassMajor, EduClassMajor.major_id == EduMajor.id)
            .where(EduClassMajor.class_id == class_id)
            .order_by(EduClassMajor.is_primary.desc(), EduMajor.major_no)
        )
        return list(rows.all())

    async def registration_major(self, session: AsyncSession, student_id: UUID) -> EduMajor | None:
        """学生当前学籍专业。成绩导入按这个核对「所学专业」。"""
        from .repository import open_registration_ids

        return (
            await session.exec(
                select(EduMajor)
                .join(EduRegistration, EduRegistration.major_id == EduMajor.id)
                .where(
                    EduRegistration.student_id == student_id,
                    EduRegistration.id.in_(open_registration_ids()),
                    EduMajor.deleted_at.is_(None),
                )
            )
        ).first()

    async def class_major_name(self, session: AsyncSession, class_id: UUID) -> str | None:
        return (
            await session.exec(
                select(EduMajor.major_name)
                .join(EduClassMajor, EduClassMajor.major_id == EduMajor.id)
                .where(EduClassMajor.class_id == class_id)
                .order_by(EduClassMajor.is_primary.desc())
                .limit(1)
            )
        ).first()

    async def student_in_class_by_name(self, session: AsyncSession, class_id: UUID, name: str, start: date, end: date) -> list[UUID]:
        rows = await session.exec(
            select(EduStudent.id)
            .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id)
            .where(
                EduClassMember.class_id == class_id,
                MdPerson.full_name == name,
                EduClassMember.valid_from <= end,
                or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to >= start),
                *alive(EduStudent, EduClassMember),
            )
            .distinct()
        )
        return list(rows.all())

    # ───────── 成绩单 ─────────
    def _sheet_statement(self, columns, scope: list[Any]):
        return (
            select(*columns)
            .select_from(EduScoreSheet)
            .join(EduCourseOffering, EduCourseOffering.id == EduScoreSheet.offering_id)
            .join(EduExam, EduExam.id == EduScoreSheet.exam_id)
            .join(EduClass, EduClass.id == EduCourseOffering.class_id)
            .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
            .where(*scope)
        )

    async def list_sheets(self, session: AsyncSession, query: ScoreSheetListQuery, scope: list[Any]) -> tuple[list[EduScoreSheet], int]:
        conditions: list[Any] = list(scope)
        if query.status_code:
            conditions.append(EduScoreSheet.status_code == query.status_code)
        if query.term_id:
            conditions.append(EduCourseOffering.term_id == query.term_id)
        if query.exam_id:
            conditions.append(EduScoreSheet.exam_id == query.exam_id)
        if query.class_id:
            conditions.append(EduCourseOffering.class_id == query.class_id)
        if query.course_id:
            conditions.append(EduCourseOffering.course_id == query.course_id)
        if query.exam_type_code:
            conditions.append(EduExam.exam_type_code == query.exam_type_code)
        if query.keyword:
            keyword = f"%{query.keyword.strip()}%"
            conditions.append(
                or_(
                    EduScoreSheet.sheet_no.ilike(keyword),
                    EduClass.class_name.ilike(keyword),
                    EduClass.class_no.ilike(keyword),
                    EduCourse.course_name.ilike(keyword),
                    EduExam.exam_name.ilike(keyword),
                )
            )
        total = (await session.exec(self._sheet_statement([func.count(EduScoreSheet.id)], conditions))).one()
        rows = await session.exec(
            self._sheet_statement([EduScoreSheet], conditions)
            .order_by(EduScoreSheet.updated_at.desc(), EduScoreSheet.id.desc())
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), int(total or 0)

    async def published_sheet_filters(self, session: AsyncSession, scope: list[Any]):
        columns = [EduClass.id, EduClass.class_name, EduCourse.id, EduCourse.course_name]
        statement = self._sheet_statement(columns, [*scope, EduScoreSheet.status_code == "published"])
        return (await session.exec(statement.distinct().order_by(EduClass.class_name, EduCourse.course_name))).all()

    async def sheet(self, session: AsyncSession, sheet_id: UUID, scope: list[Any] | None = None, *, for_update: bool = False) -> EduScoreSheet | None:
        statement = select(EduScoreSheet).where(EduScoreSheet.id == sheet_id)
        if scope:
            statement = self._sheet_statement([EduScoreSheet], [EduScoreSheet.id == sheet_id, *scope])
        if for_update:
            statement = statement.with_for_update(of=EduScoreSheet)
        return (await session.exec(statement)).first()

    async def sheet_by_offering_exam(self, session: AsyncSession, offering_id: UUID, exam_id: UUID, *, for_update: bool = False) -> EduScoreSheet | None:
        statement = select(EduScoreSheet).where(EduScoreSheet.offering_id == offering_id, EduScoreSheet.exam_id == exam_id)
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def draft_import_sheets(self, session: AsyncSession, teacher_id: UUID, exam_id: UUID) -> list[EduScoreSheet]:
        rows = await session.exec(
            select(EduScoreSheet).where(
                EduScoreSheet.teacher_id == teacher_id,
                EduScoreSheet.exam_id == exam_id,
                EduScoreSheet.source_code == "import",
                EduScoreSheet.status_code == "draft",
                EduScoreSheet.published_at.is_(None),
                ~select(EduScoreItemConfig.id).where(
                    EduScoreItemConfig.sheet_id == EduScoreSheet.id,
                    EduScoreItemConfig.deleted_at.is_(None),
                ).exists(),
            )
        )
        return list(rows.all())

    async def delete_sheet(self, session: AsyncSession, sheet: EduScoreSheet) -> None:
        await session.exec(delete(EduScore).where(EduScore.sheet_id == sheet.id))
        await session.delete(sheet)
        await session.flush()

    async def scores(self, session: AsyncSession, sheet_id: UUID) -> list[EduScore]:
        rows = await session.exec(
            select(EduScore)
            .join(EduStudent, EduStudent.id == EduScore.student_id)
            .where(EduScore.sheet_id == sheet_id)
            .order_by(EduStudent.student_no)
        )
        return list(rows.all())

    async def score_counts(self, session: AsyncSession, sheet_ids: list[UUID]) -> dict[UUID, tuple[int, int]]:
        if not sheet_ids:
            return {}
        rows = await session.exec(
            select(
                EduScore.sheet_id,
                func.count(EduScore.id),
                func.count(EduScore.id).filter(or_(EduScore.score_value.is_not(None), EduScore.is_absent.is_(True))),
            )
            .where(EduScore.sheet_id.in_(sheet_ids))
            .group_by(EduScore.sheet_id)
        )
        return {sheet_id: (int(total), int(entered)) for sheet_id, total, entered in rows.all()}

    async def score(self, session: AsyncSession, score_id: UUID, *, for_update: bool = False) -> EduScore | None:
        statement = select(EduScore).where(EduScore.id == score_id)
        if for_update:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def histories(self, session: AsyncSession, sheet_id: UUID, *, page: int, page_size: int):
        statement = (
            select(EduScoreHistory, EduScore.student_id)
            .join(EduScore, EduScore.id == EduScoreHistory.score_id)
            .where(EduScore.sheet_id == sheet_id)
        )
        total = (await session.exec(select(func.count()).select_from(statement.subquery()))).one()
        rows = await session.exec(
            statement.order_by(EduScoreHistory.created_at.desc(), EduScoreHistory.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return rows.all(), total

    # ────────────── 需求 6：成绩分项配置与分项得分 ──────────────

    async def item_configs(self, session: AsyncSession, offering_ids: list[UUID]) -> dict[UUID, list[EduScoreItemConfig]]:
        """读取迁移前按开课计划共享的分项。"""
        ids = [value for value in offering_ids if value]
        if not ids:
            return {}
        rows = (
            await session.exec(
                select(EduScoreItemConfig)
                .where(EduScoreItemConfig.offering_id.in_(ids), EduScoreItemConfig.sheet_id.is_(None),
                       EduScoreItemConfig.deleted_at.is_(None))
                .order_by(EduScoreItemConfig.sort_no, EduScoreItemConfig.item_code)
            )
        ).all()
        grouped: dict[UUID, list[EduScoreItemConfig]] = defaultdict(list)
        for row in rows:
            grouped[row.offering_id].append(row)
        return dict(grouped)

    async def item_configs_for_sheets(
        self, session: AsyncSession, sheets: list[EduScoreSheet],
    ) -> dict[UUID, list[EduScoreItemConfig]]:
        grouped: dict[UUID, list[EduScoreItemConfig]] = {sheet.id: [] for sheet in sheets}
        own = {sheet.id: sheet for sheet in sheets if sheet.has_own_score_item_config}
        if own:
            rows = (await session.exec(
                select(EduScoreItemConfig)
                .where(EduScoreItemConfig.sheet_id.in_(own), EduScoreItemConfig.deleted_at.is_(None))
                .order_by(EduScoreItemConfig.sort_no, EduScoreItemConfig.item_code)
            )).all()
            for row in rows:
                sheet = own[row.sheet_id]
                if row.org_id == sheet.org_id and row.offering_id == sheet.offering_id:
                    grouped[sheet.id].append(row)
        legacy = [sheet for sheet in sheets if not sheet.has_own_score_item_config]
        if legacy:
            shared = await self.item_configs(session, [sheet.offering_id for sheet in legacy])
            for sheet in legacy:
                grouped[sheet.id] = [row for row in shared.get(sheet.offering_id, []) if row.org_id == sheet.org_id]
        return grouped

    async def replace_item_configs(
        self, session: AsyncSession, sheet: EduScoreSheet, previous: list[EduScoreItemConfig],
        configs: list[EduScoreItemConfig], actor_id: UUID,
    ) -> list[EduScoreItemConfig]:
        """只替换本单配置。保留相同类型的 ID，第一次编辑历史配置时复制本单得分。"""
        by_code = {row.item_code: row for row in previous}
        codes = {row.item_code for row in configs}
        now = local_now()
        for row in previous:
            if row.sheet_id == sheet.id and row.item_code not in codes:
                row.deleted_at = now
                row.deleted_by = actor_id
                row.updated_by = actor_id
                session.add(row)

        saved = []
        copied_ids = {}
        for config in configs:
            original = by_code.get(config.item_code)
            if original is not None and original.sheet_id == sheet.id:
                for field in ("item_name", "weight_ratio", "full_score", "sort_no", "is_required", "remark"):
                    setattr(original, field, getattr(config, field))
                original.updated_by = actor_id
                session.add(original)
                saved.append(original)
            else:
                session.add(config)
                saved.append(config)
                if original is not None:
                    copied_ids[original.id] = config.id
        sheet.has_own_score_item_config = True
        sheet.updated_by = actor_id
        session.add(sheet)
        await session.flush()

        if copied_ids:
            values = (await session.exec(
                select(EduScoreItemValue).join(EduScore, EduScore.id == EduScoreItemValue.score_id)
                .where(EduScore.sheet_id == sheet.id, EduScore.org_id == sheet.org_id,
                       EduScoreItemValue.org_id == sheet.org_id, EduScoreItemValue.item_config_id.in_(copied_ids))
            )).all()
            for row in values:
                session.add(EduScoreItemValue(
                    org_id=sheet.org_id, score_id=row.score_id, item_config_id=copied_ids[row.item_config_id],
                    item_name_snapshot=row.item_name_snapshot, item_value=row.item_value, remark=row.remark,
                    created_by=actor_id, updated_by=actor_id,
                ))
            await session.flush()
        return saved

    async def item_values(self, session: AsyncSession, score_ids: list[UUID]) -> dict[UUID, list[EduScoreItemValue]]:
        """成绩 → 分项得分列表（按分项名称快照排序，保证展示稳定）。"""
        ids = [value for value in score_ids if value]
        if not ids:
            return {}
        rows = (
            await session.exec(
                select(EduScoreItemValue)
                .where(EduScoreItemValue.score_id.in_(ids))
                .order_by(EduScoreItemValue.item_config_id)
            )
        ).all()
        grouped: dict[UUID, list[EduScoreItemValue]] = defaultdict(list)
        for row in rows:
            grouped[row.score_id].append(row)
        return dict(grouped)

    async def upsert_item_values(self, session: AsyncSession, rows: list[EduScoreItemValue]) -> None:
        """按 (score_id, item_config_id) 覆盖写分项得分：已存在则改，不存在则插。"""
        if not rows:
            return
        # 复合主键查询用 OR 展开而不是 ``tuple_().in_()``：
        # 后者编译成 POSTCOMPILE 参数，asyncpg 驱动下会抛 ``IndexError: tuple index out of range``。
        condition = or_(*[
            and_(
                EduScoreItemValue.score_id == row.score_id,
                EduScoreItemValue.item_config_id == row.item_config_id,
            )
            for row in rows
        ])
        existing = (await session.exec(select(EduScoreItemValue).where(condition))).all()
        by_key = {(row.score_id, row.item_config_id): row for row in existing}
        for row in rows:
            current = by_key.get((row.score_id, row.item_config_id))
            if current is None:
                session.add(row)
            else:
                current.item_value = row.item_value
                current.item_name_snapshot = row.item_name_snapshot
                current.remark = row.remark
                current.updated_by = row.updated_by
                session.add(current)
        await session.flush()

    async def published_scores(self, session: AsyncSession, student_ids: list[UUID]):
        if not student_ids:
            return []
        rows = await session.exec(
            select(EduScore, EduScoreSheet, EduExam, EduCourse, EduClass, EduTerm)
            .join(EduScoreSheet, EduScoreSheet.id == EduScore.sheet_id)
            .join(EduExam, EduExam.id == EduScoreSheet.exam_id)
            .join(EduCourseOffering, EduCourseOffering.id == EduScoreSheet.offering_id)
            .join(EduCourse, EduCourse.id == EduCourseOffering.course_id)
            .join(EduClass, EduClass.id == EduCourseOffering.class_id)
            .join(EduTerm, EduTerm.id == EduCourseOffering.term_id)
            .where(EduScore.student_id.in_(student_ids), EduScoreSheet.status_code == "published")
            .order_by(EduScoreSheet.published_at.desc(), EduCourse.course_name)
        )
        return list(rows.all())

    async def guarded_student_ids(self, session: AsyncSession, party_id: UUID | None, day: date) -> list[UUID]:
        """本人监护的学生（按监护关系，不按角色）。"""
        if party_id is None:
            return []
        rows = await session.exec(
            select(EduStudent.id)
            .join(EduStudentGuardian, EduStudentGuardian.student_party_id == EduStudent.party_id)
            .join(EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id)
            .where(EduGuardian.party_id == party_id, _open(EduStudentGuardian, day), *alive(EduGuardian, EduStudentGuardian, EduStudent))
        )
        return list(dict.fromkeys(rows.all()))

    async def guardian_user_ids(self, session: AsyncSession, student_ids: list[UUID], day: date) -> list[UUID]:
        if not student_ids:
            return []
        rows = await session.exec(
            select(MdPerson.user_id)
            .join(EduGuardian, EduGuardian.party_id == MdPerson.party_id)
            .join(EduStudentGuardian, EduStudentGuardian.guardian_id == EduGuardian.id)
            .join(EduStudent, EduStudent.party_id == EduStudentGuardian.student_party_id)
            .where(
                EduStudent.id.in_(student_ids),
                EduStudentGuardian.org_id == EduStudent.org_id,
                MdPerson.user_id.is_not(None),
                MdPerson.deleted_at.is_(None),
                EduGuardian.deleted_at.is_(None),
                # 解除绑定会把 valid_to 写为当天，当天起不得再发送通知。
                _open(EduStudentGuardian, day),
            )
        )
        return list(dict.fromkeys(rows.all()))

    async def linked_guardian_count(self, session: AsyncSession, student_ids: list[UUID], day: date) -> int:
        """当前有效监护关系的人数，不论对方有没有登录账号。"""
        if not student_ids:
            return 0
        rows = await session.exec(
            select(EduGuardian.id)
            .join(MdPerson, MdPerson.party_id == EduGuardian.party_id)
            .join(EduStudentGuardian, EduStudentGuardian.guardian_id == EduGuardian.id)
            .join(EduStudent, EduStudent.party_id == EduStudentGuardian.student_party_id)
            .where(
                EduStudent.id.in_(student_ids),
                MdPerson.deleted_at.is_(None),
                EduGuardian.deleted_at.is_(None),
                _open(EduStudentGuardian, day),
            )
        )
        return len(set(rows.all()))


grade_repository = GradeRepository()

__all__ = ["GradeRepository", "grade_repository"]
