"""采购订单、来源明细和逐批验收。退回的原记录保留，重新采购另开订单。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, Numeric, DateTime, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, created_at_field, flex_form_field, id_field, org_field, updated_at_field,
)


class PurchaseRecord(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人，引用租户用户", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人，引用租户用户", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()


class PurchaseOrder(PurchaseRecord, table=True):
    __tablename__ = "pur_order"
    __table_args__ = (
        Index("uk_pur_order_org_id_order_no", "org_id", "order_no", unique=True),
        {"comment": "采购订单，每行代表向一家供应商确认的一张采购单"},
    )
    order_no: str = Field(max_length=48, sa_column_kwargs={"comment": "采购单号"})
    supplier_id: UUID = Field(foreign_key="md_supplier.id", index=True, ondelete="RESTRICT", sa_column_kwargs={"comment": "供应商档案"})
    supplier_name_snapshot: str = Field(max_length=256, sa_column_kwargs={"comment": "下单时的供应商名称快照"})
    expected_on: date = Field(sa_column_kwargs={"comment": "预计到货日期"})
    note: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": "采购备注，自由文本不进入模型"})


class PurchaseLine(PurchaseRecord, table=True):
    __tablename__ = "pur_order_line"
    __table_args__ = (
        Index("idx_pur_order_line_source_key_source_id", "source_key", "source_id"),
        CheckConstraint("quantity > 0 AND unit_price >= 0", name="amount"),
        {"comment": "采购明细，每行对应一个来源需求和一种采购物料"},
    )
    order_id: UUID = Field(foreign_key="pur_order.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "采购订单"})
    source_key: str = Field(max_length=64, sa_column_kwargs={"comment": "上游需求提供器标识"})
    source_id: UUID = Field(sa_column_kwargs={"comment": "跨插件多态需求标识，由来源服务锁定与校验，无法声明统一外键"})
    source_no_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "来源单号快照"})
    drawing_snapshot: str = Field(max_length=256, sa_column_kwargs={"comment": "来源图号与图纸版本快照"})
    item_id: UUID = Field(foreign_key="md_item.id", index=True, ondelete="RESTRICT", sa_column_kwargs={"comment": "采购物料"})
    item_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "采购物料名称快照"})
    specification_snapshot: str | None = Field(default=None, max_length=256, sa_column_kwargs={"comment": "规格快照"})
    unit_code: str = Field(max_length=64, sa_column_kwargs={"comment": "基本单位，字典 md_unit"})
    quantity: Decimal = Field(sa_type=Numeric(18, 3), sa_column_kwargs={"comment": "订购数量，物料基本单位"})
    unit_price: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "每基本单位采购单价，元"})
    is_quality_required: bool = Field(sa_column_kwargs={"comment": "下单时是否要求来料检验"})


class Receipt(PurchaseRecord, table=True):
    __tablename__ = "pur_receipt"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND (accepted_quantity IS NULL OR accepted_quantity BETWEEN 0 AND quantity)", name="quantity"),
        Index("uk_pur_receipt_lot_id", "lot_id", unique=True),
        Index("uk_pur_receipt_line_id_delivery_no", "line_id", "delivery_no", unique=True),
        Index("uk_pur_receipt_stock_order_id", "stock_order_id", unique=True),
        {"comment": "采购到货，每行记录一批实收、验收结果及其自动入库单"},
    )
    line_id: UUID = Field(foreign_key="pur_order_line.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "采购明细"})
    warehouse_id: UUID = Field(foreign_key="inv_warehouse.id", index=True, ondelete="RESTRICT", sa_column_kwargs={"comment": "目标仓库"})
    delivery_no: str = Field(max_length=128, sa_column_kwargs={"comment": "供应商送货单号或批次号"})
    quantity: Decimal = Field(sa_type=Numeric(18, 3), sa_column_kwargs={"comment": "到货数量，物料基本单位"})
    accepted_quantity: Decimal | None = Field(default=None, sa_type=Numeric(18, 3), sa_column_kwargs={"comment": "验收数量，基本单位，空为待检"})
    disposition_key: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "验收处置标识，免检、合格、退货重购、补料或返工"})
    inspection_note: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": "检验说明，自由文本不进入模型"})
    lot_id: UUID | None = Field(default=None, foreign_key="inv_lot.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "自动入库产生的库存批次，仅允许原需求领用"})
    stock_order_id: UUID | None = Field(default=None, foreign_key="inv_stock_order.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "验收通过的库存入库单"})


class SupplierCycle(PurchaseRecord, table=True):
    __tablename__ = "pur_supplier_cycle"
    __table_args__ = (
        Index("uk_pur_supplier_cycle_org_id_supplier_id", "org_id", "supplier_id", unique=True),
        CheckConstraint("cutoff_day BETWEEN 1 AND 31 AND notice_days BETWEEN 0 AND 365", name="ck_pur_supplier_cycle_days"),
        {"comment": "每个组织和供应商一条对账周期及委外交期提醒设置"},
    )
    supplier_id: UUID = Field(foreign_key="md_supplier.id", ondelete="RESTRICT", sa_column_kwargs={"comment":"供应商"})
    cutoff_day: int = Field(sa_column_kwargs={"comment":"月结截止日，超过当月天数按月末"})
    notice_days: int = Field(sa_column_kwargs={"comment":"预计回厂前提醒天数，0 为当天"})


class StatementProfile(PurchaseRecord, table=True):
    __tablename__ = "pur_statement_profile"
    __table_args__ = (
        Index("idx_pur_statement_profile_org_id_supplier_id", "org_id", "supplier_id"),
        Index("uk_pur_statement_profile_org_id_name", "org_id", "name", unique=True,
              postgresql_where=text("supplier_id IS NULL AND is_current"),
              sqlite_where=text("supplier_id IS NULL AND is_current")),
        Index("uk_pur_statement_profile_org_id_supplier_id", "org_id", "supplier_id", unique=True,
              postgresql_where=text("supplier_id IS NOT NULL AND is_current"),
              sqlite_where=text("supplier_id IS NOT NULL AND is_current")),
        Index("uk_pur_statement_profile_org_id_default", "org_id", unique=True,
              postgresql_where=text("is_default"), sqlite_where=text("is_default")),
        CheckConstraint("NOT is_default OR (supplier_id IS NULL AND is_current IS TRUE AND is_active)",
                        name="ck_pur_statement_profile_default_active"),
        {"comment": "每行代表组织内一版对账抬头，制单后不可覆盖"},
    )
    supplier_id: UUID | None = Field(default=None, foreign_key="md_supplier.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "供货方引用供应商，购货方为空"})
    name: str = Field(max_length=256, sa_column_kwargs={"comment": "对账单位全称，内部"})
    is_current: bool | None = Field(default=None, sa_column_kwargs={
        "comment": "对账抬头是否当前版本，旧版未维护记录为空"})
    is_active: bool = Field(default=True, sa_column_kwargs={"server_default": text("true"), "comment": "是否启用"})
    is_default: bool = Field(default=False, sa_column_kwargs={"server_default": text("false"), "comment": "是否组织默认购货商"})
    details_encrypted: str = Field(sa_column_kwargs={"comment": "税号、地址、联系人、电话及银行资料密文，机密"})


class Statement(PurchaseRecord, table=True):
    __tablename__ = "pur_statement"
    __table_args__ = (
        Index("uk_pur_statement_org_id_statement_no", "org_id", "statement_no", unique=True),
        CheckConstraint("start_on <= end_on", name="ck_pur_statement_period"),
        {"comment":"每行代表一家供应商一次对账，确认和作废保留原始明细"},
    )
    supplier_id: UUID = Field(foreign_key="md_supplier.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment":"供应商"})
    supplier_name_snapshot: str = Field(max_length=256, sa_column_kwargs={"comment":"制单时供应商名称"})
    statement_no: str = Field(max_length=48, sa_column_kwargs={"comment":"组织内唯一对账单号"})
    start_on: date = Field(sa_column_kwargs={"comment":"对账期间起日，含当天"})
    end_on: date = Field(sa_column_kwargs={"comment":"对账期间末日，含当天"})
    statement_on: date = Field(sa_column_kwargs={"comment":"对账日期"})
    total_amount: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment":"明细金额合计，元，商业敏感"})
    buyer_profile_id: UUID | None = Field(default=None, foreign_key="pur_statement_profile.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "制单时购货方抬头版本，旧单为空"})
    seller_profile_id: UUID | None = Field(default=None, foreign_key="pur_statement_profile.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "制单时供货方抬头版本，旧单为空"})
    buyer_name_snapshot: str = Field(max_length=256, sa_column_kwargs={"comment":"制单时购货单位名称"})
    maker_name_snapshot: str = Field(max_length=256, sa_column_kwargs={"comment":"制单人姓名快照，内部个人信息，对应 created_by"})
    confirmed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment":"经办人登记供应商确认时间"})
    confirmed_by: UUID | None = audit_user_field("登记供应商确认的经办人", ondelete="SET NULL")
    voided_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment":"作废时间"})
    voided_by: UUID | None = audit_user_field("作废经办人", ondelete="SET NULL")


class StatementLine(PurchaseRecord, table=True):
    __tablename__ = "pur_statement_line"
    __table_args__ = (
        Index("uk_pur_statement_line_source", "org_id", "source_key", "source_id", "charge_key", unique=True,
              postgresql_where=text("is_active"), sqlite_where=text("is_active")),
        {"comment":"每行一笔供应商对账费用，代购材料与加工分别记行"},
    )
    statement_id: UUID = Field(foreign_key="pur_statement.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment":"所属对账单"})
    source_key: str = Field(max_length=64, sa_column_kwargs={"comment":"对账来源类型 receipt 或业务插件委外来源"})
    source_id: UUID = Field(sa_column_kwargs={"comment":"多态来源，采购到货或业务插件委外单，由所属服务校验，无法声明统一外键"})
    charge_key: str = Field(max_length=32, sa_column_kwargs={"comment":"费用类型 purchase 采购、processing 加工、material 代购材料"})
    is_active: bool = Field(default=True, sa_column_kwargs={"comment":"是否占用来源，作废时释放"})
    delivery_on: date = Field(sa_column_kwargs={"comment":"实际交货或最后回厂日期"})
    delivery_no_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment":"送货单号快照，未提供时留空"})
    order_no_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment":"采购或委外加工单号快照"})
    work_order_no_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment":"生产单号快照"})
    drawing_snapshot: str = Field(max_length=256, sa_column_kwargs={"comment":"图号和版本快照"})
    description_snapshot: str = Field(max_length=512, sa_column_kwargs={"comment":"物料规格或加工工序说明快照"})
    unit_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment":"计价单位快照"})
    quantity: Decimal = Field(sa_type=Numeric(18, 3), sa_column_kwargs={"comment":"结算数量，按本行计价单位"})
    unit_price: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment":"每计价单位单价，元，商业敏感"})
    amount: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={"comment":"行金额，元，商业敏感"})
