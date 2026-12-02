"""Core unified todo and automatic-check records used by business plugins."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "core_0002"
down_revision = "core_0001"
branch_labels = None
depends_on = None


def _json_default():
    return sa.text("'{}'::jsonb")


def upgrade() -> None:
    op.create_table(
        "sys_todo",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("todo_type_key", sa.String(128), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("dedup_key", sa.String(256), nullable=False),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("status_code", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("priority_code", sa.String(32), nullable=False, server_default="normal"),
        sa.Column("arrived_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("completed_by", sa.Uuid()),
        sa.Column("completion_source_code", sa.String(32)),
        sa.Column("completion_check_run_id", sa.Uuid()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.Uuid()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_by", sa.Uuid()),
        sa.Column("flex_form", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=_json_default()),
        sa.PrimaryKeyConstraint("id", name="pk_sys_todo"),
        comment="通用待办：一行代表一个业务对象的一轮办理事项。",
    )
    op.create_index("idx_sys_todo_org_id", "sys_todo", ["org_id"])
    op.create_index("idx_sys_todo_completion_check_run_id", "sys_todo", ["completion_check_run_id"])
    op.create_index("uk_sys_todo_dedup_key", "sys_todo", ["dedup_key"], unique=True)

    op.create_table(
        "sys_todo_assignee",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("todo_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("status_code", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.Column("handled_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.Uuid()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_by", sa.Uuid()),
        sa.Column("flex_form", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=_json_default()),
        sa.PrimaryKeyConstraint("id", name="pk_sys_todo_assignee"),
        comment="待办分配：一行代表一项待办的一名具体办理人及其处理状态。",
    )
    op.create_index("idx_sys_todo_assignee_org_id", "sys_todo_assignee", ["org_id"])
    op.create_index("uk_sys_todo_assignee_todo_id_user_id", "sys_todo_assignee", ["todo_id", "user_id"], unique=True)
    op.create_index("idx_sys_todo_assignee_user_id_status_code", "sys_todo_assignee", ["user_id", "status_code"])

    op.create_table(
        "sys_todo_automation",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("todo_id", sa.Uuid(), nullable=False),
        sa.Column("todo_type_key", sa.String(128), nullable=False),
        sa.Column("checker_key", sa.String(128), nullable=False),
        sa.Column("policy_code", sa.String(32), nullable=False),
        sa.Column("trigger_code", sa.String(32), nullable=False, server_default="event_or_schedule"),
        sa.Column("plan_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("plan_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=_json_default()),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_run_at", sa.DateTime(timezone=True)),
        sa.Column("next_run_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.Uuid()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_by", sa.Uuid()),
        sa.Column("flex_form", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=_json_default()),
        sa.PrimaryKeyConstraint("id", name="pk_sys_todo_automation"),
        comment="待办自动检查配置。",
    )
    op.create_index("idx_sys_todo_automation_org_id", "sys_todo_automation", ["org_id"])
    op.create_index("uk_sys_todo_automation_todo_id", "sys_todo_automation", ["todo_id"], unique=True)

    op.create_table(
        "sys_todo_automation_run",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("automation_id", sa.Uuid(), nullable=False),
        sa.Column("trigger_code", sa.String(32), nullable=False),
        sa.Column("status_code", sa.String(32), nullable=False),
        sa.Column("decision_code", sa.String(32)),
        sa.Column("confidence", sa.Float()),
        sa.Column("model_key", sa.String(128)),
        sa.Column("prompt_version", sa.String(64)),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("result_summary", sa.Text()),
        sa.Column("error_code", sa.String(128)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.Uuid()),
        sa.PrimaryKeyConstraint("id", name="pk_sys_todo_automation_run"),
        comment="待办自动检查执行记录。",
    )
    op.create_index("idx_sys_todo_automation_run_org_id", "sys_todo_automation_run", ["org_id"])
    op.create_index("idx_sys_todo_automation_run_automation_id_created_at", "sys_todo_automation_run", ["automation_id", "created_at"])

    op.create_table(
        "sys_todo_automation_evidence",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_type_code", sa.String(64), nullable=False),
        sa.Column("source_plugin_key", sa.String(64)),
        sa.Column("source_type_code", sa.String(128)),
        sa.Column("source_id", sa.Uuid()),
        sa.Column("content_snapshot", sa.Text()),
        sa.Column("evidence_hash", sa.String(128)),
        sa.Column("is_sufficient", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.Uuid()),
        sa.PrimaryKeyConstraint("id", name="pk_sys_todo_automation_evidence"),
        comment="自动检查使用的业务证据快照。",
    )
    op.create_index("idx_sys_todo_automation_evidence_org_id", "sys_todo_automation_evidence", ["org_id"])
    op.create_index("idx_sys_todo_automation_evidence_run_id", "sys_todo_automation_evidence", ["run_id"])
    op.create_index("idx_sys_todo_automation_evidence_source_id", "sys_todo_automation_evidence", ["source_id"])

    op.create_foreign_key("fk_sys_todo_org_id", "sys_todo", "sys_org", ["org_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_completed_by", "sys_todo", "sys_user", ["completed_by"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_completion_check_run_id", "sys_todo", "sys_todo_automation_run", ["completion_check_run_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_sys_todo_created_by", "sys_todo", "sys_user", ["created_by"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_updated_by", "sys_todo", "sys_user", ["updated_by"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_assignee_org_id", "sys_todo_assignee", "sys_org", ["org_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_assignee_todo_id", "sys_todo_assignee", "sys_todo", ["todo_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_assignee_user_id", "sys_todo_assignee", "sys_user", ["user_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_assignee_created_by", "sys_todo_assignee", "sys_user", ["created_by"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_assignee_updated_by", "sys_todo_assignee", "sys_user", ["updated_by"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_automation_org_id", "sys_todo_automation", "sys_org", ["org_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_automation_todo_id", "sys_todo_automation", "sys_todo", ["todo_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_sys_todo_automation_created_by", "sys_todo_automation", "sys_user", ["created_by"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_automation_updated_by", "sys_todo_automation", "sys_user", ["updated_by"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_automation_run_org_id", "sys_todo_automation_run", "sys_org", ["org_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_automation_run_automation_id", "sys_todo_automation_run", "sys_todo_automation", ["automation_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_sys_todo_automation_run_created_by", "sys_todo_automation_run", "sys_user", ["created_by"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_automation_evidence_org_id", "sys_todo_automation_evidence", "sys_org", ["org_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_sys_todo_automation_evidence_run_id", "sys_todo_automation_evidence", "sys_todo_automation_run", ["run_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_sys_todo_automation_evidence_created_by", "sys_todo_automation_evidence", "sys_user", ["created_by"], ["id"], ondelete="RESTRICT")


def downgrade() -> None:
    op.drop_constraint("fk_sys_todo_completion_check_run_id", "sys_todo", type_="foreignkey")
    for name, table in [
        ("fk_sys_todo_automation_evidence_run_id", "sys_todo_automation_evidence"),
        ("fk_sys_todo_automation_evidence_created_by", "sys_todo_automation_evidence"),
        ("fk_sys_todo_automation_evidence_org_id", "sys_todo_automation_evidence"),
        ("fk_sys_todo_automation_run_automation_id", "sys_todo_automation_run"),
        ("fk_sys_todo_automation_run_created_by", "sys_todo_automation_run"),
        ("fk_sys_todo_automation_run_org_id", "sys_todo_automation_run"),
        ("fk_sys_todo_automation_todo_id", "sys_todo_automation"),
        ("fk_sys_todo_automation_created_by", "sys_todo_automation"),
        ("fk_sys_todo_automation_updated_by", "sys_todo_automation"),
        ("fk_sys_todo_automation_org_id", "sys_todo_automation"),
        ("fk_sys_todo_assignee_user_id", "sys_todo_assignee"),
        ("fk_sys_todo_assignee_created_by", "sys_todo_assignee"),
        ("fk_sys_todo_assignee_updated_by", "sys_todo_assignee"),
        ("fk_sys_todo_assignee_todo_id", "sys_todo_assignee"),
        ("fk_sys_todo_assignee_org_id", "sys_todo_assignee"),
        ("fk_sys_todo_updated_by", "sys_todo"),
        ("fk_sys_todo_created_by", "sys_todo"),
        ("fk_sys_todo_completed_by", "sys_todo"),
        ("fk_sys_todo_org_id", "sys_todo"),
    ]:
        op.drop_constraint(name, table, type_="foreignkey")
    op.drop_index("idx_sys_todo_automation_evidence_source_id", table_name="sys_todo_automation_evidence")
    op.drop_index("idx_sys_todo_automation_evidence_run_id", table_name="sys_todo_automation_evidence")
    op.drop_index("idx_sys_todo_automation_evidence_org_id", table_name="sys_todo_automation_evidence")
    op.drop_table("sys_todo_automation_evidence")
    op.drop_index("idx_sys_todo_automation_run_automation_id_created_at", table_name="sys_todo_automation_run")
    op.drop_index("idx_sys_todo_automation_run_org_id", table_name="sys_todo_automation_run")
    op.drop_table("sys_todo_automation_run")
    op.drop_index("uk_sys_todo_automation_todo_id", table_name="sys_todo_automation")
    op.drop_index("idx_sys_todo_automation_org_id", table_name="sys_todo_automation")
    op.drop_table("sys_todo_automation")
    op.drop_index("idx_sys_todo_assignee_user_id_status_code", table_name="sys_todo_assignee")
    op.drop_index("uk_sys_todo_assignee_todo_id_user_id", table_name="sys_todo_assignee")
    op.drop_index("idx_sys_todo_assignee_org_id", table_name="sys_todo_assignee")
    op.drop_table("sys_todo_assignee")
    op.drop_index("uk_sys_todo_dedup_key", table_name="sys_todo")
    op.drop_index("idx_sys_todo_completion_check_run_id", table_name="sys_todo")
    op.drop_index("idx_sys_todo_org_id", table_name="sys_todo")
    op.drop_table("sys_todo")
