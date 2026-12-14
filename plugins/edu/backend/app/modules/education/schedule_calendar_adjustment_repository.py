"""独立日期安排的数据读取；不写其他业务拥有者的表。"""
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from .teacher_lesson_calendar_service import calendar_read_conditions
from .schedule_calendar_adjustment_models import EduScheduleCalendarAdjustment as Adjustment, EduScheduleCalendarAdjustmentDay as Day
from .schedule_lifecycle_repository import repository as lifecycle_repo

class CalendarAdjustmentRepository:
    async def reminder_records(self,session,org_id,term_id):
        """仅租户内定时提醒使用的同校只读契约；仍由服务验证真实批准链。"""
        return tuple((await session.exec(select(Adjustment,Day).join(Day,Day.adjustment_id==Adjustment.id).where(
            Adjustment.org_id==org_id,Adjustment.term_id==term_id,Day.org_id==org_id,
            Adjustment.status_code=='approved').order_by(Adjustment.created_at,Adjustment.id,Day.occurrence_date)
            .limit(10001))).all())
    async def available(self,session):
        return (await lifecycle_repo.available(session,Adjustment.__tablename__) and
                await lifecycle_repo.available(session,Day.__tablename__))

    async def records(self,session,user,org_id,term_id):
        return tuple((await session.exec(select(Adjustment,Day).join(Day,Day.adjustment_id==Adjustment.id).where(
            Adjustment.org_id==org_id,Adjustment.term_id==term_id,Day.org_id==org_id,
            *calendar_read_conditions(Adjustment,user,'education:schedule:view',org_id),
            *calendar_read_conditions(Day,user,'education:schedule:view',org_id),
        ).order_by(Adjustment.created_at,Adjustment.id,Day.occurrence_date).limit(10001))).all())

    async def adjustment(self,session,user,org_id,identity,*,lock=False):
        statement=select(Adjustment).where(Adjustment.id==identity,Adjustment.org_id==org_id,
            *scoped_conditions(Adjustment,user,'education:schedule:view'))
        if lock:statement=statement.with_for_update()
        return (await session.exec(statement)).one_or_none()

    async def by_key(self,session,user,org_id,key):
        return (await session.exec(select(Adjustment).where(Adjustment.org_id==org_id,Adjustment.request_key==key,
            *scoped_conditions(Adjustment,user,'education:schedule:view')))).one_or_none()

    async def days(self,session,org_id,identity):
        return tuple((await session.exec(select(Day).where(Day.org_id==org_id,Day.adjustment_id==identity)
            .order_by(Day.occurrence_date))).all())

    async def detail(self,session,identity):
        row=(await session.exec(select(Adjustment).where(Adjustment.id==identity))).one_or_none()
        if row is None:return {'fields':[{'label':'提示','value':'申请不存在'}],'tables':[]}
        from .models import EduTerm
        term=(await session.exec(select(EduTerm).where(EduTerm.id==row.term_id,EduTerm.org_id==row.org_id))).one()
        days=await self.days(session,row.org_id,row.id)
        return {'title':'学期停课与调休审批','business_page_query':{'term_id':str(row.term_id)},
            'fields':[{'label':'学期','value':term.term_name},{'label':'说明','value':'仅批准后影响对应日期，不重新发布课表；旧安排保留'}],
            'tables':[{'title':'日期调整','columns':[{'prop':key,'label':label} for key,label in (
                ('date','执行日期'),('action','调整安排'),('teaching_date','上哪天的课'),('version','对应版本'),('reason','原因'))],
                'rows':[{'date':str(d.occurrence_date),'action':'停课' if d.action_code=='cancelled' else
                    '恢复正常' if d.teaching_date==d.occurrence_date else '调休上课',
                    'teaching_date':str(d.teaching_date or ''),'version':f'V{d.base_version_no_snapshot}','reason':d.reason} for d in days]}]}

repository=CalendarAdjustmentRepository()
