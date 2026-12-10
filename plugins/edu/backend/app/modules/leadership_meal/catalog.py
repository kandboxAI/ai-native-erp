from app.framework.catalog import MenuDef, MiniappMenuDef, PermissionDef

PERM_CREATE = "leadership_meal:create"
PERM_LIST = "leadership_meal:list"
PERM_VIEW_ALL = "leadership_meal:view_all"
PERM_DELETE = "leadership_meal:delete"
PERM_EXPORT = "leadership_meal:export"

PERMISSIONS = [
    PermissionDef(PERM_CREATE, "填报领导陪餐", "edu_canteen"),
    PermissionDef(PERM_LIST, "查看领导陪餐", "edu_canteen"),
    PermissionDef(PERM_VIEW_ALL, "查看全部领导陪餐", "edu_canteen"),
    PermissionDef(PERM_DELETE, "删除领导陪餐", "edu_canteen"),
    PermissionDef(PERM_EXPORT, "导出领导陪餐记录", "edu_canteen"),
]

MENUS = [
    MenuDef(
        key="LogisticsLeadershipMealRecords",
        name="领导陪餐记录",
        menu_type_code="menu",
        parent_key="LogisticsManagement",
        path="/logistics/leadership-meal",
        component="logistics/leadership-meal/index",
        icon="ri:restaurant-line",
        permission_key=PERM_LIST,
        default_permissions_any=(PERM_LIST,),
        sort_no=10,
        flex_form={"route": {"meta": {"permissions": [PERM_LIST]}}},
    ),
]

MINIAPP_MENUS = [
    MiniappMenuDef(
        portal_code="standard",
        menu_key="leadership_meal",
        menu_name="领导陪餐",
        path="/pages/leadership-meal/index",
        group_key="leadership_meal",
        group_name="领导陪餐",
        previous_groups=(("logistics", "后勤科"), ("logistics", "后勤服务"), ("logistics", "后勤管理"), ("students", "学生管理")),
        sort_no=25,
        permission_key=PERM_CREATE,
    )
]

