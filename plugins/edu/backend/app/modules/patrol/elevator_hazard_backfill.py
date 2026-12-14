"""按日期补齐历史电梯巡查异常对应的隐患；默认只读预览，由运维人员显式执行。"""
import argparse
import asyncio
from datetime import date
import json
from uuid import UUID

from sqlalchemy.engine import make_url

from app.auth.plugin_repository import repository as tenants
from app.auth.repository import repository as auth
from app.auth.service import build_authenticated_user, resolve_login_identity
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context, startup_sqlmodel_database, shutdown_sqlmodel_database
from app.framework.db.tenant import use_tenant_schema, validate_tenant_schema
from app.framework.tenant_plugins import _tenant_operation

from .elevator_cycle_service import backfill_hazards


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", required=True, type=validate_tenant_schema)
    parser.add_argument("--database", required=True, help="须与 backend/.env 当前数据库名一致")
    parser.add_argument("--operator-login", required=True, help="本租户具有巡查查询及隐患登记授权的现有登录账号")
    parser.add_argument("--date-from", required=True, type=date.fromisoformat)
    parser.add_argument("--date-to", required=True, type=date.fromisoformat)
    parser.add_argument("--elevator-id", type=UUID, help="可选，仅补齐指定电梯")
    parser.add_argument("--inspection-type", choices=("all", "daily", "weekly", "monthly"), default="all")
    parser.add_argument("--apply", action="store_true", help="实际补生成；未提供时只读预览")
    parser.add_argument("--yes", action="store_true", help="已核对目标并确认本次补生成")
    args = parser.parse_args(argv)
    if args.date_to < args.date_from:
        parser.error("结束日期不能早于开始日期")
    if args.apply != args.yes:
        parser.error("写入须同时提供 --apply --yes；请先运行不带这两个参数的预览")
    return args


async def execute(args):
    await startup_sqlmodel_database()
    try:
        email, mobile = resolve_login_identity(args.operator_login)
        async with get_session_context() as session:
            tenant = await tenants.get_tenant_by_schema(session, args.schema)
            account = await auth.find_auth_user_by_login(session, email=email, mobile=mobile)
            if tenant is None or not tenant.is_active or account is None or not account.is_active:
                raise AppException("目标租户或操作账号无效，请核对 schema 与登录账号")
            tenant_id, auth_id = tenant.id, account.id
        # 复用认证服务核验真实成员关系、插件开通、账号状态及授权，不创建或提升权限。
        actor = await build_authenticated_user({"sub": str(auth_id), "tenant_id": str(tenant_id)})
        if actor.tenant_schema != args.schema:
            raise AppException("操作账号租户与目标 schema 不一致", status_code=403)
        kinds = ("daily", "weekly", "monthly") if args.inspection_type == "all" else (args.inspection_type,)
        with use_tenant_schema(args.schema):
            async with _tenant_operation(tenant_id):
                async with get_session_context() as session:
                    return await backfill_hazards(session, actor, args.date_from, args.date_to,
                        elevator_id=args.elevator_id, kinds=kinds, apply=args.apply)
    finally:
        await shutdown_sqlmodel_database()


def main(argv=None):
    args = parse_args(argv)
    target = make_url(get_settings().database_url)
    if target.database != args.database:
        raise SystemExit("数据库名与当前配置不一致，已停止，未补生成隐患")
    # 仅展示目标定位与汇总，不打印连接串、口令、操作账号、人员姓名或异常描述。
    print(json.dumps({"host": target.host, "port": target.port, "database": target.database,
        "schema": args.schema, "date_from": args.date_from.isoformat(), "date_to": args.date_to.isoformat(),
        "apply": args.apply}, ensure_ascii=False))
    try:
        result = asyncio.run(execute(args))
    except Exception as exc:
        message = exc.message if isinstance(exc, AppException) else "补生成未完成，请检查数据库结构、租户开通和账号授权，再重新预览"
        raise SystemExit(message) from None
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
