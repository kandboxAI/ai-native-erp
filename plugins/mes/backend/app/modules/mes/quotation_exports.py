"""把对客询价字段填入英文报价模板。"""
from collections import defaultdict
from copy import copy
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter as letter
import re

from app.framework.datetime_local import to_local_datetime

from .shipment_english_forms import expand_detail


TEMPLATE = Path(__file__).parent / "template" / "quotation_template.xlsx"
FIRST_DETAIL = 13
TEMPLATE_LAST_DETAIL = 18
TEMPLATE_TOTAL_ROW = 21
TEMPLATE_LAST_ROW = 62
TEMPLATE_SIGNATURE_ROW = 40
PREVIEW_STATUS = {
    "voided": "VOID · 已作废，仅供存档",
    "review": "INTERNAL PREVIEW · 待初审",
    "sales_adjustment": "INTERNAL PREVIEW · 待业务补充报价",
    "final_review": "INTERNAL PREVIEW · 待复审",
}


def write_text(sheet, address, value):
    cell = sheet[address]
    cell.value = value
    cell.data_type = "s"  # 客户文本不能成为 Excel 公式。


def remove_rows(sheet, first_row, count):
    last_row = first_row + count - 1
    affected_merges = [copy(merge) for merge in sheet.merged_cells.ranges if merge.min_row >= first_row]
    for merge in affected_merges:
        sheet.unmerge_cells(str(merge))

    sheet.delete_rows(first_row, count)
    for row in sorted(sheet.row_dimensions):
        if row < first_row:
            continue
        dimension = sheet.row_dimensions.pop(row)
        if row > last_row:
            dimension.index = row - count
            sheet.row_dimensions[dimension.index] = dimension
    for merge in affected_merges:
        if merge.min_row > last_row:
            merge.shift(row_shift=-count)
            sheet.merge_cells(str(merge))


def fill_header(sheet, data, contact_name, contact_phone):
    seller = sheet["A2"].value.strip()
    write_text(sheet, "A7", f"Quotation: {data['quote_no']}")
    sender = " / ".join(filter(None, (contact_name, seller)))
    write_text(sheet, "A11", f"TO: {data['customer_name_snapshot']}                       FROM:  {sender}")
    if contact_phone:
        for address in ("A4", "A9"):
            write_text(sheet, address, f"Phone:  {contact_phone}")
    created_at = data.get("created_at")
    date = to_local_datetime(datetime.fromisoformat(created_at)) if created_at else None
    date_text = date.strftime("%b, %d, %Y") if date else ""
    write_text(sheet, "G11", f"Rev.: R{data['revision']}   Date: {date_text}")
    if data["status_code"] != "quoted":
        write_text(sheet, "A10", PREVIEW_STATUS.get(data["status_code"], "INTERNAL PREVIEW · 报价未审核"))


def fill_detail(sheet, row, number, line, price):
    if number is not None:
        sheet[f"A{row}"] = number
    for column, field in (("B", "drawing_no"), ("C", "description"),
                          ("D", "customer_material"), ("E", "quoted_material")):
        write_text(sheet, f"{column}{row}", line[field])
    sheet[f"F{row}"] = Decimal(price["quantity"])
    if price["unit_price"] is not None:
        sheet[f"G{row}"] = Decimal(price["unit_price"])
    sheet[f"H{row}"] = f'=IF(COUNT(F{row}:G{row})=2,ROUND(F{row}*G{row},2),"")'
    remarks = [
        "Alternative quantity" if number is None else "",
        line.get("heat_treatment"),
        line.get("surface_treatment"),
        line.get("note"),
        f"Lead time: {line['lead_days']} days" if number is not None and line.get("lead_days") else "",
    ]
    write_text(sheet, f"I{row}", "\n".join(filter(None, remarks)))


