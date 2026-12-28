"""验证共享协作交付文件的同名预检与新版本覆盖上传逻辑，不连接业务库。"""

import asyncio
import base64
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import AppException
from app.modules.knowledge import api as knowledge_api
from app.modules.knowledge import governance


def _session_ctx(session=None):
    @asynccontextmanager
    async def _ctx():
        yield session or SimpleNamespace()

    return _ctx


def test_shared_files_only_download_current_published_attachment(monkeypatch):
    user, base_id = object(), uuid4()
    doc = SimpleNamespace(id=uuid4(), org_id=uuid4(), document_name="方案.pdf", has_external_changes=False,
                          weknora_knowledge_no="wk", source_hash_snapshot="a" * 64)
    version = SimpleNamespace(id=uuid4(), org_id=doc.org_id, weknora_knowledge_no="wk", file_id=uuid4(),
                              source_kind_key="file", is_business_generated=False, version_no=2,
                              file_hash_snapshot="b" * 64)
    monkeypatch.setattr(governance, "get_session_context", _session_ctx())
    page = AsyncMock(return_value=[(doc, None, None)])
    monkeypatch.setattr(governance.repo, "collaboration_file_page", page)
    monkeypatch.setattr(governance.repo, "published_contents", AsyncMock(return_value={doc.id: version}))
    read = AsyncMock(return_value=(None, b"pdf"))
    monkeypatch.setattr(governance.access.file_service, "read_bound_for_ingest", read)
    listing = asyncio.run(governance.collaboration_files(base_id, None, 1, user))
    assert listing["items"][0]["version"] == 2 and "content" not in listing["items"][0]
    read.assert_not_awaited()
    result = asyncio.run(governance.collaboration_files(base_id, doc.id, 1, user))
    assert page.await_args.args[1:4] == (user, base_id, doc.id)
    assert base64.b64decode(result["content"]) == b"pdf"
    assert read.await_args.kwargs["business_id"] == version.id
    doc.has_external_changes = True
    with pytest.raises(AppException):
        asyncio.run(governance.collaboration_files(base_id, doc.id, 1, user))
    read.assert_awaited_once()


def test_shared_file_cursor_covers_filtered_pages(monkeypatch):
    user, base_id = object(), uuid4()
    monkeypatch.setattr(governance, "get_session_context", _session_ctx())
    docs = [(SimpleNamespace(id=uuid4(), has_external_changes=True), None, None) for _ in range(201)]
    page = AsyncMock(side_effect=[docs, docs[-1:], []])
    monkeypatch.setattr(governance.repo, "collaboration_file_page", page)
    monkeypatch.setattr(governance.repo, "published_contents", AsyncMock(return_value={}))
    first = asyncio.run(governance.collaboration_files(base_id, None, 1, user))
    assert not first["items"] and first["more"] and first["after_id"] == str(docs[199][0].id)
    payload = knowledge_api.CollaborationFiles(session_id=uuid4(), after_id=first["after_id"], until=first["cursor"])
    last = asyncio.run(governance.collaboration_files(
        base_id, None, 2, user, until=payload.until, after_id=payload.after_id,
    ))
    assert last["cursor"] == first["cursor"] and not last["more"]
    assert page.await_args.kwargs["after_id"] == docs[199][0].id
    asyncio.run(governance.collaboration_files(base_id, None, 1, user, since=payload.until))
    assert page.await_args.kwargs["since"] == payload.until


