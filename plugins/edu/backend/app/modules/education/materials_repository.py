"""教材目录查询；物料读取只发布教材关联的基础字段，库存由 inv 入口独立授权。"""

from __future__ import annotations

from uuid import UUID
from sqlalchemy import func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession
from app.auth.scope_filters import scoped_conditions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.modules.dictionary.models import SysDict
from app.modules.dictionary_item.models import SysDictItem
from app.modules.inventory.models import MdItem, MdItemCategory
from .models import EduClass, EduCourse, EduMajor, EduResTextbook, EduTerm

PERM = "education:materials:view"

# ─────────────────────────── 字典 ───────────────────────────
async def dictionaries(session: AsyncSession, code: str) -> list[dict[str, str]]:
    """字典取值（`{value, label}`），供前端下拉与后端标签回填共用。"""
    rows = (
        await session.exec(
            select(SysDictItem.item_code, SysDictItem.item_name)
            .join(SysDict, SysDict.id == SysDictItem.dict_id)
            .where(
                SysDict.dict_code == code,
                SysDict.is_active.is_(True),
                SysDict.deleted_at.is_(None),
                SysDictItem.is_active.is_(True),
                SysDictItem.deleted_at.is_(None),
            )
            .order_by(SysDictItem.sort_no)
        )
    ).all()
    return [{"value": row[0], "label": row[1]} for row in rows]


async def label_map(session: AsyncSession, code: str) -> dict[str, str]:
    return {item["value"]: item["label"] for item in await dictionaries(session, code)}


# ─────────────────────────── 选项 ───────────────────────────
async def categories(session: AsyncSession) -> list[tuple[UUID, str]]:
    """教材物品分类：唯一来源是 `md_item_category`（不另建字典，避免两处口径）。"""
    rows = (
        await session.exec(
            select(MdItemCategory.id, MdItemCategory.category_name)
            .where(MdItemCategory.deleted_at.is_(None))
            .order_by(MdItemCategory.category_name)
        )
    ).all()
    return [(row[0], row[1]) for row in rows]


async def category_id_of_name(session: AsyncSession, category_name: str) -> UUID | None:
    return (
        await session.exec(
            select(MdItemCategory.id).where(
                MdItemCategory.category_name == category_name,
                MdItemCategory.deleted_at.is_(None),
            )
        )
    ).first()


async def classes(session: AsyncSession, user: AuthenticatedUser) -> list[tuple[UUID, str]]:
    rows = (
        await session.exec(
            select(EduClass.id, EduClass.class_name)
            .where(*scoped_conditions(EduClass, user, PERM))
            .order_by(EduClass.class_name)
            .limit(500)
        )
    ).all()
    return [(row[0], row[1]) for row in rows]


async def courses(session: AsyncSession, user: AuthenticatedUser) -> list[tuple[UUID, str]]:
    rows = (
        await session.exec(
            select(EduCourse.id, EduCourse.course_name)
            .where(*scoped_conditions(EduCourse, user, PERM))
            .order_by(EduCourse.course_name)
            .limit(500)
        )
    ).all()
    return [(row[0], row[1]) for row in rows]


async def terms(session: AsyncSession, user: AuthenticatedUser) -> list[tuple[UUID, str]]:
    rows = (
        await session.exec(
            select(EduTerm.id, EduTerm.term_name)
            .where(*scoped_conditions(EduTerm, user, PERM))
            .order_by(EduTerm.start_date.desc())
            .limit(100)
        )
    ).all()
    return [(row[0], row[1]) for row in rows]


async def majors(session: AsyncSession, user: AuthenticatedUser) -> list[tuple[UUID, str]]:
    rows = (
        await session.exec(
            select(EduMajor.id, EduMajor.major_name)
            .where(*scoped_conditions(EduMajor, user, PERM))
            .order_by(EduMajor.major_name)
            .limit(500)
        )
    ).all()
    return [(row[0], row[1]) for row in rows]


async def item_rows(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    keyword: str | None = None,
    category_id: UUID | None = None,
    is_active: bool | None = None,
    limit: int = 20,
    offset: int = 0,
    permission: str = PERM,
):
    """教材档案：只读取当前权限范围内未删除的教材扩展及关联物料。"""
    conditions = scoped_conditions(EduResTextbook, user, permission)
    conditions.append(MdItem.deleted_at.is_(None))
    if category_id is not None:
        conditions.append(MdItem.category_id == category_id)
    if is_active is not None:
        conditions.append(MdItem.is_active.is_(is_active))
    if keyword:
        pattern = f"%{keyword.strip()}%"
        conditions.append(or_(MdItem.item_no.ilike(pattern), MdItem.item_name.ilike(pattern), EduResTextbook.isbn.ilike(pattern)))
    base = select(MdItem, MdItemCategory.category_name, EduResTextbook).join(
        EduResTextbook, EduResTextbook.item_id == MdItem.id).outerjoin(
        MdItemCategory, MdItemCategory.id == MdItem.category_id).where(*conditions)
    total = (await session.exec(select(func.count()).select_from(base.subquery()))).one()
    rows = (await session.exec(base.order_by(MdItem.item_no).limit(limit).offset(offset))).all()
    return int(total or 0), [(row[0], row[1], row[2]) for row in rows]


async def major_names(session: AsyncSession, major_ids: set[UUID]) -> dict[UUID, str]:
    if not major_ids:
        return {}
    rows = (
        await session.exec(
            select(EduMajor.id, EduMajor.major_name).where(EduMajor.id.in_(major_ids))
        )
    ).all()
    return {row[0]: row[1] for row in rows}




async def scoped_textbook(session, item_id, user, permission):
    return (await session.exec(select(EduResTextbook).where(EduResTextbook.item_id == item_id,
        *scoped_conditions(EduResTextbook, user, permission)).with_for_update())).first()


async def save_textbook(session, textbook):
    session.add(textbook)
    await session.flush()


async def validate_textbook_references(session, payload, user, permission):
    for model, field, label in ((EduMajor, "applicable_major_id", "专业"), (EduCourse, "applicable_course_id", "课程")):
        value = getattr(payload, field)
        if value is not None:
            row = (await session.exec(select(model.id).where(model.id == value,
                *scoped_conditions(model, user, permission)).with_for_update(read=True))).first()
            if row is None:
                raise AppException(f"适用{label}不存在或不在当前数据范围内", status_code=422)


async def issue_for_request(session, request_id):
    """调用方已按该领用单完成鉴权；只发布同单的一对一扩展。"""
    from .models import EduResTextbookIssue
    return (await session.exec(select(EduResTextbookIssue).where(
        EduResTextbookIssue.requisition_id == request_id, EduResTextbookIssue.deleted_at.is_(None)
    ))).first()
