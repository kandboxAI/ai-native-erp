"""显式维护已有租户的教务菜单；只同步代码声明，不迁移结构或加载业务数据。"""
import argparse
import asyncio
from types import SimpleNamespace
from sqlalchemy.engine import make_url
from app.auth.plugin_repository import repository as tenants
from app.core.config import get_settings
from app.framework.catalog import Catalog, collect_catalog, embedded_menu_owners
from app.framework.db.session import get_session_context, startup_sqlmodel_database, shutdown_sqlmodel_database
from app.framework.db.tenant import use_tenant_schema, validate_tenant_schema
from app.framework.development_sync import require_development
from app.framework.deployment import effective_plugin_keys
from app.framework.tenant_plugins import _tenant_operation
from app.modules.menu.repository import build_tree, _prune_empty_directories
from app.modules.system.tenant_template import sync_catalog_entries, grant_catalog_menus_for_permissions, convert_catalog_menu_to_directory
from .navigation_repository import navigation_rows


async def sync_navigation(schema):
    schema = validate_tenant_schema(schema)
    catalog = collect_catalog()
    keys = {'Education'}
    while True:
        expanded = keys | {m.key for m in catalog.menus if m.parent_key in keys}
        if expanded == keys: break
        keys = expanded
    definitions = [m for m in catalog.menus if m.key in keys]
    if not definitions: raise ValueError('当前部署未加载教务菜单')
    await startup_sqlmodel_database()
    try:
        async with get_session_context() as session:
            tenant = await tenants.get_tenant_by_schema(session,schema)
            if tenant is None or not tenant.is_active:
                raise ValueError('目标租户不存在或已停用')
            if 'edu' not in effective_plugin_keys(await tenants.active_keys(session,tenant.id)):
                raise ValueError('目标租户尚未启用 EDU')
        async with _tenant_operation(tenant.id):
            with use_tenant_schema(schema):
                async with get_session_context() as session:
                    before = {row.menu_key:row.model_dump() for row in await navigation_rows(session,keys)}
                    await sync_catalog_entries(session,Catalog(menus=definitions))
                    rows = await navigation_rows(session,keys)
                    new_ids = [row.id for row in rows if row.menu_key not in before]
                    definitions_by_key = {item.key: item for item in definitions}
                    for row in rows:
                        old = before.get(row.menu_key)
                        if old:
                            for field in ('id','path','permission_id'):
                                if old[field] is not None and old[field] != getattr(row,field):
                                    raise ValueError('菜单同步改变了既有页面标识、路径或权限，已停止')
                            if old['component'] is not None and old['component'] != row.component:
                                probe = SimpleNamespace(**old)
                                if not (
                                    convert_catalog_menu_to_directory(probe, definitions_by_key[row.menu_key])
                                    and row.menu_type_code == probe.menu_type_code
                                    and row.component == probe.component
                                ):
                                    raise ValueError('菜单同步改变了未声明兼容转换的页面组件，已停止')
                    await grant_catalog_menus_for_permissions(session,new_ids)
                    tree = _prune_empty_directories(build_tree(rows,{},embedded_owners=embedded_menu_owners()))
                    await session.commit()
                    return {'created_groups':len(new_ids),'menus':tree}
    finally:
        await shutdown_sqlmodel_database()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--schema',required=True)
    parser.add_argument('--database',required=True)
    parser.add_argument('--yes',action='store_true')
    args = parser.parse_args()
    require_development()
    url = make_url(get_settings().database_url)
    if not args.yes or args.database != url.database:
        parser.error('请同时提供 --yes --database 实际库名，核对本地维护目标')
    print({'host':url.host,'port':url.port,'database':url.database,'schema':args.schema})
    result = asyncio.run(sync_navigation(args.schema))
    print('新增分组：',result['created_groups'])
    def show(nodes,level=0):
        for node in nodes:
            if not node['is_visible']: continue
            print('  '*level+node['menu_name'])
            show(node['children'],level+1)
    show(result['menus'])


if __name__ == '__main__':
    main()
