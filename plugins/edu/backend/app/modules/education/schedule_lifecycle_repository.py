"""R1生命周期持久化及范围契约；所有SQL归本Repository。"""

from sqlalchemy import func, or_, inspect
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from .teacher_lesson_calendar_service import calendar_read_conditions
from app.framework.db.models import utc_now
from .schedule_lifecycle_models import EduScheduleReviewRequest as Request


class ScheduleLifecycleRepository:
    async def release_notice_jobs(self, session, user, org_id, job):
        """同一整版发布的班级通知共用一次投递；仅合并同一生效事件。"""
        from .schedule_lifecycle_models import EduScheduleReleaseItem as Item, EduScheduleNoticeJob as Job
        event = job.event_key.rsplit(':', 1)[-1]
        if event not in {'published', 'approved'} or not await self.available(session, 'edu_sched_release_item'):
            return None, [job]
        release_id = (await session.exec(select(Item.release_id).where(
            Item.request_id == job.request_id, Item.org_id == org_id,
        ))).first()
        if release_id is None:
            return None, [job]
        statement = select(Job).join(Item, Item.request_id == Job.request_id).where(
            Item.release_id == release_id, Item.org_id == org_id, Job.org_id == org_id,
            Job.event_key.like(f'%:{event}'), *calendar_read_conditions(Job, user, 'education:schedule:view', org_id),
        ).order_by(Job.id).with_for_update()
        jobs = list((await session.exec(statement)).all())
        return (release_id, jobs) if jobs else (None, [job])
    async def workflow_detail(self, session, business_id, *, whole_class=False):
        """仅供公共流程在验证实例/任务授权后调用；输出本组织绑定的最小业务摘要。"""
        from .schedule_lifecycle_models import (EduScheduleCalendarRevision, EduScheduleCalendarDay,
            EduScheduleOccurrenceChange)
        from .schedule_snapshot_models import EduSchedulePlanSnapshot, EduScheduleEntrySnapshot
        from .schedule_source_models import EduScheduleApplicability,EduSchedulePlanRevision
        from .models import EduClass,EduCourse
        request=(await session.exec(select(Request).where(Request.id==business_id))).one_or_none()
        if request is None:
            return {'fields':[{'label':'提示','value':'申请不存在'}],'tables':[]}
        org=request.org_id
        scope=(await session.exec(select(EduScheduleApplicability).where(
            EduScheduleApplicability.id==request.applicability_id,EduScheduleApplicability.org_id==org))).one()
        calendar=(await session.exec(select(EduScheduleCalendarRevision).where(
            EduScheduleCalendarRevision.id==request.calendar_revision_id,EduScheduleCalendarRevision.org_id==org))).one()
        header=(await session.exec(select(EduSchedulePlanSnapshot).where(
            EduSchedulePlanSnapshot.id==request.snapshot_id,EduSchedulePlanSnapshot.org_id==org))).one()
        revision=(await session.exec(select(EduSchedulePlanRevision).where(
            EduSchedulePlanRevision.id==header.plan_revision_id,EduSchedulePlanRevision.org_id==org))).one()
        class_name=(await session.exec(select(EduClass.class_name).where(
            EduClass.id==scope.class_id,EduClass.org_id==org))).first()
        entry_statement=select(EduScheduleEntrySnapshot,EduCourse.course_name).join(
            EduCourse,EduCourse.id==EduScheduleEntrySnapshot.course_id).where(
            EduScheduleEntrySnapshot.snapshot_id==header.id,EduScheduleEntrySnapshot.org_id==org,
            EduScheduleEntrySnapshot.class_id==scope.class_id,EduCourse.org_id==org)
        if not whole_class:
            entry_statement=entry_statement.where(EduScheduleEntrySnapshot.class_major_id==scope.class_major_id)
        entries=(await session.exec(entry_statement.order_by(
            EduScheduleEntrySnapshot.weekday_snapshot,EduScheduleEntrySnapshot.id).limit(2001))).all()
        days=(await session.exec(select(EduScheduleCalendarDay).where(
            EduScheduleCalendarDay.calendar_revision_id==calendar.id,EduScheduleCalendarDay.org_id==org
        ).order_by(EduScheduleCalendarDay.occurrence_date).limit(367))).all()
        changes=(await session.exec(select(EduScheduleOccurrenceChange).where(
            EduScheduleOccurrenceChange.request_id==request.id,EduScheduleOccurrenceChange.org_id==org
        ).order_by(EduScheduleOccurrenceChange.id).limit(3))).all()
        return {'fields':[{'label':'业务','value':'课表版本' if request.request_kind_key=='schedule' else '课次变更'},
            {'label':'班级','value':class_name or '已归档班级'},{'label':'版本','value':str(revision.version_no_snapshot)},
            {'label':'生效区间','value':f'{request.valid_from} 至 {request.valid_to or "学期结束"}（截止日不含）'},
            {'label':'学校时区','value':header.school_timezone_snapshot},{'label':'校历修订','value':str(calendar.revision_no)}],
            'tables':[{'title':'冻结安排','columns':[
                {'prop':key,'label':label} for key,label in (
                    ('class_name','班级'),('course_name','课程'),('target_scope','授课范围'),
                    ('weekday','星期'),('week_pattern','周规则'),('periods','连排节数'))],
                'rows':[{'class_name':class_name or '已归档班级','course_name':name or '已归档课程',
                    'target_scope':'专业课程' if e.class_major_id else '全班',
                    'weekday':f'星期{dict(enumerate("一二三四五六日",1)).get(e.weekday_snapshot,e.weekday_snapshot)}',
                    'week_pattern':{'every':'每周','odd':'单周','even':'双周'}.get(e.week_pattern_code_snapshot,e.week_pattern_code_snapshot),
                    'periods':e.consecutive_periods_snapshot} for e,name in entries]},
                {'title':'校历例外','columns':[{'prop':key,'label':label} for key,label in
                    (('date','执行日期'),('action','安排'),('teaching_date','教学模板日'),('reason','原因'))],
                 'rows':[{'date':str(d.occurrence_date),'action':'停课' if d.action_code=='cancelled' else '调休',
                     'teaching_date':str(d.teaching_date or ''),'reason':d.reason} for d in days]},
                {'title':'变更明细','columns':[{'prop':key,'label':label} for key,label in
                    (('date','原执行日'),('kind','方式'),('target_date','目标日'),('reason','原因'))],
                 'rows':[{'date':str(c.source_date),'kind':{'move':'调课','extra':'补课','substitute':'代课','self_study':'自习','cancelled':'停课'}.get(c.change_kind_code,c.change_kind_code),
                     'target_date':str(c.target_date or ''),'reason':c.reason} for c in changes]}]}

    async def options(self, session, user, permission, org_id):
        from app.modules.masterdata.models import MdPerson
        from .models import EduClass, EduCourse, EduTeacher, EduRoom
        result={}
        for key,model,label in (('classes',EduClass,'class_name'),('courses',EduCourse,'course_name'),
                               ('teachers',EduTeacher,'teacher_no'),('rooms',EduRoom,'room_name')):
            if model is EduTeacher:
                teacher_label = func.coalesce(func.nullif(func.trim(MdPerson.full_name), ""), EduTeacher.teacher_no)
                statement = select(EduTeacher.id, teacher_label).outerjoin(
                    MdPerson, (MdPerson.party_id == EduTeacher.party_id) & MdPerson.deleted_at.is_(None)
                )
            else:
                statement = select(model.id, getattr(model, label))
            statement = statement.where(model.org_id==org_id,
                model.is_active.is_(True),model.deleted_at.is_(None),*scoped_conditions(model,user,permission)
            ).order_by(model.id).limit(10001)
            values=tuple((await session.exec(statement)).all())
            if len(values)>10000:
                from .schedule_lifecycle_service import ScheduleLifecycleError
                raise ScheduleLifecycleError('资源过多，请先缩小组织范围')
            result[key]=[{'value':r[0],'label':r[1]} for r in values]
        return result

    async def ready(self, session):
        return not await self.readiness_issues(session)

    async def readiness_issues(self, session):
        """仅返回缺失结构名称，供管理员定位；不读取或返回业务数据。"""
        from . import schedule_lifecycle_models, schedule_snapshot_models, schedule_source_models
        tables={v.__table__.name for module in (schedule_lifecycle_models,schedule_snapshot_models,schedule_source_models)
                for v in vars(module).values() if isinstance(v,type) and hasattr(v,'__table__')}
        issues=[]
        for name in sorted(tables):
            if not await self.available(session,name):
                issues.append(f'缺少表：{name}')
        if issues:
            return issues
        from app.framework.db.tenant import get_tenant_schema
        connection=await session.connection()
        columns=await connection.run_sync(lambda c: inspect(c).get_columns('edu_sched_plan_effectivity',
            schema=get_tenant_schema() if c.dialect.name=='postgresql' else None))
        approval_columns=await connection.run_sync(lambda c: inspect(c).get_columns('edu_sched_plan_approval',
            schema=get_tenant_schema() if c.dialect.name=='postgresql' else None))
        checks=await connection.run_sync(lambda c: inspect(c).get_check_constraints('edu_sched_plan_approval',
            schema=get_tenant_schema() if c.dialect.name=='postgresql' else None))
        if not any(c['name']=='status_code' for c in columns):
            issues.append('缺少字段：edu_sched_plan_effectivity.status_code')
        if not any(c['name']=='authorization_kind_key' for c in approval_columns):
            issues.append('缺少字段：edu_sched_plan_approval.authorization_kind_key')
        if not any('different_reviewer' in (c.get('name') or '')
                and 'authorization_kind_key' in c.get('sqltext','') for c in checks):
            issues.append('课表审批约束未更新：ck_edu_sched_plan_approval_different_reviewer（首次发布授权）')
        return issues

    async def available(self, session, table_name='edu_sched_review_request'):
        from app.framework.db.tenant import get_tenant_schema
        connection = await session.connection()
        return await connection.run_sync(lambda c: inspect(c).has_table(table_name,
            schema=get_tenant_schema() if c.dialect.name == 'postgresql' else None))

    async def pending_jobs(self, session):
        from .schedule_lifecycle_models import EduScheduleNoticeJob
        statement=select(EduScheduleNoticeJob).where(
            or_(EduScheduleNoticeJob.status_code.in_(['pending','failed']),
                (EduScheduleNoticeJob.status_code == 'needs_attention') &
                EduScheduleNoticeJob.last_error_key.in_(['recipient_account_missing','no_applicable_recipients'])),
            EduScheduleNoticeJob.attempt_count < 5,
        ).order_by(EduScheduleNoticeJob.created_at).limit(25)
        return tuple((await session.exec(statement)).all())

    async def operator_identity(self, session, actor_user_id):
        from app.modules.user_profile.models import SysUser
        from app.auth.models import AuthTenant
        from app.framework.db.tenant import get_tenant_schema
        user=(await session.exec(select(SysUser).where(SysUser.id==actor_user_id,
            SysUser.is_active.is_(True),SysUser.deleted_at.is_(None)))).one_or_none()
        tenant=(await session.exec(select(AuthTenant).where(AuthTenant.schema_name==get_tenant_schema(),
            AuthTenant.is_active.is_(True)))).one_or_none()
        return (user.auth_user_id,tenant.id) if user is not None and tenant is not None else None

    async def fail_job_operator(self, session, job_id):
        from .schedule_lifecycle_models import EduScheduleNoticeJob
        row=(await session.exec(select(EduScheduleNoticeJob).where(
            EduScheduleNoticeJob.id==job_id).with_for_update())).one_or_none()
        if row is not None and row.status_code!='sent':
            row.status_code='needs_attention'
            row.last_error_key='operator_authorization_changed'
            row.attempt_count+=1
            session.add(row)
            await session.flush()

    async def rows(self, session, user, permission, org_id, model, *, equals=None, included=None, limit=10001, lock=False):
        statement = select(model).where(model.org_id == org_id, *calendar_read_conditions(model, user, permission, org_id))
        for name, value in (equals or {}).items():
            statement = statement.where(getattr(model, name) == value)
        for name, values in (included or {}).items():
            statement = statement.where(getattr(model, name).in_(values))
        statement = statement.order_by(model.id).limit(limit)
        if lock:
            statement = statement.with_for_update()
        return tuple((await session.exec(statement)).all())

    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    async def change(self, session, row, actor, **values):
        for name, value in values.items():
            setattr(row, name, value)
        row.updated_by, row.updated_at = actor, utc_now()
        session.add(row)
        await session.flush()
        return row

    async def workflow(self, session, instance_id, *, lock=True):
        from app.modules.workflow.models import WfInstance
        statement = select(WfInstance).where(WfInstance.id == instance_id)
        if lock:
            statement = statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def workflows(self, session, org_id, instance_ids):
        from app.modules.workflow.models import WfInstance
        if not instance_ids:
            return {}
        return {row.id: row for row in (await session.exec(select(WfInstance).where(
            WfInstance.org_id == org_id, WfInstance.id.in_(instance_ids),
        ))).all()}

    async def approved_changes(self, session, user, permission, org_id, applicability_id=None, *, applicability_ids=None):
        from .schedule_lifecycle_models import EduScheduleOccurrenceChange as Change
        app_ids = set(applicability_ids if applicability_ids is not None else [applicability_id])
        statement = select(Change).join(Request, Request.id == Change.request_id).where(
            Change.org_id == org_id, Request.org_id == org_id,
            Request.applicability_id.in_(app_ids),
            Request.status_code == 'approved',
            Request.request_kind_key == 'change',
            *calendar_read_conditions(Change, user, permission, org_id), *calendar_read_conditions(Request, user, permission, org_id),
        ).order_by(Change.id).limit(10001 * len(app_ids))
        return tuple((await session.exec(statement)).all())

    async def notice_recipients(self, session, org_id, class_id, teacher_ids, day):
        """按受影响班级和生效日取已有有效账号；未绑定账号的人员直接跳过。

        人员关联确定租户用户，不要求用户主组织等于教学组织（可为下属部门）。
        返回值第二项保留旧调用契约，不再以账号完整性阻塞通知。
        """
        from app.modules.masterdata.models import MdPerson
        from app.modules.user_profile.models import SysUser
        from .models import EduTeacher, EduStudent, EduClassMember, EduClassHeadTeacher
        from .grade_repository import grade_repository
        from .scope import _open
        teacher_ids = {value for value in teacher_ids if value is not None}
        heads = (await session.exec(select(EduClassHeadTeacher.teacher_id).where(
            EduClassHeadTeacher.org_id == org_id, EduClassHeadTeacher.class_id == class_id,
            _open(EduClassHeadTeacher, day),
        ))).all()
        teacher_ids.update(heads)
        people = set((await session.exec(select(EduTeacher.party_id).where(
            EduTeacher.id.in_(teacher_ids), EduTeacher.org_id == org_id,
            EduTeacher.is_active.is_(True), EduTeacher.deleted_at.is_(None),
        ))).all()) if teacher_ids else set()
        students = tuple((await session.exec(select(EduStudent.id, EduStudent.party_id).join(
            EduClassMember, EduClassMember.student_id == EduStudent.id).where(
            EduClassMember.class_id == class_id, EduClassMember.org_id == org_id,
            _open(EduClassMember, day), EduStudent.org_id == org_id, EduStudent.deleted_at.is_(None),
        ))).all())
        people.update(row.party_id for row in students)
        ids = set((await session.exec(select(SysUser.id).join(MdPerson, MdPerson.user_id == SysUser.id).where(
            MdPerson.party_id.in_(people), MdPerson.deleted_at.is_(None),
            SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
        ))).all()) if people else set()
        parents = await grade_repository.guardian_user_ids(session, [r.id for r in students], day) if students else []
        if parents:
            ids.update((await session.exec(select(SysUser.id).where(SysUser.id.in_(parents),
                SysUser.is_active.is_(True), SysUser.deleted_at.is_(None)))).all())
        return tuple(sorted(ids, key=str)), False


repository = ScheduleLifecycleRepository()
