"""按租户处理已审核版本的发布；只使用持久化任务，不依赖请求存活。"""
from app.framework.jobs import PeriodicJob
from .publication import run_image_recovery, run_pending

JOBS = [
    PeriodicJob("knowledge.publish", 20, run_pending),
    PeriodicJob("knowledge.publish.recover_images", 60, run_image_recovery),
]
