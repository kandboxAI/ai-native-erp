"""业务侧导入覆盖来源类型、文件归属、内容完整性和默认关闭模型访问。"""

import asyncio
import base64
import hashlib
import json
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.files.storage import LocalStorage
from app.framework.harness_context import model_request_context
from app.integrations.knowledge.weknora import source_snapshot
from app.modules.file import service as files
from app.modules.knowledge import service, folders, governance, repository
from app.modules.knowledge.models import KbDocument, KbDocumentVersion
from app.modules.knowledge.schemas import DocumentEdit, FileDocumentCreate, ManualDocumentCreate
from test_knowledge_access import account, engine
from test_knowledge_edit import record


def test_markdown_preserves_indentation_and_rejects_blank_body():
    for model, extra in [(ManualDocumentCreate, {}), (DocumentEdit, {"source_hash_snapshot": "a" * 64})]:
        content = "    首行缩进代码\n\n"
        payload = model(document_name="  标题  ", content=content, **extra)
        assert payload.content == content and payload.document_name == "标题"
        with pytest.raises(ValidationError):
            model(document_name="标题", content=" \n ", **extra)


@pytest.mark.parametrize("single_file_source", [True, False])
def test_attachment_archive_skips_an_existing_source_before_copying(monkeypatch, single_file_source):
    user = account(service.AUTHORIZATION)
    course_id, courseware_id, file_id = uuid4(), uuid4(), uuid4()
    base = SimpleNamespace(id=uuid4(), org_id=user.org_id, is_active=True)
    session = object()

    @asynccontextmanager
    async def open_session():
        yield session

    monkeypatch.setattr(governance, "get_session_context", open_session)
    monkeypatch.setattr(repository, "owner_base", AsyncMock(return_value=base))
    monkeypatch.setattr(repository, "require_version_schema", AsyncMock())
    archived = AsyncMock(return_value=True)
    monkeypatch.setattr(governance.business_repository, "find_archived_attachment", archived)
    read = AsyncMock()
    monkeypatch.setattr(service.file_service, "read_bound_for_ingest", read)

    result = asyncio.run(governance.archive_owner_attachments(user, owner_key="example.resource",
        owner_entity_id=course_id, org_id=user.org_id, source_scene="courseware", source_type="edu_res_courseware",
        source_id=courseware_id, file_ids=[file_id], single_file_source=single_file_source,
        deduplicate_files=not single_file_source))

    assert result == {"archived": 0, "drafts": 0, "failed": 0}
    archived.assert_awaited_once_with(session, base.id, courseware_id if single_file_source else file_id)
    read.assert_not_awaited()


def test_assignment_attachment_reuses_existing_draft_for_automatic_publication(monkeypatch):
    user = account(service.AUTHORIZATION)
    base = SimpleNamespace(id=uuid4(), org_id=user.org_id, is_active=True)
    document, draft, connection = object(), object(), object()

    @asynccontextmanager
    async def open_session():
        yield session

    session = SimpleNamespace(begin=open_session, begin_nested=open_session)
    monkeypatch.setattr(governance, "get_session_context", open_session)
    monkeypatch.setattr(repository, "owner_base", AsyncMock(return_value=base))
    monkeypatch.setattr(repository, "require_version_schema", AsyncMock())
    monkeypatch.setattr(governance.business_repository, "find_archived_attachment",
                        AsyncMock(return_value=(document, draft)))
    monkeypatch.setattr(governance.business_repository, "archive_target", AsyncMock(return_value=(base, connection)))
    queue = AsyncMock()
    read = AsyncMock()
    monkeypatch.setattr(governance, "queue_business_publication", queue)
    monkeypatch.setattr(service.file_service, "read_bound_for_ingest", read)

    result = asyncio.run(governance.archive_owner_attachments(user, owner_key="example.group",
        owner_entity_id=uuid4(), org_id=user.org_id, source_scene="holiday_assignment",
        source_type="holiday_assignment", source_id=uuid4(), file_ids=[uuid4()],
        deduplicate_files=True, publish_on_save=True))

    assert result == {"archived": 1, "drafts": 0, "failed": 0}
    queue.assert_awaited_once_with(session, draft, document, base, connection, user)
    read.assert_not_awaited()


