"""工单 PDF 预览渲染：只用本地样件和模拟会话，不连接业务库或存储。"""
import asyncio
from contextlib import asynccontextmanager
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from PIL import Image

from app.core.exceptions import AppException
from app.modules.mes import drawing_service as module
from app.modules.mes.drawing_preview import inspect_pdf, render_pdf_page
from app.modules.mes.drawing_service import drawing_service
from test_web_production import actor


def sample_pdf(pages=2):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    buffer = BytesIO()
    doc = canvas.Canvas(buffer, pagesize=(300, 200))
    for index in range(pages):
        doc.drawString(20, 160, f"PAGE-{index + 1}")
        doc.showPage()
    doc.save()
    return buffer.getvalue()


def test_inspect_and_render_pdf_pages():
    content = sample_pdf()
    pages = inspect_pdf(content)
    assert [page["number"] for page in pages] == [1, 2]
    assert pages[0]["width"] == 300 and pages[0]["height"] == 200
    image = Image.open(BytesIO(render_pdf_page(content, 2)))
    assert image.format == "PNG" and image.size[0] > 0 and image.size[1] > 0


def test_preview_rejects_invalid_pdf_and_missing_page():
    with pytest.raises(AppException, match="扩展名不符"):
        inspect_pdf(b"not-a-pdf")
    with pytest.raises(AppException, match="页码超出范围"):
        render_pdf_page(sample_pdf(1), 2)


def test_chinese_fallback_and_legacy_preview(tmp_path):
    import sys
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject, create_string_object, DictionaryObject, ArrayObject
    from app.modules.mes.pdf_preview import PreviewRenderer
    from app.modules.mes.cnc.artifacts import legacy_pdf_preview
    from app.modules.mes.cnc.analysis import parse_pdf

    def dictionary(**entries):
        return DictionaryObject({NameObject("/" + key): value for key, value in entries.items()})

    writer = PdfWriter()
    page = writer.add_blank_page(300, 200)
    font = NameObject("/SegoeUI")
    child = dictionary(Type=NameObject("/Font"), Subtype=NameObject("/CIDFontType2"), BaseFont=font,
                       CIDSystemInfo=dictionary(Registry=create_string_object("Adobe"), Ordering=create_string_object("GB1")),
                       FontDescriptor=dictionary(Type=NameObject("/FontDescriptor"), FontName=font))
    page[NameObject("/Resources")] = dictionary(Font=dictionary(F1=dictionary(
        Type=NameObject("/Font"), Subtype=NameObject("/Type0"), BaseFont=font,
        Encoding=NameObject("/GBK-EUC-H"), DescendantFonts=ArrayObject([child]))))
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 15 Tf 20 140 Td <D6D0CEC4> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    identifier = str(uuid4())
    source = tmp_path / f"{identifier}.pdf"
    writer.write(source)
    original = source.read_bytes()
    patched = PreviewRenderer(source).patched_page(0)
    face = PdfReader(BytesIO(patched)).pages[0]["/Resources"]["/Font"]["/F1"]
    expected = "/SimSun" if sys.platform == "win32" else "/NotoSansCJKsc-Regular"
    assert face["/BaseFont"] == face["/DescendantFonts"][0]["/FontDescriptor"]["/FontName"] == expected
    assert PreviewRenderer(patched).patched_page(0) is None
    assert PreviewRenderer(sample_pdf()).patched_page(0) is None

    preview = render_pdf_page(original, 1)
    doc = parse_pdf(source, tmp_path, identifier)
    path = tmp_path / doc["pages"][0]["image"]
    assert path.read_bytes() == preview
    assert legacy_pdf_preview(path, [doc]) == path
    doc.pop("preview_font_version")
    path.write_bytes(b"old preview")
    cached = legacy_pdf_preview(path, [doc])
    assert cached.read_bytes() == preview
    assert path.read_bytes() == b"old preview"
    assert source.read_bytes() == original
    source.unlink()
    assert legacy_pdf_preview(path, [doc]) == cached


def fixture(monkeypatch, name="支架.pdf"):
    user = actor("mes:work_order:list")
    order = SimpleNamespace(id=uuid4())
    attachment = SimpleNamespace(id=uuid4(), original_file_name=name)
    content = sample_pdf(1)

    @asynccontextmanager
    async def sessions():
        yield object()

    async def get(*args, **kwargs):
        return order

    async def listed(*args, **kwargs):
        return [attachment]

    async def read(*args, **kwargs):
        return attachment, content

    monkeypatch.setattr(module, "get_session_context", sessions)
    monkeypatch.setattr(module.repository, "get_work_order", get)
    monkeypatch.setattr(module.files, "list_for_business", listed)
    monkeypatch.setattr(module.files, "read_content", read)
    return user, order, attachment


def test_preview_reads_authorized_pdf_without_writing(monkeypatch):
    user, order, attachment = fixture(monkeypatch)
    result = asyncio.run(drawing_service.preview(order.id, attachment.id, user))
    assert result["pages"][0]["number"] == 1
    image = asyncio.run(drawing_service.preview_page(order.id, attachment.id, 1, user))
    assert image.startswith(b"\x89PNG")


def test_preview_rejects_non_pdf_and_foreign_attachment(monkeypatch):
    user, order, attachment = fixture(monkeypatch, "支架.step")
    with pytest.raises(AppException, match="仅 PDF"):
        asyncio.run(drawing_service.preview(order.id, attachment.id, user))

    user, order, attachment = fixture(monkeypatch)

    async def listed(*args, **kwargs):
        return []

    monkeypatch.setattr(module.files, "list_for_business", listed)
    with pytest.raises(AppException, match="图纸不存在"):
        asyncio.run(drawing_service.preview(order.id, attachment.id, user))
