"""独立解析进程：避免 CAD 原生库崩溃影响 API 和队列消费者。"""

import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

from ..pdf_preview import PreviewRenderer
from .pdf_groups import title as drawing_title
from .step_topology import (
    MAX_FACES, StepShellError, check_step_shell, recover_step_solid, shape_bounds,
    precise_properties, reread_properties, subshapes, validate_normalized_step, retry_declared_solid,
    disjoint_bodies, sew_iges, trimmed_extents, _closed_shells,
)


def parse_pdf(source: Path, output: Path, file_id: str) -> dict:
    import pdfplumber
    import pypdfium2 as pdfium

    preview = PreviewRenderer(source)
    pages = []
    with pdfplumber.open(source) as document, pdfium.PdfDocument(source) as renderer:
        total = len(document.pages)
        if not total or total != len(renderer):
            raise ValueError("图纸为空或 PDF 页数不一致")
        pixels = 0
        for number, page in enumerate(document.pages, start=1):
            (output / "page-progress").write_text(f"{number}/{total}", encoding="ascii")
            image_name = f"{file_id}-page-{number}.png"
            # 整页用于定位，局部视图避免视觉模型整页缩放后丢失小字和旋转标注。
            scale = min(3.2, 4000 / max(page.width, page.height))
            pixels += math.ceil(page.width * scale) * math.ceil(page.height * scale)
            if pixels > 1_000_000_000:
                raise ValueError("图纸渲染量过大，请按图号拆分")
            pdf_page = renderer[number - 1]
            try:
                image = preview.render(pdf_page, number - 1, scale)
                width, height = pdf_page.get_size()
                text_page = pdf_page.get_textpage()
                try:
                    title_text = text_page.get_text_bounded(0, 0, width, height * .32)
                finally:
                    text_page.close()
            finally:
                pdf_page.close()
            image.save(output / image_name)
            words = page.extract_words(x_tolerance=2, y_tolerance=3)
            tokens = []
            for index, word in enumerate(words):
                text = word["text"]
                tokens.append(
                    {
                        "id": f"{file_id}-p{number}-t{index}",
                        "text": text,
                        "bbox": [
                            word["x0"] / page.width,
                            word["top"] / page.height,
                            word["x1"] / page.width,
                            word["bottom"] / page.height,
                        ],
                        "dimension_candidate": bool(re.search(r"\d", text)) and len(text) <= 30,
                    }
                )
            pages.append(
                {
                    "number": number,
                    "width": float(page.width),
                    "height": float(page.height),
                    "image": image_name,
                    "title": drawing_title(title_text),
                    "text": (page.extract_text() or "")[:40000],
                    "tokens": tokens,
                    "detail_views": create_detail_views(
                        image, words, page.width, page.height, output, f"{file_id}-p{number}"
                    ),
                }
            )
            page.close()
            image.close()
    return {"file_id": file_id, "pages": pages, "preview_font_version": 1}


def create_detail_views(
    image, words: list[dict], width: float, height: float, output: Path, prefix: str
) -> list[dict]:
    regions = [
        ("分区放大", box, 0)
        for box in (
            [0, 0, 0.55, 0.55],
            [0.45, 0, 1, 0.55],
            [0, 0.45, 0.55, 1],
            [0.45, 0.45, 1, 1],
        )
    ]
    groups = []
    # 用文字层定位旋转区域，但不采信其中的字符内容；实际识别仍看原图。
    for word in words:
        if word.get("upright", True) or word["top"] > height * 0.7:
            continue
        box = [word["x0"], word["top"], word["x1"], word["bottom"]]
        near = [
            group
            for group in groups
            if box[0] <= group[2] + 40
            and box[2] >= group[0] - 40
            and box[1] <= group[3] + 80
            and box[3] >= group[1] - 80
        ]
        for group in near:
            box = [min(box[0], group[0]), min(box[1], group[1]), max(box[2], group[2]), max(box[3], group[3])]
            groups.remove(group)
        groups.append(box)
    for box in sorted(groups, key=lambda item: item[1])[:4]:
        bbox = [
            max(0, box[0] - 12) / width,
            max(0, box[1] - 12) / height,
            min(width, box[2] + 12) / width,
            min(height, box[3] + 12) / height,
        ]
        regions.append(("旋转标注放大，顺时针 90°", bbox, -90))
    details = []
    for index, (label, bbox, angle) in enumerate(regions):
        pixels = (
            round(bbox[0] * image.width),
            round(bbox[1] * image.height),
            round(bbox[2] * image.width),
            round(bbox[3] * image.height),
        )
        cropped = image.crop(pixels)
        if angle:
            cropped = cropped.rotate(angle, expand=True, fillcolor="white")
        name = f"{prefix}-detail-{index}.png"
        cropped.save(output / name)
        details.append(
            {
                "id": f"{prefix}-detail-{index}",
                "image": name,
                "label": label,
                "bbox": bbox,
                "rotation_degrees": angle,
            }
        )
    return details


