"""PC选择列表的显式列、范围条件与同条件分页计数。"""

from sqlalchemy import func, or_
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions

from .training_direction_models import EduTrainingDirection as Direction
from .curriculum_models import EduCurriculum as Curriculum, EduCurriculumVersion as Version
from .curriculum_models import EduCurriculumChapter as Chapter
from .curriculum_models import EduCurriculumCategory as Category, EduCurriculumItem as Item
from .curriculum_models import EduCurriculumCell as Cell
from .curriculum_models import EduCurriculumSegment as Segment
from .curriculum_models import EduCurriculumWeekRange as WeekRange
from .curriculum_models import EduCurriculumFusion as Fusion
from .curriculum_models import EduCurriculumChoiceGroup as ChoiceGroup
from .curriculum_models import EduCurriculumChoiceMember as ChoiceMember
from .curriculum_models import EduCurriculumChoiceBinding as ChoiceBinding


class CurriculumQueryRepository:
    async def choice_binding_page(self, session, user, permission, org_id, version_id, segment_id, *, page, page_size):
        columns = (ChoiceBinding.id, ChoiceBinding.org_id, ChoiceBinding.version_id, ChoiceBinding.segment_id, ChoiceBinding.group_id)
        conditions = (ChoiceBinding.org_id == org_id, ChoiceBinding.version_id == version_id, ChoiceBinding.segment_id == segment_id,
                      *scoped_conditions(ChoiceBinding, user, permission))
        return await self._content_page(session, ChoiceBinding, columns, conditions, (ChoiceBinding.id,), page=page, page_size=page_size)

    async def choice_member_page(self, session, user, permission, org_id, version_id, group_id, *, page, page_size):
        columns = (ChoiceMember.id, ChoiceMember.org_id, ChoiceMember.version_id, ChoiceMember.group_id,
                   ChoiceMember.item_id, ChoiceMember.is_active, ChoiceMember.sort_no)
        conditions = (ChoiceMember.org_id == org_id, ChoiceMember.version_id == version_id, ChoiceMember.group_id == group_id,
                      *scoped_conditions(ChoiceMember, user, permission))
        return await self._content_page(session, ChoiceMember, columns, conditions,
            (ChoiceMember.sort_no, ChoiceMember.id), page=page, page_size=page_size)

    async def choice_group_page(self, session, user, permission, org_id, version_id, *, page, page_size):
        columns = (ChoiceGroup.id, ChoiceGroup.org_id, ChoiceGroup.version_id, ChoiceGroup.group_no, ChoiceGroup.group_name,
                   ChoiceGroup.min_item_count, ChoiceGroup.min_hours, ChoiceGroup.min_credits, ChoiceGroup.arrangement_text, ChoiceGroup.sort_no)
        conditions = (ChoiceGroup.org_id == org_id, ChoiceGroup.version_id == version_id,
                      *scoped_conditions(ChoiceGroup, user, permission))
        return await self._content_page(session, ChoiceGroup, columns, conditions,
            (ChoiceGroup.sort_no, ChoiceGroup.group_no, ChoiceGroup.id), page=page, page_size=page_size)

    async def fusion_page(self, session, user, permission, org_id, version_id, segment_id, *, page, page_size):
        columns = (Fusion.id, Fusion.org_id, Fusion.version_id, Fusion.segment_id, Fusion.carrier_item_id,
                   Fusion.counting_rule_code, Fusion.credit_counting_rule_code, Fusion.activity_requirements_text)
        conditions = (Fusion.org_id == org_id, Fusion.version_id == version_id, Fusion.segment_id == segment_id,
                      *scoped_conditions(Fusion, user, permission))
        return await self._content_page(session, Fusion, columns, conditions, (Fusion.id,), page=page, page_size=page_size)

    async def week_range_page(self, session, user, permission, org_id, version_id, segment_id, *, page, page_size):
        columns = (WeekRange.id, WeekRange.org_id, WeekRange.version_id, WeekRange.segment_id,
                   WeekRange.start_week, WeekRange.end_week, WeekRange.week_pattern_code)
        conditions = (WeekRange.org_id == org_id, WeekRange.version_id == version_id, WeekRange.segment_id == segment_id,
                      *scoped_conditions(WeekRange, user, permission))
        return await self._content_page(session, WeekRange, columns, conditions, (WeekRange.id,), page=page, page_size=page_size)

    async def _content_page(self, session, model, columns, conditions, order, *, page, page_size):
        total = (await session.exec(select(func.count()).select_from(model).where(*conditions))).one()
        statement = (select(*columns).where(*conditions).order_by(*order)
                     .offset((page - 1) * page_size).limit(page_size))
        return (await session.exec(statement)).all(), total

    async def segment_page(self, session, user, permission, org_id, version_id, cell_id, *, page, page_size):
        columns = (Segment.id, Segment.org_id, Segment.version_id, Segment.cell_id, Segment.segment_no,
                   Segment.planned_total_hours, Segment.sort_no, Segment.implementation_form_code,
                   Segment.weekly_quantity, Segment.weekly_unit_code, Segment.practice_weeks, Segment.practice_hours_per_week)
        conditions = (Segment.org_id == org_id, Segment.version_id == version_id, Segment.cell_id == cell_id,
                      *scoped_conditions(Segment, user, permission))
        return await self._content_page(session, Segment, columns, conditions,
            (Segment.sort_no, Segment.segment_no, Segment.id), page=page, page_size=page_size)

    async def cell_page(self, session, user, permission, org_id, version_id, item_id, *, page, page_size):
        columns = (Cell.id, Cell.org_id, Cell.version_id, Cell.item_id, Cell.semester_no,
                   Cell.semantic_code, Cell.annotation_text)
        conditions = (Cell.org_id == org_id, Cell.version_id == version_id, Cell.item_id == item_id,
                      *scoped_conditions(Cell, user, permission))
        total = (await session.exec(select(func.count()).select_from(Cell).where(*conditions))).one()
        statement = (select(*columns).where(*conditions).order_by(Cell.semester_no, Cell.id)
                     .offset((page - 1) * page_size).limit(page_size))
        return (await session.exec(statement)).all(), total

    async def category_page(self, session, user, permission, org_id, version_id, *, page, page_size):
        columns = (Category.id, Category.org_id, Category.version_id, Category.parent_id,
                   Category.category_no, Category.category_name, Category.sort_no)
        conditions = (Category.org_id == org_id, Category.version_id == version_id,
                      *scoped_conditions(Category, user, permission))
        total = (await session.exec(select(func.count()).select_from(Category).where(*conditions))).one()
        statement = (select(*columns).where(*conditions).order_by(Category.sort_no, Category.category_no, Category.id)
                     .offset((page - 1) * page_size).limit(page_size))
        return (await session.exec(statement)).all(), total

    async def item_page(self, session, user, permission, org_id, version_id, *, page, page_size):
        columns = (Item.id, Item.org_id, Item.version_id, Item.item_no, Item.course_id, Item.course_name_snapshot,
                   Item.total_hours, Item.credits, Item.sort_no, Item.course_nature_code, Item.content_text,
                   Item.assessment_text, Item.category_id, Item.theory_hours, Item.practice_hours)
        conditions = (Item.org_id == org_id, Item.version_id == version_id,
                      *scoped_conditions(Item, user, permission))
        total = (await session.exec(select(func.count()).select_from(Item).where(*conditions))).one()
        statement = (select(*columns).where(*conditions).order_by(Item.sort_no, Item.item_no, Item.id)
                     .offset((page - 1) * page_size).limit(page_size))
        return (await session.exec(statement)).all(), total

    async def chapter_page(self, session, user, permission, org_id, version_id, *, page, page_size):
        columns = (Chapter.id, Chapter.org_id, Chapter.version_id, Chapter.chapter_no,
                   Chapter.section_key, Chapter.title, Chapter.body_text, Chapter.sort_no)
        conditions = (Chapter.org_id == org_id, Chapter.version_id == version_id,
                      *scoped_conditions(Chapter, user, permission))
        total = (await session.exec(select(func.count()).select_from(Chapter).where(*conditions))).one()
        statement = (select(*columns).where(*conditions).order_by(Chapter.sort_no, Chapter.chapter_no, Chapter.id)
                     .offset((page - 1) * page_size).limit(page_size))
        return (await session.exec(statement)).all(), total

    async def _page(self, session, model, columns, conditions, number, *, page, page_size, q, search):
        if q:
            # SQLAlchemy escapes %, _ and its escape character; values remain bound parameters.
            conditions = (*conditions, or_(*(column.icontains(q, autoescape=True) for column in search)))
        total = (await session.exec(select(func.count()).select_from(model).where(*conditions))).one()
        statement = (select(*columns).where(*conditions).order_by(number, model.id)
                     .offset((page - 1) * page_size).limit(page_size))
        return (await session.exec(statement)).all(), total

    async def directions(self, session, user, permission, org_id, major_id, *, page, page_size, q, is_active):
        columns = (Direction.id, Direction.org_id, Direction.major_id, Direction.direction_no,
                   Direction.direction_name, Direction.is_active, Direction.revision)
        conditions = (Direction.org_id == org_id, Direction.major_id == major_id,
                      *scoped_conditions(Direction, user, permission))
        if is_active is not None:
            conditions = (*conditions, Direction.is_active == is_active)
        return await self._page(session, Direction, columns, conditions, Direction.direction_no,
                                page=page, page_size=page_size, q=q,
                                search=(Direction.direction_no, Direction.direction_name))

    async def curricula(self, session, user, permission, org_id, direction_id, *, page, page_size, q):
        columns = (Curriculum.id, Curriculum.org_id, Curriculum.direction_id, Curriculum.curriculum_no)
        conditions = (Curriculum.org_id == org_id, Curriculum.direction_id == direction_id,
                      *scoped_conditions(Curriculum, user, permission))
        return await self._page(session, Curriculum, columns, conditions, Curriculum.curriculum_no,
                                page=page, page_size=page_size, q=q, search=(Curriculum.curriculum_no,))

    async def versions(self, session, user, permission, org_id, curriculum_id, *, page, page_size, q):
        columns = (Version.id, Version.org_id, Version.curriculum_id, Version.version_no,
                   Version.revision, Version.title, Version.direction_name_snapshot, Version.semester_count,
                   Version.duration_years, Version.formulation_date, Version.status_code, Version.is_internal_demo)
        conditions = (Version.org_id == org_id, Version.curriculum_id == curriculum_id,
                      *scoped_conditions(Version, user, permission))
        return await self._page(session, Version, columns, conditions, Version.version_no,
                                page=page, page_size=page_size, q=q, search=(Version.version_no, Version.title))


repository = CurriculumQueryRepository()
