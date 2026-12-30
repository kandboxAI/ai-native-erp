"""本模块持久化及读取授权；用户/角色只读契约限于有效身份和当前角色关系。"""

from uuid import UUID

from sqlalchemy import and_, exists, func, literal, or_, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.framework.harness_context import is_model_request
from app.framework.db.models import utc_now
from app.framework.db.tenant import get_tenant_schema
from app.modules.file.models import FileAttachment
from app.modules.role.models import SysRole
from app.modules.organization.models import SysOrg
from app.modules.user_profile.models import SysUser
from app.modules.user_profile.service import scope_condition as user_scope_condition
from app.modules.user_role.models import SysUserRole
from app.modules.department.models import SysDepartment

from .models import AiKnowledgeConnection, AiKnowledgeCredentialBinding, AiKnowledgeSecret, KbDocument, KbDocumentFolder, KbDocumentVersion, KbKnowledgeBase, KbReadGrant, KbBaseGrant, KbPositionBinding
from .version_content import version_hash
from .business_scope import EXCLUSIVE_OWNERS, project_access, restrict_project, document_condition, base_member_condition, providers
from .position_repository import member_condition as position_member_condition
from .position_repository import audience_rows as position_audience_rows


def subject_condition(grant, user):
    """许可主体只读取有效用户、当前角色及当前部门；不缓存任职关系。"""
    roles = select(SysUserRole.role_id).join(SysRole, SysRole.id == SysUserRole.role_id).where(
        SysUserRole.user_id == user.user_id, SysRole.is_active.is_(True), SysRole.deleted_at.is_(None))
    department = select(SysUser.department_id).join(SysDepartment, SysDepartment.id == SysUser.department_id).where(
        SysUser.id == user.user_id, SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
        SysDepartment.is_active.is_(True), SysDepartment.deleted_at.is_(None))
    return or_(grant.user_id == user.user_id, grant.role_id.in_(roles), grant.department_id.in_(department))


def explicit_base_manage_condition(user, base_id, org_id):
    """显式库管理许可或建库人身份；不含技术连接管理的全局兜底。"""
    explicit = exists(select(KbBaseGrant.id).where(
        KbBaseGrant.knowledge_base_id == base_id, KbBaseGrant.org_id == org_id,
        KbBaseGrant.operation_key == "manage", KbBaseGrant.is_active.is_(True),
        KbBaseGrant.deleted_at.is_(None), subject_condition(KbBaseGrant, user)))
    creator_base = aliased(KbKnowledgeBase)
    created = exists(select(creator_base.id).where(
        creator_base.id == base_id, creator_base.org_id == org_id,
        creator_base.created_by == user.user_id, creator_base.deleted_at.is_(None),
    ))
    return or_(explicit, created)


def base_operation_condition(user, base_id, org_id, operation="manage"):
    mode = "BASE_MEMBERS" if operation == "contribute" else "BASE_MANAGERS"
    return restrict_project(user, base_id, org_id, mode, ordinary_base_operation(user, base_id, org_id, operation))


def ordinary_base_operation(user, base_id, org_id, operation):
    # 连接管理是明确的技术管理能力，负责新库初始化及逐库管理许可配置，不隐含读取。
    if operation == "manage" and "knowledge:connection:manage" in user.permissions:
        return True
    if operation == "manage":
        return explicit_base_manage_condition(user, base_id, org_id)
    explicit = exists(select(KbBaseGrant.id).where(
        KbBaseGrant.knowledge_base_id == base_id, KbBaseGrant.org_id == org_id,
        KbBaseGrant.operation_key == operation, KbBaseGrant.is_active.is_(True),
        KbBaseGrant.deleted_at.is_(None), subject_condition(KbBaseGrant, user)))
    if operation == "contribute":
        return or_(explicit, explicit_base_manage_condition(user, base_id, org_id),
                   position_member_condition(user, base_id, org_id),
                   base_member_condition(user, base_id, org_id))
    return explicit


def base_visibility_condition(user, base_id, org_id, permission):
    operation = "contribute" if permission == "knowledge:contribute" else "manage"
    if operation == "contribute" and "knowledge:authorization:manage" in user.permissions:
        return or_(base_operation_condition(user, base_id, org_id, "contribute"),
                   base_operation_condition(user, base_id, org_id, "manage"))
    return base_operation_condition(user, base_id, org_id, operation)


def created_in_erp_condition():
    # 从引擎登记的记录只把操作者记为登记人，不能因此取得原文权限。
    return ~exists(select(KbDocumentVersion.id).where(
        KbDocumentVersion.document_id == KbDocument.id, KbDocumentVersion.version_no == 1,
        KbDocumentVersion.is_engine_baseline.is_(True),
    ).correlate(KbDocument))


def document_creator_condition(user):
    return and_(KbDocument.created_by == user.user_id, created_in_erp_condition())


def contribution_document_condition(user):
    """列表与直接 ID 使用相同边界，贡献某库不表示能发现该库全部文档。"""
    management = and_(*scoped_conditions(KbDocument, user, "knowledge:authorization:manage"),
        base_operation_condition(user, KbDocument.knowledge_base_id, KbDocument.org_id, "manage")) \
        if "knowledge:authorization:manage" in user.permissions else False
    reading = and_(*scoped_conditions(KbDocument, user, "knowledge:read"),
        read_grant_condition(user, include_creator=not is_model_request())) \
        if "knowledge:read" in user.permissions else False
    return or_(management, reading, and_(KbDocument.created_by == user.user_id,
        KbDocument.weknora_knowledge_no.is_(None)))


async def missing_knowledge_tables(session):
    """开通前验证当前租户已迁移，避免把只生成了菜单的功能标记为就绪。"""
    tables = (AiKnowledgeCredentialBinding, AiKnowledgeSecret, AiKnowledgeConnection, KbKnowledgeBase, KbDocument, KbDocumentFolder, KbReadGrant, KbBaseGrant, KbDocumentVersion, KbPositionBinding)
    missing = []
    for model in tables:
        if (await session.exec(select(func.to_regclass(model.__tablename__)))).first() is None:
            missing.append(model.__tablename__)
    return missing


async def credential_binding(session, binding_id):
    return (await session.exec(select(AiKnowledgeCredentialBinding).where(
        AiKnowledgeCredentialBinding.id == binding_id,
        AiKnowledgeCredentialBinding.is_active.is_(True),
        AiKnowledgeCredentialBinding.deleted_at.is_(None),
    ))).first()


async def binding_org_exists(session, org_id):
    """引擎配置的组织只读契约：有效、未删除的当前租户组织。"""
    return (await session.exec(select(SysOrg.id).where(
        SysOrg.id == org_id, SysOrg.is_active.is_(True), SysOrg.deleted_at.is_(None),
    ))).first() is not None


async def invalidate_binding_documents(session, binding_id, user):
    connections = (await session.exec(select(AiKnowledgeConnection.id).where(
        AiKnowledgeConnection.credential_binding_id == binding_id,
    ))).all()
    for connection_id in connections:
        await invalidate_connection_documents(session, connection_id, user)


async def list_rows(session, model, user, permission, *conditions):
    statement = select(model).where(*scoped_conditions(model, user, permission), *conditions).order_by(model.created_at.desc()).limit(200)
    if model is KbDocument:
        statement = statement.where(document_condition(user))
    if model is KbKnowledgeBase:
        statement = statement.where(base_visibility_condition(user, model.id, model.org_id, permission))
    return list((await session.exec(statement)).all())


def base_connection_alive_condition():
    return exists(select(AiKnowledgeConnection.id).where(
        AiKnowledgeConnection.id == KbKnowledgeBase.connection_id,
        AiKnowledgeConnection.org_id == KbKnowledgeBase.org_id,
        AiKnowledgeConnection.deleted_at.is_(None),
    ))


async def owner_base(session, owner_key, owner_entity_id, *, for_update=False, include_orphaned=False):
    """调用方先校验所属业务实体范围；默认只查询所属连接仍有效的唯一绑定。"""
    statement = select(KbKnowledgeBase).where(KbKnowledgeBase.owner_key == owner_key,
        KbKnowledgeBase.owner_entity_id == owner_entity_id, KbKnowledgeBase.deleted_at.is_(None))
    if not include_orphaned:
        statement = statement.where(base_connection_alive_condition())
    if for_update:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


