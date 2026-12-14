"""检查拥有的持久化和限定组织的证据投影；不读取人员联系方式或身份凭据。"""
from sqlalchemy import or_, inspect, func, delete
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, org_column_scope_condition, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.modules.organization.models import SysOrg
from app.modules.user_profile.models import SysUser, SysUserOrg
from .teaching_check_models import (EduTeachingCheckBatch as Batch, EduTeachingCheckSource as Source,
    EduTeachingCheckItem as Item, EduTeachingRectification as Task, EduTeachingRectificationEvent as Event)

PREFIX = 'education:teaching-check:'
MAX_ITEMS = 20000
PENDING_EVALUATION_REASON = '待听课：尚未进入可检查日期，暂不计缺项'


def task_filters(user, permission='view'):
    key = PREFIX + permission
    org = org_column_scope_condition(Task.org_id, user, key)
    result = [org] if org is not None else []
    # 仅管理或复核授权可以看组织任务；普通参与人只看本人负责/复核。
    if (resolve_effective_data_scope(user, key) not in {'all', 'organization'} or
            not any(PREFIX + p in user.permissions and resolve_effective_data_scope(user, PREFIX+p) in {'all', 'organization'} for p in ('manage', 'review'))):
        result.append(or_(Task.owner_user_id == user.user_id, Task.reviewer_user_id == user.user_id))
    return result

