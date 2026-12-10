"""版本恢复、纳管正文校验与大目录处理；所有引擎请求均为内存模拟。"""
import asyncio
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.core.exceptions import AppException
from app.modules.knowledge import governance, markdown_versions, position_repository, publication, repository, service
from app.modules.knowledge.schemas import VersionRestore, VersionSubmit
from app.framework.db.tenant import use_tenant_schema
from test_knowledge_access import engine
from test_knowledge_versions import state  # noqa: F401 复用真实版本状态夹具。


def test_restore_creates_new_draft_and_keeps_published_identity(state, monkeypatch):
    monkeypatch.setattr(markdown_versions, "get_session_context", governance.get_session_context)
    original_text = state.old.content
    payload = VersionRestore(content_hash_snapshot=state.old.content_hash_snapshot,
        base_source_hash_snapshot=state.document.source_hash_snapshot, reason="恢复核实过的制度正文")
    result = asyncio.run(markdown_versions.restore(state.old.id, payload, state.user))
    restored = state.rows[-1]
    assert result["version_no"] == 2 and result["status_code"] == "draft"
    assert restored.restored_from_version_id == state.old.id
    assert restored.content == original_text and restored.created_by == state.user.user_id
    assert state.old.status_code == "published" and state.document.weknora_knowledge_no == "old-copy"
    assert state.document.is_active and state.document.is_model_safe


def test_position_restore_confirms_and_publishes_without_review(state, monkeypatch):
    from test_knowledge_versions import manual_source
    state.user.permissions = [service.CONTRIBUTE, service.READ]
    record = manual_source(state)
    monkeypatch.setattr(markdown_versions, "get_session_context", governance.get_session_context)
    async def binding(*_args): return SimpleNamespace(is_active=True, org_id=state.user.org_id)
    async def no_workflow(**_kwargs): pytest.fail("岗位恢复不应创建审批")
    monkeypatch.setattr(position_repository, "base_binding", binding)
    monkeypatch.setattr(governance.workflow_runtime_service, "start", no_workflow)
    asyncio.run(markdown_versions.restore(state.old.id, VersionRestore(
        content_hash_snapshot=state.old.content_hash_snapshot,
        base_source_hash_snapshot=state.document.source_hash_snapshot, reason="恢复岗位经验"), state.user))
    row = state.rows[-1]
    asyncio.run(governance.submit(row.id, VersionSubmit(content_hash_snapshot=row.content_hash_snapshot), state.user))
    async def read(*_args): return record
    async def client(*_args): return SimpleNamespace(document=read)
    monkeypatch.setattr(service, "client", client)
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(publication.process(row.id))
        assert row.publish_status_code == "indexing"
        asyncio.run(publication.process(row.id))
    assert row.status_code == "published" and row.reviewed_by is None and row.wf_instance_id is None
    assert row.restored_from_version_id == state.old.id and state.old.status_code == "superseded"
    assert state.document.is_model_safe and state.document.weknora_knowledge_no == "old-copy"


@pytest.mark.parametrize("change", ["missing_text", "business_owner", "stale_baseline", "pending", "unpublished"])
def test_restore_rejects_unrecoverable_or_conflicting_version(state, monkeypatch, change):
    monkeypatch.setattr(markdown_versions, "get_session_context", governance.get_session_context)
    if change == "missing_text":
        state.old.content = None
        state.old.content_hash_snapshot = governance.version_hash(state.old)
    elif change == "business_owner":
        state.document.owner_key = "student_portrait"
    elif change == "pending":
        state.old.status_code = "review"
    elif change == "unpublished":
        state.old.status_code = "rejected"
    payload = VersionRestore(content_hash_snapshot=state.old.content_hash_snapshot,
        base_source_hash_snapshot="b" * 64 if change == "stale_baseline" else state.document.source_hash_snapshot,
        reason="恢复")
    with pytest.raises(AppException):
        asyncio.run(markdown_versions.restore(state.old.id, payload, state.user))
    assert len(state.rows) == 1


