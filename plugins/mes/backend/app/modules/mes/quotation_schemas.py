from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

Money = Annotated[Decimal, Field(ge=0, le=100000000, max_digits=18, decimal_places=2, allow_inf_nan=False)]
Quantity = Annotated[Decimal, Field(gt=0, le=1000000, max_digits=18, decimal_places=3, allow_inf_nan=False)]
Weight = Annotated[Decimal, Field(ge=0, le=1000000, decimal_places=6, allow_inf_nan=False)]
ExchangeRate = Annotated[Decimal, Field(gt=0, le=1000000, max_digits=18, decimal_places=8, allow_inf_nan=False)]
PriceRate = Annotated[Decimal, Field(gt=0, le=100, max_digits=8, decimal_places=4, allow_inf_nan=False)]


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class QuotationFileBody(StrictBody):
    attachment_id: UUID
    kind: Literal["pdf", "model", "other"]
    role_key: Literal["drawing", "model", "extra"] | None = None


class QuotationLineBody(StrictBody):
    id: UUID | None = None
    drawing_no: str = Field(min_length=1, max_length=64)
    drawing_revision: str = Field(default="A", max_length=32)
    description: str = Field(default="", max_length=128)
    quantity: Quantity
    unit_name: str = Field(default="件", min_length=1, max_length=16)
    customer_material: str = Field(default="", max_length=128)
    heat_treatment: str = Field(default="", max_length=256)
    surface_treatment: str = Field(default="", max_length=500)
    note: str = Field(default="", max_length=1000)
    requested_item_codes: list[Annotated[str, Field(min_length=1, max_length=64)]] | None = Field(default=None, max_length=30)
    files: list[QuotationFileBody] = Field(default_factory=list, max_length=20)
    quantity_tiers: list[Quantity] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def unique_files(self):
        if len(set([self.quantity, *self.quantity_tiers])) != len(self.quantity_tiers) + 1:
            raise ValueError("数量档不能重复，最多五档（含主数量）")
        if len({row.attachment_id for row in self.files}) != len(self.files):
            raise ValueError("同一附件不能重复添加")
        roles = [f.role_key for f in self.files if f.role_key in {"drawing", "model"}]
        if len(set(roles)) != len(roles):
            raise ValueError("主图纸和主模型各限一份")
        return self


class QuotationBody(StrictBody):
    org_id: UUID | None = None
    version_no: int = Field(default=1, ge=1)
    title: str = Field(min_length=1, max_length=128)
    customer_id: UUID
    currency: Literal["CNY", "EUR", "USD"] = "EUR"
    deadline: date | None = None
    note: str = Field(default="", max_length=1000)
    lines: list[QuotationLineBody] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def unique_lines(self):
        keys = [(row.drawing_no.casefold(), row.drawing_revision.casefold()) for row in self.lines]
        ids = [row.id for row in self.lines if row.id]
        if len(set(keys)) != len(keys) or len(set(ids)) != len(ids):
            raise ValueError("图号版本或明细标识重复")
        return self


class EngineeringTier(StrictBody):
    id: UUID
    unit_price: Money | None = None
    calculation_note: str = Field(default="", max_length=1000)


class EngineeringFee(StrictBody):
    item_code: str = Field(min_length=1, max_length=64)
    amount: Money | None = None


Dimension = Annotated[Decimal, Field(gt=0, le=1000000, decimal_places=3, allow_inf_nan=False)]


class ManualMaterial(StrictBody):
    name: str = Field(min_length=1, max_length=120)
    density: Decimal = Field(gt=0, le=100, decimal_places=6, allow_inf_nan=False)
    price_per_kg: Decimal = Field(gt=0, le=100000000, decimal_places=2, allow_inf_nan=False)