def test_shared_files_prefer_url_returns_signed_link_without_reading_bytes(monkeypatch):
    user, base_id = object(), uuid4()
    doc = SimpleNamespace(id=uuid4(), org_id=uuid4(), document_name="图片.png", has_external_changes=False,
                          weknora_knowledge_no="wk", source_hash_snapshot="a" * 64)
    version = SimpleNamespace(id=uuid4(), org_id=doc.org_id, weknora_knowledge_no="wk", file_id=uuid4(),
                              source_kind_key="file", is_business_generated=False, version_no=3,
                              file_hash_snapshot="b" * 64)
    monkeypatch.setattr(governance, "get_session_context", _session_ctx())
    monkeypatch.setattr(governance.repo, "collaboration_file_page", AsyncMock(return_value=[(doc, None, None)]))
    monkeypatch.setattr(governance.repo, "published_contents", AsyncMock(return_value={doc.id: version}))
    read = AsyncMock()
    monkeypatch.setattr(governance.access.file_service, "read_bound_for_ingest", read)
    signed_row = SimpleNamespace(file_size=1234)
    bound_url = AsyncMock(return_value=(signed_row, "https://oss.example.com/raw.png?sig=1"))
    monkeypatch.setattr(governance.access.file_service, "bound_download_url", bound_url)

    default_payload = knowledge_api.CollaborationFiles(session_id=uuid4(), document_id=doc.id)
    assert default_payload.prefer_url is False
    url_payload = knowledge_api.CollaborationFiles(session_id=uuid4(), document_id=doc.id, prefer_url=True)
    assert url_payload.prefer_url is True

    result = asyncio.run(governance.collaboration_files(base_id, doc.id, 1, user, prefer_url=True))
    assert result["download_url"] == "https://oss.example.com/raw.png?sig=1"
    assert result["file_size"] == 1234
    assert "content" not in result
    read.assert_not_awaited()
    bound_url.assert_awaited_once_with(
        bound_url.await_args.args[0], version.file_id, org_id=doc.org_id,
        scene_code=governance.access.UPLOAD_SCENE, business_type_code=governance.BUSINESS_TYPE,
        business_id=version.id,
    )

    signed_row.file_size = 20 * 1024 * 1024 + 1
    with pytest.raises(AppException) as exc:
        asyncio.run(governance.collaboration_files(base_id, doc.id, 1, user, prefer_url=True))
    assert exc.value.status_code == 413


def test_match_documents_classifies_revisable_conflict_and_hidden(monkeypatch):
    org_id = uuid4()
    base_id = uuid4()
    folder_id = uuid4()
    user_id = uuid4()
    other_user_id = uuid4()
    user = SimpleNamespace(
        user_id=user_id,
        org_id=org_id,
        enabled_plugin_keys={"knowledge"},
        permissions={"knowledge:contribute"},
    )
    base = SimpleNamespace(id=base_id, org_id=org_id, is_active=True, knowledge_base_name="运营共享库")
    doc_revisable = SimpleNamespace(
        id=uuid4(), document_name="方案.docx", folder_id=folder_id,
        source_hash_snapshot="a" * 64, weknora_knowledge_no="wk-1", is_managed_markdown=False, owner_key=None,
    )
    doc_conflict = SimpleNamespace(
        id=uuid4(), document_name="总结.pptx", folder_id=None,
        source_hash_snapshot="b" * 64, weknora_knowledge_no="wk-2", is_managed_markdown=False, owner_key=None,
    )
    doc_hidden = SimpleNamespace(
        id=uuid4(), document_name="方案.docx", folder_id=None,
        source_hash_snapshot="c" * 64, weknora_knowledge_no="wk-3", is_managed_markdown=False, owner_key=None,
    )
    latest_map = {
        doc_revisable.id: SimpleNamespace(
            version_no=2, source_kind_key="file", status_code="published", publish_status_code="complete",
            created_by=other_user_id, is_business_generated=False, content_hash_snapshot="d" * 64,
        ),
        doc_conflict.id: SimpleNamespace(
            version_no=1, source_kind_key="file", status_code="review",
            created_by=other_user_id, is_business_generated=False, content_hash_snapshot="e" * 64,
        ),
        doc_hidden.id: SimpleNamespace(
            version_no=1, source_kind_key="file", status_code="published",
            created_by=other_user_id, is_business_generated=False, content_hash_snapshot="f" * 64,
        ),
    }

    monkeypatch.setattr(governance, "get_session_context", _session_ctx())
    monkeypatch.setattr(governance.repo, "require_version_schema", AsyncMock())
    monkeypatch.setattr(governance.access, "get", AsyncMock(return_value=base))
    monkeypatch.setattr(
        governance.repo, "matching_documents_by_names",
        AsyncMock(return_value=[doc_revisable, doc_conflict, doc_hidden]),
    )
    monkeypatch.setattr(governance.repo, "latest_versions_for_documents", AsyncMock(return_value=latest_map))
    monkeypatch.setattr(
        governance.repo, "document_folders",
        AsyncMock(return_value=[SimpleNamespace(id=folder_id, parent_id=None, folder_name="2026项目资料")]),
    )
    monkeypatch.setattr(
        governance.repo, "human_can_read",
        AsyncMock(side_effect=lambda _s, doc_id, _u: doc_id != doc_hidden.id),
    )

    result = asyncio.run(governance.match_documents(base_id, ["方案.docx", "总结.pptx", "新建.xlsx"], user))

    assert result["base_id"] == str(base_id)
    assert result["knowledge_base_name"] == "运营共享库"
    by_name = {item["file_name"]: item["matches"] for item in result["items"]}

    assert len(by_name["方案.docx"]) == 1
    assert by_name["方案.docx"][0]["document_id"] == str(doc_revisable.id)
    assert by_name["方案.docx"][0]["folder_id"] == str(folder_id)
    assert by_name["方案.docx"][0]["folder_path"] == "2026项目资料"
    assert by_name["方案.docx"][0]["current_version_no"] == 2
    assert by_name["方案.docx"][0]["can_revise"] is True
    assert by_name["方案.docx"][0]["base_source_hash_snapshot"] == "a" * 64

    assert len(by_name["总结.pptx"]) == 1
    assert by_name["总结.pptx"][0]["can_revise"] is False
    assert "其他人员" in by_name["总结.pptx"][0]["conflict_reason"]
    assert "审核" in by_name["总结.pptx"][0]["conflict_reason"]

    assert by_name["新建.xlsx"] == []


