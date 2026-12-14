"""知识接入的关键安全路径：固定凭据目标、召回前范围、撤权与来源变化。"""

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.registry import import_all_models
from app.framework.db.tenant import get_tenant_schema, use_tenant_schema
from app.integrations.knowledge.weknora import BoundCredential, WeKnoraClient, normalized_url, source_snapshot
from app.modules.knowledge import repository, service
from app.modules.knowledge.api import router
from app.modules.knowledge.models import AiKnowledgeConnection, AiKnowledgeCredentialBinding, KbDocument, KbKnowledgeBase, KbReadGrant
from app.modules.knowledge.schemas import ConnectionWrite, DocumentUpdate, GrantWrite, SearchRequest

import_all_models()
BINDING_ID = UUID("01900000-0000-7000-8000-000000000001")


def account(*permissions, **values):
    defaults = dict(auth_user_id=uuid4(), user_id=uuid4(), org_id=uuid4(), tenant_id=uuid4(), tenant_no="test_knowledge", tenant_schema="t_test_knowledge", enabled_plugin_keys=["knowledge"], permissions=list(permissions), permission_scopes={key: "organization" for key in permissions})
    defaults.update(values)
    return AuthenticatedUser(**defaults)


def connection(**changes):
    values = dict(id=uuid4(), base_url="https://knowledge.example/api/v1", credential_binding_id=BINDING_ID, weknora_tenant_no="7", weknora_rerank_model_no="rerank-verified", org_id=uuid4())
    return SimpleNamespace(**(values | changes))


def engine(handler, **changes):
    credential = BoundCredential(BINDING_ID, SecretStr("test-server-secret"), "https://knowledge.example", "7")
    return WeKnoraClient(connection(**changes), credential, transport=httpx.MockTransport(handler))


def test_document_scope_is_not_expanded_and_rerank_diagnostics_survive():
    def upstream(request):
        body = json.loads(request.content)
        assert body["knowledge_ids"] == ["doc-a"]
        assert "knowledge_base_ids" not in body
        assert body["rerank"]["model_id"] == "rerank-verified"
        assert request.url.params["resource_urls"] == "handle"
        return httpx.Response(200, json={"success": True, "data": [{"knowledge_id": "doc-a", "knowledge_base_id": "base-a", "content": "安全内容"}], "meta": {"rerank": {"applied": False, "outcome": "model_error", "error": "secret from upstream"}}})
    hits, diagnostic = asyncio.run(engine(upstream).search("问题", {"doc-a": "base-a"}, 3))
    assert len(hits) == 1 and diagnostic["applied"] is False
    assert diagnostic["outcome"] == "model_error" and "error" not in diagnostic


@pytest.mark.parametrize("hit", [{"knowledge_id": "doc-b", "knowledge_base_id": "base-a"}, {"knowledge_id": "doc-a", "knowledge_base_id": "other-base"}])
def test_foreign_document_or_context_block_fails_closed(hit):
    with pytest.raises(AppException) as error:
        asyncio.run(engine(lambda _: httpx.Response(200, json={"data": [hit]})).search("问题", {"doc-a": "base-a"}, 3))
    assert error.value.status_code == 502


def test_empty_engine_scope_makes_no_network_request():
    def unexpected(_):
        pytest.fail("empty scope must not contact upstream")
    hits, diagnostic = asyncio.run(engine(unexpected).search("问题", {}, 3))
    assert hits == [] and diagnostic["outcome"] == "empty_authorized_scope"


def test_missing_explicit_rerank_is_disabled():
    def upstream(request):
        assert json.loads(request.content)["rerank"] == {"enabled": False}
        return httpx.Response(200, json={"data": []})
    asyncio.run(engine(upstream, weknora_rerank_model_no=None).search("问题", {"doc-a": "base-a"}, 3))


