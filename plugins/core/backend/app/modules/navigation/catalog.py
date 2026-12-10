"""L1 navigation and selected plugin navigation extensions."""

from app.framework.catalog import iter_module_attr

from .core_catalog import CORE_MENU_KEYS, CORE_MENUS


MENUS = list(CORE_MENUS)
for module in iter_module_attr("navigation_catalog"):
    MENUS.extend(module.MENUS)
