"""表模型（edu_att_leave_request）。

初始版本由 docs/foundation-platform/data-dictionary/tools/gen_models.py 按数据字典生成，之后以本文件为准维护。
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, Text, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    created_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduLeaveRequest(SQLModel, table=True):
    """学生请假：一行为一条请假申请。"""

    __tablename__ = "edu_att_leave_request"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = (
        Index("uk_edu_att_leave_request_request_no", "request_no", unique=True),
        CheckConstraint("return_reminder_count >= 0 AND return_reminder_count <= 3", name="ck_edu_att_leave_request_return_reminder_count"),
        {'comment': '学生请假：一行为一条请假申请。请假时的班级同时保存外键与名称快照。按班统计有两种口径（规则 R-LEAVE-03）：按请假当时的班级（`class_id`），或按学生当前班级（经班级成员）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    request_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '请假单号'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={'comment': '学生'})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={'comment': '请假时班级；提交时的班级'})
    class_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '请假时班级名称；快照'})
    leave_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '请假类型；字典 edu_leave_type'})
    leave_scope_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "请假范围；字典 edu_leave_scope；历史申请为空"})
    from_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '开始时间'})
    to_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '结束时间；晚于开始时间'})
    leave_days: Decimal = Field(sa_type=Numeric(18, 3), nullable=False, sa_column_kwargs={'comment': '请假天数（天）；按工作日计算'})
    reason: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '请假事由；敏感：个人'})
    applicant_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '申请人类型；字典 edu_leave_applicant_type'})
    applicant_user_id: UUID = Field(foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={'comment': '申请人'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_leave_status'})
    returned_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '销假时间'})
    return_reminder_due_at_snapshot: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "本轮未归提醒对应的批准结束时间快照；续假获批后重新计算"})
    return_reminder_count: int = Field(default=0, nullable=False, sa_column_kwargs={"server_default": "0", "comment": "本轮已产生未归通知的轮数，上限3；历史超过3轮按3记录，原通知保留"})
    return_reminder_last_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "本轮最近一次未归通知产生时间"})
    return_reminder_closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "已核实并关闭本轮未归提醒的时间；不代表返校或销假"})
    return_reminder_closed_by: UUID | None = audit_user_field("核实并关闭未归提醒的租户用户；不代表返校确认人", ondelete="SET NULL")
    return_reminder_close_reason: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "核实并关闭未归提醒的原因；敏感个人信息；不作为返校证明"})
    wf_instance_id: UUID | None = Field(default=None, foreign_key="wf_instance.id", index=True, nullable=True, sa_column_kwargs={'comment': '审批实例'})
    attachment_file_id: UUID | None = Field(default=None, foreign_key="file_attachment.id", nullable=True, sa_column_kwargs={'comment': '附件；引用 file_attachment（如病历照片）'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduLeaveExtension(SQLModel, table=True):
    """续假：一行记录一次延长申请，批准后更新原请假的有效结束时间。"""
    __tablename__ = "edu_att_leave_extension"
    __table_args__ = (
        Index("idx_edu_att_leave_extension_leave_id_created_at", "leave_id", "created_at"),
        Index("uk_edu_att_leave_extension_pending", "leave_id", unique=True,
              postgresql_where=text("status_code in ('draft', 'submitted')")),
        CheckConstraint("to_at > previous_to_at", name="ck_edu_att_leave_extension_time_order"),
        {"comment": "学生续假申请；一行保存一次续假原因、前后结束时间及独立班主任审批实例"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    leave_id: UUID = Field(foreign_key="edu_att_leave_request.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "原请假单；引用 edu_att_leave_request.id"})
    previous_to_at: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "提交时原单已批准的结束时间快照；用于并发校验"})
    to_at: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "申请延长至的结束时间"})
    reason: str = Field(sa_type=Text, sa_column_kwargs={"comment": "续假原因；敏感个人信息"})
    applicant_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "续假申请人；引用 sys_user.id"})
    status_code: str = Field(max_length=64, sa_column_kwargs={"comment": "续假状态；字典 edu_leave_status"})
    wf_instance_id: UUID | None = Field(default=None, foreign_key="wf_instance.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "独立续假审批实例；引用 wf_instance.id"})
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="SET NULL")
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()
