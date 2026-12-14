"""知识治理只验证关键边界：草稿隔离、冻结审核、独立发布和失败保留旧版。"""

import asyncio
import hashlib
import importlib.util
import json
from contextlib import asynccontextmanager
from datetime import timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import httpx
from pydantic import ValidationError
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import postgresql

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.tenant import use_tenant_schema
from app.framework.harness_context import model_request_context
from app.integrations.knowledge.harness import project_version_status
from app.modules.knowledge import governance as gov, publication as pub, repository as repo, service, workflow
from app.modules.knowledge import position_repository
from app.modules.knowledge.models import AiKnowledgeConnection, KbDocument, KbDocumentVersion, KbKnowledgeBase
from app.modules.knowledge.schemas import DocumentEdit, DocumentReplacement, KnowledgeBaseEdit, PublicationReconcile, VersionAction, VersionSubmit, VersionWithdrawal
from test_knowledge_access import account, engine


@pytest.fixture
def state(monkeypatch):
    user = account(service.AUTHORIZATION, service.READ, gov.REVIEW, gov.PUBLISH)
    connection = SimpleNamespace(id=uuid4(), org_id=user.org_id, is_active=True, updated_at=utc_now(),
                                  credential_binding_id=uuid4(), base_url="https://engine.example", weknora_tenant_no=None)
    base = SimpleNamespace(id=uuid4(), org_id=user.org_id, connection_id=connection.id,
                           weknora_base_no="base-a", updated_at=utc_now(), is_active=True, is_review_exempt=False)
    document = KbDocument(org_id=user.org_id, knowledge_base_id=base.id, document_name="现行标题", weknora_knowledge_no="old-copy",
                          source_hash_snapshot="a" * 64, is_active=True, is_model_safe=True)
    old = KbDocumentVersion(org_id=user.org_id, document_id=document.id, version_no=1, source_kind_key="manual",
                            document_name="现行标题", content="# 现行正文", content_hash_snapshot="", status_code="published", weknora_knowledge_no="old-copy")
    old.content_hash_snapshot = gov.version_hash(old)
    rows = [old]
    events = []
    notifications = []

    async def workflow_instance(*_args):
        return SimpleNamespace(started_by=user.user_id, status_code="completed")

    async def notify(_session, **kwargs):
        notifications.append(kwargs)

    monkeypatch.setattr(workflow.runtime_repository, "get_instance", workflow_instance)
    monkeypatch.setattr(workflow, "send_notification", notify)

    class Session:
        def add(self, row):
            pass

        async def commit(self):
            events.append("commit")

    @asynccontextmanager
    async def session():
        yield Session()

    async def get(_session, model, item_id, actor, permission, **kwargs):
        assert permission in actor.permissions
        return {KbDocument: document, KbKnowledgeBase: base, AiKnowledgeConnection: connection,
                KbDocumentVersion: next((row for row in rows if row.id == item_id), None)}[model]

    async def history(*_args, **_kwargs):
        return sorted(rows, key=lambda row: row.version_no, reverse=True)

    async def lock(_session, item_id):
        return next(row for row in rows if row.id == item_id)

    async def save(_session, model, values, actor, row=None):
        if row is None:
            row = model(**values)
            rows.append(row)
        else:
            for key, value in values.items():
                setattr(row, key, value)
        return row

    async def locked(_session, item_id):
        return await lock(_session, item_id), document, base, connection

    async def supersede(*_args):
        for row in rows:
            if row.status_code == "published":
                row.status_code = "superseded"

    monkeypatch.setattr(gov, "get_session_context", session)
    monkeypatch.setattr(pub, "get_session_context", session)
    monkeypatch.setattr(service, "get", get)
    monkeypatch.setattr(repo, "get_row", get)
    monkeypatch.setattr(repo, "version_history", history)
    monkeypatch.setattr(repo, "version_summaries", history)
    async def can_read(_session, item_id, actor):
        return item_id == document.id and service.READ in actor.permissions
    monkeypatch.setattr(repo, "human_can_read", can_read)
    monkeypatch.setattr(repo, "lock_version", lock)
    monkeypatch.setattr(repo, "lock_publication", locked)
    monkeypatch.setattr(repo, "engine_file_registered_elsewhere", AsyncMock(return_value=False))
    monkeypatch.setattr(repo, "save", save)
    async def ready(*_args): return True
    monkeypatch.setattr(repo, "version_schema_ready", ready)
    monkeypatch.setattr(repo, "require_access_schema", ready)
    async def audience(*_args):
        return [(document.id, None, uuid4(), None, base.id, "知识读取角色")]
    monkeypatch.setattr(repo, "read_audience_rows", audience)
    async def creator_audience(*_args): return []
    monkeypatch.setattr(repo, "creator_audience_rows", creator_audience)
    async def position_audience(*_args): return []
    monkeypatch.setattr(repo, "position_audience_rows", position_audience)
    async def no_binding(*_args): return None
    monkeypatch.setattr(position_repository, "base_binding", no_binding)
    monkeypatch.setattr(repo, "supersede_published", supersede)
    return SimpleNamespace(user=user, connection=connection, base=base, document=document, old=old, rows=rows, events=events, notifications=notifications)


def test_shared_excel_preview_checks_document_read_scope_and_uses_published_attachment(state, monkeypatch):
    reader = account(service.READ)
    state.old.source_kind_key = "file"
    state.old.file_id = uuid4()
    readable = AsyncMock(return_value=[(state.document, state.base, state.connection)])
    monkeypatch.setattr(repo, "readable_documents", readable)
    monkeypatch.setattr(repo, "published_contents", AsyncMock(return_value={state.document.id: state.old}))
    attachment = SimpleNamespace(id=state.old.file_id, org_id=state.document.org_id, extension="xlsx")
    get_attachment = AsyncMock(return_value=attachment)
    monkeypatch.setattr(service.file_service, "latest_for_business", get_attachment)
    monkeypatch.setattr(gov, "file_item", lambda row: {"id": str(row.id)})

    result = asyncio.run(gov.published_excel_link(state.document.id, reader))
    assert result == {"id": str(attachment.id), "document_id": str(state.document.id)}
    readable.assert_awaited_once()
    assert readable.await_args.args[1:] == (reader, [state.document.id])
    assert get_attachment.await_args.args[1:] == (gov.BUSINESS_TYPE, state.old.id)

    readable.return_value = []
    with pytest.raises(AppException) as denied:
        asyncio.run(gov.published_excel_link(state.document.id, reader))
    assert denied.value.status_code == 404
    get_attachment.assert_awaited_once()


