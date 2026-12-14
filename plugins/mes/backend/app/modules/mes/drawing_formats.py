"""MES 原件与可解析几何分开管理。"""
from pathlib import Path

from app.core.exceptions import AppException

MAX_DRAWING_BYTES = 30 * 1024**2


def upload_limit(name: str) -> int:
    return MAX_DRAWING_BYTES if Path(name).suffix.lower() == ".dxf" else 20 * 1024**2


MODEL_EXTENSIONS = frozenset(
    "prt sldprt dwg dxf igs iges x_t x_b xt xb step stp 3mt 3mf 3dxml sat "
    "amf ai psd cgr eprt sldftp hcg hsf ifc jpg jpeg sldlfp xaml prtdot ply png smg stl".split()
) | {"x t", "x b"}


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
    return {"pdf": "application/pdf", "step": "application/step"}.get(
        analysis_kind(name), "application/octet-stream"
    )


def validate_content(name: str, content: bytes) -> None:
    kind = analysis_kind(name)
    limit = upload_limit(name)
    if not content or len(content) > limit:
        raise AppException(f"单份文件不能为空，且不得超过 {limit // 1024**2} MB", 422)
    if (
        (kind == "pdf" and not content.startswith(b"%PDF-"))
        or (kind == "step" and b"ISO-10303-21" not in content[:256])
        or (kind == "iges" and content[72:73] not in {b"S", b"F"})
    ):
        raise AppException("文件内容与扩展名不符", 422)
