"""询价解析参数；使用 MES 独立配置，兼容原 backend/.env。"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import BASE_DIR, get_settings
from app.framework.plugin_settings import load_plugin_settings
from app.framework.db.tenant import require_tenant_schema

ROOT = BASE_DIR


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MES_CNC_", extra="ignore")
    storage_dir: Path = ROOT / "storage/mes-cnc"
    pdf_max_mb: int = Field(default=100, ge=1, le=512)
    model_max_mb: int = Field(default=100, ge=1, le=512)
    dxf_max_mb: int = Field(default=100, ge=1, le=512)
    other_max_mb: int = Field(default=100, ge=1, le=512)
    ai_image_max_mb: int = Field(default=32, ge=1, le=512)
    ai_request_max_mb: int = Field(default=47, ge=1, le=512)
    ocr_resource_max_mb: int = Field(default=20, ge=1, le=512)
    ocr_document_max_mb: int = Field(default=128, ge=1, le=512)
    max_concurrent_jobs: int = Field(default=1, ge=1, le=16)
    recognition_concurrency: int = Field(default=5, ge=1, le=16)
    quotation_auto_recognition: Literal["off", "local", "cloud"] = "local"
    quick_provider: Literal["qwen", "paddle"] = "qwen"
    quick_paddle_fallback: bool = True
    qwen_api_key: SecretStr = SecretStr("")
    qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    qwen_model: str = "qwen4-max"
    vision_concurrency: int = Field(default=5, ge=1, le=5)
    vision_cache_seconds: int = Field(default=900, ge=0, le=3600)
    analysis_timeout_seconds: int = Field(default=240, ge=10, le=3600)
    cad_engine: Literal["open", "auto", "legacy"] = "open"
    parasolid_python: str = ""
    parasolid_unit: Literal["m", "cm", "mm", "in", "ft"] = "m"
    hoops_reader_path: str = ""
    hoops_exchange_path: str = ""
    exchanger_path: str = ""
    opensw_python: str = ""
    dwg2dxf_path: str = ""
    ai_api_key: SecretStr = SecretStr("")
    ai_base_url: str = "https://api.deepseek.com"
    ai_model: str = "deepseek-flash"
    plan_provider: Literal["deepseek", "gpt", "qwen"] = "qwen"
    plan_fallback_provider: Literal["off", "deepseek", "qwen", "gpt"] = "deepseek"
    plan_primary_timeout: int = Field(default=300, ge=10, le=300)
    plan_deepseek_model: str = "deepseek-flash"
    plan_gpt_model: str = "gpt-6.3-astra"
    plan_qwen_model: str = "qwen4-max"
    openai_api_key: SecretStr = SecretStr("")
    ai_request_timeout: int = Field(default=120, ge=10, le=300)
    ai_total_timeout: int = Field(default=360, ge=30, le=1800)
    paddleocr_access_token: SecretStr = SecretStr("")
    paddleocr_base_url: str = "https://paddleocr.aistudio-app.com"
    paddleocr_model: str = "PaddleOCR-VL-1.6"
    paddleocr_poll_timeout: int = Field(default=600, ge=10, le=1800)

    @property
    def storage(self) -> Path:
        # 后台任务与请求均须建立租户上下文，产物不能跨租户共用目录。
        directory = self.storage_dir if self.storage_dir.is_absolute() else ROOT / self.storage_dir
        path = directory / require_tenant_schema()
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()


@dataclass(frozen=True)
class Planner:
    provider: str
    model: str
    base_url: str
    key: SecretStr

    @property
    def configured(self) -> bool:
        return bool(self.model.strip() and self.key.get_secret_value().strip() and self.base_url.strip())


def planner(config: Settings, provider: str | None = None) -> Planner:
    """工艺模型与凭据按供应商绑定，旧版配置对象保留原入口。"""
    provider = provider or getattr(config, "plan_provider", "deepseek")
    if provider == "gpt":
        return Planner(provider, config.plan_gpt_model, "https://api.openai.com/v1", config.openai_api_key)
    if provider == "qwen":
        return Planner(provider, config.plan_qwen_model, config.qwen_base_url, config.qwen_api_key)
    if provider != "deepseek":
        raise ValueError("不支持的工艺推理服务")
    return Planner(provider, getattr(config, "plan_deepseek_model", "") or config.ai_model,
                   config.ai_base_url, config.ai_api_key)


def plan_targets(config: Settings) -> tuple[Planner, ...]:
    primary = planner(config)
    fallback = getattr(config, "plan_fallback_provider", "off")
    if fallback in ("off", primary.provider):
        return (primary,)
    backup = planner(config, fallback)
    return (primary, backup) if backup.configured else (primary,)


def paddle_available(config: Settings) -> bool:
    return bool(config.paddleocr_access_token.get_secret_value().strip() and
                config.ai_api_key.get_secret_value().strip())


def quick_providers(config: Settings) -> tuple[str, ...]:
    """仅为已授权云识别选择服务。两条链路使用各自的密钥。"""
    providers = []
    if (config.quick_provider == "qwen" and config.qwen_api_key.get_secret_value().strip()
            and config.qwen_model.strip() and config.qwen_base_url.startswith("https://")):
        providers.append("qwen")
    if (config.quick_provider == "paddle" or (providers and config.quick_paddle_fallback)) and paddle_available(config):
        providers.append("paddle")
    return tuple(providers)


@lru_cache
def settings() -> Settings:
    config = load_plugin_settings("mes", Settings)
    if not config.ai_api_key.get_secret_value():
        config.ai_api_key = SecretStr(get_settings().llm_gateway_deepseek_api_key or "")
    return config
