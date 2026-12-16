"""生产项目货品导入预检，按编码匹配已启用的货品档案。"""
from collections import defaultdict
from datetime import datetime, time
from decimal import Decimal
from io import BytesIO
from itertools import batched
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import quote_sheetname
from openpyxl.utils.datetime import from_excel
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import BaseModel, Field, ValidationError, field_validator
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.inventory.public import find_active_items_by_numbers

from .xlsx_import import open_import_workbook
from .schemas import NewProductionItem
from app.modules.dictionary.service import service as dictionaries

SHEET = "货品清单"
LEGACY_HEADERS = ("货品编码", "计划数量", "货品材料", "热处理", "表面处理", "货品备注")
CATALOG_HEADERS = (*LEGACY_HEADERS, "货品名称", "计量单位编码", "规格")
TYPE_HEADERS = (*CATALOG_HEADERS, "货品类型")
HEADERS = (*TYPE_HEADERS, "交付时间", "优先级")
DROPDOWN_HEADERS = {f"{name} ▼": name for name in ("计量单位编码", "货品类型", "优先级")}
PROCESSING_TYPES = {"自制": "in_house", "委外": "outsourced", "采购": "purchased"}
PRIORITIES = {"普通": "normal", "高": "high", "紧急": "urgent", "低": "low"}
ITEM_LOOKUP_BATCH_SIZE = 500
EXCEL_MAX_ROW = 1_048_576
FIELD_LABELS = {
    "item_no": "货品编码必填，最多 64 字",
    "planned_quantity": "计划数量须大于 0、不超过 1000000，最多 3 位小数",
    "material_name_snapshot": "货品材料最多 256 字",
    "heat_treatment_snapshot": "热处理最多 256 字",
    "surface_treatment_snapshot": "表面处理最多 500 字",
    "product_note": "货品备注最多 4000 字",
    "item_name": "货品名称最多 128 字",
    "unit_code": "计量单位编码最多 64 字",
    "specification": "规格最多 128 字",
    "processing_type_code": "货品类型请选择自制、委外或采购",
    "due_at": "交付时间请填写有效日期（年-月-日）",
    "priority_code": "优先级请选择普通、高、紧急或低",
}


class ImportProduct(BaseModel):
    item_no: str = Field(min_length=1, max_length=64)
    planned_quantity: Decimal = Field(gt=0, le=1000000, decimal_places=3)
    material_name_snapshot: str = Field(max_length=256)
    heat_treatment_snapshot: str = Field(max_length=256)
    surface_treatment_snapshot: str = Field(max_length=500)
    product_note: str = Field(max_length=4000)
    item_name: str = Field(default="", max_length=128)
    unit_code: str = Field(default="", max_length=64)
    specification: str = Field(default="", max_length=128)
    processing_type_code: str = "in_house"
    due_at: datetime | None = None
    priority_code: str = "normal"

    @field_validator("due_at", mode="before")
    @classmethod
    def delivery_date(cls, value):
        if not value:
            return None
        if isinstance(value, datetime):
            if value.time() != time.min:
                raise ValueError("请仅填写日期")
            day = value.date()
        else:
            day = datetime.strptime(value.replace("/", "-"), "%Y-%m-%d").date()
        if day.year < 1900:
            raise ValueError("日期超出范围")
        return datetime.combine(day, time(23, 59), ZoneInfo("Asia/Shanghai"))

    @field_validator("priority_code")
    @classmethod
    def priority(cls, value: str) -> str:
        if value and value not in PRIORITIES:
            raise ValueError("优先级无效")
        return PRIORITIES[value or "普通"]

    @field_validator("processing_type_code")
    @classmethod
    def processing_type(cls, value: str) -> str:
        if not value:
            return "in_house"
        if value not in PROCESSING_TYPES:
            raise ValueError("货品类型无效")
        return PROCESSING_TYPES[value]


def _mark_dropdown(cell):
    cell.value = f"{cell.value} ▼"
    cell.font = Font(bold=True, color="176143")
    cell.fill = PatternFill("solid", fgColor="E2F4E9")