async def manageable_owner_bases(session, user, org_id, owner_key, owner_entity_id):
    return await list_rows(session, KbKnowledgeBase, user, "knowledge:authorization:manage",
        KbKnowledgeBase.org_id == org_id, KbKnowledgeBase.is_active.is_(True),
        base_connection_alive_condition(),
        or_(KbKnowledgeBase.owner_key.is_(None), and_(KbKnowledgeBase.owner_key == owner_key,
            KbKnowledgeBase.owner_entity_id == owner_entity_id)),
        ~exists(select(KbPositionBinding.id).where(KbPositionBinding.knowledge_base_id == KbKnowledgeBase.id,
            KbPositionBinding.deleted_at.is_(None))))


async def manageable_bases_by_name(session, user, org_id, name):
    # 保留可管理的停用库和已占用库，但排除所属引擎连接已删除的孤儿库。
    return await list_rows(session, KbKnowledgeBase, user, "knowledge:authorization:manage",
        KbKnowledgeBase.org_id == org_id, KbKnowledgeBase.knowledge_base_name == name,
        base_connection_alive_condition())


async def connection_cleanup_records(session, connection_id):
    """查询待删连接下仍未软删除的知识库、岗位绑定和文档，用于解绑清理（不删除远端库）。"""
    bases = list((await session.exec(select(KbKnowledgeBase).where(
        KbKnowledgeBase.connection_id == connection_id, KbKnowledgeBase.deleted_at.is_(None),
    ).order_by(KbKnowledgeBase.id).with_for_update())).all())
    if not bases:
        return [], [], []
    base_ids = [row.id for row in bases]
    bindings = list((await session.exec(select(KbPositionBinding).where(
        KbPositionBinding.knowledge_base_id.in_(base_ids), KbPositionBinding.deleted_at.is_(None),
    ).order_by(KbPositionBinding.id).with_for_update())).all())
    documents = list((await session.exec(select(KbDocument).where(
        KbDocument.knowledge_base_id.in_(base_ids), KbDocument.deleted_at.is_(None),
    ).order_by(KbDocument.id).with_for_update())).all())
    return bases, bindings, documents


async def manageable_base_ids(session, user, *, base_ids=None):
    if "knowledge:authorization:manage" not in user.permissions:
        return set()
    if base_ids is not None and not base_ids:
        return set()
    statement = select(KbKnowledgeBase.id).where(
        *scoped_conditions(KbKnowledgeBase, user, "knowledge:authorization:manage"),
        base_operation_condition(user, KbKnowledgeBase.id, KbKnowledgeBase.org_id, "manage"))
    if base_ids is not None:
        statement = statement.where(KbKnowledgeBase.id.in_(base_ids))
    return set((await session.exec(statement)).all())


async def base_options(session, user, payload):
    """只读可管理且可用的知识库标识和名称，不查询凭据及原文。"""
    permission = "knowledge:contribute" if "knowledge:contribute" in user.permissions else "knowledge:authorization:manage"
    statement = select(KbKnowledgeBase.id, KbKnowledgeBase.knowledge_base_name).join(
        AiKnowledgeConnection, AiKnowledgeConnection.id == KbKnowledgeBase.connection_id,
    ).where(
        *scoped_conditions(KbKnowledgeBase, user, permission),
        *scoped_conditions(AiKnowledgeConnection, user, permission),
        KbKnowledgeBase.org_id == AiKnowledgeConnection.org_id,
        KbKnowledgeBase.is_active.is_(True), AiKnowledgeConnection.is_active.is_(True),
        base_visibility_condition(user, KbKnowledgeBase.id, KbKnowledgeBase.org_id, permission),
    )
    if payload.query:
        statement = statement.where(KbKnowledgeBase.knowledge_base_name.icontains(payload.query, autoescape=True))
    statement = statement.order_by(KbKnowledgeBase.knowledge_base_name, KbKnowledgeBase.id).offset(payload.offset).limit(payload.limit + 1)
    return list((await session.exec(statement)).all())


def writable_document_statement(user, base_id=None, query="", *, permission=None):
    permission = permission or (
        "knowledge:contribute" if "knowledge:contribute" in user.permissions else "knowledge:authorization:manage"
    )
    conditions = (KbDocument.knowledge_base_id == base_id,) if base_id else ()
    statement = select(KbDocument, KbKnowledgeBase, AiKnowledgeConnection).join(
        KbKnowledgeBase, KbDocument.knowledge_base_id == KbKnowledgeBase.id,
    ).join(AiKnowledgeConnection, KbKnowledgeBase.connection_id == AiKnowledgeConnection.id).where(
        *scoped_conditions(KbDocument, user, permission), document_condition(user),
        *scoped_conditions(KbKnowledgeBase, user, permission),
        *scoped_conditions(AiKnowledgeConnection, user, permission),
        KbDocument.org_id == KbKnowledgeBase.org_id, KbKnowledgeBase.org_id == AiKnowledgeConnection.org_id,
        base_visibility_condition(user, KbKnowledgeBase.id, KbKnowledgeBase.org_id, permission),
        *conditions,
    )
    if permission == "knowledge:contribute":
        statement = statement.where(contribution_document_condition(user))
    if query:
        statement = statement.where(KbDocument.document_name.icontains(query, autoescape=True))
    return statement


def management_document_statement(user, base_id=None, query="", *, folder_id=None):
    """统一列表取可读正式文档与可维护文档的并集，不扩大各自范围。"""
    visible = []
    if "knowledge:read" in user.permissions:
        readable_sub = readable_statement(
            user,
            knowledge_base_ids=[base_id] if base_id is not None else None,
            include_creator=not is_model_request(),
        ).with_only_columns(KbDocument.id).order_by(None)
        if folder_id is not None:
            readable_sub = readable_sub.where(KbDocument.folder_id == (None if folder_id == "root" else folder_id))
        if query:
            readable_sub = readable_sub.where(KbDocument.document_name.icontains(query, autoescape=True))
        visible.append(KbDocument.id.in_(readable_sub))
    if {"knowledge:contribute", "knowledge:authorization:manage"}.intersection(user.permissions):
        writable_sub = writable_document_statement(user, base_id=base_id, query=query).with_only_columns(KbDocument.id)
        if folder_id is not None:
            writable_sub = writable_sub.where(KbDocument.folder_id == (None if folder_id == "root" else folder_id))
        visible.append(KbDocument.id.in_(writable_sub))
    statement = select(KbDocument, KbKnowledgeBase, AiKnowledgeConnection).join(
        KbKnowledgeBase, KbKnowledgeBase.id == KbDocument.knowledge_base_id,
    ).join(AiKnowledgeConnection, AiKnowledgeConnection.id == KbKnowledgeBase.connection_id).where(or_(False, *visible))
    if base_id is not None:
        statement = statement.where(KbDocument.knowledge_base_id == base_id)
    if folder_id is not None:
        statement = statement.where(KbDocument.folder_id == (None if folder_id == "root" else folder_id))
    if query:
        statement = statement.where(KbDocument.document_name.icontains(query, autoescape=True))
    return statement


def library_writable_base_condition(user):
    if {"knowledge:contribute", "knowledge:authorization:manage"}.intersection(user.permissions):
        permission = "knowledge:contribute" if "knowledge:contribute" in user.permissions else "knowledge:authorization:manage"
        active_connection = exists(select(AiKnowledgeConnection.id).where(
            AiKnowledgeConnection.id == KbKnowledgeBase.connection_id,
            AiKnowledgeConnection.org_id == KbKnowledgeBase.org_id,
            *scoped_conditions(AiKnowledgeConnection, user, permission),
        ))
        return and_(*scoped_conditions(KbKnowledgeBase, user, permission),
            active_connection,
            base_visibility_condition(user, KbKnowledgeBase.id, KbKnowledgeBase.org_id, permission))
    return False


def library_base_statement(user):
    readable = (
        KbKnowledgeBase.id.in_(
            readable_statement(user, include_creator=not is_model_request())
            .with_only_columns(KbDocument.knowledge_base_id)
            .order_by(None)
        )
        if "knowledge:read" in user.permissions
        else False
    )
    # 没有资料、没有会话的项目也要出现在成员侧栏。
    project = and_(*scoped_conditions(KbKnowledgeBase, user, "knowledge:read"),
                   base_connection_alive_condition(),
                   project_access(user, KbKnowledgeBase.id, KbKnowledgeBase.org_id, "BASE_READERS")) if "knowledge:read" in user.permissions else False
    return select(KbKnowledgeBase).where(or_(project, readable, library_writable_base_condition(user))).order_by(KbKnowledgeBase.created_at.desc()).limit(200)


