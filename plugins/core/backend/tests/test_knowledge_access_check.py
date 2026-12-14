"""管理员核对指定用户时复用真实主体解析，且不跨租户。"""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import AppException
from app.modules.knowledge import access_check, repository, service
from test_knowledge_access import account


@pytest.mark.parametrize("case", ["allowed", "business_denied", "foreign_tenant"])
def test_access_check_keeps_function_scope_and_tenant_boundaries(monkeypatch, case):
    actor = account(service.AUTHORIZATION)
    target = account(service.READ, tenant_id=actor.tenant_id, tenant_schema=actor.tenant_schema)
    if case == "foreign_tenant":
        target.tenant_schema = "t_other"

    @asynccontextmanager
    async def session():
        yield None

    monkeypatch.setattr(access_check, "get_session_context", session)
    monkeypatch.setattr(service, "get", AsyncMock())
    monkeypatch.setattr(repository, "access_check_subject", AsyncMock(
        return_value=SimpleNamespace(auth_user_id=target.auth_user_id)))
    identity = AsyncMock(return_value=target)
    monkeypatch.setattr(access_check, "build_authenticated_user", identity)
    gates = AsyncMock(return_value={"read_grant": True, "organization_scope": True,
        "business_scope": case != "business_denied", "published_and_available": case != "business_denied"})
    monkeypatch.setattr(repository, "access_check_gates", gates)
    operation = access_check.check(uuid4(), target.user_id, actor)
    if case == "foreign_tenant":
        with pytest.raises(AppException) as error:
            asyncio.run(operation)
        assert error.value.status_code == 404
        gates.assert_not_awaited()
    else:
        result = asyncio.run(operation)
        assert result["can_request_retrieval"] is (case == "allowed")
        assert "content" not in result
    identity.assert_awaited_once_with({"sub": str(target.auth_user_id), "tenant_id": str(actor.tenant_id)})
