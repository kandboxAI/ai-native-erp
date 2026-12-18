"""扩展核价格式离线验收。"""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from PIL import Image, ImageDraw

from app.modules.mes.cnc import analysis, native_cad, ocr
from app.modules.mes.cnc.config import Settings
from app.modules.mes.cnc.drafts import analysis_plan
from app.modules.mes.cnc.mesh_input import parse_mesh
from app.modules.mes.drawing_formats import upload_limit


def process(path):
    rows = [dict(id="fixture", name=path.name, kind="source", path=str(path))]
    native_cad.prepare_inputs(rows, Settings())
    manifest = path.parent / "manifest.json"
    manifest.write_text(json.dumps(dict(output=str(path.parent), files=rows)), encoding="utf8")
    analysis.run(manifest)
    return rows, json.loads((path.parent / "result.json").read_text("utf8"))


@pytest.mark.parametrize("ext", ["stl", "ply", "3mf"])
def test_closed_mesh(tmp_path, ext):
    import trimesh

    path = tmp_path / f"fixture.{ext}"
    box = trimesh.creation.box(extents=[10, 20, 30])
    box.export(path)
    rows, result = process(path)
    assert rows[0]["input_kind"] == "mesh"
    g = result["geometry"]
    assert g["bounds"] == pytest.approx([10, 20, 30])
    assert g["volume_mm3"] == pytest.approx(6000)
    assert g["area_mm2"] == pytest.approx(2200)
    assert g["features"] == [] and (tmp_path / g["mesh"]).is_file()


def test_inches_and_transform(tmp_path):
    path = tmp_path / "fixture.3mf"
    with ZipFile(path, "w") as archive:
        archive.writestr("3D/3dmodel.model", """<model unit="inch"><resources><object id="1"><mesh>
        <vertices><vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/><vertex x="0" y="1" z="0"/>
        <vertex x="0" y="0" z="1"/></vertices><triangles><triangle v1="0" v2="2" v3="1"/>
        <triangle v1="0" v2="1" v3="3"/><triangle v1="1" v2="2" v3="3"/>
        <triangle v1="2" v2="0" v3="3"/></triangles></mesh></object></resources>
        <build><item objectid="1" transform="2 0 0 0 1 0 0 0 1 1 1 1"/></build></model>""")
    assert parse_mesh(path, tmp_path, "fixture")["bounds"] == pytest.approx([50.8, 25.4, 25.4])


def test_open_mesh_rejected(tmp_path):
    import trimesh

    box = trimesh.creation.box()
    box.update_faces([0, 1, 2])
    path = tmp_path / "open.stl"
    box.export(path)
    with pytest.raises(ValueError, match="封闭"):
        process(path)


@pytest.mark.parametrize("ext", ["jpg", "png", "dxf", "dwg"])
def test_drawing_to_ocr(tmp_path, ext, monkeypatch):
    path = tmp_path / f"fixture.{ext}"
    if ext in {"jpg", "png"}:
        image = Image.new("RGB", (600, 400), "white")
        ImageDraw.Draw(image).rectangle((20, 20, 350, 300), outline="black", width=4)
        image.save(path)
    else:
        import ezdxf

        doc = ezdxf.new("R2000")
        doc.modelspace().add_circle((10, 10), 5)
        doc.modelspace().add_text("D10")
        if ext == "dxf":
            doc.saveas(path)
        else:
            exe = native_cad.dwg_converter(Settings())
            if not exe or not (writer := exe.with_name(exe.name.replace("dwg2dxf", "dxf2dwg"))).exists():
                pytest.skip("未安装 LibreDWG 测试件生成工具")
            doc.saveas(tmp_path / "input.dxf")
            subprocess.run([str(writer), "-o", path.name, "input.dxf"], cwd=tmp_path, check=True, timeout=30)
    rows, result = process(path)
    pages = result["documents"][0]["pages"]
    assert len(pages) == 1
    with Image.open(tmp_path / pages[0]["image"]) as preview:
        assert preview.convert("L").getextrema()[0] < 160
    config = Settings(ai_api_key="test", paddleocr_access_token="test")
    kind = native_cad.input_kind("source", path.name)
    plan = analysis_plan({kind}, SimpleNamespace(mode="auto", cloud_allowed=True), config)
    assert plan == {"use_ai": True, "use_ocr": True}

    class Captured(Exception):
        pass

    def capture(client, url, headers, source, *args):
        assert source["name"] == "fixture-drawing.pdf"
        assert Path(source["path"]).read_bytes().startswith(b"%PDF-")
        raise Captured

    monkeypatch.setattr(ocr, "settings", lambda: config)
    monkeypatch.setattr(ocr, "submit_document", capture)
    with pytest.raises(Captured):
        ocr.cloud_ocr(result, tmp_path, rows)


@pytest.mark.parametrize("ext", ["x_t", "x_b", "x t", "x b"])
def test_parasolid_pair(ext):
    name = "A." + ext
    assert native_cad.input_kind("source", name) == "native"
    native_cad.validate_pair([(name, "source", None), ("A.step", "step", None)])
    rows = [dict(kind="source", name=name), dict(kind="step", name="A.step", id="model")]
    assert native_cad.prepare_inputs(rows, Settings()) == "model"
    assert rows[1]["geometry_source"] == "paired_step"


def test_dxf_upload_limit(monkeypatch):
    from app.modules.mes import drawing_formats
    config = Settings(pdf_max_mb=50, model_max_mb=100, dxf_max_mb=30, other_max_mb=20)
    monkeypatch.setattr(drawing_formats, "settings", lambda: config)
    assert upload_limit("A.pdf") == 50 * 1024**2
    assert upload_limit("A.step") == 100 * 1024**2
    assert upload_limit("A.jpg") == 20 * 1024**2
    config.model_max_mb = 73
    assert upload_limit("A.DXF") == 30 * 1024**2
    assert upload_limit("A.step") == 73 * 1024**2


def test_ai_ocr_size_limits_read_config(tmp_path, monkeypatch):
    from app.modules.mes.cnc import ai
    config = Settings(
        ai_image_max_mb=1, ai_request_max_mb=2,
        ocr_resource_max_mb=3, ocr_document_max_mb=4,
    )
    monkeypatch.setattr(ocr, "settings", lambda: config)
    assert ocr.resource_limit_bytes() == 3 * 1024**2
    assert ocr.document_resource_limit_bytes() == 4 * 1024**2
    (tmp_path / "big.png").write_bytes(b"x" * (1024**2 + 1))
    with pytest.raises(ValueError, match="单图大小"):
        ai.build_content({}, tmp_path, [{"image": "big.png", "text": ""}], 0, config)
