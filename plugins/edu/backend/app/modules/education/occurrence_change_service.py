"""单课次唯一批准变更分派；无范围查询、审批或授课事实。"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from .occurrence_calendar_domain import CalendarDayRule, CalendarDaySelection, resolve_calendar_day
from .occurrence_composition_domain import CalendarEntryCandidate
from .occurrence_identity_domain import OccurrenceIdentity
from .occurrence_move_domain import ApprovedOccurrenceMove, MovedEntryCandidate, project_approved_move
from .occurrence_self_study_domain import (
    ApprovedOccurrenceSelfStudy, SelfStudyEntryCandidate, project_approved_self_study,
)
from .occurrence_substitution_service import (
    ApprovedOccurrenceSubstitution, OccurrenceTeacherRoster, SubstitutedEntryCandidate,
    TeacherDuty, project_approved_substitution,
)
from .occurrence_version_domain import ScheduleVersionScope, SelectedScheduleVersion
from .weekly_occurrence_domain import WeeklyOccurrenceError, WeeklySlot


@dataclass(frozen=True)
class MoveTargetContext:
    slots: tuple[WeeklySlot, ...]
    calendar_rules: tuple[CalendarDayRule, ...]
    calendar_complete: bool
    school_timezone: str


ApprovedChange = ApprovedOccurrenceMove | ApprovedOccurrenceSubstitution | ApprovedOccurrenceSelfStudy
ChangeProjection = (CalendarEntryCandidate | MovedEntryCandidate
                    | SubstitutedEntryCandidate | SelfStudyEntryCandidate)


@dataclass(frozen=True)
class DispatchedEntryCandidate:
    source: OccurrenceTeacherRoster
    projection: ChangeProjection
    occurrence_kind: str
    duties: tuple[TeacherDuty, ...]
    scheduled_teaching_periods: int


def _invalid():
    return WeeklyOccurrenceError("请提供明确的课次、完整名单及全部类型变更来源", 422,
                                 "invalid_payload")


def _not_ready():
    return WeeklyOccurrenceError("课次变更来源未就绪，请核对完整名单和批准集", 409,
                                 "source_not_ready")


def _valid_scope(scope):
    return isinstance(scope, ScheduleVersionScope) and all(isinstance(v, UUID) for v in (
        scope.org_id, scope.term_id, scope.applicability_id))


async def dispatch_occurrence_change(
    session, *, current_user, permission_key: str, scope: ScheduleVersionScope,
    term_start: date, term_end: date, roster: OccurrenceTeacherRoster, roster_complete: bool,
    changes: tuple[ApprovedChange, ...], changes_complete: bool,
    move_target: MoveTargetContext | None = None,
) -> DispatchedEntryCandidate:
    """完整空批准集才常规；多项不论类型/顺序均拒绝，不做组合覆盖。

    调用者负责当前租户/权限、真实普通候选、执行日名单与课程绑定、真实批准
    和全部支持类型来源完整性；布尔或类型名称不是证据。只复用已实现投影，
    不支持串链。调课保留原职责计划，不证明目标日任用/资源许可；代课仍调用
    公开日期任用前置。取消不在这里隐藏，所有来源先检查；展示过滤由未来查询
    负责。外层有效教学量优先于嵌套原计划量，任何结果均不代表确认授课。
    """
    if (not _valid_scope(scope) or not isinstance(roster, OccurrenceTeacherRoster)
            or not _valid_scope(roster.scope)
            or any(not isinstance(v, UUID) for v in (roster.offering_id, roster.course_id))
            or not isinstance(roster.source, CalendarEntryCandidate)
            or not isinstance(roster.duties, tuple)
            or any(not isinstance(d, TeacherDuty) or not isinstance(d.teacher_id, UUID)
                   or type(d.role) is not str or d.role not in {"lead", "assistant"}
                   for d in roster.duties)
            or type(roster_complete) is not bool or type(changes_complete) is not bool
            or not isinstance(changes, tuple)
            or any(type(c) not in (ApprovedOccurrenceMove, ApprovedOccurrenceSubstitution,
                                  ApprovedOccurrenceSelfStudy) for c in changes)):
        raise _invalid()
    if roster.scope != scope:
        raise WeeklyOccurrenceError("关联数据不存在或不可访问", 404, "reference_unavailable")
    source = roster.source
    if (not isinstance(source.calendar, CalendarDaySelection)
            or type(source.calendar.is_cancelled) is not bool
            or not isinstance(source.entry_id, UUID)
            or not isinstance(source.version, SelectedScheduleVersion)
            or not isinstance(source.version.plan_id, UUID)
            or type(source.version.version_no) is not int or source.version.version_no < 1
            or not isinstance(source.identity, OccurrenceIdentity)
            or not isinstance(source.occupied_slot_ids, tuple) or not source.occupied_slot_ids
            or any(not isinstance(v, UUID) for v in source.occupied_slot_ids)
            or len(set(source.occupied_slot_ids)) != len(source.occupied_slot_ids)
            or type(source.planned_teaching_periods) is not int
            or type(source.scheduled_teaching_periods) is not int):
        raise _invalid()
    resolve_calendar_day(scope=scope, term_start=term_start, term_end=term_end,
                         occurrence_date=source.calendar.occurrence_date,
                         rules=(), coverage_complete=True)
    if (not roster_complete or not changes_complete
            or len(set(roster.duties)) != len(roster.duties)
            or source.planned_teaching_periods not in (0, len(source.occupied_slot_ids))
            or source.scheduled_teaching_periods != (
                0 if source.calendar.is_cancelled else source.planned_teaching_periods)
            or (source.planned_teaching_periods > 0 and not roster.duties)):
        raise _not_ready()
    # 必须在任何分派/任用读取之前检查全集，不能按分支丢弃其他批准。
    if len(changes) > 1:
        raise WeeklyOccurrenceError("同一课次存在多个批准变更来源", 409, "overlap")
    move = bool(changes) and isinstance(changes[0], ApprovedOccurrenceMove)
    if (move and not isinstance(move_target, MoveTargetContext)
            or not move and move_target is not None):
        raise _invalid()
    if not changes:
        cancelled = source.calendar.is_cancelled
        return DispatchedEntryCandidate(roster, source, "cancelled" if cancelled else "regular",
                                        () if cancelled else roster.duties,
                                        source.scheduled_teaching_periods)
    common = dict(scope=scope, term_start=term_start, term_end=term_end)
    if move:
        projection = project_approved_move(
            **common, source=source, moves=changes, moves_complete=True,
            target_slots=move_target.slots, target_calendar_rules=move_target.calendar_rules,
            target_calendar_complete=move_target.calendar_complete,
            school_timezone=move_target.school_timezone,
        )
        return DispatchedEntryCandidate(roster, projection, "moved", roster.duties,
                                        projection.scheduled_teaching_periods)
    if isinstance(changes[0], ApprovedOccurrenceSubstitution):
        projection = await project_approved_substitution(
            session, **common, current_user=current_user, permission_key=permission_key,
            roster=roster, substitutions=changes, substitutions_complete=True,
        )
        return DispatchedEntryCandidate(roster, projection, "substituted", projection.duties,
                                        source.scheduled_teaching_periods)
    projection = project_approved_self_study(
        **common, roster=roster, roster_complete=True, changes=changes, changes_complete=True,
    )
    return DispatchedEntryCandidate(roster, projection, "self_study", projection.duties,
                                    projection.scheduled_teaching_periods)
