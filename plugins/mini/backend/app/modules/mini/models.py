"""经营发薪名册、考勤、薪酬、项目与资金业务表；组织引用底座。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


from .model_fields import _money, _rate


class SamplePaySetting(SQLModel, table=True):
    """发薪参数：一个组织一行当前有效口径。"""

    __tablename__ = "mini_pay_setting"
    __table_args__ = (
        Index("uk_mini_pay_setting_org", "org_id", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "发薪参数：一个组织一行。日薪除数、加班倍率和个税起征点都在这里配置。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    daily_wage_mode_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "日薪口径；字典 mini_daily_wage_mode"})
    standard_days: Decimal = Field(default=Decimal("21.75"), sa_type=Numeric(8, 2), nullable=False, sa_column_kwargs={"server_default": text("21.75"), "comment": "固定日薪除数；模式为固定天数时使用"})
    overtime_multiplier: Decimal = Field(default=Decimal("2"), sa_type=Numeric(8, 2), nullable=False, sa_column_kwargs={"server_default": text("2"), "comment": "加班倍率"})
    tax_threshold: Decimal = _money("每月减除费用（元）", default="5000")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleTaxBracket(SQLModel, table=True):
    """个税税率档：累计预扣法的一档。"""

    __tablename__ = "mini_tax_bracket"
    __table_args__ = (
        Index("uk_mini_tax_bracket_org_sort", "org_id", "sort_no", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "个税税率档：一行为累计应纳税所得额的一个区间。下限不含、上限含。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    sort_no: int = Field(nullable=False, sa_column_kwargs={"comment": "排序"})
    min_amount: Decimal = _money("区间下限（元）；不含本数")
    max_amount: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), sa_column_kwargs={"comment": "区间上限（元）；含本数；空表示无上限"})
    rate: Decimal = _rate("税率（%）")
    quick_deduction: Decimal = _money("速算扣除数（元）")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleSocialPlan(SQLModel, table=True):
    """社保公积金方案：一个城市或口径一行，比例可改。"""

    __tablename__ = "mini_social_plan"
    __table_args__ = (
        Index("uk_mini_social_plan_org_name", "org_id", "plan_name", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "社保公积金方案：一行为一套缴费比例。金额按工资版本上的缴费基数乘比例计算。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    plan_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "方案名称"})
    pension_employer_rate: Decimal = _rate("养老保险企业比例（%）")
    pension_employee_rate: Decimal = _rate("养老保险个人比例（%）")
    unemployment_employer_rate: Decimal = _rate("失业保险企业比例（%）")
    unemployment_employee_rate: Decimal = _rate("失业保险个人比例（%）")
    injury_employer_rate: Decimal = _rate("工伤保险企业比例（%）")
    medical_employer_rate: Decimal = _rate("医疗保险企业比例（%）")
    medical_employee_rate: Decimal = _rate("医疗保险个人比例（%）")
    housing_employer_rate: Decimal = _rate("公积金企业比例（%）")
    housing_employee_rate: Decimal = _rate("公积金个人比例（%）")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleEmployee(SQLModel, table=True):
    """人员名册：只保存任职关系，人员姓名等身份信息复用 core.md_person。"""

    __tablename__ = "mini_employee"
    __table_args__ = (
        Index("uk_mini_employee_org_no", "org_id", "employee_no", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "人员名册：一行为本组织管理的一名人员；仅internal表示本组织内部员工，outsourced表示代管项目人员，不代表劳动关系。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    party_id: UUID = Field(foreign_key="md_person.party_id", index=True, nullable=False, sa_column_kwargs={"comment": "人员主体；姓名等身份信息引用 core.md_person"})
    personnel_type_code: str = Field(default="internal", max_length=64, nullable=False, sa_column_kwargs={"server_default": text("'internal'"), "comment": "人员关系；字典 mini_personnel_type；internal为本组织内部员工，outsourced为代招聘管理的外部人员，不确认外部劳动关系主体"})
    project_id: UUID | None = Field(default=None, foreign_key="mini_project.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "当前代管项目；引用mini_project；仅外包项目人员填写，历史薪资和项目核算保留原关联"})
    employee_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "员工编号"})
    employment_status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "在职状态；字典 mini_employment_status"})
    hire_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "入职日期；历史资料未提供时为空，不推断补造"})
    employment_end_on: date | None = Field(default=None, sa_column_kwargs={"comment": "本组织任职截止日，不含该日；组织调动时填写"})
    bank_name: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "开户行"})
    account_no_masked: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "账号脱敏显示；不保存完整账号"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleSalary(SQLModel, table=True):
    """薪资版本：一名员工一段生效期的基本工资和绩效工资。"""

    __tablename__ = "mini_salary"
    __table_args__ = (
        {"comment": "薪资版本：一行为一名员工在一段日期内的定薪。左闭右开，结束日期为空表示仍有效。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    employee_id: UUID = Field(foreign_key="mini_employee.id", index=True, nullable=False, sa_column_kwargs={"comment": "员工；引用 mini_employee"})
    social_plan_id: UUID | None = Field(default=None, foreign_key="mini_social_plan.id", index=True, sa_column_kwargs={"comment": "社保公积金方案"})
    social_base: Decimal = _money("社保公积金缴费基数（元）")
    base_amount: Decimal = _money("基本工资（元）")
    performance_amount: Decimal = _money("绩效工资（元）")
    valid_from: date = Field(nullable=False, sa_column_kwargs={"comment": "生效日期"})
    valid_to: date | None = Field(default=None, sa_column_kwargs={"comment": "失效日期；不含当天；空表示至今有效"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleAttendance(SQLModel, table=True):
    """月度考勤：一名员工一个月份一行。"""

    __tablename__ = "mini_attendance"
    __table_args__ = (
        Index(
            "uk_mini_attendance_employee_month",
            "org_id",
            "employee_id",
            "period_month",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        {"comment": "月度考勤：一行为一名员工某月的应出勤、实出勤和加班天数。天数允许半天。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    employee_id: UUID = Field(foreign_key="mini_employee.id", index=True, nullable=False, sa_column_kwargs={"comment": "员工；引用 mini_employee"})
    period_month: date = Field(nullable=False, sa_column_kwargs={"comment": "工资月份；取该月1日"})
    expected_days: Decimal = Field(default=Decimal("0"), sa_type=Numeric(8, 2), nullable=False, sa_column_kwargs={"server_default": text("0"), "comment": "应出勤天数"})
    actual_days: Decimal = Field(default=Decimal("0"), sa_type=Numeric(8, 2), nullable=False, sa_column_kwargs={"server_default": text("0"), "comment": "实际出勤天数"})
    overtime_days: Decimal = Field(default=Decimal("0"), sa_type=Numeric(8, 2), nullable=False, sa_column_kwargs={"server_default": text("0"), "comment": "加班天数"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SamplePayroll(SQLModel, table=True):
    """工资册：一个组织一个月份一份。"""

    __tablename__ = "mini_payroll"
    __table_args__ = (
        Index(
            "uk_mini_payroll_org_month",
            "org_id",
            "period_month",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        {"comment": "工资册：一行为一个组织某月的一次薪酬核算。封账后不能重算。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    period_month: date = Field(nullable=False, sa_column_kwargs={"comment": "工资月份；取该月1日"})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "状态；字典 mini_payroll_status"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SamplePayslip(SQLModel, table=True):
    """工资单：一名员工在一份工资册中的核算结果。"""

    __tablename__ = "mini_payslip"
    __table_args__ = (
        Index("uk_mini_payslip_payroll_employee", "payroll_id", "employee_id", unique=True),
        {"comment": "工资单：一行为一名员工某月的应发、扣款、个税、实发和企业成本。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    payroll_id: UUID = Field(foreign_key="mini_payroll.id", index=True, nullable=False, sa_column_kwargs={"comment": "工资册"})
    employee_id: UUID = Field(foreign_key="mini_employee.id", index=True, nullable=False, sa_column_kwargs={"comment": "员工；引用 mini_employee"})
    project_id: UUID | None = Field(default=None, foreign_key="mini_project.id", index=True, sa_column_kwargs={"comment": "本月投入项目；企业应发成本按它归集"})
    task_name: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "本月任务或项目名称；未选项目时保留手工备注"})
    base_amount: Decimal = _money("基本工资（元）")
    performance_amount: Decimal = _money("绩效工资（元）")
    bonus_amount: Decimal = _money("奖金（元）")
    overtime_amount: Decimal = _money("加班费（元）")
    software_amount: Decimal = _money("软件报销（元）")
    travel_amount: Decimal = _money("出差补贴（元）")
    other_amount: Decimal = _money("其他补贴（元）")
    adjust_amount: Decimal = _money("补扣（元）")
    absence_amount: Decimal = _money("请假扣款（元）；请假天数=应出勤-实出勤，日薪=基本工资/固定日薪除数，默认21.75")
    gross_amount: Decimal = _money("应发工资（元）")
    contribution_reason: str | None = Field(default=None, max_length=200, sa_column_kwargs={"comment": "手工调整社保公积金原因，空表示自动计算，敏感：内部"})
    tax_amount: Decimal = _money("个税（元）")
    pension_employee_amount: Decimal = _money("个人养老保险（元）")
    unemployment_employee_amount: Decimal = _money("个人失业保险（元）")
    medical_employee_amount: Decimal = _money("个人医疗保险（元）")
    housing_employee_amount: Decimal = _money("个人公积金（元）")
    other_deduction_amount: Decimal = _money("其他代扣（元）")
    net_amount: Decimal = _money("实发工资（元）")
    pension_employer_amount: Decimal = _money("企业养老保险（元）")
    unemployment_employer_amount: Decimal = _money("企业失业保险（元）")
    injury_employer_amount: Decimal = _money("企业工伤保险（元）")
    medical_employer_amount: Decimal = _money("企业医疗保险（元）")
    housing_employer_amount: Decimal = _money("企业公积金（元）")
    employer_cost_amount: Decimal = _money("企业应发成本（元）")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleFlexField(SQLModel, table=True):
    """自定义字段定义：一个表单页面的一个登记项。"""

    __tablename__ = "mini_flex_field"
    __table_args__ = (
        Index("uk_mini_flex_field_form_field", "form_key", "field_key", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "自定义字段定义：一行为内部员工、外包项目人员或项目页面上的一个扩展项。值保存在对应记录的 flex_form，不参与核算。"},
    )

    id: UUID = id_field()
    form_key: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "表单标识；employee_internal、employee_outsourced 或 project"})
    field_key: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "字段标识；创建后不可修改，写入 flex_form 的键"})
    field_name: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "字段名称"})
    value_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "值类型；字典 mini_flex_value_type"})
    is_required: bool = bool_field("是否必填", default=False)
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"server_default": text("0"), "comment": "显示顺序"})
    is_active: bool = bool_field("是否启用", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleProject(SQLModel, table=True):
    """项目：一个组织下一笔经营项目。"""

    __tablename__ = "mini_project"
    __table_args__ = (
        Index("uk_mini_project_org_name", "org_id", "project_name", unique=True, postgresql_where=text("deleted_at is null")),
        Index("uk_mini_project_org_id_project_no", "org_id", "project_no", unique=True),
        CheckConstraint("planned_end_date >= planned_start_date", name="planned_date_order"),
        CheckConstraint("actual_end_date >= actual_start_date", name="actual_date_order"),
        {"comment": "项目：一行为一个客户项目。管道金额是尚未确认的潜在金额，不计入应收。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    project_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "项目名称"})
    project_no: str = Field(max_length=18, nullable=False, sa_column_kwargs={
        "server_default": text("('P-'::text || upper(\"right\"(replace((uuidv7())::text, '-'::text, ''::text), 16)))"),
        "comment": "项目编号；数据库自动生成，组织内唯一，归档后保留"})
    manager_employee_id: UUID | None = Field(default=None, foreign_key="mini_employee.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "项目负责人；引用 mini_employee.id，必须为同组织项目成员；敏感：个人"})
    phase_name: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "当前项目阶段名称；内部"})
    priority_code: str = Field(default="normal", max_length=64, nullable=False, sa_column_kwargs={
        "server_default": text("'normal'"), "comment": "项目优先级；字典 mini_project_task_priority，与任务共用优先级"})
    description: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "项目描述富文本；敏感：内部自由文本，不默认提供给 AI"})
    goal: str | None = Field(default=None, max_length=2000, sa_column_kwargs={"comment": "项目目标和预期交付成果；敏感：内部自由文本，不默认提供给 AI"})
    planned_start_date: date | None = Field(default=None, sa_column_kwargs={"comment": "项目计划开始日期"})
    planned_end_date: date | None = Field(default=None, sa_column_kwargs={"comment": "项目计划结束日期，含当日"})
    actual_start_date: date | None = Field(default=None, sa_column_kwargs={"comment": "项目实际开始日期"})
    actual_end_date: date | None = Field(default=None, sa_column_kwargs={"comment": "项目实际完成日期，含当日"})
    customer_name: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "客户名称"})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "状态；字典 mini_project_status"})
    pipeline_amount: Decimal = _money("管道金额（元）；尚未确认收入")
    remark: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "项目备注；保留来源台账说明及待确认事项，敏感：内部"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectEmployee(SQLModel, table=True):
    """项目成员：一个项目与一名人员名册成员的有效关系。"""

    __tablename__ = "mini_project_employee"
    knowledge_role_key: str | None = Field(default=None, max_length=16, sa_column_kwargs={
        "comment": "项目知识权限 owner 管理、member 贡献、reader 阅读、none 无权限；空保留既有账号授权"})
    __table_args__ = (
        Index(
            "uk_mini_project_employee_project_id_employee_id",
            "project_id",
            "employee_id",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        {"comment": "项目成员：一行为一个项目的一名成员；员工在任务页只能看到自己所属的项目。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    project_id: UUID = Field(
        foreign_key="mini_project.id",
        nullable=False,
        ondelete="RESTRICT",
        sa_column_kwargs={"comment": "所属项目；引用 mini_project.id；组织与项目一致"},
    )
    employee_id: UUID = Field(
        foreign_key="mini_employee.id",
        nullable=False,
        ondelete="RESTRICT",
        index=True,
        sa_column_kwargs={"comment": "项目成员；引用 mini_employee.id；须与项目同属一个组织；敏感：个人"},
    )
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectMaterial(SQLModel, table=True):
    __tablename__ = "mini_project_material"
    __table_args__ = (
        Index("uk_mini_project_material_project_id_title", "project_id", "title", unique=True,
              postgresql_where=text("deleted_at is null")),
        {"comment": "项目资料：一行为同一项目内一份可持续上传新版本的资料。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    project_id: UUID = Field(foreign_key="mini_project.id", nullable=False, ondelete="RESTRICT",
                             sa_column_kwargs={"comment": "所属项目；引用同组织 mini_project.id"})
    title: str = Field(max_length=255, sa_column_kwargs={"comment": "项目内唯一标题；敏感：内部自由文本"})
    kind_code: str = Field(max_length=64, sa_column_kwargs={"comment": "资料分类；字典 mini_material_kind"})
    is_shared: bool = bool_field("是否允许项目成员读取全部版本；合同禁止共享", default=False)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")


class MaterialVersion(SQLModel, table=True):
    __tablename__ = "mini_material_version"
    __table_args__ = (
        Index("uk_mini_material_version_material_id_version_no", "material_id", "version_no", unique=True),
        CheckConstraint("version_no > 0", name="positive_version"),
        {"comment": "项目资料版本：一行为一次上传，原件通过文件服务按本版本主键绑定，历史版本不覆盖。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    material_id: UUID = Field(foreign_key="mini_project_material.id", ondelete="RESTRICT",
                              sa_column_kwargs={"comment": "所属资料；引用同组织 mini_project_material.id"})
    version_no: int = Field(sa_column_kwargs={"comment": "资料版本号，从 1 开始递增"})
    change_note: str | None = Field(default=None, max_length=500,
        sa_column_kwargs={"comment": "本版本变更说明；敏感：内部自由文本"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectRequirement(SQLModel, table=True):
    __tablename__ = "mini_project_requirement"
    __table_args__ = (
        Index("uk_mini_project_requirement_project_id_requirement_no", "project_id", "requirement_no", unique=True),
        Index("idx_mini_project_requirement_draft_source_id", "draft_source_id"),
        Index("idx_mini_project_requirement_knowledge_version_id", "knowledge_version_id"),
        CheckConstraint("knowledge_version_id IS NULL OR source_version_id IS NULL", name="single_source"),
        Index("idx_mini_project_requirement_source_version_id", "source_version_id"),
        Index("idx_mini_project_requirement_milestone_id", "milestone_id"),
        {"comment": "项目需求：一行为一条可追溯到资料版本的项目交付要求。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    project_id: UUID = Field(foreign_key="mini_project.id", nullable=False, ondelete="RESTRICT",
                             sa_column_kwargs={"comment": "所属项目；引用同组织 mini_project.id"})
    requirement_no: str = Field(max_length=32, sa_column_kwargs={"comment": "项目内唯一需求编号，删除后不复用"})
    title: str = Field(max_length=200, sa_column_kwargs={"comment": "需求标题；敏感：内部自由文本"})
    description: str | None = Field(default=None, max_length=5000, sa_column_kwargs={"comment": "需求范围；敏感：内部自由文本"})
    acceptance_criteria: str | None = Field(default=None, max_length=2000,
        sa_column_kwargs={"comment": "需求验收标准；空表示待补充；敏感：内部自由文本"})
    draft_source_id: UUID | None = Field(default=None, foreign_key="mini_project_draft_source.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "待复核的草案来源，引用同项目 mini_project_draft_source.id，确认正式来源后清空"})
    knowledge_version_id: UUID | None = Field(default=None, foreign_key="kb_document_version.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "需求所依据的项目知识库正式版本，引用同组织 kb_document_version.id，与项目附件来源互斥"})
    source_version_id: UUID | None = Field(default=None, foreign_key="mini_material_version.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "项目附件来源版本；引用同项目 mini_material_version.id；两种来源均空表示手工录入"})
    source_location: str | None = Field(default=None, max_length=200,
        sa_column_kwargs={"comment": "版本内的页码、章节、工作表或行号；敏感：随原件授权"})
    milestone_id: UUID | None = Field(default=None, foreign_key="mini_project_milestone.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "验收节点；引用同项目 mini_project_milestone.id；不代表已验收"})
    is_shared: bool = bool_field("是否将需求正文和验收标准分享给项目成员；不授予原件权限", default=False)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")


class RequirementTask(SQLModel, table=True):
    __tablename__ = "mini_requirement_task"
    __table_args__ = (
        Index("uk_mini_requirement_task_requirement_id_task_id", "requirement_id", "task_id", unique=True,
              postgresql_where=text("valid_to is null")),
        Index("idx_mini_requirement_task_task_id", "task_id"),
        CheckConstraint("valid_to > valid_from", name="valid_period"),
        {"comment": "需求任务关联：一行为同项目内一条需求与最末级任务的一段有效关系。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    requirement_id: UUID = Field(foreign_key="mini_project_requirement.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "需求；引用同组织 mini_project_requirement.id"})
    task_id: UUID = Field(foreign_key="mini_project_task.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "最末级任务；引用同项目 mini_project_task.id"})
    valid_from: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "关联生效时间，含该时刻"})
    valid_to: datetime | None = Field(default=None, sa_type=DateTime(timezone=True),
        sa_column_kwargs={"comment": "关联结束时间，不含该时刻；空为持续有效"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectPlanDraft(SQLModel, table=True):
    __tablename__ = "mini_project_plan_draft"
    __table_args__ = (
        Index("idx_mini_project_plan_draft_org_id_created_by", "org_id", "created_by",
              postgresql_where=text("deleted_at is null")),
        Index("uk_mini_project_plan_draft_created_by_request_no", "created_by", "request_no", unique=True,
              postgresql_where=text("request_no is not null")),
        CheckConstraint("revision > 0", name="positive_revision"),
        {"comment": "项目计划草案：一行为创建人私有的新项目计划，确认后保留当次定义与生成的项目。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    project_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "拟建项目名称；敏感：内部"})
    request_no: str | None = Field(default=None, max_length=40,
        sa_column_kwargs={"comment": "外部创建请求编号，创建人内唯一，放弃后不复用；敏感：内部，禁止填个人或合同信息"})
    project_id: UUID | None = Field(default=None, foreign_key="mini_project.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "确认生成的同组织项目，引用 mini_project.id；空表示尚未生效"})
    revision: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": "计划内容版本，从 1 开始，每次编辑递增"})
    plan_config: dict[str, Any] = Field(sa_type=JSONB, nullable=False, sa_column_kwargs={
        "comment": "新项目计划定义 v1，含项目参数、需求、任务、节点和待确认项，仅用草案内临时编号，不含业务主键；敏感：内部自由文本，禁止默认发送给模型"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectDraftMember(SQLModel, table=True):
    __tablename__ = "mini_project_draft_member"
    __table_args__ = (
        Index("uk_mini_project_draft_member_draft_id_member_no", "draft_id", "member_no",
              unique=True, postgresql_where=text("valid_to is null")),
        CheckConstraint("valid_to > valid_from", name="valid_range"),
        {"comment": "项目草案成员：一行为一个草案内临时成员编号与同组织员工的一段有效绑定。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    draft_id: UUID = Field(foreign_key="mini_project_plan_draft.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "所属草案，引用同组织 mini_project_plan_draft.id"})
    member_no: str = Field(max_length=40, sa_column_kwargs={"comment": "草案内临时成员编号；敏感：内部"})
    employee_id: UUID = Field(foreign_key="mini_employee.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "拟加入项目的员工，引用同组织 mini_employee.id；敏感：个人"})
    valid_from: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "绑定生效时间，含"})
    valid_to: datetime | None = Field(default=None, sa_type=DateTime(timezone=True),
        sa_column_kwargs={"comment": "绑定失效时间，不含，空表示仍有效"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectTemplate(SQLModel, table=True):
    __tablename__ = "mini_project_template"
    __table_args__ = (
        Index("uk_mini_project_template_org_id_template_name", "org_id", "template_name", unique=True,
              postgresql_where=text("deleted_at is null")),
        {"comment": "项目模板：一行为组织内一份可复用的独立计划定义，实例化时生成新的任务及关联。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    template_name: str = Field(max_length=128, nullable=False,
        sa_column_kwargs={"comment": "模板名称；组织内唯一；敏感：内部自由文本"})
    is_active: bool = bool_field("是否可用于新建项目；停用不影响已创建项目", default=True)
    plan_config: dict[str, Any] = Field(sa_type=JSONB, nullable=False, sa_column_kwargs={
        "comment": "计划定义 v1；tasks 为 WBS 编号、标题、优先级、预计工时及相对排期和前置编号，milestones 为节点、验收标准、偏移天数和任务编号；仅模板内编号，无业务记录 ID；敏感：内部自由文本，不提供给 AI"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectTask(SQLModel, table=True):
    """项目任务：项目内一个可独立分配和跟踪的工作项。"""

    __tablename__ = "mini_project_task"
    __table_args__ = (
        Index("idx_mini_project_task_org_id_project_id", "org_id", "project_id"),
        Index("idx_mini_project_task_parent_task_id", "parent_task_id"),
        CheckConstraint("progress_rate BETWEEN 0 AND 100", name="progress_range"),
        CheckConstraint("parent_task_id <> id", name="distinct_parent"),
        CheckConstraint("estimated_hours >= 0 AND actual_hours >= 0", name="hours_nonnegative"),
        CheckConstraint("planned_end_at >= planned_start_at", name="planned_time_order"),
        {"comment": "项目任务：一行为一个项目内的工作项；工时为人工登记的累计小时，不参与工资或成本核算。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    project_id: UUID = Field(foreign_key="mini_project.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "所属项目；引用 mini_project.id；归属组织须与项目一致"})
    parent_task_id: UUID | None = Field(default=None, foreign_key="mini_project_task.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "上级任务；引用同组织同项目 mini_project_task.id；空为顶层；内部"})
    sort_order: int = Field(default=2147483647, nullable=False, sa_column_kwargs={
        "server_default": text("2147483647"), "comment": "同级显示顺序；升序，同值按任务主键排序；内部"})
    task_name: str = Field(max_length=200, nullable=False, sa_column_kwargs={"comment": "任务名称；敏感：内部自由文本，不默认提供给 AI"})
    description: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "任务说明与验收要求；敏感：内部自由文本，不默认提供给 AI"})
    status_code: str = Field(default="todo", max_length=64, nullable=False, sa_column_kwargs={"comment": "任务状态；字典 mini_project_task_status"})
    priority_code: str = Field(default="normal", max_length=64, nullable=False, sa_column_kwargs={"comment": "优先级；字典 mini_project_task_priority"})
    assignee_employee_id: UUID | None = Field(default=None, foreign_key="mini_employee.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "负责人；引用 mini_employee.id；须为该项目成员，且为项目所属组织的在职人员；敏感：个人"})
    planned_start_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "计划开始时间；带时区"})
    planned_end_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "计划完成时间；不得早于计划开始时间；带时区"})
    estimated_hours: Decimal = Field(default=Decimal("0"), sa_type=Numeric(10, 2), nullable=False, sa_column_kwargs={"server_default": text("0"), "comment": "预计工时；小时，非负，精确到 0.01 小时"})
    progress_rate: int = Field(default=0, nullable=False, sa_column_kwargs={"server_default": text("0"), "comment": "任务执行进度；整数百分比 0 至 100，已完成按 100 计算，父任务按末级汇总"})
    actual_hours: Decimal = Field(default=Decimal("0"), sa_type=Numeric(10, 2), nullable=False, sa_column_kwargs={"server_default": text("0"), "comment": "实际累计工时；小时，人工登记或本人确认日报后累加，非负，不自动计薪"})
    completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "实际完成时间；进入已完成状态时记录，重新打开时清空；带时区"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectMilestone(SQLModel, table=True):
    __tablename__ = "mini_project_milestone"
    __table_args__ = (
        Index("idx_mini_project_milestone_project_id_due_date", "project_id", "due_date"),
        Index("uk_mini_project_milestone_project_id_title", "project_id", "title",
              unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "项目里程碑：一行为项目的一个计划交付及验收节点。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    project_id: UUID = Field(foreign_key="mini_project.id", ondelete="RESTRICT",
                             sa_column_kwargs={"comment": "所属项目；引用 mini_project.id，与项目同组织"})
    title: str = Field(max_length=128, sa_column_kwargs={"comment": "里程碑名称；内部自由文本，不默认提供给 AI"})
    due_date: date = Field(sa_column_kwargs={"comment": "计划完成日期，含当日，按北京时间判断延期"})
    acceptance_criteria: str = Field(max_length=2000, sa_column_kwargs={"comment": "验收标准；内部自由文本，不默认提供给 AI"})
    status_code: str = Field(default="active", max_length=64, sa_column_kwargs={
        "comment": "里程碑状态；字典 mini_milestone_status", "server_default": text("'active'")})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True),
                                         sa_column_kwargs={"comment": "本次提交验收时间；退回后清空"})
    submitted_by: UUID | None = audit_user_field("提交验收人；引用 sys_user.id", ondelete="RESTRICT")
    reviewed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True),
                                        sa_column_kwargs={"comment": "最近一次验收通过或退回时间"})
    reviewed_by: UUID | None = audit_user_field("最近一次验收人；引用 sys_user.id", ondelete="RESTRICT")
    review_note: str | None = Field(default=None, max_length=1000, sa_column_kwargs={
        "comment": "最近一次验收意见；内部自由文本，不默认提供给 AI"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class MilestoneTask(SQLModel, table=True):
    __tablename__ = "mini_milestone_task"
    __table_args__ = (
        Index("uk_mini_milestone_task_milestone_id_task_id", "milestone_id", "task_id", unique=True,
              postgresql_where=text("valid_to is null")),
        Index("idx_mini_milestone_task_task_id", "task_id"),
        CheckConstraint("valid_to > valid_from", name="valid_period"),
        {"comment": "里程碑任务关联：一行为同一项目内一项任务与里程碑的一段有效关系。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    milestone_id: UUID = Field(foreign_key="mini_project_milestone.id", ondelete="RESTRICT",
                               sa_column_kwargs={"comment": "所属里程碑；引用 mini_project_milestone.id"})
    task_id: UUID = Field(foreign_key="mini_project_task.id", ondelete="RESTRICT",
                          sa_column_kwargs={"comment": "关联任务；引用 mini_project_task.id，须与里程碑同项目同组织"})
    valid_from: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "关联生效时间，含该时刻"})
    valid_to: datetime | None = Field(default=None, sa_type=DateTime(timezone=True),
                                     sa_column_kwargs={"comment": "解除关联时间，不含该时刻；空表示持续有效"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class TaskDependency(SQLModel, table=True):
    __tablename__ = "mini_task_dependency"
    __table_args__ = (
        Index("uk_mini_task_dependency_task_id_predecessor_task_id", "task_id", "predecessor_task_id",
              unique=True, postgresql_where=text("valid_to is null")),
        Index("idx_mini_task_dependency_predecessor_task_id", "predecessor_task_id"),
        CheckConstraint("task_id <> predecessor_task_id", name="different_tasks"),
        CheckConstraint("valid_to > valid_from", name="valid_period"),
        {"comment": "任务依赖：一行为同项目两个最末级任务之间一段完成后开始的依赖关系。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    task_id: UUID = Field(foreign_key="mini_project_task.id", ondelete="RESTRICT",
                          sa_column_kwargs={"comment": "后置任务；引用本组织 mini_project_task.id"})
    predecessor_task_id: UUID = Field(foreign_key="mini_project_task.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "须先完成的前置任务；引用本组织同项目 mini_project_task.id"})
    valid_from: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "建立时间，含该时刻"})
    valid_to: datetime | None = Field(default=None, sa_type=DateTime(timezone=True),
        sa_column_kwargs={"comment": "解除时间，不含该时刻；空为持续有效"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectSubtask(SQLModel, table=True):
    __tablename__ = "mini_project_subtask"
    __table_args__ = (
        Index("idx_mini_project_subtask_task_id", "task_id"),
        {"comment": "项目子任务：一行为父任务中的一项检查内容，不独立计算工时。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    task_id: UUID = Field(foreign_key="mini_project_task.id", ondelete="RESTRICT",
                          sa_column_kwargs={"comment": "父任务；引用 mini_project_task.id，与任务同组织"})
    title: str = Field(max_length=200, sa_column_kwargs={"comment": "子任务标题；敏感：内部自由文本，不默认提供给 AI"})
    is_done: bool = bool_field("是否已完成该子任务")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectTaskActivity(SQLModel, table=True):
    __tablename__ = "mini_project_task_activity"
    __table_args__ = (
        Index("uk_mini_project_task_activity_report_id_task_id", "report_id", "task_id", unique=True,
              postgresql_where=text("report_id IS NOT NULL")),
        Index("idx_mini_project_task_activity_task_id_id", "task_id", "id"),
        {"comment": "任务协作流水：一行为一条成员评论或任务变更事件，只追加。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    task_id: UUID = Field(foreign_key="mini_project_task.id", ondelete="RESTRICT",
                          sa_column_kwargs={"comment": "所属任务；引用 mini_project_task.id，与任务同组织"})
    report_id: UUID | None = Field(default=None, foreign_key="mini_daily_report.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "来源日报；引用 mini_daily_report.id，每份日报对同一任务只同步一次，非日报事件为空"})
    reported_hours: Decimal | None = Field(default=None, sa_type=Numeric(10, 2),
        sa_column_kwargs={"comment": "本次日报确认新增的工时；单位小时，非日报事件为空"})
    event_key: str = Field(max_length=40, sa_column_kwargs={"comment": "任务协作事件的稳定程序标识"})
    content: str = Field(max_length=2000, sa_column_kwargs={"comment": "评论正文或变更说明；敏感：内部自由文本，不默认提供给 AI"})
    actor_name_snapshot: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={
        "comment": "创建人 created_by 在事件发生时的显示名快照；敏感：个人信息，不默认提供给 AI"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("事件创建人；引用 sys_user.id", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectTaskTag(SQLModel, table=True):
    __tablename__ = "mini_project_task_tag"
    __table_args__ = (
        Index("uk_mini_project_task_tag_task_id_tag_name", "task_id", "tag_name", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "任务标签：一行为一个任务上的一个标签；同任务有效标签名唯一。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    task_id: UUID = Field(foreign_key="mini_project_task.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "所属任务；引用 mini_project_task.id；组织与任务一致"})
    tag_name: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "标签名称；去除首尾空白；敏感：内部自由文本，不默认提供给 AI"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectTaskParticipant(SQLModel, table=True):
    """任务参与者：一个任务与一个人员名册成员的有效参与关系。"""

    __tablename__ = "mini_project_task_participant"
    __table_args__ = (
        Index("uk_mini_project_task_participant_task_id_employee_id", "task_id", "employee_id", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "任务参与者：一行为一个任务的一名参与人员；与任务同组织，负责人可同时参与。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    task_id: UUID = Field(foreign_key="mini_project_task.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "所属任务；引用 mini_project_task.id；组织与任务一致"})
    employee_id: UUID = Field(foreign_key="mini_employee.id", nullable=False, ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "参与者；引用 mini_employee.id；选择任务所属组织的人员名册成员；敏感：个人"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class DailyReport(SQLModel, table=True):
    """员工日报：一名员工一天一份直接汇报；任务关联由分析写入关系表。"""

    __tablename__ = "mini_daily_report"
    __table_args__ = (
        Index("uk_mini_daily_report_employee_id_report_date", "employee_id", "report_date", unique=True, postgresql_where=text("deleted_at is null")),
        Index("idx_mini_daily_report_org_id_report_date", "org_id", "report_date"),
        Index("idx_mini_daily_report_user_id_report_date", "user_id", "report_date"),
        CheckConstraint("task_id IS NULL OR project_id IS NOT NULL", name="task_requires_project"),
        {"comment": "员工日报：一行为一名员工某日的工作汇报；每天一份。保存时先做 AI 评审，本人确认后才提交；不自动改任务状态，也不累计工时。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    employee_id: UUID = Field(foreign_key="mini_employee.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "汇报员工；引用 mini_employee.id；由当前账号有效绑定确定；敏感：个人"})
    user_id: UUID = Field(foreign_key="sys_user.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "汇报租户用户；引用 sys_user.id；仅该账号且当前绑定同一员工时可修改；敏感：个人"})
    report_date: date = Field(nullable=False, sa_column_kwargs={"comment": "日报所属日期；按本地业务日期填写，不允许未来日期"})
    status_code: str = Field(default="draft", max_length=64, nullable=False, sa_column_kwargs={"server_default": text("'submitted'"), "comment": "状态；字典 mini_daily_report_status。升级前已有日报视为已提交；新保存为草稿，确认后变为已提交"})
    project_id: UUID | None = Field(default=None, foreign_key="mini_project.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "关联项目；引用 mini_project.id；可空，须是本人负责任务或参与任务所在的项目"})
    task_id: UUID | None = Field(default=None, foreign_key="mini_project_task.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "关联任务；引用 mini_project_task.id；可空，须属于关联项目且本人为负责人或参与者"})
    work_content: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "今日工作内容；必填；敏感：内部自由文本，不默认提供给 AI"})
    next_plan: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "明日工作计划；敏感：内部自由文本，不默认提供给 AI"})
    blockers: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "问题阻碍与需协调事项；敏感：内部自由文本，不默认提供给 AI"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class DailyReportReview(SQLModel, table=True):
    """日报 AI 评审：针对当时正文的一次意见，正文变化后不能用来确认提交。"""

    __tablename__ = "mini_daily_report_review"
    __table_args__ = (
        Index("idx_mini_daily_report_review_report_id", "report_id"),
        {"comment": "日报 AI 评审：一行为某次日报正文的评审意见；只供本人阅读后确认，不回写任务。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    report_id: UUID = Field(foreign_key="mini_daily_report.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "所属日报；引用 mini_daily_report.id；组织与日报一致"})
    content_hash: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "被评审正文的 SHA256；日期、项目、任务和三段正文任一变化即失效"})
    review_text: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "给汇报人阅读的评审意见；敏感：内部自由文本，不默认提供给 AI"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class DailyReportTask(SQLModel, table=True):
    """日报与任务的分析关联：一份日报可对应多条任务，一条任务也可出现在多份日报中。"""

    __tablename__ = "mini_daily_report_task"
    __table_args__ = (
        Index("uk_mini_daily_report_task_report_id_task_id", "report_id", "task_id", unique=True, postgresql_where=text("deleted_at is null")),
        Index("idx_mini_daily_report_task_task_id", "task_id"),
        {"comment": "日报任务关联：一行为某份日报分析后关联或判定未报告的一条任务；重新分析后替换。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    report_id: UUID = Field(foreign_key="mini_daily_report.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "所属日报；引用 mini_daily_report.id；组织与日报一致"})
    task_id: UUID = Field(foreign_key="mini_project_task.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "关联任务；引用 mini_project_task.id；须是汇报人负责任务或参与任务"})
    relation_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "关联方式；字典 mini_daily_report_task_relation。linked 表示正文已写到，unreported 表示未开始或进行中但未写到"})
    is_work: bool = bool_field("是否在今日工作中提及；不表示已完成，历史未分类记录为否")
    is_plan: bool = bool_field("是否在明日计划中提及；不计为实际执行，历史未分类记录为否")
    is_blocker: bool = bool_field("是否在问题阻碍中提及；不自动修改任务状态，历史未分类记录为否")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectProgressBrief(SQLModel, table=True):
    """项目进展归纳：一次可重建的回答，不是任务进度事实。"""

    __tablename__ = "mini_project_progress_brief"
    __table_args__ = (
        Index("idx_mini_project_progress_brief_project_id_generated_at", "project_id", "generated_at"),
        Index("uk_mini_project_progress_brief_project_id_period_start", "project_id", "period_start", unique=True,
              postgresql_where=text("finalized_at is not null and deleted_at is null")),
        CheckConstraint("finalized_at is null or (is_weekly is true and period_start is not null and period_end is not null)",
                        name="final_week"),
        {"comment": "项目进展归纳：一行为一次分析或周报，按项目及周一起始日期唯一确定正式周报。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    project_id: UUID = Field(foreign_key="mini_project.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "所属项目；引用 mini_project.id；组织与项目一致"})
    is_weekly: bool | None = Field(default=None, sa_column_kwargs={"comment": "是否为周报；未登记周期的早期记录为空"})
    period_start: date | None = Field(default=None, sa_column_kwargs={"comment": "统计开始日期（北京时间）；周报为所属周周一"})
    period_end: date | None = Field(default=None, sa_column_kwargs={"comment": "统计截止日期（北京时间，含当日）"})
    edited_text: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "人工修订的最新正文；敏感：内部自由文本，原始生成内容仍保留"})
    revision: int = Field(default=1, nullable=False, sa_column_kwargs={"server_default": text("1"), "comment": "当前编辑版本号，从1递增，防止覆盖并发修改"})
    finalized_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "创建人确认周报定稿的时间，未定稿为空"})
    question_text: str = Field(max_length=200, nullable=False, sa_column_kwargs={"comment": "提问原文；只影响归纳口径，不扩大可读取的数据；敏感：内部自由文本，不默认提供给 AI"})
    summary_text: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "给项目管理人员阅读的进展说明；敏感：内部自由文本，不默认提供给 AI"})
    generated_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "本次归纳生成时间；带时区。此后任务或日报有变化则本条过期"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectProgressSource(SQLModel, table=True):
    """项目进展依据：一条归纳引用的一个任务或一份已提交日报。"""

    __tablename__ = "mini_project_progress_source"
    __table_args__ = (
        Index("idx_mini_project_progress_source_brief_id", "brief_id"),
        CheckConstraint(
            "(task_id IS NOT NULL AND report_id IS NULL) OR (task_id IS NULL AND report_id IS NOT NULL)",
            name="one_target",
        ),
        {"comment": "项目进展依据：一行为某次归纳使用的一个任务或一份已提交日报；两者只填其一。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    task_name_snapshot: str | None = Field(default=None, max_length=200, sa_column_kwargs={"comment": "生成时关联任务名称；敏感：内部，不默认提供给 AI"})
    report_date_snapshot: date | None = Field(default=None, sa_column_kwargs={"comment": "生成时关联日报的业务日期"})
    report_tasks_snapshot: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "生成时日报涉及的本项目工作及阻碍任务名称；敏感：内部，不含日报原文"})
    brief_id: UUID = Field(foreign_key="mini_project_progress_brief.id", nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "所属进展归纳；引用 mini_project_progress_brief.id"})
    task_id: UUID | None = Field(default=None, foreign_key="mini_project_task.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "依据任务；引用 mini_project_task.id；与日报依据互斥"})
    report_id: UUID | None = Field(default=None, foreign_key="mini_daily_report.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "依据日报；引用 mini_daily_report.id；只引用已提交日报，与任务依据互斥"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class SampleContract(SQLModel, table=True):
    """合同：一个项目下的一份合同总价。"""

    __tablename__ = "mini_contract"
    __table_args__ = (
        Index("uk_mini_contract_org_no", "org_id", "contract_no", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "合同：一行为一个项目的一份合同。总价按合同币种保存，不换算。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    project_id: UUID = Field(foreign_key="mini_project.id", index=True, nullable=False, sa_column_kwargs={"comment": "项目"})
    contract_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "合同编号"})
    currency_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "币种；字典 mini_currency"})
    total_amount: Decimal = _money("合同总价；币种见 currency_code")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleReceiptPlan(SQLModel, table=True):
    """回款计划：一份合同在某月的预计收款。"""

    __tablename__ = "mini_receipt_plan"
    __table_args__ = (
        {"comment": "回款计划：一行为一份合同在某月的预计收款，金额使用合同币种。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    contract_id: UUID = Field(foreign_key="mini_contract.id", index=True, nullable=False, sa_column_kwargs={"comment": "合同"})
    plan_month: date = Field(nullable=False, sa_column_kwargs={"comment": "计划月份；取该月1日"})
    amount: Decimal = _money("计划金额；币种与合同一致")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleReceipt(SQLModel, table=True):
    """实际收款：一份合同的一笔到账。"""

    __tablename__ = "mini_receipt"
    __table_args__ = (
        {"comment": "实际收款：一笔到账。应收按合同总价减去同币种已收款计算。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    contract_id: UUID = Field(foreign_key="mini_contract.id", index=True, nullable=False, sa_column_kwargs={"comment": "合同"})
    received_on: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "到账日期；历史累计回款未提供具体日期时为空，不代表新增银行流水"})
    amount: Decimal = _money("到账金额；币种与合同一致")
    remark: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": "备注"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleProjectCost(SQLModel, table=True):
    """项目直接成本：除工资归集以外的项目支出。"""

    __tablename__ = "mini_project_cost"
    __table_args__ = (
        {"comment": "项目直接成本：一笔非工资支出，金额为人民币。人力成本从工资单的企业应发成本归集。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    project_id: UUID = Field(foreign_key="mini_project.id", index=True, nullable=False, sa_column_kwargs={"comment": "项目"})
    cost_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "费用名称"})
    amount: Decimal = _money("金额（元）")
    occurred_on: date = Field(nullable=False, sa_column_kwargs={"comment": "发生日期"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleAccount(SQLModel, table=True):
    """资金账户：银行账户或公司金库。"""

    __tablename__ = "mini_account"
    __table_args__ = (
        Index("uk_mini_account_org_name", "org_id", "account_name", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "资金账户：一行为一个银行账户或公司金库。期初余额是流水开始前的账面余额。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    account_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "账户名称"})
    account_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "账户类型；字典 mini_account_type"})
    opening_balance: Decimal = _money("期初余额（元）")
    opening_on: date = Field(nullable=False, sa_column_kwargs={"comment": "期初日期；此前的流水不计入账面余额"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleCashEntry(SQLModel, table=True):
    """资金流水：一笔收入或支出。"""

    __tablename__ = "mini_cash_entry"
    __table_args__ = (
        Index(
            "uk_mini_cash_entry_source",
            "source_type_code",
            "source_id",
            unique=True,
            postgresql_where=text("deleted_at is null and source_id is not null"),
        ),
        {"comment": "资金流水：一笔收入或支出。借款、还款和固定成本入账各只生成一笔。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    account_id: UUID = Field(foreign_key="mini_account.id", index=True, nullable=False, sa_column_kwargs={"comment": "资金账户"})
    occurred_on: date = Field(nullable=False, sa_column_kwargs={"comment": "发生日期"})
    direction_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "方向；字典 mini_cash_direction"})
    purpose: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "手工或确认导入的资金用途，空表示未指定，敏感：内部"})
    category_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "收支分类；字典 mini_cash_category"})
    amount: Decimal = _money("金额（元）")
    summary: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": "摘要"})
    project_id: UUID | None = Field(default=None, foreign_key="mini_project.id", index=True, sa_column_kwargs={"comment": "关联项目；只作备注，不冲减合同应收"})
    source_type_code: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "来源类型；字典 mini_cash_source；手工流水为空"})
    source_id: UUID | None = Field(default=None, sa_column_kwargs={"comment": "来源单据UUID；按mini_cash_source指向借款、还款或固定成本入账，属多态引用无法声明统一外键"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectSettlement(SQLModel, table=True):
    __tablename__ = "mini_project_settlement"
    __table_args__ = (
        CheckConstraint("(receipt_id IS NULL) <> (cost_id IS NULL)", name="one_record"),
        Index("uk_mini_project_settlement_cash_entry_id", "cash_entry_id", unique=True,
              postgresql_where=text("deleted_at is null")),
        Index("uk_mini_project_settlement_receipt_id", "receipt_id", unique=True,
              postgresql_where=text("deleted_at is null and receipt_id is not null")),
        Index("uk_mini_project_settlement_cost_id", "cost_id", unique=True,
              postgresql_where=text("deleted_at is null and cost_id is not null")),
        {"comment": "一笔银行流水与一条实际合同回款或项目直接成本的整笔核对，撤销保留历史。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    project_id: UUID = Field(foreign_key="mini_project.id", ondelete="RESTRICT", index=True,
                             sa_column_kwargs={"comment": "所属项目，引用 mini_project.id"})
    cash_entry_id: UUID = Field(foreign_key="mini_cash_entry.id", ondelete="RESTRICT",
                                sa_column_kwargs={"comment": "已登记银行流水，引用 mini_cash_entry.id"})
    receipt_id: UUID | None = Field(default=None, foreign_key="mini_receipt.id", ondelete="RESTRICT",
                                    sa_column_kwargs={"comment": "收入关联的人民币实际回款，引用 mini_receipt.id"})
    cost_id: UUID | None = Field(default=None, foreign_key="mini_project_cost.id", ondelete="RESTRICT",
                                 sa_column_kwargs={"comment": "支出关联的直接成本，引用 mini_project_cost.id"})
    is_generated: bool = bool_field("是否由本次关联新增项目记录，撤销时同步撤回该记录")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("关联人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("撤销人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class SampleAccountBalance(SQLModel, table=True):
    """账户余额核对：月末或月中的账面余额。"""

    __tablename__ = "mini_account_balance"
    __table_args__ = (
        Index(
            "uk_mini_account_balance_day",
            "account_id",
            "balance_on",
            "balance_kind_code",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        {"comment": "账户余额核对：一行为某账户在某一天的月末或月中余额，用来和流水推算的账面余额对照。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    account_id: UUID = Field(foreign_key="mini_account.id", index=True, nullable=False, sa_column_kwargs={"comment": "资金账户"})
    balance_on: date = Field(nullable=False, sa_column_kwargs={"comment": "余额日期"})
    balance_kind_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "余额时点；字典 mini_balance_kind"})
    amount: Decimal = _money("余额（元）")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleLoan(SQLModel, table=True):
    """员工往来款：一笔员工借款或公司对员工的待付欠款。"""

    __tablename__ = "mini_loan"
    __table_args__ = (
        {"comment": "员工往来款：一行为员工欠公司或公司欠员工的一笔本金；未还金额为本金减累计偿还。公司欠员工建档不产生资金流水。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    employee_id: UUID = Field(foreign_key="mini_employee.id", index=True, nullable=False, sa_column_kwargs={"comment": "往来员工；引用 mini_employee；按欠款类型确定债权债务方向"})
    debt_type_code: str = Field(default="employee_loan", max_length=64, nullable=False, sa_column_kwargs={"server_default": text("'employee_loan'"), "comment": "欠款类型；字典 mini_debt_type；employee_loan为员工欠公司，company_payable为公司欠员工"})
    account_id: UUID | None = Field(default=None, foreign_key="mini_account.id", index=True, nullable=True, sa_column_kwargs={"comment": "员工借款的借出账户；公司欠员工登记时为空，实际支付另选付款账户"})
    amount: Decimal = _money("往来款原始本金（元）")
    borrowed_on: date = Field(nullable=False, sa_column_kwargs={"comment": "欠款发生日期；字段名兼容原借款登记"})
    remark: str | None = Field(default=None, max_length=255, sa_column_kwargs={"comment": "备注"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleLoanRepayment(SQLModel, table=True):
    """借款还款：一笔归还。"""

    __tablename__ = "mini_loan_repayment"
    __table_args__ = (
        Index("uk_mini_loan_repayment_org_id_request_key", "org_id", "request_key", unique=True, postgresql_where=text("deleted_at is null and request_key is not null")),
        {"comment": "员工往来款偿还：一行为一笔实际收付；员工还公司记收入，公司还员工记支出。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    loan_id: UUID = Field(foreign_key="mini_loan.id", index=True, nullable=False, sa_column_kwargs={"comment": "借款"})
    request_key: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "还款请求幂等标识；同一确认请求重试不重复记账；历史记录可空"})
    account_id: UUID = Field(foreign_key="mini_account.id", index=True, nullable=False, sa_column_kwargs={"comment": "实际收付账户；公司偿还员工时为付款账户，员工归还公司时为收款账户"})
    amount: Decimal = _money("还款金额（元）")
    repaid_on: date = Field(nullable=False, sa_column_kwargs={"comment": "还款日期"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleReimbursement(SQLModel, table=True):
    """费用报销：审批、实际付款与银行对账分开。"""

    __tablename__ = "mini_reimbursement"
    __table_args__ = (
        {"comment": "费用报销：一行一张报销单，审批和确认付款均不生成支出。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    employee_id: UUID = Field(foreign_key="mini_employee.id", index=True, nullable=False, sa_column_kwargs={"comment": "报销员工；引用 mini_employee"})
    account_id: UUID | None = Field(default=None, foreign_key="mini_account.id", index=True, sa_column_kwargs={"comment": "付款账户；付款时可选"})
    paid_on: date | None = Field(default=None, sa_column_kwargs={"comment": "实际付款日期，手工确认或首次银行核对时登记"})
    payment_note: str | None = Field(default=None, max_length=200, sa_column_kwargs={"comment": "付款备注，敏感：内部，仅管理端可见"})
    cash_entry_id: UUID | None = Field(default=None, foreign_key="mini_cash_entry.id", ondelete="RESTRICT", index=True,
        sa_column_kwargs={"comment": "核对的银行支出，允许同一员工多张报销单合并转账"})
    amount: Decimal = _money("报销金额（元）")
    subject: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "报销事由"})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "状态；字典 mini_reimbursement_status"})
    occurred_on: date = Field(nullable=False, sa_column_kwargs={"comment": "费用发生日期"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleFixedCost(SQLModel, table=True):
    """固定成本：按月发生的云资源、房租等费用。"""

    __tablename__ = "mini_fixed_cost"
    __table_args__ = (
        {"comment": "固定成本：一项按月支出。记入某月时生成一笔资金支出，同一个月不重复记。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    account_id: UUID = Field(foreign_key="mini_account.id", index=True, nullable=False, sa_column_kwargs={"comment": "付款账户"})
    cost_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "费用名称"})
    category_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "费用类别；字典 mini_fixed_cost_category"})
    monthly_amount: Decimal = _money("每月金额（元）")
    is_active: bool = bool_field("是否仍按月记入", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class SampleFixedCostCharge(SQLModel, table=True):
    """固定成本入账：一项固定成本在某月的一次支出。"""

    __tablename__ = "mini_fixed_cost_charge"
    __table_args__ = (
        Index(
            "uk_mini_fixed_cost_charge_month",
            "fixed_cost_id",
            "period_month",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        {"comment": "固定成本入账：一项固定成本在某月只记一次，并对应一笔资金流水。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    fixed_cost_id: UUID = Field(foreign_key="mini_fixed_cost.id", index=True, nullable=False, sa_column_kwargs={"comment": "固定成本"})
    period_month: date = Field(nullable=False, sa_column_kwargs={"comment": "入账月份；取该月1日"})
    cash_entry_id: UUID = Field(foreign_key="mini_cash_entry.id", nullable=False, sa_column_kwargs={"comment": "对应资金流水"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


from .social_models import SocialBasis, PayrollAllocation  # noqa: E402,F401


class ProjectMember(SQLModel, table=True):
    """项目协作授权独立于任务分派和财务权限。"""

    __tablename__ = "mini_project_member"
    __table_args__ = (
        Index("uk_mini_project_member_project_id_user_id", "project_id", "user_id",
              unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "项目协作成员，每个项目和租户用户只保留一条有效授权。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    project_id: UUID = Field(foreign_key="mini_project.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属经营项目"})
    user_id: UUID = Field(foreign_key="sys_user.id", index=True, ondelete="RESTRICT", sa_column_kwargs={"comment": "同组织协作账号；敏感：个人"})
    role_key: str = Field(max_length=16, sa_column_kwargs={"comment": "协作角色 owner 负责人、member 成员、reader 只读"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class ProjectDraftSource(SQLModel, table=True):
    __tablename__ = "mini_project_draft_source"
    __table_args__ = (
        Index("uk_mini_project_draft_source_draft_id_source_no", "draft_id", "source_no", unique=True),
        Index("uk_mini_project_draft_source_draft_id_content_hash", "draft_id", "content_hash", unique=True),
        Index("idx_mini_project_draft_source_file_id", "file_id"),
        Index("idx_mini_project_draft_source_knowledge_version_id", "knowledge_version_id"),
        {"comment": "项目草案原件：一行为创建人确认暂存的原件及其入库回执。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    draft_id: UUID = Field(foreign_key="mini_project_plan_draft.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "所属草案，引用同组织 mini_project_plan_draft.id"})
    source_no: str = Field(max_length=40, sa_column_kwargs={"comment": "草案内原件编号，供需求追溯"})
    kind_code: str = Field(max_length=64, sa_column_kwargs={"comment": "资料分类，字典 mini_material_kind"})
    content_hash: str = Field(max_length=64, sa_column_kwargs={"comment": "原件 SHA-256，用于幂等核对，敏感：内部"})
    file_name_snapshot: str = Field(max_length=255, sa_column_kwargs={"comment": "暂存时原始文件名，敏感：仅创建人可见"})
    file_id: UUID | None = Field(default=None, foreign_key="file_attachment.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "暂存原件，引用 file_attachment.id，归档成功后清空"})
    knowledge_base_id: UUID | None = Field(default=None, foreign_key="kb_knowledge_base.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "确认归档时的同组织目标库，引用 kb_knowledge_base.id"})
    knowledge_version_id: UUID | None = Field(default=None, foreign_key="kb_document_version.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "成功提交的版本，引用 kb_document_version.id，不代表已发布"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class BankBinding(SQLModel, table=True):
    __tablename__ = "mini_bank_binding"
    __table_args__ = (
        Index("uk_mini_bank_binding_org_id_account_hash", "org_id", "account_hash", unique=True,
              postgresql_where=text("deleted_at is null")),
        Index("uk_mini_bank_binding_account_id", "account_id", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "一行对应本组织一个银行账号与资金账户的绑定。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    account_id: UUID = Field(foreign_key="mini_account.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "同组织资金账户，引用 mini_account.id"})
    account_hash: str = Field(max_length=64, sa_column_kwargs={"comment": "组织隔离的银行账号摘要；敏感：内部"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class BankDraft(SQLModel, table=True):
    __tablename__ = "mini_bank_draft"
    __table_args__ = (
        Index("idx_mini_bank_draft_file_id", "file_id"),
        Index("idx_mini_bank_draft_knowledge_version_id", "knowledge_version_id"),
        Index("uk_mini_bank_draft_created_by_request_no", "created_by", "request_no", unique=True,
              postgresql_where=text("request_no is not null")),
        Index("idx_mini_bank_draft_org_id_created_by", "org_id", "created_by", postgresql_where=text("deleted_at is null")),
        CheckConstraint("revision > 0", name="positive_revision"),
        {"comment": "一行为一份银行明细私有导入草案，确认后保留作对账凭据。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    file_id: UUID | None = Field(default=None, foreign_key="file_attachment.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "银行原件，引用 file_attachment.id；放弃或全部重复时为空；敏感：内部"})
    knowledge_version_id: UUID | None = Field(default=None, foreign_key="kb_document_version.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "财务知识库版本，引用 kb_document_version.id；敏感：内部"})
    account_hash: str = Field(max_length=64, sa_column_kwargs={"comment": "组织隔离的本方账号摘要；敏感：内部"})
    request_no: str | None = Field(default=None, max_length=36,
        sa_column_kwargs={"comment": "客户端上传请求编号，创建人内唯一；敏感：内部"})
    account_no_masked: str = Field(max_length=16, sa_column_kwargs={"comment": "本方账号末四位；敏感：内部"})
    revision: int = Field(default=1, sa_column_kwargs={"comment": "草案修订版本，从 1 开始"})
    account_id: UUID | None = Field(default=None, foreign_key="mini_account.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "确认后绑定的同组织资金账户，引用 mini_account.id，空为草稿"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class BankLine(SQLModel, table=True):
    __tablename__ = "mini_bank_line"
    __table_args__ = (
        Index("uk_mini_bank_line_draft_id_row_no", "draft_id", "row_no", unique=True),
        Index("uk_mini_bank_line_org_id_transaction_hash", "org_id", "transaction_hash", unique=True,
              postgresql_where=text("entry_id is not null and deleted_at is null")),
        Index("idx_mini_bank_line_org_id_purpose_match_hash", "org_id", "purpose_match_hash",
              postgresql_where=text("entry_id is not null and purpose_match_hash is not null and deleted_at is null")),
        Index("uk_mini_bank_line_entry_id", "entry_id", unique=True,
              postgresql_where=text("entry_id is not null and deleted_at is null")),
        {"comment": "一行对应导入批次的一笔脱敏银行交易，登记或认领后关联唯一资金流水。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    draft_id: UUID = Field(foreign_key="mini_bank_draft.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属导入批次，引用 mini_bank_draft.id"})
    entry_id: UUID | None = Field(default=None, foreign_key="mini_cash_entry.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "同组织实际登记或匹配的资金流水，引用 mini_cash_entry.id，未处理或重复为空"})
    row_no: int = Field(sa_column_kwargs={"comment": "银行原表行号，从 1 开始"})
    occurred_at: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "银行交易时间，北京时间解析"})
    transaction_hash: str = Field(max_length=64, sa_column_kwargs={"comment": "组织、账号、时间、带符号金额与交易后余额的摘要；敏感：内部"})
    amount: Decimal = _money("交易净额（元），正收负支；敏感：内部")
    balance: Decimal = _money("该笔交易后的银行余额（元）；敏感：内部")
    counterparty_masked: str = Field(max_length=32, sa_column_kwargs={"comment": "对方名称末字与账号末四位；敏感：内部"})
    purpose: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "导入时拟登记的用途，敏感：内部"})
    voucher_no: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "银行凭证号，保留前导零；敏感：内部"})
    counterparty_bank_no: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "对方开户银行行号；敏感：内部"})
    bank_summary: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "网银摘要，屏蔽账号等敏感内容；敏感：个人"})
    bank_purpose: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "网银用途，独立于经营用途，屏蔽账号等敏感内容；敏感：个人"})
    bank_extra_masked: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "网银个性化信息，屏蔽账号等敏感内容；敏感：个人"})
    purpose_match_hash: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "同组织、方向、对方及用途提示的历史建议摘要，敏感：内部"})
    hint: str = Field(max_length=32, sa_column_kwargs={"comment": "本地规则提取的固定用途提示，不含自由文本"})
    category_code: str = Field(max_length=64, sa_column_kwargs={"comment": "拟登记收支分类，字典 mini_cash_category"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
