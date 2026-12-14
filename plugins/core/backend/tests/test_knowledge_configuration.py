"""自助配置关键边界：密文隔离、错误不回显、测试失败不保存、凭据不能由模型配置。"""

import asyncio
import base64
import importlib.util
import json
import os
from contextlib import asynccontextmanager
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from pydantic import SecretStr

from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException, register_exception_handlers
from app.framework.db.tenant import get_tenant_schema
from app.framework.harness_context import model_request_context
from app.modules.knowledge import configuration, secret_store, service
from app.modules.knowledge.api import router
from app.modules.knowledge.models import AiKnowledgeConnection, AiKnowledgeCredentialBinding, AiKnowledgeSecret
from app.modules.knowledge.schemas import ConnectionSetup


def account():
    org_id = uuid4()
    return AuthenticatedUser(auth_user_id=uuid4(), user_id=uuid4(), tenant_id=uuid4(), tenant_no="test",
                             tenant_schema="t_test", org_id=org_id, org_ids=[org_id], enabled_plugin_keys=["knowledge"],
                             permissions=[service.CONNECTION], permission_scopes={service.CONNECTION: "organization"})


@pytest.fixture
def settings(monkeypatch):
    value = SimpleNamespace(knowledge_credential_encryption_key=SecretStr(base64.urlsafe_b64encode(os.urandom(32)).decode()),
                            knowledge_engine_allowed_origins=["https://knowledge.example"])
    monkeypatch.setattr(secret_store, "get_settings", lambda: value)
    return value


@pytest.mark.parametrize("changed", ["schema", "org", "binding", "ciphertext", "master"])
def test_ciphertext_is_authenticated_and_cannot_cross_boundaries(settings, changed):
    org, binding = uuid4(), uuid4()
    encrypted = secret_store.encrypt(SecretStr("private-key"), "t_test", org, binding)
    assert "private-key" not in encrypted
    assert secret_store.decrypt(encrypted, "t_test", org, binding).get_secret_value() == "private-key"
    if changed == "master":
        settings.knowledge_credential_encryption_key = SecretStr(base64.urlsafe_b64encode(os.urandom(32)).decode())
    with pytest.raises(AppException) as error:
        secret_store.decrypt("invalid" if changed == "ciphertext" else encrypted,
                             "t_other" if changed == "schema" else "t_test",
                             uuid4() if changed == "org" else org, uuid4() if changed == "binding" else binding)
    assert "private-key" not in str(error.value)


@pytest.fixture
def state(settings, monkeypatch):
    user = account()
    value = SimpleNamespace(user=user, current=None, writes=[], commits=[], invalidations=[], inspections=[], fail=False)

    class Session:
        async def commit(self):
            value.commits.append(True)

    @asynccontextmanager
    async def sessions():
        yield Session()

    async def ready(*_):
        return None

    async def org_exists(_, org_id):
        return org_id == user.org_id

    async def get(_, model, item_id, actor, permission, **_kwargs):
        assert actor is user and permission == service.CONNECTION
        if value.current is None or item_id != value.current.id:
            raise AppException("记录不存在或无权访问", status_code=404)
        return value.current

    async def save(_, model, values, actor, current=None):
        value.writes.append((model, values))
        return current or model(**values)

    async def invalidate(_, connection_id, actor):
        value.invalidations.append(connection_id)

    async def inspect(engine):
        assert value.writes == []  # 网络核验通过前，不持久化连接或密钥。
        value.inspections.append(engine)
        if value.fail:
            raise AppException("引擎不可用", status_code=502)
        return {"version": "test", "knowledge_bases": [], "rerank_models": [],
                "embedding_models": [{"external_no": "embed-a"}], "summary_models": [{"external_no": "summary-a"}],
                "vision_models": [{"external_no": "vlm-a", "name": "视觉模型"}]}

    monkeypatch.setattr(configuration, "get_session_context", sessions)
    monkeypatch.setattr(configuration.repo, "require_configuration_schema", ready)
    monkeypatch.setattr(configuration.repo, "binding_org_exists", org_exists)
    monkeypatch.setattr(service, "get", get)
    monkeypatch.setattr(configuration.repo, "save", save)
    monkeypatch.setattr(configuration.repo, "invalidate_connection_documents", invalidate)
    monkeypatch.setattr(configuration.WeKnoraClient, "inspect", inspect)
    return value