def import_template(unit_options=()) -> bytes:
    unit_options = list(unit_options)
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET
    sheet.append(HEADERS)
    sheet.freeze_panes = "A2"
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E8F0FA")
    for column, width in zip("ABCDEFGHIJKL", (28, 14, 24, 24, 30, 38, 28, 20, 28, 16, 18, 16), strict=True):
        sheet.column_dimensions[column].width = width
    sheet.column_dimensions["A"].number_format = "@"
    sheet.column_dimensions["H"].number_format = "@"
    sheet.column_dimensions["K"].number_format = "yyyy-mm-dd"
    help_sheet = book.create_sheet("填写说明")
    help_sheet.append(["已有货品填写编码和计划数量即可。新货品另填名称和启用的计量单位编码，规格选填。"])
    help_sheet.append(["编码列使用文本以保留前导零，计划数量大于 0 且不超过 1000000，最多 3 位小数。"])
    help_sheet.append(["每行生成一条待保存的产品明细。"])
    help_sheet.append(["绿色表头的 ▼ 表示该列可下拉选择。选中表头下方的单元格，点击右侧箭头即可选择。"])
    help_sheet.append(["单位字典变更后请重新下载模板。导入时系统会再次校验当前启用的单位。"])
    help_sheet.append(["已有货品填写名称、单位或规格时须与档案一致。"])
    help_sheet.column_dimensions["A"].width = 100
    unit_sheet = book.create_sheet("计量单位")
    unit_sheet.append(["计量单位编码", "计量单位名称"])
    for unit in unit_options:
        unit_sheet.append([unit["item_code"], unit["item_name"]])
    unit_sheet.column_dimensions["A"].width = 24
    unit_sheet.column_dimensions["B"].width = 24
    unit_sheet.freeze_panes = "A2"
    if unit_options:
        _mark_dropdown(sheet["H1"])
        help_sheet.append(["H 列计量单位编码来自下载时启用的计量单位，编码和名称见「计量单位」工作表。"])
        reference = f"{quote_sheetname(unit_sheet.title)}!$A$2:$A${len(unit_options) + 1}"
        book.defined_names.add(DefinedName("MesUnitCodes", attr_text=reference))
        validation = DataValidation(type="list", formula1="=MesUnitCodes", allow_blank=True)
        validation.showErrorMessage = True
        validation.errorStyle = "stop"
        validation.errorTitle = "计量单位编码无效"
        validation.error = "请从下拉列表选择单位编码，或查看计量单位工作表。"
        validation.showInputMessage = True
        validation.promptTitle = "计量单位编码"
        validation.prompt = "新货品必填，请从下拉列表选择。"
        sheet.add_data_validation(validation)
        validation.add(f"H2:H{EXCEL_MAX_ROW}")
    else:
        help_sheet.append(["当前没有启用的计量单位，请先维护单位字典后重新下载模板。"])
    help_sheet.append(["J 列货品类型可选自制、委外或采购，留空按自制导入。选择采购不会自动生成采购单。"])
    help_sheet.append(["K 列交付时间选填，格式为年-月-日，按当日北京时间 23:59 交付。也可在导入预览中选择日期。"])
    help_sheet.append(["L 列优先级可选普通、高、紧急或低，留空按普通导入。"])
    for column, options, field in (("J", PROCESSING_TYPES, "processing_type_code"), ("L", PRIORITIES, "priority_code")):
        header = sheet[f"{column}1"]
        choices = DataValidation(type="list", formula1='"' + ",".join(options) + '"',
                                 allow_blank=True, showErrorMessage=True, errorStyle="stop")
        choices.errorTitle = f"{header.value}无效"
        choices.error = FIELD_LABELS[field]
        _mark_dropdown(header)
        sheet.add_data_validation(choices)
        choices.add(f"{column}2:{column}{EXCEL_MAX_ROW}")
    dates = DataValidation(type="date", operator="between", formula1="1", formula2="2958465",
                           allow_blank=True, showErrorMessage=True, errorStyle="stop", showInputMessage=True)
    dates.promptTitle = "交付时间"
    dates.prompt = "请选择或输入日期，如 2026-12-31。留空可在导入预览中选择。"
    dates.error = FIELD_LABELS["due_at"]
    sheet.add_data_validation(dates)
    dates.add(f"K2:K{EXCEL_MAX_ROW}")
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def parse_import(content: bytes):
    book = open_import_workbook(content)
    try:
        if SHEET not in book.sheetnames:
            raise AppException("缺少货品清单工作表，请使用生产工单的货品导入模板", 422)
        sheet = book[SHEET]
        columns = sheet.max_column
        if columns not in (len(HEADERS), len(TYPE_HEADERS), len(CATALOG_HEADERS), len(LEGACY_HEADERS)) or not sheet.max_row or sheet.max_row > EXCEL_MAX_ROW:
            raise AppException("货品清单的行列格式无效，请使用系统货品模板", 422)
        rows = sheet.iter_rows(max_row=sheet.max_row, max_col=columns)
        headers = HEADERS[:columns]
        if tuple(DROPDOWN_HEADERS.get(cell.value, cell.value) for cell in next(rows)) != headers:
            raise AppException("货品清单的列名或顺序不正确，请使用系统模板", 422)
        lines, errors = [], []
        for row_no, cells in enumerate(rows, 2):
            if all(cell.value is None for cell in cells):
                continue
            values = ["" if cell.value is None else str(cell.value).strip() for cell in cells]
            if not any(values):
                continue
            if any(cell.data_type in {"f", "e"} for cell in cells):
                errors.append(dict(row_no=row_no, message="请将公式或 Excel 错误值改为实际数值或文本"))
                continue
            if columns == len(HEADERS):
                # 只设置列格式的工作簿可能仍以 Excel 序列号返回日期。
                raw = cells[10].value
                if isinstance(raw, datetime):
                    values[10] = raw
                elif type(raw) in (int, float) and 1 <= raw <= 2958465:
                    try:
                        values[10] = from_excel(raw, book.epoch)
                    except OverflowError:
                        pass
            try:
                lines.append((row_no, ImportProduct(**dict(zip(list(FIELD_LABELS)[:columns], values, strict=True)))))
            except ValidationError as error:
                messages = [FIELD_LABELS[item["loc"][0]] for item in error.errors()]
                errors.append(dict(row_no=row_no, message="；".join(messages)))
        if not lines and not errors:
            raise AppException("货品清单没有可导入的内容", 422)
        return lines, errors
    except AppException:
        raise
    except Exception as error:
        raise AppException("无法读取货品清单，请使用系统提供的 .xlsx 模板", 422) from error
    finally:
        book.close()


