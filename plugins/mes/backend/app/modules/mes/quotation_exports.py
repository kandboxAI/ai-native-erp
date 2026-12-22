"""把对客询价字段填入英文报价模板。"""
from collections import defaultdict
from copy import copy
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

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


def workbook(data, *, contact_name="", contact_phone=""):
    book = load_workbook(TEMPLATE, keep_links=False)
    sheet = book.active
    fill_header(sheet, data, contact_name, contact_phone)

    lines = data["lines"]
    detail_count = sum(1 + len(line.get("quantity_tiers", [])) for line in lines)
    reserved_rows = TEMPLATE_LAST_DETAIL - FIRST_DETAIL + 1
    if detail_count < reserved_rows:
        remove_rows(sheet, FIRST_DETAIL + detail_count, reserved_rows - detail_count)
    else:
        expand_detail(sheet, TEMPLATE_LAST_DETAIL, 1 + detail_count - reserved_rows, "I")

    row = FIRST_DETAIL
    for number, line in enumerate(lines, 1):
        fill_detail(sheet, row, number, line, line)
        row += 1
        for tier in line.get("quantity_tiers", []):
            fill_detail(sheet, row, None, line, tier)
            row += 1

    total_row = fill_totals(sheet, row - 1, len(lines),
                            data.get("adjustments") or {}, data["currency"])

    # 行数改变时，签名和打印区域随合计移动。
    offset = total_row - TEMPLATE_TOTAL_ROW
    for image in sheet._images:
        if image.anchor._from.row >= FIRST_DETAIL:
            image.anchor._from.row += offset
            image.anchor.to.row += offset
    if contact_name:
        write_text(sheet, f"E{TEMPLATE_SIGNATURE_ROW + offset}", contact_name)
    sheet.print_area = f"A1:I{TEMPLATE_LAST_ROW + offset}"

    output = BytesIO()
    book.save(output)
    return output.getvalue()
