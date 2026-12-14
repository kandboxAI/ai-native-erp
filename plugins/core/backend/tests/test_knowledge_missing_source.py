"""远端删除后的管理与恢复；不连接真实数据库或引擎。"""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.core.exceptions import AppException
from app.framework.db.tenant import use_tenant_schema
from app.framework.harness_context import model_request_context
from app.modules.knowledge import governance, markdown_versions, publication, repository, service
from app.modules.knowledge.models import KbDocument, KbKnowledgeBase
from app.modules.knowledge.schemas import VersionAction, VersionRestore
from test_knowledge_access import account, engine
from test_knowledge_versions import approved, state  # noqa: F401 复用版本状态夹具。


@pytest.mark.parametrize("external_changes", [False, True])
def test_archived_restore_recreates_missing_engine_document_after_approval(state, monkeypatch, external_changes):
    state.document.has_external_changes = external_changes
    monkeypatch.setattr(markdown_versions, "get_session_context", governance.get_session_context)
    writes = []
    restored_record = {"id": "restored-copy", "knowledge_base_id": "base-a", "type": "manual",
        "title": state.old.document_name, "metadata": {"content": state.old.content},
        "parse_status": "completed", "enable_status": "enabled"}

    def upstream(request):
        if request.url.path.endswith("/knowledge/old-copy"):
            return httpx.Response(404)
        if request.method == "POST":
            writes.append(request.url.path)
            return httpx.Response(201, json={"data": {"id": "restored-copy"}})
        if request.url.path.endswith("/knowledge-bases/base-a"):
            return httpx.Response(200, json={"data": {"id": "base-a"}})
        assert request.url.path.endswith("/knowledge/restored-copy")
        return httpx.Response(200, json={"data": restored_record})

    async def client(*_): return engine(upstream)
    monkeypatch.setattr(service, "client", client)
    original_id = state.document.id
    result = asyncio.run(markdown_versions.restore(state.old.id, VersionRestore(
        content_hash_snapshot=state.old.content_hash_snapshot,
        base_source_hash_snapshot=state.document.source_hash_snapshot, reason="恢复误删文档"), state.user))
    row = state.rows[-1]
    assert result["status_code"] == "draft" and not writes
    with pytest.raises(AppException):
        asyncio.run(governance.request_publish(row.id, VersionAction(content_hash_snapshot=row.content_hash_snapshot), state.user))
    row.status_code, row.reviewed_by = "approved", state.user.user_id
    asyncio.run(governance.request_publish(row.id, VersionAction(content_hash_snapshot=row.content_hash_snapshot), state.user))
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(publication.process(row.id))
        assert row.publish_status_code == "indexing" and state.old.status_code == "published"
        asyncio.run(publication.process(row.id))
        asyncio.run(publication.process(row.id))
    assert writes == ["/api/v1/knowledge-bases/base-a/knowledge/manual"]
    assert row.status_code == "published" and state.old.status_code == "superseded"
    assert state.document.id == original_id and state.document.weknora_knowledge_no == "restored-copy"
    assert state.document.is_active and state.document.is_model_safe and not state.document.has_external_changes
    assert state.old.weknora_knowledge_no == "old-copy" and state.document.is_base_permissions_inherited


@pytest.mark.parametrize("status, restore", [(403, True), (500, True), (404, False)])
def test_engine_failure_or_ordinary_edit_does_not_create_replacement(state, monkeypatch, status, restore):
    row = approved(state)
    if restore:
        row.restored_from_version_id = state.old.id
        row.content_hash_snapshot = governance.version_hash(row)
    requests = []
    def upstream(request):
        requests.append(request.method)
        return httpx.Response(status)
    async def client(*_): return engine(upstream)
    monkeypatch.setattr(service, "client", client)
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(publication.process(row.id))
    assert requests == ["GET"] and row.publish_status_code == "failed"
    assert state.document.weknora_knowledge_no == "old-copy" and state.old.status_code == "published"


