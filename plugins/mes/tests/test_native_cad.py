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
    return SimpleNamespace(cad_engine="auto", exchanger_path=path, analysis_timeout_seconds=45)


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


@pytest.mark.parametrize(("ext", "fmt"), [("x_t", "x-t"), ("X_B", "x-b")])
def test_open_parasolid_isolated_and_paired_priority(tmp_path, monkeypatch, ext, fmt):
    item = record(tmp_path, ext)
    cfg = SimpleNamespace(hoops_reader_path=sys.executable, exchanger_path=sys.executable,
                          hoops_exchange_path=sys.executable, analysis_timeout_seconds=60)
    assert native_cad.hoops_reader(cfg) is None and native_cad.converter(cfg) is None
    cfg.parasolid_python = sys.executable
    cfg.parasolid_unit = "mm"
    assert native_cad.prepare_geometry([item, dict(id="pair", kind="step")], cfg) == "pair"

    def convert(args, **options):
        assert args[1] == "-I" and args[2].endswith("parasolid_adapter.py")
        assert args[5:7] == ["mm", fmt]
        (Path(options["cwd"]) / args[4]).write_bytes(b"ISO-10303-21;")

    monkeypatch.setattr(subprocess, "run", convert)
    assert native_cad.prepare_geometry([item], cfg) == "native"
    assert item["converter"] == "parasolid_kit" and item["parasolid_unit"] == "mm"
    assert Path(item["path"]).read_bytes() == b"fixture"


def test_open_kit_failure_discards_partial_step(tmp_path, monkeypatch):
    item = record(tmp_path, "x_t")
    cfg = SimpleNamespace(parasolid_python=sys.executable, opensw_python=sys.executable, analysis_timeout_seconds=60)

    def convert(args, **options):
        if args[2].endswith("parasolid_adapter.py"):
            (tmp_path / args[4]).write_bytes(b"partial")
            raise subprocess.CalledProcessError(2, args)
        assert args[2].endswith("opensw_adapter.py")
        (tmp_path / args[4]).write_bytes(b"ISO-10303-21;")

    monkeypatch.setattr(subprocess, "run", convert)
    native_cad.prepare_geometry([item], cfg)
    assert item["converter"] == "opensw" and item["conversion_warning"]
    assert Path(item["step_path"]).read_bytes() == b"ISO-10303-21;"


@pytest.mark.parametrize("offset", [15, 10, 5])
def test_multi_body_metrics_only_for_separate_solids(tmp_path, offset):
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    src = tmp_path / "pair.step"
    writer = STEPControl_Writer()
    for x in (0, offset):
        writer.Transfer(BRepPrimAPI_MakeBox(gp_Pnt(x, 0, 0), 10, 20, 30).Shape(), STEPControl_AsIs)
    writer.Write(str(src))
    before = src.read_bytes()
    g = analysis.parse_solid(src, tmp_path, "pair")
    assert src.read_bytes() == before and g["solid_count"] == 2
    if offset == 15:
        assert g["bounds"] == pytest.approx([25, 20, 30])
        assert g["volume_mm3"] == pytest.approx(12000)
        assert g["area_mm2"] == pytest.approx(4400)
        assert len(g["bodies"]) == 2
    else:
        assert g["preview_only"] and not g["features"]
        assert not {"volume_mm3", "area_mm2", "bounds", "bodies"}.intersection(g)


@pytest.mark.parametrize("closed", [True, False])
def test_iges_sew_requires_complete_shell(tmp_path, closed):
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.IGESControl import IGESControl_Writer
    from OCP.TopAbs import TopAbs_FACE

    path = tmp_path / "surfaces.igs"
    writer = IGESControl_Writer("MM", 0)
    faces = list(analysis.subshapes(BRepPrimAPI_MakeBox(10, 20, 30).Shape(), TopAbs_FACE))
    for face in (faces if closed else faces[:-1]):
        writer.AddShape(face)
    writer.Write(str(path))
    if closed:
        g = analysis.parse_solid(path, tmp_path, "box")
        assert g["volume_mm3"] == pytest.approx(6000) and "缝合" in g["topology_warning"]
    else:
        with pytest.raises(ValueError, match="闭合"):
            analysis.parse_solid(path, tmp_path, "open")


