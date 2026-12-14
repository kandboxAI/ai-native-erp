"""仅开通模块必需配置；不按角色名授权，不创建示例食材、菜谱或学校数据。"""
from app.modules.system_setting.service import service

from .ingredient_analysis import SETTING_KEY
from .schemas import IngredientAnalysisSettings


async def setup_tenant(session, ctx):
    await service.ensure_json_default(
        session, key=SETTING_KEY, name="食材营养自动建档",
        value=IngredientAnalysisSettings().model_dump(mode="json"),
        actor_id=ctx.admin_user_id,
    )
