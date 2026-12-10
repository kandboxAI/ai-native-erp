"""普通成员通过底座授权界面分配权限；不按学校角色名自动授予权限。"""
async def setup_tenant(session, ctx):
    del session, ctx
