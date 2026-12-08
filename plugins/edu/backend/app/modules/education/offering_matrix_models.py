"""学校开课矩阵导入历史与课程可用场地，均为当前租户内的教育数据。"""
from datetime import datetime
from typing import Any
from uuid import UUID
from sqlmodel import SQLModel, Field
from sqlalchemy import Index, DateTime, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from app.framework.db.models import (id_field,org_field,created_at_field,updated_at_field,audit_user_field,deleted_at_field,flex_form_field)

class EduOfferingMatrixImport(SQLModel,table=True):
    __tablename__='edu_sched_offering_import'
    __table_args__=(Index('idx_edu_sched_offering_import_org_term','org_id','term_id'),CheckConstraint('(reverted_at IS NULL) = (reverted_by IS NULL)',name='ck_edu_sched_offering_import_revert_pair'),{'comment':'学校开课矩阵导入历史：一行是某学校某学期的一次已成功导入，不保存原文件或学生资料'})
    id: UUID=id_field()
    org_id: UUID=org_field(ondelete='RESTRICT')
    created_at: datetime=created_at_field()
    created_by: UUID|None=audit_user_field('导入人',ondelete='RESTRICT')
    updated_at: datetime=updated_at_field()
    updated_by: UUID|None=audit_user_field('修改人',ondelete='RESTRICT')
    deleted_at: datetime|None=deleted_at_field()
    deleted_by: UUID|None=audit_user_field('删除人',ondelete='RESTRICT')
    flex_form: dict[str,Any]=flex_form_field()
    term_id: UUID=Field(foreign_key='edu_term.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'明确选择的目标学期，不从班名或表标题推断'})
    file_name_snapshot: str=Field(max_length=255,sa_column_kwargs={'comment':'原始导入文件名称快照'})
    sheet_name_snapshot: str=Field(max_length=128,sa_column_kwargs={'comment':'原始工作表名称快照'})
    file_digest: str=Field(max_length=64,sa_column_kwargs={'comment':'导入文件SHA256，识别来源，不作为账务或开课重复主键'})
    update_mode_key: str=Field(max_length=32,sa_column_kwargs={'comment':'更新程序键merge新增更新或replace_imported覆盖本表班级的既有矩阵安排'})
    reverted_at: datetime|None=Field(default=None,sa_type=DateTime(timezone=True),sa_column_kwargs={'comment':'整批撤销时间；空表示尚未撤销，历史批次仍保留'})
    reverted_by: UUID|None=audit_user_field('整批撤销人；与撤销时间同时填写',ondelete='RESTRICT')

class EduOfferingMatrixItem(SQLModel,table=True):
    __tablename__='edu_sched_offering_import_item'
    __table_args__=(Index('idx_edu_sched_offering_import_item_batch','import_id'),Index('idx_edu_sched_offering_import_item_offering','offering_id'),{'comment':'学校开课矩阵导入明细：一行为班级范围声明或课程单元格变更，保留确认时的归属与结果'})
    id: UUID=id_field()
    org_id: UUID=org_field(ondelete='RESTRICT')
    created_at: datetime=created_at_field()
    created_by: UUID|None=audit_user_field('导入人',ondelete='RESTRICT')
    updated_at: datetime=updated_at_field()
    updated_by: UUID|None=audit_user_field('修改人',ondelete='RESTRICT')
    deleted_at: datetime|None=deleted_at_field()
    deleted_by: UUID|None=audit_user_field('删除人',ondelete='RESTRICT')
    flex_form: dict[str,Any]=flex_form_field()
    import_id: UUID=Field(foreign_key='edu_sched_offering_import.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'本次成功导入历史'})
    row_kind_key: str=Field(max_length=16,sa_column_kwargs={'comment':'行程序键class班级范围声明或course课程单元格'})
    source_row_no: int=Field(sa_column_kwargs={'comment':'原表行号，从1开始'})
    source_column_no: int=Field(default=0,sa_column_kwargs={'comment':'原表列号，从1开始；班级范围声明为0'})
    source_class_name_snapshot: str=Field(max_length=128,sa_column_kwargs={'comment':'原表班级名称，完整保留加号，不拆班'})
    source_course_path_snapshot: str=Field(default='',max_length=1000,sa_column_kwargs={'comment':'原表课程多层表头路径快照，复用经确认的课程匹配'})
    class_id: UUID=Field(foreign_key='edu_class.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'经确认的班级'})
    course_id: UUID|None=Field(default=None,foreign_key='edu_course.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'经确认的具体课程；范围声明为空'})
    class_major_id: UUID|None=Field(default=None,foreign_key='edu_class_major.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'专业方向组；整班授课为空'})
    offering_id: UUID|None=Field(default=None,foreign_key='edu_sched_course_offering.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'本次变更的开课计划；未生成或范围声明为空'})
    action_key: str=Field(max_length=16,sa_column_kwargs={'comment':'导入结果程序键scope/create/update/stop/unchanged'})
    weekly_periods: int|None=Field(default=None,sa_column_kwargs={'comment':'确认导入的周课时，节；0表示停开，范围声明为空'})
    previous_weekly_periods: int|None=Field(default=None,sa_column_kwargs={'comment':'变更前的周课时快照，节'})
    teacher_id: UUID|None=Field(default=None,foreign_key='edu_teacher.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'确认的主讲教师，待安排课程为空'})
    previous_teacher_id: UUID|None=Field(default=None,foreign_key='edu_teacher.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'变更前主讲教师引用'})
    before_snapshot: dict[str,Any]|None=Field(default=None,sa_type=JSONB,sa_column_kwargs={'comment':'撤销用变更前快照：version=1、offering为开课字段、appointments为任课关系字段；仅历史备份，实际关联仍用外键；新增或旧批次为空'})
    after_snapshot: dict[str,Any]|None=Field(default=None,sa_type=JSONB,sa_column_kwargs={'comment':'撤销核对用变更后快照：结构同before_snapshot；不含人员档案或原Excel内容；旧批次为空'})

class EduCourseRoom(SQLModel,table=True):
    __tablename__='edu_sched_course_room'
    __table_args__=(Index('uk_edu_sched_course_room_course_room','course_id','room_id',unique=True),{'comment':'课程适用场地：一行为课程允许使用的一个具体场地；无记录时按课程场地类型自动选择'})
    id: UUID=id_field()
    org_id: UUID=org_field(ondelete='RESTRICT')
    created_at: datetime=created_at_field()
    created_by: UUID|None=audit_user_field('设置人',ondelete='RESTRICT')
    updated_at: datetime=updated_at_field()
    updated_by: UUID|None=audit_user_field('修改人',ondelete='RESTRICT')
    deleted_at: datetime|None=deleted_at_field()
    deleted_by: UUID|None=audit_user_field('删除人',ondelete='RESTRICT')
    flex_form: dict[str,Any]=flex_form_field()
    course_id: UUID=Field(foreign_key='edu_course.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'课程'})
    room_id: UUID=Field(foreign_key='edu_room.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'适用场地；须与课程归属学校一致'})
