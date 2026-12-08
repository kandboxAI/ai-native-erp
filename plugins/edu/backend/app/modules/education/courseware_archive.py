"""课件目录 ZIP；逐个读取原件，归档写入临时磁盘文件。"""

import re
from collections import defaultdict
from io import BytesIO
from pathlib import PurePosixPath
from tempfile import TemporaryFile
from zipfile import ZipFile

from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

from app.modules.file.service import service as file_service


def folder_subtree(folders, root):
    children = defaultdict(list)
    for folder in folders:
        children[folder.parent_folder_id].append(folder)
    ordered = [root]
    for folder in ordered:
        ordered.extend(children[folder.id])
    return ordered


def archive_name(name):
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", name).strip(" .") or "未命名"
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]", safe.split(".", 1)[0], re.I):
        return f"_{safe}"
    return safe


def _entry_name(used, parent, name, *, is_file=False):
    name = archive_name(name)
    suffix = PurePosixPath(name).suffix if is_file else ""
    stem = name[:-len(suffix)] if suffix else name
    path = parent / name
    index = 2
    while str(path).casefold() in used:
        path = parent / f"{stem} ({index}){suffix}"
        index += 1
    used.add(str(path).casefold())
    return path


def _shared_jpeg(content):
    # 公开 ZIP 与已有 OSS 图片下载规则一致，不带原片 EXIF。
    with Image.open(BytesIO(content)) as image, BytesIO() as output:
        with ImageOps.exif_transpose(image).convert("RGB") as result:
            result.save(output, format="JPEG", quality=90)
        return output.getvalue()


async def build_folder_archive(session, folders, files, *, business_type, scene, public=False):
    target = TemporaryFile(mode="w+b")
    used = set()
    paths = {}
    try:
        with ZipFile(target, "w") as archive:
            for folder in folders:
                parent = paths.get(folder.parent_folder_id, PurePosixPath())
                path = paths[folder.id] = _entry_name(used, parent, folder.folder_name)
                archive.writestr(f"{path}/", b"")
            for row in files:
                file, content = await file_service.read_bound_for_ingest(
                    session, row.file_id, org_id=row.org_id, scene_code=scene,
                    business_type_code=business_type, business_id=row.id, lock=False,
                )
                name = file.original_file_name
                if public and file.storage_backend == "oss" and file.file_kind_code == "image":
                    content = await run_in_threadpool(_shared_jpeg, content)
                    name = PurePosixPath(name).stem + ".jpg"
                path = _entry_name(used, paths[row.folder_id], name, is_file=True)
                await run_in_threadpool(archive.writestr, str(path), content)
                del content
        size = target.tell()
        target.seek(0)
        return target, size
    except BaseException:
        target.close()
        raise
