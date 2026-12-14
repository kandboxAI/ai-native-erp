from __future__ import annotations

import math
from datetime import datetime, time, timedelta
from uuid import UUID

from app.auth.scope_filters import resolve_write_org_id, scoped_conditions
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, format_display_datetime, local_now
from app.framework.db.session import get_session_context
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as file_service
from app.modules.location.public import require_location, read_location_metadata, selectable_locations, require_location_for_user
from app.modules.patrol import elevator_repository, elevator_service
from app.modules.patrol.elevator_spec import DAILY_ITEMS
from app.modules.patrol.models import PatrolElevatorItem, PatrolPoint, PatrolRecord
from app.modules.patrol.repository import area_condition, record_area_condition, repository
from app.modules.patrol.schemas import PatrolCheckinWrite, PatrolPointListQuery, PatrolPointWrite, PatrolRecordListQuery

PERM_POINT_LIST = "patrol_point:list"
PERM_POINT_CREATE = "patrol_point:create"
PERM_POINT_UPDATE = "patrol_point:update"
PERM_POINT_DELETE = "patrol_point:delete"
PERM_RECORD_LIST = "patrol_record:list"
PERM_RECORD_DETAIL = "patrol_record:detail"
PERM_RECORD_CREATE = "patrol_record:create"
PERM_RECORD_MINE = "patrol_record:mine"
PERM_RECORD_DELETE = "patrol_record:delete"

# 现场照片统一使用文件模块（file-attachment-design.md）
BUSINESS_TYPE = "fac_patrol_record"
SCENE_PHOTO = "patrol_photo"
register_file_scene(SCENE_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=6)

RESULT_LABELS = {"normal": "正常", "abnormal": "异常"}
RANGE_LABELS = {"inside": "范围内", "outside": "范围外"}
DEFAULT_RADIUS_M = 200


def _uuid(value: str, label: str) -> UUID:
    try:
        return UUID(value)
    except (TypeError, ValueError) as exc:
        raise AppException(f"{label}格式不正确") from exc


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6_371_000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    value = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))


def _point_row(row: PatrolPoint, location=None) -> dict:
    return {
        "id": str(row.id),
        "org_id": str(row.org_id),
        "location_id": str(row.location_id) if row.location_id else None,
        "location_name": location.location_name if location else None,
        "point_name": location.location_name if location else row.point_name,
        "location_description": location.location_description if location else row.location_description,
        "latitude": float(location.latitude if location else row.latitude),
        "longitude": float(location.longitude if location else row.longitude),
        "radius_m": row.radius_m,
        "sort_no": row.sort_no,
        "is_active": row.is_active,
        "created_at": format_display_datetime(row.created_at),
    }


def _record_row(row: PatrolRecord, photos: list[dict] | None = None, *, daily=None, items=None) -> dict:
    return {
        "id": str(row.id),
        "point_id": str(row.point_id),
        "point_name": row.point_name_snapshot,
        "location_id": str(row.location_id) if row.location_id else None,
        "point_latitude_snapshot": float(row.point_latitude_snapshot) if row.point_latitude_snapshot is not None else None,
        "point_longitude_snapshot": float(row.point_longitude_snapshot) if row.point_longitude_snapshot is not None else None,
        "radius_m_snapshot": row.radius_m_snapshot,
        "inspector_user_id": str(row.inspector_user_id),
        "inspector_name": row.inspector_name_snapshot,
        "department_id": str(row.department_id) if row.department_id else None,
        "department_name": row.department_name_snapshot,
        "latitude": float(row.latitude),
        "longitude": float(row.longitude),
        "location_accuracy_m": float(row.location_accuracy_m) if row.location_accuracy_m is not None else None,
        "distance_m": float(row.distance_m),
        "range_status_code": row.range_status_code,
        "range_status_label": RANGE_LABELS[row.range_status_code],
        "result_code": row.result_code,
        "result_label": RESULT_LABELS[row.result_code],
        "remark": row.remark,
        "outside_reason": row.outside_reason,
        "device_info": row.device_info,
        "checked_at": format_display_datetime(row.checked_at),
        "photos": photos or [],
        **({"elevator": elevator_service.daily_data(daily, items)} if daily else {}),
    }


