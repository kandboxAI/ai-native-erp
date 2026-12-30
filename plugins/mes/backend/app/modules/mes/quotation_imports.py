"""询价模板及受限解析；只预检，不写库，不执行工作簿公式。"""
import re
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import ValidationError
from app.core.exceptions import AppException
from .quotation_schemas import QuotationLineBody
from .xlsx_import import open_import_workbook

SIX_HEADERS = ("图号", "描述", "数量", "客户材料", "表面处理", "客户备注")
LEGACY_HEADERS = (*SIX_HEADERS[:-1], "重量（kg）", SIX_HEADERS[-1])
BASE_HEADERS = (*SIX_HEADERS, "热处理")
TIER_HEADERS = (*BASE_HEADERS, "数量2", "数量3", "数量4", "数量5", "附加项目")
HEADERS = (*TIER_HEADERS, "成品尺寸（mm）")
MAX_ROWS = 500
SHEET = "货品清单"


def import_template():
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET
    sheet.append(HEADERS)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = "A1:M501"
    sheet.sheet_view.showGridLines = True
    edge = Side(style="thin", color="B8C6D8")
    cell_border = Border(left=edge, right=edge, top=edge, bottom=edge)
    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor="2366A8")
        cell.font = Font(name="微软雅黑", bold=True, color="FFFFFF")
        cell.alignment = Alignment(vertical="center")
        cell.border = cell_border
    sheet.row_dimensions[1].height = 28
    for row in sheet.iter_rows(min_row=2, max_row=501, max_col=len(HEADERS)):
        for cell in row:
            cell.font = Font(name="微软雅黑", size=11, color="2366A8")
            cell.border = cell_border
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            cell.number_format = "0.###" if cell.column in (3, 8, 9, 10, 11) else "@"
    for key, width in zip("ABCDEFGHIJKLM", (28, 36, 16, 24, 36, 42, 32, 14, 14, 14, 14, 36, 26), strict=True):
        sheet.column_dimensions[key].width = width
    validation = DataValidation(type="decimal", operator="greaterThan", formula1="0", allow_blank=True)
    validation.errorTitle = "请核对数量"
    validation.error = "数量应大于 0，请填写实际数值。"
    validation.showErrorMessage = True
    sheet.add_data_validation(validation)
    validation.add("C2:C501")
    extra = DataValidation(type="decimal", operator="greaterThan", formula1="0", allow_blank=True, showErrorMessage=True)
    sheet.add_data_validation(extra)
    extra.add("H2:K501")
    instructions = book.create_sheet("填写说明")
    for row in [
        ("填写说明", "只导入“货品清单”页，第 1 行列名和顺序不要修改。"),
        ("必填", "图号、描述、数量、客户材料。热处理、表面处理和客户备注可留空。"),
        ("客户备注", "填写客户对本项货品的补充要求，最多 1000 字；与工程内部说明分开保存。"),
        ("成品尺寸（mm）", "可选。按长×宽×高填写，如 120×80×12，或填写外径如 Φ30。仅供图纸审核，不能填写毛坯尺寸。"),
        ("数量", "数量大于 0，最多 3 位小数，不超过 1000000。"),
        ("图号", "按文本填写以保留前导零；同图号可分行写不同数量，数量档要求须一致。首个货品数量为主档，最多五档、500 行，不填写公式。"),
        ("分行报价", "同图号可另写一行，客户备注填写启用的附加项目名称或识别别名。预览中确认用途，附加项目行不计入数量档。"),
        ("附加项目", "填写启用的项目名称，如 模具费、检测费。每项只计一次，金额由工程填写。"),
        ("文件配对", "图号 00123 对应 00123.pdf、00123.stp、00123.igs 或 00123.sldprt 等原件；可先导 Excel，也可先传图纸。"),
        ("示例（不要复制到正式业务）", "图号 00123，描述为连接板，数量 10，客户材料 AL6082，表面处理为阳极氧化。"),
    ]:
        instructions.append(row)
    instructions.column_dimensions["A"].width = 28
    instructions.column_dimensions["B"].width = 100
    for row in instructions:
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def inspect_import(content, options=()):
    codes = {}
    for option in options:
        for label in [option["item_name"], *(option.get("import_aliases") or [])]:
            key = label.strip().casefold()
            if key in codes and codes[key] != option["item_code"]:
                codes[key] = None
            else:
                codes[key] = option["item_code"]
    labels_by_code = {o["item_code"]: o["item_name"] for o in options}
    book = open_import_workbook(content)
    try:
        if SHEET not in book.sheetnames and len(book.worksheets) != 1:
            raise AppException("缺少“货品清单”工作表，请使用固定模板", 422)
        sheet = book[SHEET] if SHEET in book.sheetnames else book.worksheets[0]
        if sheet.max_column not in (len(HEADERS), len(TIER_HEADERS), 7, 6) or not sheet.max_row or sheet.max_row > MAX_ROWS+1:
            raise AppException("请使用系统下载的货品模板，最多导入 500 项货品", 422)
        header = tuple(str(cell.value or "").strip() for cell in next(sheet.iter_rows(min_row=1, max_row=1)))
        if header not in (HEADERS, TIER_HEADERS, BASE_HEADERS, SIX_HEADERS, LEGACY_HEADERS):
            raise AppException(f"列名或顺序不正确，请按：{'、'.join(HEADERS)}填写", 422)
        items, errors = [], []
        total = 0
        for row_no, cells in enumerate(sheet.iter_rows(min_row=2, max_col=len(header)), 2):
            if header == LEGACY_HEADERS:
                cells = (*cells[:5], cells[-1])
            if all(cell.value is None or str(cell.value).strip() == "" for cell in cells):
                continue
            total += 1
            if any(cell.data_type in {"f", "e"} for cell in cells):
                errors.append(dict(row_no=row_no, message="不支持公式或 Excel 错误值，请粘贴为实际数值/文本"))
                continue
            values = [cell.value for cell in cells]
            number, description, quantity, material, treatment, note = values[:6]
            heat = values[6] if len(values) >= 7 else None
            def text(value):
                return "" if value is None else str(value).strip()
            names = [v.strip() for v in re.split(r"[,，、;；\n]", text(values[11])) if v.strip()] if len(values) >= 12 else []
            unknown = [name for name in names if not codes.get(name.casefold())]
            if unknown:
                errors.append(dict(row_no=row_no, message="未启用或未知附加项目（请检查名称和别名是否唯一）：" + "、".join(unknown)))
                continue
            tiers = [v for v in values[7:11] if text(v)]
            requested = [codes[name.casefold()] for name in names]
            if not all(text(value) for value in (number, description, material)):
                errors.append(dict(row_no=row_no, message="图号、描述、客户材料为必填项"))
                continue
            try:
                value = QuotationLineBody(drawing_no=text(number), quantity=quantity, description=text(description),
                    quantity_tiers=tiers, requested_item_codes=list(dict.fromkeys(requested)),
                    customer_dimensions=text(values[12]) if header == HEADERS else "",
                    customer_material=text(material), surface_treatment=text(treatment), heat_treatment=text(heat), note=text(note))
                item = value.model_dump(mode="json", exclude={"id", "files", "confirm_recognition_id"})
                if header != HEADERS:
                    item.pop("customer_dimensions")
                item["requested_item_names"] = [labels_by_code[code] for code in item["requested_item_codes"]]
                if len(values) < 7:
                    item.pop("heat_treatment")  # 老模板没有此列，合并时保留已有要求。
                # 保留原始行，预览与手动合并共用同一套用途识别和跨行校验。
                items.append(dict(row_no=row_no, **item))
            except ValidationError as error:
                labels = {"quantity_tiers": "数量档最多五档，数量须为有效正数", "quantity": "数量须大于 0、最多 3 位小数且不超过 1000000", "note": "客户备注最多 1000 字",
                    "heat_treatment": "热处理最多 256 字", "surface_treatment": "表面处理最多 500 字"}
                labels["customer_dimensions"] = "成品尺寸最多 128 字"
                messages = list(dict.fromkeys("同图号数量档重复或无效" if not item["loc"] else labels.get(str(item["loc"][0]), f"{item['loc'][0]} 内容超长或格式不正确") for item in error.errors()))
                errors.append(dict(row_no=row_no, message="；".join(messages)))
        if not items and not errors:
            raise AppException("Excel 中没有货品，请从第 2 行开始填写", 422)
        return dict(items=items, errors=errors, total_rows=total, additional_item_options=[
            {k: o[k] for k in ("item_code", "item_name", "import_aliases") if k in o} for o in options])
    except AppException:
        raise
    except Exception as error:
        # read_only worksheets parse XML lazily, after load_workbook returned.
        raise AppException("Excel 内容损坏或格式不正确，请重新使用系统模板填写", 422) from error
    finally:
        book.close()
