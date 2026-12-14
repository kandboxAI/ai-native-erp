"""课程资源保障；课表仍是时间、场地和任课关系的唯一来源。"""
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    id_field, org_field, audit_user_field, created_at_field, updated_at_field, flex_form_field, bool_field,
)


class EduResLessonTodo(SQLModel, table=True):
    __tablename__ = 'edu_res_lesson_todo'
    __table_args__ = (
        UniqueConstraint('org_id', 'execution_date', 'occurrence_key', name='uk_edu_res_lesson_todo_occurrence'),
        {'comment': '课程资源待办来源：一行标识一个组织一天的一次正式课次，办理状态由统一待办维护。'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete='RESTRICT')
    booking_id: UUID = Field(foreign_key='edu_res_lesson_booking.id', ondelete='RESTRICT',
        sa_column_kwargs={'comment': '当前课次资源预占；引用 edu_res_lesson_booking'})
    execution_date: date = Field(sa_column_kwargs={'comment': '正式课次执行日期'})
    occurrence_key: str = Field(max_length=256,
        sa_column_kwargs={'comment': '正式课次稳定标识；与日期、组织共同确定来源，不作为授权依据'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()


class EduResLessonBooking(SQLModel, table=True):
    __tablename__ = 'edu_res_lesson_booking'
    __table_args__ = (
        UniqueConstraint('entry_id', 'occurrence_key', name='uk_edu_res_lesson_booking_entry_occurrence'),
        CheckConstraint('version_no > 0', name='version'),
        Index('idx_edu_res_lesson_booking_org_id_status_code', 'org_id', 'status_code'),
        {'comment': '课程资源预占：一行为周课表条目的默认需求，或一次正式课次的覆盖需求；时间和场地实时取课表。'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete='RESTRICT')
    entry_id: UUID = Field(foreign_key='edu_sched_entry.id', ondelete='CASCADE', nullable=False,
                          sa_column_kwargs={'comment': '周课表条目；删除草稿条目时释放其资源计划'})
    occurrence_key: str = Field(default='weekly', max_length=256, nullable=False,
        sa_column_kwargs={'comment': '课次程序标识；weekly 表示条目默认需求，其他值来自正式课次投影，不能作为授权依据'})
    execution_date: date | None = Field(default=None, sa_column_kwargs={'comment': '正式课次执行日期；周默认需求为空'})
    source_request_id: UUID | None = Field(default=None, foreign_key='edu_sched_review_request.id', ondelete='RESTRICT',
        sa_column_kwargs={'comment': '正式课次的原始课表批准申请；周默认需求为空'})
    change_request_id: UUID | None = Field(default=None, foreign_key='edu_sched_review_request.id', ondelete='RESTRICT',
        sa_column_kwargs={'comment': '待审批教学调整申请；仅用于调整后的设备需求，审批通过才替代原需求'})
    based_on_booking_id: UUID | None = Field(default=None, foreign_key='edu_res_lesson_booking.id', ondelete='SET NULL',
        sa_column_kwargs={'comment': '送审时原课次采用的资源预占；审批时校验未被其他编辑替代'})
    based_on_version_no: int | None = Field(default=None, sa_column_kwargs={'comment': '快照：送审时原预占版本；审批时校验并发'})
    based_on_occurrence_key: str | None = Field(default=None, max_length=256,
        sa_column_kwargs={'comment': '快照：送审时原正式课次标识，用于核对默认需求是否已被单次覆盖替代'})
    status_code: str = Field(default='active', max_length=32, nullable=False,
        sa_column_kwargs={'comment': '状态；字典 edu_res_booking_status'})
    version_no: int = Field(default=1, nullable=False, sa_column_kwargs={'comment': '资源需求版本；编辑和课前确认时校验并发'})
    is_requirements_confirmed: bool = bool_field('是否已明确设备需求；空清单只有经明确保存后才表示仅使用场地', default=False)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()


class EduResLessonRequirement(SQLModel, table=True):
    __tablename__ = 'edu_res_lesson_requirement'
    __table_args__ = (
        CheckConstraint('quantity > 0 AND (device_id IS NULL OR quantity = 1)', name='quantity'),
        Index('idx_edu_res_lesson_requirement_booking_id', 'booking_id'),
        {'comment': '课程设备需求：一行为一种普通设备的数量，或一台指定的关键设备；同类型两者分别计量。'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete='RESTRICT')
    booking_id: UUID = Field(foreign_key='edu_res_lesson_booking.id', ondelete='CASCADE', nullable=False,
                            sa_column_kwargs={'comment': '所属课程资源预占'})
    device_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '设备类型；字典 edu_lab_device_type'})
    quantity: int = Field(nullable=False, sa_column_kwargs={'comment': '所需台数；关键设备固定为 1 台'})
    device_id: UUID | None = Field(default=None, foreign_key='edu_res_lab_device.id', ondelete='RESTRICT',
        sa_column_kwargs={'comment': '指定关键设备；普通设备按类型和数量预留，此项为空'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()


class EduResLessonCheck(SQLModel, table=True):
    __tablename__ = 'edu_res_lesson_check'
    __table_args__ = (
        Index('idx_edu_res_lesson_check_org_id_occurrence_key', 'org_id', 'occurrence_key'),
        {'comment': '课前资源确认：一行为实际任课教师对正式课次的一次确认；只追加，变更后须重新确认。'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete='RESTRICT')
    booking_id: UUID | None = Field(default=None, foreign_key='edu_res_lesson_booking.id', ondelete='SET NULL',
        sa_column_kwargs={'comment': '当时采用的预占记录；删除草稿后保留确认历史'})
    entry_id: UUID | None = Field(default=None, foreign_key='edu_sched_entry.id', ondelete='SET NULL',
        sa_column_kwargs={'comment': '原课表条目；历史删除后仍保留课次快照'})
    source_request_id: UUID = Field(foreign_key='edu_sched_review_request.id', ondelete='RESTRICT', nullable=False,
        sa_column_kwargs={'comment': '正式课次来源课表批准申请'})
    occurrence_key: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '确认时的正式课次程序标识'})
    execution_date: date = Field(nullable=False, sa_column_kwargs={'comment': '确认时的执行日期'})
    room_id: UUID | None = Field(default=None, foreign_key='edu_room.id', ondelete='RESTRICT',
        sa_column_kwargs={'comment': '确认时的场地；与实时场地不同则确认已失效'})
    starts_at_snapshot: datetime = Field(sa_type=DateTime(timezone=True), nullable=False,
        sa_column_kwargs={'comment': '快照：确认时课程开始时间，带时区'})
    ends_at_snapshot: datetime = Field(sa_type=DateTime(timezone=True), nullable=False,
        sa_column_kwargs={'comment': '快照：确认时课程结束时间，带时区'})
    booking_version_no: int = Field(nullable=False, sa_column_kwargs={'comment': '确认时的资源需求版本'})
    resource_state_hash_snapshot: str = Field(max_length=64, nullable=False,
        sa_column_kwargs={'comment': '快照：相关场地、设备状态和修改时点的 SHA-256；状态变化后要求重新确认，不作授权依据'})
    teacher_id: UUID = Field(foreign_key='edu_teacher.id', ondelete='RESTRICT', nullable=False,
        sa_column_kwargs={'comment': '实际任课教师身份；由当前用户和生效课次解析，不信任客户端'})
    status_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={'comment': '确认结果；字典 edu_res_check_status'})
    note: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={'comment': '确认说明；内部自由文本，不向 AI 开放'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('确认人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('记录动作人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()


class EduResLessonCheckItem(SQLModel, table=True):
    __tablename__ = 'edu_res_lesson_check_item'
    __table_args__ = (
        CheckConstraint('required_quantity_snapshot > 0 AND available_quantity >= 0', name='quantity'),
        Index('idx_edu_res_lesson_check_item_check_id', 'check_id'),
        {'comment': '课前确认明细：一行为当时的一项设备需求与教师现场核实的可用台数。'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete='RESTRICT')
    check_id: UUID = Field(foreign_key='edu_res_lesson_check.id', ondelete='CASCADE', nullable=False,
        sa_column_kwargs={'comment': '所属课前确认记录'})
    requirement_id: UUID | None = Field(default=None, foreign_key='edu_res_lesson_requirement.id', ondelete='SET NULL',
        sa_column_kwargs={'comment': '当时的需求明细；需求被替换后仍保留数量快照'})
    device_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '设备类型；字典 edu_lab_device_type'})
    device_id: UUID | None = Field(default=None, foreign_key='edu_res_lab_device.id', ondelete='RESTRICT',
        sa_column_kwargs={'comment': '确认时的关键设备；普通数量项为空'})
    required_quantity_snapshot: int = Field(nullable=False, sa_column_kwargs={'comment': '快照：确认时需求台数'})
    available_quantity: int = Field(nullable=False, sa_column_kwargs={'comment': '任课教师现场核实的可用台数；关键设备为 0 或 1'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('确认动作人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('记录动作人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()


class EduResLessonFault(SQLModel, table=True):
    __tablename__ = 'edu_res_lesson_fault'
    __table_args__ = (
        UniqueConstraint('fault_id', 'occurrence_key', name='uk_edu_res_lesson_fault_fault_occurrence'),
        Index('idx_edu_res_lesson_fault_org_id_occurrence_key', 'org_id', 'occurrence_key'),
        {'comment': '课程故障关联：一行为一项实训室故障与一个受影响正式课次的关联；维修仍由原工单拥有。'},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete='RESTRICT')
    fault_id: UUID = Field(foreign_key='edu_res_lab_fault.id', ondelete='RESTRICT', nullable=False,
        sa_column_kwargs={'comment': '实训室故障；通过其关联公开维修工单'})
    source_request_id: UUID = Field(foreign_key='edu_sched_review_request.id', ondelete='RESTRICT', nullable=False,
        sa_column_kwargs={'comment': '受影响课次的课表批准申请'})
    occurrence_key: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '受影响正式课次程序标识'})
    execution_date: date = Field(nullable=False, sa_column_kwargs={'comment': '上报时课程执行日期'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('关联动作人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('关联动作人；引用 sys_user；敏感：内部', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()
