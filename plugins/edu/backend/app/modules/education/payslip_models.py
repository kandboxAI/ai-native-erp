"""已核算工资导入与个人工资条，敏感工资仅经专用授权接口读取。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from sqlalchemy import DateTime, Index, Numeric, text
from sqlmodel import SQLModel, Field
from app.framework.db.models import id_field, org_field, created_at_field, updated_at_field, audit_user_field, deleted_at_field, flex_form_field

class HrPayrollImport(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete='RESTRICT')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人', ondelete='RESTRICT')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()
    __tablename__ = 'hr_payroll_import'
    __table_args__ = (Index('uk_hr_payroll_import_org_id_month', 'org_id', 'month', unique=True, postgresql_where=text('deleted_at IS NULL'), sqlite_where=text('deleted_at IS NULL')), {'comment': '月度工资导入：一行为学校一个月份当前或历史的已计算工资表版本。'})
    month: date = Field(nullable=False, sa_column_kwargs={'comment': '工资月份，使用当月第一日'})
    file_name: str = Field(max_length=255, nullable=False, sa_column_kwargs={'comment': '导入文件名快照，不保存原工资文件下载地址'})
    file_digest: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '源文件SHA256摘要，用于核验重复导入'})
    status_code: str = Field(default='draft', max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 hr_payroll_import_status'})
    version_no: int = Field(default=1, nullable=False, sa_column_kwargs={'comment': '乐观并发版本'})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={'comment': '最近一次工资条发布的时间；不表示银行实际付款'})

class HrPayrollImportColumn(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete='RESTRICT')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人', ondelete='RESTRICT')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()
    __tablename__ = 'hr_payroll_import_column'
    __table_args__ = (Index('uk_hr_payroll_import_column_import_id_field_key', 'import_id', 'field_key', unique=True), {'comment': '工资表字段并集：一行为一份导入工资中保留的一个原始字段定义。'})
    import_id: UUID = Field(foreign_key='hr_payroll_import.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '月度工资导入'})
    field_key: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '依据多层表头生成的稳定字段键；重复表头保留次序'})
    field_label: str = Field(max_length=512, nullable=False, sa_column_kwargs={'comment': '原字段的完整多层表头名称'})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '字段展示次序'})

class HrPayrollSlip(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete='RESTRICT')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人', ondelete='RESTRICT')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()
    __tablename__ = 'hr_payroll_slip'
    __table_args__ = (Index('idx_hr_payroll_slip_import_id', 'import_id'), Index('idx_hr_payroll_slip_user_id', 'user_id'), {'comment': '工资条：一行为月度工资表某人员类型的一条已核算工资，不重新计算原表金额。'})
    import_id: UUID = Field(foreign_key='hr_payroll_import.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '所属月度工资导入'})
    employee_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '原表人员姓名快照；敏感个人信息'})
    personnel_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '人员类型；字典 hr_payroll_personnel_type'})
    source_sheet_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '原Excel工作表名称'})
    source_row_no: int = Field(nullable=False, sa_column_kwargs={'comment': '原Excel行号，从1开始'})
    user_id: UUID | None = Field(default=None, foreign_key='sys_user.id', ondelete='RESTRICT', sa_column_kwargs={'comment': '唯一匹配或人工确认的工资条接收账号；允许空，不自动建账号'})
    match_status_code: str = Field(default='unmatched', max_length=64, nullable=False, sa_column_kwargs={'comment': '账号匹配状态；字典 hr_payroll_match_status'})
    gross_amount: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), sa_column_kwargs={'comment': '原表应发金额快照；单位元，未提供则为空，敏感工资'})
    net_amount: Decimal = Field(sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={'comment': '导入预览选定的原表实发金额；单位元，敏感工资，不表示银行付款'})
    net_field_key: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '本条实发金额采用的原字段键'})
    sent_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={'comment': '工资条向账号发布的时间；为空表示尚未发条'})

class HrPayrollSlipValue(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete='RESTRICT')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人', ondelete='RESTRICT')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()
    __tablename__ = 'hr_payroll_slip_value'
    __table_args__ = (Index('uk_hr_payroll_slip_value_slip_id_column_id', 'slip_id', 'column_id', unique=True), {'comment': '工资原表明细值：一行为一条工资条在并集字段中的原值；敏感工资，仅专用接口使用。'})
    slip_id: UUID = Field(foreign_key='hr_payroll_slip.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '所属工资条'})
    column_id: UUID = Field(foreign_key='hr_payroll_import_column.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '原字段定义，不以JSON保存核心明细'})
    value_text: str | None = Field(default=None, max_length=4000, sa_column_kwargs={'comment': '原单元格文本或精度保留的数字；空白与零分别保存，敏感个人/工资信息'})
    value_type_key: str = Field(default='text', max_length=32, nullable=False, sa_column_kwargs={'comment': '程序类型键number/date/text，用于只读展示，不执行公式'})

class HrPayrollImportSummary(SQLModel, table=True):
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete='RESTRICT')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人', ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人', ondelete='RESTRICT')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人', ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field()
    __tablename__ = 'hr_payroll_import_summary'
    __table_args__ = (Index('idx_hr_payroll_import_summary_import_id', 'import_id'), {'comment': '工资表汇总参考：一行为原汇总sheet的一项，不与四类明细重复累计。'})
    import_id: UUID = Field(foreign_key='hr_payroll_import.id', ondelete='RESTRICT', nullable=False, sa_column_kwargs={'comment': '所属月度工资导入'})
    label: str = Field(max_length=255, nullable=False, sa_column_kwargs={'comment': '原汇总项目名称'})
    people_count: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), sa_column_kwargs={'comment': '原表人数，可空；按原表保留，不加入明细人数'})
    amount: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), sa_column_kwargs={'comment': '原表汇总金额，单位元，仅用于核对，不加入明细合计'})
    remark: str | None = Field(default=None, max_length=2000, sa_column_kwargs={'comment': '原表说明'})
