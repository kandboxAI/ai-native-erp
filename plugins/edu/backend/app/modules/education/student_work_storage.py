"""学生作品封面与作品资料的本地私有存储。"""

import hashlib
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.modules.education.settings import get_settings
from app.core.exceptions import AppException
from app.core.config import BASE_DIR

ReadChunk = Callable[[int], Awaitable[bytes]]


def storage_root() -> Path:
    configured = Path(get_settings().student_work_storage_dir)
    root = configured if configured.is_absolute() else BASE_DIR / configured
    return root.resolve()


def resolve_path(key: str) -> Path:
    root = storage_root()
    path = (root / key).resolve()
    if path != root and root not in path.parents:
        raise AppException("非法学生作品存储路径")
    return path


async def save(key: str, reader: ReadChunk, max_bytes: int) -> tuple[int, str]:
    """流式写入并计算 sha256；超限或为空时不留残file。"""
    target = resolve_path(key)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".uploading")
    size = 0
    digest = hashlib.sha256()
    try:
        with temporary.open("wb") as stream:
            while chunk := await reader(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise AppException(f"单个作品文件不能超过 {max_bytes // 1024 // 1024}MB")
                digest.update(chunk)
                stream.write(chunk)
        if not size:
            raise AppException("上传文件不能为空")
        temporary.replace(target)
        return size, digest.hexdigest()
    except Exception:
        temporary.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        raise


def delete(key: str) -> None:
    resolve_path(key).unlink(missing_ok=True)
