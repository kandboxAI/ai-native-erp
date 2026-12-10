"""班主任监督 HTTP 接口。"""

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRoute

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response

from .schemas import RecordingQuery
from .service import service


PERMISSION = "head_teacher_supervision:view"
CONFIGURE_PERMISSION = "head_teacher_supervision:configure"
router = APIRouter(
    prefix="/api/head-teacher-supervision",
    tags=["head-teacher-supervision"],
)


@router.get("/cameras")
async def list_cameras(
    _: AuthenticatedUser = Depends(require_permissions([PERMISSION])),
):
    return success_response(await service.list_cameras())


@router.get("/recordings")
async def list_recordings(
    camera_id: str = Query(min_length=1, max_length=64),
    start_time: str = Query(min_length=19, max_length=19),
    end_time: str = Query(min_length=19, max_length=19),
    _: AuthenticatedUser = Depends(require_permissions([PERMISSION])),
):
    try:
        query = RecordingQuery(camera_id=camera_id, start_time=start_time, end_time=end_time)
    except ValueError as exc:
        raise AppException("录像查询时间格式或范围无效，单次不能超过 24 小时", 422) from exc
    return success_response(await service.list_recordings(query))


@router.post("/cameras/{camera_id}/snapshot")
async def capture_snapshot(
    camera_id: str,
    _: AuthenticatedUser = Depends(require_permissions([PERMISSION])),
):
    return success_response(await service.capture_snapshot(camera_id))


class _PlaybackStreamRoute(APIRoute):
    """仅在播放器流路由接纳 query token，随后复用完整认证及插件启用检查。"""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def stream_handler(request: Request):
            token = request.query_params.get("access_token")
            if token and "authorization" not in request.headers:
                request.scope["headers"] = [
                    *request.scope["headers"],
                    (b"authorization", f"Bearer {token}".encode("utf-8")),
                ]
                # HTTPBearer 及插件守卫随后读取同一个请求，必须刷新缓存。
                del request._headers
            return await handler(request)

        return stream_handler


_stream_router = APIRouter(route_class=_PlaybackStreamRoute)


@_stream_router.get("/playback-ts/{camera_id}.ts")
async def playback_ts_stream(
    camera_id: str,
    start_time: str = Query(min_length=19, max_length=19),
    end_time: str = Query(min_length=19, max_length=19),
    _: AuthenticatedUser = Depends(require_permissions([PERMISSION])),
):
    """H.265 录像回放的渐进式 TS 代理（供浏览器 WASM 软解边下边播）。

    h265web.js 播 HLS-VOD 会把整段录像下载完才出画面，而 TS 流式点播
    首帧约 2 秒，所以回放统一走这个代理。路径以 ``.ts`` 结尾是刻意的：
    播放器按 URL 扩展名识别流格式。
    """
    stream = await service.build_playback_ts_stream(camera_id, start_time, end_time)
    return StreamingResponse(
        stream,
        media_type="video/mp2t",
        headers={"Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------- 点位校准辅助
# 现场施工时用这几个接口把「巡查点位」对到 ICC 的真实视频通道，避免改代码。


@router.get("/icc/channels")
async def list_icc_channels(
    _: AuthenticatedUser = Depends(require_permissions([CONFIGURE_PERMISSION])),
):
    """列出 ICC 上全部视频通道，供人工挑选点位绑定。"""
    return success_response(await service.list_icc_channels())


@router.get("/icc/bindings")
async def describe_icc_bindings(
    _: AuthenticatedUser = Depends(require_permissions([CONFIGURE_PERMISSION])),
):
    """查看当前点位绑定状态与绑定文件位置。"""
    return success_response(service.describe_bindings())


@router.post("/icc/bindings/template")
async def refresh_icc_binding_template(
    _: AuthenticatedUser = Depends(require_permissions([CONFIGURE_PERMISSION])),
):
    """生成/刷新绑定文件模板，并把 ICC 通道清单写进去方便对照填写。"""
    return success_response(await service.refresh_binding_template())


router.include_router(_stream_router)