def parse_solid(source: Path, output: Path, file_id: str, *, original_bounds=None) -> dict:
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Torus
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    is_iges = source.suffix.lower() in {".igs", ".iges"}
    if is_iges:
        from OCP.IGESControl import IGESControl_Reader

        reader = IGESControl_Reader()
    else:
        reader = STEPControl_Reader()
    if reader.ReadFile(str(source)) != IFSelect_RetDone:
        raise ValueError("模型文件无法读取")
    if not reader.TransferRoots():
        raise ValueError("模型没有可转换的几何")
    shape = reader.OneShape()
    if shape.IsNull():
        raise ValueError("模型没有可转换的几何")
    face_count = sum(1 for _ in subshapes(shape, TopAbs_FACE))
    if face_count > MAX_FACES:
        raise ValueError("模型超过 10000 面限制")
    solids = list(subshapes(shape, TopAbs_SOLID))
    topology_warning = None
    checked_bounds = None
    reread = False
    if not solids and is_iges and face_count:
        solids = [sew_iges(shape, face_count)]
        topology_warning = "IGES 曲面已缝合为闭合实体并通过校验，请按图纸复核。"
    if not solids and not is_iges and original_bounds is None:
        try:
            check_step_shell(reader, shape)
        except StepShellError as error:
            solid, checked_bounds = retry_declared_solid(source, shape, error)
            solids = [solid]
            reread = True
            topology_warning = "STEP 已按高精度重读并通过闭合、尺寸及面积校验，请复核。"
    if not solids or len(solids) > 128 or (original_bounds is not None and len(solids) != 1):
        raise ValueError(f"模型未取得可用的闭合实体或超过解析限制，实体数量：{len(solids)}")
    verified = True
    bodies, metrics = [], []
    for raw in solids:
        body = TopoDS.Solid(raw)
        if not reread and (not BRepCheck_Analyzer(body, True, True).IsValid() or not _closed_shells(body)):
            body, bounds_after_repair, warning = recover_step_solid(body)
            if len(solids) == 1:
                checked_bounds = bounds_after_repair
            verified = verified and bounds_after_repair is not None
            topology_warning = warning.replace("STEP", "IGES") if is_iges else warning
        bodies.append(body)
    if len(bodies) == 1:
        shape = bodies[0]
    else:
        from OCP.BRep import BRep_Builder
        from OCP.TopoDS import TopoDS_Compound

        builder = BRep_Builder()
        shape = TopoDS_Compound()
        builder.MakeCompound(shape)
        for body in bodies:
            builder.Add(shape, body)
        verified = verified and disjoint_bodies(bodies)
        topology_warning = (f"检测到 {len(bodies)} 个分离实体，体积和面积按实体求和，尺寸为整体包围盒。请复核装配及用料。"
                            if verified else "多实体接触、重叠或无法确认完整性，仅供预览，请拆分零件后核价。")

    if face_count > sum(1 for body in solids for _ in subshapes(body, TopAbs_FACE)):
        topology_warning = (topology_warning or "") + "模型含独立曲面，仅统计实体，请核实有无遗漏。"
    extents = checked_bounds or shape_bounds(shape)
    if original_bounds is not None:
        validate_normalized_step(shape, original_bounds, extents)
    if verified:
        for body in bodies:
            v, a = reread_properties(body) if reread else precise_properties(body)
            if not all(math.isfinite(n) and n > 0 for n in (v, a)):
                raise ValueError("模型实体体积或表面积无效")
            metrics.append((v, a))
        volume, area = map(math.fsum, zip(*metrics))
    mesher = BRepMesh_IncrementalMesh(shape, 0.25, False, 0.5, True)
    if not mesher.IsDone():
        raise ValueError("无法生成完整的三维预览")
    positions, face_ids, features = [], [], []
    surface_counts = Counter()
    faces = TopExp_Explorer(shape, TopAbs_FACE)
    face_id = 0
    unmeshed_count = 0
    unmeshed_area = 0.0
    while faces.More():
        face_id += 1
        if face_id > MAX_FACES:
            raise ValueError("模型超过 MVP 10000 面限制")
        face = TopoDS.Face(faces.Current())
        if verified:
            surface = BRepAdaptor_Surface(face)
            surface_counts[str(surface.GetType()).split(".")[-1]] += 1
            if surface.GetType() == GeomAbs_Cylinder:
                cylinder = surface.Cylinder()
                features.append(
                    {
                        "id": f"face-{face_id}",
                        "type": "cylinder_candidate",
                        "face_ids": [face_id],
                        "label": f"圆柱面候选 Ø{cylinder.Radius() * 2:.3f}",
                        "diameter": round(cylinder.Radius() * 2, 6),
                        "axis_direction": [
                            round(v, 6)
                            for v in (
                                cylinder.Axis().Direction().X(),
                                cylinder.Axis().Direction().Y(),
                                cylinder.Axis().Direction().Z(),
                            )
                        ],
                        "note": "尚未区分孔、外圆或圆角；不能直接作为孔数或加工工序。",
                    }
                )
            elif surface.GetType() == GeomAbs_Plane:
                features.append(
                    {"id": f"face-{face_id}", "type": "plane", "face_ids": [face_id], "label": f"平面 {face_id}"}
                )
            elif surface.GetType() == GeomAbs_Cone:
                cone = surface.Cone()
                features.append(
                    {
                        "id": f"face-{face_id}",
                        "type": "cone_candidate",
                        "face_ids": [face_id],
                        "label": f"圆锥面候选 {math.degrees(abs(cone.SemiAngle())):.3f}° 半角",
                        "semi_angle_degrees": round(math.degrees(abs(cone.SemiAngle())), 6),
                        "note": "几何半角，不是图纸角度要求；不能直接据此确认螺纹或工艺。",
                    }
                )
            elif surface.GetType() == GeomAbs_Torus:
                torus = surface.Torus()
                features.append(
                    {
                        "id": f"face-{face_id}",
                        "type": "torus_candidate",
                        "face_ids": [face_id],
                        "label": f"圆环曲面候选 R{torus.MinorRadius():.3f}",
                        "major_radius": round(torus.MajorRadius(), 6),
                        "minor_radius": round(torus.MinorRadius(), 6),
                    }
                )
            else:
                features.append(
                    {
                        "id": f"face-{face_id}",
                        "type": "other_surface",
                        "face_ids": [face_id],
                        "label": f"其他曲面 {face_id}",
                        "note": "仅提供面定位，尚未分类制造特征。",
                    }
                )
        location = TopLoc_Location()
        triangulation = BRep_Tool.Triangulation_s(face, location)
        if triangulation is None or not triangulation.NbTriangles():
            # 核价使用已验证的 B-Rep 积分。仅容忍预览网格遗漏极小的狭长面。
            if not verified:
                raise ValueError("部分实体面未能生成网格，无法提供完整的三维预览")
            unmeshed_count += 1
            unmeshed_area += abs(precise_properties(face)[1])
            if not math.isfinite(unmeshed_area) or unmeshed_area > min(0.01, area * 1e-6):
                raise ValueError("模型预览网格缺失面积超过限制，请检查原文件")
        if triangulation is not None:
            transform = location.Transformation()
            for index in range(1, triangulation.NbTriangles() + 1):
                nodes = list(triangulation.Triangle(index).Get())
                if face.Orientation() == TopAbs_REVERSED:
                    nodes.reverse()
                for node in nodes:
                    point = triangulation.Node(node).Transformed(transform)
                    positions.extend(round(value, 5) for value in (point.X(), point.Y(), point.Z()))
                face_ids.append(face_id)
                if len(face_ids) > 500000:
                    raise ValueError("模型网格超过 MVP 限制")
        faces.Next()
    if unmeshed_count:
        topology_warning = (topology_warning or "") + (
            f"预览网格未显示 {unmeshed_count} 个微小面（合计 {unmeshed_area:.6f} mm²），实体积分包含这些面。"
        )
    if not positions:
        raise ValueError("模型没有可显示的三角面")
    if verified:
        extents = trimmed_extents(shape, extents, positions)
    bounds = [round(extents[i+3] - extents[i], 6) for i in range(3)]
    mesh_name = f"{file_id}-mesh.json"
    (output / mesh_name).write_text(
        json.dumps({"positions": positions, "face_ids": face_ids}, allow_nan=False), encoding="utf-8"
    )
    return {
        "file_id": file_id,
        "units": "mm",
        "format": "iges" if is_iges else "step",
        "solid_count": len(solids),
        **({"bodies": [dict(volume_mm3=round(v, 6), area_mm2=round(a, 6)) for v, a in metrics]}
           if len(metrics) > 1 else {}),
        **(
            {"bounds": bounds, "volume_mm3": round(volume, 6), "area_mm2": round(area, 6)}
            if verified else {"preview_only": True, "preview_bounds": bounds}
        ),
        **({"topology_warning": topology_warning} if topology_warning else {}),
        "face_count": face_id,
        "mesh": mesh_name,
        "features": features,
        "surface_counts": dict(surface_counts),
        "pmi_extracted": False,
        "note": "尺寸为模型坐标轴包围盒；曲面只作工艺建议依据，未执行孔槽分组、刀具可达性或 PMI 提取，不能从形状推断材料及制造要求。",
    }


