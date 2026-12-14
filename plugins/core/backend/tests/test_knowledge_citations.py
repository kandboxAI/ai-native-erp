"""同一文档不因旧快照拒读；串文档分块和读取期间撤权仍拒绝。"""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.core.exceptions import AppException
from app.integrations.knowledge.harness import project_content, project_search
from app.integrations.knowledge.weknora import source_snapshot
from app.modules.knowledge import service
from app.modules.knowledge.schemas import ReadRequest
from test_knowledge_access import account, engine


def test_citation_read_accepts_document_id_without_snapshot():
    assert ReadRequest(document_id=uuid4(), chunk_no="chunk-a").source_hash_snapshot is None
    with pytest.raises(ValidationError):
        ReadRequest(document_id=uuid4(), source_hash_snapshot="a" * 64, chunk_no="../other")


@pytest.mark.parametrize("foreign", [False, True])
def test_exact_chunk_is_checked_against_document_and_base(foreign):
    document = {"id": "doc-a", "knowledge_base_id": "base-a", "parse_status": "completed", "enable_status": "enabled"}
    calls = []

    def upstream(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/knowledge/batch"):
            return httpx.Response(200, json={"data": [document]})
        return httpx.Response(200, json={"data": {"id": "chunk-a", "knowledge_id": "doc-b" if foreign else "doc-a",
            "knowledge_base_id": "base-a", "chunk_index": 12, "content": "规定原文"}})

    operation = engine(upstream).read_chunk("doc-a", "base-a", source_snapshot(document), "chunk-a")
    if foreign:
        with pytest.raises(AppException) as error:
            asyncio.run(operation)
        assert error.value.status_code == 502
    else:
        assert asyncio.run(operation)["content"] == "规定原文"
    assert calls == ["/api/v1/knowledge/batch", "/api/v1/chunks/by-id/chunk-a"]


@pytest.mark.parametrize("revoked", [False, True])
@pytest.mark.parametrize("snapshot", [None, "b" * 64])
def test_citation_rechecks_access_and_protects_content(monkeypatch, revoked, snapshot):
    document = SimpleNamespace(id=uuid4(), source_hash_snapshot="a" * 64, weknora_knowledge_no="doc-a", document_name="规定", is_managed_markdown=False)
    record = (document, SimpleNamespace(weknora_base_no="base-a"), object())
    states = iter([[record], [] if revoked else [record]])

    async def authorized(*_, human_preview=False):
        assert not human_preview
        return next(states)

    class Engine:
        async def read_chunk(self, *args):
            assert args == ("doc-a", "base-a", "a" * 64, "chunk-a")
            return {"id": "chunk-a", "chunk_index": 12, "content": "规定电话13800138000"}

    async def client(*_):
        return Engine()

    monkeypatch.setattr(service, "authorized_rows", authorized)
    monkeypatch.setattr(service, "client", client)
    operation = service.read_document(document.id, account(service.READ), 1, 10,
        source_hash_snapshot=snapshot, chunk_no="chunk-a")
    if revoked:
        with pytest.raises(AppException) as error:
            asyncio.run(operation)
        assert error.value.status_code == 409
    else:
        result = project_content({}, asyncio.run(operation))
        assert result["chunks"][0]["chunk_no"] == "chunk-a"
        assert result["chunks"][0]["chunk_index"] == 12
        from app.integrations.harness_value_policy import model_scalar
        assert result["chunks"][0]["content"] == model_scalar("规定电话13800138000")


def test_search_projector_keeps_chunk_identity_and_drops_unapproved_fields():
    hit = {"document_id": str(uuid4()), "document_name": "制度", "source_hash_snapshot": "a" * 64,
        "chunk_no": "chunk-a", "chunk_index": 12, "content": "规定", "score": 0.8, "truncated": False,
        "engine_url": "https://private-engine", "api_key": "never-return"}
    result = project_search({}, {"results": [hit], "diagnostics": [], "recall_state": "matched"})
    assert result["results"][0]["chunk_no"] == "chunk-a"
    assert "api_key" not in result["results"][0] and "engine_url" not in result["results"][0]
