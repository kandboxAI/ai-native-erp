"""实训室管理（需求 18 / 批次 P2-3）的 SQL/ORM 层。

分层约定：本模块只做取数与落库，**不做业务判定**；口径与编排在 `lab_service.py`。

建模要点：
- 实训室本体仍是 `edu_room`（`room_type_code` 取 `training_room` / `computer_lab`），
  `edu_res_lab` 只存实训室专属属性，与 `edu_room` 一对一；对外一律以 **`edu_res_lab.id`（lab_id）**
  作实训室标识，`room_id` 用于已有场地关联，不与 `lab_id` 混用。
- 「50 台中多少台可用」由 `edu_res_lab_device.status_code` 聚合得出，不额外存冗余计数。
- 故障登记后同步建 `tkt_repair_order`，`repair_order_id` 回填。

数据范围：四张表都有 `org_id` 与 `deleted_at`，统一走 `scoped_conditions(..., PERM)`。
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.scope_filters import scoped_conditions
from app.auth.schemas import AuthenticatedUser
from app.modules.dictionary.models import SysDict
from app.modules.dictionary_item.models import SysDictItem
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg
from app.modules.user_profile.models import SysUser

from .models import (
    EduResLab,
    EduResLabDevice,
    EduResLabFault,
    EduResLabUsage,
    EduRoom,
    EduTimeSlot,
)

PERM = "education:lab:view"

# 实训室对应的场地类型：只有这两类场地才允许建实训室档案。
LAB_ROOM_TYPES: tuple[str, ...] = ("training_room", "computer_lab")

# 「可用」= 这几档设备状态之外的一律计入不可用（停用与报废也算不可用）。
AVAILABLE_DEVICE_STATUS = ("available",)
# 未闭环故障：这几档以外的故障视为已闭环。
OPEN_FAULT_STATUS = ("reported", "accepted", "repairing", "waiting_parts", "pending_acceptance")


async def dictionaries(session: AsyncSession, code: str) -> list[dict[str, str]]:
    """字典取值（`{value, label}`），供前端下拉与后端标签回填共用。"""
    rows = (
        await session.exec(
            select(SysDictItem.item_code, SysDictItem.item_name)
            .join(SysDict, SysDict.id == SysDictItem.dict_id)
            .where(
                SysDict.dict_code == code,
                SysDict.is_active.is_(True),
                SysDict.deleted_at.is_(None),
                SysDictItem.is_active.is_(True),
                SysDictItem.deleted_at.is_(None),
            )
            .order_by(SysDictItem.sort_no)
        )
    ).all()
    return [{"value": row[0], "label": row[1]} for row in rows]


async def label_map(session: AsyncSession, code: str) -> dict[str, str]:
    """字典的 `code → 中文名` 映射，用于列表行回填 `*_label`。"""
    return {item["value"]: item["label"] for item in await dictionaries(session, code)}


async def org_ids_of(user: AuthenticatedUser) -> list[UUID]:
    """当前用户可写的组织集合（写组织 + 可访问组织）。"""
    return sorted({UUID(str(value)) for value in [user.org_id, *user.org_ids] if value}, key=str)


def _keyword_condition(keyword: str | None, expressions: list[Any]) -> list[Any]:
    text = (keyword or "").strip()
    if not text:
        return []
    like = f"%{text}%"
    return [or_(*[expression.like(like) for expression in expressions])]


# ───────── 取数 ─────────


async def labs(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    permission: str = PERM,
    keyword: str | None = None,
) -> list[tuple[EduResLab, EduRoom]]:
    """实训室档案（连场地本体）；按 `lab_no` 排序。"""
    conditions = [
        EduResLab.deleted_at.is_(None),
        EduRoom.deleted_at.is_(None),
        *scoped_conditions(EduResLab, user, permission),
        *_keyword_condition(keyword, [EduResLab.lab_no, EduRoom.room_no, EduRoom.room_name, EduResLab.building_name]),
    ]
    rows = (
        await session.exec(
            select(EduResLab, EduRoom)
            .join(EduRoom, EduRoom.id == EduResLab.room_id)
            .where(*conditions)
            .order_by(EduResLab.lab_no)
        )
    ).all()
    return [(row[0], row[1]) for row in rows]


async def devices(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    permission: str = PERM,
    room_ids: list[UUID] | None = None,
) -> list[EduResLabDevice]:
    conditions = [EduResLabDevice.deleted_at.is_(None), *scoped_conditions(EduResLabDevice, user, permission)]
    if room_ids is not None:
        conditions.append(EduResLabDevice.room_id.in_(room_ids))
    return list(
        (
            await session.exec(
                select(EduResLabDevice).where(*conditions).order_by(EduResLabDevice.room_id, EduResLabDevice.machine_no)
            )
        ).all()
    )


async def usages(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    permission: str = PERM,
    room_ids: list[UUID] | None = None,
) -> list[EduResLabUsage]:
    conditions = [EduResLabUsage.deleted_at.is_(None), *scoped_conditions(EduResLabUsage, user, permission)]
    if room_ids is not None:
        conditions.append(EduResLabUsage.room_id.in_(room_ids))
    return list(
        (
            await session.exec(
                select(EduResLabUsage).where(*conditions).order_by(EduResLabUsage.created_at.desc())
            )
        ).all()
    )


async def faults(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    permission: str = PERM,
    room_ids: list[UUID] | None = None,
) -> list[EduResLabFault]:
    conditions = [EduResLabFault.deleted_at.is_(None), *scoped_conditions(EduResLabFault, user, permission)]
    if room_ids is not None:
        conditions.append(EduResLabFault.room_id.in_(room_ids))
    return list(
        (
            await session.exec(select(EduResLabFault).where(*conditions).order_by(EduResLabFault.reported_at.desc()))
        ).all()
    )


async def device_status_counts(session: AsyncSession, user: AuthenticatedUser) -> dict[UUID, dict[str, int]]:
    """按场地聚合设备状态数量：`{room_id: {status_code: n}}`。"""
    rows = (
        await session.exec(
            select(EduResLabDevice.room_id, EduResLabDevice.status_code, func.count())
            .where(EduResLabDevice.deleted_at.is_(None), *scoped_conditions(EduResLabDevice, user, PERM))
            .group_by(EduResLabDevice.room_id, EduResLabDevice.status_code)
        )
    ).all()
    result: dict[UUID, dict[str, int]] = {}
    for room_id, status_code, count in rows:
        result.setdefault(UUID(str(room_id)), {})[status_code] = int(count or 0)
    return result


async def usage_rows_by_room(session: AsyncSession, user: AuthenticatedUser) -> dict[UUID, list[EduResLabUsage]]:
    grouped: dict[UUID, list[EduResLabUsage]] = {}
    for row in await usages(session, user):
        grouped.setdefault(UUID(str(row.room_id)), []).append(row)
    return grouped


async def fault_open_counts(session: AsyncSession, user: AuthenticatedUser) -> dict[UUID, int]:
    rows = (
        await session.exec(
            select(EduResLabFault.room_id, func.count())
            .where(
                EduResLabFault.deleted_at.is_(None),
                EduResLabFault.status_code.in_(OPEN_FAULT_STATUS),
                *scoped_conditions(EduResLabFault, user, PERM),
            )
            .group_by(EduResLabFault.room_id)
        )
    ).all()
    return {UUID(str(room_id)): int(count or 0) for room_id, count in rows}


async def average_repair_hours(session: AsyncSession, user: AuthenticatedUser) -> float | None:
    """已完成故障的平均维修时长（上报 → 完成），单位小时；无样本返回 None。"""
    rows = (
        await session.exec(
            select(EduResLabFault.reported_at, EduResLabFault.completed_at).where(
                EduResLabFault.deleted_at.is_(None),
                EduResLabFault.completed_at.is_not(None),
                *scoped_conditions(EduResLabFault, user, PERM),
            )
        )
    ).all()
    spans = [
        (completed - reported).total_seconds() / 3600
        for reported, completed in rows
        if reported is not None and completed is not None and completed >= reported
    ]
    if not spans:
        return None
    return round(sum(spans) / len(spans), 1)


async def org_names(session: AsyncSession, org_ids: list[UUID]) -> dict[UUID, str]:
    ids = {UUID(str(value)) for value in org_ids if value}
    if not ids:
        return {}
    rows = (await session.exec(select(SysOrg.id, SysOrg.org_name).where(SysOrg.id.in_(ids)))).all()
    return {UUID(str(row[0])): row[1] for row in rows}


# ───────── 单条读取 ─────────


async def get_lab(session: AsyncSession, lab_id: UUID, user: AuthenticatedUser, *, permission: str = PERM, for_update: bool = False) -> EduResLab | None:
    statement = select(EduResLab).where(
        EduResLab.id == lab_id, EduResLab.deleted_at.is_(None), *scoped_conditions(EduResLab, user, permission)
    )
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return (await session.exec(statement)).first()


async def get_lab_by_room(session: AsyncSession, room_id: UUID) -> EduResLab | None:
    return (
        await session.exec(select(EduResLab).where(EduResLab.room_id == room_id, EduResLab.deleted_at.is_(None)))
    ).first()


async def get_room(session: AsyncSession, room_id: UUID) -> EduRoom | None:
    return (
        await session.exec(select(EduRoom).where(EduRoom.id == room_id, EduRoom.deleted_at.is_(None)))
    ).first()


async def get_device(session: AsyncSession, device_id: UUID, user: AuthenticatedUser, *, permission: str = PERM, for_update: bool = False) -> EduResLabDevice | None:
    statement = select(EduResLabDevice).where(
        EduResLabDevice.id == device_id,
        EduResLabDevice.deleted_at.is_(None),
        *scoped_conditions(EduResLabDevice, user, permission),
    )
    if for_update:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


async def get_fault(session: AsyncSession, fault_id: UUID, user: AuthenticatedUser, *, permission: str = PERM, for_update: bool = False) -> EduResLabFault | None:
    statement = select(EduResLabFault).where(
        EduResLabFault.id == fault_id,
        EduResLabFault.deleted_at.is_(None),
        *scoped_conditions(EduResLabFault, user, permission),
    )
    if for_update:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


def repair_source_condition():
    """工单来源只读契约；外层工单查询负责权限及组织范围。"""
    from app.modules.repair_order.models import LogRepairOrder

    return select(EduResLabFault.id).where(
        EduResLabFault.repair_order_id == LogRepairOrder.id,
        EduResLabFault.org_id == LogRepairOrder.org_id,
        EduResLabFault.deleted_at.is_(None),
    ).exists()


async def fault_for_repair(session, order_id: UUID, org_id: UUID) -> EduResLabFault | None:
    """事务回传专用：上游已锁定并授权工单，仅投影同组织且未删除的关联故障。"""
    return (await session.exec(select(EduResLabFault).where(
        EduResLabFault.repair_order_id == order_id,
        EduResLabFault.org_id == org_id,
        EduResLabFault.deleted_at.is_(None),
    ).with_for_update())).first()


async def device_for_repair(session, device_id: UUID, org_id: UUID) -> EduResLabDevice | None:
    return (await session.exec(select(EduResLabDevice).where(
        EduResLabDevice.id == device_id, EduResLabDevice.org_id == org_id,
        EduResLabDevice.deleted_at.is_(None),
    ).with_for_update())).first()


async def other_open_fault(session, device_id: UUID, fault_id: UUID) -> EduResLabFault | None:
    return (await session.exec(select(EduResLabFault).where(
        EduResLabFault.device_id == device_id, EduResLabFault.id != fault_id,
        EduResLabFault.deleted_at.is_(None),
        EduResLabFault.status_code.in_(OPEN_FAULT_STATUS),
    ).order_by(EduResLabFault.reported_at.desc()))).first()


async def open_facility_fault(session, room_id: UUID, device_name: str, fault_type: str) -> EduResLabFault | None:
    """调用方已锁定并授权实训室，同一公共设施同类未结故障禁止重复报单。"""
    return (await session.exec(select(EduResLabFault).where(
        EduResLabFault.room_id == room_id, EduResLabFault.target_type_code == "facility",
        EduResLabFault.device_name_snapshot == device_name,
        EduResLabFault.fault_type_code == fault_type,
        EduResLabFault.deleted_at.is_(None), EduResLabFault.status_code.in_(OPEN_FAULT_STATUS),
    ))).first()


async def lock_fault_number(session, org_id: UUID) -> None:
    await session.exec(select(func.pg_advisory_xact_lock(func.hashtext(
        func.concat(func.current_schema(), ":edu_res_lab_fault:", str(org_id))
    ))))


async def can_read_repair(session, order_id: UUID, user: AuthenticatedUser, org_id: UUID) -> bool:
    if PERM not in user.permissions:
        return False
    return (await session.exec(select(EduResLabFault.id).where(
        EduResLabFault.repair_order_id == order_id,
        EduResLabFault.org_id == org_id,
        EduResLabFault.deleted_at.is_(None),
        *scoped_conditions(EduResLabFault, user, PERM),
    ))).first() is not None


async def get_usage(session: AsyncSession, usage_id: UUID, user: AuthenticatedUser, *, permission: str = PERM) -> EduResLabUsage | None:
    statement = select(EduResLabUsage).where(
        EduResLabUsage.id == usage_id,
        EduResLabUsage.deleted_at.is_(None),
        *scoped_conditions(EduResLabUsage, user, permission),
    )
    return (await session.exec(statement)).first()


async def room_ids_of_labs(session: AsyncSession, lab_ids: list[UUID]) -> dict[UUID, UUID]:
    """`lab_id → room_id`（只取未删除的档案）。"""
    ids = {UUID(str(value)) for value in lab_ids if value}
    if not ids:
        return {}
    rows = (await session.exec(select(EduResLab.id, EduResLab.room_id).where(EduResLab.id.in_(ids), EduResLab.deleted_at.is_(None)))).all()
    return {UUID(str(row[0])): UUID(str(row[1])) for row in rows}


async def lab_ids_of_rooms(session: AsyncSession, room_ids: list[UUID]) -> dict[UUID, UUID]:
    """`room_id → lab_id`。"""
    ids = {UUID(str(value)) for value in room_ids if value}
    if not ids:
        return {}
    rows = (await session.exec(select(EduResLab.id, EduResLab.room_id).where(EduResLab.room_id.in_(ids), EduResLab.deleted_at.is_(None)))).all()
    return {UUID(str(row[1])): UUID(str(row[0])) for row in rows}


# ───────── 用户与人员 ─────────


async def user_profile(session: AsyncSession, user_id: UUID) -> tuple[SysUser | None, MdPerson | None]:
    """当前账号 + 对应自然人（取姓名与联系方式用）。"""
    row = (
        await session.exec(
            select(SysUser, MdPerson)
            .outerjoin(MdPerson, MdPerson.user_id == SysUser.id)
            .where(SysUser.id == user_id, SysUser.deleted_at.is_(None))
        )
    ).first()
    if not row:
        return None, None
    return row[0], row[1]


async def mobile_of_person(session: AsyncSession, party_id: UUID | None) -> str | None:
    """自然人的主手机号；没有则返回 None，由上报表单提示补填。"""
    if party_id is None:
        return None
    from app.modules.masterdata.models import MdPersonContact

    row = (
        await session.exec(
            select(MdPersonContact.contact_value)
            .where(
                MdPersonContact.party_id == party_id,
                MdPersonContact.contact_type_code == "mobile",
                MdPersonContact.deleted_at.is_(None),
            )
            .order_by(MdPersonContact.is_primary.desc(), MdPersonContact.created_at)
            .limit(1)
        )
    ).first()
    return row or None


# ───────── 唯一性校验 ─────────


async def lab_no_taken(session: AsyncSession, org_id: UUID, lab_no: str, *, exclude_id: UUID | None = None) -> bool:
    conditions = [
        EduResLab.org_id == org_id,
        EduResLab.lab_no == lab_no,
        EduResLab.deleted_at.is_(None),
    ]
    if exclude_id is not None:
        conditions.append(EduResLab.id != exclude_id)
    return (await session.exec(select(EduResLab.id).where(*conditions))).first() is not None


async def room_no_taken(session: AsyncSession, org_id: UUID, room_no: str, *, exclude_id: UUID | None = None) -> bool:
    conditions = [EduRoom.org_id == org_id, EduRoom.room_no == room_no, EduRoom.deleted_at.is_(None)]
    if exclude_id is not None:
        conditions.append(EduRoom.id != exclude_id)
    return (await session.exec(select(EduRoom.id).where(*conditions))).first() is not None


async def asset_no_taken(session: AsyncSession, org_id: UUID, asset_no: str, *, exclude_id: UUID | None = None) -> bool:
    conditions = [
        EduResLabDevice.org_id == org_id,
        EduResLabDevice.asset_no == asset_no,
        EduResLabDevice.deleted_at.is_(None),
    ]
    if exclude_id is not None:
        conditions.append(EduResLabDevice.id != exclude_id)
    return (await session.exec(select(EduResLabDevice.id).where(*conditions))).first() is not None


async def other_room_has_lab(session: AsyncSession, room_id: UUID, *, exclude_lab_id: UUID | None = None) -> bool:
    """场地是否已被别的实训室档案占用（一人一档）。"""
    conditions = [EduResLab.room_id == room_id, EduResLab.deleted_at.is_(None)]
    if exclude_lab_id is not None:
        conditions.append(EduResLab.id != exclude_lab_id)
    return (await session.exec(select(EduResLab.id).where(*conditions))).first() is not None


# ───────── 使用安排冲突 ─────────


async def time_slots(session: AsyncSession, user: AuthenticatedUser) -> dict[int, tuple[time, time]]:
    """`edu_time_slot` 的 `sort_no → (开始, 结束)`。

    节次是不带时刻的（「1-2 节」），要判断固定教学与临时使用是否撞车，
    必须先把节次换算成时刻——`edu_time_slot` 就是这张对照表。
    """
    rows = (
        await session.exec(
            select(EduTimeSlot.sort_no, EduTimeSlot.start_time, EduTimeSlot.end_time).where(
                EduTimeSlot.deleted_at.is_(None),
                EduTimeSlot.is_active.is_(True),
                EduTimeSlot.is_teaching.is_(True),
                *scoped_conditions(EduTimeSlot, user, PERM),
            )
        )
    ).all()
    return {int(row[0]): (row[1], row[2]) for row in rows}


def parse_session_range(value: str | None) -> list[int]:
    """`"1-2"` / `"1-2节"` / `"3"` → `[1, 2]` / `[3]`。"""
    text = (value or "").strip().removesuffix("节")
    if not text:
        return []
    if "-" in text:
        head, _, tail = text.partition("-")
        try:
            start, end = int(head.strip()), int(tail.strip())
        except ValueError:
            return []
        if start > end:
            start, end = end, start
        return list(range(start, end + 1))
    try:
        return [int(text)]
    except ValueError:
        return []


def _slot_bounds(session_range: str | None, slots: dict[int, tuple[time, time]]) -> tuple[time, time] | None:
    """节次范围 → 时刻区间；任一节次查不到时刻时返回 None（由调用方按保守策略处理）。"""
    numbers = parse_session_range(session_range)
    if not numbers:
        return None
    spans = [slots.get(number) for number in numbers]
    if any(span is None for span in spans):
        return None
    starts = [span[0] for span in spans if span]  # type: ignore[index]
    ends = [span[1] for span in spans if span]  # type: ignore[index]
    return min(starts), max(ends)


def _bounds_of(row: EduResLabUsage, slots: dict[int, tuple[time, time]]) -> tuple[time, time] | None:
    """一条使用安排占用的时刻区间：临时使用直接取起止时间，固定教学按节次换算。"""
    if row.usage_type_code == "fixed" and row.start_time is None:
        return _slot_bounds(row.session_range, slots)
    if row.start_time is None or row.end_time is None:
        return None
    return row.start_time, row.end_time


async def usage_conflicts(
    session: AsyncSession,
    user: AuthenticatedUser,
    *,
    room_id: UUID,
    usage_type_code: str,
    start_date: date | None,
    end_date: date | None,
    use_date: date | None,
    weekday: int | None,
    session_range: str | None,
    start_time: time | None,
    end_time: time | None,
    exclude_id: UUID | None = None,
) -> list[EduResLabUsage]:
    """同一实训室、同一时段是否已被占用。

    规则（三种组合各自比较，固定教学与临时使用必须互查，否则「临时借用」会撞上「固定排课」）：
    - 固定 × 固定：星期相同 + 日期区间相交 + 节次时刻区间相交；
    - 固定 × 临时：临时日期落在固定区间内、且星期相同 + 时刻区间相交；
    - 临时 × 临时：同一天 + 时刻区间相交。

    节次换算不出时刻时（`edu_time_slot` 缺该节次）**按冲突处理**：
    宁可让教务多确认一次，也不能把真实冲突放过去。
    """
    conditions: list[Any] = [EduResLabUsage.room_id == room_id, EduResLabUsage.deleted_at.is_(None)]
    if exclude_id is not None:
        conditions.append(EduResLabUsage.id != exclude_id)
    rows = list((await session.exec(select(EduResLabUsage).where(*conditions))).all())
    if not rows:
        return []

    slots = await time_slots(session, user)
    candidate = _TempUsage(
        usage_type_code=usage_type_code,
        start_date=start_date,
        end_date=end_date,
        use_date=use_date,
        weekday=weekday,
        session_range=session_range,
        start_time=start_time,
        end_time=end_time,
    )
    candidate_bounds = _bounds_of(candidate, slots)  # type: ignore[arg-type]

    conflicts: list[EduResLabUsage] = []
    for row in rows:
        row_bounds = _bounds_of(row, slots)
        if candidate_bounds is None or row_bounds is None:
            # 时刻无法确定：只要日期可能相交就算冲突（保守策略）
            if _dates_may_clash(candidate, row):
                conflicts.append(row)
            continue
        if not _times_overlap(candidate_bounds[0], candidate_bounds[1], row_bounds[0], row_bounds[1]):
            continue
        if candidate.usage_type_code == "fixed" and row.usage_type_code == "fixed":
            if (candidate.weekday or 0) == (row.weekday or 0) and _ranges_overlap(
                candidate.start_date, candidate.end_date, row.start_date, row.end_date
            ):
                conflicts.append(row)
        elif candidate.usage_type_code == "temporary" and row.usage_type_code == "temporary":
            if candidate.use_date is not None and candidate.use_date == row.use_date:
                conflicts.append(row)
        elif candidate.usage_type_code == "fixed":
            # 候选是固定教学，比对临时使用：临时日期要落在固定区间内且星期相同
            if (
                row.use_date is not None
                and _date_in_range(row.use_date, candidate.start_date, candidate.end_date)
                and (candidate.weekday or 0) == _weekday_of(row.use_date)
            ):
                conflicts.append(row)
        else:  # 候选是临时使用，比对固定教学
            if (
                candidate.use_date is not None
                and (row.weekday or 0) == _weekday_of(candidate.use_date)
                and _date_in_range(candidate.use_date, row.start_date, row.end_date)
            ):
                conflicts.append(row)
    return conflicts


class _TempUsage:
    """把「待保存的使用安排」包装成与 ORM 行同名的属性，便于共用比较函数。"""

    __slots__ = ("usage_type_code", "start_date", "end_date", "use_date", "weekday", "session_range", "start_time", "end_time")

    def __init__(self, **kwargs: Any) -> None:
        for key in self.__slots__:
            setattr(self, key, kwargs.get(key))


def _dates_may_clash(candidate: Any, row: EduResLabUsage) -> bool:
    """时刻不可比时的降级判断：只看星期与日期是否可能相交。"""
    if candidate.usage_type_code == "fixed" and row.usage_type_code == "fixed":
        return (candidate.weekday or 0) == (row.weekday or 0) and _ranges_overlap(
            candidate.start_date, candidate.end_date, row.start_date, row.end_date
        )
    if candidate.usage_type_code == "temporary" and row.usage_type_code == "temporary":
        return candidate.use_date is not None and candidate.use_date == row.use_date
    if candidate.usage_type_code == "temporary":
        return (
            candidate.use_date is not None
            and (row.weekday or 0) == _weekday_of(candidate.use_date)
            and _date_in_range(candidate.use_date, row.start_date, row.end_date)
        )
    return row.use_date is not None and _date_in_range(row.use_date, candidate.start_date, candidate.end_date)


def _ranges_overlap(a_start: date | None, a_end: date | None, b_start: date | None, b_end: date | None) -> bool:
    """两个日期区间是否相交；任一端为空视为「长期有效」，与任何区间都相交。"""
    if a_start is None or a_end is None or b_start is None or b_end is None:
        return True
    return a_start <= b_end and b_start <= a_end


def _date_in_range(day: date, start: date | None, end: date | None) -> bool:
    if start is None or end is None:
        return True
    return start <= day <= end


def _times_overlap(a_start: time, a_end: time, b_start: time, b_end: time) -> bool:
    return a_start < b_end and b_start < a_end


def _weekday_of(day: date) -> int:
    """ISO 星期：1=周一 … 7=周日。"""
    return day.isoweekday()


# 供服务层复用的日期区间判断（避免在服务层重复实现一套）
date_in_range = _date_in_range
weekday_of = _weekday_of
