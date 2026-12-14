"""独立演示台账 HTTP 接口。"""
from fastapi import APIRouter, Depends
from app.auth.dependencies import require_permissions, require_any_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.modules.operation_log.policy import SensitiveAuditRule, register_sensitive_rule
from . import service
from .dashboard_service import dashboard
from .schemas import ListQuery, SaveRequest, DeleteRequest

router = APIRouter(prefix='/api/finance_demo', tags=['finance_demo'])
register_sensitive_rule(SensitiveAuditRule(
    f'{router.prefix}/delete', frozenset({'POST'}), 'finance_demo', 'finance_demo', '财务演示台账', action_code='delete',
))

@router.post('/list')
async def list_rows(payload:ListQuery, user:AuthenticatedUser=Depends(require_permissions(['finance_demo:list']))):
    return success_response(await service.list_rows(payload,user))

@router.post('/save')
async def save(payload:SaveRequest, user:AuthenticatedUser=Depends(require_any_permissions(['finance_demo:create','finance_demo:update']))):
    return success_response(await service.save(payload,user))

@router.post('/delete', summary='删除财务演示台账记录')
async def remove(payload:DeleteRequest, user:AuthenticatedUser=Depends(require_permissions(['finance_demo:delete']))):
    return success_response(await service.remove(payload,user))

@router.post('/export')
async def export(payload:ListQuery, user:AuthenticatedUser=Depends(require_permissions(['finance_demo:list','finance_demo:export']))):
    return success_response(await service.list_rows(payload,user,export=True))

@router.get('/options')
async def options(entity:str, user:AuthenticatedUser=Depends(require_permissions(['finance_demo:list']))):
    return success_response(await service.options(entity,user))

@router.get('/dashboard')
async def dashboard_summary(user:AuthenticatedUser=Depends(require_permissions(['finance_demo:list']))):
    return success_response(await dashboard(user))
