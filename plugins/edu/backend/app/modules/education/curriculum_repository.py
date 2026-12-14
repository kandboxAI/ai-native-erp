"""方案与版本的范围过滤、列读取、持久化和条件修订。"""

from sqlalchemy import update
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.framework.db.models import utc_now

from .curriculum_models import EduCurriculum as Curriculum, EduCurriculumVersion as Version
from .curriculum_models import EduCurriculumChapter as Chapter
from .curriculum_models import EduCurriculumItem as Item
from .curriculum_models import EduCurriculumCategory as Category
from .curriculum_models import EduCurriculumCell as Cell
from .curriculum_models import EduCurriculumSegment as Segment
from .curriculum_models import EduCurriculumWeekRange as WeekRange
from .models import EduCourse as Course


from .curriculum_models import EduCurriculumFusion as Fusion


from .curriculum_models import EduCurriculumChoiceGroup as ChoiceGroup


from .curriculum_models import EduCurriculumChoiceMember as ChoiceMember


from .curriculum_models import EduCurriculumChoiceBinding as ChoiceBinding


class CurriculumRepository:
    async def persist_copy(self, session, plan, actor_id):
        """内部已校验计划按复合FK拓扑持久化；无授权替代、提交或局部回滚。"""
        from dataclasses import asdict
        from .curriculum_copy_types import SOURCE_TABLES
        models = {key: model for key, model, _ in SOURCE_TABLES}

        def audited(model, values):
            return model(**values, created_by=actor_id, updated_by=actor_id, flex_form={})

        session.add(audited(Version, asdict(plan.version)))
        await session.flush()
        for batch in plan.batches:
            for row in batch.rows:
                session.add(audited(models[batch.table_key], row._asdict()))
            # Categories can have multiple parent-before-child batches. Never merge them.
            await session.flush()

    async def copy_source_rows(self, session, user, permission, org_id, version_id, table_key, *, limit):
        """整版本有界显式列；独立读表，不以JOIN丢掉孤儿/空关系。"""
        from .curriculum_copy_types import SOURCE_TABLES
        _, model, projection = next(spec for spec in SOURCE_TABLES if spec[0] == table_key)
        statement = select(*(getattr(model, name) for name in projection._fields), model.flex_form).where(
            model.org_id == org_id, model.version_id == version_id,
            *scoped_conditions(model, user, permission)).order_by(model.id).limit(limit)
        return (await session.exec(statement)).all()

    async def copy_source_extension(self, session, user, permission, org_id, version_id):
        statement = select(Version.id, Version.flex_form).where(
            Version.id == version_id, Version.org_id == org_id,
            *scoped_conditions(Version, user, permission))
        return (await session.exec(statement)).one_or_none()

    async def choice_bindings(self, session, user, permission, org_id, version_id, segment_id, *, identifier=None):
        statement = select(ChoiceBinding.id, ChoiceBinding.org_id, ChoiceBinding.version_id, ChoiceBinding.segment_id,
                           ChoiceBinding.group_id).where(
            ChoiceBinding.org_id == org_id, ChoiceBinding.version_id == version_id, ChoiceBinding.segment_id == segment_id,
            *scoped_conditions(ChoiceBinding, user, permission))
        if identifier is not None:
            statement = statement.where(ChoiceBinding.id == identifier)
        return (await session.exec(statement.order_by(ChoiceBinding.id))).all()

    async def change_choice_binding(self, session, row, values, actor_id):
        result = await session.exec(update(ChoiceBinding).where(
            ChoiceBinding.id == row.id, ChoiceBinding.org_id == row.org_id, ChoiceBinding.version_id == row.version_id,
            ChoiceBinding.segment_id == row.segment_id,
        ).values(**values, updated_at=utc_now(), updated_by=actor_id)
            .execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1

    async def choice_members(self, session, user, permission, org_id, version_id, group_id, *, identifier=None):
        statement = select(ChoiceMember.id, ChoiceMember.org_id, ChoiceMember.version_id, ChoiceMember.group_id,
                           ChoiceMember.item_id, ChoiceMember.is_active, ChoiceMember.sort_no).where(
            ChoiceMember.org_id == org_id, ChoiceMember.version_id == version_id, ChoiceMember.group_id == group_id,
            *scoped_conditions(ChoiceMember, user, permission))
        if identifier is not None:
            statement = statement.where(ChoiceMember.id == identifier)
        return (await session.exec(statement.order_by(ChoiceMember.sort_no, ChoiceMember.id))).all()

    async def change_choice_member(self, session, row, values, actor_id):
        result = await session.exec(update(ChoiceMember).where(
            ChoiceMember.id == row.id, ChoiceMember.org_id == row.org_id, ChoiceMember.version_id == row.version_id,
            ChoiceMember.group_id == row.group_id, ChoiceMember.item_id == row.item_id,
        ).values(**values, updated_at=utc_now(), updated_by=actor_id)
            .execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1

    async def choice_groups(self, session, user, permission, org_id, version_id, *, identifier=None):
        statement = select(ChoiceGroup.id, ChoiceGroup.org_id, ChoiceGroup.version_id, ChoiceGroup.group_no,
                           ChoiceGroup.group_name, ChoiceGroup.min_item_count, ChoiceGroup.min_hours,
                           ChoiceGroup.min_credits, ChoiceGroup.arrangement_text, ChoiceGroup.sort_no).where(
            ChoiceGroup.org_id == org_id, ChoiceGroup.version_id == version_id,
            *scoped_conditions(ChoiceGroup, user, permission))
        if identifier is not None:
            statement = statement.where(ChoiceGroup.id == identifier)
        return (await session.exec(statement.order_by(
            ChoiceGroup.sort_no, ChoiceGroup.group_no, ChoiceGroup.id))).all()

    async def change_choice_group(self, session, row, values, actor_id):
        result = await session.exec(update(ChoiceGroup).where(
            ChoiceGroup.id == row.id, ChoiceGroup.org_id == row.org_id, ChoiceGroup.version_id == row.version_id,
        ).values(**values, updated_at=utc_now(), updated_by=actor_id)
            .execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1

    async def fusions(self, session, user, permission, org_id, version_id, segment_id, *, identifier=None):
        statement = select(Fusion.id, Fusion.org_id, Fusion.version_id, Fusion.segment_id,
                           Fusion.carrier_item_id, Fusion.counting_rule_code, Fusion.credit_counting_rule_code,
                           Fusion.activity_requirements_text).where(
            Fusion.org_id == org_id, Fusion.version_id == version_id, Fusion.segment_id == segment_id,
            *scoped_conditions(Fusion, user, permission))
        if identifier is not None:
            statement = statement.where(Fusion.id == identifier)
        return (await session.exec(statement.order_by(Fusion.id))).all()

    async def fusion_edges(self, session, user, permission, org_id, version_id):
        # 调用者先证明具有完整组织范围；仍逐表过滤，不返回隐藏边或审计人。
        statement = select(Fusion.id, Cell.item_id.label("source_item_id"), Fusion.carrier_item_id,
                           Segment.cell_id, Segment.id.label("segment_id")).join(
            Segment, (Segment.id == Fusion.segment_id) & (Segment.version_id == Fusion.version_id)
            & (Segment.org_id == Fusion.org_id)).join(
            Cell, (Cell.id == Segment.cell_id) & (Cell.version_id == Segment.version_id)
            & (Cell.org_id == Segment.org_id)).where(
            Fusion.org_id == org_id, Fusion.version_id == version_id, Fusion.carrier_item_id.is_not(None),
            *scoped_conditions(Fusion, user, permission), *scoped_conditions(Segment, user, permission),
            *scoped_conditions(Cell, user, permission))
        return (await session.exec(statement)).all()

    async def change_fusion(self, session, row, values, actor_id):
        result = await session.exec(update(Fusion).where(
            Fusion.id == row.id, Fusion.org_id == row.org_id, Fusion.version_id == row.version_id,
            Fusion.segment_id == row.segment_id,
        ).values(**values, updated_at=utc_now(), updated_by=actor_id)
            .execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1

    async def week_ranges(self, session, user, permission, org_id, version_id, segment_id, *, identifier=None):
        statement = select(WeekRange.id, WeekRange.org_id, WeekRange.version_id, WeekRange.segment_id,
                           WeekRange.start_week, WeekRange.end_week, WeekRange.week_pattern_code).where(
            WeekRange.org_id == org_id, WeekRange.version_id == version_id, WeekRange.segment_id == segment_id,
            *scoped_conditions(WeekRange, user, permission))
        if identifier is not None:
            statement = statement.where(WeekRange.id == identifier)
        return (await session.exec(statement.order_by(WeekRange.id))).all()

    async def change_week_range(self, session, row, values, actor_id):
        result = await session.exec(update(WeekRange).where(
            WeekRange.id == row.id, WeekRange.org_id == row.org_id,
            WeekRange.version_id == row.version_id, WeekRange.segment_id == row.segment_id,
        ).values(**values, updated_at=utc_now(), updated_by=actor_id)
            .execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1

    async def segments(self, session, user, permission, org_id, version_id, cell_id, *, identifier=None):
        statement = select(Segment.id, Segment.org_id, Segment.version_id, Segment.cell_id,
                           Segment.segment_no, Segment.planned_total_hours, Segment.sort_no,
                           Segment.implementation_form_code, Segment.weekly_quantity, Segment.weekly_unit_code,
                           Segment.practice_weeks, Segment.practice_hours_per_week).where(
            Segment.org_id == org_id, Segment.version_id == version_id, Segment.cell_id == cell_id,
            *scoped_conditions(Segment, user, permission))
        if identifier is not None:
            statement = statement.where(Segment.id == identifier)
        return (await session.exec(statement.order_by(Segment.sort_no, Segment.segment_no, Segment.id))).all()

    async def change_segment(self, session, row, values, actor_id):
        result = await session.exec(update(Segment).where(
            Segment.id == row.id, Segment.org_id == row.org_id, Segment.version_id == row.version_id,
            Segment.cell_id == row.cell_id,
        ).values(**values, updated_at=utc_now(), updated_by=actor_id)
            .execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1

    async def cells(self, session, user, permission, org_id, version_id, item_id, *, identifier=None):
        statement = select(Cell.id, Cell.org_id, Cell.version_id, Cell.item_id, Cell.semester_no,
                           Cell.semantic_code, Cell.annotation_text).where(
            Cell.org_id == org_id, Cell.version_id == version_id, Cell.item_id == item_id,
            *scoped_conditions(Cell, user, permission))
        if identifier is not None:
            statement = statement.where(Cell.id == identifier)
        return (await session.exec(statement.order_by(Cell.semester_no, Cell.id))).all()

    async def change_cell(self, session, row, values, actor_id):
        result = await session.exec(update(Cell).where(
            Cell.id == row.id, Cell.org_id == row.org_id, Cell.version_id == row.version_id,
            Cell.item_id == row.item_id,
        ).values(**values, updated_at=utc_now(), updated_by=actor_id)
            .execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1

    async def categories(self, session, user, permission, org_id, version_id, *, identifier=None):
        statement = select(Category.id, Category.org_id, Category.version_id, Category.parent_id,
                           Category.category_no, Category.category_name, Category.sort_no).where(
            Category.org_id == org_id, Category.version_id == version_id,
            *scoped_conditions(Category, user, permission))
        if identifier is not None:
            statement = statement.where(Category.id == identifier)
        return (await session.exec(statement.order_by(
            Category.sort_no, Category.category_no, Category.id))).all()

    async def change_category(self, session, row, values, actor_id):
        result = await session.exec(update(Category).where(
            Category.id == row.id, Category.org_id == row.org_id, Category.version_id == row.version_id,
        ).values(**values, updated_at=utc_now(), updated_by=actor_id)
            .execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1

    async def course(self, session, user, permission, org_id, identifier, *, lock=False):
        statement = select(Course.id, Course.course_name, Course.is_active).where(
            Course.id == identifier, Course.org_id == org_id,
            *scoped_conditions(Course, user, permission))
        if lock:
            statement = statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def items(self, session, user, permission, org_id, version_id, *, identifier=None):
        statement = select(Item.id, Item.org_id, Item.version_id, Item.item_no, Item.course_id,
                           Item.course_name_snapshot, Item.total_hours, Item.credits, Item.sort_no,
                           Item.course_nature_code, Item.content_text, Item.assessment_text, Item.category_id,
                           Item.theory_hours, Item.practice_hours).where(
            Item.org_id == org_id, Item.version_id == version_id,
            *scoped_conditions(Item, user, permission))
        if identifier is not None:
            statement = statement.where(Item.id == identifier)
        return (await session.exec(statement.order_by(Item.sort_no, Item.item_no, Item.id))).all()

    async def change_item(self, session, row, values, actor_id):
        result = await session.exec(update(Item).where(
            Item.id == row.id, Item.org_id == row.org_id, Item.version_id == row.version_id,
        ).values(**values, updated_at=utc_now(), updated_by=actor_id)
            .execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1

    async def curriculum(self, session, user, permission, org_id, identifier, *, lock=False):
        statement = select(Curriculum.id, Curriculum.org_id, Curriculum.direction_id,
                           Curriculum.curriculum_no).where(
            Curriculum.id == identifier, Curriculum.org_id == org_id,
            *scoped_conditions(Curriculum, user, permission))
        if lock:
            statement = statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def version(self, session, user, permission, org_id, identifier, *, lock=False):
        columns = (Version.id, Version.org_id, Version.curriculum_id, Version.version_no,
                   Version.revision, Version.title, Version.direction_name_snapshot,
                   Version.semester_count, Version.duration_years, Version.formulation_date,
                   Version.status_code, Version.is_internal_demo)
        statement = select(*columns).where(Version.id == identifier, Version.org_id == org_id,
                                           *scoped_conditions(Version, user, permission))
        if lock:
            statement = statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def add(self, session, row):
        session.add(row)
        await session.flush()

    async def chapters(self, session, user, permission, org_id, version_id, *, identifier=None):
        statement = select(Chapter.id, Chapter.org_id, Chapter.version_id, Chapter.chapter_no,
                           Chapter.section_key, Chapter.title, Chapter.body_text, Chapter.sort_no).where(
            Chapter.org_id == org_id, Chapter.version_id == version_id,
            *scoped_conditions(Chapter, user, permission))
        if identifier is not None:
            statement = statement.where(Chapter.id == identifier)
        return (await session.exec(statement.order_by(Chapter.sort_no, Chapter.chapter_no, Chapter.id))).all()

    async def change_chapter(self, session, row, values, actor_id):
        result = await session.exec(update(Chapter).where(
            Chapter.id == row.id, Chapter.org_id == row.org_id, Chapter.version_id == row.version_id,
        ).values(**values, updated_at=utc_now(), updated_by=actor_id)
            .execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1

    async def change(self, session, row, values, actor_id):
        result = await session.exec(update(Version).where(
            Version.id == row.id, Version.org_id == row.org_id,
            Version.revision == row.revision, Version.status_code == "draft",
        ).values(**values, revision=row.revision + 1, updated_at=utc_now(),
                 updated_by=actor_id).execution_options(synchronize_session=False))
        await session.flush()
        return result.rowcount == 1


repository = CurriculumRepository()