class PatrolService:
    def __init__(self, area: str = "logistics"):
        self.area = area

    def permission(self, key: str) -> str:
        return f"student_{key}" if self.area == "student" else key

    def conditions(self, model, user, key):
        return [area_condition(model, self.area), *scoped_conditions(model, user, self.permission(key))]

    async def list_points(self, query: PatrolPointListQuery, user: AuthenticatedUser) -> dict:
        async with get_session_context() as session:
            rows, total = await repository.list_points(
                session, query, self.conditions(PatrolPoint, user, PERM_POINT_LIST)
            )
            items = [_point_row(row, await read_location_metadata(session, row.location_id, row.org_id) if row.location_id else None) for row in rows]
        return {"list": items, "total": total, "page": query.page, "page_size": query.page_size}

    async def active_points(self, user: AuthenticatedUser, *, include_elevators: bool = False) -> dict:
        locations = [item for item in await selectable_locations(user, self.permission(PERM_RECORD_CREATE))
                     if item["coordinate_system_code"] == "gcj02"]
        async with get_session_context() as session:
            settings = await repository.location_settings(session, [(UUID(item["id"]), UUID(item["org_id"])) for item in locations], area=self.area)
            by_location = {}
            for row in settings:
                by_location.setdefault((str(row.location_id), str(row.org_id)), row)
            items = []
            for location in locations:
                row = by_location.get((location["id"], location["org_id"]))
                if row and (not row.is_active or row.deleted_at is not None):
                    continue
                items.append({
                    "id": str(row.id) if row else location["id"],
                    "org_id": location["org_id"], "location_id": location["id"],
                    "location_name": location["location_name"], "point_name": location["location_name"],
                    "latitude": float(location["latitude"]), "longitude": float(location["longitude"]),
                    "radius_m": row.radius_m if row else DEFAULT_RADIUS_M,
                    "sort_no": row.sort_no if row else 0, "is_active": True,
                })
            elevator_options = await elevator_service.mobile_options(session, items, user) if include_elevators and self.area == "logistics" else {}
        items.sort(key=lambda item: (item["sort_no"], item["point_name"], item["id"]))
        return {"list": items, **elevator_options}

    async def _point_location(self, session, location_id, org_id):
        location = await require_location(session, location_id, org_id, for_update=True)
        if location.coordinate_system_code != "gcj02":
            raise AppException("巡查位置必须使用 GCJ-02 坐标，请在统一位置中核对坐标系")
        return location

    async def create_point(self, payload: PatrolPointWrite, user: AuthenticatedUser) -> dict:
        org_id = resolve_write_org_id(user, payload.org_id, self.permission(PERM_POINT_CREATE))
        async with get_session_context() as session:
            location = await self._point_location(session, payload.location_id, org_id)
            if await repository.point_location_exists(session, org_id, location.id, area=self.area):
                raise AppException("该位置已配置巡查，请修改已有配置", status_code=409)
            if await repository.point_name_exists(session, org_id, location.location_name, area=self.area):
                raise AppException("已有同名巡查配置，请关联已有配置或调整统一位置名称", status_code=409)
            row = PatrolPoint(
                org_id=org_id,
                patrol_area_key=self.area,
                latitude=location.latitude, longitude=location.longitude,
                point_name=location.location_name, location_description=location.location_description,
                created_by=user.user_id,
                updated_by=user.user_id,
                **payload.model_dump(exclude={"org_id", "point_name", "location_description"}),
            )
            session.add(row)
            await session.commit()
        return _point_row(row, location)

    async def update_point(self, point_id: str, payload: PatrolPointWrite, user: AuthenticatedUser) -> dict:
        async with get_session_context() as session:
            row = await repository.point(
                session,
                _uuid(point_id, "巡查地点ID"),
                self.conditions(PatrolPoint, user, PERM_POINT_UPDATE),
            )
            if row is None:
                raise AppException("巡查地点不存在", status_code=404)
            org_id = resolve_write_org_id(user, payload.org_id or row.org_id, self.permission(PERM_POINT_UPDATE))
            location = await self._point_location(session, payload.location_id, org_id)
            # 先锁组织/位置，再锁巡查配置，与打卡的锁顺序保持一致。
            row = await repository.point(session, row.id, self.conditions(PatrolPoint, user, PERM_POINT_UPDATE), for_update=True)
            if row is None:
                raise AppException("巡查配置已变化，请刷新后重试", status_code=409)
            if org_id != row.org_id:
                raise AppException("巡查配置的所属组织不能修改")
            if await repository.point_location_exists(session, org_id, location.id, row.id, area=self.area):
                raise AppException("该位置已配置巡查，请修改已有配置", status_code=409)
            if await repository.point_name_exists(session, org_id, location.location_name, row.id, area=self.area):
                raise AppException("已有同名巡查配置，请关联已有配置或调整统一位置名称", status_code=409)
            for key, value in payload.model_dump(exclude={"org_id", "point_name", "location_description"}).items():
                setattr(row, key, value)
            row.latitude, row.longitude = location.latitude, location.longitude
            row.point_name, row.location_description = location.location_name, location.location_description
            row.org_id = org_id
            row.updated_by = user.user_id
            session.add(row)
            await session.commit()
        return _point_row(row, location)

    async def delete_point(self, point_id: str, user: AuthenticatedUser) -> dict:
        async with get_session_context() as session:
            row = await repository.point(
                session,
                _uuid(point_id, "巡查地点ID"),
                self.conditions(PatrolPoint, user, PERM_POINT_DELETE),
                for_update=True,
            )
            if row is None:
                raise AppException("巡查地点不存在", status_code=404)
            row.is_active = False
            row.deleted_at = local_now()
            row.deleted_by = user.user_id
            row.updated_by = user.user_id
            session.add(row)
            await session.commit()
        return {"id": point_id, "deleted": True}

    async def _checkin_point(self, session, payload, user):
        permission = self.permission(PERM_RECORD_CREATE)
        source = await repository.point(session, payload.point_id, self.conditions(PatrolPoint, user, PERM_RECORD_CREATE)) if payload.point_id else None
        if source is not None:
            if not source.is_active or source.location_id is None:
                raise AppException("巡查地点已停用或尚未关联统一位置")
            if payload.location_id and payload.location_id != source.location_id:
                raise AppException("巡查位置已变化，请重新选择", status_code=409)
            location_id = source.location_id
        else:
            if payload.location_id and payload.point_id and payload.location_id != payload.point_id:
                raise AppException("巡查配置已失效，请重新选择", status_code=409)
            location_id = payload.location_id or payload.point_id
        location = await require_location_for_user(session, location_id, user, permission, for_update=True)
        if location.coordinate_system_code != "gcj02":
            raise AppException("巡查位置必须使用 GCJ-02 坐标")
        if source is not None:
            current = await repository.point(session, source.id, self.conditions(PatrolPoint, user, PERM_RECORD_CREATE), for_update=True)
            if current is None or current.location_id != location.id or not current.is_active:
                raise AppException("巡查配置已变化，请重新选择", status_code=409)
        point = await repository.point_for_location(session, location.id, location.org_id, area=self.area, for_update=True)
        if point is not None:
            if not point.is_active or point.deleted_at is not None:
                raise AppException("该位置已停用巡查，请选择其他位置")
            return point, location
        # 首次打卡时建立内部兼容关联；GET 选项不写库，无需管理员预先配置。
        name = location.location_name
        if await repository.point_name_exists(session, location.org_id, name, area=self.area):
            name = f"{name[:89]} [{location.id}]"
        point = PatrolPoint(org_id=location.org_id, location_id=location.id, patrol_area_key=self.area,
            point_name=name, location_description=location.location_description,
            latitude=location.latitude, longitude=location.longitude, radius_m=DEFAULT_RADIUS_M,
            created_by=user.user_id, updated_by=user.user_id)
        repository.add(session, point)
        await session.flush()
        return point, location

    async def check_in(self, payload: PatrolCheckinWrite, user: AuthenticatedUser) -> dict:
        now = local_now()
        elevator = payload.elevator
        if elevator is not None and self.area != "logistics":
            raise AppException("请从后勤巡查入口提交电梯记录")
        result_code = payload.result_code
        daily = None
        items = {}
        async with get_session_context() as session:
            point, location = await self._checkin_point(session, payload, user)
            if elevator:
                daily = await elevator_service.prepare_daily(session, elevator, location, user, now)
                result_code = "abnormal" if any(code != "normal" for code in elevator.results.values()) else "normal"
            elif await repository.recent_duplicate(session, user.user_id, point.id, now - timedelta(minutes=5)):
                raise AppException("5分钟内已在该地点打卡，请勿重复提交", status_code=409)

            distance = round(
                haversine_distance_m(
                    float(location.latitude),
                    float(location.longitude),
                    payload.latitude,
                    payload.longitude,
                ),
                2,
            )
            range_status = "inside" if distance <= point.radius_m else "outside"
            if result_code == "abnormal" and not payload.remark:
                raise AppException("巡查结果为异常时必须填写异常说明")
            if range_status == "outside" and not payload.outside_reason:
                raise AppException("超出打卡范围时必须填写范围外原因")

            department_name = await repository.department_name(session, user.department_id)
            record = PatrolRecord(
                org_id=point.org_id,
                point_id=point.id,
                location_id=location.id,
                point_latitude_snapshot=location.latitude,
                point_longitude_snapshot=location.longitude,
                radius_m_snapshot=point.radius_m,
                point_name_snapshot=location.location_name,
                inspector_user_id=user.user_id,
                inspector_name_snapshot=(
                    (user.display_name or "未登记姓名") if daily
                    else (user.display_name or user.email or "未知人员")
                )[:128],
                department_id=user.department_id,
                department_name_snapshot=department_name,
                latitude=payload.latitude,
                longitude=payload.longitude,
                location_accuracy_m=payload.location_accuracy_m,
                distance_m=distance,
                range_status_code=range_status,
                result_code=result_code,
                remark=payload.remark,
                outside_reason=payload.outside_reason if range_status == "outside" else None,
                device_info=payload.device_info,
                checked_at=now,
                created_by=user.user_id,
                updated_by=user.user_id,
            )
            session.add(record)
            await session.flush()
            if daily:
                daily.record_id = record.id
                session.add(daily)
                await session.flush()
                for key, name in DAILY_ITEMS.items():
                    item = PatrolElevatorItem(
                        daily_id=daily.id, org_id=daily.org_id, item_key=key,
                        item_name_snapshot=name, result_code=elevator.results[key],
                        created_by=user.user_id, updated_by=user.user_id,
                    )
                    items[key] = item
                    session.add(item)
            await file_service.bind(
                session, payload.photo_ids, user=user, org_id=point.org_id, scene_code=SCENE_PHOTO,
                business_type_code=BUSINESS_TYPE, business_id=record.id,
            )
            if daily and result_code == "abnormal":
                from .elevator_cycle_service import create_hazard_in_session
                from .elevator_cycle_schemas import HazardWrite
                await session.flush()
                metadata = {intent.item_key: intent for intent in elevator.hazards}
                for key, item in items.items():
                    if item.result_code == "normal":
                        continue
                    intent = metadata.get(key)
                    await create_hazard_in_session(session, user, HazardWrite(
                        daily_item_id=item.id,
                        description=(intent.description if intent else None) or payload.remark,
                        risk_level_code=intent.risk_level_code if intent else "unassessed",
                    ), inline=True)
            await session.commit()
            photos = await file_service.items_for_business(session, BUSINESS_TYPE, [record.id])
        return _record_row(record, photos[record.id], daily=daily, items=items)

    @staticmethod
    def _period(query: PatrolRecordListQuery) -> tuple[datetime | None, datetime | None]:
        start_at = datetime.combine(query.date_from, time.min, LOCAL_TIMEZONE) if query.date_from else None
        end_at = datetime.combine(query.date_to + timedelta(days=1), time.min, LOCAL_TIMEZONE) if query.date_to else None
        if start_at and end_at and start_at >= end_at:
            raise AppException("结束日期不能早于开始日期")
        return start_at, end_at

    async def list_records(self, query: PatrolRecordListQuery, user: AuthenticatedUser, *, mine: bool = False, include_elevators: bool = False) -> dict:
        start_at, end_at = self._period(query)
        conditions = [record_area_condition(self.area)] if mine else self.conditions(PatrolRecord, user, PERM_RECORD_LIST)
        if self.area == "logistics" and not include_elevators:
            conditions.append(elevator_repository.ordinary_record_condition())
        elif self.area == "logistics" and query.inspection_kind:
            ordinary = elevator_repository.ordinary_record_condition()
            conditions.append(ordinary if query.inspection_kind == "ordinary" else ~ordinary)
        async with get_session_context() as session:
            rows, total = await repository.list_records(
                session,
                query,
                conditions,
                inspector_user_id=user.user_id if mine else None,
                start_at=start_at,
                end_at=end_at,
            )
            photos = await file_service.items_for_business(session, BUSINESS_TYPE, [row.id for row in rows])
            days = await elevator_repository.daily_by_record(session, rows) if include_elevators else {}
        return {
            "list": [_record_row(row, photos.get(row.id), daily=days.get(row.id)) for row in rows],
            "total": total,
            "page": query.page,
            "page_size": query.page_size,
        }

    async def record_detail(self, record_id: str, user: AuthenticatedUser, *, mine: bool = False, elevator_detail: bool = False) -> dict:
        conditions = [record_area_condition(self.area), PatrolRecord.inspector_user_id == user.user_id] if mine else self.conditions(PatrolRecord, user, PERM_RECORD_DETAIL)
        if self.area == "logistics" and not elevator_detail:
            conditions.append(elevator_repository.ordinary_record_condition())
        async with get_session_context() as session:
            row = await repository.record(session, _uuid(record_id, "巡查记录ID"), conditions)
            if row is None:
                raise AppException("巡查记录不存在", status_code=404)
            photos = await file_service.items_for_business(session, BUSINESS_TYPE, [row.id])
            days = await elevator_repository.daily_by_record(session, [row]) if elevator_detail else {}
            day = days.get(row.id)
            items = None
            if day and elevator_detail:
                items = (await elevator_repository.items_by_daily(session, [day])).get(day.id, {})
        return _record_row(row, photos.get(row.id), daily=day, items=items)

    async def delete_record(self, record_id: str, user: AuthenticatedUser) -> dict:
        async with get_session_context() as session:
            row = await repository.record(
                session,
                _uuid(record_id, "巡查记录ID"),
                self.conditions(PatrolRecord, user, PERM_RECORD_DELETE),
            )
            if row is None:
                raise AppException("巡查记录不存在", status_code=404)
            if self.area == "logistics" and await elevator_repository.daily_by_record(session, [row]):
                raise AppException("电梯日管控记录须作废并填写原因", status_code=409)
            await file_service.delete_for_business(session, BUSINESS_TYPE, row.id)
            await repository.hard_delete_record(session, row)
            await session.commit()
        return {"id": record_id, "deleted": True}

service = PatrolService()
student_service = PatrolService("student")


async def _can_read_patrol_files(session, user: AuthenticatedUser, record_id: UUID) -> bool:
    """巡查照片：有巡查记录查询权限且在数据范围内，或是本人的打卡记录。"""
    for handler in (service, student_service):
        for permission in (PERM_RECORD_DETAIL, PERM_RECORD_LIST, PERM_RECORD_MINE):
            if handler.permission(permission) not in user.permissions:
                continue
            conditions = handler.conditions(PatrolRecord, user, permission) if permission != PERM_RECORD_MINE else [
                record_area_condition(handler.area), PatrolRecord.inspector_user_id == user.user_id,
            ]
            if await repository.record(session, record_id, conditions) is not None:
                return True
    return False


register_file_access(BUSINESS_TYPE, _can_read_patrol_files)

__all__ = [
    "PERM_POINT_CREATE",
    "PERM_POINT_DELETE",
    "PERM_POINT_LIST",
    "PERM_POINT_UPDATE",
    "PERM_RECORD_CREATE",
    "PERM_RECORD_DELETE",
    "PERM_RECORD_DETAIL",
    "PERM_RECORD_LIST",
    "PERM_RECORD_MINE",
    "haversine_distance_m",
    "service",
]

