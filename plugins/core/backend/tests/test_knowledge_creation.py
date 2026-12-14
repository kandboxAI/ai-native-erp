"""新建知识草稿的选择范围、确认流程和最小结果；不访问真实数据库或引擎。"""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.auth.dependencies import get_current_user
from app.core.exceptions import AppException
from app.framework.router import framework_router
from app.integrations import harness_api
from app.modules.knowledge import repository as repo, service
from app.modules.knowledge.schemas import BaseOptionsRequest
from test_knowledge_access import account


def test_base_options_are_scoped_paginated_and_do_not_expose_connection_fields(monkeypatch):
    actor = account(service.AUTHORIZATION)
    captured = []
    class Session:
        async def exec(self, statement):
            captured.append(str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})))
            return SimpleNamespace(all=lambda: [(uuid4(), "联系电话 13800138000"), (uuid4(), "下一个知识库")])
    @asynccontextmanager
    async def sessions(): yield Session()
    monkeypatch.setattr(service, "get_session_context", sessions)
    result = asyncio.run(service.base_options(BaseOptionsRequest(query="制度", limit=1), actor))
    assert result["has_more"] and result["next_offset"] == 1 and len(result["bases"]) == 1
    from app.integrations.harness_value_policy import model_scalar
    assert result["bases"][0]["knowledge_base_name"] == model_scalar("联系电话 13800138000")
    sql = captured[0]
    assert str(actor.org_id) in sql and "kb_knowledge_base.deleted_at IS NULL" in sql
    assert "ai_knowledge_connection.deleted_at IS NULL" in sql and "is_active IS true" in sql
    assert "LIMIT 2" in sql and "base_url" not in sql and "credential" not in sql
    with pytest.raises(AppException) as error:
        asyncio.run(service.base_options(BaseOptionsRequest(), account(service.READ)))
    assert error.value.status_code == 403


def application(user):
    app = FastAPI()
    app.include_router(framework_router)
    app.dependency_overrides[get_current_user] = lambda: user
    return app


def test_model_base_options_only_return_approved_identifiers_and_names(monkeypatch):
    actor = account(service.AUTHORIZATION)
    item_id = str(uuid4())
    async def options(payload, user):
        assert user is actor and payload.query == "菜谱"
        return {"bases": [{"knowledge_base_id": item_id, "knowledge_base_name": "菜谱库", "api_key": "never-return"}],
                "has_more": False, "next_offset": None, "base_url": "never-return"}
    monkeypatch.setattr(service, "base_options", options)
    with TestClient(application(actor)) as client:
        reply = client.post("/api/harness/api", json={"method": "POST", "path": "/api/knowledge/base-options", "body": {"query": "菜谱"}})
    assert reply.status_code == 200 and "never-return" not in reply.text
    assert reply.json()["data"]["data"]["bases"][0]["knowledge_base_id"] == item_id


@pytest.mark.parametrize("result_kind", ["valid", "missing_id", "wrong_status"])
@pytest.mark.parametrize("content", ["# 食材与做法", "中😀" * 100_000], ids=["short", "200k"])
def test_confirmed_creation_returns_only_draft_identifiers(monkeypatch, result_kind, content):
    actor = account(service.AUTHORIZATION)
    base_id, document_id, version_id = uuid4(), uuid4(), uuid4()
    calls = []
    async def create(target, payload, user, **kwargs):
        assert target == base_id and user is actor and not kwargs
        assert payload.document_name == "番茄炒蛋制作菜谱"
        assert payload.content == content
        calls.append(True)
        return {"id": str(document_id) if result_kind != "missing_id" else None,
                "latest_version_id": str(version_id), "version_status_code": "published" if result_kind == "wrong_status" else "draft",
                "content": "never-return", "api_key": "never-return"}
    async def consume(token, *_args): assert token == "confirmed-create"
    monkeypatch.setattr(service, "create_document", create)
    monkeypatch.setattr(harness_api, "issue_grant", lambda *_: "confirmed-create")
    monkeypatch.setattr(harness_api, "consume_grant", consume)
    request = {"method": "POST", "path": f"/api/knowledge/bases/{base_id}/documents/manual",
               "body": {"document_name": "番茄炒蛋制作菜谱", "content": content}}
    with TestClient(application(actor)) as client:
        preview = client.post("/api/harness/api", json=request)
        assert preview.status_code == 409 and not calls
        token = client.post("/api/harness/write-approval", json=request).json()["data"]["write_approval"]
        reply = client.post("/api/harness/api", json={**request, "write_approval": token})
    assert len(calls) == 1 and "never-return" not in reply.text
    if result_kind == "valid":
        assert reply.status_code == 200
        assert reply.json()["data"]["data"] == {"document_id": str(document_id), "version_id": str(version_id), "status_code": "draft"}
    else:
        assert reply.status_code == 502 and reply.json()["data"]["error_code"] == "write_result_unconfirmed"


@pytest.mark.parametrize("method,path", [
    ("POST", "/api/knowledge/bases/{id}/documents/manual"),
    ("PUT", "/api/knowledge/documents/{id}/edit"),
])
def test_large_knowledge_requests_are_rejected_before_confirmation_or_write(monkeypatch, method, path):
    monkeypatch.setattr(harness_api, "issue_grant", lambda *_: pytest.fail("超限不得签发授权"))
    actor = account(service.AUTHORIZATION)
    request = {"method": method, "path": path.format(id=uuid4()), "body": {"content": "x" * (4 * 1024 * 1024)}}
    with TestClient(application(actor)) as client:
        for endpoint in ("/api/harness/api", "/api/harness/write-approval"):
            assert client.post(endpoint, json=request).status_code == 413
        # 例外容量只针对正文写入口，其他接口仍使用默认的 64 KiB。
        reply = client.post("/api/harness/api", json={"method": "POST", "path": "/api/knowledge/base-options",
                            "body": {"query": "x" * 65536}})
        assert reply.status_code == 413


def test_missing_route_and_tenant_plugin_disabled_are_distinct(monkeypatch):
    actor = account(service.AUTHORIZATION, enabled_plugin_keys=[])
    monkeypatch.setattr(service, "base_options", lambda *_: pytest.fail("未开通不能查询"))
    with TestClient(application(actor)) as client:
        disabled = client.post("/api/harness/api", json={"method": "POST", "path": "/api/knowledge/base-options", "body": {}})
        missing = client.post("/api/harness/api", json={"method": "GET", "path": "/api/knowledge/health"})
    assert disabled.status_code == missing.status_code == 404
    assert disabled.json()["data"]["error_code"] == "plugin_not_enabled"
    assert missing.json()["data"]["error_code"] == "route_not_found"