@pytest.mark.parametrize("changes", [{"base_url": "https://other.example"}, {"weknora_tenant_no": "8"}, {"credential_binding_id": uuid4()}])
def test_page_cannot_retarget_server_credential(changes):
    with pytest.raises(AppException):
        engine(lambda _: None, **changes)


def test_other_erp_tenant_cannot_use_credential(monkeypatch):
    user = account(service.READ)
    binding = SimpleNamespace(id=BINDING_ID, org_id=user.org_id, credential_name="private", origin="https://knowledge.example", weknora_tenant_no="7")
    @asynccontextmanager
    async def session():
        yield object()
    async def find(_session, binding_id):
        assert binding_id == BINDING_ID
        return binding if get_tenant_schema() == user.tenant_schema else None
    monkeypatch.setattr(service, "get_session_context", session)
    monkeypatch.setattr(service.repo, "credential_binding", find)
    from app.modules.knowledge import secret_store
    async def stored_secret(*_args):
        return SimpleNamespace(api_key_encrypted="encrypted-test-value")
    monkeypatch.setattr(service.repo, "credential_secret", stored_secret)
    monkeypatch.setattr(secret_store, "require_allowed_origin", lambda value: normalized_url(value))
    monkeypatch.setattr(secret_store, "decrypt", lambda *_args: SecretStr("server-secret"))
    with use_tenant_schema("t_unrelated"):
        resolved = asyncio.run(service.resolve_credential(BINDING_ID, user, user.org_id))
        assert resolved.binding_id == BINDING_ID
        assert get_tenant_schema() == "t_unrelated"
    other = account(service.READ, tenant_schema="t_other", tenant_no="other", org_id=user.org_id)
    with pytest.raises(AppException) as error:
        asyncio.run(service.resolve_credential(BINDING_ID, other, other.org_id))
    assert error.value.status_code == 403
    with pytest.raises(AppException):
        asyncio.run(service.resolve_credential(BINDING_ID, user, uuid4()))


def test_credential_options_only_exposes_tenant_bindings_without_secret(monkeypatch):
    user = account(service.CONNECTION)
    binding = SimpleNamespace(id=BINDING_ID, org_id=user.org_id, credential_name="private", origin="https://knowledge.example", is_active=True, weknora_tenant_no="7")
    current = []
    @asynccontextmanager
    async def session():
        yield object()
    async def listing(_session, model, actor, permission):
        assert get_tenant_schema() == user.tenant_schema
        assert actor is user and permission == service.CONNECTION
        assert model is AiKnowledgeCredentialBinding
        return current
    monkeypatch.setattr(service, "get_session_context", session)
    monkeypatch.setattr(service.repo, "list_rows", listing)
    assert asyncio.run(service.credential_options(user)) == []
    current.append(binding)
    options = asyncio.run(service.credential_options(user))
    assert options[0]["id"] == str(BINDING_ID) and options[0]["weknora_tenant_no"] == "7"
    assert "do-not-expose" not in json.dumps(options)
    binding.is_active = False
    assert asyncio.run(service.credential_options(user)) == []



def test_upstream_error_never_exposes_body_or_key():
    with pytest.raises(AppException) as error:
        asyncio.run(engine(lambda _: httpx.Response(501, text="test-server-secret private data")).search("问题", {"doc-a": "base-a"}, 3))
    assert "test-server-secret" not in str(error.value) and "private data" not in str(error.value)


def test_changed_source_with_same_document_id_remains_readable():
    previous = {"id": "doc-a", "updated_at": "old", "parse_status": "completed", "enable_status": "enabled", "knowledge_base_id": "base-a"}
    current = {**previous, "updated_at": "new"}
    calls = []
    def upstream(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"data": [current]})
    asyncio.run(engine(upstream).verify_sources({"doc-a": ("base-a", source_snapshot(previous))}))
    assert calls == ["/api/v1/knowledge/batch"]


