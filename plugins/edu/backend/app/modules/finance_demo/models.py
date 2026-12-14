"""财务台账模型；正式报销另见 reimbursement_models，由注册器一并收集。"""
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from uuid import UUID
from sqlalchemy import Index, Numeric, Text, UniqueConstraint, text
from sqlmodel import Field, SQLModel
from app.framework.db.models import (id_field, org_field, created_at_field, updated_at_field,
    deleted_at_field, audit_user_field, flex_form_field)

class DemoBase(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete='RESTRICT')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；租户用户；内部', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人；租户用户；内部', ondelete='RESTRICT')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；租户用户；内部', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()

class FinDemoCostCenter(DemoBase, table=True):
    __tablename__ = 'fin_demo_cost_center'
    __table_args__ = (
        Index('idx_fin_demo_cost_center_parent_id', 'parent_id'),
        Index('uk_fin_demo_cost_center_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示成本中心：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    cost_center_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '名称'})
    parent_id: UUID | None = Field(default=None, foreign_key='fin_demo_cost_center.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '上级；引用本模块演示对象'})
    is_group: bool = Field(default=False, nullable=False, sa_column_kwargs={'comment': '分组'})
    company_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '公司'})
    is_active: bool = Field(default=True, nullable=False, sa_column_kwargs={'comment': '启用'})

class FinDemoBudget(DemoBase, table=True):
    __tablename__ = 'fin_demo_budget'
    __table_args__ = (
        Index('idx_fin_demo_budget_cost_center_id', 'cost_center_id'),
        Index('uk_fin_demo_budget_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示预算：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    budget_target_code: str | None = Field(default='cost_center', max_length=256, nullable=True, sa_column_kwargs={'comment': '预算对象；字典 fin_demo_budget_budget_target'})
    cost_center_id: UUID | None = Field(default=None, foreign_key='fin_demo_cost_center.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '成本中心；引用本模块演示对象'})
    fiscal_year: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '会计年度'})
    account_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '科目'})
    budget_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '预算金额；单位元，CNY'})
    status_code: str | None = Field(default='draft', max_length=256, nullable=True, sa_column_kwargs={'comment': '状态；字典 fin_demo_budget_status'})

class FinDemoJournalEntry(DemoBase, table=True):
    __tablename__ = 'fin_demo_journal_entry'
    __table_args__ = (
        Index('uk_fin_demo_journal_entry_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示日记账：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '凭证号'})
    voucher_type_code: str | None = Field(default='journal', max_length=256, nullable=True, sa_column_kwargs={'comment': '类型；字典 fin_demo_journal_entry_voucher_type'})
    posting_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '过账日'})
    user_remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '摘要'})
    total_debit: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '借方合计；单位元，CNY'})
    total_credit: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '贷方合计；单位元，CNY'})
    status_code: str | None = Field(default='draft', max_length=256, nullable=True, sa_column_kwargs={'comment': '状态；字典 fin_demo_journal_entry_status'})

class FinDemoPaymentEntry(DemoBase, table=True):
    __tablename__ = 'fin_demo_payment_entry'
    __table_args__ = (
        Index('uk_fin_demo_payment_entry_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示收付款：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '单号'})
    payment_type_code: str | None = Field(default='receive', max_length=256, nullable=True, sa_column_kwargs={'comment': '收付类型；字典 fin_demo_payment_entry_payment_type'})
    party_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '往来单位'})
    posting_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '过账日'})
    paid_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '金额；单位元，CNY'})
    payment_method: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '支付方式'})
    reference_no: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '流水号'})
    status_code: str | None = Field(default='draft', max_length=256, nullable=True, sa_column_kwargs={'comment': '状态；字典 fin_demo_payment_entry_status'})