def draft(s):
    asyncio.run(gov.save_draft(s.document.id, DocumentEdit(document_name="修订标题", content="# 新正文",
                source_hash_snapshot=s.document.source_hash_snapshot, change_reason="修订制度"), s.user))
    return s.rows[-1]


def approved(s):
    row = draft(s)
    row.status_code, row.reviewed_by, row.wf_instance_id = "approved", s.user.user_id, uuid4()
    asyncio.run(gov.request_publish(row.id, VersionAction(content_hash_snapshot=row.content_hash_snapshot), s.user))
    return row


def test_publication_retry_uses_management_only_for_the_target_library(state, monkeypatch):
    row = approved(state)
    row.publish_status_code = "failed"
    actor = account(service.AUTHORIZATION, service.CONTRIBUTE, org_id=state.base.org_id)
    original_get = repo.get_row

    async def unmanaged(_session, model, item_id, user, permission, **kwargs):
        if permission != service.AUTHORIZATION:
            return await original_get(_session, model, item_id, user, permission, **kwargs)
        return None

    payload = VersionAction(content_hash_snapshot=row.content_hash_snapshot)
    monkeypatch.setattr(repo, "get_row", unmanaged)
    with pytest.raises(AppException) as error:
        asyncio.run(gov.request_publish(row.id, payload, actor))
    assert error.value.status_code == 403

    monkeypatch.setattr(repo, "get_row", original_get)
    row.status_code = "draft"
    with pytest.raises(AppException) as error:
        asyncio.run(gov.request_publish(row.id, payload, actor))
    assert error.value.status_code == 409

    row.status_code = "approved"
    result = asyncio.run(gov.request_publish(row.id, payload, actor))
    assert result["publish_status_code"] == "queued"
    assert row.publish_requested_by == actor.user_id


def unchanged(s):
    assert s.document.weknora_knowledge_no == "old-copy" and s.document.is_active and s.document.is_model_safe
    assert s.document.source_hash_snapshot == getattr(s, "source_snapshot", "a" * 64) and s.old.status_code == "published"


def manual_source(s):
    record = {"id": "old-copy", "knowledge_base_id": "base-a", "type": "manual", "title": s.old.document_name,
              "metadata": {"content": s.old.content}, "parse_status": "completed", "enable_status": "enabled", "updated_at": "v1"}
    s.source_snapshot = s.document.source_hash_snapshot = pub.source_snapshot(record)
    return record


def test_draft_is_local_and_concurrent_edit_uses_draft_token(state, monkeypatch):
    async def no_engine(*_args):
        raise AssertionError("保存 ERP 草稿不能访问引擎")
    monkeypatch.setattr(service, "client", no_engine)
    row = draft(state)
    unchanged(state)
    assert row.content == "# 新正文" and row.version_no == 2
    with pytest.raises(AppException):
        asyncio.run(gov.save_draft(state.document.id, DocumentEdit(document_name="过期修改", content="正文",
                    source_hash_snapshot=state.document.source_hash_snapshot), state.user))
    token = row.content_hash_snapshot
    asyncio.run(gov.save_draft(state.document.id, DocumentEdit(document_name="再次修订", content="完整正文",
                source_hash_snapshot=token), state.user))
    assert len(state.rows) == 2 and row.content_hash_snapshot != token
    unchanged(state)


def test_editing_engine_baseline_reads_verified_original_and_creates_reviewable_v2(state, monkeypatch):
    state.old.is_engine_baseline, state.old.content = True, None
    state.old.base_source_hash_snapshot = state.document.source_hash_snapshot
    state.old.content_hash_snapshot = gov.version_hash(state.old)
    calls = []

    async def original(document_no, base_no, snapshot):
        assert (document_no, base_no, snapshot) == ("old-copy", "base-a", "a" * 64)
        calls.append("GET original")
        return {"type": "manual", "title": "现行标题", "metadata": {"content": "# 引擎完整原文"}}

    async def client(*_):
        return SimpleNamespace(editable_document=original, manual_content=service.WeKnoraClient.manual_content)

    monkeypatch.setattr(service, "client", client)
    editor = asyncio.run(gov.editor(state.document.id, state.user))
    assert editor["content"] == "# 引擎完整原文"
    row = draft(state)
    assert calls == ["GET original", "GET original"]
    assert row.version_no == 2 and not row.is_engine_baseline and row.status_code == "draft"
    assert state.old.content == "# 引擎完整原文"
    gov.validate_frozen(state.old)
    assert row.reviewed_by is None and row.wf_instance_id is None
    with pytest.raises(AppException):
        asyncio.run(gov.request_publish(row.id, VersionAction(content_hash_snapshot=row.content_hash_snapshot), state.user))
    unchanged(state)


def test_submission_freezes_exact_content_in_same_workflow_transaction(state, monkeypatch):
    row = draft(state)
    calls = []
    async def start(**kwargs):
        assert kwargs["session"] is not None and kwargs["business_id"] == row.id
        assert row.status_code == "review"
        calls.append(kwargs)
    monkeypatch.setattr(gov.workflow_runtime_service, "start", start)
    asyncio.run(gov.submit(row.id, VersionSubmit(content_hash_snapshot=row.content_hash_snapshot), state.user))
    assert len(calls) == 1 and row.status_code == "review"
    with pytest.raises(AppException):
        asyncio.run(gov.save_draft(state.document.id, DocumentEdit(document_name="不可变更", content="正文",
                    source_hash_snapshot=row.content_hash_snapshot), state.user))
    unchanged(state)


@pytest.mark.parametrize("binding_kind", ["active", "inactive", "other_org", "business", "exempt", "exempt_business"])
def test_position_submission_skips_only_ordinary_active_position_review(state, monkeypatch, binding_kind):
    # 普通贡献者不必拥有审核、发布权限；仍只提交自己的草稿。
    state.user.permissions = [service.CONTRIBUTE, service.READ]
    row = draft(state)
    async def binding(*_args):
        return SimpleNamespace(is_active=binding_kind != "inactive",
                               org_id=uuid4() if binding_kind == "other_org" else state.user.org_id)
    monkeypatch.setattr(position_repository, "base_binding", binding)
    if binding_kind in {"business", "exempt_business"}:
        state.document.owner_key = "business"
    state.base.is_review_exempt = binding_kind.startswith("exempt")
    workflows = []
    async def start(**kwargs): workflows.append(kwargs)
    monkeypatch.setattr(gov.workflow_runtime_service, "start", start)
    result = asyncio.run(gov.submit(row.id, VersionSubmit(content_hash_snapshot=row.content_hash_snapshot), state.user))
    if binding_kind == "active" or state.base.is_review_exempt:
        assert not workflows and result["status_code"] == "approved"
        assert row.publish_status_code == "queued" and row.publish_requested_by == state.user.user_id
        assert row.reviewed_by is None and row.reviewed_at is None and row.wf_instance_id is None
        pub.check_job(row, state.document, state.base, state.connection)
        row.publish_status_code = "failed"
        asyncio.run(gov.request_publish(row.id, VersionAction(content_hash_snapshot=row.content_hash_snapshot), state.user))
        assert row.publish_status_code == "queued"
    else:
        assert len(workflows) == 1 and result["status_code"] == "review"
        assert row.publish_status_code == "idle"
    unchanged(state)


