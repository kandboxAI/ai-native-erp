"""产品展示名与前端构建使用同一套合并结果。"""
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
PROFILE = ROOT / "branding" / "profiles" / "cursor_brand_check.json"


def _node_branding(plugins):
    node = subprocess.run(
        ["node", "--input-type=module", "-e",
         "import {getProductBranding} from './product-branding.mjs';"
         "console.log(JSON.stringify(getProductBranding(JSON.parse(process.argv[1]))));",
         json.dumps(list(plugins))],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert node.returncode == 0, node.stderr
    return json.loads(node.stdout)


def test_backend_branding_matches_frontend_resolver():
    from app.framework.deployment import selected_plugin_keys
    from app.framework.product_branding import product_branding

    expected = _node_branding(selected_plugin_keys())
    actual = product_branding()
    assert actual["title"] == expected["title"]
    assert actual["mark"] == expected["mark"]


def test_deployment_profile_replaces_product_title(monkeypatch):
    from app.framework.deployment import selected_plugin_keys
    from app.framework.product_branding import _product_branding, product_branding

    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    PROFILE.write_text(json.dumps({
        "plugin_key": "mini",
        "branding": {"title": "示例企业", "mark": "示"},
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("ERP_BRANDING_PROFILE", "cursor_brand_check")
    _product_branding.cache_clear()
    try:
        expected = _node_branding(selected_plugin_keys())
        actual = product_branding()
        assert actual["title"] == expected["title"] == "示例企业"
        assert actual["mark"] == expected["mark"] == "示"
    finally:
        PROFILE.unlink(missing_ok=True)
        _product_branding.cache_clear()


def test_mini_labels_use_functional_name_and_keep_previous_company_name():
    from app.modules.dictionary.builtin_dicts import dict_item_previous_names
    from app.modules.mini.catalog import MENUS, MINIAPP_MENUS, MINIAPP_MENU_PREVIOUS_NAMES, PERMISSIONS
    from app.modules.mini.employee_portal_view import render_portal_html

    root = next(item for item in MENUS if item.key == "MiniRoot")
    assert root.name == "经营"
    assert root.previous_names == ("快盒",)
    access = next(item for item in PERMISSIONS if item.key == "mini:access")
    assert access.name == "访问经营"
    assert "访问快盒" in access.previous_names
    assert MINIAPP_MENUS[0].menu_name == "经营"
    assert MINIAPP_MENU_PREVIOUS_NAMES["mini_entry"] == ("快盒",)
    assert dict_item_previous_names()[("sys_module", "mini")] == ("快盒",)
    html = render_portal_html()
    assert "快盒" not in html
    assert "@@PRODUCT_TITLE@@" not in html


def test_unknown_branding_profile_is_rejected(monkeypatch):
    from app.framework.product_branding import _product_branding, product_branding

    monkeypatch.setenv("ERP_BRANDING_PROFILE", "missing_brand")
    _product_branding.cache_clear()
    with pytest.raises(ValueError, match="配置文件不存在"):
        product_branding()
    _product_branding.cache_clear()