@pytest.mark.parametrize("draft_reason", [None, "尚未配置有效的读取对象"])
def test_bound_courseware_overwrite_reuses_document_and_creates_new_version(monkeypatch, draft_reason):
    user = account(service.AUTHORIZATION)
    source_id, file_id, copied_id, folder_id = uuid4(), uuid4(), uuid4(), uuid4()
    base = SimpleNamespace(id=uuid4(), org_id=user.org_id, is_active=True)
    connection = object()
    document = SimpleNamespace(id=uuid4(), folder_id=folder_id, source_hash_snapshot="a" * 64)
    previous = SimpleNamespace(file_id=uuid4(), status_code="published")
    original = SimpleNamespace(original_file_name="操作指南.pdf", content_md5="new", file_size=100)
    old_copy = SimpleNamespace(original_file_name="操作指南.pdf", content_md5="old", file_size=100)

    @asynccontextmanager
    async def open_session():
        yield session

    async def save_version(_session, model, values, _actor):
        assert model is KbDocumentVersion
        return model(**values)

    session = SimpleNamespace(begin=open_session, begin_nested=open_session,
                              get=AsyncMock(side_effect=[original, old_copy, original, old_copy]))
    monkeypatch.setattr(governance, "get_session_context", open_session)
    monkeypatch.setattr(repository, "owner_base", AsyncMock(return_value=base))
    monkeypatch.setattr(repository, "require_version_schema", AsyncMock())
    monkeypatch.setattr(repository, "save", save_version)
    monkeypatch.setattr(governance.business_repository, "find_archived_attachment", AsyncMock(return_value=(document, previous)))
    monkeypatch.setattr(governance.business_repository, "archive_target", AsyncMock(return_value=(base, connection)))
    monkeypatch.setattr(governance.business_repository, "has_open_version", AsyncMock(return_value=False))
    monkeypatch.setattr(governance.business_repository, "maximum_version", AsyncMock(return_value=1))
    ensure_paths = AsyncMock(return_value={"第一章/讲义": folder_id})
    monkeypatch.setattr(folders, "ensure_paths", ensure_paths)
    monkeypatch.setattr(governance, "_copy_business_attachment", AsyncMock(return_value=(original.original_file_name, copied_id, "b" * 64)))
    bind = AsyncMock()
    monkeypatch.setattr(service.file_service, "bind", bind)
    submit = AsyncMock(side_effect=AppException(draft_reason, 409) if draft_reason else None)
    monkeypatch.setattr(governance, "submit_draft", submit)

    result = asyncio.run(governance.archive_owner_attachments(user, owner_key="example.resource",
        owner_entity_id=uuid4(), org_id=user.org_id, source_scene="courseware", source_type="edu_res_courseware",
        source_id=source_id, file_ids=[file_id], single_file_source=True, folder_parts=("第一章", "讲义")))

    expected = {"archived": 1, "drafts": int(draft_reason is not None), "failed": 0}
    if draft_reason:
        expected["draft_reasons"] = [draft_reason]
    assert result == expected
    ensure_paths.assert_awaited_once_with(session, base, None, {"第一章/讲义": ("第一章", "讲义")}, user)
    version = submit.await_args.args[1]
    assert (version.document_id, version.version_no, version.file_id) == (document.id, 2, copied_id)
    assert version.base_source_hash_snapshot == document.source_hash_snapshot
    assert bind.await_args.kwargs["business_sub_id"] == source_id