@pytest.mark.parametrize("has_creator", [True, False])
def test_submission_counts_active_creator_as_read_audience(state, monkeypatch, has_creator):
    row = draft(state)
    async def empty(*_args): return []
    async def creator(*_args):
        return [(state.document.id, state.user.user_id, "创建人")] if has_creator else []
    monkeypatch.setattr(repo, "read_audience_rows", empty)
    monkeypatch.setattr(repo, "creator_audience_rows", creator)
    state.base.is_review_exempt = True
    payload = VersionSubmit(content_hash_snapshot=row.content_hash_snapshot)
    if has_creator:
        assert asyncio.run(gov.submit(row.id, payload, state.user))["publish_status_code"] == "queued"
        return
    with pytest.raises(AppException, match="读取对象") as error:
        asyncio.run(gov.submit(row.id, payload, state.user))
    assert error.value.status_code == 409 and row.status_code == "draft" and row.submitted_at is None
    assert state.events == ["commit"]


def test_review_detail_shows_current_subjects_and_model_cannot_read_names(state, monkeypatch):
    row = draft(state)
    async def document(*_args): return state.document
    monkeypatch.setattr(repo, "workflow_document", document)
    detail = asyncio.run(workflow.detail(None, row.id))
    fields = {item["label"]: item["value"] for item in detail["fields"]}
    assert "知识读取角色" in fields["当前读取许可对象"] and "继承知识库" in fields["当前读取许可对象"]
    comparison = next(item for item in detail["fields"] if item.get("type") == "markdown_diff")
    assert comparison["old_value"] == state.old.content and comparison["value"] == row.content
    with model_request_context():
        assert "知识读取角色" not in str(asyncio.run(workflow.detail(None, row.id)))
        with pytest.raises(AppException) as error:
            asyncio.run(service.document_read_access(state.document.id, state.user))
    assert error.value.status_code == 403


@pytest.mark.parametrize("mode, expected", [("new", ""), ("missing", None), ("baseline", None)])
def test_review_diff_does_not_treat_missing_original_as_new_document(state, monkeypatch, mode, expected):
    row = draft(state)
    async def document(*_args): return state.document
    monkeypatch.setattr(repo, "workflow_document", document)
    if mode == "baseline":
        state.old.is_engine_baseline, state.old.content = True, None
    else:
        state.rows.remove(state.old)
        row.version_no = 1 if mode == "new" else 2
    detail = asyncio.run(workflow.detail(None, row.id))
    if mode == "new":
        preview = next(item for item in detail["fields"] if item.get("type") == "markdown")
        assert preview["value"] == row.content
        assert not any(item.get("type") == "markdown_diff" for item in detail["fields"])
    else:
        comparison = next(item for item in detail["fields"] if item.get("type") == "markdown_diff")
        assert comparison["old_value"] == expected and comparison["value"] == row.content
    with model_request_context():
        assert row.content not in str(asyncio.run(workflow.detail(None, row.id)))


def test_fragment_edit_preserves_unseen_content_title_and_published_version(state):
    original = "  # 现行标题\n\n原有规定\n\n未展示的后续章节\n"
    original += "文" * (200_000 - len(original))
    state.old.content = original
    state.old.content_hash_snapshot = gov.version_hash(state.old)
    payload = DocumentEdit(source_hash_snapshot=state.document.source_hash_snapshot,
                           replacements=[{"before": "原有规定", "after": "修订规定"}], change_reason="更新规定")
    result = asyncio.run(gov.save_draft(state.document.id, payload, state.user))
    row = state.rows[-1]
    assert row.content == original.replace("原有规定", "修订规定")
    assert row.document_name == "现行标题" and state.old.content == original
    assert set(result) == {"version_id", "version_no", "status_code"}
    assert result["status_code"] == "draft"
    unchanged(state)
    # 草稿上的后续修改使用草稿令牌，不能把原发布令牌用于覆盖已保存的修订。
    with pytest.raises(AppException):
        asyncio.run(gov.save_draft(state.document.id, payload, state.user))
    assert row.content == original.replace("原有规定", "修订规定")


@pytest.mark.parametrize("original,replacements", [
    ("相同段落\n相同段落", [{"before": "相同段落", "after": "新内容"}]),
    ("完整原文", [{"before": "不存在的原文", "after": "新内容"}]),
    ("abcdef", [{"before": "abcd", "after": "A"}, {"before": "cdef", "after": "B"}]),
    ("aaa", [{"before": "aa", "after": "b"}]),
])
def test_ambiguous_missing_or_overlapping_edits_do_not_save_partial_drafts(state, original, replacements):
    state.old.content = original
    state.old.content_hash_snapshot = gov.version_hash(state.old)
    with pytest.raises(AppException) as error:
        asyncio.run(gov.save_draft(state.document.id, DocumentEdit(
            source_hash_snapshot=state.document.source_hash_snapshot, replacements=replacements), state.user))
    assert error.value.status_code == 409
    assert len(state.rows) == 1 and state.old.content == original and state.events == []


def test_replacement_validation_preserves_whitespace_and_bounds_result(state):
    edit = DocumentReplacement(before="  原文\n", after="  新文\n")
    assert gov.replace_fragments("标题\n  原文\n末尾", [edit]) == "标题\n  新文\n末尾"
    assert gov.replace_fragments("保留\n删除", [DocumentReplacement(before="\n删除", after="")]) == "保留"
    for changes in ({}, {"replacements": []}, {"content": "正文", "replacements": [{"before": "旧", "after": "新"}]}):
        with pytest.raises(ValidationError):
            DocumentEdit(source_hash_snapshot="a" * 64, **changes)
    state.old.content = "a" * 199_999 + "旧"
    state.old.content_hash_snapshot = gov.version_hash(state.old)
    with pytest.raises(AppException) as error:
        asyncio.run(gov.save_draft(state.document.id, DocumentEdit(
            source_hash_snapshot=state.document.source_hash_snapshot, replacements=[{"before": "旧", "after": "新内容"}]), state.user))
    assert error.value.status_code == 422 and len(state.rows) == 1 and state.events == []