def test_managed_document_rejects_external_body_before_returning_results(state, monkeypatch):
    state.document.is_managed_markdown = True
    monkeypatch.setattr(service, "get_session_context", governance.get_session_context)
    async def approved(*_):
        return {state.document.id: state.old}
    marked = []
    async def mark(_session, document_id):
        marked.append(document_id)
    monkeypatch.setattr(repository, "published_contents", approved)
    monkeypatch.setattr(repository, "mark_external_change", mark)
    client = engine(lambda _: httpx.Response(200, json={"data": [{
        "id": "old-copy", "knowledge_base_id": state.base.weknora_base_no,
        "title": state.old.document_name, "type": "manual", "metadata": {"content": "未经审核的改动"},
    }]}))
    with pytest.raises(AppException) as error:
        asyncio.run(service.verify_managed_content(client, [(state.document, state.base, state.connection)]))
    assert error.value.status_code == 409 and marked == [state.document.id]


def test_engine_directory_paginates_beyond_two_thousand_documents():
    calls = []
    def upstream(request):
        page = int(request.url.params["page"])
        calls.append(page)
        start = (page - 1) * 50
        return httpx.Response(200, json={"total": 2051,
            "data": [{"id": f"doc-{index}"} for index in range(start, min(start + 50, 2051))]})
    rows = asyncio.run(engine(upstream).documents("base-a"))
    assert len(rows) == 2051 and calls[-1] == 42


def test_unchanged_managed_content_is_accepted(state, monkeypatch):
    state.document.is_managed_markdown = True
    monkeypatch.setattr(service, "get_session_context", governance.get_session_context)
    async def approved(*_): return {state.document.id: state.old}
    monkeypatch.setattr(repository, "published_contents", approved)
    client = engine(lambda _: httpx.Response(200, json={"data": [{
        "id": "old-copy", "knowledge_base_id": state.base.weknora_base_no, "title": state.old.document_name,
        "type": "manual", "metadata": {"content": state.old.content},
    }]}))
    asyncio.run(service.verify_managed_content(client, [(state.document, state.base, state.connection)]))


def test_other_contributor_cannot_overwrite_pending_draft(state):
    state.old.status_code = "draft"
    state.old.created_by = uuid4()
    with pytest.raises(AppException) as error:
        governance.require_draft_owner(state.old, state.user)
    assert error.value.status_code == 409