class FinDemoGlEntry(DemoBase, table=True):
    __tablename__ = 'fin_demo_gl_entry'
    __table_args__ = (
        Index('idx_fin_demo_gl_entry_cost_center_id', 'cost_center_id'),
        Index('uk_fin_demo_gl_entry_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示总账分录：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '分录号'})
    posting_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '过账日'})
    account_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '科目'})
    cost_center_id: UUID | None = Field(default=None, foreign_key='fin_demo_cost_center.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '成本中心；引用本模块演示对象'})
    debit: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '借方；单位元，CNY'})
    credit: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '贷方；单位元，CNY'})
    voucher_type_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '来源单据'})
    voucher_no: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '来源单号'})
    remarks: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    status_code: str = Field(default='draft', max_length=256, nullable=False, sa_column_kwargs={'comment': '状态；字典 fin_demo_gl_entry_status'})

class FinDemoExpenseClaimType(DemoBase, table=True):
    __tablename__ = 'fin_demo_expense_claim_type'
    __table_args__ = (
        Index('uk_fin_demo_expense_claim_type_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示费用类型：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    type_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '类型名称'})
    expense_account: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '费用科目'})
    description: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '说明'})
    is_active: bool = Field(default=True, nullable=False, sa_column_kwargs={'comment': '启用'})

class FinDemoExpenseClaim(DemoBase, table=True):
    __tablename__ = 'fin_demo_expense_claim'
    __table_args__ = (
        Index('idx_fin_demo_expense_claim_cost_center_id', 'cost_center_id'),
        Index('idx_fin_demo_expense_claim_expense_type_id', 'expense_type_id'),
        Index('uk_fin_demo_expense_claim_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示费用报销：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    employee_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '员工'})
    cost_center_id: UUID | None = Field(default=None, foreign_key='fin_demo_cost_center.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '成本中心；引用本模块演示对象'})
    expense_type_id: UUID | None = Field(default=None, foreign_key='fin_demo_expense_claim_type.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '费用类型；引用本模块演示对象'})
    department_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '部门'})
    total_claimed_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '申报金额；单位元，CNY'})
    total_sanctioned_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '核准金额；单位元，CNY'})
    posting_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '申请日'})
    remark: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '事由'})
    status_code: str | None = Field(default='draft', max_length=256, nullable=True, sa_column_kwargs={'comment': '状态；字典 fin_demo_expense_claim_status'})

class FinDemoEmployeeAdvance(DemoBase, table=True):
    __tablename__ = 'fin_demo_employee_advance'
    __table_args__ = (
        Index('uk_fin_demo_employee_advance_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示员工预支：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    employee_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '员工'})
    purpose: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '用途'})
    advance_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '预支金额；单位元，CNY'})
    paid_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '已付金额；单位元，CNY'})
    claimed_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '已冲销；单位元，CNY'})
    posting_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '申请日'})
    status_code: str | None = Field(default='draft', max_length=256, nullable=True, sa_column_kwargs={'comment': '状态；字典 fin_demo_employee_advance_status'})

class FinDemoSupplier(DemoBase, table=True):
    __tablename__ = 'fin_demo_supplier'
    __table_args__ = (
        Index('uk_fin_demo_supplier_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示供应商：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    supplier_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '供应商名称'})
    supplier_group_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '供应商分组'})
    supplier_type_code: str = Field(default='company', max_length=256, nullable=False, sa_column_kwargs={'comment': '供应商类型；字典 fin_demo_supplier_supplier_type'})
    country_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '国家'})
    currency_code: str | None = Field(default='CNY', max_length=256, nullable=True, sa_column_kwargs={'comment': '结算币种；字典 fin_demo_supplier_currency'})
    is_active: bool = Field(default=True, nullable=False, sa_column_kwargs={'comment': '停用'})

class FinDemoMaterialRequest(DemoBase, table=True):
    __tablename__ = 'fin_demo_material_request'
    __table_args__ = (
        Index('uk_fin_demo_material_request_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示物料申请：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    title: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '标题'})
    request_type_code: str = Field(default='purchase', max_length=256, nullable=False, sa_column_kwargs={'comment': '用途；字典 fin_demo_material_request_request_type'})
    company_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '公司'})
    transaction_date: date = Field(nullable=False, sa_column_kwargs={'comment': '业务日期'})
    schedule_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '需求日期'})
    warehouse_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '目标仓库'})
    status_code: str | None = Field(default='draft', max_length=256, nullable=True, sa_column_kwargs={'comment': '状态；字典 fin_demo_material_request_status'})