def test_tampered_content_cannot_reuse_approval_hash(state):
    row = draft(state)
    row.content = "审批令牌不能批准的另一份正文"
    with pytest.raises(AppException):
        asyncio.run(gov.submit(row.id, VersionSubmit(content_hash_snapshot=row.content_hash_snapshot), state.user))
    unchanged(state)


def test_rejected_first_version_can_be_revised_without_a_published_snapshot(state):
    row = draft(state)
    state.rows.remove(state.old)
    state.document.source_hash_snapshot, state.document.weknora_knowledge_no = "", None
    row.status_code = "rejected"
    token = asyncio.run(gov.status(state.document.id, state.user))["edit_token"]
    assert token == row.content_hash_snapshot
    asyncio.run(gov.save_draft(state.document.id, DocumentEdit(document_name="重新提交的初版", content="# 已修订",
                source_hash_snapshot=token), state.user))
    assert state.rows[-1].status_code == "draft" and state.rows[-1].base_source_hash_snapshot == ""
    assert row.status_code == "rejected" and row.content == "# 新正文"


def test_review_rejects_model_calls_even_with_all_human_permissions(state):
    row = draft(state)
    row.status_code, row.wf_instance_id = "review", uuid4()
    ctx = SimpleNamespace(session=None, business_id=row.id, org_id=row.org_id,
                          instance_id=row.wf_instance_id, current_user=state.user, comment="同意")
    with model_request_context(), pytest.raises(AppException) as error:
        asyncio.run(workflow.before_action(ctx))
    assert error.value.status_code == 403
    assert row.status_code == "review"
    asyncio.run(workflow.finish("approved")(ctx))
    assert row.status_code == "approved" and row.reviewed_by == state.user.user_id
    assert row.publish_status_code == "queued" and row.publish_requested_by == state.user.user_id
    unchanged(state)


@pytest.mark.parametrize(("source_kind", "business_generated"), [("manual", False), ("file", False), ("file", True)])
def test_approval_automatically_publishes_for_reviewer_without_publish_permission(
    state, monkeypatch, source_kind, business_generated,
):
    original = manual_source(state) if source_kind == "manual" else None
    row = draft(state)
    row.source_kind_key = source_kind
    row.is_business_generated = business_generated
    if source_kind == "file":
        row.file_id, row.content = uuid4(), None
        row.document_name = "制度.md"
        row.file_hash_snapshot = hashlib.sha256(b"approved file").hexdigest()
    row.content_hash_snapshot = gov.version_hash(row)
    row.status_code, row.wf_instance_id = "review", uuid4()
    reviewer = account(gov.REVIEW)
    ctx = SimpleNamespace(session=None, business_id=row.id, org_id=row.org_id,
                          instance_id=row.wf_instance_id, current_user=reviewer, comment="同意并生效")
    asyncio.run(workflow.finish("approved")(ctx))
    assert row.publish_status_code == "queued" and row.publish_requested_by == reviewer.user_id
    assert state.events == ["commit"]  # 只有保存草稿时提交，审批钩子不能另开事务提交。
    unchanged(state)
    record = {"id": "old-copy" if original else "auto-copy", "knowledge_base_id": "base-a", "type": source_kind,
              "title": row.document_name, "file_name": row.document_name,
              "metadata": {"content": row.content}, "parse_status": "completed", "enable_status": "enabled"}
    creates = []

    async def create(*_args, **_kwargs):
        creates.append("create")
        return record

    async def edit(*_args):
        creates.append("update")
        return record

    async def read(*_args): return original if original and not creates else record
    async def client(*_args): return SimpleNamespace(create_document=create, edit_document=edit, document=read)
    async def original_file(*_args, scene_code, **_kwargs):
        assert scene_code == (gov.BUSINESS_UPLOAD_SCENE if business_generated else service.UPLOAD_SCENE)
        return None, b"approved file"
    monkeypatch.setattr(service, "client", client)
    monkeypatch.setattr(service.file_service, "read_bound_for_ingest", original_file)
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(pub.process(row.id))
        if original:
            assert not state.document.is_model_safe and state.old.status_code == "published"
        else:
            unchanged(state)
        asyncio.run(pub.process(row.id))
        asyncio.run(pub.process(row.id))
    assert creates == (["update"] if original else ["create"]) and row.status_code == "published"
    assert state.document.weknora_knowledge_no == record["id"] and state.document.is_model_safe
    assert state.document.is_base_permissions_inherited


def test_rejection_does_not_queue_publication(state):
    row = draft(state)
    row.status_code, row.wf_instance_id = "review", uuid4()
    ctx = SimpleNamespace(session=None, business_id=row.id, org_id=row.org_id,
                          instance_id=row.wf_instance_id, current_user=state.user, comment="需要修改")
    asyncio.run(workflow.finish("rejected")(ctx))
    notice, = state.notifications
    assert notice["business_id"] == row.id and notice["actors"] == {"applicant": [state.user.user_id]}
    assert row.document_name in notice["payload"]["title"]
    assert f"v{row.version_no}" in notice["payload"]["title"]
    assert "需要修改" in notice["payload"]["content"]
    assert row.status_code == "rejected" and row.publish_status_code == "idle"
    assert row.publish_requested_by is None
    unchanged(state)


def test_legacy_approval_is_automatically_queued_without_resubmission(state, monkeypatch):
    original = manual_source(state)
    row = draft(state)
    row.status_code, row.reviewed_by = "approved", state.user.user_id
    assert row.publish_status_code == "idle"
    calls = []

    async def client(*_args):
        async def edit(*_args):
            calls.append(True)
            return {"id": "old-copy"}
        async def read(*_args): return original
        return SimpleNamespace(edit_document=edit, document=read)
    monkeypatch.setattr(service, "client", client)
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(pub.process(row.id))
    assert calls == [True] and row.publish_status_code == "indexing"
    assert row.publish_requested_by == row.reviewed_by
    assert state.document.weknora_knowledge_no == "old-copy" and not state.document.is_model_safe


def test_publication_permission_and_approval_are_required(state):
    row = draft(state)
    payload = VersionAction(content_hash_snapshot=row.content_hash_snapshot)
    with pytest.raises(AppException):
        asyncio.run(gov.request_publish(row.id, payload, state.user))
    with pytest.raises(AppException) as error:
        asyncio.run(gov.request_publish(row.id, payload, account()))
    assert error.value.status_code == 403
    unchanged(state)


