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


def hoops_enabled(config) -> bool:
    return getattr(config, "cad_engine", "open") == "auto"


def hoops_reader(config) -> Path | None:
    if hoops_enabled(config):
        return _executable(Path(getattr(config, "hoops_reader_path", "")))
    return None


def _configured_converter(config) -> tuple[str, Path]:
    # 已尝试直读时，优先使用不依赖同一授权的备用转换器。
    path = getattr(config, "hoops_exchange_path", "")
    exchanger = getattr(config, "exchanger_path", "")
    has_legacy = exchanger or getattr(config, "opensw_python", "")
    if hoops_enabled(config) and path and not (getattr(config, "hoops_reader_path", "") and has_legacy):
        return "hoops_exchange", Path(path)
    if exchanger and getattr(config, "cad_engine", "open") != "open":
        return "exchanger", Path(exchanger)
    return "opensw", Path(getattr(config, "opensw_python", ""))


def _executable(path: Path) -> Path | None:
    if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
        return None
    if os.name == "nt" and path.suffix.lower() != ".exe":
        return None
    return path


def parasolid_reader(config) -> Path | None:
    if getattr(config, "cad_engine", "open") != "legacy":
        return _executable(Path(getattr(config, "parasolid_python", "")))
    return None


def general_converter(config) -> Path | None:
    return hoops_reader(config) or _executable(_configured_converter(config)[1])


def converter(config) -> Path | None:
    return general_converter(config) or parasolid_reader(config)


def dwg_converter(config) -> Path | None:
    default = Path(sys.prefix) / "libredwg" / ("dwg2dxf.exe" if os.name == "nt" else "dwg2dxf")
    path = Path(config.dwg2dxf_path) if config.dwg2dxf_path else default
    return _executable(path)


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
    if extension(native["name"]) in {"x_t", "x_b"} and (reader := parasolid_reader(config)):
        source = Path(native["path"])
        target = source.with_suffix(".kit.step")
        try:
            digest = _convert_to_step(source, target, "parasolid_kit", reader, config.analysis_timeout_seconds,
                                      unit=getattr(config, "parasolid_unit", "m"))
        except ConversionError as error:
            if not _executable(_configured_converter(config)[1]) or isinstance(error.__cause__, subprocess.TimeoutExpired):
                raise
            native["conversion_warning"] = "parasolid-kit 未能完成校验，已切换备用转换器。"
        else:
            native.update(converter="parasolid_kit", geometry_source="converted_step", step_path=str(target),
                          step_sha256=digest, parasolid_unit=getattr(config, "parasolid_unit", "m"))
            return native["id"]
    engine, path = _configured_converter(config)
    exe = _executable(path)
    if not exe:
        if engine == "hoops_exchange":
            raise ConversionError("HOOPS Exchange 转换程序不可用，请检查本机配置或提供配套 STEP")
        if any(r["kind"] == "pdf" for r in records):
            return None
        raise ConversionError("未配置本地 CAD 转换器，请提供配套 STEP")
    source = Path(native["path"])
    target = source.with_suffix(".step")
    digest = _convert_to_step(source, target, engine, exe, config.analysis_timeout_seconds)
    native.update(converter=engine, geometry_source="converted_step", step_path=str(target), step_sha256=digest)
    return native["id"]


def normalize_step(item: dict, bounds: list[float], config) -> dict:
    """只重写任务内的副本，保持原始 STEP 及其附件标识不变。"""
    exe = _executable(Path(getattr(config, "hoops_exchange_path", ""))) if hoops_enabled(config) else None
    if not exe:
        raise ConversionError("STEP 仅识别到曲面壳，未配置可用的 HOOPS Exchange，请重新导出闭合实体。")
    source = Path(item["path"])
    target = source.with_suffix(".normalized.step")
    digest = _convert_to_step(source, target, "hoops_exchange", exe, config.analysis_timeout_seconds)
    return dict(item, converter="hoops_exchange", geometry_source="normalized_step",
                step_path=str(target), step_sha256=digest, original_bounds=bounds)


def _convert_to_step(source: Path, target: Path, engine: str, exe: Path, timeout: int, *, unit="m") -> str:
    # 转换目标必须由本次任务生成。
    if target.exists() or target.is_symlink():
        raise ConversionError("转换目标已存在，请重新创建解析任务")
    if engine == "hoops_exchange":
        command = [str(exe), str(source.resolve()), str(target.resolve())]
    elif engine == "parasolid_kit":
        adapter = Path(__file__).resolve().with_name("parasolid_adapter.py")
        command = [str(exe), "-I", str(adapter), source.name, target.name, unit,
                   "x-t" if extension(source.name) == "x_t" else "x-b", str(upload_limit(source.name))]
    elif engine == "opensw":
        adapter = Path(__file__).resolve().with_name("opensw_adapter.py")
        command = [str(exe), "-I", str(adapter), source.name, target.name, str(upload_limit(source.name))]
    else:
        command = [str(exe), "-i", str(source), "-e", str(target)]
    try:
        run_process(
            command,
            cwd=source.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            env=tool_environment(),
            stderr=subprocess.DEVNULL, check=True, timeout=timeout,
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
        if engine == "parasolid_kit":
            raise ConversionError("Parasolid 未通过转换校验，请核对版本或提供配套 STEP") from error
        if engine == "opensw":
            raise ConversionError("本地 CAD 转换失败，文件版本或实体结构暂不支持，请提供配套 STEP") from error
        raise ConversionError("本地 CAD 转换失败，请核对文件版本、转换器授权或提供配套 STEP") from error
    return digest
