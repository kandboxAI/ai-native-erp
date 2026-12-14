"""移动教学入口的最小默认授权；更新与新开通共用，不加载演示业务数据。"""
from app.modules.miniapp_menu.service import ensure_catalog_entries, merge_catalog_entry
from app.modules.role_miniapp_menu.service import grant_for_permission, ensure_default_grants
from app.modules.role_permission.service import service as role_permissions
from app.modules.role_menu.service import service as role_menus
from app.modules.patrol.catalog import PERMISSIONS as PATROL_PERMISSIONS
from app.modules.safety_incident.catalog import PERMISSIONS as INCIDENT_PERMISSIONS

from .mobile_catalog import MINIAPP_MENUS

LEARNERS = {"student", "parent"}
TEACHERS = {"teacher", "homeroom_teacher"}
ACADEMIC = {"academic_office"}
TEACHING_OPERATIONS = {
    "education:schedule:view": ACADEMIC | TEACHERS,
    "education:schedule-change:view": ACADEMIC | TEACHERS,
    "education:schedule-change:approve": ACADEMIC,
    "courseware:list": TEACHERS,
    "courseware:detail": TEACHERS,
    "courseware:create": TEACHERS,
    "courseware:mobile": TEACHERS,
}
TEACHING_MENUS = {
    "edu_timetable": "education:schedule:view",
    "edu_timetable_query": "education:schedule-change:approve",
    "edu_schedule_change": "education:schedule-change:view",
    "edu_courseware": "courseware:mobile",
}
DEFAULTS = {
    "workflow_task:complete": {"parent"},
    "workflow_task:list": {"parent"},
    "workflow_task:detail": {"parent"},
    **{item.key: {"student_affairs"} for item in (*PATROL_PERMISSIONS, *INCIDENT_PERMISSIONS)
       if item.module_code == "student_safety"},
    'teaching_log:view':TEACHERS,
    "phone:submit": {"student"},
    "student_league:mobile": {"student"},
    "student_digital_resume:mobile": {"student", "digital_resume_demo_student"},
    "student_digital_resume:review": {"homeroom_teacher"},
    "student_league:approve": {"student_affairs"},
    "class_log:league_interview": {"student_affairs", "homeroom_teacher"},
    "education:fee:class-status": {"homeroom_teacher"},
    "education:student-work:view": LEARNERS | TEACHERS,
    "education:satisfaction:respond": {"student"},
    "homework_collection:list": LEARNERS | TEACHERS,
    "homework_collection:submit": LEARNERS,
    "homework_collection:download": LEARNERS | TEACHERS,
    "courseware:mobile": LEARNERS | TEACHERS,
    "education:grade:mobile": LEARNERS | TEACHERS,
    "student_portrait:mobile": LEARNERS | {"homeroom_teacher"},
    "student_insurance:mobile": LEARNERS | {"homeroom_teacher"},
}


async def setup_tenant(session, ctx):
    """维护移动目录定义，不补回用户取消的授权。"""
    holiday = next(item for item in MINIAPP_MENUS if item.menu_key == "edu_holiday_checkin")
    await ensure_catalog_entries(session, [holiday], previous_names={holiday.menu_key: "作业提交"})
    await ensure_catalog_entries(session, [holiday], previous_names={holiday.menu_key: "假期作业"})
    leave = next(item for item in MINIAPP_MENUS if item.menu_key == "edu_leave")
    await merge_catalog_entry(session, leave, previous_key="edu_leave_records", previous_path="/pages/leave-form/index")
    safety = next(item for item in MINIAPP_MENUS if item.menu_key == "edu_holiday_safety_notices")
    await ensure_catalog_entries(session, [safety], previous_names={safety.menu_key: "家校通知"})
    await ensure_catalog_entries(session, MINIAPP_MENUS, previous_names={safety.menu_key: "放假安全通知"})


async def initialize_default_grants(session, ctx):
    holiday_menu = next(item for item in MINIAPP_MENUS if item.menu_key == "edu_holiday_checkin")
    await ensure_catalog_entries(session, [holiday_menu], previous_names={holiday_menu.menu_key: "作业提交"})
    await ensure_catalog_entries(session, [holiday_menu], previous_names={holiday_menu.menu_key: "假期作业"})
    leave_menu = next(item for item in MINIAPP_MENUS if item.menu_key == "edu_leave")
    await merge_catalog_entry(session, leave_menu, previous_key="edu_leave_records", previous_path="/pages/leave-form/index")
    await role_permissions.ensure_default_grants(session, DEFAULTS, actor_id=getattr(ctx, "admin_user_id", None))
    for menu_key, permission in (("StuStudentPatrol", "student_patrol_record:list"), ("StuHazardReports", "student_hazard:list")):
        await role_menus.grant_for_permission(session, menu_key, permission, actor_id=getattr(ctx, "admin_user_id", None))
    definitions = [item for item in MINIAPP_MENUS if item.menu_key in {"edu_teaching_logs", "edu_homework", "edu_grades", "edu_student_works", "edu_class_fee_status", "edu_satisfaction", "edu_phone_submit", "edu_student_warning", "edu_fee_collection", "edu_student_patrol", "edu_student_hazard", "edu_student_portrait", "edu_student_digital_resume", "edu_insurance_record", "edu_holiday_safety_notices", "edu_leave_gate"}]
    safety_menu = next(item for item in definitions if item.menu_key == "edu_holiday_safety_notices")
    await ensure_catalog_entries(session, [safety_menu], previous_names={safety_menu.menu_key: "家校通知"})
    menus = {(row.portal_code, row.menu_key): row for row in await ensure_catalog_entries(session, definitions, previous_names={"edu_holiday_safety_notices": "放假安全通知"})}
    for item in definitions:
        await grant_for_permission(session, menus[(item.portal_code, item.menu_key)].id, item.permission_key)
    league_menu = next(item for item in MINIAPP_MENUS if item.menu_key == "edu_student_league")
    for row in await ensure_catalog_entries(session, [league_menu]):
        await ensure_default_grants(session, row.id, DEFAULTS["student_league:mobile"])
    # 只补菜单入口，实际查寝由当前排班或班主任关系逐次鉴权。
    dorm_menu = next(item for item in MINIAPP_MENUS if item.menu_key == "edu_dorm_check")
    for row in await ensure_catalog_entries(session, [dorm_menu]):
        await ensure_default_grants(session, row.id, TEACHERS | {"student_affairs"})
    await initialize_teaching_operations_grants(session, ctx)


async def initialize_teaching_operations_grants(session, ctx):
    await role_permissions.ensure_default_grants(session, TEACHING_OPERATIONS, actor_id=getattr(ctx, "admin_user_id", None))
    definitions = [item for item in MINIAPP_MENUS if item.menu_key in TEACHING_MENUS]
    for row in await ensure_catalog_entries(session, definitions):
        await grant_for_permission(session, row.id, TEACHING_MENUS[row.menu_key])
        if row.menu_key == "edu_timetable":
            # 本人/监护子女班级课表由服务端关联关系鉴权，不授予全校课表查询权限。
            await ensure_default_grants(session, row.id, LEARNERS)