def run(manifest_path: Path) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    output = Path(manifest["output"])
    output.mkdir(parents=True, exist_ok=True)
    result = {"documents": [], "geometry": None, "warnings": []}
    for item in manifest["files"]:
        source = Path(item["path"])
        try:
            if item.get("input_kind") == "mesh":
                from .mesh_input import parse_mesh

                result["geometry"] = parse_mesh(source, output, item["id"])
                result["warnings"].append(result["geometry"]["note"])
            elif item.get("input_kind") == "drawing":
                from .drawing_input import render_dxf, render_image

                drawing = Path(item["drawing_path"])
                target = output / f"{item['id']}-drawing.pdf"
                if drawing.suffix == ".dxf":
                    render_dxf(drawing, target)
                    result["warnings"].append("请核对 CAD 图纸的布局、字体、标注和比例，外部图片未载入。")
                else:
                    render_image(drawing, target)
                document = parse_pdf(target, output, item["id"])
                document["source_format"] = source.suffix[1:]
                result["documents"].append(document)
            elif item["kind"] == "pdf":
                document = parse_pdf(source, output, item["id"])
                result["documents"].append(document)
                if not any(page["tokens"] for page in document["pages"]):
                    result["warnings"].append(
                        "PDF 没有可提取文字，请启用视觉模型或人工录入；未运行本地 OCR。"
                    )
            elif item.get("geometry_source") or item["kind"] in {"step", "iges"}:
                geometry = parse_solid(Path(item.get("step_path", source)), output, item["id"],
                                       original_bounds=item.get("original_bounds"))
                if item.get("geometry_source"):
                    geometry["source"] = item["geometry_source"]
                    if item.get("conversion_warning"):
                        result["warnings"].append(item["conversion_warning"])
                    if item.get("converter") == "parasolid_kit":
                        result["warnings"].append(f"Parasolid 源坐标单位按 {item['parasolid_unit']} 转换，请核对图纸尺寸。")
                    if item.get("converter") in {"opensw", "hoops_exchange", "parasolid_kit"}:
                        geometry["converter"] = item["converter"]
                        if item["geometry_source"] == "normalized_step":
                            result["warnings"].append("STEP 已由 HOOPS Exchange 重新读取，原件保留。请按图纸复核尺寸和几何数据。")
                        else:
                            result["warnings"].append("原生模型已转为 STEP，请核对保存的配置、尺寸和体积后再采用报价。")
                    geometry["step_sha256"] = item.get("step_sha256", item.get("sha256"))
                result["geometry"] = geometry
                if warning := geometry.get("topology_warning"):
                    result["warnings"].append(warning)
            elif not any(row.get("geometry_source") == "paired_step" for row in manifest["files"]):
                result["warnings"].append("其他原件仅归档，本次仅依据 PDF 分析，未提取模型几何。")
        except StepShellError as error:
            if manifest.get("allow_step_retry") and item["kind"] == "step" and not item.get("step_path"):
                result["step_retry"] = {"file_id": item["id"], "bounds": error.bounds}
            else:
                result["warnings"].append(f"{item['name']}：{error}")
        except (ImportError, ValueError, RuntimeError) as error:
            if item.get("input_kind"):
                raise
            result["warnings"].append(f"{item['name']}：{error}")
    if not result["documents"] and result["geometry"] is None and "step_retry" not in result:
        raise ValueError("；".join(result["warnings"]) or "没有可解析文件")
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