def test_match_documents_distinguishes_publishing_failed_draft_and_review(monkeypatch):
    org_id = uuid4()
    base_id = uuid4()
    user_id = uuid4()
    user = SimpleNamespace(
        user_id=user_id,
        org_id=org_id,
        enabled_plugin_keys={"knowledge"},
        permissions={"knowledge:contribute"},
    )
    base = SimpleNamespace(id=base_id, org_id=org_id, is_active=True, knowledge_base_name="项目·迁移验证")
    docs = [
        SimpleNamespace(
            id=uuid4(), document_name="发布中.docx", folder_id=None,
            source_hash_snapshot="a" * 64, weknora_knowledge_no="wk-1", is_managed_markdown=False, owner_key=None,
        ),
        SimpleNamespace(
            id=uuid4(), document_name="发布失败.docx", folder_id=None,
            source_hash_snapshot="b" * 64, weknora_knowledge_no="wk-2", is_managed_markdown=False, owner_key=None,
        ),
        SimpleNamespace(
            id=uuid4(), document_name="草稿.docx", folder_id=None,
            source_hash_snapshot="c" * 64, weknora_knowledge_no="wk-3", is_managed_markdown=False, owner_key=None,
        ),
        SimpleNamespace(
            id=uuid4(), document_name="审核中.docx", folder_id=None,
            source_hash_snapshot="d" * 64, weknora_knowledge_no="wk-4", is_managed_markdown=False, owner_key=None,
        ),
    ]
    latest_map = {
        docs[0].id: SimpleNamespace(
            version_no=3, source_kind_key="file", status_code="approved", publish_status_code="indexing",
            created_by=user_id, is_business_generated=False, content_hash_snapshot="1" * 64,
        ),
        docs[1].id: SimpleNamespace(
            version_no=2, source_kind_key="file", status_code="approved", publish_status_code="failed",
            created_by=user_id, is_business_generated=False, content_hash_snapshot="2" * 64,
        ),
        docs[2].id: SimpleNamespace(
            version_no=1, source_kind_key="file", status_code="draft", publish_status_code="idle",
            created_by=user_id, is_business_generated=False, content_hash_snapshot="3" * 64,
        ),
        docs[3].id: SimpleNamespace(
            version_no=2, source_kind_key="file", status_code="review", publish_status_code="idle",
            created_by=user_id, is_business_generated=False, content_hash_snapshot="4" * 64,
        ),
    }

    monkeypatch.setattr(governance, "get_session_context", _session_ctx())
    monkeypatch.setattr(governance.repo, "require_version_schema", AsyncMock())
    monkeypatch.setattr(governance.access, "get", AsyncMock(return_value=base))
    monkeypatch.setattr(governance.repo, "matching_documents_by_names", AsyncMock(return_value=docs))
    monkeypatch.setattr(governance.repo, "latest_versions_for_documents", AsyncMock(return_value=latest_map))
    monkeypatch.setattr(governance.repo, "document_folders", AsyncMock(return_value=[]))
    monkeypatch.setattr(governance.repo, "human_can_read", AsyncMock(return_value=True))

    result = asyncio.run(governance.match_documents(
        base_id, ["发布中.docx", "发布失败.docx", "草稿.docx", "审核中.docx"], user,
    ))
    reasons = {item["file_name"]: item["matches"][0]["conflict_reason"] for item in result["items"]}

    assert "自动发布中" in reasons["发布中.docx"]
    assert "审核" not in reasons["发布中.docx"]
    assert "发布失败或待核对" in reasons["发布失败.docx"]
    assert "草稿" in reasons["草稿.docx"]
    assert "审核中" in reasons["审核中.docx"]


