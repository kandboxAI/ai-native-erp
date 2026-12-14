import asyncio
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from openpyxl import load_workbook

from app.core.exceptions import AppException
from app.modules.education import payslip_service
from app.modules.education.payslip_excel import parse
from app.modules.education.payslip_template import build


def test_empty_template_supports_four_generic_personnel_categories():
    workbook = load_workbook(BytesIO(build("2026-01")))
    for sheet in workbook:
        name, net = (
            next(cell for row in sheet for cell in row if cell.value == header)
            for header in ("姓名", "实发工资")
        )
        row = sheet.max_row + 1
        sheet.cell(row, name.column, "示例人员")
        sheet.cell(row, net.column, 100)
    stream = BytesIO()
    workbook.save(stream)

    result = parse(stream.getvalue(), "工资表.xlsx")
    assert [(row["type"], row["net"]) for row in result["rows"]] == [
        ("admin", "100.00"), ("teacher", "100.00"), ("canteen", "100.00"), ("other", "100.00"),
    ]

    workbook["其他人员工作表"].title = "旧分类工作表"
    stream = BytesIO()
    workbook.save(stream)
    with pytest.raises(AppException, match="分类无法识别"):
        parse(stream.getvalue(), "工资表.xlsx")


def test_existing_payroll_codes_are_counted_and_filterable_as_other(monkeypatch):
    @asynccontextmanager
    async def session_context():
        yield object()

    org_id = uuid4()
    batch = SimpleNamespace(id=uuid4(), month=date(2026, 1, 1), status_code="draft", version_no=1)
    slip = SimpleNamespace(
        id=uuid4(), employee_name_snapshot="示例人员", personnel_type_code="legacy_category",
        source_sheet_snapshot="历史工作表", source_row_no=5, user_id=None, match_status_code="unmatched",
        gross_amount=None, net_amount=Decimal("100.00"), sent_at=None,
    )
    monkeypatch.setattr(payslip_service, "get_session_context", session_context)
    monkeypatch.setattr(payslip_service, "organization", AsyncMock(return_value=org_id))
    monkeypatch.setattr(payslip_service, "get_batch", AsyncMock(return_value=batch))
    monkeypatch.setattr(payslip_service, "match", AsyncMock(return_value={}))
    monkeypatch.setattr(payslip_service.repo, "rows", AsyncMock(side_effect=[[slip], [], [], []]))

    result = asyncio.run(payslip_service.detail(object(), batch.id, personnel_type="other"))

    assert result["total"] == 1
    assert result["rows"][0]["type_name"] == "其他人员"
    assert result["overview"][-1] == {"type": "other", "name": "其他人员", "count": 1, "net": "100.00"}
    assert slip.personnel_type_code == "legacy_category"
