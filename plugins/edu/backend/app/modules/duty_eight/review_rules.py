"""班主任手册的记录核对口径；只看结构化记录，不分析照片或自由文本。"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


CHECK_TIMEZONE = ZoneInfo("Asia/Shanghai")
TODO_TYPE_KEY = "education.duty_review"


@dataclass(frozen=True)
class ReviewRule:
    key: str
    title: str
    source: str
    period: str = "day"
    log_type: str = ""
    path: str = "/pages/duty-eight/index"
    web_path: str = "/students/duty-eight"


RULES = (
    ReviewRule("exercise", "陪同学生跑操", "punch", log_type="陪同跑操"),
    ReviewRule("reading", "带领学生早读", "punch", log_type="带领早读"),
    ReviewRule("dorm", "巡查晚就寝", "dorm", path="/pages/dorm-check/index", web_path="/students/dormitory/checks"),
    ReviewRule("class_meeting", "每月主题班会", "log", period="month", log_type="主题班会", path="/pages/class-log/index", web_path="/students/tasks"),
    ReviewRule("prohibited_items", "每周违禁物品清查", "log", period="week", log_type="违禁物品清查", path="/pages/class-log/index", web_path="/students/tasks"),
    ReviewRule("safety_education", "每周安全教育", "log", period="week", log_type="安全教育", path="/pages/class-log/index", web_path="/students/tasks"),
    ReviewRule("safety_inspection", "每月安全隐患排查", "log", period="month", log_type="安全隐患排查", path="/pages/class-log/index", web_path="/students/tasks"),
)
RULE_BY_KEY = {rule.key: rule for rule in RULES}
# 停用职责保留定义，供历史待办展示和到期核对使用。
RETIRED_RULES = {
    "wake": ReviewRule("wake", "催促早起", "punch", log_type="催促早起"),
    "rollcall": ReviewRule("rollcall", "上课清点人数", "attendance", path="/pages/attendance/index", web_path="/students/attendance/sessions"),
    "study": ReviewRule("study", "自习课守堂", "punch", log_type="自习课守堂"),
    "nap": ReviewRule("nap", "管理午休", "punch", log_type="管理午休"),
    "campus_patrol": ReviewRule("campus_patrol", "校园安全巡查", "patrol", log_type="校园安全巡查", path="/pages/patrol/index", web_path="/students/patrol"),
    "dorm_hygiene": ReviewRule("dorm_hygiene", "寝室卫生检查", "log", log_type="寝室卫生检查", path="/pages/class-log/index", web_path="/students/tasks"),
    "hygiene_am": ReviewRule("hygiene_am", "公共区卫生早查", "hygiene", path="/pages/hygiene/index", web_path="/students/hygiene"),
    "hygiene_noon": ReviewRule("hygiene_noon", "公共区卫生午查", "hygiene", path="/pages/hygiene/index", web_path="/students/hygiene"),
    "hygiene_eve": ReviewRule("hygiene_eve", "公共区卫生晚查", "hygiene", path="/pages/hygiene/index", web_path="/students/hygiene"),
    "talk": ReviewRule("talk", "每日学生谈心谈话", "log", log_type="访谈", path="/pages/class-log/index", web_path="/students/tasks"),
    "phone_collect": ReviewRule("phone_collect", "手机收缴", "phone", path="/pages/phone/index", web_path="/students/attendance/phone"),
    "phone_return": ReviewRule("phone_return", "手机发还", "phone", path="/pages/phone/index", web_path="/students/attendance/phone"),
}
RULE_BY_KEY.update(RETIRED_RULES)


def check_day(now: datetime) -> date | None:
    """北京时间凌晨两点后生成当天事项；进程稍晚启动也能执行当天这一轮。"""
    local = now.astimezone(CHECK_TIMEZONE)
    return local.date() if local.hour >= 2 else None


def period_bounds(rule: ReviewRule, day: date) -> tuple[date, date]:
    if rule.period == "week":
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=6)
    if rule.period == "month":
        return day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1])
    return day, day


def missing_summary(rule: ReviewRule, start: date, end: date) -> str:
    period = str(start) if start == end else f"{start} 至 {end}"
    if rule.source == "punch":
        return f"{period} 未找到“{rule.title}”记录，可填写履职记录后重新核对；事后登记保留真实登记时间，不修改现场到岗打卡。"
    return f"{period} 未找到“{rule.title}”记录，请核实、补充记录或填写情况说明。"
