"""只读提取上传文件的文本预览，不调用外部模型、不修改原附件。"""
import io
import re
import zipfile
from xml.etree import ElementTree

MAX_TEXT = 100_000
MAX_XML_BYTES = 8 * 1024 * 1024


def extract_preview(content: bytes, extension: str) -> dict:
    extension = extension.lower()
    text = ""
    if extension in {".txt", ".csv"}:
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                text = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
    elif extension in {".docx", ".pptx", ".xlsx"}:
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if extension == ".docx":
                    names = ["word/document.xml"]
                elif extension == ".pptx":
                    names = sorted(name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name))
                else:
                    names = [name for name in archive.namelist() if name == "xl/sharedStrings.xml" or re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name)]
                if sum(archive.getinfo(name).file_size for name in names) > MAX_XML_BYTES:
                    return {"text": "", "notice": "文件内容较大，请下载原文件查看"}
                parts = []
                shared = []
                if extension == ".xlsx" and "xl/sharedStrings.xml" in names:
                    root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
                    shared = ["".join(node.itertext()) for node in root]
                    names.remove("xl/sharedStrings.xml")
                for name in names:
                    root = ElementTree.fromstring(archive.read(name))
                    if extension == ".xlsx":
                        for row in root.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"):
                            cells = []
                            for cell in row:
                                value = "".join(cell.itertext())
                                if cell.get("t") == "s" and value.isdigit():
                                    value = shared[int(value)] if int(value) < len(shared) else value
                                cells.append(value)
                            parts.append("\t".join(cells))
                    else:
                        for paragraph in root.iter():
                            if paragraph.tag.rsplit("}", 1)[-1] == "p":
                                parts.append("".join(node.text or "" for node in paragraph.iter() if node.tag.rsplit("}", 1)[-1] == "t"))
                text = "\n".join(parts)
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, ValueError):
            return {"text": "", "notice": "无法提取此文件正文，请下载原文件查看"}
    return {
        "text": text[:MAX_TEXT],
        "notice": "正文较长，预览仅显示前十万字" if len(text) > MAX_TEXT else
                  "" if text else "此格式或扫描文件无法提取正文，可预览或下载原文件；补充正文不会改写原附件",
    }
