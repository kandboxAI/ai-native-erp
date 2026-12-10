"""预览或初始化由部署方提供的安全通知模板。"""
import argparse
import asyncio
import json
from pathlib import Path
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core" / "backend"))


def load_templates(org_id, path):
    from app.modules.education.safety_notice_schemas import SafetyTemplateInput

    definitions = json.loads(path.read_text(encoding="utf-8"))
    return [SafetyTemplateInput(org_id=org_id, **item).model_dump(exclude={"org_id"}) for item in definitions]


async def initialize(schema, org_id, definitions):
    from app.framework.db.session import startup_sqlmodel_database, shutdown_sqlmodel_database, get_session_context
    from app.framework.db.tenant import use_tenant_schema
    from app.modules.education.safety_notice_repository import initialize_templates

    await startup_sqlmodel_database()
    try:
        with use_tenant_schema(schema):
            async with get_session_context() as session:
                created = await initialize_templates(session, org_id, definitions)
                await session.commit()
                print("已新增：" + ("、".join(created) or "无，模板已存在，保留原内容"))
    finally:
        await shutdown_sqlmodel_database()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, required=True, help="由部署方填写的 JSON 通知模板")
    parser.add_argument("--schema", required=True, help="已确认的目标租户schema")
    parser.add_argument("--org-id", required=True, type=UUID, help="目标学校/校区UUID")
    parser.add_argument("--apply", action="store_true", help="确认向backend/.env配置的目标库写入；默认仅预览")
    args = parser.parse_args()
    from app.core.config import get_settings
    from app.framework.db.tenant import validate_tenant_schema
    from sqlalchemy.engine import make_url

    validate_tenant_schema(args.schema)
    definitions = load_templates(args.org_id, args.file)
    url = make_url(get_settings().database_url)
    print(f"目标：{url.host}:{url.port or 5432}/{url.database}，租户：{args.schema}，学校/校区：{args.org_id}")
    print("预设：" + "、".join(item["template_name"] for item in definitions) + "；仅补缺失，不覆盖、不删除已有数据")
    for item in definitions:
        print(f"\n【{item['template_name']}】\n标题：{item['title_template']}\n\n{item['standard_content']}\n")
    if args.apply:
        asyncio.run(initialize(args.schema, args.org_id, definitions))
    else:
        print("仅预览，未连接数据库；确认目标后添加 --apply 执行。")


if __name__ == "__main__":
    main()
