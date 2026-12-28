"""明细导出在原生 XLS 副本中填值，不重建工作簿、不插图、不写预览标记。"""
from datetime import date
from decimal import Decimal
from pathlib import Path

from .shipment_english_forms import decimal_text, labelled
from .shipment_export_templates import detail, english_unit, joined, total_of
from .shipment_xls import fill_template


TEMPLATE = Path(__file__).with_name("template")
INVOICE = "commercial_invoice"
PACKING = "packing_list"


def customer_workbook(snapshot, kind):
    paths = {INVOICE: TEMPLATE / "commercial_invoice.xls", PACKING: TEMPLATE / "packing_list.xls"}
    invoice = kind == INVOICE
    count = len(snapshot["goods"]) if invoice else sum(len(box["items"]) for box in snapshot["boxes"])

    def fields(title):
        values = header_values(snapshot, invoice, title)
        if invoice:
            values.update(invoice_values(snapshot))
        else:
            address = title.splitlines()[1].strip().partition(":")[2].strip()
            values.update(packing_values(snapshot, address))
        return values

    merges = None
    if not invoice:
        merges = []
        start = 11
        for box in snapshot["boxes"]:
            end = start + len(box["items"]) - 1
            merges.append((start, end))
            start = end + 1
    return fill_template(paths[kind].read_bytes(), 13 if invoice else 11, count, fields, merges)


def header_values(snapshot, invoice, title):
    header = snapshot["header"]
    export = header["export_details"]
    first, vat, right = ("C", "E", "I") if invoice else ("B", "D", "G")
    phone = export["seller_phone"]
    fields = {
        "A1": f"{title} {phone}".rstrip(),
        f"{first}3": header["buyer_name"], f"{first}4": header["buyer_address"],
        f"{first}5": export["buyer_contact"], f"{first}6": export["buyer_phone"],
        f"{first}7": joined(row["work_order_no"] for row in snapshot["goods"]),
        f"{vat}7": labelled("EORI/VAT", export["buyer_eori_vat"]),
        f"{right}3": labelled("CI No" if invoice else "No", export["invoice_no"]),
        f"{right}5": labelled("From", export["seller_contact"]), f"{right}6": labelled("Tel", phone),
        f"{right}7": labelled("Date", date.fromisoformat(snapshot["business_date"]).strftime("%Y/%m/%d")),
    }
    units = list(dict.fromkeys(english_unit(item) for item in snapshot["goods"]))
    if invoice and units != ["PCS"]:
        fields["G12"] = "QTY/ " + joined(units) if len(units) == 1 else "QTY"
    if not invoice and units != ["PCS"]:
        fields["G10"] = "QTY"
    return fields


def quantity(item, value):
    unit = english_unit(item)
    return Decimal(value) if not unit or unit == "PCS" else f"{decimal_text(value)} {unit}"


def box_size(box):
    length, width, height = (decimal_text(box[key]) for key in ("length_cm", "width_cm", "height_cm"))
    return f"L{length}* W{width}* H{height} CM"


def invoice_values(snapshot):
    goods, boxes = snapshot["goods"], snapshot["boxes"]
    seller = snapshot["header"]["export_details"]["seller_contact"]
    currency = goods[0]["currency"]
    total = 13 + len(goods)
    values = {
        f"A{total}": f"Total Amount ({'US DOLLAR' if currency == 'USD' else currency})",
        f"I{total}": total_of(goods, "amount"),
        f"A{total + 2}": f"ISSUED BY {seller}",
    }
    if boxes:
        values[f"D{total + 3}"] = (f"{boxes[0]['box_no']}: {box_size(boxes[0])}" if len(boxes) == 1
                                  else f"Cartons: {len(boxes)}")
        values[f"D{total + 4}"] = f"G.W.: {decimal_text(total_of(boxes, 'gross_weight_kg'))}kg"
    # 海关编码行和明细 F 列始终保留模板的空白。
    for row, item in enumerate(goods, 13):
        values.update({
            f"A{row}": item["line_no"], f"B{row}": item["drawing_no"], f"C{row}": detail(item),
            f"D{row}": item["drawing_no"], f"E{row}": item["material"],
            f"G{row}": Decimal(item["quantity"]), f"H{row}": Decimal(item["price"]),
            f"I{row}": Decimal(item["amount"]),
        })
    return values


def packing_values(snapshot, address):
    goods, boxes = snapshot["goods"], snapshot["boxes"]
    export = snapshot["header"]["export_details"]
    by_line = {item["line_no"]: item for item in goods}
    gross = decimal_text(total_of(boxes, "gross_weight_kg"))
    volume = sum(Decimal(box["length_cm"]) * Decimal(box["width_cm"]) * Decimal(box["height_cm"])
                 for box in boxes) / 1_000_000
    values = {}
    row = 11
    for box in boxes:
        values[f"A{row}"] = box["box_no"]
        values[f"B{row}"] = f"{box_size(box)},\nGross weight: {decimal_text(box['gross_weight_kg'])}kg"
        for entry in box["items"]:
            item = by_line[entry["line_no"]]
            values.update({
                f"C{row}": item["drawing_no"], f"D{row}": detail(item), f"E{row}": item["drawing_no"],
                f"F{row}": item["material"], f"G{row}": quantity(item, entry["quantity"]),
            })
            row += 1
    total = row
    unit = "Crate" if len(boxes) == 1 else "Crates"
    values[f"A{total}"] = f"Total of {len(boxes)} {unit}, {gross}kg and {volume:.3f}CBM"
    values[f"A{total + 1}"] = f"Pickup address: {address}\nContact Person: {export['seller_contact']}; {export['seller_phone']}"
    values[f"A{total + 2}"] = f"ISSUED BY {export['seller_contact']}"
    return values
