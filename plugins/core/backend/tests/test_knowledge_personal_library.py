"""验证个人资料所有权和模型读取边界，不连接业务库。"""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.core.exceptions import AppException
from app.modules.file.models import STATUS_BOUND
from app.modules.knowledge import auth_grants, personal, personal_repository
from app.modules.knowledge.catalog import PERSONAL_PERMISSION


def test_account_without_shared_access_gets_only_its_personal_entry(monkeypatch):
    monkeypatch.setattr(auth_grants, "has_account_binding", AsyncMock(return_value=False))
    monkeypatch.setattr(auth_grants, "providers", lambda _key: {})
    account = SimpleNamespace(id=uuid4(), org_id=uuid4())
    grants = asyncio.run(auth_grants.permission_scopes(None, account, enabled_plugin_keys={"knowledge"}))
    assert grants == {PERSONAL_PERMISSION: "self"}


def test_personal_file_access_has_no_admin_bypass(monkeypatch):
    owner_id = uuid4()
    other = SimpleNamespace(user_id=uuid4(), enabled_plugin_keys={"knowledge"},
                            permissions={"knowledge:authorization:manage"})
    owner = SimpleNamespace(user_id=owner_id, enabled_plugin_keys={"knowledge"})
    assert asyncio.run(personal.can_read(None, owner, owner_id))
    assert not asyncio.run(personal.can_read(None, other, owner_id))
    monkeypatch.setattr(personal, "is_model_request", lambda: True)
    assert not asyncio.run(personal.can_read(None, owner, owner_id))


def test_personal_recent_search_and_download_all_use_the_owner_scope():
    owner_id, file_id, org_id = uuid4(), uuid4(), uuid4()
    queries = []

    class Session:
        async def exec(self, statement):
            queries.append(str(statement.compile(
                dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True},
            )))
            return SimpleNamespace(one=lambda: 0, all=lambda: [], first=lambda: None)

    session = Session()
    asyncio.run(personal_repository.file_page(session, owner_id, None, "", 1, 20, recent=True))
    asyncio.run(personal_repository.file_page(session, owner_id, None, "样例", 1, 20))
    assert not asyncio.run(personal_repository.owns_file(session, owner_id, file_id))
    asyncio.run(personal_repository.personal_file(session, owner_id, org_id, file_id))
    assert len(queries) == 6
    assert all("file_attachment.business_id =" in query and str(owner_id) in query for query in queries)
    assert f"file_attachment.org_id = '{org_id}'" in queries[-1]


@pytest.mark.parametrize("linked", [False, True])
def test_delete_personal_file_removes_its_engine_copy_and_attachment(monkeypatch, linked):
    user_id, file_id, org_id = uuid4(), uuid4(), uuid4()
    user = SimpleNamespace(user_id=user_id, org_id=org_id)
    attachment = SimpleNamespace(id=file_id)
    link = SimpleNamespace(weknora_knowledge_no="manual") if linked else None
    removed = SimpleNamespace(id=file_id)
    committed = False

    @asynccontextmanager
    async def transaction():
        nonlocal committed
        yield
        committed = True

    session = SimpleNamespace(begin=transaction, delete=AsyncMock(), flush=AsyncMock())

    @asynccontextmanager
    async def sessions():
        yield session

    async def assert_storage_removed(row):
        assert not committed and row is attachment

    delete_storage = AsyncMock(side_effect=assert_storage_removed)
    engine = SimpleNamespace(
        document=AsyncMock(return_value={
            "id": "manual", "knowledge_base_id": "base", "type": "manual",
        }),
        documents=AsyncMock(return_value=[{
            "id": "uploaded", "type": "file", "metadata": {"erp_attachment_id": str(file_id)},
        }]),
        delete_document=AsyncMock(),
    )
    monkeypatch.setattr(personal, "get_session_context", sessions)
    monkeypatch.setattr(personal.repo, "lock_library", AsyncMock())
    monkeypatch.setattr(personal.repo, "personal_file", AsyncMock(return_value=attachment))
    monkeypatch.setattr(personal.repo, "online_document", AsyncMock(return_value=link))
    monkeypatch.setattr(personal, "engine_base", AsyncMock(return_value=(engine, "base")))
    monkeypatch.setattr(personal.files, "remove_bound_reference", AsyncMock(return_value=removed))
    monkeypatch.setattr(personal.files, "delete_storage_object", delete_storage)

    result = asyncio.run(personal.delete_file(user, file_id))

    expected_document = "manual" if linked else "uploaded"
    assert result == {"id": file_id, "deleted": True}
    engine.delete_document.assert_awaited_once_with(expected_document, "base")
    personal.files.remove_bound_reference.assert_awaited_once_with(
        session, file_id, org_id=org_id, scene_code=personal_repository.SCENE,
        business_type_code=personal_repository.BUSINESS_TYPE, business_id=user_id,
    )
    delete_storage.assert_awaited_once_with(attachment)
    assert session.delete.await_count == int(linked)


