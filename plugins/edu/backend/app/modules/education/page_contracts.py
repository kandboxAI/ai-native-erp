"""旧页面与教务通用接口的绑定清单，不判定其他业务接口的实现状态。"""

from app.framework.page_contracts import PageContract

from .import_excel import IMPORT_SPECS
from .repository import ENTITY_SPECS
from app.modules.finance_demo.service import capabilities as finance_capabilities
from app.modules.finance_demo.specs import SPECS as FINANCE_ENTITIES


# 仅表示这些旧页面没有绑定到 ENTITY_SPECS；不是“待开发”或业务实现白名单。
# 后续先核对独立 API/Service 是否存在。缺少业务实现时只记录，不在插件化任务中补写。
_UNBOUND_PAGE_ENTITIES = (
    "studentBatch",
    "salesInvoice", "salesOrder",
)
UNBOUND_ENTITIES = {
    key: "当前页面尚未绑定可用的数据接口，现有界面与业务代码已保留。"
    for key in _UNBOUND_PAGE_ENTITIES
}
# 已发布菜单可能仍保存这些旧名称；映射到同一业务对象，不创建另一套表。
# feeCategory 已独立对接收费项目，不能再映射到收费标准 feeStructure。
ENTITY_ALIASES = {"academicTerm": "term", "studentGroup": "class"}
# 招生拥有独立 CRUD/API，由页面适配器调用，不挤入教务基础实体注册表。
ADMISSION_ENTITIES = {
    "studentApplicant": "admission_application",
    "studentAdmission": "admission_campaign",
    "admissionsTeacher": "admission_teacher",
}
# 已存在的独立财务 API，由前端 feeBacked 适配器接入。
FEE_PAGE_PERMISSIONS = {
    "fees": ("education:fee:view",),
    "paymentRecord": ("education:fee:view",),
    "feeCategory": ("ar_fee_item:list",),
    "feeStructure": ("ar_fee_standard:list",),
    "feeSchedule": ("education:fee:plan",),
    "refundRecord": ("ar_refund:list",),
}
PAGE_CONTRACTS = [PageContract(
    component="education/list/index",
    selector_key="entity",
    ready_values=frozenset({*ENTITY_SPECS, *ADMISSION_ENTITIES, *FEE_PAGE_PERMISSIONS, *FINANCE_ENTITIES}),
    unbound_values=UNBOUND_ENTITIES,
    aliases=ENTITY_ALIASES,
)]


def page_capabilities(permissions) -> dict:
    """只声明已注册实体及当前身份允许的操作；接口仍独立鉴权。"""
    entities = {}
    from .student_major_service import permission_for
    for key, spec in ENTITY_SPECS.items():
        writable = key not in {"attendanceSession", "attendanceRecord"}
        actions = [action for action in ("list", "detail", "create", "update", "delete")
                   if permission_for(spec, action, permissions) in permissions
                   and (action in {"list", "detail"} or writable)
                   and not (key == "studentMajor" and action in {"create", "delete"})]
        can_import = key in IMPORT_SPECS and permission_for(spec, "import", permissions) in permissions and permission_for(spec, "update" if key == "studentMajor" else "create", permissions) in permissions
        entities[key] = {"status_code": "ready", "permission_prefix": spec.permission_prefix,
                         "actions": actions, "can_import": can_import}
    entities.update({key: {"status_code": "unbound", "message": reason, "actions": [], "can_import": False}
                     for key, reason in UNBOUND_ENTITIES.items()})
    for key, prefix in ADMISSION_ENTITIES.items():
        entities[key] = {
            "status_code": "ready", "permission_prefix": prefix, "can_import": False,
            "actions": [action for action in ("list", "detail", "create", "update", "delete")
                        if f"{prefix}:{action}" in permissions],
        }
    for key, required in FEE_PAGE_PERMISSIONS.items():
        actions = ["list"] if all(p in permissions for p in required) else []
        manage = {"feeCategory": "ar_fee_item:manage", "feeStructure": "ar_fee_standard:manage"}.get(key)
        if manage and manage in permissions:
            actions.extend(["create", "update"])
        entities[key] = {"status_code": "ready", "permission_prefix": required[0].rsplit(":", 1)[0],
                         "actions": actions, "can_import": key == "feeStructure" and manage in permissions}
    entities.update(finance_capabilities(permissions))
    return {"entities": entities, "aliases": ENTITY_ALIASES}
