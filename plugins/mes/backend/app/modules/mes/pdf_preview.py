"""工单与核价共用的 PDFium 预览。字体修正仅作用于临时单页。"""
import logging
import sys
from io import BytesIO
from pathlib import Path

logger = logging.getLogger(__name__)


def _fallback_name(encoding: str) -> str | None:
    if encoding.startswith(("/GB-", "/GBK", "/GBpc", "/GBT", "/UniGB-")):
        return "/SimSun" if sys.platform == "win32" else "/NotoSansCJKsc-Regular"
    if encoding.startswith(("/B5", "/ETen", "/UniCNS-", "/HKscs-")):
        return "/MingLiU" if sys.platform == "win32" else "/NotoSansCJKtc-Regular"
    return None


def _substitutions(page):
    # CAD 导出也会把文字放在嵌套 Form 中。按对象去重，避免循环引用。
    pending = [page]
    seen = set()
    while pending:
        obj = pending.pop()
        if id(obj) in seen or "/Resources" not in obj:
            continue
        seen.add(id(obj))
        resources = obj["/Resources"]
        if "/XObject" in resources:
            for ref in resources["/XObject"].values():
                form = ref.get_object()
                if form.get("/Subtype") == "/Form":
                    pending.append(form)
        if "/Font" not in resources:
            continue
        for ref in resources["/Font"].values():
            font = ref.get_object()
            if font.get("/Subtype") != "/Type0" or not font.get("/DescendantFonts"):
                continue
            name = _fallback_name(str(font.get("/Encoding", "")))
            if not name:
                continue
            child = font["/DescendantFonts"][0].get_object()
            descriptor = child["/FontDescriptor"] if "/FontDescriptor" in child else {}
            if any(key in descriptor for key in ("/FontFile", "/FontFile2", "/FontFile3")):
                continue
            # 仅处理常见西文字体误配中文 CMap 的情形，保留已有中文字体和自定义字形映射。
            family = str(font.get("/BaseFont", "")).split("+")[-1].lstrip("/").replace(" ", "").lower()
            if family.startswith(("segoeui", "arial", "helvetica", "calibri", "timesnewroman", "cascadiamono")):
                yield font, child, descriptor, name


class PreviewRenderer:
    def __init__(self, source: bytes | Path):
        self.source = source
        self.reader = None

    def patched_page(self, index: int) -> bytes | None:
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import NameObject

        if self.reader is None:
            self.reader = PdfReader(BytesIO(self.source) if isinstance(self.source, bytes) else self.source)
        page = self.reader.pages[index]
        if not next(_substitutions(page), None):
            return None
        writer = PdfWriter()
        copy = writer.add_page(page)
        for font, child, descriptor, name in _substitutions(copy):
            font[NameObject("/BaseFont")] = child[NameObject("/BaseFont")] = NameObject(name)
            if descriptor:
                descriptor[NameObject("/FontName")] = NameObject(name)
        buffer = BytesIO()
        writer.write(buffer)
        return buffer.getvalue()

    def render(self, page, index: int, scale: float):
        import pypdfium2 as pdfium

        try:
            data = self.patched_page(index)
            if data:
                with pdfium.PdfDocument(data) as document:
                    patched = document[0]
                    try:
                        if patched.get_size() == page.get_size():
                            return patched.render(scale=scale).to_pil().copy()
                    finally:
                        patched.close()
        except Exception:
            # 部分非标准文件只有 PDFium 能打开，不能因兼容处理阻断原有预览。
            logger.warning("第 %d 页中文字体兼容处理失败，使用原页渲染", index + 1)
        return page.render(scale=scale).to_pil().copy()
