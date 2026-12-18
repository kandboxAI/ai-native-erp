"""本地 CAD 转换，原件仍以 source 绑定，转换结果仅用于当前任务。"""
import hashlib
import os
from pathlib import Path
import subprocess
from .cancellation import run_process
from ..drawing_formats import upload_limit
import sys

from app.core.exceptions import AppException


class ConversionError(RuntimeError):
    pass


def converter(config) -> Path | None:
    path = Path(config.exchanger_path or getattr(config, "opensw_python", ""))
    if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
        return None
    if os.name == "nt" and path.suffix.lower() != ".exe":
        return None
    return path


def dwg_converter(config) -> Path | None:
    default = Path(sys.prefix) / "libredwg" / ("dwg2dxf.exe" if os.name == "nt" else "dwg2dxf")
    path = Path(config.dwg2dxf_path) if config.dwg2dxf_path else default
    if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
        return None
    return path if os.name != "nt" or path.suffix.lower() == ".exe" else None


def extension(name: str) -> str:
    ext = Path(name).suffix.lower()[1:]
    return {"x t": "x_t", "x b": "x_b", "xt": "x_t", "xb": "x_b"}.get(ext, ext)


def is_native(name: str) -> bool:
    return extension(name) in {"sldprt", "prt", "x_t", "x_b"}


def input_kind(kind: str, name: str) -> str:
    if kind not in {"source", "drawing"}:
        return kind
    ext = extension(name)
    if ext in {"stl", "ply", "3mf"}:
        return "mesh"
    if ext in {"jpg", "jpeg", "png", "dxf", "dwg"}:
        return "dwg" if ext == "dwg" else "drawing"
    return "native" if is_native(name) else kind


def binding_kind(kind: str, name: str) -> str:
    # 早期图片、DXF、DWG 与原生三维件共用 source，编辑时拆开，避免唯一键冲突。
    return "drawing" if input_kind(kind, name) in {"drawing", "dwg"} else kind


def validate_pair(prepared):
    models = [(Path(name), kind) for name, kind, _ in prepared
              if binding_kind(kind, name) not in {"pdf", "drawing"}]
    if len(models) <= 1:
        return
    native = next((p for p, k in models if k == "source" and is_native(p.name)), None)
    step = next((p for p, k in models if k == "step"), None)
    if len(models) != 2 or not native or not step:
        raise AppException("请上传一份图纸和一份模型，原生 CAD 可加传配套 STEP", 422)
    stem = step.stem.casefold()
    if native.stem.casefold() not in {stem, stem + "_stp", stem + "_step"}:
        raise AppException("配套 STEP 须与原生零件同名，原件名可带 _stp 或 _step 后缀", 422)


def tool_environment():
    return {key: value for key, value in os.environ.items() if key.upper() in {
        "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE",
        "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "LANG", "LD_LIBRARY_PATH",
    }}


def prepare_dwg(source: Path, config) -> Path:
    exe = dwg_converter(config)
    if not exe:
        raise ConversionError("未安装 DWG 转换器，请提供 DXF 或 PDF")
    target = source.with_suffix(".dxf")
    if target.exists() or target.is_symlink():
        raise ConversionError("目标 DXF 已存在，请新建任务")
    try:
        run_process(
            [str(exe), "-o", target.name, source.name], cwd=source.parent, env=tool_environment(),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=True, timeout=config.analysis_timeout_seconds,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if target.is_symlink() or not target.is_file() or not 0 < target.stat().st_size <= 100 * 1024**2:
            raise ConversionError("DWG 未生成有效 DXF 或超过 100 MB")
    except (OSError, subprocess.SubprocessError) as error:
        raise ConversionError("DWG 转换失败，请核对文件版本或导出 DXF 后重试") from error
    return target


def prepare_inputs(records: list[dict], config) -> str | None:
    has_pdf = any(row["kind"] == "pdf" for row in records)
    required = prepare_geometry(records, config)
    for row in records:
        kind = input_kind(row["kind"], row["name"])
        if kind == "mesh":
            row["input_kind"] = "mesh"
            required = row["id"]
        elif kind in {"drawing", "dwg"} and not has_pdf:
            path = Path(row["path"])
            if kind == "dwg":
                path = prepare_dwg(path, config)
            row.update(input_kind="drawing", drawing_path=str(path))
    return required


def prepare_geometry(records: list[dict], config) -> str | None:
    native = next((r for r in records if r["kind"] == "source" and is_native(r["name"])), None)
    if not native:
        return None
    paired = next((r for r in records if r["kind"] == "step"), None)
    if paired:
        paired["geometry_source"] = "paired_step"
        return paired["id"]
    exe = converter(config)
    if not exe:
        if any(r["kind"] == "pdf" for r in records):
            return None
        raise ConversionError("未配置本地 CAD 转换器，请提供配套 STEP")
    source = Path(native["path"])
    target = source.with_suffix(".step")
    # 转换目标必须由本次任务生成。
    if target.exists() or target.is_symlink():
        raise ConversionError("转换目标已存在，请重新创建解析任务")
    use_opensw = not config.exchanger_path
    if use_opensw:
        adapter = Path(__file__).resolve().with_name("opensw_adapter.py")
        command = [str(exe), "-I", str(adapter), source.name, target.name, str(upload_limit(source.name))]
    else:
        command = [str(exe), "-i", str(source), "-e", str(target)]
    try:
        run_process(
            command,
            cwd=source.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            env=tool_environment(),
            stderr=subprocess.DEVNULL, check=True, timeout=config.analysis_timeout_seconds,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if target.is_symlink() or not target.is_file() or not 0 < target.stat().st_size <= 200 * 1024**2:
            raise ConversionError("未生成有效 STEP 或转换结果超过 200 MB")
        with target.open("rb") as stream:
            if b"ISO-10303-21" not in stream.read(256):
                raise ConversionError("转换结果不是有效的 STEP")
            stream.seek(0)
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    except subprocess.TimeoutExpired as error:
        raise ConversionError("本地 CAD 转换超时，请提供配套 STEP") from error
    except (OSError, subprocess.CalledProcessError) as error:
        if use_opensw:
            raise ConversionError("本地 CAD 转换失败，文件版本或实体结构暂不支持，请提供配套 STEP") from error
        raise ConversionError("本地 CAD 转换失败，请核对文件版本、转换器授权或提供配套 STEP") from error
    native.update(converter="opensw" if use_opensw else "exchanger", geometry_source="converted_step", step_path=str(target), step_sha256=digest)
    return native["id"]