def test_model_cannot_request_publication_or_download_original_even_as_manager(state):
    row = draft(state)
    with model_request_context(), pytest.raises(AppException) as error:
        asyncio.run(gov.request_publish(row.id, VersionAction(content_hash_snapshot=row.content_hash_snapshot), state.user))
    assert error.value.status_code == 403
    with model_request_context():
        assert asyncio.run(gov.can_read_original(None, state.user, row.id)) is False
    unchanged(state)


def test_pending_reviewer_can_download_only_the_assigned_version(state, monkeypatch):
    from app.modules.workflow.runtime.repository import runtime_repository

    row = draft(state)
    row.source_kind_key, row.file_id, row.content = "file", uuid4(), None
    row.status_code, row.wf_instance_id = "review", uuid4()
    reviewer = account(gov.REVIEW, "workflow_task:detail", "workflow_task:complete", org_id=row.org_id)
    instance = SimpleNamespace(id=row.wf_instance_id, org_id=row.org_id)
    tasks = [(None, instance)]

    async def scoped_version(_session, _model, version_id, user, permission):
        assert version_id == row.id and user == reviewer and permission == gov.REVIEW
        return row

    async def pending_tasks(_session, **kwargs):
        assert kwargs["user_id"] == reviewer.user_id
        assert kwargs["business_id"] == row.id and kwargs["status_code"] == "pending"
        return tasks, len(tasks)

    monkeypatch.setattr(repo, "get_row", scoped_version)
    monkeypatch.setattr(runtime_repository, "list_user_tasks", pending_tasks)
    assert asyncio.run(gov.can_read_original(None, reviewer, row.id))
    instance.id = uuid4()
    assert not asyncio.run(gov.can_read_original(None, reviewer, row.id))
    tasks.clear()
    assert not asyncio.run(gov.can_read_original(None, reviewer, row.id))


@pytest.mark.parametrize("outcome", ["pending", "completed", "failed", "wrong_content", "changed_connection", "uncertain"])
def test_publisher_preserves_old_version_until_verified(state, monkeypatch, outcome):
    row = approved(state)
    row.source_kind_key, row.file_id, row.content = "file", uuid4(), None
    row.file_hash_snapshot = hashlib.sha256(b"approved file").hexdigest()
    row.content_hash_snapshot = gov.version_hash(row)
    record = {"id": "new-copy", "knowledge_base_id": "base-a", "type": "file", "file_name": row.document_name,
              "metadata": {"content": row.content}, "parse_status": "pending", "enable_status": "enabled", "updated_at": "one"}
    creates = []

    async def create(*_args, **kwargs):
        assert row.publish_status_code == "creating" and state.events[-1] == "commit"
        creates.append(True)
        if outcome == "uncertain":
            raise AppException("远端超时", status_code=502)
        return record

    async def read(*_args):
        return record

    async def client(*_args):
        return SimpleNamespace(create_document=create, document=read)

    monkeypatch.setattr(service, "client", client)
    async def original(*_args, **_kwargs): return None, b"approved file"
    monkeypatch.setattr(service.file_service, "read_bound_for_ingest", original)
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(pub.process(row.id))
        unchanged(state)
        assert len(creates) == 1
        if outcome == "uncertain":
            assert row.publish_status_code == "uncertain"
            asyncio.run(pub.process(row.id))
            assert len(creates) == 1
            return
        assert row.publish_status_code == "indexing"
        if outcome == "wrong_content":
            record["file_name"] = "其他未审核原件"
            record["parse_status"] = "completed"
        elif outcome == "changed_connection":
            state.connection.updated_at += timedelta(seconds=1)
            record["parse_status"] = "completed"
        else:
            record["parse_status"] = outcome
        asyncio.run(pub.process(row.id))
    assert len(creates) == 1
    if outcome == "completed":
        assert state.document.weknora_knowledge_no == "new-copy" and row.status_code == "published"
        assert state.old.status_code == "superseded" and row.publish_status_code == "complete"
        assert state.document.id == row.document_id
    else:
        unchanged(state)
        assert row.publish_status_code == ("indexing" if outcome == "pending" else "failed")


def test_lost_create_lease_is_not_automatically_retried(state):
    row = approved(state)
    row.publish_status_code = "creating"
    row.updated_at = utc_now() - timedelta(minutes=4)
    asyncio.run(pub.process(row.id))
    assert row.publish_status_code == "uncertain"
    unchanged(state)


def test_image_publication_waits_for_vision_model_before_writing(state, monkeypatch):
    content = b"approved image"
    row = approved(state)
    row.source_kind_key, row.file_id, row.content = "file", uuid4(), None
    row.document_name = "教材.webp"
    row.file_hash_snapshot = hashlib.sha256(content).hexdigest()
    row.content_hash_snapshot = gov.version_hash(row)
    client = SimpleNamespace(base=AsyncMock(return_value={"vlm_config": {"enabled": False}}),
                             create_document=AsyncMock())
    monkeypatch.setattr(service, "client", AsyncMock(return_value=client))
    monkeypatch.setattr(service.file_service, "read_bound_for_ingest",
                        AsyncMock(return_value=(SimpleNamespace(content_type="image/webp"), content)))
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(pub.process(row.id))
    assert row.publish_status_code == "failed" and row.publication_error == pub.IMAGE_VISION_REQUIRED
    client.create_document.assert_not_awaited()
    unchanged(state)

    base = KbKnowledgeBase(**vars(state.base), knowledge_base_name="项目知识库")
    session = SimpleNamespace(exec=AsyncMock(), commit=AsyncMock())

    @asynccontextmanager
    async def sessions():
        yield session

    async def get(_session, model, *_args, **_kwargs):
        return base if model is KbKnowledgeBase else state.connection

    monkeypatch.setattr(service, "get_session_context", sessions)
    monkeypatch.setattr(service, "get", get)
    client.edit_base = AsyncMock(return_value={"vlm_config": {"enabled": True, "model_id": "vlm-a"}})
    asyncio.run(service.edit_base(base.id, KnowledgeBaseEdit(knowledge_base_name=base.knowledge_base_name,
                source_hash_snapshot="a" * 64, is_vision_enabled=True, vision_model_no="vlm-a"), state.user))
    statement, = session.exec.await_args.args
    params = statement.compile(dialect=postgresql.dialect()).params.values()
    assert all(value in params for value in [base.id, "approved", "failed", "queued", pub.IMAGE_VISION_REQUIRED])
    session.commit.assert_awaited_once()


