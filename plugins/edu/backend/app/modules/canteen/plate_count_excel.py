"""每日点盘数量导出；数值保留为数字，未报餐次与0盘分别显示。"""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


def build_plate_count_workbook(rows: list[dict]) -> bytes:
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("每日食堂点盘")
    sheet.freeze_panes = "A2"
    labels = ("供餐日期", "所属组织", "早餐（盘）", "午餐（盘）", "晚餐（盘）", "合计（盘）", "已报餐次", "记录状态")
    for index, width in enumerate((16, 28, 16, 16, 16, 16, 14, 14), 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    header = []
    for label in labels:
        cell = WriteOnlyCell(sheet, value=label)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="52647C")
        header.append(cell)
    sheet.append(header)
    for row in rows:
        values = [row["service_date"], row["org_name"], *[
            row[meal + "_count"] if row[meal + "_count"] is not None else "未填报"
            for meal in ("breakfast", "lunch", "dinner")
        ], row["total_count"], f"{row['reported_meals']}/3", "已归档" if row["is_archived"] else "当日记录"]
        cells = []
        for value in values:
            cell = WriteOnlyCell(sheet, value=value)
            if isinstance(value, str):
                cell.data_type = "s"
            cells.append(cell)
        sheet.append(cells)
    sheet.auto_filter.ref = f"A1:H{len(rows) + 1}"
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
