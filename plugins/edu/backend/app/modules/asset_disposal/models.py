"""设备报废处置模型。"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Text, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import audit_user_field, created_at_field, flex_form_field, id_field, org_field, updated_at_field


class AssetDisposal(SQLModel, table=True):
    """一行代表一台设备的一次报废处置过程。"""

    __tablename__ = "asset_disposal"
    __table_args__ = (
        Index("uk_asset_disposal_disposal_no", "disposal_no", unique=True),
        Index("uk_asset_disposal_source_repair_order_id", "source_repair_order_id", unique=True, postgresql_where=text("source_repair_order_id is not null and status_code <> 'voided'")),
        {"comment": "设备报废处置台账；支持维修工单转入和后勤直接登记。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    disposal_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "报废处置单号"})
    source_repair_order_id: UUID | None = Field(default=None, foreign_key="tkt_repair_order.id", index=True, sa_column_kwargs={"comment": "来源维修工单；直接登记时为空"})
    source_repair_progress_id: UUID | None = Field(default=None, foreign_key="tkt_repair_progress.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "本次转报废对应的维修进度；作废后再次转报废时分别保留各次照片关联；旧记录为空"})
    asset_id: UUID | None = Field(
        default=None,
        foreign_key="asset_register.id",
        ondelete="RESTRICT",
        index=True,
        nullable=True,
        sa_column_kwargs={"comment": "关联单件资产；未建资产台账的直接登记为空"},
    )
    source_repair_order_no_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "来源维修工单号快照"})
    receiver_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "后勤接收账号；旧记录未补办接收时为空；敏感级别：个人"})
    receiver_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "接收时后勤接收人姓名快照；敏感级别：个人"})
    receiver_department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "接收时责任部门；由接收账号当前有效部门确定"})
    receiver_department_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "接收时责任部门名称快照"})
    custody_event_id: UUID | None = Field(default=None, foreign_key="asset_change_event.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "本次后勤接收的资产责任变更事件；保留原保管人、部门、位置及状态，供作废回退"})
    custody_asset_version_no: int | None = Field(default=None, sa_column_kwargs={"comment": "接收完成后的资产版本；完成处置及作废时校验，防止覆盖后续资产变化"})
    handler_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "实际处置经办账号；旧历史记录仅保留姓名快照；敏感级别：个人"})
    applicant_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "登记人姓名快照；敏感级别：个人"})
    device_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "登记时设备名称快照"})
    category_code: str = Field(max_length=64, index=True, nullable=False, sa_column_kwargs={"comment": "设备类别；字典 asset_device_category"})
    asset_no_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "登记时资产编号快照"})
    brand_model_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "登记时品牌型号快照"})
    department_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "登记时使用部门名称快照"})
    location_snapshot: str = Field(max_length=255, nullable=False, sa_column_kwargs={"comment": "登记时设备存放地点快照"})
    disposal_reason: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "报废原因；敏感级别：内部"})
    assessment_note: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "技术判断说明；敏感级别：内部"})
    remark: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "备注；敏感级别：内部"})
    status_code: str = Field(default="pending_disposal", max_length=32, index=True, nullable=False, sa_column_kwargs={"comment": "处置状态；字典 asset_disposal_status"})
    disposal_method_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "处置方式；字典 asset_disposal_method"})
    disposal_date: date | None = Field(default=None, sa_column_kwargs={"comment": "实际处置日期"})
    handler_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "处置人姓名快照；敏感级别：个人"})
    disposal_note: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "处置说明；敏感级别：内部"})
    disposed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "完成处置时间"})
    disposed_by: UUID | None = audit_user_field("完成处置人")
    voided_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "作废时间"})
    voided_by: UUID | None = audit_user_field("作废人")
    void_reason: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": "作废原因"})
    version: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": "乐观锁版本号"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()
