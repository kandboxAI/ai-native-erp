"""Verify internal/public OSS split, prefetched ingest reuse, and direct-uploaded material binding."""

import asyncio
import base64
from contextlib import asynccontextmanager
import hashlib
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import AppException
from app.framework.files import storage
from app.modules.file import service as file_service
from app.modules.file.models import STATUS_PENDING
from app.modules.knowledge import api as knowledge_api
from app.modules.knowledge import governance


def _session_ctx(session=None):
    @asynccontextmanager
    async def _ctx():
        yield session or SimpleNamespace()

    return _ctx


def _install_fake_oss2(monkeypatch):
    buckets = []

    class FakeNotFound(Exception):
        pass

    class FakeNoSuchKey(Exception):
        pass

    class FakeOssError(Exception):
        pass

    class FakeAuth:
        def __init__(self, key_id, secret):
            self.key_id = key_id
            self.secret = secret

    class FakeBody:
        def __init__(self, data: bytes):
            self._data = data
            self.closed = False

        def read(self, _n=-1):
            return self._data

        def close(self):
            self.closed = True

    class FakeBucket:
        def __init__(self, auth, endpoint, bucket_name):
            self.auth = auth
            self.endpoint = endpoint
            self.bucket_name = bucket_name
            self.calls = []
            buckets.append(self)

        def sign_url(self, method, key, expires, headers=None, params=None, slash_safe=False):
            self.calls.append(("sign_url", method, key))
            return f"{self.endpoint}/{self.bucket_name}/{key}?method={method}"

        def head_object(self, key):
            self.calls.append(("head_object", key))
            return SimpleNamespace(content_length=5, content_type="application/pdf")

        def put_object(self, key, content, headers=None):
            self.calls.append(("put_object", key, content))

        def get_object(self, key, process=None):
            self.calls.append(("get_object", key, process))
            return FakeBody(b"hello")

        def delete_object(self, key):
            self.calls.append(("delete_object", key))

    fake_oss2 = SimpleNamespace(
        Auth=FakeAuth,
        Bucket=FakeBucket,
        exceptions=SimpleNamespace(NotFound=FakeNotFound, NoSuchKey=FakeNoSuchKey, OssError=FakeOssError),
    )
    monkeypatch.setitem(sys.modules, "oss2", fake_oss2)
    return buckets


def test_oss_storage_uses_internal_endpoint_for_io_and_public_for_signing(monkeypatch):
    buckets = _install_fake_oss2(monkeypatch)
    monkeypatch.setattr(
        storage,
        "get_settings",
        lambda: SimpleNamespace(
            oss_access_key_id="ak",
            oss_access_key_secret="sk",
            oss_region="cn-beijing",
            oss_endpoint="https://oss-cn-beijing.aliyuncs.com",
            oss_internal_endpoint="https://oss-cn-beijing-internal.aliyuncs.com",
            oss_bucket_files="minierp-kunda",
        ),
    )
    backend = storage.OssStorage()
    assert len(buckets) == 2
    public_bucket, io_bucket = buckets
    assert public_bucket.endpoint == "https://oss-cn-beijing.aliyuncs.com"
    assert io_bucket.endpoint == "https://oss-cn-beijing-internal.aliyuncs.com"

    target = backend.upload_target("k.pdf", content_type="application/pdf", content_md5="md5", expires=600)
    assert target.url.startswith("https://oss-cn-beijing.aliyuncs.com/")
    url = backend.download_url("k.pdf", file_name="a.pdf", content_type="application/pdf", expires=600, image=False)
    assert url.startswith("https://oss-cn-beijing.aliyuncs.com/")
    assert len(public_bucket.calls) == 2
    assert io_bucket.calls == []

    asyncio.run(backend.put("k.pdf", b"hello", content_type="application/pdf", content_md5="md5"))
    assert asyncio.run(backend.read("k.pdf", max_bytes=1024)) == b"hello"
    info = asyncio.run(backend.stat("k.pdf", image=False))
    assert info is not None and info.size == 5
    asyncio.run(backend.delete("k.pdf"))
    assert [call[0] for call in io_bucket.calls] == ["put_object", "get_object", "head_object", "delete_object"]
    assert len(public_bucket.calls) == 2