class TeachingCheckRepository:
    async def organizations(self, session, user):
        condition = org_column_scope_condition(SysOrg.id, user, PREFIX+'view')
        return await self.bounded(session, select(SysOrg).where(SysOrg.deleted_at.is_(None),
            *([condition] if condition is not None else [])).order_by(SysOrg.org_name), 1000)

    async def add_items(self, session, rows):
        session.add_all(rows)
        await session.flush()

    async def names(self, session, ids):
        if not ids:
            return {}
        rows = await self.bounded(session, select(SysUser.id, SysUser.display_name).where(SysUser.id.in_(ids)), 3000)
        return dict(rows)

    async def participant_ids(self, session):
        """授权只读预筛；实际候选和动作仍由auth.get_grants及实时范围复验。"""
        from app.modules.user_role.models import SysUserRole
        from app.modules.role.models import SysRole
        from app.modules.role_permission.models import SysRolePermission
        from app.modules.permission.models import SysPermission
        statement = select(SysUserRole.user_id).join(SysRole, SysRole.id == SysUserRole.role_id).join(
            SysRolePermission, SysRolePermission.role_id == SysRole.id).join(SysPermission, SysPermission.id == SysRolePermission.permission_id).where(
            SysRole.deleted_at.is_(None), SysRole.is_active.is_(True), SysPermission.deleted_at.is_(None),
            SysPermission.is_active.is_(True), SysPermission.permission_key.in_([PREFIX+'submit', PREFIX+'review']))
        return set((await session.exec(statement.distinct())).all())

    async def ready(self, session):
        from app.framework.db.tenant import get_tenant_schema
        def available(sync):
            conn = sync.connection()
            schema = get_tenant_schema() if conn.dialect.name == 'postgresql' else None
            return all(inspect(conn).has_table(t.__tablename__, schema=schema) for t in (Batch, Source, Item, Task, Event))
        return await session.run_sync(available)

    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    async def lock_org(self, session, org_id):
        return (await session.exec(select(SysOrg).where(SysOrg.id == org_id, SysOrg.deleted_at.is_(None)).with_for_update())).one_or_none()

    async def users(self, session, org_id, *, participants_only=False, user_ids=None):
        statement = select(SysUser).where(SysUser.deleted_at.is_(None), SysUser.is_active.is_(True),
            or_(SysUser.org_id == org_id, SysUser.org_access_mode_code == 'all',
                SysUser.id.in_(select(SysUserOrg.user_id).where(SysUserOrg.org_id == org_id))))
        if participants_only:
            statement = statement.where(SysUser.id.in_(await self.participant_ids(session)))
        if user_ids is not None:
            statement = statement.where(SysUser.id.in_(user_ids))
        return await self.bounded(session, statement.order_by(SysUser.display_name), 2000)

    async def bounded(self, session, statement, maximum=MAX_ITEMS):
        rows = (await session.exec(statement.limit(maximum + 1))).all()
        if len(rows) > maximum:
            raise AppException('检查数据超过单批处理上限，请缩小周期或联系管理员核对', 409)
        return rows

    async def delete_period(self, session, batch):
        """组织锁内清理整个周期的未派单快照，防止旧版本重新出现在列表。"""
        ids = select(Batch.id).where(Batch.org_id == batch.org_id,
            Batch.period_code == batch.period_code, Batch.date_from == batch.date_from,
            Batch.date_to == batch.date_to)
        source_ids = select(Source.id).where(Source.batch_id.in_(ids), Source.org_id == batch.org_id)
        item_ids = select(Item.id).where(Item.source_id.in_(source_ids), Item.org_id == batch.org_id)
        linked = (await session.exec(select(Task.id).where(Task.item_id.in_(item_ids)).limit(1))).first()
        if linked:
            raise AppException('本周期已派发整改任务，需保留检查记录作为整改依据，不能删除', 409)
        await session.exec(delete(Item).where(Item.id.in_(item_ids)))
        await session.exec(delete(Source).where(Source.id.in_(source_ids)))
        await session.exec(delete(Batch).where(Batch.id.in_(ids)))

    async def batches(self, session, user, org_id, page, size, *, month_start=None, month_end=None, period=None):
        # 同一自然周期只展示最新检查；旧快照继续供整改任务追溯，不覆盖原始证据。
        filters = [Batch.org_id == org_id, *scoped_conditions(Batch, user, PREFIX+'stats')]
        if period:
            filters.append(Batch.period_code == period)
        if month_start is not None:
            # 跨月周在覆盖的两个月均可查询，不按生成时间筛选。
            filters.extend([Batch.date_from <= month_end, Batch.date_to >= month_start])
        ranked = select(Batch.id, func.row_number().over(
            partition_by=(Batch.org_id, Batch.period_code, Batch.date_from, Batch.date_to),
            order_by=(Batch.created_at.desc(), Batch.id.desc()),
        ).label('position')).where(*filters).subquery()
        statement = select(Batch).where(Batch.id.in_(select(ranked.c.id).where(ranked.c.position == 1)))
        total = (await session.exec(select(func.count()).select_from(statement.subquery()))).one()
        rows = (await session.exec(statement.order_by(Batch.created_at.desc(), Batch.id.desc()).offset((page-1)*size).limit(size))).all()
        return rows, total

    async def batch(self, session, user, id):
        return (await session.exec(select(Batch).where(Batch.id == id, *scoped_conditions(Batch, user, PREFIX+'stats')))).one_or_none()

    async def sources(self, session, batch_id):
        return (await session.exec(select(Source).where(Source.batch_id == batch_id).order_by(Source.source_key))).all()

    async def sources_for_batches(self, session, batch_ids):
        """仅用于已通过组织与统计范围校验的当前页批次，批量读取汇总。"""
        if not batch_ids:
            return []
        return (await session.exec(select(Source).where(Source.batch_id.in_(batch_ids))
            .order_by(Source.source_key))).all()

    async def pending_count(self, session, source):
        if source.source_key != 'evaluation':
            return 0
        return (await session.exec(select(func.count(Item.id)).where(
            Item.org_id == source.org_id, Item.source_id == source.id,
            Item.reason == PENDING_EVALUATION_REASON))).one()

    async def items(self, session, source_id, org_id, page, size, missing_only=True):
        statement = select(Item).where(Item.source_id == source_id, Item.org_id == org_id)
        if missing_only:
            statement = statement.where(Item.is_completed.is_(False), Item.reason != PENDING_EVALUATION_REASON)
        total = (await session.exec(select(func.count()).select_from(statement.subquery()))).one()
        return (await session.exec(statement.order_by(Item.business_key).offset((page-1)*size).limit(size))).all(), total

    async def item_source(self, session, item_id):
        return (await session.exec(select(Item, Source).join(Source, Item.source_id == Source.id).where(Item.id == item_id))).one_or_none()

    async def source(self, session, source_id):
        return (await session.exec(select(Source).where(Source.id == source_id))).one_or_none()

    async def existing_task(self, session, org_id, source, business_key):
        return (await session.exec(select(Task).where(Task.org_id == org_id, Task.source_key == source, Task.business_key == business_key))).one_or_none()

    async def existing_tasks(self, session, org_id, source, business_keys):
        if not business_keys:
            return {}
        rows = await session.exec(select(Task).where(
            Task.org_id == org_id, Task.source_key == source, Task.business_key.in_(business_keys),
        ))
        return {row.business_key: row for row in rows}

    async def task(self, session, user, id, lock=False, permission='view'):
        statement = select(Task).where(Task.id == id, *task_filters(user, permission))
        if lock:
            statement = statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def tasks(self, session, user, org_id, page, size, status):
        statement = select(Task).where(Task.org_id == org_id, *task_filters(user))
        if status:
            statement = statement.where(Task.status_code == status)
        total = (await session.exec(select(func.count()).select_from(statement.subquery()))).one()
        return (await session.exec(statement.order_by(Task.due_date, Task.id).offset((page-1)*size).limit(size))).all(), total

    async def events(self, session, task):
        return (await session.exec(select(Event).where(Event.task_id == task.id, Event.org_id == task.org_id).order_by(Event.version_no))).all()

    async def event_task(self, session, event_id, user):
        row = (await session.exec(select(Event).where(Event.id == event_id))).one_or_none()
        return await self.task(session, user, row.task_id) if row else None

    # 下列只读投影拥有固定组织、日期和字段契约；调用方先要求组织级stats授权。
    async def log_keys(self, session, org_id, start, end):
        from .teaching_log_models import EduTeachingLog as Log
        from .teaching_log_models import EduTeachingLogRevision as Revision
        rows = await self.bounded(session, select(Log.entry_id, Log.lesson_date, Log.teacher_id,
            Log.starts_at_snapshot, Log.ends_at_snapshot, Log.lesson_key).join(Revision,
                (Revision.log_id == Log.id) & (Revision.org_id == Log.org_id) & (Revision.revision_no == Log.version_no)).where(
                Log.org_id == org_id, Log.lesson_date.between(start, end)))
        return rows

    async def attendance_keys(self, session, org_id, start, end):
        from .models import EduAttendanceSession as Attendance
        return await self.bounded(session, select(Attendance.schedule_entry_id, Attendance.session_date,
            Attendance.class_id, Attendance.time_slot_id).where(Attendance.org_id == org_id,
            Attendance.session_type_code == 'class', Attendance.session_date.between(start, end),
            func.coalesce(Attendance.flex_form['status'].as_string(), 'confirmed') == 'confirmed'))

    async def lesson_plans(self, session, org_id, start, end):
        from .lesson_plan_models import EduLessonPlanRequirement as Requirement, EduLessonPlanCheckTask as PlanTask
        return await self.bounded(session, select(Requirement.id, Requirement.lesson_date, Requirement.status_code,
            Requirement.class_name_snapshot, Requirement.course_name_snapshot, Requirement.slot_name_snapshot).join(
            PlanTask, Requirement.task_id == PlanTask.id).where(Requirement.org_id == org_id,
            PlanTask.org_id == org_id, PlanTask.deleted_at.is_(None), PlanTask.status_code.in_(['published', 'closed']),
            Requirement.lesson_date.between(start, end)))

    async def homework(self, session, org_id, start_at, end_at):
        from .homework_models import EduHomeworkTask as Homework, EduHomeworkRecipient as Recipient, EduHomeworkCorrection as Correction
        waiting = select(Correction.id).where(Correction.org_id == org_id,
            Correction.recipient_id == Recipient.id, Correction.resubmission_id.is_(None)).exists()
        return await self.bounded(session, select(Homework.id, Homework.title, Recipient.id, Recipient.status_code, waiting,
            Recipient.student_no_snapshot).join(
            Recipient, Recipient.task_id == Homework.id).where(Homework.org_id == org_id, Recipient.org_id == org_id,
            Homework.deleted_at.is_(None), Homework.status_code.in_(['published', 'closed']),
            or_((Homework.lesson_date >= start_at.date()) & (Homework.lesson_date < end_at.date()),
                Homework.lesson_date.is_(None) & (Homework.deadline_at >= start_at) & (Homework.deadline_at < end_at))))

    def _exam_query(self,org_id):
        from sqlalchemy import literal
        from .exam_register_models import EduExamClassSheet as Sheet,EduExamRegister as Exam
        return select(Sheet.id,Exam.end_date.label('session_date'),Exam.status_code,Exam.exam_name,
            Sheet.class_name_snapshot.label('class_name'),literal('全科成绩').label('course_name'),
            literal(None).label('slot_name'),literal(None).label('sheet_no'),literal(None).label('offering_no')
        ).select_from(Sheet).join(Exam,(Exam.id==Sheet.exam_id)&(Exam.org_id==Sheet.org_id)).where(
            Sheet.org_id==org_id,Exam.org_id==org_id,Exam.is_confirmed.is_(True),Sheet.deleted_at.is_(None),Exam.deleted_at.is_(None))

    async def exams(self,session,org_id,start,end):
        from .exam_register_models import EduExamRegister
        return await self.bounded(session,self._exam_query(org_id).where(EduExamRegister.end_date.between(start,end)))

    async def exam_details(self,session,org_id,ids):
        from .exam_register_models import EduExamClassSheet
        return await self.bounded(session,self._exam_query(org_id).where(EduExamClassSheet.id.in_(ids)))

    async def exam_lead_teachers(self,session,org_id,ids):
        from .exam_register_models import EduExamClassSheet as Sheet,EduExamRegister as Exam
        from .models import EduClassHeadTeacher as Head
        return await self.bounded(session,select(Sheet.id,Head.teacher_id).join(Exam,Exam.id==Sheet.exam_id).join(
            Head,(Head.class_id==Sheet.class_id)&(Head.org_id==Sheet.org_id)).where(
            Sheet.id.in_(ids),Sheet.org_id==org_id,Exam.org_id==org_id,Head.valid_from<=Exam.end_date,
            or_(Head.valid_to.is_(None),Head.valid_to>Exam.end_date),Sheet.deleted_at.is_(None),Exam.deleted_at.is_(None)))

    async def source_owners(self, session, org_id, key, ids):
        """Return (source ID, explicit tenant user ID, teacher ID) for the exact source rows."""
        if key == 'lesson_plan':
            from .lesson_plan_models import EduLessonPlanRequirement as Requirement, EduLessonPlanCheckTask as PlanTask
            statement = select(Requirement.id, Requirement.teacher_id).join(
                PlanTask, Requirement.task_id == PlanTask.id,
            ).where(Requirement.id.in_(ids), Requirement.org_id == org_id,
                PlanTask.org_id == org_id, PlanTask.deleted_at.is_(None))
            return [(id, None, teacher) for id, teacher in await self.bounded(session, statement)]
        if key == 'homework':
            from .homework_models import EduHomeworkTask as Homework, EduHomeworkRecipient as Recipient
            return await self.bounded(session, select(Recipient.id, Homework.teacher_user_id, Homework.teacher_id).join(
                Homework, Recipient.task_id == Homework.id,
            ).where(Recipient.id.in_(ids), Recipient.org_id == org_id,
                Homework.org_id == org_id, Homework.deleted_at.is_(None)))
        if key == 'evaluation':
            from .lesson_evaluation_models import EduLessonEvaluationAssignment as Assignment
            rows = await self.bounded(session, select(Assignment.id, Assignment.evaluator_user_id).where(
                Assignment.id.in_(ids), Assignment.org_id == org_id, Assignment.status_code != 'voided'))
            return [(id, evaluator, None) for id, evaluator in rows]
        raise ValueError('unknown source owner')

    async def teacher_accounts(self, session, org_id, teacher_ids):
        if not teacher_ids:
            return {}
        from app.modules.masterdata.models import MdPerson
        from .models import EduTeacher
        rows = await self.bounded(session, select(
            EduTeacher.id, MdPerson.user_id, func.coalesce(MdPerson.full_name, EduTeacher.teacher_no),
        ).outerjoin(
            MdPerson, (MdPerson.party_id == EduTeacher.party_id) & MdPerson.deleted_at.is_(None),
        ).where(EduTeacher.id.in_(teacher_ids), EduTeacher.org_id == org_id,
            EduTeacher.deleted_at.is_(None)))
        return {id: (account, name) for id, account, name in rows}

    async def evaluations(self, session, org_id, start_at, end_at):
        from .lesson_evaluation_models import EduLessonEvaluationAssignment as Assignment, EduLessonEvaluationTask as Evaluation
        return await self.bounded(session, select(Assignment.id, Evaluation.scheduled_date, Assignment.status_code).join(
            Evaluation, Evaluation.id == Assignment.task_id).where(Assignment.org_id == org_id, Evaluation.org_id == org_id,
            Evaluation.published_at.is_not(None), Evaluation.status_code.not_in(['draft', 'voided']),
            Assignment.status_code != 'voided',
                Evaluation.scheduled_date >= start_at.date(), Evaluation.scheduled_date < end_at.date()))

repository = TeachingCheckRepository()