def test_material_revise_supports_personal_library_file_id(monkeypatch):
    base_id = uuid4()
    document_id = uuid4()
    file_id = uuid4()
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), permissions={"knowledge:contribute"})
    copied = SimpleNamespace(
        file_name="作业指导书计划.docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        content_base64=base64.b64encode(b"docx").decode("ascii"),
    )
    copy_mock = AsyncMock(return_value=copied)
    revise_mock = AsyncMock(return_value={"id": str(document_id), "version_status_code": "approved"})
    monkeypatch.setattr(knowledge_api.personal, "copy_for_contribution", copy_mock)
    monkeypatch.setattr(knowledge_api.governance, "upload_document_revision", revise_mock)

    payload = knowledge_api.PersonalRevisionContribution(
        base_id=base_id,
        document_id=document_id,
        base_source_hash_snapshot="a" * 64,
        file_id=file_id,
    )
    response = asyncio.run(knowledge_api.material_revise(payload, user))

    assert response["code"] == 0
    copy_mock.assert_awaited_once_with(user, file_id)
    revise_mock.assert_awaited_once()
    assert revise_mock.call_args.args[0] == base_id
    assert revise_mock.call_args.args[1] == document_id
    assert revise_mock.call_args.args[2].file_name == "作业指导书计划.docx"


def test_material_shared_exposes_updater_and_deletion_flags(monkeypatch):
    base_id = uuid4()
    doc_id = uuid4()
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), permissions={"knowledge:read", "knowledge:contribute"})
    monkeypatch.setattr(knowledge_api.folders, "list_folders", AsyncMock(return_value=[]))
    monkeypatch.setattr(
        knowledge_api.service,
        "document_page",
        AsyncMock(return_value={
            "items": [{
                "id": str(doc_id),
                "document_name": "作业指导书计划.docx",
                "updated_at": "2026-12-04T06:16:00Z",
                "document_type": "file",
                "can_edit": False,
                "can_replace": True,
                "replace_unavailable_reason": "",
                "base_source_hash_snapshot": "a" * 64,
                "version_status_code": "published",
                "publish_status_code": "complete",
                "latest_version_no": 3,
                "published_version_no": 2,
                "is_active": True,
                "has_external_changes": False,
                "updated_by_name": "李倩",
                "updated_by_avatar_url": "https://cdn.example.com/liqian.png",
                "can_delete": True,
                "delete_unavailable_reason": "",
            }],
            "total": 1,
        }),
    )

    payload = knowledge_api.SharedLibraryBrowse(base_id=base_id, page=1)
    response = asyncio.run(knowledge_api.material_shared(payload, user))

    assert response["code"] == 0
    item = response["data"]["documents"]["items"][0]
    assert item["latest_version_no"] == 3
    assert item["is_active"] is True
    assert item["has_external_changes"] is False
    assert item["updated_by_name"] == "李倩"
    assert item["updated_by_avatar_url"] == "https://cdn.example.com/liqian.png"
    assert item["can_delete"] is True
    assert item["delete_unavailable_reason"] == ""
    assert item["can_replace"] is True
    assert item["replace_unavailable_reason"] == ""
    assert item["base_source_hash_snapshot"] == "a" * 64


