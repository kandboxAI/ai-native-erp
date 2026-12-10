import re
from datetime import date
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.db.pagination import PageParams


MealType = Literal["breakfast", "lunch", "dinner"]
SlotType = Literal["staple", "big_meat", "secondary_meat", "vegetable", "soup", "breakfast"]


class IngredientAnalysisSelection(BaseModel):
    source_url: str = Field(min_length=1, max_length=512)
    analysis_version: str = Field(pattern=r"^[a-f0-9]{64}$")


class IngredientProfileWrite(BaseModel):
    item_id: UUID
    expected_updated_at: AwareDatetime | None = Field(default=None, exclude=True)
    analysis_selection: IngredientAnalysisSelection | None = Field(default=None, exclude=True)
    food_category: str = Field(..., min_length=1, max_length=64)
    edible_rate: Decimal = Field(default=Decimal("1"), gt=0, le=1)
    loss_rate: Decimal = Field(default=Decimal("0"), ge=0, le=1)
    purchase_rounding_jin: Decimal = Field(default=Decimal("1"), gt=0, max_digits=10, decimal_places=3)
    stock_unit_to_kg: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=6)
    manual_purchase_price: Decimal | None = Field(default=None, ge=0)
    energy_kcal: Decimal | None = Field(default=None, ge=0)
    protein_g: Decimal | None = Field(default=None, ge=0)
    fat_g: Decimal | None = Field(default=None, ge=0)
    carbohydrate_g: Decimal | None = Field(default=None, ge=0)
    calcium_mg: Decimal | None = Field(default=None, ge=0)
    iron_mg: Decimal | None = Field(default=None, ge=0)
    zinc_mg: Decimal | None = Field(default=None, ge=0)
    vitamin_a_ug: Decimal | None = Field(default=None, ge=0)
    vitamin_b1_mg: Decimal | None = Field(default=None, ge=0)
    vitamin_b2_mg: Decimal | None = Field(default=None, ge=0)
    vitamin_c_mg: Decimal | None = Field(default=None, ge=0)
    dietary_fiber_g: Decimal | None = Field(default=None, ge=0)
    nutrient_source: str | None = Field(default=None, max_length=255)
    is_active: bool = True
    remark: str | None = None


class IngredientProfileImport(IngredientProfileWrite):
    is_whole_package_purchase: bool = False


class IngredientSourceApproval(BaseModel):
    fdc_id: int | None = Field(default=None, gt=0)
    china_food_id: int | None = Field(default=None, gt=0, le=999999999)
    web_source_url: str | None = Field(default=None, max_length=512)
    specification: str | None = Field(default=None, max_length=128)
    food_category: str = Field(min_length=1, max_length=64)
    edible_rate: Decimal = Field(default=Decimal("1"), gt=0, le=1, decimal_places=5)

    @model_validator(mode="after")
    def validate_source(self):
        if sum(value is not None for value in (self.fdc_id, self.china_food_id, self.web_source_url)) != 1:
            raise ValueError("必须填写一个食物成分来源编号或原始网页地址")
        return self


class IngredientWebSource(BaseModel):
    name: str = Field(min_length=1, max_length=48)
    kind: Literal["composition", "product"] = "composition"


def ingredient_web_hostname(url: str) -> str | None:
    if not url or len(url) > 512 or re.search(r"[\s\\]", url):
        return None
    try:
        address = urlsplit(url)
    except ValueError:
        return None
    host = address.netloc.lower()
    if address.scheme == "https" and not address.fragment and re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host
    ) and host.rsplit(".", 1)[-1] not in {"local", "internal", "localhost", "onion"}:
        return host
    return None


