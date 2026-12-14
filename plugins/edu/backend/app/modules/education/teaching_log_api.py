from datetime import date
from uuid import UUID
from fastapi import APIRouter,Depends,Query
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.framework.datetime_local import local_now
from .teaching_log_schemas import TeachingLogCreate,TeachingLogUpdate
from .teaching_log_service import service
router=APIRouter(prefix='/teaching-logs')
@router.get('/options')
async def options(user:AuthenticatedUser=Depends(require_permissions(['teaching_log:write']))):
    return success_response(await service.options(user))
@router.get('/lessons')
async def lessons(day:date|None=None,teacher_id:UUID|None=None,user:AuthenticatedUser=Depends(require_permissions(['teaching_log:write']))):
    return success_response(await service.lessons(user,day or local_now().date(),teacher_id))
@router.get('')
async def logs(page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),day:date|None=None,keyword:str=Query('',max_length=100),user:AuthenticatedUser=Depends(require_permissions(['teaching_log:view']))):
    return success_response(await service.list(user,page,page_size,day,keyword))
@router.post('')
async def create(payload:TeachingLogCreate,user:AuthenticatedUser=Depends(require_permissions(['teaching_log:write']))):
    return success_response(await service.create(user,payload))
@router.get('/{id}')
async def detail(id:UUID,user:AuthenticatedUser=Depends(require_permissions(['teaching_log:view']))):
    return success_response(await service.detail(user,id))
@router.put('/{id}')
async def update(id:UUID,payload:TeachingLogUpdate,user:AuthenticatedUser=Depends(require_permissions(['teaching_log:write']))):
    return success_response(await service.update(user,id,payload))
