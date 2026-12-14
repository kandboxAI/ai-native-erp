"""EDU ICC configuration, loaded only on the backend."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import BASE_DIR
from app.framework.db.tenant import require_tenant_schema


class IccSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"), env_file_encoding="utf-8",
        case_sensitive=False, extra="ignore",
    )
    # 大华 ICC 开放平台（视频监控）：班主任监督看板实时取流、抓图、录像回放。
    # 协议见 https://open-icc.dahuatech.com （智能物联综合管理平台 / 企业基础版）。
    icc_enabled: bool = False
    icc_base_url: str | None = None
    icc_client_id: str | None = None  # ICC「开放中心-应用方」的 client_id
    icc_client_secret: str | None = Field(default=None, repr=False)
    icc_username: str | None = None  # OpenAPI 三方对接用户
    icc_password: str | None = Field(default=None, repr=False)
    # ICC 现场部署多为自签证书，默认不校验证书链；生产建议导入正式证书后置 true。
    icc_verify_tls: bool = False
    icc_request_timeout_seconds: int = Field(default=10, ge=1, le=60)
    # access_token 有效期 2h，提前这么久续期，避免边界失效。
    icc_token_renew_ahead_seconds: int = Field(default=300, ge=0, le=3600)
    # 实时取流默认协议与码流：hls 走 7086 端口，浏览器可直接播放；默认辅码流省带宽。
    icc_stream_scheme: Literal["hls", "hlss", "flv", "flvs", "ws_flv", "wss_flv", "rtmp"] = "hls"
    icc_stream_type: Literal["1", "2", "3"] = "2"
    # ICC 自带 MES 流媒体网关，用于拼接浏览器可播的 HLS 录像回放地址
    # （{ICC_MES_URL}/vod/device/cameraid/...m3u8）。留空时按 ICC_BASE_URL 的
    # 主机名推导为 http://<主机>:7086；若前端页面走 https，需显式配 7096 端口。
    icc_mes_url: str | None = None
    # 巡查点位与 ICC 视频通道的绑定表（相对 backend/）。文件不存在时看板显示"未配置"。
    icc_checkpoint_binding_file: str = "storage/icc-checkpoints.json"
    # 单次录像查询最多返回的片段数（每段还需一次转码/下载取址调用，不宜过大）。
    icc_record_query_limit: int = Field(default=20, ge=1, le=100)

    @field_validator("icc_base_url")
    @classmethod
    def _validate_icc_base_url(cls, value: str | None) -> str | None:
        if not value or not value.strip():
            return None
        raw = value.strip()
        url = urlsplit(raw)
        if not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("ICC 平台地址须为 https://主机[:端口] 形式")
        if url.scheme not in ("https", "http"):
            raise ValueError("ICC 平台地址只支持 http/https")
        return raw.rstrip("/")

    @field_validator("icc_mes_url")
    @classmethod
    def _validate_icc_mes_url(cls, value: str | None) -> str | None:
        if not value or not value.strip():
            return None
        raw = value.strip()
        url = urlsplit(raw)
        if not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("ICC 流媒体网关地址须为 http(s)://主机[:端口] 形式")
        if url.scheme not in ("https", "http"):
            raise ValueError("ICC 流媒体网关地址只支持 http/https")
        return raw.rstrip("/")

    @model_validator(mode="after")
    def _derive_icc_mes_url(self) -> "IccSettings":
        """未显式配置流媒体网关时，按平台主机名推导（实测 http 7086 可用）。"""
        if self.icc_mes_url or not self.icc_base_url:
            return self
        hostname = urlsplit(self.icc_base_url).hostname
        if hostname:
            self.icc_mes_url = f"http://{hostname}:7086"
        return self

    @property
    def icc_configured(self) -> bool:
        """是否具备调用 ICC OpenAPI 的完整凭据。"""
        return bool(
            self.icc_enabled
            and self.icc_base_url
            and self.icc_client_id
            and self.icc_client_secret
            and self.icc_username
            and self.icc_password
        )

    def icc_binding_path(self) -> Path:
        """点位绑定文件绝对路径（相对路径基于 backend/）。"""
        path = Path(self.icc_checkpoint_binding_file)
        path = path if path.is_absolute() else BASE_DIR / path
        return path.parent / require_tenant_schema() / path.name


@lru_cache
def get_icc_settings() -> IccSettings:
    return IccSettings()
