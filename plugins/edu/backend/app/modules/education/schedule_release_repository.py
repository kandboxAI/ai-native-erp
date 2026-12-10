"""整版发布的数据访问；不执行跨租户查询。"""
from sqlalchemy import update, delete, or_, func
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from app.framework.db.models import utc_now
from .models import EduSchedulePlan, EduTerm
from .schedule_lifecycle_repository import repository as lifecycle_repo
from .schedule_lifecycle_models import (EduScheduleRelease as Release,
    EduScheduleReleaseItem as Item, EduScheduleTermCalendar as TermCalendar,
    EduScheduleTermCalendarDay as TermDay)

class ScheduleReleaseRepository:
    async def calendar_adjustment_count(self,session,org_id,term_id,start,end):
        from .schedule_calendar_adjustment_repository import repository
        if not await repository.available(session):return 0
        from .schedule_calendar_adjustment_models import EduScheduleCalendarAdjustment as A,EduScheduleCalendarAdjustmentDay as D
        return int((await session.exec(select(func.count(D.id)).join(A,A.id==D.adjustment_id).where(
            A.org_id==org_id,D.org_id==org_id,A.term_id==term_id,A.status_code.in_(['pending','approved']),
            D.occurrence_date.between(start,end)))).one())

    async def linked_business_counts(self, session, org_id, term_id, start, end, timezone):
        """课表发布拥有者的组织级存在性契约：只返回计数，不暴露请假事由等资料。"""
        from datetime import datetime, time, timedelta
        from zoneinfo import ZoneInfo
        from .teacher_leave_models import EduTeacherLeave as Leave
        from .exam_session_models import EduExamSession as Exam
        from .schedule_change_models import EduScheduleChange as LegacyChange
        from .schedule_lifecycle_models import EduScheduleOccurrenceChange as Change, EduScheduleReviewRequest as Request
        from .models import EduCourseOffering as Offering, EduScheduleEntry as Entry
        lower=datetime.combine(start,time.min,tzinfo=ZoneInfo(timezone))
        upper=datetime.combine(end+timedelta(days=1),time.min,tzinfo=ZoneInfo(timezone))
        leave=(await session.exec(select(func.count(Leave.id)).where(
            Leave.org_id==org_id,Leave.deleted_at.is_(None),
            Leave.status_code.in_(['draft','submitted','approved']),
            Leave.from_at<upper,Leave.to_at>lower))).one()
        exam=(await session.exec(select(func.count(Exam.id)).join(Offering,Offering.id==Exam.offering_id).where(
            Exam.org_id==org_id,Offering.org_id==org_id,Offering.term_id==term_id,
            Exam.deleted_at.is_(None),Exam.status_code!='cancelled',
            Exam.session_date>=start,Exam.session_date<=end))).one()
        legacy=(await session.exec(select(func.count(LegacyChange.id)).join(Entry,Entry.id==LegacyChange.original_entry_id)
            .join(EduSchedulePlan,EduSchedulePlan.id==Entry.plan_id).where(
                LegacyChange.org_id==org_id,Entry.org_id==org_id,EduSchedulePlan.org_id==org_id,
                EduSchedulePlan.term_id==term_id,
                LegacyChange.status_code.in_(['pending_counterpart','pending_approval','approved']),
                or_(LegacyChange.original_date.between(start,end),LegacyChange.target_date.between(start,end))))).one()
        changed=(await session.exec(select(func.count(Change.id)).join(Request,Request.id==Change.request_id)
            .join(Entry,Entry.id==Change.entry_id).join(EduSchedulePlan,EduSchedulePlan.id==Entry.plan_id).where(
                Change.org_id==org_id,Request.org_id==org_id,Entry.org_id==org_id,EduSchedulePlan.org_id==org_id,
                EduSchedulePlan.term_id==term_id,Request.status_code.in_(['pending','approved']),
                or_(Change.source_date.between(start,end),Change.target_date.between(start,end))))).one()
        return {'leave':int(leave),'exam':int(exam),'change':int(legacy)+int(changed)}

    async def lock_term(self, session, user, org_id, term_id, permission):
        return (await session.exec(select(EduTerm).where(EduTerm.id==term_id,
            EduTerm.org_id==org_id,*scoped_conditions(EduTerm,user,permission)).with_for_update())).one_or_none()

    async def plans(self, session, user, org_id, term_id, permission):
        return tuple((await session.exec(select(EduSchedulePlan).where(
            EduSchedulePlan.org_id==org_id,EduSchedulePlan.term_id==term_id,
            *scoped_conditions(EduSchedulePlan,user,permission)).order_by(EduSchedulePlan.version_no.desc()))).all())

    async def delete_days(self, session, calendar_id, org_id):
        await session.exec(delete(TermDay).where(TermDay.term_calendar_id==calendar_id,TermDay.org_id==org_id))

    async def publication_fields(self, session, user, org_id, plan_id, **values):
        from .schedule_write_guard_repository import PUBLICATION_METADATA_TOKEN
        allowed={'status_code','is_current','published_at','published_by','updated_at','updated_by'}
        if not set(values)<=allowed:
            raise ValueError('发布拥有者只可修改状态字段')
        values.update(updated_at=utc_now(),updated_by=user.user_id)
        statement=update(EduSchedulePlan).where(EduSchedulePlan.id==plan_id,
            EduSchedulePlan.org_id==org_id,*scoped_conditions(EduSchedulePlan,user,'education:schedule:view'))
        statement=statement.values(**values).execution_options(synchronize_session=False,
            edu_publication_metadata=PUBLICATION_METADATA_TOKEN)
        await session.exec(statement)
        plan=await session.get(EduSchedulePlan,plan_id)
        if plan is not None:await session.refresh(plan)

    async def synchronize_flags(self,session):
        """已批准排期的状态缓存；不创建批准、生效关系或改写课表内容。"""
        from zoneinfo import ZoneInfo
        from .schedule_lifecycle_models import EduScheduleCalendarRevision as Calendar
        from .schedule_write_guard_repository import PUBLICATION_METADATA_TOKEN
        records=(await session.exec(select(Release,Calendar.school_timezone_snapshot).join(
            Calendar,Calendar.id==Release.calendar_revision_id).where(
            Release.status_code=='approved',Calendar.org_id==Release.org_id))).all()
        active={}
        for release,zone in records:
            day=utc_now().astimezone(ZoneInfo(zone)).date()
            key=(release.org_id,release.term_id)
            if release.valid_to is not None and day>=release.valid_to:
                active.setdefault(key,None)
            if release.valid_from<=day and (release.valid_to is None or day<release.valid_to):
                if active.get(key) is not None:raise ValueError('同一学期存在重叠发布，不能同步当前标志')
                active[key]=release
        for (org_id,term_id),release in active.items():
            plans=(await session.exec(select(EduSchedulePlan).where(EduSchedulePlan.org_id==org_id,
                EduSchedulePlan.term_id==term_id,EduSchedulePlan.deleted_at.is_(None)))).all()
            for plan in plans:
                if (release is None or plan.id!=release.plan_id) and plan.published_at is None:continue
                current=release is not None and plan.id==release.plan_id
                status='published' if current else 'archived'
                if plan.status_code==status and plan.is_current==current:continue
                await session.exec(update(EduSchedulePlan).where(EduSchedulePlan.id==plan.id,
                    EduSchedulePlan.org_id==org_id).values(status_code=status,is_current=current,
                    updated_at=utc_now(),updated_by=None).execution_options(synchronize_session=False,
                        edu_publication_metadata=PUBLICATION_METADATA_TOKEN))
                await session.refresh(plan)

    async def release_detail(self, session, business_id):
        from .schedule_personnel_policy import PERSONNEL_NOTICE
        release=(await session.exec(select(Release).where(Release.id==business_id))).one_or_none()
        if release is None:return {'title':'课表发布记录不存在','fields':[],'tables':[]}
        plan=(await session.exec(select(EduSchedulePlan).where(EduSchedulePlan.id==release.plan_id,
            EduSchedulePlan.org_id==release.org_id))).one()
        from .schedule_lifecycle_models import EduScheduleReviewRequest
        requests=(await session.exec(select(EduScheduleReviewRequest.id).join(Item,Item.request_id==EduScheduleReviewRequest.id)
            .where(Item.release_id==release.id,Item.org_id==release.org_id,
                EduScheduleReviewRequest.org_id==release.org_id,
                EduScheduleReviewRequest.snapshot_id==release.snapshot_id,
                EduScheduleReviewRequest.calendar_revision_id==release.calendar_revision_id)
            .order_by(EduScheduleReviewRequest.id).limit(2001))).all()
        details=[await lifecycle_repo.workflow_detail(session,request,whole_class=True) for request in requests]
        tables=details[0]['tables'] if details else []
        if tables:
            tables[0]['rows']=[row for detail in details for row in detail['tables'][0]['rows']]
        exceptions=next((table['rows'] for table in tables if table['title']=='校历例外'),[])
        return {'title':f'发布课表 · {plan.plan_name}',
            'business_page_query':{'plan_id':str(plan.id)},
            'fields':[{'label':'课表版本','value':f'{plan.plan_name} · V{plan.version_no}'},
                      {'label':'启用日期','value':str(release.valid_from)},
                      {'label':'发布范围','value':f'本版本全部{len(requests)}个班级；整版替换当前课表'},
                      {'label':'校历规则','value':'存在停课/调休安排，请查看校历例外' if exceptions else '未设置停课/调休，按正常周课表执行'},
                        {'label':'审批内容','value':'本次审批整版课表；单次调课、代课等另行申请，不在此列变更明细'},
                        {'label':'教师资料校验','value':PERSONNEL_NOTICE}],
            'tables':[table for table in tables if table['title']!='变更明细' and table['rows']]}

