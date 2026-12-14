"""线上测试环境显式财务演示补数：默认只读预览，不执行迁移或整库初始化。"""
import argparse
import asyncio
from datetime import date
import json

from sqlalchemy.engine import make_url

from app.auth.plugin_repository import repository as tenants
from app.auth.repository import repository as auth
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.auth.service import build_authenticated_user
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context, startup_sqlmodel_database, shutdown_sqlmodel_database
from app.framework.db.tenant import use_tenant_schema, validate_tenant_schema
from app.framework.tenant_plugins import _tenant_operation

from .demo_seed import seed_for_org
from .repository import repository
from .service import authorize
from .specs import SPECS


async def check_actor(actor, org_id):
    for action in ('list', 'create'):
        await authorize(actor, action)
        key = f'finance_demo:{action}'
        if resolve_effective_data_scope(actor, key) not in {'all', 'organization'}:
            raise AppException('补数账号需要财务演示台账查询、新增的学校组织范围授权',403)
        ensure_org_access(actor, org_id, key)


async def fill_in_session(session, actor, org_id, as_of, *, apply=False):
    """同一事务补齐，任何业务校验失败都回滚；预览只查不写。"""
    await check_actor(actor, org_id)
    try:
        created = await seed_for_org(session, actor, org_id, as_of, preview=not apply)
        if apply:
            await session.commit()
        else:
            await session.rollback()
        return created
    except BaseException:
        await session.rollback()
        raise


async def backfill(*, schema, org_name, operator_email, as_of, apply=False):
    schema = validate_tenant_schema(schema)
    await startup_sqlmodel_database()
    try:
        async with get_session_context() as session:
            tenant = await tenants.get_tenant_by_schema(session, schema)
            account = await auth.find_auth_user_by_login(session, email=operator_email, mobile=None)
            if tenant is None or not tenant.is_active or account is None or not account.is_active:
                raise AppException('租户或操作账号无效，请核对 schema 和登录邮箱',422)
            tenant_id, auth_id = tenant.id, account.id
        # 使用现有登录身份、租户成员关系、插件状态和真实授权，不生成角色或权限。
        actor = await build_authenticated_user({'sub':str(auth_id), 'tenant_id':str(tenant_id)})
        if actor.tenant_schema != schema:
            raise AppException('账号租户与目标 schema 不一致',403)
        with use_tenant_schema(schema):
            async with _tenant_operation(tenant_id):
                async with get_session_context() as session:
                    await repository.check_backfill_structure(session)
                    org = await repository.backfill_org(session, org_name, lock=apply)
                    created = await fill_in_session(session, actor, org.id, as_of, apply=apply)
        return {'mode':'已提交' if apply else '只读预览，未写入数据库', 'schema':schema,
            'org_name':org_name, 'as_of':as_of.isoformat(), '新增主记录合计':sum(created.values()),
            '各界面新增':{SPECS[key]['title']:value for key,value in created.items()},
            '说明':'仅补缺失的财务演示台账及所属明细；保留已有记录，不写教务、学费、账号或权限。'}
    finally:
        await shutdown_sqlmodel_database()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--schema', required=True, help='目标租户 schema')
    parser.add_argument('--database', required=True, help='须与当前配置的数据库名一致')
    parser.add_argument('--org-name', required=True, help='目标组织的完整名称，须唯一')
    parser.add_argument('--operator-email', required=True, help='已有且有财务查询、新增权限的登录邮箱')
    parser.add_argument('--as-of', required=True, type=date.fromisoformat, help='演示日期 YYYY-MM-DD；重跑请保持一致')
    parser.add_argument('--apply', action='store_true', help='写入；不传时只读预览')
    parser.add_argument('--yes', action='store_true', help='已核对目标、完成备份并确认写入')
    args = parser.parse_args(argv)
    try:
        validate_tenant_schema(args.schema)
    except ValueError:
        parser.error('目标 schema 格式无效')
    if args.apply and not args.yes:
        parser.error('写入必须同时提供 --apply --yes；请先备份并运行只读预览')
    if args.yes and not args.apply:
        parser.error('--yes 仅与 --apply 一起使用；预览无需确认参数')
    return args


def main():
    args = parse_args()
    target = make_url(get_settings().database_url)
    if target.database != args.database:
        raise SystemExit('数据库名与当前配置不一致，已停止；未写入任何演示数据')
    print(json.dumps({'host':target.host,'port':target.port,'database':target.database,
        'schema':args.schema,'org_name':args.org_name,'apply':args.apply},ensure_ascii=False))
    try:
        report = asyncio.run(backfill(schema=args.schema, org_name=args.org_name,
            operator_email=args.operator_email, as_of=args.as_of, apply=args.apply))
    except Exception as exc:
        # 不把连接串、SQL参数及个人数据输出到运维终端。
        message = exc.message if isinstance(exc, AppException) else '执行未完整完成；请先重新预览确认现状，再检查数据库结构、租户开通与账号授权'
        raise SystemExit(message) from None
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
