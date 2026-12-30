from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .manual_fields import CustomKey, FieldList, validate_fields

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
    customer_dimensions: str = Field(default="", max_length=128)
    confirm_recognition_id: UUID | None = None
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


class DrawingReviewRetry(StrictBody):
    supplement_paddle: bool = False
    version_no: int = Field(ge=1)
    line_id: UUID
    recognition_id: UUID


class QuotationBody(StrictBody):
    review_drawings: bool = False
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
    density: Decimal | None = Field(default=None, gt=0, le=100, decimal_places=6, allow_inf_nan=False)
    price_per_kg: Decimal | None = Field(default=None, gt=0, le=100000000, decimal_places=2, allow_inf_nan=False)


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


ProcessCostKey = Literal[
    "milling", "gantry", "lathe", "round_grind", "honing", "engraving", "third_inspection",
    "material", "casting", "finishing", "surface", "heat", "cnc3", "cnc4", "cnc5", "horizontal",
    "turning", "mill_turn", "flat_grind", "water_grind", "jig_grind", "wire", "bench",
    "edm", "deep_drill", "fixture", "inspection", "other",
]


class CostParameters(StrictBody):
    """共用毛坯参数。工时与费率只供旧版快照回读和原样提交。"""
    surface_area_mm2: Decimal | None = Field(default=None, gt=0, le=10**12, decimal_places=6, allow_inf_nan=False)
    surface_rate_per_m2: Decimal | None = Field(default=None, ge=0, le=10**8, decimal_places=6, allow_inf_nan=False)
    shape: Literal["block", "round"] = "block"
    length_mm: Dimension | None = None
    width_mm: Dimension | None = None
    height_mm: Dimension | None = None
    diameter_mm: Dimension | None = None
    density: Decimal | None = Field(default=None, gt=0, le=100, decimal_places=6, allow_inf_nan=False)
    price_per_kg: Money | None = None
    cny_price_per_kg: Decimal | None = Field(default=None, gt=0, le=100000000, decimal_places=6, allow_inf_nan=False)
    # 兼容批量送审时随原单提交的历史参数，不能用于新增计价。
    minutes: Decimal | None = Field(default=None, ge=0, le=1000000, decimal_places=3, allow_inf_nan=False)
    hourly_rate: Money | None = None

    @property
    def has_stock(self):
        return self.length_mm is not None and self.density is not None and (
            self.diameter_mm is not None if self.shape == "round" else
            self.width_mm is not None and self.height_mm is not None)

    @model_validator(mode="after")
    def check_parameters(self):
        if self.surface_rate_per_m2 is not None and self.surface_area_mm2 is None:
            raise ValueError("按面积计价请填写单件计费面积")
        if self.shape == "round" and (self.width_mm is not None or self.height_mm is not None):
            raise ValueError("圆棒只填写直径和长度")
        if self.shape == "block" and self.diameter_mm is not None:
            raise ValueError("方料只填写长宽高")
        if (self.minutes is None) != (self.hourly_rate is None):
            raise ValueError("历史工时和费率不完整，请重新核价")
        return self


class ProcessCostTier(StrictBody):
    quantity: Quantity
    tooling_amount: Money | None = None
    costs: dict[ProcessCostKey | CustomKey, Money] = Field(max_length=103)


class MaterialTierPrice(StrictBody):
    quantity: Quantity
    unit_price: Money


class AdditionalMaterial(StrictBody):
    """一件主货品消耗的采购材料，价格使用询价币种。"""
    name: str = Field(min_length=1, max_length=128)
    unit_name: str = Field(min_length=1, max_length=16)
    usage: Quantity
    unit_price: Money
    tier_prices: list[MaterialTierPrice] = Field(default_factory=list, max_length=4)


