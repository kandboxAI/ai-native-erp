"""整库读取许可与文档继承；存量文档保持独立授权，不扩大已有可读范围。"""

from alembic import op
import sqlalchemy as sa

revision = "0005_knowledge_read_grants"
down_revision = "0004_knowledge_engine_baseline"
branch_labels = None
depends_on = None


def upgrade():
    # 先以 false 补齐存量记录，再改为 true 供后续新文档使用。
    op.add_column("kb_document", sa.Column(
        "is_base_permissions_inherited", sa.Boolean(), nullable=False,
        server_default=sa.false(),
        comment="是否继承知识库读取授权；关闭后仅文档直接授权有效；新增文档默认继承，存量迁移保持关闭",
    ))
    op.alter_column("kb_document", "is_base_permissions_inherited", server_default=sa.true())

    op.add_column("kb_read_grant", sa.Column(
        "knowledge_base_id", sa.UUID(), nullable=True,
        comment="被授权知识库；覆盖开启继承的现有及后续新增文档，与文档二选一",
    ))
    op.create_foreign_key(
        op.f("fk_kb_read_grant_knowledge_base_id"), "kb_read_grant", "kb_knowledge_base",
        ["knowledge_base_id"], ["id"], ondelete="RESTRICT",
    )
    op.alter_column(
        "kb_read_grant", "document_id", existing_type=sa.UUID(), nullable=True,
        comment="被授权文档；与知识库二选一",
    )
    op.create_check_constraint(
        op.f("ck_kb_read_grant_one_target"), "kb_read_grant",
        "(document_id is null) <> (knowledge_base_id is null)",
    )
    for subject in ("user_id", "role_id"):
        op.create_index(
            f"uk_kb_read_grant_knowledge_base_id_{subject}", "kb_read_grant",
            ["knowledge_base_id", subject], unique=True,
            postgresql_where=sa.text(f"deleted_at is null and {subject} is not null"),
        )
    op.execute("COMMENT ON TABLE kb_read_grant IS '知识读取授权：一行为一个 ERP 用户或角色对一份文档或一个知识库的读取许可；仍须满足用户数据范围'")


def downgrade():
    # 包括软删除的库许可也必须保留审计记录，不能静默删除后降级。
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM kb_read_grant WHERE knowledge_base_id IS NOT NULL)
               OR EXISTS (SELECT 1 FROM kb_document WHERE is_base_permissions_inherited) THEN
                RAISE EXCEPTION '已有整库授权或继承配置，禁止直接降级，请先备份并人工处理';
            END IF;
        END $$
    """)
    for subject in ("user_id", "role_id"):
        op.drop_index(f"uk_kb_read_grant_knowledge_base_id_{subject}", table_name="kb_read_grant")
    op.drop_constraint(op.f("ck_kb_read_grant_one_target"), "kb_read_grant", type_="check")
    op.alter_column(
        "kb_read_grant", "document_id", existing_type=sa.UUID(), nullable=False,
        comment="被授权文档",
    )
    op.drop_constraint(op.f("fk_kb_read_grant_knowledge_base_id"), "kb_read_grant", type_="foreignkey")
    op.drop_column("kb_read_grant", "knowledge_base_id")
    op.drop_column("kb_document", "is_base_permissions_inherited")
    op.execute("COMMENT ON TABLE kb_read_grant IS '知识读取授权：一行为一个 ERP 用户或角色对一份文档的读取许可；仍须满足当前用户组织数据范围'")