repository=ScheduleReleaseRepository()


async def effective_plan_condition(session, on_date=None):
    """当前版本查询的公共SQL契约：按日期取整版发布，旧环境保持原标志。"""
    from datetime import date
    from zoneinfo import ZoneInfo
    from sqlalchemy import and_, or_, exists
    legacy=and_(EduSchedulePlan.status_code=='published',EduSchedulePlan.is_current.is_(True))
    if not await lifecycle_repo.available(session,'edu_sched_release'):return legacy
    from .schedule_lifecycle_models import EduScheduleCalendarRevision as Calendar
    if on_date is None:
        from sqlalchemy import func, Date
        connection=await session.connection()
        dialect=await connection.run_sync(lambda c:c.dialect.name)
        day=func.timezone(Calendar.school_timezone_snapshot,func.current_timestamp()).cast(Date) if dialect=='postgresql' else utc_now().astimezone(ZoneInfo('Asia/Shanghai')).date()
    else:day=on_date
    own=exists(select(Release.id).where(Release.plan_id==EduSchedulePlan.id,
        Release.org_id==EduSchedulePlan.org_id)).correlate(EduSchedulePlan)
    active=exists(select(Release.id).where(Release.plan_id==EduSchedulePlan.id,
        Release.org_id==EduSchedulePlan.org_id,Release.calendar_revision_id==Calendar.id,
        Calendar.org_id==Release.org_id,Release.status_code=='approved',Release.valid_from<=day,
        or_(Release.valid_to.is_(None),Release.valid_to>day))).correlate(EduSchedulePlan)
    switched=exists(select(Release.id).where(Release.org_id==EduSchedulePlan.org_id,
        Release.term_id==EduSchedulePlan.term_id,Release.calendar_revision_id==Calendar.id,
        Calendar.org_id==Release.org_id,Release.decided_by.is_not(None),
        Release.valid_from<=day)).correlate(EduSchedulePlan)
    return or_(active,and_(legacy,~own,~switched))
