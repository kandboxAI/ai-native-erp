"""知识文档版本、审核与持久化发布任务；只追加 knowledge 分支，不指定租户 schema。

本文件冻结结构，不导入运行时模型。执行升级前须确认目标测试库与租户。
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_knowledge_versions"
down_revision = "0001_knowledge_access"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("kb_document", "weknora_knowledge_no", existing_type=sa.String(128), nullable=True, comment="当前生效版本的 WeKnora 外部文档编号；草稿尚未发布时为空，非内部 UUID 外键")
    op.execute("""
CREATE TABLE kb_document_version (
	id UUID DEFAULT uuidv7() NOT NULL,
	org_id UUID NOT NULL,
	document_id UUID NOT NULL,
	version_no INTEGER NOT NULL,
	source_kind_key VARCHAR(16) NOT NULL,
	document_name VARCHAR(256) NOT NULL,
	content TEXT,
	file_id UUID,
	file_hash_snapshot VARCHAR(64),
	content_hash_snapshot VARCHAR(64) NOT NULL,
	base_source_hash_snapshot VARCHAR(64) NOT NULL,
	change_reason VARCHAR(2000) NOT NULL,
	status_code VARCHAR(32) NOT NULL,
	wf_instance_id UUID,
	submitted_at TIMESTAMP WITH TIME ZONE,
	reviewed_at TIMESTAMP WITH TIME ZONE,
	reviewed_by UUID,
	review_comment VARCHAR(2000),
	publish_status_code VARCHAR(32) NOT NULL,
	publish_requested_by UUID,
	publication_guard_snapshot VARCHAR(64),
	publication_error VARCHAR(512),
	weknora_knowledge_no VARCHAR(128),
	published_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_by UUID,
	deleted_at TIMESTAMP WITH TIME ZONE,
	deleted_by UUID,
	flex_form JSONB DEFAULT '{}'::jsonb NOT NULL,
	CONSTRAINT pk_kb_document_version PRIMARY KEY (id),
	CONSTRAINT ck_kb_document_version_positive_version_no CHECK (version_no > 0),
	CONSTRAINT fk_kb_document_version_org_id FOREIGN KEY(org_id) REFERENCES sys_org (id) ON DELETE RESTRICT,
	CONSTRAINT fk_kb_document_version_document_id FOREIGN KEY(document_id) REFERENCES kb_document (id) ON DELETE RESTRICT,
	CONSTRAINT fk_kb_document_version_file_id FOREIGN KEY(file_id) REFERENCES file_attachment (id) ON DELETE RESTRICT,
	CONSTRAINT fk_kb_document_version_wf_instance_id FOREIGN KEY(wf_instance_id) REFERENCES wf_instance (id) ON DELETE RESTRICT,
	CONSTRAINT fk_kb_document_version_reviewed_by FOREIGN KEY(reviewed_by) REFERENCES sys_user (id) ON DELETE RESTRICT,
	CONSTRAINT fk_kb_document_version_publish_requested_by FOREIGN KEY(publish_requested_by) REFERENCES sys_user (id) ON DELETE RESTRICT,
	CONSTRAINT fk_kb_document_version_created_by FOREIGN KEY(created_by) REFERENCES sys_user (id) ON DELETE RESTRICT,
	CONSTRAINT fk_kb_document_version_updated_by FOREIGN KEY(updated_by) REFERENCES sys_user (id) ON DELETE RESTRICT,
	CONSTRAINT fk_kb_document_version_deleted_by FOREIGN KEY(deleted_by) REFERENCES sys_user (id) ON DELETE RESTRICT
)
    """)
    op.execute('CREATE INDEX idx_kb_document_version_org_id ON kb_document_version (org_id)')
    op.execute('CREATE INDEX idx_kb_document_version_publish_status_code ON kb_document_version (publish_status_code)')
    op.execute("CREATE UNIQUE INDEX uk_kb_document_version_document_id_editable ON kb_document_version (document_id) WHERE status_code in ('draft', 'review', 'approved') and deleted_at is null")
    op.execute("CREATE UNIQUE INDEX uk_kb_document_version_document_id_published ON kb_document_version (document_id) WHERE status_code = 'published' and deleted_at is null")
    op.execute('CREATE UNIQUE INDEX uk_kb_document_version_document_id_version_no ON kb_document_version (document_id, version_no)')
    op.execute("COMMENT ON TABLE kb_document_version IS '知识文档版本：一行为一份文档的完整内容；提交审核后正文冻结，审核和发布绑定该版本'")
    op.execute("COMMENT ON COLUMN kb_document_version.id IS '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底'")
    op.execute("COMMENT ON COLUMN kb_document_version.org_id IS '所属组织；学校或校区；数据范围按它过滤'")
    op.execute("COMMENT ON COLUMN kb_document_version.document_id IS '所属 ERP 逻辑文档；读取授权跟随该文档，不跟随引擎副本'")
    op.execute("COMMENT ON COLUMN kb_document_version.version_no IS '文档内单调递增的版本序号'")
    op.execute("COMMENT ON COLUMN kb_document_version.source_kind_key IS '程序定义的来源标识：manual 在线正文、file 上传原件'")
    op.execute("COMMENT ON COLUMN kb_document_version.document_name IS '本版本标题或原始文件名；审核后不可修改'")
    op.execute("COMMENT ON COLUMN kb_document_version.content IS '完整 Markdown 正文；上传文件为空；未审核自由文本不得进入模型'")
    op.execute("COMMENT ON COLUMN kb_document_version.file_id IS '文件来源的不可变原件；在线正文为空'")
    op.execute("COMMENT ON COLUMN kb_document_version.file_hash_snapshot IS '原件内容 SHA-256；导入时计算，发布前复核'")
    op.execute("COMMENT ON COLUMN kb_document_version.content_hash_snapshot IS '版本标题、正文或原件哈希的 SHA-256；用于并发控制及冻结内容核验'")
    op.execute("COMMENT ON COLUMN kb_document_version.base_source_hash_snapshot IS '草稿基于的已发布来源快照；空值表示首次发布'")
    op.execute("COMMENT ON COLUMN kb_document_version.change_reason IS '本次变更原因；仅管理与审核界面读取'")
    op.execute("COMMENT ON COLUMN kb_document_version.status_code IS '版本状态；字典 kb_document_version_status'")
    op.execute("COMMENT ON COLUMN kb_document_version.wf_instance_id IS '本版本对应的审批实例；每个冻结版本只提交一次'")
    op.execute("COMMENT ON COLUMN kb_document_version.submitted_at IS '提交审核时间'")
    op.execute("COMMENT ON COLUMN kb_document_version.reviewed_at IS '审核完成时间'")
    op.execute("COMMENT ON COLUMN kb_document_version.reviewed_by IS '最终审核人；完整节点意见保存在公共审批记录中'")
    op.execute("COMMENT ON COLUMN kb_document_version.review_comment IS '最终审核意见；未确认自由文本不得进入模型'")
    op.execute("COMMENT ON COLUMN kb_document_version.publish_status_code IS '引擎发布任务状态；字典 kb_document_publish_status'")
    op.execute("COMMENT ON COLUMN kb_document_version.publish_requested_by IS '申请发布的租户用户；后台发布沿用该动作人的审计身份'")
    op.execute("COMMENT ON COLUMN kb_document_version.publication_guard_snapshot IS '发布申请时文档、连接及知识库配置的 SHA-256；变化后禁止切换生效版本'")
    op.execute("COMMENT ON COLUMN kb_document_version.publication_error IS '服务端白名单发布错误；不保存上游正文、地址或凭据'")
    op.execute("COMMENT ON COLUMN kb_document_version.weknora_knowledge_no IS '本版本独立的 WeKnora 文档编号；非内部 UUID 外键'")
    op.execute("COMMENT ON COLUMN kb_document_version.published_at IS '解析核验完成并切换生效的时间'")
    op.execute("COMMENT ON COLUMN kb_document_version.created_at IS '创建时间'")
    op.execute("COMMENT ON COLUMN kb_document_version.created_by IS '创建人'")
    op.execute("COMMENT ON COLUMN kb_document_version.updated_at IS '修改时间'")
    op.execute("COMMENT ON COLUMN kb_document_version.updated_by IS '修改人'")
    op.execute("COMMENT ON COLUMN kb_document_version.deleted_at IS '删除时间；软删除；有效数据为空'")
    op.execute("COMMENT ON COLUMN kb_document_version.deleted_by IS '删除人'")
    op.execute("COMMENT ON COLUMN kb_document_version.flex_form IS '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}'")
    op.add_column("kb_document_version", sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True, comment="已批准版本被人工撤销的时间；原审核记录保留"))
    op.add_column("kb_document_version", sa.Column("withdrawn_by", sa.Uuid(), nullable=True, comment="撤销已批准版本的审核人"))
    op.add_column("kb_document_version", sa.Column("withdrawal_reason", sa.String(2000), nullable=True, comment="撤销批准或发布申请的原因；仅人工管理界面读取"))
    op.create_foreign_key("fk_kb_document_version_withdrawn_by", "kb_document_version", "sys_user", ["withdrawn_by"], ["id"], ondelete="RESTRICT")


def downgrade():
    # 审核正文与版本历史不能在普通降级中丢失；有数据时明确拒绝。
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM kb_document_version) OR EXISTS (SELECT 1 FROM kb_document WHERE weknora_knowledge_no IS NULL) THEN RAISE EXCEPTION '知识版本或草稿仍有数据，禁止直接降级，请先导出并人工处理'; END IF; END $$")
    op.drop_table("kb_document_version")
    op.alter_column("kb_document", "weknora_knowledge_no", existing_type=sa.String(128), nullable=False)