def fill_totals(sheet, last_detail, item_count, adjustments, currency):
    # 同类型的逐货品和历史整单费用都计入一次。
    freight_key = ("freight", "")
    fees = defaultdict(Decimal)
    for item in adjustments.get("additional_items", []):
        key = freight_key if item["item_code"] == "freight" else (item["item_code"], item["item_name_snapshot"])
        fees[key] += Decimal(item["amount"])
    freight = fees.pop(freight_key, None)
    fee_rows = [(None, freight)] if freight is not None else []
    fee_rows.extend((label, amount) for (_, label), amount in fees.items())

    discount_row = last_detail + 1
    first_fee = discount_row
    next_item = item_count + 1
    discount = adjustments.get("discount")
    if discount is None:
        remove_rows(sheet, discount_row, 1)
    else:
        sheet[f"A{discount_row}"] = next_item
        sheet[f"F{discount_row}"] = -Decimal(discount["quantity"])
        sheet[f"G{discount_row}"] = Decimal(discount["unit_price"])
        sheet[f"H{discount_row}"] = f"=ROUND(-F{discount_row}*G{discount_row},2)"
        first_fee += 1
        next_item += 1

    if fee_rows:
        expand_detail(sheet, first_fee, len(fee_rows), "I")
    else:
        remove_rows(sheet, first_fee, 1)
    for index, (label, amount) in enumerate(fee_rows):
        row = first_fee + index
        if index:
            sheet.merge_cells(start_row=row, start_column=2, end_row=row, end_column=7)
        if label is not None:
            write_text(sheet, f"B{row}", label)
        sheet[f"A{row}"] = next_item + index
        sheet[f"H{row}"] = amount

    total_row = first_fee + len(fee_rows)
    currency_label = "EUROPEAN DOLLAR" if currency == "EUR" else currency
    write_text(sheet, f"A{total_row}", f"Total Amount ({currency_label})")
    if item_count:
        items = f"A{FIRST_DETAIL}:A{last_detail}"
        prices = f"G{FIRST_DETAIL}:G{last_detail}"
        amounts = f"H{FIRST_DETAIL}:H{last_detail}"
        fee_term = f"+SUM(H{first_fee}:H{total_row - 1})" if fee_rows else ""
        discount_term = f"-H{discount_row}" if discount else ""
        # 只有主数量行有序号。主数量有未报价货品时，合计留空。
        sheet[f"H{total_row}"] = (
            f'=IF(COUNTIFS({items},">0",{prices},"")>0,"",'
            f'ROUND(SUMIF({items},">0",{amounts}){fee_term}{discount_term},2))'
        )
    if currency != "EUR":
        sheet[f"H{total_row}"].number_format = '#,##0.00;[Red](#,##0.00)'
    return total_row


FEE_LABELS = {"tooling": "Tooling Cost", "freight": "Freight", "fixture": "Fixture Cost",
              "inspection": "Inspection Cost", "other": "Other Cost"}


