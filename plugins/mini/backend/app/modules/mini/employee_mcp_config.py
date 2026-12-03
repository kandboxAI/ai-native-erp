"""员工 MCP 公网地址配置；与主后端同进程，不再单独监听端口。"""
from urllib.parse import urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.framework.plugin_settings import load_plugin_settings


class McpSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", env_prefix="MINI_EMPLOYEE_MCP_")
    public_url: str = "http://127.0.0.1:8020"
    # 历史独立进程参数；主后端同进程后忽略。
    host: str = "127.0.0.1"
    port: int = 18990

    @field_validator("public_url")
    @classmethod
    def valid_url(cls, value):
        parts = urlsplit(value)
        if (parts.scheme not in {"https", "http"} or not parts.hostname or parts.username or parts.password
                or parts.query or parts.fragment or parts.path not in {"", "/"}):
            raise ValueError("员工 MCP public_url 必须是无路径、无凭据的访问源地址")
        if parts.scheme != "https" and parts.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("远程员工 MCP 必须使用 HTTPS")
        return value.rstrip("/")


config = load_plugin_settings("mini", McpSettings)


def mcp_url() -> str:
    return config.public_url + "/mcp/mini/employee"


def pairing_verification_url(browser_code: str) -> str:
    return f"{config.public_url}/mini/self/ai?browser_code={browser_code}"
