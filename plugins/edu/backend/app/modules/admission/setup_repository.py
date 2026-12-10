from sqlmodel import select

from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission
from app.modules.menu.models import SysMenu
from .catalog import PERMISSIONS


async def setup_catalog(session):
    permissions = {}
    for definition in PERMISSIONS:
        row = (await session.exec(select(SysPermission).where(SysPermission.permission_key == definition.key))).first()
        if row is None:
            row = SysPermission(permission_key=definition.key, permission_name=definition.name, module_code=definition.module_code)
            session.add(row)
        permissions[definition.key] = row
    await session.flush()
    for menu_key, prefix in (("AdmTeachers", "admission_teacher"), ("AdmApplicants", "admission_application"), ("AdmBrochures", "admission_campaign")):
        menu = (await session.exec(select(SysMenu).where(SysMenu.menu_key == menu_key))).first()
        if menu is None:
            continue
        # 旧菜单无接口权限；只补空绑定，保留学校自行配置的授权。
        if menu.permission_id is None:
            menu.permission_id = permissions[f"{prefix}:list"].id
        flex = dict(menu.flex_form or {})
        route = dict(flex.get("route") or {})
        meta = dict(route.get("meta") or {})
        meta.update(permissionPrefix=prefix, permissions=[f"{prefix}:list"])
        route["meta"] = meta
        flex["route"] = route
        menu.flex_form = flex
        session.add(menu)
    await session.flush()
    return permissions


async def initialize_default_grants(session):
    """首次开通时初始化招生默认授权；日常目录维护不补授。"""
    permissions = await setup_catalog(session)
    roles = (await session.exec(select(SysRole).where(SysRole.is_builtin.is_(True), SysRole.data_scope_code == "all", SysRole.is_active.is_(True), SysRole.deleted_at.is_(None)))).all()
    for role in roles:
        have = set((await session.exec(select(SysRolePermission.permission_id).where(SysRolePermission.role_id == role.id))).all())
        for permission in permissions.values():
            if permission.id not in have:
                session.add(SysRolePermission(role_id=role.id, permission_id=permission.id))
    # 已有「招生申请-新建」的角色一并补齐批量入学，避免菜单可见却接口 403
    enroll_perm = permissions["admission_enrollment:create"]
    app_create = permissions.get("admission_application:create")
    if app_create is not None:
        role_ids = set(
            (await session.exec(select(SysRolePermission.role_id).where(SysRolePermission.permission_id == app_create.id))).all()
        )
        for role_id in role_ids:
            have = (
                await session.exec(
                    select(SysRolePermission.id).where(
                        SysRolePermission.role_id == role_id,
                        SysRolePermission.permission_id == enroll_perm.id,
                    )
                )
            ).first()
            if have is None:
                session.add(SysRolePermission(role_id=role_id, permission_id=enroll_perm.id))
    await session.flush()
