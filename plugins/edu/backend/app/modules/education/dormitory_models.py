"""宿舍、床位、入住历史、调整、周末留宿及查寝快照。"""
from datetime import date, datetime
from typing import Any
from uuid import UUID
from sqlalchemy import CheckConstraint, Index, text, DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import SQLModel, Field
from app.framework.db.models import id_field, org_field, created_at_field, updated_at_field, audit_user_field, flex_form_field


class DormAudit(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field()
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field("扩展")


class EduDormRoom(DormAudit, table=True):
    __tablename__ = "edu_dorm_room"
    __table_args__ = (Index("uk_dorm_room", "org_id", "building", "room_no", unique=True),  {'comment': '宿舍房间：一行表示一条宿舍房间。'})
    building: str = Field(max_length=128, sa_column_kwargs={"comment": '宿舍楼栋名称'})
    floor: str = Field(max_length=32, sa_column_kwargs={"comment": '楼层序号'})
    room_no: str = Field(max_length=64, sa_column_kwargs={"comment": '房间编号'})
    gender: str = Field(max_length=8, sa_column_kwargs={"comment": '适用性别；沿用旧接口字段'})
    manager: str = Field(default="", max_length=128, sa_column_kwargs={"comment": '宿舍管理员姓名快照；敏感：个人信息'})
    is_active: bool = Field(default=True, sa_column_kwargs={"comment": '是否启用'})


class EduDormRoomClass(DormAudit, table=True):
    """宿舍班级：一行为宿舍绑定的一个班级及其班主任。同一宿舍可绑定多个班级。"""

    __tablename__ = "edu_dorm_room_class"
    __table_args__ = (
        Index("uk_edu_dorm_room_class_room_id_class_id", "room_id", "class_id", unique=True),
        {"comment": "宿舍班级：一行为宿舍绑定的一个班级及其班主任。合宿时一间宿舍可有多行。"},
    )
    room_id: UUID = Field(foreign_key="edu_dorm_room.id", ondelete="CASCADE", index=True, nullable=False, sa_column_kwargs={"comment": "宿舍房间；引用 edu_dorm_room.id"})
    class_id: UUID = Field(foreign_key="edu_class.id", ondelete="RESTRICT", index=True, nullable=False, sa_column_kwargs={"comment": "班级；引用 edu_class.id"})
    head_teacher_id: UUID | None = Field(default=None, foreign_key="edu_teacher.id", ondelete="RESTRICT", index=True, nullable=True, sa_column_kwargs={"comment": "班主任；引用 edu_teacher.id；空则显示该班当前任职"})


class EduDormBed(DormAudit, table=True):
    __tablename__ = "edu_dorm_bed"
    __table_args__ = (Index("uk_dorm_bed", "room_id", "bed_no", unique=True),{'comment': '宿舍床位：一行表示一条宿舍床位。'})
    room_id: UUID = Field(foreign_key="edu_dorm_room.id", index=True, sa_column_kwargs={"comment": '宿舍房间；引用 edu_dorm_room.id'})
    bed_no: str = Field(max_length=16, sa_column_kwargs={"comment": '床位编号'})
    is_active: bool = Field(default=True, sa_column_kwargs={"comment": '是否启用'})


class EduDormAssignment(DormAudit, table=True):
    __tablename__ = "edu_dorm_assignment"
    __table_args__ = (
        Index("uk_dorm_student_active", "student_id", unique=True, postgresql_where=text("checkout_at is null")),
        Index("uk_dorm_bed_active", "bed_id", unique=True, postgresql_where=text("checkout_at is null")),
        CheckConstraint("checkout_at is null or checkout_at >= check_in_at", name="dorm_dates"),
    {'comment': '学生住宿分配：一行表示一条学生住宿分配。'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, sa_column_kwargs={"comment": '学生；引用 edu_student.id'})
    bed_id: UUID = Field(foreign_key="edu_dorm_bed.id", index=True, sa_column_kwargs={"comment": '宿舍床位；引用 edu_dorm_bed.id'})
    check_in_at: datetime = created_at_field()
    checkout_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '退宿时间'})
    checkout_reason: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '退宿原因；自由文本，默认不向 AI 发布'})


