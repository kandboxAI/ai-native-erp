import json
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def ocr_artifact_names(analysis: dict) -> set[str]:
    names = set(analysis.get("ocr", {}).get("raw_files", []))
    for document in analysis.get("documents", []):
        for page in document["pages"]:
            names.update(page[key] for key in ("ocr_markdown_file", "ocr_result_file") if page.get(key))
            names.update(asset["asset"] for asset in page.get("ocr_assets", []) if asset.get("asset"))
    return names


def artifact_path(output: Path, filename: str) -> Path:
    path = (output / filename).resolve()
    if path.parent != output.resolve() or Path(filename).name != filename:
        raise ValueError("解析产物路径无效")
    return path


def legacy_pdf_preview(path: Path, documents: list[dict]) -> Path:
    """旧核价任务只补生成整页预览缓存，不重跑识别或改写历史产物。"""
    import logging
    from tempfile import NamedTemporaryFile
    from uuid import UUID

    from ..drawing_preview import render_pdf_page
    from ..pdf_preview import PreviewRenderer

    for document in documents:
        if document.get("preview_font_version") or document.get("source_format"):
            continue
        for page in document.get("pages", []):
            if page.get("image") != path.name:
                continue
            try:
                stem = UUID(document["file_id"])
                number = int(page["number"])
                if number < 1 or path.name != f"{stem}-page-{number}.png":
                    return path
                target = artifact_path(path.parent, f"{path.stem}-cjk-v1.png")
                if target.is_file():
                    return target
                source = artifact_path(path.parent, f"{stem}.pdf")
                if not source.is_file():
                    return path
                patched = PreviewRenderer(source).patched_page(number - 1)
                if not patched:
                    return path
                data = render_pdf_page(patched, 1)
                temp = NamedTemporaryFile(dir=path.parent, delete=False)
                pending = Path(temp.name)
                try:
                    with temp:
                        temp.write(data)
                    pending.replace(target)
                finally:
                    pending.unlink(missing_ok=True)
                return target
            except Exception:
                logging.getLogger(__name__).warning("历史图纸预览更新失败，保留原预览")
                return path
    return path


def ocr_zip(analysis: dict, output: Path) -> bytes:
    buffer = BytesIO()
    pages = [
        {
            "number": page["number"],
            "file_id": document["file_id"],
            "markdown": page.get("ocr_markdown_file"),
            "layout": page.get("ocr_result_file"),
            "assets": page.get("ocr_assets", []),
        }
        for document in analysis.get("documents", [])
        for page in document["pages"]
    ]
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for filename in sorted(ocr_artifact_names(analysis)):
            path = artifact_path(output, filename)
            archive.write(path, arcname=filename)
        archive.writestr(
            "manifest.json",
            json.dumps({"ocr": analysis.get("ocr"), "pages": pages}, ensure_ascii=False, indent=2),
        )
    return buffer.getvalue()
