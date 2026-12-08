"""可信教务菜单维护的 L1 引用契约；不读取人员或业务记录，不直接写底座表。"""
from sqlalchemy import select
from app.modules.menu.models import SysMenu


async def navigation_rows(session, keys):
    return list((await session.execute(select(SysMenu).where(
        SysMenu.menu_key.in_(keys), SysMenu.deleted_at.is_(None)
    ).order_by(SysMenu.sort_no, SysMenu.created_at))).scalars().all())