@pytest.mark.parametrize("existing_status", [None, "draft", "review"])
def test_courseware_copy_submits_new_or_existing_draft_without_duplicate(monkeypatch, existing_status):
    user = account(service.AUTHORIZATION)
    base = SimpleNamespace(id=uuid4(), org_id=user.org_id, is_active=True)
    source_id, file_id, copied_id = uuid4(), uuid4(), uuid4()
    version = SimpleNamespace(id=uuid4(), status_code=existing_status or "draft",
                              content_hash_snapshot="a" * 64, publish_status_code=None)

    @asynccontextmanager
    async def open_session():
        yield session

    session = SimpleNamespace(begin=open_session)
    monkeypatch.setattr(governance, "get_session_context", open_session)
    monkeypatch.setattr(repository, "require_version_schema", AsyncMock())
    monkeypatch.setattr(service, "get", AsyncMock(return_value=base))
    existing = (object(), version) if existing_status else None
    monkeypatch.setattr(governance.business_repository, "find_archived_attachment", AsyncMock(return_value=existing))
    copy = AsyncMock(return_value=("source.pdf", copied_id, "b" * 64))
    save = AsyncMock(return_value=(object(), version))
    submit = AsyncMock(return_value={"status_code": "approved", "publish_status_code": "queued"})
    monkeypatch.setattr(governance, "_copy_business_attachment", copy)
    monkeypatch.setattr(governance, "persist_new_document", save)
    monkeypatch.setattr(governance, "submit_uploaded_file", submit)

    choices = {"reviewer": [uuid4()]}
    result = asyncio.run(governance.archive_and_submit_attachment(user, base_id=base.id,
        org_id=user.org_id, source_scene="courseware", source_type="edu_res_courseware",
        source_id=source_id, file_id=file_id, name="操作指南", starter_choices=choices))

    assert result["already_exists"] is (existing_status is not None)
    assert copy.await_count == save.await_count == int(existing_status is None)
    if existing_status == "review":
        submit.assert_not_awaited()
        assert result["status_code"] == "review"
    else:
        submit.assert_awaited_once_with(str(version.id), version.content_hash_snapshot, user, choices)
        assert result["publish_status_code"] == "queued"


def test_courseware_status_tracks_the_current_attachment_and_publish_result(monkeypatch):
    owner_id, org_id = uuid4(), uuid4()
    file = SimpleNamespace(original_file_name="操作指南.jpg", content_md5="digest", file_size=128)
    pending_id, failed_id, published_id, replaced_id = (uuid4() for _ in range(4))
    version_id = uuid4()
    sources = [(source_id, owner_id, org_id, file) for source_id in (pending_id, failed_id, published_id, replaced_id)]
    records = [(owner_id, org_id, source_id, status, result, file.original_file_name, digest, file.file_size, version_id)
               for source_id, status, result, digest in (
                   (pending_id, "approved", "uncertain", "digest"), (failed_id, "approved", "failed", "digest"),
                   (published_id, "published", "complete", "digest"), (replaced_id, "published", "complete", "old"))]
    monkeypatch.setattr(governance.repo, "version_schema_ready", AsyncMock(return_value=True))
    monkeypatch.setattr(governance.business_repository, "owner_attachment_versions", AsyncMock(return_value=records))
    assert asyncio.run(governance.owner_attachment_statuses(None, "edu_course", sources)) == {
        pending_id: ("uncertain", version_id), failed_id: ("failed", version_id),
        published_id: ("synced", None), replaced_id: ("unsynced", None),
    }


def test_library_roots_follow_visible_document_ancestors():
    class Session:
        async def exec(self, statement):
            sql = str(statement.compile(dialect=postgresql.dialect()))
            assert "WITH RECURSIVE visible_folders" in sql
            assert "kb_document_folder.parent_id IS NULL" in sql
            assert "kb_document_folder.id = visible_folders.parent_id" in sql
            assert "kb_read_grant" in sql
            return SimpleNamespace(all=lambda: [])

    assert asyncio.run(repository.library_root_folders(Session(), account(service.READ))) == []


