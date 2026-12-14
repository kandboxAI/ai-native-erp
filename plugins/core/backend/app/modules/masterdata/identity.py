"""供已校验组织范围及证件权限的业务模块使用的证件服务。"""

import base64
import hmac
import re
from collections.abc import Collection
from datetime import date
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppException
from app.framework.db.models import utc_now

from . import identity_repository
from .models import MdPersonPii

ID_CARD = "id_card"


def normalize_id_card(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    number = value.strip().upper()
    if not re.fullmatch(r"[1-9][0-9]{16}[0-9X]", number):
        return None
    try:
        date(int(number[6:10]), int(number[10:12]), int(number[12:14]))
    except ValueError:
        return None
    weights = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
    remainder = sum(int(digit) * weight for digit, weight in zip(number[:17], weights)) % 11
    return number if number[-1] == "10X98765432"[remainder] else None


def _identity_key() -> bytes:
    configured = get_settings().person_identity_encryption_key
    if not configured:
        raise AppException("人员证件密钥未配置，请联系管理员", 503)
    try:
        key = configured.get_secret_value().encode("ascii")
        Fernet(key)
    except (ValueError, UnicodeError):
        raise AppException("人员证件密钥格式无效，请联系管理员", 503) from None
    return key


async def save_id_card(session: AsyncSession, party_id: UUID, number: str, actor_id: UUID) -> None:
    """保存前由业务模块校验证件授权，事务由调用方提交。"""
    normalized = normalize_id_card(number)
    if normalized is None:
        raise AppException("身份证号格式不正确", 422)
    key = _identity_key()
    fingerprint = hmac.digest(
        base64.urlsafe_b64decode(key),
        b"md_person_pii:id_card:" + normalized.encode(),
        "sha256",
    ).hex()
    if not await identity_repository.lock_person(session, party_id):
        raise AppException("人员资料不存在或已删除", 409)
    cards = await identity_repository.active_identity_for_update(session, party_id, ID_CARD)
    if len(cards) > 1:
        raise AppException("人员存在多条有效身份证记录，请先核对人员资料", 409)
    if cards and cards[0].identity_no_hash == fingerprint:
        return
    card = cards[0] if cards else MdPersonPii(party_id=party_id, identity_type_code=ID_CARD, created_by=actor_id)
    card.identity_no_encrypted = Fernet(key).encrypt(normalized.encode()).decode("ascii")
    card.identity_no_hash = fingerprint
    card.identity_no_masked = f"{normalized[:3]}***********{normalized[-4:]}"
    card.updated_by = actor_id
    card.updated_at = utc_now()
    session.add(card)
    try:
        await session.flush()
    except IntegrityError:
        raise AppException("身份证号已被其他人员使用，本次未保存", 409) from None


async def active_id_cards(session: AsyncSession, party_ids: Collection[UUID]) -> list[tuple[UUID, str]]:
    """仅为已获证件读取授权的业务处理返回证件号。"""
    if not party_ids:
        return []
    rows = await identity_repository.active_identity_ciphertexts(session, party_ids, ID_CARD)
    if not rows:
        return []
    cipher = Fernet(_identity_key())
    try:
        return [(party_id, cipher.decrypt(content.encode("ascii")).decode("ascii")) for party_id, content in rows]
    except (InvalidToken, UnicodeError):
        raise AppException("人员证件无法解密，请联系管理员核对密钥和数据", 503) from None


async def masked_id_card(session: AsyncSession, party_id: UUID) -> str | None:
    cards = await identity_repository.active_identity_masks(session, party_id, ID_CARD)
    return cards[0] if len(cards) == 1 else None