async def preview_import(content: bytes, user=None):
    lines, errors = await run_in_threadpool(parse_import, content)
    if not lines:
        return dict(items=[], errors=errors)
    numbers = dict.fromkeys(line.item_no.lower() for _, line in lines)
    by_number = defaultdict(list)
    valid_units = set()
    async with get_session_context() as session:
        for batch in batched(numbers, ITEM_LOOKUP_BATCH_SIZE):
            for match in await find_active_items_by_numbers(session, list(batch)):
                by_number[match["item_no"].strip().lower()].append(match)
        if any(line.item_name and line.unit_code and not by_number[line.item_no.lower()] for _, line in lines):
            units = await dictionaries.options_in_session(session, ["md_unit"])
            valid_units = {row["item_code"] for row in units.get("md_unit", [])}
    items = []
    new_specs = {}
    for row_no, line in lines:
        candidates = by_number[line.item_no.lower()]
        if len(candidates) > 1:
            errors.append(dict(row_no=row_no, message=f"货品编码 {line.item_no} 匹配到多个货品，请核对档案"))
            continue
        if not candidates:
            if user is not None and "inventory_product:create" not in user.permissions:
                problem = "未找到已启用的货品，新增档案需要物料新增权限"
            elif not line.item_name:
                problem = "未找到已启用的货品，请填写新货品名称和有效计量单位编码"
            elif line.unit_code not in valid_units:
                problem = "的计量单位编码为空或未启用，请从模板的计量单位下拉列表选择"
            else:
                draft = NewProductionItem(item_no=line.item_no, item_name=line.item_name,
                    unit_code=line.unit_code, specification=line.specification or None)
                previous = new_specs.setdefault(line.item_no.lower(), draft)
                if previous != draft:
                    errors.append(dict(row_no=row_no, message=f"货品编码 {line.item_no} 的名称、规格或单位不一致"))
                    continue
                items.append(dict(**line.model_dump(mode="json", exclude={"item_name", "unit_code", "specification"}),
                    row_no=row_no, product_item_id=None, item_name=draft.item_name, unit_code=draft.unit_code,
                    specification=draft.specification, is_new=True))
                continue
            errors.append(dict(row_no=row_no, message=f"货品编码 {line.item_no} {problem}"))
            continue
        item = candidates[0]
        if ((line.item_name and line.item_name != item["item_name"]) or
            (line.unit_code and line.unit_code != item["unit_code"]) or
            (line.specification and line.specification != (item["specification"] or ""))):
            errors.append(dict(row_no=row_no, message=f"货品编码 {line.item_no} 与已有档案名称、规格或单位不一致"))
            continue
        items.append(dict(**line.model_dump(mode="json", exclude={"item_no", "item_name", "unit_code", "specification"}), row_no=row_no, is_new=False,
            product_item_id=str(item["id"]), item_no=item["item_no"], item_name=item["item_name"],
            specification=item["specification"], unit_code=item["unit_code"]))
    return dict(items=items, errors=sorted(errors, key=lambda row: row["row_no"]))
