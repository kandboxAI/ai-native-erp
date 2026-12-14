"""转写编排：显式提交、幂等刷新；服务商继续异步执行，应用重启不丢任务编号。"""
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.file.service import service as files
from types import SimpleNamespace
from . import recording_repository as repository
from .speech import FunAsrClient


async def refresh_result(session, row, user, client):
    try:
        segments = await client.fetch(row.provider_task_no)
        if segments is not None:
            await repository.save_result(session, row, segments, user)
        else:
            row.error_message = ""
            repository.touch(session, row, user)
    except AppException as exc:
        row.error_message = exc.message
        if exc.status_code == 422:
            row.status_code = "failed"
        repository.touch(session, row, user)


async def collect_results():
    """框架在已启用插件的每个租户上下文中调用；无需依赖客户端保持在线。"""
    client = FunAsrClient()
    if not client.settings.configured:
        return
    async with get_session_context() as session:
        ids = await repository.pending_ids(session)
    for recording_id in ids:
        async with get_session_context() as session:
            row = await repository.pending_for_update(session, recording_id)
            if row is None or not row.provider_task_no:
                continue
            # 后台更新归属于任务提交人，不创建额外账号或绕过用户接口。
            await refresh_result(session, row, SimpleNamespace(user_id=row.updated_by), client)
            await session.commit()


async def transcribe(log_id, recording_id, user, *, refresh=False):
    client = FunAsrClient()
    # 在占用数据库锁或修改状态前检查配置；未配置不影响录音保存。
    client.headers()
    async with get_session_context() as session:
        row = await repository.require_recording(session, log_id, recording_id, user, "class_log:update", lock=True)
        if row.status_code == "succeeded":
            return await repository.item(session, row)
        if refresh:
            if not row.provider_task_no or row.status_code != "processing":
                return await repository.item(session, row)
            await refresh_result(session, row, user, client)
        elif row.status_code != "processing":
            url = await files.processing_url(session, row.file_id, org_id=row.org_id,
                scene_code=repository.SCENE, business_type_code=repository.BUSINESS_TYPE, business_id=row.id)
            row.provider_task_no = await client.submit(url)
            row.status_code, row.error_message = "processing", ""
            repository.touch(session, row, user)
        await session.flush()
        result = await repository.item(session, row)
        await session.commit()
        return result
