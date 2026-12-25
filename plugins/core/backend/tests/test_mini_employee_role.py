"""员工预设角色只引用经营目录里已声明的权限和菜单。"""
from app.modules.mini.catalog import MENUS, PERMISSIONS
from app.modules.mini.tenant_setup import MENU_KEYS, PERMISSION_KEYS, ROLE_NO


def test_employee_role_uses_declared_catalog():
    menu_keys = {item.key for item in MENUS}
    permission_keys = {item.key for item in PERMISSIONS}
    assert ROLE_NO == "mini_employee"
    assert set(PERMISSION_KEYS) <= permission_keys
    assert set(MENU_KEYS) <= menu_keys
    assert "mini:access" not in PERMISSION_KEYS
    assert "mini:task:self" in PERMISSION_KEYS
    assert "MiniTask" in MENU_KEYS
    assert {"MiniProject", "MiniProjectSpace"} <= set(MENU_KEYS)
    assert "MiniHome" not in MENU_KEYS
    menus = {item.key: item for item in MENUS}
    assert "mini:task:self" in menus["MiniTask"].default_permissions_any
    assert "mini:task:self" in menus["MiniProject"].default_permissions_any