class FinDemoMaterialRequestItems(DemoBase, table=True):
    __tablename__ = 'fin_demo_material_request_line'
    __table_args__ = (
        Index('idx_fin_demo_material_request_line_org_id', 'org_id'),
        UniqueConstraint('parent_id', 'line_no', name='uk_fin_demo_material_request_line_parent_id_line_no'),
        {'comment': '财务演示物料申请：一行为一条明细明细，不参与正式核算。'},
    )
    parent_id: UUID = Field(foreign_key='fin_demo_material_request.id', ondelete='CASCADE', sa_column_kwargs={'comment': '所属演示主单'})
    line_no: int = Field(sa_column_kwargs={'comment': '行序号；从1开始'})
    item_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '物料编码'})
    item_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '物料名称'})
    qty: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '数量；单位见 uom'})
    uom: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '单位'})
    warehouse_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '目标仓库'})
    schedule_date: date = Field(nullable=False, sa_column_kwargs={'comment': '需求日期'})
    rate: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '单价；币种见所属单据；数量单位见 uom'})
    amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '金额；单位元，CNY'})

class FinDemoPurchaseOrder(DemoBase, table=True):
    __tablename__ = 'fin_demo_purchase_order'
    __table_args__ = (
        Index('idx_fin_demo_purchase_order_supplier_id', 'supplier_id'),
        Index('uk_fin_demo_purchase_order_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示采购订单：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    supplier_id: UUID = Field(foreign_key='fin_demo_supplier.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '供应商；引用本模块演示对象'})
    supplier_name_snapshot: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '供应商名称'})
    company_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '公司'})
    transaction_date: date = Field(nullable=False, sa_column_kwargs={'comment': '日期'})
    schedule_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '需求日期'})
    currency_code: str = Field(default='CNY', max_length=256, nullable=False, sa_column_kwargs={'comment': '币种；字典 fin_demo_purchase_order_currency'})
    conversion_rate: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '汇率'})
    total_qty: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '总数量'})
    grand_total: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '合计；单位为单据 currency_code 币种'})
    per_received: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '收货进度%'})
    per_billed: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '开票进度%'})
    status_code: str = Field(default='draft', max_length=256, nullable=False, sa_column_kwargs={'comment': '状态；字典 fin_demo_purchase_order_status'})

class FinDemoPurchaseOrderItems(DemoBase, table=True):
    __tablename__ = 'fin_demo_purchase_order_line'
    __table_args__ = (
        Index('idx_fin_demo_purchase_order_line_material_request_id', 'material_request_id'),
        Index('idx_fin_demo_purchase_order_line_org_id', 'org_id'),
        UniqueConstraint('parent_id', 'line_no', name='uk_fin_demo_purchase_order_line_parent_id_line_no'),
        {'comment': '财务演示采购订单：一行为一条明细明细，不参与正式核算。'},
    )
    parent_id: UUID = Field(foreign_key='fin_demo_purchase_order.id', ondelete='CASCADE', sa_column_kwargs={'comment': '所属演示主单'})
    line_no: int = Field(sa_column_kwargs={'comment': '行序号；从1开始'})
    item_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '物料编码'})
    item_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '物料名称'})
    qty: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '数量；单位见 uom'})
    uom: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '单位'})
    rate: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '单价；币种见所属单据；数量单位见 uom'})
    amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '金额；单位为单据 currency_code 币种'})
    warehouse_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '仓库'})
    schedule_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '需求日期'})
    material_request_id: UUID | None = Field(default=None, foreign_key='fin_demo_material_request.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '物料申请；引用本模块演示对象'})

class FinDemoPurchaseReceipt(DemoBase, table=True):
    __tablename__ = 'fin_demo_purchase_receipt'
    __table_args__ = (
        Index('idx_fin_demo_purchase_receipt_supplier_id', 'supplier_id'),
        Index('uk_fin_demo_purchase_receipt_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示采购入库：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    supplier_id: UUID = Field(foreign_key='fin_demo_supplier.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '供应商；引用本模块演示对象'})
    supplier_name_snapshot: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '供应商名称'})
    company_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '公司'})
    posting_date: date = Field(nullable=False, sa_column_kwargs={'comment': '日期'})
    posting_time: time | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '过账时间'})
    warehouse_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '验收仓库'})
    currency_code: str | None = Field(default='CNY', max_length=256, nullable=True, sa_column_kwargs={'comment': '币种；字典 fin_demo_purchase_receipt_currency'})
    total_qty: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '总数量'})
    grand_total: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '合计；单位为单据 currency_code 币种'})
    per_billed: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '开票进度%'})
    is_return: bool = Field(default=False, nullable=False, sa_column_kwargs={'comment': '是否退货'})
    status_code: str = Field(default='draft', max_length=256, nullable=False, sa_column_kwargs={'comment': '状态；字典 fin_demo_purchase_receipt_status'})

