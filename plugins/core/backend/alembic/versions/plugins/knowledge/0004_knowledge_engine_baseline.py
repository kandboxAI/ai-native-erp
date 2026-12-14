"""区分引擎已有生效基线与 ERP 修订；只追加结构，实际基线由同步目录登记。"""
from alembic import op
import sqlalchemy as sa

revision = "0004_knowledge_engine_baseline"
down_revision = "0003_knowledge_configuration"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("kb_document_version", sa.Column("is_engine_baseline", sa.Boolean(), nullable=False,
                  server_default=sa.false(), comment="是否首次同步的引擎生效基线；无需 ERP 审核，后续 ERP 修订为否"))
    op.execute("COMMENT ON TABLE kb_document_version IS '知识文档版本：一行为引擎同步基线或 ERP 内容修订；基线免审核，ERP 修订提交后冻结并绑定审核发布'")
    op.execute("COMMENT ON COLUMN kb_document_version.source_kind_key IS '程序定义的来源标识：manual 在线正文、file 上传原件、url 引擎网页来源'")
    op.execute("COMMENT ON COLUMN kb_document_version.content IS 'ERP 修订的完整 Markdown 正文；文件和引擎基线为空，基线原文从引擎核实读取；未审核修订不得进入模型'")
    op.execute("COMMENT ON COLUMN kb_document_version.base_source_hash_snapshot IS 'ERP 草稿基于的生效来源快照，空值表示首次发布；引擎基线保存首次同步来源快照'")
    op.execute("COMMENT ON COLUMN kb_document.is_model_safe IS '是否允许生效内容进入模型；引擎初始基线或 ERP 审核发布后确认，来源变化后关闭'")


def downgrade():
    # 避免把免审核基线降级伪装成 ERP 审核发布记录。
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM kb_document_version WHERE is_engine_baseline) THEN RAISE EXCEPTION '已有引擎基线，禁止直接降级，请先备份并人工处理'; END IF; END $$")
    op.drop_column("kb_document_version", "is_engine_baseline")
    op.execute("COMMENT ON COLUMN kb_document.is_model_safe IS '是否已人工确认允许进入模型；变化后须重新确认'")
    op.execute("COMMENT ON TABLE kb_document_version IS '知识文档版本：一行为一份文档的完整内容；提交审核后正文冻结，审核和发布绑定该版本'")
    op.execute("COMMENT ON COLUMN kb_document_version.source_kind_key IS '程序定义的来源标识：manual 在线正文、file 上传原件'")
    op.execute("COMMENT ON COLUMN kb_document_version.content IS '完整 Markdown 正文；上传文件为空；未审核自由文本不得进入模型'")
    op.execute("COMMENT ON COLUMN kb_document_version.base_source_hash_snapshot IS '草稿基于的已发布来源快照；空值表示首次发布'")