def payload(**changes):
    return ConnectionSetup(**({"connection_name": "企业知识库", "base_url": "https://knowledge.example", "api_key": "private-key"} | changes))


def test_setup_creates_private_binding_and_secret_after_remote_success(state):
    defaults = {"weknora_embedding_model_no": "embed-a", "weknora_summary_model_no": "summary-a", "weknora_vision_model_no": "vlm-a"}
    result = asyncio.run(configuration.configure(payload(**defaults), state.user))
    assert {key: result["connection"][key] for key in defaults} == defaults
    binding = next(values for model, values in state.writes if model is AiKnowledgeCredentialBinding)
    secret = next(values for model, values in state.writes if model is AiKnowledgeSecret)
    assert binding["org_id"] == state.user.org_id and binding["origin"] == "https://knowledge.example/api/v1"
    assert secret_store.decrypt(secret["api_key_encrypted"], state.user.tenant_schema, state.user.org_id, binding["id"]).get_secret_value() == "private-key"
    assert "private-key" not in json.dumps(result)
    assert len(state.commits) == 1


@pytest.mark.parametrize("case", ["remote_failure", "foreign_org", "foreign_connection", "forbidden_origin", "missing_key", "missing_master", "model", "wrong_model_type"])
def test_invalid_or_failed_setup_does_not_persist(state, settings, case):
    values = {}
    item_id = None
    if case == "remote_failure":
        state.fail = True
    elif case == "foreign_org":
        values["org_id"] = uuid4()
    elif case == "foreign_connection":
        item_id = uuid4()
    elif case == "forbidden_origin":
        values["base_url"] = "https://127.0.0.1"
    elif case == "missing_key":
        values["api_key"] = None
    elif case == "missing_master":
        settings.knowledge_credential_encryption_key = None
    elif case == "wrong_model_type":
        values["weknora_embedding_model_no"] = "summary-a"
    with pytest.raises(AppException):
        if case == "model":
            with model_request_context():
                asyncio.run(configuration.configure(payload(), state.user))
        else:
            asyncio.run(configuration.configure(payload(**values), state.user, item_id))
    assert state.writes == [] and state.commits == [] and state.invalidations == []


def test_key_replacement_does_not_modify_shared_binding(state):
    old_binding = uuid4()
    state.current = AiKnowledgeConnection(org_id=state.user.org_id, connection_name="old", base_url="https://knowledge.example/api/v1",
                                         credential_binding_id=old_binding)
    asyncio.run(configuration.configure(payload(), state.user, state.current.id))
    binding = next(values for model, values in state.writes if model is AiKnowledgeCredentialBinding)
    assert binding["id"] != old_binding
    assert state.invalidations == [state.current.id]


def test_setup_readiness_is_explicit_and_does_not_return_secrets(state, settings, monkeypatch):
    async def ready(_):
        return False

    monkeypatch.setattr(configuration.repo, "configuration_schema_ready", ready)
    settings.knowledge_credential_encryption_key = None
    result = asyncio.run(configuration.options(state.user))
    assert result == {"encryption_ready": False, "schema_ready": False, "allowed_origins": ["https://knowledge.example/api/v1"]}
    assert state.writes == []