def test_folder_list_returns_creator_names_only_for_visible_human_rows(monkeypatch):
    user = account(service.READ)
    base_id = uuid4()
    root = SimpleNamespace(id=uuid4(), parent_id=None, folder_name="资料",
                           created_by=user.user_id, knowledge_base_id=base_id)
    child = SimpleNamespace(id=uuid4(), parent_id=root.id, folder_name="空目录", created_by=None)
    hidden = SimpleNamespace(id=uuid4(), parent_id=None, folder_name="其他", created_by=uuid4())
    session = object()

    @asynccontextmanager
    async def open_session():
        yield session

    monkeypatch.setattr(folders, "get_session_context", open_session)
    monkeypatch.setattr(repository, "require_access_schema", AsyncMock())
    monkeypatch.setattr(repository, "folder_base_org", AsyncMock(return_value=user.org_id))
    monkeypatch.setattr(repository, "visible_document_folder_ids", AsyncMock(return_value={child.id}))
    monkeypatch.setattr(repository, "document_folders", AsyncMock(return_value=[root, child, hidden]))
    monkeypatch.setattr(repository, "library_root_folders", AsyncMock(return_value=[(root, "项目库")]))
    names = AsyncMock(return_value={user.user_id: "管理员"})
    monkeypatch.setattr(repository, "audit_user_names", names)

    branch = asyncio.run(folders.list_folders(base_id, user))
    assert [(row["id"], row["created_by_name"]) for row in branch] == [(root.id, "管理员"), (child.id, None)]
    names.assert_awaited_once_with(session, {user.user_id})
    roots = asyncio.run(folders.list_root_folders(user))
    assert roots[0]["created_by_name"] == "管理员"
    names.reset_mock()
    with model_request_context():
        assert asyncio.run(folders.list_root_folders(user))[0]["created_by_name"] is None
    names.assert_not_awaited()


@pytest.mark.parametrize("error", [None, "请先设置读取授权"])
def test_upload_submits_via_existing_approval_and_keeps_failed_draft(monkeypatch, error):
    user = account(service.AUTHORIZATION)
    version_id, approver_id = uuid4(), uuid4()
    content_hash = "a" * 64

    async def submit(item_id, payload, actor):
        assert actor is user and item_id == version_id
        assert payload.content_hash_snapshot == content_hash
        assert payload.starter_choices == {"approver": [approver_id]}
        if error:
            raise AppException(error, status_code=409)
        return {"status_code": "review"}

    monkeypatch.setattr(governance, "submit", submit)
    result = asyncio.run(governance.submit_uploaded_file(
        str(version_id), content_hash, user, {"approver": [approver_id]},
    ))
    assert result["status_code"] == ("draft" if error else "review")
    assert result.get("submission_error") == error


@pytest.mark.parametrize("from_file", [False, True])
def test_engine_creates_then_verifies_authoritative_document(from_file):
    requests = []
    data = record(type="file" if from_file else "manual", file_name="制度.md")

    def upstream(request):
        requests.append(request)
        if request.url.path.endswith("/knowledge-bases/base-a"):
            return httpx.Response(200, json={"data": {"id": "base-a"}})
        if request.method == "POST":
            if from_file:
                assert request.url.path.endswith("/knowledge/file")
                assert request.headers["content-type"].startswith("multipart/form-data;")
                assert b"# original" in request.content and b"text/markdown" in request.content
                assert b'name="fileName"' in request.content
                assert "制度/培训/制度.md".encode() in request.content
            else:
                assert request.url.path.endswith("/knowledge/manual")
                assert json.loads(request.content) == {"title": "原制度", "content": "# 原正文", "status": "publish"}
            return httpx.Response(201, json={"data": {"id": "doc-a"}})
        return httpx.Response(200, json={"data": data})

    payload = ManualDocumentCreate(document_name="原制度", content="# 原正文")
    file = SimpleNamespace(original_file_name="制度.md", content_type="text/markdown") if from_file else None
    result = asyncio.run(engine(upstream).create_document(
        "base-a", payload=payload, file=file, content=b"# original", folder_path="制度/培训" if file else "",
    ))
    assert result["type"] == ("file" if from_file else "manual")
    assert [request.method for request in requests] == ["GET", "POST", "GET"]


