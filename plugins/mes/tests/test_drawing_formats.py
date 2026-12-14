"""原件格式、分析分流及真实 IGES 单实体解析，不访问数据库和外部服务。"""
from types import SimpleNamespace

import pytest

from app.core.exceptions import AppException
from app.modules.mes.cnc.analysis import parse_solid
from app.modules.mes.cnc.drafts import analysis_plan
from app.modules.mes.drawing_formats import analysis_kind, content_type, drawing_kind, validate_content
from app.modules.mes.drawing_files import validate_product_files


@pytest.mark.parametrize("ext", "prt sldprt dwg dxf igs iges x_t x_b xt xb step stp 3mt 3mf 3dxml sat amf ai psd cgr eprt sldftp hcg hsf ifc jpg jpeg sldlfp xaml prtdot ply png smg stl".split() + ["x t", "x b"])
def test_customer_model_formats(ext):
    name = "工件." + ext.upper()
    assert drawing_kind(name) == "model"
    validate_product_files([SimpleNamespace(original_file_name=name, content_type=content_type(name))])
    if ext not in {"step", "stp", "igs", "iges"}:
        assert analysis_kind(name) == "source"
        assert content_type(name) == "application/octet-stream"


def test_source_only_never_queues_geometry():
    with pytest.raises(ValueError, match="仅供下载"):
        analysis_plan({"source"}, None, None)
    assert analysis_plan({"source", "pdf"}, SimpleNamespace(mode="local"), None) == {
        "use_ai": False, "use_ocr": False,
    }
    for name in ["part.exe", "part.step", "part.igs", "part.pdf"]:
        with pytest.raises(AppException):
            validate_content(name, b"not a drawing")


def test_solid_iges(tmp_path):
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.IGESControl import IGESControl_Writer

    path = tmp_path / "fixture.iges"
    writer = IGESControl_Writer("MM", 1)
    assert writer.AddShape(BRepPrimAPI_MakeBox(10, 20, 30).Shape())
    assert writer.Write(str(path))
    validate_content(path.name, path.read_bytes())
    assert analysis_kind(path.name) == "iges"
    result = parse_solid(path, tmp_path, "fixture")
    assert result["format"] == "iges"
    assert result["bounds"] == pytest.approx([10, 20, 30])
    assert result["volume_mm3"] == pytest.approx(6000)
    assert (tmp_path / result["mesh"]).is_file()
