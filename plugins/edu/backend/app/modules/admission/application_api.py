from datetime import datetime
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response, paginated_response
from .application_schemas import ApplicationBody, ApplicationCreateBody, ApplicationQuery, CampaignBody, CampaignQuery, FeePackageQuery
from .application_service import call

router = APIRouter(tags=["招生申请与招生简章"])


@router.get("/api/admission_application/list")
async def applications(params: ApplicationQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["admission_application:list"]))):
    return paginated_response(**await call("list_applications", params, user))


@router.get("/api/admission_application/options")
async def application_options(user: AuthenticatedUser = Depends(require_permissions(["admission_application:list"]))):
    return success_response(await call("options", user, "admission_application:list"))


@router.get("/api/admission_application/fee-package")
async def application_fee_package(
    params: FeePackageQuery = Depends(),
    user: AuthenticatedUser = Depends(require_permissions(["admission_application:create"])),
):
    from app.core.exceptions import AppException
    raise AppException("招生申请不再生成缴费包，请由财务导入意向学期学费账单", 409)


@router.get("/api/admission_application/detail/{ident}")
async def application_detail(ident: UUID, user: AuthenticatedUser = Depends(require_permissions(["admission_application:detail"]))):
    return success_response(await call("application_detail", ident, user))


@router.post("/api/admission_application/create")
async def create_application(body: ApplicationCreateBody, user: AuthenticatedUser = Depends(require_permissions(["admission_application:create"]))):
    return success_response(await call("save_application", None, body, user, write=True))


@router.put("/api/admission_application/update/{ident}")
async def update_application(ident: UUID, body: ApplicationBody, user: AuthenticatedUser = Depends(require_permissions(["admission_application:update"]))):
    return success_response(await call("save_application", ident, body, user, write=True))


@router.delete("/api/admission_application/delete/{ident}")
async def cancel_application(ident: UUID, expected_updated_at: datetime = Query(...), user: AuthenticatedUser = Depends(require_permissions(["admission_application:delete"]))):
    return success_response(await call("cancel_application", ident, expected_updated_at, user, write=True))


@router.get("/api/admission_campaign/list")
async def campaigns(params: CampaignQuery = Depends(), user: AuthenticatedUser = Depends(require_permissions(["admission_campaign:list"]))):
    return paginated_response(**await call("list_campaigns", params, user))


@router.get("/api/admission_campaign/options")
async def campaign_options(user: AuthenticatedUser = Depends(require_permissions(["admission_campaign:list"]))):
    return success_response(await call("options", user, "admission_campaign:list"))


@router.get("/api/admission_campaign/detail/{ident}")
async def campaign_detail(ident: UUID, user: AuthenticatedUser = Depends(require_permissions(["admission_campaign:detail"]))):
    return success_response(await call("campaign_detail", ident, user))


@router.post("/api/admission_campaign/create")
async def create_campaign(body: CampaignBody, user: AuthenticatedUser = Depends(require_permissions(["admission_campaign:create"]))):
    return success_response(await call("save_campaign", None, body, user, write=True))


@router.put("/api/admission_campaign/update/{ident}")
async def update_campaign(ident: UUID, body: CampaignBody, user: AuthenticatedUser = Depends(require_permissions(["admission_campaign:update"]))):
    return success_response(await call("save_campaign", ident, body, user, write=True))


@router.delete("/api/admission_campaign/delete/{ident}")
async def delete_campaign(ident: UUID, expected_updated_at: datetime = Query(...), user: AuthenticatedUser = Depends(require_permissions(["admission_campaign:delete"]))):
    return success_response(await call("delete_campaign", ident, expected_updated_at, user, write=True))


# 证件只允许在授权申请内录入，操作日志仅记录对象和动作，不保留请求正文。
from app.modules.operation_log.policy import SensitiveAuditRule, register_sensitive_rule
for _route in router.routes:
    if _route.path.startswith("/api/admission_application/"):
        register_sensitive_rule(SensitiveAuditRule(_route.path, frozenset(_route.methods),
            "admission", "admission_application", "招生申请、证件与家长资料", id_keys=("ident", "id")))