def test_reindex_preserves_all_original_edges(monkeypatch):
    pytest.importorskip("OCP")
    from OCP import BRepCheck
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_EDGE
    from app.modules.mes.cnc import step_topology as topology

    def polygon(coords):
        tool = BRepBuilderAPI_MakePolygon()
        for x, y in coords:
            tool.Add(gp_Pnt(x, y, 0))
        tool.Close()
        return tool.Wire()

    maker = BRepBuilderAPI_MakeFace(polygon([(0, 0), (10, 0), (10, 10), (0, 10)]))
    maker.Add(polygon([(5, 0.1), (4.999998, 0.1), (2, 3), (5, 6), (8, 3)]))
    face = maker.Face()
    assert topology._reindex_planar_loop(face) is None
    # 仅模拟短首边导致的初次嵌套误判。移动起点后的面由真实 OCCT 检查。
    monkeypatch.setattr(BRepCheck, "BRepCheck_Face", lambda f: SimpleNamespace(
        ClassifyWires=lambda: BRepCheck.BRepCheck_InvalidImbricationOfWires,
    ))
    fixed = topology._reindex_planar_loop(face)
    assert fixed is not None
    before = list(topology.subshapes(face, TopAbs_EDGE))
    after = list(topology.subshapes(fixed, TopAbs_EDGE))
    assert len(before) == len(after) == 9
    assert all(any(e.IsEqual(candidate) for candidate in after) for e in before)
    assert topology.precise_properties(fixed) == pytest.approx(topology.precise_properties(face))


def test_parallel_integration_matches_serial_and_falls_back(monkeypatch):
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeTorus
    from app.modules.mes.cnc import step_topology as topology

    shape = BRepPrimAPI_MakeTorus(10, 2).Shape()
    expected = topology.precise_properties(shape)
    assert topology.reread_properties(shape) == pytest.approx(expected, rel=1e-12)

    def unavailable(*args, **kwargs):
        raise OSError("not available")

    monkeypatch.setattr(subprocess, "Popen", unavailable)
    assert topology.reread_properties(shape) == expected


def test_trimmed_extents_do_not_shrink_curved_extrema_to_mesh():
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere
    from app.modules.mes.cnc import step_topology as topology

    shape = BRepPrimAPI_MakeSphere(10).Shape()
    bounds = topology.shape_bounds(shape)
    # 稀疏预览未覆盖球体极值，仍须保留解析尺寸。
    assert topology.trimmed_extents(shape, bounds, [-7, -7, -7, 7, 7, 7]) == pytest.approx(bounds)


def test_parasolid_return_edge_only_normalizes_isolated_leaf(monkeypatch):
    from dataclasses import make_dataclass
    from app.modules.mes.cnc.parasolid_adapter import _normalize_cylinder_loops

    def row(**fields):
        return make_dataclass("Record", list(fields))(**fields)

    class Cylinder:
        pass

    class Line:
        pass

    monkeypatch.setitem(sys.modules, "parasolid_kit.brep.geometry", SimpleNamespace(
        CylinderSurface=Cylinder, LineCurve=Line,
    ))
    monkeypatch.setitem(sys.modules, "parasolid_kit.brep.topology", SimpleNamespace(
        Sense=SimpleNamespace(POSITIVE=1, NEGATIVE=-1),
    ))
    # 直线 0 在环 0 内折返，直线 1～3 由两环共用。
    ends = [(0, 1), (1, 2), (2, 3), (3, 1)]
    links = [(0, 4), (1, 7), (2, 6), (3, 5)]
    loops = (row(face=0, half_edges=(0, 1, 2, 3, 4)), row(face=1, half_edges=(5, 6, 7)))
    edges = tuple(row(id=i, half_edges=links[i], start_vertex=a, end_vertex=b, curve=0)
                  for i, (a, b) in enumerate(ends))
    halves = []
    for loop in loops:
        ids = loop.half_edges
        for j, i in enumerate(ids):
            edge = next(n for n, pair in enumerate(links) if i in pair)
            side = links[edge].index(i)
            halves.append(row(id=i, edge=edge, vertex=ends[edge][1-side], sense=1-2*side, curve=None,
                              other=links[edge][1-side], forward=ids[(j+1) % len(ids)], backward=ids[j-1]))
    model = row(complete=True, topology=row(valid=True, closed_edge_ring_count=4),
                bodies=(row(edges=(0, 1, 2, 3), vertices=(0, 1, 2, 3)),), shells=(),
                vertices=tuple(row(id=i) for i in range(4)), surfaces=[row(definition=Cylinder())],
                curves=[row(definition=Line())], faces=[row(surface=0), row(surface=0)],
                loops=loops, half_edges=halves, edges=edges)
    result = _normalize_cylinder_loops(model)
    assert len(result.edges) == len(result.vertices) == 3
    assert result.loops[0].half_edges == (0, 1, 2)
    assert result.half_edges[0].backward == 2 and result.half_edges[2].forward == 0
    assert all(result.half_edges[h.other].other == h.id for h in result.half_edges)
    assert model.edges == edges and len(model.edges) == 4
    halves[4].sense = halves[0].sense
    assert _normalize_cylinder_loops(model) is model
