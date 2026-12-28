"""组织人工核价费用列及询价使用的计价快照。"""
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

BUILTINS = (
    ("surface", "表面处理", "#ffc000"),
    ("heat", "热处理", "#fff2cc"),
    ("milling", "铣床", "#fff2cc"),
    ("cnc3", "CNC三轴", "#00b050"),
    ("cnc4", "CNC四轴", "#00b050"),
    ("cnc5", "CNC五轴", "#00b050"),
    ("horizontal", "卧加", "#00b050"),
    ("gantry", "龙门", "#00b050"),
    ("lathe", "普车", "#00b0f0"),
    ("turning", "数车", "#00b0f0"),
    ("mill_turn", "车铣复合", "#00b0f0"),
    ("flat_grind", "平磨", "#ffc000"),
    ("round_grind", "圆磨", "#ffc000"),
    ("water_grind", "大水磨", "#ffc000"),
    ("honing", "珩磨", "#ffc000"),
    ("jig_grind", "坐标磨", "#ffc000"),
    ("wire", "W/C", "#f4b6bc"),
    ("bench", "钳工", "#39b9af"),
    ("edm", "EDM", "#ef929d"),
    ("deep_drill", "深孔钻", "#00b050"),
    ("casting", "外发加工", "#00b050"),
    ("tooling", "开模费", "#00b050"),
    ("fixture", "工装", "#00b050"),
    ("engraving", "刻字", "#00b050"),
    ("third_inspection", "第三方检测", "#00b050"),
    ("inspection", "检测", "#00b050"),
)
BUILTIN_IDS = {key for key, _, _ in BUILTINS}
NEW_IDS = {"milling", "gantry", "lathe", "round_grind", "honing", "engraving", "third_inspection"}
RESERVED_NAMES = {"名称", "图号", "材料", "长", "宽", "高", "密度", "材料价格", "料重", "零件净重", "原料重量", "总价", "材料费用",
                  "数量", "工序费用", "单件价格", "回厂精加工", "其他费用"}
CUSTOM_PATTERN = r"^fee_[a-z0-9_]{1,40}$"
CustomKey = Annotated[str, Field(pattern=CUSTOM_PATTERN)]
_CUSTOM_ID = TypeAdapter(CustomKey)


class ManualField(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,43}$")
    name: str = Field(min_length=1, max_length=30)
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    pricing: Literal["unit", "spread", "reference"] = "unit"
    category: Literal["process", "separate"] = "process"
    hourly_rate: Decimal | None = Field(default=None, gt=0, le=100000000, decimal_places=2, allow_inf_nan=False)
    default_visible: bool = True
    is_active: bool = True

    @field_validator("id")
    @classmethod
    def check_key(cls, key):
        if key not in BUILTIN_IDS:
            _CUSTOM_ID.validate_python(key)
        return key

    @model_validator(mode="after")
    def tooling_policy(self):
        if self.id == "tooling" and (self.pricing != "spread" or self.category != "separate" or not self.is_active):
            raise ValueError("开模费需启用并按数量分摊，单独计入单价")
        return self


def default_fields():
    return [ManualField(id=key, name=name, color=color,
                        pricing="spread" if key == "tooling" else "unit",
                        category="separate" if key in {"casting", "tooling"} else "process")
            for key, name, color in BUILTINS]


FieldList = Annotated[list[ManualField], Field(min_length=1, max_length=100)]


def upgrade_sheet_fields(entries):
    """旧组织配置只补缺失的新列，不覆盖自定义顺序、同名费用或历史快照。"""
    fields = TypeAdapter(FieldList).validate_python(entries)
    ids = {f.id for f in fields}
    if NEW_IDS <= ids:
        return fields
    names = {"".join(f.name.split()).casefold() for f in fields}
    defaults = default_fields()
    for i, field in enumerate(defaults):
        if field.id not in NEW_IDS or field.id in ids or field.name.casefold() in names or len(fields) >= 100:
            continue
        before = defaults[i - 1].id
        pos = next((j + 1 for j, old in enumerate(fields) if old.id == before), len(fields))
        fields.insert(pos, field)
    return fields


def validate_fields(fields, *, snapshot=False):
    ids = {field.id for field in fields}
    names = {"".join(field.name.split()).casefold() for field in fields}
    if len(ids) != len(fields) or len(names) != len(fields) or (not snapshot and names & RESERVED_NAMES):
        raise ValueError("人工核价字段标识和名称不能重复，也不能与固定列重名")
    if snapshot:
        if "tooling" not in ids or not all(f.is_active for f in fields):
            raise ValueError("人工核价字段快照不完整")
    elif not (BUILTIN_IDS - NEW_IDS).issubset(ids):
        raise ValueError("内置字段不能删除，请停用不需要的字段")
    return fields


def active_snapshot(fields):
    # 交期按当前费率估算，不因调整费率改变已冻结的计价字段。
    active = [field.model_copy(update={"hourly_rate": None}) for field in fields if field.is_active]
    # 默认列保持历史费用标识及计价口径，新增列空白不计费。
    return None if active == default_fields() else active


def saved_fields(lines):
    for line in lines:
        cost = line.manual_cost or {}
        if cost.get("mode") in {"process", "casting"}:
            data = cost.get("fields_snapshot")
            return True, TypeAdapter(FieldList).validate_python(data) if data is not None else None
    return False, None
