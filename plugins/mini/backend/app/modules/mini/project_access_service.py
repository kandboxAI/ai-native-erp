"""任务和项目资料共用的项目数据范围校验。"""
from app.core.exceptions import AppException
from . import project_task_repository as repo


async def require_project(session, scope, project_id, *, lock=False):
    project = await repo.project(session, scope, project_id, lock=lock)
    if project is None:
        raise AppException(message="项目不存在或不在当前授权数据范围内", status_code=404)
    return project
