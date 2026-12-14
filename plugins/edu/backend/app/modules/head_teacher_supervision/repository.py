"""班主任监督点位仓储。

分成两层维护，各管各的：

- **点位清单**（名称/地点/巡查时间）写在本模块的 ``CHECKPOINTS`` 里，属于业务定义；
- **点位与 ICC 视频通道的绑定**放在 ``ICC_CHECKPOINT_BINDING_FILE`` 指向的 JSON 文件里，
  由 ``python -m app.modules.head_teacher_supervision.icc.discover`` 生成模板、现场人工校准后填回。

绑定文件不存在或未填通道码时，该点位保持 ``channel_code=None``，
看板显示「未配置」而不是报错——学校还没接 ICC 时也能正常打开页面。

支持两种写法（``device_code`` 可省略，缺省时取 ``channel_code`` 第一个 ``$`` 之前的部分）::

    {
      "early_exercise": {"channel_code": "1000014$1$0$0"},
      "morning_reading": {"device_code": "1000015", "channel_code": "1000015$1$0$1"}
    }

或等价的数组写法::

    [{"id": "early_exercise", "channel_code": "1000014$1$0$0"}]
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from .icc.config import get_icc_settings
from app.core.exceptions import AppException

from .schemas import CameraConfiguration

logger = logging.getLogger(__name__)

# 校内五个巡查点位（早操到岗 → 晚就寝）。
CHECKPOINTS: tuple[CameraConfiguration, ...] = (
    CameraConfiguration(
        id="early_exercise",
        checkpoint_name="早操到岗",
        location="主席台",
        checkpoint_time="06:55",
    ),
    CameraConfiguration(
        id="morning_reading",
        checkpoint_name="早读巡查",
        location="教学楼 5 楼",
        checkpoint_time="08:05",
    ),
    CameraConfiguration(
        id="break_exercise",
        checkpoint_name="课间操到岗",
        location="主席台",
        checkpoint_time="10:05",
    ),
    CameraConfiguration(
        id="afternoon_arrival",
        checkpoint_name="下午到岗",
        location="办公室",
        checkpoint_time="14:20",
    ),
    CameraConfiguration(
        id="night_bedtime",
        checkpoint_name="晚就寝",
        location="男生宿舍 6 楼",
        checkpoint_time="21:30",
    ),
)

# mtime 缓存，避免每次请求都读盘。
_BINDING_CACHE: tuple[Path, int, dict[str, dict[str, str]]] | None = None


def binding_file_path() -> Path:
    return get_icc_settings().icc_binding_path()


def _clean(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _normalize_entry(entry: object) -> dict[str, str]:
    """把一条绑定记录规整成 {device_code, channel_code}。"""
    channel_code: str | None = None
    device_code: str | None = None
    if isinstance(entry, str):
        channel_code = _clean(entry)
    elif isinstance(entry, dict):
        channel_code = _clean(entry.get("channel_code") or entry.get("channelCode"))
        device_code = _clean(entry.get("device_code") or entry.get("deviceCode"))
    if not channel_code:
        return {}
    if not device_code:
        # 通道编码形如 1000014$1$0$0，第一个 $ 之前就是设备编码。
        device_code = channel_code.split("$", 1)[0] or None
    binding = {"channel_code": channel_code}
    if device_code:
        binding["device_code"] = device_code
    return binding


def _normalize_bindings(raw: object) -> dict[str, dict[str, str]]:
    bindings: dict[str, dict[str, str]] = {}
    if isinstance(raw, dict):
        for key, entry in raw.items():
            if not isinstance(key, str):
                continue
            binding = _normalize_entry(entry)
            if binding:
                bindings[key.strip()] = binding
    elif isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            key = _clean(entry.get("id") or entry.get("checkpoint_id"))
            binding = _normalize_entry(entry)
            if key and binding:
                bindings[key] = binding
    return bindings


def load_bindings() -> dict[str, dict[str, str]]:
    """读取并缓存点位绑定；文件缺失或损坏时返回空表（不影响页面打开）。"""
    global _BINDING_CACHE
    path = binding_file_path()
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        _BINDING_CACHE = None
        return {}
    if _BINDING_CACHE is not None and _BINDING_CACHE[:2] == (path, mtime):
        return _BINDING_CACHE[2]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("ICC 点位绑定文件无法解析：%s", path, exc_info=True)
        return {}
    bindings = _normalize_bindings(raw)
    _BINDING_CACHE = (path, mtime, bindings)
    logger.info("已加载 %d 条 ICC 点位绑定（%s）", len(bindings), path)
    return bindings


def list_camera_configurations() -> list[CameraConfiguration]:
    """点位清单，已合并绑定文件里的通道信息。"""
    bindings = load_bindings()
    if not bindings:
        return list(CHECKPOINTS)
    merged: list[CameraConfiguration] = []
    for checkpoint in CHECKPOINTS:
        binding = bindings.get(checkpoint.id)
        merged.append(
            checkpoint.model_copy(update=binding) if binding else checkpoint
        )
    return merged


def require_camera(camera_id: str) -> CameraConfiguration:
    camera = next(
        (item for item in list_camera_configurations() if item.id == camera_id), None
    )
    if camera is None:
        raise AppException("监控点位不存在", 404)
    return camera


def write_binding_template(
    path: Path, channels: list[dict[str, object]] | None = None
) -> None:
    """生成/刷新绑定文件模板：保留已有绑定，仅为缺失点位补占位项。"""
    existing = load_bindings()
    payload: dict[str, object] = {}
    for checkpoint in CHECKPOINTS:
        binding = existing.get(checkpoint.id)
        if binding:
            payload[checkpoint.id] = binding
        else:
            payload[checkpoint.id] = {
                "channel_code": "",
                "note": f"{checkpoint.checkpoint_name}（{checkpoint.location}）",
            }
    if channels:
        payload["_available_channels"] = channels
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    global _BINDING_CACHE
    _BINDING_CACHE = None
