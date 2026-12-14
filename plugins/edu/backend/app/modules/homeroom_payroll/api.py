from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response
from .schemas import Generate, PayrollQuery, RuleSave, PayrollUpdate, Recalculate
from .service import service
from app.modules.homeroom_performance.schemas import RuleCategory
router=APIRouter(prefix="/api/homeroom_payroll",tags=["homeroom_payroll"])

def action_permission(user,action):
    if "homeroom_payroll:"+action not in user.permissions:raise AppException("无权操作班主任工资核算",403)

@router.get("/options")
async def options(action:Literal["list","generate","rules"]="list",user:AuthenticatedUser=Depends(get_current_user)):
    action_permission(user,action)
    return success_response(await service.options(user,action))

@router.get("/rules")
async def rules(org_id:UUID,category_code:RuleCategory="full_time_first",action:Literal["list","rules"]="list",user:AuthenticatedUser=Depends(get_current_user)):
    action_permission(user,action)
    return success_response(await service.rules(user,org_id,action,category_code))

@router.put("/rules")
async def save_rules(body:RuleSave,user:AuthenticatedUser=Depends(require_permissions(["homeroom_payroll:rules"]))):
    return success_response(await service.save_rules(user,body))

@router.post("/generate")
async def generate(body:Generate,user:AuthenticatedUser=Depends(require_permissions(["homeroom_payroll:generate"]))):
    return success_response(await service.generate(user,body))

@router.get("")
async def listing(params:PayrollQuery=Query(),user:AuthenticatedUser=Depends(require_permissions(["homeroom_payroll:list"]))):
    return success_response(await service.listing(user,params))

@router.get("/{record_id}")
async def detail(record_id:UUID,user:AuthenticatedUser=Depends(require_permissions(["homeroom_payroll:detail"]))):
    return success_response(await service.detail(user,record_id))

@router.put("/{record_id}")
async def update(record_id:UUID,body:PayrollUpdate,user:AuthenticatedUser=Depends(require_permissions(["homeroom_payroll:update"]))):
    return success_response(await service.write(user,record_id,body,"update"))

@router.post("/{record_id}/recalculate")
async def recalculate(record_id:UUID,body:Recalculate,user:AuthenticatedUser=Depends(require_permissions(["homeroom_payroll:recalculate"]))):
    return success_response(await service.write(user,record_id,body,"recalculate"))
