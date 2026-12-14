"""迎检资料开通：权限由插件目录统一登记，通过角色管理显式分配。"""


async def setup_tenant(session, ctx) -> None:
    # 不依据角色编号自动授予业务权限。
    del session, ctx
