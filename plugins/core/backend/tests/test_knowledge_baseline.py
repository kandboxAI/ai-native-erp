"""同一引擎文档的外部修订继续可信；同步不覆盖 ERP 版本与读取许可。"""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.knowledge import repository as repo, service
from app.modules.knowledge.models import KbDocument, KbDocumentVersion
from app.modules.knowledge.version_content import version_hash
from test_knowledge_access import account


@pytest.fixture
def directory(monkeypatch):
    actor = account(service.AUTHORIZATION)
    base = SimpleNamespace(id=uuid4(), org_id=actor.org_id)
    documents, versions = [], []

    class Session:
        async def exec(self, _):
            return SimpleNamespace(all=lambda: list(documents))

    async def ready(*_): return True
    async def summaries(*_): return sorted(versions, key=lambda row: row.version_no, reverse=True)

    async def save(_session, model, values, user, row=None):
        assert user is actor
        if row is None:
            row = model(**values)
            (documents if model is KbDocument else versions).append(row)
        else:
            for key, value in values.items():
                setattr(row, key, value)
        return row

    monkeypatch.setattr(repo, "version_schema_ready", ready)
    monkeypatch.setattr(repo, "version_summaries", summaries)
    monkeypatch.setattr(repo, "save", save)
    return SimpleNamespace(session=Session(), base=base, actor=actor, documents=documents, versions=versions)


def sync(state, *, kind="file", parse_status="completed", enable_status="enabled", revision="one", document_no="doc-a"):
    snapshots = service.directory_snapshots([{
        "id": document_no, "knowledge_base_id": "base-a", "type": kind, "title": "原文",
        "file_name": "原件.md", "parse_status": parse_status, "enable_status": enable_status, "updated_at": revision,
    }], "base-a")
    return asyncio.run(repo.sync_documents(state.session, state.base, snapshots, state.actor))


@pytest.mark.parametrize("kind", ["manual", "file", "url"])
def test_initial_baseline_needs_neither_review_nor_original_upload_and_sync_is_idempotent(directory, kind):
    result = sync(directory, kind=kind)
    assert result["baseline_count"] == 1 and result["requires_confirmation"] == 0
    row = directory.versions[0]
    assert row.is_engine_baseline and row.status_code == "published" and row.publish_status_code == "complete"
    assert row.content_hash_snapshot == version_hash(row)
    assert row.reviewed_at is None and row.reviewed_by is None and row.wf_instance_id is None
    assert row.content is None and row.file_id is None and row.file_hash_snapshot is None
    assert row.weknora_knowledge_no == "doc-a" and directory.documents[0].is_model_safe
    assert sync(directory, kind=kind)["baseline_count"] == 0
    assert len(directory.documents) == len(directory.versions) == 1
    # 管理员主动停用后，同一来源再次同步不自动恢复访问。
    directory.documents[0].is_active = False
    sync(directory, kind=kind)
    assert not directory.documents[0].is_active


@pytest.mark.parametrize("parse_status,enable_status", [("pending", "enabled"), ("completed", "disabled")])
def test_not_ready_directory_gets_baseline_only_after_engine_ready(directory, parse_status, enable_status):
    assert sync(directory, parse_status=parse_status, enable_status=enable_status)["baseline_count"] == 0
    document = directory.documents[0]
    assert not document.is_active and not document.is_model_safe and not directory.versions
    assert sync(directory)["baseline_count"] == 1
    assert len(directory.documents) == 1 and document.is_active


def test_external_changes_update_directory_but_keep_baseline_and_pending_erp_revision(directory):
    sync(directory, kind="manual")
    baseline = directory.versions[0]
    document = directory.documents[0]
    original_hash = document.source_hash_snapshot
    directory.versions.append(KbDocumentVersion(org_id=document.org_id, document_id=document.id, version_no=2,
                              source_kind_key="manual", document_name="ERP 修订", content="# 待审核",
                              content_hash_snapshot="a" * 64, status_code="draft"))
    result = sync(directory, kind="manual", revision="changed")
    assert result["baseline_count"] == 0 and result["requires_confirmation"] == 0
    assert document.source_hash_snapshot != original_hash and document.is_active and document.is_model_safe
    assert baseline.status_code == "published" and directory.versions[-1].status_code == "draft"
    assert len(directory.versions) == 2


@pytest.mark.parametrize("state", ["processing", "disabled", "missing"])
def test_temporary_engine_unavailability_does_not_require_manual_restore(directory, state):
    sync(directory)
    document = directory.documents[0]
    if state == "missing":
        result = asyncio.run(repo.sync_documents(directory.session, directory.base, [], directory.actor))
    else:
        result = sync(directory, parse_status="processing" if state == "processing" else "completed",
                      enable_status="disabled" if state == "disabled" else "enabled", revision="changed")
    assert result["requires_confirmation"] == 0
    assert document.is_active and document.is_model_safe
    sync(directory, revision="ready-again")
    assert document.is_active and document.is_model_safe
    assert len(directory.versions) == 1


def test_uncertain_publication_copy_is_not_accepted_as_external_baseline(directory):
    sync(directory)
    document = directory.documents[0]
    directory.versions.append(KbDocumentVersion(org_id=document.org_id, document_id=document.id, version_no=2,
                              source_kind_key="file", document_name="发布中断的原件", content_hash_snapshot="b" * 64,
                              status_code="approved", publish_status_code="uncertain", publish_requested_by=directory.actor.user_id))
    assert sync(directory, document_no="unknown-copy")["baseline_count"] == 0
    assert len(directory.documents) == 1 and len(directory.versions) == 2


def test_sync_during_same_document_update_does_not_invalidate_publication_guard(directory):
    sync(directory, kind="manual")
    document = directory.documents[0]
    document.is_model_safe = False
    before = document.model_dump()
    directory.versions.append(KbDocumentVersion(org_id=document.org_id, document_id=document.id, version_no=2,
                              source_kind_key="manual", document_name="在线修订", content_hash_snapshot="b" * 64,
                              status_code="approved", publish_status_code="indexing", weknora_knowledge_no="doc-a",
                              publish_requested_by=directory.actor.user_id))
    result = sync(directory, kind="manual", parse_status="pending", enable_status="disabled", revision="updated")
    assert result["requires_confirmation"] == 0 and result["baseline_count"] == 0
    assert document.model_dump() == before


def test_deleted_registration_is_not_recreated_by_directory_sync(directory):
    from app.framework.db.models import utc_now
    sync(directory)
    document = directory.documents[0]
    document.deleted_at, document.deleted_by = utc_now(), directory.actor.user_id
    document.is_active = False
    assert sync(directory)["baseline_count"] == 0
    assert len(directory.documents) == len(directory.versions) == 1
    assert document.deleted_at and not document.is_active


def test_same_name_with_new_engine_id_is_registered_after_deletion(directory):
    from app.framework.db.models import utc_now
    sync(directory)
    old = directory.documents[0]
    old.deleted_at, old.deleted_by, old.is_active = utc_now(), directory.actor.user_id, False
    assert sync(directory, document_no="new-copy")["baseline_count"] == 1
    assert len(directory.documents) == 2
    new = directory.documents[1]
    assert new.document_name == old.document_name and new.id != old.id
    assert new.weknora_knowledge_no == "new-copy" and new.deleted_at is None
