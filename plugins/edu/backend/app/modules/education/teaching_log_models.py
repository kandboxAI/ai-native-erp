"""课堂教学日志与只追加的手工记录版本；不属于系统操作日志或考勤事实。"""
from datetime import date,datetime
from uuid import UUID
from sqlalchemy import DateTime,Text,UniqueConstraint,CheckConstraint,Index
from sqlmodel import SQLModel,Field
from app.framework.db.models import id_field,org_field,audit_user_field,created_at_field,updated_at_field,flex_form_field

class EduTeachingLog(SQLModel,table=True):
    __tablename__='edu_sched_teaching_log'
    __table_args__=(UniqueConstraint('org_id','teacher_id','lesson_key',name='uk_edu_sched_teaching_log_teacher_lesson'),
        Index('idx_edu_sched_teaching_log_owner_date','org_id','teacher_user_id','lesson_date'),
        Index('idx_edu_sched_teaching_log_org_date','org_id','lesson_date'),
        CheckConstraint('ends_at_snapshot > starts_at_snapshot',name='positive_lesson_duration'),
        CheckConstraint('version_no > 0',name='positive_version'),{'comment':'课堂教学日志：一行为一位实际教师对一个已结束课次的记录入口；人数由教师手工记录，不认定考勤或课时。'})
    id:UUID=id_field()
    org_id:UUID=org_field(index=False,ondelete='RESTRICT')
    teacher_id:UUID=Field(foreign_key='edu_teacher.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'该课次实际记录教师；敏感：内部'})
    teacher_user_id:UUID|None=Field(default=None,foreign_key='sys_user.id',ondelete='RESTRICT',nullable=True,sa_column_kwargs={'comment':'记录教师租户账号；未关联账号的教师由管理人员代录时为空；敏感：内部'})
    entry_id:UUID=Field(foreign_key='edu_sched_entry.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'课次周模板条目；与日期、稳定标识及时间快照共同定位实际课次'})
    offering_id:UUID=Field(foreign_key='edu_sched_course_offering.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'实际课次所属开课计划'})
    course_id:UUID=Field(foreign_key='edu_course.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'所授课程'})
    class_id:UUID=Field(foreign_key='edu_class.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'课次班级'})
    lesson_date:date=Field(sa_column_kwargs={'comment':'课次实际执行日期，不是周模板日期'})
    lesson_key:str=Field(max_length=128,sa_column_kwargs={'comment':'服务端生成的日期课次稳定标识；真实关联保留entry_id'})
    starts_at_snapshot:datetime=Field(sa_type=DateTime(timezone=True),sa_column_kwargs={'comment':'录入时课次开始时刻快照'})
    ends_at_snapshot:datetime=Field(sa_type=DateTime(timezone=True),sa_column_kwargs={'comment':'录入时课次结束时刻快照；不认定授课完成或课时'})
    course_name_snapshot:str=Field(max_length=128,sa_column_kwargs={'comment':'录入时课程名称快照'})
    class_name_snapshot:str=Field(max_length=128,sa_column_kwargs={'comment':'录入时班级名称快照'})
    teacher_name_snapshot:str=Field(max_length=128,sa_column_kwargs={'comment':'录入时教师姓名快照；敏感：个人'})
    version_no:int=Field(default=1,sa_column_kwargs={'comment':'当前记录修订号；并发控制，不是课表版本号'})
    created_at:datetime=created_at_field()
    created_by:UUID|None=audit_user_field('创建人',ondelete='RESTRICT')
    updated_at:datetime=updated_at_field()
    updated_by:UUID|None=audit_user_field('最后修改人',ondelete='RESTRICT')
    flex_form:dict=flex_form_field()

class EduTeachingLogRevision(SQLModel,table=True):
    __tablename__='edu_sched_teaching_log_revision'
    __table_args__=(UniqueConstraint('log_id','revision_no',name='uk_edu_sched_teaching_log_revision_no'),
        CheckConstraint('revision_no > 0',name='positive_revision'),
        CheckConstraint('expected_count >= 0 AND actual_count >= 0 AND leave_count >= 0 AND absent_count >= 0',name='nonnegative_counts'),
        CheckConstraint('expected_count = actual_count + leave_count + absent_count',name='balanced_counts'),
        {'comment':'课堂日志只追加修订：一行为一次完整手填内容，保留修改原因、记录人和时间；不是考勤或课时流水。'})
    id:UUID=id_field()
    org_id:UUID=org_field(index=False,ondelete='RESTRICT')
    log_id:UUID=Field(foreign_key='edu_sched_teaching_log.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'所属课堂教学日志'})
    revision_no:int=Field(sa_column_kwargs={'comment':'连续修订号，从1开始；每次修改追加新记录'})
    teaching_content:str=Field(sa_type=Text,sa_column_kwargs={'comment':'教师填写的实际授课内容；自由文本，敏感：内部，不默认开放AI'})
    teaching_situation:str=Field(sa_type=Text,sa_column_kwargs={'comment':'授课完成情况与课堂反馈；自由文本，敏感：内部'})
    expected_count:int=Field(sa_column_kwargs={'comment':'手填应到人数；单位人；不引用考勤'})
    actual_count:int=Field(sa_column_kwargs={'comment':'手填实到人数；单位人；含迟到但到课学生，不认定考勤'})
    leave_count:int=Field(sa_column_kwargs={'comment':'手填请假人数；单位人；不读取请假审批'})
    absent_count:int=Field(sa_column_kwargs={'comment':'手填缺勤人数；单位人；不生成缺勤考勤'})
    leave_details:str=Field(default='',sa_type=Text,sa_column_kwargs={'comment':'学生请假情况说明；个人信息及自由文本，不默认开放AI'})
    absence_details:str=Field(default='',sa_type=Text,sa_column_kwargs={'comment':'学生缺勤情况说明；个人信息及自由文本，不默认开放AI'})
    classroom_incidents:str=Field(default='',sa_type=Text,sa_column_kwargs={'comment':'课堂异常情况；个人信息及自由文本，不自动生成事件单'})
    equipment_usage:str=Field(default='',sa_type=Text,sa_column_kwargs={'comment':'设备使用及故障情况；自由文本，不自动领用、报修或核算'})
    change_reason:str=Field(default='',sa_type=Text,sa_column_kwargs={'comment':'修改原因；首次录入为空，后续修订必填；敏感：内部'})
    created_at:datetime=created_at_field()
    created_by:UUID|None=audit_user_field('本次记录人',ondelete='RESTRICT')
