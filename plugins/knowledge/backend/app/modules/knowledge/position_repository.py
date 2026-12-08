"""岗位知识绑定及动态许可；HR 仅通过 L1 的成员查询契约提供有效任职。"""
from sqlalchemy import exists
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.modules.position.membership import position_membership_condition, account_position_membership_condition
from app.modules.position.models import SysPosition
from .models import AiKnowledgeConnection, AiKnowledgeCredentialBinding, KbDocument, KbKnowledgeBase, KbPositionBinding


def member_condition(user, base_id, org_id):
    return exists(select(KbPositionBinding.id).where(
        KbPositionBinding.knowledge_base_id == base_id, KbPositionBinding.org_id == org_id,
        KbPositionBinding.deleted_at.is_(None), KbPositionBinding.is_active.is_(True),
        position_membership_condition(user, KbPositionBinding.position_id, KbPositionBinding.org_id)))


async def position(session, position_id, user, *, for_update=False):
    statement = select(SysPosition).where(SysPosition.id == position_id,
        *scoped_conditions(SysPosition, user, "knowledge:authorization:manage"))
    if for_update:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


async def binding(session, position_id, *, for_update=False):
    statement = select(KbPositionBinding).where(KbPositionBinding.position_id == position_id,
        KbPositionBinding.deleted_at.is_(None))
    if for_update:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


async def binding_has_live_connection(session, row) -> bool:
    """检查岗位绑定的知识库及其所属引擎连接是否仍未软删除。"""
    if row is None:
        return False
    return (await session.exec(
        select(KbKnowledgeBase.id)
        .join(AiKnowledgeConnection, AiKnowledgeConnection.id == KbKnowledgeBase.connection_id)
        .where(
            KbKnowledgeBase.id == row.knowledge_base_id,
            KbKnowledgeBase.deleted_at.is_(None),
            AiKnowledgeConnection.deleted_at.is_(None),
        )
        .limit(1)
    )).first() is not None


async def lifecycle_connections(session, org_id, user):
    from .repository import list_rows
    return [row for row in await list_rows(session, AiKnowledgeConnection, user, "knowledge:authorization:manage")
            if row.org_id == org_id and row.is_active]


async def lifecycle_creation_allowed(session, position, *, require_active=True):
    """新增只为启用岗位建库；编辑主动补建可处理停用岗位，仍校验部门有效。"""
    from app.modules.department.models import SysDepartment
    statement = select(SysPosition.id).join(SysDepartment, SysDepartment.id == SysPosition.department_id).where(
        SysPosition.id == position.id, SysPosition.org_id == position.org_id,
        SysPosition.deleted_at.is_(None), SysDepartment.org_id == position.org_id,
        SysDepartment.is_active.is_(True), SysDepartment.deleted_at.is_(None))
    if require_active:
        statement = statement.where(SysPosition.is_active.is_(True))
    return (await session.exec(statement.limit(1))).first() is not None


async def base_binding(session, base_id):
    return (await session.exec(select(KbPositionBinding).where(KbPositionBinding.knowledge_base_id == base_id,
        KbPositionBinding.deleted_at.is_(None)))).first()


async def memory_document(session, base_id):
    return (await session.exec(select(KbDocument).where(
        KbDocument.knowledge_base_id == base_id, KbDocument.document_name == "岗位工作.md",
        KbDocument.deleted_at.is_(None)).with_for_update())).one_or_none()


async def requires_review(session, document, base):
    # 调用方已按权限和范围读取文档及所属知识库。
    if base.is_review_exempt:
        return False
    # 未配置整库免审时，保留业务文档审核与普通岗位资料免审规则。
    if document is not None and document.owner_key:
        return True
    base_id = document.knowledge_base_id if document is not None else base.id
    org_id = document.org_id if document is not None else base.org_id
    binding = await base_binding(session, base_id)
    return not (binding and binding.is_active and binding.org_id == org_id)


async def configuration_base(session, base_id, user):
    """历史绑定的管理读取：库被软删除后，原管理员仍能改绑新库。"""
    from .repository import base_operation_condition
    return (await session.exec(select(KbKnowledgeBase).where(KbKnowledgeBase.id == base_id,
        *scoped_conditions(KbKnowledgeBase, user, "knowledge:authorization:manage", include_deleted=True),
        base_operation_condition(user, KbKnowledgeBase.id, KbKnowledgeBase.org_id, "manage")))).first()