def test_uncertain_image_can_requeue_without_an_engine_document_number(state, monkeypatch):
    content = b"approved image"
    row = approved(state)
    row.source_kind_key, row.file_id, row.content = "file", uuid4(), None
    row.document_name = "教材.webp"
    row.file_hash_snapshot = hashlib.sha256(content).hexdigest()
    row.content_hash_snapshot = gov.version_hash(row)
    row.publish_status_code = "uncertain"
    other = {"id": "other-copy", "knowledge_base_id": "base-a", "type": "file",
             "file_name": row.document_name, "file_hash": hashlib.md5(b"different image").hexdigest()}
    client = SimpleNamespace(documents=AsyncMock(return_value=[other]),
                             base=AsyncMock(return_value={"vlm_config": {"enabled": False}}),
                             create_document=AsyncMock(return_value={"id": "new-copy"}))
    monkeypatch.setattr(service, "client", AsyncMock(return_value=client))
    monkeypatch.setattr(service.file_service, "read_bound_for_ingest",
                        AsyncMock(return_value=(SimpleNamespace(content_type="image/webp"), content)))
    payload = PublicationReconcile(content_hash_snapshot=row.content_hash_snapshot)
    with pytest.raises(AppException, match="目标知识库未配置视觉模型"):
        asyncio.run(pub.reconcile(row.id, payload, state.user))
    assert row.publish_status_code == "uncertain"
    client.base.return_value = {"vlm_config": {"enabled": True, "model_id": "vlm-a"}}
    assert asyncio.run(pub.reconcile(row.id, payload, state.user))["publish_status_code"] == "queued"
    client.create_document.assert_not_awaited()
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(pub.process(row.id))
    client.create_document.assert_awaited_once()
    assert row.publish_status_code == "indexing" and row.weknora_knowledge_no == "new-copy"
    unchanged(state)


@pytest.mark.parametrize("already_uploaded", [False, True])
def test_uncertain_image_recovers_automatically_after_vision_is_configured(state, monkeypatch, already_uploaded):
    content = b"approved image"
    row = approved(state)
    row.source_kind_key, row.file_id, row.content = "file", uuid4(), None
    row.document_name = "教材.webp"
    row.file_hash_snapshot = hashlib.sha256(content).hexdigest()
    row.content_hash_snapshot = gov.version_hash(row)
    row.publish_status_code, row.publication_error = "uncertain", pub.WRITE_UNCERTAIN
    record = {"id": "image-copy", "knowledge_base_id": "base-a", "type": "file", "file_name": row.document_name,
              "file_hash": hashlib.md5(content).hexdigest()}
    client = SimpleNamespace(
        base=AsyncMock(return_value={"vlm_config": {"enabled": False}}),
        documents=AsyncMock(return_value=[record] if already_uploaded else []),
        document=AsyncMock(return_value=record),
        verify_file_digest=AsyncMock(),
        create_document=AsyncMock(side_effect=AppException("远端超时", status_code=502)),
    )
    monkeypatch.setattr(repo, "image_publications_to_recover", AsyncMock(return_value=[row.id]))
    monkeypatch.setattr(service, "client", AsyncMock(return_value=client))
    monkeypatch.setattr(service.file_service, "read_bound_for_ingest",
                        AsyncMock(return_value=(SimpleNamespace(content_type="image/webp"), content)))
    with use_tenant_schema(state.user.tenant_schema):
        row.updated_at = utc_now() - timedelta(minutes=3)
        asyncio.run(pub.run_image_recovery())
        assert row.publish_status_code == "uncertain"
        client.documents.assert_not_awaited()

        row.updated_at = utc_now() - timedelta(minutes=3)
        client.base.return_value = {"vlm_config": {"enabled": True, "model_id": "vlm-a"}}
        asyncio.run(pub.run_image_recovery())
        if already_uploaded:
            assert row.publish_status_code == "indexing" and row.weknora_knowledge_no == record["id"]
            client.verify_file_digest.assert_awaited_once_with(record["id"], len(content), row.file_hash_snapshot)
            client.create_document.assert_not_awaited()
        else:
            assert row.publish_status_code == "queued" and row.publication_error == pub.AUTO_RETRY_QUEUED
            asyncio.run(pub.process(row.id))
            assert row.publish_status_code == "uncertain" and row.publication_error == pub.AUTO_RETRY_UNCERTAIN
            row.updated_at = utc_now() - timedelta(minutes=3)
            asyncio.run(pub.run_image_recovery())
            client.documents.assert_awaited_once()
            client.create_document.assert_awaited_once()
    unchanged(state)


@pytest.mark.parametrize("provide_document_number", [True, False])
@pytest.mark.parametrize("remote_content", [b"approved file", b"other content"])
def test_file_publication_reconciles_weknora_md5_with_archived_sha256(state, monkeypatch, remote_content, provide_document_number):
    original = b"approved file"
    row = approved(state)
    row.source_kind_key, row.file_id, row.content = "file", uuid4(), None
    row.file_hash_snapshot = hashlib.sha256(original).hexdigest()
    row.content_hash_snapshot = gov.version_hash(row)
    row.publish_status_code = "uncertain"
    record = {"id": "recovered-copy", "knowledge_base_id": "base-a", "type": "file",
              "file_name": row.document_name, "file_hash": hashlib.md5(remote_content).hexdigest(),
              "parse_status": "completed", "enable_status": "enabled"}

    def upstream(request):
        assert request.method == "GET"
        if request.url.path.endswith("/base-a/knowledge"):
            candidate = {**record, "file_hash": hashlib.md5(original).hexdigest()}
            return httpx.Response(200, json={"data": [candidate]})
        if request.url.path.endswith("/recovered-copy/download"):
            return httpx.Response(200, content=remote_content)
        assert request.url.path.endswith("/recovered-copy")
        return httpx.Response(200, json={"data": record})

    async def client(*_): return engine(upstream)
    async def archive_file(*_, **__): return None, original
    monkeypatch.setattr(service, "client", client)
    monkeypatch.setattr(service.file_service, "read_bound_for_ingest", archive_file)
    payload = PublicationReconcile(content_hash_snapshot=row.content_hash_snapshot,
                                   weknora_knowledge_no=record["id"] if provide_document_number else None)
    if remote_content != original:
        with pytest.raises(AppException, match="引擎原件与审核原件不一致"):
            asyncio.run(pub.reconcile(row.id, payload, state.user))
        assert row.publish_status_code == "uncertain"
        return
    assert asyncio.run(pub.reconcile(row.id, payload, state.user))["publish_status_code"] == "indexing"
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(pub.process(row.id))
    assert row.status_code == "published" and state.document.weknora_knowledge_no == record["id"]