def test_restore_file_version_copies_attachment_and_reuses_verified_weknora_copy(state, monkeypatch):
    import hashlib
    from unittest.mock import AsyncMock
    from app.modules.knowledge.models import KbDocumentVersion

    v1_bytes = b"old-docx-v1-content"
    v1_hash = hashlib.sha256(v1_bytes).hexdigest()
    v2_hash = hashlib.sha256(b"new-docx-v2-content").hexdigest()
    v1_file_id, v2_file_id, copied_file_id = uuid4(), uuid4(), uuid4()

    state.old.source_kind_key = "file"
    state.old.document_name = "工作方案.docx"
    state.old.content = None
    state.old.file_id = v1_file_id
    state.old.file_hash_snapshot = v1_hash
    state.old.status_code = "superseded"
    state.old.weknora_knowledge_no = "wk-v1"
    state.old.content_hash_snapshot = governance.version_hash(state.old)

    v2 = KbDocumentVersion(
        org_id=state.user.org_id, document_id=state.document.id, version_no=2,
        source_kind_key="file", document_name="工作方案.docx", content=None,
        file_id=v2_file_id, file_hash_snapshot=v2_hash,
        status_code="published", publish_status_code="complete",
        weknora_knowledge_no="wk-v2", content_hash_snapshot="",
        base_source_hash_snapshot=state.document.source_hash_snapshot,
        created_by=state.user.user_id,
    )
    v2.content_hash_snapshot = governance.version_hash(v2)
    state.rows.append(v2)
    state.document.document_name = "工作方案.docx"
    state.document.weknora_knowledge_no = "wk-v2"
    state.document.is_managed_markdown = False

    stored_files = {
        v1_file_id: (SimpleNamespace(id=v1_file_id, content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document"), v1_bytes),
        copied_file_id: (SimpleNamespace(id=copied_file_id, content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document"), v1_bytes),
    }

    async def read_bound(_session, file_id, **_kwargs):
        return stored_files[file_id]

    upload_mock = AsyncMock(return_value={"id": str(copied_file_id)})
    bind_mock = AsyncMock()
    monkeypatch.setattr(markdown_versions, "get_session_context", governance.get_session_context)
    monkeypatch.setattr(service.file_service, "read_bound_for_ingest", read_bound)
    monkeypatch.setattr(service.file_service, "upload_bytes", upload_mock)
    monkeypatch.setattr(service.file_service, "bind", bind_mock)

    result = asyncio.run(markdown_versions.restore(
        state.old.id,
        VersionRestore(
            content_hash_snapshot=state.old.content_hash_snapshot,
            base_source_hash_snapshot=state.document.source_hash_snapshot,
            reason="回滚到第一版工作方案",
        ),
        state.user,
    ))

    restored = state.rows[-1]
    assert result == {"version_id": str(restored.id), "version_no": 3, "status_code": "draft"}
    assert restored.source_kind_key == "file"
    assert restored.file_id == copied_file_id
    assert restored.file_hash_snapshot == v1_hash
    assert restored.restored_from_version_id == state.old.id
    upload_mock.assert_awaited_once()
    bind_mock.assert_awaited_once()

    # 免审提交并发布：复用 WeKnora 中仍在且 SHA-256 一致的 wk-v1 副本，不重新上传触发 409。
    state.base.is_review_exempt = True
    asyncio.run(governance.submit(
        restored.id,
        VersionSubmit(content_hash_snapshot=restored.content_hash_snapshot),
        state.user,
    ))
    wk_v1_record = {
        "id": "wk-v1", "knowledge_base_id": state.base.weknora_base_no,
        "type": "file", "file_name": "工作方案.docx",
        "parse_status": "completed", "enable_status": "enabled",
        "updated_at": "2026-12-07T08:00:00Z", "file_hash": "md5-v1",
    }
    create_mock = AsyncMock()
    verify_digest_mock = AsyncMock()
    monkeypatch.setattr(
        service, "client",
        AsyncMock(return_value=SimpleNamespace(
            document=AsyncMock(return_value=wk_v1_record),
            verify_file_digest=verify_digest_mock,
            create_document=create_mock,
        )),
    )
    monkeypatch.setattr(repository, "engine_file_registered_elsewhere", AsyncMock(return_value=False))

    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(publication.process(restored.id))
        assert restored.publish_status_code == "indexing"
        assert restored.weknora_knowledge_no == "wk-v1"
        asyncio.run(publication.process(restored.id))

    create_mock.assert_not_awaited()
    verify_digest_mock.assert_awaited_once_with("wk-v1", len(v1_bytes), v1_hash)
    assert restored.status_code == "published"
    assert v2.status_code == "superseded"
    assert state.document.weknora_knowledge_no == "wk-v1"


def test_restore_file_version_rejects_identical_content_to_published(state, monkeypatch):
    import hashlib
    from app.modules.knowledge.models import KbDocumentVersion

    same_hash = hashlib.sha256(b"same-bytes").hexdigest()
    state.old.source_kind_key = "file"
    state.old.document_name = "工作方案.docx"
    state.old.content = None
    state.old.file_id = uuid4()
    state.old.file_hash_snapshot = same_hash
    state.old.status_code = "superseded"
    state.old.content_hash_snapshot = governance.version_hash(state.old)

    v2 = KbDocumentVersion(
        org_id=state.user.org_id, document_id=state.document.id, version_no=2,
        source_kind_key="file", document_name="工作方案.docx", content=None,
        file_id=uuid4(), file_hash_snapshot=same_hash,
        status_code="published", publish_status_code="complete",
        weknora_knowledge_no="wk-v2", content_hash_snapshot="",
        base_source_hash_snapshot=state.document.source_hash_snapshot,
        created_by=state.user.user_id,
    )
    v2.content_hash_snapshot = governance.version_hash(v2)
    state.rows.append(v2)
    monkeypatch.setattr(markdown_versions, "get_session_context", governance.get_session_context)

    with pytest.raises(AppException, match="内容完全相同"):
        asyncio.run(markdown_versions.restore(
            state.old.id,
            VersionRestore(
                content_hash_snapshot=state.old.content_hash_snapshot,
                base_source_hash_snapshot=state.document.source_hash_snapshot,
                reason="重复恢复",
            ),
            state.user,
        ))


def test_restore_file_version_reuploads_when_old_weknora_copy_is_missing(state, monkeypatch):
    import hashlib
    from unittest.mock import AsyncMock
    from app.modules.knowledge.models import KbDocumentVersion

    v1_bytes = b"old-pdf-v1"
    v1_hash = hashlib.sha256(v1_bytes).hexdigest()
    v1_file_id, copied_file_id = uuid4(), uuid4()

    state.old.source_kind_key = "file"
    state.old.document_name = "制度.pdf"
    state.old.content = None
    state.old.file_id = v1_file_id
    state.old.file_hash_snapshot = v1_hash
    state.old.status_code = "published"
    state.old.weknora_knowledge_no = "wk-missing"
    state.old.content_hash_snapshot = governance.version_hash(state.old)
    state.document.document_name = "制度.pdf"
    state.document.weknora_knowledge_no = "wk-missing"
    state.document.is_managed_markdown = False

    stored_files = {
        v1_file_id: (SimpleNamespace(id=v1_file_id, content_type="application/pdf"), v1_bytes),
        copied_file_id: (SimpleNamespace(id=copied_file_id, content_type="application/pdf"), v1_bytes),
    }
    async def read_bound(_session, file_id, **_kwargs):
        return stored_files[file_id]

    monkeypatch.setattr(markdown_versions, "get_session_context", governance.get_session_context)
    monkeypatch.setattr(service.file_service, "read_bound_for_ingest", read_bound)
    monkeypatch.setattr(service.file_service, "upload_bytes", AsyncMock(return_value={"id": str(copied_file_id)}))
    monkeypatch.setattr(service.file_service, "bind", AsyncMock())

    asyncio.run(markdown_versions.restore(
        state.old.id,
        VersionRestore(
            content_hash_snapshot=state.old.content_hash_snapshot,
            base_source_hash_snapshot=state.document.source_hash_snapshot,
            reason="重建缺失引擎原件",
        ),
        state.user,
    ))
    restored = state.rows[-1]
    state.base.is_review_exempt = True
    asyncio.run(governance.submit(
        restored.id,
        VersionSubmit(content_hash_snapshot=restored.content_hash_snapshot),
        state.user,
    ))

    created_record = {
        "id": "wk-rebuilt", "knowledge_base_id": state.base.weknora_base_no,
        "type": "file", "file_name": "制度.pdf",
        "parse_status": "completed", "enable_status": "enabled",
        "updated_at": "2026-12-07T09:00:00Z", "file_hash": "md5-rebuilt",
    }
    doc_calls = 0

    async def fake_document(doc_no):
        nonlocal doc_calls
        doc_calls += 1
        if doc_no == "wk-missing":
            raise AppException("引擎文档已不存在", status_code=404)
        return created_record

    create_mock = AsyncMock(return_value={"id": "wk-rebuilt"})
    monkeypatch.setattr(
        service, "client",
        AsyncMock(return_value=SimpleNamespace(document=fake_document, create_document=create_mock)),
    )

    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(publication.process(restored.id))
        assert restored.publish_status_code == "indexing"
        assert restored.weknora_knowledge_no == "wk-rebuilt"
        asyncio.run(publication.process(restored.id))

    create_mock.assert_awaited_once()
    assert restored.status_code == "published"
    assert state.document.weknora_knowledge_no == "wk-rebuilt"
