"""同一加工件补传与替换。临时 SQLite 执行业务事务，附件存储和在线分析隔离。"""
import asyncio
from contextlib import asynccontextmanager
from io import BytesIO
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import UploadFile
from sqlalchemy import Column, JSON, MetaData, Table, Uuid, create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.framework.db.registry import import_all_models
from app.modules.mes.cnc import service as module
from app.modules.mes.cnc.config import Settings
from app.modules.mes.cnc.models import CncAnalysisJob, CncDrawingFile, CncPart, CncQuote, CncOperation
from app.modules.mes.cnc.repository import LIST, MANAGE, ANALYZE
from app.modules.mes.quotation_models import MesQuotationCnc

import_all_models()


@pytest.fixture
def case(monkeypatch):
    engine = create_engine("sqlite://")
    models = (CncPart, CncAnalysisJob, CncDrawingFile, CncQuote, CncOperation, MesQuotationCnc)
    metadata = MetaData()
    names = {model.__tablename__ for model in models}
    external = {fk.target_fullname.rsplit(".", 1)[0] for model in models for fk in model.__table__.foreign_keys}
    for name in external - names:
        schema, _, table = name.rpartition(".")
        Table(table, metadata, Column("id", Uuid, primary_key=True), schema=schema or None)
    for model in models:
        table = model.__table__.to_metadata(metadata)
        for column in table.columns:
            column.server_default = None
            if isinstance(column.type, JSONB):
                column.type = JSON()
        for index in table.indexes:
            where = index.dialect_options["postgresql"].get("where")
            if where is not None:
                index.dialect_options["sqlite"]["where"] = where
    metadata.create_all(engine, tables=[metadata.tables[m.__tablename__] for m in models])
    user = NS(user_id=uuid4(), auth_user_id=uuid4(), org_id=uuid4(), org_ids=[], department_id=None,
              enabled_plugin_keys=["mes"], org_access_mode_code="selected", permissions=[LIST, MANAGE, ANALYZE],
              permission_scopes={key: "organization" for key in (LIST, MANAGE, ANALYZE)})
    part = CncPart(org_id=user.org_id, name="A", quantity=8, material="手工填写", version_no=2)
    old = CncDrawingFile(part_id=part.id, org_id=part.org_id, kind_code="pdf", attachment_id=uuid4())
    previous = CncAnalysisJob(part_id=part.id, org_id=part.org_id, auth_user_id=user.auth_user_id, status_code="failed")
    with Session(engine, expire_on_commit=False) as db:
        db.add_all([part, old, previous])
        db.commit()

    @asynccontextmanager
    async def sessions():
        with Session(engine, expire_on_commit=False) as db:
            yield NS(add=db.add, execute=AsyncMock(side_effect=db.execute), scalar=AsyncMock(side_effect=db.scalar),
                     delete=AsyncMock(side_effect=db.delete), flush=AsyncMock(side_effect=db.flush),
                     commit=AsyncMock(side_effect=db.commit))

    monkeypatch.setattr(module, "get_session_context", sessions)
    monkeypatch.setattr(module, "settings", lambda: Settings(ai_api_key="test", paddleocr_access_token="test"))
    pdf = NS(id=old.attachment_id, original_file_name="A.pdf", file_size=90)
    new = NS(id=uuid4(), original_file_name="A.step", file_size=100)
    files = NS(list_for_business=AsyncMock(return_value=[pdf, new]), bind=AsyncMock(),
               remove_bound_reference=AsyncMock(return_value=pdf), upload_bytes=AsyncMock(return_value={"id": str(new.id)}),
               delete_storage_object=AsyncMock(), discard=AsyncMock())
    monkeypatch.setattr(module, "files", files)

    def revise(remove=(), name="A.step", content=b"ISO-10303-21;", allowed=True):
        new.original_file_name = name
        upload = UploadFile(filename=name, file=BytesIO(content))
        return asyncio.run(module.service.revise_files(part.id, 2, [upload], list(remove), allowed, user))

    return NS(engine=engine, part=part, user=user, old=old, previous=previous,
              files=files, revise=revise, pdf=pdf)


def test_append_step_and_reject_duplicate_submission(case):
    data = case.revise()
    assert (data["id"], data["version_no"], data["quantity"]) == (str(case.part.id), 3, 8)
    assert data["specs"]["material"] == "手工填写"
    assert {row["name"] for row in data["files"]} == {"A.pdf", "A.step"}
    assert data["job"]["status_code"] == "queued"
    case.files.remove_bound_reference.assert_not_awaited()
    with pytest.raises(AppException, match="数据已更新"):
        case.revise()
    with Session(case.engine) as db:
        jobs = db.scalars(select(CncAnalysisJob)).all()
        assert len(jobs) == 2 and db.get(CncAnalysisJob, case.previous.id).status_code == "failed"
        assert next(job for job in jobs if job.status_code == "queued").is_use_ocr
        assert len(db.scalars(select(CncPart)).all()) == 1