def test_oss_storage_reuses_public_bucket_when_internal_endpoint_unset(monkeypatch):
    buckets = _install_fake_oss2(monkeypatch)
    monkeypatch.setattr(
        storage,
        "get_settings",
        lambda: SimpleNamespace(
            oss_access_key_id="ak",
            oss_access_key_secret="sk",
            oss_region="cn-beijing",
            oss_endpoint="https://oss-cn-beijing.aliyuncs.com",
            oss_internal_endpoint=None,
            oss_bucket_files="minierp-kunda",
        ),
    )
    backend = storage.OssStorage()
    assert len(buckets) == 1
    assert backend._bucket is backend._io_bucket


def test_read_pending_for_ingest_skips_storage_read_when_prefetched_matches(monkeypatch):
    content = b"pptx-in-memory-bytes"
    md5_b64 = base64.b64encode(hashlib.md5(content).digest()).decode()
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4())
    row = SimpleNamespace(
        id=uuid4(),
        status_code=STATUS_PENDING,
        uploader_user_id=user.user_id,
        org_id=user.org_id,
        scene_code="knowledge_document",
        content_type="application/pdf",
        file_size=len(content),
        content_md5=md5_b64,
        storage_backend="oss",
        storage_key="k.pdf",
        expires_at=file_service.local_now() + file_service.timedelta(hours=1),
    )
    monkeypatch.setattr(file_service.repository, "upload_for_ingest", AsyncMock(return_value=row))
    fake_storage = SimpleNamespace(read=AsyncMock(return_value=content))
    monkeypatch.setattr(file_service, "get_storage", lambda _name=None: fake_storage)

    svc = file_service.FileService()
    got_row, got_content = asyncio.run(svc.read_pending_for_ingest(
        None, row.id, user=user, org_id=user.org_id, scene_code="knowledge_document",
        prefetched_content=content,
    ))
    assert got_row is row
    assert got_content == content
    fake_storage.read.assert_not_awaited()

    with pytest.raises(AppException) as exc:
        asyncio.run(svc.read_pending_for_ingest(
            None, row.id, user=user, org_id=user.org_id, scene_code="knowledge_document",
            prefetched_content=b"tampered-content-len",
        ))
    assert exc.value.status_code == 409
    assert "原件已变化" in exc.value.message
    fake_storage.read.assert_not_awaited()


def test_material_routes_dispatch_direct_uploaded_file_bind(monkeypatch):
    user = SimpleNamespace(user_id=uuid4(), org_id=uuid4(), permissions={"knowledge:contribute"})
    base_id = uuid4()
    doc_id = uuid4()
    uploaded_id = uuid4()

    contribute_mock = AsyncMock(return_value={"id": str(doc_id)})
    upload_doc_mock = AsyncMock()
    revise_mock = AsyncMock(return_value={"id": str(doc_id)})
    upload_rev_mock = AsyncMock()

    monkeypatch.setattr(governance, "contribute_uploaded_file", contribute_mock)
    monkeypatch.setattr(governance, "upload_document", upload_doc_mock)
    monkeypatch.setattr(governance, "revise_document_from_file", revise_mock)
    monkeypatch.setattr(governance, "upload_document_revision", upload_rev_mock)

    res_c = asyncio.run(knowledge_api.material_contribute(
        knowledge_api.SharedLibraryFileBind(base_id=base_id, uploaded_file_id=uploaded_id),
        user,
    ))
    assert res_c["data"] == {"id": str(doc_id)}
    contribute_mock.assert_awaited_once_with(base_id, uploaded_id, user, folder_id=None, submit_on_upload=True)
    upload_doc_mock.assert_not_awaited()

    res_r = asyncio.run(knowledge_api.material_revise(
        knowledge_api.SharedLibraryRevisionBind(
            base_id=base_id,
            document_id=doc_id,
            base_source_hash_snapshot="a" * 64,
            uploaded_file_id=uploaded_id,
            change_reason="直传修订",
        ),
        user,
    ))
    assert res_r["data"] == {"id": str(doc_id)}
    revise_mock.assert_awaited_once_with(
        base_id,
        doc_id,
        uploaded_id,
        user,
        base_source_hash_snapshot="a" * 64,
        change_reason="直传修订",
        submit_on_upload=True,
    )
    upload_rev_mock.assert_not_awaited()


