"""由独立环境运行，使用 parasolid-kit 进行完整实体转换和 STEP 回读校验。"""
from collections import Counter
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def _normalize_cylinder_loops(model):
    """删除同一环上原路返回且末端孤立的直线支路。普通接缝、孔和共享边原样保留。"""
    from parasolid_kit.brep.geometry import CylinderSurface, LineCurve
    from parasolid_kit.brep.topology import Sense

    if (not model.complete or not model.topology.valid or len(model.bodies) != 1
            or any(shell.wire_edges or shell.isolated_vertex is not None for shell in model.shells)):
        return model
    uses = Counter(v for edge in model.edges for v in (edge.start_vertex, edge.end_vertex))
    dropped, leaves = set(), set()
    for loop in model.loops:
        ids = loop.half_edges
        if len(ids) < 5:
            continue
        surface = model.faces[loop.face].surface
        if surface is None or not isinstance(model.surfaces[surface].definition, CylinderSurface):
            continue
        for index, current in enumerate(ids):
            right, left = model.half_edges[current], model.half_edges[ids[index-1]]
            if right.other != left.id or left.other != right.id or left.edge != right.edge:
                continue
            edge = model.edges[right.edge]
            if (left.forward != right.id or right.backward != left.id
                    or {left.sense, right.sense} != {Sense.POSITIVE, Sense.NEGATIVE}
                    or left.curve is not None or right.curve is not None
                    or edge.curve is None or not isinstance(model.curves[edge.curve].definition, LineCurve)
                    or set(edge.half_edges) != {left.id, right.id}
                    or None in (left.vertex, right.vertex) or left.vertex == right.vertex
                    or {left.vertex, right.vertex} != {edge.start_vertex, edge.end_vertex}
                    or uses[left.vertex] != 1 or uses[right.vertex] < 2):
                continue
            dropped.add(edge.id)
            leaves.add(left.vertex)
    if not dropped or len(dropped) != len(leaves):
        return model

    # 删除一个叶顶点的同时删除一条边，不改变欧拉示性数。重建连续索引和环的双向链接。
    edges = [e for e in model.edges if e.id not in dropped]
    vertices = [v for v in model.vertices if v.id not in leaves]
    edge_map = {e.id: i for i, e in enumerate(edges)}
    vertex_map = {v.id: i for i, v in enumerate(vertices)}
    half_map = {h.id: i for i, h in enumerate(h for h in model.half_edges if h.edge not in dropped)}
    if len(half_map) != len(model.half_edges) - 2 * len(dropped):
        return model

    def vertex(index):
        return vertex_map[index] if index is not None else None

    loops, halves = [], [None] * len(half_map)
    for loop in model.loops:
        ids = [i for i in loop.half_edges if i in half_map]
        if len(ids) < len(loop.half_edges) and len(ids) < 3:
            return model
        mapped = tuple(half_map[i] for i in ids)
        loops.append(replace(loop, half_edges=mapped))
        for j, i in enumerate(ids):
            h = model.half_edges[i]
            halves[mapped[j]] = replace(
                h, id=mapped[j], edge=edge_map[h.edge], vertex=vertex(h.vertex), other=half_map[h.other],
                forward=mapped[(j+1) % len(ids)], backward=mapped[j-1],
            )
    body = model.bodies[0]
    return replace(
        model, loops=tuple(loops), half_edges=tuple(halves),
        bodies=(replace(body, edges=tuple(edge_map[i] for i in body.edges if i in edge_map),
                        vertices=tuple(vertex(i) for i in body.vertices if i in vertex_map)),),
        vertices=tuple(replace(v, id=vertex(v.id)) for v in vertices),
        edges=tuple(replace(e, id=edge_map[e.id], half_edges=tuple(half_map[h] for h in e.half_edges),
                            start_vertex=vertex(e.start_vertex), end_vertex=vertex(e.end_vertex)) for e in edges),
        topology=replace(model.topology, closed_edge_ring_count=model.topology.closed_edge_ring_count-len(dropped)),
    )


def _convert_geometry(model, unit):
    from parasolid_kit.interop.errors import OcctConversionError
    from parasolid_kit.interop.occt import parametric, to_occt
    from parasolid_kit.interop.occt.options import ValidationTolerances

    options = dict(source_unit=unit, target_unit="mm", place_instances=True, require_complete=True,
                   partial=False, validation=ValidationTolerances(relative=5e-4))
    try:
        return to_occt(model, **options)
    except OcctConversionError as error:
        if version("parasolid-kit") != "0.4.3" or not any(
            reason in str(error) for reason in ("support-surface tolerance", "intersection refinement", "parametric face")
        ):
            raise

    # 0.4.3 的圆角脊线可能在延长时跳到邻近曲面分支。只缩短自动外推段，
    # 保留源采样、锚点和所有精度检查。此适配只在一次性隔离子进程中生效。
    original = parametric.march_intersection

    def shorter_extension(supports, origin, heading, length, step, tolerance, slack):
        if any(slack):
            length *= 0.5
            step = min(step, length / 4)
        return original(supports, origin, heading, length, step, tolerance, slack)

    parametric.march_intersection = shorter_extension
    try:
        return to_occt(_normalize_cylinder_loops(model), **options)
    finally:
        parametric.march_intersection = original


def convert(source: Path, target: Path, unit: str, encoding: str, max_bytes: int) -> None:
    from parasolid_kit import read_brep
    from parasolid_kit.interop.occt.step import write_step

    if source.stat().st_size > max_bytes or target.exists() or target.is_symlink():
        raise ValueError("invalid input or target")
    parsed = read_brep(source, source_format=encoding)
    # 面积/体积由不同积分器计算，允许回读相对偏差 0.05%，另行限定边界位移。
    converted = _convert_geometry(parsed.brep, unit)
    report = converted.report
    if not (report.source_complete and report.conversion_complete and report.occt_valid):
        raise ValueError("incomplete geometry")
    with TemporaryDirectory(dir=target.parent) as work:
        step = Path(work) / "validated.step"
        # 临时目录独占，使用原子替换，兼容不支持硬链接的 Windows 文件系统。
        export = write_step(converted, step, output_unit="mm", validate=True, overwrite=True)
        validation = export.report.validation
        if export.report.status != "validated" or not validation or not validation.passed:
            raise ValueError("failed STEP validation")
        checks = validation.to_dict()["metric_comparisons"]
        drift = {row["metric"]: row["maximum_absolute_difference"] for row in checks}
        if not {"volume", "surface_area", "bounding_box"} <= drift.keys() or not 0 <= drift["bounding_box"] <= 0.02:
            raise ValueError("missing measurements or excessive bound shift")
        step.replace(target)


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (4 * 1024**3, 4 * 1024**3))
        resource.setrlimit(resource.RLIMIT_FSIZE, (200 * 1024**2, 200 * 1024**2))
    try:
        convert(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4], int(sys.argv[5]))
    except Exception:
        sys.exit(2)
