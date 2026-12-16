"""验证批量预检保留数量和制造要求，并提示无法唯一匹配的行。"""
import asyncio
from datetime import datetime
from contextlib import asynccontextmanager
from io import BytesIO
from uuid import uuid4
from types import SimpleNamespace

from openpyxl import load_workbook

from app.modules.mes import production_product_imports as imports


def workbook(rows):
    book = load_workbook(BytesIO(imports.import_template()))
    sheet = book[imports.SHEET]
    for row_no, row in enumerate(rows, 2):
        for column, value in enumerate(row, 1):
            sheet.cell(row_no, column, value)
    output = BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()


def test_preview_resolves_exact_codes_and_keeps_fields_per_row(monkeypatch):
    item_id = uuid4()

    @asynccontextmanager
    async def session():
        yield None

    async def find(_, codes):
        assert codes == ["0007", "unknown", "dup"]
        first = dict(id=item_id, item_no="0007", item_name="连接板", specification=None, unit_code="pcs")
        return [first, {**first, "item_no": "dup"}, {**first, "item_no": "DUP"}]

    monkeypatch.setattr(imports, "get_session_context", session)
    monkeypatch.setattr(imports, "find_active_items_by_numbers", find)
    data = asyncio.run(imports.preview_import(workbook([
        ("0007", 2.125, "45钢", "调质", "发黑", "逐件包装"),
        ("UNKNOWN", 1),
        ("DUP", 2),
        ("0007", 5),
        ("0007", "=10+2"),
    ])))
    first, second = data["items"]
    assert (first["product_item_id"], first["item_no"], first["planned_quantity"]) == (str(item_id), "0007", "2.125")
    assert (first["heat_treatment_snapshot"], first["surface_treatment_snapshot"], first["product_note"]) == ("调质", "发黑", "逐件包装")
    assert (second["row_no"], second["planned_quantity"], second["product_note"]) == (5, "5", "")
    assert [row["row_no"] for row in data["errors"]] == [3, 4, 6]
    assert "未找到" in data["errors"][0]["message"]
    assert "多个" in data["errors"][1]["message"]
    assert "公式" in data["errors"][2]["message"]


def test_quantity_validation():
    lines, errors = imports.parse_import(workbook([("001", 0), ("002", 1.2345)]))
    assert not lines and len(errors) == 2
    assert all("计划数量" in row["message"] for row in errors)


def test_template_unit_dropdown_uses_supplied_active_dictionary_values():
    book = load_workbook(BytesIO(imports.import_template([
        {"item_code": "piece", "item_name": "件"},
        {"item_code": "kg", "item_name": "千克"},
    ])))
    assert list(book["计量单位"].values) == [
        ("计量单位编码", "计量单位名称"), ("piece", "件"), ("kg", "千克"),
    ]
    assert book.defined_names["MesUnitCodes"].attr_text == "'计量单位'!$A$2:$A$3"
    sheet = book[imports.SHEET]
    assert sheet["H1"].value == "计量单位编码 ▼"
    assert sheet["J1"].value == "货品类型 ▼"
    assert sheet["H1"].fill.fgColor == sheet["J1"].fill.fgColor != sheet["I1"].fill.fgColor
    validation = sheet.data_validations.dataValidation[0]
    assert validation.formula1 == "=MesUnitCodes" and validation.showErrorMessage
    assert str(validation.sqref) == f"H2:H{imports.EXCEL_MAX_ROW}"
    book.close()


def test_template_without_active_units_does_not_offer_invalid_choices():
    book = load_workbook(BytesIO(imports.import_template()))
    sheet = book[imports.SHEET]
    assert sheet["H1"].value == "计量单位编码"
    assert sheet["J1"].value == "货品类型 ▼"
    assert sheet["K1"].value == "交付时间"
    assert sheet.column_dimensions["K"].number_format == "yyyy-mm-dd"
    assert sheet["L1"].value == "优先级 ▼"
    validation, priority, dates = sheet.data_validations.dataValidation
    assert validation.formula1 == '"自制,委外,采购"' and validation.showErrorMessage
    assert priority.formula1 == '"普通,高,紧急,低"' and priority.showErrorMessage
    assert str(priority.sqref) == f"L2:L{imports.EXCEL_MAX_ROW}"
    assert dates.type == "date" and str(dates.sqref) == f"K2:K{imports.EXCEL_MAX_ROW}"
    assert str(validation.sqref) == f"J2:J{imports.EXCEL_MAX_ROW}"
    assert "没有启用" in book["填写说明"].cell(7, 1).value
    book.close()


