"""表模型（edu_teacher_leave、edu_teacher_leave_item）。

**不复用学生请假表**（``edu_att_leave_request``）——硬性理由（主任务书 B-7）：

1. 学生请假的 ``student_id`` 是 NOT NULL 外键指向 ``edu_student.id``，教师没有这一行；
2. ``class_id`` 也是 NOT NULL，而教师请假的主体是「教师 ↔ 开课计划」，不是班级；
3. ``applicant_type_code`` 语义是「班主任/ 家长代学生」，教师是「本人」；
4. 学生请假接工作流并联动学生考勤（``sync_leave_records``），整套绑死学生域。

设计口径（站学校管理人员视角）
----------------------------
- **一次请假一条主单 + N 条受影响课次明细**：教师请 3 天假往往横跨 6~8 节课，
  把课次摊到明细行才能做「代课 / 改自习」的逐节处理与统计。
- **审批是教务科单级**（教师发起 → 教务科审批），不走通用工作流：
  学校里教师请假是教务科主任一个人批，不需要流转。
- **审批通过时逐条生成调代课单**（``edu_sched_change``），形成「请假 → 代课」闭环；
  这才是需求「请假后系统联动排课数据」的落点。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Numeric, Text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduTeacherLeave(SQLModel, table=True):
    """教师请假单：一行为一次请假申请及其审批结果。"""

    __tablename__ = "edu_teacher_leave"
    __table_args__ = (
        Index("uk_edu_teacher_leave_org_id_leave_no", "org_id", "leave_no", unique=True),
        Index("idx_edu_teacher_leave_teacher_id_from_at", "teacher_id", "from_at"),
        {'comment': '教师请假单：一行为一次请假申请。请假事由、审批与代课安排都在这里，'
                    '受影响的课次摊在 edu_teacher_leave_item。状态机 draft→submitted→approved→rejected/withdrawn，'
                    '其中 approved 表示教务科已批准，代课安排由 item 逐节落实。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    leave_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '请假单号；组织内唯一；编码规则 QJ'})
    teacher_id: UUID = Field(
        foreign_key="edu_teacher.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '请假教师；一个主体（party_id）在本校只对应一个 edu_teacher 行'},
    )
    leave_type_code: str = Field(
        max_length=64, nullable=False,
        sa_column_kwargs={'comment': '请假类型；字典 edu_teacher_leave_type。事假/病假/公假/婚丧等，'
                                     '不同类型在工资核算时的扣款口径不同'},
    )
    from_at: datetime = Field(
        sa_type=DateTime(timezone=True), nullable=False,
        sa_column_kwargs={'comment': '开始时间'},
    )
    to_at: datetime = Field(
        sa_type=DateTime(timezone=True), nullable=False,
        sa_column_kwargs={'comment': '结束时间；晚于开始时间'},
    )
    leave_days: Decimal = Field(
        sa_type=Numeric(5, 2), nullable=False,
        sa_column_kwargs={'comment': '请假天数；按工作日计算，不含周末。用于工资核算的按天扣款'},
    )
    reason: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '请假事由；敏感：个人'})
    attachment_file_id: UUID | None = Field(
        default=None, foreign_key="file_attachment.id", nullable=True,
        sa_column_kwargs={'comment': '附件（如病历证明）；走统一附件表'},
    )
    status_code: str = Field(
        max_length=64, nullable=False,
        sa_column_kwargs={'comment': '状态；字典 edu_teacher_leave_status'},
    )
    submitted_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True), nullable=True,
        sa_column_kwargs={'comment': '提交时间'},
    )
    reviewed_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True), nullable=True,
        sa_column_kwargs={'comment': '审批时间'},
    )
    reviewed_by: UUID | None = Field(
        default=None, foreign_key="sys_user.id", index=True, nullable=True,
        sa_column_kwargs={'comment': '审批人（教务科）'},
    )
    review_note: str | None = Field(
        default=None, max_length=500, nullable=True,
        sa_column_kwargs={'comment': '审批意见；驳回时必填'},
    )
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduTeacherLeaveItem(SQLModel, table=True):
    """教师请假受影响课次：一行为请假区间内一节需要处理的课。

    请假本身不改变课表（课表是「每周固定」的模板），真正落到教学上的是这一行：
    教务科在审批时为它指定代课教师或改自习，并生成对应的 ``edu_sched_change``。
    """

    __tablename__ = "edu_teacher_leave_item"
    __table_args__ = (
        Index("uk_edu_teacher_leave_item_leave_id_entry_id_occurrence_date",
              "leave_id", "schedule_entry_id", "occurrence_date", unique=True),
        {'comment': '教师请假受影响课次：一行为请假区间内一节需要处理的课。arrange_code 记录处置方式，'
                    'substitute_teacher_id 记录代课人，schedule_change_id 回指生成的调代课单。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    leave_id: UUID = Field(
        foreign_key="edu_teacher_leave.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '请假单'},
    )
    schedule_entry_id: UUID = Field(
        foreign_key="edu_sched_entry.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '课表条目；与请假单 + 上课日期三者定位唯一一次课次'},
    )
    occurrence_date: date = Field(
        nullable=False,
        sa_column_kwargs={'comment': '实际上课日期；课表条目是每周模板，这里是展开后的具体日期'},
    )
    occurrence_date_source: str = Field(
        max_length=32, nullable=False, default="scheduled",
        sa_column_kwargs={'comment': '课次来源；scheduled=按课表展开、holiday=节假日停课、manual=手工登记'},
    )
    arrange_code: str = Field(
        max_length=64, nullable=False, default="pending",
        sa_column_kwargs={'comment': '处置方式；字典 edu_teacher_leave_arrange。'
                                     'pending=待安排、substitute=已指定代课、self_study=改自习、cancel=取消'},
    )
    substitute_teacher_id: UUID | None = Field(
        default=None, foreign_key="edu_teacher.id", index=True, nullable=True,
        sa_column_kwargs={'comment': '代课教师；arrange_code=substitute 时必填'},
    )
    recommended_teacher_id: UUID | None = Field(
        default=None, foreign_key="edu_teacher.id", index=True, nullable=True,
        sa_column_kwargs={'comment': '系统推荐的代课教师（教师未采纳时也保留，便于教务科参考）'},
    )
    schedule_change_id: UUID | None = Field(
        default=None, foreign_key="edu_sched_change.id", index=True, nullable=True,
        sa_column_kwargs={'comment': '审批通过后生成的调代课单；回指 edu_sched_change'},
    )
    period_count: int = Field(
        default=1, nullable=False,
        sa_column_kwargs={'comment': '该课次占用的节数（连排课为 2~4）；工资核算按课时扣款时用'},
    )
    is_required: bool = bool_field(
        '是否必须安排代课；免修公共课可置否，直接改自习', default=True
    )
    remark: str | None = Field(default=None, max_length=500, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    # 单据明细（与 edu_sched_change 一致）：不做软删
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


__all__ = ["EduTeacherLeave", "EduTeacherLeaveItem"]