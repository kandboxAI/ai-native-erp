"""通知发送日期计算与占位符渲染；预设正文由初始化数据维护。"""
import re
from calendar import monthrange
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.exceptions import AppException

TITLE = "关于{{假期名称}}放假安排的通知"
PERIODIC_MODES = ("daily", "weekly", "monthly")
def next_periodic(row, after, *, inclusive=True):
    zone = ZoneInfo(row.school_timezone)
    local = after.astimezone(zone)
    earliest = max(local.date(), row.schedule_start_date)
    day = earliest
    while row.schedule_end_date is None or day <= row.schedule_end_date:
        if row.send_mode_key == "weekly":
            day += timedelta(days=(row.send_weekday - day.weekday()) % 7)
        elif row.send_mode_key == "monthly":
            # 不足指定日的月份按月末发送，下一月仍按原指定日计算。
            day = day.replace(day=min(row.send_month_day, monthrange(day.year, day.month)[1]))
        planned = datetime.combine(day, row.send_time, zone)
        in_range = day >= earliest and (row.schedule_end_date is None or day <= row.schedule_end_date)
        if in_range and (planned > local or (inclusive and planned == local)):
            return planned
        if row.send_mode_key == "monthly":
            day = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
        else:
            day += timedelta(days=7 if row.send_mode_key == "weekly" else 1)
    return None


def holiday_dates(row):
    if row.send_mode_key in PERIODIC_MODES:
        day = row.notify_at.astimezone(ZoneInfo(row.school_timezone)).date()
        return tuple(day + timedelta(days=offset) for offset in
                     (row.holiday_start_offset, row.holiday_end_offset, row.holiday_end_offset + 1))
    end = row.holiday_end_date
    return row.holiday_start_date, end, end + timedelta(days=1) if end else None


def render(row, contacts=()):
    if row.notice_kind_key == "general":
        return row.holiday_name, row.safety_content or ""
    start, end, back = holiday_dates(row)
    if not start or not end or not back:
        raise AppException("请填写完整放假日期")
    date_text = lambda day: day.strftime("%Y年%m月%d日")
    values = {"假期名称": row.holiday_name, "放假开始日期": date_text(start),
              "放假结束日期": date_text(end), "返校日期": date_text(back),
              "开始星期": "一二三四五六日"[start.weekday()], "结束星期": "一二三四五六日"[end.weekday()],
              "返校星期": "一二三四五六日"[back.weekday()], "放假天数": str((end-start).days+1),
              "学校值班电话": getattr(row, "school_duty_phone", ""), "发布单位": getattr(row, "publisher_name", ""),
              "班主任电话": "；".join(f"{name} {phone}" for name, phone in contacts),
              "落款日期": date_text(row.notify_at.astimezone(ZoneInfo(row.school_timezone)).date())}
    body = row.safety_content or ""
    omitted = [key for key in ("班主任电话", "学校值班电话", "发布单位") if not values[key]]
    body = "\n".join(line for line in body.split("\n") if not any("{{" + key + "}}" in line for key in omitted))
    def substitute(match):
        key = match.group(1)
        if key not in values:
            raise AppException(f"请填写或移除模板占位内容：{key}")
        return values[key]
    return re.sub(r"\{\{([^{}]+)\}\}", substitute, (getattr(row, "title_template", "") or TITLE)), re.sub(r"\{\{([^{}]+)\}\}", substitute, body)
