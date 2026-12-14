"""班主任监督业务编排：把看板点位映射到 ICC 实时流、抓图与录像回放。"""

from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit

import httpx

from .icc.config import IccSettings, get_icc_settings
from app.core.exceptions import AppException

from . import repository
from .icc import DahuaIccClient, get_icc_client, guess_image_content_type
from .schemas import (
    CameraConfiguration,
    PlaybackSegment,
    RecordingQuery,
    SnapshotResult,
    SupervisionCamera,
)

logger = logging.getLogger(__name__)

_RECORD_SOURCE_LABEL = {"1": "全部录像", "2": "设备录像", "3": "中心录像"}
# 抓图回看窗口：ICC 即时抓图不可用（本部署未装 evo-video），只能取平台按计划
# 产生的历史抓图；这里默认往前找 7 天内的最近一张。
_CAPTURE_LOOKBACK_SECONDS = 7 * 24 * 60 * 60
_CAMERA_TIMEZONE = timezone(timedelta(hours=8))


def _parse_camera_time(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=_CAMERA_TIMEZONE)


def _to_int(value: object, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _format_epoch(seconds: int) -> str:
    """把秒级时间戳格式化成看板使用的本地时间字符串。"""
    try:
        return datetime.fromtimestamp(seconds, _CAMERA_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")
    except (OverflowError, OSError, ValueError):
        return str(seconds)


def _capture_file_name(camera_id: str, capture: dict) -> str:
    """用抓图时间戳生成文件名；平台没给时间就退回当前时间。"""
    stamp = 0
    for key in ("captureTime", "picTime", "shotTime", "time", "createTime"):
        stamp = _to_int(capture.get(key))
        if stamp > 0:
            break
    if stamp > 10_000_000_000:  # 毫秒时间戳
        stamp //= 1000
    if stamp <= 0:
        stamp = int(datetime.now(_CAMERA_TIMEZONE).timestamp())
    return f"{camera_id}_{_format_epoch(stamp).replace('-', '').replace(':', '').replace(' ', '')}.jpg"


class HeadTeacherSupervisionService:
    async def list_cameras(self) -> list[SupervisionCamera]:
        settings = get_icc_settings()
        checkpoints = repository.list_camera_configurations()
        client = get_icc_client()
        # 五个点位各取一次实时流地址，并发执行；单个失败不影响其它卡片。
        results = await asyncio.gather(
            *(self._build_camera(client, item, settings) for item in checkpoints)
        )
        return list(results)

    async def _build_camera(
        self,
        client: DahuaIccClient,
        checkpoint: CameraConfiguration,
        settings: IccSettings,
    ) -> SupervisionCamera:
        base = SupervisionCamera(
            id=checkpoint.id,
            device_code=checkpoint.device_code,
            checkpoint_name=checkpoint.checkpoint_name,
            location=checkpoint.location,
            checkpoint_time=checkpoint.checkpoint_time,
            status="unconfigured",
        )
        if not checkpoint.channel_code:
            return base.model_copy(
                update={"note": "点位未绑定 ICC 视频通道，请在绑定文件中补全"}
            )
        if not settings.icc_configured:
            return base.model_copy(update={"note": "ICC 平台未配置（ICC_ENABLED=false）"})
        try:
            live_url, protocol = await client.get_realtime_stream(checkpoint.channel_code)
        except AppException as exc:
            logger.warning("点位 %s 取流失败：%s", checkpoint.id, exc.message)
            return base.model_copy(update={"status": "offline", "note": exc.message})
        return base.model_copy(
            update={
                "status": "online",
                "live_url": live_url,
                "stream_protocol": protocol,
                "last_heartbeat": datetime.now(_CAMERA_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S"),
            }
        )

    async def list_recordings(self, query: RecordingQuery) -> list[PlaybackSegment]:
        settings = get_icc_settings()
        camera = repository.require_camera(query.camera_id)
        channel_code = self._require_channel(camera.channel_code)
        client = get_icc_client()

        start = _parse_camera_time(query.start_time)
        end = _parse_camera_time(query.end_time)
        # 坑位：ICC 的录像查询接口要**秒级整数**时间戳，传字符串会报
        # 2028 "The start time must be a unsigned long integer."。
        records = await client.query_records(
            channel_code,
            start_time=int(start.timestamp()),
            end_time=int(end.timestamp()),
        )
        records = sorted(records, key=lambda item: _to_int(item.get("startTime")))
        records = records[: settings.icc_record_query_limit]
        if not records:
            return []

        # 回放地址是按官方规则本地拼接的，不再逐段发起取址请求，取一次 token 即可。
        token = await client.get_access_token()
        segments = [
            self._build_segment(client, camera, channel_code, record, token)
            for record in records
        ]
        return [segment for segment in segments if segment is not None]

    def _build_segment(
        self,
        client: DahuaIccClient,
        camera: CameraConfiguration,
        channel_code: str,
        record: dict,
        token: str,
    ) -> PlaybackSegment | None:
        """把一条录像记录拼成浏览器可直接播的 HLS 回放片段。

        ``StartPlaybackByTime`` 只返回 RTSP（浏览器放不了），所以这里按官方
        「HLS 拼接规则」构造 MES 网关的 m3u8 地址。
        """
        start_ts = _to_int(record.get("startTime"))
        end_ts = _to_int(record.get("endTime"))
        if end_ts <= start_ts:
            return None
        stream_type = str(record.get("streamType") or "2") or "2"
        try:
            url = client.build_playback_hls_url(
                channel_code, record, stream_type=stream_type, token=token
            )
        except AppException as exc:
            logger.warning(
                "录像回放地址拼接失败 camera=%s %s~%s：%s",
                camera.id,
                start_ts,
                end_ts,
                exc.message,
            )
            return None
        raw_name = str(record.get("recordName") or "").strip()
        title = raw_name.rsplit("/", 1)[-1] or f"{camera.checkpoint_name} 录像"
        record_source = str(record.get("recordSource") or "")
        source_label = _RECORD_SOURCE_LABEL.get(record_source, "录像")
        return PlaybackSegment(
            id=f"{camera.id}-{start_ts}",
            camera_id=camera.id,
            title=f"{source_label} {title}",
            start_time=_format_epoch(start_ts),
            end_time=_format_epoch(end_ts),
            duration_seconds=max(1, end_ts - start_ts),
            playback_url=url,
            stream_protocol="hls",
        )

    async def build_playback_ts_stream(
        self, camera_id: str, start_time: str, end_time: str
    ) -> AsyncIterator[bytes]:
        """把 ICC 录像回放的 HLS 转成**顺序推送的 MPEG-TS 字节流**。

        为什么需要它：浏览器没有 HEVC 硬解时，前端要用 h265web.js（WASM）软解
        H.265 回放。但该播放器的 **HLS-VOD 模式会把整段录像下载完才开始解码**
        ——45 分钟的录像要空等 5 分钟以上。TS 是流式格式，同样的播放器走
        TS-VOD 模式可以**边下边播**（实测首帧约 2 秒）。

        这个接口因此把 m3u8 里的分片按序转发成一条连续的 TS 流：
        前端给它一个以 ``.ts`` 结尾的 URL，播放器就当成普通 TS 点播流处理。

        录像元数据以 ICC 的实时查询结果为准（而不是直接信任前端传入的时间），
        避免伪造地址越权拉其它时段/通道的录像。
        """
        try:
            RecordingQuery(camera_id=camera_id, start_time=start_time, end_time=end_time)
        except ValueError as exc:
            raise AppException("回放时间格式或范围无效，单次不能超过 24 小时", 422) from exc
        settings = get_icc_settings()
        camera = repository.require_camera(camera_id)
        channel_code = self._require_channel(camera.channel_code)
        client = get_icc_client()

        start = _parse_camera_time(start_time)
        end = _parse_camera_time(end_time)
        start_ts = int(start.timestamp())
        end_ts = int(end.timestamp())
        if end_ts <= start_ts:
            raise AppException("回放时间段无效（结束必须晚于开始）", 422)

        records = await client.query_records(
            channel_code, start_time=start_ts, end_time=end_ts
        )
        if not records:
            raise AppException("所选时段暂无录像", 404)
        # 与查询接口一致的排序与码流选择；取最早的一段开始播。
        records = sorted(
            (item for item in records
             if _to_int(item.get("startTime")) < end_ts
             and _to_int(item.get("endTime")) > start_ts),
            key=lambda item: _to_int(item.get("startTime")),
        )
        if not records:
            raise AppException("所选时段暂无录像", 404)
        record = dict(records[0])
        # ICC 可能返回覆盖查询区间的完整录像，拖动回放时必须裁剪起止点。
        record["startTime"] = max(start_ts, _to_int(record.get("startTime")))
        record["endTime"] = min(end_ts, _to_int(record.get("endTime")))
        stream_type = str(record.get("streamType") or "2") or "2"

        token = await client.get_access_token()
        try:
            hls_url = client.build_playback_hls_url(
                channel_code, record, stream_type=stream_type, token=token
            )
        except AppException as exc:
            raise AppException(f"回放地址拼接失败：{exc.message}", 502)

        try:
            async with httpx.AsyncClient(verify=settings.icc_verify_tls, trust_env=False, timeout=30) as hc:
                r = await hc.get(hls_url)
        except httpx.HTTPError as exc:
            raise AppException("回放列表拉取失败：流媒体网关网络异常", 502) from exc
        if r.status_code != 200:
            raise AppException(f"回放列表拉取失败（网关 HTTP {r.status_code}）", 502)
        segs = [line.strip() for line in r.text.splitlines()
                if line.strip() and not line.lstrip().startswith("#")
                and urlsplit(line.strip()).path.endswith(".ts")]
        if not segs:
            raise AppException("回放列表为空或格式异常", 502)
        seg_urls = [urljoin(hls_url, seg) for seg in segs]
        origin = urlsplit(hls_url)
        if any((urlsplit(url).scheme, urlsplit(url).netloc) != (origin.scheme, origin.netloc)
               for url in seg_urls):
            raise AppException("回放列表含非 ICC 网关的分片地址", 502)

        logger.info(
            "录像回放 TS 代理开始 camera=%s 分片数=%d %s~%s",
            camera_id,
            len(seg_urls),
            start_time,
            end_time,
        )

        async def generate() -> AsyncIterator[bytes]:
            # 客户端必须在生成器内部持有：外层 async with 在返回时就关闭了。
            async with httpx.AsyncClient(verify=settings.icc_verify_tls, trust_env=False, timeout=30) as hc:
                for seg_url in seg_urls:
                    try:
                        async with hc.stream("GET", seg_url) as resp:
                            if resp.status_code != 200:
                                logger.warning(
                                    "回放分片拉取失败 camera=%s HTTP %d", camera_id, resp.status_code
                                )
                                continue
                            async for chunk in resp.aiter_bytes(64 * 1024):
                                yield chunk
                    except httpx.HTTPError as exc:
                        logger.warning("回放分片读取异常 camera=%s：%s", camera_id, exc.__class__.__name__)
                        continue

        return generate()

    async def capture_snapshot(self, camera_id: str) -> SnapshotResult:
        """取该点位最近一张抓图。

        说明：本 ICC 部署未安装 ``evo-video`` 模块，**即时抓图（on-demand
        capture）不可用**——相关路由一律返回 ``code=1001``。这里改为取平台上
        「图片监控」计划产生的最近一张历史抓图；平台没配抓图计划时会给出明确提示。
        """
        camera = repository.require_camera(camera_id)
        channel_code = self._require_channel(camera.channel_code)
        client = get_icc_client()
        now = int(datetime.now(_CAMERA_TIMEZONE).timestamp())
        captures = await client.query_history_captures(
            channel_code,
            start_time=now - _CAPTURE_LOOKBACK_SECONDS,
            end_time=now,
            page_size=1,
        )
        if not captures:
            raise AppException(
                "该点位暂无历史抓图；ICC 即时抓图能力未安装，需先在平台「图片监控」中配置抓图计划",
                404,
            )
        latest = captures[0]
        pic_url = str(
            latest.get("picUrl") or latest.get("url") or latest.get("picPath") or ""
        ).strip()
        if not pic_url:
            raise AppException("ICC 历史抓图未返回图片地址", 502)
        file_name = _capture_file_name(camera.id, latest)
        try:
            # 平台多在学校内网，浏览器未必能直连，所以由后端取字节再回传 Base64。
            content = await client.fetch_oss_object(pic_url)
        except AppException as exc:
            logger.warning("点位 %s 抓图下载失败，回退直链：%s", camera_id, exc.message)
            return SnapshotResult(
                file_name=file_name,
                content_type=guess_image_content_type(file_name),
                image_base64=None,
                download_url=client.resolve_oss_url(pic_url),
            )
        return SnapshotResult(
            file_name=file_name,
            content_type=guess_image_content_type(file_name),
            image_base64=base64.b64encode(content).decode("ascii"),
            download_url=None,
        )

    async def list_icc_channels(self) -> list[dict]:
        """列出 ICC 上全部视频通道，供人工校准点位绑定。"""
        client = get_icc_client()
        return await client.list_video_channels()

    def describe_bindings(self) -> dict:
        """返回各点位的绑定现状与绑定文件位置（现场校准对照用）。"""
        path = repository.binding_file_path()
        bindings = repository.load_bindings()
        checkpoints = []
        for checkpoint in repository.CHECKPOINTS:
            binding = bindings.get(checkpoint.id) or {}
            checkpoints.append(
                {
                    "id": checkpoint.id,
                    "checkpoint_name": checkpoint.checkpoint_name,
                    "location": checkpoint.location,
                    "checkpoint_time": checkpoint.checkpoint_time,
                    "connected": bool(binding.get("channel_code")),
                    "channel_code": binding.get("channel_code"),
                    "device_code": binding.get("device_code"),
                }
            )
        settings = get_icc_settings()
        return {
            "icc_configured": settings.icc_configured,
            "binding_file": str(path),
            "file_exists": path.exists(),
            "checkpoints": checkpoints,
        }

    async def refresh_binding_template(self) -> dict:
        """生成/刷新绑定模板；ICC 可用时把通道清单一并写入，便于对照填写。"""
        path = repository.binding_file_path()
        channels: list[dict] = []
        warning: str | None = None
        if get_icc_settings().icc_configured:
            try:
                channels = await self.list_icc_channels()
            except AppException as exc:
                warning = exc.message
        else:
            warning = "ICC 平台未配置，模板不含通道清单；配置后重新生成即可"
        repository.write_binding_template(path, channels or None)
        return {
            "binding_file": str(path),
            "channel_count": len(channels),
            "warning": warning,
        }

    @staticmethod
    def _require_channel(channel_code: str | None) -> str:
        if not channel_code:
            raise AppException("该监控点位尚未绑定 ICC 通道", 422)
        return channel_code


service = HeadTeacherSupervisionService()
