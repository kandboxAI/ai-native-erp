"""租户开通时补齐计薪参数，并幂等创建员工角色、菜单和开发环境预设账号。"""
from sqlmodel import select

from app.auth.login_email import resolve_employee_login_email
from app.core.config import get_settings
from app.framework.db.models import utc_now
from app.modules.menu.models import SysMenu
from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_menu.models import SysRoleMenu
from app.modules.role_permission.models import SysRolePermission
from app.modules.user_profile.provisioning import ensure_tenant_user

from . import repository
from .employee_mcp_models import EmployeeUser
from .models import SampleEmployee

ROLE_NO = "mini_employee"
ROLE_NAME = "员工"
PERMISSION_KEYS = ("mini:reimbursement:self", "mini:daily_report:self", "mini:task:self")
MENU_KEYS = (
    "MiniRoot",
    "MiniAiConnect",
    "MiniWages",
    "MiniPayroll",
    "MiniFunds",
    "MiniCashClaims",
    "MiniProjectManagement",
    "MiniDailyReport",
    "MiniProject",
    "MiniProjectSpace",
    "MiniTask",
)
PRESET_LOGIN = "employee"
PRESET_EMPLOYEE_NO = "E0001"
PRESET_EMPLOYEE_NAME = "预设员工"
PRESET_PASSWORD = "Demo@123456"


async def setup_tenant(session, ctx):
    if getattr(ctx, "root_org_id", None) is None:
        return
    actor = getattr(ctx, "admin_user_id", None)
    await repository.ensure_defaults(session, ctx.root_org_id, actor)
    await ensure_employee_role(session, actor)
    if get_settings().app_env.strip().lower() == "development":
        await ensure_preset_employee(session, ctx, actor)


async def ensure_employee_role(session, actor):
    """补齐员工角色、本人权限和已确认菜单。不收回管理员后来增加的授权。"""
    role = (await session.exec(select(SysRole).where(SysRole.role_no == ROLE_NO, SysRole.deleted_at.is_(None)))).first()
    if role is None:
        role = SysRole(
            role_no=ROLE_NO,
            role_name=ROLE_NAME,
            description="经营员工：本人报销、本人工资明细和本人日报",
            data_scope_code="self",
            is_active=True,
            created_by=actor,
            updated_by=actor,
        )
        session.add(role)
        await session.flush()
    permissions = list((await session.exec(select(SysPermission).where(
        SysPermission.permission_key.in_(PERMISSION_KEYS), SysPermission.deleted_at.is_(None)))).all())
    if set(PERMISSION_KEYS) - {item.permission_key for item in permissions}:
        raise ValueError("员工权限尚未写入目录，请先完成权限同步")
    granted = set((await session.exec(select(SysRolePermission.permission_id).where(SysRolePermission.role_id == role.id))).all())
    for permission in permissions:
        if permission.id not in granted:
            session.add(SysRolePermission(role_id=role.id, permission_id=permission.id, created_by=actor, updated_by=actor))
    menus = list((await session.exec(select(SysMenu).where(SysMenu.menu_key.in_(MENU_KEYS), SysMenu.deleted_at.is_(None)))).all())
    if set(MENU_KEYS) - {item.menu_key for item in menus}:
        raise ValueError("员工菜单尚未写入目录，请先完成菜单同步")
    granted_menus = set((await session.exec(select(SysRoleMenu.menu_id).where(SysRoleMenu.role_id == role.id))).all())
    for menu in menus:
        if menu.id not in granted_menus:
            session.add(SysRoleMenu(role_id=role.id, menu_id=menu.id, created_by=actor, updated_by=actor))
    await session.flush()
    return role


async def ensure_preset_employee(session, ctx, actor):
    """开发环境补一个可登录的员工。已有账号不改密码，已有名册和绑定不覆盖。"""
    email = resolve_employee_login_email(PRESET_LOGIN)
    user, person = await ensure_tenant_user(
        session,
        tenant_id=ctx.tenant.id,
        org_id=ctx.root_org_id,
        display_name=PRESET_EMPLOYEE_NAME,
        password=PRESET_PASSWORD,
        email=email,
        role_nos=[ROLE_NO],
        org_access_mode_code="primary_only",
        created_by=actor,
    )
    employee = (await session.exec(select(SampleEmployee).where(
        SampleEmployee.org_id == ctx.root_org_id,
        SampleEmployee.employee_no == PRESET_EMPLOYEE_NO,
        SampleEmployee.deleted_at.is_(None),
    ))).first()
    if employee is None:
        employee = SampleEmployee(
            org_id=ctx.root_org_id,
            party_id=person.party_id,
            personnel_type_code="internal",
            employee_no=PRESET_EMPLOYEE_NO,
            employment_status_code="active",
            created_by=actor,
            updated_by=actor,
        )
        session.add(employee)
        await session.flush()
    if employee.party_id != person.party_id:
        return
    binding = (await session.exec(select(EmployeeUser).where(
        EmployeeUser.user_id == user.id,
        EmployeeUser.deleted_at.is_(None),
        EmployeeUser.valid_to.is_(None),
    ))).first()
    employee_binding = (await session.exec(select(EmployeeUser).where(
        EmployeeUser.employee_id == employee.id,
        EmployeeUser.deleted_at.is_(None),
        EmployeeUser.valid_to.is_(None),
    ))).first()
    if binding is None and employee_binding is None:
        session.add(EmployeeUser(
            org_id=ctx.root_org_id,
            user_id=user.id,
            employee_id=employee.id,
            valid_from=utc_now(),
            created_by=actor,
            updated_by=actor,
        ))
        await session.flush()
