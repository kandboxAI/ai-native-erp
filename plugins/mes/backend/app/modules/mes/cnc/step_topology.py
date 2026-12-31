"""STEP 的局部拓扑修复和预览降级。任何修复都只发生在内存副本上。"""

import math


REPAIR_TOLERANCE_MM = 0.01
MAX_BOUND_SHIFT_MM = 0.02
MAX_PROPERTY_DRIFT = 0.001
MAX_FACES = 10000
PREVIEW_WARNING = "STEP 实体拓扑校验未通过，三维模型仅供预览。请按图纸填写毛坯尺寸及计价条件，核算结果为参考报价。"
REPAIRED_WARNING = "STEP 的局部轮廓已修复并通过实体校验，原始文件保留。请根据图纸复核几何和报价。"


def shape_bounds(shape):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    return (*box.CornerMin().Coord(), *box.CornerMax().Coord())


def _surface_area(shape):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    area = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, area)
    return area.Mass()


def solid_properties(shape):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    volume, area = GProp_GProps(), GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, volume)
    BRepGProp.SurfaceProperties_s(shape, area)
    return volume.Mass(), area.Mass()


def subshapes(shape, kind):
    from OCP.TopExp import TopExp_Explorer

    explorer = TopExp_Explorer(shape, kind)
    while explorer.More():
        yield explorer.Current()
        explorer.Next()


def _closed_shells(solid):
    from OCP.BRepCheck import BRepCheck_NoError, BRepCheck_Shell
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopoDS import TopoDS

    shells = list(subshapes(solid, TopAbs_SHELL))
    return bool(shells) and all(
        check.Closed() == BRepCheck_NoError and check.Orientation() == BRepCheck_NoError
        for check in (BRepCheck_Shell(TopoDS.Shell(shell)) for shell in shells)
    )


class StepShellError(ValueError):
    """STEP 声明了一个实体，但首次读取只产生了一个壳。"""

    def __init__(self, shape):
        super().__init__("STEP 未能还原为闭合实体，请检查原始模型。")
        self.bounds = shape_bounds(shape)


def check_step_shell(reader, shape):
    from OCP.StepShape import StepShape_ManifoldSolidBrep
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL

    if reader.NbRootsForTransfer() != 1 or shape.ShapeType() != TopAbs_SHELL:
        return
    if not 0 < sum(1 for _ in subshapes(shape, TopAbs_FACE)) <= MAX_FACES:
        return
    # 按 STEP 实体类型判断，不把本来就是曲面、装配或多实体的模型强行封闭。
    model = reader.StepModel()
    count = sum(isinstance(model.Value(i), StepShape_ManifoldSolidBrep)
                for i in range(1, model.NbEntities() + 1))
    if count == 1:
        raise StepShellError(shape)


def validate_normalized_step(solid, original_bounds, current_bounds):
    if not _closed_shells(solid) or not all(
        math.isclose(before, after, rel_tol=0, abs_tol=MAX_BOUND_SHIFT_MM)
        for before, after in zip(original_bounds, current_bounds, strict=True)
    ):
        raise ValueError("STEP 重读后实体未闭合或尺寸发生变化，请检查模型。")


def _self_intersecting_wire(face):
    from OCP.BRepCheck import BRepCheck_SelfIntersectingWire, BRepCheck_Wire
    from OCP.TopAbs import TopAbs_WIRE
    from OCP.TopoDS import TopoDS, TopoDS_Edge

    for wire in subshapes(face, TopAbs_WIRE):
        check = BRepCheck_Wire(TopoDS.Wire(wire))
        if check.SelfIntersect(face, TopoDS_Edge(), TopoDS_Edge()) == BRepCheck_SelfIntersectingWire:
            return True
    return False


