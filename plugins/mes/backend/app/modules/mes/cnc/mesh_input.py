"""网格几何仅用于估算，不把三角片识别为加工曲面。"""
import json
from pathlib import Path
from zipfile import ZipFile

MAX_FACES = 500_000


def read_3mf(source):
    import numpy as np
    import trimesh
    from defusedxml.ElementTree import fromstring

    with ZipFile(source) as archive:
        models = [entry for entry in archive.infolist() if entry.filename.lower().endswith(".model")]
        if len(models) != 1 or models[0].file_size > 64 * 1024**2:
            raise ValueError("只支持一份不超过 64 MB 的 3MF 模型数据")
        root = fromstring(archive.read(models[0]), forbid_dtd=True)
    units = {"millimeter": 1, "centimeter": 10, "meter": 1000, "micron": .001, "inch": 25.4, "foot": 304.8}
    unit = root.get("unit", "millimeter")
    items = root.findall("./{*}build/{*}item")
    if len(items) != 1 or unit not in units or root.get("requiredextensions"):
        raise ValueError("仅支持标准单位的单零件 3MF")
    item = items[0]
    objects = [o for o in root.findall("./{*}resources/{*}object") if o.get("id") == item.get("objectid")]
    if len(objects) != 1 or objects[0].find("{*}mesh") is None:
        raise ValueError("请将 3MF 组件导出为单一网格")
    model = objects[0].find("{*}mesh")
    vertices = model.findall("./{*}vertices/{*}vertex")
    triangles = model.findall("./{*}triangles/{*}triangle")
    if len(triangles) > MAX_FACES or len(vertices) > 3 * MAX_FACES:
        raise ValueError("网格过大")
    points = np.array([[float(v.attrib[k]) for k in "xyz"] for v in vertices])
    faces = np.array([[int(t.attrib[k]) for k in ("v1", "v2", "v3")] for t in triangles])
    if not faces.size or faces.min() < 0 or faces.max() >= len(points):
        raise ValueError("3MF 三角面索引无效")
    if "transform" in item.attrib:
        transform = np.array([float(x) for x in item.get("transform").split()]).reshape(4, 3)
        points = points @ transform[:3] + transform[3]
    return trimesh.Trimesh(points * units[unit], faces, process=False), unit


def parse_mesh(source: Path, output: Path, file_id: str) -> dict:
    import numpy as np
    import trimesh

    fmt = source.suffix[1:].lower()
    if fmt == "3mf":
        mesh, unit = read_3mf(source)
    else:
        # 不提供文件系统 resolver，禁止按 PLY 纹理引用读取额外文件。
        with source.open("rb") as stream:
            mesh = trimesh.load_mesh(stream, file_type=fmt, process=False, skip_materials=True)
        unit = "assumed_mm"
    if not isinstance(mesh, trimesh.Trimesh):
        raise ValueError("网格必须包含三角面，不能只提供点云")
    if not 0 < len(mesh.faces) <= MAX_FACES or not np.isfinite(mesh.vertices).all():
        raise ValueError("网格缺少有效三角面或超过 50 万面")
    if mesh.faces.min() < 0 or mesh.faces.max() >= len(mesh.vertices):
        raise ValueError("网格面索引无效")
    mesh.merge_vertices(merge_tex=True, merge_norm=True)
    mesh.remove_unreferenced_vertices()
    if not mesh.is_volume or mesh.body_count != 1 or not mesh.nondegenerate_faces().all():
        raise ValueError("需要一个封闭、法向一致且体积为正的网格，请检查破面、反面或多零件")
    if not np.isfinite([*mesh.extents, mesh.volume, mesh.area]).all() or min(mesh.extents) <= 0:
        raise ValueError("网格尺寸或体积异常")
    name = f"{file_id}-mesh.json"
    (output / name).write_text(json.dumps({
        "positions": mesh.triangles.reshape(-1).round(6).tolist(),
        "face_ids": list(range(1, len(mesh.faces) + 1)),
    }, allow_nan=False), encoding="utf8")
    note = "网格尺寸和体积仅为近似值，不可由三角面推断孔槽、公差或材料。"
    if unit == "assumed_mm":
        note += "STL、PLY 按毫米计算，报价前请确认单位。"
    return dict(file_id=file_id, format=fmt, source="mesh", units="mm", input_unit=unit,
                solid_count=1, bounds=mesh.extents.round(6).tolist(), volume_mm3=float(mesh.volume),
                area_mm2=float(mesh.area), face_count=len(mesh.faces), mesh=name, features=[],
                surface_counts={"triangle": len(mesh.faces)}, pmi_extracted=False, note=note)
