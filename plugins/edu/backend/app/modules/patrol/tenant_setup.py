"""仅开通模块必需配置；不按角色名授权，不创建示例食材、菜谱或学校数据。"""
async def setup_tenant(session, ctx):
    del session, ctx
