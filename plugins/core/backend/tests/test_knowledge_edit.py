"""知识编辑覆盖版本冲突、原文隔离、远端更新确认及 Harness 写授权。"""

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth.dependencies import get_current_user
from app.core.exceptions import AppException
from app.framework.router import framework_router
from app.integrations.knowledge.weknora import WeKnoraClient, base_snapshot, source_snapshot
from app.modules.knowledge import configuration, service, governance
from app.modules.knowledge.models import KbDocument, KbDocumentVersion
from app.modules.knowledge.schemas import ConnectionAccess, DocumentEdit, DocumentReplacement, FileDocumentUpload, KnowledgeBaseCreate, KnowledgeBaseEdit, ManualDocumentCreate
from test_knowledge_access import account, engine


def record(**changes):
    return {"id": "doc-a", "knowledge_base_id": "base-a", "title": "原制度", "type": "manual",
            "metadata": {"content": "# 原正文"}, "updated_at": "v1", "parse_status": "completed",
            "enable_status": "enabled", **changes}


@pytest.mark.parametrize(("file_name", "content_type", "auto_submit"), [
    ("材料.pdf", "application/pdf", False),
    ("campus.jpg", "image/jpeg", True),
    ("campus.JPEG", "image/jpeg", True),
])
def test_attachment_upload_reuses_file_center_and_creates_file_draft(monkeypatch, file_name, content_type, auto_submit):
    user = account(service.CONTRIBUTE)
    base_id, file_id = uuid4(), uuid4()

    @asynccontextmanager
    async def session():
        yield None

    async def ready(_session):
        pass

    async def base(_session, _model, item_id, actor, permission):
        assert (item_id, actor, permission) == (base_id, user, service.CONTRIBUTE)
        return SimpleNamespace(org_id=user.org_id)

    async def upload(**kwargs):
        assert kwargs == dict(scene_code=service.UPLOAD_SCENE, file_name=file_name,
                              content_type=content_type, content=b"%PDF", user=user)
        return {"id": str(file_id)}

    async def create(item_id, payload, actor, *, from_file, folder_id, submit_on_upload):
        assert (item_id, payload.file_id, actor, from_file) == (base_id, file_id, user, True)
        assert folder_id is None
        assert submit_on_upload is auto_submit
        return {"version_status_code": "draft"}

    monkeypatch.setattr(governance, "get_session_context", session)
    monkeypatch.setattr(governance.repo, "require_version_schema", ready)
    monkeypatch.setattr(service, "get", base)
    monkeypatch.setattr(service.file_service, "upload_bytes", upload)
    monkeypatch.setattr(governance, "create_document", create)
    payload = FileDocumentUpload(file_name=file_name, content_type=content_type, content_base64="JVBERg==")
    result = asyncio.run(governance.upload_document(base_id, payload, user, submit_on_upload=auto_submit))
    assert result == {"version_status_code": "draft"}