def test_delete_personal_file_rejects_another_users_attachment(monkeypatch):
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4())
    file_id = uuid4()

    @asynccontextmanager
    async def transaction():
        yield

    @asynccontextmanager
    async def sessions():
        yield SimpleNamespace(begin=transaction)

    async def unavailable(*_args):
        return None

    monkeypatch.setattr(personal, "get_session_context", sessions)
    monkeypatch.setattr(personal.repo, "lock_library", AsyncMock())
    monkeypatch.setattr(personal.repo, "personal_file", AsyncMock(side_effect=unavailable))
    with pytest.raises(AppException) as error:
        asyncio.run(personal.delete_file(user, file_id))
    assert error.value.status_code == 404


@pytest.mark.parametrize("variant", ["new", "legacy", "linked"])
def test_personal_editor_creates_or_updates_a_native_document_and_retains_download(monkeypatch, variant):
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4())
    old_id, new_id, folder_id = uuid4(), uuid4(), uuid4()
    old = SimpleNamespace(id=old_id, org_id=user.org_id, business_id=user.user_id,
                          scene_code=personal_repository.SCENE, business_type_code=personal_repository.BUSINESS_TYPE,
                          status_code=STATUS_BOUND, extension="md", original_file_name="维护记录.md", business_sub_id=folder_id)
    payload = SimpleNamespace(file_id=None if variant == "new" else old_id, content="# 新内容",
                              file_name=old.original_file_name, folder_id=folder_id)
    link = SimpleNamespace(file_id=old_id, weknora_knowledge_no="manual") if variant == "linked" else None
    saved_links = []
    committed = False

    @asynccontextmanager
    async def transaction():
        nonlocal committed
        yield
        committed = True

    @asynccontextmanager
    async def sessions():
        yield SimpleNamespace(get=AsyncMock(return_value=old), begin=transaction, add=saved_links.append, flush=AsyncMock())

    async def cleanup(row):
        assert committed and row is old

    monkeypatch.setattr(personal, "get_session_context", sessions)
    monkeypatch.setattr(personal.repo, "lock_library", AsyncMock())
    monkeypatch.setattr(personal.repo, "online_document", AsyncMock(return_value=link))
    monkeypatch.setattr(personal, "folder_path", AsyncMock(return_value="工作方案/维护"))
    monkeypatch.setattr(personal.files, "read_content", AsyncMock(return_value=(old, b"old")))
    monkeypatch.setattr(personal.files, "upload_bytes", AsyncMock(return_value={"id": str(new_id)}))
    monkeypatch.setattr(personal.files, "bind", AsyncMock(return_value=[SimpleNamespace(
        id=new_id, original_file_name=old.original_file_name, content_type="text/markdown",
        file_size=10, business_sub_id=folder_id, bound_at=None,
    )]))
    monkeypatch.setattr(personal.files, "remove_bound_reference", AsyncMock(return_value=old))
    monkeypatch.setattr(personal.files, "delete_storage_object", cleanup)
    engine = SimpleNamespace(
        documents=AsyncMock(return_value=[{"id": "old", "type": "file", "metadata": {"erp_attachment_id": str(old_id)}}]),
        create_document=AsyncMock(return_value={"id": "manual"}), delete_document=AsyncMock(),
        move_documents_to_folder=AsyncMock(), edit_document=AsyncMock(), manual_content=lambda _row: "旧正文",
        document=AsyncMock(return_value={"id": "manual", "knowledge_base_id": "base", "type": "manual", "title": "维护记录"}),
    )
    monkeypatch.setattr(personal, "engine_base", AsyncMock(return_value=(engine, "base")))

    result = asyncio.run(personal.write_markdown(user, payload))
    assert result["id"] == new_id and result["folder_id"] == folder_id
    assert personal.files.bind.await_args.kwargs["business_sub_id"] == folder_id
    assert personal.files.upload_bytes.await_args.kwargs["content"] == payload.content.encode()
    assert saved_links[0].file_id == new_id and saved_links[0].weknora_knowledge_no == "manual"
    if variant == "linked":
        engine.create_document.assert_not_awaited()
        assert engine.edit_document.await_args.args[:2] == ("manual", "base")
        assert engine.edit_document.await_args.args[-1] == payload.content
    else:
        assert engine.create_document.await_args.args == ("base",)
        created = engine.create_document.await_args.kwargs["payload"]
        assert (created.document_name, created.content) == ("维护记录", payload.content)
        engine.move_documents_to_folder.assert_awaited_once_with("base", ["manual"], "工作方案/维护")
    if variant == "legacy":
        engine.delete_document.assert_awaited_once_with("old", "base")
    else:
        engine.delete_document.assert_not_awaited()

    if variant != "new":
        other = SimpleNamespace(user_id=uuid4(), org_id=user.org_id)
        with pytest.raises(AppException):
            asyncio.run(personal.write_markdown(other, payload))
        assert personal.files.upload_bytes.await_count == 1


