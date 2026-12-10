"""主数据字段变更查询；沿用对象查询权限及当前数据范围，不包含审批。"""
from datetime import datetime
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import get_current_user
from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.core.response import success_response
from app.framework.db.session import get_session_context
from app.modules.operation_log.service import query_entity_changes
from .master_data_repository import MASTER_DATA
from .insurance_policy_service import ROSTER_CHANGE_KEY
from .service import service

router = APIRouter(prefix='/master-data', tags=['education-master-data'])


@router.get('/changes')
async def changes(entity: str, record_id: UUID | None = None, actor: str | None = Query(None, max_length=128),
                  start: datetime | None = None, end: datetime | None = None,
                  page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                  current_user=Depends(get_current_user)):
    roster_history = entity == ROSTER_CHANGE_KEY
    if entity not in MASTER_DATA and not roster_history:
        raise AppException('此类资料暂不支持变更记录查询', status_code=422)
    if roster_history and record_id is None:
        raise AppException('请选择要查询参保导入记录的学生', status_code=422)
    spec = service.spec('student' if roster_history else entity)
    permission = service.require(current_user, spec, 'list')
    if any(value and value.tzinfo is None for value in (start, end)):
        raise AppException('请选择包含时区的变更时间', status_code=422)
    if start and end and start > end:
        raise AppException('开始时间不能晚于结束时间', status_code=422)
    async with get_session_context() as session:
        data = await query_entity_changes(session, module_code='education', entity_key=entity,
            user=current_user, permission=permission,
            target_table=spec.repository.table_model,
            scope=scoped_conditions(spec.repository.table_model, current_user, permission, include_deleted=not roster_history),
            item_id=record_id, actor=actor, start=start, end=end, page=page, page_size=page_size,
            include_removed=not roster_history)
    return success_response(data)