@pytest.mark.parametrize("size", [200_000, 200_001])
def test_manual_content_character_limit_for_creation_edit_and_engine_read(size):
    # 中文和非 BMP 字符均按字符计数，覆盖完整正文与局部替换的边界。
    content = "中😀" * (size // 2) + "中" * (size % 2)
    operations = [
        lambda: ManualDocumentCreate(document_name="长文档", content=content),
        lambda: DocumentEdit(content=content, source_hash_snapshot="a" * 64),
        lambda: DocumentReplacement(before=content, after="替换"),
        lambda: DocumentReplacement(before="原文", after=content),
        lambda: WeKnoraClient.manual_content(record(metadata={"content": content})),
    ]
    for operation in operations:
        if size == 200_000:
            operation()
        else:
            with pytest.raises((ValidationError, AppException)):
                operation()


def test_adapter_updates_manual_source_and_checks_result():
    before = record()
    after = record(title="新制度", metadata={"content": "# 新正文"}, updated_at="v2", parse_status="pending")
    calls = []

    def upstream(request):
        calls.append(request)
        if request.method == "PUT":
            assert request.url.path == "/api/v1/knowledge/manual/doc-a"
            assert json.loads(request.content) == {"title": "新制度", "content": "# 新正文", "status": "publish"}
            return httpx.Response(200, json={"success": True, "data": after})
        return httpx.Response(200, json={"data": before if len(calls) == 1 else after})

    updated = asyncio.run(engine(upstream).edit_document("doc-a", "base-a", source_snapshot(before), "新制度", "# 新正文"))
    assert updated == after and source_snapshot(updated) != source_snapshot(before)


@pytest.mark.parametrize("changes, expected", [
    ({"knowledge_base_id": "other-base"}, 409),
    ({"updated_at": "new-version"}, 409),
    ({"type": "file"}, 422),
])
def test_adapter_rejects_stale_or_wrong_source_before_writing(changes, expected):
    def upstream(request):
        assert request.method == "GET"
        return httpx.Response(200, json={"data": record(**changes)})

    with pytest.raises(AppException) as error:
        asyncio.run(engine(upstream).edit_document("doc-a", "base-a", source_snapshot(record()), "新标题", "新正文"))
    assert error.value.status_code == expected


@pytest.mark.parametrize("content", [None, "# 替换正文"])
def test_uploaded_markdown_rejects_title_and_body_edits(content):
    before = record(type="file", file_name="制度.md")
    def upstream(request):
        assert request.method == "GET"
        return httpx.Response(200, json={"data": before})

    with pytest.raises(AppException) as error:
        asyncio.run(engine(upstream).edit_document("doc-a", "base-a", source_snapshot(before), "新标题", content))
    assert error.value.status_code == 422


def test_creates_real_base_with_models_from_bound_connection():
    requests = []
    payload = KnowledgeBaseCreate(connection_id=uuid4(), knowledge_base_name="企业制度", description="制度与手册",
                                  embedding_model_no="emb-a", summary_model_no="qa-a", vision_model_no="vlm-a")
    vision = {"enabled": True, "model_id": "vlm-a"}

    def upstream(request):
        requests.append(request)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [
                {"id": "emb-a", "type": "Embedding", "api_key": "never-return"},
                {"id": "qa-a", "type": "KnowledgeQA"},
                {"id": "vlm-a", "type": "KnowledgeQA", "parameters": {"supports_vision": True}},
            ]})
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["type"] == "document" and body["embedding_model_id"] == "emb-a"
            assert body["summary_model_id"] == "qa-a" and body["chunking_config"]["chunk_size"] == 512
            assert body["vlm_config"] == vision
            assert "tenant_id" not in body and "api_key" not in body
        return httpx.Response(200, json={"data": {"id": "base-new", "name": "企业制度", "vlm_config": vision}})

    created = asyncio.run(engine(upstream).create_base(payload))
    assert created["id"] == "base-new" and [r.method for r in requests] == ["GET", "POST", "GET"]


@pytest.mark.parametrize("stale, description", [(False, "新说明"), (False, None), (True, "新说明")])
def test_base_edit_preserves_indexing_and_rejects_stale_version(stale, description):
    before = {"id": "base-a", "name": "原库", "description": "原说明", "updated_at": "v1"}
    payload = KnowledgeBaseEdit(knowledge_base_name="新库", description=description,
                                source_hash_snapshot="a" * 64 if stale else base_snapshot(before))
    expected_description = "原说明" if description is None else description
    reads = []
    writes = []

    def upstream(request):
        if request.method == "PUT":
            writes.append(request)
            assert json.loads(request.content) == {"name": "新库", "description": expected_description}
            return httpx.Response(200, json={"success": True})
        reads.append(request)
        return httpx.Response(200, json={"data": before if len(reads) == 1 else {**before, "name": "新库", "description": expected_description}})

    if stale:
        with pytest.raises(AppException) as error:
            asyncio.run(engine(upstream).edit_base("base-a", payload))
        assert error.value.status_code == 409 and not writes
    else:
        assert asyncio.run(engine(upstream).edit_base("base-a", payload))["name"] == "新库"
        assert len(writes) == 1


@pytest.mark.parametrize("operation", ["enable", "disable", "replace"])
def test_base_vision_edit_preserves_language_and_instructions(operation):
    enabled = operation != "disable"
    vision = {"enabled": enabled, "description_language": "zh", "custom_instructions": "保留原设置"}
    if enabled:
        vision["model_id"] = "vlm-a"
    record = {"id": "base-a", "name": "资料·设备维护", "description": "设备手册",
              "vlm_config": {"enabled": operation != "enable", "model_id": "vlm-old",
                             "description_language": "zh", "custom_instructions": "保留原设置", "api_key": "never-forward"}}
    payload = KnowledgeBaseEdit(knowledge_base_name=record["name"], source_hash_snapshot=base_snapshot(record),
                               is_vision_enabled=enabled, vision_model_no="vlm-a" if enabled else None)
    def upstream(request):
        if request.url.path.endswith("/models"):
            assert enabled
            return httpx.Response(200, json={"data": [{"id": "vlm-a", "type": "VLLM"}]})
        assert request.url.path.endswith("/knowledge-bases/base-a")
        if request.method == "PUT":
            body = json.loads(request.content)
            assert body == {"name": record["name"], "description": record["description"], "vlm_config": vision}
            record["vlm_config"] = body["vlm_config"]
        return httpx.Response(200, json={"data": record})
    assert asyncio.run(engine(upstream).edit_base("base-a", payload))["vlm_config"] == vision


