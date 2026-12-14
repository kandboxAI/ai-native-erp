from app.framework.catalog import MiniappMenuDef, PermissionDef, crud_permissions

MANAGE_TEACHERS = "admission_teacher:manage_accounts"
MANAGE_WORK_LOGS = "admission_work_log:manage_all"

PERMISSIONS = crud_permissions("admission_teacher", "招生老师", "admission", actions=("list", "detail", "create", "update", "delete"))
PERMISSIONS += crud_permissions("admission_work_log", "招生工作记录", "admission", actions=("list", "create", "update", "delete"))
PERMISSIONS += [PermissionDef(MANAGE_TEACHERS, "管理招生老师档案及账号", "admission"),
                PermissionDef(MANAGE_WORK_LOGS, "管理授权组织的招生工作记录", "admission")]
PERMISSIONS += [PermissionDef("admission_settlement:list", "查看招生核算", "admission"),
                PermissionDef("admission_settlement:save", "保存招生核算", "admission"),
                PermissionDef("admission_settlement:submit", "确认招生核算", "admission"),
                PermissionDef("admission_settlement:export", "导出招生核算（年度及历史月度）", "admission"),
                PermissionDef("admission_settlement:manage_all", "管理授权组织全部招生年度核算", "admission"),
                PermissionDef("admission_settlement:register", "编辑招生年度核算", "admission"),
                PermissionDef("admission_commission:list", "查看已确认招生核算（财务）", "admission")]
PERMISSIONS += crud_permissions("admission_campaign", "招生简章与计划", "admission", actions=("list", "detail", "create", "update", "delete"))
PERMISSIONS += crud_permissions("admission_application", "招生申请", "admission", actions=("list", "detail", "create", "update", "delete"))
PERMISSIONS += [PermissionDef("admission_enrollment:create", "办理批量入学", "admission")]

MINIAPP_MENUS = [
    MiniappMenuDef("standard", "admission_application", "招生申请", "/pages/admissions-info/index", "admission", "招生管理", 10),
    MiniappMenuDef("standard", "admission_campaign", "招生名额", "/pages/admission-brochures/index", "admission", "招生管理", 20),
    MiniappMenuDef("standard", "admission_work_log", "工作留痕", "/pages/work-trace/index", "admission", "招生管理", 30),
]
