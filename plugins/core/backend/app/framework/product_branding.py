"""解析与管理端构建相同的产品展示名。

公司名来自部署展示方案，不写进插件源码。未选择方案时使用 ``product-branding.json`` 的公共默认值。
方案文件位于 ``branding/profiles/<名称>.json``，由进程环境变量 ``ERP_BRANDING_PROFILE`` 选择。
"""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path

from app.framework.deployment import selected_plugin_keys
from app.framework.plugin_manifest import builtin_plugin_manifests

_REPO = Path(__file__).resolve().parents[5]
_PROFILE_NAME = re.compile(r"[a-z][a-z0-9_]*\Z")
_FALLBACK = {"title": "综合管理系统", "mark": "管"}


def product_branding() -> dict[str, str]:
    """返回当前部署的产品名称和字标。同一方案在进程内只读取一次，调整后需重启。"""

    selected = os.environ.get("ERP_BRANDING_PROFILE")
    return dict(_product_branding(None if selected is None else selected))


@lru_cache(maxsize=8)
def _product_branding(selected: str | None) -> dict[str, str]:
    definitions = json.loads((_REPO / "product-branding.json").read_text(encoding="utf-8"))
    if not isinstance(definitions, dict) or isinstance(definitions, list):
        raise ValueError("product-branding.json 格式无效")
    if "profiles" in definitions:
        raise ValueError("展示方案放在 branding/profiles/<名称>.json，通过 ERP_BRANDING_PROFILE 选择")
    default = definitions.get("default")
    if not isinstance(default, dict) or not _text(default, "title"):
        raise ValueError("default: branding 展示配置无效")
    if selected is None:
        file_selected = definitions.get("selected_profile")
        selected = file_selected if isinstance(file_selected, str) else None
    if selected is not None and (selected == "null" or not _PROFILE_NAME.fullmatch(selected)):
        raise ValueError("ERP_BRANDING_PROFILE 或 selected_profile 必须是小写 snake_case 配置名称")

    frontends = {}
    for manifest in builtin_plugin_manifests():
        if manifest.frontend_manifest != "frontend.json":
            continue
        document = json.loads((_REPO / "plugins" / manifest.key / "frontend.json").read_text(encoding="utf-8"))
        branding = document.get("branding") if isinstance(document, dict) else None
        frontends[manifest.key] = branding if isinstance(branding, dict) else None
    overrides = {}
    for key, value in definitions.items():
        if key in {"default", "selected_profile"}:
            continue
        if key not in frontends:
            raise ValueError(f"品牌覆盖引用未知插件：{key}")
        if not isinstance(value, dict):
            raise ValueError(f"{key}: branding 展示配置无效")
        overrides[key] = value

    profile = _read_profile(selected) if selected else None
    if profile is not None and profile["plugin_key"] not in frontends:
        raise ValueError(f"客户展示方案无效：{selected}")
    active = tuple(key for key in selected_plugin_keys() if key != "default")
    applicable = profile if profile is not None and profile["plugin_key"] in active else None
    candidates = [key for key in active if frontends.get(key) or key in overrides]
    key = applicable["plugin_key"] if applicable is not None else (candidates[0] if len(candidates) == 1 else None)

    title, mark = _FALLBACK["title"], _FALLBACK["mark"]
    title, mark = _apply(title, mark, default)
    if key is not None:
        title, mark = _apply(title, mark, frontends.get(key))
        title, mark = _apply(title, mark, overrides.get(key))
    if applicable is not None:
        title, mark = _apply(title, mark, applicable["branding"])
    return {"title": title, "mark": mark}


def _read_profile(name: str) -> dict:
    path = (_REPO / "branding" / "profiles" / f"{name}.json").resolve()
    if not path.is_relative_to((_REPO / "branding" / "profiles").resolve()):
        raise ValueError(f"客户展示方案 {name} 的文件不能通过链接指向项目外")
    try:
        source = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ValueError(f"客户展示方案 {name} 的配置文件不存在：branding/profiles/{name}.json") from exc
    try:
        document = json.loads(source)
    except json.JSONDecodeError as exc:
        raise ValueError(f"客户展示方案 {name} 的配置文件不是有效 JSON：branding/profiles/{name}.json") from exc
    if (
        not isinstance(document, dict)
        or set(document) != {"branding", "plugin_key"}
        or not isinstance(document["plugin_key"], str)
        or not isinstance(document["branding"], dict)
    ):
        raise ValueError(f"客户展示方案无效：{name}")
    return document


def _apply(title: str, mark: str, branding: dict | None) -> tuple[str, str]:
    if not branding:
        return title, mark
    if "title" in branding:
        title = _text(branding, "title")
    if "mark" in branding:
        mark = _text(branding, "mark")
    return title, mark


def _text(branding: dict, field: str) -> str:
    value = branding.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("branding 展示配置无效")
    return value
