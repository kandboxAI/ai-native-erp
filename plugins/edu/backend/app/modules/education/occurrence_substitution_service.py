"""单日课次的指定职责代课计划；复用日期任用前置，无审批/写入/授课事实。"""

from dataclasses import dataclass, replace
from datetime import date
from uuid import UUID

from . import teaching_reference_service
from .occurrence_calendar_domain import CalendarDaySelection, resolve_calendar_day
from .occurrence_composition_domain import CalendarEntryCandidate
from .occurrence_identity_domain import OccurrenceIdentity
from .occurrence_version_domain import ScheduleVersionScope, SelectedScheduleVersion
from .weekly_occurrence_domain import WeeklyOccurrenceError


@dataclass(frozen=True)
class TeacherDuty:
    teacher_id: UUID
    role: str


@dataclass(frozen=True)
class OccurrenceTeacherRoster:
    """拥有者按执行日/当前范围核实的名单，不接受客户端自报名单。"""

    scope: ScheduleVersionScope
    source: CalendarEntryCandidate
    offering_id: UUID
    course_id: UUID
    duties: tuple[TeacherDuty, ...]


@dataclass(frozen=True)
class ApprovedOccurrenceSubstitution:
    """拥有者核实的唯一批准绑定；类型名称不提供真实批准证据。"""

    scope: ScheduleVersionScope
    change_id: UUID
    entry_id: UUID
    version: SelectedScheduleVersion
    identity: OccurrenceIdentity
    occurrence_date: date
    offering_id: UUID
    course_id: UUID
    original: TeacherDuty
    replacement_teacher_id: UUID
    reason: str


@dataclass(frozen=True)
class SubstitutedEntryCandidate:
    source: OccurrenceTeacherRoster
    change_id: UUID
    duties: tuple[TeacherDuty, ...]


def _invalid():
    return WeeklyOccurrenceError("请提供明确课次、职责名单和代课绑定", 422, "invalid_payload")


def _not_ready():
    return WeeklyOccurrenceError("代课来源未就绪，请核对批准绑定及职责名单", 409,
                                 "source_not_ready")


def _valid_scope(scope):
    return isinstance(scope, ScheduleVersionScope) and all(isinstance(v, UUID) for v in (
        scope.org_id, scope.term_id, scope.applicability_id))


def _valid_duty(duty):
    return (isinstance(duty, TeacherDuty) and isinstance(duty.teacher_id, UUID)
            and type(duty.role) is str and duty.role in {"lead", "assistant"})


async def project_approved_substitution(
    session, *, current_user, permission_key: str, scope: ScheduleVersionScope,
    term_start: date, term_end: date, roster: OccurrenceTeacherRoster,
    substitutions: tuple[ApprovedOccurrenceSubstitution, ...], substitutions_complete: bool,
) -> SubstitutedEntryCandidate:
    """精确替换一个职责；所有教师都是计划安排，不代表已授课。

    可信调用者负责原候选/名单与开课课程的真实绑定、租户/范围、批准完整性
    和资源冲突；本函数不能检测自报或隐藏遗漏。仅接受D3a-06真实输出，
    不接受调课或代课结果串链，不推断取消与代课的优先级。课程能力/日期
    人事前置调用公开服务重新读取，拒绝原样传播；成功仍非写入或审批许可。
    无写入、提交事务或资格结果缓存，输出不泄漏人员/员工/能力明细。
    """
    if (not _valid_scope(scope) or not isinstance(roster, OccurrenceTeacherRoster)
            or not _valid_scope(roster.scope)
            or any(not isinstance(v, UUID) for v in (roster.offering_id, roster.course_id))
            or not isinstance(roster.source, CalendarEntryCandidate)
            or not isinstance(roster.source.calendar, CalendarDaySelection)
            or not isinstance(roster.source.version, SelectedScheduleVersion)
            or not isinstance(roster.source.identity, OccurrenceIdentity)
            or not isinstance(roster.source.entry_id, UUID)
            or type(roster.source.calendar.is_cancelled) is not bool
            or not isinstance(roster.duties, tuple) or not roster.duties
            or any(not _valid_duty(d) for d in roster.duties)
            or not isinstance(substitutions, tuple) or type(substitutions_complete) is not bool):
        raise _invalid()
    if roster.scope != scope:
        raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
    source = roster.source
    day = source.calendar.occurrence_date
    resolve_calendar_day(scope=scope, term_start=term_start, term_end=term_end,
                         occurrence_date=day, rules=(), coverage_complete=True)
    if (not substitutions_complete or not substitutions or source.calendar.is_cancelled
            or len(set(roster.duties)) != len(roster.duties)):
        raise _not_ready()
    for item in substitutions:
        if (not isinstance(item, ApprovedOccurrenceSubstitution) or not _valid_scope(item.scope)
                or any(not isinstance(v, UUID) for v in (
                    item.change_id, item.entry_id, item.offering_id, item.course_id,
                    item.replacement_teacher_id))
                or not isinstance(item.version, SelectedScheduleVersion)
                or not isinstance(item.version.plan_id, UUID)
                or type(item.version.version_no) is not int or item.version.version_no < 1
                or not isinstance(item.identity, OccurrenceIdentity)
                or type(item.occurrence_date) is not date or not _valid_duty(item.original)
                or type(item.reason) is not str):
            raise _invalid()
        if item.scope != scope:
            raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
        if (item.entry_id != source.entry_id or item.version != source.version
                or item.identity != source.identity or item.occurrence_date != day
                or item.offering_id != roster.offering_id or item.course_id != roster.course_id
                or item.original not in roster.duties or not item.reason.strip()
                or any(d.teacher_id == item.replacement_teacher_id for d in roster.duties)):
            raise _not_ready()
    if len(substitutions) != 1:
        raise WeeklyOccurrenceError("同一课次存在多个代课来源", 409, "overlap")
    item, = substitutions
    # 教学可用性独立于资料完整性；HR权限及范围拒绝仍不得降级或吞掉。
    await teaching_reference_service.validate_teacher_schedule_at(
        session, current_user=current_user, permission_key=permission_key,
        org_id=scope.org_id, teacher_id=item.replacement_teacher_id, course_id=roster.course_id,
        business_date=day, usage="substitution",
    )
    duties = tuple(replace(d, teacher_id=item.replacement_teacher_id) if d == item.original else d
                   for d in roster.duties)
    return SubstitutedEntryCandidate(roster, item.change_id, duties)
