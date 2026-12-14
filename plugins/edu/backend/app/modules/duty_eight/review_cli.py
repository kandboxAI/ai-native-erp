"""手动生成当天的履职待办；在 backend 目录使用 python -m 执行。"""

import argparse
import asyncio

from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.framework.datetime_local import local_now
from app.framework.db.session import (
    get_session_context, shutdown_sqlmodel_database, startup_sqlmodel_database,
)
from app.framework.db.tenant import use_tenant_schema, validate_tenant_schema
from app.framework.tenant_plugins import is_plugin_enabled_for_schema

from . import review_repository, review_service


async def execute(schema, day):
    await startup_sqlmodel_database()
    try:
        if not await is_plugin_enabled_for_schema(schema, "edu"):
            raise RuntimeError("目标租户不存在、已停用或未启用 EDU")
        with use_tenant_schema(schema):
            async with get_session_context() as session:
                if not await review_repository.ready(session):
                    raise RuntimeError("履职核对表尚未完成迁移，请先升级目标租户")
            result = await review_service.run_review(day=day)
            print(f"检查日期：{result['check_date']}；本轮处理组织 {result['processed_org_count']} 个，"
                  f"已检查跳过 {result['skipped_org_count']} 个，新建待办 {result['created_task_count']} 条，"
                  f"新建汇总提醒 {result['created_reminder_count']} 条。")
            print("同日已有成功批次时不会重复执行；待办在“一天八到”及小程序统一待办查看。")
    finally:
        await shutdown_sqlmodel_database()


def main(argv=None):
    parser = argparse.ArgumentParser(description="立即生成今天的班主任履职待办；保留批次去重")
    parser.add_argument("--schema", required=True, type=validate_tenant_schema, help="目标租户 schema")
    args = parser.parse_args(argv)
    day = local_now().date()
    connection = make_url(get_settings().database_url)
    # 仅显示目标定位信息，不显示账号、密码或连接串。
    print(f"目标：{connection.host}:{connection.port or 5432}/{connection.database}；租户：{args.schema}；检查日期：{day}")
    if input("将实际生成待办，确认目标无误请输入 yes：").strip().lower() != "yes":
        print("已取消，未连接数据库。")
        return 0
    try:
        asyncio.run(execute(args.schema, day))
    except RuntimeError as error:
        print(str(error))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
