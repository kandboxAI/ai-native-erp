"""应收与计费（L2 ``ar``）的默认角色授权。

约定与其它模块一致：``DEFAULTS[permission_key] = {role_no, ...}``，在租户开通/同步时补齐授权。
``role_no`` 取自 ``app/modules/system/demo_seed.py`` 的内置角色。

授权口径（对齐需求 87/88）：
- ``finance``（财务室，新增内置角色）：全部 ``ar_*`` 读写 —— 需求 87「仅财务有权登记缴费记录」；
- ``principal``（校长）：只读 + 报表；
- ``academic_office``（教务处）：只读 + 收费项目/标准/计费/账单的维护（收费计划），**不含收款登记**；
- 班主任与学生/家长不在本表内：他们对学费数据的可见性走 L3（``education:fee:view`` + ``related``/``self`` 数据范围），
  只到「本班/本人」粒度，不含全校收费总额（需求 88）。
"""

from sqlmodel import select

from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission

_FINANCE = {"finance"}
_READ = {"principal", "academic_office", "finance"}
_PLAN = {"academic_office", "finance"}
_ACCOUNTING_WRITE = {"finance"}

DEFAULTS = {
    # 收费账户
    "ar_account:list": _READ,
    "ar_account:manage": _ACCOUNTING_WRITE,
    # 收费项目（教务可维护收费计划所需的基础项）
    "ar_fee_item:list": _READ,
    "ar_fee_item:manage": _PLAN,
    # 收费标准
    "ar_fee_standard:list": _READ,
    "ar_fee_standard:manage": _PLAN,
    # 计费明细
    "ar_charge:list": _READ,
    "ar_charge:manage": _PLAN,
    # 账单
    "ar_bill:list": _READ,
    "ar_bill:manage": _PLAN,
    # 收款（需求 87：只有财务能登记/作废）
    "ar_payment:list": _READ,
    "ar_payment:manage": _ACCOUNTING_WRITE,
    # 退费（需求 86：财务处理）
    "ar_refund:list": _READ,
    "ar_refund:manage": _FINANCE,
    # 调整（减免等）
    "ar_adjustment:list": _READ,
    "ar_adjustment:manage": {"principal", "academic_office", "finance"},
    # 报表
    "ar_report:view": _READ,
    "ar_report:export": _READ,
}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    return None


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    del ctx
    permissions = (
        await session.exec(
            select(SysPermission).where(
                SysPermission.permission_key.in_(DEFAULTS),
                SysPermission.deleted_at.is_(None),
            )
        )
    ).all()
    roles = (
        await session.exec(
            select(SysRole).where(SysRole.deleted_at.is_(None), SysRole.is_active.is_(True))
        )
    ).all()
    existing = set((await session.exec(select(SysRolePermission.role_id, SysRolePermission.permission_id))).all())
    for permission in permissions:
        for role in roles:
            key = (role.id, permission.id)
            if role.role_no in DEFAULTS[permission.permission_key] and key not in existing:
                session.add(SysRolePermission(role_id=role.id, permission_id=permission.id))
                existing.add(key)
    await session.flush()
