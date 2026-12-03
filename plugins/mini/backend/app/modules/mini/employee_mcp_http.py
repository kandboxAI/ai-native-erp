"""员工 MCP Streamable HTTP 与设备配对；挂在主后端根路径，无独立进程。"""
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app.core.rate_limit import enforce_fixed_window_rate_limit

from . import employee_mcp_protocol as protocol
from .employee_mcp_auth import mcp_user
from .employee_mcp_config import config, pairing_verification_url
from . import employee_mcp_pairing as pairing
from . import software_claim_files as _software_claim_files  # noqa: F401  # 注册附件场景
from . import reimbursement_files as _reimbursement_files  # noqa: F401

router = APIRouter(tags=["经营-员工MCP"])


class DeviceCode(BaseModel):
    device_code: str = Field(min_length=20, max_length=100)


def _assert_mcp_surface(request: Request) -> None:
    """仅约束 MCP/配对入口：允许无 Origin 的客户端，Host 须与 public_url 一致。"""
    origin = request.headers.get("origin")
    allowed = {None, "", config.public_url}
    if origin not in allowed:
        raise HTTPException(status_code=403, detail="来源不允许")
    host = request.headers.get("host")
    expected = urlsplit(config.public_url).netloc
    if host != expected and not (
        expected in {"127.0.0.1:8020", "localhost:8020"}
        and host in {"127.0.0.1:8020", "localhost:8020", "127.0.0.1", "localhost"}
    ):
        # 本机直连调试时端口可能由 uvicorn 决定；公网必须严格匹配。
        if urlsplit(config.public_url).hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise HTTPException(status_code=403, detail="访问域名与配置不一致")


async def pairing_rate(request: Request):
    _assert_mcp_surface(request)
    await enforce_fixed_window_rate_limit(
        namespace="mini_mcp_pair",
        key_parts=[request.client.host if request.client else "unknown"],
        limit=30,
        window_seconds=60,
    )


@router.post("/pair/start")
async def pair_start(request: Request):
    await pairing_rate(request)
    result = await pairing.start()
    return {**result, "verification_url": pairing_verification_url(result["browser_code"])}


@router.post("/pair/poll")
async def pair_poll(body: DeviceCode, request: Request):
    await pairing_rate(request)
    return await pairing.poll(body.device_code)


@router.get("/mcp/mini/employee")
async def no_sse(request: Request, _user=Depends(mcp_user)):
    _assert_mcp_surface(request)
    return Response(status_code=405, headers={"Allow": "POST"})


@router.post("/mcp/mini/employee")
async def mcp(request: Request, user=Depends(mcp_user)):
    _assert_mcp_surface(request)
    await enforce_fixed_window_rate_limit(
        namespace="mini_employee_mcp",
        key_parts=[str(user.tenant_id), str(user.user_id)],
        limit=120,
        window_seconds=60,
    )
    content_type = request.headers.get("content-type", "")
    if not content_type.startswith("application/json"):
        return Response(status_code=415)
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > 128 * 1024:
        return Response(status_code=413)
    accept = request.headers.get("accept", "")
    if "application/json" not in accept or "text/event-stream" not in accept:
        return Response(status_code=406)
    version = request.headers.get("mcp-protocol-version")
    if version and version != protocol.VERSION:
        return JSONResponse(protocol.error(None, -32600, "不支持的协议版本"), status_code=400)
    try:
        message = await request.json()
    except (ValueError, UnicodeDecodeError):
        return JSONResponse(protocol.error(None, -32700, "JSON 解析失败"), status_code=400)
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
        or isinstance(message.get("id"), bool)
        or ("id" in message and not isinstance(message["id"], (str, int)))
    ):
        return JSONResponse(protocol.error(None, -32600, "无效 JSON-RPC 请求"), status_code=400)
    if "id" not in message:
        if message["method"] not in {"notifications/initialized", "notifications/cancelled"}:
            return Response(status_code=400)
        return Response(status_code=202)
    return JSONResponse(await protocol.dispatch(message, user, config.public_url))
