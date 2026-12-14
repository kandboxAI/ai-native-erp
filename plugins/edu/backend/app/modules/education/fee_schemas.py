"""教育学费（L3）请求模型：学期批量出账、缴费登记、学费单/收款/欠费查询。

约定同 ``ar/schemas.py``：``*_code`` 用 ``str``（租户级字典），金额用 ``Decimal``；
本层可以出现学生、班级、专业、学期等教育维度。
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator, field_validator

from app.db.pagination import PageParams

MAX_AMOUNT = Decimal("9999999999999999.99")


# ═══════════════════════════════════════════════════════════════════════════
# 学期批量出账
# ═══════════════════════════════════════════════════════════════════════════


class TermBillItem(BaseModel):
    """一个收费项目在一批学生上的计费规则；金额由教育侧算好（阶梯价、套餐由 L3 负责）。"""

    fee_item_id: UUID
    fee_standard_id: UUID | None = None
    unit_price: Decimal = Field(ge=0, le=MAX_AMOUNT, description="单价；固定价时即为金额")
    quantity: Decimal = Field(default=Decimal("1"), gt=0)
    description: str | None = Field(default=None, max_length=255)


class PeriodBillIssue(BaseModel):
    bill_date: date = Field(description="出账日期")
    due_date: date | None = Field(default=None, description="应缴日期")
    items: list[TermBillItem] = Field(min_length=1, max_length=50, description="要计费的收费项目")
    class_ids: list[UUID] | None = Field(default=None, description="限定班级；空表示全部在籍学生")
    cohort: int | None = Field(default=None, description="限定届")
    grade_level: int | None = Field(default=None, description="限定年级")
    major_ids: list[UUID] | None = Field(default=None, description="限定专业")
    study_mode_code: str | None = Field(default=None, description="限定学习形式；字典 edu_study_mode")
    keyword: str | None = Field(default=None, max_length=128, description="按学号或姓名筛选")
    apply_prepaid: bool = Field(default=False, description="是否用预收款自动抵扣")
    dry_run: bool = Field(default=False, description="只统计将影响的学生数，不落库")

    @model_validator(mode="after")
    def _check_dates(self):
        if self.due_date is not None and self.due_date < self.bill_date:
            raise ValueError("应缴日期不能早于出账日期")
        return self


class TermBillIssue(PeriodBillIssue):
    term_id: UUID = Field(description="学期")


class MonthBillIssue(PeriodBillIssue):
    org_id: UUID
    month: date = Field(description="账单月份的第一天")

    @field_validator("month")
    @classmethod
    def first_day(cls, value):
        if value.day != 1 or value.year >= 9999:
            raise ValueError("请选择有效的账单月份")
        return value


class TermBillResult(BaseModel):
    student_count: int = 0
    charge_count: int = 0
    bill_count: int = 0
    total_amount: Decimal = Decimal("0")
    bill_ids: list[UUID] = Field(default_factory=list)
    dry_run: bool = False


# ═══════════════════════════════════════════════════════════════════════════
# 查询
# ═══════════════════════════════════════════════════════════════════════════


class StudentBillQuery(PageParams):
    only_deferred: bool = Field(default=False, description="仅核定缓缴且尚未缴清的账单，含到期未缴")
    status_code: str | None = Field(default=None, max_length=64, description="字典 ar_bill_status")
    status_codes: str | None = Field(default=None, max_length=512, description="多个账单状态，字典 ar_bill_status，逗号分隔；与单状态条件取交集")
    is_dashboard_scope: bool = Field(default=False, description="沿用经营看板的教育查看与应收报表范围交集")
    term_id: UUID | None = None
    class_id: UUID | None = None
    major_id: UUID | None = None
    only_arrears: bool = Field(default=False, description="只看未结清")
    keyword: str | None = Field(default=None, max_length=128, description="账单号、学号或姓名")

    @field_validator("status_codes")
    @classmethod
    def normalize_status_codes(cls, value):
        if not value or not value.strip():
            return None
        codes = list(dict.fromkeys(s.strip() for s in value.split(",") if s.strip()))
        if not codes or set(codes) - {"draft", "unpaid", "partially_paid", "paid", "waived", "refunded", "voided"}:
            raise ValueError("不支持的学费单状态")
        return ",".join(codes)


class ArrearsQuery(PageParams):
    term_id: UUID | None = None
    class_id: UUID | None = None
    major_id: UUID | None = None
    keyword: str | None = Field(default=None, max_length=128)


class FeePaymentQuery(PageParams):
    pay_method_code: str | None = Field(default=None, max_length=64, description="字典 ar_pay_method")
    status_code: str | None = Field(default=None, max_length=64, description="字典 ar_payment_status")
    paid_at_start: datetime | None = None
    paid_at_end: datetime | None = None
    keyword: str | None = Field(default=None, max_length=128, description="收款编号、流水号、学号或姓名")


class FeeProgressQuery(BaseModel):
    term_id: UUID | None = None


# ═══════════════════════════════════════════════════════════════════════════
# 缴费登记（需求 87）
# ═══════════════════════════════════════════════════════════════════════════


class FeePaymentCreate(BaseModel):
    """登记缴费。在校生按学生解析账户；招生申请学费单按账单登记。"""

    student_id: UUID | None = None
    bill_id: UUID | None = Field(default=None, description="招生申请学费单；没有学生档案时使用")
    amount: Decimal = Field(gt=0, le=MAX_AMOUNT, description="收款金额")
    pay_method_code: str = Field(max_length=64, description="缴费方式；字典 ar_pay_method")
    currency_code: str = Field(default="CNY", max_length=64)
    paid_at: datetime | None = Field(default=None, description="到账时间；空表示当前时间")
    payer_party_id: UUID | None = Field(default=None, description="实际付款人（家长代付）")
    payer_name: str | None = Field(default=None, max_length=128)
    channel_trade_no: str | None = Field(default=None, max_length=128, description="第三方交易号，防重复入账")
    auto_allocate: bool = Field(default=True, description="是否自动分配到未结清明细")


# ═══════════════════════════════════════════════════════════════════════════
# 登记后手工核销（需求 87 收尾）
# ═══════════════════════════════════════════════════════════════════════════


class FeeAllocationItem(BaseModel):
    bill_line_id: UUID
    amount: Decimal = Field(gt=0, le=MAX_AMOUNT, description="本次核销金额")


class FeePaymentAllocate(BaseModel):
    """把一笔收款的预收余额手工核销到指定账单明细（关掉自动核销后的补核销入口）。"""

    items: list[FeeAllocationItem] = Field(min_length=1, max_length=500)


# ═══════════════════════════════════════════════════════════════════════════
# 收费标准 + 教育适用范围（edu_fee_standard_scope）
# ═══════════════════════════════════════════════════════════════════════════


class FeeStandardWithScopeCreate(BaseModel):
    """收费标准与单一适用范围；旧调用未传范围类型时按现有字段兼容识别。"""

    fee_item_id: UUID | None = None
    item_type_code: str | None = Field(default=None, max_length=64, description="项目类型；字典 ar_fee_item_type")
    is_refundable: bool | None = None
    standard_name: str = Field(min_length=1, max_length=128)
    price_model_code: str = Field(default="flat", max_length=64)
    unit_price: Decimal = Field(ge=0, le=MAX_AMOUNT, max_digits=18, decimal_places=2)
    currency_code: str = Field(default="CNY", max_length=64)
    billing_cycle_code: str = Field(max_length=64)
    valid_from: date
    valid_to: date | None = None
    major_ids: list[UUID] = Field(
        default_factory=list,
        max_length=200,
        description="适用专业；空表示全部专业",
    )
    org_id: UUID | None = None
    grade_level: int | None = Field(default=None, ge=1, le=20)
    cohort: int | None = Field(default=None, ge=1900, le=2200)
    class_ids: list[UUID] = Field(default_factory=list, max_length=200)
    student_ids: list[UUID] = Field(default_factory=list, max_length=5000)
    priority: int = Field(default=0, ge=0, le=999)
    scope_type_key: str | None = Field(default=None, max_length=32)
    treatment_group_id: UUID | None = None

    @model_validator(mode="after")
    def _check_validity(self):
        from .fee_standard_scope import SCOPE_LABELS
        if self.price_model_code not in {"flat", "per_unit"}:
            raise ValueError("学校收费仅支持固定金额或单价乘数量")
        if len(self.student_ids) > 1:
            raise ValueError("按指定学生仅允许选择一名学生，批量名单请使用特殊待遇名单")
        if self.scope_type_key is not None:
            if self.scope_type_key not in SCOPE_LABELS:
                raise ValueError("不支持的适用范围")
            expected = {"all": set(), "grade": {"grade_level"}, "major": {"major_ids"},
                "grade_major": {"grade_level", "major_ids"}, "class": {"class_ids"},
                "treatment": {"treatment_group_id"}, "student": {"student_ids"}}[self.scope_type_key]
            actual = {k for k in ("grade_level", "major_ids", "class_ids", "student_ids", "treatment_group_id", "cohort") if getattr(self, k)}
            if self.scope_type_key in {"grade", "major", "grade_major"}:
                actual.discard("cohort")  # 年级/专业规则可进一步限定入学届别。
            if actual != expected:
                raise ValueError("请仅填写所选适用范围对应的内容")
            if self.scope_type_key == "student" and len(self.student_ids) != 1:
                raise ValueError("按指定学生仅允许选择一名学生，批量名单请使用特殊待遇名单")
        if not self.item_type_code and self.fee_item_id is None:
            raise ValueError("请选择项目类型")
        if self.item_type_code is not None and self.item_type_code not in {"tuition", "accommodation", "textbook", "agency", "deposit", "other", "living", "meal"}:
            raise ValueError("不支持的项目类型")
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError("失效日期必须晚于生效日期")
        if len(set(self.major_ids)) != len(self.major_ids):
            raise ValueError("适用专业不能重复")
        if len(set(self.class_ids)) != len(self.class_ids) or len(set(self.student_ids)) != len(self.student_ids):
            raise ValueError("适用班级和指定学生不能重复")
        return self


class FeeStandardWithScopeUpdate(FeeStandardWithScopeCreate):
    pass


class FeeStandardWithScopeQuery(PageParams):
    scope_type_key: str | None = Field(default=None, max_length=32)
    fee_item_id: UUID | None = None
    item_type_code: str | None = None
    billing_cycle_code: str | None = Field(default=None, max_length=64)
    major_id: UUID | None = None
    keyword: str | None = Field(default=None, max_length=128)


__all__ = [
    "TermBillItem", "TermBillIssue", "TermBillResult",
    "StudentBillQuery", "ArrearsQuery", "FeePaymentQuery", "FeeProgressQuery",
    "FeePaymentCreate", "FeeAllocationItem", "FeePaymentAllocate",
    "FeeStandardWithScopeCreate", "FeeStandardWithScopeUpdate", "FeeStandardWithScopeQuery",
]