def test_vision_model_options_match_weknora_capabilities_and_display_name():
    catalog = [
        {"id": "vision", "type": "VLLM", "name": "vlm", "display_name": "WeKnoraCloud 视觉"},
        {"id": "flash", "type": "KnowledgeQA", "name": "deepseek/deepseek-flash",
         "parameters": {"supports_vision": True, "api_key": "never-return"}},
        {"id": "text", "type": "KnowledgeQA", "name": "纯文本", "parameters": {"supports_vision": False}},
    ]

    def upstream(request):
        path = request.url.path
        data = catalog if path.endswith("/models") else [] if path.endswith("/knowledge-bases") else {"version": "test"}
        return httpx.Response(200, json={"data": data})

    client = engine(upstream)
    options = asyncio.run(client.inspect())["vision_models"]
    assert [item["external_no"] for item in options] == ["vision", "flash"]
    assert options[0]["display_name"] == "WeKnoraCloud 视觉"
    assert options[1]["supports_vision"] is True and "never-return" not in json.dumps(options)
    assert asyncio.run(client.models())[:2] == options


def test_model_preview_uses_unsaved_key_and_space_for_all_model_types(monkeypatch):
    user = account(service.CONNECTION)
    origin = "https://knowledge.example/api/v1"
    current = SimpleNamespace(org_id=user.org_id, base_url=origin, weknora_tenant_no="7")
    catalog = {"rerank_models": "Rerank", "embedding_models": "Embedding",
               "summary_models": "KnowledgeQA", "vision_models": "VLLM"}

    @asynccontextmanager
    async def session():
        yield None

    async def ready(*_args, **_kwargs):
        return True

    async def get_connection(*_args, **_kwargs):
        return current

    def upstream(request):
        assert request.url.path == "/api/v1/models"
        assert request.headers["X-API-Key"] == "draft-key"
        assert request.headers["X-Tenant-ID"] == "8"
        return httpx.Response(200, json={"data": [{"id": kind, "type": kind} for kind in catalog.values()]})

    monkeypatch.setattr(configuration, "get_session_context", session)
    monkeypatch.setattr(configuration.repo, "require_configuration_schema", ready)
    monkeypatch.setattr(configuration.repo, "binding_org_exists", ready)
    monkeypatch.setattr(configuration.secret_store, "allowed_origins", lambda: [origin])
    monkeypatch.setattr(service, "get", get_connection)
    monkeypatch.setattr(configuration, "WeKnoraClient", lambda target, credential: WeKnoraClient(
        target, credential, transport=httpx.MockTransport(upstream)
    ))

    payload = ConnectionAccess(base_url=origin, api_key="draft-key", weknora_tenant_no="8")
    result = asyncio.run(configuration.preview_models(payload, user, uuid4()))
    assert {group: [row["external_no"] for row in models] for group, models in result.items()} == {
        group: [kind] for group, kind in catalog.items()
    }


def test_legacy_engine_saves_vision_chat_model_with_native_config_endpoint():
    record = {"id": "base-a", "name": "资料·设备维护", "description": "设备手册", "embedding_model_id": "emb",
              "summary_model_id": "qa", "chunking_config": {"chunk_size": 512, "chunk_overlap": 50}}
    payload = KnowledgeBaseEdit(knowledge_base_name=record["name"], source_hash_snapshot=base_snapshot(record),
                               is_vision_enabled=True, vision_model_no="flash")
    writes = []

    def upstream(request):
        path = request.url.path
        if path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "flash", "type": "KnowledgeQA", "parameters": {"supports_vision": True}}]})
        if request.method == "PUT":
            writes.append(path)
            body = json.loads(request.content)
            if path.endswith("/knowledge-bases/base-a"):
                return httpx.Response(400, json={"success": False, "error": {
                    "message": "vlm_config.model_id: model type is KnowledgeQA, want VLLM"}})
            assert body["multimodal"] == {"enabled": True}
            assert body["llmModelId"] == "qa" and body["documentSplitting"]["chunkOverlap"] == 50
            record["vlm_config"] = body["vlm_config"]
        return httpx.Response(200, json={"data": record})

    assert asyncio.run(engine(upstream).edit_base("base-a", payload))["vlm_config"]["model_id"] == "flash"
    assert writes == ["/api/v1/knowledge-bases/base-a", "/api/v1/initialization/config/base-a"]


