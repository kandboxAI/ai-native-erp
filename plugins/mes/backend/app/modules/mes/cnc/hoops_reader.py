"""HOOPS Exchange 本地直读。只接收几何参数和三角形，不将 SDK 或密钥加载到服务进程。"""

from collections import Counter
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .cancellation import check_cancelled, run_process
from .mesh_input import MAX_FACES as MAX_TRIANGLES
from .native_cad import ConversionError, extension, tool_environment
from .step_topology import MAX_FACES


def _feature(number, kind, values):
    base = {"id": f"face-{number}", "face_ids": [number]}
    if not all(math.isfinite(x) for x in values):
        raise ValueError("曲面参数无效")
    if kind == "plane":
        return dict(base, type="plane", label=f"平面 {number}")
    if kind == "cylinder":
        diameter, x, y, z = values
        if diameter > 0 and math.isclose(math.hypot(x, y, z), 1, abs_tol=1e-5):
            return dict(base, type="cylinder_candidate", diameter=round(diameter, 6),
                        axis_direction=[round(v, 6) for v in (x, y, z)],
                        label=f"圆柱面候选 Ø{diameter:.3f}", note="圆柱面不能直接视为孔或加工工序。")
    if kind == "cone":
        angle = math.degrees(values[0])
        if 0 < angle < 90:
            return dict(base, type="cone_candidate", semi_angle_degrees=round(angle, 6),
                        label=f"圆锥面候选 {angle:.3f}° 半角")
    if kind == "torus":
        major, minor = values
        if major > 0 and minor > 0:
            return dict(base, type="torus_candidate", major_radius=round(major, 6),
                        minor_radius=round(minor, 6), label=f"圆环曲面候选 R{minor:.3f}")
    return dict(base, type="other_surface", label=f"其他曲面 {number}")


def _read_result(folder: Path, item: dict, output: Path) -> dict:
    import numpy as np

    metadata = folder / "part.json"
    mesh = folder / "mesh.bin"
    if metadata.is_symlink() or mesh.is_symlink() or metadata.stat().st_size > 4 * 1024**2:
        raise ValueError("无效模型结果")
    data = json.loads(metadata.read_text("utf8"))
    volume, area = data["volume"], data["area"]
    if not all(math.isfinite(value) and round(value, 6) > 0 for value in (volume, area)):
        raise ValueError("实体属性无效")
    if not 0 < len(data["faces"]) <= MAX_FACES:
        raise ValueError("面数量无效")
    counts, features, surfaces = [], [], Counter()
    for i, (n, kind, *values) in enumerate(data["faces"], start=1):
        if type(n) is not int or n <= 0 or kind not in {"plane", "cylinder", "torus", "cone", "other"}:
            raise ValueError("三维面记录无效")
        counts.append(n)
        surfaces["GeomAbs_" + kind.title()] += 1
        features.append(_feature(i, kind, values))
    triangles = sum(counts)
    if triangles > MAX_TRIANGLES or mesh.stat().st_size != triangles * 9 * 8:
        raise ValueError("网格大小异常")
    xyz = np.fromfile(mesh, dtype="<f8").reshape(-1, 3, 3)
    if not np.isfinite(xyz).all():
        raise ValueError("网格坐标异常")
    points = xyz.reshape(-1, 3)
    bounds = np.ptp(points, axis=0).round(6)
    if not np.isfinite(bounds).all() or bounds.min() <= 0:
        raise ValueError("包围盒异常")
    # 不用网格替代实体计价。用三角片独立核验单位、变换与实体属性的一致性。
    with np.errstate(over="raise", invalid="raise"):
        crosses = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
        mesh_area = np.linalg.norm(crosses, axis=1).sum() / 2
        mesh_volume = abs(np.einsum("ij,ij->", xyz[:, 0] - points.mean(axis=0), crosses)) / 6
    if not (math.isclose(volume, mesh_volume, rel_tol=0.02) and math.isclose(area, mesh_area, rel_tol=0.02)):
        raise ValueError("实体与网格不一致")
    check_cancelled()
    mesh_name = f"{item['id']}-mesh.json"
    ids = np.repeat(np.arange(1, len(counts) + 1), counts)
    with (output / mesh_name).open("w", encoding="utf8") as stream:
        stream.write('{"positions":[')
        flat = xyz.ravel()
        for offset in range(0, flat.size, 90000):
            check_cancelled()
            if offset:
                stream.write(",")
            stream.write(json.dumps(flat[offset:offset + 90000].round(6).tolist(), separators=(",", ":"))[1:-1])
        stream.write('],"face_ids":')
        json.dump(ids.tolist(), stream, separators=(",", ":"))
        stream.write("}")
    fmt = item["kind"] if item["kind"] in ("step", "iges") else extension(item["name"])
    result = {
        "geometry": {
            "file_id": item["id"], "source": "hoops_direct", "converter": "hoops_exchange",
            "format": fmt, "units": "mm", "solid_count": 1, "bounds": bounds.tolist(),
            "volume_mm3": round(volume, 6), "area_mm2": round(area, 6),
            "face_count": len(counts), "surface_counts": dict(surfaces), "mesh": mesh_name,
            "features": features, "pmi_extracted": False,
            "note": "体积、表面积来自实体，包围盒取自高精度网格。曲面候选仅供定位，请按图纸复核。",
        }
    }
    # 独立存放，避免将模型中的自由文本纳入发给模型服务的几何摘要。
    material = " ".join(data.get("material", "").split())[:120]
    density = data.get("density", 0)
    if material or (math.isfinite(density) and density > 0):
        result["cad_material"] = {"name": material, "density_kg_m3": density if math.isfinite(density) and density > 0 else None}
    return result


def read_model(executable: Path, item: dict, output: Path, timeout: int) -> dict:
    source = Path(item["path"])
    try:
        with TemporaryDirectory(dir=output, prefix="cad-") as temp:
            folder = Path(temp)
            run_process(
                [str(executable), str(source.resolve()), str(folder.resolve())],
                cwd=folder, env=tool_environment(), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=timeout,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            return _read_result(folder, item, output)
    except subprocess.CalledProcessError as exc:
        message = {2: "运行库或授权不可用", 4: "未取得单一闭合实体", 5: "模型单位或变换无法确认"}.get(
            exc.returncode, "无法读取此模型")
        raise ConversionError(message) from exc
    except subprocess.TimeoutExpired as exc:
        raise ConversionError("解析超时") from exc
    except (ImportError, OSError, ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
        raise ConversionError("未取得可核验的几何结果") from exc
