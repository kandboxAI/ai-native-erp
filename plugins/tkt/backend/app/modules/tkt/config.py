"""本插件配置类型、默认值与校验；环境文件由底座统一读取。"""
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from app.framework.plugin_settings import load_plugin_settings

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TKT_", extra="ignore")
    request_timeout_seconds: int = Field(default=30, ge=1, le=300)

@lru_cache
def settings() -> Settings:
    return load_plugin_settings("tkt", Settings)