def test_base_and_model_management_requires_management_permission():
    reader = account(service.READ)
    for operation in (service.base_models(uuid4(), reader), service.base_editor(uuid4(), reader),
                      service.create_engine_base(None, reader), service.edit_base(uuid4(), None, reader)):
        with pytest.raises(AppException) as error:
            asyncio.run(operation)
        assert error.value.status_code == 403


@pytest.mark.parametrize("case", ["empty", "missing", "summary", "occupied", "invalid", "ignored"])
def test_base_model_edit_preserves_config_and_checks_engine_limits(case):
    before = {"id": "base-a", "name": "原库", "description": "原说明",
        "embedding_model_id": "" if case == "missing" else "emb-a",
        "summary_model_id": "" if case == "missing" else "qa-a",
        "chunking_config": {"chunk_size": 1024, "chunk_overlap": 80,
            "enable_parent_child": True, "parent_chunk_size": 4096,
            "parser_engine_rules": [{"file_type": "pdf", "parser_engine": "docreader"}]},
        "vlm_config": {"enabled": True, "model_id": "vlm-a", "custom_instructions": "保留视觉设置", "api_key": "never-forward"},
        "asr_config": {"enabled": True, "model_id": "asr-a", "language": "zh"},
        "storage_provider_config": {"provider": "minio"}, "storage_backend_id": "storage-a",
        "extract_config": {"enabled": True, "tags": ["制度"], "custom_instructions": "保留提取设置"},
        "question_generation_config": {"enabled": True, "question_count": 5, "custom_instructions": "保留问题设置"}}
    saved = dict(before)
    writes = []
    embedding = "emb-a" if case == "summary" else "emb-b"
    payload = KnowledgeBaseEdit(knowledge_base_name="新库", source_hash_snapshot=base_snapshot(before),
        embedding_model_no=embedding, summary_model_no="missing" if case == "invalid" else "qa-b")

    def upstream(request):
        path = request.url.path
        if path.endswith("/models"):
            return httpx.Response(200, json={"data": [
                {"id": no, "type": kind} for no, kind in [("emb-a", "Embedding"), ("emb-b", "Embedding"), ("qa-b", "KnowledgeQA")]]})
        if path.endswith("/knowledge"):
            assert request.url.params["page_size"] == "1"
            return httpx.Response(200, json={"data": [{"id": "doc-a"}] if case in {"summary", "occupied", "missing"} else [], "total": 1 if case in {"summary", "occupied", "missing"} else 0})
        if request.method == "PUT":
            writes.append(request)
            body = json.loads(request.content)
            if "/initialization/" in path:
                assert body["embeddingModelId"] == embedding and body["llmModelId"] == "qa-b"
                assert body["documentSplitting"]["chunkOverlap"] == 80
                assert body["documentSplitting"]["enableParentChild"] is True
                assert body["documentSplitting"]["parserEngineRules"] == before["chunking_config"]["parser_engine_rules"]
                assert body["storageProvider"] == "minio" and body["storageBackendId"] == "storage-a"
                assert body["vlm_config"]["custom_instructions"] == "保留视觉设置"
                assert body["asr_config"] == before["asr_config"]
                assert body["nodeExtract"]["enabled"] and body["questionGeneration"]["questionCount"] == 5
                assert "never-forward" not in request.content.decode()
                if case != "ignored":
                    saved.update(embedding_model_id=embedding, summary_model_id="qa-b")
            else:
                saved.update(name=body["name"], description=body["description"])
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"data": saved})

    if case in {"occupied", "invalid", "ignored"}:
        with pytest.raises(AppException) as error:
            asyncio.run(engine(upstream).edit_base("base-a", payload))
        assert error.value.status_code == {"occupied": 409, "invalid": 422, "ignored": 502}[case]
        if case != "ignored":
            assert not writes
    else:
        result = asyncio.run(engine(upstream).edit_base("base-a", payload))
        assert result["embedding_model_id"] == embedding and result["summary_model_id"] == "qa-b"
        assert len(writes) == 2


