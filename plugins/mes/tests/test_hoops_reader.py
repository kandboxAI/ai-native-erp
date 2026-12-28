"""测试本地 SDK 协议和解析顺序，无需授权文件或运行中的队列。"""

import asyncio
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.modules.mes.cnc import hoops_reader, native_cad, worker
from app.modules.mes.cnc.cancellation import AnalysisCancelled


@pytest.fixture
def config(monkeypatch):
    async def invoke(job, function, *args, **kwargs):
        return function(*args)

    monkeypatch.setattr(worker, "run_cancellable", invoke)
    monkeypatch.setattr(worker, "mark", AsyncMock())
    monkeypatch.setattr(worker, "parse_local", lambda *_: pytest.fail("不应运行旧解析器"))
    monkeypatch.setattr(hoops_reader, "run_process", lambda *a, **kw: pytest.fail("不应运行 SDK"))
    return SimpleNamespace(cad_engine="auto", hoops_reader_path=sys.executable,
                           hoops_exchange_path=sys.executable, analysis_timeout_seconds=60)


def file(folder, ext, kind):
    path = folder / f"零件 1.{ext}"
    path.write_bytes(b"source")
    return dict(id=ext, kind=kind, name=path.name, path=str(path))


def parse(folder, config, *files):
    return asyncio.run(worker.parse_inputs("job", {"files": list(files)}, folder, config))


def box(command, **kwargs):
    import numpy as np
    from trimesh.creation import box as make_box

    assert kwargs["timeout"] == 60 and kwargs["check"]
    assert "MES_CNC_AI_API_KEY" not in kwargs["env"]
    folder = Path(command[2])
    assert folder == kwargs["cwd"]
    result = dict(volume=6000, area=2200, material="AL6061", density=2700, faces=[[2, "plane"]] * 6)
    (folder / "part.json").write_text(json.dumps(result), encoding="utf8")
    np.asarray(make_box(extents=[10, 20, 30]).triangles, dtype="<f8").tofile(folder / "mesh.bin")


@pytest.mark.parametrize("ext,kind", [
    ("stp", "step"), ("iges", "iges"), ("sldprt", "source"), ("prt", "source"),
    ("x_t", "source"), ("x_b", "source"),
])
def test_sdk_first(tmp_path, config, monkeypatch, ext, kind):
    monkeypatch.setenv("MES_CNC_AI_API_KEY", "not-a-real-key")
    monkeypatch.setattr(hoops_reader, "run_process", box)
    original = file(tmp_path, ext, kind)
    result = parse(tmp_path, config, original)
    g = result["geometry"]
    assert g["source"] == "hoops_direct" and g["file_id"] == ext
    assert g["bounds"] == [10, 20, 30] and g["volume_mm3"] == 6000 and g["area_mm2"] == 2200
    assert result["cad_material"] == {"name": "AL6061", "density_kg_m3": 2700}
    assert "AL6061" not in json.dumps(g)
    mesh = json.loads((tmp_path / g["mesh"]).read_text("utf8"))
    assert len(mesh["positions"]) == 108
    assert mesh["face_ids"] == [f["face_ids"][0] for f in g["features"] for _ in range(2)]
    assert Path(original["path"]).read_bytes() == b"source"
    assert not list(tmp_path.glob("cad-*"))


def test_paired_step_and_pdf(tmp_path, config, monkeypatch):
    def reader(command, **kwargs):
        assert command[1].endswith(".step")
        box(command, **kwargs)

    def pdf_only(path, output):
        assert [f["kind"] for f in json.loads(path.read_text("utf8"))["files"]] == ["pdf"]
        return {"documents": [{"file_id": "pdf"}], "warnings": [], "geometry": None}

    monkeypatch.setattr(hoops_reader, "run_process", reader)
    monkeypatch.setattr(worker, "parse_local", pdf_only)
    result = parse(tmp_path, config, file(tmp_path, "prt", "source"), file(tmp_path, "step", "step"),
                   file(tmp_path, "pdf", "pdf"))
    assert result["geometry"]["file_id"] == "step"
    assert result["documents"] == [{"file_id": "pdf"}]


@pytest.mark.parametrize("failure", ["timeout", "license", "missing", "volume", "legacy", "mesh", "cancel"])
def test_fallback(tmp_path, config, monkeypatch, failure):
    def sdk(command, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 60)
        if failure == "license":
            raise subprocess.CalledProcessError(2, command)
        if failure == "cancel":
            raise AnalysisCancelled()
        assert failure == "volume"
        box(command, **kwargs)
        path = Path(command[2]) / "part.json"
        path.write_text(json.dumps({**json.loads(path.read_text("utf8")), "volume": 600}), encoding="utf8")

    def local(path, output):
        manifest = json.loads(path.read_text("utf8"))
        assert manifest["allow_step_retry"] == (failure not in {"legacy", "mesh"})
        assert manifest["files"][0]["path"] == original["path"]
        return {"documents": [], "warnings": [], "geometry": {"file_id": original["id"]}}

    if failure == "legacy":
        config.cad_engine = "legacy"
        assert native_cad.converter(config) is None
    if failure == "missing":
        config.hoops_reader_path = str(tmp_path / "missing.exe")
    original = file(tmp_path, "stl", "source") if failure == "mesh" else file(tmp_path, "step", "step")
    monkeypatch.setattr(hoops_reader, "run_process", sdk)
    monkeypatch.setattr(worker, "parse_local", local)
    if failure == "cancel":
        with pytest.raises(AnalysisCancelled):
            parse(tmp_path, config, original)
        return
    result = parse(tmp_path, config, original)
    assert result["geometry"] == {"file_id": original["id"]}
    assert bool(result["warnings"]) == (failure not in {"legacy", "mesh"})
    assert not list(tmp_path.glob("*-mesh.json"))


def test_native_backup_uses_independent_converter(tmp_path, config, monkeypatch):
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(4, args[0])

    def convert(source, target, engine, exe, timeout):
        assert engine == "opensw"
        return "digest"

    def local(path, output):
        item, = json.loads(path.read_text("utf8"))["files"]
        assert item["converter"] == "opensw"
        return {"geometry": {"file_id": item["id"]}, "warnings": [], "documents": []}

    config.opensw_python = sys.executable
    monkeypatch.setattr(hoops_reader, "run_process", fail)
    monkeypatch.setattr(native_cad, "_convert_to_step", convert)
    monkeypatch.setattr(worker, "parse_local", local)
    result = parse(tmp_path, config, file(tmp_path, "sldprt", "source"))
    assert "单一闭合实体" in result["warnings"][0]
