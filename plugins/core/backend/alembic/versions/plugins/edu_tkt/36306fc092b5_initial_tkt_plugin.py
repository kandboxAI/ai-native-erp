"""教育报修历史分支，保留 EDU 已引用的版本号。"""
from pathlib import Path
from runpy import run_path

revision = "36306fc092b5"
down_revision = None
branch_labels = ("edu_tkt",)
depends_on = "core_0001"

# 原始基线逐字保留，避免 Alembic 再次扫描其中的 tkt 分支声明。
_original = run_path(str(Path(__file__).with_suffix(".py.orig")))


def upgrade() -> None:
    _original["upgrade"]()


def downgrade() -> None:
    _original["downgrade"]()