def test_material_delete_shared_removes_document(monkeypatch):
    doc_id = uuid4()
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), permissions={"knowledge:contribute"})
    remove_mock = AsyncMock()
    monkeypatch.setattr(knowledge_api.service, "remove", remove_mock)

    payload = knowledge_api.SharedEditorRequest(document_id=doc_id)
    response = asyncio.run(knowledge_api.material_delete_shared(payload, user))

    assert response["code"] == 0
    assert response["data"] == {"id": str(doc_id), "deleted": True}
    remove_mock.assert_awaited_once_with(doc_id, user, knowledge_api.KbDocument, knowledge_api.service.AUTHORIZATION)


def test_material_shared_image_link_returns_signed_url(monkeypatch):
    doc_id = uuid4()
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), permissions={"knowledge:read"})
    link_mock = AsyncMock(return_value={"id": str(uuid4()), "document_id": str(doc_id), "url": "https://cdn.example.com/a.jpg"})
    monkeypatch.setattr(knowledge_api.governance, "published_image_link", link_mock)

    payload = knowledge_api.SharedEditorRequest(document_id=doc_id)
    response = asyncio.run(knowledge_api.material_shared_image_link(payload, user))

    assert response["code"] == 0
    assert response["data"]["url"] == "https://cdn.example.com/a.jpg"
    link_mock.assert_awaited_once_with(doc_id, user)


def test_material_shared_document_link_returns_signed_url(monkeypatch):
    doc_id = uuid4()
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), permissions={"knowledge:read"})
    link_mock = AsyncMock(return_value={
        "id": str(uuid4()), "document_id": str(doc_id), "file_name": "作业指导书计划.docx", "file_size": 1024,
        "url": "https://cdn.example.com/plan.docx",
    })
    monkeypatch.setattr(knowledge_api.governance, "published_document_link", link_mock)

    payload = knowledge_api.SharedEditorRequest(document_id=doc_id)
    response = asyncio.run(knowledge_api.material_shared_document_link(payload, user))

    assert response["code"] == 0
    assert response["data"]["url"] == "https://cdn.example.com/plan.docx"
    link_mock.assert_awaited_once_with(doc_id, user)


def test_upload_document_revision_replaces_file_with_new_version(monkeypatch):
    org_id = uuid4()
    base_id = uuid4()
    document_id = uuid4()
    uploaded_file_id = uuid4()
    user = SimpleNamespace(
        user_id=uuid4(),
        org_id=org_id,
        enabled_plugin_keys={"knowledge"},
        permissions={"knowledge:contribute"},
    )
    base = SimpleNamespace(id=base_id, org_id=org_id, is_active=True)
    document = SimpleNamespace(
        id=document_id, knowledge_base_id=base_id, org_id=org_id, is_managed_markdown=False,
    )
    latest = SimpleNamespace(source_kind_key="file")
    upload_bytes = AsyncMock(return_value={"id": str(uploaded_file_id)})
    save_file_revision = AsyncMock(return_value={
        "version_id": "v-2", "status_code": "review", "publish_status_code": "idle",
    })

    monkeypatch.setattr(governance, "get_session_context", _session_ctx())
    monkeypatch.setattr(governance.repo, "require_version_schema", AsyncMock())
    monkeypatch.setattr(
        governance.access, "get",
        AsyncMock(side_effect=[base, document]),
    )
    monkeypatch.setattr(governance.repo, "version_history", AsyncMock(return_value=[latest]))
    monkeypatch.setattr(governance.access.file_service, "upload_bytes", upload_bytes)
    monkeypatch.setattr(governance, "save_file_revision", save_file_revision)

    payload = knowledge_api.SharedLibraryRevisionUpload(
        base_id=base_id,
        document_id=document_id,
        base_source_hash_snapshot="a" * 64,
        file_name="工作方案.docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        content_base64=base64.b64encode(b"PK-docx-content").decode("ascii"),
    )
    result = asyncio.run(governance.upload_document_revision(base_id, document_id, payload, user))

    assert result["id"] == str(document_id)
    assert result["document_name"] == "工作方案.docx"
    assert result["version_status_code"] == "review"
    upload_bytes.assert_awaited_once()
    save_file_revision.assert_awaited_once()
    call_args = save_file_revision.call_args
    assert call_args.args[0] == document_id
    assert call_args.args[1].file_id == uploaded_file_id
    assert call_args.args[1].base_source_hash_snapshot == "a" * 64
    assert call_args.kwargs["submit_on_upload"] is True