class EduDormAdjustment(DormAudit, table=True):
    __tablename__ = "edu_dorm_adjustment"
    __table_args__ = ({'comment': '住宿调整动作：一行表示一条住宿调整动作。'},)
    assignment_id: UUID = Field(foreign_key="edu_dorm_assignment.id", index=True, sa_column_kwargs={"comment": '住宿分配；引用 edu_dorm_assignment.id'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, sa_column_kwargs={"comment": '学生；引用 edu_student.id'})
    next_assignment_id: UUID | None = Field(default=None, foreign_key="edu_dorm_assignment.id", sa_column_kwargs={"comment": '调整后住宿分配；引用 edu_dorm_assignment.id'})
    type: str = Field(max_length=16, sa_column_kwargs={"comment": '业务类型；沿用旧接口字段'})
    before_bed: str = Field(max_length=255, sa_column_kwargs={"comment": '调整前床位描述快照'})
    after_bed: str = Field(max_length=255, sa_column_kwargs={"comment": '调整后床位描述快照'})
    reason: str = Field(max_length=500, sa_column_kwargs={"comment": '申请或变更原因；自由文本，默认不向 AI 发布'})


class EduDormStay(DormAudit, table=True):
    __tablename__ = "edu_dorm_stay"
    __table_args__ = (Index("uk_dorm_stay", "student_id", "weekend_friday", unique=True, postgresql_where=text("cancelled_at is null")),{'comment': '学生周末留宿申请：一行表示一条学生周末留宿申请。'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, sa_column_kwargs={"comment": '学生；引用 edu_student.id'})
    assignment_id: UUID = Field(foreign_key="edu_dorm_assignment.id", sa_column_kwargs={"comment": '住宿分配；引用 edu_dorm_assignment.id'})
    weekend_friday: date = Field(sa_column_kwargs={'comment': '留宿周末对应的星期五日期'})
    stay_dates: list[str] | None = Field(default=None, sa_type=JSONB, sa_column_kwargs={"comment": '实际留宿日期列表；空值表示整个周末，日期为ISO格式'})
    reason: str = Field(default="", max_length=500, sa_column_kwargs={"comment": '申请或变更原因；自由文本，默认不向 AI 发布'})
    cancelled_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '取消时间'})


class EduDormCheck(DormAudit, table=True):
    __tablename__ = "edu_dorm_check"
    __table_args__ = ({'comment': '宿舍检查：一行表示一条宿舍检查。'},)
    room_id: UUID = Field(foreign_key="edu_dorm_room.id", index=True, sa_column_kwargs={"comment": '宿舍房间；引用 edu_dorm_room.id'})
    check_date: date = Field(index=True, sa_column_kwargs={"comment": '检查日期'})
    version: int = Field(default=1, sa_column_kwargs={"comment": '并发控制版本号'})
    remark: str = Field(default="", max_length=500, sa_column_kwargs={"comment": '备注；自由文本，默认不向 AI 发布'})
    source: str = Field(default="pc", max_length=16, sa_column_kwargs={"comment": '数据来源；沿用旧接口字段'})


class EduDormCheckLine(DormAudit, table=True):
    __tablename__ = "edu_dorm_check_line"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = (Index("uk_dorm_check_student", "check_id", "student_id", unique=True),  {'comment': '宿舍检查学生明细：一行表示一条宿舍检查学生明细。'})
    check_id: UUID = Field(foreign_key="edu_dorm_check.id", index=True, sa_column_kwargs={"comment": '宿舍检查；引用 edu_dorm_check.id'})
    assignment_id: UUID = Field(foreign_key="edu_dorm_assignment.id", sa_column_kwargs={"comment": '住宿分配；引用 edu_dorm_assignment.id'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, sa_column_kwargs={"comment": '学生；引用 edu_student.id'})
    student_name: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时学生姓名快照；敏感：个人信息'})
    student_no: str = Field(max_length=64, sa_column_kwargs={"comment": '业务发生时学号快照；敏感：个人信息'})
    class_name: str = Field(max_length=128, sa_column_kwargs={"comment": '业务发生时班级名称快照；沿用旧接口字段'})
    bed_no: str = Field(max_length=16, sa_column_kwargs={"comment": '床位编号'})
    status: str = Field(max_length=16, sa_column_kwargs={"comment": '业务状态；沿用旧接口取值，待统一 status_code'})
