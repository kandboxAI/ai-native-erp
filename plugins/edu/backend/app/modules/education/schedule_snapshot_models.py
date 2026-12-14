"""真实课表冻结内容；只追加，不以旧发布状态推造审批。"""

from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    id_field, org_field, created_at_field, updated_at_field, audit_user_field, flex_form_field,
)


class EduSchedulePlanSnapshot(SQLModel, table=True):
    __tablename__ = "edu_sched_plan_snapshot"
    __table_args__ = (
        UniqueConstraint("plan_revision_id"),
        UniqueConstraint("id", "org_id"),
        CheckConstraint("entry_count_snapshot > 0 AND slot_count_snapshot > 0 AND teacher_count_snapshot > 0 AND origin_count_snapshot > 0", name="positive_counts"),
        {"comment": "课表冻结头：一行为一个真实课表修订的完整持久内容，不代表审批。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    plan_revision_id: UUID = Field(foreign_key="edu_sched_plan_revision.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "真实修订引用；一对一且不可覆盖"})
    source_updated_at_snapshot: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "快照：原课表最后修改时点；带时区"})
    school_timezone_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "快照：明确选择的学校IANA时区；不取服务器默认"})
    entry_count_snapshot: int = Field(nullable=False, sa_column_kwargs={"comment": "快照：完整条目数量；条"})
    slot_count_snapshot: int = Field(nullable=False, sa_column_kwargs={"comment": "快照：完整有效作息节次数量；节"})
    teacher_count_snapshot: int = Field(nullable=False, sa_column_kwargs={"comment": "快照：学期相交任课关系数量；条"})
    origin_count_snapshot: int = Field(nullable=False, sa_column_kwargs={"comment": "快照：完整候选模板日来源数量；条"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("冻结人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；冻结能力不提供覆盖", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleEntrySnapshot(SQLModel, table=True):
    __tablename__ = "edu_sched_entry_snapshot"
    __table_args__ = (
        ForeignKeyConstraint(["snapshot_id", "org_id"], ["edu_sched_plan_snapshot.id", "edu_sched_plan_snapshot.org_id"], name="fk_edu_sched_entry_snapshot_snapshot_id", ondelete="RESTRICT"),
        UniqueConstraint("snapshot_id", "entry_id"),
        CheckConstraint("weekday_snapshot BETWEEN 1 AND 7 AND consecutive_periods_snapshot > 0", name="valid_weekly"),
        {"comment": "课表条目快照：一行为冻结头内一条原课表条目及开课引用的提交时值。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    snapshot_id: UUID = Field(nullable=False, sa_column_kwargs={"comment": "完整课表冻结头；与本组织一致"})
    entry_id: UUID = Field(foreign_key="edu_sched_entry.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "原课表条目；不可用名称配对"})
    offering_id: UUID = Field(foreign_key="edu_sched_course_offering.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "真实开课；人工/导入/自动生成均可"})
    class_id: UUID = Field(foreign_key="edu_class.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "开课所属真实班级"})
    class_major_id: UUID | None = Field(default=None, foreign_key="edu_class_major.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "开课班级专业；可空"})
    course_id: UUID = Field(foreign_key="edu_course.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "开课所属真实课程"})
    offering_status_code_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "快照：开课状态；字典 edu_offering_status"})
    target_scope_code_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "快照：授课对象；字典 edu_offering_target_scope"})
    delivery_mode_code_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "快照：授课方式；字典 edu_delivery_mode"})
    joint_group_no_snapshot: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={"comment": "快照：联班组编号；空表示未指定"})
    weekly_periods_snapshot: int | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "快照：原开课周课时；节；空未知"})
    total_periods_snapshot: int | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "快照：原开课学期总课时；节；不重算"})
    is_lab_required_snapshot: bool | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "快照：原开课是否要求机房；空沿原含义，不推造资源许可"})
    room_id: UUID | None = Field(default=None, foreign_key="edu_room.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "原上课场地；可空"})
    start_slot_id: UUID = Field(foreign_key="edu_time_slot.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "原开始节次"})
    weekday_snapshot: int = Field(nullable=False, sa_column_kwargs={"comment": "快照：星期；1至7"})
    consecutive_periods_snapshot: int = Field(nullable=False, sa_column_kwargs={"comment": "快照：连续占用节数；节"})
    week_pattern_code_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "快照：周规则；字典 edu_week_pattern"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("冻结人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；冻结能力不提供覆盖", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleSlotSnapshot(SQLModel, table=True):
    __tablename__ = "edu_sched_slot_snapshot"
    __table_args__ = (
        ForeignKeyConstraint(["snapshot_id", "org_id"], ["edu_sched_plan_snapshot.id", "edu_sched_plan_snapshot.org_id"], name="fk_edu_sched_slot_snapshot_snapshot_id", ondelete="RESTRICT"),
        UniqueConstraint("snapshot_id", "slot_id"),
        CheckConstraint("end_time_snapshot > start_time_snapshot", name="valid_clock"),
        {"comment": "作息快照：一行为冻结时完整有效作息中的一个真实节次及时间属性。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    snapshot_id: UUID = Field(nullable=False, sa_column_kwargs={"comment": "完整课表冻结头；与本组织一致"})
    slot_id: UUID = Field(foreign_key="edu_time_slot.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "原节次；时间由本快照读取"})
    sort_no_snapshot: int = Field(nullable=False, sa_column_kwargs={"comment": "快照：节次排序"})
    start_time_snapshot: time = Field(nullable=False, sa_column_kwargs={"comment": "快照：本地开始钟表时间；结合冻结时区"})
    end_time_snapshot: time = Field(nullable=False, sa_column_kwargs={"comment": "快照：本地结束钟表时间；结合冻结时区"})
    is_schedulable_snapshot: bool = Field(nullable=False, sa_column_kwargs={"comment": "快照：是否可排课"})
    is_teaching_snapshot: bool = Field(nullable=False, sa_column_kwargs={"comment": "快照：是否计入教学节次"})
    slot_type_code_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "快照：节次性质；字典 edu_slot_type"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("冻结人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；冻结能力不提供覆盖", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleTeacherSnapshot(SQLModel, table=True):
    __tablename__ = "edu_sched_teacher_snapshot"
    __table_args__ = (
        ForeignKeyConstraint(["snapshot_id", "org_id"], ["edu_sched_plan_snapshot.id", "edu_sched_plan_snapshot.org_id"], name="fk_edu_sched_teacher_snapshot_snapshot_id", ondelete="RESTRICT"),
        UniqueConstraint("snapshot_id", "relation_id"),
        CheckConstraint("valid_to_snapshot IS NULL OR valid_to_snapshot > valid_from_snapshot", name="valid_period"),
        {"comment": "任课快照：一行为冻结时与学期相交的原任课关系及有效期，不代表任用批准。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    snapshot_id: UUID = Field(nullable=False, sa_column_kwargs={"comment": "完整课表冻结头；与本组织一致"})
    relation_id: UUID = Field(foreign_key="edu_sched_offering_teacher.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "原任课关系"})
    offering_id: UUID = Field(foreign_key="edu_sched_course_offering.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "原开课计划"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "原任课教师；敏感：内部"})
    teacher_role_code_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "快照：职责；字典 edu_teacher_role"})
    valid_from_snapshot: date = Field(nullable=False, sa_column_kwargs={"comment": "快照：关系开始日期；含当日"})
    valid_to_snapshot: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "快照：关系结束日期；不含当日；空为持续"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("冻结人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；冻结能力不提供覆盖", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleOriginSnapshot(SQLModel, table=True):
    __tablename__ = "edu_sched_origin_snapshot"
    __table_args__ = (
        ForeignKeyConstraint(["snapshot_id", "org_id"], ["edu_sched_plan_snapshot.id", "edu_sched_plan_snapshot.org_id"], name="fk_edu_sched_origin_snapshot_snapshot_id", ondelete="RESTRICT"),
        UniqueConstraint("snapshot_id", "entry_id", "planned_date_snapshot", name="uk_edu_sched_origin_snapshot_entry_day"),
        ForeignKeyConstraint(["snapshot_id", "entry_id"], ["edu_sched_entry_snapshot.snapshot_id", "edu_sched_entry_snapshot.entry_id"], name="fk_edu_sched_origin_snapshot_entry_binding", ondelete="RESTRICT"),
        {"comment": "模板日来源快照：一行为冻结条目候选模板日已登记的直接首次锚，不是执行事实。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    snapshot_id: UUID = Field(nullable=False, sa_column_kwargs={"comment": "完整课表冻结头；与本组织一致"})
    entry_id: UUID = Field(foreign_key="edu_sched_entry.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "冻结条目原ID"})
    origin_relation_id: UUID = Field(foreign_key="edu_sched_entry_origin.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "原首次来源关系"})
    origin_entry_id: UUID = Field(foreign_key="edu_sched_entry.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "原首次根条目"})
    planned_date_snapshot: date = Field(nullable=False, sa_column_kwargs={"comment": "快照：教学模板日期；不是调课目标执行日"})
    origin_date_snapshot: date = Field(nullable=False, sa_column_kwargs={"comment": "快照：首次锚日期；与原根条目构成稳定身份"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("冻结人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；冻结能力不提供覆盖", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
