"""教育组织范围：学校、校区选择与校内关联查询。"""
from uuid import UUID
from fastapi import status
from sqlalchemy import select
from sqlmodel.ext.asyncio.session import AsyncSession
from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.modules.organization.models import SysOrg
from app.modules.organization.validators import get_active_org
ORG_TYPE_CAMPUS = "campus"
ORG_TYPE_SCHOOL = "school"
# 租户根组织的默认类型。当前数据里「示例组织」就是这一层，不是 school。
ORG_TYPE_INSTANCE = "organization"
SCHOOL_LEVEL_TYPES = {ORG_TYPE_SCHOOL, ORG_TYPE_INSTANCE}

def is_school_or_campus(org: SysOrg) -> bool:
    """学校实例、类型为学校的组织，或校区。有下级校区的学校仍然可以选。"""
    return org.org_type_code in {*SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS}

async def ensure_campus_org(session: AsyncSession, current_user: AuthenticatedUser | None, org_id: UUID | None) -> UUID:
    """校验 org_id：组织存在、未删除、启用，且为学校或校区。返回 org_id。

    current_user 仅为与框架 CRUD 的调用签名一致；访问权限由调用方（数据范围）校验。
    """
    del current_user
    if org_id is None:
        raise AppException("请选择学校或校区", status_code=status.HTTP_400_BAD_REQUEST)
    org = await get_active_org(session, UUID(str(org_id)))
    if not is_school_or_campus(org):
        raise AppException("请选择学校或校区，不能选择集团", status_code=status.HTTP_400_BAD_REQUEST)
    return org.id

def _org_sort_key(row: SysOrg):
    return (row.sort_no is None, row.sort_no or 0, row.org_name)

async def organization_tree(session: AsyncSession, rows: list[SysOrg]) -> list[dict]:
    """学校为第一级，校区挂在其下。

    租户根组织常见类型是 organization（如示例组织），不能只认 school，否则校区会变成第一级。
    """
    by_id = {row.id: row for row in rows}
    missing_parent_ids = {
        row.parent_id for row in rows
        if row.org_type_code == ORG_TYPE_CAMPUS and row.parent_id and row.parent_id not in by_id
    }
    if missing_parent_ids:
        parents = (
            await session.execute(
                select(SysOrg).where(
                    SysOrg.id.in_(missing_parent_ids),
                    SysOrg.deleted_at.is_(None),
                    SysOrg.is_active.is_(True),
                    SysOrg.org_type_code.in_(SCHOOL_LEVEL_TYPES),
                )
            )
        ).scalars().all()
        for parent in parents:
            by_id.setdefault(parent.id, parent)
    children: dict[UUID, list[SysOrg]] = {}
    for row in rows:
        parent = by_id.get(row.parent_id) if row.parent_id else None
        if row.org_type_code == ORG_TYPE_CAMPUS and parent is not None and parent.org_type_code in SCHOOL_LEVEL_TYPES:
            children.setdefault(parent.id, []).append(row)
    used = {row.id for items in children.values() for row in items}
    tree: list[dict] = []
    for school in sorted((row for row in by_id.values() if row.org_type_code in SCHOOL_LEVEL_TYPES), key=_org_sort_key):
        item: dict = {"label": school.org_name, "value": str(school.id)}
        campuses = sorted(children.get(school.id, []), key=_org_sort_key)
        if campuses:
            item["children"] = [{"label": campus.org_name, "value": str(campus.id)} for campus in campuses]
        tree.append(item)
    for campus in sorted((row for row in rows if row.org_type_code == ORG_TYPE_CAMPUS and row.id not in used), key=_org_sort_key):
        tree.append({"label": campus.org_name, "value": str(campus.id)})
    return tree

def school_choices(tree: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """选项只保留学校。校区归到上级学校，调用方用返回的映射筛选班级。"""
    choices: list[dict] = []
    owner: dict[str, str] = {}
    for node in tree:
        choices.append({"value": node["value"], "label": node["label"]})
        owner[node["value"]] = node["value"]
        for child in node.get("children") or []:
            owner[child["value"]] = node["value"]
    return choices, owner

async def school_family_ids(session: AsyncSession, org_id: UUID) -> set[UUID]:
    """一所学校及其校区。传入校区时先回到上级学校。"""
    org = await session.get(SysOrg, org_id)
    if org is None or org.deleted_at is not None:
        return {org_id}
    school_id = org.parent_id if org.org_type_code == ORG_TYPE_CAMPUS and org.parent_id else org.id
    campuses = (
        await session.execute(
            select(SysOrg).where(
                SysOrg.parent_id == school_id,
                SysOrg.org_type_code == ORG_TYPE_CAMPUS,
                SysOrg.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    return {school_id, *(row.id for row in campuses)}

async def ensure_campus_org_access(
    session: AsyncSession,
    current_user: AuthenticatedUser,
    org_id: UUID | None,
    permission_key: str | None = None,
) -> UUID:
    """先校验当前用户可访问该组织，再校验为学校或校区。"""
    accessed = ensure_org_access(current_user, org_id, permission_key)
    return await ensure_campus_org(session, current_user, accessed)