class FinDemoPurchaseReceiptItems(DemoBase, table=True):
    __tablename__ = 'fin_demo_purchase_receipt_line'
    __table_args__ = (
        Index('idx_fin_demo_purchase_receipt_line_material_request_id', 'material_request_id'),
        Index('idx_fin_demo_purchase_receipt_line_purchase_order_id', 'purchase_order_id'),
        Index('idx_fin_demo_purchase_receipt_line_org_id', 'org_id'),
        UniqueConstraint('parent_id', 'line_no', name='uk_fin_demo_purchase_receipt_line_parent_id_line_no'),
        {'comment': '财务演示采购入库：一行为一条明细明细，不参与正式核算。'},
    )
    parent_id: UUID = Field(foreign_key='fin_demo_purchase_receipt.id', ondelete='CASCADE', sa_column_kwargs={'comment': '所属演示主单'})
    line_no: int = Field(sa_column_kwargs={'comment': '行序号；从1开始'})
    item_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '物料编码'})
    item_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '物料名称'})
    qty: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '数量；单位见 uom'})
    uom: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '单位'})
    rate: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '单价；币种见所属单据；数量单位见 uom'})
    amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '金额；单位为单据 currency_code 币种'})
    warehouse_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '仓库'})
    schedule_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '需求日期'})
    material_request_id: UUID | None = Field(default=None, foreign_key='fin_demo_material_request.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '物料申请；引用本模块演示对象'})
    purchase_order_id: UUID | None = Field(default=None, foreign_key='fin_demo_purchase_order.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '采购订单；引用本模块演示对象'})
    received_qty: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '实收数量'})
    rejected_qty: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '拒收数量'})

class FinDemoPurchaseInvoice(DemoBase, table=True):
    __tablename__ = 'fin_demo_purchase_invoice'
    __table_args__ = (
        Index('idx_fin_demo_purchase_invoice_supplier_id', 'supplier_id'),
        Index('idx_fin_demo_purchase_invoice_cost_center_id', 'cost_center_id'),
        Index('uk_fin_demo_purchase_invoice_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示采购发票：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    supplier_id: UUID = Field(foreign_key='fin_demo_supplier.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '供应商；引用本模块演示对象'})
    cost_center_id: UUID | None = Field(default=None, foreign_key='fin_demo_cost_center.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '成本中心；引用本模块演示对象'})
    supplier_name_snapshot: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '供应商名称'})
    company_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '公司'})
    posting_date: date = Field(nullable=False, sa_column_kwargs={'comment': '过账日期'})
    due_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '到期日'})
    bill_no: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '供应商发票号'})
    credit_to: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '贷方科目'})
    currency_code: str | None = Field(default='CNY', max_length=256, nullable=True, sa_column_kwargs={'comment': '币种；字典 fin_demo_purchase_invoice_currency'})
    total_qty: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '总数量'})
    grand_total: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '合计；单位为单据 currency_code 币种'})
    outstanding_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '未付金额；单位为单据 currency_code 币种'})
    is_return: bool = Field(default=False, nullable=False, sa_column_kwargs={'comment': '是否退货'})
    status_code: str | None = Field(default='draft', max_length=256, nullable=True, sa_column_kwargs={'comment': '状态；字典 fin_demo_purchase_invoice_status'})

