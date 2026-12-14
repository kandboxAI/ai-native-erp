"""教材档案 API；旧教材库存端点已退役，返回 410 并指向统一仓储流程。"""

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import Response

from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import paginated_response, success_response

from .catalog_materials import (
    PERM_APPROVE,
    PERM_EXPORT,
    PERM_ISSUE,
    PERM_MANAGE,
    PERM_REQUEST,
    PERM_VIEW,
)
from .materials_schemas import (
    InboundCreatePayload,
    MaterialSavePayload,
    MaterialTogglePayload,
    RequisitionCreatePayload,
    RequisitionReviewPayload,
)
from .materials_service import service

router = APIRouter(prefix="/materials", tags=["education:materials"])

READ = require_permissions([PERM_VIEW])
WRITE_MANAGE = require_permissions([PERM_MANAGE])
WRITE_REQUEST = require_permissions([PERM_REQUEST])
WRITE_REVIEW = require_any_permissions([PERM_APPROVE, PERM_ISSUE])
READ_AVAILABLE = require_any_permissions([PERM_VIEW, PERM_REQUEST])
EXPORT = require_permissions([PERM_EXPORT])


@router.get("/options")
async def options(user: AuthenticatedUser = Depends(READ)) -> dict[str, Any]:
    return success_response(await service.options(user))


@router.get("/summary")
async def summary(user: AuthenticatedUser = Depends(READ)) -> dict[str, Any]:
    return success_response(await service.summary(user))


@router.get("/items")
async def items(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    keyword: str | None = Query(default=None, max_length=128),
    category: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None, max_length=16),
    stock_state: str | None = Query(default=None, max_length=16, description="low 低库存 / out 缺货"),
    user: AuthenticatedUser = Depends(READ),
) -> dict[str, Any]:
    return paginated_response(
        **await service.items(
            user,
            {
                "page": page,
                "page_size": page_size,
                "keyword": keyword,
                "category": category,
                "status": status,
                "stock_state": stock_state,
            },
        )
    )


@router.post("/items/save")
async def save_item(
    payload: MaterialSavePayload = Body(...),
    user: AuthenticatedUser = Depends(WRITE_MANAGE),
) -> dict[str, Any]:
    return success_response(await service.save_material(payload, user))


@router.post("/items/toggle")
async def toggle_item(
    payload: MaterialTogglePayload = Body(...),
    user: AuthenticatedUser = Depends(WRITE_MANAGE),
) -> dict[str, Any]:
    result = await service.toggle_material(payload, user)
    message = result.pop("message", "成功")
    return success_response(result, message=message)


@router.get("/available")
async def available(
    keyword: str | None = Query(default=None, max_length=128),
    user: AuthenticatedUser = Depends(READ_AVAILABLE),
) -> dict[str, Any]:
    return success_response(await service.available(user, keyword))


@router.get("/inbounds")
async def inbounds(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    keyword: str | None = Query(default=None, max_length=128),
    date_from: str | None = Query(default=None, max_length=32),
    date_to: str | None = Query(default=None, max_length=32),
    user: AuthenticatedUser = Depends(READ),
) -> dict[str, Any]:
    return paginated_response(
        **await service.inbounds(
            user,
            {
                "page": page,
                "page_size": page_size,
                "keyword": keyword,
                "date_from": date_from,
                "date_to": date_to,
            },
        )
    )


@router.post("/inbounds/create")
async def create_inbound(
    payload: InboundCreatePayload = Body(...),
    user: AuthenticatedUser = Depends(WRITE_MANAGE),
) -> dict[str, Any]:
    result = await service.create_inbound(payload, user)
    message = result.pop("message", "入库成功")
    return success_response(result, message=message)


@router.get("/requests/mine")
async def my_requests(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None, max_length=32),
    user: AuthenticatedUser = Depends(WRITE_REQUEST),
) -> dict[str, Any]:
    return paginated_response(
        **await service.requests(
            user,
            {"page": page, "page_size": page_size, "keyword": keyword, "status": status},
            mine=True,
        )
    )


@router.post("/requests/create")
async def create_request(
    payload: RequisitionCreatePayload = Body(...),
    user: AuthenticatedUser = Depends(WRITE_REQUEST),
) -> dict[str, Any]:
    result = await service.create_request(payload, user)
    message = result.pop("message", "领用申请已提交")
    return success_response(result, message=message)


@router.get("/requests")
async def requests(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None, max_length=32),
    user: AuthenticatedUser = Depends(READ),
) -> dict[str, Any]:
    return paginated_response(
        **await service.requests(
            user,
            {"page": page, "page_size": page_size, "keyword": keyword, "status": status},
            mine=False,
        )
    )


@router.post("/requests/review")
async def review_request(
    payload: RequisitionReviewPayload = Body(...),
    user: AuthenticatedUser = Depends(WRITE_REVIEW),
) -> dict[str, Any]:
    result = await service.review_request(payload, user)
    message = result.pop("message", "成功")
    return success_response(result, message=message)


@router.get("/movements")
async def movements(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    keyword: str | None = Query(default=None, max_length=128),
    material_id: str | None = Query(default=None, max_length=64),
    type: str | None = Query(default=None, max_length=16, description="inbound 入库 / outbound 领用出库"),
    date_from: str | None = Query(default=None, max_length=32),
    date_to: str | None = Query(default=None, max_length=32),
    user: AuthenticatedUser = Depends(READ),
) -> dict[str, Any]:
    return paginated_response(
        **await service.movements(
            user,
            {
                "page": page,
                "page_size": page_size,
                "keyword": keyword,
                "material_id": material_id,
                "type": type,
                "date_from": date_from,
                "date_to": date_to,
            },
        )
    )


@router.get("/export")
async def export(
    kind: str = Query(default="items", pattern="^(items|requests|movements|inbounds)$"),
    user: AuthenticatedUser = Depends(EXPORT),
) -> Response:
    filename, content = await service.export(user, kind)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )
