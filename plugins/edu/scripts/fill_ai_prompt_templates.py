"""按 backend/.env 直连数据库补齐角色提示模板，沿用租户种子脚本方式。"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "core" / "backend"))
DEFAULTS_PATH = Path(__file__).with_name("ai_prompt_templates.json")


def load_defaults():
    return json.loads(DEFAULTS_PATH.read_text(encoding="utf-8"))


def target_key(template):
    """按角色去重，而非按模板名称；已停用的人工角色模板也保留。"""
    return template.get("role_id")


def make_plan(configuration, defaults):
    by_name = {alias.strip(): spec for spec in defaults["roles"]
               for alias in (spec["name"], *spec["aliases"])}
    candidates = []
    fallback_roles = []
    for role in configuration["roles"]:
        name = role["name"].strip()
        spec = by_name.get(name)
        if spec is None:
            fallback_roles.append(name)
        candidates.append({"template_name": (name + "·工作指导")[:128], "role_id": role["id"],
                           "instructions": spec["instructions"] if spec else defaults["unknown_role"]})
    existing = {target_key(item) for item in configuration["templates"] if item.get("role_id") and not item.get("position_id") and not item.get("context_key")}
    create, skipped = [], []
    for item in candidates:
        if target_key(item) in existing:
            skipped.append(item["template_name"])
            continue
        create.append({"is_active": True, **item})
        existing.add(target_key(item))
    return create, skipped, fallback_roles


def print_plan(create, skipped, fallback_roles):
    print(f"待新增 {len(create)} 份；保留已有匹配对象 {len(skipped)} 个（包括停用模板）。")
    for item in create:
        print(f"\n【新增】{item['template_name']}\n{item['instructions']}")
    if skipped:
        print("\n【保留已有】" + "、".join(skipped))
    if fallback_roles:
        print("\n【自定义角色使用通用指导】" + "、".join(fallback_roles))



async def run_seed(*, schema=None, org_no=None, dry_run=False):
    from sqlalchemy.engine import make_url
    from app.core.config import get_settings
    from app.framework.db.session import get_session_context, startup_sqlmodel_database, shutdown_sqlmodel_database
    from app.framework.db.tenant import use_tenant_schema, validate_tenant_schema
    from app.modules.ai_assistant import context_repository as repository, context_service as service
    from app.modules.system.tenant_template import TenantContext

    settings = get_settings()
    schema = validate_tenant_schema(schema or settings.default_tenant_schema)
    database = make_url(settings.database_url)
    print(f"目标数据库：{database.host}:{database.port or '默认端口'}/{database.database}；租户 schema：{schema}")
    defaults = load_defaults()
    await startup_sqlmodel_database()
    try:
        async with get_session_context() as session:
            tenant = await repository.seed_tenant(session, schema)
            if tenant is None:
                raise ValueError("目标 schema 不是已登记且启用的租户，未导入")
        with use_tenant_schema(schema):
            async with get_session_context() as session:
                org, actor, role_id = await repository.seed_org_and_actor(session, org_no)
                ctx = TenantContext(tenant=tenant, schema=schema, root_org_id=org.id,
                                    admin_user_id=actor.id, admin_role_id=role_id)
                print(f"新增模板归属组织：{org.org_name}（{org.org_no}）；ID：{org.id}；模板在当前租户各校区共享")
                configuration = await service.seed_configuration(session, ctx)
                create, skipped, fallback_roles = make_plan(configuration, defaults)
                print_plan(create, skipped, fallback_roles)
                if dry_run:
                    print("\n仅预览，未写入。去掉 --dry-run 即可直接导入。")
                    return 0
                count = await service.seed_templates(session, ctx, create)
                # 与演示数据脚本一样使用一个事务；任意一份失败则全部回滚。
                await session.commit()
                print(f"\n导入完成：新增 {count} 份；已有模板保持不变。刷新 AI 助手页面查看。")
                return count
    finally:
        await shutdown_sqlmodel_database()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", help="目标租户 schema；默认使用 backend/.env 的默认租户")
    parser.add_argument("--org-no", help="新增模板归属组织编号；默认使用租户唯一的根组织，不限制适用校区")
    parser.add_argument("--dry-run", action="store_true", help="只预览，不导入；默认直接导入")
    parser.add_argument("--list-defaults", action="store_true", help="离线查看内置正文，不连接数据库")
    args = parser.parse_args(argv)
    if args.list_defaults:
        print(json.dumps(load_defaults(), ensure_ascii=False, indent=2))
        return 0
    asyncio.run(run_seed(schema=args.schema, org_no=args.org_no, dry_run=args.dry_run))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        print("错误：" + str(exc), file=sys.stderr)
        raise SystemExit(1)