class IngredientAnalysisSettings(BaseModel):
    enabled_from: AwareDatetime | None = None
    enable_china_food_composition: bool = False
    approved_sources: dict[str, IngredientSourceApproval] = Field(default_factory=dict)
    web_nutrition_sources: dict[str, IngredientWebSource] = Field(default_factory=dict, max_length=10)

    @model_validator(mode="after")
    def validate_web_sources(self):
        for host in self.web_nutrition_sources:
            if ingredient_web_hostname(f"https://{host}") != host or host == "nlc.chinanutri.cn":
                raise ValueError("网页来源须填写小写公开域名，中国食物成分平台使用独立开关")
        for approval in self.approved_sources.values():
            if approval.web_source_url is not None and ingredient_web_hostname(approval.web_source_url) not in self.web_nutrition_sources:
                raise ValueError("核准网页须属于已配置的营养来源域名")
        return self


class IngredientNutrientEvidence(BaseModel):
    source_url: str | None = Field(default=None, max_length=512)
    source_name: str = Field(max_length=64)
    amount: Decimal | None = None
    rounding_step: Decimal | None = Field(default=None, gt=0)
    excerpt: str | None = Field(default=None, max_length=160)


class IngredientNutrientIssue(BaseModel):
    reason: Literal["range", "conflict"]
    candidates: list[IngredientNutrientEvidence] = Field(min_length=1, max_length=2)


class IngredientSourceCandidate(BaseModel):
    source_url: str | None = None
    nutrient_source: str | None = None
    source_description: str
    source_description_zh: str | None = None
    basis: str
    match_code: Literal["matched", "reference"] = "matched"
    warnings: list[str] = Field(default_factory=list)
    can_apply: bool = False
    nutrients: dict[str, Decimal] = Field(default_factory=dict)
    additional_nutrients: dict[str, Decimal] = Field(default_factory=dict)
    nutrient_evidence: dict[str, IngredientNutrientEvidence] = Field(default_factory=dict)
    nutrient_issues: dict[str, IngredientNutrientIssue] = Field(default_factory=dict)
    source_confirmed: bool = False


class IngredientAnalysisResult(BaseModel):
    food_category: str | None = None
    nutrient_source: str | None = None
    source_description: str | None = None
    source_description_zh: str | None = Field(default=None, max_length=160)
    source_url: str | None = None
    match_reason: str | None = None
    stock_unit_to_kg: Decimal | None = None
    edible_rate: Decimal = Decimal("1")
    nutrients: dict[str, Decimal] = Field(default_factory=dict)
    additional_nutrients: dict[str, Decimal] = Field(default_factory=dict)
    nutrient_evidence: dict[str, IngredientNutrientEvidence] = Field(default_factory=dict)
    nutrient_issues: dict[str, IngredientNutrientIssue] = Field(default_factory=dict)
    candidates: list[IngredientSourceCandidate] = Field(default_factory=list)
    search_diagnostics: list[str] = Field(default_factory=list)
    message: str = ""


class IngredientAnalysisRequest(BaseModel):
    source_url: str | None = Field(default=None, max_length=512)
    label_text: str | None = Field(default=None, max_length=4000)
    review_all: bool = False

    @model_validator(mode="after")
    def validate_input(self):
        self.source_url = (self.source_url or "").strip() or None
        self.label_text = (self.label_text or "").strip() or None
        if self.source_url and self.label_text:
            raise ValueError("每次提交一份网页或营养标签")
        if self.review_all and (self.source_url or self.label_text):
            raise ValueError("全项复核请直接提交 AI 分析")
        return self


class IngredientAnalysisConfirmation(BaseModel):
    fingerprint: str
    approval: IngredientSourceApproval


class IngredientAnalysisConfirmWrite(BaseModel):
    source_url: str = Field(min_length=1, max_length=512)
    food_category: str | None = Field(default=None, max_length=64)


IngredientAnalysisStage = Literal["searching", "checking", "summarizing"]


class IngredientAnalysisContext(BaseModel):
    requested: bool = False
    review_all: bool = False
    requested_fingerprint: str | None = None
    profile_id: UUID | None = None
    submitted_url: str | None = None
    confirmed_source: IngredientAnalysisConfirmation | None = None


