"""首次关联知识库必须同步目录；来源或同步失败时不提交空登记。"""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.exceptions import AppException
from app.modules.knowledge import repository, service
from app.modules.knowledge.models import AiKnowledgeConnection, KbBaseGrant, KbDocument, KbDocumentVersion, KbKnowledgeBase
from app.modules.knowledge.schemas import KnowledgeBaseWrite
from test_knowledge_access import account


@pytest.mark.parametrize("failure", [None, "inactive", "remote", "foreign_base", "duplicate", "persistence"])
def test_registration_and_initial_sync_are_one_action(monkeypatch, failure):
    user = account(service.AUTHORIZATION)
    connection = SimpleNamespace(id=uuid4(), org_id=user.org_id, is_active=failure != "inactive")
    payload = KnowledgeBaseWrite(connection_id=connection.id, weknora_base_no="base-a", knowledge_base_name="关联知识库")
    calls, writes, commits = [], [], []
    source = {"id": "doc-a", "knowledge_base_id": "other-base" if failure == "foreign_base" else "base-a",
              "type": "file", "file_name": "资料.md", "updated_at": "source-v1",
              "parse_status": "completed", "enable_status": "enabled"}

    class Session:
        async def exec(self, _):
            return SimpleNamespace(all=lambda: [])

        async def commit(self):
            commits.append(True)

    @asynccontextmanager
    async def sessions():
        yield Session()

    async def find(_session, model, item_id, actor, permission, **kwargs):
        assert model is AiKnowledgeConnection and item_id == connection.id
        assert actor is user and permission == service.AUTHORIZATION and kwargs["for_update"]
        return connection

    async def base(base_no):
        assert base_no == "base-a"
        calls.append("GET base")
        return {"id": base_no}

    async def documents(base_no):
        calls.append("GET directory")
        if failure == "remote":
            raise AppException("目录暂不可用", status_code=502)
        return [source, source] if failure == "duplicate" else [source]

    async def client(*_):
        return SimpleNamespace(base=base, documents=documents)

    async def save(_session, model, values, actor, row=None):
        assert calls == ["GET base", "GET directory"]
        assert actor is user and values["org_id"] == user.org_id
        writes.append((model, values))
        return model(**values)

    async def failed_sync(*_):
        raise AppException("模拟本地同步失败", status_code=409)

    monkeypatch.setattr(service, "get_session_context", sessions)
    monkeypatch.setattr(service, "get", find)
    monkeypatch.setattr(service, "client", client)
    monkeypatch.setattr(repository, "save", save)
    async def ready(*_args): return True
    monkeypatch.setattr(repository, "version_schema_ready", ready)
    if failure == "persistence":
        monkeypatch.setattr(repository, "sync_documents", failed_sync)
    if failure:
        with pytest.raises(AppException):
            asyncio.run(service.write_base(payload, user))
        assert commits == []
        if failure != "persistence":
            assert writes == []
    else:
        result = asyncio.run(service.write_base(payload, user))
        assert result["directory_sync"] == {"document_count": 1, "baseline_count": 1, "requires_confirmation": 0}
        assert [model for model, _ in writes] == [KbKnowledgeBase, KbBaseGrant, KbDocument, KbDocumentVersion]
        assert writes[1][1]["operation_key"] == "manage" and writes[1][1]["user_id"] == user.user_id
        assert not any(model.__tablename__ == "kb_read_grant" for model, _ in writes)
        document = writes[2][1]
        assert document["weknora_knowledge_no"] == "doc-a"
        assert document["is_active"] is True and document["is_model_safe"] is True
        baseline = writes[3][1]
        assert baseline["is_engine_baseline"] and baseline["status_code"] == "published"
        assert baseline["wf_instance_id"] is None and baseline["reviewed_by"] is None
        assert baseline["file_id"] is None and baseline["weknora_knowledge_no"] == "doc-a"
        assert len(commits) == 1
