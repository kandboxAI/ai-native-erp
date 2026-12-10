"""班务日志转写收集。"""
from app.framework.jobs import PeriodicJob
from .recording_service import collect_results
from .monthly_interview_service import schedule_monthly_interviews

JOBS = [
    PeriodicJob("class_log.transcription.collect", 30, collect_results),
    PeriodicJob("class_log.monthly_interview", 3600, schedule_monthly_interviews),
]
