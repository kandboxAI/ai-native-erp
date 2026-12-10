"""每分钟清理逾期事项；北京时间 02:00 后生成当天事项，批次表保证不重复。"""

from app.framework.jobs import PeriodicJob
from .review_service import run_review

JOBS = [PeriodicJob("duty_eight.review.nightly", 60, run_review)]