@pytest.mark.parametrize("external_space", [None, "7"])
def test_engine_creates_and_reuses_only_the_accounts_private_base(monkeypatch, external_space):
    session = object()
    user = SimpleNamespace(tenant_id=uuid4(), user_id=uuid4(), org_id=uuid4())
    connection = SimpleNamespace(id=uuid4(), weknora_tenant_no=external_space, weknora_vision_model_no="vision-id",
                                 weknora_embedding_model_no="embedding-id", weknora_summary_model_no="summary-id")
    settings = SimpleNamespace(knowledge_position_embedding_model="legacy-embed", knowledge_position_summary_model="legacy-summary")
    monkeypatch.setattr(personal, "get_settings", lambda: settings)
    monkeypatch.setattr(personal.repo, "active_connections", AsyncMock(return_value=[connection]))
    record = {"id": "base", "tenant_id": 7, "name": str(user.user_id), "embedding_model_id": "old-embedding",
              "description": f"erp-personal-account:{user.tenant_id}:{user.user_id}"}
    engine = SimpleNamespace(
        request=AsyncMock(side_effect=[{"data": []}, {"data": [record]}, {"data": [{**record, "description": ""}]}]),
        models=AsyncMock(return_value=[{"type": "Embedding", "name": "embed", "external_no": "embedding-id"},
                                       {"type": "KnowledgeQA", "name": "summary", "external_no": "summary-id"}]),
        base=AsyncMock(return_value=record), create_base=AsyncMock(return_value=record),
        base_has_documents=AsyncMock(return_value=True), edit_base=AsyncMock(),
    )
    monkeypatch.setattr(personal.service, "client", AsyncMock(return_value=engine))

    assert asyncio.run(personal.engine_base(session, user)) == (engine, "base")
    assert asyncio.run(personal.engine_base(session, user)) == (engine, "base")
    personal.repo.active_connections.assert_awaited_with(session, user.org_id)
    personal.service.client.assert_awaited_with(connection, user)
    engine.create_base.assert_awaited_once()
    created = engine.create_base.await_args.args[0]
    assert created.knowledge_base_name == str(user.user_id)
    assert (created.embedding_model_no, created.summary_model_no, created.vision_model_no) == (
        "embedding-id", "summary-id", "vision-id",
    )
    engine.edit_base.assert_awaited_once()
    base_no, edited = engine.edit_base.await_args.args
    assert base_no == "base" and edited.knowledge_base_name == str(user.user_id)
    assert (edited.embedding_model_no, edited.summary_model_no, edited.vision_model_no) == (None, "summary-id", "vision-id")
    with pytest.raises(AppException, match="个人知识库归属冲突"):
        asyncio.run(personal.engine_base(session, user))


