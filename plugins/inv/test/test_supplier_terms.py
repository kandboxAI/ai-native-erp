"""供应商结算及开票信息离线验证。"""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.exceptions import AppException
from app.modules.inventory.dictionary_specs import DICTIONARIES
from app.modules.inventory.meta_api import INVENTORY_DICTS
from app.modules.supplier.models import MdSupplier
from app.modules.supplier.repository import _normalize_supplier, repository
from app.modules.supplier.schemas import SupplierCreate, SupplierItem, SupplierUpdate


def test_supplier_terms_round_trip():
    options = {d["dict_code"]: dict(d["items"]) for d in DICTIONARIES if d["dict_code"] in INVENTORY_DICTS}
    cycles = options["md_settlement_cycle"]
    assert list(cycles) == ["per_order", "monthly_30", "monthly_60", "monthly_90", "quarterly"]
    assert options["md_supplier_invoice_type"] == {"ordinary": "普票", "special": "专票"}
    assert options["md_supplier_tax_rate"] == {"1": "1%", "3": "3%", "13": "13%"}
    for days in (30, 60, 90):
        assert cycles[f"monthly_{days}"] == f"月结{days}天"
        for kind in options["md_supplier_invoice_type"]:
            for rate in options["md_supplier_tax_rate"]:
                terms = dict(settlement_cycle_code=f"monthly_{days}", invoice_type_code=kind, tax_rate_code=rate)
                body = SupplierCreate(supplier_name="测试", **terms)
                now = datetime.now(timezone.utc)
                row = MdSupplier(
                    **repository._filter_payload(body.model_dump(exclude_unset=True)),
                    supplier_no="TEST", party_id=uuid4(), created_at=now, updated_at=now,
                )
                assert SupplierItem.model_validate(row).model_dump(include=set(terms)) == terms
                assert SupplierUpdate(**terms).model_dump(exclude_unset=True) == terms


def test_monthly_only_allowed_when_preserving_existing_supplier():
    def normalize(entity, **data):
        return asyncio.run(_normalize_supplier(None, data, None, entity))

    old = SimpleNamespace(settlement_cycle_code="monthly")
    legacy = {"settlement_cycle_code": "monthly"}
    assert normalize(old, **legacy) == legacy
    assert normalize(old, contact_name="测试") == {"contact_name": "测试"}
    assert normalize(old, settlement_cycle_code="monthly_60") == {"settlement_cycle_code": "monthly_60"}
    for entity in (None, SimpleNamespace(settlement_cycle_code="monthly_30")):
        with pytest.raises(AppException):
            normalize(entity, **legacy)


def test_supplier_invoice_clear_and_omit():
    assert SupplierUpdate().model_dump(exclude_unset=True) == {}
    clear = dict(invoice_type_code=None, tax_rate_code=None)
    assert SupplierCreate(supplier_name="测试").model_dump(include=set(clear)) == clear
    assert repository._filter_payload(SupplierUpdate(**clear).model_dump(exclude_unset=True)) == clear


@pytest.mark.parametrize("invalid", [{"invoice_type_code": "other"}, {"tax_rate_code": "9"}])
def test_unknown_supplier_invoice_terms(invalid):
    with pytest.raises(ValidationError):
        SupplierCreate(supplier_name="测试", **invalid)
    with pytest.raises(ValidationError):
        SupplierUpdate(**invalid)