class IngredientProfileListQuery(PageParams):
    keyword: str | None = None
    food_category: str | None = None
    nutrition_complete: bool | None = None


class RecipeIngredientWrite(BaseModel):
    item_id: UUID
    net_quantity_g: Decimal = Field(..., gt=0)
    is_seasoning: bool = False
    sort_no: int = 0
    remark: str | None = None


class RecipeWrite(BaseModel):
    recipe_name: str = Field(..., min_length=1, max_length=128)
    meal_type: Literal["breakfast", "lunch", "dinner", "lunch_dinner", "all"] = "lunch_dinner"
    slot_type: SlotType
    target_group: Literal["student", "staff", "both"] = "both"
    cooking_method: str | None = Field(default=None, max_length=64)
    is_formula_confirmed: bool = False
    is_active: bool = True
    sort_no: int = 0
    remark: str | None = None
    ingredients: list[RecipeIngredientWrite] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_ingredients(self):
        item_ids = [line.item_id for line in self.ingredients]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("同一种食材不能在配方中重复添加")
        return self


class RecipeListQuery(PageParams):
    keyword: str | None = None
    meal_type: str | None = None
    slot_type: str | None = None
    confirmed: bool | None = None
    active_only: bool = True


class RecipeBatchConfirmWrite(BaseModel):
    recipe_ids: list[UUID] = Field(..., min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_recipe_ids(self):
        if len(self.recipe_ids) != len(set(self.recipe_ids)):
            raise ValueError("批量校准的菜谱不能重复")
        return self


class MealHeadcount(BaseModel):
    date: date
    meal_type: MealType
    student_male_count: int = Field(default=0, ge=0)
    student_female_count: int = Field(default=0, ge=0)
    staff_count: int = Field(default=0, ge=0)


class ImportedMenuRow(BaseModel):
    date: date
    meal_type: MealType
    audience: Literal["student", "staff", "both"] = "both"
    slot_type: SlotType
    recipe_name: str = Field(..., min_length=1, max_length=128)
    selection_ratio: Decimal = Field(default=Decimal("1"), gt=0, le=1)
    portion_factor: Decimal = Field(default=Decimal("1"), ge=Decimal("0.5"), le=Decimal("1.5"))


class AutoMenuRuleWrite(BaseModel):
    meal_type: MealType
    slot_type: SlotType
    selection_ratio: Decimal = Field(..., gt=0, le=1)


class PlanGenerate(BaseModel):
    plan_name: str = Field(..., min_length=1, max_length=128)
    start_date: date
    end_date: date
    budget_amount: Decimal = Field(..., gt=0)
    warehouse_id: UUID | None = None
    default_student_male_count: int = Field(default=0, ge=0)
    default_student_female_count: int = Field(default=0, ge=0)
    default_staff_count: int = Field(default=0, ge=0)
    include_weekends: bool = False
    headcounts: list[MealHeadcount] = Field(default_factory=list)
    menu_rows: list[ImportedMenuRow] = Field(default_factory=list)
    auto_menu_rules: list[AutoMenuRuleWrite] = Field(default_factory=list)
    remark: str | None = None

    @model_validator(mode="after")
    def validate_period(self):
        if self.end_date < self.start_date:
            raise ValueError("结束日期不能早于开始日期")
        if (self.end_date - self.start_date).days > 31:
            raise ValueError("单次计划周期不能超过32天")
        if self.default_student_male_count + self.default_student_female_count + self.default_staff_count <= 0 and not self.headcounts:
            raise ValueError("请填写就餐人数")
        headcount_keys = [(row.date, row.meal_type) for row in self.headcounts]
        if len(headcount_keys) != len(set(headcount_keys)):
            raise ValueError("同一日期和餐次的就餐人数不能重复")
        if any(row.date < self.start_date or row.date > self.end_date for row in self.headcounts):
            raise ValueError("分餐次人数日期必须在计划周期内")
        menu_keys = [
            (row.date, row.meal_type, row.audience, row.slot_type, row.recipe_name)
            for row in self.menu_rows
        ]
        if len(menu_keys) != len(set(menu_keys)):
            raise ValueError("导入菜谱中存在完全重复的菜品行")
        if any(row.date < self.start_date or row.date > self.end_date for row in self.menu_rows):
            raise ValueError("导入菜谱日期必须在计划周期内")
        rule_keys = [(row.meal_type, row.slot_type) for row in self.auto_menu_rules]
        if len(rule_keys) != len(set(rule_keys)):
            raise ValueError("同一餐次和菜品类别的选择比例不能重复配置")
        return self


class PlanListQuery(PageParams):
    keyword: str | None = None
    status_code: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    source_plan_id: UUID | None = None
    plan_kind: Literal["menu", "daily"] | None = None


class DailyProcurementGenerate(BaseModel):
    purchase_date: date
    budget_amount: Decimal = Field(..., gt=0)
    headcounts: list[MealHeadcount] = Field(..., min_length=1, max_length=3)
    replace_draft: bool = False

    @model_validator(mode="after")
    def validate_headcounts(self):
        if any(row.date != self.purchase_date for row in self.headcounts):
            raise ValueError("就餐人数日期必须与采购日期一致")
        meals = [row.meal_type for row in self.headcounts]
        if len(meals) != len(set(meals)):
            raise ValueError("同一餐次的就餐人数不能重复")
        if not any(row.student_male_count + row.student_female_count + row.staff_count for row in self.headcounts):
            raise ValueError("当天就餐人数不能全部为零")
        return self


class ProcurementActualWrite(BaseModel):
    item_id: UUID
    planned_purchase_kg: Decimal | None = Field(default=None, ge=0)
    planned_purchase_jin: Decimal | None = Field(default=None, ge=0)
    actual_purchase_kg: Decimal | None = Field(default=None, ge=0)
    actual_purchase_jin: Decimal | None = Field(default=None, ge=0)
    unit_price_per_kg: Decimal | None = Field(default=None, ge=0)
    supplier_id: UUID | None = None
    remark: str | None = None


class ProcurementBatchUpdate(BaseModel):
    lines: list[ProcurementActualWrite] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_lines(self):
        item_ids = [line.item_id for line in self.lines]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("同一种食材不能重复提交")
        return self


class PlanMenuDishWrite(BaseModel):
    date: date
    meal_type: MealType
    audience: Literal["student", "staff", "both"] = "both"
    slot_type: SlotType
    recipe_id: UUID
    selection_ratio: Decimal = Field(..., gt=0, le=1)
    portion_factor: Decimal = Field(default=Decimal("1"), ge=Decimal("0.5"), le=Decimal("1.5"))


class PlanMenuUpdate(BaseModel):
    rows: list[PlanMenuDishWrite] = Field(..., min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_rows(self):
        keys = [
            (row.date, row.meal_type, row.audience, row.slot_type, row.recipe_id)
            for row in self.rows
        ]
        if len(keys) != len(set(keys)):
            raise ValueError("同一日期、餐次和类别不能重复选择同一道菜")
        return self


class NutritionOptimizeWrite(BaseModel):
    dates: list[date] = Field(default_factory=list, max_length=32)
    apply: bool = False
    preview_token: UUID | None = None

    @model_validator(mode="after")
    def validate_dates(self):
        if len(self.dates) != len(set(self.dates)):
            raise ValueError("待优化日期不能重复")
        return self


class PlanStatusWrite(BaseModel):
    status_code: Literal["confirmed", "draft"]


class CreateInboundWrite(BaseModel):
    business_date: date | None = None
    supplier_id: UUID | None = None
    use_actual_purchase: bool = True
    item_ids: list[UUID] = Field(default_factory=list)


class ImportPreview(BaseModel):
    rows: list[ImportedMenuRow]
    errors: list[dict[str, Any]] = Field(default_factory=list)
