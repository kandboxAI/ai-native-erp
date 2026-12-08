"""知识引擎密钥的认证加密；主密钥与业务密文分离保存。"""

import base64
import binascii
import json
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from app.core.config import get_settings
from app.core.exceptions import AppException
from app.integrations.knowledge.weknora import normalized_url


def cipher():
    configured = get_settings().knowledge_credential_encryption_key
    if configured:
        try:
            key = base64.b64decode(configured.get_secret_value(), altchars=b"-_", validate=True)
            if len(key) == 32:
                return AESGCM(key)
        except (ValueError, binascii.Error):
            pass
    raise AppException("请维护者先配置 KNOWLEDGE_CREDENTIAL_ENCRYPTION_KEY（32 字节随机密钥的 Base64），然后重启后端", status_code=503)


def context(schema, org_id, binding_id):
    # 密文被复制到别的租户、组织或绑定后，认证解密必须失败。
    return json.dumps([schema, str(org_id), str(binding_id)], separators=(",", ":")).encode()


def encrypt(api_key, schema, org_id, binding_id):
    nonce = os.urandom(12)
    value = cipher().encrypt(nonce, api_key.get_secret_value().encode(), context(schema, org_id, binding_id))
    return base64.urlsafe_b64encode(nonce + value).decode()


def decrypt(encrypted, schema, org_id, binding_id):
    active_cipher = cipher()
    try:
        raw = base64.b64decode(encrypted, altchars=b"-_", validate=True)
        value = active_cipher.decrypt(raw[:12], raw[12:], context(schema, org_id, binding_id))
        return SecretStr(value.decode())
    except (InvalidTag, ValueError, UnicodeError, binascii.Error):
        raise AppException("引擎凭据无法解密，请检查主密钥或重新配置 API Key", status_code=503) from None


def allowed_origins():
    settings = get_settings()
    return sorted({normalized_url(value) for value in settings.knowledge_engine_allowed_origins})


def require_allowed_origin(value):
    origin = normalized_url(value)
    if origin not in allowed_origins():
        raise AppException("此引擎地址未获服务器允许，请维护者加入 KNOWLEDGE_ENGINE_ALLOWED_ORIGINS 后重启", status_code=403)
    return origin


def validate_api_key(value):
    if value is None or not value.get_secret_value().strip():
        return None
    raw = value.get_secret_value().strip()
    if len(raw) > 4096 or any(ord(char) < 33 or ord(char) > 126 for char in raw):
        raise AppException("API Key 格式无效，不能包含空白或控制字符", status_code=422)
    return SecretStr(raw)
