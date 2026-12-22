"""来源插件登记下料需求适配器。仅在租户启用相应插件时提供业务能力。"""
from app.core.exceptions import AppException

_sources = {}


async def material_batches(session, key, org_id, *, source_ids=None, lot_ids=None):
    """只返回已授权来源工序或记账批次的领料信息，排除价格和供应商。"""
    from .repository import allocations
    if not source_ids and not lot_ids:
        return []
    return await allocations(session, key, org_id, source_ids=source_ids, lot_ids=lot_ids)


def register_source(provider):
    _sources[provider.key] = provider


def active_sources(user):
    return [p for p in _sources.values() if p.plugin in user.enabled_plugin_keys]


def source(user):
    active = active_sources(user)
    if len(active) != 1:
        raise AppException("请启用提供材料下料需求的业务插件", 409)
    return active[0]


async def drawing_package(session, sources):
    """按已通过业务范围校验的来源生成图纸包。"""
    from .service import _archive_drawings
    return await _archive_drawings(session, sources)


async def reminder_days(session, org_id):
    """供本租户的委外交期任务读取组织内供应商的提醒提前量。"""
    from .statement_repository import cycles
    return {row.supplier_id: row.notice_days for row in await cycles(session, org_id)}