async def library_includes(session, user, base_id):
    statement = library_base_statement(user).where(KbKnowledgeBase.id == base_id)
    return (await session.exec(statement)).first() is not None


async def library_bases(session, user, base_id=None):
    statement = library_base_statement(user)
    if base_id is not None:
        statement = statement.where(KbKnowledgeBase.id == base_id)
    return list((await session.exec(statement)).all())


async def writable_document_ids(session, user, document_ids):
    if not document_ids or not {"knowledge:contribute", "knowledge:authorization:manage"}.intersection(user.permissions):
        return set()
    # 多实体查询缩减列后仍返回 Row，须显式提取 UUID 才能判断文档编辑权限。
    return set((await session.execute(writable_document_statement(user).with_only_columns(KbDocument.id).where(KbDocument.id.in_(document_ids)))).scalars().all())


async def contributable_base_ids(session, user, *, base_ids=None):
    if "knowledge:contribute" not in user.permissions:
        return set()
    if base_ids is not None and not base_ids:
        return set()
    statement = select(KbKnowledgeBase.id).where(
        *scoped_conditions(KbKnowledgeBase, user, "knowledge:contribute"),
        base_visibility_condition(user, KbKnowledgeBase.id, KbKnowledgeBase.org_id, "knowledge:contribute"))
    if base_ids is not None:
        statement = statement.where(KbKnowledgeBase.id.in_(base_ids))
    return set((await session.exec(statement)).all())


async def management_documents(session, user, base_id=None, *, query="", offset=0, limit=200, folder_id=None):
    statement = management_document_statement(user, base_id, query, folder_id=folder_id).order_by(KbDocument.created_at.desc(), KbDocument.id).offset(offset).limit(limit)
    return list((await session.exec(statement)).all())


async def management_document_count(session, user, base_id, query, *, folder_id=None):
    statement = management_document_statement(user, base_id, query, folder_id=folder_id)
    return (await session.exec(select(func.count()).select_from(statement.subquery()))).one()


async def matching_documents_by_names(session, user, base_id, document_names):
    if not document_names:
        return []
    permission = "knowledge:contribute" if "knowledge:contribute" in user.permissions else "knowledge:authorization:manage"
    statement = writable_document_statement(user, base_id=base_id, permission=permission).with_only_columns(KbDocument).where(
        KbDocument.document_name.in_(document_names),
    ).order_by(KbDocument.updated_at.desc(), KbDocument.id)
    return list((await session.execute(statement)).scalars().all())


async def latest_versions_for_documents(session, document_ids):
    if not document_ids:
        return {}
    await require_version_schema(session)
    rows = (await session.exec(select(KbDocumentVersion).where(
        KbDocumentVersion.document_id.in_(document_ids), KbDocumentVersion.deleted_at.is_(None),
    ).order_by(KbDocumentVersion.document_id, KbDocumentVersion.version_no.desc()))).all()
    latest = {}
    for row in rows:
        if row.document_id not in latest:
            latest[row.document_id] = row
    return latest


async def find_active_file_by_hash(session, base_id, file_hash, *, exclude_document_id=None):
    """按原件内容 SHA-256 查找同知识库内已发布或待处理的文件版本，提前拦截重复上传。"""
    if not file_hash:
        return None
    conditions = [
        KbDocument.knowledge_base_id == base_id,
        KbDocument.deleted_at.is_(None),
        KbDocumentVersion.deleted_at.is_(None),
        KbDocumentVersion.source_kind_key == "file",
        KbDocumentVersion.file_hash_snapshot == file_hash,
        KbDocumentVersion.status_code.in_(["published", "approved", "review"]),
    ]
    if exclude_document_id is not None:
        conditions.append(KbDocument.id != exclude_document_id)
    statement = select(KbDocument, KbDocumentVersion).join(
        KbDocumentVersion, KbDocumentVersion.document_id == KbDocument.id,
    ).where(*conditions).order_by(KbDocumentVersion.updated_at.desc(), KbDocumentVersion.id.desc()).limit(1)
    return (await session.exec(statement)).first()


async def document_folders(session, base_id, org_id):
    return (await session.exec(select(KbDocumentFolder).where(
        KbDocumentFolder.knowledge_base_id == base_id, KbDocumentFolder.org_id == org_id,
    ).order_by(KbDocumentFolder.folder_name, KbDocumentFolder.id))).all()


async def library_root_folders(session, user):
    folder = KbDocumentFolder
    visible_documents = management_document_statement(user).with_only_columns(KbDocument.folder_id)
    columns = (folder.id, folder.parent_id, folder.knowledge_base_id, folder.org_id)
    # 只读用户只看能访问的文档所在分支，贡献者还能看到可维护库中的空目录。
    ancestors = select(*columns).where(folder.id.in_(visible_documents)).cte("visible_folders", recursive=True)
    ancestors = ancestors.union(select(*columns).join(ancestors, and_(
        folder.id == ancestors.c.parent_id,
        folder.knowledge_base_id == ancestors.c.knowledge_base_id,
        folder.org_id == ancestors.c.org_id,
    )))
    statement = select(folder, KbKnowledgeBase.knowledge_base_name).join(KbKnowledgeBase, and_(
        KbKnowledgeBase.id == folder.knowledge_base_id, KbKnowledgeBase.org_id == folder.org_id,
    )).where(
        KbKnowledgeBase.deleted_at.is_(None), folder.parent_id.is_(None),
        or_(library_writable_base_condition(user), folder.id.in_(select(ancestors.c.id))),
    ).order_by(folder.folder_name, KbKnowledgeBase.knowledge_base_name, folder.id)
    return (await session.exec(statement)).all()


async def visible_document_folder_ids(session, user, base_id):
    statement = management_document_statement(user, base_id).with_only_columns(KbDocument.folder_id)
    return set((await session.execute(statement.where(KbDocument.folder_id.is_not(None)).distinct())).scalars().all())


async def folder_base_org(session, base_id):
    return (await session.exec(select(KbKnowledgeBase.org_id).where(
        KbKnowledgeBase.id == base_id, KbKnowledgeBase.deleted_at.is_(None),
    ))).first()


async def folder_move_has_open_version(session, document_ids, published_ids):
    return (await session.exec(select(KbDocumentVersion.id).where(
        KbDocumentVersion.document_id.in_(document_ids),
        KbDocumentVersion.deleted_at.is_(None),
        or_(KbDocumentVersion.status_code == "approved", and_(
            KbDocumentVersion.document_id.in_(published_ids),
            KbDocumentVersion.status_code.in_(["draft", "review"]),
        )),
    ).limit(1))).first() is not None


async def documents_for_folder_move(session, user, base_id, document_ids):
    statement = writable_document_statement(user, base_id).where(
        KbDocument.id.in_(document_ids), KbDocument.owner_key.is_(None),
    ).order_by(KbDocument.id).with_for_update(of=KbDocument)
    return [row[0] for row in (await session.exec(statement)).all()]


_ACCESS_SCHEMA_READY: set[tuple[int, str]] = set()
_VERSION_SCHEMA_READY: set[tuple[int, str]] = set()


def _schema_cache_key(session) -> tuple[int, str] | None:
    schema = get_tenant_schema()
    if not schema or not hasattr(session, "get_bind"):
        return None
    try:
        bind = session.get_bind()
    except Exception:
        return None
    return (id(bind), schema) if bind is not None else None