def test_personal_browse_hides_items_without_active_connection_and_scopes_by_connection(monkeypatch):
    from datetime import UTC, datetime

    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4())

    @asynccontextmanager
    async def sessions():
        yield object()

    monkeypatch.setattr(personal, "get_session_context", sessions)
    monkeypatch.setattr(personal.repo, "active_connections", AsyncMock(return_value=[]))
    assert asyncio.run(personal.browse(user, None, "", 1, 20)) == {"folders": [], "files": [], "total": 0}

    # 有活跃连接且此前删过旧连接时，SQL 按 flex_form->>'connection_id' 或删除时间之后的记录隔离。
    conn_id = uuid4()
    cutoff = datetime(2026, 12, 4, 11, 44, tzinfo=UTC)
    queries = []

    class FakeSession:
        async def exec(self, statement):
            queries.append(str(statement.compile(
                dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True},
            )))
            return SimpleNamespace(one=lambda: 0, all=lambda: [], first=lambda: None)

    asyncio.run(personal_repository.file_page(
        FakeSession(), user.user_id, None, "", 1, 20, connection_id=conn_id, cutoff_at=cutoff,
    ))
    assert len(queries) == 2
    assert all(str(conn_id) in sql and "created_at >=" in sql for sql in queries)


def test_cleanup_connection_personal_data_removes_docs_files_and_folders_bottom_up(monkeypatch):
    from app.modules.file import service as file_service_mod

    org_id, conn_id, other_conn_id, user_id = uuid4(), uuid4(), uuid4(), uuid4()
    doc_match = SimpleNamespace(id=uuid4(), flex_form={"connection_id": str(conn_id)})
    doc_other = SimpleNamespace(id=uuid4(), flex_form={"connection_id": str(other_conn_id)})
    file_legacy = SimpleNamespace(id=uuid4(), business_id=user_id, flex_form={})
    file_other = SimpleNamespace(id=uuid4(), business_id=user_id, flex_form={"connection_id": str(other_conn_id)})
    root_folder_id, child_folder_id = uuid4(), uuid4()
    root_folder = SimpleNamespace(id=root_folder_id, parent_id=None, flex_form={"connection_id": str(conn_id)})
    child_folder = SimpleNamespace(id=child_folder_id, parent_id=root_folder_id, flex_form={"connection_id": str(conn_id)})

    deleted_order = []
    exec_results = iter([[doc_match, doc_other], [file_legacy, file_other], [root_folder, child_folder]])

    class FakeSession:
        async def exec(self, _statement):
            rows = next(exec_results)
            return SimpleNamespace(all=lambda: rows)

        async def delete(self, obj):
            deleted_order.append(obj.id)

        async def flush(self):
            pass

    removed_calls = []

    async def fake_remove(_session, file_id, **kwargs):
        removed_calls.append((file_id, kwargs["org_id"], kwargs["business_id"]))
        return file_legacy

    monkeypatch.setattr(file_service_mod.service, "remove_bound_reference", fake_remove)
    removed = asyncio.run(personal_repository.cleanup_connection_personal_data(
        FakeSession(), org_id, conn_id, cleanup_untagged=True,
    ))
    assert removed == [file_legacy]
    assert removed_calls == [(file_legacy.id, org_id, user_id)]
    # 先删文档，再自底向上删子文件夹后删父文件夹，不动其他连接的数据。
    assert deleted_order == [doc_match.id, child_folder_id, root_folder_id]