def test_replace_pdf_preserves_quote_snapshot(case):
    with Session(case.engine) as db:
        db.get(CncPart, case.part.id).analysis = {"artifact_job": "old"}
        db.add(CncQuote(part_id=case.part.id, org_id=case.part.org_id, version_no=2, result_snapshot={"total": 100}))
        db.commit()
    data = case.revise([case.old.id], "B.pdf", b"%PDF-1.7")
    assert [row["name"] for row in data["files"]] == ["B.pdf"]
    assert not data["analysis"] and not data["quote"] and not data["specs"]["is_requirements_confirmed"]
    assert data["quote_history"][0]["result"] == {"total": 100}
    case.files.delete_storage_object.assert_awaited_once_with(case.pdf)


def test_failed_bind_rolls_back_old_file_and_job(case):
    case.files.bind.side_effect = AppException("绑定失败", 422)
    with pytest.raises(AppException, match="绑定失败"):
        case.revise([case.old.id], "B.pdf", b"%PDF-1.7")
    case.files.discard.assert_awaited_once()
    case.files.delete_storage_object.assert_not_awaited()
    with Session(case.engine) as db:
        assert db.get(CncDrawingFile, case.old.id)
        assert db.get(CncPart, case.part.id).version_no == 2
        assert len(db.scalars(select(CncAnalysisJob)).all()) == 1


@pytest.mark.parametrize("reason", ["running", "foreign", "duplicate", "cloud", "sales", "approved"])
def test_revision_guards(case, reason):
    with Session(case.engine) as db:
        if reason == "running":
            db.get(CncAnalysisJob, case.previous.id).status_code = "running"
        if reason == "sales":
            db.add(MesQuotationCnc(org_id=case.part.org_id, line_id=uuid4(), part_id=case.part.id, source_hash="abc"))
        if reason == "approved":
            db.add(CncQuote(part_id=case.part.id, org_id=case.part.org_id, version_no=2, approved_by=case.user.user_id))
        db.commit()
    with pytest.raises(AppException):
        if reason == "duplicate":
            case.revise([], "B.pdf", b"%PDF-1.7")
        else:
            case.revise([uuid4()] if reason == "foreign" else [], allowed=reason != "cloud")
    case.files.upload_bytes.assert_not_awaited()


def test_add_mesh_to_legacy_image_keeps_both(case):
    with Session(case.engine) as db:
        db.get(CncDrawingFile, case.old.id).kind_code = "source"
        db.commit()
    case.pdf.original_file_name = "A.png"
    data = case.revise(name="A.stl", content=b"solid fixture")
    assert {row["kind"] for row in data["files"]} == {"drawing", "source"}
    case.files.remove_bound_reference.assert_not_awaited()


def test_revision_multipart_contract(case, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.modules.mes.cnc.api import router

    app = FastAPI()
    route = next(r for r in router.routes if r.name == "revise_files")
    for dep in route.dependant.dependencies:
        app.dependency_overrides[dep.call] = lambda: case.user
    app.include_router(router)
    call = AsyncMock(return_value={"version_no": 3})
    monkeypatch.setattr(module.service, "revise_files", call)
    client = TestClient(app)
    result = client.post(f"/cnc/parts/{case.part.id}/files",
                         data={"version_no": "2", "remove_ids": str(case.old.id), "cloud_allowed": "true"},
                         files={"files": ("A.step", b"ISO-10303-21;")})
    assert result.status_code == 200 and result.json()["data"]["version_no"] == 3
    identifier, version, uploads, removed, allowed, user = call.await_args.args
    assert (identifier, version, removed, allowed, user) == (case.part.id, 2, [case.old.id], True, case.user)
    assert [upload.filename for upload in uploads] == ["A.step"]


def test_pdf_pages_multipart_and_selected_attachment(case, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from pypdf import PdfReader, PdfWriter
    from app.modules.mes.cnc.api import router

    app = FastAPI()
    for route in router.routes:
        if route.name in {"pdf_groups", "create"}:
            for dep in route.dependant.dependencies:
                app.dependency_overrides[dep.call] = lambda: case.user
    app.include_router(router)
    client = TestClient(app)
    writer, buffer = PdfWriter(), BytesIO()
    for width in [200, 201, 202]:
        writer.add_blank_page(width=width, height=300)
    writer.write(buffer)
    pdf = ("combined.pdf", buffer.getvalue(), "application/pdf")
    case.user.org_ids = [case.user.org_id]
    result = client.post("/cnc/pdf-groups", files={"file": pdf})
    assert result.json()["data"]["total"] == 3
    case.files.upload_bytes.assert_not_awaited()
    create = module.service.create
    call = AsyncMock(return_value={"id": "test"})
    monkeypatch.setattr(module.service, "create", call)
    result = client.post("/cnc/parts", data={"pdf_pages": ["1", "3"]}, files={"files": pdf})
    assert result.status_code == 200 and call.await_args.kwargs["pdf_pages"] == [1, 3]
    upload = UploadFile(filename=pdf[0], file=BytesIO(pdf[1]))
    asyncio.run(create([upload], "sample", 1, case.user, pdf_pages=[1, 3]))
    saved = case.files.upload_bytes.await_args.kwargs["content"]
    assert [int(page.mediabox.width) for page in PdfReader(BytesIO(saved)).pages] == [200, 202]
    case.files.bind.assert_awaited_once()


def test_no_revision_outside_analysis_scope(case):
    case.user.org_id = uuid4()
    with pytest.raises(AppException) as denied:
        case.revise()
    assert denied.value.status_code in (403, 404)
    case.files.upload_bytes.assert_not_awaited()
