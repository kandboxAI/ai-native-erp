from calendar import monthrange
from datetime import date

from sqlalchemy.exc import IntegrityError

from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context

from .plate_count_models import CanteenPlateCount
from .plate_count_repository import repository
from .plate_count_schemas import PlateCountReportQuery, PlateCountWrite

EXPORT_LIMIT = 10_000


def ensure_today(day: date):
    today = local_now().date()
    if day < today:
        raise AppException("历史点盘记录已归档，不能补报或修改", status_code=403)
    if day > today:
        raise AppException("只能填报当天的盘子总数，不能填报未来日期", status_code=422)


def serialize_record(row):
    return {
        "id": str(row.id), "service_date": row.service_date.isoformat(),
        "meal_type_code": row.meal_type_code, "plate_count": row.plate_count,
        "revision": row.revision, "updated_at": row.updated_at.isoformat(),
    }


def current_org(current_user, permission):
    if current_user.org_id is None:
        raise AppException("请先绑定所属组织后再使用食堂点盘功能", status_code=403)
    return ensure_org_access(current_user, current_user.org_id, permission)


class PlateCountService:
    async def report(self, query: PlateCountReportQuery, current_user, *, exporting=False):
        today = local_now().date()
        date_to = query.date_to or today
        date_from = query.date_from or date_to.replace(day=1)
        if date_from > date_to:
            raise AppException("开始日期不能晚于结束日期", status_code=422)
        async with get_session_context() as session:
            rows, total = await repository.report(
                session, current_user, date_from, date_to,
                page=1 if exporting else query.page,
                page_size=EXPORT_LIMIT + 1 if exporting else query.page_size,
                exporting=exporting,
            )
        if exporting and total > EXPORT_LIMIT:
            raise AppException("导出结果超过10000条，请缩小日期范围", status_code=422)
        for row in rows:
            row["id"] = f"{row['org_id']}:{row['service_date'].isoformat()}"
            row["org_id"] = str(row["org_id"])
            row["is_archived"] = row["service_date"] < today
            row["service_date"] = row["service_date"].isoformat()
        return {"items": rows, "total": total, "page": query.page, "page_size": query.page_size}

    async def day(self, day: date, current_user):
        org_id = current_org(current_user, "canteen_plate_count:list")
        async with get_session_context() as session:
            rows = await repository.records(session, current_user, org_id, day, day)
        today = local_now().date()
        return {
            "service_date": day.isoformat(), "org_id": str(org_id),
            "records": [serialize_record(row) for row in rows],
            "total_count": sum(row.plate_count for row in rows),
            "reported_meals": len(rows),
            "is_archived": day < today,
            "is_editable": day == today,
        }

    async def month(self, month: str, current_user):
        try:
            first = date.fromisoformat(f"{month}-01")
            last = first.replace(day=monthrange(first.year, first.month)[1])
        except ValueError as exc:
            raise AppException("统计月份格式不正确，请使用 YYYY-MM", status_code=422) from exc
        org_id = current_org(current_user, "canteen_plate_count:list")
        async with get_session_context() as session:
            rows = await repository.records(session, current_user, org_id, first, last)
        daily = {}
        for row in rows:
            day = row.service_date.isoformat()
            item = daily.setdefault(day, {"service_date": day, "total_count": 0, "meals": {}})
            item["total_count"] += row.plate_count
            item["meals"][row.meal_type_code] = row.plate_count
        return {
            "month": month, "days": list(daily.values()),
            "total_count": sum(row.plate_count for row in rows),
        }

    async def save(self, payload: PlateCountWrite, current_user):
        org_id = current_org(current_user, "canteen_plate_count:update")
        ensure_today(payload.service_date)
        try:
            async with get_session_context() as session:
                async with session.begin():
                    row = await repository.writable_record(
                        session, current_user, org_id, payload.service_date, payload.meal_type_code,
                    )
                    # 等待行锁期间可能跨越北京时间零点，取得锁后必须重新判断。
                    ensure_today(payload.service_date)
                    if row is None:
                        if payload.expected_revision != 0:
                            raise AppException("记录已变化或无权修改，请刷新后重试", status_code=409)
                        row = CanteenPlateCount(
                            org_id=org_id, service_date=payload.service_date,
                            meal_type_code=payload.meal_type_code, plate_count=payload.plate_count,
                            created_by=current_user.user_id, updated_by=current_user.user_id,
                        )
                        await repository.save(session, row)
                        # 新建也按实际表的数据范围校验；无关联提供器的 related 范围拒绝放行。
                        if await repository.writable_record(
                            session, current_user, org_id, payload.service_date, payload.meal_type_code,
                        ) is None:
                            raise AppException("无权在当前数据范围内填报", status_code=403)
                    else:
                        if row.revision != payload.expected_revision:
                            raise AppException("本餐记录已被更新，请刷新后再修改", status_code=409)
                        row.plate_count = payload.plate_count
                        row.revision += 1
                        row.updated_at = utc_now()
                        row.updated_by = current_user.user_id
                        await repository.save(session, row)
                    # flush 等待唯一约束或外键锁时也可能跨日；提交前再次阻止历史写入。
                    ensure_today(payload.service_date)
                    result = serialize_record(row)
        except IntegrityError as exc:
            # 唯一约束处理两个客户端同时首次填报；其他约束错误继续上抛。
            original = getattr(exc.orig, "__cause__", None) or exc.orig
            name = getattr(original, "constraint_name", None)
            if name == "uk_fac_canteen_plate_count_org_date_meal":
                raise AppException("本餐已有填报记录，请刷新后修改", status_code=409) from exc
            raise
        return result


service = PlateCountService()
