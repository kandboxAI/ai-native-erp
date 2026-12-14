"""教师请假月报：复用现行工资按工作日去重的口径，不改变请假审批。"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, to_local_datetime
from app.framework.db.session import get_session_context
from app.framework.export.xlsx_builder import build_multi_sheet_xlsx_bytes

from . import teacher_leave_repository as repo
from .teacher_leave_service import LEAVE_TYPE_LABELS
from .teacher_leave_summary_schemas import LeaveSummaryQuery
from .timetable_service import resolve_school_org

PERM_SUMMARY = "education:teacher-leave-summary:view"
PERM_EXPORT = "education:teacher-leave-summary:export"


def month_bounds(month):
    first = date.fromisoformat(month + "-01")
    following = date(first.year + 1, 1, 1) if first.month == 12 else date(first.year, first.month + 1, 1)
    return first, following - timedelta(days=1)


def duration_hours(intervals):
    """起止自然时长，合并重叠区间；不推断作息或扣薪工时。"""
    merged = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    seconds = sum((Decimal(str((end - start).total_seconds())) for start, end in merged), Decimal(0))
    return float((seconds / Decimal(3600)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def summarize(records, month, *, affected_items=()):
    first, last = month_bounds(month)
    month_start = datetime.combine(first, time.min, tzinfo=LOCAL_TIMEZONE)
    month_end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=LOCAL_TIMEZONE)
    items_by_leave = defaultdict(dict)
    for leave_id, entry_id, occurrence_date, period_count in affected_items:
        if first <= occurrence_date <= last:
            key = (entry_id, occurrence_date)
            items_by_leave[leave_id][key] = max(items_by_leave[leave_id].get(key, 0), period_count or 0)
    teachers = {}
    for leave, teacher_no, teacher_name in records:
        start = max(first, to_local_datetime(leave.from_at).date())
        end = min(last, to_local_datetime(leave.to_at).date())
        days = set()
        while start <= end:
            if start.isoweekday() < 6:
                days.add(start)
            start += timedelta(days=1)
        row = teachers.setdefault(leave.teacher_id, {
            "teacher_id": str(leave.teacher_id), "teacher_no": teacher_no or "—",
            "teacher_name": teacher_name or "教师资料已停用", "month": month,
            "_days": set(), "_types": {}, "_intervals": [], "_items": {}, "details": [],
        })
        interval = (max(month_start, to_local_datetime(leave.from_at)),
                    min(month_end, to_local_datetime(leave.to_at)))
        row["_intervals"].append(interval)
        lesson_items = items_by_leave[leave.id]
        for key, periods in lesson_items.items():
            row["_items"][key] = max(row["_items"].get(key, 0), periods)
        kind = leave.leave_type_code if leave.leave_type_code in LEAVE_TYPE_LABELS else "other"
        row["_days"].update(days)
        row["_types"].setdefault(kind, set()).update(days)
        row["details"].append({
            "id": str(leave.id), "leave_type": LEAVE_TYPE_LABELS.get(leave.leave_type_code, "其他"),
            "from_at": to_local_datetime(leave.from_at).strftime("%Y-%m-%d %H:%M"),
            "to_at": to_local_datetime(leave.to_at).strftime("%Y-%m-%d %H:%M"),
            "month_days": len(days),
            "leave_hours": duration_hours([interval]),
            "affected_lesson_count": len(lesson_items),
            "affected_period_count": sum(lesson_items.values()),
        })
    result = []
    for row in teachers.values():
        row["leave_days"] = len(row.pop("_days"))
        row["leave_count"] = len(row["details"])
        row["leave_hours"] = duration_hours(row.pop("_intervals"))
        lesson_items = row.pop("_items")
        row["affected_lesson_count"] = len(lesson_items)
        row["affected_period_count"] = sum(lesson_items.values())
        types = row.pop("_types")
        row.update({key + "_days": len(types.get(key, ())) for key in LEAVE_TYPE_LABELS})
        result.append(row)
    return sorted(result, key=lambda r: (r["teacher_no"], r["teacher_id"]))


async def read_summary(query, user, *, permission=PERM_SUMMARY, export=False):
    if permission not in user.permissions:
        raise AppException("没有教师请假汇总权限", 403)
    org_id = await resolve_school_org(user, permission)
    ensure_org_access(user, org_id, permission)
    first, last = month_bounds(query.month)
    async with get_session_context() as session:
        records = await repo.summary_records(session, user=user, permission=permission,
            org_id=org_id, first=first, last=last, keyword=query.keyword)
        affected_items = await repo.summary_items(session, user=user, permission=permission,
            org_id=org_id, first=first, last=last, leave_ids=[leave.id for leave, _, _ in records])
    rows = summarize(records, query.month, affected_items=affected_items)
    totals = {"teacher_count": len(rows), "leave_count": sum(r["leave_count"] for r in rows),
              "leave_days": sum(r["leave_days"] for r in rows)}
    totals.update(leave_hours=float(sum((Decimal(str(r["leave_hours"])) for r in rows), Decimal(0))),
        affected_lesson_count=sum(r["affected_lesson_count"] for r in rows),
        affected_period_count=sum(r["affected_period_count"] for r in rows))
    if export:
        return rows
    offset = (query.page - 1) * query.page_size
    return {"items": rows[offset:offset + query.page_size], "total": len(rows),
            "page": query.page, "page_size": query.page_size, "summary": totals}


async def export_summary(query, user):
    rows = await read_summary(query, user, permission=PERM_EXPORT, export=True)
    if not rows:
        raise AppException("当前条件下没有可导出的已批准请假", 422)
    headers = {"month": "月份", "teacher_no": "教师编号", "teacher_name": "教师姓名",
               "leave_count": "请假次数", "leave_days": "请假总天数（重叠日期去重）",
               "leave_hours": "本月请假时长（自然小时，重叠去重）",
               "affected_lesson_count": "本月影响课次", "affected_period_count": "本月影响课时（节）",
               **{key + "_days": label + "天数" for key, label in LEAVE_TYPE_LABELS.items()}}
    summary = [{key: row[key] for key in headers} for row in rows]
    detail_headers = {"teacher_name": "教师姓名", "teacher_no": "教师编号", "leave_type": "请假类型",
                      "from_at": "开始时间", "to_at": "结束时间", "month_days": "本月天数",
                      "leave_hours": "本月请假时长（自然小时）",
                      "affected_lesson_count": "本月影响课次", "affected_period_count": "本月影响课时（节）"}
    details = [{key: (row[key] if key in {"teacher_name", "teacher_no"} else item[key]) for key in detail_headers}
               for row in rows for item in row["details"]]
    return build_multi_sheet_xlsx_bytes([
        ("月度汇总", summary, headers, None), ("请假明细", details, detail_headers, None)],
        column_orders={"月度汇总": tuple(headers), "请假明细": tuple(detail_headers)},
        numeric_keys={"leave_count", "leave_days", "month_days", "leave_hours", "affected_lesson_count",
                      "affected_period_count", *(key + "_days" for key in LEAVE_TYPE_LABELS)})
