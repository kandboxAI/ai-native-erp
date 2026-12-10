"""单开课的课表结构引用检查；不授予变更许可，不推断实际课次。"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import false

from app.auth.dependencies import require_plugin_enabled
from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope, table_scope_condition
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema

from .models import EduCourseOffering, EduScheduleEntry, EduSchedulePlan
from .teaching_reference_repository import repository
from .teaching_reference_service import TeachingReferenceError, _denied, _unavailable

PERMISSION = "education:schedule:view"
MAX_ENTRIES = 200


@dataclass(frozen=True)
class ScheduleImpactReference:
    entry_id: UUID
    plan_id: UUID
    status_code: str


@dataclass(frozen=True)
class OfferingScheduleImpact:
    org_id: UUID
    offering_id: UUID
    status: str
    published: tuple[ScheduleImpactReference, ...]
    historical: tuple[ScheduleImpactReference, ...]
    coverage_complete: bool
    truncated: bool
    can_change: bool = False


async def check_offering_schedule_impact(
    session, *, current_user: AuthenticatedUser, org_id: UUID, offering_id: UUID,
) -> OfferingScheduleImpact:
    """检查所选组织全部可读版本；无日期生效模型，不能解释为未来影响。

    self/related范围或截断时，空结果只表示未发现可见引用。关联方案不可读
    时统一拒绝；不查询隐藏行。软删方案不可用，归档单列并保留历史责任。
    调用者提供租户事务；实际变更须独立鉴权、复验及并发保护。
    """
    await require_plugin_enabled("edu")(current_user)
    if PERMISSION not in current_user.permissions or get_tenant_schema() != current_user.tenant_schema:
        raise _denied()
    if any(not isinstance(value, UUID) for value in (org_id, offering_id)):
        raise TeachingReferenceError("请提供组织和开课UUID", 422, "invalid_payload")
    try:
        scope = resolve_effective_data_scope(current_user, PERMISSION)
        for table in (EduCourseOffering, EduScheduleEntry, EduSchedulePlan):
            condition = table_scope_condition(table, current_user, PERMISSION)
            if condition is not None and condition.compare(false()):
                raise _denied()
    except AppException as exc:
        raise _denied() from exc
    try:
        ensure_org_access(current_user, org_id, PERMISSION)
    except AppException as exc:
        raise _unavailable() from exc
    with session.no_autoflush:
        offering = await repository.offering(session, current_user, PERMISSION, org_id, offering_id)
        if offering is None:
            raise _unavailable()
        entries = await repository.schedule_entries(
            session, current_user, PERMISSION, org_id, offering_id, MAX_ENTRIES + 1)
        truncated = len(entries) > MAX_ENTRIES
        entries = entries[:MAX_ENTRIES]
        plans = await repository.schedule_plans(
            session, current_user, PERMISSION, org_id, {row.plan_id for row in entries})
    published, historical = [], []
    for entry in entries:
        plan = plans.get(entry.plan_id)
        if plan is None:
            raise _unavailable()
        if plan.term_id != offering.term_id:
            raise TeachingReferenceError("开课与课表学期不一致，请先核对资料", 409,
                                         "teaching_reference_mismatch")
        if plan.status_code not in {"draft", "published", "archived"}:
            raise TeachingReferenceError("课表状态暂不支持影响检查", 409, "source_not_ready")
        ref = ScheduleImpactReference(entry.id, plan.id, plan.status_code)
        if plan.status_code == "published":
            published.append(ref)
        elif plan.status_code == "archived":
            historical.append(ref)
    # 这三张当前模型均无department_id；department按现有范围机制退化到组织。
    complete = scope in {"all", "organization", "department"} and not truncated
    status = ("published_reference" if published else "historical_reference" if historical
              else "no_published_reference" if complete else "indeterminate")
    return OfferingScheduleImpact(
        org_id, offering_id, status, tuple(published), tuple(historical), complete, truncated)