async def require_access_schema(session):
    cache_key = _schema_cache_key(session)
    if cache_key is not None and cache_key in _ACCESS_SCHEMA_READY:
        return
    ready = (await session.execute(text("""
        SELECT EXISTS (SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_read_grant') AND attname = 'knowledge_base_id' AND NOT attisdropped)
        AND EXISTS (SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_document') AND attname = 'is_base_permissions_inherited' AND NOT attisdropped)
        AND EXISTS (SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_read_grant') AND attname = 'department_id' AND NOT attisdropped)
        AND to_regclass('kb_base_grant') IS NOT NULL
        AND to_regclass('kb_position_binding') IS NOT NULL
        AND to_regclass('kb_document_folder') IS NOT NULL
        AND EXISTS (SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_document') AND attname = 'folder_id' AND NOT attisdropped)
        AND EXISTS (SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_document') AND attname = 'is_managed_markdown' AND NOT attisdropped)
        AND EXISTS (SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_knowledge_base') AND attname = 'review_definition_id' AND NOT attisdropped)
    """))).scalar()
    if not ready:
        raise AppException("知识授权结构尚未升级，请在能力包管理中将企业知识库升级至当前部署版本", status_code=409)
    if cache_key is not None:
        _ACCESS_SCHEMA_READY.add(cache_key)


async def management_grants(session, user, *, document=None, base=None):
    conditions = [KbReadGrant.is_active.is_(True)]
    if document is not None:
        conditions.append(or_(KbReadGrant.document_id == document.id, and_(
            KbReadGrant.knowledge_base_id == document.knowledge_base_id,
            document.is_base_permissions_inherited,
        )))
        conditions.append(KbReadGrant.org_id == document.org_id)
    else:
        conditions.extend([KbReadGrant.knowledge_base_id == base.id, KbReadGrant.org_id == base.org_id])
    statement = select(KbReadGrant).where(
        *scoped_conditions(KbReadGrant, user, "knowledge:authorization:manage"), *conditions,
    ).order_by(KbReadGrant.created_at.desc(), KbReadGrant.id)
    return list((await session.exec(statement)).all())


def read_audience_statement(document_ids):
    """调用方先校验文档范围；跨模块仅取许可所引用身份的显示名和有效性。"""
    return select(
        KbDocument.id, KbReadGrant.user_id, KbReadGrant.role_id, KbReadGrant.department_id,
        KbReadGrant.knowledge_base_id, func.coalesce(SysUser.display_name, SysRole.role_name, SysDepartment.department_name),
    ).select_from(KbDocument).join(KbReadGrant, and_(
        KbReadGrant.org_id == KbDocument.org_id,
        or_(KbReadGrant.document_id == KbDocument.id, and_(
            KbDocument.is_base_permissions_inherited.is_(True),
            KbReadGrant.knowledge_base_id == KbDocument.knowledge_base_id,
        )),
    )).outerjoin(SysUser, SysUser.id == KbReadGrant.user_id).outerjoin(
        SysRole, SysRole.id == KbReadGrant.role_id,
    ).outerjoin(SysDepartment, SysDepartment.id == KbReadGrant.department_id).where(
        KbDocument.id.in_(document_ids), KbDocument.deleted_at.is_(None),
        KbReadGrant.is_active.is_(True), KbReadGrant.deleted_at.is_(None),
        or_(and_(SysUser.is_active.is_(True), SysUser.deleted_at.is_(None)),
            and_(SysRole.is_active.is_(True), SysRole.deleted_at.is_(None)),
            and_(SysDepartment.is_active.is_(True), SysDepartment.deleted_at.is_(None))),
    ).order_by(KbDocument.id, KbReadGrant.created_at, KbReadGrant.id)


def manager_read_audience_statement(document_ids):
    """开启继承的文档，同步展示该库显式管理许可主体作为整库读取对象。"""
    return select(
        KbDocument.id, KbBaseGrant.user_id, KbBaseGrant.role_id, KbBaseGrant.department_id,
        KbBaseGrant.knowledge_base_id, func.coalesce(SysUser.display_name, SysRole.role_name, SysDepartment.department_name),
    ).select_from(KbDocument).join(KbBaseGrant, and_(
        KbBaseGrant.org_id == KbDocument.org_id,
        KbBaseGrant.knowledge_base_id == KbDocument.knowledge_base_id,
        KbBaseGrant.operation_key == "manage",
        KbDocument.is_base_permissions_inherited.is_(True),
    )).outerjoin(SysUser, SysUser.id == KbBaseGrant.user_id).outerjoin(
        SysRole, SysRole.id == KbBaseGrant.role_id,
    ).outerjoin(SysDepartment, SysDepartment.id == KbBaseGrant.department_id).where(
        KbDocument.id.in_(document_ids), KbDocument.deleted_at.is_(None),
        KbBaseGrant.is_active.is_(True), KbBaseGrant.deleted_at.is_(None),
        or_(and_(SysUser.is_active.is_(True), SysUser.deleted_at.is_(None)),
            and_(SysRole.is_active.is_(True), SysRole.deleted_at.is_(None)),
            and_(SysDepartment.is_active.is_(True), SysDepartment.deleted_at.is_(None))),
    ).order_by(KbDocument.id, KbBaseGrant.created_at, KbBaseGrant.id)


def base_creator_read_audience_statement(document_ids):
    """开启继承的文档，建库人即使尚未补写管理许可行也享有整库读取。"""
    return select(
        KbDocument.id, SysUser.id, literal(None), literal(None),
        KbKnowledgeBase.id, SysUser.display_name,
    ).select_from(KbDocument).join(KbKnowledgeBase, and_(
        KbKnowledgeBase.id == KbDocument.knowledge_base_id,
        KbKnowledgeBase.org_id == KbDocument.org_id,
        KbKnowledgeBase.deleted_at.is_(None),
        KbDocument.is_base_permissions_inherited.is_(True),
    )).join(SysUser, SysUser.id == KbKnowledgeBase.created_by).where(
        KbDocument.id.in_(document_ids), KbDocument.deleted_at.is_(None),
        SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
    ).order_by(KbDocument.id, SysUser.id)


async def read_audience_rows(session, document_ids):
    if not document_ids:
        return []
    doc_owners = (await session.exec(select(KbDocument.id, KbKnowledgeBase.owner_key).join(
        KbKnowledgeBase, KbDocument.knowledge_base_id == KbKnowledgeBase.id,
    ).where(KbDocument.id.in_(document_ids), KbDocument.deleted_at.is_(None)))).all()
    project_doc_ids = [doc_id for doc_id, owner_key in doc_owners if owner_key == "mini.project"]
    ordinary_doc_ids = [doc_id for doc_id, owner_key in doc_owners if owner_key not in EXCLUSIVE_OWNERS]
    rows = []
    if ordinary_doc_ids:
        rows.extend((await session.exec(read_audience_statement(ordinary_doc_ids))).all())
        rows.extend((await session.exec(manager_read_audience_statement(ordinary_doc_ids))).all())
        rows.extend((await session.exec(base_creator_read_audience_statement(ordinary_doc_ids))).all())
        owners = {owner_key for _, owner_key in doc_owners if owner_key and owner_key not in EXCLUSIVE_OWNERS}
        for key, provider in providers("BASE_AUDIENCES").items():
            if key in owners:
                rows.extend(await provider(session, ordinary_doc_ids))
    if project_doc_ids:
        provider = providers("BASE_AUDIENCES").get("mini.project")
        if provider is not None:
            rows.extend(await provider(session, project_doc_ids))
    deduped = []
    seen = set()
    for row in rows:
        key = (row[0], row[1], row[2], row[3])
        if key not in seen:
            seen.add(key)
            deduped.append(row)
    return deduped


async def creator_audience_rows(session, document_ids):
    if not document_ids:
        return []
    return (await session.exec(select(KbDocument.id, SysUser.id, SysUser.display_name)
        .select_from(KbDocument)
        .join(KbKnowledgeBase, KbKnowledgeBase.id == KbDocument.knowledge_base_id)
        .join(SysUser, SysUser.id == KbDocument.created_by).where(
            KbDocument.id.in_(document_ids), KbDocument.deleted_at.is_(None),
            or_(KbKnowledgeBase.owner_key.is_(None), KbKnowledgeBase.owner_key.not_in(EXCLUSIVE_OWNERS)),
            created_in_erp_condition(),
            SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
        ))).all()


async def workflow_document(session, document_id, org_id):
    """仅供已鉴权的知识审批详情读取其关联文档，不提供任意文档查询。"""
    return (await session.exec(select(KbDocument).where(
        KbDocument.id == document_id, KbDocument.org_id == org_id, KbDocument.deleted_at.is_(None),
    ))).first()


async def workflow_owner(session, version_id):
    return (await session.exec(select(KbDocument.owner_key).join(KbDocumentVersion,
        KbDocumentVersion.document_id == KbDocument.id).where(KbDocumentVersion.id == version_id,
        KbDocument.deleted_at.is_(None), KbDocumentVersion.deleted_at.is_(None)))).first()


