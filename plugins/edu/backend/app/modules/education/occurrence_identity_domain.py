"""可信显式来源的课次身份内核；不查询、推断历史映射或批准授课。"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from .weekly_occurrence_domain import WeeklyOccurrenceError


@dataclass(frozen=True)
class EntryAnchor:
    origin_entry_id: UUID
    origin_date: date


@dataclass(frozen=True)
class EntryOriginMapping:
    current_entry_id: UUID
    current_date: date
    origin: EntryAnchor


@dataclass(frozen=True)
class OccurrenceIdentity:
    occurrence_key: str
    related_occurrence_key: str | None


def _invalid():
    return WeeklyOccurrenceError("请提供明确的课次来源UUID、日期和来源投影", 422,
                                 "invalid_payload")


def _validate_reference(source_id: UUID, day: date) -> None:
    if not isinstance(source_id, UUID) or type(day) is not date:
        raise _invalid()


def _entry_key(anchor: EntryAnchor) -> str:
    if not isinstance(anchor, EntryAnchor):
        raise _invalid()
    _validate_reference(anchor.origin_entry_id, anchor.origin_date)
    return f"entry:{anchor.origin_entry_id}:{anchor.origin_date.isoformat()}"


def resolve_entry_identity(
    *, entry_id: UUID, planned_date: date, mapping: EntryOriginMapping | None,
) -> OccurrenceIdentity:
    """planned_date为展开来源日，不是调课后的执行日；首次也须传自映射。

    调用者负责来源真实性、租户/组织/权限和单值映射；不接受名称猜测、
    映射链或当前版本回退。调课、代课消费者保留本结果即可沿用身份。
    """
    _validate_reference(entry_id, planned_date)
    if mapping is None:
        raise WeeklyOccurrenceError("课次来源映射未就绪，请核对显式来源", 409,
                                     "source_not_ready")
    if not isinstance(mapping, EntryOriginMapping):
        raise _invalid()
    _validate_reference(mapping.current_entry_id, mapping.current_date)
    key = _entry_key(mapping.origin)
    if (mapping.current_entry_id, mapping.current_date) != (entry_id, planned_date):
        raise WeeklyOccurrenceError("课次来源映射与当前候选不一致", 409,
                                     "source_not_ready")
    return OccurrenceIdentity(key, None)


def build_extra_identity(
    *, source_id: UUID, origin_date: date, related_origin: EntryAnchor,
) -> OccurrenceIdentity:
    """额外授课须有独立来源对象；延期原课仍走原课映射，不走本入口。

    source_id的授权及真实独立性由来源拥有者验证，键不替代UUIDv7主键、
    数据库唯一约束或并发幂等；本入口不生成来源对象。
    """
    _validate_reference(source_id, origin_date)
    related_key = _entry_key(related_origin)
    return OccurrenceIdentity(f"extra:{source_id}:{origin_date.isoformat()}", related_key)
