"""WeKnora 页面自助配置：独立密文表及固定来源；不读取环境或连接数据库。"""
from alembic import op
import sqlalchemy as sa

revision = "0003_knowledge_configuration"
down_revision = "0002_knowledge_versions"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ai_knowledge_credential_binding", sa.Column("origin", sa.String(512), nullable=True, comment="页面配置的固定引擎来源；空值表示未完成配置，禁止调用"))
    op.execute("COMMENT ON TABLE ai_knowledge_credential_binding IS '知识凭据绑定：一行为当前租户一个组织的引擎凭据归属；密文单独存储，不保存明文'")
    op.execute("COMMENT ON COLUMN ai_knowledge_credential_binding.credential_name IS '页面生成的凭据内部名称；不保存密钥，不用于读取环境配置'")
    op.execute("COMMENT ON TABLE ai_knowledge_connection IS '知识引擎连接：一行为一个组织的 WeKnora 服务连接；密钥由后台解析，不向页面或 AI 返回'")
    op.execute("""
CREATE TABLE ai_knowledge_secret (
	id UUID DEFAULT uuidv7() NOT NULL,
	org_id UUID NOT NULL,
	credential_binding_id UUID NOT NULL,
	api_key_encrypted TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_by UUID,
	deleted_at TIMESTAMP WITH TIME ZONE,
	deleted_by UUID,
	flex_form JSONB DEFAULT '{}'::jsonb NOT NULL,
	CONSTRAINT pk_ai_knowledge_secret PRIMARY KEY (id),
	CONSTRAINT fk_ai_knowledge_secret_org_id FOREIGN KEY(org_id) REFERENCES sys_org (id) ON DELETE RESTRICT,
	CONSTRAINT fk_ai_knowledge_secret_credential_binding_id FOREIGN KEY(credential_binding_id) REFERENCES ai_knowledge_credential_binding (id) ON DELETE RESTRICT,
	CONSTRAINT fk_ai_knowledge_secret_created_by FOREIGN KEY(created_by) REFERENCES sys_user (id) ON DELETE RESTRICT,
	CONSTRAINT fk_ai_knowledge_secret_updated_by FOREIGN KEY(updated_by) REFERENCES sys_user (id) ON DELETE RESTRICT,
	CONSTRAINT fk_ai_knowledge_secret_deleted_by FOREIGN KEY(deleted_by) REFERENCES sys_user (id) ON DELETE RESTRICT
)
    """)
    op.execute('CREATE INDEX idx_ai_knowledge_secret_org_id ON ai_knowledge_secret (org_id)')
    op.execute('CREATE UNIQUE INDEX uk_ai_knowledge_secret_credential_binding_id ON ai_knowledge_secret (credential_binding_id)')
    op.execute("COMMENT ON TABLE ai_knowledge_secret IS '知识引擎机密：一行为一个租户组织凭据绑定的加密 API Key；仅后台连接调用可解密，不对管理查询或 AI 开放'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.id IS '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.org_id IS '所属组织；学校或校区；数据范围按它过滤'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.credential_binding_id IS '所属凭据绑定；与本机密记录同组织、同租户'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.api_key_encrypted IS 'WeKnora API Key 的 AES-256-GCM 密文；认证上下文绑定租户、组织和凭据；敏感：机密'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.created_at IS '创建时间'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.created_by IS '创建人'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.updated_at IS '修改时间'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.updated_by IS '修改人'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.deleted_at IS '删除时间；软删除；有效数据为空'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.deleted_by IS '删除人'")
    op.execute("COMMENT ON COLUMN ai_knowledge_secret.flex_form IS '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}'")


def downgrade():
    # 有自助凭据时禁止丢失密文或留下不可用的连接。
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM ai_knowledge_secret) OR EXISTS (SELECT 1 FROM ai_knowledge_credential_binding WHERE origin IS NOT NULL) THEN RAISE EXCEPTION '仍有自助配置凭据，禁止直接降级，请先备份并人工处理'; END IF; END $$")
    op.drop_table("ai_knowledge_secret")
    op.drop_column("ai_knowledge_credential_binding", "origin")
    op.execute("COMMENT ON TABLE ai_knowledge_credential_binding IS '知识凭据绑定：一行为当前租户一个组织获准使用的一项服务器凭据及 WeKnora 空间；仅服务端登记，不存密钥'")
    op.execute("COMMENT ON COLUMN ai_knowledge_credential_binding.credential_name IS '服务端密钥配置名称；外部配置引用，无法声明数据库外键；不保存密钥'")
    op.execute("COMMENT ON TABLE ai_knowledge_connection IS '知识引擎连接：一行为一个组织的 WeKnora 服务连接；密钥由后台解析，不向页面或 AI 返回'")
