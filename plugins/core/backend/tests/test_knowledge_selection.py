"""本条消息指定知识库时，选择范围与文档读取授权必须取交集。"""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.modules.knowledge import repository, service
from app.modules.knowledge.schemas import BaseOptionsRequest, SearchRequest
from test_knowledge_access import account


def sql(statement):
    return str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def test_selected_bases_intersect_documents_and_empty_selection_never_expands():
    actor = account(service.READ)
    base_id, document_id = uuid4(), uuid4()
    selected = sql(repository.readable_statement(actor, [document_id], [base_id]))
    assert f"kb_knowledge_base.id IN ('{base_id}')" in selected
    assert f"kb_document.id IN ('{document_id}')" in selected
    assert "kb_read_grant.user_id" in selected and "kb_document_version.status_code = 'published'" in selected
    empty = sql(repository.readable_statement(actor, knowledge_base_ids=[]))
    assert "kb_knowledge_base.id IN (NULL)" in empty and "1 != 1" in empty
    assert SearchRequest(query="问题", knowledge_base_ids=[]).knowledge_base_ids == []
    with pytest.raises(ValidationError):
        SearchRequest(query="问题", knowledge_base_ids=["invalid-id"])


def test_readable_base_picker_reuses_document_grants_without_document_count_limit(monkeypatch):
    captured = []
    actor = account(service.READ)
    class Session:
        async def exec(self, statement):
            captured.append(sql(statement))
            return SimpleNamespace(all=lambda: [(uuid4(), "员工制度"), (uuid4(), "设备制度")])
    @asynccontextmanager
    async def sessions():
        yield Session()
    async def ready(_session):
        pass
    monkeypatch.setattr(repository, "require_access_schema", ready)
    monkeypatch.setattr(repository, "require_version_schema", ready)
    monkeypatch.setattr(service, "get_session_context", sessions)
    result = asyncio.run(service.readable_base_options(BaseOptionsRequest(query="制度", limit=1), actor))
    assert len(result["bases"]) == 1 and result["has_more"] and result["next_offset"] == 1
    statement = captured[0]
    assert "SELECT DISTINCT kb_knowledge_base.id, kb_knowledge_base.knowledge_base_name" in statement
    assert "kb_read_grant.user_id" in statement and str(actor.user_id) in statement
    assert "LIMIT 2" in statement and "is_model_safe IS true" in statement
    assert "credential_value" not in statement


def test_empty_selected_authorized_scope_never_calls_engine(monkeypatch):
    seen = []
    base_id = uuid4()
    actor = account(service.READ)
    async def authorized(user, document_ids=None, knowledge_base_ids=None):
        assert user is actor
        seen.append((document_ids, knowledge_base_ids))
        return []
    monkeypatch.setattr(service, "authorized_rows", authorized)
    monkeypatch.setattr(service, "client", lambda *_: pytest.fail("empty scope must not call engine"))
    result = asyncio.run(service.search(SearchRequest(query="制度", knowledge_base_ids=[base_id]), actor))
    assert result["recall_state"] == "empty_authorized_scope" and seen == [(None, [base_id])]