def _reindex_planar_loop(face):
    """极短首边可能使内环嵌套判定不稳定。只循环移位，保留每条原边和方向。"""
    from OCP.BRep import BRep_Builder
    from OCP.BRepCheck import BRepCheck_Analyzer, BRepCheck_Face, BRepCheck_InvalidImbricationOfWires
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepTools import BRepTools_WireExplorer
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FORWARD, TopAbs_WIRE
    from OCP.TopoDS import TopoDS, TopoDS_Wire

    if BRepCheck_Face(face).ClassifyWires() != BRepCheck_InvalidImbricationOfWires:
        return None
    base = TopoDS.Face(face.Oriented(TopAbs_FORWARD))
    builder = BRep_Builder()
    rebuilt = TopoDS.Face(base.EmptyCopied())
    changed = False
    for raw in subshapes(base, TopAbs_WIRE):
        wire = TopoDS.Wire(raw.Oriented(TopAbs_FORWARD))
        walk = BRepTools_WireExplorer(wire, base)
        edges, lengths = [], []
        while walk.More():
            edge = walk.Current()
            props = GProp_GProps()
            BRepGProp.LinearProperties_s(edge, props)
            lengths.append(props.Mass())
            edges.append(edge)
            walk.Next()
        if not edges or len(edges) != sum(1 for _ in subshapes(wire, TopAbs_EDGE)):
            return None
        if lengths[0] > REPAIR_TOLERANCE_MM or max(lengths) <= REPAIR_TOLERANCE_MM:
            builder.Add(rebuilt, raw)
            continue
        index = lengths.index(max(lengths))
        loop = TopoDS_Wire()
        builder.MakeWire(loop)
        for edge in edges[index:] + edges[:index]:
            builder.Add(loop, edge)
        loop.Closed(wire.Closed())
        builder.Add(rebuilt, loop.Oriented(raw.Orientation()))
        changed = True
    rebuilt.Orientation(face.Orientation())
    if changed and BRepCheck_Analyzer(rebuilt).IsValid():
        return rebuilt
    return None


def _repair_planar_wire(solid, face_count):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.ShapeBuild import ShapeBuild_ReShape
    from OCP.ShapeFix import ShapeFix_Shape
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCP.TopoDS import TopoDS

    candidate = BRepBuilderAPI_Copy(solid).Shape()
    check = BRepCheck_Analyzer(candidate, True, True)
    bad_faces = [TopoDS.Face(face) for face in subshapes(candidate, TopAbs_FACE) if not check.IsValid(face)]
    if not 1 <= len(bad_faces) <= 8:
        return None
    reshape = ShapeBuild_ReShape()
    for face in bad_faces:
        if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane:
            return None
        if not _self_intersecting_wire(face):
            reindexed = _reindex_planar_loop(face)
            if reindexed is None:
                return None
            reshape.Replace(face, reindexed)
            continue
        tool = ShapeFix_Shape(candidate).FixFaceTool()
        tool.FixLoopWiresMode = 1
        tool.FixIntersectingWiresMode = 1
        tool.FixSplitFaceMode = 1
        wire_tool = tool.FixWireTool()
        wire_tool.FixSelfIntersectionMode = 1
        wire_tool.ModifyTopologyMode = True
        wire_tool.ModifyRemoveLoopMode = False
        wire_tool.FixNonAdjacentIntersectingEdgesMode = 1
        tool.SetMaxTolerance(REPAIR_TOLERANCE_MM)
        tool.Init(face)
        tool.SetContext(reshape)
        tool.Perform()
        reshape.Replace(face, tool.Result())
    repaired = reshape.Apply(candidate)
    if repaired.IsNull() or repaired.ShapeType() != TopAbs_SOLID:
        return None
    # 自交修复可能影响相邻面共用的边，重新同步参数曲线后再校验整体。
    valid = BRepCheck_Analyzer(repaired, True, True).IsValid()
    if not valid:
        fix = ShapeFix_Shape(repaired)
        fix.SetMaxTolerance(REPAIR_TOLERANCE_MM)
        fix.Perform()
        repaired = fix.Shape()
        if repaired.IsNull() or repaired.ShapeType() != TopAbs_SOLID:
            return None
        valid = BRepCheck_Analyzer(repaired, True, True).IsValid()
    if (
        not valid or not _closed_shells(repaired)
        or sum(1 for _ in subshapes(repaired, TopAbs_FACE)) != face_count
    ):
        return None

    bounds = shape_bounds(repaired)
    exterior_stable = all(
        math.isclose(previous, current, abs_tol=MAX_BOUND_SHIFT_MM, rel_tol=0)
        for previous, current in zip(shape_bounds(solid), bounds, strict=True)
    )
    properties_stable = all(
        math.isfinite(previous) and math.isfinite(current) and abs(previous) > 0
        and math.isclose(previous, current, rel_tol=MAX_PROPERTY_DRIFT)
        for previous, current in zip(solid_properties(solid), solid_properties(repaired), strict=True)
    )
    return (repaired, bounds) if exterior_stable and properties_stable else None