class ManualCost(StrictBody):
    cny_price_per_kg: Decimal | None = Field(default=None, gt=0, le=100000000, decimal_places=6, allow_inf_nan=False)
    shape: Literal["block", "round"]
    length_mm: Dimension
    width_mm: Dimension | None = None
    height_mm: Dimension | None = None
    diameter_mm: Dimension | None = None
    density: Decimal = Field(gt=0, le=100, decimal_places=6, allow_inf_nan=False)
    price_per_kg: Money
    minutes: Decimal = Field(ge=0, le=1000000, decimal_places=3, allow_inf_nan=False)
    hourly_rate: Money

    @model_validator(mode="after")
    def dimensions(self):
        if self.shape == "block":
            if not self.width_mm or not self.height_mm or self.diameter_mm is not None:
                raise ValueError("方料请填写长、宽、高")
        elif not self.diameter_mm or self.width_mm is not None or self.height_mm is not None:
            raise ValueError("圆棒请填写直径和长度")
        return self


class EngineeringLine(StrictBody):
    manual_cost: ManualCost | None = None
    fees: list[EngineeringFee] | None = Field(default=None, max_length=30)
    id: UUID
    historical_route_line_id: UUID | None = None
    quoted_material: str = Field(default="", max_length=128)
    weight_kg: Weight | None = None
    unit_price: Money | None = None
    engineering_note: str = Field(default="", max_length=1000)
    quantity_tiers: list[EngineeringTier] = Field(default_factory=list, max_length=4)


class EngineeringBody(StrictBody):
    manual_exchange_rate: ExchangeRate | None = None
    version_no: int = Field(ge=1)
    lines: list[EngineeringLine] = Field(min_length=1, max_length=500)


class QuotationCommand(StrictBody):
    version_no: int = Field(ge=1)
    note: str = Field(default="", max_length=1000)


class QuotationDeliveryLine(StrictBody):
    id: UUID
    lead_days: int = Field(ge=1, le=3650)
    first_review_rate: PriceRate | None = None


class QuotationApprovalBody(QuotationCommand):
    lines: list[QuotationDeliveryLine] = Field(min_length=1, max_length=500)
    price_adjustment_reason: str = Field(default="", max_length=1000)


class QuotationAdditionalItemBody(StrictBody):
    is_fixed_price: bool = False
    line_id: UUID
    item_code: str = Field(min_length=1, max_length=64)
    amount: Money


class QuotationDiscountBody(StrictBody):
    quantity: Quantity
    unit_price: Money


class QuotationFinalReviewSubmission(QuotationCommand):
    additional_items: list[QuotationAdditionalItemBody] = Field(default_factory=list, max_length=15000)
    discount: QuotationDiscountBody | None = None


class QuotationExportContact(StrictBody):
    contact_name: str = Field(default="", max_length=128, pattern=r"^[^\x00-\x1f]*$")
    contact_phone: str = Field(default="", max_length=64, pattern=r"^[^\x00-\x1f]*$")

class QuotationFinalReviewLine(StrictBody):
    id: UUID
    final_review_rate: PriceRate | None = None


class QuotationFinalApprovalBody(QuotationCommand):
    lines: list[QuotationFinalReviewLine] = Field(min_length=1, max_length=500)
    price_adjustment_reason: str = Field(default="", max_length=1000)


class QuotationCncBody(QuotationCommand):
    cloud_allowed: bool = False
    is_retry: bool = False


class QuotationAdoptBody(QuotationCommand):
    cnc_quote_id: UUID
    exchange_rate: ExchangeRate | None = None
    exchange_rate_reference: str | None = Field(default=None, max_length=2048)
    is_confirmed: bool = False


class QuotationAdoptionPreview(QuotationCommand):
    line_ids: list[UUID] = Field(min_length=1, max_length=500)
    exchange_rate: ExchangeRate | None = None

    @model_validator(mode="after")
    def unique_ids(self):
        if len(set(self.line_ids)) != len(self.line_ids):
            raise ValueError("请选择不重复的货品")
        return self


class QuotationAdoptionItem(StrictBody):
    line_id: UUID
    cnc_quote_id: UUID


class QuotationBatchAdopt(QuotationCommand):
    lines: list[QuotationAdoptionItem] = Field(min_length=1, max_length=500)
    is_confirmed: bool = False
    exchange_rate: ExchangeRate | None = None
    exchange_rate_reference: str | None = Field(default=None, max_length=2048)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({row.line_id for row in self.lines}) != len(self.lines):
            raise ValueError("请选择不重复的货品")
        return self