async def audience_rows(session, document_ids):
    return (await session.exec(select(KbDocument.id, SysPosition.id, SysPosition.position_name)
        .join(KbPositionBinding, KbPositionBinding.knowledge_base_id == KbDocument.knowledge_base_id)
        .join(SysPosition, SysPosition.id == KbPositionBinding.position_id)
        .where(KbDocument.id.in_(document_ids), KbDocument.deleted_at.is_(None),
            KbDocument.is_base_permissions_inherited.is_(True),
            KbPositionBinding.org_id == KbDocument.org_id, KbPositionBinding.deleted_at.is_(None),
            KbPositionBinding.is_active.is_(True), SysPosition.org_id == KbDocument.org_id,
            SysPosition.is_active.is_(True), SysPosition.deleted_at.is_(None)))).all()


async def current_bindings(session, user):
    return (await session.exec(select(KbPositionBinding, SysPosition, KbKnowledgeBase)
        .join(SysPosition, SysPosition.id == KbPositionBinding.position_id)
        .join(KbKnowledgeBase, KbKnowledgeBase.id == KbPositionBinding.knowledge_base_id)
        .join(AiKnowledgeConnection, AiKnowledgeConnection.id == KbKnowledgeBase.connection_id)
        .join(AiKnowledgeCredentialBinding, AiKnowledgeCredentialBinding.id == AiKnowledgeConnection.credential_binding_id)
        .where(*scoped_conditions(KbKnowledgeBase, user, "knowledge:read"),
            KbKnowledgeBase.is_active.is_(True), KbPositionBinding.is_active.is_(True),
            AiKnowledgeConnection.is_active.is_(True), AiKnowledgeConnection.deleted_at.is_(None),
            AiKnowledgeCredentialBinding.is_active.is_(True), AiKnowledgeCredentialBinding.deleted_at.is_(None),
            AiKnowledgeCredentialBinding.org_id == KbPositionBinding.org_id, AiKnowledgeConnection.org_id == KbPositionBinding.org_id,
            KbPositionBinding.deleted_at.is_(None), KbPositionBinding.org_id == KbKnowledgeBase.org_id,
            position_membership_condition(user, KbPositionBinding.position_id, KbPositionBinding.org_id))
        .order_by(SysPosition.position_name, SysPosition.id))).all()



async def has_account_binding(session, user_id, org_id):
    """账号直接选中的岗位至少有一个有效知识库绑定，才补充知识读取与编辑功能。"""
    return (await session.exec(select(KbPositionBinding.id)
        .join(KbKnowledgeBase, KbKnowledgeBase.id == KbPositionBinding.knowledge_base_id)
        .where(KbPositionBinding.org_id == org_id, KbPositionBinding.is_active.is_(True),
            KbPositionBinding.deleted_at.is_(None), KbKnowledgeBase.org_id == org_id,
            KbKnowledgeBase.is_active.is_(True), KbKnowledgeBase.deleted_at.is_(None),
            account_position_membership_condition(user_id, KbPositionBinding.position_id, KbPositionBinding.org_id))
        .limit(1))).first() is not None


async def current_members(session, user, base):
    """人工授权名单沿用实际岗位成员条件，同时限制可见账号范围，不复制授权记录。"""
    from sqlalchemy.orm import aliased
    from app.modules.user_profile.models import SysUser
    from app.modules.user_profile.service import scope_condition
    position = aliased(SysPosition)
    statement = select(SysUser.id, SysUser.display_name, position.position_name).select_from(SysUser).join(
        KbPositionBinding, KbPositionBinding.org_id == SysUser.org_id).join(position, position.id == KbPositionBinding.position_id).where(
        SysUser.org_id == base.org_id, SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
        KbPositionBinding.knowledge_base_id == base.id, KbPositionBinding.deleted_at.is_(None),
        KbPositionBinding.is_active.is_(True), position.org_id == base.org_id,
        position.is_active.is_(True), position.deleted_at.is_(None),
        position_membership_condition(user, KbPositionBinding.position_id, KbPositionBinding.org_id, user_id=SysUser.id))
    condition = scope_condition(user, "knowledge:authorization:manage")
    if condition is not None:
        statement = statement.where(condition)
    rows = (await session.exec(statement.order_by(SysUser.display_name, SysUser.id))).all()
    return [{"user_id": str(user_id), "display_name": name, "position_name": position_name} for user_id, name, position_name in rows]
