"""本地解析进程的宿主目录与失败传播；不访问数据库或云服务。"""
import asyncio
import json
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.config import BASE_DIR
from app.modules.mes.cnc import analysis, worker


def test_parser_uses_host_backend_directory_after_plugin_relocation(tmp_path, monkeypatch):
    output = tmp_path / "解析产物 with spaces"
    output.mkdir()
    manifest = output / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    expected = {"documents": [], "geometry": None, "warnings": []}
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        assert Path(kwargs["cwd"]) == BASE_DIR
        assert Path(kwargs["cwd"]).is_dir()
        kwargs["stdout"].write("local parser started\n")
        (output / "result.json").write_text(json.dumps(expected), encoding="utf-8")

    monkeypatch.setattr(worker.subprocess, "run", run)
    monkeypatch.setattr(worker, "settings", lambda: SimpleNamespace(analysis_timeout_seconds=37))
    monkeypatch.chdir(tmp_path)

    assert worker.parse_local(manifest, output) == expected
    command, kwargs = calls[0]
    assert command == [sys.executable, "-m", "app.modules.mes.cnc.analysis", str(manifest)]
    assert kwargs["timeout"] == 37 and kwargs["check"] is True
    assert kwargs["stderr"] == subprocess.STDOUT
    assert "local parser started" in (output / "parser.log").read_text(encoding="utf-8")


def test_parser_failure_keeps_subprocess_error_and_log(tmp_path, monkeypatch):
    def fail(command, **kwargs):
        kwargs["stdout"].write("parser failure details\n")
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(worker.subprocess, "run", fail)
    monkeypatch.setattr(worker, "settings", lambda: SimpleNamespace(analysis_timeout_seconds=30))
    with pytest.raises(subprocess.CalledProcessError):
        worker.parse_local(tmp_path / "manifest.json", tmp_path)
    assert "parser failure details" in (tmp_path / "parser.log").read_text(encoding="utf-8")


def test_real_parser_handles_pdf_and_step_from_an_unrelated_working_directory(tmp_path, monkeypatch):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    output = tmp_path / "图纸解析 with spaces"
    output.mkdir()
    pdf = output / "drawing.pdf"
    document = canvas.Canvas(str(pdf), pagesize=(200, 200))
    document.drawString(20, 100, "Parser regression 10 x 20 x 30")
    document.save()
    step = output / "model.step"
    writer = STEPControl_Writer()
    assert writer.Transfer(BRepPrimAPI_MakeBox(10, 20, 30).Shape(), STEPControl_AsIs) == IFSelect_RetDone
    assert writer.Write(str(step)) == IFSelect_RetDone
    manifest = output / "manifest.json"
    manifest.write_text(json.dumps({
        "output": str(output),
        "files": [
            {"id": "pdf-fixture", "name": pdf.name, "kind": "pdf", "path": str(pdf)},
            {"id": "step-fixture", "name": step.name, "kind": "step", "path": str(step)},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(worker, "settings", lambda: SimpleNamespace(analysis_timeout_seconds=60))
    monkeypatch.chdir(tmp_path)

    result = worker.parse_local(manifest, output)

    assert len(result["documents"]) == 1
    page = result["documents"][0]["pages"][0]
    assert "Parser regression" in page["text"]
    assert (output / page["image"]).is_file()
    assert result["geometry"]["bounds"] == pytest.approx([10, 20, 30])
    assert result["geometry"]["volume_mm3"] == pytest.approx(6000)
    assert (output / result["geometry"]["mesh"]).is_file()
    assert result["warnings"] == []


@pytest.mark.parametrize("mode", ["normal", "retry", "wrong_size", "still_open", "no_sdk"])
def test_step_retry_is_limited_to_one_declared_solid(tmp_path, monkeypatch, mode):
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def box(path, length):
        writer = STEPControl_Writer()
        assert writer.Transfer(BRepPrimAPI_MakeBox(length, 20, 30).Shape(), STEPControl_AsIs) == IFSelect_RetDone
        assert writer.Write(str(path)) == IFSelect_RetDone

    source = tmp_path / "original.step"
    box(source, 10)
    if mode != "normal":
        # 从声明为闭壳的六面体中去掉一个面引用，复现读取器只返回壳的情况。
        data, count = re.subn(r"(CLOSED_SHELL\s*\(\s*'[^']*'\s*,\s*\()\s*#\d+\s*,",
                              r"\1", source.read_text("ascii"))
        assert count == 1
        source.write_text(data, encoding="ascii")
    original = source.read_bytes()
    cfg = SimpleNamespace(cad_engine="auto", hoops_exchange_path="" if mode == "no_sdk" else sys.executable,
                          analysis_timeout_seconds=60)
    calls = []

    def convert(args, **options):
        calls.append(args)
        target = Path(args[2])
        assert Path(args[1]) == source and target != source
        if mode == "still_open":
            target.write_bytes(original)
        else:
            box(target, 11 if mode == "wrong_size" else 10)

    async def invoke(job, fn, *args, **kwargs):
        if fn is worker.parse_local:
            try:
                analysis.run(args[0])
            except ValueError as exc:
                raise subprocess.CalledProcessError(1, "parser") from exc
            return json.loads((tmp_path / "result.json").read_text("utf8"))
        return fn(*args)

    monkeypatch.setattr(worker, "mark", AsyncMock())
    monkeypatch.setattr(worker, "run_cancellable", invoke)
    monkeypatch.setattr(subprocess, "run", convert)
    item = dict(kind="step", name="零件.stp", id="part", path=str(source))
    job = worker.parse_inputs("job", dict(output=str(tmp_path), files=[item]), tmp_path, cfg)
    if mode in {"wrong_size", "still_open", "no_sdk"}:
        with pytest.raises(worker.ConversionError, match="STEP"):
            asyncio.run(job)
    else:
        result = asyncio.run(job)
        assert "step_retry" not in result
        geometry = result["geometry"]
        assert geometry["volume_mm3"] == pytest.approx(6000)
        assert geometry["area_mm2"] == pytest.approx(2200)
        assert (tmp_path / geometry["mesh"]).is_file()
        if mode == "retry":
            assert geometry["source"] == "normalized_step"
            assert geometry["converter"] == "hoops_exchange"
            assert "HOOPS Exchange" in result["warnings"][0]
    assert len(calls) == (0 if mode in {"normal", "no_sdk"} else 1)
    assert source.read_bytes() == original
