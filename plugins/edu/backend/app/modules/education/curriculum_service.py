"""培养方案内部公开草稿能力；成功只flush，异常回滚完整调用者动作。"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import false
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import ensure_org_access, table_scope_condition, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema
from app.modules.dictionary.service import validate_dictionary_item_reference

from .curriculum_models import EduCurriculum, EduCurriculumVersion, EduCurriculumChapter
from .curriculum_models import EduCurriculumItem
from .curriculum_models import EduCurriculumCategory
from .curriculum_models import EduCurriculumCell
from .curriculum_models import EduCurriculumSegment, EduCurriculumWeekRange, EduCurriculumFusion
from .curriculum_models import EduCurriculumChoiceGroup, EduCurriculumChoiceMember, EduCurriculumChoiceBinding
from .models import EduCourse
from .dictionary_specs import CURRICULUM_CELL_SEMANTICS
from .curriculum_repository import repository
from .training_direction_service import (
    read_training_direction, validate_training_direction_for_new_reference,
)

READ_PERMISSION = "education:list"
CREATE_PERMISSION = "education:create"
UPDATE_PERMISSION = "education:update"
_UNSET = object()


async def read_curriculum_section(session, *, current_user, org_id: UUID, version_id: UUID,
                                   expected_revision: int, section: str, page=1, page_size=20, item_id=_UNSET,
                                   cell_id=_UNSET, segment_id=_UNSET, group_id=_UNSET):
    """有界修订一致编辑分区；只接受该分区服务端白名单要求的祖先。"""
    from .curriculum_section_service import read_curriculum_section as read_section
    return await read_section(session, current_user=current_user, org_id=org_id, version_id=version_id,
                                expected_revision=expected_revision, section=section, page=page, page_size=page_size,
                                item_id=item_id, cell_id=cell_id, segment_id=segment_id, group_id=group_id)


async def list_curricula(session, *, current_user, org_id: UUID, direction_id: UUID,
                         page=1, page_size=20, q=None):
    """当前权限可见的方案身份分页，不代表完整图。"""
    from .curriculum_query_service import list_curricula as list_identities
    return await list_identities(session, current_user=current_user, org_id=org_id, direction_id=direction_id,
                                  page=page, page_size=page_size, q=q)


async def list_curriculum_versions(session, *, current_user, org_id: UUID, curriculum_id: UUID,
                                   page=1, page_size=20, q=None):
    """版本按编号文本及UUID稳定分页，不猜最新或批准状态。"""
    from .curriculum_query_service import list_curriculum_versions as list_versions
    return await list_versions(session, current_user=current_user, org_id=org_id, curriculum_id=curriculum_id,
                                page=page, page_size=page_size, q=q)


async def copy_curriculum_version(session, *, current_user, org_id: UUID, source_version_id: UUID,
                                  expected_source_revision: int, version_no: str):
    """同方案完整草稿复制；同事务重读，源不改，成功不commit。"""
    from .curriculum_copy_service import copy_curriculum_version as copy_version
    return await copy_version(session, current_user=current_user, org_id=org_id,
        source_version_id=source_version_id, expected_source_revision=expected_source_revision, version_no=version_no)


async def read_curriculum_copy_source(session, *, current_user, org_id: UUID, source_version_id: UUID,
                                      expected_source_revision: int):
    """完整草稿源内容；复制目标写入另由后续原子动作实现。"""
    from .curriculum_copy_source import read_curriculum_copy_source as read_source
    return await read_source(session, current_user=current_user, org_id=org_id,
                             source_version_id=source_version_id, expected_source_revision=expected_source_revision)

async def read_curriculum_comparison_sources(session, *, current_user, org_id: UUID,
                                             left_version_id: UUID, expected_left_revision: int,
                                             right_version_id: UUID, expected_right_revision: int):
    """同方案双草稿完整只读源；无比较结果，不提交或回滚。"""
    from .curriculum_compare_source import read_curriculum_comparison_sources as read_sources
    return await read_sources(session, current_user=current_user, org_id=org_id,
        left_version_id=left_version_id, expected_left_revision=expected_left_revision,
        right_version_id=right_version_id, expected_right_revision=expected_right_revision)


async def compare_curriculum_versions(session, *, current_user, org_id: UUID,
                                      left_version_id: UUID, expected_left_revision: int,
                                      right_version_id: UUID, expected_right_revision: int,
                                      correspondences=()):
    """同方案完整双草稿比较；只读成功失败均不提交或回滚。"""
    from .curriculum_compare_service import compare_curriculum_versions as compare_versions
    return await compare_versions(session, current_user=current_user, org_id=org_id,
        left_version_id=left_version_id, expected_left_revision=expected_left_revision,
        right_version_id=right_version_id, expected_right_revision=expected_right_revision,
        correspondences=correspondences)


CHAPTER_SECTIONS = frozenset({
    "training_objectives", "occupational_orientation", "course_requirements",
    "teaching_resources", "evaluation_graduation", "supplementary",
})
CELL_SEMANTICS = frozenset(code for code, _ in CURRICULUM_CELL_SEMANTICS["items"])


class CurriculumError(AppException):
    def __init__(self, message, status_code, reason_key):
        super().__init__(message, status_code)
        self.reason_key = reason_key


@dataclass(frozen=True)
class CurriculumReference:
    id: UUID
    org_id: UUID
    direction_id: UUID
    curriculum_no: str


@dataclass(frozen=True)
class CurriculumVersionReference:
    id: UUID
    org_id: UUID
    curriculum_id: UUID
    version_no: str
    revision: int
    title: str
    direction_name_snapshot: str
    semester_count: int
    duration_years: Decimal | None
    formulation_date: date | None
    status_code: str
    is_internal_demo: bool


@dataclass(frozen=True)
class CurriculumChapterReference:
    id: UUID
    org_id: UUID
    version_id: UUID
    chapter_no: str
    section_key: str
    title: str
    body_text: str
    sort_no: int


@dataclass(frozen=True)
class CurriculumChapterView:
    """当前权限可见章节；并非完整审批内容或校方原文。"""
    version: CurriculumVersionReference
    chapters: tuple[CurriculumChapterReference, ...]


@dataclass(frozen=True)
class CurriculumChapterMutation:
    revision: int
    chapter: CurriculumChapterReference


def _invalid():
    return CurriculumError("方案内容的编号、引用、名称、数量、排序、日期或修订号无效", 422, "invalid_payload")


def _unavailable():
    return CurriculumError("培养方案或版本不存在或无权访问", 404, "teaching_reference_unavailable")


def _conflict():
    return CurriculumError("方案版本已被修改，请刷新后重试", 409, "curriculum_revision_conflict")


def _text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit or "\x00" in value:
        raise _invalid()
    return value.strip()


def _header(title, semester_count, duration_years, formulation_date):
    title = _text(title, 256)
    if type(semester_count) is not int or not 1 <= semester_count <= 2147483647:
        raise _invalid()
    if duration_years is not None:
        if type(duration_years) not in (Decimal, str, int):
            raise _invalid()
        try:
            duration_years = Decimal(duration_years)
            if (not duration_years.is_finite() or not 0 < duration_years <= Decimal("9999.99")
                    or duration_years != duration_years.quantize(Decimal("0.01"))):
                raise _invalid()
        except (InvalidOperation, ValueError):
            raise _invalid() from None
    if formulation_date is not None and type(formulation_date) is not date:
        raise _invalid()
    return dict(title=title, semester_count=semester_count, duration_years=duration_years,
                formulation_date=formulation_date)


async def _authorize(user, permission, org_id, identifier, *, chapters=False, items=False, categories=False, cells=False,
                     segments=False, week_ranges=False, fusions=False, choice_groups=False, choice_members=False, choice_bindings=False):
    await require_plugin_enabled("edu")(user)
    if (permission not in user.permissions or get_tenant_schema() != user.tenant_schema
            or not isinstance(user.user_id, UUID)):
        raise CurriculumError("无权访问培养方案", 403, "teaching_permission_denied")
    if not all(isinstance(value, UUID) for value in (org_id, identifier)):
        raise _invalid()
    try:
        models = ((EduCurriculum, EduCurriculumVersion)
                  + ((EduCurriculumChapter,) if chapters else ())
                  + ((EduCurriculumItem,) if items else ())
                  + ((EduCurriculumCell,) if cells else ())
                  + ((EduCurriculumSegment,) if segments else ())
                  + ((EduCurriculumWeekRange,) if week_ranges else ())
                  + ((EduCurriculumFusion,) if fusions else ())
                  + ((EduCurriculumChoiceGroup,) if choice_groups else ())
                  + ((EduCurriculumChoiceMember,) if choice_members else ())
                  + ((EduCurriculumChoiceBinding,) if choice_bindings else ())
                  + ((EduCurriculumCategory,) if categories else ()))
        for model in models:
            condition = table_scope_condition(model, user, permission)
            if condition is not None and condition.compare(false()):
                raise AppException("方案数据范围未配置", 403)
    except AppException as exc:
        raise CurriculumError("培养方案数据范围不支持本操作", 403, "teaching_permission_denied") from exc
    try:
        ensure_org_access(user, org_id, permission)
    except AppException as exc:
        raise _unavailable() from exc


def _clean(session):
    if session.new or session.dirty or session.deleted:
        raise CurriculumError("请先在当前事务保存其他修改，再维护方案", 409, "curriculum_revision_conflict")


async def _curriculum(session, user, permission, org_id, identifier, *, lock=False, new=False):
    row = await repository.curriculum(session, user, permission, org_id, identifier)
    if row is None:
        raise _unavailable()
    if new:
        await validate_training_direction_for_new_reference(
            session, current_user=user, org_id=org_id, direction_id=row.direction_id, lock=lock)
    else:
        await read_training_direction(session, current_user=user, org_id=org_id, direction_id=row.direction_id)
    if lock:
        row = await repository.curriculum(session, user, permission, org_id, identifier, lock=True)
        if row is None:
            raise _unavailable()
    return CurriculumReference(*row)


async def read_curriculum(session, *, current_user, org_id: UUID, curriculum_id: UUID):
    """只读身份；名称/批准/历史矩阵不是本返回值的语义。"""
    await _authorize(current_user, READ_PERMISSION, org_id, curriculum_id)
    with session.no_autoflush:
        return await _curriculum(session, current_user, READ_PERMISSION, org_id, curriculum_id)


async def read_curriculum_version(session, *, current_user, org_id: UUID, version_id: UUID):
    """只读持久列，不刷新、补写或把非draft状态推断成完整批准。"""
    await _authorize(current_user, READ_PERMISSION, org_id, version_id)
    with session.no_autoflush:
        row = await repository.version(session, current_user, READ_PERMISSION, org_id, version_id)
        if row is None:
            raise _unavailable()
        await _curriculum(session, current_user, READ_PERMISSION, org_id, row.curriculum_id)
        return CurriculumVersionReference(*row)


async def _rollback(session, exc):
    await session.rollback()
    if isinstance(exc, IntegrityError):
        raise CurriculumError("方案内容编号重复，或关联已变化，请核对后重试", 409,
                              "curriculum_identity_conflict") from exc


async def _editable_version(session, user, org_id, version_id, expected_revision):
    if type(expected_revision) is not int or expected_revision < 1:
        raise _invalid()
    old = await repository.version(session, user, UPDATE_PERMISSION, org_id, version_id)
    if old is None:
        raise _unavailable()
    await _curriculum(session, user, UPDATE_PERMISSION, org_id, old.curriculum_id, lock=True)
    old = await repository.version(session, user, UPDATE_PERMISSION, org_id, version_id, lock=True)
    if old is None:
        raise _unavailable()
    if old.status_code != "draft":
        raise CurriculumError("此方案版本不可编辑，请创建新版本", 409, "curriculum_version_locked")
    if old.revision != expected_revision:
        raise _conflict()
    return old


async def create_curriculum(session, *, current_user, org_id: UUID, direction_id: UUID,
                            curriculum_no: str) -> CurriculumReference:
    """新稳定身份；不自动创建版本，也不按名称复用其他方向方案。"""
    try:
        await _authorize(current_user, CREATE_PERMISSION, org_id, direction_id)
        _clean(session)
        number = _text(curriculum_no, 64)
        with session.no_autoflush:
            await validate_training_direction_for_new_reference(
                session, current_user=current_user, org_id=org_id, direction_id=direction_id, lock=True)
            row = EduCurriculum(org_id=org_id, direction_id=direction_id, curriculum_no=number,
                                created_by=current_user.user_id, updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumReference(row.id, org_id, direction_id, number)
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def create_curriculum_version(session, *, current_user, org_id: UUID, curriculum_id: UUID,
                                    version_no: str, title: str, semester_count: int,
                                    duration_years=None, formulation_date=None) -> CurriculumVersionReference:
    """显式创建独立元信息草稿；不复制章节/矩阵，不接受状态或批准参数。"""
    try:
        await _authorize(current_user, CREATE_PERMISSION, org_id, curriculum_id)
        _clean(session)
        number = _text(version_no, 64)
        values = _header(title, semester_count, duration_years, formulation_date)
        with session.no_autoflush:
            parent = await _curriculum(session, current_user, CREATE_PERMISSION, org_id,
                                       curriculum_id, lock=True, new=True)
            direction = await read_training_direction(session, current_user=current_user, org_id=org_id,
                                                       direction_id=parent.direction_id)
            row = EduCurriculumVersion(org_id=org_id, curriculum_id=curriculum_id, version_no=number,
                                       direction_name_snapshot=direction.direction_name, **values,
                                       created_by=current_user.user_id, updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumVersionReference(row.id, org_id, curriculum_id, number, 1, row.title,
                                               row.direction_name_snapshot, row.semester_count,
                                               row.duration_years, row.formulation_date, "draft", True)
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_version(session, *, current_user, org_id: UUID, version_id: UUID,
                                    expected_revision: int, title=None, semester_count=None,
                                    duration_years=_UNSET, formulation_date=_UNSET) -> CurriculumVersionReference:
    """仅草稿元信息；身份/快照不可变；后续子内容写入须遵守相同revision边界。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id)
        _clean(session)
        if (type(expected_revision) is not int or expected_revision < 1
                or (title is None and semester_count is None
                    and duration_years is _UNSET and formulation_date is _UNSET)):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            values = _header(old.title if title is None else title,
                             old.semester_count if semester_count is None else semester_count,
                             old.duration_years if duration_years is _UNSET else duration_years,
                             old.formulation_date if formulation_date is _UNSET else formulation_date)
            if all(getattr(old, key) == value for key, value in values.items()):
                return CurriculumVersionReference(*old)
            try:
                if not await repository.change(session, old, values, current_user.user_id):
                    raise _conflict()
            except IntegrityError as exc:
                if values["semester_count"] < old.semester_count:
                    # FK cascade + CHECK covers hidden cells without an unscoped child read.
                    raise CurriculumError("学期数量调整与现有内容冲突，请保留原数量或核对方案", 409,
                                          "curriculum_semester_count_conflict") from exc
                raise
            return CurriculumVersionReference(old.id, org_id, old.curriculum_id, old.version_no,
                                               old.revision + 1, values["title"], old.direction_name_snapshot,
                                               values["semester_count"], values["duration_years"],
                                               values["formulation_date"], old.status_code, old.is_internal_demo)
    except Exception as exc:
        await _rollback(session, exc)
        raise


