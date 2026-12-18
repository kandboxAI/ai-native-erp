"""项目状态和当前成员关系共同决定知识库访问权限与动态功能授权。"""
from sqlalchemy import false
from sqlmodel import select

from app.modules.user_profile.models import SysUser

from .models import ProjectMember, SampleProject

OWNER_KEY = "mini.project"
ROLE_LABELS = {"owner": "负责人", "member": "成员", "reader": "只读"}


def membership(user, project_id, org_id, *, roles=None):
    if "mini" not in getattr(user, "enabled_plugin_keys", ()):
        return false()
    query = select(ProjectMember.id).join(SampleProject, SampleProject.id == ProjectMember.project_id).where(
        SampleProject.id == project_id, SampleProject.org_id == org_id, SampleProject.deleted_at.is_(None),
        ProjectMember.org_id == org_id, ProjectMember.user_id == user.user_id,
        ProjectMember.deleted_at.is_(None), ProjectMember.role_key.in_(roles or ("owner", "member", "reader")),
    )
    if roles:
        query = query.where(SampleProject.status_code == "active")
    return query.correlate_except(ProjectMember, SampleProject).exists()


def writable(user, project_id, org_id):
    return membership(user, project_id, org_id, roles=("owner", "member"))


def managed(user, project_id, org_id):
    return membership(user, project_id, org_id, roles=("owner",))


async def _has_account_binding(session, user, *, enabled_plugin_keys, roles=None):
    if not {"mini", "knowledge"}.issubset(enabled_plugin_keys) or getattr(user, "org_id", None) is None:
        return False
    from app.modules.knowledge.models import KbKnowledgeBase
    from app.modules.knowledge.repository import base_connection_alive_condition

    query = (
        select(KbKnowledgeBase.id)
        .join(SampleProject, SampleProject.id == KbKnowledgeBase.owner_entity_id)
        .join(ProjectMember, ProjectMember.project_id == SampleProject.id)
        .where(
            KbKnowledgeBase.owner_key == OWNER_KEY,
            KbKnowledgeBase.org_id == user.org_id,
            KbKnowledgeBase.is_active.is_(True),
            KbKnowledgeBase.deleted_at.is_(None),
            base_connection_alive_condition(),
            SampleProject.org_id == KbKnowledgeBase.org_id,
            SampleProject.deleted_at.is_(None),
            ProjectMember.org_id == KbKnowledgeBase.org_id,
            ProjectMember.user_id == user.id,
            ProjectMember.deleted_at.is_(None),
            ProjectMember.role_key.in_(roles or ("owner", "member", "reader")),
        )
    )
    if roles:
        query = query.where(SampleProject.status_code == "active")
    return (await session.exec(query.limit(1))).first() is not None


async def has_writable_account_binding(session, user, *, enabled_plugin_keys):
    return await _has_account_binding(
        session, user, enabled_plugin_keys=enabled_plugin_keys, roles=("owner", "member"),
    )


async def has_readable_account_binding(session, user, *, enabled_plugin_keys):
    return await _has_account_binding(session, user, enabled_plugin_keys=enabled_plugin_keys)


async def audience_rows(session, document_ids):
    from app.modules.knowledge.models import KbDocument, KbKnowledgeBase

    statement = (
        select(KbDocument.id, SysUser.id, SysUser.display_name, KbKnowledgeBase.id, ProjectMember.role_key)
        .select_from(KbDocument)
        .join(KbKnowledgeBase, KbKnowledgeBase.id == KbDocument.knowledge_base_id)
        .join(SampleProject, SampleProject.id == KbKnowledgeBase.owner_entity_id)
        .join(ProjectMember, ProjectMember.project_id == SampleProject.id)
        .join(SysUser, SysUser.id == ProjectMember.user_id)
        .where(
            KbDocument.id.in_(document_ids),
            KbDocument.deleted_at.is_(None),
            KbDocument.org_id == KbKnowledgeBase.org_id,
            KbKnowledgeBase.owner_key == OWNER_KEY,
            KbKnowledgeBase.is_active.is_(True),
            KbKnowledgeBase.deleted_at.is_(None),
            SampleProject.org_id == KbKnowledgeBase.org_id,
            SampleProject.deleted_at.is_(None),
            ProjectMember.org_id == KbKnowledgeBase.org_id,
            ProjectMember.deleted_at.is_(None),
            ProjectMember.role_key.in_(("owner", "member", "reader")),
            SysUser.is_active.is_(True),
            SysUser.deleted_at.is_(None),
        )
        .order_by(KbDocument.id, ProjectMember.created_at, SysUser.id)
    )
    return [
        (document_id, user_id, None, None, base_id, f"项目{ROLE_LABELS.get(role_key, '成员')}·{name}")
        for document_id, user_id, name, base_id, role_key in (await session.execute(statement)).all()
    ]


async def member_details(session, user, base):
    """返回项目知识库当前生效的协作成员及权限映射，供知识库权限设置页面只读展示。"""
    if "mini" not in getattr(user, "enabled_plugin_keys", ()) or not getattr(base, "owner_entity_id", None):
        return []
    statement = (
        select(
            SysUser.id,
            SysUser.display_name,
            ProjectMember.role_key,
            SampleProject.project_name,
            SampleProject.status_code,
        )
        .select_from(ProjectMember)
        .join(SampleProject, SampleProject.id == ProjectMember.project_id)
        .join(SysUser, SysUser.id == ProjectMember.user_id)
        .where(
            SampleProject.id == base.owner_entity_id,
            SampleProject.org_id == base.org_id,
            SampleProject.deleted_at.is_(None),
            ProjectMember.org_id == base.org_id,
            ProjectMember.deleted_at.is_(None),
            ProjectMember.role_key.in_(("owner", "member", "reader")),
            SysUser.org_id == base.org_id,
            SysUser.is_active.is_(True),
            SysUser.deleted_at.is_(None),
        )
        .order_by(ProjectMember.created_at, SysUser.display_name, SysUser.id)
    )
    rows = (await session.execute(statement)).all()
    result = []
    for user_id, display_name, role_key, project_name, status_code in rows:
        active = status_code == "active"
        if active and role_key == "owner":
            permissions = ["read", "contribute", "manage"]
        elif active and role_key == "member":
            permissions = ["read", "contribute"]
        else:
            permissions = ["read"]
        result.append({
            "user_id": str(user_id),
            "display_name": display_name,
            "role_key": role_key,
            "role_label": f"项目{ROLE_LABELS.get(role_key, '成员')}",
            "source_label": f"项目协作（{project_name}）" if active else f"项目协作（{project_name} · 已结束只读）",
            "maintain_hint": "在项目协作中维护",
            "permissions": permissions,
        })
    return result


BASE_MEMBERS = {OWNER_KEY: writable}
BASE_READERS = {OWNER_KEY: membership}
BASE_MANAGERS = {OWNER_KEY: managed}
BASE_PERMISSION_SCOPES = {OWNER_KEY: has_writable_account_binding}
BASE_READ_PERMISSION_SCOPES = {OWNER_KEY: has_readable_account_binding}
BASE_AUDIENCES = {OWNER_KEY: audience_rows}
BASE_MEMBER_DETAILS = {OWNER_KEY: member_details}
