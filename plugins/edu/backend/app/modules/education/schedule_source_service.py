"""只读真实来源引用基础；不产生可执行版本或批准/发布许可。"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema

from .models import EduClass, EduClassMajor, EduMajor, EduSchedulePlan, EduTerm
from .occurrence_version_domain import ScheduleVersionScope
from .schedule_source_models import (
    EduScheduleApplicability as Applicability, EduSchedulePlanApproval as Approval,
    EduSchedulePlanRevision as Revision,
)
from .schedule_source_repository import repository

READ_PERMISSION = "education:schedule:view"


class ScheduleSourceError(AppException):
    def __init__(self, message, status_code, reason_key):
        super().__init__(message, status_code)
        self.reason_key = reason_key


@dataclass(frozen=True)
class ScheduleEffectivityReference:
    effectivity_id: UUID
    approval_id: UUID
    plan_revision_id: UUID
    plan_id: UUID
    version_no_snapshot: int
    valid_from: date
    valid_to: date | None


@dataclass(frozen=True)
class ScheduleSourceFoundation:
    """仅持久引用，不含完整条目/作息/校历；不能传作EffectiveScheduleVersion。"""

    scope: ScheduleVersionScope
    class_id: UUID
    class_major_id: UUID | None
    term_start_date_snapshot: date
    term_end_date_snapshot: date
    business_date: date
    selected: ScheduleEffectivityReference
    bindings: tuple[ScheduleEffectivityReference, ...]


def _not_ready():
    return ScheduleSourceError("课表来源引用未就绪，请核对适用对象、批准依据及冻结修订", 409, "source_not_ready")


def _unavailable():
    return ScheduleSourceError("课表来源不存在或无权访问", 404, "source_unavailable")


def _overlap():
    return ScheduleSourceError("课表来源适用或生效区间重叠", 409, "overlap")


def _period(start, end, term_start, term_end):
    if (type(start) is not date or (end is not None and type(end) is not date)
            or type(term_start) is not date or type(term_end) is not date
            or term_start > term_end or not term_start <= start <= term_end
            or (end is not None and (end <= start or (end - term_end).days > 1))):
        raise _not_ready()


def _overlaps(rows):
    ordered = sorted(rows, key=lambda row: row.valid_from)
    for previous, current in zip(ordered, ordered[1:]):
        if previous.valid_to is None or current.valid_from < previous.valid_to:
            raise _overlap()
    return ordered


async def _row(session, user, org_id, model, row_id):
    row = await repository.row(session, user, READ_PERMISSION, org_id, model, row_id)
    if row is None:
        raise _unavailable()
    return row


async def _check_applicability(session, user, org_id, row):
    _period(row.valid_from, row.valid_to, row.term_start_date_snapshot, row.term_end_date_snapshot)
    await _row(session, user, org_id, EduTerm, row.term_id)
    await _row(session, user, org_id, EduClass, row.class_id)
    if row.class_major_id is not None:
        group = await _row(session, user, org_id, EduClassMajor, row.class_major_id)
        if group.class_id != row.class_id:
            raise _not_ready()
        await _row(session, user, org_id, EduMajor, group.major_id)


async def read_schedule_source_foundation(session, *, current_user, org_id: UUID,
                                          applicability_id: UUID, business_date: date) -> ScheduleSourceFoundation:
    """读取整个适用对象的真实引用并选择日期；无补证、状态回退或任何写入。

    成功只说明关系基础可读。真实D3b批准写入、完整冻结子表、校历/作息和
    批准源完整加载尚未实现，调用者不能据此开放实际课次或冲突/财务许可。
    """
    user = current_user
    await require_plugin_enabled("edu")(user)
    if (READ_PERMISSION not in user.permissions or get_tenant_schema() != user.tenant_schema
            or not isinstance(user.user_id, UUID)):
        raise ScheduleSourceError("无权访问课表来源", 403, "permission_denied")
    if (not all(isinstance(value, UUID) for value in (org_id, applicability_id))
            or type(business_date) is not date):
        raise ScheduleSourceError("请提供真实组织、适用对象UUID和明确业务日期", 422, "invalid_payload")
    try:
        if resolve_effective_data_scope(user, READ_PERMISSION) not in {"all", "organization"}:
            raise ScheduleSourceError("完整课表来源暂不支持当前数据范围", 403, "permission_denied")
    except AppException as exc:
        raise ScheduleSourceError("完整课表来源暂不支持当前数据范围", 403, "permission_denied") from exc
    try:
        ensure_org_access(user, org_id, READ_PERMISSION)
    except AppException as exc:
        raise _unavailable() from exc

    with session.no_autoflush:
        app = await _row(session, user, org_id, Applicability, applicability_id)
        peers = await repository.applicability_peers(session, user, READ_PERMISSION, org_id, app.term_id, app.class_id)
        for peer in peers:
            await _check_applicability(session, user, org_id, peer)
        _overlaps(peers)  # Validate conflicts even if outside the requested day.
        if not app.term_start_date_snapshot <= business_date <= app.term_end_date_snapshot:
            raise ScheduleSourceError("业务日期必须在适用对象的冻结学期内", 400, "invalid_date_window")
        if business_date < app.valid_from or (app.valid_to is not None and business_date >= app.valid_to):
            raise _not_ready()

        rows = await repository.effectivities(session, user, READ_PERMISSION, org_id, applicability_id)
        references, revisions = [], set()
        for row in rows:
            approval = await _row(session, user, org_id, Approval, row.approval_id)
            revision = await _row(session, user, org_id, Revision, row.plan_revision_id)
            plan = await _row(session, user, org_id, EduSchedulePlan, revision.plan_id)
            initial=False
            if approval.authorization_kind_key=='initial_publication':
                from .schedule_release_service import verify_initial_approval
                initial=await verify_initial_approval(session,user,org_id,approval)
            if (approval.applicability_id != app.id or approval.plan_revision_id != revision.id
                    or revision.term_id != app.term_id or plan.term_id != app.term_id
                    or revision.term_start_date_snapshot != app.term_start_date_snapshot
                    or revision.term_end_date_snapshot != app.term_end_date_snapshot
                    or (approval.submitted_by == approval.approved_by and not initial)
                    or (approval.authorization_kind_key != "review" and not initial) or approval.approved_at is None
                    or type(revision.version_no_snapshot) is not int or revision.version_no_snapshot < 1):
                raise _not_ready()
            _period(row.valid_from, row.valid_to, app.term_start_date_snapshot, app.term_end_date_snapshot)
            if (row.valid_from < app.valid_from or (app.valid_to is not None
                    and (row.valid_to is None or row.valid_to > app.valid_to))):
                raise _not_ready()
            if revision.id in revisions:
                raise _overlap()
            revisions.add(revision.id)
            references.append(ScheduleEffectivityReference(
                row.id, approval.id, revision.id, revision.plan_id, revision.version_no_snapshot,
                row.valid_from, row.valid_to,
            ))
        ordered = tuple(_overlaps(references))
        selected = next((row for row in ordered if row.valid_from <= business_date
                         and (row.valid_to is None or business_date < row.valid_to)), None)
        if selected is None:
            raise _not_ready()
        return ScheduleSourceFoundation(
            ScheduleVersionScope(org_id, app.term_id, app.id), app.class_id, app.class_major_id,
            app.term_start_date_snapshot, app.term_end_date_snapshot, business_date, selected, ordered,
        )