@pytest.mark.parametrize("outcome", ["completed", "pending", "failed", "timeout_applied", "timeout_unchanged", "wrong_content", "changed_connection"])
def test_manual_publication_updates_same_id_and_recovers_without_creating_copy(state, monkeypatch, outcome):
    remote = manual_source(state)
    row = approved(state)
    writes = []

    def upstream(request):
        if request.method == "PUT":
            assert request.url.path == "/api/v1/knowledge/manual/old-copy"
            assert row.weknora_knowledge_no == "old-copy" and row.publish_status_code == "creating"
            assert not state.document.is_model_safe and state.events[-1] == "commit"
            body = json.loads(request.content)
            assert body == {"title": row.document_name, "content": row.content, "status": "publish"}
            writes.append(request.method)
            if outcome == "timeout_unchanged":
                raise httpx.ReadTimeout("simulated timeout")
            remote.update(title=body["title"], metadata={"content": body["content"]},
                          parse_status="pending", enable_status="disabled", updated_at="v2")
            if outcome == "timeout_applied":
                raise httpx.ReadTimeout("simulated timeout")
        else:
            assert request.method == "GET"  # 修订不能退回 POST 新建文档。
        return httpx.Response(200, json={"success": True, "data": remote})

    async def client(*_args): return engine(upstream)
    monkeypatch.setattr(service, "client", client)
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(pub.process(row.id))
        assert writes == ["PUT"] and row.weknora_knowledge_no == "old-copy"
        assert not state.document.is_model_safe and state.old.status_code == "published"
        assert state.document.source_hash_snapshot == state.source_snapshot
        with pytest.raises(AppException):
            asyncio.run(gov.withdraw_approval(row.id, VersionWithdrawal(
                content_hash_snapshot=row.content_hash_snapshot, reason="不能在原文更新途中撤销"), state.user))
        if outcome.startswith("timeout"):
            assert row.publish_status_code == "uncertain"
            asyncio.run(pub.process(row.id))
            assert writes == ["PUT"]
            with pytest.raises(AppException):
                asyncio.run(pub.reconcile(row.id, PublicationReconcile(
                    content_hash_snapshot=row.content_hash_snapshot, weknora_knowledge_no="other-copy"), state.user))
            remote["knowledge_base_id"] = "foreign-base"
            with pytest.raises(AppException):
                asyncio.run(pub.reconcile(row.id, PublicationReconcile(
                    content_hash_snapshot=row.content_hash_snapshot, weknora_knowledge_no="old-copy"), state.user))
            remote["knowledge_base_id"] = "base-a"
            asyncio.run(pub.reconcile(row.id, PublicationReconcile(
                content_hash_snapshot=row.content_hash_snapshot, weknora_knowledge_no="old-copy"), state.user))
            if outcome == "timeout_unchanged":
                assert row.publish_status_code == "failed"
                outcome = "completed"
                asyncio.run(gov.request_publish(row.id, VersionAction(content_hash_snapshot=row.content_hash_snapshot), state.user))
                asyncio.run(pub.process(row.id))
                assert writes == ["PUT", "PUT"]
            else:
                assert row.publish_status_code == "indexing" and writes == ["PUT"]
        if outcome == "pending":
            asyncio.run(pub.process(row.id))
            assert row.publish_status_code == "indexing" and not state.document.is_model_safe
            return
        remote.update(parse_status="completed", enable_status="enabled", updated_at="v3")
        if outcome == "failed":
            remote["parse_status"] = "failed"
            asyncio.run(pub.process(row.id))
            assert row.publish_status_code == "failed" and not state.document.is_model_safe
            asyncio.run(gov.request_publish(row.id, VersionAction(content_hash_snapshot=row.content_hash_snapshot), state.user))
            asyncio.run(pub.process(row.id))
            assert writes == ["PUT", "PUT"]
            remote.update(parse_status="completed", enable_status="enabled", updated_at="v4")
        elif outcome == "wrong_content":
            remote["metadata"] = {"content": "未审核的外部修改"}
        elif outcome == "changed_connection":
            state.connection.updated_at += timedelta(seconds=1)
        asyncio.run(pub.process(row.id))
    if outcome in {"wrong_content", "changed_connection"}:
        assert row.publish_status_code == "failed" and not state.document.is_model_safe
        assert state.old.status_code == "published"
    else:
        assert row.status_code == "published" and row.publish_status_code == "complete"
        assert state.document.weknora_knowledge_no == "old-copy" and state.document.is_model_safe
        assert state.document.source_hash_snapshot == pub.source_snapshot(remote)
        assert state.old.status_code == "superseded" and state.old.content == "# 现行正文"


@pytest.mark.parametrize("change", [{"knowledge_base_id": "foreign-base"}, {"updated_at": "external-change"}])
def test_manual_publication_rejects_changed_source_before_put(state, monkeypatch, change):
    remote = manual_source(state)
    row = approved(state)
    remote.update(change)

    def upstream(request):
        assert request.method == "GET"
        return httpx.Response(200, json={"data": remote})

    async def client(*_args): return engine(upstream)
    monkeypatch.setattr(service, "client", client)
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(pub.process(row.id))
    assert row.publish_status_code == "failed" and row.weknora_knowledge_no is None
    unchanged(state)


def test_withdraw_approval_preserves_review_evidence_and_stops_job(state):
    row = approved(state)
    reviewer, instance = row.reviewed_by, row.wf_instance_id
    asyncio.run(gov.withdraw_approval(row.id, VersionWithdrawal(content_hash_snapshot=row.content_hash_snapshot, reason="待补充制度条款"), state.user))
    assert row.reviewed_by == reviewer and row.wf_instance_id == instance
    assert row.withdrawn_by == state.user.user_id and row.status_code == "rejected"
    asyncio.run(pub.process(row.id))
    unchanged(state)


def test_status_projection_does_not_expose_draft_or_reviewer_text(state):
    row = draft(state)
    response = {"document_id": str(state.document.id), "content": "不应进入模型", "versions": [{
        "version_id": str(row.id), "version_no": row.version_no, "status_code": row.status_code,
        "publish_status_code": row.publish_status_code, "content_hash_snapshot": row.content_hash_snapshot,
        "content": row.content, "review_comment": "私人审核意见",
    }]}
    projected = project_version_status({}, response)
    assert "content" not in projected and "content" not in projected["versions"][0]
    assert "review_comment" not in projected["versions"][0]