def _chapter_values(title, body_text, sort_no):
    title = _text(title, 256)
    if (not isinstance(body_text, str) or len(body_text) > 100000 or "\x00" in body_text
            or type(sort_no) is not int or not 0 <= sort_no <= 2147483647):
        raise CurriculumError("章节标题、正文或排序号无效", 422, "invalid_payload")
    return dict(title=title, body_text=body_text, sort_no=sort_no)


async def read_curriculum_chapters(session, *, current_user, org_id: UUID, version_id: UUID):
    """读取当前范围内的持久章节；不补写、不自动填充空章节，不作完整集合声明。"""
    await _authorize(current_user, READ_PERMISSION, org_id, version_id, chapters=True)
    with session.no_autoflush:
        version = await read_curriculum_version(session, current_user=current_user,
                                                 org_id=org_id, version_id=version_id)
        rows = await repository.chapters(session, current_user, READ_PERMISSION, org_id, version_id)
        return CurriculumChapterView(version, tuple(CurriculumChapterReference(*row) for row in rows))


async def create_curriculum_chapter(session, *, current_user, org_id: UUID, version_id: UUID,
                                     expected_revision: int, chapter_no: str, section_key: str,
                                     title: str, body_text: str = "", sort_no: int = 0):
    """编辑已有草稿版本：新增章节与父修订原子完成；成功返回版本最新revision。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, chapters=True)
        _clean(session)
        number = _text(chapter_no, 64)
        if not isinstance(section_key, str) or section_key not in CHAPTER_SECTIONS:
            raise _invalid()
        values = _chapter_values(title, body_text, sort_no)
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            row = EduCurriculumChapter(org_id=org_id, version_id=version_id, chapter_no=number,
                                        section_key=section_key, **values, created_by=current_user.user_id,
                                        updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumChapterMutation(old.revision + 1, CurriculumChapterReference(
                row.id, org_id, version_id, number, section_key, row.title, row.body_text, row.sort_no))
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_chapter(session, *, current_user, org_id: UUID, version_id: UUID,
                                     chapter_id: UUID, expected_revision: int,
                                     title=None, body_text=_UNSET, sort_no=None):
    """仅维护可见章节文本/顺序；不换绑、改号、删除或改语义。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, chapters=True)
        _clean(session)
        if (not isinstance(chapter_id, UUID)
                or (title is None and body_text is _UNSET and sort_no is None)):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            rows = await repository.chapters(session, current_user, UPDATE_PERMISSION, org_id,
                                               version_id, identifier=chapter_id)
            if not rows:
                raise _unavailable()
            chapter = rows[0]
            values = _chapter_values(chapter.title if title is None else title,
                                      chapter.body_text if body_text is _UNSET else body_text,
                                      chapter.sort_no if sort_no is None else sort_no)
            if all(getattr(chapter, key) == value for key, value in values.items()):
                return CurriculumChapterMutation(old.revision, CurriculumChapterReference(*chapter))
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            if not await repository.change_chapter(session, chapter, values, current_user.user_id):
                raise _conflict()
            return CurriculumChapterMutation(old.revision + 1, CurriculumChapterReference(
                chapter.id, org_id, version_id, chapter.chapter_no, chapter.section_key, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


@dataclass(frozen=True)
class CurriculumItemReference:
    id: UUID
    org_id: UUID
    version_id: UUID
    item_no: str
    course_id: UUID
    course_name_snapshot: str
    total_hours: Decimal | None
    credits: Decimal | None
    sort_no: int
    course_nature_code: str | None = None
    content_text: str | None = None
    assessment_text: str | None = None
    category_id: UUID | None = None
    theory_hours: Decimal | None = None
    practice_hours: Decimal | None = None


@dataclass(frozen=True)
class CurriculumItemView:
    """当前权限可见子集，非完整审批快照。"""
    version: CurriculumVersionReference
    items: tuple[CurriculumItemReference, ...]


@dataclass(frozen=True)
class CurriculumItemMutation:
    revision: int
    item: CurriculumItemReference


def _quantity(value, maximum):
    if value is None:
        return None
    if type(value) not in (Decimal, str, int):
        raise _invalid()
    try:
        value = Decimal(value)
        if (not value.is_finite() or not 0 <= value <= Decimal(maximum)
                or value != value.quantize(Decimal("0.01"))):
            raise _invalid()
    except (InvalidOperation, ValueError):
        raise _invalid() from None
    return value


def _item_values(total_hours, credits, sort_no, theory_hours=None, practice_hours=None):
    if type(sort_no) is not int or not 0 <= sort_no <= 2147483647:
        raise _invalid()
    return dict(total_hours=_quantity(total_hours, "99999999.99"),
                credits=_quantity(credits, "999999.99"), sort_no=sort_no,
                theory_hours=_quantity(theory_hours, "99999999.99"),
                practice_hours=_quantity(practice_hours, "99999999.99"))


def _item_requirements(course_nature_code, content_text, assessment_text):
    if course_nature_code is not None:
        # Codes are exact dictionary values: do not silently trim/rewrite a selection.
        if (not isinstance(course_nature_code, str) or not course_nature_code
                or course_nature_code != course_nature_code.strip()
                or len(course_nature_code) > 64 or "\x00" in course_nature_code):
            raise _invalid()
    for value, maximum in ((content_text, 100000), (assessment_text, 10000)):
        if value is not None and (not isinstance(value, str) or len(value) > maximum or "\x00" in value):
            raise _invalid()
    return dict(course_nature_code=course_nature_code, content_text=content_text,
                assessment_text=assessment_text)


async def _new_course_nature(session, user, value):
    if value is not None and not await validate_dictionary_item_reference(
            session, current_user=user, dict_code="edu_curriculum_course_nature", item_code=value, lock=True):
        raise CurriculumError("课程性质不存在或已停用，请重新选择", 422, "curriculum_course_nature_unavailable")


async def _item_course(session, user, org_id, course_id, *, new=False):
    # Course belongs to this EDU module; read only minimal current columns in caller transaction.
    await _authorize(user, READ_PERMISSION, org_id, course_id)
    try:
        condition = table_scope_condition(EduCourse, user, READ_PERMISSION)
        if condition is not None and condition.compare(false()):
            raise AppException("课程数据范围未配置", 403)
    except AppException as exc:
        raise CurriculumError("课程数据范围不支持本操作", 403, "teaching_permission_denied") from exc
    row = await repository.course(session, user, READ_PERMISSION, org_id, course_id, lock=new)
    if row is None:
        raise _unavailable()
    if new and not row.is_active:
        raise CurriculumError("课程已停用，不能新增方案课程项", 409, "curriculum_course_inactive")
    return row


async def read_curriculum_items(session, *, current_user, org_id: UUID, version_id: UUID):
    """只读取当前可见课程项，课程软删或不可见统一拒绝；名称只用持久快照。"""
    await _authorize(current_user, READ_PERMISSION, org_id, version_id, items=True)
    with session.no_autoflush:
        version = await read_curriculum_version(session, current_user=current_user,
                                                 org_id=org_id, version_id=version_id)
        rows = await repository.items(session, current_user, READ_PERMISSION, org_id, version_id)
        for course_id in sorted({row.course_id for row in rows}, key=str):
            await _item_course(session, current_user, org_id, course_id)
        checked = set()
        for category_id in sorted({row.category_id for row in rows if row.category_id is not None}, key=str):
            await _item_category(session, current_user, READ_PERMISSION, org_id, version_id,
                                 category_id, checked=checked)
        return CurriculumItemView(version, tuple(CurriculumItemReference(*row) for row in rows))


async def create_curriculum_item(session, *, current_user, org_id: UUID, version_id: UUID,
                                  expected_revision: int, item_no: str, course_id: UUID,
                                  total_hours=None, credits=None, sort_no: int = 0,
                                  course_nature_code=None, content_text=None, assessment_text=None,
                                  category_id: UUID | None = None, theory_hours=None, practice_hours=None):
    """新增人工演示课程要求；独立学时/学分，不匹配名称、不推导来源或必选性质。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, items=True)
        _clean(session)
        number = _text(item_no, 64)
        if (not isinstance(course_id, UUID)
                or (category_id is not None and not isinstance(category_id, UUID))):
            raise _invalid()
        values = _item_values(total_hours, credits, sort_no, theory_hours, practice_hours)
        values.update(_item_requirements(course_nature_code, content_text, assessment_text))
        values["category_id"] = category_id
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            course = await _item_course(session, current_user, org_id, course_id, new=True)
            await _item_category(session, current_user, UPDATE_PERMISSION, org_id, version_id, category_id)
            await _new_course_nature(session, current_user, course_nature_code)
            _text(course.course_name, 128)
            name = course.course_name
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            row = EduCurriculumItem(org_id=org_id, version_id=version_id, item_no=number,
                                    course_id=course_id, course_name_snapshot=name, **values,
                                    created_by=current_user.user_id, updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumItemMutation(old.revision + 1, CurriculumItemReference(
                row.id, org_id, version_id, number, course_id, name, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_item(session, *, current_user, org_id: UUID, version_id: UUID,
                                  item_id: UUID, expected_revision: int,
                                  total_hours=_UNSET, credits=_UNSET, sort_no=None,
                                  course_nature_code=_UNSET, content_text=_UNSET, assessment_text=_UNSET,
                                  category_id=_UNSET, theory_hours=_UNSET, practice_hours=_UNSET):
    """维护数量/要求/分类，身份和课程名称快照不可变；省略分类保留，None清空。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, items=True)
        _clean(session)
        if (not isinstance(item_id, UUID)
                or (category_id is not _UNSET and category_id is not None and not isinstance(category_id, UUID))
                or (total_hours is _UNSET and credits is _UNSET and sort_no is None
                    and course_nature_code is _UNSET and content_text is _UNSET and assessment_text is _UNSET
                    and category_id is _UNSET and theory_hours is _UNSET and practice_hours is _UNSET)):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            rows = await repository.items(session, current_user, UPDATE_PERMISSION, org_id,
                                           version_id, identifier=item_id)
            if not rows:
                raise _unavailable()
            item = rows[0]
            await _item_course(session, current_user, org_id, item.course_id)
            checked = set()
            await _item_category(session, current_user, UPDATE_PERMISSION, org_id, version_id,
                                 item.category_id, checked=checked)
            selected_category = item.category_id if category_id is _UNSET else category_id
            await _item_category(session, current_user, UPDATE_PERMISSION, org_id, version_id,
                                 selected_category, checked=checked)
            values = _item_values(item.total_hours if total_hours is _UNSET else total_hours,
                                  item.credits if credits is _UNSET else credits,
                                  item.sort_no if sort_no is None else sort_no,
                                  item.theory_hours if theory_hours is _UNSET else theory_hours,
                                  item.practice_hours if practice_hours is _UNSET else practice_hours)
            values.update(_item_requirements(
                item.course_nature_code if course_nature_code is _UNSET else course_nature_code,
                item.content_text if content_text is _UNSET else content_text,
                item.assessment_text if assessment_text is _UNSET else assessment_text))
            values["category_id"] = selected_category
            if values["course_nature_code"] != item.course_nature_code:
                await _new_course_nature(session, current_user, values["course_nature_code"])
            if all(getattr(item, key) == value for key, value in values.items()):
                return CurriculumItemMutation(old.revision, CurriculumItemReference(*item))
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            if not await repository.change_item(session, item, values, current_user.user_id):
                raise _conflict()
            return CurriculumItemMutation(old.revision + 1, CurriculumItemReference(
                item.id, org_id, version_id, item.item_no, item.course_id, item.course_name_snapshot, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


@dataclass(frozen=True)
class CurriculumCategoryReference:
    id: UUID
    org_id: UUID
    version_id: UUID
    parent_id: UUID | None
    category_no: str
    category_name: str
    sort_no: int


@dataclass(frozen=True)
class CurriculumCategoryView:
    """平面可见子集；祖先不足拒绝，不是完整树或一致审批快照。"""
    version: CurriculumVersionReference
    categories: tuple[CurriculumCategoryReference, ...]


@dataclass(frozen=True)
class CurriculumCategoryMutation:
    revision: int
    category: CurriculumCategoryReference


def _category_values(category_name, sort_no):
    if type(sort_no) is not int or not 0 <= sort_no <= 2147483647:
        raise _invalid()
    return dict(category_name=_text(category_name, 128), sort_no=sort_no)


async def _category_chain(session, user, permission, org_id, version_id, identifier,
                          *, visible=None, checked=None, max_nodes=None):
    """不递归、不特权补查；公开写入父不可变，仍拒绝已有损坏环。"""
    seen = set()
    while identifier is not None:
        if identifier in seen:
            raise CurriculumError("课程分类层级存在循环，请核对来源", 409, "curriculum_category_cycle")
        if checked is not None and identifier in checked:
            break
        seen.add(identifier)
        if max_nodes is not None and len(seen) + (len(checked) if checked is not None else 0) > max_nodes:
            raise CurriculumError("分区分类引用超过单次校验上限，请减少每页数量或核对分类层级", 409,
                                  "curriculum_section_reference_limit_exceeded")
        if visible is None:
            rows = await repository.categories(session, user, permission, org_id, version_id,
                                                identifier=identifier)
            row = rows[0] if rows else None
        else:
            row = visible.get(identifier)
        if row is None:
            raise _unavailable()
        identifier = row.parent_id
    if checked is not None:
        checked.update(seen)


async def _item_category(session, user, permission, org_id, version_id, identifier, *, checked=None, max_nodes=None):
    """仅真实引用要求分类范围；原链与目标链均验证，不用清空绕过隐藏祖先。"""
    if identifier is None:
        return
    await _authorize(user, permission, org_id, version_id, categories=True)
    await _category_chain(session, user, permission, org_id, version_id, identifier, checked=checked, max_nodes=max_nodes)


async def read_curriculum_categories(session, *, current_user, org_id: UUID, version_id: UUID):
    """只读当前可见节点；返回父UUID前验证同范围完整祖先，不声明整树完整。"""
    await _authorize(current_user, READ_PERMISSION, org_id, version_id, categories=True)
    with session.no_autoflush:
        version = await read_curriculum_version(session, current_user=current_user,
                                                 org_id=org_id, version_id=version_id)
        rows = await repository.categories(session, current_user, READ_PERMISSION, org_id, version_id)
        visible = {row.id: row for row in rows}
        checked = set()
        for row in rows:
            await _category_chain(session, current_user, READ_PERMISSION, org_id, version_id,
                                  row.id, visible=visible, checked=checked)
        return CurriculumCategoryView(version, tuple(CurriculumCategoryReference(*row) for row in rows))


async def create_curriculum_category(session, *, current_user, org_id: UUID, version_id: UUID,
                                      expected_revision: int, category_no: str, category_name: str,
                                      parent_id: UUID | None = None, sort_no: int = 0):
    """新增根/子节点；父引用仅创建时选择，所有节点维护共享父版本修订。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, categories=True)
        _clean(session)
        number = _text(category_no, 64)
        values = _category_values(category_name, sort_no)
        if parent_id is not None and not isinstance(parent_id, UUID):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _category_chain(session, current_user, UPDATE_PERMISSION, org_id, version_id, parent_id)
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            row = EduCurriculumCategory(org_id=org_id, version_id=version_id, parent_id=parent_id,
                                         category_no=number, **values, created_by=current_user.user_id,
                                         updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumCategoryMutation(old.revision + 1, CurriculumCategoryReference(
                row.id, org_id, version_id, parent_id, number, row.category_name, row.sort_no))
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_category(session, *, current_user, org_id: UUID, version_id: UUID,
                                      category_id: UUID, expected_revision: int,
                                      category_name=None, sort_no=None):
    """仅改名/排序；无换父、改号、删除入口，陈旧同值也拒绝。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, categories=True)
        _clean(session)
        if (not isinstance(category_id, UUID) or (category_name is None and sort_no is None)):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            rows = await repository.categories(session, current_user, UPDATE_PERMISSION, org_id,
                                                version_id, identifier=category_id)
            if not rows:
                raise _unavailable()
            category = rows[0]
            await _category_chain(session, current_user, UPDATE_PERMISSION, org_id, version_id, category.id)
            values = _category_values(category.category_name if category_name is None else category_name,
                                       category.sort_no if sort_no is None else sort_no)
            if all(getattr(category, key) == value for key, value in values.items()):
                return CurriculumCategoryMutation(old.revision, CurriculumCategoryReference(*category))
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            if not await repository.change_category(session, category, values, current_user.user_id):
                raise _conflict()
            return CurriculumCategoryMutation(old.revision + 1, CurriculumCategoryReference(
                category.id, org_id, version_id, category.parent_id, category.category_no, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


@dataclass(frozen=True)
class CurriculumCellReference:
    id: UUID
    org_id: UUID
    version_id: UUID
    item_id: UUID
    semester_no: int
    semantic_code: str
    annotation_text: str | None


@dataclass(frozen=True)
class CurriculumCellView:
    """当前课程项下的可见持久格；缺格不补写，非完整矩阵或执行就绪声明。"""
    version: CurriculumVersionReference
    cells: tuple[CurriculumCellReference, ...]


@dataclass(frozen=True)
class CurriculumCellMutation:
    revision: int
    cell: CurriculumCellReference


@dataclass(frozen=True)
class CurriculumSegmentReference:
    id: UUID
    org_id: UUID
    version_id: UUID
    cell_id: UUID
    segment_no: str
    planned_total_hours: Decimal | None
    sort_no: int
    implementation_form_code: str | None = None
    weekly_quantity: Decimal | None = None
    weekly_unit_code: str | None = None
    practice_weeks: Decimal | None = None
    practice_hours_per_week: Decimal | None = None


@dataclass(frozen=True)
class CurriculumSegmentView:
    """当前权限可见教学段；不是完整审批内容或任务生成就绪证明。"""
    version: CurriculumVersionReference
    segments: tuple[CurriculumSegmentReference, ...]


@dataclass(frozen=True)
class CurriculumSegmentMutation:
    revision: int
    segment: CurriculumSegmentReference


def _segment_values(planned_total_hours, sort_no, implementation_form_code, weekly_quantity, weekly_unit_code,
                    practice_weeks, practice_hours_per_week=None):
    if type(sort_no) is not int or not 0 <= sort_no <= 2147483647:
        raise _invalid()
    if implementation_form_code is not None and (
            not isinstance(implementation_form_code, str) or not implementation_form_code
            or implementation_form_code != implementation_form_code.strip()
            or len(implementation_form_code) > 64 or "\x00" in implementation_form_code):
        raise _invalid()
    quantity = _quantity(weekly_quantity, "99999999.99")
    if (quantity is None) != (weekly_unit_code is None):
        raise _invalid()
    if weekly_unit_code is not None and (not isinstance(weekly_unit_code, str)
                                          or weekly_unit_code not in {"hour", "period"}):
        raise _invalid()
    if quantity is not None and implementation_form_code != "weekly":
        raise CurriculumError("每周计划量仅适用于每周授课；切换形态须显式清空数量和单位", 409,
                              "curriculum_weekly_form_conflict")
    practice = _quantity(practice_weeks, "99999999.99")
    if practice is not None and implementation_form_code != "concentrated_practice":
        raise CurriculumError("实践计划周数仅适用于集中实践；切换形态须显式清空实践周数", 409,
                              "curriculum_practice_form_conflict")
    practice_rate = _quantity(practice_hours_per_week, "99999999.99")
    if practice_rate is not None and implementation_form_code != "concentrated_practice":
        raise CurriculumError("实践每周折算参考学时仅适用于集中实践；切换形态须显式清空参考学时", 409,
                              "curriculum_practice_rate_form_conflict")
    return dict(planned_total_hours=_quantity(planned_total_hours, "99999999.99"), sort_no=sort_no,
                implementation_form_code=implementation_form_code, weekly_quantity=quantity,
                weekly_unit_code=weekly_unit_code, practice_weeks=practice,
                practice_hours_per_week=practice_rate)


async def _new_implementation_form(session, user, value):
    if value is not None and not await validate_dictionary_item_reference(
            session, current_user=user, dict_code="edu_curriculum_implementation_form", item_code=value, lock=True):
        raise CurriculumError("教学段实施形态不存在或已停用，请重新选择", 422,
                              "curriculum_implementation_form_unavailable")


async def _new_weekly_unit(session, user, value):
    if value is not None and not await validate_dictionary_item_reference(
            session, current_user=user, dict_code="edu_curriculum_weekly_unit", item_code=value, lock=True):
        raise CurriculumError("每周计划量单位不存在或已停用，请重新选择", 422,
                              "curriculum_weekly_unit_unavailable")


async def _segment_cell(session, user, permission, org_id, version_id, item_id, cell_id,
                        *, max_category_nodes=None, checked_categories=None):
    if not isinstance(cell_id, UUID):
        raise _invalid()
    await _cell_item(session, user, permission, org_id, version_id, item_id,
                     max_category_nodes=max_category_nodes, checked_categories=checked_categories)
    rows = await repository.cells(session, user, permission, org_id, version_id, item_id, identifier=cell_id)
    if not rows:
        raise _unavailable()
    cell = rows[0]
    if cell.semantic_code != "value":
        raise CurriculumError("教学段必须属于明确值学期安排，请先维护单元格语义", 409,
                              "curriculum_segment_semantic_conflict")
    return cell


async def read_curriculum_segments(session, *, current_user, org_id: UUID, version_id: UUID,
                                   item_id: UUID, cell_id: UUID):
    await _authorize(current_user, READ_PERMISSION, org_id, version_id, items=True, cells=True, segments=True)
    with session.no_autoflush:
        version = await read_curriculum_version(session, current_user=current_user,
                                                 org_id=org_id, version_id=version_id)
        await _segment_cell(session, current_user, READ_PERMISSION, org_id, version_id, item_id, cell_id)
        rows = await repository.segments(session, current_user, READ_PERMISSION, org_id, version_id, cell_id)
        return CurriculumSegmentView(version, tuple(CurriculumSegmentReference(*row) for row in rows))


async def create_curriculum_segment(session, *, current_user, org_id: UUID, version_id: UUID,
                                     item_id: UUID, cell_id: UUID, segment_no: str, expected_revision: int,
                                     planned_total_hours=None, sort_no: int = 0, implementation_form_code=None,
                                     weekly_quantity=None, weekly_unit_code=None, practice_weeks=None,
                                     practice_hours_per_week=None):
    """新建稳定段身份；不自动改格语义，不推导数量/实施形态或可执行性。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, items=True, cells=True, segments=True)
        _clean(session)
        number = _text(segment_no, 64)
        values = _segment_values(planned_total_hours, sort_no, implementation_form_code,
                                 weekly_quantity, weekly_unit_code, practice_weeks, practice_hours_per_week)
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _segment_cell(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id, cell_id)
            await _new_implementation_form(session, current_user, implementation_form_code)
            await _new_weekly_unit(session, current_user, weekly_unit_code)
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            row = EduCurriculumSegment(org_id=org_id, version_id=version_id, cell_id=cell_id,
                                       cell_semantic_code="value", segment_no=number, **values,
                                       created_by=current_user.user_id, updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumSegmentMutation(old.revision + 1, CurriculumSegmentReference(
                row.id, org_id, version_id, cell_id, number, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_segment(session, *, current_user, org_id: UUID, version_id: UUID,
                                     item_id: UUID, cell_id: UUID, segment_id: UUID, expected_revision: int,
                                     planned_total_hours=_UNSET, sort_no=None, implementation_form_code=_UNSET,
                                     weekly_quantity=_UNSET, weekly_unit_code=_UNSET, practice_weeks=_UNSET,
                                     practice_hours_per_week=_UNSET):
    """省略数量保留，None清空；身份/格不改绑，所有编辑共用父版本修订。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, items=True, cells=True, segments=True)
        _clean(session)
        if not isinstance(segment_id, UUID) or (planned_total_hours is _UNSET and sort_no is None
                                               and implementation_form_code is _UNSET
                                               and weekly_quantity is _UNSET and weekly_unit_code is _UNSET
                                               and practice_weeks is _UNSET and practice_hours_per_week is _UNSET):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _segment_cell(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id, cell_id)
            rows = await repository.segments(session, current_user, UPDATE_PERMISSION, org_id,
                                               version_id, cell_id, identifier=segment_id)
            if not rows:
                raise _unavailable()
            segment = rows[0]
            values = _segment_values(segment.planned_total_hours if planned_total_hours is _UNSET
                                     else planned_total_hours, segment.sort_no if sort_no is None else sort_no,
                                     segment.implementation_form_code if implementation_form_code is _UNSET
                                     else implementation_form_code,
                                     segment.weekly_quantity if weekly_quantity is _UNSET else weekly_quantity,
                                     segment.weekly_unit_code if weekly_unit_code is _UNSET else weekly_unit_code,
                                     segment.practice_weeks if practice_weeks is _UNSET else practice_weeks,
                                     segment.practice_hours_per_week if practice_hours_per_week is _UNSET
                                     else practice_hours_per_week)
            if (values["weekly_unit_code"] != segment.weekly_unit_code
                    and values["weekly_unit_code"] is not None and weekly_quantity is _UNSET):
                raise CurriculumError("修改每周单位须同时明确提交数量，不自动换算", 422,
                                      "curriculum_weekly_quantity_required")
            if values["weekly_unit_code"] != segment.weekly_unit_code:
                await _new_weekly_unit(session, current_user, values["weekly_unit_code"])
            if values["implementation_form_code"] != segment.implementation_form_code:
                await _new_implementation_form(session, current_user, values["implementation_form_code"])
            if all(getattr(segment, key) == value for key, value in values.items()):
                return CurriculumSegmentMutation(old.revision, CurriculumSegmentReference(*segment))
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            try:
                changed = await repository.change_segment(session, segment, values, current_user.user_id)
            except IntegrityError as exc:
                if values["implementation_form_code"] != segment.implementation_form_code:
                    raise CurriculumError("已有教学周段、融合承载或选择绑定关系，不能切换实施形态", 409,
                                          "curriculum_segment_week_range_conflict") from exc
                raise
            if not changed:
                raise _conflict()
            return CurriculumSegmentMutation(old.revision + 1, CurriculumSegmentReference(
                segment.id, org_id, version_id, cell_id, segment.segment_no, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


def _cell_values(semantic_code, annotation_text):
    if (not isinstance(semantic_code, str) or semantic_code not in CELL_SEMANTICS
            or (annotation_text is not None and (
                not isinstance(annotation_text, str) or len(annotation_text) > 10000
                or "\x00" in annotation_text))):
        raise _invalid()
    return dict(semantic_code=semantic_code, annotation_text=annotation_text)


async def _cell_item(session, user, permission, org_id, version_id, item_id,
                     *, max_category_nodes=None, checked_categories=None):
    if not isinstance(item_id, UUID):
        raise _invalid()
    rows = await repository.items(session, user, permission, org_id, version_id, identifier=item_id)
    if not rows:
        raise _unavailable()
    item = rows[0]
    await _item_course(session, user, org_id, item.course_id)
    await _item_category(session, user, permission, org_id, version_id, item.category_id,
                         max_nodes=max_category_nodes, checked=checked_categories)
    return item


async def _new_cell_semantic(session, user, value):
    if not await validate_dictionary_item_reference(
            session, current_user=user, dict_code="edu_curriculum_cell_semantic", item_code=value, lock=True):
        raise CurriculumError("单元格语义不存在或已停用，请重新选择", 422,
                              "curriculum_cell_semantic_unavailable")


async def read_curriculum_cells(session, *, current_user, org_id: UUID, version_id: UUID, item_id: UUID):
    """只读真实格与人工说明；不存在格不推成不安排，不返回内部上限/审计人。"""
    await _authorize(current_user, READ_PERMISSION, org_id, version_id, items=True, cells=True)
    with session.no_autoflush:
        version = await read_curriculum_version(session, current_user=current_user,
                                                 org_id=org_id, version_id=version_id)
        await _cell_item(session, current_user, READ_PERMISSION, org_id, version_id, item_id)
        rows = await repository.cells(session, current_user, READ_PERMISSION, org_id, version_id, item_id)
        return CurriculumCellView(version, tuple(CurriculumCellReference(*row) for row in rows))


async def create_curriculum_cell(session, *, current_user, org_id: UUID, version_id: UUID,
                                  item_id: UUID, semester_no: int, semantic_code: str,
                                  expected_revision: int, annotation_text=None):
    """新增显式语义格；无教学段数量，value不代表已可生成教学任务。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, items=True, cells=True)
        _clean(session)
        if type(semester_no) is not int or not 1 <= semester_no <= 2147483647:
            raise _invalid()
        values = _cell_values(semantic_code, annotation_text)
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            if semester_no > old.semester_count:
                raise _invalid()
            await _cell_item(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id)
            await _new_cell_semantic(session, current_user, semantic_code)
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            row = EduCurriculumCell(org_id=org_id, version_id=version_id, item_id=item_id,
                                    semester_no=semester_no, semester_limit=old.semester_count, **values,
                                    created_by=current_user.user_id, updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumCellMutation(old.revision + 1, CurriculumCellReference(
                row.id, org_id, version_id, item_id, semester_no, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_cell(session, *, current_user, org_id: UUID, version_id: UUID,
                                  item_id: UUID, cell_id: UUID, expected_revision: int,
                                  semantic_code=_UNSET, annotation_text=_UNSET):
    """草稿语义/说明维护；省略保留，None仅可清空说明，无删除或换绑。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, items=True, cells=True)
        _clean(session)
        if (not isinstance(cell_id, UUID)
                or (semantic_code is _UNSET and annotation_text is _UNSET)):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _cell_item(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id)
            rows = await repository.cells(session, current_user, UPDATE_PERMISSION, org_id,
                                           version_id, item_id, identifier=cell_id)
            if not rows:
                raise _unavailable()
            cell = rows[0]
            selected = cell.semantic_code if semantic_code is _UNSET else semantic_code
            values = _cell_values(selected, cell.annotation_text if annotation_text is _UNSET else annotation_text)
            if selected != cell.semantic_code:
                await _new_cell_semantic(session, current_user, selected)
            if all(getattr(cell, key) == value for key, value in values.items()):
                return CurriculumCellMutation(old.revision, CurriculumCellReference(*cell))
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            try:
                changed = await repository.change_cell(session, cell, values, current_user.user_id)
            except IntegrityError as exc:
                raise CurriculumError("该学期安排已有教学段或关联已变化，不能转换语义", 409,
                                      "curriculum_cell_segment_conflict") from exc
            if not changed:
                raise _conflict()
            return CurriculumCellMutation(old.revision + 1, CurriculumCellReference(
                cell.id, org_id, version_id, item_id, cell.semester_no, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


@dataclass(frozen=True)
class CurriculumWeekRangeReference:
    id: UUID
    org_id: UUID
    version_id: UUID
    segment_id: UUID
    start_week: int
    end_week: int
    week_pattern_code: str | None = None


@dataclass(frozen=True)
class CurriculumWeekRangeView:
    version: CurriculumVersionReference
    week_ranges: tuple[CurriculumWeekRangeReference, ...]


@dataclass(frozen=True)
class CurriculumWeekRangeMutation:
    revision: int
    week_range: CurriculumWeekRangeReference


def _week_range_values(start_week, end_week):
    if (type(start_week) is not int or type(end_week) is not int
            or not 1 <= start_week <= end_week <= 2147483647):
        raise _invalid()
    return dict(start_week=start_week, end_week=end_week)


def _week_pattern(value):
    if value is not None and (not isinstance(value, str) or value not in {"every", "odd", "even"}):
        raise _invalid()
    return value


async def _new_week_pattern(session, user, value):
    if value is not None and not await validate_dictionary_item_reference(
            session, current_user=user, dict_code="edu_week_pattern", item_code=value, lock=True):
        raise CurriculumError("教学周模式不可选", 422, "curriculum_week_pattern_unavailable")


async def _week_range_segment(session, user, permission, org_id, version_id, item_id, cell_id, segment_id,
                              *, max_category_nodes=None, checked_categories=None):
    if not isinstance(segment_id, UUID):
        raise _invalid()
    await _segment_cell(session, user, permission, org_id, version_id, item_id, cell_id,
                         max_category_nodes=max_category_nodes, checked_categories=checked_categories)
    rows = await repository.segments(session, user, permission, org_id, version_id, cell_id, identifier=segment_id)
    if not rows:
        raise _unavailable()
    form = rows[0].implementation_form_code
    if form not in {"weekly", "concentrated_practice"}:
        raise CurriculumError("教学周段仅支持每周授课或集中实践形态", 409, "curriculum_week_range_form_conflict")
    return form


async def read_curriculum_week_ranges(session, *, current_user, org_id: UUID, version_id: UUID,
                                      item_id: UUID, cell_id: UUID, segment_id: UUID):
    await _authorize(current_user, READ_PERMISSION, org_id, version_id,
                     items=True, cells=True, segments=True, week_ranges=True)
    with session.no_autoflush:
        version = await read_curriculum_version(session, current_user=current_user, org_id=org_id, version_id=version_id)
        await _week_range_segment(session, current_user, READ_PERMISSION, org_id, version_id, item_id, cell_id, segment_id)
        rows = await repository.week_ranges(session, current_user, READ_PERMISSION, org_id, version_id, segment_id)
        return CurriculumWeekRangeView(version, tuple(CurriculumWeekRangeReference(*row) for row in rows))


async def create_curriculum_week_range(session, *, current_user, org_id: UUID, version_id: UUID,
                                       item_id: UUID, cell_id: UUID, segment_id: UUID, expected_revision: int,
                                       start_week: int, end_week: int, week_pattern_code=None):
    """每段一个明确连续范围；不猜真实学期/周量/总量，重复由数据库唯一约束拒绝。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id,
                         items=True, cells=True, segments=True, week_ranges=True)
        _clean(session)
        values = _week_range_values(start_week, end_week)
        values["week_pattern_code"] = _week_pattern(week_pattern_code)
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            form = await _week_range_segment(session, current_user, UPDATE_PERMISSION, org_id,
                                             version_id, item_id, cell_id, segment_id)
            await _new_week_pattern(session, current_user, values["week_pattern_code"])
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            row = EduCurriculumWeekRange(org_id=org_id, version_id=version_id, segment_id=segment_id,
                                         segment_form_code=form, **values,
                                         created_by=current_user.user_id, updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumWeekRangeMutation(old.revision + 1, CurriculumWeekRangeReference(
                row.id, org_id, version_id, segment_id, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_week_range(session, *, current_user, org_id: UUID, version_id: UUID,
                                       item_id: UUID, cell_id: UUID, segment_id: UUID, week_range_id: UUID,
                                       expected_revision: int, start_week=_UNSET, end_week=_UNSET,
                                       week_pattern_code=_UNSET):
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id,
                         items=True, cells=True, segments=True, week_ranges=True)
        _clean(session)
        if not isinstance(week_range_id, UUID) or (start_week is _UNSET and end_week is _UNSET and week_pattern_code is _UNSET):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _week_range_segment(session, current_user, UPDATE_PERMISSION, org_id,
                                      version_id, item_id, cell_id, segment_id)
            rows = await repository.week_ranges(session, current_user, UPDATE_PERMISSION, org_id,
                                                  version_id, segment_id, identifier=week_range_id)
            if not rows:
                raise _unavailable()
            row = rows[0]
            values = _week_range_values(row.start_week if start_week is _UNSET else start_week,
                                        row.end_week if end_week is _UNSET else end_week)
            values["week_pattern_code"] = (row.week_pattern_code if week_pattern_code is _UNSET
                                            else _week_pattern(week_pattern_code))
            if values["week_pattern_code"] != row.week_pattern_code:
                await _new_week_pattern(session, current_user, values["week_pattern_code"])
            if all(getattr(row, key) == value for key, value in values.items()):
                return CurriculumWeekRangeMutation(old.revision, CurriculumWeekRangeReference(*row))
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            if not await repository.change_week_range(session, row, values, current_user.user_id):
                raise _conflict()
            return CurriculumWeekRangeMutation(old.revision + 1, CurriculumWeekRangeReference(
                row.id, org_id, version_id, segment_id, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


@dataclass(frozen=True)
class CurriculumFusionReference:
    id: UUID
    org_id: UUID
    version_id: UUID
    segment_id: UUID
    carrier_item_id: UUID | None
    counting_rule_code: str | None
    credit_counting_rule_code: str | None = None
    activity_requirements_text: str | None = None


@dataclass(frozen=True)
class CurriculumFusionView:
    version: CurriculumVersionReference
    fusions: tuple[CurriculumFusionReference, ...]


@dataclass(frozen=True)
class CurriculumFusionMutation:
    revision: int
    fusion: CurriculumFusionReference


def _fusion_values(carrier_item_id, counting_rule_code, credit_counting_rule_code=None,
                   activity_requirements_text=None):
    if carrier_item_id is not None and not isinstance(carrier_item_id, UUID):
        raise _invalid()
    if counting_rule_code is not None and (
            not isinstance(counting_rule_code, str) or counting_rule_code not in {"additional", "included"}):
        raise _invalid()
    if credit_counting_rule_code is not None and (
            not isinstance(credit_counting_rule_code, str) or credit_counting_rule_code not in {"additional", "included"}):
        raise _invalid()
    if activity_requirements_text is not None and (
            not isinstance(activity_requirements_text, str) or len(activity_requirements_text) > 10000
            or "\x00" in activity_requirements_text):
        raise _invalid()
    return dict(carrier_item_id=carrier_item_id, counting_rule_code=counting_rule_code,
                credit_counting_rule_code=credit_counting_rule_code,
                activity_requirements_text=activity_requirements_text)


async def _fusion_segment(session, user, permission, org_id, version_id, item_id, cell_id, segment_id,
                          *, max_category_nodes=None, checked_categories=None):
    if not isinstance(segment_id, UUID):
        raise _invalid()
    await _segment_cell(session, user, permission, org_id, version_id, item_id, cell_id,
                         max_category_nodes=max_category_nodes, checked_categories=checked_categories)
    rows = await repository.segments(session, user, permission, org_id, version_id, cell_id, identifier=segment_id)
    if not rows:
        raise _unavailable()
    if rows[0].implementation_form_code != "activity_fusion":
        raise CurriculumError("融合承载仅适用于活动或融合实施形态", 409, "curriculum_fusion_form_conflict")


async def _fusion_carrier(session, user, permission, org_id, version_id, item_id, carrier_id,
                          *, max_category_nodes=None, checked_categories=None):
    if carrier_id is not None:
        if carrier_id == item_id:
            raise CurriculumError("融合段不能承载于自身课程项", 409, "curriculum_fusion_cycle")
        await _cell_item(session, user, permission, org_id, version_id, carrier_id,
                         max_category_nodes=max_category_nodes, checked_categories=checked_categories)


async def _fusion_acyclic(session, user, org_id, version_id, item_id, carrier_id, identifier=None):
    # self/related不能证明图完整；先拒绝，绝不通过补读隐藏关系验证。
    if resolve_effective_data_scope(user, UPDATE_PERMISSION) not in {"all", "organization", "department"}:
        raise CurriculumError("选择承载课程项需要完整组织数据范围以检查循环", 403,
                              "curriculum_fusion_graph_scope_required")
    edges = await repository.fusion_edges(session, user, UPDATE_PERMISSION, org_id, version_id)
    graph = {}
    for row in edges:
        await _fusion_segment(session, user, UPDATE_PERMISSION, org_id, version_id,
                              row.source_item_id, row.cell_id, row.segment_id)
        await _fusion_carrier(session, user, UPDATE_PERMISSION, org_id, version_id, row.source_item_id, row.carrier_item_id)
        if row.id != identifier:
            graph.setdefault(row.source_item_id, set()).add(row.carrier_item_id)
    graph.setdefault(item_id, set()).add(carrier_id)
    # 验证整个当前图，迭代DFS避免链深触发Python递归上限。
    done, active = set(), set()
    for root in graph:
        stack = [(root, False)]
        while stack:
            node, leaving = stack.pop()
            if leaving:
                active.remove(node)
                done.add(node)
            elif node in active:
                raise CurriculumError("融合承载课程项形成循环", 409, "curriculum_fusion_cycle")
            elif node not in done:
                active.add(node)
                stack.append((node, True))
                stack.extend((target, False) for target in graph.get(node, ()))


async def _new_fusion_rule(session, user, value):
    if value is not None and not await validate_dictionary_item_reference(
            session, current_user=user, dict_code="edu_curriculum_fusion_counting", item_code=value, lock=True):
        raise CurriculumError("融合学时归属不可选", 422, "curriculum_fusion_counting_unavailable")


async def _new_fusion_credit_rule(session, user, value):
    if value is not None and not await validate_dictionary_item_reference(
            session, current_user=user, dict_code="edu_curriculum_fusion_credit_counting", item_code=value, lock=True):
        raise CurriculumError("融合学分归属不可选", 422, "curriculum_fusion_credit_counting_unavailable")


async def read_curriculum_fusions(session, *, current_user, org_id: UUID, version_id: UUID,
                                   item_id: UUID, cell_id: UUID, segment_id: UUID):
    await _authorize(current_user, READ_PERMISSION, org_id, version_id,
                     items=True, cells=True, segments=True, fusions=True)
    with session.no_autoflush:
        version = await read_curriculum_version(session, current_user=current_user, org_id=org_id, version_id=version_id)
        await _fusion_segment(session, current_user, READ_PERMISSION, org_id, version_id, item_id, cell_id, segment_id)
        rows = await repository.fusions(session, current_user, READ_PERMISSION, org_id, version_id, segment_id)
        for row in rows:
            await _fusion_carrier(session, current_user, READ_PERMISSION, org_id, version_id, item_id, row.carrier_item_id)
        return CurriculumFusionView(version, tuple(CurriculumFusionReference(*row) for row in rows))


async def create_curriculum_fusion(session, *, current_user, org_id: UUID, version_id: UUID,
                                    item_id: UUID, cell_id: UUID, segment_id: UUID, expected_revision: int,
                                    carrier_item_id=None, counting_rule_code=None, credit_counting_rule_code=None,
                                    activity_requirements_text=None):
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id,
                         items=True, cells=True, segments=True, fusions=True)
        _clean(session)
        values = _fusion_values(carrier_item_id, counting_rule_code, credit_counting_rule_code,
                                activity_requirements_text)
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _fusion_segment(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id, cell_id, segment_id)
            await _fusion_carrier(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id, carrier_item_id)
            if carrier_item_id is not None:
                await _fusion_acyclic(session, current_user, org_id, version_id, item_id, carrier_item_id)
            await _new_fusion_rule(session, current_user, counting_rule_code)
            await _new_fusion_credit_rule(session, current_user, credit_counting_rule_code)
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            row = EduCurriculumFusion(org_id=org_id, version_id=version_id, segment_id=segment_id,
                                       segment_form_code="activity_fusion", **values,
                                       created_by=current_user.user_id, updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumFusionMutation(old.revision + 1, CurriculumFusionReference(
                row.id, org_id, version_id, segment_id, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_fusion(session, *, current_user, org_id: UUID, version_id: UUID,
                                    item_id: UUID, cell_id: UUID, segment_id: UUID, fusion_id: UUID,
                                    expected_revision: int, carrier_item_id=_UNSET, counting_rule_code=_UNSET,
                                    credit_counting_rule_code=_UNSET, activity_requirements_text=_UNSET):
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id,
                         items=True, cells=True, segments=True, fusions=True)
        _clean(session)
        if not isinstance(fusion_id, UUID) or (carrier_item_id is _UNSET and counting_rule_code is _UNSET
                                                and credit_counting_rule_code is _UNSET and activity_requirements_text is _UNSET):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _fusion_segment(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id, cell_id, segment_id)
            rows = await repository.fusions(session, current_user, UPDATE_PERMISSION, org_id,
                                              version_id, segment_id, identifier=fusion_id)
            if not rows:
                raise _unavailable()
            row = rows[0]
            await _fusion_carrier(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id, row.carrier_item_id)
            values = _fusion_values(row.carrier_item_id if carrier_item_id is _UNSET else carrier_item_id,
                                     row.counting_rule_code if counting_rule_code is _UNSET else counting_rule_code,
                                     row.credit_counting_rule_code if credit_counting_rule_code is _UNSET else credit_counting_rule_code,
                                     row.activity_requirements_text if activity_requirements_text is _UNSET else activity_requirements_text)
            if values["carrier_item_id"] != row.carrier_item_id:
                await _fusion_carrier(session, current_user, UPDATE_PERMISSION, org_id,
                                      version_id, item_id, values["carrier_item_id"])
                if values["carrier_item_id"] is not None:
                    await _fusion_acyclic(session, current_user, org_id, version_id, item_id,
                                          values["carrier_item_id"], row.id)
            if values["counting_rule_code"] != row.counting_rule_code:
                await _new_fusion_rule(session, current_user, values["counting_rule_code"])
            if values["credit_counting_rule_code"] != row.credit_counting_rule_code:
                await _new_fusion_credit_rule(session, current_user, values["credit_counting_rule_code"])
            if all(getattr(row, key) == value for key, value in values.items()):
                return CurriculumFusionMutation(old.revision, CurriculumFusionReference(*row))
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            if not await repository.change_fusion(session, row, values, current_user.user_id):
                raise _conflict()
            return CurriculumFusionMutation(old.revision + 1, CurriculumFusionReference(
                row.id, org_id, version_id, segment_id, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


@dataclass(frozen=True)
class CurriculumChoiceGroupReference:
    id: UUID
    org_id: UUID
    version_id: UUID
    group_no: str
    group_name: str
    min_item_count: int | None
    min_hours: Decimal | None
    min_credits: Decimal | None
    arrangement_text: str | None
    sort_no: int


@dataclass(frozen=True)
class CurriculumChoiceGroupView:
    """当前可见组草稿子集；不声明成员完整或已满足要求。"""
    version: CurriculumVersionReference
    groups: tuple[CurriculumChoiceGroupReference, ...]


@dataclass(frozen=True)
class CurriculumChoiceGroupMutation:
    revision: int
    group: CurriculumChoiceGroupReference


def _choice_group_values(group_name, min_item_count, min_hours, min_credits, arrangement_text, sort_no):
    name = _text(group_name, 128)
    if (min_item_count is not None
            and (type(min_item_count) is not int or not 0 <= min_item_count <= 2147483647)):
        raise _invalid()
    if (type(sort_no) is not int or not 0 <= sort_no <= 2147483647
            or (arrangement_text is not None and (not isinstance(arrangement_text, str)
                or len(arrangement_text) > 10000 or "\x00" in arrangement_text))):
        raise _invalid()
    return dict(group_name=name, min_item_count=min_item_count,
                min_hours=_quantity(min_hours, "99999999.99"),
                min_credits=_quantity(min_credits, "999999.99"),
                arrangement_text=arrangement_text, sort_no=sort_no)


async def read_curriculum_choice_groups(session, *, current_user, org_id: UUID, version_id: UUID):
    await _authorize(current_user, READ_PERMISSION, org_id, version_id, choice_groups=True)
    with session.no_autoflush:
        version = await read_curriculum_version(session, current_user=current_user,
                                                org_id=org_id, version_id=version_id)
        rows = await repository.choice_groups(session, current_user, READ_PERMISSION, org_id, version_id)
        return CurriculumChoiceGroupView(version, tuple(CurriculumChoiceGroupReference(*row) for row in rows))


async def create_curriculum_choice_group(session, *, current_user, org_id: UUID, version_id: UUID,
                                        expected_revision: int, group_no: str, group_name: str,
                                        min_item_count=None, min_hours=None, min_credits=None,
                                        arrangement_text=None, sort_no=0):
    """仅创建组及最低要求；不补成员或实际学生选择。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, choice_groups=True)
        _clean(session)
        number = _text(group_no, 64)
        values = _choice_group_values(group_name, min_item_count, min_hours, min_credits,
                                      arrangement_text, sort_no)
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            row = EduCurriculumChoiceGroup(org_id=org_id, version_id=version_id, group_no=number,
                                           **values, created_by=current_user.user_id,
                                           updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumChoiceGroupMutation(old.revision + 1, CurriculumChoiceGroupReference(
                row.id, org_id, version_id, number, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_choice_group(session, *, current_user, org_id: UUID, version_id: UUID,
                                        group_id: UUID, expected_revision: int,
                                        group_name=_UNSET, min_item_count=_UNSET, min_hours=_UNSET,
                                        min_credits=_UNSET, arrangement_text=_UNSET, sort_no=_UNSET):
    """省略保留，数量/说明None清空；共享父版本修订及冻结，不改号或换绑。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, choice_groups=True)
        _clean(session)
        changes = dict(group_name=group_name, min_item_count=min_item_count, min_hours=min_hours,
                       min_credits=min_credits, arrangement_text=arrangement_text, sort_no=sort_no)
        if not isinstance(group_id, UUID) or all(value is _UNSET for value in changes.values()):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            rows = await repository.choice_groups(session, current_user, UPDATE_PERMISSION, org_id,
                                                  version_id, identifier=group_id)
            if not rows:
                raise _unavailable()
            group = rows[0]
            values = _choice_group_values(**{key: getattr(group, key) if value is _UNSET else value
                                            for key, value in changes.items()})
            if all(getattr(group, key) == value for key, value in values.items()):
                return CurriculumChoiceGroupMutation(old.revision, CurriculumChoiceGroupReference(*group))
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            if not await repository.change_choice_group(session, group, values, current_user.user_id):
                raise _conflict()
            return CurriculumChoiceGroupMutation(old.revision + 1, CurriculumChoiceGroupReference(
                group.id, org_id, version_id, group.group_no, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


@dataclass(frozen=True)
class CurriculumChoiceMemberReference:
    id: UUID
    org_id: UUID
    version_id: UUID
    group_id: UUID
    item_id: UUID
    is_active: bool
    sort_no: int


@dataclass(frozen=True)
class CurriculumChoiceMemberView:
    """当前可见启停候选；非完整候选集、学生选择或要求达标。"""
    version: CurriculumVersionReference
    group: CurriculumChoiceGroupReference
    members: tuple[CurriculumChoiceMemberReference, ...]


@dataclass(frozen=True)
class CurriculumChoiceMemberMutation:
    revision: int
    member: CurriculumChoiceMemberReference


def _choice_member_values(is_active, sort_no):
    if type(is_active) is not bool or type(sort_no) is not int or not 0 <= sort_no <= 2147483647:
        raise _invalid()
    return dict(is_active=is_active, sort_no=sort_no)


async def _choice_group(session, user, permission, org_id, version_id, group_id):
    if not isinstance(group_id, UUID):
        raise _invalid()
    rows = await repository.choice_groups(session, user, permission, org_id, version_id, identifier=group_id)
    if not rows:
        raise _unavailable()
    return CurriculumChoiceGroupReference(*rows[0])


async def read_curriculum_choice_members(session, *, current_user, org_id: UUID, version_id: UUID, group_id: UUID):
    await _authorize(current_user, READ_PERMISSION, org_id, version_id, items=True, categories=True,
                     choice_groups=True, choice_members=True)
    with session.no_autoflush:
        version = await read_curriculum_version(session, current_user=current_user,
                                                org_id=org_id, version_id=version_id)
        group = await _choice_group(session, current_user, READ_PERMISSION, org_id, version_id, group_id)
        rows = await repository.choice_members(session, current_user, READ_PERMISSION, org_id, version_id, group_id)
        for row in rows:
            await _cell_item(session, current_user, READ_PERMISSION, org_id, version_id, row.item_id)
        return CurriculumChoiceMemberView(version, group, tuple(CurriculumChoiceMemberReference(*row) for row in rows))


async def create_curriculum_choice_member(session, *, current_user, org_id: UUID, version_id: UUID,
                                         group_id: UUID, item_id: UUID, expected_revision: int,
                                         is_active=True, sort_no=0):
    """创建候选关系，启停均不代表学生已选；重复含停用由唯一约束拒绝。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, items=True, categories=True,
                         choice_groups=True, choice_members=True)
        _clean(session)
        values = _choice_member_values(is_active, sort_no)
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _choice_group(session, current_user, UPDATE_PERMISSION, org_id, version_id, group_id)
            item = await _cell_item(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id)
            await _item_course(session, current_user, org_id, item.course_id, new=True)
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            row = EduCurriculumChoiceMember(org_id=org_id, version_id=version_id, group_id=group_id,
                                            item_id=item_id, **values, created_by=current_user.user_id,
                                            updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumChoiceMemberMutation(old.revision + 1, CurriculumChoiceMemberReference(
                row.id, org_id, version_id, group_id, item_id, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_choice_member(session, *, current_user, org_id: UUID, version_id: UUID,
                                         group_id: UUID, member_id: UUID, expected_revision: int,
                                         is_active=_UNSET, sort_no=_UNSET):
    """显式启停及排序，省略保留；不可换绑/删除，不改要求或课程量。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id, items=True, categories=True,
                         choice_groups=True, choice_members=True)
        _clean(session)
        if not isinstance(member_id, UUID) or (is_active is _UNSET and sort_no is _UNSET):
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _choice_group(session, current_user, UPDATE_PERMISSION, org_id, version_id, group_id)
            rows = await repository.choice_members(session, current_user, UPDATE_PERMISSION, org_id,
                                                   version_id, group_id, identifier=member_id)
            if not rows:
                raise _unavailable()
            row = rows[0]
            item = await _cell_item(session, current_user, UPDATE_PERMISSION, org_id, version_id, row.item_id)
            values = _choice_member_values(row.is_active if is_active is _UNSET else is_active,
                                           row.sort_no if sort_no is _UNSET else sort_no)
            if values["is_active"] and not row.is_active:
                await _item_course(session, current_user, org_id, item.course_id, new=True)
            if all(getattr(row, key) == value for key, value in values.items()):
                return CurriculumChoiceMemberMutation(old.revision, CurriculumChoiceMemberReference(*row))
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            if not await repository.change_choice_member(session, row, values, current_user.user_id):
                raise _conflict()
            return CurriculumChoiceMemberMutation(old.revision + 1, CurriculumChoiceMemberReference(
                row.id, org_id, version_id, group_id, row.item_id, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


@dataclass(frozen=True)
class CurriculumChoiceBindingReference:
    id: UUID
    org_id: UUID
    version_id: UUID
    segment_id: UUID
    group_id: UUID | None


@dataclass(frozen=True)
class CurriculumChoiceBindingView:
    version: CurriculumVersionReference
    bindings: tuple[CurriculumChoiceBindingReference, ...]


@dataclass(frozen=True)
class CurriculumChoiceBindingMutation:
    revision: int
    binding: CurriculumChoiceBindingReference


def _choice_binding_values(group_id):
    if group_id is not None and not isinstance(group_id, UUID):
        raise _invalid()
    return dict(group_id=group_id)


async def _choice_binding_segment(session, user, permission, org_id, version_id, item_id, cell_id, segment_id,
                                  *, max_category_nodes=None, checked_categories=None):
    if not isinstance(segment_id, UUID):
        raise _invalid()
    await _segment_cell(session, user, permission, org_id, version_id, item_id, cell_id,
                         max_category_nodes=max_category_nodes, checked_categories=checked_categories)
    rows = await repository.segments(session, user, permission, org_id, version_id, cell_id, identifier=segment_id)
    if not rows:
        raise _unavailable()
    if rows[0].implementation_form_code != "choice":
        raise CurriculumError("选择组绑定仅适用于选择安排形态", 409, "curriculum_choice_binding_form_conflict")


async def _choice_binding_group(session, user, permission, org_id, version_id, group_id):
    if group_id is not None:
        await _choice_group(session, user, permission, org_id, version_id, group_id)


async def read_curriculum_choice_bindings(session, *, current_user, org_id: UUID, version_id: UUID,
                                   item_id: UUID, cell_id: UUID, segment_id: UUID):
    await _authorize(current_user, READ_PERMISSION, org_id, version_id,
                     items=True, cells=True, segments=True, choice_groups=True, choice_bindings=True)
    with session.no_autoflush:
        version = await read_curriculum_version(session, current_user=current_user, org_id=org_id, version_id=version_id)
        await _choice_binding_segment(session, current_user, READ_PERMISSION, org_id, version_id, item_id, cell_id, segment_id)
        rows = await repository.choice_bindings(session, current_user, READ_PERMISSION, org_id, version_id, segment_id)
        for row in rows:
            await _choice_binding_group(session, current_user, READ_PERMISSION, org_id, version_id, row.group_id)
        return CurriculumChoiceBindingView(version, tuple(CurriculumChoiceBindingReference(*row) for row in rows))


async def create_curriculum_choice_binding(session, *, current_user, org_id: UUID, version_id: UUID,
                                    item_id: UUID, cell_id: UUID, segment_id: UUID, expected_revision: int,
                                    group_id=None):
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id,
                         items=True, cells=True, segments=True, choice_groups=True, choice_bindings=True)
        _clean(session)
        values = _choice_binding_values(group_id)
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _choice_binding_segment(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id, cell_id, segment_id)
            await _choice_binding_group(session, current_user, UPDATE_PERMISSION, org_id, version_id, group_id)
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            row = EduCurriculumChoiceBinding(org_id=org_id, version_id=version_id, segment_id=segment_id,
                                       segment_form_code="choice", **values,
                                       created_by=current_user.user_id, updated_by=current_user.user_id)
            await repository.add(session, row)
            return CurriculumChoiceBindingMutation(old.revision + 1, CurriculumChoiceBindingReference(
                row.id, org_id, version_id, segment_id, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise


async def update_curriculum_choice_binding(session, *, current_user, org_id: UUID, version_id: UUID,
                                    item_id: UUID, cell_id: UUID, segment_id: UUID, binding_id: UUID,
                                    expected_revision: int, group_id=_UNSET):
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, version_id,
                         items=True, cells=True, segments=True, choice_groups=True, choice_bindings=True)
        _clean(session)
        if not isinstance(binding_id, UUID) or group_id is _UNSET:
            raise _invalid()
        with session.no_autoflush:
            old = await _editable_version(session, current_user, org_id, version_id, expected_revision)
            await _choice_binding_segment(session, current_user, UPDATE_PERMISSION, org_id, version_id, item_id, cell_id, segment_id)
            rows = await repository.choice_bindings(session, current_user, UPDATE_PERMISSION, org_id,
                                              version_id, segment_id, identifier=binding_id)
            if not rows:
                raise _unavailable()
            row = rows[0]
            await _choice_binding_group(session, current_user, UPDATE_PERMISSION, org_id, version_id, row.group_id)
            values = _choice_binding_values(row.group_id if group_id is _UNSET else group_id)
            if values["group_id"] != row.group_id:
                await _choice_binding_group(session, current_user, UPDATE_PERMISSION, org_id, version_id, values["group_id"])
            if all(getattr(row, key) == value for key, value in values.items()):
                return CurriculumChoiceBindingMutation(old.revision, CurriculumChoiceBindingReference(*row))
            if not await repository.change(session, old, {}, current_user.user_id):
                raise _conflict()
            if not await repository.change_choice_binding(session, row, values, current_user.user_id):
                raise _conflict()
            return CurriculumChoiceBindingMutation(old.revision + 1, CurriculumChoiceBindingReference(
                row.id, org_id, version_id, segment_id, **values))
    except Exception as exc:
        await _rollback(session, exc)
        raise
