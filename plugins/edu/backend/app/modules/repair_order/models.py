"""设备报修工单及不可变进度记录。"""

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


class LogRepairOrder(SQLModel, table=True):
    """维修工单：从教职工上报到本人验收的一条闭环记录。"""

    __tablename__ = "tkt_repair_order"
    __table_args__ = (
        Index("uk_tkt_repair_order_order_no", "order_no", unique=True),



        {"comment": "设备报修工单；上报、维修、外派、完工反馈与上报人验收闭环。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    order_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "工单号"})
    reporter_user_id: UUID = Field(
        foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={"comment": "上报人"}
    )
    reporter_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "上报人姓名快照"})
    reporter_department_name_snapshot: str | None = Field(
        default=None, max_length=128, nullable=True, sa_column_kwargs={"comment": "上报人部门快照"}
    )
    device_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "设备名称"})
    category_code: str = Field(max_length=64, index=True, nullable=False, sa_column_kwargs={"comment": "设备类别"})
    asset_no: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={"comment": "资产编号；预留"})
    asset_id: UUID | None = Field(
        default=None,
        foreign_key="asset_register.id",
        ondelete="RESTRICT",
        index=True,
        nullable=True,
        sa_column_kwargs={"comment": "关联单件资产；未建资产台账的临时报修为空"},
    )
    campus_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={"comment": "校区名称快照"})
    building_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={"comment": "楼栋或区域"})
    room_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={"comment": "房间"})
    location_detail: str = Field(max_length=255, nullable=False, sa_column_kwargs={"comment": "具体位置"})
    fault_description: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "故障描述"})
    urgency_code: str = Field(max_length=32, index=True, nullable=False, sa_column_kwargs={"comment": "紧急程度"})
    contact_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "联系人"})
    contact_phone: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "联系电话"})
    status_code: str = Field(max_length=32, index=True, nullable=False, sa_column_kwargs={"comment": "工单状态"})
    processing_mode_code: str = Field(
        default="internal", max_length=32, nullable=False, sa_column_kwargs={"comment": "处理方式：内部或外派"}
    )
    handler_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={"comment": "内部维修负责人；文本记录"})
    accepted_by: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, nullable=True, sa_column_kwargs={"comment": "受理人"})
    accepted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={"comment": "受理时间"})
    expected_completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={"comment": "预计完成时间"})
    outsource_unit: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={"comment": "外派单位"})
    outsource_person: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={"comment": "外派人员；仅文本记录"})
    outsource_phone: str | None = Field(default=None, max_length=32, nullable=True, sa_column_kwargs={"comment": "外派联系电话"})
    outsourced_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={"comment": "外派时间"})
    outsource_reason: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={"comment": "外派原因"})
    outsource_cost: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), nullable=True, sa_column_kwargs={"comment": "外派维修费用"})
    completion_note: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={"comment": "维修完成说明"})
    submitted_for_acceptance_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={"comment": "提交验收时间"})
    completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={"comment": "验收完成时间"})
    cancelled_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={"comment": "撤销时间"})
    cancelled_by: UUID | None = audit_user_field("撤销人")
    cancel_reason: str | None = Field(default=None, max_length=500, nullable=True, sa_column_kwargs={"comment": "撤销原因"})
    rejected_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={"comment": "驳回时间"})
    rejected_by: UUID | None = audit_user_field("驳回人")
    reject_reason: str | None = Field(default=None, max_length=500, nullable=True, sa_column_kwargs={"comment": "驳回原因"})
    version_no: int = Field(default=1, nullable=False, sa_column_kwargs={"server_default": text("1"), "comment": "乐观锁版本"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class LogRepairProgress(SQLModel, table=True):
    """工单进度：只追加，不提供修改或删除接口。"""

    __tablename__ = "tkt_repair_progress"
    __table_args__ = ({"comment": "维修工单时间线；进度记录只追加，不覆盖历史。"},)

    id: UUID = id_field()
    org_id: UUID = org_field()
    order_id: UUID = Field(foreign_key="tkt_repair_order.id", index=True, nullable=False, sa_column_kwargs={"comment": "维修工单"})
    event_type_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "事件类型"})
    from_status_code: str | None = Field(default=None, max_length=32, nullable=True, sa_column_kwargs={"comment": "原状态"})
    to_status_code: str | None = Field(default=None, max_length=32, nullable=True, sa_column_kwargs={"comment": "新状态"})
    note: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "进度说明"})
    operator_user_id: UUID = Field(foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={"comment": "操作人"})
    operator_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "操作人姓名快照"})
    created_at: datetime = created_at_field()
