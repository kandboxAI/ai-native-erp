from app.framework.catalog import PermissionDef

PERMISSIONS = [
    PermissionDef("canteen:dish:list", "查看菜品档案", "edu_canteen"),
    PermissionDef("canteen:dish:manage", "维护菜品档案", "edu_canteen"),
    PermissionDef("canteen:survey:list", "查看口味调研", "edu_canteen"),
    PermissionDef("canteen:survey:manage", "管理口味调研", "edu_canteen"),
    PermissionDef("canteen:sales:list", "查看菜品销量", "edu_canteen"),
    PermissionDef("canteen:sales:import", "导入菜品销量", "edu_canteen"),
    PermissionDef("canteen:analytics:view", "查看口味分析", "edu_canteen"),
    PermissionDef("canteen:analytics:export", "导出口味分析", "edu_canteen"),
]

MENUS: list = []

PERMISSIONS.append(PermissionDef('canteen:survey:respond', '填写本人菜品调研', 'edu_canteen'))
