from app.framework.jobs import PeriodicJob
from .todo_service import synchronize

JOBS = [PeriodicJob('holiday_homework.student_daily', 60, synchronize)]