@pytest.mark.parametrize("mode", ["normal", "owner", "review", "approved", "model", "no_permission", "out_of_scope"])
def test_delete_document_is_remote_scoped_and_preserves_history(state, monkeypatch, mode):
    commits = []
    @asynccontextmanager
    async def session():
        async def flush(): pass
        async def commit(): commits.append(True)
        yield SimpleNamespace(add=lambda _: None, flush=flush, commit=commit)
    monkeypatch.setattr(service, "get_session_context", session)
    deleted = []
    async def delete_document(no, base_no): deleted.append((no, base_no))
    async def client(*_): return SimpleNamespace(delete_document=delete_document)
    monkeypatch.setattr(service, "client", client)
    if mode == "owner": state.document.owner_key = "business_document"
    if mode in {"review", "approved"}: state.old.status_code = mode
    if mode == "out_of_scope":
        async def denied(*_, **__): raise AppException("记录不存在或无权访问", 404)
        monkeypatch.setattr(service, "get", denied)
    user = account(service.READ) if mode == "no_permission" else state.user
    async def remove():
        await service.remove(state.document.id, user, KbDocument, service.AUTHORIZATION)
    if mode == "normal":
        asyncio.run(remove())
        assert commits == [True] and not state.document.is_active
        assert state.document.deleted_at and state.document.deleted_by == state.user.user_id
        assert state.rows == [state.old] and state.old.deleted_at is None
        assert deleted == [("old-copy", "base-a")]
    else:
        if mode == "model":
            with model_request_context(), pytest.raises(AppException): asyncio.run(remove())
        else:
            with pytest.raises(AppException): asyncio.run(remove())
        assert not commits and state.document.deleted_at is None
        assert not deleted


@pytest.mark.parametrize("is_base", [False, True])
@pytest.mark.parametrize("failure", [False, True])
def test_remote_delete_failure_preserves_registration_and_base_cascades(state, monkeypatch, is_base, failure):
    monkeypatch.setattr(service, "get_session_context", governance.get_session_context)
    state.base.deleted_at = None
    async def flush(): pass
    @asynccontextmanager
    async def session():
        yield SimpleNamespace(add=lambda _: None, flush=flush, commit=flush)
    monkeypatch.setattr(service, "get_session_context", session)
    async def documents(*_): return [state.document]
    monkeypatch.setattr(repository, "base_documents_for_deletion", documents)
    deleted = []
    async def delete(*args):
        deleted.append(args)
        if failure: raise AppException("远端失败", status_code=502)
    async def client(*_): return SimpleNamespace(delete_base=delete, delete_document=delete)
    monkeypatch.setattr(service, "client", client)
    model, row = (KbKnowledgeBase, state.base) if is_base else (KbDocument, state.document)
    if failure:
        with pytest.raises(AppException):
            asyncio.run(service.remove(row.id, state.user, model, service.AUTHORIZATION))
        assert row.deleted_at is None and state.document.is_active
    else:
        asyncio.run(service.remove(row.id, state.user, model, service.AUTHORIZATION))
        assert row.deleted_at and state.document.deleted_at and not state.document.is_active
    assert deleted == ([("base-a",)] if is_base else [("old-copy", "base-a")])
    assert state.old.deleted_at is None


@pytest.mark.parametrize("is_base", [False, True])
@pytest.mark.parametrize("status", ["deleted", "missing", "denied", "failed", "queued", "foreign"])
def test_engine_delete_accepts_submission_without_polling(is_base, status):
    calls = []
    path = "/api/v1/knowledge-bases/base-a" if is_base else "/api/v1/knowledge/old-copy"
    def upstream(request):
        assert request.url.path == path
        calls.append(request.method)
        if status == "missing": return httpx.Response(404)
        if status == "denied": return httpx.Response(403)
        if status == "failed" and request.method == "DELETE": return httpx.Response(500)
        if status == "deleted" and "DELETE" in calls and request.method == "GET": return httpx.Response(404)
        return httpx.Response(200, json={"success": True, "data": {
            "id": "base-a" if is_base else "old-copy", "knowledge_base_id": "other" if status == "foreign" else "base-a"}})
    client = engine(upstream)
    action = client.delete_base("base-a") if is_base else client.delete_document("old-copy", "base-a")
    if status in {"deleted", "missing", "queued"} or (status == "foreign" and is_base):
        asyncio.run(action)
    else:
        with pytest.raises(AppException): asyncio.run(action)
    if status == "foreign" and not is_base: assert "DELETE" not in calls
    if "DELETE" in calls: assert calls[-1] == "DELETE"


