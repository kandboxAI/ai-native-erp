"""EDU课表写入的统一父锁及冻结保护，含旧ORM与批量DML入口。"""

from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema

# Only the publication owner uses this identity token for fixed metadata fields.
# It never bypasses entry/content writes or ordinary ORM protection.
PUBLICATION_METADATA_TOKEN = object()


class FrozenScheduleError(AppException):
    def __init__(self):
        super().__init__('课表已冻结，请复制为新版本；审批生效与撤回请使用版本审批入口', 409)
        self.reason_key = 'schedule_frozen'


def _available(connection):
    schema = get_tenant_schema() if connection.dialect.name == 'postgresql' else None
    return inspect(connection).has_table('edu_sched_plan_revision', schema=schema)


def _protect(connection, plan_ids):
    from .models import EduSchedulePlan
    from .schedule_source_models import EduSchedulePlanRevision
    if not plan_ids:
        return
    # Every old and new writer serializes against snapshot's parent-plan lock.
    connection.execute(select(EduSchedulePlan.id).where(
        EduSchedulePlan.id.in_(plan_ids)).order_by(EduSchedulePlan.id).with_for_update()).all()
    if _available(connection) and connection.execute(select(EduSchedulePlanRevision.id).where(
            EduSchedulePlanRevision.plan_id.in_(plan_ids)).limit(1)).first() is not None:
        raise FrozenScheduleError()


def _before_flush(session, *_):
    from .models import EduScheduleEntry, EduSchedulePlan
    ids = set()
    for row in (*session.new, *session.dirty, *session.deleted):
        if isinstance(row, EduScheduleEntry):
            ids.add(row.plan_id)
            history = inspect(row).attrs.plan_id.history
            ids.update(history.deleted)
        elif isinstance(row, EduSchedulePlan) and row not in session.new:
            ids.add(row.id)
    if ids:
        _protect(session.connection(), ids)


def _before_execute(state):
    if not (state.is_update or state.is_delete or state.is_insert):
        return
    statement = state.statement
    table = getattr(statement, 'table', None)
    if table is None or table.name not in {'edu_sched_plan', 'edu_sched_entry'}:
        return
    if table.name=='edu_sched_entry':
        values=getattr(statement,'_values',None) or {}
        names={getattr(key,'name',key) for key in values}
        parameters=state.parameters or ()
        if isinstance(parameters,dict):
            parameters=(parameters,)
        if state.is_insert or (state.is_update and ('plan_id' in names
                or any('plan_id' in params for params in parameters))):
            # A bulk parent reassignment or INSERT has no trustworthy row
            # history for both parents. Existing writers use guarded ORM rows.
            raise AppException('课表条目新增或跨方案复制请使用受控编排入口',409)
    if state.is_insert:
        return
    connection = state.session.connection()
    if (table.name == 'edu_sched_plan' and state.is_update
            and state.execution_options.get('edu_publication_metadata') is PUBLICATION_METADATA_TOKEN):
        names={getattr(key,'name',key) for key in (getattr(statement,'_values',None) or {})}
        if names and names <= {'status_code','is_current','published_at','published_by','updated_at','updated_by'}:
            return
    column = table.c.id if table.name == 'edu_sched_plan' else table.c.plan_id
    query = select(column)
    if statement.whereclause is not None:
        query = query.where(statement.whereclause)
    ids = set(connection.execute(query).scalars())
    _protect(connection, ids)


def install_guards():
    if not event.contains(Session, 'before_flush', _before_flush):
        event.listen(Session, 'before_flush', _before_flush)
        event.listen(Session, 'do_orm_execute', _before_execute)
