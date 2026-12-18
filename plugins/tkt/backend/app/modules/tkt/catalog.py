from app.framework.catalog import PermissionDef, MenuDef, MiniappMenuDef

PERMISSIONS = [
    PermissionDef("ticket:list", "查看工单", "tkt", previous_module_code="ticket"),
    PermissionDef("ticket:create", "创建工单", "tkt", previous_module_code="ticket"),
    PermissionDef("ticket:assign", "分派工单", "tkt", previous_module_code="ticket"),
    PermissionDef("ticket:handle", "办理工单", "tkt", previous_module_code="ticket"),
    PermissionDef("ticket:review", "验收工单", "tkt", previous_module_code="ticket"),
    PermissionDef("ticket:comment", "评论工单", "tkt", previous_module_code="ticket"),
    PermissionDef("ticket:automation", "运行工单自动检查", "tkt", previous_module_code="ticket"),
    PermissionDef("ticket:type:manage", "管理工单类型", "tkt", previous_module_code="ticket"),
]

MENUS = [
    MenuDef(key="TktRoot", name="工单中心", menu_type_code="directory", path="/tkt", icon="ri:ticket-2-line"),
    MenuDef(key="TktTickets", name="工单列表", menu_type_code="menu", parent_key="TktRoot", path="/tkt/tickets", component="tkt/index", permission_key="ticket:list", icon="ri:ticket-line"),
    MenuDef(key="TktTypes", name="工单类型", menu_type_code="menu", parent_key="TktRoot", path="/tkt/types", component="tkt/types/index", permission_key="ticket:type:manage", icon="ri:list-settings-line"),
    MenuDef(key="TktAutomation", name="自动检查", menu_type_code="menu", parent_key="TktRoot", path="/tkt/automation", component="tkt/automation/index", permission_key="ticket:automation", icon="ri:robot-2-line"),
]

MINIAPP_MENUS = [
    MiniappMenuDef(portal_code="standard", menu_key="tkt_entry", menu_name="工单", path="/pages/tkt/index", group_key="applications", group_name="业务应用", permission_key="ticket:list"),
]
