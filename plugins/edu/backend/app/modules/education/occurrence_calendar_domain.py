"""可信单日校历例外的纯选择；不猜节假日，不查询或写入任何数据。"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from .occurrence_version_domain import ScheduleVersionScope
from .weekly_occurrence_domain import WeeklyOccurrenceError


@dataclass(frozen=True)
class CalendarDayRule:
    """拥有者已核实批准和原因留痕的例外；不是原始待审记录。"""

    scope: ScheduleVersionScope
    source_id: UUID
    occurrence_date: date
    action: str
    teaching_date: date | None
    reason: str


@dataclass(frozen=True)
class CalendarDaySelection:
    occurrence_date: date
    teaching_date: date
    is_cancelled: bool
    source_id: UUID | None


def _invalid():
    return WeeklyOccurrenceError("请提供明确的校历范围、日期及例外投影", 422, "invalid_payload")


def _not_ready():
    return WeeklyOccurrenceError("校历来源未就绪，请核对完整批准例外、原因及教学日期", 409,
                                 "source_not_ready")


def _validate_scope(scope: ScheduleVersionScope) -> None:
    if not isinstance(scope, ScheduleVersionScope) or not all(
        isinstance(value, UUID) for value in (scope.org_id, scope.term_id, scope.applicability_id)
    ):
        raise _invalid()


def resolve_calendar_day(
    *, scope: ScheduleVersionScope, term_start: date, term_end: date,
    occurrence_date: date, rules: tuple[CalendarDayRule, ...], coverage_complete: bool,
) -> CalendarDaySelection:
    """完整的同范围同日例外集：空为常规，单项为替代或取消，多项拒绝。

    调用者负责当前租户/权限、真实学期、批准和来源完整性；此声明不能
    检测隐藏遗漏。teaching_date仅选择周模板星期/周次，不递归应用该日
    例外。版本按occurrence_date选，起止时间放在执行日，身份须显式映射。
    取消仍保留教学来源，消费者另负责取消展示/过滤且不得计作已授课。
    本结果不是完整课次、读写许可或审批证据。
    """
    _validate_scope(scope)
    if (any(type(day) is not date for day in (term_start, term_end, occurrence_date))
            or not isinstance(rules, tuple) or type(coverage_complete) is not bool):
        raise _invalid()
    if term_start > term_end:
        raise WeeklyOccurrenceError("学期结束日期不能早于开始日期", 400, "invalid_interval")
    if not term_start <= occurrence_date <= term_end:
        raise WeeklyOccurrenceError("执行日期必须在所选学期内", 400, "invalid_date_window")
    if not coverage_complete:
        raise _not_ready()
    for rule in rules:
        if not isinstance(rule, CalendarDayRule):
            raise _invalid()
        _validate_scope(rule.scope)
        if (not isinstance(rule.source_id, UUID) or type(rule.occurrence_date) is not date
                or type(rule.action) is not str or type(rule.reason) is not str
                or (rule.teaching_date is not None and type(rule.teaching_date) is not date)):
            raise _invalid()
        if rule.scope != scope or rule.occurrence_date != occurrence_date:
            raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
        if not rule.reason.strip():
            raise _not_ready()
        if rule.action == "cancelled":
            if rule.teaching_date is not None:
                raise _not_ready()
        elif rule.action == "teaching_date":
            if rule.teaching_date is None or not term_start <= rule.teaching_date <= term_end:
                raise _not_ready()
        else:
            raise _not_ready()
    if len(rules) > 1:
        raise WeeklyOccurrenceError("同一范围同日校历例外冲突", 409, "overlap")
    if not rules:
        return CalendarDaySelection(occurrence_date, occurrence_date, False, None)
    rule = rules[0]
    return CalendarDaySelection(
        occurrence_date, rule.teaching_date if rule.action == "teaching_date" else occurrence_date,
        rule.action == "cancelled", rule.source_id,
    )
