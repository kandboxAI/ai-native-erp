"""授权增量迁移的 PostgreSQL 离线编译；不连接真实数据库。"""

import importlib.util
from io import StringIO
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

from app.framework.plugin_migrations import plugin_migration_config


def render_migration(action):
    path = Path(__file__).parents[1] / "alembic/versions/plugins/knowledge/0005_knowledge_read_grants.py"
    spec = importlib.util.spec_from_file_location("knowledge_grant_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output})
    with Operations.context(context):
        getattr(module, action)()
    return output.getvalue()


def test_upgrade_preserves_existing_permissions_and_completes_knowledge_branch():
    sql = render_migration("upgrade")
    # 存量默认值与新文档默认值分两步设置，防止升级时自动扩大授权。
    backfill = "ADD COLUMN is_base_permissions_inherited BOOLEAN DEFAULT false NOT NULL"
    new_default = "ALTER COLUMN is_base_permissions_inherited SET DEFAULT true"
    assert sql.index(backfill) < sql.index(new_default)
    assert "ALTER COLUMN document_id DROP NOT NULL" in sql
    assert "CONSTRAINT fk_kb_read_grant_knowledge_base_id FOREIGN KEY(knowledge_base_id) REFERENCES kb_knowledge_base (id) ON DELETE RESTRICT" in sql
    assert "CONSTRAINT ck_kb_read_grant_one_target CHECK ((document_id is null) <> (knowledge_base_id is null))" in sql
    for subject in ("user_id", "role_id"):
        assert f"CREATE UNIQUE INDEX uk_kb_read_grant_knowledge_base_id_{subject}" in sql
        assert f"WHERE deleted_at is null and {subject} is not null" in sql
    assert "DELETE FROM" not in sql and "DROP TABLE" not in sql and "t_edu" not in sql
    scripts = ScriptDirectory.from_config(plugin_migration_config("t_migration_test"))
    head = scripts.get_revision("knowledge@head")
    assert head.revision == "0005_knowledge_read_grants"
    assert head.down_revision == "0004_knowledge_engine_baseline"


def test_downgrade_refuses_to_discard_base_grants_or_inheritance_settings():
    sql = render_migration("downgrade")
    assert sql.index("RAISE EXCEPTION") < sql.index("DROP INDEX")
    assert "SELECT 1 FROM kb_read_grant WHERE knowledge_base_id IS NOT NULL" in sql
    assert "SELECT 1 FROM kb_document WHERE is_base_permissions_inherited" in sql
    assert "ALTER COLUMN document_id SET NOT NULL" in sql
    assert "DELETE FROM" not in sql
