"""基于提供的记录本版式生成电梯日管控工作簿。"""

from copy import copy
from io import BytesIO
from pathlib import Path
from unicodedata import east_asian_width

from openpyxl import load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from app.modules.patrol.elevator_spec import DAILY_ITEMS, DAILY_RESULTS

TEMPLATE = Path(__file__).with_name("elevator_patrol_template.xlsx")


def _write(sheet, cell_ref, value):
    cell = sheet[cell_ref]
    cell.value = value
    cell.data_type = "s"
    return cell


def _append_field(sheet, cell_ref, value, width):
    cell = _write(sheet, cell_ref, f"{sheet[cell_ref].value}{value}")
    line_count = 0
    for line in cell.value.split("\n"):
        line_width = sum(2 if east_asian_width(char) in {"F", "W"} else 1 for char in line)
        line_count += max(1, (line_width + width - 1) // width)
    if line_count > 1:
        alignment = copy(cell.alignment)
        alignment.wrap_text = True
        cell.alignment = alignment
        current = sheet.row_dimensions[cell.row].height or sheet.sheet_format.defaultRowHeight
        sheet.row_dimensions[cell.row].height = max(current, 16 * line_count)


def _daily_book(start, end, identity, records, items_by_day, *, keep_remaining=False):
    book = load_workbook(TEMPLATE, keep_links=False)
    cover, daily, *unused = book.worksheets
    if not keep_remaining:
        for sheet in unused:
            book.remove(sheet)
    daily.title = "电梯日常巡查记录表"
    _write(cover, "A2", "（直梯日管控）")
    _append_field(cover, "A6", identity.org_name_snapshot, 40)
    _append_field(cover, "A7", identity.manager_name_snapshot, 40)
    _append_field(cover, "A8", identity.equipment_no_snapshot, 72)
    _append_field(cover, "A9", identity.ledger_no_snapshot, 72)
    _write(cover, "A10", f"记录时间　{start:%Y年%m月%d日} 至 {end:%Y年%m月%d日}")

    daily.unmerge_cells("E2:J2")
    daily.unmerge_cells("K2:AF2")
    daily.move_range("K2", cols=13)
    daily.merge_cells("E2:W2")
    daily.merge_cells("X2:AF2")
    _append_field(daily, "A2", identity.org_name_snapshot, 11)
    _append_field(daily, "E2", identity.equipment_no_snapshot, 46)
    month = f"{start:%Y年%m月}" if records else f"{start:%Y年%m月}\n本月无有效记录"
    _append_field(daily, "X2", month, 25)
    _write(daily, "A19", "巡查值班人员")

    for day_no in range(end.day + 1, 32):
        daily.cell(row=3, column=day_no + 1).value = None
    duty_row = daily.row_dimensions[19]
    for day, record in records:
        column = get_column_letter(day.inspection_date.day + 1)
        for row, key in enumerate(DAILY_ITEMS, start=4):
            item = items_by_day.get(day.id, {}).get(key)
            if item:
                _write(daily, f"{column}{row}", DAILY_RESULTS[item.result_code][1])
        name = record.inspector_name_snapshot
        _write(daily, f"{column}19", name).font = Font(name="宋体", size=9)
        # 日期列保持模板宽度，为值班人员姓名预留换行高度。
        duty_row.height = max(duty_row.height, min(409, 4 + 14 * ((len(name) + 1) // 2)))

    cover.print_area = "A1:J10"
    daily.print_area = "A1:AG20"
    for sheet in (cover, daily):
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 1 if sheet is cover else 0

    return book


def _bytes(book):
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def build_daily_workbook(start, end, identity, records, items_by_day):
    return _bytes(_daily_book(start, end, identity, records, items_by_day))


def build_safety_workbook(start, end, identity, records, items_by_day, cycles, cycle_items,
                          hazards, daily_links, cycle_links, hazard_events, cutoff, *, responsible_names=None):
    from collections import Counter
    from openpyxl.styles import Alignment, Border, Side
    from .elevator_cycle_spec import VALID_CYCLE_STATUSES, CYCLE_RESULTS, CYCLE_STATUSES, CYCLE_TYPES, HAZARD_STATUSES, RISK_LEVELS

    book = _daily_book(start, end, identity, records, items_by_day, keep_remaining=True)
    cover, daily, weekly_template, monthly_template, ledger, summary = book.worksheets
    _write(cover, "A2", "（日管控、周排查、月调度）")
    supplements = []

    def fit_row(sheet, row_no, columns, minimum=28):
        height = minimum
        for column in range(1, columns + 1):
            cell = sheet.cell(row_no, column)
            if cell.value is None:
                continue
            width = max(3, (sheet.column_dimensions[get_column_letter(column)].width or 13) - 1)
            lines = 0
            for line in str(cell.value).split("\n"):
                weighted = sum(2 if east_asian_width(char) in {"F", "W"} else 1 for char in line)
                lines += max(1, int((weighted + width - 1) // width))
            height = max(height, 8 + 15 * lines)
        sheet.row_dimensions[row_no].height = min(409, height)

    def put(sheet, reference, value, label=""):
        if isinstance(value, str) and len(value) > 120:
            number = len(supplements) + 1
            supplements.append((number, sheet.title, label or reference, value))
            value = value[:60] + f"\n详见补充明细第 {number} 项"
        cell = _write(sheet, reference, value) if isinstance(value, str) else sheet[reference]
        if not isinstance(value, str):
            cell.value = value
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        return cell

    for kind, template in (("weekly", weekly_template), ("monthly", monthly_template)):
        valid = [row for row in cycles if row.inspection_type_code == kind and row.status_code in VALID_CYCLE_STATUSES]
        for index, cycle in enumerate(valid or [None]):
            sheet = template if index == 0 else book.copy_worksheet(template)
            if cycle:
                iso = cycle.period_start.isocalendar()
                sheet.title = f"周排查_{iso.year}W{iso.week:02d}" if kind == "weekly" else f"月调度_{start:%Y%m}"
                period_text = f"{cycle.period_start} 至 {cycle.period_end}"
                put(sheet, "A2", f"检查周期 {period_text}\n检查日期 {cycle.inspection_date}　电梯 {cycle.elevator_name_snapshot}\n设备编号 {cycle.equipment_no_snapshot}\n检查人 {cycle.inspector_name_snapshot}　复核人 __________")
                sheet.row_dimensions[2].height = 70
                counts = Counter(item.result_code for item in cycle_items[cycle.id])
                for row_no, item in enumerate(cycle_items[cycle.id], start=4):
                    for column, value in (("B", item.category_snapshot), ("C", item.item_name_snapshot),
                        ("D", item.content_snapshot), ("E", CYCLE_RESULTS[item.result_code]),
                        ("F", item.issue_description or ""), ("G", ""), ("H", item.remark or "")):
                        put(sheet, f"{column}{row_no}", value, f"{item.item_name_snapshot} {column}")
                    fit_row(sheet, row_no, 8, minimum=32)
                total_row = 24 if kind == "weekly" else 29
                put(sheet, f"A{total_row}", f"合计：合格 {counts['qualified']} 项　不合格 {counts['unqualified']} 项　无此项 {counts['not_applicable']} 项")
            else:
                put(sheet, "A2", f"{start:%Y年%m月} 无有效{CYCLE_TYPES[kind]}记录")
            if kind == "weekly" and "A25:AF25" in {str(value) for value in sheet.merged_cells}:
                sheet.unmerge_cells("A25:AF25")
                sheet.merge_cells("A25:H25")
                put(sheet, "A25", "结果填写合格、不合格、无此项。纸质检查人与复核人手签。")
            sheet.print_area = f"A1:H{25 if kind == 'weekly' else 29}"
            sheet.print_title_rows = "1:3"
            sheet.sheet_properties.pageSetUpPr.fitToPage = True
            sheet.page_setup.orientation = "landscape"
            sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
            sheet.page_setup.fitToWidth = 1
            sheet.page_setup.fitToHeight = 0

    thin = Side(style="thin", color="808080")

    def table(sheet, values, columns):
        # 清除模板占位行，超过模板行数时继续扩展并重复标题。
        for row in sheet.iter_rows(min_row=3):
            for cell in row:
                cell.value = None
        for row_no, values_row in enumerate(values, start=3):
            for column, value in enumerate(values_row, start=1):
                cell = put(sheet, f"{get_column_letter(column)}{row_no}", value,
                           f"第 {row_no - 2} 条 {sheet.cell(2, column).value}")
                cell.font = Font(name="宋体", size=10)
                cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
            fit_row(sheet, row_no, columns)
        last = max(3, len(values) + 2)
        sheet.print_area = f"A1:{get_column_letter(columns)}{last}"
        sheet.print_title_rows = "1:2"
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.oddFooter.center.text = f"数据截止 {cutoff:%Y-%m-%d %H:%M:%S}　第 &P 页 / 共 &N 页"

    ledger_rows = []
    for number, hazard in enumerate(hazards, start=1):
        responsible_name = hazard.discoverer_name_snapshot or (responsible_names or {}).get(hazard.id, "")
        # 责任人员显示来源巡查账号姓名；其余整改和复查栏目由线下填写。
        ledger_rows.append([number, hazard.discovered_on.isoformat(), hazard.elevator_name_snapshot,
            hazard.description, RISK_LEVELS[hazard.risk_level_code], "", responsible_name, "", "", ""])
    table(ledger, ledger_rows or [["", "", "", "本月无已登记隐患", "", "", "", "", "", ""]], 10)

    by_id = {row.id: row for row in hazards}
    by_source = {}
    for link, parent_id in [*daily_links, *cycle_links]:
        if link.hazard_id in by_id:
            by_source.setdefault(parent_id, set()).add(link.hazard_id)

    summary_rows = []

    def add_summary(parent, label, counts, total, inspector, reviewer="", note=""):
        linked = by_source.get(parent.id, set())
        summary_rows.append([len(summary_rows) + 1, parent.inspection_date.isoformat(), label,
                             total, counts.get("qualified", 0), counts.get("unqualified", 0), len(linked), "",
                             inspector, reviewer, note])

    for day, record in records:
        answers = items_by_day.get(day.id, {})
        normal = sum(item.result_code == "normal" for item in answers.values())
        add_summary(day, "日管控", {"qualified": normal, "unqualified": len(answers) - normal}, len(answers),
                    record.inspector_name_snapshot, note="维修/已通知维修计入需关注项；隐患须人工登记")
    for cycle in cycles:
        if cycle.status_code in VALID_CYCLE_STATUSES:
            counts = Counter(item.result_code for item in cycle_items[cycle.id])
            add_summary(cycle, CYCLE_TYPES[cycle.inspection_type_code], counts, sum(counts.values()),
                        cycle.inspector_name_snapshot, "", f"无此项 {counts['not_applicable']} 项")
        else:
            summary_rows.append([len(summary_rows) + 1, cycle.inspection_date.isoformat(), CYCLE_TYPES[cycle.inspection_type_code],
                                 "—", "—", "—", "—", "", cycle.inspector_name_snapshot, "", CYCLE_STATUSES[cycle.status_code] + "，未计入正式检查"])
    missing_days = [str(number) for number in range(1, (min(end, cutoff.date()).day if cutoff.date() >= start else 0) + 1)
                    if start.replace(day=number) <= cutoff.date() and number not in {day.inspection_date.day for day, _ in records}]
    from datetime import timedelta
    from .elevator_cycle_spec import period
    observed_days = max(0, (min(end, cutoff.date()) - start).days + 1)
    weeks = sorted({period("weekly", start + timedelta(days=offset))[0] for offset in range(observed_days)})
    done_weeks = {row.period_start for row in cycles if row.inspection_type_code == "weekly" and row.status_code in VALID_CYCLE_STATUSES}
    missing_weeks = [f"{week:%m/%d}-{week + timedelta(days=6):%m/%d}" for week in weeks if week not in done_weeks]
    monthly_done = any(row.inspection_type_code == "monthly" and row.status_code in VALID_CYCLE_STATUSES for row in cycles)
    note = (f"本月无有效日记录日期：{', '.join(missing_days) or '无'}。"
            f"截至导出时，无有效周记录周期：{', '.join(missing_weeks) or '无'}。"
            f"月调度：{'已登记' if monthly_done else '无有效记录'}。"
            "整改及复查在线下登记，整改完成率栏留空。")
    summary_rows.append([len(summary_rows) + 1, f"{start} 至 {end}", "记录完整性", "", "", "", "", "", "", "", note])
    table(summary, summary_rows, 11)

    if supplements:
        detail = book.create_sheet("补充明细")
        detail.append(["序号", "来源表", "字段", "续行", "完整内容"])
        for number, sheet_name, label, value in supplements:
            for index in range(0, len(value), 120):
                detail.append([number, sheet_name, label, index // 120 + 1, value[index:index + 120]])
                detail.row_dimensions[detail.max_row].height = 88
                for cell in detail[detail.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
                    cell.alignment = Alignment(wrap_text=True, vertical="center")
        for col, width in zip("ABCDE", [8, 24, 30, 8, 70]):
            detail.column_dimensions[col].width = width
        detail.print_title_rows = "1:1"
        detail.print_area = f"A1:E{detail.max_row}"
        detail.sheet_properties.pageSetUpPr.fitToPage = True
        detail.page_setup.fitToWidth = 1
        detail.page_setup.fitToHeight = 0
    return _bytes(book)
