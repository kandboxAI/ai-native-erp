"""长图纸预检、分页和模型降级，只使用本地生成的样件与模拟接口。"""
import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from pydantic import SecretStr

from app.core.exceptions import AppException
from app.modules.mes.cnc import ai, analysis, ocr, worker
from app.modules.mes.cnc.pdf_groups import process_pdf
from app.modules.mes.cnc.schemas import AIFact


def test_group_extract_and_batch_long_pdf(tmp_path):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    source = tmp_path / "all.pdf"
    doc = canvas.Canvas(str(source), pagesize=(300, 200))
    for i in range(31):
        if i == 30:
            doc.drawString(10, 170, "1 P10001_BODY 1")
        doc.drawString(10, 24, "P10001_BODY" if i < 30 else "P10002_ASM")
        doc.showPage()
    doc.save()
    content = source.read_bytes()
    index = process_pdf(content)
    assert index["total"] == 31
    assert index["groups"][0]["pages"] == list(range(1, 31))
    assert index["groups"][1] == dict(name="P10002_ASM", kind="assembly", pages=[31])
    assert process_pdf(process_pdf(content, [2, 30]))["total"] == 2
    with pytest.raises(AppException):
        process_pdf(content, [32])
    result = analysis.parse_pdf(source, tmp_path, "sample")
    pages = result["pages"]
    assert len(pages) == 31 and pages[-1]["number"] == 31
    assert pages[0]["title"] == "P10001_BODY" and pages[-1]["title"] == "P10002_ASM"
    assert AIFact(key="material", value="steel", page=31, bbox=(0, 0, 1, 1)).page == 31
    batches = ocr.document_batches([result], {"sample": {"path": str(source)}}, tmp_path)
    assert [[p["number"] for p in batch["pages"]] for batch, _, _ in batches] == [
        list(range(1, 11)), list(range(11, 21)), list(range(21, 31)), [31]]


def test_failed_model_with_pdf_only(monkeypatch, tmp_path):
    async def invoke(job, fn, *args, **kwargs):
        if fn is worker.prepare_inputs:
            raise worker.ConversionError("failed")
        assert [f["kind"] for f in json.loads(args[0].read_text("utf8"))["files"]] == ["pdf"]
        return {"documents": [{"pages": [{}]}], "geometry": None, "warnings": []}

    monkeypatch.setattr(worker, "mark", AsyncMock())
    monkeypatch.setattr(worker, "run_cancellable", invoke)
    files = [dict(kind="source", name="part.x_t")]
    with pytest.raises(worker.ConversionError):
        asyncio.run(worker.parse_inputs("id", dict(files=files), tmp_path, None))
    files.append(dict(kind="pdf", name="part.pdf"))
    parsed = asyncio.run(worker.parse_inputs("id", dict(files=files), tmp_path, None))
    assert parsed["geometry"] is None and parsed["geometry_fallback"] in parsed["warnings"]


def test_ocr_failed_batch_retries_single_pages_with_original_numbers(monkeypatch, tmp_path):
    from pypdf import PdfWriter, PdfReader
    path = tmp_path / "input.pdf"
    writer = PdfWriter()
    for i in range(2):
        writer.add_blank_page(width=100+i, height=100)
    writer.write(str(path))
    calls = []
    def submit(client, url, headers, source, *args):
        calls.append([int(page.mediabox.width) for page in PdfReader(source["path"]).pages])
        return {"jobId": str(len(calls))}
    monkeypatch.setattr(ocr, "settings", lambda: NS(paddleocr_access_token=SecretStr("offline"),
        paddleocr_base_url="https://invalid.example", paddleocr_model="offline", paddleocr_poll_timeout=30,
        ocr_resource_max_mb=20, ocr_document_max_mb=128))
    monkeypatch.setattr(ocr, "submit_document", submit)
    monkeypatch.setattr(ocr, "cloud_request", lambda *a, **k: None)
    monkeypatch.setattr(ocr, "api_data", lambda response: {"state": "failed"} if len(calls) == 1 else
                        {"state": "done", "resultUrl": {"jsonUrl": "offline"}})
    monkeypatch.setattr(ocr, "download_resource", lambda *a: b'{"result":{"layoutParsingResults":[{}]}}')
    marked = []
    def persist(item, page, output, prefix, *args):
        marked.append(prefix)
        return []
    monkeypatch.setattr(ocr, "persist_layout_page", persist)
    doc = dict(file_id="f", pages=[dict(number=1), dict(number=2)])
    result = ocr.cloud_ocr(dict(documents=[doc]), tmp_path, [dict(id="f", path=str(path))])
    assert calls == [[100, 101], [100], [101]]
    assert result["processed_pages"] == 2 and marked == ["ocr-f-p1", "ocr-f-p2"]


def test_failed_batch_retries_only_affected_pages(tmp_path, monkeypatch):
    calls = []
    def respond(*args, **kwargs):
        calls.append(kwargs["fields"]["pages"])
        if len(calls) == 1:
            raise ValueError("batch failed")
        return NS(raise_for_status=lambda: None, json=lambda: {"choices": [
            {"finish_reason": "stop", "message": {"content": "{}"}}]})
    monkeypatch.setattr(ai, "cloud_request", respond)
    monkeypatch.setattr(ai, "settings", lambda: NS(ai_base_url="https://invalid.example", ai_model="offline",
        ai_api_key=SecretStr("offline"), ai_request_timeout=10, ai_total_timeout=30,
        ai_image_max_mb=32, ai_request_max_mb=47))
    monkeypatch.setattr(ai, "build_content", lambda *a: [])
    monkeypatch.setattr(ai, "plan_operations", lambda *a, **k: dict(operations=[], process_assessments=[], warnings=[]))
    result = ai.extract_requirements({"documents": [{"pages": [{"number": i} for i in range(1, 5)]}]}, tmp_path)
    assert calls == [[1, 2, 3], [4], [1], [2], [3]]
    assert result["processed_pages"] == 4 and not result["failed_pages"]