@pytest.mark.parametrize("mode", ["owner", "review", "approved", "model"])
def test_base_delete_checks_children_before_contacting_engine(state, monkeypatch, mode):
    monkeypatch.setattr(service, "get_session_context", governance.get_session_context)
    async def documents(*_): return [state.document]
    monkeypatch.setattr(repository, "base_documents_for_deletion", documents)
    async def no_engine(*_): pytest.fail("未通过删除检查，不应请求引擎")
    monkeypatch.setattr(service, "client", no_engine)
    if mode == "owner": state.document.owner_key = "business_document"
    if mode in {"review", "approved"}: state.old.status_code = mode
    async def remove():
        await service.remove(state.base.id, state.user, KbKnowledgeBase, service.AUTHORIZATION)
    if mode == "model":
        with model_request_context(), pytest.raises(AppException): asyncio.run(remove())
    else:
        with pytest.raises(AppException): asyncio.run(remove())
    assert state.document.deleted_at is None


def test_document_delete_includes_historical_engine_copies(state, monkeypatch):
    @asynccontextmanager
    async def session():
        async def flush(): pass
        yield SimpleNamespace(add=lambda _: None, flush=flush, commit=flush)
    monkeypatch.setattr(service, "get_session_context", session)
    state.rows.append(state.old.model_copy(update={"weknora_knowledge_no": "archived-copy", "status_code": "superseded"}))
    deleted = []
    async def delete(no, base_no): deleted.append((no, base_no))
    async def client(*_): return SimpleNamespace(delete_document=delete)
    monkeypatch.setattr(service, "client", client)
    asyncio.run(service.remove(state.document.id, state.user, KbDocument, service.AUTHORIZATION))
    assert deleted == [("archived-copy", "base-a"), ("old-copy", "base-a")]


@pytest.mark.parametrize("source", ["missing", "unknown", "unavailable", "ready"])
def test_list_checks_engine_even_for_published_history(state, monkeypatch, source):
    monkeypatch.setattr(service, "get_session_context", governance.get_session_context)
    other_base = SimpleNamespace(id=uuid4(), weknora_base_no="base-b", knowledge_base_name="另一知识库")
    other_document = KbDocument(org_id=state.user.org_id, knowledge_base_id=other_base.id,
        document_name="另一操作指南", weknora_knowledge_no="other-copy", source_hash_snapshot="")
    async def records(*_, **__):
        return [(state.document, state.base, state.connection), (other_document, other_base, state.connection)]
    async def names(*_): return {}
    def upstream(request):
        base_no = request.url.params["kb_id"]
        document_no = "old-copy" if base_no == "base-a" else "other-copy"
        assert request.url.params.get_list("ids") == [document_no]
        if base_no == "base-a" and source == "unknown":
            return httpx.Response(403)
        if base_no == "base-a" and source == "missing":
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, json={"data": [{"id": document_no, "knowledge_base_id": base_no,
            "enable_status": "enabled", "parse_status": "pending" if base_no == "base-a" and source == "unavailable" else "completed"}]})
    async def client(*_): return engine(upstream)
    state.base.knowledge_base_name = "制度库"
    monkeypatch.setattr(repository, "management_documents", records)
    async def writable(*_): return {state.document.id}
    monkeypatch.setattr(repository, "writable_document_ids", writable)
    monkeypatch.setattr(repository, "audit_user_names", names)
    monkeypatch.setattr(service, "client", client)
    result, other_result = asyncio.run(service.documents(state.user))
    assert result["engine_status"] == source and result["published_version_no"] == 1
    assert other_result["engine_status"] == "ready"
    assert result["can_delete"] and not result["delete_unavailable_reason"]
    assert state.document.is_active and state.old.status_code == "published"
