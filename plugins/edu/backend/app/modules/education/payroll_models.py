"""教师薪酬与工资核算（需求 84 后半段 / B-1）。

用户口径（2026-10-16）
---------------------
> 「薪酬标准可以建表，建立菜单进行管理，新增、修改和导入。课时单价目前按月薪除以
> 计算月份的排课数量决定。考勤扣款规则可设置（例如忘打卡 3 次内不扣款，之后每次 50 元，
> 缺勤、事假则按天或按课时扣除工资）。目前还未沟通具体需求，但你可以先根据已有数据，
> 自己设计一个初版。」

因此本模块定位是**可演示、可迭代的初版**：把口径做成**可配置**而不是写死，
后续财务室给新口径时改配置即可，不必改代码。

三张表
------
1. ``hr_payroll_salary_standard`` 薪酬标准：某教师的月薪 / 岗位津贴 / 绩效基数，带有效期
   （调薪走新增一条 + 关闭旧的有效期，不做原地覆盖，保��「当时标准」可追溯）。
2. ``hr_payroll_deduct_rule`` 考勤扣款规则：按异常类型配置扣款口径
   （免扣次数、每次固定金额 / 按天扣 / 按课时扣）。**支持免扣次数**（如「忘打卡 3 次内不扣」）。
3. ``hr_payroll_sheet`` + ``hr_payroll_sheet_item`` 工资核算单：应发 / 扣款 / 实发 + 审批状态机。

课时单价口径（用户明确）
----------------------
``课时单价 = 月薪 ÷ 计算月份的排课数量``。注意这里的「排课数量」是**当月实际上课课次**，
不是「每周固定条数」——按周固定算会随学期长度漂移。所以实现上：

1. 取该教师在核算区间内**已发布课表**的条目；
2. 用 ``substitute_recommender.occurrence_dates`` 把每周模板**展开成实际日期**
   （含单双周过滤、跨学期截断）；
3. 区间内落在**工作日**的课次求和 → ``period_count``。

考勤扣款取数
------------
- **忘打卡**：``edu_att_duty_daily.status_code='absent'`` 缺卡次数中扣除
  已批准请假覆盖的部分（请假当天的缺卡不该再罚）；
- **缺勤 / 事假**：已批准请假（``edu_teacher_leave``，B-4）按类型判定
  —— ``PAID_LEAVE_TYPES``（年假/婚假/丧假/产假/公假）不扣，
  病假 / 事假按规则里的「按天扣」或「按课时扣」。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Numeric, Text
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


class HrPayrollSalaryStandard(SQLModel, table=True):
    """教师薪酬标准：一行为某教师在某段有效期内的薪酬口径。

    调薪走「新增一条 + 关闭旧行有效期」，**不做原地覆盖** —— 工资核算单要能回溯
    「当时按什么标准算的」，覆盖会让历史工资单失去依据。
    """

    __tablename__ = "hr_payroll_salary_standard"
    __table_args__ = (
        Index("uk_hr_payroll_salary_standard_teacher_id_valid_from",
              "teacher_id", "valid_from", unique=True),
        {'comment': '教师薪酬标准：一行为某教师在一段有效期内的薪酬口径。'
                    '调薪新增一行并关闭旧行有效期，不做原地覆盖，保证工资核算单可回溯当时标准。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    teacher_id: UUID = Field(
        foreign_key="edu_teacher.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '教师；与薪酬标准一对一（按有效期多条）'},
    )
    base_salary: Decimal = Field(
        sa_type=Numeric(18, 2), nullable=False,
        sa_column_kwargs={'comment': '月薪基数；课时单价 = 本列 ÷ 当月排课课次'},
    )
    position_allowance: Decimal = Field(
        default=Decimal("0"), sa_type=Numeric(18, 2), nullable=False,
        sa_column_kwargs={'comment': '岗位津贴；每月固定发放，不参与课时单价计算'},
    )
    performance_base: Decimal = Field(
        default=Decimal("0"), sa_type=Numeric(18, 2), nullable=False,
        sa_column_kwargs={'comment': '绩效基数；本期初版不参与自动核算，由财务在核算单上手工调整'},
    )
    pay_cycle_code: str = Field(
        max_length=64, nullable=False, default="monthly",
        sa_column_kwargs={'comment': '发放周期；字典 hr_pay_cycle。一期只支持 monthly'},
    )
    valid_from: date = Field(
        nullable=False,
        sa_column_kwargs={'comment': '生效日期；左闭'},
    )
    valid_to: date | None = Field(
        default=None, nullable=True,
        sa_column_kwargs={'comment': '失效日期；左闭右开，空表示持续有效。调薪时关闭旧行用'},
    )
    is_active: bool = bool_field('是否启用；停用后不再参与核算', default=True)
    remark: str | None = Field(default=None, max_length=500, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class HrPayrollDeductRule(SQLModel, table=True):
    """考勤扣款规则：一行为一种考勤异常在某个组织下的扣款口径。

    需求原文「忘打卡 3 次内不扣款，之后每次 50 元，缺勤、事假则按天或按课时扣除工资」
    ⇒ 三要素都做成配置：**免扣次数**（``free_times``）、**扣款方式**（``deduct_mode``）、
    **扣款额度**（``deduct_amount`` 或按天/课时单价折算）。
    """

    __tablename__ = "hr_payroll_deduct_rule"
    __table_args__ = (
        Index("uk_hr_payroll_deduct_rule_org_id_exception_type_code",
              "org_id", "exception_type_code", unique=True),
        {'comment': '考勤扣款规则：一行为一种考勤异常在本组织下的扣款口径。'
                    '免扣次数按核算周期累计（周期内前 N 次不扣），deduct_mode 决定用固定金额还是按天/课时折算。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    rule_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '规则编号；组织内唯一；编码规则 KG'})
    exception_type_code: str = Field(
        max_length=64, nullable=False,
        sa_column_kwargs={'comment': '考勤异常类型；字典 hr_deduct_exception。'
                                     'absent=缺勤、forget_punch=忘打卡、late=迟到、early_leave=早退、personal_leave=事假、sick_leave=病假'},
    )
    rule_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '规则名称'})
    deduct_mode: str = Field(
        max_length=64, nullable=False,
        sa_column_kwargs={'comment': '扣款方式；字典 hr_deduct_mode。'
                                     'none=不扣款、fixed=固定金额、per_day=按天扣、per_period=按课时扣'},
    )
    deduct_amount: Decimal = Field(
        default=Decimal("0"), sa_type=Numeric(18, 2), nullable=False,
        sa_column_kwargs={'comment': '扣款额度；fixed 时为每次扣款金额，per_day 时为每天扣款金额。per_period 时忽略此列'},
    )
    free_times: int = Field(
        default=0, nullable=False,
        sa_column_kwargs={'comment': '免扣次数；核算周期内前 N 次不扣款（如「忘打卡 3 次内不扣」）。'
                                     'per_day / per_period 口径下同样生效'},
    )
    is_active: bool = bool_field('是否启用', default=True)
    remark: str | None = Field(default=None, max_length=500, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class HrPayrollSheet(SQLModel, table=True):
    """工资核算单：一行为某教师某核算期间的一次核算结果。

    状态机：``draft → calculated → submitted → approved``，另有 ``rejected`` / ``voided``。
    计算结果（应发 / 扣款 / 实发）**快照写入本表**，来源数据（薪酬标准、扣款规则、
    课表、考勤）后续变化不影响已核算的单子。
    """

    __tablename__ = "hr_payroll_sheet"
    __table_args__ = (
        Index("uk_hr_payroll_sheet_org_id_sheet_no", "org_id", "sheet_no", unique=True),
        Index("uk_hr_payroll_sheet_teacher_id_period_start",
              "teacher_id", "period_start", unique=True),
        {'comment': '工资核算单：一行为某教师某核算期间的一次核算结果。金额与计算依据全部快照，'
                    '来源数据变化不影响已核算的单子。状态机 draft→calculated→submitted→approved，'
                    '另有 rejected / voided。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    sheet_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '工资单号；组织内唯一；编码规则 GZ'})
    teacher_id: UUID = Field(
        foreign_key="edu_teacher.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '教师'},
    )
    teacher_name_snapshot: str = Field(
        max_length=128, nullable=False,
        sa_column_kwargs={'comment': '教师姓名快照；核算后教师改名不影响历史单据'},
    )
    period_start: date = Field(nullable=False, sa_column_kwargs={'comment': '核算期间起'})
    period_end: date = Field(nullable=False, sa_column_kwargs={'comment': '核算期间止'})
    period_label: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '核算期间标签，如 2026-10'})
    base_salary: Decimal = Field(
        sa_type=Numeric(18, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '月薪基数快照；来自薪酬标准'},
    )
    position_allowance: Decimal = Field(
        sa_type=Numeric(18, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '岗位津贴快照'},
    )
    performance_base: Decimal = Field(
        sa_type=Numeric(18, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '绩效基数快照；本期初版由财务手工调整'},
    )
    period_count: Decimal = Field(
        sa_type=Numeric(8, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '核算期内实际排课课次；课时单价的分母'},
    )
    period_price: Decimal = Field(
        sa_type=Numeric(18, 4), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '课时单价快照 = 月薪基数 ÷ 实际排课课次；保留 4 位'},
    )
    duty_days: Decimal = Field(
        sa_type=Numeric(8, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '核算期内应出勤天数；按工作日计'},
    )
    absent_days: Decimal = Field(
        sa_type=Numeric(8, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '缺勤天数；来自坐班汇总'},
    )
    leave_days: Decimal = Field(
        sa_type=Numeric(8, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '请假日数（不含不扣薪类型）；来自已批准教师请假'},
    )
    unpaid_leave_days: Decimal = Field(
        sa_type=Numeric(8, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '不扣薪请假日数；年假/婚假/丧假/产假/公假'},
    )
    forget_punch_times: int = Field(
        default=0, nullable=False,
        sa_column_kwargs={'comment': '忘打卡次数；用于按规则免扣'},
    )
    gross_amount: Decimal = Field(
        sa_type=Numeric(18, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '应发合计 = 月薪 + 岗位津贴 + 绩效基数 + 手工调整'},
    )
    manual_adjust_amount: Decimal = Field(
        default=Decimal("0"), sa_type=Numeric(18, 2), nullable=False,
        sa_column_kwargs={'comment': '手工调整额；绩效、加班等不在自动口径内的部分，由财务直接填'},
    )
    deduct_amount: Decimal = Field(
        sa_type=Numeric(18, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '扣款合计 = 各考勤扣款规则算出的扣款之和'},
    )
    net_amount: Decimal = Field(
        sa_type=Numeric(18, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '实发合计 = 应发 − 扣款'},
    )
    calculation_detail: dict[str, Any] = Field(
        default_factory=dict, sa_type=JSONB,
        nullable=False,
        sa_column_kwargs={'comment': '计算过程快照；结构 {"periods":..., "duty":..., "deductions":[{"rule_no","exception_type_code",'
                                     '"count","free_times","mode","unit","amount","note"}], "warnings":[...]}。'
                                     '便于财务逐项核对，也让「为什么扣这么多」可追溯'},
    )
    status_code: str = Field(
        max_length=64, nullable=False, default="draft",
        sa_column_kwargs={'comment': '状态；字典 hr_payroll_sheet_status'},
    )
    calculated_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True), nullable=True,
        sa_column_kwargs={'comment': '核算时间'},
    )
    submitted_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True), nullable=True,
        sa_column_kwargs={'comment': '提交时间'},
    )
    approved_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True), nullable=True,
        sa_column_kwargs={'comment': '审批通过时间'},
    )
    approved_by: UUID | None = Field(
        default=None, foreign_key="sys_user.id", index=True, nullable=True,
        sa_column_kwargs={'comment': '审批人'},
    )
    review_note: str | None = Field(
        default=None, max_length=500, nullable=True,
        sa_column_kwargs={'comment': '审批意见；驳回时必填'},
    )
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    # 单据类（与 edu_teacher_leave 一致）：不做软删，用 voided 状态作废
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class HrPayrollSheetItem(SQLModel, table=True):
    """工资核算扣款明细：一行为一条扣款规则在某教师核算单上的计算过程。

    单独建表而不是塞 JSON：财务要按扣款类型导出 / 对账 / 申诉，
    「为什么扣了这 50 块」必须能逐条查出来。
    """

    __tablename__ = "hr_payroll_sheet_item"
    __table_args__ = (
        Index("uk_hr_payroll_sheet_item_sheet_id_rule_id", "sheet_id", "rule_id", unique=True),
        {'comment': '工资核算扣款明细：一行为一条扣款规则在某核算单上的计算过程，'
                    '含命中次数、免扣次数、扣款方式与金额，便于财务逐项对账与申诉追溯。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    sheet_id: UUID = Field(
        foreign_key="hr_payroll_sheet.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '工资核算单'},
    )
    rule_id: UUID = Field(
        foreign_key="hr_payroll_deduct_rule.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '扣款规则'},
    )
    rule_no_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '规则编号快照'})
    rule_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '规则名称快照'})
    exception_type_code: str = Field(
        max_length=64, nullable=False,
        sa_column_kwargs={'comment': '考勤异常类型；字典 hr_deduct_exception'},
    )
    occurrence_count: Decimal = Field(
        sa_type=Numeric(8, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '本期命中次数（如忘打卡 5 次）'},
    )
    free_count: Decimal = Field(
        sa_type=Numeric(8, 2), nullable=False, default=Decimal("0"),
        sa_column_kwargs={'comment': '本期免扣次数（按规则 free_times 抵扣后的实际扣款次数）'},
    )
    deduct_mode: str = Field(
        max_length=64, nullable=False,
        sa_column_kwargs={'comment': '扣款方式；字典 hr_deduct_mode'},
    )
    unit_amount: Decimal = Field(
        default=Decimal("0"), sa_type=Numeric(18, 4), nullable=False,
        sa_column_kwargs={'comment': '单位扣款额快照；fixed=规则金额，per_day=规则日薪，per_period=课时单价'},
    )
    amount: Decimal = Field(
        default=Decimal("0"), sa_type=Numeric(18, 2), nullable=False,
        sa_column_kwargs={'comment': '本条扣款金额'},
    )
    detail: str | None = Field(default=None, max_length=500, nullable=True, sa_column_kwargs={'comment': '计算说明，如「忘打卡 5 次，免扣 3 次，扣 2 次 × 50 元」'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


__all__ = [
    "HrPayrollDeductRule",
    "HrPayrollSalaryStandard",
    "HrPayrollSheet",
    "HrPayrollSheetItem",
]
# 当前工资条模型；旧核算历史保留但不再作为办理入口。
from .payslip_models import HrPayrollImport,HrPayrollImportColumn,HrPayrollSlip,HrPayrollSlipValue,HrPayrollImportSummary