class FinDemoPurchaseInvoiceItems(DemoBase, table=True):
    __tablename__ = 'fin_demo_purchase_invoice_line'
    __table_args__ = (
        Index('idx_fin_demo_purchase_invoice_line_material_request_id', 'material_request_id'),
        Index('idx_fin_demo_purchase_invoice_line_purchase_order_id', 'purchase_order_id'),
        Index('idx_fin_demo_purchase_invoice_line_purchase_receipt_id', 'purchase_receipt_id'),
        Index('idx_fin_demo_purchase_invoice_line_org_id', 'org_id'),
        UniqueConstraint('parent_id', 'line_no', name='uk_fin_demo_purchase_invoice_line_parent_id_line_no'),
        {'comment': '财务演示采购发票：一行为一条明细明细，不参与正式核算。'},
    )
    parent_id: UUID = Field(foreign_key='fin_demo_purchase_invoice.id', ondelete='CASCADE', sa_column_kwargs={'comment': '所属演示主单'})
    line_no: int = Field(sa_column_kwargs={'comment': '行序号；从1开始'})
    item_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '物料编码'})
    item_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '物料名称'})
    qty: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '数量；单位见 uom'})
    uom: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '单位'})
    rate: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '单价；币种见所属单据；数量单位见 uom'})
    amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '金额；单位为单据 currency_code 币种'})
    warehouse_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '仓库'})
    material_request_id: UUID | None = Field(default=None, foreign_key='fin_demo_material_request.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '物料申请；引用本模块演示对象'})
    purchase_order_id: UUID | None = Field(default=None, foreign_key='fin_demo_purchase_order.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '采购订单；引用本模块演示对象'})
    purchase_receipt_id: UUID | None = Field(default=None, foreign_key='fin_demo_purchase_receipt.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '采购入库；引用本模块演示对象'})

class FinDemoAssetCategory(DemoBase, table=True):
    __tablename__ = 'fin_demo_asset_category'
    __table_args__ = (
        Index('uk_fin_demo_asset_category_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示资产类别：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    asset_category_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '资产类别名称'})
    is_cwip_accounting: bool = Field(default=False, nullable=False, sa_column_kwargs={'comment': '启用在建工程核算'})
    is_non_depreciable: bool = Field(default=False, nullable=False, sa_column_kwargs={'comment': '不计提折旧'})
    is_active: bool = Field(default=True, nullable=False, sa_column_kwargs={'comment': '启用'})

class FinDemoAssetCategoryAccounts(DemoBase, table=True):
    __tablename__ = 'fin_demo_asset_category_account'
    __table_args__ = (
        Index('idx_fin_demo_asset_category_account_org_id', 'org_id'),
        UniqueConstraint('parent_id', 'line_no', name='uk_fin_demo_asset_category_account_parent_id_line_no'),
        {'comment': '财务演示资产类别：一行为一条科目明细，不参与正式核算。'},
    )
    parent_id: UUID = Field(foreign_key='fin_demo_asset_category.id', ondelete='CASCADE', sa_column_kwargs={'comment': '所属演示主单'})
    line_no: int = Field(sa_column_kwargs={'comment': '行序号；从1开始'})
    company_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '公司'})
    fixed_asset_account: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '固定资产科目'})
    accumulated_depreciation_account: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '累计折旧科目'})
    depreciation_expense_account: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '折旧费用科目'})

