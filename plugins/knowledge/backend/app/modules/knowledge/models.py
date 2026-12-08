"""知识引擎、文档登记、整库与文档读取授权；业务表依靠租户 search_path 隔离。"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Text, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, bool_field, created_at_field, deleted_at_field,
    flex_form_field, id_field, org_field, updated_at_field,
)


class AiKnowledgeCredentialBinding(SQLModel, table=True):
    __tablename__ = "ai_knowledge_credential_binding"
    __table_args__ = (
        Index("uk_ai_knowledge_credential_binding_org_id_credential_name", "org_id", "credential_name", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "知识凭据绑定：一行为当前租户一个组织的引擎凭据归属；密文单独存储，不保存明文"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    credential_name: str = Field(max_length=64, sa_column_kwargs={"comment": "页面生成的凭据内部名称；不保存密钥，不用于读取环境配置"})
    origin: str | None = Field(default=None, max_length=512, sa_column_kwargs={"comment": "页面配置的固定引擎来源；空值表示未完成配置，禁止调用"})
    weknora_tenant_no: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "获准访问的 WeKnora 外部空间编号；空值使用 Key 默认空间，非 ERP 租户"})
    is_active: bool = bool_field("是否启用凭据绑定；停用立即阻止后续引擎调用", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；服务端系统登记时为空")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；服务端系统登记时为空")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field()


class AiKnowledgeSecret(SQLModel, table=True):
    __tablename__ = "ai_knowledge_secret"
    __table_args__ = (
        Index("uk_ai_knowledge_secret_credential_binding_id", "credential_binding_id", unique=True),
        {"comment": "知识引擎机密：一行为一个租户组织凭据绑定的加密 API Key；仅后台连接调用可解密，不对管理查询或 AI 开放"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    credential_binding_id: UUID = Field(foreign_key="ai_knowledge_credential_binding.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属凭据绑定；与本机密记录同组织、同租户"})
    api_key_encrypted: str = Field(sa_type=Text, repr=False, sa_column_kwargs={"comment": "WeKnora API Key 的 AES-256-GCM 密文；认证上下文绑定租户、组织和凭据；敏感：机密"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class AiKnowledgeConnection(SQLModel, table=True):
    __tablename__ = "ai_knowledge_connection"
    __table_args__ = ({"comment": "知识引擎连接：一行为一个组织的 WeKnora 服务连接；密钥由后台解析，不向页面或 AI 返回"},)

    id: UUID = id_field()
    org_id: UUID = org_field()
    connection_name: str = Field(max_length=128, sa_column_kwargs={"comment": "连接名称"})
    base_url: str = Field(max_length=512, sa_column_kwargs={"comment": "WeKnora API 地址；须匹配服务器允许来源"})
    credential_binding_id: UUID = Field(foreign_key="ai_knowledge_credential_binding.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "当前租户内获准使用的凭据绑定；不能引用其他租户的绑定"})
    weknora_tenant_no: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "WeKnora 外部工作空间编号；作为 X-Tenant-ID，非 ERP 租户 ID"})
    weknora_rerank_model_no: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "WeKnora 外部重排模型编号；为空时明确关闭重排，不自动选模型"})
    weknora_vision_model_no: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "WeKnora 默认视觉模型编号，供自动创建的业务知识库使用；为空时不启用默认视觉模型"})
    weknora_embedding_model_no: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "WeKnora 默认向量模型编号，供关联连接的新知识库使用"})
    weknora_summary_model_no: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "WeKnora 默认摘要模型编号，供关联连接的新知识库使用"})
    is_active: bool = bool_field("是否启用连接", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field()


class KbKnowledgeBase(SQLModel, table=True):
    __tablename__ = "kb_knowledge_base"
    __table_args__ = (
        Index("uk_kb_knowledge_base_connection_id_weknora_base_no", "connection_id", "weknora_base_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index("uk_kb_knowledge_base_owner_key_owner_entity_id", "owner_key", "owner_entity_id", unique=True,
              postgresql_where=text("deleted_at is null and owner_key is not null")),
        CheckConstraint("(owner_key is null) = (owner_entity_id is null)", name="owner_pair"),
        {"comment": "知识库登记：一行为一个组织通过一个连接接入的 WeKnora 知识库；登记不自动授权"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    connection_id: UUID = Field(foreign_key="ai_knowledge_connection.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "引擎连接"})
    weknora_base_no: str = Field(max_length=128, sa_column_kwargs={"comment": "WeKnora 外部知识库编号；不是内部 UUID 外键"})
    knowledge_base_name: str = Field(max_length=128, sa_column_kwargs={"comment": "知识库显示名称"})
    owner_key: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "多态业务来源稳定标识；由所属业务模块校验关联实体"})
    owner_entity_id: UUID | None = Field(default=None, sa_column_kwargs={"comment": "多态业务实体 UUID；与 owner_key 成对，跨可选插件无法声明单一外键，由业务模块校验及解除绑定"})
    review_definition_id: UUID | None = Field(default=None, foreign_key="wf_definition.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "本库指定审核流程；须为同组织已发布知识审核流程，空时使用组织默认流程"})
    is_active: bool = bool_field("是否启用知识库", default=True)
    is_review_exempt: bool = bool_field("是否免审批；启用后本库文档改动提交即进入发布队列", default=False)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field()


class KbPositionBinding(SQLModel, table=True):
    """一行为一个组织的一类岗位与共享知识库的绑定。"""
    __tablename__ = "kb_position_binding"
    __table_args__ = (
        Index("uk_kb_position_binding_org_id_position_id", "org_id", "position_id", unique=True,
              postgresql_where=text("deleted_at is null")),
        Index("uk_kb_position_binding_knowledge_base_id", "knowledge_base_id", unique=True,
              postgresql_where=text("deleted_at is null")),
        {"comment": "岗位知识绑定：一行为组织内一个部门岗位关联的专用知识库；有效任职提供读取与贡献资格，仍叠加功能权限和数据范围"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field()
    position_id: UUID = Field(foreign_key="sys_position.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属部门岗位；引用 sys_position，不按名称判断岗位成员"})
    knowledge_base_id: UUID = Field(foreign_key="kb_knowledge_base.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "本岗位专用知识库；必须属于同一组织"})
    overview_document_id: UUID | None = Field(default=None, foreign_key="kb_document.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "默认加载的岗位说明文档；仅使用本库已发布、可读的在线 Markdown 正文"})
    is_active: bool = bool_field("是否启用岗位知识绑定", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field()


class KbPersonalFolder(SQLModel, table=True):
    __tablename__ = "kb_personal_folder"
    __table_args__ = (
        Index("uk_kb_personal_folder_owner_parent_name", "owner_user_id", "parent_id", "folder_name",
              unique=True, postgresql_nulls_not_distinct=True),
        {"comment": "个人资料文件夹：一行代表当前租户账号下的一个私有目录"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    owner_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT",
                               sa_column_kwargs={"comment": "所属租户用户；仅本人可访问"})
    parent_id: UUID | None = Field(default=None, foreign_key="kb_personal_folder.id", ondelete="RESTRICT",
                                   sa_column_kwargs={"comment": "上级文件夹；为空表示个人根目录"})
    folder_name: str = Field(max_length=128, sa_column_kwargs={"comment": "文件夹名称；敏感：个人"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class KbPersonalDocument(SQLModel, table=True):
    __tablename__ = "kb_personal_document"
    __table_args__ = (
        Index("uk_kb_personal_document_file_id", "file_id", unique=True),
        Index("uk_kb_personal_document_owner_weknora_knowledge_no", "owner_user_id", "weknora_knowledge_no", unique=True),
        {"comment": "个人在线文档：一行关联本人当前下载副本与 WeKnora 原生文档"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    owner_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT",
                                sa_column_kwargs={"comment": "文档所属租户账号；仅本人可访问"})
    file_id: UUID = Field(foreign_key="file_attachment.id", ondelete="RESTRICT",
                          sa_column_kwargs={"comment": "当前文档的可下载副本，编辑保存后更新"})
    weknora_knowledge_no: str = Field(max_length=128, sa_column_kwargs={"comment": "本人的 WeKnora 原生在线文档编号"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class KbDocumentFolder(SQLModel, table=True):
    __tablename__ = "kb_document_folder"
    __table_args__ = (
        Index("uk_kb_document_folder_sibling", "knowledge_base_id", "parent_id", "folder_name",
              unique=True, postgresql_nulls_not_distinct=True),
        Index("idx_kb_document_folder_parent_id", "parent_id"),
        {"comment": "知识文档目录：一行表示知识库中的一级文件夹，可独立于文档存在"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    knowledge_base_id: UUID = Field(foreign_key="kb_knowledge_base.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属 ERP 知识库"})
    parent_id: UUID | None = Field(default=None, foreign_key="kb_document_folder.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "父目录，空值表示位于知识库根目录"})
    folder_name: str = Field(max_length=255, sa_column_kwargs={"comment": "当前一级目录名称，保留原始大小写"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class KbDocument(SQLModel, table=True):
    __tablename__ = "kb_document"
    __table_args__ = (
        Index("uk_kb_document_owner", "owner_key", "owner_entity_id", unique=True,
              postgresql_where=text("deleted_at is null and owner_key is not null")),
        CheckConstraint("(owner_key is null) = (owner_entity_id is null)", name="owner_pair"),
        Index("uk_kb_document_knowledge_base_id_weknora_knowledge_no", "knowledge_base_id", "weknora_knowledge_no", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "知识文档：一行为一份 ERP 逻辑文档及其当前发布的引擎映射；读取授权与版本历史挂在该身份上"},
    )

    id: UUID = id_field()
    owner_key: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "可选业务拥有者程序标识；由注册的业务范围提供器限制全部访问入口"})
    owner_entity_id: UUID | None = Field(default=None, sa_column_kwargs={"comment": "可选业务对象 UUID；多态引用，由 owner_key 的提供器核验实体、组织及权限；不跨租户"})
    org_id: UUID = org_field()
    knowledge_base_id: UUID = Field(foreign_key="kb_knowledge_base.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "ERP 知识库登记"})
    folder_id: UUID | None = Field(default=None, foreign_key="kb_document_folder.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "所属 ERP 文件夹，空值表示知识库根目录"})
    weknora_knowledge_no: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "当前生效版本的 WeKnora 外部文档编号；草稿尚未发布时为空，非内部 UUID 外键"})
    document_name: str = Field(max_length=256, sa_column_kwargs={"comment": "文档显示名称；个人信息默认不得进入模型"})
    source_hash_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment": "最近同步的来源元数据 SHA-256 快照；用于变化检测，不替代正式文档版本"})
    is_model_safe: bool = bool_field("是否允许生效内容进入模型；引擎初始基线或 ERP 审核发布后确认，来源变化后关闭", default=False)
    is_active: bool = bool_field("是否启用文档访问；外部删除或未完成解析时关闭", default=False)
    is_base_permissions_inherited: bool = bool_field("是否继承知识库读取授权；关闭后仅文档直接授权有效；新增文档默认继承，存量迁移保持关闭", default=True)
    is_managed_markdown: bool = bool_field("是否由 ERP 纳管完整 Markdown；读取须核验发布正文，不接受未经审核的引擎修改", default=False)
    has_external_changes: bool = bool_field("是否检测到引擎正文偏离 ERP 发布版；须人工核对处理", default=False)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field()


class KbReadGrant(SQLModel, table=True):
    __tablename__ = "kb_read_grant"
    __table_args__ = (
        CheckConstraint("num_nonnulls(user_id, role_id, department_id) = 1", name="one_subject"),
        CheckConstraint("(document_id is null) <> (knowledge_base_id is null)", name="one_target"),
        Index("uk_kb_read_grant_document_id_user_id", "document_id", "user_id", unique=True, postgresql_where=text("deleted_at is null and user_id is not null")),
        Index("uk_kb_read_grant_document_id_role_id", "document_id", "role_id", unique=True, postgresql_where=text("deleted_at is null and role_id is not null")),
        Index("uk_kb_read_grant_knowledge_base_id_user_id", "knowledge_base_id", "user_id", unique=True, postgresql_where=text("deleted_at is null and user_id is not null")),
        Index("uk_kb_read_grant_knowledge_base_id_role_id", "knowledge_base_id", "role_id", unique=True, postgresql_where=text("deleted_at is null and role_id is not null")),
        Index("uk_kb_read_grant_document_id_department_id", "document_id", "department_id", unique=True, postgresql_where=text("deleted_at is null and department_id is not null")),
        Index("uk_kb_read_grant_knowledge_base_id_department_id", "knowledge_base_id", "department_id", unique=True, postgresql_where=text("deleted_at is null and department_id is not null")),
        {"comment": "知识读取授权：一行为一个 ERP 用户或角色对一份文档或一个知识库的读取许可；仍须满足用户数据范围"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    document_id: UUID | None = Field(default=None, foreign_key="kb_document.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "被授权文档；与知识库二选一"})
    knowledge_base_id: UUID | None = Field(default=None, foreign_key="kb_knowledge_base.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "被授权知识库；覆盖开启继承的现有及后续新增文档，与文档二选一"})
    user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "被授权的租户用户；与角色二选一"})
    role_id: UUID | None = Field(default=None, foreign_key="sys_role.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "被授权角色；与用户二选一，不按角色名称判断"})
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "被授权部门；与用户、角色三选一，按当前有效租户用户部门关系计算成员"})
    is_active: bool = bool_field("是否启用授权", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field()


class KbBaseGrant(SQLModel, table=True):
    __tablename__ = "kb_base_grant"
    __table_args__ = (
        CheckConstraint("num_nonnulls(user_id, role_id, department_id) = 1", name="one_subject"),
        Index("uk_kb_base_grant_base_operation_user", "knowledge_base_id", "operation_key", "user_id", unique=True, postgresql_where=text("deleted_at is null and user_id is not null")),
        Index("uk_kb_base_grant_base_operation_role", "knowledge_base_id", "operation_key", "role_id", unique=True, postgresql_where=text("deleted_at is null and role_id is not null")),
        Index("uk_kb_base_grant_base_operation_department", "knowledge_base_id", "operation_key", "department_id", unique=True, postgresql_where=text("deleted_at is null and department_id is not null")),
        {"comment": "知识库操作许可：一行为一个用户、角色或部门对一个库的贡献或管理许可；不隐含读取许可"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field()
    knowledge_base_id: UUID = Field(foreign_key="kb_knowledge_base.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "目标知识库"})
    operation_key: str = Field(max_length=32, sa_column_kwargs={"comment": "程序定义的操作标识：contribute 贡献、manage 库管理"})
    user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "许可用户；主体三选一"})
    role_id: UUID | None = Field(default=None, foreign_key="sys_role.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "许可角色；主体三选一"})
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "许可部门；按当前有效用户所属部门解析，主体三选一"})
    is_active: bool = bool_field("是否启用操作许可", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class KbDocumentVersion(SQLModel, table=True):
    __tablename__ = "kb_document_version"
    __table_args__ = (
        Index("uk_kb_document_version_document_id_version_no", "document_id", "version_no", unique=True),
        Index("uk_kb_document_version_document_id_editable", "document_id", unique=True,
              postgresql_where=text("status_code in ('draft', 'review', 'approved') and deleted_at is null")),
        Index("uk_kb_document_version_document_id_published", "document_id", unique=True,
              postgresql_where=text("status_code = 'published' and deleted_at is null")),
        Index("idx_kb_document_version_publish_status_code", "publish_status_code"),
        CheckConstraint("version_no > 0", name="positive_version_no"),
        {"comment": "知识文档版本：一行为引擎同步基线或 ERP 内容修订；基线免审核，ERP 修订提交后冻结并绑定审核发布"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    document_id: UUID = Field(foreign_key="kb_document.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属 ERP 逻辑文档；读取授权跟随该文档，不跟随引擎副本"})
    version_no: int = Field(sa_column_kwargs={"comment": "文档内单调递增的版本序号"})
    restored_from_version_id: UUID | None = Field(default=None, foreign_key="kb_document_version.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "恢复正文的历史版本；仅恢复内容，不恢复历史权限"})
    is_business_generated: bool = bool_field("是否为业务生成的不可变版本；业务展示读取最新此类版本，审核发布不影响展示", default=False)
    business_generated_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True),
        sa_column_kwargs={"comment": "业务原始生成时间；用于最新生成排序，历史转换回填原时间；不改变知识版本创建审计时间，普通文档为空"})
    source_kind_key: str = Field(max_length=16, sa_column_kwargs={"comment": "程序定义的来源标识：manual 在线正文、file 上传原件、url 引擎网页来源"})
    is_engine_baseline: bool = Field(default=False, sa_column_kwargs={"server_default": text("false"), "comment": "是否首次同步的引擎生效基线；无需 ERP 审核，后续 ERP 修订为否"})
    document_name: str = Field(max_length=256, sa_column_kwargs={"comment": "本版本标题或原始文件名；审核后不可修改"})
    content: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "ERP 修订或已归档基线的完整 Markdown 正文；未归档历史及文件版本为空，不能据此恢复；未审核修订不得进入模型"})
    file_id: UUID | None = Field(default=None, foreign_key="file_attachment.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "文件来源的不可变原件；在线正文为空"})
    file_hash_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "原件内容 SHA-256；导入时计算，发布前复核"})
    content_hash_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment": "版本标题、正文或原件哈希的 SHA-256；用于并发控制及冻结内容核验"})
    base_source_hash_snapshot: str = Field(default="", max_length=64, sa_column_kwargs={"comment": "ERP 草稿基于的生效来源快照，空值表示首次发布；引擎基线保存首次同步来源快照"})
    change_reason: str = Field(default="", max_length=2000, sa_column_kwargs={"comment": "本次变更原因；仅管理与审核界面读取"})
    status_code: str = Field(default="draft", max_length=32, sa_column_kwargs={"comment": "版本状态；字典 kb_document_version_status"})
    wf_instance_id: UUID | None = Field(default=None, foreign_key="wf_instance.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "本版本对应的审批实例；每个冻结版本只提交一次"})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "提交审核时间"})
    reviewed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "审核完成时间"})
    reviewed_by: UUID | None = audit_user_field("最终审核人；完整节点意见保存在公共审批记录中", ondelete="RESTRICT")
    review_comment: str | None = Field(default=None, max_length=2000, sa_column_kwargs={"comment": "最终审核意见；未确认自由文本不得进入模型"})
    withdrawn_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "已批准版本被人工撤销的时间；原审核记录保留"})
    withdrawn_by: UUID | None = audit_user_field("撤销已批准版本的审核人", ondelete="RESTRICT")
    withdrawal_reason: str | None = Field(default=None, max_length=2000, sa_column_kwargs={"comment": "撤销批准或发布申请的原因；仅人工管理界面读取"})
    publish_status_code: str = Field(default="idle", max_length=32, sa_column_kwargs={"comment": "引擎发布任务状态；字典 kb_document_publish_status"})
    publish_requested_by: UUID | None = audit_user_field("申请发布的租户用户；后台发布沿用该动作人的审计身份", ondelete="RESTRICT")
    publication_guard_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "发布申请时文档、连接及知识库配置的 SHA-256；变化后禁止切换生效版本"})
    publication_error: str | None = Field(default=None, max_length=512, sa_column_kwargs={"comment": "服务端白名单发布错误；不保存上游正文、地址或凭据"})
    weknora_knowledge_no: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "本版本关联的 WeKnora 文档编号；在线修订复用原编号；非内部 UUID 外键"})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "解析核验完成并切换生效的时间"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
