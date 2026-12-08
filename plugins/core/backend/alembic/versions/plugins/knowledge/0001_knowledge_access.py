"""知识库接入首版：租户内凭据绑定、连接、文档登记和读取授权。

独立 knowledge 分支依赖 core_0001 基线中的组织、用户与角色表。
不指定固定 schema，由迁移入口为目标租户设置 search_path。
本文件冻结首版结构，不导入运行时模型，也不保存密钥或预置业务数据。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_knowledge_access"
down_revision = None
branch_labels = ("knowledge",)
depends_on = ["core_0001"]


def upgrade() -> None:
    # 按依赖顺序建表；新同步的文档默认关闭，必须另行确认并授权。
    op.create_table(
        'ai_knowledge_credential_binding',
        sa.Column('id', sa.Uuid(), server_default=sa.text('uuidv7()'), nullable=False, comment='主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底'),
        sa.Column('org_id', sa.Uuid(), nullable=False, comment='所属组织；学校或校区；数据范围按它过滤'),
        sa.Column('credential_name', sa.String(length=64), nullable=False, comment='服务端密钥配置名称；外部配置引用，无法声明数据库外键；不保存密钥'),
        sa.Column('weknora_tenant_no', sa.String(length=64), nullable=True, comment='获准访问的 WeKnora 外部空间编号；空值使用 Key 默认空间，非 ERP 租户'),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False, comment='是否启用凭据绑定；停用立即阻止后续引擎调用'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='创建时间'),
        sa.Column('created_by', sa.Uuid(), nullable=True, comment='创建人；服务端系统登记时为空'),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='修改时间'),
        sa.Column('updated_by', sa.Uuid(), nullable=True, comment='修改人；服务端系统登记时为空'),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True, comment='删除时间；软删除；有效数据为空'),
        sa.Column('deleted_by', sa.Uuid(), nullable=True, comment='删除人；与删除时间同时出现'),
        sa.Column('flex_form', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='扩展字段；租户自定义字段，结构见动态表单定义；默认 {}'),
        sa.ForeignKeyConstraint(['created_by'], ['sys_user.id'], name=op.f('fk_ai_knowledge_credential_binding_created_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['deleted_by'], ['sys_user.id'], name=op.f('fk_ai_knowledge_credential_binding_deleted_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['org_id'], ['sys_org.id'], name=op.f('fk_ai_knowledge_credential_binding_org_id'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['updated_by'], ['sys_user.id'], name=op.f('fk_ai_knowledge_credential_binding_updated_by'), ondelete='NO ACTION'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_knowledge_credential_binding')),
        comment='知识凭据绑定：一行为当前租户一个组织获准使用的一项服务器凭据及 WeKnora 空间；仅服务端登记，不存密钥'
    )
    op.create_index(op.f('idx_ai_knowledge_credential_binding_org_id'), 'ai_knowledge_credential_binding', ['org_id'], unique=False)
    op.create_index('uk_ai_knowledge_credential_binding_org_id_credential_name', 'ai_knowledge_credential_binding', ['org_id', 'credential_name'], unique=True, postgresql_where=sa.text('deleted_at is null'))
    op.create_table(
        'ai_knowledge_connection',
        sa.Column('id', sa.Uuid(), server_default=sa.text('uuidv7()'), nullable=False, comment='主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底'),
        sa.Column('org_id', sa.Uuid(), nullable=False, comment='所属组织；学校或校区；数据范围按它过滤'),
        sa.Column('connection_name', sa.String(length=128), nullable=False, comment='连接名称'),
        sa.Column('base_url', sa.String(length=512), nullable=False, comment='WeKnora API 地址；须匹配服务器允许来源'),
        sa.Column('credential_binding_id', sa.Uuid(), nullable=False, comment='当前租户内获准使用的凭据绑定；不能引用其他租户的绑定'),
        sa.Column('weknora_tenant_no', sa.String(length=64), nullable=True, comment='WeKnora 外部工作空间编号；作为 X-Tenant-ID，非 ERP 租户 ID'),
        sa.Column('weknora_rerank_model_no', sa.String(length=128), nullable=True, comment='WeKnora 外部重排模型编号；为空时明确关闭重排，不自动选模型'),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False, comment='是否启用连接'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='创建时间'),
        sa.Column('created_by', sa.Uuid(), nullable=True, comment='创建人'),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='修改时间'),
        sa.Column('updated_by', sa.Uuid(), nullable=True, comment='修改人'),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True, comment='删除时间；软删除；有效数据为空'),
        sa.Column('deleted_by', sa.Uuid(), nullable=True, comment='删除人；与删除时间同时出现'),
        sa.Column('flex_form', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='扩展字段；租户自定义字段，结构见动态表单定义；默认 {}'),
        sa.ForeignKeyConstraint(['created_by'], ['sys_user.id'], name=op.f('fk_ai_knowledge_connection_created_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['credential_binding_id'], ['ai_knowledge_credential_binding.id'], name=op.f('fk_ai_knowledge_connection_credential_binding_id'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['deleted_by'], ['sys_user.id'], name=op.f('fk_ai_knowledge_connection_deleted_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['org_id'], ['sys_org.id'], name=op.f('fk_ai_knowledge_connection_org_id'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['updated_by'], ['sys_user.id'], name=op.f('fk_ai_knowledge_connection_updated_by'), ondelete='NO ACTION'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_knowledge_connection')),
        comment='知识引擎连接：一行为一个组织的 WeKnora 服务连接；凭据值仅存服务器环境配置'
    )
    op.create_index(op.f('idx_ai_knowledge_connection_credential_binding_id'), 'ai_knowledge_connection', ['credential_binding_id'], unique=False)
    op.create_index(op.f('idx_ai_knowledge_connection_org_id'), 'ai_knowledge_connection', ['org_id'], unique=False)
    op.create_table(
        'kb_knowledge_base',
        sa.Column('id', sa.Uuid(), server_default=sa.text('uuidv7()'), nullable=False, comment='主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底'),
        sa.Column('org_id', sa.Uuid(), nullable=False, comment='所属组织；学校或校区；数据范围按它过滤'),
        sa.Column('connection_id', sa.Uuid(), nullable=False, comment='引擎连接'),
        sa.Column('weknora_base_no', sa.String(length=128), nullable=False, comment='WeKnora 外部知识库编号；不是内部 UUID 外键'),
        sa.Column('knowledge_base_name', sa.String(length=128), nullable=False, comment='知识库显示名称'),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False, comment='是否启用知识库'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='创建时间'),
        sa.Column('created_by', sa.Uuid(), nullable=True, comment='创建人'),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='修改时间'),
        sa.Column('updated_by', sa.Uuid(), nullable=True, comment='修改人'),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True, comment='删除时间；软删除；有效数据为空'),
        sa.Column('deleted_by', sa.Uuid(), nullable=True, comment='删除人；与删除时间同时出现'),
        sa.Column('flex_form', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='扩展字段；租户自定义字段，结构见动态表单定义；默认 {}'),
        sa.ForeignKeyConstraint(['connection_id'], ['ai_knowledge_connection.id'], name=op.f('fk_kb_knowledge_base_connection_id'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['created_by'], ['sys_user.id'], name=op.f('fk_kb_knowledge_base_created_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['deleted_by'], ['sys_user.id'], name=op.f('fk_kb_knowledge_base_deleted_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['org_id'], ['sys_org.id'], name=op.f('fk_kb_knowledge_base_org_id'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['updated_by'], ['sys_user.id'], name=op.f('fk_kb_knowledge_base_updated_by'), ondelete='NO ACTION'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_kb_knowledge_base')),
        comment='知识库登记：一行为一个组织通过一个连接接入的 WeKnora 知识库；登记不自动授权'
    )
    op.create_index(op.f('idx_kb_knowledge_base_org_id'), 'kb_knowledge_base', ['org_id'], unique=False)
    op.create_index('uk_kb_knowledge_base_connection_id_weknora_base_no', 'kb_knowledge_base', ['connection_id', 'weknora_base_no'], unique=True, postgresql_where=sa.text('deleted_at is null'))
    op.create_table(
        'kb_document',
        sa.Column('id', sa.Uuid(), server_default=sa.text('uuidv7()'), nullable=False, comment='主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底'),
        sa.Column('org_id', sa.Uuid(), nullable=False, comment='所属组织；学校或校区；数据范围按它过滤'),
        sa.Column('knowledge_base_id', sa.Uuid(), nullable=False, comment='ERP 知识库登记'),
        sa.Column('weknora_knowledge_no', sa.String(length=128), nullable=False, comment='WeKnora 外部文档编号；不是内部 UUID 外键'),
        sa.Column('document_name', sa.String(length=256), nullable=False, comment='文档显示名称；个人信息默认不得进入模型'),
        sa.Column('source_hash_snapshot', sa.String(length=64), nullable=False, comment='最近同步的来源元数据 SHA-256 快照；用于变化检测，不替代正式文档版本'),
        sa.Column('is_model_safe', sa.Boolean(), server_default=sa.text('false'), nullable=False, comment='是否已人工确认允许进入模型；变化后须重新确认'),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('false'), nullable=False, comment='是否启用文档访问；外部删除或未完成解析时关闭'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='创建时间'),
        sa.Column('created_by', sa.Uuid(), nullable=True, comment='创建人'),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='修改时间'),
        sa.Column('updated_by', sa.Uuid(), nullable=True, comment='修改人'),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True, comment='删除时间；软删除；有效数据为空'),
        sa.Column('deleted_by', sa.Uuid(), nullable=True, comment='删除人；与删除时间同时出现'),
        sa.Column('flex_form', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='扩展字段；租户自定义字段，结构见动态表单定义；默认 {}'),
        sa.ForeignKeyConstraint(['created_by'], ['sys_user.id'], name=op.f('fk_kb_document_created_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['deleted_by'], ['sys_user.id'], name=op.f('fk_kb_document_deleted_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['knowledge_base_id'], ['kb_knowledge_base.id'], name=op.f('fk_kb_document_knowledge_base_id'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['org_id'], ['sys_org.id'], name=op.f('fk_kb_document_org_id'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['updated_by'], ['sys_user.id'], name=op.f('fk_kb_document_updated_by'), ondelete='NO ACTION'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_kb_document')),
        comment='知识文档登记：一行为一个外部文档的访问登记；同步不自动批准模型访问，不承担正式文档审核发布'
    )
    op.create_index(op.f('idx_kb_document_org_id'), 'kb_document', ['org_id'], unique=False)
    op.create_index('uk_kb_document_knowledge_base_id_weknora_knowledge_no', 'kb_document', ['knowledge_base_id', 'weknora_knowledge_no'], unique=True, postgresql_where=sa.text('deleted_at is null'))
    op.create_table(
        'kb_read_grant',
        sa.Column('id', sa.Uuid(), server_default=sa.text('uuidv7()'), nullable=False, comment='主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底'),
        sa.Column('org_id', sa.Uuid(), nullable=False, comment='所属组织；学校或校区；数据范围按它过滤'),
        sa.Column('document_id', sa.Uuid(), nullable=False, comment='被授权文档'),
        sa.Column('user_id', sa.Uuid(), nullable=True, comment='被授权的租户用户；与角色二选一'),
        sa.Column('role_id', sa.Uuid(), nullable=True, comment='被授权角色；与用户二选一，不按角色名称判断'),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False, comment='是否启用授权'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='创建时间'),
        sa.Column('created_by', sa.Uuid(), nullable=True, comment='创建人'),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='修改时间'),
        sa.Column('updated_by', sa.Uuid(), nullable=True, comment='修改人'),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True, comment='删除时间；软删除；有效数据为空'),
        sa.Column('deleted_by', sa.Uuid(), nullable=True, comment='删除人；与删除时间同时出现'),
        sa.Column('flex_form', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False, comment='扩展字段；租户自定义字段，结构见动态表单定义；默认 {}'),
        sa.CheckConstraint('(user_id is null) <> (role_id is null)', name=op.f('ck_kb_read_grant_one_subject')),
        sa.ForeignKeyConstraint(['created_by'], ['sys_user.id'], name=op.f('fk_kb_read_grant_created_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['deleted_by'], ['sys_user.id'], name=op.f('fk_kb_read_grant_deleted_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['document_id'], ['kb_document.id'], name=op.f('fk_kb_read_grant_document_id'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['org_id'], ['sys_org.id'], name=op.f('fk_kb_read_grant_org_id'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['role_id'], ['sys_role.id'], name=op.f('fk_kb_read_grant_role_id'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['updated_by'], ['sys_user.id'], name=op.f('fk_kb_read_grant_updated_by'), ondelete='NO ACTION'),
        sa.ForeignKeyConstraint(['user_id'], ['sys_user.id'], name=op.f('fk_kb_read_grant_user_id'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_kb_read_grant')),
        comment='知识读取授权：一行为一个 ERP 用户或角色对一份文档的读取许可；仍须满足当前用户组织数据范围'
    )
    op.create_index(op.f('idx_kb_read_grant_org_id'), 'kb_read_grant', ['org_id'], unique=False)
    op.create_index(op.f('idx_kb_read_grant_role_id'), 'kb_read_grant', ['role_id'], unique=False)
    op.create_index(op.f('idx_kb_read_grant_user_id'), 'kb_read_grant', ['user_id'], unique=False)
    op.create_index('uk_kb_read_grant_document_id_role_id', 'kb_read_grant', ['document_id', 'role_id'], unique=True, postgresql_where=sa.text('deleted_at is null and role_id is not null'))
    op.create_index('uk_kb_read_grant_document_id_user_id', 'kb_read_grant', ['document_id', 'user_id'], unique=True, postgresql_where=sa.text('deleted_at is null and user_id is not null'))


def downgrade() -> None:
    # 逆序删除本分支对象；能力包日常停用只改开通状态，不调用此降级。
    op.drop_index('uk_kb_read_grant_document_id_user_id', table_name='kb_read_grant', postgresql_where=sa.text('deleted_at is null and user_id is not null'))
    op.drop_index('uk_kb_read_grant_document_id_role_id', table_name='kb_read_grant', postgresql_where=sa.text('deleted_at is null and role_id is not null'))
    op.drop_index(op.f('idx_kb_read_grant_user_id'), table_name='kb_read_grant')
    op.drop_index(op.f('idx_kb_read_grant_role_id'), table_name='kb_read_grant')
    op.drop_index(op.f('idx_kb_read_grant_org_id'), table_name='kb_read_grant')
    op.drop_table('kb_read_grant')
    op.drop_index('uk_kb_document_knowledge_base_id_weknora_knowledge_no', table_name='kb_document', postgresql_where=sa.text('deleted_at is null'))
    op.drop_index(op.f('idx_kb_document_org_id'), table_name='kb_document')
    op.drop_table('kb_document')
    op.drop_index('uk_kb_knowledge_base_connection_id_weknora_base_no', table_name='kb_knowledge_base', postgresql_where=sa.text('deleted_at is null'))
    op.drop_index(op.f('idx_kb_knowledge_base_org_id'), table_name='kb_knowledge_base')
    op.drop_table('kb_knowledge_base')
    op.drop_index(op.f('idx_ai_knowledge_connection_org_id'), table_name='ai_knowledge_connection')
    op.drop_index(op.f('idx_ai_knowledge_connection_credential_binding_id'), table_name='ai_knowledge_connection')
    op.drop_table('ai_knowledge_connection')
    op.drop_index('uk_ai_knowledge_credential_binding_org_id_credential_name', table_name='ai_knowledge_credential_binding', postgresql_where=sa.text('deleted_at is null'))
    op.drop_index(op.f('idx_ai_knowledge_credential_binding_org_id'), table_name='ai_knowledge_credential_binding')
    op.drop_table('ai_knowledge_credential_binding')
