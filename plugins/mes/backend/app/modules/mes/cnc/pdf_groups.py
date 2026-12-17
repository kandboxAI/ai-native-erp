"""在隔离进程中读取标题栏或导出已确认的 PDF 页，不依赖云服务。"""
import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def title(text: str) -> str:
    lines = [line.strip() for line in text.splitlines()]
    for line in lines:
        if line.lower().endswith((".slddrw", ".sldprt")):
            return line.rsplit(".", 1)[0][:180]
    for line in reversed(lines):
        if re.fullmatch(r"(?=[\w.+-]*\d{3})[\w.+-]{5,150}", line) and re.search(r"[A-Za-z_-]", line):
            return line
    for line in lines:
        match = re.match(r"^(?:图号|零件号|drawing\s*(?:no\.?|number)|part\s*no\.?)\s*[:：]?\s*([\w.-]+)$", line, re.I)
        if match:
            return match[1][:180]
    return ""


def inspect_pages(document):
    groups = {}
    for index in range(len(document)):
        page = document[index]
        try:
            width, height = page.get_size()
            text_page = page.get_textpage()
            try:
                block = text_page.get_text_bounded(0, 0, width, height * .32)
                text = text_page.get_text_bounded()
            finally:
                text_page.close()
            name = title(block)
            # 装配图的明细表也会出现子件图号，不能直接在全页搜索模型名。
            assembly = bool(re.search(r"(?:\bASS(?:Y|EMBLY)\b|_ASM\b|装配图|总装图)", name, re.I)
                            or re.search(r"Num\.\s*parte\s*Quantità|PART\s+NUMBER\s+QTY", text, re.I))
            kind = "assembly" if assembly else "part" if name else "unknown"
            if not name and re.search(r"明细表|BILL OF MATERIALS", text, re.I):
                kind = "list"
            key = (kind, name.casefold() or index)
            groups.setdefault(key, dict(name=name, kind=kind, pages=[]))["pages"].append(index + 1)
        finally:
            page.close()
    return {"total": len(document), "groups": list(groups.values())}


def process_pdf(content: bytes, pages: list[int] | None = None):
    from app.core.exceptions import AppException
    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "input.pdf").write_bytes(content)
        (root / "pages.json").write_text(json.dumps(pages), encoding="utf8")
        try:
            subprocess.run([sys.executable, "-I", str(Path(__file__).resolve())], cwd=root,
                           timeout=90, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if pages is None:
                return json.loads((root / "groups.json").read_text(encoding="utf8"))
            return (root / "selected.pdf").read_bytes()
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            raise AppException("无法读取或拆分 PDF，请检查文件、加密状态和页码", 422) from exc


if __name__ == "__main__":
    import pypdfium2 as pdfium

    selected = json.loads(Path("pages.json").read_text(encoding="utf8"))
    with pdfium.PdfDocument("input.pdf") as source:
        if not len(source):
            raise ValueError("empty")
        if selected is None:
            Path("groups.json").write_text(json.dumps(inspect_pages(source)), encoding="utf8")
        else:
            if not selected or len(set(selected)) != len(selected) or min(selected) < 1 or max(selected) > len(source):
                raise ValueError("invalid pages")
            with pdfium.PdfDocument.new() as target:
                target.import_pages(source, pages=[i - 1 for i in sorted(selected)])
                target.save("selected.pdf")