def recover_step_solid(solid):
    """仅处理已经有一个闭壳实体的 STEP；计价继续要求通过完整拓扑检查。"""
    from OCP.TopAbs import TopAbs_FACE

    face_count = sum(1 for _ in subshapes(solid, TopAbs_FACE))
    if not face_count or face_count > MAX_FACES or not _closed_shells(solid):
        raise ValueError("未取得可预览的闭合实体，请检查缺面")
    try:
        repaired = _repair_planar_wire(solid, face_count) or repair_closed_solid(solid, face_count)
    except (RuntimeError, ValueError):
        repaired = None
    if repaired is not None:
        return repaired[0], repaired[1], REPAIRED_WARNING
    return solid, None, PREVIEW_WARNING


def _integrate(shape, *, volume):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    props = GProp_GProps()
    if volume:
        BRepGProp.VolumeProperties_s(shape, props, 1e-4, True, False)
    else:
        BRepGProp.SurfaceProperties_s(shape, props, 1e-4, False)
    return props.Mass()


def precise_properties(shape):
    """自适应积分，避免复杂样条曲面使用固定阶积分时体积漂移。"""
    return _integrate(shape, volume=True), _integrate(shape, volume=False)


def reread_properties(shape):
    """仅高精度重读时并行积分。原生调用持有 GIL，以 OCCT 二进制副本隔离面积计算。"""
    import io
    import os
    import subprocess
    import sys
    from OCP.BinTools import BinTools

    if (os.cpu_count() or 1) < 2:
        return precise_properties(shape)
    data = io.BytesIO()
    try:
        BinTools.Write_s(shape, data)
        if data.tell() > 32 * 1024**2:
            return precise_properties(shape)
        child = subprocess.Popen(
            [sys.executable, "-I", __file__], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (RuntimeError, OSError):
        return precise_properties(shape)
    with child:
        try:
            child.stdin.write(data.getbuffer())
            child.stdin.close()
            volume = _integrate(shape, volume=True)
            if child.wait(timeout=15) == 0:
                area = float(child.stdout.read(64))
                if math.isfinite(area) and area > 0:
                    return volume, area
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    return precise_properties(shape)


def retry_declared_solid(source, original, error):
    """仅在隔离解析进程中重读明确声明为单实体的 STEP，恢复进程全局精度。"""
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopoDS import TopoDS

    reader = STEPControl_Reader()
    mode = Interface_Static.IVal_s("read.precision.mode")
    value = Interface_Static.RVal_s("read.precision.val")
    try:
        Interface_Static.SetIVal_s("read.precision.mode", 1)
        Interface_Static.SetRVal_s("read.precision.val", 1e-5)
        if reader.ReadFile(str(source)) != IFSelect_RetDone or not reader.TransferRoots():
            raise error
        shape = reader.OneShape()
        if shape.IsNull() or shape.ShapeType() != TopAbs_SOLID or not BRepCheck_Analyzer(shape, True, True).IsValid():
            raise error
        solid = TopoDS.Solid(shape)
        bounds = shape_bounds(solid)
        validate_normalized_step(solid, error.bounds, bounds)
        if not math.isclose(_surface_area(original), _surface_area(solid), rel_tol=MAX_PROPERTY_DRIFT):
            raise error
        return solid, bounds
    except (RuntimeError, ValueError):
        raise error
    finally:
        Interface_Static.SetRVal_s("read.precision.val", value)
        Interface_Static.SetIVal_s("read.precision.mode", mode)


def repair_closed_solid(solid, count):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.ShapeFix import ShapeFix_Shape
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCP.TopoDS import TopoDS

    fix = ShapeFix_Shape(BRepBuilderAPI_Copy(solid).Shape())
    fix.SetMaxTolerance(REPAIR_TOLERANCE_MM)
    fix.Perform()
    shape = fix.Shape()
    if shape.IsNull() or shape.ShapeType() != TopAbs_SOLID:
        return None
    result = TopoDS.Solid(shape)
    if not BRepCheck_Analyzer(result).IsValid() or not _closed_shells(result):
        return None
    if sum(1 for _ in subshapes(result, TopAbs_FACE)) != count:
        return None
    bounds = shape_bounds(result)
    validate_normalized_step(result, shape_bounds(solid), bounds)
    if all(math.isclose(a, b, rel_tol=MAX_PROPERTY_DRIFT) for a, b in
           zip(precise_properties(solid), precise_properties(result), strict=True)):
        return result, bounds
    return None


def sew_iges(shape, face_count):
    """仅缝合可完整重建为一个闭壳的 IGES 曲面集，禁止补面或删除面。"""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepLib import BRepLib
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL
    from OCP.TopoDS import TopoDS

    sewing = BRepBuilderAPI_Sewing(REPAIR_TOLERANCE_MM)
    sewing.Add(shape)
    sewing.Perform()
    shell = sewing.SewedShape()
    if (shell.IsNull() or shell.ShapeType() != TopAbs_SHELL or sewing.NbFreeEdges()
            or sewing.NbMultipleEdges() or sewing.NbDeletedFaces()
            or sum(1 for _ in subshapes(shell, TopAbs_FACE)) != face_count):
        raise ValueError("IGES 曲面无法完整缝合为闭合实体")
    solid = BRepBuilderAPI_MakeSolid(TopoDS.Shell(shell)).Solid()
    if not BRepLib.OrientClosedSolid_s(solid) or not BRepCheck_Analyzer(solid).IsValid():
        raise ValueError("IGES 缝合后实体校验未通过")
    validate_normalized_step(solid, shape_bounds(shape), shape_bounds(solid))
    if not math.isclose(_surface_area(shape), _surface_area(solid), rel_tol=MAX_PROPERTY_DRIFT):
        raise ValueError("IGES 缝合后面积超出允许偏差")
    return solid


def disjoint_bodies(solids):
    """先比较外包框，包围盒交叠时再查实体距离。接触、嵌套和不确定时不合并计价。"""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape

    boxes = [shape_bounds(s) for s in solids]
    checks = 0
    for i, left in enumerate(boxes):
        for j in range(i):
            right = boxes[j]
            if any(left[k+3] < right[k] or right[k+3] < left[k] for k in range(3)):
                continue
            checks += 1
            if checks > 32:
                return False
            distance = BRepExtrema_DistShapeShape(solids[i], solids[j])
            if not distance.IsDone() or distance.InnerSolution() or distance.Value() <= 1e-6:
                return False
    return True


def _monotone_margin(face, axis):
    """非有理 B 样条沿 V 的反向变化上界。正权基函数保证曲面变化不超过控制网。"""
    from OCP.BRep import BRep_Tool
    from OCP.Geom import Geom_BSplineSurface
    from OCP.TopoDS import TopoDS

    surface = BRep_Tool.Surface_s(TopoDS.Face(face))
    if (not isinstance(surface, Geom_BSplineSurface) or surface.IsURational() or surface.IsVRational()
            or surface.IsVPeriodic() or surface.NbUPoles() * surface.NbVPoles() > 100000):
        return None
    # 只在整个控制网沿同一方向单调（允许数值舍入）时采用边界。
    up = down = 0.0
    for i in range(1, surface.NbUPoles()+1):
        row = [surface.Pole(i, j).Coord()[axis] for j in range(1, surface.NbVPoles()+1)]
        up = max(up, math.fsum(max(0, b-a) for a, b in zip(row, row[1:])))
        down = max(down, math.fsum(max(0, a-b) for a, b in zip(row, row[1:])))
        if min(up, down) > 1e-7:
            return None
    return min(up, down)


def trimmed_extents(shape, extents, positions):
    """网格仅触发复核。对单调裁剪面使用解析边界和保守余量，不能证明时沿用原外框。"""
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE

    limits = list(extents)
    for axis in range(3):
        samples = positions[axis::3]
        low, high = min(samples), max(samples)
        if low-extents[axis] <= 0.5 and extents[axis+3]-high <= 0.5:
            continue
        bounds = []
        for face in subshapes(shape, TopAbs_FACE):
            box = shape_bounds(face)
            lower, upper = box[axis], box[axis+3]
            if low-lower > 0.5 or upper-high > 0.5:
                margin = _monotone_margin(face, axis)
                if margin is not None:
                    edges = [shape_bounds(edge) for edge in subshapes(face, TopAbs_EDGE)]
                    if edges:
                        lower = max(lower, min(edge[axis] for edge in edges) - margin)
                        upper = min(upper, max(edge[axis+3] for edge in edges) + margin)
            bounds.append((lower, upper))
        lower, upper = min(v[0] for v in bounds), max(v[1] for v in bounds)
        if lower <= low+1e-5 and upper >= high-1e-5:
            limits[axis], limits[axis+3] = lower, upper
    return tuple(limits)


if __name__ == "__main__":
    import io
    import sys
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape

    copy = TopoDS_Shape()
    BinTools.Read_s(copy, io.BytesIO(sys.stdin.buffer.read()))
    print(_integrate(copy, volume=False))
