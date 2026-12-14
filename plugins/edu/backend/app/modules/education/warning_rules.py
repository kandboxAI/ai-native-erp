"""三类固定预警及默认阈值；组织可配置参数，既有预警按首次参数快照复查。"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

ABSENCE_STREAK_DAYS = 3
FAILING_RATIO = Decimal("0.6")
HOMEWORK_OVERDUE_DAYS = 7

OPEN = "open"
FOLLOWING = "following"
CLOSED = "closed"
REVIEWING = "reviewing"
ACTIVE_STATUSES = frozenset({OPEN, FOLLOWING, REVIEWING})

STATUS_LABELS = {OPEN: "待核实", FOLLOWING: "帮扶中", REVIEWING: "待结案", CLOSED: "已解除"}
STATUS_CODES = {label: code for code, label in STATUS_LABELS.items()}
STATUS_CODES["待复查"] = REVIEWING  # 兼容旧筛选值；状态代码不变。


@dataclass(frozen=True)
class WarningRule:
    code: str
    category: str
    level: str
    title: str
    description: str
    suggestions: tuple[str, ...]
    cleared: str


RULES: tuple[WarningRule, ...] = (
    WarningRule(
        code="absence_streak",
        category="出勤",
        level="高",
        title="连续缺勤",
        description="默认连续 3 个已确认点名教学日存在无有效请假的缺勤；草稿或学生未登记阻断连续判定，迟到早退不计入。",
        suggestions=("联系家长确认缺勤原因", "对照已批准请假和点名记录", "需要时在缺勤记录里修正并通知家长"),
        cleared="已达到规则快照要求的连续正常点名教学日数，可复查结案。",
    ),
    WarningRule(
        code="failing_score",
        category="学业",
        level="中",
        title="成绩不及格",
        description="已发布成绩低于该科满分的 60%。缺考不计入。同一名学生同时有多科时记在同一张预警上。",
        suggestions=("由任课教师安排辅导或补测", "记录谈话、措施和复查", "成绩达到及格线后再解除"),
        cleared="已关联后续同课程的已发布及格成绩，可完成复查后结案。",
    ),
    WarningRule(
        code="homework_overdue",
        category="作业",
        level="中",
        title="作业长期未交",
        description="作业截止已满 7 天，学生任务仍是未提交。同一名学生有多项时记在同一张预警上。",
        suggestions=("通知学生补交", "联系家长说明未交情况", "补交后再解除"),
        cleared="已没有超期未交的作业，可以解除。",
    ),
)

RULE_BY_CODE = {item.code: item for item in RULES}


def trailing_absence_dates(days: list[tuple[date, bool | None]], threshold: int = ABSENCE_STREAK_DAYS) -> list[date]:
    """按时间正序的教学日。True 表示当天至少有一节无请假缺勤。

    只看末尾连续缺勤。中间一旦到课，更早的缺勤不再触发。满 3 天才返回，日期从早到晚。
    """
    streak: list[date] = []
    for day, absent in reversed(days):
        if not absent:
            break
        streak.append(day)
    if len(streak) < threshold:
        return []
    streak.reverse()
    return streak


def is_failing_score(score, full_score, ratio: Decimal = FAILING_RATIO) -> bool:
    if score is None or full_score is None:
        return False
    full = Decimal(str(full_score))
    if full <= 0:
        return False
    return Decimal(str(score)) < full * ratio


def is_homework_overdue(status_code: str, deadline_at: datetime | None, now: datetime, days: int = HOMEWORK_OVERDUE_DAYS) -> bool:
    if status_code != "pending" or deadline_at is None:
        return False
    return deadline_at <= now - timedelta(days=days)


DEFAULT_THRESHOLDS = {"absence_streak": 3, "failing_score": 60, "homework_overdue": 7}
FOLLOWUP_KINDS = {
    "talk": "学生谈话", "parent": "家长沟通", "tutoring": "学习辅导",
    "homework": "作业督促", "review": "阶段复查", "other": "其他", "system": "流程记录",
}


def rule_description(code, config):
    threshold = config["threshold_value"]
    if code == "absence_streak":
        return f"连续 {threshold:g} 个已确认点名教学日存在无有效请假缺勤；解除要求连续 {config['recovery_days']} 个正常点名教学日。草稿、未登记及请假不计为正常出勤。"
    if code == "failing_score":
        return f"触发学期内已发布成绩低于满分 {threshold:g}%；缺考不计入。复查可关联后续同一课程的已发布及格成绩，允许跨学期及开课计划。"
    return f"作业截止已满 {threshold:g} 天，学生任务仍未提交；补交后复查。关闭作业任务本身不等于已交。"


def recovered_attendance(days, after_date, required_days=5):
    """只计算最后一次缺勤之后已确认的正常教学日；待登记不能证明恢复正常。"""
    count = 0
    for day, absent in sorted(days):
        if day <= after_date:
            continue
        count = count + 1 if absent is False else 0
    return count >= required_days


def review_is_current(ticket, plan, measures, reviews):
    """只比较实际业务变更；通知投递和普通跟进不使复查过期。"""
    if not reviews:
        return False
    changed_at = [ticket.review_invalidated_at or ticket.created_at]
    if plan:
        changed_at.append(plan.updated_at)
    changed_at.extend(item.updated_at for item in measures)
    return reviews[-1].created_at >= max(changed_at)


def help_plan_blockers(ticket, plan, measures):
    """达标按目标与风险判断，计划措施的完成状态如实保留。"""
    blockers = []
    if not ticket.verified_note:
        blockers.append("请先确认预警问题")
    if plan is None:
        blockers.append("请先保存帮扶计划")
    if not measures:
        blockers.append("请至少制定一条帮扶措施")
    return blockers


def closure_blockers(ticket, plan, measures, reviews, *, exceptional=False):
    """详情提示与结案校验共用同一份缺项，避免用户点按钮后才猜前置条件。"""
    blockers = help_plan_blockers(ticket, plan, measures)
    # 特殊结案豁免了目标与风险条件，仍沿用原有必需措施完成要求。
    pending = sum(item.is_required and item.completed_at is None for item in measures)
    if exceptional and pending:
        blockers.append(f"还有 {pending} 条必需措施未登记完成结果")
    if not reviews:
        blockers.append("请登记复查结果，确认目标是否达成")
    elif not review_is_current(ticket, plan, measures, reviews):
        latest = reviews[-1]
        changed = []
        if plan and plan.updated_at > latest.created_at:
            changed.append("帮扶计划")
        if any(item.updated_at > latest.created_at for item in measures):
            changed.append("措施执行结果")
        reason = "、".join(changed) or "核实说明或预警依据"
        blockers.append(f"上次复查后{reason}已更新，请重新登记复查结果")
    elif not exceptional and not reviews[-1].is_goal_met:
        blockers.append("最近一次复查的目标尚未达成，请继续帮扶后再次复查")
    if not exceptional and (not ticket.is_ready_to_close or reviews and not reviews[-1].is_source_resolved):
        blockers.append("风险条件尚未消除；请完成补交、关联后续同课程及格成绩或正常考勤恢复，再核验和复查")
    return blockers


def validate_closure(ticket, plan, measures, reviews, *, exceptional=False):
    from app.core.exceptions import AppException

    blockers = closure_blockers(ticket, plan, measures, reviews, exceptional=exceptional)
    if blockers:
        raise AppException(blockers[0])
