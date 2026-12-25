"""将工单 PDF 图纸渲染为页预览图，供管理端 DrawingView 读取。"""
from __future__ import annotations

import io
import math
from threading import Lock

from app.core.exceptions import AppException
from .pdf_preview import PreviewRenderer

MAX_RENDER_PIXELS = 1_000_000_000
_pdfium_lock = Lock()


def _open_pdf(content: bytes):
    import pypdfium2 as pdfium

    if not content.startswith(b"%PDF-"):
        raise AppException("文件内容与扩展名不符", 422)
    try:
        document = pdfium.PdfDocument(content)
    except Exception as error:
        raise AppException("PDF 无法打开，请检查文件", 422) from error
    if not len(document):
        document.close()
        raise AppException("图纸为空", 422)
    return document


def _page_scale(width: float, height: float) -> float:
    return min(3.2, 4000 / max(width, height, 1))


def inspect_pdf(content: bytes) -> list[dict]:
    with _pdfium_lock:
        return _inspect_pages(content)


def _inspect_pages(content: bytes) -> list[dict]:
    document = _open_pdf(content)
    try:
        pages = []
        pixels = 0
        for index in range(len(document)):
            page = document[index]
            try:
                width, height = page.get_size()
                scale = _page_scale(width, height)
                pixels += math.ceil(width * scale) * math.ceil(height * scale)
                if pixels > MAX_RENDER_PIXELS:
                    raise AppException("图纸渲染量过大，请按图号拆分", 422)
                pages.append({"number": index + 1, "width": float(width), "height": float(height)})
            finally:
                page.close()
        return pages
    finally:
        document.close()


def render_pdf_page(content: bytes, page_no: int) -> bytes:
    # 工单和历史核价预览都在线程池执行，避免并发调用进程内的 PDFium。
    with _pdfium_lock:
        return _render_page(content, page_no)


def _render_page(content: bytes, page_no: int) -> bytes:
    document = _open_pdf(content)
    try:
        if page_no < 1 or page_no > len(document):
            raise AppException("页码超出范围", 404)
        page = document[page_no - 1]
        try:
            width, height = page.get_size()
            image = PreviewRenderer(content).render(page, page_no - 1, _page_scale(width, height))
        finally:
            page.close()
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        image.close()
        return buffer.getvalue()
    finally:
        document.close()