def test_save_file_reports_duplicate_personal_file_name_on_weknora_409(monkeypatch):
    from contextlib import asynccontextmanager

    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), tenant_id=uuid4())
    conn_id = uuid4()
    file_id = uuid4()
    committed = False

    class FakeSession:
        async def commit(self):
            nonlocal committed
            committed = True

    @asynccontextmanager
    async def fake_session_ctx():
        yield FakeSession()

    saved = SimpleNamespace(
        id=file_id, original_file_name="2024安全通知.docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        content_md5="same-md5==",
    )
    existing = SimpleNamespace(id=uuid4(), original_file_name="2029安全通知.docx")
    engine = SimpleNamespace(
        create_document=AsyncMock(side_effect=AppException("知识库中已存在内容完全相同的文件，无需重复上传", status_code=409)),
    )

    monkeypatch.setattr(personal, "get_session_context", fake_session_ctx)
    monkeypatch.setattr(personal, "active_connection_scope", AsyncMock(return_value=(conn_id, None)))
    monkeypatch.setattr(personal, "folder_path", AsyncMock(return_value=""))
    monkeypatch.setattr(personal.repo, "lock_library", AsyncMock())
    monkeypatch.setattr(personal.files, "read_pending_for_ingest", AsyncMock(return_value=(saved, b"same-bytes")))
    monkeypatch.setattr(personal, "bind_file", AsyncMock(return_value=saved))
    monkeypatch.setattr(personal, "engine_base", AsyncMock(return_value=(engine, "base-1")))
    monkeypatch.setattr(personal.repo, "find_by_content_md5", AsyncMock(return_value=existing))

    with pytest.raises(AppException) as error:
        asyncio.run(personal.save_file(user, None, file_id))
    assert error.value.status_code == 409
    assert "2029安全通知.docx" in error.value.message
    assert committed is False


def test_match_personal_files_reports_folder_path_version_and_indexing_conflict(monkeypatch):
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), tenant_id=uuid4())
    conn_id, folder_id = uuid4(), uuid4()
    ready_id, indexing_id = uuid4(), uuid4()
    records = [
        SimpleNamespace(
            id=ready_id, original_file_name="工作方案.docx", business_sub_id=folder_id,
            flex_form={"version_no": 2},
        ),
        SimpleNamespace(
            id=indexing_id, original_file_name="操作指南.pptx", business_sub_id=None,
            flex_form={},
        ),
    ]
    folders = [SimpleNamespace(id=folder_id, parent_id=None, folder_name="维护")]
    engine = SimpleNamespace(
        documents=AsyncMock(return_value=[
            {"id": "wk-1", "type": "file", "parse_status": "completed", "enable_status": "enabled",
             "metadata": {"erp_attachment_id": str(ready_id)}},
            {"id": "wk-2", "type": "file", "parse_status": "processing", "enable_status": "enabled",
             "metadata": {"erp_attachment_id": str(indexing_id)}},
        ]),
    )

    @asynccontextmanager
    async def sessions():
        yield object()

    monkeypatch.setattr(personal, "get_session_context", sessions)
    monkeypatch.setattr(personal, "active_connection_scope", AsyncMock(return_value=(conn_id, None)))
    monkeypatch.setattr(personal.repo, "matching_files_by_names", AsyncMock(return_value=records))
    monkeypatch.setattr(personal.repo, "online_documents_by_files", AsyncMock(return_value={}))
    monkeypatch.setattr(personal.repo, "all_folders", AsyncMock(return_value=folders))
    monkeypatch.setattr(personal, "_existing_engine_base", AsyncMock(return_value=(engine, "base-1")))

    result = asyncio.run(personal.match_files(user, ["工作方案.docx", "操作指南.pptx", "新建.pdf"]))
    by_name = {item["file_name"]: item["matches"] for item in result["items"]}

    assert by_name["工作方案.docx"] == [{
        "file_id": str(ready_id),
        "file_name": "工作方案.docx",
        "folder_id": str(folder_id),
        "folder_path": "维护",
        "current_version_no": 2,
        "status_code": "ready",
        "can_replace": True,
        "conflict_reason": None,
    }]
    assert by_name["操作指南.pptx"][0]["can_replace"] is False
    assert "解析中" in by_name["操作指南.pptx"][0]["conflict_reason"]
    assert by_name["新建.pdf"] == []