class FinDemoAssetCategoryFinanceBooks(DemoBase, table=True):
    __tablename__ = 'fin_demo_asset_category_book'
    __table_args__ = (
        Index('idx_fin_demo_asset_category_book_org_id', 'org_id'),
        UniqueConstraint('parent_id', 'line_no', name='uk_fin_demo_asset_category_book_parent_id_line_no'),
        {'comment': '财务演示资产类别：一行为一条账簿明细，不参与正式核算。'},
    )
    parent_id: UUID = Field(foreign_key='fin_demo_asset_category.id', ondelete='CASCADE', sa_column_kwargs={'comment': '所属演示主单'})
    line_no: int = Field(sa_column_kwargs={'comment': '行序号；从1开始'})
    finance_book_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '账簿'})
    depreciation_method_code: str = Field(default='straight_line', max_length=256, nullable=False, sa_column_kwargs={'comment': '折旧方法；字典 fin_demo_asset_category_depreciation_method'})
    total_number_of_depreciations: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '折旧期数'})
    frequency_of_depreciation: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '折旧频率(月)'})
    depreciation_start_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '折旧过账日'})

class FinDemoLocation(DemoBase, table=True):
    __tablename__ = 'fin_demo_location'
    __table_args__ = (
        Index('idx_fin_demo_location_parent_id', 'parent_id'),
        Index('uk_fin_demo_location_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示地点：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    location_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '地点名称'})
    parent_id: UUID | None = Field(default=None, foreign_key='fin_demo_location.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '上级地点；引用本模块演示对象'})
    is_group: bool = Field(default=False, nullable=False, sa_column_kwargs={'comment': '是否分组'})
    is_container: bool = Field(default=False, nullable=False, sa_column_kwargs={'comment': '是否容器'})
    is_active: bool = Field(default=True, nullable=False, sa_column_kwargs={'comment': '启用'})

class FinDemoAsset(DemoBase, table=True):
    __tablename__ = 'fin_demo_asset'
    __table_args__ = (
        Index('idx_fin_demo_asset_asset_category_id', 'asset_category_id'),
        Index('idx_fin_demo_asset_location_id', 'location_id'),
        Index('idx_fin_demo_asset_cost_center_id', 'cost_center_id'),
        Index('uk_fin_demo_asset_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示资产：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    asset_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '资产名称'})
    item_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '物料编码'})
    asset_category_id: UUID | None = Field(default=None, foreign_key='fin_demo_asset_category.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '资产类别；引用本模块演示对象'})
    company_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '公司'})
    location_id: UUID = Field(foreign_key='fin_demo_location.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '地点；引用本模块演示对象'})
    custodian_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '保管人'})
    cost_center_id: UUID | None = Field(default=None, foreign_key='fin_demo_cost_center.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '成本中心；引用本模块演示对象'})
    department_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '部门'})
    purchase_date: date = Field(nullable=False, sa_column_kwargs={'comment': '购置日期'})
    available_for_use_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '启用日期'})
    net_purchase_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '购置净值；单位元，CNY'})
    value_after_depreciation: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '折旧后价值；单位元，CNY'})
    can_depreciate: bool = Field(default=False, nullable=False, sa_column_kwargs={'comment': '计算折旧'})
    opening_accumulated_depreciation: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '期初累计折旧；单位元，CNY'})
    status_code: str | None = Field(default='draft', max_length=256, nullable=True, sa_column_kwargs={'comment': '状态；字典 fin_demo_asset_status'})

class FinDemoAssetFinanceBooks(DemoBase, table=True):
    __tablename__ = 'fin_demo_asset_book'
    __table_args__ = (
        Index('idx_fin_demo_asset_book_org_id', 'org_id'),
        UniqueConstraint('parent_id', 'line_no', name='uk_fin_demo_asset_book_parent_id_line_no'),
        {'comment': '财务演示资产：一行为一条账簿明细，不参与正式核算。'},
    )
    parent_id: UUID = Field(foreign_key='fin_demo_asset.id', ondelete='CASCADE', sa_column_kwargs={'comment': '所属演示主单'})
    line_no: int = Field(sa_column_kwargs={'comment': '行序号；从1开始'})
    finance_book_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '账簿'})
    depreciation_method_code: str = Field(default='straight_line', max_length=256, nullable=False, sa_column_kwargs={'comment': '折旧方法；字典 fin_demo_asset_depreciation_method'})
    total_number_of_depreciations: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '折旧期数'})
    frequency_of_depreciation: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '折旧频率(月)'})
    depreciation_start_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '折旧过账日'})
    value_after_depreciation: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '折旧后价值；单位元，CNY'})

