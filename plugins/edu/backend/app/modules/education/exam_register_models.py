"""全校统考与整班成绩；科目独立于开课计划，分项归属考试、班级、科目。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from sqlalchemy import DateTime, Numeric, Index, Text, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel
from app.framework.db.models import (id_field,org_field,audit_user_field,created_at_field,updated_at_field,flex_form_field,deleted_at_field,bool_field)

class EduExamSubject(SQLModel,table=True):
    __tablename__ = "edu_exam_subject"
    __table_args__ = (Index('uk_edu_exam_subject_org_id_subject_name','org_id','subject_name',unique=True),{"comment":'考试科目目录：一行为一门可选择的统考科目。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    subject_name: str = Field(max_length=128,nullable=False,sa_column_kwargs={"comment":"考试科目名称"})
    sort_no: int = Field(default=0,nullable=False,sa_column_kwargs={"comment":"显示顺序"})
    is_active: bool = bool_field("是否启用",default=True)


class EduExamRegister(SQLModel,table=True):
    __tablename__ = "edu_exam_register"
    __table_args__ = (CheckConstraint('end_date >= start_date',name='date_order'),CheckConstraint('version_no > 0',name='positive_version'),{"comment":'全校统考：一行为一次独立于开课计划的考试。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    term_id: UUID = Field(foreign_key="edu_term.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"所属学期"})
    exam_name: str = Field(max_length=128,nullable=False,sa_column_kwargs={"comment":"考试名称"})
    exam_type_code: str = Field(max_length=64,nullable=False,sa_column_kwargs={"comment":"考试类型；字典 edu_exam_type"})
    start_date: date = Field(nullable=False,sa_column_kwargs={"comment":"考试开始日期"})
    end_date: date = Field(nullable=False,sa_column_kwargs={"comment":"考试结束日期"})
    status_code: str = Field(default='draft',max_length=64,nullable=False,sa_column_kwargs={"comment":"成绩发布状态；字典 edu_score_sheet_status"})
    cancellation_reason: str | None = Field(default=None,max_length=1000,sa_column_kwargs={"comment":"取消考试安排的原因；恢复安排后清空"})
    is_confirmed: bool = bool_field("考试安排是否已确认；确认后全校停普通课程",default=False)
    version_no: int = Field(default=1,nullable=False,sa_column_kwargs={"comment":"并发控制版本"})
    published_at: datetime | None = Field(default=None,sa_type=DateTime(timezone=True),sa_column_kwargs={"comment":"本轮成绩发布时间"})


class EduExamSelectedSubject(SQLModel,table=True):
    __tablename__ = "edu_exam_selected_subject"
    __table_args__ = (Index('idx_edu_exam_selected_subject_subject_id','subject_id'),Index('uk_edu_exam_selected_subject_exam_id_subject_id','exam_id','subject_id',unique=True),{"comment":'考试所选科目：一行为本次考试的一门科目及名称快照。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    exam_id: UUID = Field(foreign_key="edu_exam_register.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"考试"})
    subject_id: UUID = Field(foreign_key="edu_exam_subject.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"科目目录"})
    subject_name_snapshot: str = Field(max_length=128,nullable=False,sa_column_kwargs={"comment":"选定时科目名称快照"})
    sort_no: int = Field(default=0,nullable=False,sa_column_kwargs={"comment":"本次考试科目显示顺序"})


class EduExamClassSheet(SQLModel,table=True):
    __tablename__ = "edu_exam_class_sheet"
    __table_args__ = (Index('idx_edu_exam_class_sheet_class_id','class_id'),CheckConstraint('version_no > 0',name='positive_version'),Index('uk_edu_exam_class_sheet_exam_id_class_id','exam_id','class_id',unique=True),{"comment":'整班成绩单：一行为本次考试一个班级的全部科目录分进度。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    exam_id: UUID = Field(foreign_key="edu_exam_register.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"考试"})
    class_id: UUID = Field(foreign_key="edu_class.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"参考班级"})
    class_name_snapshot: str = Field(max_length=128,nullable=False,sa_column_kwargs={"comment":"参考班级名称快照"})
    grade_level_snapshot: int | None = Field(default=None,sa_column_kwargs={'comment':'参考年级快照；按考试所属学年与班级入学年份计算，旧记录升级时补齐'})
    status_code: str = Field(default='draft',max_length=64,nullable=False,sa_column_kwargs={"comment":"录分提交状态；字典 edu_score_sheet_status"})
    version_no: int = Field(default=1,nullable=False,sa_column_kwargs={"comment":"并发控制版本"})
    submitted_at: datetime | None = Field(default=None,sa_type=DateTime(timezone=True),sa_column_kwargs={"comment":"班级提交时间"})
    return_reason: str | None = Field(default=None,max_length=1000,sa_column_kwargs={"comment":"退回或重新录入原因"})


class EduExamCandidate(SQLModel,table=True):
    __tablename__ = "edu_exam_candidate"
    __table_args__ = (Index('idx_edu_exam_candidate_student_id','student_id'),Index('uk_edu_exam_candidate_sheet_id_student_id','sheet_id','student_id',unique=True),{"comment":'考试名单：一行为该班级成绩单的一名参考学生，后续转班不改变名单。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    sheet_id: UUID = Field(foreign_key="edu_exam_class_sheet.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"整班成绩单"})
    student_id: UUID = Field(foreign_key="edu_student.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"参考学生"})
    student_no_snapshot: str = Field(max_length=128,nullable=False,sa_column_kwargs={"comment":"考试确认时学号快照；个人信息"})
    student_name_snapshot: str = Field(max_length=128,nullable=False,sa_column_kwargs={"comment":"考试确认时姓名快照；个人信息"})


class EduExamClassSubject(SQLModel,table=True):
    __tablename__ = "edu_exam_class_subject"
    __table_args__ = (Index('idx_edu_exam_class_subject_selected_subject_id','selected_subject_id'),CheckConstraint('full_score > 0',name='positive_full_score'),Index('uk_edu_exam_class_subject_sheet_id_selected_subject_id','sheet_id','selected_subject_id',unique=True),{"comment":'班级考试科目：一行为考试、班级、科目的独立计分设置。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    sheet_id: UUID = Field(foreign_key="edu_exam_class_sheet.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"整班成绩单"})
    selected_subject_id: UUID = Field(foreign_key="edu_exam_selected_subject.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"本次考试所选科目"})
    full_score: Decimal = Field(default=Decimal('100'),sa_type=Numeric(18,2),nullable=False,sa_column_kwargs={"comment":"该科总满分；单位分"})


class EduExamMarkItem(SQLModel,table=True):
    __tablename__ = "edu_exam_mark_item"
    __table_args__ = (Index('idx_edu_exam_mark_item_class_subject_id','class_subject_id'),CheckConstraint('full_score > 0 AND weight_ratio > 0 AND weight_ratio <= 100',name='item_range'),{"comment":'评分项：一行为班级考试科目的评分项及满分占比。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    class_subject_id: UUID = Field(foreign_key="edu_exam_class_subject.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"班级考试科目"})
    item_name: str = Field(max_length=128,nullable=False,sa_column_kwargs={"comment":"评分项名称"})
    full_score: Decimal = Field(default=Decimal('100'),sa_type=Numeric(18,2),nullable=False,sa_column_kwargs={"comment":"分项满分；单位分"})
    weight_ratio: Decimal = Field(default=Decimal('100'),sa_type=Numeric(18,2),nullable=False,sa_column_kwargs={"comment":"分项占比；百分数，合计100"})
    sort_no: int = Field(default=0,nullable=False,sa_column_kwargs={"comment":"分项顺序"})


class EduExamMark(SQLModel,table=True):
    can_use_in_portrait: bool = bool_field('是否纳入学生画像展示和AI生成；独立于成绩发布，默认纳入',default=True)
    __tablename__ = "edu_exam_mark"
    __table_args__ = (Index('idx_edu_exam_mark_class_subject_id','class_subject_id'),CheckConstraint('score_value IS NULL OR score_value >= 0',name='score_range'),Index('uk_edu_exam_mark_candidate_id_class_subject_id','candidate_id','class_subject_id',unique=True),{"comment":'原考成绩：一行为学生在本班考试科目的计算总分及缺考状态。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    candidate_id: UUID = Field(foreign_key="edu_exam_candidate.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"考试学生名单"})
    class_subject_id: UUID = Field(foreign_key="edu_exam_class_subject.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"班级考试科目"})
    score_value: Decimal | None = Field(default=None,sa_type=Numeric(18,2),nullable=True,sa_column_kwargs={"comment":"按分项计算的原考试成绩；单位分"})
    is_absent: bool = bool_field("原考试是否缺考",default=False)
    score_level_code: str | None = Field(default=None,max_length=64,sa_column_kwargs={"comment":"成绩等级快照；字典 edu_score_level"})


class EduExamMarkValue(SQLModel,table=True):
    __tablename__ = "edu_exam_mark_value"
    __table_args__ = (Index('uk_edu_exam_mark_value_mark_id_item_id','mark_id','item_id',unique=True),{"comment":'分项得分：一行为某原考成绩的一项分数。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    mark_id: UUID = Field(foreign_key="edu_exam_mark.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"原考成绩"})
    item_id: UUID = Field(foreign_key="edu_exam_mark_item.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"评分项"})
    score_value: Decimal | None = Field(default=None,sa_type=Numeric(18,2),nullable=True,sa_column_kwargs={"comment":"本项得分；单位分"})


class EduExamMarkChange(SQLModel,table=True):
    __tablename__ = "edu_exam_mark_change"
    __table_args__ = (Index('idx_edu_exam_mark_change_mark_id','mark_id'),{"comment":'成绩变更历史：一行为一次原考成绩或分项设置引起的成绩变更。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    mark_id: UUID = Field(foreign_key="edu_exam_mark.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"原考成绩"})
    reason: str = Field(max_length=1000,nullable=False,sa_column_kwargs={"comment":"变更原因"})
    before_snapshot: dict = Field(sa_type=JSONB,sa_column_kwargs={"comment":"变更前成绩快照；结构为score_value、is_absent、items名称及得分"})
    after_snapshot: dict = Field(sa_type=JSONB,sa_column_kwargs={"comment":"变更后成绩快照；结构为score_value、is_absent、items名称及得分"})


class EduExamGradeSubject(SQLModel,table=True):
    __tablename__ = 'edu_exam_grade_subject'
    __table_args__ = (Index('uk_edu_exam_grade_subject_selected_subject_id_grade_level','selected_subject_id','grade_level',unique=True),CheckConstraint('grade_level BETWEEN 1 AND 3',name='grade_range'),{'comment':'考试年级科目：一行为一次统考的一个年级应考的一门科目。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete='RESTRICT')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人',ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人',ondelete='RESTRICT')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人',ondelete='RESTRICT')
    flex_form: dict[str,Any] = flex_form_field()
    exam_id: UUID = Field(foreign_key='edu_exam_register.id',ondelete='RESTRICT',nullable=False,index=True,sa_column_kwargs={'comment':'所属考试；限定年级设置的生命周期'})
    selected_subject_id: UUID = Field(foreign_key='edu_exam_selected_subject.id',ondelete='RESTRICT',nullable=False,sa_column_kwargs={'comment':'该考试科目及名称快照'})
    grade_level: int = Field(nullable=False,sa_column_kwargs={'comment':'应考年级；1、2、3年级，按考试所属学年确定'})
    sort_no: int = Field(default=0,nullable=False,sa_column_kwargs={'comment':'本科目在该年级的显示顺序'})


class EduExamLevelRule(SQLModel,table=True):
    __tablename__ = 'edu_exam_level_rule'
    __table_args__ = (Index('uk_edu_exam_level_rule_exam_id_level_code','exam_id','level_code',unique=True),CheckConstraint('min_score >= 0 AND max_score <= 100 AND min_score <= max_score',name='score_range'),{'comment':'考试等级规则：一行为一次统考的一个等级分段，创建时复制学校默认规则。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete='RESTRICT')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人',ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人',ondelete='RESTRICT')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人',ondelete='RESTRICT')
    flex_form: dict[str,Any] = flex_form_field()
    exam_id: UUID = Field(foreign_key='edu_exam_register.id',ondelete='RESTRICT',nullable=False,sa_column_kwargs={'comment':'所属统考'})
    level_code: str = Field(max_length=64,nullable=False,sa_column_kwargs={'comment':'成绩等级；字典 edu_score_level'})
    level_label: str = Field(max_length=128,nullable=False,sa_column_kwargs={'comment':'等级展示名称；本场考试独立维护'})
    min_score: Decimal = Field(sa_type=Numeric(5,1),nullable=False,sa_column_kwargs={'comment':'百分制最低分；含边界，单位分'})
    max_score: Decimal = Field(sa_type=Numeric(5,1),nullable=False,sa_column_kwargs={'comment':'百分制最高分；含边界，单位分'})


class EduExamClassLevelRule(SQLModel,table=True):
    __tablename__ = 'edu_exam_class_level_rule'
    __table_args__ = (Index('uk_edu_exam_class_level_rule_class_subject_id_level_code','class_subject_id','level_code',unique=True),CheckConstraint('min_score >= 0 AND min_score <= max_score',name='score_range'),{'comment':'班级科目等级规则：一行为一次考试一个班级一门科目的实际分数等级区间。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete='RESTRICT')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人',ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人',ondelete='RESTRICT')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人',ondelete='RESTRICT')
    flex_form: dict[str,Any] = flex_form_field()
    class_subject_id: UUID = Field(foreign_key='edu_exam_class_subject.id',ondelete='RESTRICT',nullable=False,sa_column_kwargs={'comment':'考试、班级、科目的独立评分设置'})
    level_code: str = Field(max_length=64,nullable=False,sa_column_kwargs={'comment':'成绩等级；字典 edu_score_level'})
    level_label: str = Field(max_length=128,nullable=False,sa_column_kwargs={'comment':'等级名称快照'})
    min_score: Decimal = Field(sa_type=Numeric(18,1),nullable=False,sa_column_kwargs={'comment':'本级实际最低分；含边界，单位分，非百分比'})
    max_score: Decimal = Field(sa_type=Numeric(18,1),nullable=False,sa_column_kwargs={'comment':'本级实际最高分；含边界，单位分，非百分比'})


class EduExamFollowup(SQLModel,table=True):
    __tablename__ = "edu_exam_followup"
    __table_args__ = (Index('idx_edu_exam_followup_mark_id','mark_id'),CheckConstraint('full_score_snapshot > 0 AND score_value >= 0 AND score_value <= full_score_snapshot',name='score_range'),Index("uk_edu_exam_followup_org_id_request_key","org_id","request_key",unique=True),{"comment":'补考重修记录：一行为原考成绩的一次独立补考或重修结果，不改原考。'},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人",ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人",ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人",ondelete="RESTRICT")
    flex_form: dict[str,Any] = flex_form_field()
    request_key: UUID = Field(nullable=False,sa_column_kwargs={"comment":"客户端本次登记的幂等请求标识；不是实体关联"})
    mark_id: UUID = Field(foreign_key="edu_exam_mark.id",ondelete="RESTRICT",nullable=False,sa_column_kwargs={"comment":"关联原考成绩"})
    kind_key: str = Field(max_length=32,nullable=False,sa_column_kwargs={"comment":"处理类型；makeup补考、retake重修，稳定程序标识"})
    attempt_date: date = Field(nullable=False,sa_column_kwargs={"comment":"补考或重修日期"})
    score_value: Decimal = Field(sa_type=Numeric(18,2),nullable=False,sa_column_kwargs={"comment":"本次补考或重修分数；单位分"})
    full_score_snapshot: Decimal = Field(sa_type=Numeric(18,2),nullable=False,sa_column_kwargs={"comment":"登记时科目满分快照；单位分"})
    explanation: str = Field(max_length=1000,nullable=False,sa_column_kwargs={"comment":"本次补考或重修说明"})