def expand_prices(sheet, lines, charges, total_row):
    labels = {code: fee["item_name_snapshot"] for fees in charges.values() for code, fee in fees.items()}
    count = 1 + max((len(line.get("quantity_tiers", [])) for line in lines), default=0)
    extra = len(labels) + 2 * (count - 1)
    if not extra:
        return "I"
    merges = [copy(r) for r in sheet.merged_cells.ranges if r.max_col >= 6]
    for region in merges:
        sheet.unmerge_cells(str(region))
    sheet.insert_cols(6, extra)
    for region in merges:
        if region.min_col >= 6:
            region.min_col += extra
        region.max_col += extra
        sheet.merge_cells(str(region))
    end = letter(9 + extra)
    amount = letter(8 + extra)
    sheet.column_dimensions[end].width = sheet.column_dimensions["I"].width
    first = 6 + len(labels)
    qty, price = letter(first), letter(first + 1)
    headers = [FEE_LABELS.get(code, name) for code, name in labels.items()]
    headers += [title for i in range(1, count + 1) for title in (f"Qty {i}", "Unit Price")]
    for col, title in enumerate(headers, 6):
        sheet.column_dimensions[letter(col)].width = 17
        sheet.cell(12, col)._style = copy(sheet.cell(12, 7 + extra)._style)
        write_text(sheet, f"{letter(col)}12", title)
    sheet.column_dimensions[amount].width = 21
    write_text(sheet, f"{amount}12", "Amount (Qty 1)")
    for row, line in enumerate(lines, FIRST_DETAIL):
        fees = charges.get(str(line.get("id")), {})
        values = [fees.get(code, {}).get("amount") for code in labels]
        for tier in [line, *line.get("quantity_tiers", [])]:
            values.extend([tier["quantity"], tier["unit_price"]])
        styles = [copy(sheet.cell(row, c + extra)._style) for c in (6, 7)]
        for col in range(6, 8 + extra):
            cell = sheet.cell(row, col)
            cell._style = styles[0 if col >= first and (col-first) % 2 == 0 else 1]
            value = values[col-6] if col-6 < len(values) else None
            cell.value = Decimal(value) if value is not None else None
        term = f"+SUM(F{row}:{letter(first-1)}{row})" if labels else ""
        sheet[f"{amount}{row}"] = f'=IF(COUNT({qty}{row}:{price}{row})=2,ROUND({qty}{row}*{price}{row}{term},2),"")'
    for row in range(FIRST_DETAIL + len(lines), total_row + 1):
        cell = sheet[f"{amount}{row}"]
        if cell.data_type == "f":
            columns = {"H": amount, "G": price if row == total_row else letter(7 + extra), "F": letter(6 + extra)}
            cell.value = re.sub(r"([FGH])(?=\d)", lambda match: columns[match[1]], cell.value)
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.page_setup.orientation = "landscape"
    return end


def workbook(data, *, contact_name="", contact_phone=""):
    book = load_workbook(TEMPLATE, keep_links=False)
    sheet = book.active
    fill_header(sheet, data, contact_name, contact_phone)

    lines = data["lines"]
    detail_count = len(lines)
    reserved_rows = TEMPLATE_LAST_DETAIL - FIRST_DETAIL + 1
    if detail_count < reserved_rows:
        remove_rows(sheet, FIRST_DETAIL + detail_count, reserved_rows - detail_count)
    else:
        expand_detail(sheet, TEMPLATE_LAST_DETAIL, 1 + detail_count - reserved_rows, "I")

    row = FIRST_DETAIL
    for number, line in enumerate(lines, 1):
        fill_detail(sheet, row, number, line, line)
        row += 1

    adjustments = dict(data.get("adjustments") or {})
    charges = defaultdict(dict)
    for line in lines:
        for item in line.get("requested_items", []):
            if line.get("tooling_in_unit_price") and item["item_code"] == "tooling":
                continue
            charges[str(line["id"])][item["item_code"]] = item
    for item in adjustments.get("additional_items", []):
        if item.get("line_id"):
            charges[str(item["line_id"])][item["item_code"]] = item
    adjustments["additional_items"] = [i for i in adjustments.get("additional_items", []) if not i.get("line_id")]
    total_row = fill_totals(sheet, row - 1, len(lines), adjustments, data["currency"])
    end = expand_prices(sheet, lines, charges, total_row)

    # 行数改变时，签名和打印区域随合计移动。
    offset = total_row - TEMPLATE_TOTAL_ROW
    for image in sheet._images:
        if image.anchor._from.row >= FIRST_DETAIL:
            image.anchor._from.row += offset
            image.anchor.to.row += offset
    if contact_name:
        write_text(sheet, f"E{TEMPLATE_SIGNATURE_ROW + offset}", contact_name)
    sheet.print_area = f"A1:{end}{TEMPLATE_LAST_ROW + offset}"

    output = BytesIO()
    book.save(output)
    return output.getvalue()
