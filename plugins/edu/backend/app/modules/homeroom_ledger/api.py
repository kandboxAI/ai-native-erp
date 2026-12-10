from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import get_current_user, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response
from .schemas import RecordSave, RecordQuery
from .service import service

router=APIRouter(prefix="/api/homeroom_ledger",tags=["homeroom_ledger"])
# 手机与 PC 共用业务规则和独立权限；手机接口另校验实际学生科部门。
def register_routes(mobile: bool):
    prefix="/mobile" if mobile else ""
    @router.get(prefix+"/options", name="ledger_mobile_options" if mobile else "ledger_options")
    async def options(action:Literal["list","create","update"]="list",user:AuthenticatedUser=Depends(get_current_user)):
        if "homeroom_ledger:"+action not in user.permissions: raise AppException("无权访问督察记录选项",403)
        return success_response(await service.options(user,action,mobile))
    @router.get(prefix, name="ledger_mobile_list" if mobile else "ledger_list")
    async def listing(params:RecordQuery=Query(),user:AuthenticatedUser=Depends(require_permissions(["homeroom_ledger:list"]))):
        return success_response(await service.listing(user,params,mobile))
    @router.post(prefix, name="ledger_mobile_create" if mobile else "ledger_create")
    async def create(body:RecordSave,user:AuthenticatedUser=Depends(require_permissions(["homeroom_ledger:create"]))):
        return success_response(await service.save(user,body,mobile=mobile))
    @router.get(prefix+"/{record_id}", name="ledger_mobile_detail" if mobile else "ledger_detail")
    async def detail(record_id:UUID,user:AuthenticatedUser=Depends(require_permissions(["homeroom_ledger:detail"]))):
        return success_response(await service.detail(user,record_id,mobile))
    @router.put(prefix+"/{record_id}", name="ledger_mobile_update" if mobile else "ledger_update")
    async def update(record_id:UUID,body:RecordSave,user:AuthenticatedUser=Depends(require_permissions(["homeroom_ledger:update"]))):
        return success_response(await service.save(user,body,record_id,mobile))
    @router.delete(prefix+"/{record_id}", name="ledger_mobile_delete" if mobile else "ledger_delete")
    async def delete(record_id:UUID,expected_version:int=Query(ge=1),user:AuthenticatedUser=Depends(require_permissions(["homeroom_ledger:delete"]))):
        return success_response(await service.delete(user,record_id,expected_version,mobile))

# 固定手机路径先于 PC UUID 路径注册，避免 /mobile 被当作记录ID。
register_routes(True)
register_routes(False)