def test_replace_personal_file_increments_version_preserves_folder_and_cleans_old_copy(monkeypatch):
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), tenant_id=uuid4())
    conn_id, folder_id, old_id, new_id = uuid4(), uuid4(), uuid4(), uuid4()
    previous = SimpleNamespace(
        id=old_id, org_id=user.org_id, original_file_name="工作方案.docx",
        business_sub_id=folder_id, content_md5="md5-v1", flex_form={"version_no": 2},
    )
    pending = SimpleNamespace(
        id=new_id, original_file_name="工作方案.docx", content_md5="md5-v2",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    saved = SimpleNamespace(
        id=new_id, original_file_name="工作方案.docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        file_size=128, business_sub_id=folder_id, bound_at=None,
        content_md5="md5-v2", flex_form={"version_no": 3},
    )
    committed = False

    @asynccontextmanager
    async def transaction():
        nonlocal committed
        yield
        committed = True

    @asynccontextmanager
    async def sessions():
        yield SimpleNamespace(begin=transaction, delete=AsyncMock(), flush=AsyncMock())

    cleanup_storage = AsyncMock(side_effect=lambda row: (_ for _ in ()).throw(AssertionError()) if not committed else None)
    engine = SimpleNamespace(
        documents=AsyncMock(return_value=[{
            "id": "wk-old", "type": "file", "parse_status": "completed", "enable_status": "enabled",
            "metadata": {"erp_attachment_id": str(old_id)},
        }]),
        create_document=AsyncMock(return_value={"id": "wk-new", "parse_status": "pending", "enable_status": "enabled"}),
        delete_document=AsyncMock(),
    )

    monkeypatch.setattr(personal, "get_session_context", sessions)
    monkeypatch.setattr(personal, "active_connection_scope", AsyncMock(return_value=(conn_id, None)))
    monkeypatch.setattr(personal.repo, "lock_library", AsyncMock())
    monkeypatch.setattr(personal.repo, "personal_file", AsyncMock(return_value=previous))
    monkeypatch.setattr(personal.files, "read_pending_for_ingest", AsyncMock(return_value=(pending, b"new-bytes")))
    monkeypatch.setattr(personal.repo, "find_by_content_md5", AsyncMock(return_value=None))
    monkeypatch.setattr(personal, "folder_path", AsyncMock(return_value="维护"))
    monkeypatch.setattr(personal, "engine_base", AsyncMock(return_value=(engine, "base-1")))
    monkeypatch.setattr(personal.repo, "online_document", AsyncMock(return_value=None))
    bind_mock = AsyncMock(return_value=saved)
    monkeypatch.setattr(personal, "bind_file", bind_mock)
    monkeypatch.setattr(personal.files, "remove_bound_reference", AsyncMock(return_value=previous))
    monkeypatch.setattr(personal.files, "delete_storage_object", cleanup_storage)

    result = asyncio.run(personal.replace_file(user, old_id, new_id))

    assert committed is True
    assert result["id"] == new_id
    assert result["version_no"] == 3
    assert result["folder_id"] == folder_id
    assert result["status_code"] == "indexing"
    assert bind_mock.await_args.kwargs["version_no"] == 3
    engine.create_document.assert_awaited_once()
    engine.delete_document.assert_awaited_once_with("wk-old", "base-1")
    cleanup_storage.assert_awaited_once_with(previous)


def test_replace_personal_file_rejects_identical_content_and_indexing_target(monkeypatch):
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), tenant_id=uuid4())
    conn_id, old_id, new_id = uuid4(), uuid4(), uuid4()
    previous = SimpleNamespace(
        id=old_id, org_id=user.org_id, original_file_name="工作方案.docx",
        business_sub_id=None, content_md5="same-md5", flex_form={"version_no": 1},
    )

    @asynccontextmanager
    async def transaction():
        yield

    @asynccontextmanager
    async def sessions():
        yield SimpleNamespace(begin=transaction)

    monkeypatch.setattr(personal, "get_session_context", sessions)
    monkeypatch.setattr(personal, "active_connection_scope", AsyncMock(return_value=(conn_id, None)))
    monkeypatch.setattr(personal.repo, "lock_library", AsyncMock())
    monkeypatch.setattr(personal.repo, "personal_file", AsyncMock(return_value=previous))
    monkeypatch.setattr(
        personal.files, "read_pending_for_ingest",
        AsyncMock(return_value=(SimpleNamespace(id=new_id, content_md5="same-md5"), b"same")),
    )

    with pytest.raises(AppException) as same_err:
        asyncio.run(personal.replace_file(user, old_id, new_id))
    assert same_err.value.status_code == 409
    assert "内容完全相同" in same_err.value.message

    monkeypatch.setattr(
        personal.files, "read_pending_for_ingest",
        AsyncMock(return_value=(SimpleNamespace(id=new_id, content_md5="new-md5"), b"diff")),
    )
    monkeypatch.setattr(personal.repo, "find_by_content_md5", AsyncMock(return_value=None))
    monkeypatch.setattr(personal, "folder_path", AsyncMock(return_value=""))
    monkeypatch.setattr(personal.repo, "online_document", AsyncMock(return_value=None))
    engine = SimpleNamespace(
        documents=AsyncMock(return_value=[{
            "id": "wk-old", "type": "file", "parse_status": "processing",
            "metadata": {"erp_attachment_id": str(old_id)},
        }]),
    )
    monkeypatch.setattr(personal, "engine_base", AsyncMock(return_value=(engine, "base-1")))

    with pytest.raises(AppException) as indexing_err:
        asyncio.run(personal.replace_file(user, old_id, new_id))
    assert indexing_err.value.status_code == 409
    assert "解析中" in indexing_err.value.message