def test_retrieval_is_bound_to_published_version(state):
    sql = str(repo.readable_statement(account(service.READ)).compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert "EXISTS" in sql and "kb_document_version.status_code = 'published'" in sql
    assert "kb_document_version.weknora_knowledge_no = kb_document.weknora_knowledge_no" in sql
    assert "kb_document_version.org_id = kb_document.org_id" in sql


def test_version_migration_compiles_offline_and_has_frozen_constraints():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/plugins/knowledge/0002_knowledge_versions.py"
    spec = importlib.util.spec_from_file_location("knowledge_version_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    output = StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output})
    with Operations.context(context):
        migration.upgrade()
    sql = output.getvalue()
    assert "CREATE TABLE kb_document_version" in sql and "DROP NOT NULL" in sql
    assert "CREATE UNIQUE INDEX uk_kb_document_version_document_id_published" in sql
    assert "COMMENT ON COLUMN kb_document_version.content" in sql


def test_engine_baseline_migration_only_adds_structure_offline():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/plugins/knowledge/0004_knowledge_engine_baseline.py"
    spec = importlib.util.spec_from_file_location("knowledge_baseline_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    output = StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output})
    with Operations.context(context):
        migration.upgrade()
    sql = output.getvalue()
    assert migration.down_revision == "0003_knowledge_configuration"
    assert "ADD COLUMN is_engine_baseline BOOLEAN DEFAULT false NOT NULL" in sql
    assert "UPDATE " not in sql and "INSERT " not in sql and "t_edu" not in sql
    assert "t_edu" not in sql
    table = KbDocumentVersion.__table__
    assert all(column.comment for column in table.columns)
    assert all(len(item.name.encode()) <= 63 for item in list(table.indexes) + list(table.constraints))


def test_external_divergence_during_inplace_update_can_reconcile_and_withdraw(state, monkeypatch):
    """原地更新期间若远端正文被外部改写，核对发布结果应转为失败并允许撤销批准，避免死锁。"""
    remote = manual_source(state)
    row = approved(state)

    def upstream(request):
        if request.method == "PUT":
            # 模拟 PUT 超时且远端已被另一环境改写成第三份正文。
            remote.update(title="岗位工作.md", metadata={"content": "# 另一环境写入的 v9"}, updated_at="v9")
            raise httpx.ReadTimeout("simulated timeout")
        return httpx.Response(200, json={"success": True, "data": remote})

    async def client(*_args):
        return engine(upstream)

    monkeypatch.setattr(service, "client", client)
    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(pub.process(row.id))
        assert row.publish_status_code == "uncertain" and row.weknora_knowledge_no == "old-copy"
        # 尚未核对前仍不允许直接撤销批准。
        with pytest.raises(AppException, match="原文档更新已开始"):
            asyncio.run(gov.withdraw_approval(
                row.id, VersionWithdrawal(content_hash_snapshot=row.content_hash_snapshot, reason="先核对"), state.user,
            ))
        # 核对发现远端既非旧基线也非待发布正文：转为 failed 并标记外部变更。
        reconciled = asyncio.run(pub.reconcile(
            row.id, PublicationReconcile(content_hash_snapshot=row.content_hash_snapshot, weknora_knowledge_no="old-copy"), state.user,
        ))
        assert reconciled["publish_status_code"] == "failed"
        assert "外部变更" in (reconciled["publication_error"] or "")
        assert state.document.has_external_changes is True
        # 失败态允许人工撤销批准，同时保持暂停检索与外部变更标记以便走“核对外部修订”。
        withdrawn = asyncio.run(gov.withdraw_approval(
            row.id, VersionWithdrawal(content_hash_snapshot=row.content_hash_snapshot, reason="外部环境覆盖，改为核对外部修订"), state.user,
        ))
        assert withdrawn["status_code"] == "rejected"
        assert row.status_code == "rejected" and row.publish_status_code == "failed"
        assert state.document.is_model_safe is False and state.document.has_external_changes is True


@pytest.mark.parametrize("remote_state", ["diverged", "deleted"])
def test_manager_can_force_overwrite_remote_even_from_uncertain_or_diverged_state(state, monkeypatch, remote_state):
    """具备库管理权限的人工操作允许强制覆盖远端（含外部改写或远端缺失）；非管理员与模型被拒。"""
    remote = manual_source(state)
    row = approved(state)
    writes = []

    def upstream(request):
        if request.method == "GET":
            if request.url.path == "/api/v1/knowledge-bases/base-a":
                return httpx.Response(200, json={"success": True, "data": {"id": "base-a", "name": "知识库"}})
            if remote_state == "deleted" and not writes:
                return httpx.Response(404, json={"message": "not found"})
            return httpx.Response(200, json={"success": True, "data": remote})
        if request.method == "PUT":
            body = json.loads(request.content)
            writes.append(("PUT", body["content"]))
            remote.update(title=body["title"], metadata={"content": body["content"]},
                          parse_status="completed", enable_status="enabled", updated_at="v-overwritten")
            return httpx.Response(200, json={"success": True, "data": remote})
        if request.method == "POST":
            body = json.loads(request.content)
            writes.append(("POST", body["content"]))
            remote.update(id="recreated-copy", title=body["title"], metadata={"content": body["content"]},
                          parse_status="completed", enable_status="enabled", updated_at="v-recreated")
            return httpx.Response(200, json={"success": True, "data": {"id": "recreated-copy"}})
        raise AssertionError(request.method)

    async def client(*_args):
        return engine(upstream)

    monkeypatch.setattr(service, "client", client)
    # 模拟远端被外部改写且此前发布已进入 uncertain。
    remote.update(metadata={"content": "# 外部修改的远端正文"}, updated_at="external-v9")
    row.publish_status_code = "uncertain"
    row.weknora_knowledge_no = "old-copy"
    state.document.has_external_changes = True

    from app.modules.knowledge.schemas import VersionPublish
    # 非库管理人员不能启用强制覆盖远端。
    contributor = account(service.READ, service.CONTRIBUTE, org_id=state.base.org_id, user_id=state.user.user_id)
    with pytest.raises(AppException) as denied:
        asyncio.run(gov.request_publish(
            row.id, VersionPublish(content_hash_snapshot=row.content_hash_snapshot, force_overwrite_remote=True), contributor,
        ))
    assert denied.value.status_code == 403

    # 库管理员允许直接从 uncertain 发起强制覆盖远端发布。
    queued = asyncio.run(gov.request_publish(
        row.id, VersionPublish(content_hash_snapshot=row.content_hash_snapshot, force_overwrite_remote=True), state.user,
    ))
    assert queued["publish_status_code"] == "queued"
    assert row.flex_form.get("force_overwrite_remote") is True

    with use_tenant_schema(state.user.tenant_schema):
        asyncio.run(pub.process(row.id))
        assert row.publish_status_code == "indexing"
        asyncio.run(pub.process(row.id))
    assert row.status_code == "published" and row.publish_status_code == "complete"
    assert state.document.is_active is True and state.document.is_model_safe is True
    assert state.document.has_external_changes is False
    assert writes == [("POST" if remote_state == "deleted" else "PUT", "# 新正文")]
