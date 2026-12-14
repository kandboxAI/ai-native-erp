"""大华 ICC 开放平台 OpenAPI 客户端。

对应平台：智能物联综合管理平台 iConnection Center（企业基础版），协议文档
https://open-icc.dahuatech.com 。这里自行实现「协议鉴权」，不依赖官方 Java/C++ SDK。

鉴权链路（三步，公钥用后即废）：

1. ``GET  /evo-apigw/evo-oauth/1.0.0/oauth/public-key``   取 RSA 公钥（data.publicKey）
2. RSA(PKCS#1 v1.5) 加密密码；明文按 117 字节分组，密文整体 Base64
3. ``POST /evo-apigw/evo-oauth/1.0.0/oauth/extend/token`` 换 access_token（有效期 2h）

业务接口在请求头带 ``Authorization: bearer <access_token>``。

⚠️ 官方明确说明：公钥 10 分钟内有效，且**请求成功后立即释放**（防重放），
所以本模块**不缓存公钥**，每次换 token 都重新申请。access_token 才做缓存。

────────────── ICC 接口约定 ──────────────

客户端支持企业基础版的 `admin` 接口，无需安装 `evo-video` 模块：

| 能力 | 路径 | 时间单位 |
|---|---|---|
| 设备通道分页 | ``POST /evo-apigw/evo-brm/1.2.0/device/subsystem/page`` | — |
| 实时取流 | ``POST /evo-apigw/admin/API/video/stream/realtime`` | — |
| 录像查询 | ``POST /evo-apigw/admin/API/SS/Record/QueryRecords`` | **秒** |
| 录像回放（RTSP） | ``POST /evo-apigw/admin/API/SS/Playback/StartPlaybackByTime`` | **秒** |
| 历史抓图 | ``POST /evo-apigw/admin/API/capture/getHistoryCapturePic`` | **秒** |

三个容易踩的坑（都靠实测才确认）：

1. **参数名是 ``channelId`` 而不是 ``channelCode``**（后者会报 2018
   "The channel id is not valid."）。但抓图接口用的是 ``channelCode``。
2. **两个录像接口都要求 ``startTime``/``endTime`` 是秒级整数**，传
   ``"yyyy-MM-dd HH:mm:ss"`` 字符串会报 2028 "The start time must be a
   unsigned long integer."。
3. **``/evo-apigw/admin/`` 是兜底网关**：路径不存在时返回 ``code=1001
   Failed`` 而不是 404。所以只有拿到「具体错误码」（如 2018/2028/2054）
   才能确认路由真的存在。

录像回放地址有两种拿法：``StartPlaybackByTime`` 只返回 **RTSP**（浏览器放不了），
所以真正给浏览器用的是**本地拼接 HLS 地址**规则（见 ``build_playback_hls_url``），
由 MES 流媒体网关的 7086（https 为 7096）端口提供。

返回体约定：``code == "0"``（oauth）或 ``code == 1000``（业务）或 ``success == true``
均视为成功。

────────────── 只读约束（重要） ──────────────

本模块**只读**：只调用下列已实测的鉴权与查询/取流接口，绝不写平台数据。

- 不新增/删除/修改设备、通道、点位、抓图计划等任何配置；
- 不做云台控制、布防撤防、录像计划下发；
- 所有业务接口都是「查」或「拉流」，不产生持久化的设备侧变更。

为把这约束落到实处，``_send`` 用白名单 ``ALLOWED_PATHS`` 兜底：不在名单里的
路径直接拒绝，避免后续新增代码时误调写接口动了现场设备。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import time
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding

from app.core.exceptions import AppException
from app.integrations.redis_client import get_redis

from .config import IccSettings, get_icc_settings
logger = logging.getLogger(__name__)

# RSA-1024 单次可加密的最大明文字节数（PKCS#1 v1.5 填充占 11 字节）
RSA_MAX_PLAIN_BLOCK = 117

PUBLIC_KEY_PATH = "/evo-apigw/evo-oauth/1.0.0/oauth/public-key"
TOKEN_PATH = "/evo-apigw/evo-oauth/1.0.0/oauth/extend/token"
REFRESH_PATH = "/evo-apigw/evo-oauth/1.0.0/oauth/extend/refresh/token"

DEVICE_CHANNEL_PAGE_PATH = "/evo-apigw/evo-brm/1.2.0/device/subsystem/page"
REALTIME_STREAM_PATH = "/evo-apigw/admin/API/video/stream/realtime"
RECORD_QUERY_PATH = "/evo-apigw/admin/API/SS/Record/QueryRecords"
PLAYBACK_BY_TIME_PATH = "/evo-apigw/admin/API/SS/Playback/StartPlaybackByTime"
HISTORY_CAPTURE_PATH = "/evo-apigw/admin/API/capture/getHistoryCapturePic"
OSS_IMAGE_PREFIX = "/evo-apigw/evo-oss"

TOKEN_CACHE_KEY = "icc:openapi:token"

# 只读白名单：只有这些路径能被 _send 放行。
# 平台上的设备/通道/计划增删改、云台控制、布防等写接口一律不在名单内，
# 一旦有人调用会被直接拒绝——现场设备不容许被看板误改。
ALLOWED_PATHS = frozenset(
    {
        PUBLIC_KEY_PATH,
        TOKEN_PATH,
        REFRESH_PATH,
        DEVICE_CHANNEL_PAGE_PATH,
        REALTIME_STREAM_PATH,
        RECORD_QUERY_PATH,
        PLAYBACK_BY_TIME_PATH,
        HISTORY_CAPTURE_PATH,
    }
)

# 单元类型 1 = 编码通道，即视频通道。
VIDEO_UNIT_TYPE = 1
_SUCCESS_CODES = {"0", "1000"}
# 录像来源：1=全部，2=设备（NVR/摄像机本地），3=中心（ICC 存储）
RECORD_SOURCE_ALL = "1"
RECORD_SOURCE_DEVICE = "2"
RECORD_SOURCE_CENTER = "3"
# 设备录像在 HLS 回放地址里是固定值 0；中心录像才用真实录像类型。
_DEVICE_RECORD_TYPE = "0"
# 20303 = 平台侧 SDK 检索设备录像失败（多见于没存储卡、也没接 NVR 的 IPC）。
# 对看板来说等价于「该点位没有可查录像」，返回空列表而不是把 502 抛给前端。
RECORD_SDK_UNAVAILABLE = "20303"

# ICC 的取流协议 → 前端 StreamProtocol 字面量
PROTOCOL_BY_SCHEME = {
    "hls": "hls",
    "hlss": "hlss",
    "flv": "flv",
    "flvs": "flvs",
    "ws_flv": "ws_flv",
    "wss_flv": "wss_flv",
    "rtmp": "rtmp",
    "rtsp": "rtsp",
}


def guess_image_content_type(file_name: str) -> str:
    """按扩展名推断截图 MIME，默认 image/jpeg。"""
    lowered = file_name.lower()
    for suffix, content_type in (
        (".png", "image/png"),
        (".bmp", "image/bmp"),
        (".webp", "image/webp"),
        (".jpeg", "image/jpeg"),
        (".jpg", "image/jpeg"),
    ):
        if lowered.endswith(suffix):
            return content_type
    return "image/jpeg"


def encrypt_password(password: str, public_key: str) -> str:
    """用 ICC 下发的公钥加密密码（与官方 RSAUtil 等价，分段后 Base64）。"""
    raw_key = (public_key or "").strip()
    if not raw_key:
        raise AppException("ICC 未返回公钥，无法完成鉴权", 502)
    try:
        if "BEGIN" in raw_key:
            key = serialization.load_pem_public_key(raw_key.encode("utf-8"))
        else:
            key = serialization.load_der_public_key(base64.b64decode(raw_key))
    except Exception as exc:  # noqa: BLE001 - 公钥格式由平台决定，统一转成可读错误
        raise AppException("ICC 公钥解析失败，请确认平台版本与返回格式", 502) from exc

    payload = password.encode("utf-8")
    blocks = [
        key.encrypt(payload[offset : offset + RSA_MAX_PLAIN_BLOCK], padding.PKCS1v15())
        for offset in range(0, len(payload), RSA_MAX_PLAIN_BLOCK)
    ]
    return base64.b64encode(b"".join(blocks)).decode("ascii")


def _unwrap(payload: dict[str, Any], action: str) -> dict[str, Any]:
    """校验 ICC 返回码并取出 data。"""
    code = payload.get("code")
    if str(code) in _SUCCESS_CODES or payload.get("success") is True:
        data = payload.get("data")
        return data if isinstance(data, dict) else {}
    reason = (
        payload.get("errMsg")
        or payload.get("desc")
        or payload.get("message")
        or "未知错误"
    )
    logger.warning("ICC %s 失败 code=%s msg=%s", action, code, reason)
    raise AppException(f"ICC {action}失败：{reason}", 502)


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def split_channel_code(channel_code: str) -> tuple[str, str]:
    """把通道编码拆成 (设备编码, 通道号)。

    形如 ``1000014$1$0$0`` → ``("1000014", "0")``；
    设备编码含 ``@`` 的形如 ``1000001@001$1$0$46`` → ``("1000001@001", "46")``。
    """
    device_code, _, channel_seq = channel_code.rpartition("$")
    if not device_code:  # 不含 $，整体当设备编码
        return channel_code, ""
    return device_code.split("$", 1)[0], channel_seq


class DahuaIccClient:
    """大华 ICC OpenAPI 的最小可用客户端。"""

    def __init__(self, settings: IccSettings | None = None) -> None:
        self._settings = settings or get_icc_settings()
        self._memory_token: dict[str, Any] | None = None
        self._token_lock = asyncio.Lock()
        identity = "|".join(str(value or "") for value in (
            self._settings.icc_base_url, self._settings.icc_client_id,
            self._settings.icc_username, self._settings.icc_client_secret,
            self._settings.icc_password,
        ))
        self._token_cache_key = f"{TOKEN_CACHE_KEY}:{hashlib.sha256(identity.encode()).hexdigest()}"

    # ------------------------------------------------------------------ 鉴权

    def _require_configured(self) -> Settings:
        settings = self._settings
        if not settings.icc_configured:
            raise AppException(
                "ICC 平台未配置：请在 backend/.env 中补齐 ICC_ENABLED、ICC_BASE_URL、"
                "ICC_CLIENT_ID、ICC_CLIENT_SECRET、ICC_USERNAME、ICC_PASSWORD",
                503,
            )
        return settings

    async def _send(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        extra_headers: dict[str, str] | None = None,
        bearer: str | None = None,
        base_url: str | None = None,
        raw: bool = False,
    ) -> Any:
        settings = self._settings
        if base_url is not None:
            # 带 base_url 的调用只有一种用途：按完整地址 GET 平台上的图片。
            # 这里收紧成「GET + ICC 网关前缀」，免得它被当成绕过白名单的后门。
            target = urlsplit(base_url)
            platform = urlsplit(settings.icc_base_url or "")
            if (method != "GET" or target.username or target.password
                or (target.scheme, target.netloc) != (platform.scheme, platform.netloc)
                or not target.path.startswith(f"{OSS_IMAGE_PREFIX}/")
                or any(part in (".", "..") for part in target.path.split("/"))):
                logger.error("ICC 只读客户端拦截非平台 OSS 图片请求")
                raise AppException("ICC 只读客户端只允许经 OSS 前缀读取图片", 403)
        elif path not in ALLOWED_PATHS:
            # 只读兜底：非白名单路径（即一切设备/计划写接口）直接拒绝。
            logger.error("ICC 只读客户端拦截未授权接口：%s %s", method, path)
            raise AppException(f"ICC 只读客户端不允许访问该接口：{path}", 403)
        headers: dict[str, str] = {"Accept": "application/json, */*"}
        if json_body is not None:
            headers["Content-Type"] = "application/json;charset=UTF-8"
        if bearer:
            headers["Authorization"] = f"bearer {bearer}"
        headers.update(extra_headers or {})

        url = f"{base_url or settings.icc_base_url}{path}"
        try:
            async with httpx.AsyncClient(
                timeout=settings.icc_request_timeout_seconds,
                verify=settings.icc_verify_tls,
                follow_redirects=False,
                # ICC 是内网平台，绝不能继承开发机/服务器的 HTTP_PROXY，
                # 否则请求会被发到代理上而 404 或超时。
                trust_env=False,
            ) as client:
                response = await client.request(method, url, json=json_body, headers=headers)
        except httpx.HTTPError as exc:
            logger.warning("ICC 请求异常 %s %s: %s", method, path, exc.__class__.__name__)
            raise AppException(f"ICC 平台网络异常：{exc.__class__.__name__}", 502) from exc

        if response.status_code >= 300:
            logger.warning("ICC HTTP %s %s %s", response.status_code, method, path)
            raise AppException(f"ICC 平台返回 HTTP {response.status_code}（{path}）", 502)

        if raw:
            return response
        try:
            payload = response.json()
        except ValueError as exc:
            raise AppException(f"ICC 返回内容不是合法 JSON（{path}）", 502) from exc
        if not isinstance(payload, dict):
            raise AppException(f"ICC 返回结构异常（{path}）", 502)
        return payload

    async def _fetch_public_key(self) -> str:
        """申请一次性 RSA 公钥。不要缓存——用后即废。"""
        payload = await self._send("GET", PUBLIC_KEY_PATH)
        data = payload.get("data")
        data = data if isinstance(data, dict) else {}
        public_key = data.get("publicKey") or data.get("public_key") or ""
        if not str(public_key).strip():
            raise AppException("ICC 未返回公钥（data.publicKey）", 502)
        return str(public_key)

    def _cache_token(self, token: dict[str, Any]) -> None:
        self._memory_token = token

    async def _load_cached_token(self) -> dict[str, Any] | None:
        try:
            redis = get_redis()
        except RuntimeError:
            return None
        try:
            cached = await redis.get(self._token_cache_key)
        except Exception:  # noqa: BLE001 - 缓存不可用不应阻断业务
            logger.warning("读取 ICC token 缓存失败，回退内存缓存", exc_info=True)
            return None
        if not cached:
            return None
        try:
            return json.loads(cached)
        except (TypeError, ValueError):
            return None

    async def _store_cached_token(self, token: dict[str, Any]) -> None:
        self._cache_token(token)
        try:
            redis = get_redis()
        except RuntimeError:
            return
        ttl = max(60, int(token["expires_at"] - time.time()))
        try:
            await redis.set(self._token_cache_key, json.dumps(token), ex=ttl)
        except Exception:  # noqa: BLE001
            logger.warning("写入 ICC token 缓存失败", exc_info=True)

    @staticmethod
    def _normalize_token(data: dict[str, Any]) -> dict[str, Any]:
        access_token = str(data.get("access_token") or "").strip()
        if not access_token:
            raise AppException("ICC 鉴权未返回 access_token", 502)
        expires_in = _to_int(data.get("expires_in"), 7200) or 7200
        return {
            "access_token": access_token,
            "token_type": str(data.get("token_type") or "bearer"),
            "refresh_token": data.get("refresh_token") or None,
            "expires_at": time.time() + expires_in,
        }

    async def _login_with_password(self) -> dict[str, Any]:
        settings = self._require_configured()
        public_key = await self._fetch_public_key()
        payload = await self._send(
            "POST",
            TOKEN_PATH,
            json_body={
                "grant_type": "password",
                "username": settings.icc_username,
                "password": encrypt_password(settings.icc_password or "", public_key),
                "client_id": settings.icc_client_id,
                "client_secret": settings.icc_client_secret,
                "public_key": public_key,
            },
        )
        token = self._normalize_token(_unwrap(payload, "鉴权"))
        await self._store_cached_token(token)
        logger.info(
            "ICC access_token 已刷新，%s 秒后过期", int(token["expires_at"] - time.time())
        )
        return token

    async def _try_refresh(self, refresh_token: str | None) -> dict[str, Any] | None:
        """用 refresh_token 续期，省掉一次 RSA 加密；失败则返回 None 走完整登录。"""
        if not refresh_token:
            return None
        settings = self._settings
        try:
            payload = await self._send(
                "POST",
                REFRESH_PATH,
                json_body={
                    "grant_type": "refresh_token",
                    "client_id": settings.icc_client_id,
                    "client_secret": settings.icc_client_secret,
                    "refresh_token": refresh_token,
                },
            )
            token = self._normalize_token(_unwrap(payload, "续期"))
        except AppException:
            logger.info("ICC refresh_token 续期失败，改用用户名密码重新鉴权")
            return None
        await self._store_cached_token(token)
        return token

    async def get_access_token(self, *, force: bool = False) -> str:
        # 多路摄像头并发取流共用一次登录，避免一次性公钥及 token 刷新相互竞争。
        async with self._token_lock:
            return await self._get_access_token_locked(force=force)

    async def _get_access_token_locked(self, *, force: bool = False) -> str:
        settings = self._require_configured()
        now = time.time()

        def usable(token: dict[str, Any]) -> bool:
            return token["expires_at"] - settings.icc_token_renew_ahead_seconds > now

        if not force:
            cached = self._memory_token or await self._load_cached_token()
            if cached:
                self._cache_token(cached)
                if usable(cached):
                    return cached["access_token"]
                refreshed = await self._try_refresh(cached.get("refresh_token"))
                if refreshed:
                    return refreshed["access_token"]

        token = await self._login_with_password()
        return token["access_token"]

    # -------------------------------------------------------------- 业务接口

    async def list_video_channels(
        self, *, page_size: int = 200, max_pages: int = 50
    ) -> list[dict[str, Any]]:
        """分页拉取平台上全部视频通道（unitType=1 编码通道）。"""
        channels: list[dict[str, Any]] = []
        page = 1
        while page <= max_pages:
            payload = await self._send(
                "POST",
                DEVICE_CHANNEL_PAGE_PATH,
                json_body={
                    "pageNum": page,
                    "pageSize": page_size,
                    "showChildNodeData": 1,
                    "unitTypes": [VIDEO_UNIT_TYPE],
                },
                bearer=await self.get_access_token(),
            )
            data = _unwrap(payload, "设备通道查询")
            for device in data.get("pageData") or []:
                if not isinstance(device, dict):
                    continue
                device_code = str(device.get("deviceCode") or "")
                for unit in device.get("units") or []:
                    if not isinstance(unit, dict):
                        continue
                    if _to_int(unit.get("unitType"), -1) != VIDEO_UNIT_TYPE:
                        continue
                    for channel in unit.get("channels") or []:
                        if not isinstance(channel, dict):
                            continue
                        channel_code = str(channel.get("channelCode") or "").strip()
                        if not channel_code:
                            continue
                        channels.append(
                            {
                                "device_code": device_code,
                                "device_name": str(device.get("deviceName") or ""),
                                "channel_code": channel_code,
                                "channel_name": str(channel.get("channelName") or ""),
                                "channel_seq": _to_int(channel.get("channelSeq"), 0),
                                "is_online": _to_int(channel.get("isOnline"), 0) == 1,
                                "camera_type": str(channel.get("cameraType") or ""),
                                "owner_code": str(channel.get("ownerCode") or ""),
                            }
                        )
            total_page = max(1, _to_int(data.get("totalPage"), 1))
            if page >= total_page:
                break
            page += 1
        return channels

    async def get_realtime_stream(
        self, channel_code: str, *, scheme: str | None = None, stream_type: str | None = None
    ) -> tuple[str, str]:
        """取实时拉流地址，返回 (带 token 的完整 URL, 前端协议名)。

        ICC 自带流媒体网关（MES），无需额外部署：hls 走 7086、hlss 走 7096、
        flv/ws_flv 走 7886、flvs/wss_flv 走 7896、rtmp 走 1975。
        """
        settings = self._settings
        resolved_scheme = (scheme or settings.icc_stream_scheme).lower()
        resolved_stream = str(stream_type or settings.icc_stream_type)
        payload = await self._send(
            "POST",
            REALTIME_STREAM_PATH,
            json_body={
                "data": {
                    "channelId": channel_code,
                    "streamType": resolved_stream,
                    "type": resolved_scheme,
                }
            },
            bearer=await self.get_access_token(),
        )
        data = _unwrap(payload, "实时取流")
        url = str(data.get("url") or "").strip()
        if not url:
            raise AppException("ICC 未返回实时流地址", 502)
        token = await self.get_access_token()
        separator = "&" if "?" in url else "?"
        return f"{url}{separator}token={token}", PROTOCOL_BY_SCHEME.get(
            resolved_scheme, "hls"
        )

    async def query_records(
        self,
        channel_code: str,
        *,
        start_time: int,
        end_time: int,
        record_source: str = RECORD_SOURCE_DEVICE,
        record_type: str = "0",
        stream_type: str = "0",
    ) -> list[dict[str, Any]]:
        """查询录像文件列表，时间为**秒级**时间戳。

        返回的每段形如::

            {"channelId": ..., "recordSource": "2", "recordType": "6",
             "startTime": "1791979341", "endTime": "1791983176",
             "recordName": "...", "streamType": "1", "videoRecordType": None}

        若设备不支持设备侧录像检索（``code=20303``，如未插存储卡的 IPC），
        按「无录像」处理并返回空列表。
        """
        payload = await self._send(
            "POST",
            RECORD_QUERY_PATH,
            json_body={
                "data": {
                    "channelId": channel_code,
                    "recordSource": record_source,
                    "recordType": record_type,
                    "streamType": stream_type,
                    "startTime": int(start_time),
                    "endTime": int(end_time),
                }
            },
            bearer=await self.get_access_token(),
        )
        if str(payload.get("code")) == RECORD_SDK_UNAVAILABLE:
            logger.info(
                "ICC 通道 %s 不支持设备侧录像检索（code=%s），按无录像处理",
                channel_code,
                RECORD_SDK_UNAVAILABLE,
            )
            return []
        data = _unwrap(payload, "录像查询")
        records = data.get("records")
        if not isinstance(records, list):
            return []
        return [item for item in records if isinstance(item, dict)]

    def build_playback_hls_url(
        self,
        channel_code: str,
        record: dict[str, Any],
        *,
        stream_type: str = "1",
        token: str,
    ) -> str:
        """按官方「HLS 录像回放拼接规则」拼出浏览器可播的 m3u8 地址。

        设备录像::

            {mes}/vod/device/cameraid/{设备编码}%24{通道号}/substream/{码流}/recordtype/0
                  /totallength/{时长}/begintime/{开始}/endtime/{结束}.m3u8?token=...

        中心录像把 ``device`` 换成 ``center``，recordtype 用真实录像类型。
        """
        settings = self._require_configured()
        mes = settings.icc_mes_url
        if not mes:
            raise AppException("无法确定 ICC 流媒体网关地址（icc_mes_url）", 503)
        device_code, channel_seq = split_channel_code(channel_code)
        camera_id = f"{quote(device_code, safe='')}%24{channel_seq}"
        start_ts = _to_int(record.get("startTime"))
        end_ts = _to_int(record.get("endTime"))
        if end_ts <= start_ts:
            raise AppException("录像时间段无效，无法生成回放地址", 422)
        source = str(record.get("recordSource") or RECORD_SOURCE_DEVICE)
        if source == RECORD_SOURCE_CENTER:
            kind = "center"
            record_type = str(
                record.get("videoRecordType") or record.get("recordType") or "1"
            ) or "1"
        else:
            kind = "device"
            record_type = _DEVICE_RECORD_TYPE
        return (
            f"{mes}/vod/{kind}/cameraid/{camera_id}"
            f"/substream/{stream_type}/recordtype/{record_type}"
            f"/totallength/{max(1, end_ts - start_ts)}"
            f"/begintime/{start_ts}/endtime/{end_ts}.m3u8?token={token}"
        )

    async def get_playback_rtsp_url(
        self,
        channel_code: str,
        *,
        start_time: int,
        end_time: int,
        stream_type: str = "0",
        record_source: str = RECORD_SOURCE_DEVICE,
        record_type: str = "1",
    ) -> dict[str, Any]:
        """取录像回放地址（**只返回 RTSP**，浏览器不能直接播放）。

        返回 ``{"url", "token", "session", "protocol"}``；RTSP 令牌 30 秒有效且仅一次。

        仅供排障使用——看板走的是 ``build_playback_hls_url``（纯本地拼接，不请求
        平台）。本方法只在平台侧建立一个临时回放会话，不修改任何设备配置或录像计划。
        """
        payload = await self._send(
            "POST",
            PLAYBACK_BY_TIME_PATH,
            json_body={
                "data": {
                    "channelId": channel_code,
                    "streamType": stream_type,
                    "scheme": "rtsp",
                    "recordType": record_type,
                    "recordSource": record_source,
                    "startTime": int(start_time),
                    "endTime": int(end_time),
                }
            },
            bearer=await self.get_access_token(),
        )
        return _unwrap(payload, "录像回放取址")

    async def query_history_captures(
        self,
        channel_code: str,
        *,
        start_time: int,
        end_time: int,
        page_size: int = 10,
        page_no: int = 1,
        ascending: bool = False,
    ) -> list[dict[str, Any]]:
        """查询「图片监控」计划产生的历史抓图（时间为**秒级**时间戳）。

        注意：这是 ICC 按抓图计划定时抓的图，不是即时抓图。抓图计划须由管理员
        在平台网页上配置，**本客户端只查询、不下发**；平台没配计划时返回空列表。
        """
        payload = await self._send(
            "POST",
            HISTORY_CAPTURE_PATH,
            json_body={
                "data": {
                    "channelId": [channel_code],
                    "startDate": int(start_time),
                    "endDate": int(end_time),
                    "pageInfo": {"pageSize": int(page_size), "pageNo": int(page_no)},
                    "order": 0,
                    "timeSortType": 1 if ascending else 0,
                }
            },
            bearer=await self.get_access_token(),
        )
        data = _unwrap(payload, "历史抓图查询")
        items = data.get("datas")
        if not isinstance(items, list):
            return []
        return [item for item in items if isinstance(item, dict)]

    def resolve_oss_url(self, pic_url: str) -> str:
        """把图片相对地址拼成可访问的完整地址。

        官方格式：``https://<平台IP>:<端口>/evo-apigw/evo-oss/<URI>``。
        """
        if pic_url.startswith("http://") or pic_url.startswith("https://"):
            return pic_url
        suffix = pic_url if pic_url.startswith("/") else f"/{pic_url}"
        return f"{self._settings.icc_base_url}{OSS_IMAGE_PREFIX}{suffix}"

    async def fetch_oss_object(self, pic_url: str) -> bytes:
        """服务端代理下载图片。

        平台通常部署在学校内网，浏览器未必能直连，所以由后端取字节再回传。
        只允许 GET ``/evo-apigw/evo-oss`` 前缀下的地址（见 ``_send`` 的只读兜底），
        平台若回传了别的对象存储直链，这里会拒绝，由上层降级为返回直链给前端。
        """
        response = await self._send(
            "GET",
            "",
            base_url=self.resolve_oss_url(pic_url),
            bearer=await self.get_access_token(),
            raw=True,
        )
        content = response.content
        if not content:
            raise AppException("ICC 图片内容为空", 502)
        return content

    def mes_host(self) -> str | None:
        """MES 流媒体网关的主机名（用于给前端拼地址或排查）。"""
        mes = self._settings.icc_mes_url
        return urlsplit(mes).hostname if mes else None


_client: DahuaIccClient | None = None


def get_icc_client() -> DahuaIccClient:
    global _client
    if _client is None:
        _client = DahuaIccClient()
    return _client
