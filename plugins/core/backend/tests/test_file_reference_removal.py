"""Bound-file cleanup cannot delete another object's attachment or its storage early."""
import asyncio
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import AsyncMock

import pytest
from app.core.exceptions import AppException
from app.modules.file import service as module
from app.modules.file.models import STATUS_BOUND


@pytest.mark.parametrize("mismatch", [None, "org_id", "scene_code", "business_id", "business_type_code"])
def test_reference_removal_checks_owner_and_defers_storage(monkeypatch, mismatch):
    expected = dict(org_id=uuid4(), scene_code="example_document", business_id=uuid4(), business_type_code="example")
    row = SimpleNamespace(**expected, status_code=STATUS_BOUND)
    if mismatch:
        setattr(row, mismatch, "other")
    session = SimpleNamespace(delete=AsyncMock())
    monkeypatch.setattr(module.repository, "upload_for_ingest", AsyncMock(return_value=row))
    storage = AsyncMock()
    monkeypatch.setattr(module.service, "delete_storage_object", storage)
    if mismatch:
        with pytest.raises(AppException):
            asyncio.run(module.service.remove_bound_reference(session, uuid4(), **expected))
        session.delete.assert_not_awaited()
    else:
        assert asyncio.run(module.service.remove_bound_reference(session, uuid4(), **expected)) is row
        session.delete.assert_awaited_once_with(row)
    storage.assert_not_awaited()