def test_preview_marks_new_items_and_checks_permissions_and_existing_details(monkeypatch):
    @asynccontextmanager
    async def session():
        yield None

    async def find(_, codes):
        return [dict(id=uuid4(), item_no="OLD", item_name="旧件", specification=None, unit_code="piece")]

    async def units(*args):
        return {"md_unit": [{"item_code": "piece"}]}

    monkeypatch.setattr(imports, "get_session_context", session)
    monkeypatch.setattr(imports, "find_active_items_by_numbers", find)
    monkeypatch.setattr(imports.dictionaries, "options_in_session", units)
    data = workbook([
        ("NEW", 2, "铝", "", "", "", "新件", "piece", "A", "委外"),
        ("OLD", 3, "", "", "", "", "旧件", "piece", "", "自制"),
        ("BAD", 1, "", "", "", "", "坏件", "invalid", ""),
        ("OLD", 1, "", "", "", "", "不同名称", "piece", ""),
    ])
    result = asyncio.run(imports.preview_import(data, SimpleNamespace(permissions=["inventory_product:create"])))
    assert [row["is_new"] for row in result["items"]] == [True, False]
    assert [row["processing_type_code"] for row in result["items"]] == ["outsourced", "in_house"]
    assert result["items"][0]["product_item_id"] is None
    assert [row["row_no"] for row in result["errors"]] == [4, 5]
    restricted = asyncio.run(imports.preview_import(data, SimpleNamespace(permissions=[])))
    assert "权限" in restricted["errors"][0]["message"]


def test_dropdown_and_plain_headers_import_the_same_values():
    book = load_workbook(BytesIO(imports.import_template([{"item_code": "kg", "item_name": "千克"}])))
    sheet = book[imports.SHEET]
    sheet.append(["A", 1, "", "", "", "", "货品", "kg", "", "委外"])
    for plain in (False, True):
        if plain:
            sheet["H1"], sheet["J1"] = "计量单位编码", "货品类型"
        output = BytesIO()
        book.save(output)
        lines, errors = imports.parse_import(output.getvalue())
        assert not errors
        assert (lines[0][1].unit_code, lines[0][1].processing_type_code) == ("kg", "outsourced")
    book.close()


def test_processing_type_and_old_templates():
    lines, errors = imports.parse_import(workbook([
        ("A", 1), ("B", 1, "", "", "", "", "", "", "", "未知"),
    ]))
    assert lines[0][1].processing_type_code == "in_house"
    assert errors == [dict(row_no=3, message="货品类型请选择自制、委外或采购")]
    for count in (6, 9, 10):
        book = load_workbook(BytesIO(workbook([("A", 1)])))
        book[imports.SHEET].delete_cols(count + 1, 12 - count)
        output = BytesIO()
        book.save(output)
        book.close()
        lines, errors = imports.parse_import(output.getvalue())
        assert not errors and lines[0][1].processing_type_code == "in_house"
        assert lines[0][1].due_at is None and lines[0][1].priority_code == "normal"


def test_import_delivery_dates_priorities_and_purchase():
    base = ("A", 1, "", "", "", "", "", "", "", "采购")
    lines, errors = imports.parse_import(workbook([
        (*base, datetime(2026, 12, 31), "紧急"),
        (*base, "2027/1/2", "高"),
        (*base, 45658, "低"),
        (*base, "", "普通"),
        (*base, "2026-02-29", "加急"),
    ]))
    assert [item.priority_code for _, item in lines] == ["urgent", "high", "low", "normal"]
    assert all(item.processing_type_code == "purchased" for _, item in lines)
    assert [item.model_dump(mode="json")["due_at"] for _, item in lines] == [
        "2026-12-31T23:59:00+08:00", "2027-01-02T23:59:00+08:00", "2025-01-01T23:59:00+08:00", None,
    ]
    assert len(errors) == 1 and errors[0]["row_no"] == 6
    assert "交付时间" in errors[0]["message"] and "优先级" in errors[0]["message"]


def test_large_import_matches_all_codes_in_internal_batches(monkeypatch):
    num_goods = 1201
    codes = [f"{index:05d}" for index in range(num_goods)]
    calls = []

    @asynccontextmanager
    async def session():
        yield None

    async def find(_, batch):
        assert len(batch) <= 500
        calls.extend(batch)
        return [
            dict(id=uuid4(), item_no=code, item_name="货品", specification=None, unit_code="pcs")
            for code in batch
        ]

    monkeypatch.setattr(imports, "get_session_context", session)
    monkeypatch.setattr(imports, "find_active_items_by_numbers", find)
    result = asyncio.run(imports.preview_import(workbook([(code, 2) for code in codes] + [(codes[0], 5)])))
    assert result["errors"] == []
    assert calls == codes
    assert [row["item_no"] for row in result["items"]] == [*codes, codes[0]]
    assert result["items"][-1]["planned_quantity"] == "5"