@pytest.mark.parametrize("exempt", [False, True])
def test_base_review_exemption_is_saved_and_editable(monkeypatch, exempt):
    from unittest.mock import AsyncMock
    from app.modules.knowledge.models import AiKnowledgeConnection, KbKnowledgeBase

    user = account(service.AUTHORIZATION)
    connection = SimpleNamespace(id=uuid4(), org_id=user.org_id, is_active=True, weknora_vision_model_no=None)
    remote = {"id": "base-a", "name": "知识库", "embedding_model_id": "emb"}
    engine_client = SimpleNamespace(create_base=AsyncMock(return_value=remote),
        base=AsyncMock(return_value=remote), edit_base=AsyncMock(), base_has_documents=AsyncMock(return_value=False))
    session = SimpleNamespace(commit=AsyncMock())
    saved = []

    @asynccontextmanager
    async def sessions():
        yield session

    async def save(_session, model, values, actor, row=None):
        assert actor is user and model is KbKnowledgeBase
        saved.append(values)
        if row is None:
            return KbKnowledgeBase(**values)
        for key, value in values.items():
            setattr(row, key, value)
        return row

    monkeypatch.setattr(service, "get_session_context", sessions)
    monkeypatch.setattr(service, "get", AsyncMock(return_value=connection))
    monkeypatch.setattr(service, "client", AsyncMock(return_value=engine_client))
    monkeypatch.setattr(service.repo, "save", save)
    monkeypatch.setattr(service, "grant_creator_management", AsyncMock())
    created = asyncio.run(service.create_engine_base(KnowledgeBaseCreate(connection_id=connection.id,
        knowledge_base_name="知识库", embedding_model_no="emb", is_review_exempt=exempt), user))
    assert created["is_review_exempt"] is exempt
    base = KbKnowledgeBase(**saved[0])

    async def get(_session, model, *_args, **_kwargs):
        return connection if model is AiKnowledgeConnection else base

    monkeypatch.setattr(service, "get", get)
    assert asyncio.run(service.base_editor(base.id, user))["is_review_exempt"] is exempt
    edit = dict(knowledge_base_name="知识库", source_hash_snapshot=base_snapshot(remote))
    # 老客户端不传字段时保留设置；显式勾选或取消时才更新。
    asyncio.run(service.edit_base(base.id, KnowledgeBaseEdit(**edit), user))
    assert base.is_review_exempt is exempt
    asyncio.run(service.edit_base(base.id, KnowledgeBaseEdit(**edit, is_review_exempt=not exempt), user))
    assert base.is_review_exempt is not exempt


@pytest.mark.parametrize("connection_count", [0, 1, 2])
def test_default_base_creation_uses_unique_org_connection_and_configured_models(monkeypatch, connection_count):
    from unittest.mock import AsyncMock
    from app.core import config

    user = account(service.AUTHORIZATION)
    connections = [SimpleNamespace(id=uuid4(), org_id=user.org_id, is_active=True, weknora_vision_model_no="vlm-a")
                   for _ in range(connection_count)]
    connections += [SimpleNamespace(org_id=uuid4(), is_active=True), SimpleNamespace(org_id=user.org_id, is_active=False)]
    monkeypatch.setattr(service.repo, "list_rows", AsyncMock(return_value=connections))
    models = [{"external_no": "emb", "name": "默认向量", "type": "Embedding"},
              {"external_no": "qa", "name": "默认摘要", "type": "KnowledgeQA"}]
    monkeypatch.setattr(service, "client", AsyncMock(return_value=SimpleNamespace(models=AsyncMock(return_value=models))))
    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(
        knowledge_position_embedding_model="默认向量", knowledge_position_summary_model="默认摘要"))
    create = AsyncMock()
    monkeypatch.setattr(service, "create_engine_base_in_session", create)
    if connection_count != 1:
        with pytest.raises(AppException, match="有且仅有一个"):
            asyncio.run(service.create_default_base_in_session(None, user.org_id, "项目·新项目", user))
        create.assert_not_awaited()
    else:
        asyncio.run(service.create_default_base_in_session(None, user.org_id, "项目·新项目", user))
        payload = create.await_args.args[1]
        assert (payload.connection_id, payload.knowledge_base_name) == (connections[0].id, "项目·新项目")
        assert payload.is_review_exempt is True
        assert (payload.embedding_model_no, payload.summary_model_no) == ("emb", "qa")
        assert payload.vision_model_no == "vlm-a"


def test_model_choices_mark_env_defaults_without_exposing_settings(monkeypatch):
    from unittest.mock import AsyncMock
    from app.core import config
    user = account(service.AUTHORIZATION)
    @asynccontextmanager
    async def sessions():
        yield None
    monkeypatch.setattr(service, "get_session_context", sessions)
    monkeypatch.setattr(service, "get", AsyncMock(return_value=SimpleNamespace(is_active=True)))
    models = [{"external_no": "emb-a", "name": "qwen3-vl-embedding", "type": "Embedding"},
              {"external_no": "qa-a", "name": "deepseek-v4.1-flash", "type": "KnowledgeQA"},
              {"external_no": "qa-b", "name": "其他模型", "type": "KnowledgeQA"}]
    monkeypatch.setattr(service, "client", AsyncMock(return_value=SimpleNamespace(models=AsyncMock(return_value=models))))
    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(
        knowledge_position_embedding_model="qwen3-vl-embedding", knowledge_position_summary_model="qa-a"))
    result = asyncio.run(service.base_models(uuid4(), user))
    assert [row["external_no"] for row in result if row.get("is_default")] == ["emb-a", "qa-a"]


