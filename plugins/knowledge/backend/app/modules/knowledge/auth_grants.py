"""补充本人知识库、岗位和业务知识的功能权限。"""
from .catalog import PERSONAL_PERMISSION
from .position_repository import has_account_binding
from .business_scope import providers


async def permission_scopes(session, user, *, enabled_plugin_keys=()):
    personal = {PERSONAL_PERMISSION: "self"}
    if await has_account_binding(session, user.id, user.org_id):
        return {**personal, "knowledge:read": "organization", "knowledge:contribute": "organization"}
    for provider in providers("BASE_PERMISSION_SCOPES").values():
        if await provider(session, user, enabled_plugin_keys=enabled_plugin_keys):
            return {**personal, "knowledge:read": "organization", "knowledge:contribute": "organization"}
    for provider in providers("BASE_READ_PERMISSION_SCOPES").values():
        if await provider(session, user, enabled_plugin_keys=enabled_plugin_keys):
            return {**personal, "knowledge:read": "organization"}
    return personal
