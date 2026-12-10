"""教师离职交接：交接单、固定手续、业务数据/资产交接项。"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, Index, Numeric, Text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduTeacherOffboarding(SQLModel, table=True):
    __tablename__ = "edu_teacher_offboarding"
    __table_args__ = (
        Index("uk_edu_teacher_offboarding_no", "offboarding_no", unique=True),
        Index("idx_edu_teacher_offboarding_teacher_id", "teacher_id"),
        Index("idx_edu_teacher_offboarding_status_code", "status_code"),
        Index("idx_edu_teacher_offboarding_receiver_teacher_id", "receiver_teacher_id"),
        {"comment": "教师离职交接单：离职教师、接任教师与三类交接（手续/数据/资产）的总体状态。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    offboarding_no: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "离职交接单号；租户内唯一"})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "离职教师"})
    teacher_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "离职教师的租户内用户；敏感级别：个人"})
    teacher_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "离职教师姓名；快照：建档时姓名；敏感级别：个人"})
    teacher_no_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "离职教师编号；快照：建档时教师编号"})
    department_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "所属部门名称；快照：建档时部门名称"})
    leave_date: date = Field(sa_type=Date, nullable=False, sa_column_kwargs={"comment": "计划离职日期"})
    apply_type_code: str = Field(default="resign", max_length=32, nullable=False, sa_column_kwargs={"comment": "离职类型；字典 edu_offboarding_apply_type"})
    receiver_teacher_id: UUID | None = Field(default=None, foreign_key="edu_teacher.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "接任教师"})
    receiver_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "接任教师的租户内用户；敏感级别：个人"})
    receiver_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "接任教师姓名；快照：建档时姓名；敏感级别：个人"})
    receiver_no_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "接任教师编号；快照：建档时教师编号"})
    status_code: str = Field(default="pending", max_length=32, nullable=False, sa_column_kwargs={"comment": "离职交接状态；字典 edu_offboarding_status"})
    reason: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "离职原因；敏感级别：内部"})
    remark: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "备注；敏感级别：内部"})
    no_assets_confirmed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "后勤核实无待交接资产的时间；提交时重新核验台账"})
    no_assets_confirmed_by: UUID | None = audit_user_field("无待交接资产核实人；引用租户用户；敏感级别：个人", ondelete="RESTRICT")
    asset_checked_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "教师提交离职申请时确认名下资产清单的时间；包括确认清单为空"})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "提交交接时间"})
    submitted_by: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "提交人"})
    completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "交接完成时间"})
    completed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "确认交接完成的人"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class EduOffboardingAssetCheck(SQLModel, table=True):
    __tablename__ = "edu_res_offboarding_check"
    __table_args__ = (
        Index("uk_edu_res_offboarding_check_offboarding_id_asset_register_id", "offboarding_id", "asset_register_id", unique=True),
        Index("uk_edu_res_offboarding_check_offboarding_id_location_item_id", "offboarding_id", "location_item_id", unique=True),
        CheckConstraint("(asset_register_id IS NULL) <> (location_item_id IS NULL)", name="single_source"),
        {"comment": "教师提交离职申请时核对的一项名下资产，保存当时清单和教师说明。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    offboarding_id: UUID = Field(foreign_key="edu_teacher_offboarding.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "离职申请所属交接单"})
    asset_register_id: UUID | None = Field(default=None, foreign_key="asset_register.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "来源单件资产"})
    location_item_id: UUID | None = Field(default=None, foreign_key="asset_location_item.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "来源批量资产"})
    asset_no_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "提交时的资产编号；批量资产可为空"})
    asset_name_snapshot: str = Field(max_length=200, sa_column_kwargs={"comment": "提交时的资产名称"})
    specification_snapshot: str | None = Field(default=None, max_length=200, sa_column_kwargs={"comment": "提交时的资产规格型号"})
    quantity_snapshot: Decimal = Field(sa_type=Numeric(18, 3), sa_column_kwargs={"comment": "提交时的账面数量；按物料基本单位计量"})
    registration_status_code_snapshot: str = Field(max_length=32, sa_column_kwargs={"comment": "提交时的登记状态；字典 asset_registration_status"})
    remark: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": "教师提交的逐项核对说明；敏感级别：内部"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("提交人", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()


class EduOffboardingProcedure(SQLModel, table=True):
    __tablename__ = "edu_offboarding_procedure"
    __table_args__ = (
        Index("idx_edu_offboarding_procedure_offboarding_id", "offboarding_id"),
        {"comment": "离职交接固定手续项：工作交接/财务结清/资产处理/账号停用/人事手续。owner_dept 为办理部门。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    offboarding_id: UUID = Field(foreign_key="edu_teacher_offboarding.id", ondelete="CASCADE", nullable=False, sa_column_kwargs={"comment": "教师离职交接单"})
    item_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "手续项目名称"})
    owner_dept: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "办理部门名称；快照"})
    owner_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "办理负责人"})
    status_code: str = Field(default="pending", max_length=32, nullable=False, sa_column_kwargs={"comment": "手续状态；字典 edu_offboarding_procedure_status"})
    remark: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": "办理说明；敏感级别：内部"})
    done_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "办理完成时间"})
    done_by: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "办理完成人"})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "显示顺序"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class EduOffboardingHandoverItem(SQLModel, table=True):
    __tablename__ = "edu_offboarding_handover_item"
    __table_args__ = (
        Index("idx_edu_offboarding_handover_item_offboarding_id", "offboarding_id"),
        {"comment": "离职交接项：用 item_type_code 区分业务数据(data)与学校资产(asset)，共表存储。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    offboarding_id: UUID = Field(foreign_key="edu_teacher_offboarding.id", ondelete="CASCADE", nullable=False, sa_column_kwargs={"comment": "教师离职交接单"})
    item_type_code: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": "交接项目类型；字典 edu_offboarding_item_type"})
    item_type_label: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "交接项目类型名称；快照"})
    name: str = Field(max_length=200, nullable=False, sa_column_kwargs={"comment": "交接项目名称"})
    asset_no: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "资产编号；历史兼容字段；资产交接使用 asset_handover_line"})
    asset_handover_line_id: UUID | None = Field(default=None, foreign_key="asset_handover_line.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "历史手工资产经人工匹配后对应的资产交接明细；原记录保留"})
    excluded_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "历史手工资产经后勤核实为误登记后排除的时间；保留原登记状态"})
    excluded_by: UUID | None = audit_user_field("历史资产误登记核实人；引用租户用户；敏感级别：个人", ondelete="RESTRICT")
    exclusion_reason: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": "历史资产误登记排除原因；敏感级别：内部"})
    model: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "规格型号；历史兼容字段"})
    quantity: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "交接数量"})
    unit: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "计量单位名称；快照"})
    disposition_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "资产处理方式；字典 edu_offboarding_asset_disposition；数据项目为空"})
    receiver_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "接收人"})
    receiver_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "接收人姓名；快照；敏感级别：个人"})
    status_code: str = Field(default="pending", max_length=32, nullable=False, sa_column_kwargs={"comment": "交接状态；数据项字典 edu_offboarding_item_status；资产项字典 edu_offboarding_asset_status"})
    remark: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": "交接说明；敏感级别：内部"})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "显示顺序"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()