@pytest.mark.parametrize("changes", [{"knowledge_base_id": "other-base"}, {"parse_status": "processing"}, {"enable_status": "disabled"}])
def test_same_document_id_still_requires_original_base_and_available_source(changes):
    record = {"id": "doc-a", "knowledge_base_id": "base-a", "parse_status": "completed", "enable_status": "enabled", **changes}
    def upstream(_request):
        return httpx.Response(200, json={"data": [record]})
    with pytest.raises(AppException) as error:
        asyncio.run(engine(upstream).verify_sources({"doc-a": ("base-a", "old-snapshot")}))
    assert error.value.status_code == 409


def test_sql_intersects_scope_grants_and_active_role_membership():
    user = account(service.READ, role_nos=["admin"])
    sql = str(repository.readable_statement(user).compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert str(user.org_id) in sql and str(user.user_id) in sql
    assert "sys_user_role" in sql and "sys_role.is_active IS true" in sql
    assert "kb_read_grant.deleted_at IS NULL" in sql and "kb_document.is_model_safe IS true" in sql
    assert "ai_knowledge_connection.is_active IS true" in sql
    assert "ai_knowledge_credential_binding.is_active IS true" in sql
    assert "admin" not in sql and "t_test_knowledge" not in sql


def test_model_metadata_comments_and_constraint_names():
    for model in (AiKnowledgeCredentialBinding, AiKnowledgeConnection, KbKnowledgeBase, KbDocument, KbReadGrant):
        table = model.__table__
        assert table.schema is None and table.comment
        assert all(column.comment for column in table.columns)
        assert "tenant_id" not in table.columns
        assert all(len(item.name.encode()) <= 63 for item in [*table.indexes, *table.constraints] if item.name)
        assert "uuidv7()" in str(CreateTable(table).compile(dialect=postgresql.dialect()))


def test_request_cannot_inject_external_scope_or_invalid_grant():
    with pytest.raises(ValidationError):
        ConnectionWrite(connection_name="连接", credential_binding_id=BINDING_ID, tenant_no="other")
    with pytest.raises(ValidationError):
        ConnectionWrite(connection_name="连接", credential_binding_id=BINDING_ID, weknora_tenant_no="8")
    from app.modules.knowledge.schemas import ConnectionSetup
    with pytest.raises(ValidationError):
        ConnectionSetup(connection_name="连接", base_url="https://knowledge.example", api_key="test", tenant_no="demo")
    with pytest.raises(ValidationError):
        SearchRequest(query="问题", knowledge_base_ids=["all"])
    with pytest.raises(ValidationError):
        GrantWrite(document_id=uuid4(), user_id=uuid4(), role_id=uuid4())
    with pytest.raises(ValidationError):
        DocumentUpdate(is_active=True, is_model_safe=False)


def test_empty_authorization_does_not_instantiate_engine(monkeypatch):
    async def empty(*_):
        return []
    monkeypatch.setattr(service, "authorized_rows", empty)
    monkeypatch.setattr(service, "client", lambda *_: pytest.fail("no authorized documents"))
    result = asyncio.run(service.search(SearchRequest(query="问题"), account(service.READ)))
    assert result["recall_state"] == "empty_authorized_scope"


def test_revocation_during_search_blocks_results(monkeypatch):
    doc = SimpleNamespace(id=uuid4(), weknora_knowledge_no="doc-a", source_hash_snapshot="snapshot", document_name="制度", is_managed_markdown=False)
    base = SimpleNamespace(weknora_base_no="base-a")
    conn = connection()
    states = iter([[(doc, base, conn)], []])
    async def authorized(*_):
        return next(states)
    class FakeEngine:
        async def verify_sources(self, _):
            pass
        async def search(self, *_):
            return [{"knowledge_id": "doc-a", "content": "安全正文", "score": 0.5}], {"outcome": "ok"}
    monkeypatch.setattr(service, "authorized_rows", authorized)
    async def fake_client(*_):
        return FakeEngine()
    monkeypatch.setattr(service, "client", fake_client)
    with pytest.raises(AppException) as error:
        asyncio.run(service.search(SearchRequest(query="问题"), account(service.READ)))
    assert error.value.status_code == 409


def test_anonymous_and_unprivileged_management_is_denied():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/api/knowledge/credentials").status_code in (401, 403)
    app.dependency_overrides[get_current_user] = lambda: account(service.READ)
    with TestClient(app) as client:
        assert client.get("/api/knowledge/credentials").status_code == 403
        assert client.post("/api/knowledge/grants", json={"document_id": str(uuid4()), "user_id": str(uuid4())}).status_code == 403


def test_output_preserves_contacts_and_drops_resource_links():
    text = service.protected_text("联系电话：13800138000 图片 https://example.com/private?token=secret")
    assert "13800138000" in text and "token=secret" not in text


@pytest.mark.parametrize("url", ["https://[bad", "https://knowledge.example:bad", "https://knowledge.example:99999", "http://knowledge.example", "https://user:secret@knowledge.example"])
def test_malformed_or_insecure_engine_address_is_rejected(url):
    with pytest.raises(AppException):
        normalized_url(url)


def test_source_sync_updates_snapshot_without_changing_access(monkeypatch):
    document = SimpleNamespace(id=uuid4(), weknora_knowledge_no="doc-a", source_hash_snapshot="old")
    class Result:
        def all(self):
            return [document]
    class Session:
        async def exec(self, _):
            return Result()
    writes = []
    async def save(_session, _model, values, _user, row):
        writes.append(values)
    monkeypatch.setattr(repository, "save", save)
    async def summaries(*_args):
        return [SimpleNamespace(document_id=document.id, weknora_knowledge_no="doc-a", publish_status_code="complete", publish_requested_by=None, status_code="published", source_kind_key="manual")]
    monkeypatch.setattr(repository, "version_summaries", summaries)
    async def ready(*_args): return True
    monkeypatch.setattr(repository, "version_schema_ready", ready)
    result = asyncio.run(repository.sync_documents(Session(), SimpleNamespace(id=uuid4(), org_id=uuid4()), [{"weknora_knowledge_no": "doc-a", "source_hash_snapshot": "new", "document_name": "制度", "is_source_ready": True}], account()))
    assert result["requires_confirmation"] == 0
    assert writes == [{"source_hash_snapshot": "new", "document_name": "制度"}]


def test_chunk_read_blocks_foreign_document_content():
    record = {"id": "doc-a", "knowledge_base_id": "base-a", "parse_status": "completed", "enable_status": "enabled"}
    def upstream(request):
        if request.url.path.endswith("/knowledge/doc-a"):
            return httpx.Response(200, json={"data": record})
        return httpx.Response(200, json={"data": [{"knowledge_id": "doc-b", "knowledge_base_id": "base-a", "content": "禁止返回"}], "total": 1})
    with pytest.raises(AppException) as error:
        asyncio.run(engine(upstream).read("doc-a", "base-a", source_snapshot(record), 1, 2))
    assert error.value.status_code == 502


def test_batch_metadata_uses_repeated_query_ids_and_scopes_each_base():
    ids_by_base = {"base-a": ["doc-a", "doc-b"], "base-b": ["doc-c"]}
    records = [{"id": no, "knowledge_base_id": base, "parse_status": "completed", "enable_status": "enabled"}
               for base, ids in ids_by_base.items() for no in ids]
    def upstream(request):
        base = request.url.params.get("kb_id")
        if base is None:
            return httpx.Response(200, json={"data": []})
        assert request.url.params.get_list("ids") == ids_by_base[base]
        return httpx.Response(200, json={"data": [row for row in records if row["knowledge_base_id"] == base]})
    asyncio.run(engine(upstream).verify_sources({row["id"]: (row["knowledge_base_id"], source_snapshot(row)) for row in records}))


def test_harness_forwards_same_identity_and_only_opens_read_contract(monkeypatch):
    from app.integrations.harness_api import router as harness_router
    from app.integrations.harness_api_policy import route_catalog
    app = FastAPI()
    app.include_router(router)
    app.include_router(harness_router)
    reader = account(service.READ)
    app.dependency_overrides[get_current_user] = lambda: reader
    async def search(_payload, user):
        assert user is reader
        return {"results": [{"document_id": str(uuid4()), "document_name": "制度", "source_hash_snapshot": "a" * 64, "chunk_index": 1, "content": "已授权内容", "truncated": False, "score": 0.8, "api_key": "never-return"}], "diagnostics": [], "recall_state": "matched", "unreviewed": "never-return"}
    monkeypatch.setattr(service, "search", search)
    with TestClient(app) as client:
        response = client.post("/api/harness/api", json={"method": "POST", "path": "/api/knowledge/search", "body": {"query": "问题"}})
        assert response.status_code == 200, response.text
        assert response.json()["data"]["data"]["results"][0]["content"] == "已授权内容"
        assert "never-return" not in response.text
        assert client.post("/api/harness/api", json={"method": "POST", "path": "/api/knowledge/grants", "body": {}}).status_code == 403
        app.dependency_overrides[get_current_user] = lambda: account()
        assert client.post("/api/harness/api", json={"method": "POST", "path": "/api/knowledge/search", "body": {"query": "问题"}}).status_code == 403
    catalogue = route_catalog(reader, app.routes)
    knowledge_reads = [row for row in catalogue["read"] if row["path"].startswith("/api/knowledge")]
    assert {row["path"] for row in knowledge_reads} == {
        "/api/knowledge/search", "/api/knowledge/read", "/api/knowledge/readable-base-options",
        "/api/knowledge/readable-reference-options", "/api/knowledge/position-memory/read",
    }
    assert all("body" in row["parameters"] for row in knowledge_reads if row["path"] != "/api/knowledge/position-memory/read")
    assert not any(row["path"].startswith("/api/knowledge") for row in catalogue["write"])


def test_plugin_state_controls_routes_harness_and_discovery_without_revoking_roles(monkeypatch):
    from app.framework.router import framework_router
    from app.integrations.erp_discovery.catalog import authorized_catalog, compile_catalog
    from app.integrations.harness_api_policy import route_catalog
    active = account(service.READ)
    disabled = active.model_copy(update={"enabled_plugin_keys": []})
    user = [active]
    calls = []
    async def search(_payload, actor):
        calls.append(actor.user_id)
        return {"results": [], "diagnostics": [], "recall_state": "empty_authorized_scope"}
    monkeypatch.setattr(service, "search", search)
    app = FastAPI()
    app.include_router(framework_router)
    app.dependency_overrides[get_current_user] = lambda: user[0]
    with TestClient(app) as client:
        assert client.post("/api/knowledge/search", json={"query": "制度"}).status_code == 200
        user[0] = disabled
        assert client.post("/api/knowledge/search", json={"query": "制度"}).status_code == 404
        assert client.post("/api/harness/api", json={"method": "POST", "path": "/api/knowledge/search", "body": {"query": "制度"}}).status_code == 404
        assert len(calls) == 1
    assert not any(row["path"].startswith("/api/knowledge") for row in route_catalog(disabled, app.routes)["read"])
    docs = [doc for doc in compile_catalog() if doc["domain"] == "knowledge"]
    assert {doc["execution"]["path"] for doc in authorized_catalog(docs, active)} == {
        "/api/knowledge/search", "/api/knowledge/read", "/api/knowledge/readable-base-options", "/api/knowledge/readable-reference-options",
    }
    manager = account(service.AUTHORIZATION)
    assert {doc["execution"]["path"] for doc in authorized_catalog(docs, manager)} == {
        "/api/knowledge/documents/{item_id}/edit", "/api/knowledge/versions/{item_id}/submit", "/api/knowledge/version-status",
        "/api/knowledge/bases/{item_id}/documents/manual",
        "/api/knowledge/bases/{item_id}/documents/upload",
        "/api/knowledge/base-options",
    }
    assert authorized_catalog(docs, disabled) == []


def test_knowledge_menus_and_permissions_belong_to_plugin():
    from app.framework.deployment import blocked_plugin_module_codes
    from app.modules.knowledge.catalog import MENUS, PERMISSIONS
    from app.modules.menu.repository import visible_menu_rows
    rows = [SimpleNamespace(id=uuid4(), menu_key=menu.key, parent_id=None, permission_id=None) for menu in MENUS]
    assert visible_menu_rows(rows, enabled_plugin_keys=set()) == []
    assert visible_menu_rows(rows, enabled_plugin_keys={"knowledge"}) == rows
    assert {permission.module_code for permission in PERMISSIONS} == {"knowledge"}
    assert "knowledge" in blocked_plugin_module_codes(set())
    assert "system" not in blocked_plugin_module_codes(set())


def test_plugin_setup_rejects_missing_knowledge_tables(monkeypatch):
    from app.modules.knowledge import tenant_setup
    async def missing(_session):
        return ["kb_document"]
    monkeypatch.setattr(tenant_setup, "missing_knowledge_tables", missing)
    with pytest.raises(AppException):
        asyncio.run(tenant_setup.setup_tenant(object(), object()))


def test_personal_knowledge_controlled_search_read_and_reference_options(monkeypatch):
    from app.core.exceptions import app_exception_handler
    from app.integrations.harness_api import router as harness_router
    from app.modules.knowledge import personal

    app = FastAPI()
    app.add_exception_handler(AppException, app_exception_handler)
    app.include_router(router)
    app.include_router(harness_router)
    personal_user = account("knowledge:personal")
    file_id = uuid4()
    app.dependency_overrides[get_current_user] = lambda: personal_user

    called = {"shared": 0, "personal_search": [], "personal_read": []}

    async def fail_if_shared_called(*_args, **_kwargs):
        called["shared"] += 1
        return []

    async def fake_search_personal(query, user, *, file_ids=None, limit=5):
        assert user is personal_user
        called["personal_search"].append((query, file_ids, limit))
        return [{
            "scope": "personal",
            "document_id": str(file_id),
            "document_name": "维护计划.docx",
            "source_hash_snapshot": "b" * 64,
            "chunk_no": "chunk-1",
            "chunk_index": 0,
            "content": "本人维护计划摘要",
            "truncated": False,
            "score": 0.91,
        }], [{"applied": False, "outcome": "ok"}], True

    async def fake_read_personal(doc_id, user, page, page_size, *, source_hash_snapshot=None, chunk_no=None):
        assert user is personal_user
        called["personal_read"].append((doc_id, page, page_size, source_hash_snapshot, chunk_no))
        return {
            "scope": "personal",
            "document_id": str(doc_id),
            "document_name": "维护计划.docx",
            "source_hash_snapshot": "b" * 64,
            "page": page,
            "page_size": page_size,
            "total_chunks": 1,
            "chunks": [{"chunk_no": "chunk-1", "chunk_index": 0, "content": "本人维护计划正文", "truncated": False}],
        }

    async def fake_personal_options(user, query, limit):
        assert user is personal_user
        return True, [{
            "scope": "personal",
            "document_id": str(file_id),
            "document_name": "维护计划.docx",
            "knowledge_base_name": "我的知识库",
        }]

    monkeypatch.setattr(service, "authorized_rows", fail_if_shared_called)
    monkeypatch.setattr(personal, "search_personal", fake_search_personal)
    monkeypatch.setattr(personal, "read_personal_document", fake_read_personal)
    monkeypatch.setattr(personal, "reference_options", fake_personal_options)

    with TestClient(app) as client:
        # 显式指定个人文件：只搜个人库，不回退到共享库。
        resp = client.post("/api/harness/api", json={
            "method": "POST", "path": "/api/knowledge/search",
            "body": {"query": "维护计划", "personal_file_ids": [str(file_id)]},
        })
        assert resp.status_code == 200, resp.text
        body = resp.json()["data"]["data"]
        assert body["recall_state"] == "matched"
        assert body["results"][0]["scope"] == "personal"
        assert body["results"][0]["document_id"] == str(file_id)
        assert called["shared"] == 0
        assert called["personal_search"] == [("维护计划", [file_id], 5)]

        # 显式按 personal scope 读取正文。
        read_resp = client.post("/api/harness/api", json={
            "method": "POST", "path": "/api/knowledge/read",
            "body": {"document_id": str(file_id), "scope": "personal"},
        })
        assert read_resp.status_code == 200, read_resp.text
        assert read_resp.json()["data"]["data"]["scope"] == "personal"
        assert read_resp.json()["data"]["data"]["chunks"][0]["content"] == "本人维护计划正文"

        # @kb: 引用候选接口返回个人库与个人文档。
        opt_resp = client.post("/api/harness/api", json={
            "method": "POST", "path": "/api/knowledge/readable-reference-options",
            "body": {"query": "", "include_personal": True},
        })
        assert opt_resp.status_code == 200, opt_resp.text
        opts = opt_resp.json()["data"]["data"]
        assert opts["bases"] == [{"scope": "personal", "knowledge_base_id": "personal", "knowledge_base_name": "我的知识库"}]
        assert opts["documents"][0]["document_id"] == str(file_id)

        # 多人共享会话不传 include_personal=True 时不包含个人库候选。
        shared_only = client.post("/api/harness/api", json={
            "method": "POST", "path": "/api/knowledge/readable-reference-options",
            "body": {"query": "", "include_personal": False},
        })
        assert shared_only.status_code == 200, shared_only.text
        assert shared_only.json()["data"]["data"] == {"bases": [], "documents": []}

        # 未显式指定个人库时默认只搜共享库（无 knowledge:read 返回 403，绝不隐式查个人库）。
        default_resp = client.post("/api/harness/api", json={
            "method": "POST", "path": "/api/knowledge/search",
            "body": {"query": "维护计划"},
        })
        assert default_resp.status_code == 403
        assert len(called["personal_search"]) == 1

        # 仅有 knowledge:read 但无 knowledge:personal 时，readable-reference-options 不包含个人库。
        shared_only_user = account(service.READ)
        app.dependency_overrides[get_current_user] = lambda: shared_only_user
        personal_calls = []

        async def track_personal_options(user, query, limit):
            personal_calls.append(user.user_id)
            return True, []

        @asynccontextmanager
        async def fake_session_ctx():
            yield object()

        async def fake_readable_bases(_session, _user, _payload, *, skip_schema_check=False):
            return []

        async def fake_readable_docs(_session, _user, _query, _limit, *, skip_schema_check=False):
            return []

        async def fake_schema_ok(_session):
            return None

        monkeypatch.setattr(personal, "reference_options", track_personal_options)
        monkeypatch.setattr(service, "get_session_context", fake_session_ctx)
        monkeypatch.setattr(repository, "require_access_schema", fake_schema_ok)
        monkeypatch.setattr(repository, "require_version_schema", fake_schema_ok)
        monkeypatch.setattr(repository, "readable_base_options", fake_readable_bases)
        monkeypatch.setattr(repository, "readable_document_options", fake_readable_docs)
        no_personal_resp = client.post("/api/harness/api", json={
            "method": "POST", "path": "/api/knowledge/readable-reference-options",
            "body": {"query": "", "include_personal": True},
        })
        assert no_personal_resp.status_code == 200, no_personal_resp.text
        assert personal_calls == []
        assert no_personal_resp.json()["data"]["data"] == {"bases": [], "documents": []}
