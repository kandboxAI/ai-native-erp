from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill


def build_ledger_workbook(records: list[dict], overview: dict) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "进货电子台账"
    headers = [
        "日期", "入库单号", "状态", "供应商", "食材", "批次", "数量(kg)", "金额(元)",
        "生产日期", "有效期至", "发票", "产品合格证", "肉类检疫证", "资料状态",
    ]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2563EB")
        cell.alignment = Alignment(horizontal="center")
    for record in records:
        for index, line in enumerate(record["lines"]):
            sheet.append(
                [
                    record["business_date"] if index == 0 else "",
                    record["order_no"] if index == 0 else "",
                    record["status_code"] if index == 0 else "",
                    record.get("supplier_name") if index == 0 else "",
                    line["item_name"],
                    line.get("lot_no") or "",
                    float(line["quantity_kg"]),
                    float(line["amount"]) if line.get("amount") is not None else None,
                    line.get("production_date") or "",
                    line.get("expiry_date") or "",
                    "已上传" if record["documents"]["invoice"] else "缺失",
                    "已上传" if record["documents"]["quality_certificate"] else "缺失",
                    "已上传" if record["documents"]["quarantine_certificate"] else ("不适用" if not record["has_meat"] else "缺失"),
                    "完整" if record["document_status"] == "complete" else "待补资料",
                ]
            )
    sheet.freeze_panes = "A2"
    widths = [12, 20, 10, 20, 18, 16, 12, 14, 12, 12, 12, 14, 14, 12]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(64 + index)].width = width

    trend = workbook.create_sheet("月度用量趋势")
    trend.append(["日期", "进货量(kg)", "消耗量(kg)", "近7个有效日均值(kg)", "波动比例", "是否异常", "采购金额(元)"])
    for cell in trend[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="059669")
    for row in overview["daily"]:
        trend.append(
            [
                row["date"],
                float(row["inbound_quantity_kg"]),
                float(row["usage_quantity_kg"]),
                float(row["usage_average_kg"]),
                float(row["fluctuation_ratio"]),
                "是" if row["is_usage_anomaly"] else "否",
                float(row["purchase_amount"]),
            ]
        )
    trend.freeze_panes = "A2"
    for column, width in zip("ABCDEFG", [12, 14, 14, 22, 12, 12, 16]):
        trend.column_dimensions[column].width = width
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
