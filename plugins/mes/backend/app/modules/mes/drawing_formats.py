"""MES 原件与可解析几何分开管理。"""
from pathlib import Path

from app.core.exceptions import AppException

from .cnc.config import settings


def drawing_limits_mb() -> dict[str, int]:
    config = settings()
    return {"pdf": config.pdf_max_mb, "model": config.model_max_mb,
            "dxf": config.dxf_max_mb, "other": config.other_max_mb}


MAX_DRAWING_BYTES = max(drawing_limits_mb().values()) * 1024**2


def upload_limit(name: str) -> int:
    ext = Path(name).suffix.lower().lstrip(".")
    category = ext if ext in {"pdf", "dxf"} else (
        "model" if ext in MODEL_EXTENSIONS - {"png", "jpg", "jpeg", "dwg", "ai", "psd"} else "other"
    )
    return drawing_limits_mb()[category] * 1024**2


MODEL_EXTENSIONS = frozenset(
    "prt sldprt dwg dxf igs iges x_t x_b xt xb step stp 3mt 3mf 3dxml sat "
    "amf ai psd cgr eprt sldftp hcg hsf ifc jpg jpeg sldlfp xaml prtdot ply png smg stl".split()
) | {"x t", "x b"}


REFERENCE_TYPES = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def quotation_kind(name):
    return "other" if Path(name).suffix.lower() in REFERENCE_TYPES else drawing_kind(name)


def quotation_role(name):
    ext = Path(name).suffix.lower()
    if ext in REFERENCE_TYPES or ext in {".ai", ".psd"}:
        return "extra"
    return "drawing" if ext in {".pdf", ".jpg", ".jpeg", ".png", ".dwg", ".dxf"} else "model"


def drawing_kind(name: str) -> str | None:
    ext = Path(name).suffix.lower().lstrip(".")
    return "pdf" if ext == "pdf" else "model" if ext in MODEL_EXTENSIONS else None


def analysis_kind(name: str) -> str:
    kind = drawing_kind(name)
    if not kind:
        raise AppException("不支持该图纸或模型格式", 422)
    if kind == "pdf":
        return kind
    ext = Path(name).suffix.lower()
    if ext in {".stp", ".step"}:
        return "step"
    if ext in {".igs", ".iges"}:
        return "iges"
    return "source"


def content_type(name: str) -> str:
    if quotation_kind(name) == "other":
        return REFERENCE_TYPES[Path(name).suffix.lower()]
    return {"pdf": "application/pdf", "step": "application/step"}.get(
        analysis_kind(name), "application/octet-stream"
    )


def validate_content(name: str, content: bytes) -> None:
    kind = "other" if quotation_kind(name) == "other" else analysis_kind(name)
    limit = upload_limit(name)
    if not content:
        raise AppException("上传文件为空", 422)
    if len(content) > limit:
        raise AppException(f"单份文件不得超过 {limit // 1024**2} MB", 422)
    if kind == "other":
        from io import BytesIO
        from zipfile import ZipFile, BadZipFile
        required = "word/document.xml" if name.lower().endswith(".docx") else "xl/workbook.xml"
        try:
            with ZipFile(BytesIO(content)) as archive:
                names = archive.namelist()
                if required not in names or "[Content_Types].xml" not in names or any(
                    path.lower().endswith("vbaproject.bin") for path in names
                ):
                    raise AppException("请上传有效的无宏 Word 或 Excel 参考文件", 422)
        except BadZipFile as exc:
            raise AppException("参考文件格式不正确", 422) from exc
    if (
        (kind == "pdf" and not content.startswith(b"%PDF-"))
        or (kind == "step" and b"ISO-10303-21" not in content[:256])
        or (kind == "iges" and content[72:73] not in {b"S", b"F"})
    ):
        raise AppException("文件内容与扩展名不符", 422)