def test_create_document_reports_duplicate_file_conflict_as_409():
    def upstream(request):
        if request.url.path.endswith("/knowledge-bases/base-a"):
            return httpx.Response(200, json={"data": {"id": "base-a"}})
        return httpx.Response(409, json={"success": False, "error": {"message": "file already exists"}})

    file = SimpleNamespace(original_file_name="2024安全通知.docx", content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    with pytest.raises(AppException) as error:
        asyncio.run(engine(upstream).create_document("base-a", file=file, content=b"same-bytes"))
    assert error.value.status_code == 409
    assert "内容完全相同" in error.value.message


@pytest.mark.parametrize("changed", ["owner", "org", "scene", "status", "expiry", "digest", None])
def test_pending_original_is_owned_scoped_and_unchanged(monkeypatch, changed):
    user = account(service.AUTHORIZATION)
    content = b"# source"
    row = SimpleNamespace(id=uuid4(), uploader_user_id=user.user_id, org_id=user.org_id,
                          scene_code=service.UPLOAD_SCENE, status_code=files.STATUS_PENDING,
                          expires_at=local_now() + timedelta(hours=1), content_type="text/markdown",
                          file_size=len(content), content_md5=base64.b64encode(hashlib.md5(content).digest()).decode(),
                          storage_backend="local", storage_key="stored-original")
    changes = {"owner": ("uploader_user_id", uuid4()), "org": ("org_id", uuid4()),
               "scene": ("scene_code", "other"), "status": ("status_code", files.STATUS_BOUND),
               "expiry": ("expires_at", local_now() - timedelta(hours=1)), "digest": ("content_md5", "changed")}
    if changed:
        field, value = changes[changed]
        setattr(row, field, value)
    reads = []

    async def get(*_args):
        return row

    async def read(key, *, max_bytes):
        reads.append(key)
        assert max_bytes == files.DOCUMENT_MAX_BYTES
        return content

    monkeypatch.setattr(files.repository, "upload_for_ingest", get)
    monkeypatch.setattr(files, "get_storage", lambda name: SimpleNamespace(read=read))
    operation = files.FileService().read_pending_for_ingest(None, row.id, user=user, org_id=user.org_id, scene_code=service.UPLOAD_SCENE)
    if changed:
        with pytest.raises(AppException) as error:
            asyncio.run(operation)
        assert error.value.status_code == (409 if changed == "digest" else 422)
        assert len(reads) == (1 if changed == "digest" else 0)
    else:
        assert asyncio.run(operation) == (row, content)
    # 本场景支持 Markdown，不扩大报修等其他场景的文件类型。
    assert "text/markdown" in files.scene(service.UPLOAD_SCENE).content_types()
    assert "text/markdown" not in files.FileScene("other", frozenset({"document"}), 100).content_types()


def test_local_ingest_read_is_bounded(tmp_path, monkeypatch):
    storage = LocalStorage()
    monkeypatch.setattr(storage, "root", lambda: tmp_path)
    (tmp_path / "source.md").write_bytes(b"12345")
    assert asyncio.run(storage.read("source.md", max_bytes=5)) == b"12345"
    with pytest.raises(AppException) as error:
        asyncio.run(storage.read("source.md", max_bytes=4))
    assert error.value.status_code == 413


@pytest.mark.parametrize("from_file", [False, True])
def test_create_registers_in_current_org_and_requires_review(monkeypatch, from_file):
    user = account(service.AUTHORIZATION)
    connection = SimpleNamespace(id=uuid4(), is_active=True)
    base = SimpleNamespace(id=uuid4(), connection_id=connection.id, org_id=user.org_id, weknora_base_no="base-a")
    file = SimpleNamespace(id=uuid4(), original_file_name="原件.md")
    calls = []
    remote = record(type="file" if from_file else "manual")

    async def commit():
        calls.append("commit")

    @asynccontextmanager
    async def session():
        yield SimpleNamespace(commit=commit)

    async def get(_session, model, item_id, actor, permission, **_kwargs):
        assert actor is user and permission == service.AUTHORIZATION
        return base if item_id == base.id else connection

    async def count(*_args):
        return 0

    async def read(_session, file_id, **kwargs):
        assert kwargs["org_id"] == base.org_id and kwargs["user"] is user and file_id == file.id
        return file, b"original"

    async def bind(_session, ids, **kwargs):
        assert ids == [file.id] and kwargs["business_type_code"] == "kb_document_version"
        assert kwargs["org_id"] == base.org_id
        calls.append("bind")

    async def create(base_no, **kwargs):
        raise AssertionError("审核前不得提交引擎")

    async def client(*_args):
        return SimpleNamespace(create_document=create)

    async def save(_session, model, values, actor):
        assert values["org_id"] == user.org_id
        if model is KbDocument:
            assert not values["is_active"] and not values["is_model_safe"] and values["source_hash_snapshot"] == ""
        else:
            assert model is KbDocumentVersion and values["status_code"] == "draft"
        return model(**values)

    monkeypatch.setattr(governance, "get_session_context", session)
    monkeypatch.setattr(service, "get", get)
    monkeypatch.setattr(service.repo, "document_count", count)
    async def ready(*_args): return True
    monkeypatch.setattr(service.repo, "version_schema_ready", ready)
    async def no_duplicate(*_args, **_kwargs): return None
    monkeypatch.setattr(service.repo, "find_active_file_by_hash", no_duplicate)
    monkeypatch.setattr(service.repo, "save", save)
    monkeypatch.setattr(service, "client", client)
    monkeypatch.setattr(service.file_service, "read_pending_for_ingest", read)
    monkeypatch.setattr(service.file_service, "bind", bind)
    payload = FileDocumentCreate(file_id=file.id) if from_file else ManualDocumentCreate(document_name="制度", content="# 内容")
    result = asyncio.run(service.create_document(base.id, payload, user, from_file=from_file))
    assert not result["is_active"] and not result["is_model_safe"]
    assert result["is_base_permissions_inherited"] is True
    assert calls == (["bind", "commit"] if from_file else ["commit"])


@pytest.mark.parametrize("kind, stale, expected", [("manual", False, True), ("file", False, False), ("url", False, False), ("manual", True, False)])
@pytest.mark.parametrize("model_request", [False, True])
def test_management_list_only_enables_verified_manual_sources(monkeypatch, kind, stale, expected, model_request):
    user = account(service.AUTHORIZATION)
    remote = record(type=kind, file_name="上传原名.md")
    document = KbDocument(org_id=user.org_id, knowledge_base_id=uuid4(), document_name="改过的标题",
                          created_by=user.user_id, weknora_knowledge_no="doc-a",
                          source_hash_snapshot="stale" if stale else source_snapshot(remote))
    base = SimpleNamespace(weknora_base_no="base-a", knowledge_base_name="制度库")
    connection = SimpleNamespace(id=uuid4(), is_active=True)

    @asynccontextmanager
    async def session():
        yield None

    async def records(*_args, **_kwargs):
        return [(document, base, connection)]

    async def metadata(document_bases):
        assert document_bases == {"doc-a": "base-a"}
        return {"doc-a": remote}

    async def client(*_args):
        return SimpleNamespace(document_metadata=metadata)

    monkeypatch.setattr(service, "get_session_context", session)
    async def summaries(*_args): return []
    async def managed(*_args, **_kwargs): return document
    monkeypatch.setattr(service, "get", managed)
    monkeypatch.setattr(service.repo, "version_summaries", summaries)
    monkeypatch.setattr(service.repo, "management_documents", records)
    async def writable(*_): return {document.id}
    monkeypatch.setattr(service.repo, "writable_document_ids", writable)
    monkeypatch.setattr(service.repo, "deletable_document_ids", writable)
    async def access_ready(*_args): pass
    monkeypatch.setattr(service.repo, "require_access_schema", access_ready)
    async def audience(*_args): return []
    monkeypatch.setattr(service.repo, "read_audience_rows", audience)
    monkeypatch.setattr(service.repo, "creator_audience_rows", audience)
    monkeypatch.setattr(service.repo, "position_audience_rows", audience)
    async def names(_session, user_ids):
        assert not model_request and user_ids == {user.user_id}
        return {user.user_id: "创建人甲"}
    monkeypatch.setattr(service.repo, "audit_user_names", names)
    async def avatar_urls(*_args): return {}
    monkeypatch.setattr(service.avatar_service, "urls_for_users", avatar_urls)
    monkeypatch.setattr(service, "is_model_request", lambda: model_request)
    monkeypatch.setattr(service, "client", client)
    result = asyncio.run(service.documents(user))[0]
    assert result["read_access"]["has_read_grants"] is False
    assert result["can_edit"] is expected
    if model_request:
        assert "created_by_name" not in result
    else:
        assert result["created_by_name"] == "创建人甲"
    if kind == "file":
        assert result["document_name"] == "上传原名.md"
