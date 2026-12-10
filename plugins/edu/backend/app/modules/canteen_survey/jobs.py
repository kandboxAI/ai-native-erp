"""按租户执行每日三餐口味调研，复用框架的插件启用检查与租户上下文。"""

from app.framework.jobs import PeriodicJob

from .service import service

JOBS = [PeriodicJob("canteen_survey.daily_meals", 60, service.synchronize_daily_surveys)]
