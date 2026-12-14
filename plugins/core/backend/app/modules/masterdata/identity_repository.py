"""人员证件存储；查询只加载业务操作需要的列。"""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from .models import MdPerson, MdPersonPii


def _active_identity(identity_type: str):
    return MdPersonPii.identity_type_code == identity_type, MdPersonPii.deleted_at.is_(None)


async def lock_person(session: AsyncSession, party_id: UUID) -> bool:
    row = await session.execute(
        select(MdPerson.party_id)
        .where(MdPerson.party_id == party_id, MdPerson.deleted_at.is_(None))
        .with_for_update()
    )
    return row.scalar_one_or_none() is not None


async def active_identity_for_update(session: AsyncSession, party_id: UUID, identity_type: str):
    result = await session.execute(
        select(MdPersonPii)
        .options(load_only(MdPersonPii.identity_no_hash))
        .where(MdPersonPii.party_id == party_id, *_active_identity(identity_type))
        .with_for_update()
    )
    return result.scalars().all()


async def active_identity_ciphertexts(
    session: AsyncSession, party_ids: Collection[UUID], identity_type: str
):
    result = await session.execute(
        select(MdPersonPii.party_id, MdPersonPii.identity_no_encrypted).where(
            MdPersonPii.party_id.in_(party_ids), *_active_identity(identity_type)
        )
    )
    return result.all()


async def active_identity_masks(session: AsyncSession, party_id: UUID, identity_type: str):
    result = await session.execute(
        select(MdPersonPii.identity_no_masked).where(
            MdPersonPii.party_id == party_id, *_active_identity(identity_type)
        )
    )
    return result.scalars().all()
