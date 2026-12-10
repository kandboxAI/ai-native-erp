"""工单来源扩展：来源模块提供筛选条件与事务内状态投影，不反向导入业务模块。"""

from collections.abc import Awaitable, Callable
from typing import Any

from app.core.exceptions import AppException

_sources: dict[str, tuple[str, Callable[[], Any]]] = {}
_change_handlers: list[Callable[..., Awaitable[None]]] = []
_file_readers: list[Callable[..., Awaitable[bool]]] = []


def register_source(key: str, label: str, condition: Callable[[], Any]) -> None:
    _sources[key] = (label, condition)


def source_options() -> list[dict[str, str]]:
    return [{"value": key, "label": item[0]} for key, item in _sources.items()]


def source_condition(key: str) -> Any:
    if key not in _sources:
        raise AppException("无效的工单来源", status_code=422)
    return _sources[key][1]()


def register_change_handler(handler: Callable[..., Awaitable[None]]) -> None:
    if handler not in _change_handlers:
        _change_handlers.append(handler)


async def publish_change(session, row, user) -> None:
    """与工单共用事务；投影失败回滚整个动作，禁止吞掉状态同步错误。"""
    for handler in _change_handlers:
        await handler(session, row, user)


def register_file_reader(reader: Callable[..., Awaitable[bool]]) -> None:
    if reader not in _file_readers:
        _file_readers.append(reader)


async def can_read_source_files(session, user, order_id, org_id) -> bool:
    for reader in _file_readers:
        if await reader(session, order_id, user, org_id):
            return True
    return False