async def managed_documents_by_ids(session, user, document_ids):
    statement = management_document_statement(user).where(KbDocument.id.in_(document_ids)).order_by(KbDocument.id).with_for_update(of=KbDocument)
    return list((await session.exec(statement)).all())


async def document_count(session, base_id):
    return (await session.exec(select(func.count()).select_from(KbDocument).where(
        KbDocument.knowledge_base_id == base_id, KbDocument.deleted_at.is_(None),
    ))).one()


async def base_documents_for_deletion(session, base_id, *, folder_ids=None, for_update=True):
    # 查出全部待删文档；文件夹清空再逐份核对范围，不能因为列表看不到而漏删。
    statement = select(KbDocument).where(
        KbDocument.knowledge_base_id == base_id, KbDocument.deleted_at.is_(None),
    )
    if folder_ids is not None:
        statement = statement.where(KbDocument.folder_id.in_(folder_ids))
    statement = statement.order_by(KbDocument.id)
    if for_update:
        statement = statement.with_for_update()
    return list((await session.exec(statement)).all())


def owned_document_deletion_statement(user):
    # 创建人也必须仍有维护权限；业务归档沿用原管理及业务校验。
    return writable_document_statement(user, permission="knowledge:contribute").where(
        KbDocument.created_by == user.user_id, KbDocument.owner_key.is_(None),
    )


async def owned_document_for_deletion(session, user, document_id, *, for_update=False):
    statement = owned_document_deletion_statement(user).where(KbDocument.id == document_id)
    if for_update:
        statement = statement.with_for_update(of=KbDocument)
    record = (await session.exec(statement)).first()
    return record[0] if record is not None else None


async def deletable_document_ids(session, user, document_ids):
    """批量判定文档是否在当前用户删除权限范围内，与 document_for_deletion 语义一致。"""
    if not document_ids:
        return set()
    deletable: set = set()
    if "knowledge:authorization:manage" in user.permissions:
        managed = select(KbDocument.id).where(
            KbDocument.id.in_(document_ids),
            *scoped_conditions(KbDocument, user, "knowledge:authorization:manage"),
            document_condition(user),
            base_visibility_condition(user, KbDocument.knowledge_base_id, KbDocument.org_id, "knowledge:authorization:manage"),
        )
        deletable.update((await session.exec(managed)).all())
    remaining = [doc_id for doc_id in document_ids if doc_id not in deletable]
    if remaining and "knowledge:contribute" in user.permissions:
        owned = owned_document_deletion_statement(user).with_only_columns(KbDocument.id).where(KbDocument.id.in_(remaining))
        deletable.update((await session.execute(owned)).scalars().all())
    return deletable


async def document_ids_in_deletion_scope(session, user, document_ids):
    statements = []
    if "knowledge:authorization:manage" in user.permissions:
        statements.append(writable_document_statement(user, permission="knowledge:authorization:manage"))
    if "knowledge:contribute" in user.permissions:
        statements.append(owned_document_deletion_statement(user))
    branches = [
        KbDocument.id.in_(statement.with_only_columns(KbDocument.id))
        for statement in statements
    ]
    return set((await session.exec(select(KbDocument.id).where(
        KbDocument.id.in_(document_ids), or_(False, *branches),
    ))).all())


async def version_history(session, document_ids, *, limit=200):
    if not document_ids:
        return []
    await require_version_schema(session)
    records = list((await session.exec(select(KbDocumentVersion).where(
        KbDocumentVersion.document_id.in_(document_ids), KbDocumentVersion.deleted_at.is_(None),
    ).order_by(KbDocumentVersion.version_no.desc()).limit(limit))).all())
    if len(document_ids) == 1 and not any(row.status_code == "published" for row in records):
        published = (await session.exec(select(KbDocumentVersion).where(
            KbDocumentVersion.document_id == document_ids[0], KbDocumentVersion.status_code == "published",
            KbDocumentVersion.deleted_at.is_(None),
        ))).first()
        if published:
            records.append(published)
    return records


async def version_summaries(session, document_ids):
    if not document_ids:
        return []
    await require_version_schema(session)
    return list((await session.exec(select(
        KbDocumentVersion.id, KbDocumentVersion.document_id, KbDocumentVersion.version_no,
        KbDocumentVersion.source_kind_key, KbDocumentVersion.status_code, KbDocumentVersion.publish_status_code,
        KbDocumentVersion.weknora_knowledge_no, KbDocumentVersion.content_hash_snapshot,
        KbDocumentVersion.is_engine_baseline, KbDocumentVersion.publish_requested_by,
        KbDocumentVersion.is_business_generated,
        KbDocumentVersion.created_by, KbDocumentVersion.updated_by,
    ).where(KbDocumentVersion.document_id.in_(document_ids), KbDocumentVersion.deleted_at.is_(None))
       .order_by(KbDocumentVersion.version_no.desc()))).all())


