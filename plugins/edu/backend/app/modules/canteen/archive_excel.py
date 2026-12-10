"""食材档案与菜谱配方的可往返 Excel 契约；不访问数据库。"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from app.core.exceptions import AppException

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10000
MEALS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐", "lunch_dinner": "午晚餐", "all": "全部餐次"}
SLOTS = {"staple": "主食", "big_meat": "大荤", "secondary_meat": "二荤", "vegetable": "小菜", "soup": "营养汤", "breakfast": "早餐"}
INGREDIENT_COLUMNS = [
    ("item_no", "物料编号"), ("item_name", "食材名称（只读）"), ("food_category", "食材分类"),
    ("edible_rate", "可食率（%）"), ("loss_rate", "损耗率（%）"),
    ("purchase_rounding_jin", "采购取整步长（斤）"), ("stock_unit_to_kg", "库存单位折合千克"),
    ("manual_purchase_price", "参考采购价（元/kg）"),
    ("energy_kcal", "能量（kcal/100g）"), ("protein_g", "蛋白质（g/100g）"),
    ("fat_g", "脂肪（g/100g）"), ("carbohydrate_g", "碳水化合物（g/100g）"),
    ("calcium_mg", "钙（mg/100g）"), ("iron_mg", "铁（mg/100g）"), ("zinc_mg", "锌（mg/100g）"),
    ("vitamin_a_ug", "维生素A（μgRAE/100g）"), ("vitamin_b1_mg", "维生素B1（mg/100g）"),
    ("vitamin_b2_mg", "维生素B2（mg/100g）"), ("vitamin_c_mg", "维生素C（mg/100g）"),
    ("dietary_fiber_g", "膳食纤维（g/100g）"), ("nutrient_source", "营养数据来源"),
    ("is_active", "是否启用"), ("remark", "备注"), ("is_nutrition_complete", "营养数据完整（只读）"),
]
RECIPE_COLUMNS = [
    ("recipe_name", "菜谱名称"), ("meal_type", "适用餐次"), ("slot_type", "菜品类别"),
    ("cooking_method", "烹饪方式"), ("is_active", "是否启用"),
    ("remark", "备注"), ("is_formula_confirmed", "配方状态（只读）"),
    ("energy_kcal", "每份能量（kcal，只读）"),
]
LINE_COLUMNS = [
    ("recipe_name", "菜谱名称"), ("item_no", "物料编号"), ("item_name", "食材名称（只读）"),
    ("net_quantity_g", "每人净用量（g/人）"), ("is_seasoning", "是否调味料"),
    ("remark", "备注"),
]
SHEETS = {"ingredient": [("食材营养档案", INGREDIENT_COLUMNS)], "recipe": [("菜谱基本信息", RECIPE_COLUMNS), ("配方明细", LINE_COLUMNS)]}
LEGACY_RECIPE_COLUMNS = {
    "菜谱基本信息": [*RECIPE_COLUMNS[:3], (None, "适用人群"), *RECIPE_COLUMNS[3:5], (None, "排序"), *RECIPE_COLUMNS[5:]],
    "配方明细": [*LINE_COLUMNS[:5], (None, "排序"), LINE_COLUMNS[5]],
}
REQUIRED = {
    "食材营养档案": {"item_no", "food_category", "edible_rate", "loss_rate", "purchase_rounding_jin", "stock_unit_to_kg", "is_active"},
    "菜谱基本信息": {"recipe_name", "meal_type", "slot_type", "is_active"},
    "配方明细": {"recipe_name", "item_no", "net_quantity_g", "is_seasoning"},
}
TEXT_FIELDS = {"item_no", "item_name", "food_category", "recipe_name", "cooking_method", "remark", "nutrient_source"}


def error(sheet, row, message):
    return {"sheet": sheet, "row": row, "message": message}


def _convert(key, value):
    if key in TEXT_FIELDS:
        return str(value).strip()
    if key in {"meal_type", "slot_type"}:
        choices = MEALS if key == "meal_type" else SLOTS
        reverse = {label: code for code, label in choices.items()}
        if str(value).strip() not in reverse:
            raise ValueError("请填写：" + "、".join(choices.values()))
        return reverse[str(value).strip()]
    if key in {"is_active", "is_seasoning"}:
        if value not in ("是", "否"):
            raise ValueError("仅支持“是”或“否”")
        return value == "是"
    try:
        number = Decimal(str(value).strip().removesuffix("%"))
    except InvalidOperation as exc:
        raise ValueError("请填写有效数字") from exc
    if not number.is_finite() or abs(number) >= Decimal("1e18"):
        raise ValueError("请填写存储范围内的有限数字")
    if key in {"edible_rate", "loss_rate"}:
        return number / 100
    return number


def _parse_archive(kind: str, content: bytes):
    if not content or len(content) > MAX_FILE_BYTES:
        raise AppException("请上传不超过5MB的非空xlsx文件")
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(info.file_size for info in archive.infolist()) > 32 * 1024 * 1024:
                raise AppException("Excel解压后过大，请拆分文件")
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=False)
    except (BadZipFile, OSError, ValueError, KeyError) as exc:
        raise AppException("无法读取Excel，请使用下载的xlsx模板") from exc
    errors, tables = [], {}
    try:
        for title, columns in SHEETS[kind]:
            tables[title] = []
            if title not in workbook.sheetnames:
                errors.append(error(title, 1, "缺少工作表"))
                continue
            sheet = workbook[title]
            if sheet.max_column and sheet.max_column > len(columns) + 20:
                errors.append(error(title, 1, "列数过多，请使用原始模板"))
                continue
            iterator = sheet.iter_rows()
            headers = [cell.value for cell in next(iterator, [])]
            legacy = LEGACY_RECIPE_COLUMNS.get(title)
            if legacy and headers == [label for _, label in legacy]:
                columns = legacy
            if headers != [label for _, label in columns]:
                errors.append(error(title, 1, "表头不匹配，请使用最新模板且不要增删列"))
                continue
            seen = set()
            for index, cells in enumerate(iterator, 2):
                if index > MAX_ROWS + 1:
                    errors.append(error(title, index, f"每个工作表最多{MAX_ROWS}行，请拆分文件"))
                    break
                if all(cell.value is None or cell.value == "" for cell in cells):
                    continue
                data, failed = {"_row": index}, False
                for (key, label), cell in zip(columns, cells):
                    if key is None or "只读" in label:
                        continue
                    value = cell.value
                    try:
                        if cell.data_type in {"f", "e"}:
                            raise ValueError("不支持公式或错误单元格，请填写实际值")
                        if value is None or (isinstance(value, str) and not value.strip()):
                            if key in REQUIRED[title]:
                                raise ValueError("不能为空")
                            data[key] = None
                        else:
                            if key in {"edible_rate", "loss_rate"} and "%" in cell.number_format and isinstance(value, (int, float)):
                                value = Decimal(str(value)) * 100
                            data[key] = _convert(key, value)
                    except ValueError as exc:
                        errors.append(error(title, index, f"{label}：{exc}"))
                        failed = True
                identity = tuple(data.get(key) for key in (("recipe_name", "item_no") if title == "配方明细" else ("item_no",) if kind == "ingredient" else ("recipe_name",)))
                if identity in seen:
                    errors.append(error(title, index, "文件内存在重复记录"))
                    failed = True
                seen.add(identity)
                if not failed:
                    tables[title].append(data)
    finally:
        workbook.close()
    if not any(tables.values()) and not errors:
        errors.append(error(SHEETS[kind][0][0], 2, "没有可导入数据"))
    return tables, errors


def parse_archive(kind: str, content: bytes):
    try:
        return _parse_archive(kind, content)
    except AppException:
        raise
    except Exception as exc:
        raise AppException("Excel内容损坏或格式不正确，请使用下载的xlsx模板") from exc


def _format_table(sheet):
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        sheet.column_dimensions[cell.column_letter].width = max(20, min(38, len(str(cell.value)) * 2 + 2))


def _add_dropdown(sheet, column, source, *, strict=True):
    validation = DataValidation(type="list", formula1=source, allow_blank=True, showErrorMessage=strict)
    sheet.add_data_validation(validation)
    validation.add(f"{column}2:{column}{MAX_ROWS + 1}")


def _add_recipe_choices(workbook, recipe_materials):
    basic = workbook["菜谱基本信息"]
    details = workbook["配方明细"]
    _add_dropdown(basic, "B", '"' + ",".join(MEALS.values()) + '"')
    _add_dropdown(basic, "C", '"' + ",".join(SLOTS.values()) + '"')
    _add_dropdown(basic, "E", '"是,否"')
    _add_dropdown(details, "E", '"是,否"')
    workbook.defined_names.add(DefinedName("RecipeNames", attr_text=f"'菜谱基本信息'!$A$2:$A${MAX_ROWS + 1}"))
    _add_dropdown(details, "A", "=RecipeNames", strict=False)
    details.column_dimensions["B"].number_format = "@"
    if recipe_materials is None:
        return
    sheet = workbook.create_sheet("可用食材")
    sheet.append(["物料编号", "食材名称"])
    for row_no, (item_no, item_name) in enumerate(recipe_materials, 2):
        sheet.append([item_no, item_name])
        for cell in sheet[row_no]:
            cell.data_type = "s"
            cell.number_format = "@"
    _format_table(sheet)
    if recipe_materials:
        workbook.defined_names.add(DefinedName("RecipeMaterialNumbers", attr_text=f"'可用食材'!$A$2:$A${sheet.max_row}"))
        # 下载后新建的物料也可手工填写编号，实际引用由服务端校验。
        _add_dropdown(details, "B", "=RecipeMaterialNumbers", strict=False)


def build_archive(
    kind: str, tables: dict[str, list[dict]] | None = None, *,
    recipe_materials: list[tuple[str, str]] | None = None,
) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, columns in SHEETS[kind]:
        sheet = workbook.create_sheet(title)
        sheet.append([label for _, label in columns])
        for row_no, row in enumerate((tables or {}).get(title, []), 2):
            values = []
            for key, _ in columns:
                value = row.get(key)
                if isinstance(value, bool):
                    value = ("已确认" if value else "待校准") if key == "is_formula_confirmed" else "是" if value else "否"
                elif key in {"meal_type", "slot_type"}:
                    value = (MEALS if key == "meal_type" else SLOTS).get(value, value)
                elif key in {"edible_rate", "loss_rate"} and value is not None:
                    value = Decimal(str(value)) * 100
                if isinstance(value, Decimal):
                    value = str(value)
                values.append(value)
            sheet.append(values)
            # 所有字符串强制为文本，防止用户备注等被 Excel 当作公式执行。
            for cell in sheet[row_no]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                    cell.number_format = "@"
        _format_table(sheet)
    if kind == "recipe":
        _add_recipe_choices(workbook, recipe_materials)
    notes = workbook.create_sheet("填写说明")
    instructions = [
        "保留工作表名称、表头及所有列。系统导入可编辑列。",
        "填写全部必填项。可选项留空表示清空，0是有效值。是否类字段填写“是”或“否”。",
        "整批数据通过预览后即可确认导入。文件不超过5MB，每个工作表最多10000行。",
    ]
    if kind == "recipe":
        instructions += [
            "菜谱按名称匹配，同名更新，新名称新增。菜谱改名请在页面完成。",
            "菜谱名称、适用餐次、菜品类别、是否启用为必填项。导入的菜谱适用全部人群。",
            "在配方明细中选择或填写与基本信息一致的菜谱名称，每种食材填写一行。",
            "配方明细的菜谱名称、物料编号、每人净用量（g/人）、是否调味料为必填项。明细按文件行序保存。",
            "可在可用食材表按名称查找编号，或从物料编号下拉选择。食材须已有营养档案，同一道菜的编号须唯一。",
            "提供明细时完整替换对应菜谱的配方。只填写基本信息时保留已有配方。清空配方请在页面操作。",
            "新增菜谱或变更食材、用量、调味料属性时，配方进入待校准状态。",
        ]
    else:
        instructions += [
            "食材按物料编号匹配，有档案则更新，无档案则新增。物料须已存在。",
            "物料编号、食材分类、可食率、损耗率、采购取整步长、库存单位折合千克、是否启用为必填项。",
            "营养值按每100克可食部分填写。参考采购价按元/kg填写。",
            "可食率和损耗率以百分数填写，例如80或80%。可食率须大于0。",
            "库存单位折合千克表示一个库存基本单位对应的千克数。系统将采购价换算为库存单位价格，精确到分。",
        ]
    for text in instructions:
        notes.append([text])
    notes.column_dimensions["A"].width = 125
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()