class FinDemoAssetMovement(DemoBase, table=True):
    __tablename__ = 'fin_demo_asset_movement'
    __table_args__ = (
        Index('uk_fin_demo_asset_movement_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示资产变动：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    company_name: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '公司'})
    purpose_code: str = Field(default='issue', max_length=256, nullable=False, sa_column_kwargs={'comment': '用途；字典 fin_demo_asset_movement_purpose'})
    transaction_date: date = Field(nullable=False, sa_column_kwargs={'comment': '业务日期'})
    status_code: str = Field(default='draft', max_length=256, nullable=False, sa_column_kwargs={'comment': '状态；字典 fin_demo_asset_movement_status'})

class FinDemoAssetMovementAssets(DemoBase, table=True):
    __tablename__ = 'fin_demo_asset_movement_line'
    __table_args__ = (
        Index('idx_fin_demo_asset_movement_line_asset_id', 'asset_id'),
        Index('idx_fin_demo_asset_movement_line_source_location_id', 'source_location_id'),
        Index('idx_fin_demo_asset_movement_line_target_location_id', 'target_location_id'),
        Index('idx_fin_demo_asset_movement_line_org_id', 'org_id'),
        UniqueConstraint('parent_id', 'line_no', name='uk_fin_demo_asset_movement_line_parent_id_line_no'),
        {'comment': '财务演示资产变动：一行为一条资产明细明细，不参与正式核算。'},
    )
    parent_id: UUID = Field(foreign_key='fin_demo_asset_movement.id', ondelete='CASCADE', sa_column_kwargs={'comment': '所属演示主单'})
    line_no: int = Field(sa_column_kwargs={'comment': '行序号；从1开始'})
    asset_id: UUID = Field(foreign_key='fin_demo_asset.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '资产；引用本模块演示对象'})
    asset_name_snapshot: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '资产名称'})
    source_location_id: UUID | None = Field(default=None, foreign_key='fin_demo_location.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '原地点；引用本模块演示对象'})
    target_location_id: UUID | None = Field(default=None, foreign_key='fin_demo_location.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '目标地点；引用本模块演示对象'})
    from_employee_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '原员工'})
    to_employee_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '目标员工'})

class FinDemoAssetDepreciationSchedule(DemoBase, table=True):
    __tablename__ = 'fin_demo_asset_depreciation_schedule'
    __table_args__ = (
        Index('idx_fin_demo_asset_depreciation_schedule_asset_id', 'asset_id'),
        Index('uk_fin_demo_asset_depreciation_schedule_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示固定资产折旧计划：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    asset_id: UUID = Field(foreign_key='fin_demo_asset.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '资产；引用本模块演示对象'})
    company_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '公司'})
    finance_book_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '账簿'})
    depreciation_method_code: str | None = Field(default='straight_line', max_length=256, nullable=True, sa_column_kwargs={'comment': '折旧方法；字典 fin_demo_asset_depreciation_schedule_depreciation_method'})
    total_number_of_depreciations: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '折旧期数'})
    frequency_of_depreciation: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '折旧频率(月)'})
    opening_accumulated_depreciation: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '期初累计折旧；单位元，CNY'})
    value_after_depreciation: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '折旧后价值；单位元，CNY'})
    status_code: str | None = Field(default='draft', max_length=256, nullable=True, sa_column_kwargs={'comment': '状态；字典 fin_demo_asset_depreciation_schedule_status'})