async def version_schema_ready(session):
    cache_key = _schema_cache_key(session)
    if cache_key is not None and cache_key in _VERSION_SCHEMA_READY:
        return True
    # 旧版有表但没有基线字段，部署新代码后应提示升级，不能直接查询不存在的列。
    ready = bool((await session.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_document_version')
              AND attname = 'is_engine_baseline' AND NOT attisdropped
        )
        AND EXISTS (
            SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_document_version')
              AND attname = 'is_business_generated' AND NOT attisdropped
        )
        AND EXISTS (
            SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_document_version')
              AND attname = 'business_generated_at' AND NOT attisdropped
        )
        AND EXISTS (
            SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_document_version')
              AND attname = 'restored_from_version_id' AND NOT attisdropped
        )
        AND to_regclass('kb_document_folder') IS NOT NULL
        AND EXISTS (SELECT 1 FROM pg_attribute
            WHERE attrelid = to_regclass('kb_document') AND attname = 'folder_id' AND NOT attisdropped)
    """))).scalar())
    if ready and cache_key is not None:
        _VERSION_SCHEMA_READY.add(cache_key)
    return ready


async def require_version_schema(session):
    if not await version_schema_ready(session):
        raise AppException("知识版本表尚未升级，请在能力包管理中升级企业知识库", status_code=409)


async def audit_user_names(session, user_ids):
    """审计人员只读契约：调用方先校验文档范围，仅取关联创建人或审核人的显示名。"""
    if not user_ids:
        return {}
    return dict((await session.exec(select(SysUser.id, SysUser.display_name).where(SysUser.id.in_(user_ids)))).all())


async def lock_version(session, version_id):
    return (await session.exec(select(KbDocumentVersion).where(
        KbDocumentVersion.id == version_id, KbDocumentVersion.deleted_at.is_(None),
    ).with_for_update().execution_options(populate_existing=True))).first()


async def publication_records(session, version_id):
    """仅供当前租户的发布任务读取；任务不接受模型或外部传入的租户上下文。"""
    return (await session.exec(select(KbDocumentVersion, KbDocument, KbKnowledgeBase, AiKnowledgeConnection).join(
        KbDocument, KbDocumentVersion.document_id == KbDocument.id,
    ).join(KbKnowledgeBase, KbDocument.knowledge_base_id == KbKnowledgeBase.id).join(
        AiKnowledgeConnection, KbKnowledgeBase.connection_id == AiKnowledgeConnection.id,
    ).where(KbDocumentVersion.id == version_id, KbDocumentVersion.deleted_at.is_(None),
            KbDocument.deleted_at.is_(None), KbKnowledgeBase.deleted_at.is_(None), AiKnowledgeConnection.deleted_at.is_(None),
            KbDocumentVersion.org_id == KbDocument.org_id, KbDocument.org_id == KbKnowledgeBase.org_id,
            KbKnowledgeBase.org_id == AiKnowledgeConnection.org_id))).first()


async def pending_publications(session):
    return list((await session.exec(select(KbDocumentVersion.id).where(
        KbDocumentVersion.status_code == "approved", KbDocumentVersion.deleted_at.is_(None),
        KbDocumentVersion.publish_status_code.in_(["idle", "queued", "creating", "indexing"]),
    ).order_by(KbDocumentVersion.updated_at).limit(10))).all())


async def image_publications_to_recover(session, due_before, missing_model_message, uncertain_messages):
    version = KbDocumentVersion
    statement = select(version.id).join(KbDocument, KbDocument.id == version.document_id).join(
        FileAttachment, FileAttachment.id == version.file_id,
    ).where(
        version.deleted_at.is_(None), version.status_code == "approved", version.source_kind_key == "file",
        version.weknora_knowledge_no.is_(None), version.updated_at <= due_before,
        KbDocument.deleted_at.is_(None), KbDocument.org_id == version.org_id,
        FileAttachment.org_id == version.org_id, FileAttachment.file_kind_code == "image",
        or_(
            and_(version.publish_status_code == "failed", version.publication_error == missing_model_message),
            and_(version.publish_status_code == "uncertain", version.publication_error.in_(uncertain_messages)),
        ),
    ).order_by(version.updated_at).limit(5)
    return list((await session.exec(statement)).all())


async def resume_blocked_image_publications(session, base_id, missing_model_message, queued_message):
    documents = select(KbDocument.id).where(
        KbDocument.knowledge_base_id == base_id, KbDocument.deleted_at.is_(None))
    await session.exec(update(KbDocumentVersion).where(
        KbDocumentVersion.document_id.in_(documents),
        KbDocumentVersion.deleted_at.is_(None),
        KbDocumentVersion.status_code == "approved",
        KbDocumentVersion.publish_status_code == "failed",
        KbDocumentVersion.weknora_knowledge_no.is_(None),
        KbDocumentVersion.publication_error == missing_model_message,
    ).values(publish_status_code="queued", publication_error=queued_message, updated_at=utc_now()))


async def engine_file_registered_elsewhere(session, base_id, document_id, document_no):
    linked_version = exists(select(KbDocumentVersion.id).where(
        KbDocumentVersion.document_id == KbDocument.id,
        KbDocumentVersion.weknora_knowledge_no == document_no))
    # 保留其他文档（含已删除登记）的引擎原件归属，避免两个文档共享一个可删除的原件。
    statement = select(KbDocument.id).where(
        KbDocument.knowledge_base_id == base_id, KbDocument.id != document_id,
        or_(KbDocument.weknora_knowledge_no == document_no, linked_version)).limit(1)
    return (await session.exec(statement)).first() is not None


async def lock_publication(session, version_id):
    records = await publication_records(session, version_id)
    if records is None:
        return None
    row, document, base, connection = records
    document = await session.get(KbDocument, document.id, with_for_update=True)
    row = await lock_version(session, version_id)
    for record in (document, row, base, connection):
        await session.refresh(record)
    return row, document, base, connection


async def supersede_published(session, document_id, actor_id):
    await session.exec(update(KbDocumentVersion).where(
        KbDocumentVersion.document_id == document_id, KbDocumentVersion.status_code == "published",
        KbDocumentVersion.deleted_at.is_(None),
    ).values(status_code="superseded", updated_at=utc_now(), updated_by=actor_id))


async def get_row(session, model, item_id, user, permission, *, for_update=False):
    statement = select(model).where(model.id == item_id, *scoped_conditions(model, user, permission))
    if model is KbDocument:
        statement = statement.where(document_condition(user))
        if permission == "knowledge:contribute":
            statement = statement.where(contribution_document_condition(user))
        if permission in {"knowledge:authorization:manage", "knowledge:contribute", "knowledge:publish"}:
            statement = statement.where(base_visibility_condition(user, model.knowledge_base_id, model.org_id, permission))
    elif model is KbKnowledgeBase and permission in {"knowledge:authorization:manage", "knowledge:contribute", "knowledge:publish"}:
        statement = statement.where(base_visibility_condition(user, model.id, model.org_id, permission))
    elif model is KbDocumentVersion:
        statement = statement.where(model.document_id.in_(select(KbDocument.id).where(
            KbDocument.deleted_at.is_(None), document_condition(user))))
        if permission == "knowledge:contribute":
            statement = statement.where(model.document_id.in_(select(KbDocument.id).where(contribution_document_condition(user))))
        if permission in {"knowledge:authorization:manage", "knowledge:contribute", "knowledge:publish"}:
            statement = statement.where(model.document_id.in_(select(KbDocument.id).where(
                base_visibility_condition(user, KbDocument.knowledge_base_id, KbDocument.org_id, permission))))
    if for_update:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


async def save(session, model, values, user, row=None):
    if row is None:
        row = model(**{**values, "created_by": user.user_id, "updated_by": user.user_id})
    else:
        for key, value in values.items():
            setattr(row, key, value)
        row.updated_by = user.user_id
        row.updated_at = utc_now()
    session.add(row)
    try:
        await session.flush()
    except IntegrityError:
        raise AppException("登记或授权重复，或引用对象已变化，请刷新后重试", status_code=409) from None
    return row


async def revoke(session, row, user):
    row.deleted_at = utc_now()
    row.deleted_by = user.user_id
    row.updated_at = row.deleted_at
    row.updated_by = user.user_id
    row.is_active = False
    session.add(row)
    await session.flush()


async def invalidate_connection_documents(session, connection_id, user):
    bases = select(KbKnowledgeBase.id).where(KbKnowledgeBase.connection_id == connection_id)
    await session.exec(update(KbDocument).where(KbDocument.knowledge_base_id.in_(bases)).values(
        is_active=False, is_model_safe=False, updated_at=utc_now(), updated_by=user.user_id,
    ))


async def sync_documents(session, base, snapshots, user):
    await require_version_schema(session)
    existing = list((await session.exec(select(KbDocument).where(KbDocument.knowledge_base_id == base.id)
                                       .with_for_update().execution_options(populate_existing=True))).all())
    # 删除登记后保留引擎身份墓碑，目录同步不能重新登记同一原件。
    retired = {row.weknora_knowledge_no for row in existing if getattr(row, "deleted_at", None) is not None}
    existing = [row for row in existing if getattr(row, "deleted_at", None) is None]
    by_remote = {row.weknora_knowledge_no: row for row in existing}
    versions = await version_summaries(session, [row.id for row in existing])
    published = await published_contents(session, [row.id for row in existing]) if any("content" in row for row in snapshots) else {}
    updating_documents = {row.document_id for row in versions
                          if row.status_code == "approved" and row.source_kind_key == "manual" and row.publish_requested_by
                          and row.publish_status_code in {"creating", "indexing", "uncertain", "failed"}
                          and by_remote.get(row.weknora_knowledge_no) is not None
                          and by_remote[row.weknora_knowledge_no].id == row.document_id}
    governed = {row.document_id for row in versions}
    engine_versions = {row.weknora_knowledge_no for row in versions if row.weknora_knowledge_no}
    publishing = any(row.publish_status_code in {"queued", "creating", "indexing", "uncertain"}
                     or (row.publish_requested_by and not row.weknora_knowledge_no and row.publish_status_code == "failed")
                     for row in versions)
    baseline_count = 0
    for snapshot in snapshots:
        external_no = snapshot["weknora_knowledge_no"]
        if external_no in retired:
            continue
        row = by_remote.get(external_no)
        # 引擎历史副本不再登记成新的逻辑文档；正在创建的副本稍后由发布任务关联。
        if row is None and (external_no in engine_versions or publishing):
            continue
        if row is not None and row.id in governed:
            if row.id in updating_documents:
                # 原文档重建索引会改变元数据；交由发布任务核验正文，不抢先改写发布保护快照。
                continue
            current = published.get(row.id)
            content = snapshot.get("content")
            if current and current.source_kind_key == "manual" and content is not None:
                if current.content is None and current.base_source_hash_snapshot == snapshot["source_hash_snapshot"]:
                    current.content = content
                    current.content_hash_snapshot = version_hash(current)
                    await save(session, KbDocumentVersion, {}, user, current)
                    await save(session, KbDocument, {"is_managed_markdown": True}, user, row)
                if row.is_managed_markdown:
                    await save(session, KbDocument, {"has_external_changes": current.content != content or current.document_name != snapshot["document_name"]}, user, row)
                    continue
            # 同一引擎 ID 更新目录快照，保留读取授权和管理员设置的启停状态。
            values = {key: snapshot[key] for key in ("document_name", "source_hash_snapshot")}
            if any(getattr(row, key, None) != value for key, value in values.items()):
                await save(session, KbDocument, values, user, row)
            continue
        ready = snapshot.get("is_source_ready", False) and snapshot.get("source_kind_key") in {"manual", "file", "url"}
        values = {key: snapshot[key] for key in ("weknora_knowledge_no", "document_name", "source_hash_snapshot")}
        values.update(org_id=base.org_id, knowledge_base_id=base.id, is_active=ready, is_model_safe=ready)
        values["is_managed_markdown"] = snapshot.get("content") is not None
        row = await save(session, KbDocument, values, user, row)
        if ready:
            # 接受引擎已有生效内容，只登记基线；不创建审批、不写引擎、不新增读取授权。
            baseline = KbDocumentVersion(org_id=base.org_id, document_id=row.id, version_no=1,
                                        source_kind_key=snapshot["source_kind_key"], is_engine_baseline=True,
                                        content=snapshot.get("content"),
                                        document_name=row.document_name, content_hash_snapshot="",
                                        base_source_hash_snapshot=row.source_hash_snapshot,
                                        status_code="published", publish_status_code="complete",
                                        weknora_knowledge_no=row.weknora_knowledge_no, published_at=utc_now())
            baseline.content_hash_snapshot = version_hash(baseline)
            await save(session, KbDocumentVersion, baseline.model_dump(), user)
            baseline_count += 1
    # 引擎暂缺、停用或解析中仅在读取时校验，不改写 ERP 启停；同一 ID 就绪后即可继续访问。
    return {"document_count": len(snapshots), "baseline_count": baseline_count, "requires_confirmation": 0}


async def grant_subject_exists(session, payload, actor):
    if payload.user_id is not None:
        statement = select(SysUser.id).where(SysUser.id == payload.user_id, SysUser.is_active.is_(True), SysUser.deleted_at.is_(None))
        condition = user_scope_condition(actor, "knowledge:authorization:manage")
        if condition is not None:
            statement = statement.where(condition)
    elif payload.role_id is not None:
        statement = select(SysRole.id).where(SysRole.id == payload.role_id, SysRole.is_active.is_(True), SysRole.deleted_at.is_(None))
    else:
        statement = select(SysDepartment.id).where(SysDepartment.id == payload.department_id,
            *scoped_conditions(SysDepartment, actor, "knowledge:authorization:manage"), SysDepartment.is_active.is_(True))
    return (await session.exec(statement)).first() is not None


async def find_grant(session, payload):
    return (await session.exec(select(KbReadGrant).where(
        KbReadGrant.document_id == payload.document_id,
        KbReadGrant.knowledge_base_id == payload.knowledge_base_id,
        KbReadGrant.user_id == payload.user_id,
        KbReadGrant.role_id == payload.role_id,
        KbReadGrant.department_id == payload.department_id,
        KbReadGrant.deleted_at.is_(None),
    ))).first()


async def require_configuration_schema(session):
    if not await configuration_schema_ready(session):
        raise AppException("自助配置结构尚未升级，请在能力包管理中升级企业知识库", status_code=409)


async def configuration_schema_ready(session):
    return (await session.exec(select(func.to_regclass("ai_knowledge_secret")))).first() is not None


async def credential_secret(session, binding_id, org_id):
    """只允许已验证绑定的后台凭据解析；不作为管理端或 AI 的查询接口。"""
    return (await session.exec(select(AiKnowledgeSecret).where(
        AiKnowledgeSecret.credential_binding_id == binding_id, AiKnowledgeSecret.org_id == org_id,
        AiKnowledgeSecret.deleted_at.is_(None),
    ))).first()


def read_grant_condition(user, *, include_creator=False):
    explicit = exists(select(KbReadGrant.id).where(
        KbReadGrant.is_active.is_(True), KbReadGrant.deleted_at.is_(None),
        KbReadGrant.org_id == KbDocument.org_id, subject_condition(KbReadGrant, user),
        or_(KbReadGrant.document_id == KbDocument.id,
            and_(KbDocument.is_base_permissions_inherited.is_(True),
                 KbReadGrant.knowledge_base_id == KbDocument.knowledge_base_id))))
    creator = document_creator_condition(user) if include_creator else False
    ordinary = or_(creator, explicit, and_(KbDocument.is_base_permissions_inherited.is_(True),
        or_(explicit_base_manage_condition(user, KbDocument.knowledge_base_id, KbDocument.org_id),
            position_member_condition(user, KbDocument.knowledge_base_id, KbDocument.org_id),
            base_member_condition(user, KbDocument.knowledge_base_id, KbDocument.org_id, include_readers=True))))
    return restrict_project(user, KbDocument.knowledge_base_id, KbDocument.org_id, "BASE_READERS", ordinary)


async def human_can_read(session, document_id, user):
    """人工历史查看不依赖当前引擎是否在线，但仍取当前读取许可和业务范围。"""
    if "knowledge:read" not in user.permissions:
        return False
    return (await session.exec(select(KbDocument.id).where(KbDocument.id == document_id,
        *scoped_conditions(KbDocument, user, "knowledge:read"), document_condition(user),
        read_grant_condition(user, include_creator=not is_model_request())))).first() is not None


async def access_check_subject(session, subject_id, actor):
    statement = select(SysUser).where(SysUser.id == subject_id,
        SysUser.is_active.is_(True), SysUser.deleted_at.is_(None))
    condition = user_scope_condition(actor, "knowledge:authorization:manage")
    if condition is not None:
        statement = statement.where(condition)
    return (await session.exec(statement)).first()


async def access_check_gates(session, document_id, user):
    """分项执行真实读取条件，不用角色名或授权摘要推断最终范围。"""
    async def matches(*conditions):
        return (await session.exec(select(KbDocument.id).where(KbDocument.id == document_id,
            KbDocument.deleted_at.is_(None), *conditions))).first() is not None

    return {
        "read_grant": await matches(read_grant_condition(user, include_creator=True)),
        "organization_scope": await matches(*scoped_conditions(KbDocument, user, "knowledge:read")),
        "business_scope": await matches(document_condition(user)),
        "published_and_available": (await session.exec(readable_statement(user, [document_id], include_creator=True))).first() is not None,
    }


async def base_grants(session, base_id):
    return list((await session.exec(select(KbBaseGrant).where(KbBaseGrant.knowledge_base_id == base_id,
        KbBaseGrant.deleted_at.is_(None)).order_by(KbBaseGrant.created_at))).all())


async def base_grant(session, base_id, payload):
    return (await session.exec(select(KbBaseGrant).where(KbBaseGrant.knowledge_base_id == base_id,
        KbBaseGrant.operation_key == payload.operation_key, KbBaseGrant.user_id == payload.user_id,
        KbBaseGrant.role_id == payload.role_id, KbBaseGrant.department_id == payload.department_id,
        KbBaseGrant.deleted_at.is_(None)))).first()


async def published_contents(session, document_ids):
    if not document_ids:
        return {}
    rows = (await session.exec(select(KbDocumentVersion).where(KbDocumentVersion.document_id.in_(document_ids),
        KbDocumentVersion.status_code == "published", KbDocumentVersion.deleted_at.is_(None)))).all()
    return {row.document_id: row for row in rows}


async def mark_external_change(session, document_id):
    await session.exec(update(KbDocument).where(KbDocument.id == document_id).values(has_external_changes=True))


def readable_statement(user, document_ids: list[UUID] | None = None, knowledge_base_ids: list[UUID] | None = None, *,
                       include_creator=False, human_preview=False):
    """授权与组织范围在召回前取交集；不存在管理员或角色名称旁路。"""
    # 库授权是动态继承，关闭继承后立即失效；直接授权仍可作为文档例外。
    has_grant = read_grant_condition(user, include_creator=include_creator)
    # ERP 人工查看可使用已有读取许可，检索仍沿用原范围。
    human_upload = and_(True if human_preview else document_creator_condition(user),
        KbDocumentVersion.source_kind_key == "file", KbDocumentVersion.is_business_generated.is_(True)) if include_creator else False
    statement = select(KbDocument, KbKnowledgeBase, AiKnowledgeConnection).join(
        KbKnowledgeBase, KbKnowledgeBase.id == KbDocument.knowledge_base_id,
    ).join(AiKnowledgeConnection, AiKnowledgeConnection.id == KbKnowledgeBase.connection_id).join(
        AiKnowledgeCredentialBinding, AiKnowledgeCredentialBinding.id == AiKnowledgeConnection.credential_binding_id,
    ).where(
        *scoped_conditions(KbDocument, user, "knowledge:read"), document_condition(user),
        KbDocument.is_active.is_(True), has_grant,
        exists(select(KbDocumentVersion.id).where(
            KbDocumentVersion.document_id == KbDocument.id, KbDocumentVersion.status_code == "published",
            KbDocumentVersion.org_id == KbDocument.org_id,
            KbDocumentVersion.weknora_knowledge_no == KbDocument.weknora_knowledge_no,
            KbDocumentVersion.deleted_at.is_(None),
            or_(KbDocument.is_model_safe.is_(True), human_upload),
        )),
        KbKnowledgeBase.deleted_at.is_(None), KbKnowledgeBase.is_active.is_(True),
        AiKnowledgeConnection.deleted_at.is_(None), AiKnowledgeConnection.is_active.is_(True),
        AiKnowledgeCredentialBinding.deleted_at.is_(None), AiKnowledgeCredentialBinding.is_active.is_(True),
        AiKnowledgeCredentialBinding.org_id == AiKnowledgeConnection.org_id,
        KbDocument.org_id == KbKnowledgeBase.org_id, KbKnowledgeBase.org_id == AiKnowledgeConnection.org_id,
    )
    if document_ids is not None:
        statement = statement.where(KbDocument.id.in_(document_ids))
    # None 表示未指定；空列表必须产生空范围，不能退回全库。
    if knowledge_base_ids is not None:
        statement = statement.where(KbKnowledgeBase.id.in_(knowledge_base_ids))
    return statement.order_by(KbDocument.id)


async def collaboration_file_page(session, user, base_id, document_id, page, size, *, since, until, after_id):
    await require_access_schema(session)
    await require_version_schema(session)
    statement = readable_statement(user, [document_id] if document_id else None, [base_id], include_creator=True)
    if not document_id:
        statement = statement.where(KbDocument.updated_at <= until)
        if since is not None:
            statement = statement.where(KbDocument.updated_at > since)
        if after_id is not None:
            statement = statement.where(KbDocument.id > after_id)
        elif page > 1:  # 兼容旧桌面端按页码请求
            statement = statement.offset((page - 1) * size)
    return (await session.exec(statement.limit(size + 1))).all()


async def readable_documents(session, user, document_ids=None, knowledge_base_ids=None, *,
                             include_creator=False, human_preview=False):
    await require_access_schema(session)
    await require_version_schema(session)
    result = []
    statement = readable_statement(user, document_ids, knowledge_base_ids, include_creator=include_creator,
                                   human_preview=human_preview)
    while True:
        batch = list((await session.exec(statement.offset(len(result)).limit(500))).all())
        result.extend(batch)
        if len(batch) < 500:
            return result


async def readable_base_options(session, user, payload, *, skip_schema_check: bool = False):
    """按已发布文档的真实读取授权列出知识库，不要求管理权限。"""
    if not skip_schema_check:
        await require_access_schema(session)
        await require_version_schema(session)
    statement = readable_statement(user, include_creator=not is_model_request()).limit(None).order_by(None).with_only_columns(
        KbKnowledgeBase.id, KbKnowledgeBase.knowledge_base_name, maintain_column_froms=True,
    ).distinct()
    if payload.query:
        statement = statement.where(KbKnowledgeBase.knowledge_base_name.icontains(payload.query, autoescape=True))
    statement = statement.order_by(KbKnowledgeBase.knowledge_base_name, KbKnowledgeBase.id).offset(payload.offset).limit(payload.limit + 1)
    return list((await session.exec(statement)).all())


async def readable_document_options(session, user, query: str, limit: int, *, skip_schema_check: bool = False):
    """按真实读取授权列出已发布共享文档，供输入框 @kb: 文档补全。"""
    if not skip_schema_check:
        await require_access_schema(session)
        await require_version_schema(session)
    statement = readable_statement(user, include_creator=not is_model_request()).limit(None).order_by(None).with_only_columns(
        KbDocument.id, KbDocument.document_name, KbKnowledgeBase.knowledge_base_name, maintain_column_froms=True,
    )
    if query:
        statement = statement.where(or_(
            KbDocument.document_name.icontains(query, autoescape=True),
            KbKnowledgeBase.knowledge_base_name.icontains(query, autoescape=True),
        ))
    statement = statement.order_by(KbDocument.updated_at.desc(), KbDocument.document_name, KbDocument.id).limit(limit)
    return list((await session.exec(statement)).all())


async def readable_base_summaries(session, user, *, max_bases: int = 20, max_docs_per_base: int = 5):
    """查询当前用户有权读取的知识库描述及每库最多 N 篇已发布文档标题，供 AI 按需检索定位目标库。"""
    await require_access_schema(session)
    await require_version_schema(session)
    base_subquery = readable_statement(user, include_creator=False).limit(None).order_by(None).with_only_columns(
        KbKnowledgeBase.id.label("base_id"),
        func.max(KbDocument.updated_at).label("latest_doc_at"),
        maintain_column_froms=True,
    ).group_by(KbKnowledgeBase.id).subquery()

    total_bases = int((await session.exec(select(func.count()).select_from(base_subquery))).one() or 0)
    if total_bases == 0:
        return [], 0

    selected_bases = list((await session.exec(
        select(KbKnowledgeBase.id, KbKnowledgeBase.knowledge_base_name, KbKnowledgeBase.flex_form)
        .join(base_subquery, base_subquery.c.base_id == KbKnowledgeBase.id)
        .order_by(base_subquery.c.latest_doc_at.desc(), KbKnowledgeBase.knowledge_base_name, KbKnowledgeBase.id)
        .limit(max_bases)
    )).all())
    base_ids = [row[0] for row in selected_bases]

    # 窗口函数保证每个知识库独立取最新 N 篇文档，不会被单个大库挤占配额。
    ranked_docs = readable_statement(user, knowledge_base_ids=base_ids, include_creator=False).limit(None).order_by(None).with_only_columns(
        KbDocument.knowledge_base_id.label("base_id"),
        KbDocument.document_name.label("document_name"),
        func.row_number().over(
            partition_by=KbDocument.knowledge_base_id,
            order_by=(KbDocument.updated_at.desc(), KbDocument.id),
        ).label("rn"),
        maintain_column_froms=True,
    ).subquery()
    doc_rows = list((await session.exec(
        select(ranked_docs.c.base_id, ranked_docs.c.document_name)
        .where(ranked_docs.c.rn <= max_docs_per_base)
        .order_by(ranked_docs.c.base_id, ranked_docs.c.rn)
    )).all())

    docs_by_base: dict[UUID, list[str]] = {}
    for base_id, document_name in doc_rows:
        bucket = docs_by_base.setdefault(base_id, [])
        if document_name and document_name not in bucket and len(bucket) < max_docs_per_base:
            bucket.append(document_name)

    summaries = []
    for base_id, base_name, flex_form in selected_bases:
        flex = flex_form if isinstance(flex_form, dict) else {}
        summaries.append({
            "knowledge_base_id": base_id,
            "knowledge_base_name": base_name,
            "description": str(flex.get("description") or ""),
            "sample_documents": docs_by_base.get(base_id, []),
        })
    return summaries, total_bases


async def subject_options(session, user):
    """授权管理界面只提供其管理范围内的用户显示名与有效角色名；不向模型发布。"""
    users = select(SysUser).where(SysUser.is_active.is_(True), SysUser.deleted_at.is_(None))
    condition = user_scope_condition(user, "knowledge:authorization:manage")
    if condition is not None:
        users = users.where(condition)
    accounts = (await session.exec(users.order_by(SysUser.id).limit(200))).all()
    roles = (await session.exec(select(SysRole).where(SysRole.is_active.is_(True), SysRole.deleted_at.is_(None)).order_by(SysRole.id).limit(200))).all()
    departments = (await session.exec(select(SysDepartment).where(
        *scoped_conditions(SysDepartment, user, "knowledge:authorization:manage"), SysDepartment.is_active.is_(True))
        .order_by(SysDepartment.department_name).limit(200))).all()
    return {"users": [{"id": str(row.id), "label": row.display_name} for row in accounts],
            "roles": [{"id": str(row.id), "label": row.role_name} for row in roles],
            "departments": [{"id": str(row.id), "label": row.department_name} for row in departments]}
