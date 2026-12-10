"""学生离校资产核查模型。"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Numeric, Text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduGradAssetCheck(SQLModel, table=True):
    """离校资产核查：一行代表一个离校申请对应的一次后勤资产核查。"""

    __tablename__ = "edu_grad_asset_check"
    __table_args__ = (
        Index("uk_edu_grad_asset_check_exit_id", "exit_id", unique=True),
        Index("idx_edu_grad_asset_check_status_code", "status_code"),
        {
            "comment": "离校资产核查：一行代表一个学生离校申请对应的一次个人领用物品与宿舍共享资产核查。"
        },
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    exit_id: UUID = Field(
        foreign_key="edu_grad_exit.id",
        ondelete="RESTRICT",
        nullable=False,
        sa_column_kwargs={"comment": "学生离校申请"},
    )
    student_id: UUID = Field(
        foreign_key="edu_student.id",
        ondelete="RESTRICT",
        index=True,
        nullable=False,
        sa_column_kwargs={"comment": "学生"},
    )
    class_id: UUID | None = Field(
        default=None,
        foreign_key="edu_class.id",
        ondelete="RESTRICT",
        index=True,
        nullable=True,
        sa_column_kwargs={"comment": "提交离校申请时所在班级"},
    )
    class_name_snapshot: str | None = Field(
        default=None,
        max_length=128,
        nullable=True,
        sa_column_kwargs={"comment": "班级名称；快照：提交离校申请时的班级名称"},
    )
    dorm_assignment_id: UUID | None = Field(
        default=None,
        foreign_key="edu_dorm_assignment.id",
        ondelete="RESTRICT",
        index=True,
        nullable=True,
        sa_column_kwargs={"comment": "提交离校申请时有效的住宿分配；走读学生为空"},
    )
    dorm_room_snapshot: str | None = Field(
        default=None,
        max_length=255,
        nullable=True,
        sa_column_kwargs={"comment": "宿舍房间；快照：提交离校申请时的楼栋、房间和床位"},
    )
    has_dormitory_assignment: bool = bool_field("是否需要宿舍复查", default=False)
    status_code: str = Field(
        default="pending_homeroom",
        max_length=64,
        nullable=False,
        sa_column_kwargs={"comment": "核查状态；字典 edu_grad_asset_check_status"},
    )
    result_code: str | None = Field(
        default=None,
        max_length=64,
        nullable=True,
        sa_column_kwargs={"comment": "核查结果；字典 edu_grad_asset_check_result"},
    )
    wf_instance_id: UUID | None = Field(
        default=None,
        foreign_key="wf_instance.id",
        ondelete="RESTRICT",
        index=True,
        nullable=True,
        sa_column_kwargs={"comment": "班主任审批流程实例"},
    )
    homeroom_approved_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
        nullable=True,
        sa_column_kwargs={"comment": "班主任审批通过时间"},
    )
    homeroom_approved_by: UUID | None = Field(
        default=None,
        foreign_key="sys_user.id",
        ondelete="RESTRICT",
        nullable=True,
        sa_column_kwargs={"comment": "班主任审批人"},
    )
    inspected_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
        nullable=True,
        sa_column_kwargs={"comment": "后勤或宿管现场复查时间"},
    )
    inspected_by: UUID | None = Field(
        default=None,
        foreign_key="sys_user.id",
        ondelete="RESTRICT",
        nullable=True,
        sa_column_kwargs={"comment": "后勤或宿管现场复查人"},
    )
    inspection_note: str | None = Field(
        default=None,
        sa_type=Text,
        nullable=True,
        sa_column_kwargs={"comment": "现场复查说明；敏感级别：内部"},
    )
    completed_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
        nullable=True,
        sa_column_kwargs={"comment": "后勤资产核查完成时间"},
    )
    completed_by: UUID | None = Field(
        default=None,
        foreign_key="sys_user.id",
        ondelete="RESTRICT",
        nullable=True,
        sa_column_kwargs={"comment": "完成核查的人"},
    )
    version_no: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": "乐观锁版本号"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduGradAssetCheckLine(SQLModel, table=True):
    """离校资产核查明细：一行代表一项个人领用物品或宿舍共享资产。"""

    __tablename__ = "edu_grad_asset_check_line"
    __table_args__ = (
        Index("idx_edu_grad_asset_check_line_check_id_sort_no", "check_id", "sort_no"),
        {
            "comment": "离校资产核查明细：一行代表一项个人领用物品、库存借用物品或宿舍共享资产的核查结果。"
        },
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    check_id: UUID = Field(
        foreign_key="edu_grad_asset_check.id",
        ondelete="CASCADE",
        nullable=False,
        sa_column_kwargs={"comment": "离校资产核查单"},
    )
    source_code: str = Field(
        max_length=64,
        nullable=False,
        sa_column_kwargs={"comment": "项目来源；字典 edu_grad_asset_check_source"},
    )
    source_id: UUID | None = Field(
        default=None,
        nullable=True,
        sa_column_kwargs={"comment": "来源业务记录；库存借用时为 inv_stock_order_line.id，多态引用不声明外键"},
    )
    category_code: str = Field(
        max_length=64,
        index=True,
        nullable=False,
        sa_column_kwargs={"comment": "核查项目类别；字典 edu_grad_asset_check_item_category"},
    )
    item_no_snapshot: str | None = Field(
        default=None,
        max_length=64,
        nullable=True,
        sa_column_kwargs={"comment": "物品编号；快照：创建核查单时的物料编号"},
    )
    item_name_snapshot: str = Field(
        max_length=200,
        nullable=False,
        sa_column_kwargs={"comment": "物品名称；快照：创建核查单时的名称"},
    )
    specification_snapshot: str | None = Field(
        default=None,
        max_length=255,
        nullable=True,
        sa_column_kwargs={"comment": "规格型号；快照：创建核查单时的规格型号"},
    )
    quantity: Decimal = Field(
        default=Decimal("1"),
        sa_type=Numeric(18, 3),
        nullable=False,
        sa_column_kwargs={"comment": "应核查数量；按单位快照计量"},
    )
    unit_name_snapshot: str = Field(
        default="件",
        max_length=32,
        nullable=False,
        sa_column_kwargs={"comment": "计量单位名称；快照：创建核查单时的显示值"},
    )
    result_code: str = Field(
        default="pending",
        max_length=64,
        index=True,
        nullable=False,
        sa_column_kwargs={"comment": "明细核查结果；字典 edu_grad_asset_check_line_result"},
    )
    is_blocking: bool = bool_field("是否阻断退房或后勤核查完成", default=False)
    note: str | None = Field(
        default=None,
        sa_type=Text,
        nullable=True,
        sa_column_kwargs={"comment": "核查说明或损坏描述；敏感级别：内部"},
    )
    inspected_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
        nullable=True,
        sa_column_kwargs={"comment": "本项核查时间"},
    )
    inspected_by: UUID | None = Field(
        default=None,
        foreign_key="sys_user.id",
        ondelete="RESTRICT",
        nullable=True,
        sa_column_kwargs={"comment": "本项核查人"},
    )
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "显示顺序"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduGradAssetCheckAction(SQLModel, table=True):
    """离校资产核查操作流水：一行代表一次不可修改的业务动作。"""

    __tablename__ = "edu_grad_asset_check_action"
    __table_args__ = (
        Index("idx_edu_grad_asset_check_action_check_id_created_at", "check_id", "created_at"),
        {"comment": "离校资产核查操作流水：一行代表一次创建、审批、复查、整改或完成动作；只追加。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    check_id: UUID = Field(
        foreign_key="edu_grad_asset_check.id",
        ondelete="RESTRICT",
        nullable=False,
        sa_column_kwargs={"comment": "离校资产核查单"},
    )
    event_code: str = Field(
        max_length=64,
        index=True,
        nullable=False,
        sa_column_kwargs={"comment": "操作类型；字典 edu_grad_asset_check_event"},
    )
    actor_user_id: UUID | None = Field(
        default=None,
        foreign_key="sys_user.id",
        ondelete="RESTRICT",
        index=True,
        nullable=True,
        sa_column_kwargs={"comment": "动作人"},
    )
    actor_name_snapshot: str | None = Field(
        default=None,
        max_length=128,
        nullable=True,
        sa_column_kwargs={"comment": "动作人姓名；快照：操作时的姓名；敏感级别：个人"},
    )
    note: str | None = Field(
        default=None,
        sa_type=Text,
        nullable=True,
        sa_column_kwargs={"comment": "操作说明；敏感级别：内部"},
    )
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    flex_form: dict[str, Any] = flex_form_field()