class ComponentCost(StrictBody):
    """内部自制组件。用量按每件成品填写，各档 quantity 为成品数量。"""
    name: str = Field(min_length=1, max_length=128)
    drawing_no: str = Field(default="", max_length=128)
    material: str = Field(default="", max_length=128)
    usage: Quantity
    weight_kg: Weight | None = None
    note: str = Field(default="", max_length=1000)
    parameters: CostParameters = Field(default_factory=CostParameters)
    rows: list[ProcessCostTier] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def validate_component(self):
        params = self.parameters
        if params.minutes is not None or any("material" in r.costs for r in self.rows):
            raise ValueError("组件禁止手填材料费和历史工时")
        if any(v is not None for v in (params.length_mm, params.width_mm, params.height_mm, params.diameter_mm)):
            if not self.material or not params.has_stock or params.price_per_kg is None:
                raise ValueError("组件算料请补齐材料、尺寸、密度和材料价格")
        return self


class ProcessCost(StrictBody):
    """各档单件费用共用一笔开模总额，按各自的询价数量独立分摊。"""
    mode: Literal["process", "casting"]
    tooling_amount: Money | None = None
    fields_snapshot: FieldList | None = None
    parameters: CostParameters | None = None
    components: list[ComponentCost] = Field(default_factory=list, max_length=100)
    additional_materials: list[AdditionalMaterial] = Field(default_factory=list, max_length=100)
    rows: list[ProcessCostTier] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def unique_quantities(self):
        if self.fields_snapshot is not None:
            validate_fields(self.fields_snapshot, snapshot=True)
        if len({r.quantity for r in self.rows}) != len(self.rows):
            raise ValueError("工序核价数量档不能重复")
        optional_tiers = {r.quantity for r in self.rows[1:]}
        for component in self.components:
            # 单行组件共用同一组费用，数量字段仅用主档数量作快照锚点。旧版分档组件保留原价。
            expected = self.rows[:1] if len(component.rows) == 1 else self.rows
            if [r.quantity for r in component.rows] != [r.quantity for r in expected]:
                raise ValueError("组件数量档必须与成品逐档对应")
        for item in self.additional_materials:
            quantities = {p.quantity for p in item.tier_prices}
            if len(quantities) != len(item.tier_prices) or not quantities <= optional_tiers:
                raise ValueError("附加材料的分档单价必须对应已有的非主数量档，且不能重复")
        if self.rows[0].tooling_amount is not None:
            raise ValueError("主档开模费请填写在共用开模费总额中")
        params = self.parameters
        have_material = params and params.has_stock and params.price_per_kg is not None
        if params and any(v is not None for v in (params.length_mm, params.width_mm,
                                                  params.height_mm, params.diameter_mm)):
            if not have_material and any("material" not in row.costs for row in self.rows):
                raise ValueError("请补齐毛坯尺寸、密度及材料价格，无需算料请清空毛坯尺寸")
        have_surface = params and params.surface_rate_per_m2 is not None
        if have_surface and self.fields_snapshot is not None and not any(
            f.id == "surface" and f.pricing == "unit" for f in self.fields_snapshot
        ):
            raise ValueError("按面积计价需要启用按件计费的表面处理列")
        if not self.components and not self.additional_materials and not have_surface and not have_material and not (params and params.minutes is not None) and any(not row.costs for row in self.rows):
            raise ValueError("每档至少填写一项单件费用，免费填 0")
        if self.mode == "casting" and any("casting" not in row.costs for row in self.rows):
            raise ValueError("铸造件每档都需填写供应商铸造单价")
        return self


class EngineeringLine(StrictBody):
    manual_cost: ManualCost | ProcessCost | None = None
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
    is_workstation_save: bool = False
    lines: list[EngineeringLine] = Field(max_length=500)

    @model_validator(mode="after")
    def check_changes(self):
        if not self.lines and not (self.is_workstation_save and self.manual_exchange_rate is not None):
            raise ValueError("请至少提交一项货品或工作台汇率")
        return self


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


class QuotationRecognitionBody(QuotationCncBody):
    paddle_recognition_id: UUID | None = None
    line_ids: list[UUID] = Field(min_length=1, max_length=500)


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
