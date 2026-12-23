"""客户联系资料加密，密文绑定租户、组织和客户。"""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from functools import lru_cache
from secrets import token_bytes

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.exceptions import AppException
from app.framework.plugin_settings import load_plugin_settings
from .archive_schemas import CustomerContact


class ContactSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MES_CUSTOMER_", extra="ignore")
    contact_key: SecretStr | None = None


@lru_cache
def contact_cipher() -> AESGCM:
    key = load_plugin_settings("mes", ContactSettings).contact_key
    try:
        raw = urlsafe_b64decode(key.get_secret_value()) if key else b""
        if len(raw) == 32:
            return AESGCM(raw)
    except ValueError:
        pass
    raise AppException("请配置客户联系资料密钥并重启服务", 503)


def _context(user, row):
    return f"mes_customer_contact:v1:{user.tenant_id}:{row.org_id}:{row.customer_id}".encode()


def encrypt_contact(user, row, contact: CustomerContact) -> str:
    nonce = token_bytes(12)
    data = contact_cipher().encrypt(nonce, contact.model_dump_json().encode(), _context(user, row))
    return urlsafe_b64encode(nonce + data).decode("ascii")


def decrypt_contact(user, row) -> CustomerContact:
    try:
        data = urlsafe_b64decode(row.contact_encrypted)
        plain = contact_cipher().decrypt(data[:12], data[12:], _context(user, row))
        return CustomerContact.model_validate_json(plain)
    except (InvalidTag, ValueError):
        raise AppException("客户联系资料读取失败，请核对加密配置", 503) from None