class FinDemoAssetDepreciationScheduleDepreciationSchedule(DemoBase, table=True):
    __tablename__ = 'fin_demo_asset_depreciation_schedule_line'
    __table_args__ = (
        Index('idx_fin_demo_asset_depreciation_schedule_line_journal_entry_id', 'journal_entry_id'),
        Index('idx_fin_demo_asset_depreciation_schedule_line_org_id', 'org_id'),
        UniqueConstraint('parent_id', 'line_no', name='uk_fin_demo_asset_depreciation_schedule_line_parent_id_line_no'),
        {'comment': '财务演示固定资产折旧计划：一行为一条折旧计划明细，不参与正式核算。'},
    )
    parent_id: UUID = Field(foreign_key='fin_demo_asset_depreciation_schedule.id', ondelete='CASCADE', sa_column_kwargs={'comment': '所属演示主单'})
    line_no: int = Field(sa_column_kwargs={'comment': '行序号；从1开始'})
    schedule_date: date = Field(nullable=False, sa_column_kwargs={'comment': '计划日期'})
    depreciation_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '折旧金额；单位元，CNY'})
    accumulated_depreciation_amount: Decimal = Field(default=Decimal('0'), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '累计折旧；单位元，CNY'})
    journal_entry_id: UUID | None = Field(default=None, foreign_key='fin_demo_journal_entry.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '日记账；引用本模块演示对象'})

class FinDemoAssetRepair(DemoBase, table=True):
    __tablename__ = 'fin_demo_asset_repair'
    __table_args__ = (
        Index('idx_fin_demo_asset_repair_asset_id', 'asset_id'),
        Index('idx_fin_demo_asset_repair_cost_center_id', 'cost_center_id'),
        Index('uk_fin_demo_asset_repair_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null'), sqlite_where=text('deleted_at is null')),
        {'comment': '财务演示资产维修：一行为一个独立演示业务对象，不参与正式核算。'},
    )
    document_no: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '编号'})
    asset_id: UUID = Field(foreign_key='fin_demo_asset.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '资产；引用本模块演示对象'})
    asset_name_snapshot: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '资产名称'})
    company_name: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '公司'})
    failure_date: date = Field(nullable=False, sa_column_kwargs={'comment': '故障日期'})
    completion_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '完成日期'})
    downtime: str | None = Field(default=None, max_length=256, nullable=True, sa_column_kwargs={'comment': '停机时长'})
    cost_center_id: UUID | None = Field(default=None, foreign_key='fin_demo_cost_center.id', ondelete='RESTRICT', nullable=True, sa_column_kwargs={'comment': '成本中心；引用本模块演示对象'})
    status_code: str | None = Field(default='pending', max_length=256, nullable=True, sa_column_kwargs={'comment': '维修状态；字典 fin_demo_asset_repair_status'})

MODELS = {
    'costCenter': FinDemoCostCenter,
    'budget': FinDemoBudget,
    'journalEntry': FinDemoJournalEntry,
    'paymentEntry': FinDemoPaymentEntry,
    'glEntry': FinDemoGlEntry,
    'expenseClaimType': FinDemoExpenseClaimType,
    'expenseClaim': FinDemoExpenseClaim,
    'employeeAdvance': FinDemoEmployeeAdvance,
    'supplier': FinDemoSupplier,
    'materialRequest': FinDemoMaterialRequest,
    'purchaseOrder': FinDemoPurchaseOrder,
    'purchaseReceipt': FinDemoPurchaseReceipt,
    'purchaseInvoice': FinDemoPurchaseInvoice,
    'assetCategory': FinDemoAssetCategory,
    'location': FinDemoLocation,
    'asset': FinDemoAsset,
    'assetMovement': FinDemoAssetMovement,
    'assetDepreciationSchedule': FinDemoAssetDepreciationSchedule,
    'assetRepair': FinDemoAssetRepair,
}
CHILD_MODELS = {
    ('materialRequest', 'items'): FinDemoMaterialRequestItems,
    ('purchaseOrder', 'items'): FinDemoPurchaseOrderItems,
    ('purchaseReceipt', 'items'): FinDemoPurchaseReceiptItems,
    ('purchaseInvoice', 'items'): FinDemoPurchaseInvoiceItems,
    ('assetCategory', 'accounts'): FinDemoAssetCategoryAccounts,
    ('assetCategory', 'finance_books'): FinDemoAssetCategoryFinanceBooks,
    ('asset', 'finance_books'): FinDemoAssetFinanceBooks,
    ('assetMovement', 'assets'): FinDemoAssetMovementAssets,
    ('assetDepreciationSchedule', 'depreciation_schedule'): FinDemoAssetDepreciationScheduleDepreciationSchedule,
}
