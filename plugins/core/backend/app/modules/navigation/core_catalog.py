"""Core navigation declarations shared by the catalog and its plugin extensions."""

import json
from pathlib import Path

from app.framework.catalog import MenuDef


CORE_MENUS = tuple(
    MenuDef(**item)
    for item in json.loads(Path(__file__).with_name("core_catalog.json").read_text(encoding="utf-8"))
)
CORE_MENU_KEYS = frozenset(item.key for item in CORE_MENUS)
