from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import get_current_user,require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response
from .schemas import Generate,Update,PerformanceQuery,RuleSave,RuleCategory
from .service import service
router=APIRouter(prefix="/api/homeroom_performance",tags=["homeroom_performance"])

@router.get("/options")
async def options(action:Literal["list","generate","rules"]="list",user:AuthenticatedUser=Depends(get_current_user)):
    if "homeroom_performance:"+action not in user.permissions:raise AppException("无权访问绩效考核选项",403)
    return success_response(await service.options(user,action))

@router.get("/rules")
async def rules(org_id:UUID,category_code:RuleCategory="full_time_first",action:Literal["list","rules"]="list",user:AuthenticatedUser=Depends(get_current_user)):
    if "homeroom_performance:"+action not in user.permissions:raise AppException("无权查看绩效考核准则",403)
    return success_response(await service.rules(user,org_id,action,category_code))

@router.put("/rules")
async def save_rules(body:RuleSave,user:AuthenticatedUser=Depends(require_permissions(["homeroom_performance:rules"]))):
    return success_response(await service.save_rules(user,body))

@router.post("/generate")
async def generate(body:Generate,user:AuthenticatedUser=Depends(require_permissions(["homeroom_performance:generate"]))):
    return success_response(await service.generate(user,body))

@router.get("")
async def listing(params:PerformanceQuery=Query(),user:AuthenticatedUser=Depends(require_permissions(["homeroom_performance:list"]))):
    return success_response(await service.listing(user,params))

@router.get("/{record_id}")
async def detail(record_id:UUID,user:AuthenticatedUser=Depends(require_permissions(["homeroom_performance:detail"]))):
    return success_response(await service.detail(user,record_id))

@router.put("/{record_id}")
async def update(record_id:UUID,body:Update,user:AuthenticatedUser=Depends(require_permissions(["homeroom_performance:update"]))):
    return success_response(await service.update(user,record_id,body))