@pytest.mark.parametrize("failure, kind", [(False, "manual"), (True, "manual"), (False, "file")])
def test_draft_adoption_preserves_published_access_even_when_remote_read_fails(monkeypatch, failure, kind):
    user = account(service.AUTHORIZATION, service.READ)
    connection = SimpleNamespace(id=uuid4(), is_active=True)
    base = SimpleNamespace(id=uuid4(), connection_id=connection.id, weknora_base_no="base-a", is_active=True)
    document = KbDocument(org_id=user.org_id, knowledge_base_id=base.id, weknora_knowledge_no="doc-a",
                          document_name="原制度", source_hash_snapshot=source_snapshot(record()), is_active=True, is_model_safe=True)
    commits = []

    async def commit():
        commits.append(True)

    @asynccontextmanager
    async def session():
        yield SimpleNamespace(commit=commit)

    async def get(_session, model, item_id, actor, permission, **_kwargs):
        assert actor is user and permission == service.AUTHORIZATION
        return {document.id: document, base.id: base, connection.id: connection}[item_id]

    async def save(_session, model, values, actor, row=None):
        assert model is KbDocumentVersion
        return KbDocumentVersion(**values)

    async def checked(*_args):
        if failure: raise AppException("上游读取失败", status_code=502)
        return record(type=kind)

    async def edit(*_args):
        raise AssertionError("保存草稿不能写入引擎")

    async def client(*_args):
        return SimpleNamespace(editable_document=checked, edit_document=edit, manual_content=WeKnoraClient.manual_content)

    monkeypatch.setattr(governance, "get_session_context", session)
    async def history(*_args): return []
    monkeypatch.setattr(service.repo, "version_history", history)
    async def readable(_session, document_id, actor):
        return document_id == document.id and service.READ in actor.permissions
    monkeypatch.setattr(service.repo, "human_can_read", readable)
    monkeypatch.setattr(service, "get", get)
    monkeypatch.setattr(service.repo, "save", save)
    monkeypatch.setattr(service, "client", client)
    payload = DocumentEdit(document_name="新标题", content="新正文", source_hash_snapshot=document.source_hash_snapshot)
    if kind == "file":
        with pytest.raises(AppException) as error:
            asyncio.run(service.edit_document(document.id, payload, user))
        assert error.value.status_code == 422 and document.is_active and document.is_model_safe and not commits
        return
    if failure:
        with pytest.raises(AppException):
            asyncio.run(service.edit_document(document.id, payload, user))
    else:
        result = asyncio.run(service.edit_document(document.id, payload, user))
        assert result["status_code"] == "draft"
    assert document.document_name == "原制度" and document.is_active and document.is_model_safe
    assert commits == ([] if failure else [True])


def test_edit_requires_manage_permission_and_valid_version():
    with pytest.raises(AppException) as error:
        asyncio.run(service.edit_document(uuid4(), None, account(service.READ)))
    assert error.value.status_code == 403
    with pytest.raises(ValidationError):
        DocumentEdit(document_name="标题", content="正文", source_hash_snapshot="")


