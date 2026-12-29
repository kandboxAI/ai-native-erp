"""银行原件只通过受权流水访问。密钥独立于登录凭据和模型配置。"""
import base64
import hashlib
import os
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.concurrency import run_in_threadpool

from app.auth.scope_filters import resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.framework.plugin_settings import load_plugin_settings
from . import access_repository, bank_repository, scoped_service
from .bank_parser import parse
from .models import BankArchive, SampleCashEntry

PERMISSION = "mini:bank:archive"


class ArchiveSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", env_prefix="MINI_BANK_")
    archive_key: SecretStr = SecretStr("")


@lru_cache(maxsize=1)
def cipher():
    settings = load_plugin_settings("mini", ArchiveSettings)
    try:
        key = base64.b64decode(settings.archive_key.get_secret_value(), validate=True)
        if len(key) == 32:
            return AESGCM(key)
    except ValueError:
        pass
    raise AppException("请先为经营插件配置银行原件密钥 MINI_BANK_ARCHIVE_KEY，再重启后端", 503)


def binding(row):
    return f"mini-bank-v1:{row.org_id}:{row.draft_id}:{row.id}:{row.content_hash}:{row.size_bytes}".encode()


def create(draft, body):
    raw = base64.b64decode(body.content_base64, validate=True)
    name = body.file_name or f"statement-{draft.id}.xlsx"
    row = BankArchive(org_id=draft.org_id, draft_id=draft.id, created_by=draft.created_by,
                      updated_by=draft.created_by, size_bytes=len(raw), content_hash=hashlib.sha256(raw).hexdigest())
    nonce = os.urandom(12)
    row.content_encrypted = b"\x01" + nonce + cipher().encrypt(nonce, name.encode() + b"\0" + raw, binding(row))
    return row


def unpack(row):
    data = row.content_encrypted
    try:
        if data[:1] != b"\x01":
            raise ValueError
        plain = cipher().decrypt(data[1:13], data[13:], binding(row))
        name, raw = plain.split(b"\0", 1)
        if len(raw) != row.size_bytes or hashlib.sha256(raw).hexdigest() != row.content_hash:
            raise ValueError
        return name.decode(), raw
    except (InvalidTag, ValueError):
        raise AppException("银行原件校验失败，请核对归档密钥及备份", 409) from None


async def read(scope, entry_id, *, verify):
    if not verify and is_model_request():
        raise AppException("原件只允许在收支流水页面下载", 403)
    user = scope.user
    if (not {"mini:access", PERMISSION}.issubset(user.permissions)
            or resolve_effective_data_scope(user, PERMISSION) not in {"organization", "department", "all"}):
        raise AppException("无权访问银行原件", 403)
    org = await scoped_service.owner(scope, SampleCashEntry, entry_id)
    async with get_session_context() as db:
        if not await access_repository.organizations(db, user, org, PERMISSION):
            raise AppException("无权访问该组织的银行原件", 403)
        found = await bank_repository.archive_for_entry(db, org, entry_id)
        if not found:
            raise AppException("未关联银行原件，请重新导入原表并确认补充", 404)
        archive, number, fingerprint = found
        name, raw = unpack(archive)
    if not verify:
        return name, raw
    _, _, rows = await run_in_threadpool(parse, base64.b64encode(raw).decode(), org)
    row = next((r for r in rows if r["row_no"] == number), None)
    if not row or row["transaction_hash"] != fingerprint:
        raise AppException("原件行与导入交易不一致，请人工核对", 409)
    # 明确投影，禁止透传解析器结果及文件元数据。
    return dict(verified=True, row_no=number, occurred_on=row["occurred_at"].date(),
                direction_code="income" if row["amount"] > 0 else "expense",
                amount=str(abs(row["amount"])), balance=str(row["balance"]), hint=row["hint"])
