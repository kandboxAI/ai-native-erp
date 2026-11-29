"""兼容入口：生成或检查历史教育版数据字典产物。

mini 的 ER 图由 ``gen_mini_er.py`` 从实时 PostgreSQL 目录生成，不再由本
入口的旧 ``dd_spec.py`` 设计定义覆盖。
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

import gen_dd as generator


ROOT = Path(__file__).resolve().parent.parent
GENERATED_FILES = (
    "data-dictionary.md",
    "schema-catalog.yaml",
    "schema.sql",
)


def rendered_outputs() -> dict[str, str]:
    """在临时目录完整生成，避免局部标记与全量生成相互覆盖。"""
    original_output = generator.OUT
    try:
        with tempfile.TemporaryDirectory() as temporary:
            generator.OUT = temporary
            generator.gen_business()
            generator.gen_yaml()
            generator.gen_ddl()
            return {
                name: (Path(temporary) / name).read_text(encoding="utf-8")
                for name in GENERATED_FILES
            }
    finally:
        generator.OUT = original_output


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="仅检查生成产物是否与统一定义一致")
    parser.add_argument("--output", type=Path, default=ROOT)
    args = parser.parse_args(argv)

    rendered = rendered_outputs()
    changed = [
        name
        for name, body in rendered.items()
        if not (args.output / name).exists()
        or (args.output / name).read_text(encoding="utf-8") != body
    ]
    if args.check:
        print("数据字典生成产物需更新：" + ", ".join(changed) if changed else "数据字典生成产物与统一定义一致")
        return int(bool(changed))

    args.output.mkdir(parents=True, exist_ok=True)
    for name in changed:
        (args.output / name).write_text(rendered[name], encoding="utf-8")
    print("已更新数据字典生成产物：" + (", ".join(changed) if changed else "无"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
