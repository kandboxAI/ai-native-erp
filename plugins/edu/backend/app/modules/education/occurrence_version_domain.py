"""已批准生效绑定的纯选择内核；不从旧课表状态猜批准或历史区间。"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from .weekly_occurrence_domain import WeeklyOccurrenceError


@dataclass(frozen=True)
class ScheduleVersionScope:
    org_id: UUID
    term_id: UUID
    applicability_id: UUID


@dataclass(frozen=True)
class EffectiveScheduleVersion:
    """可信拥有者已核实批准的绑定；不是原始EduSchedulePlan投影。

    valid_to为空表示持续有效。归档版本若有真实历史批准绑定仍可传入；
    草稿、待审或撤回失效部分不能仅靠旧状态转换成此投影。
    """

    scope: ScheduleVersionScope
    plan_id: UUID
    version_no: int
    valid_from: date
    valid_to: date | None


@dataclass(frozen=True)
class SelectedScheduleVersion:
    plan_id: UUID
    version_no: int


def _invalid():
    return WeeklyOccurrenceError("请提供明确的课表生效范围、UUID、日期及版本投影", 422,
                                 "invalid_payload")


def _not_ready():
    return WeeklyOccurrenceError("课表生效绑定未就绪，请核对完整批准来源及有效期", 409,
                                 "source_not_ready")


def _validate_scope(scope: ScheduleVersionScope) -> None:
    if not isinstance(scope, ScheduleVersionScope) or not all(
        isinstance(value, UUID) for value in (scope.org_id, scope.term_id, scope.applicability_id)
    ):
        raise _invalid()


def select_effective_schedule_version(
    *, scope: ScheduleVersionScope, term_start: date, term_end: date,
    business_date: date, versions: tuple[EffectiveScheduleVersion, ...],
    coverage_complete: bool,
) -> SelectedScheduleVersion:
    """学期闭区间、绑定左闭右开；无生效版失败，不返回空课表。

    调用者负责当前租户/权限/逐表范围、学期真实性、适用范围和批准证据，
    并提供该范围完整绑定集。coverage_complete只是显式前置声明，不能
    证明隐藏版本未被省略；本函数不授予读写许可或提供并发保护。
    """
    _validate_scope(scope)
    if (any(type(day) is not date for day in (term_start, term_end, business_date))
            or not isinstance(versions, tuple) or type(coverage_complete) is not bool):
        raise _invalid()
    if term_start > term_end:
        raise WeeklyOccurrenceError("学期结束日期不能早于开始日期", 400, "invalid_interval")
    if not term_start <= business_date <= term_end:
        raise WeeklyOccurrenceError("业务日期必须在所选学期内", 400, "invalid_date_window")
    if not coverage_complete:
        raise _not_ready()

    seen = set()
    for version in versions:
        if not isinstance(version, EffectiveScheduleVersion):
            raise _invalid()
        _validate_scope(version.scope)
        if (not isinstance(version.plan_id, UUID) or type(version.version_no) is not int
                or version.version_no < 1 or type(version.valid_from) is not date
                or (version.valid_to is not None and type(version.valid_to) is not date)):
            raise _invalid()
        if version.scope != scope:
            raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
        if (version.plan_id in seen
                or (version.valid_to is not None and version.valid_to <= version.valid_from)):
            raise _not_ready()
        seen.add(version.plan_id)

    ordered = sorted(versions, key=lambda version: version.valid_from)
    for previous, current in zip(ordered, ordered[1:]):
        if previous.valid_to is None or current.valid_from < previous.valid_to:
            raise WeeklyOccurrenceError("同一适用范围的课表生效区间重叠", 409, "overlap")
    for version in ordered:
        if (version.valid_from <= business_date
                and (version.valid_to is None or business_date < version.valid_to)):
            return SelectedScheduleVersion(version.plan_id, version.version_no)
    raise _not_ready()
