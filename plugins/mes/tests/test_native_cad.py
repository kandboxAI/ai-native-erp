"""模拟商业转换器边界，实际读取生成的 STEP 并校验几何。"""
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from app.core.exceptions import AppException
from app.modules.mes.cnc import analysis, native_cad
from app.modules.mes.cnc.drafts import analysis_plan


def record(tmp_path, ext):
    path = tmp_path / f"fixture.{ext}"
    path.write_bytes(b"fixture")
    return dict(id="native", name=f"零件.{ext}", path=str(path), kind="source")


def config(path=""):
    return SimpleNamespace(exchanger_path=path, analysis_timeout_seconds=45)


def test_native_plan_without_converter():
    local = SimpleNamespace(mode="local")
    with pytest.raises(ValueError, match="配套 STEP"):
        analysis_plan({"native"}, local, config())
    assert not analysis_plan({"native", "step"}, local, config())["use_ai"]
    assert not analysis_plan({"native", "pdf"}, local, config())["use_ocr"]
    assert not analysis_plan({"native"}, local, config(sys.executable))["use_ocr"]


@pytest.mark.parametrize("engine", ["exchanger", "hoops_exchange"])
@pytest.mark.parametrize("ext", ["SLDPRT", "prt"])
def test_native_conversion_contract(tmp_path, monkeypatch, ext, engine):
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    item = record(tmp_path, ext)
    cfg = config(sys.executable)
    if engine == "hoops_exchange":
        cfg.hoops_exchange_path = sys.executable
        cfg.opensw_python = sys.executable
    monkeypatch.setenv("MES_CNC_AI_API_KEY", "not-for-converter")
    assert native_cad.input_kind("source", item["name"]) == "native"

    def convert(args, **options):
        if engine == "hoops_exchange":
            assert args == [sys.executable, item["path"], str(tmp_path / "fixture.step")]
        else:
            assert args[1:4] == ["-i", item["path"], "-e"]
        assert options["timeout"] == 45 and not options.get("shell")
        assert "MES_CNC_AI_API_KEY" not in options["env"]
        writer = STEPControl_Writer()
        assert writer.Transfer(BRepPrimAPI_MakeBox(10, 20, 30).Shape(), STEPControl_AsIs) == IFSelect_RetDone
        assert writer.Write(args[-1]) == IFSelect_RetDone

    monkeypatch.setattr(subprocess, "run", convert)
    assert native_cad.prepare_geometry([item], cfg) == "native"
    assert item["converter"] == engine
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(dict(output=str(tmp_path), files=[item])), encoding="utf8")
    analysis.run(manifest)
    result = json.loads((tmp_path / "result.json").read_text("utf8"))
    assert result["geometry"]["source"] == "converted_step"
    assert result["geometry"]["volume_mm3"] == pytest.approx(6000)
    assert result["geometry"]["area_mm2"] == pytest.approx(2200)
    if engine == "hoops_exchange":
        assert result["geometry"]["converter"] == engine
    assert Path(item["path"]).read_bytes() == b"fixture"


@pytest.mark.parametrize("engine", ["exchanger", "hoops_exchange"])
@pytest.mark.parametrize("failure", ["timeout", "invalid", "exit", "missing"])
def test_failed_conversion_stops_even_with_pdf(monkeypatch, tmp_path, failure, engine):
    cfg = config(sys.executable)
    if engine == "hoops_exchange":
        cfg.hoops_exchange_path = sys.executable

    def convert(args, **options):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(args, 45)
        if failure == "exit":
            raise subprocess.CalledProcessError(2, args)
        if failure == "invalid":
            Path(args[-1]).write_bytes(b"invalid")
    monkeypatch.setattr(subprocess, "run", convert)
    with pytest.raises(native_cad.ConversionError):
        native_cad.prepare_geometry([record(tmp_path, "prt"), {"kind": "pdf"}], cfg)


def test_hoops_missing_executable_requires_paired_step(tmp_path):
    cfg = config(sys.executable)
    cfg.hoops_exchange_path = str(tmp_path / "missing.exe")
    item = record(tmp_path, "x_t")
    assert native_cad.converter(cfg) is None
    with pytest.raises(native_cad.ConversionError, match="HOOPS Exchange"):
        native_cad.prepare_geometry([item, {"kind": "pdf"}], cfg)
    step = {"kind": "step", "id": "paired", "name": "零件.step"}
    assert native_cad.prepare_geometry([item, step], cfg) == "paired"


def test_paired_step_priority_and_revision_name(tmp_path):
    item = record(tmp_path, "prt")
    item["name"] = "A_stp.prt"
    native_cad.validate_pair([(item["name"], "source", None), ("A.step", "step", None)])
    with pytest.raises(AppException):
        native_cad.validate_pair([(item["name"], "source", None), ("B.step", "step", None)])
    step = {"kind": "step", "id": "paired", "name": "A.step"}
    assert native_cad.prepare_geometry([item, step], config()) == "paired"
    assert step["geometry_source"] == "paired_step"


def test_opensw_uses_isolated_interpreter(tmp_path, monkeypatch):
    item = record(tmp_path, "prt")
    cfg = config()
    cfg.opensw_python = sys.executable

    def convert(args, **options):
        assert args[:2] == [sys.executable, "-I"]
        assert Path(args[2]).name == "opensw_adapter.py"
        assert int(args[5]) == native_cad.upload_limit("fixture.prt")
        assert args[3:5] == ["fixture.prt", "fixture.step"]
        assert options["cwd"] == tmp_path
        (tmp_path / args[4]).write_bytes(b"ISO-10303-21;")

    monkeypatch.setattr(subprocess, "run", convert)
    assert native_cad.prepare_geometry([item], cfg) == "native"
    assert item["converter"] == "opensw"


def test_nx_recognized_single_transmit_and_invalid_payloads():
    import struct
    import zlib
    from app.modules.mes.cnc.opensw_adapter import nx_transmit

    name = b"/Root/UG_PART/UG_PART"
    model = b"PS" + bytes(300)
    header = b"**PARASOLID;FORMAT=binary;GUISE=transmit;"
    compressed = zlib.compress(model)
    part = bytearray(136 + 33 + len(header) + len(compressed) + 2)
    struct.pack_into("<6I", part, 0, 2, 6, 10, 1, 1, 136)
    struct.pack_into("<8I", part, 92, 9, 10, 136, 0, 38, 5, 5, len(part) - 2)
    struct.pack_into("<IIIHI", part, 136, 0xc0000000 | len(header), len(compressed), 37, 4, 0)
    part[169:-2] = header + compressed
    prefix = bytearray(b"SPLMSSTR" + bytes(17) + b"HEADER" + struct.pack("<II", 1, len(name)) + name)
    prefix.extend(struct.pack("<QQ", len(prefix) + 16, len(part)))
    prefix[17:23] = (len(prefix) + len(part)).to_bytes(6, "little")
    data = bytes(prefix + part + b"FOOTER")
    assert nx_transmit(data) == model
    for bad in (data[:-9], b"Creo", data.replace(b"binary;", b"badfmt;"),
                data.replace(compressed, bytes(len(compressed)))):
        with pytest.raises((ValueError, zlib.error)):
            nx_transmit(bad)