def test_personal_browse_uses_readonly_engine_lookup_without_mutating_models(monkeypatch):
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), tenant_id=uuid4(), tenant_schema="t_test")
    file_id = uuid4()
    row = SimpleNamespace(
        id=file_id, original_file_name="方案.md", content_type="text/markdown",
        file_size=128, business_sub_id=None, bound_at="2026-12-18T00:00:00Z", flex_form={},
    )

    @asynccontextmanager
    async def sessions():
        yield object()

    engine = SimpleNamespace(documents=AsyncMock(return_value=[{
        "id": "wk-1", "parse_status": "completed", "enable_status": "enabled",
        "metadata": {"erp_attachment_id": str(file_id)},
    }]))
    mutating = AsyncMock(side_effect=AssertionError("browse must not call mutating engine_base"))
    readonly = AsyncMock(return_value=(engine, "base-1"))

    monkeypatch.setattr(personal, "get_session_context", sessions)
    monkeypatch.setattr(personal, "active_connection_scope", AsyncMock(return_value=(uuid4(), None)))
    monkeypatch.setattr(personal, "require_folder", AsyncMock())
    monkeypatch.setattr(personal.repo, "child_folders", AsyncMock(return_value=[]))
    monkeypatch.setattr(personal.repo, "file_page", AsyncMock(return_value=([row], 1)))
    monkeypatch.setattr(personal.repo, "online_documents_by_files", AsyncMock(return_value={}))
    monkeypatch.setattr(personal, "engine_base", mutating)
    monkeypatch.setattr(personal, "_existing_engine_base", readonly)

    result = asyncio.run(personal.browse(user, None, "", 1, 20))
    assert result["total"] == 1
    assert result["files"][0]["status_code"] == "ready"
    readonly.assert_awaited_once()
    mutating.assert_not_awaited()


def test_material_read_document_serves_published_managed_markdown_without_engine(monkeypatch):
    from app.modules.knowledge import service as kb_service

    doc_id, org_id = uuid4(), uuid4()
    user = SimpleNamespace(
        user_id=uuid4(), org_id=org_id,
        enabled_plugin_keys=["knowledge"], permissions=[kb_service.READ],
    )
    document = SimpleNamespace(
        id=doc_id, org_id=org_id, document_name="制度说明.md",
        source_hash_snapshot="snap-1", weknora_knowledge_no="wk-doc-1", has_external_changes=False,
    )
    version = SimpleNamespace(
        org_id=org_id, weknora_knowledge_no="wk-doc-1",
        source_kind_key="manual", content="# 制度正文\n\n第一条",
    )

    @asynccontextmanager
    async def sessions():
        yield object()

    engine_read = AsyncMock(side_effect=AssertionError("should not call external engine"))
    monkeypatch.setattr(kb_service, "get_session_context", sessions)
    monkeypatch.setattr(kb_service, "is_model_request", lambda: False)
    monkeypatch.setattr(kb_service.repo, "readable_documents", AsyncMock(return_value=[(document, object(), object())]))
    monkeypatch.setattr(kb_service.repo, "published_contents", AsyncMock(return_value={doc_id: version}))
    monkeypatch.setattr(kb_service, "read_document", engine_read)

    result = asyncio.run(kb_service.material_read_document(doc_id, user, 1, 8))
    assert result["total_chunks"] == 1
    assert result["chunks"] == [{"chunk_no": None, "chunk_index": 0, "content": "# 制度正文\n\n第一条", "truncated": False}]
    engine_read.assert_not_awaited()
