"""学生证书技能、就业及离校联办档案。"""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from sqlalchemy import Index, CheckConstraint, Numeric, text, DateTime
from sqlmodel import Field
from .student_models import StudentRecord
from app.framework.db.models import org_field, audit_user_field

class EduStudentCertificate(StudentRecord, table=True):
    __tablename__ = "edu_stu_certificate"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = (CheckConstraint("expiry_date is null or expiry_date >= issue_date", name="certificate_dates"),{'comment': '学生证书：一行表示一条学生证书。'})
    title: str = Field(max_length=128, sa_column_kwargs={"comment": '标题'})
    category: str = Field(max_length=32, sa_column_kwargs={"comment": '业务分类；沿用旧接口取值，待统一字典字段'})
    level: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": '等级；沿用旧接口字段'})
    issuer: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '证书颁发机构'})
    issue_date: date = Field(sa_column_kwargs={'comment': '颁发日期'})
    expiry_date: date | None = Field(default=None, sa_column_kwargs={"comment": '有效期截止日期'})
    certificate_no: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '证书编号'})
    status: str = Field(max_length=32, sa_column_kwargs={"comment": '业务状态；沿用旧接口取值，待统一 status_code'})

class EduStudentHonor(StudentRecord, table=True):
    """学生荣誉：一行为一名学生获得的一项荣誉。"""

    __tablename__ = "edu_stu_honor"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = ({"comment": "学生荣誉：一行为一名学生获得的一项荣誉。"},)
    title: str = Field(max_length=128, sa_column_kwargs={"comment": "荣誉名称"})
    honor_level: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "级别；如校级、市级、班级"})
    issuer: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "颁发单位"})
    awarded_date: date = Field(sa_column_kwargs={"comment": "颁发日期"})
    note: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "说明"})

class EduStudentPost(StudentRecord, table=True):
    """学生职位：一行为一名学生担任的一项班级职位或学校部门职位。"""

    __tablename__ = "edu_stu_post"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = (
        CheckConstraint("post_kind in ('class', 'department')", name="post_kind"),
        CheckConstraint("valid_to is null or valid_to > valid_from", name="valid_range"),
        {"comment": "学生职位：一行为一名学生担任的一项班级职位或学校部门职位。"},
    )
    title: str = Field(max_length=128, sa_column_kwargs={"comment": "职务名称"})
    post_kind: str = Field(max_length=32, sa_column_kwargs={"comment": "职位范围；class 班级职位，department 学校部门职位"})
    org_name: str = Field(max_length=128, sa_column_kwargs={"comment": "所属班级或部门名称"})
    valid_from: date = Field(sa_column_kwargs={"comment": "开始日期"})
    valid_to: date | None = Field(default=None, sa_column_kwargs={"comment": "结束日期；为空表示仍在任"})
    note: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "说明"})

class EduStudentSkill(StudentRecord, table=True):
    __tablename__ = "edu_stu_skill"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = ({'comment': '学生技能评定：一行表示一条学生技能评定。'},)
    title: str = Field(max_length=128, sa_column_kwargs={"comment": '标题'})
    level: str = Field(max_length=64, sa_column_kwargs={"comment": '等级；沿用旧接口字段'})
    assessment_date: date = Field(sa_column_kwargs={'comment': '技能评定日期'})
    assessor: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '评定人姓名快照；敏感：个人信息'})
    note: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '补充说明；自由文本，默认不向 AI 发布'})

class EduStudentEmployment(StudentRecord, table=True):
    __tablename__ = "edu_grad_employment"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = (CheckConstraint("end_date is null or end_date >= start_date", name="employment_dates"),{'comment': '学生就业记录：一行表示一条学生就业记录。'})
    type: str = Field(max_length=32, sa_column_kwargs={"comment": '业务类型；沿用旧接口字段'})
    company: str = Field(max_length=128, sa_column_kwargs={"comment": '就业单位名称快照'})
    position: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '就业岗位名称快照'})
    start_date: date = Field(sa_column_kwargs={'comment': '开始日期'})
    end_date: date | None = Field(default=None, sa_column_kwargs={"comment": '结束日期'})
    status: str = Field(max_length=32, sa_column_kwargs={"comment": '业务状态；沿用旧接口取值，待统一 status_code'})
    note: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '补充说明；自由文本，默认不向 AI 发布'})
    # ── 就业/升学统计扩展（0018，均可空，不影响既有档案读写） ──
    destination_type_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": '毕业去向类型；字典 edu_employment_destination_type'})
    employer_or_school: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": '就业单位或升学院校；敏感：个人信息'})
    position_major: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '就业岗位或升学专业；敏感：个人信息'})
    industry: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": '就业行业'})
    region: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": '就业地区'})
    organization_type: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": '单位性质说明'})
    monthly_salary: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), sa_column_kwargs={"comment": '月薪，单位元；敏感：个人财产信息，默认不向 AI 发布'})
    phone: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": '联系电话；敏感：个人信息，默认不向 AI 发布'})
    cohort: int | None = Field(default=None, sa_column_kwargs={"comment": '入学届别，四位年份'})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", sa_column_kwargs={"comment": '班级；引用 edu_class.id'}, ondelete='RESTRICT')
    major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", sa_column_kwargs={"comment": '专业；引用 edu_major.id'}, ondelete='RESTRICT')
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", sa_column_kwargs={"comment": '部门；引用 sys_department.id'}, ondelete='RESTRICT')
    material_status_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": '材料状态；字典 edu_employment_material_status'})
    confirm_status_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": '去向确认状态；字典 edu_employment_confirm_status'})
    confirm_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '去向确认时间'})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '提交时间'})
    submitted_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '提交用户；引用 sys_user.id'}, ondelete='SET NULL')
    reviewed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '审核时间'})
    reviewed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '审核用户；引用 sys_user.id'}, ondelete='SET NULL')
    review_note: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '审核意见；敏感：内部信息，默认不向 AI 发布'})

