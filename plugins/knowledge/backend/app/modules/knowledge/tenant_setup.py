"""复用能力包开通流程；数据库由独立 Alembic 分支负责。"""

from app.core.exceptions import AppException

from .repository import missing_knowledge_tables, require_access_schema


async def setup_tenant(session, ctx):
    if await missing_knowledge_tables(session):
        raise AppException("知识库表尚未准备完成，请生成并执行 knowledge 分支迁移后重新开通", status_code=409)
    await require_access_schema(session)
