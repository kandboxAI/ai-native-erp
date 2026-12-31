"""独立进程入口。只读取任务目录内的一份原件，不依赖 ERP 会话。"""
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import zlib


def nx_transmit(data: bytes) -> bytes:
    """仅接收 NX SPLMSSTR 中带单一完整 transmit 的已验证布局。

    格式参考 cadmpeg 的 Siemens NX 说明（CC BY 4.0）：
    https://github.com/cadmpeg/cadmpeg/blob/main/docs/formats/siemens_nx.md
    """
    if not data.startswith(b"SPLMSSTR") or data[25:31] != b"HEADER":
        raise ValueError("unsupported PRT")
    footer = int.from_bytes(data[17:23], "little")
    if data[footer:footer + 6] != b"FOOTER":
        raise ValueError("invalid directory")
    pos = 35
    entries = {}
    count, = struct.unpack_from("<I", data, 31)
    if not 0 < count <= 4096:
        raise ValueError("invalid directory count")
    for _ in range(count):
        size, = struct.unpack_from("<I", data, pos)
        pos += 4
        name = data[pos:pos + size]
        if not 6 <= size <= 128 or not name.startswith(b"/Root/") or name in entries:
            raise ValueError("invalid directory entry")
        pos += size
        entries[name] = struct.unpack_from("<QQ", data, pos)
        pos += 16
    offset, size = entries[b"/Root/UG_PART/UG_PART"]
    if offset < pos or size < 136 or offset + size > footer:
        raise ValueError("invalid part bounds")
    payload = data[offset:offset + size]
    # 仅支持目录中的单一主几何。拒绝增量历史和多个候选体，不扫描猜测缓存对象。
    words = struct.unpack_from("<34I", payload)
    if (words[:6] != (2, 6, 10, 1, 1, 136) or words[23:25] != (9, 10)
            or words[26:30] != (0, 38, 5, 5) or words[30] != size - 2):
        raise ValueError("unsupported NX part index")
    start = words[25]
    if not 136 <= start <= size - 33:
        raise ValueError("invalid wrapper")
    marker, length, code, version, reserved = struct.unpack_from("<IIIHI", payload, start)
    if marker >> 30 != 3 or (code, version, reserved) != (37, 4, 0):
        raise ValueError("unsupported NX segment")
    body = start + 33 + (marker & 0x3fffffff)
    header = payload[start + 33:body]
    if (body + length > size or b"FORMAT=binary;" not in header or b"GUISE=transmit;" not in header
            or payload.count(b"**PARASOLID") != 1):
        raise ValueError("ambiguous NX payload")
    decoder = zlib.decompressobj()
    result = decoder.decompress(payload[body:body + length], 128 * 1024**2)
    if not decoder.eof or decoder.unused_data or not result.startswith(b"PS"):
        raise ValueError("incomplete Parasolid body")
    return result


def convert(source: Path, target: Path, max_bytes: int) -> None:
    from sldprt.load import load_model
    from sldprt.step import write_step

    if source.stat().st_size > max_bytes:
        raise ValueError("input too large")
    with TemporaryDirectory(dir=target.parent) as tmp:
        if source.suffix.lower() == ".prt":
            part = Path(tmp) / "body.x_b"
            part.write_bytes(nx_transmit(source.read_bytes()))
            source = part
        model = load_model(source)
        step = Path(tmp) / "part.step"
        report = write_step(model, step, name="Part")
        if (not 1 <= report.bodies <= 128 or report.sheets or report.skipped_bodies or report.skipped_surfaces
                or report.skipped_curves or report.skipped_topology or not report.faces):
            raise ValueError("incomplete or excessive bodies")
        step.replace(target)


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3, 2 * 1024**3))
        resource.setrlimit(resource.RLIMIT_FSIZE, (200 * 1024**2, 200 * 1024**2))
    try:
        convert(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]))
    except Exception:
        sys.exit(2)
