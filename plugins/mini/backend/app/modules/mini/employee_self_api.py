"""员工自助浏览器接口：挂在管理端 /api/mini/employee，共用管理端 JWT。"""
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.core.response import success_response
from app.core.security import bearer_scheme, extract_token
from app.framework.db.session import get_session_context

from . import employee_mcp_service as service
from . import software_claim_service as software_claims
from .employee_mcp_auth import normal_employee, issue_token
from .employee_mcp_config import mcp_url, pairing_verification_url
from .employee_mcp_schemas import (
    ChangePasswordBody,
    CompleteBody,
    PrepareBody,
    RequestBody,
    SoftwareClaimPrepareBody,
    TicketBody,
)
from . import employee_mcp_pairing as pairing

router = APIRouter(prefix="/employee", tags=["经营-员工自助"])


class PairingCode(BaseModel):
    browser_code: str = Field(min_length=20, max_length=100)


@router.get("/connection")
async def connection_info():
    """公开连接元数据，不包含凭证或任何员工数据。"""
    from app.framework.product_branding import product_branding

    return success_response({
        "name": product_branding()["title"] + "员工报销",
        "transport": "Streamable HTTP",
        "mcp_url": mcp_url(),
        "auth_type": "Bearer",
        "header_name": "Authorization",
    })


@router.post("/token")
async def token(user=Depends(normal_employee), credentials=Depends(bearer_scheme)):
    async with get_session_context() as session:
        await service.identity(session, user)
    return success_response({**issue_token(user, extract_token(credentials)), "mcp_url": mcp_url()})


@router.get("/requests/{request_id}")
async def detail(request_id: UUID, user=Depends(normal_employee)):
    return success_response(await service.detail(user, request_id))


@router.get("/requests")
async def recent_requests(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user=Depends(normal_employee),
):
    return success_response(await service.recent_requests(user, page=page, page_size=page_size))


@router.get("/reimbursements/{reimbursement_id}")
async def reimbursement_detail(reimbursement_id: UUID, user=Depends(normal_employee)):
    return success_response(await service.reimbursement_detail(user, reimbursement_id))


@router.post("/prepare")
async def prepare_request(body: PrepareBody, user=Depends(normal_employee)):
    return success_response(await service.prepare(user, body, source="manual"))


@router.post("/revise")
async def revise_request(body: RequestBody, user=Depends(normal_employee)):
    return success_response(await service.revise_manual(user, body.request_id))


@router.post("/submit")
async def submit_request(body: RequestBody, user=Depends(normal_employee)):
    return success_response(await service.submit(user, body.request_id))


@router.post("/upload-tickets")
async def tickets(body: TicketBody, user=Depends(normal_employee)):
    return success_response({"tickets": await service.upload_tickets(user, body.request_id, body.files)})


@router.post("/complete-upload")
async def complete(body: CompleteBody, user=Depends(normal_employee)):
    return success_response(await service.complete_upload(user, body.request_id, body.file_id))


@router.post("/approve")
async def approve(body: RequestBody, user=Depends(normal_employee)):
    return success_response(await service.approve(user, body.request_id))


@router.get("/software-claims")
async def software_claim_list(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user=Depends(normal_employee),
):
    return success_response(await software_claims.recent_claims(user, page=page, page_size=page_size))


@router.get("/software-claims/{claim_id}")
async def software_claim_detail(claim_id: UUID, user=Depends(normal_employee)):
    return success_response(await software_claims.detail(user, claim_id))


@router.post("/software-claims/approve")
async def software_claim_approve(body: RequestBody, user=Depends(normal_employee)):
    return success_response(await software_claims.approve(user, body.request_id))


@router.post("/software-claims/prepare")
async def software_claim_prepare(body: SoftwareClaimPrepareBody, user=Depends(normal_employee)):
    return success_response(await software_claims.prepare(user, body))


@router.post("/software-claims/upload-tickets")
async def software_claim_upload_tickets(body: TicketBody, user=Depends(normal_employee)):
    return success_response({"tickets": await software_claims.upload_tickets(user, body.request_id, body.files)})


@router.post("/software-claims/complete-upload")
async def software_claim_complete_upload(body: CompleteBody, user=Depends(normal_employee)):
    return success_response(await software_claims.complete_upload(user, body.request_id, body.file_id))


@router.post("/change-password")
async def change_password(body: ChangePasswordBody, user=Depends(normal_employee)):
    return success_response(await service.change_password(user, body))


@router.post("/pair")
async def pair_approve(body: PairingCode, user=Depends(normal_employee), credentials=Depends(bearer_scheme)):
    async with get_session_context() as session:
        await service.identity(session, user)
    await pairing.approve(body.browser_code, issue_token(user, extract_token(credentials)))
    return success_response({"authorized": True, "verification_hint": pairing_verification_url(body.browser_code)})
