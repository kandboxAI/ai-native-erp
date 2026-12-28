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
    BRepBndLib.AddOptimal_s(shape, box)
    return (*box.CornerMin().Coord(), *box.CornerMax().Coord())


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
    check = BRepCheck_Analyzer(candidate)
    bad_faces = [TopoDS.Face(face) for face in subshapes(candidate, TopAbs_FACE) if not check.IsValid(face)]
    if len(bad_faces) != 1:
        return None
    face = bad_faces[0]
    if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane or not _self_intersecting_wire(face):
        return None

    reshape = ShapeBuild_ReShape()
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
    if (
        repaired.IsNull() or repaired.ShapeType() != TopAbs_SOLID
        or not BRepCheck_Analyzer(repaired).IsValid()
        or sum(1 for _ in subshapes(repaired, TopAbs_FACE)) != face_count
    ):
        return None

    exterior_stable = all(
        math.isclose(previous, current, abs_tol=MAX_BOUND_SHIFT_MM, rel_tol=0)
        for previous, current in zip(shape_bounds(solid), shape_bounds(repaired), strict=True)
    )
    properties_stable = all(
        math.isfinite(previous) and math.isfinite(current) and abs(previous) > 0
        and math.isclose(previous, current, rel_tol=MAX_PROPERTY_DRIFT)
        for previous, current in zip(solid_properties(solid), solid_properties(repaired), strict=True)
    )
    return repaired if exterior_stable and properties_stable else None


def recover_step_solid(solid):
    """仅处理已经有一个闭壳实体的 STEP；计价继续要求通过完整拓扑检查。"""
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopAbs import TopAbs_FACE

    face_count = sum(1 for _ in subshapes(solid, TopAbs_FACE))
    if not face_count or face_count > MAX_FACES or not _closed_shells(solid):
        raise ValueError("STEP 未取得可预览的单一闭壳实体，请检查缺面或多实体")
    if BRepCheck_Analyzer(solid).IsValid():
        return solid, True, "已从 STEP 中提取并验证唯一实体，其他独立曲面未参与预览或报价。"
    try:
        repaired = _repair_planar_wire(solid, face_count)
    except (RuntimeError, ValueError):
        repaired = None
    if repaired is not None:
        return repaired, True, REPAIRED_WARNING
    return solid, False, PREVIEW_WARNING