class EduStudentEmploymentFollowup(StudentRecord, table=True):
    __tablename__ = "edu_grad_employment_followup"
    __table_args__ = ({'comment': '就业回访：一行表示一条就业回访。'},)
    employment_id: UUID = Field(foreign_key="edu_grad_employment.id", sa_column_kwargs={"comment": '就业记录；引用 edu_grad_employment.id'})
    follow_date: date = Field(sa_column_kwargs={'comment': '回访日期'})
    method: str = Field(max_length=32, sa_column_kwargs={"comment": '回访方式；沿用旧接口字段'})
    visitor: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '回访人姓名快照；敏感：个人信息'})
    content: str = Field(max_length=2000, sa_column_kwargs={"comment": '正文；自由文本，默认不向 AI 发布'})

class EduStudentExit(StudentRecord, table=True):
    __tablename__ = "edu_grad_exit"
    __table_args__ = (Index("uk_student_exit_open", "student_id", unique=True, postgresql_where=text("deleted_at is null and status = 'pending'")),{'comment': '学生离校流程：一行表示一条学生离校流程。'})
    date_of_leaving: date = Field(sa_column_kwargs={'comment': '离校日期'})
    leaving_type: str = Field(max_length=32, sa_column_kwargs={"comment": '离校类型；沿用旧接口字段'})
    destination: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": '离校去向；敏感：个人信息'})
    leaving_certificate_number: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '离校证明编号'})
    reason_for_leaving: str = Field(max_length=1000, sa_column_kwargs={"comment": '离校原因；敏感：个人信息'})
    status: str = Field(max_length=32, sa_column_kwargs={"comment": '业务状态；沿用旧接口取值，待统一 status_code'})

class EduStudentExitTask(StudentRecord, table=True):
    __tablename__ = "edu_grad_exit_task"
    __table_args__ = (Index("uk_student_exit_department", "exit_id", "department_code", unique=True),{'comment': '离校联办环节：一行表示一条离校联办环节。'})
    exit_id: UUID = Field(foreign_key="edu_grad_exit.id", sa_column_kwargs={"comment": '离校流程；引用 edu_grad_exit.id'})
    department_code: str = Field(max_length=32, sa_column_kwargs={"comment": '联办环节；字典 edu_exit_department'})
    department_name: str = Field(max_length=64, sa_column_kwargs={"comment": '联办部门名称快照'})
    status: str = Field(max_length=32, sa_column_kwargs={"comment": '业务状态；沿用旧接口取值，待统一 status_code'})
    note: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '补充说明；自由文本，默认不向 AI 发布'})
    confirmed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '确认时间'})
    confirmed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", sa_column_kwargs={"comment": '确认用户；引用 sys_user.id'})
    is_refund_required: bool | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "财务核定是否需要退费；空表示尚未核定；仅财务环节使用"})


class EduStudentExitRefund(StudentRecord, table=True):
    __tablename__ = "edu_grad_exit_refund"
    __table_args__ = (
        Index("uk_edu_grad_exit_refund_refund_id", "refund_id", unique=True),
        Index("uk_edu_grad_exit_refund_exit_id_request_key", "exit_id", "request_key", unique=True),
        {"comment": "离校退费关联：一行为一张离校单关联的一张 AR 退费单；退款在离校完成后独立跟进。"},
    )
    org_id: UUID = org_field(ondelete="RESTRICT")
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", nullable=False, index=True, sa_column_kwargs={"comment": "学生在校身份；引用 edu_student.id"})
    created_by: UUID | None = audit_user_field("创建人", ondelete="SET NULL")
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="SET NULL")
    exit_id: UUID = Field(foreign_key="edu_grad_exit.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "离校单；引用 edu_grad_exit.id"})
    refund_id: UUID = Field(foreign_key="ar_refund.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "退费单；引用 ar_refund.id；同一退费单不可关联多张离校单"})
    request_key: UUID = Field(nullable=False, sa_column_kwargs={"comment": "客户端提交幂等键；同一离校单重试请求不重复生成退费单"})

class EduStudentExitAction(StudentRecord, table=True):
    __tablename__ = "edu_grad_exit_action"
    __table_args__ = ({'comment': '离校流程动作：一行表示一条离校流程动作。'},)
    exit_id: UUID = Field(foreign_key="edu_grad_exit.id", sa_column_kwargs={"comment": '离校流程；引用 edu_grad_exit.id'})
    event: str = Field(max_length=32, sa_column_kwargs={"comment": '流程事件；沿用旧接口字段'})
    department_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": '联办环节；字典 edu_exit_department'})
    note: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": '补充说明；自由文本，默认不向 AI 发布'})

class EduStudentExitFollowup(StudentRecord, table=True):
    __tablename__ = "edu_grad_exit_followup"
    __table_args__ = ({'comment': '离校回访：一行表示一条离校回访。'},)
    exit_id: UUID = Field(foreign_key="edu_grad_exit.id", sa_column_kwargs={"comment": '离校流程；引用 edu_grad_exit.id'})
    follow_date: date = Field(sa_column_kwargs={'comment': '回访日期'})
    method: str = Field(max_length=32, sa_column_kwargs={"comment": '回访方式；沿用旧接口字段'})
    visitor: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '回访人姓名快照；敏感：个人信息'})
    content: str = Field(max_length=2000, sa_column_kwargs={"comment": '正文；自由文本，默认不向 AI 发布'})