@pytest.mark.parametrize("edit_fields", [
    {"document_name": "制度", "content": "新正文"},
    {"content": "中😀" * 100_000},
    {"replacements": [{"before": "原规定", "after": "修订规定"}]},
])
def test_harness_edit_requires_confirmation_and_never_opens_management_source(monkeypatch, edit_fields):
    from app.integrations import harness_api

    app = FastAPI()
    app.include_router(framework_router)
    user = account(service.AUTHORIZATION)
    app.dependency_overrides[get_current_user] = lambda: user
    calls = []

    async def edit(item_id, payload, actor):
        assert actor is user
        assert payload.content == edit_fields.get("content")
        calls.append((item_id, payload))
        return {"secret_source": "never-return"}

    async def consume(token, *_args):
        assert token == "confirmed-token"

    monkeypatch.setattr(service, "edit_document", edit)
    monkeypatch.setattr(harness_api, "issue_grant", lambda *_args: "confirmed-token")
    monkeypatch.setattr(harness_api, "consume_grant", consume)
    item_id = uuid4()
    request = {"method": "PUT", "path": f"/api/knowledge/documents/{item_id}/edit",
               "body": {**edit_fields, "source_hash_snapshot": "a" * 64}}
    with TestClient(app) as client:
        assert client.post("/api/harness/api", json={"method": "GET", "path": request["path"]}).status_code == 403
        for method, path, body in [
            ("POST", f"/api/knowledge/versions/{uuid4()}/submit", {"content_hash_snapshot": "a" * 64}),
            ("POST", f"/api/knowledge/bases/{uuid4()}/documents/manual", {"document_name": "新制度", "content": "# 制度"}),
            ("POST", f"/api/knowledge/bases/{uuid4()}/documents/upload",
             {"file_name": "材料.pdf", "content_type": "application/pdf", "content_base64": "JVBERg=="}),
            ("POST", f"/api/knowledge/bases/{uuid4()}/documents/upload",
             {"uploaded_file_id": str(uuid4()), "expected_sha256": "a" * 64}),
        ]:
            preview = client.post("/api/harness/api", json={"method": method, "path": path, "body": body})
            assert preview.status_code == 409 and preview.json()["data"]["approval_required"]
        assert client.post("/api/harness/api", json={"method": "POST", "path": f"/api/knowledge/bases/{uuid4()}/documents/file", "body": {"file_id": str(uuid4())}}).status_code == 403
        response = client.post("/api/harness/api", json=request)
        assert response.status_code == 409 and response.json()["data"]["approval_required"]
        for method, path in [("POST", "/api/knowledge/bases/create"), ("PUT", f"/api/knowledge/bases/{uuid4()}"),
                             ("POST", f"/api/knowledge/versions/{uuid4()}/publish"), ("POST", f"/api/knowledge/versions/{uuid4()}/reconcile"),
                             ("GET", f"/api/knowledge/documents/{uuid4()}/versions")]:
            assert client.post("/api/harness/api", json={"method": method, "path": path}).status_code == 403
        assert not calls
        token = client.post("/api/harness/write-approval", json=request).json()["data"]["write_approval"]
        response = client.post("/api/harness/api", json={**request, "write_approval": token})
        assert response.status_code == 200 and response.json()["data"]["ok"]
        assert len(calls) == 1 and "never-return" not in response.text
        app.dependency_overrides[get_current_user] = lambda: account(service.READ)
        assert client.post("/api/harness/api", json=request).status_code == 403
        app.dependency_overrides[get_current_user] = lambda: user.model_copy(update={"enabled_plugin_keys": []})
        assert client.post("/api/harness/api", json=request).status_code == 404


