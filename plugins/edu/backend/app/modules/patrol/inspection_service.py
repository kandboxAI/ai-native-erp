"""统一巡查列表的授权与展示编排，不查询文件或改变业务记录。"""
from app.auth.scope_filters import scoped_conditions
from app.framework.datetime_local import format_display_datetime
from app.framework.db.session import get_session_context
from . import inspection_repository as repo
from .elevator_cycle_models import PatrolElevatorCycle as Cycle, PatrolElevatorHazard as Hazard
from .models import PatrolRecord
from .service import PERM_RECORD_LIST
from .elevator_cycle_spec import PERM_HAZARD_LIST
from .repository import record_area_condition

KINDS = {"ordinary": "普通巡查", "daily": "日管控", "weekly": "周排查", "monthly": "月调度"}
RESULTS = {"normal": "正常", "abnormal": "异常", "pending": "未完成"}
STATUSES = {"recorded": "有效", "incomplete": "历史未完成", "voided": "已作废"}


def source_scopes(user):
    return ([record_area_condition("logistics"), *scoped_conditions(PatrolRecord, user, PERM_RECORD_LIST)],
            scoped_conditions(Cycle, user, PERM_RECORD_LIST))


def source(user, *, counts=True):
    daily, cycle = source_scopes(user)
    hazards = scoped_conditions(Hazard, user, PERM_HAZARD_LIST) if counts and PERM_HAZARD_LIST in user.permissions else None
    return repo.inspections(daily, cycle, hazards)


async def list_records(user, query):
    async with get_session_context() as session:
        rows, total = await repo.page(session, source(user), query)
    data = []
    for raw in rows:
        row = dict(raw)
        for key in ("id", "location_id", "elevator_id", "inspector_user_id"):
            row[key] = str(row[key]) if row[key] else None
        row["inspection_date"] = row["inspection_date"].isoformat()
        row["recorded_at"] = format_display_datetime(row["recorded_at"])
        row["inspection_type_label"] = KINDS[row["inspection_kind"]]
        row["result_label"] = RESULTS[row["result_code"]]
        row["status_label"] = STATUSES.get(row["status_code"], row["status_code"])
        data.append(row)
    return {"list": data, "total": total, "page": query.page, "page_size": query.page_size}


def unique_options(rows):
    unique = {}
    for row_id, name in rows:
        unique.setdefault(str(row_id), name)
    return sorted(({"id": row_id, "name": name} for row_id, name in unique.items()), key=lambda row: (row["name"], row["id"]))


async def filter_options(user):
    async with get_session_context() as session:
        locations, elevators = await repo.options(session, source(user, counts=False))
    return {"locations": unique_options(locations), "elevators": unique_options(elevators)}