def test_upload_document_revision_rejects_cross_base_document(monkeypatch):
    org_id = uuid4()
    base_id = uuid4()
    other_base_id = uuid4()
    document_id = uuid4()
    user = SimpleNamespace(
        user_id=uuid4(),
        org_id=org_id,
        enabled_plugin_keys={"knowledge"},
        permissions={"knowledge:contribute"},
    )
    base = SimpleNamespace(id=base_id, org_id=org_id, is_active=True)
    document = SimpleNamespace(
        id=document_id, knowledge_base_id=other_base_id, org_id=org_id, is_managed_markdown=False,
    )

    monkeypatch.setattr(governance, "get_session_context", _session_ctx())
    monkeypatch.setattr(governance.repo, "require_version_schema", AsyncMock())
    monkeypatch.setattr(governance.access, "get", AsyncMock(side_effect=[base, document]))

    payload = knowledge_api.SharedLibraryRevisionUpload(
        base_id=base_id,
        document_id=document_id,
        base_source_hash_snapshot="a" * 64,
        file_name="工作方案.docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        content_base64=base64.b64encode(b"PK-docx-content").decode("ascii"),
    )
    with pytest.raises(AppException) as error:
        asyncio.run(governance.upload_document_revision(base_id, document_id, payload, user))
    assert error.value.status_code == 409


def test_upload_document_revision_updates_manual_markdown(monkeypatch):
    org_id = uuid4()
    base_id = uuid4()
    document_id = uuid4()
    version_id = str(uuid4())
    user = SimpleNamespace(
        user_id=uuid4(),
        org_id=org_id,
        enabled_plugin_keys={"knowledge"},
        permissions={"knowledge:contribute"},
    )
    base = SimpleNamespace(id=base_id, org_id=org_id, is_active=True)
    document = SimpleNamespace(
        id=document_id, knowledge_base_id=base_id, org_id=org_id, is_managed_markdown=True,
    )
    latest = SimpleNamespace(source_kind_key="manual")
    saved_version = SimpleNamespace(content_hash_snapshot="b" * 64)
    save_draft = AsyncMock(return_value={"version_id": version_id, "version_no": 3, "status_code": "draft"})
    submit_uploaded = AsyncMock(return_value={"version_id": version_id, "status_code": "approved", "publish_status_code": "queued"})

    monkeypatch.setattr(governance, "get_session_context", _session_ctx())
    monkeypatch.setattr(governance.repo, "require_version_schema", AsyncMock())
    monkeypatch.setattr(governance.access, "get", AsyncMock(side_effect=[base, document]))
    monkeypatch.setattr(governance.repo, "version_history", AsyncMock(side_effect=[[latest], [saved_version]]))
    monkeypatch.setattr(governance, "save_draft", save_draft)
    monkeypatch.setattr(governance, "submit_uploaded_file", submit_uploaded)

    payload = knowledge_api.SharedLibraryRevisionUpload(
        base_id=base_id,
        document_id=document_id,
        base_source_hash_snapshot="a" * 64,
        file_name="说明.md",
        content_type="text/markdown",
        content_base64=base64.b64encode("# 更新后的说明\n".encode("utf-8")).decode("ascii"),
    )
    result = asyncio.run(governance.upload_document_revision(base_id, document_id, payload, user))

    assert result["version_no"] == 3
    assert result["version_status_code"] == "approved"
    assert result["publish_status_code"] == "queued"
    save_draft.assert_awaited_once()
    submit_uploaded.assert_awaited_once_with(version_id, "b" * 64, user)