def test_blank_key_keeps_existing_secret_but_cannot_retarget_it(state, monkeypatch):
    from app.integrations.knowledge.weknora import BoundCredential
    state.current = AiKnowledgeConnection(org_id=state.user.org_id, connection_name="old", base_url="https://knowledge.example/api/v1",
                                         credential_binding_id=uuid4())

    async def resolve(*_):
        return BoundCredential(state.current.credential_binding_id, SecretStr("old-private-key"), state.current.base_url, None)

    monkeypatch.setattr(service, "resolve_credential", resolve)
    asyncio.run(configuration.configure(payload(api_key=None), state.user, state.current.id))
    assert [model for model, _ in state.writes] == [AiKnowledgeConnection]
    assert state.invalidations == []
    state.writes.clear()
    with pytest.raises(AppException):
        asyncio.run(configuration.configure(payload(api_key=None, weknora_tenant_no="7"), state.user, state.current.id))
    assert state.writes == []


def test_stored_secret_is_resolved_inside_the_authenticated_tenant(state, monkeypatch):
    binding_id = uuid4()
    binding = AiKnowledgeCredentialBinding(id=binding_id, org_id=state.user.org_id, credential_name="private", origin="https://knowledge.example/api/v1")
    encrypted = secret_store.encrypt(SecretStr("tenant-key"), state.user.tenant_schema, state.user.org_id, binding_id)

    async def find(_, target):
        assert get_tenant_schema() == state.user.tenant_schema and target == binding_id
        return binding

    async def secret(_, target, org_id):
        assert get_tenant_schema() == state.user.tenant_schema and org_id == state.user.org_id
        return SimpleNamespace(api_key_encrypted=encrypted)

    monkeypatch.setattr(service, "get_session_context", configuration.get_session_context)
    monkeypatch.setattr(service.repo, "credential_binding", find)
    monkeypatch.setattr(service.repo, "credential_secret", secret)
    resolved = asyncio.run(service.resolve_credential(binding_id, state.user, state.user.org_id))
    assert resolved.api_key.get_secret_value() == "tenant-key"
    with pytest.raises(AppException):
        asyncio.run(service.resolve_credential(binding_id, state.user, uuid4()))


def test_validation_errors_do_not_echo_secret_request_values():
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = account
    register_exception_handlers(app)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            for body in ([{"api_key": "do-not-echo"}], {"connection_name": "test", "base_url": "https://knowledge.example", "api_key": {"invalid": "do-not-echo"}}):
                response = await client.post("/api/knowledge/connections/configure", json=body)
                assert response.status_code == 422 and "do-not-echo" not in response.text
    asyncio.run(run())


def test_secret_migration_is_offline_and_not_exposed_to_ai():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/plugins/knowledge/0003_knowledge_configuration.py"
    spec = importlib.util.spec_from_file_location("knowledge_configuration_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    output = StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output})
    with Operations.context(context):
        migration.upgrade()
    assert "CREATE TABLE ai_knowledge_secret" in output.getvalue() and "t_default" not in output.getvalue()
    from app.integrations.harness_query_policy import AI_READ_FIELDS
    assert "ai_knowledge_secret" not in AI_READ_FIELDS
    assert all(column.comment for column in AiKnowledgeSecret.__table__.columns)
    from app.framework.plugin import loaded_plugin_manifests
    manifest = next(item for item in loaded_plugin_manifests() if item.key == "knowledge")
    from app.framework.plugin_migrations import check_plugin_models, table_owners
    check_plugin_models([manifest], table_owners())
    from app.modules.knowledge.ai_catalog import PROVIDER
    assert not any("configure" in path for _, path in PROVIDER.write_routes)


def test_child_namespace_does_not_claim_similar_entity(monkeypatch):
    from app.framework import plugin_migrations
    monkeypatch.setattr(plugin_migrations, "SQLModel", SimpleNamespace(metadata=SimpleNamespace(tables={"demo_recording": object()})))
    manifest = SimpleNamespace(key="sample", requires=(), table_prefixes=("demo_record_",))
    with pytest.raises(ValueError, match="demo_recording"):
        plugin_migrations.check_plugin_models([manifest], {"demo_recording": "sample"})
