"""整课改自习的纯计划投影；保留占用，不生成看护安排或授课事实。"""

from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from .occurrence_calendar_domain import CalendarDaySelection, resolve_calendar_day
from .occurrence_composition_domain import CalendarEntryCandidate
from .occurrence_identity_domain import OccurrenceIdentity
from .occurrence_substitution_service import OccurrenceTeacherRoster, TeacherDuty
from .occurrence_version_domain import ScheduleVersionScope, SelectedScheduleVersion
from .weekly_occurrence_domain import WeeklyOccurrenceError


@dataclass(frozen=True)
class ApprovedOccurrenceSelfStudy:
    """可信拥有者核实的整课批准绑定；类型本身不证明授权或批准。"""

    scope: ScheduleVersionScope
    change_id: UUID
    entry_id: UUID
    version: SelectedScheduleVersion
    identity: OccurrenceIdentity
    occurrence_date: date
    offering_id: UUID
    course_id: UUID
    applicant: TeacherDuty
    reason: str


@dataclass(frozen=True)
class SelfStudyEntryCandidate:
    source: OccurrenceTeacherRoster
    change_id: UUID
    occurrence_kind: str = field(default="self_study", init=False)
    is_cancelled: bool = field(default=False, init=False)
    scheduled_teaching_periods: int = field(default=0, init=False)
    duties: tuple[TeacherDuty, ...] = field(default=(), init=False)


def _invalid():
    return WeeklyOccurrenceError("请提供明确的课次、职责名单和改自习绑定", 422, "invalid_payload")


def _not_ready():
    return WeeklyOccurrenceError("改自习来源未就绪，请核对批准及原课程职责", 409,
                                 "source_not_ready")


def _valid_scope(scope):
    return isinstance(scope, ScheduleVersionScope) and all(isinstance(v, UUID) for v in (
        scope.org_id, scope.term_id, scope.applicability_id))


def _valid_version(version):
    return (isinstance(version, SelectedScheduleVersion) and isinstance(version.plan_id, UUID)
            and type(version.version_no) is int and version.version_no > 0)


def _valid_duty(duty):
    return (isinstance(duty, TeacherDuty) and isinstance(duty.teacher_id, UUID)
            and type(duty.role) is str and duty.role in {"lead", "assistant"})


def project_approved_self_study(
    *, scope: ScheduleVersionScope, term_start: date, term_end: date,
    roster: OccurrenceTeacherRoster, roster_complete: bool,
    changes: tuple[ApprovedOccurrenceSelfStudy, ...], changes_complete: bool,
) -> SelfStudyEntryCandidate:
    """普通候选整课改自习，原课程教学职责为空，原名单仅作来源留存。

    调用者须提供D3a-06真实输出和执行日完整名单，核实当前租户/权限、
    开课课程/候选绑定、唯一真实批准及资源许可；完整性自报不能证明这些。
    不接受迁移/代课结果串链或取消/非教学来源。不安排看护，不校验新教师
    任用（没有新任用），不读写数据库、不确认授课，不改变旧接口或财务。
    执行时间/占用/原计划量及职责在source中保留，零量仅指原课程计划教学。
    """
    if (not _valid_scope(scope) or not isinstance(roster, OccurrenceTeacherRoster)
            or not _valid_scope(roster.scope)
            or any(not isinstance(v, UUID) for v in (roster.offering_id, roster.course_id))
            or not isinstance(roster.source, CalendarEntryCandidate)
            or not isinstance(roster.duties, tuple)
            or any(not _valid_duty(d) for d in roster.duties)
            or type(roster_complete) is not bool or type(changes_complete) is not bool
            or not isinstance(changes, tuple)):
        raise _invalid()
    if roster.scope != scope:
        raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
    source = roster.source
    # 源候选的时间/身份/占用由真实编排核验；不把手工构造的类型当作来源证明。
    if (not isinstance(source.calendar, CalendarDaySelection)
            or type(source.calendar.is_cancelled) is not bool
            or not isinstance(source.entry_id, UUID) or not _valid_version(source.version)
            or not isinstance(source.identity, OccurrenceIdentity)
            or type(source.planned_teaching_periods) is not int
            or type(source.scheduled_teaching_periods) is not int):
        raise _invalid()
    day = source.calendar.occurrence_date
    resolve_calendar_day(scope=scope, term_start=term_start, term_end=term_end,
                         occurrence_date=day, rules=(), coverage_complete=True)
    if (not roster_complete or not changes_complete or not changes or not roster.duties
            or len(set(roster.duties)) != len(roster.duties) or source.calendar.is_cancelled
            or source.planned_teaching_periods <= 0
            or source.scheduled_teaching_periods != source.planned_teaching_periods):
        raise _not_ready()
    for item in changes:
        if (not isinstance(item, ApprovedOccurrenceSelfStudy) or not _valid_scope(item.scope)
                or any(not isinstance(v, UUID) for v in (
                    item.change_id, item.entry_id, item.offering_id, item.course_id))
                or not _valid_version(item.version) or not isinstance(item.identity, OccurrenceIdentity)
                or type(item.occurrence_date) is not date or not _valid_duty(item.applicant)
                or type(item.reason) is not str):
            raise _invalid()
        if item.scope != scope:
            raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
        if (item.entry_id != source.entry_id or item.version != source.version
                or item.identity != source.identity or item.occurrence_date != day
                or item.offering_id != roster.offering_id or item.course_id != roster.course_id
                or item.applicant.role != "lead" or item.applicant not in roster.duties
                or not item.reason.strip()):
            raise _not_ready()
    if len(changes) != 1:
        raise WeeklyOccurrenceError("同一课次存在多个改自习来源", 409, "overlap")
    return SelfStudyEntryCandidate(roster, changes[0].change_id)