def test_match_documents_returns_latest_content_sha256_for_active_versions(monkeypatch):
    import hashlib

    org_id = uuid4()
    base_id = uuid4()
    user_id = uuid4()
    user = SimpleNamespace(
        user_id=user_id,
        org_id=org_id,
        enabled_plugin_keys={"knowledge"},
        permissions={"knowledge:contribute"},
    )
    base = SimpleNamespace(id=base_id, org_id=org_id, is_active=True, knowledge_base_name="资料·操作手册")
    doc_file = SimpleNamespace(
        id=uuid4(), document_name="操作指南.pptx", folder_id=None,
        source_hash_snapshot="1" * 64, weknora_knowledge_no="wk-1", is_managed_markdown=False, owner_key=None,
    )
    doc_manual = SimpleNamespace(
        id=uuid4(), document_name="说明.md", folder_id=None,
        source_hash_snapshot="2" * 64, weknora_knowledge_no="wk-2", is_managed_markdown=True, owner_key=None,
    )
    doc_rejected = SimpleNamespace(
        id=uuid4(), document_name="退回.docx", folder_id=None,
        source_hash_snapshot="", weknora_knowledge_no=None, is_managed_markdown=False, owner_key=None,
    )
    manual_text = "# 流程导览\n"
    latest_map = {
        doc_file.id: SimpleNamespace(
            version_no=1, source_kind_key="file", status_code="published", publish_status_code="complete",
            file_hash_snapshot="a" * 64, created_by=user_id, is_business_generated=False, content_hash_snapshot="c" * 64,
        ),
        doc_manual.id: SimpleNamespace(
            version_no=2, source_kind_key="manual", status_code="published", publish_status_code="complete",
            content=manual_text, created_by=user_id, is_business_generated=False, content_hash_snapshot="d" * 64,
        ),
        doc_rejected.id: SimpleNamespace(
            version_no=1, source_kind_key="file", status_code="rejected", publish_status_code="idle",
            file_hash_snapshot="e" * 64, created_by=user_id, is_business_generated=False, content_hash_snapshot="f" * 64,
        ),
    }

    monkeypatch.setattr(governance, "get_session_context", _session_ctx())
    monkeypatch.setattr(governance.repo, "require_version_schema", AsyncMock())
    monkeypatch.setattr(governance.access, "get", AsyncMock(return_value=base))
    monkeypatch.setattr(
        governance.repo, "matching_documents_by_names",
        AsyncMock(return_value=[doc_file, doc_manual, doc_rejected]),
    )
    monkeypatch.setattr(governance.repo, "latest_versions_for_documents", AsyncMock(return_value=latest_map))
    monkeypatch.setattr(governance.repo, "document_folders", AsyncMock(return_value=[]))
    monkeypatch.setattr(governance.repo, "human_can_read", AsyncMock(return_value=True))

    result = asyncio.run(governance.match_documents(base_id, ["操作指南.pptx", "说明.md", "退回.docx"], user))
    by_name = {item["file_name"]: item["matches"][0] for item in result["items"]}

    assert by_name["操作指南.pptx"]["latest_content_sha256"] == "a" * 64
    assert by_name["说明.md"]["latest_content_sha256"] == hashlib.sha256(manual_text.encode("utf-8")).hexdigest()
    assert by_name["退回.docx"]["latest_content_sha256"] is None


@pytest.mark.parametrize("readable", [True, False])
def test_save_new_document_rejects_duplicate_file_hash_in_shared_base(monkeypatch, readable):
    org_id = uuid4()
    base_id = uuid4()
    file_id = uuid4()
    user = SimpleNamespace(user_id=uuid4(), org_id=org_id, permissions={"knowledge:contribute", "knowledge:read"})
    base = SimpleNamespace(id=base_id, org_id=org_id)
    pending = SimpleNamespace(id=file_id, original_file_name="2024安全通知.docx")
    dup_doc = SimpleNamespace(id=uuid4(), document_name="2029安全通知.docx")
    dup_version = SimpleNamespace(created_by=uuid4(), status_code="published")

    monkeypatch.setattr(governance.access.file_service, "read_pending_for_ingest", AsyncMock(return_value=(pending, b"same-content")))
    monkeypatch.setattr(governance.repo, "find_active_file_by_hash", AsyncMock(return_value=(dup_doc, dup_version)))
    monkeypatch.setattr(governance.repo, "human_can_read", AsyncMock(return_value=readable))

    payload = SimpleNamespace(file_id=file_id, change_reason="")
    with pytest.raises(AppException) as error:
        asyncio.run(governance.save_new_document(SimpleNamespace(), base, payload, user, from_file=True))
    assert error.value.status_code == 409
    assert "内容完全相同" in error.value.message
    if readable:
        assert "2029安全通知.docx" in error.value.message
    else:
        assert "2029安全通知.docx" not in error.value.message