def test_revise_document_from_file_handles_file_manual_and_cross_scope(monkeypatch):
    org_id = uuid4()
    base_id = uuid4()
    other_base_id = uuid4()
    doc_id = uuid4()
    uploaded_id = uuid4()
    user = SimpleNamespace(
        user_id=uuid4(),
        org_id=org_id,
        enabled_plugin_keys={"knowledge"},
        permissions={"knowledge:contribute"},
    )
    base = SimpleNamespace(id=base_id, org_id=org_id, is_active=True)
    file_doc = SimpleNamespace(id=doc_id, knowledge_base_id=base_id, org_id=org_id, is_managed_markdown=False, document_name="old.pptx")
    pending = SimpleNamespace(original_file_name="new.pptx")

    # File document revision
    session = SimpleNamespace(get=AsyncMock(return_value=pending))
    monkeypatch.setattr(governance, "get_session_context", _session_ctx(session))
    monkeypatch.setattr(governance.repo, "require_version_schema", AsyncMock())
    monkeypatch.setattr(governance.access, "get", AsyncMock(side_effect=[base, file_doc]))
    monkeypatch.setattr(governance.repo, "version_history", AsyncMock(return_value=[SimpleNamespace(source_kind_key="file")]))
    save_rev = AsyncMock(return_value={"version_id": "v-2", "status_code": "approved", "publish_status_code": "queued"})
    monkeypatch.setattr(governance, "save_file_revision", save_rev)

    out = asyncio.run(governance.revise_document_from_file(
        base_id, doc_id, uploaded_id, user, base_source_hash_snapshot="b" * 64,
    ))
    assert out == {
        "id": str(doc_id),
        "document_name": "new.pptx",
        "latest_version_id": "v-2",
        "version_status_code": "approved",
        "publish_status_code": "queued",
        "submission_error": None,
    }
    save_rev.assert_awaited_once()
    assert save_rev.call_args.args[1].file_id == uploaded_id

    # Manual markdown revision
    manual_doc = SimpleNamespace(id=doc_id, knowledge_base_id=base_id, org_id=org_id, is_managed_markdown=True, document_name="guide.md")
    manual_pending = SimpleNamespace(original_file_name="guide.md")
    monkeypatch.setattr(governance.access, "get", AsyncMock(side_effect=[base, manual_doc]))
    monkeypatch.setattr(
        governance.repo,
        "version_history",
        AsyncMock(side_effect=[[SimpleNamespace(source_kind_key="manual")], [SimpleNamespace(content_hash_snapshot="h-1")]]),
    )
    monkeypatch.setattr(
        governance.access.file_service,
        "read_pending_for_ingest",
        AsyncMock(return_value=(manual_pending, "# Updated".encode("utf-8"))),
    )
    save_draft = AsyncMock(return_value={"version_id": "v-3", "version_no": 3, "status_code": "draft"})
    discard = AsyncMock()
    submit = AsyncMock(return_value={"status_code": "review", "publish_status_code": "idle"})
    monkeypatch.setattr(governance, "save_draft", save_draft)
    monkeypatch.setattr(governance.access.file_service, "discard", discard)
    monkeypatch.setattr(governance, "submit_uploaded_file", submit)

    manual_out = asyncio.run(governance.revise_document_from_file(
        base_id, doc_id, uploaded_id, user, base_source_hash_snapshot="c" * 64,
    ))
    assert manual_out["document_name"] == "guide.md"
    assert manual_out["version_no"] == 3
    assert manual_out["version_status_code"] == "review"
    discard.assert_awaited_once_with(uploaded_id, user)
    submit.assert_awaited_once_with("v-3", "h-1", user)

    # Cross-base mismatch rejected
    other_doc = SimpleNamespace(id=doc_id, knowledge_base_id=other_base_id, org_id=org_id, is_managed_markdown=False, document_name="x.pdf")
    monkeypatch.setattr(governance.access, "get", AsyncMock(side_effect=[base, other_doc]))
    with pytest.raises(AppException) as err:
        asyncio.run(governance.revise_document_from_file(base_id, doc_id, uploaded_id, user))
    assert err.value.status_code == 409

    # Cross-org base rejected
    other_org_base = SimpleNamespace(id=base_id, org_id=uuid4(), is_active=True)
    monkeypatch.setattr(governance.access, "get", AsyncMock(side_effect=[other_org_base]))
    with pytest.raises(AppException) as org_err:
        asyncio.run(governance.revise_document_from_file(base_id, doc_id, uploaded_id, user))
    assert org_err.value.status_code == 403
