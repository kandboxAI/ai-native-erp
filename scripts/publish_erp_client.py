"""将 Linux 服务器上已上传的 ERP 桌面安装包登记到网页下载清单。"""

from __future__ import annotations

import argparse
from datetime import date
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile


MANIFEST = "assistant-releases.json"
VERSION = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
PACKAGE_EXTENSIONS = {
    "win_x64": {".exe", ".msi"},
    "mac_arm64": {".dmg", ".zip"},
    "mac_x64": {".dmg", ".zip"},
}


def read_manifest(path: Path) -> dict:
    if not path.exists():
        return {"releases": []}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("releases"), list):
        raise ValueError("已有清单缺少 releases 数组，请检查后再发布")
    seen = set()
    for row in data["releases"]:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("version"), str)
            or not row["version"].strip()
            or not isinstance(row.get("downloads", {}), dict)
            or row["version"] != row["version"].strip()
            or row["version"] in seen
        ):
            raise ValueError("已有清单包含格式错误或重复的版本，请检查后再发布")
        seen.add(row["version"])
    return data


def write_manifest(path: Path, data: dict) -> None:
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    temporary = None
    try:
        with NamedTemporaryFile(
            dir=path.parent, prefix=f".{MANIFEST}.", suffix=".tmp", mode="w",
            encoding="utf-8", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            os.fchmod(stream.fileno(), mode)
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def publish(args: argparse.Namespace) -> tuple[Path, str, bool]:
    if not VERSION.fullmatch(args.version):
        raise ValueError("版本须形如 1.0.0 或 1.0.0-rc.1")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.file):
        raise ValueError("请填写安装包文件名，使用英文字母、数字、点、横线或下划线")
    if Path(args.file).suffix.lower() not in PACKAGE_EXTENSIONS[args.platform]:
        raise ValueError(f"安装包扩展名与平台 {args.platform} 不匹配")

    root = args.root.resolve(strict=True)
    downloads = root / "downloads"
    package = downloads / args.file
    if not package.resolve().is_relative_to(downloads) or not package.is_file() or not package.stat().st_size:
        raise ValueError(f"请先完整上传安装包到 {package}")
    relative_url = f"downloads/{args.file}"

    path = root / MANIFEST
    # 每次加读写锁后再加载现有版本，避免多个平台同时发布时相互覆盖。
    with (root / f".{MANIFEST}.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = read_manifest(path)
        release = next((row for row in data["releases"] if row["version"] == args.version), None)
        if release is None:
            release = {"version": args.version}
            data["releases"].insert(0, release)
        previous = release.copy()
        release.update(
            released_at=args.released_at.isoformat() if args.released_at else release.get("released_at", date.today().isoformat()),
            notes=args.note if args.note is not None else release.get("notes", []),
            downloads={**release.get("downloads", {}), args.platform: relative_url},
        )
        if release == previous:
            return path, relative_url, False
        write_manifest(path, data)
    return path, relative_url, True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="站点客户端发布目录，包含 downloads/")
    parser.add_argument("--version", required=True, help="桌面安装包版本，例如 1.0.0")
    parser.add_argument("--platform", required=True, choices=PACKAGE_EXTENSIONS)
    parser.add_argument("--file", required=True, help="已上传到 downloads/ 的安装包文件名")
    parser.add_argument("--released-at", type=date.fromisoformat, help="发布日期 YYYY-MM-DD")
    parser.add_argument("--note", action="append", help="更新日志，可多次填写")
    args = parser.parse_args(argv)
    try:
        path, url, changed = publish(args)
    except (OSError, ValueError) as error:
        print(f"客户端发布已停止：{error}", file=sys.stderr)
        return 1
    result = "已发布" if changed else "已登记"
    print(f"{result} {args.version} {args.platform}：{url}\n版本清单：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