def test_save_file_revision_rejects_identical_content_for_same_document(monkeypatch):
    org_id = uuid4()
    base_id = uuid4()
    doc_id = uuid4()
    file_id = uuid4()
    user_id = uuid4()
    user = SimpleNamespace(
        user_id=user_id, org_id=org_id, enabled_plugin_keys={"knowledge"},
        permissions={"knowledge:contribute", "knowledge:read"},
    )
    document = SimpleNamespace(
        id=doc_id, org_id=org_id, knowledge_base_id=base_id, document_name="操作指南.pptx",
        source_hash_snapshot="a" * 64, owner_key=None,
    )
    latest = SimpleNamespace(
        version_no=1, status_code="published", source_kind_key="file",
        created_by=user_id, is_business_generated=False,
    )
    pending = SimpleNamespace(id=file_id, original_file_name="操作指南.pptx")

    monkeypatch.setattr(governance, "get_session_context", _session_ctx())
    monkeypatch.setattr(governance.access, "get", AsyncMock(return_value=document))
    monkeypatch.setattr(governance.repo, "version_history", AsyncMock(return_value=[latest]))
    monkeypatch.setattr(governance, "require_content_access", AsyncMock())
    monkeypatch.setattr(governance.access.file_service, "read_pending_for_ingest", AsyncMock(return_value=(pending, b"same-content")))
    monkeypatch.setattr(governance.repo, "find_active_file_by_hash", AsyncMock(return_value=(document, latest)))

    payload = governance.FileDocumentRevision(file_id=file_id, base_source_hash_snapshot="a" * 64, change_reason="更新")
    with pytest.raises(AppException) as error:
        asyncio.run(governance.save_file_revision(doc_id, payload, user))
    assert error.value.status_code == 409
    assert "与当前版本" in error.value.message


def test_publication_marks_409_duplicate_from_weknora_as_failed_with_reason(monkeypatch):
    from app.modules.knowledge import publication

    version_id = uuid4()
    doc_id = uuid4()
    base_id = uuid4()
    org_id = uuid4()
    row = SimpleNamespace(
        id=version_id, org_id=org_id, status_code="approved", publish_status_code="queued",
        publication_error=None, source_kind_key="file", file_id=uuid4(), file_hash_snapshot="0" * 64,
        is_business_generated=False, restored_from_version_id=None, weknora_knowledge_no=None, updated_at=governance.utc_now(),
    )
    document = SimpleNamespace(id=doc_id, knowledge_base_id=base_id, weknora_knowledge_no=None)
    base = SimpleNamespace(id=base_id, weknora_base_no="wk-base")
    connection = SimpleNamespace(id=uuid4())

    class FakeSession:
        def add(self, _obj):
            pass

        async def commit(self):
            pass

    @asynccontextmanager
    async def fake_ctx():
        yield FakeSession()

    content = b"dup-bytes"
    row.file_hash_snapshot = __import__("hashlib").sha256(content).hexdigest()
    engine = SimpleNamespace(
        create_document=AsyncMock(side_effect=AppException("知识库中已存在内容完全相同的文件，无需重复上传", status_code=409)),
    )
    fail_mock = AsyncMock()

    monkeypatch.setattr(publication, "get_session_context", fake_ctx)
    monkeypatch.setattr(publication.repo, "lock_publication", AsyncMock(return_value=(row, document, base, connection)))
    monkeypatch.setattr(publication, "check_job", lambda *_args: None)
    monkeypatch.setattr(publication, "require_tenant_schema", lambda: "t_edu")
    monkeypatch.setattr(publication.access, "client", AsyncMock(return_value=engine))
    monkeypatch.setattr(publication.folders, "path_for_document", AsyncMock(return_value=""))
    monkeypatch.setattr(
        publication.access.file_service, "read_bound_for_ingest",
        AsyncMock(return_value=(SimpleNamespace(content_type="application/pdf"), content)),
    )
    monkeypatch.setattr(publication, "fail", fail_mock)

    asyncio.run(publication.process(version_id))
    fail_mock.assert_awaited_once_with(version_id, "failed", "知识库中已存在内容完全相同的文件，无需重复上传")