def test_weknora_question_generation_default_and_backfill(monkeypatch):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    import httpx
    from pydantic import SecretStr
    from app.integrations.knowledge.weknora import BoundCredential, WeKnoraClient
    from app.modules.knowledge.models import AiKnowledgeConnection, KbKnowledgeBase
    from app.modules.knowledge.schemas import KnowledgeBaseCreate

    created_payloads = []
    config_puts = []
    saved_bases = {
        "kb-existing": {
            "id": "kb-existing",
            "name": "历史制度库",
            "description": "汇总企业规章与办事指引",
            "embedding_model_id": "emb-1",
            "summary_model_id": "qa-1",
            "chunking_config": {"chunk_size": 512, "chunk_overlap": 50},
            "question_generation_config": {"enabled": False},
        },
        "kb-already": {
            "id": "kb-already",
            "name": "已开启库",
            "description": "已有描述",
            "embedding_model_id": "emb-1",
            "summary_model_id": "qa-1",
            "chunking_config": {"chunk_size": 512, "chunk_overlap": 50},
            "question_generation_config": {"enabled": True, "question_count": 3},
        },
        "kb-nomodel": {
            "id": "kb-nomodel",
            "name": "无摘要模型库",
            "description": "",
            "embedding_model_id": "emb-1",
            "summary_model_id": "",
            "chunking_config": {"chunk_size": 512, "chunk_overlap": 50},
            "question_generation_config": {"enabled": False},
        },
    }

    def handler(request: httpx.Request):
        path = request.url.path.removeprefix("/api/v1")
        if request.method == "GET" and path == "/models":
            return httpx.Response(200, json={"data": [
                {"id": "emb-1", "name": "emb", "type": "Embedding"},
                {"id": "qa-1", "name": "qa", "type": "KnowledgeQA"},
            ]})
        if request.method == "POST" and path == "/knowledge-bases":
            body = json.loads(request.content)
            created_payloads.append(body)
            saved_bases["kb-new"] = {
                "id": "kb-new",
                "name": body["name"],
                "description": body.get("description", ""),
                "embedding_model_id": body["embedding_model_id"],
                "summary_model_id": body.get("summary_model_id", ""),
                "question_generation_config": body.get("question_generation_config"),
            }
            return httpx.Response(200, json={"data": {"id": "kb-new"}})
        if request.method == "GET" and path.startswith("/knowledge-bases/"):
            base_no = path.split("/")[-1]
            return httpx.Response(200, json={"data": saved_bases[base_no]})
        if request.method == "PUT" and path.startswith("/initialization/config/"):
            base_no = path.split("/")[-1]
            body = json.loads(request.content)
            config_puts.append((base_no, body))
            saved_bases[base_no]["question_generation_config"] = {
                "enabled": body["questionGeneration"]["enabled"],
                "question_count": body["questionGeneration"].get("questionCount"),
            }
            return httpx.Response(200, json={"data": {}})
        return httpx.Response(404)

    connection = AiKnowledgeConnection(
        id=uuid4(),
        org_id=uuid4(),
        connection_name="默认引擎",
        base_url="https://wk.example.com/api/v1",
        credential_binding_id=uuid4(),
        is_active=True,
    )
    credential = BoundCredential(connection.credential_binding_id, SecretStr("sk-secret"), "https://wk.example.com/api/v1", None)
    engine = WeKnoraClient(connection, credential, transport=httpx.MockTransport(handler))

    # 1) 连接默认开启 AI 问题生成（默认 3 条），建库时自动传给 WeKnora
    assert service.connection_question_generation(connection) == {"enabled": True, "question_count": 3}
    created = asyncio.run(engine.create_base(KnowledgeBaseCreate(
        connection_id=connection.id,
        knowledge_base_name="新知识库",
        description="新库描述",
        embedding_model_no="emb-1",
        summary_model_no="qa-1",
    )))
    assert created["id"] == "kb-new"
    assert created_payloads[0]["question_generation_config"] == {"enabled": True, "question_count": 3}

    # 2) 批量补齐已有知识库：更新未开启的、跳过已开启与缺模型的、并缓存知识库描述
    b_existing = KbKnowledgeBase(id=uuid4(), org_id=connection.org_id, connection_id=connection.id,
                                 weknora_base_no="kb-existing", knowledge_base_name="历史制度库", is_active=True)
    b_already = KbKnowledgeBase(id=uuid4(), org_id=connection.org_id, connection_id=connection.id,
                                weknora_base_no="kb-already", knowledge_base_name="已开启库", is_active=True)
    b_nomodel = KbKnowledgeBase(id=uuid4(), org_id=connection.org_id, connection_id=connection.id,
                                weknora_base_no="kb-nomodel", knowledge_base_name="无摘要模型库", is_active=True)
    by_id = {row.id: row for row in (b_existing, b_already, b_nomodel)}

    class FakeDb:
        async def commit(self):
            return None

    @asynccontextmanager
    async def fake_session_context():
        yield FakeDb()

    async def fake_get(_session, model, item_id, _user, _perm, **_kwargs):
        assert model is AiKnowledgeConnection and item_id == connection.id
        return connection

    async def fake_list_rows(_session, model, _user, _perm):
        assert model is KbKnowledgeBase
        return [b_existing, b_already, b_nomodel]

    async def fake_get_row(_session, model, item_id, _user, _perm, **_kwargs):
        assert model is KbKnowledgeBase
        return by_id.get(item_id)

    async def fake_save(_session, _model, values, _user, row=None):
        for key, value in values.items():
            setattr(row, key, value)
        return row

    async def fake_client(_conn, _user):
        return engine

    monkeypatch.setattr(service, "get_session_context", fake_session_context)
    monkeypatch.setattr(service, "get", fake_get)
    monkeypatch.setattr(service, "client", fake_client)
    monkeypatch.setattr(service.repo, "list_rows", fake_list_rows)
    monkeypatch.setattr(service.repo, "get_row", fake_get_row)
    monkeypatch.setattr(service.repo, "save", fake_save)

    result = asyncio.run(service.apply_connection_defaults_to_bases(connection.id, account(service.CONNECTION)))
    assert result["total"] == 3
    assert result["updated"] == 1
    assert result["skipped"] == 1
    assert result["synced_descriptions"] == 2
    assert result["errors"] == []
    assert [item[0] for item in config_puts] == ["kb-existing"]
    assert config_puts[0][1]["questionGeneration"] == {"enabled": True, "questionCount": 3}
    assert b_existing.flex_form["description"] == "汇总企业规章与办事指引"
    assert b_already.flex_form["description"] == "已有描述"
