"""系统管理演示数据：学校部门、演示角色（数据范围与权限）、演示账号。可重复执行。

- 在根学校下建立常用部门（单级组织，不再创建校区）；
- 演示角色按权限标识前缀 / 所属模块授予权限，菜单按所授权限推出，小程序菜单按门户授予；
- 演示账号与 README 一致，密码 Demo@123456。教师、学生、监护人身份由教务模块的演示数据建立，这里只建账号、人员、角色。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from uuid import UUID

from sqlalchemy import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.framework.db.models import utc_now
from app.framework.catalog import collect_catalog
from app.modules.department.models import SysDepartment
from app.modules.menu.models import SysMenu
from app.modules.miniapp_menu.models import SysMiniappMenu
from app.modules.organization.models import SysOrg
from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_menu.models import SysRoleMenu
from app.modules.role_miniapp_menu.models import SysRoleMiniappMenu
from app.modules.role_miniapp_menu.repository import repository as miniapp_role_repository
from app.modules.role_permission.models import SysRolePermission
from app.modules.user_profile.models import SysUser
from app.modules.user_profile.provisioning import ensure_tenant_user

DEMO_ORDER = 10
DEMO_PASSWORD = "Demo@123456"
READ_ACTIONS = ("list", "detail", "export", "view")

# 学费权限键：教务科不做收费（需求 87/88），整组摘掉；收费读归财务室 + 班主任（本班欠费）。
_FEE_KEYS = ("education:fee:view", "education:fee:plan", "education:collection:view", "education:collection:manage", "education:collection:review")
# 正式报销由财务模块明确授权，教务整模块授权不得顺带获得财务审批或付款权。
_FEE_KEYS += tuple(f'finance_reimbursement:{action}' for action in ('list', 'create', 'view_all', 'review', 'final_review', 'leader_review', 'pay'))

DEPARTMENTS = [
    ("office", "办公室", 1),
    ("academic", "教务处", 2),
    ("students", "学生科", 3),
    ("logistics", "后勤科", 4),
    ("finance", "财务室", 5),
    ("school_level", "校级", 6),
    ("admissions", "招生办", 7),
]


@dataclass(frozen=True)
class Grant:
    """授权规则：按所属模块（module_code）或权限标识前缀选权限；actions 为空表示全部动作。

    ``excluded_keys`` 中的权限键**优先排除**，用于「整模块授权、但要摘掉其中一组」的场景：
    教务处需要 ``education`` 的全部权限，但不含学费（收费归财务室，需求 87/88）。
    """

    modules: tuple[str, ...] = ()
    prefixes: tuple[str, ...] = ()
    actions: tuple[str, ...] = ()
    excluded_keys: tuple[str, ...] = ()

    def match(self, permission: SysPermission) -> bool:
        if permission.permission_key in self.excluded_keys:
            return False
        if not (permission.module_code in self.modules or permission.permission_key.startswith(self.prefixes or ("\0",))):
            return False
        return not self.actions or permission.permission_key.rsplit(":", 1)[-1] in self.actions


@dataclass(frozen=True)
class RoleSpec:
    role_no: str
    role_name: str
    data_scope_code: str
    description: str
    grants: tuple[Grant, ...] = ()
    portals: tuple[str, ...] = ()
    miniapp_menu_keys: frozenset[str] | None = None


PARENT_MINIAPP_MENU_KEYS = frozenset({
    "home", "todo", "messages", "profile", "edu_student_works", "edu_parent_feed", "edu_leave", "edu_timetable", "edu_student_portrait",
})


ADMISSIONS_TEACHER_MINIAPP_MENU_KEYS = frozenset({
    "home", "todo", "messages", "profile", "admission_application", "admission_work_log",
})


ADMISSIONS_OFFICE_MINIAPP_MENU_KEYS = ADMISSIONS_TEACHER_MINIAPP_MENU_KEYS | {"admission_campaign"}


STUDENT_MINIAPP_MENU_KEYS = frozenset({
    "home", "todo", "messages", "profile", "edu_grades", "edu_satisfaction",
    "edu_phone_submit", "edu_holiday_checkin", "edu_anonymous", "edu_student_league",
    "edu_student_works", "edu_taste", "edu_homework", "edu_leave", "edu_timetable", "edu_student_portrait",
})


def _miniapp_menu_ids(spec, menus, permission_keys, mobile_permissions):
    # 未绑定接口的业务菜单不能作为“无权限要求”授予所有角色。
    # 显式清单可独立选中这些菜单；仅通用外壳入口保留默认分配。
    shell_keys = {"home", "todo", "messages", "profile"}
    return {
        m.id for m in menus
        if m.portal_code == "standard" and (m.portal_code, m.menu_key) in mobile_permissions
        and (spec.miniapp_menu_keys is None or m.menu_key in spec.miniapp_menu_keys)
        and (spec.miniapp_menu_keys is not None or m.menu_key in shell_keys
             or mobile_permissions[(m.portal_code, m.menu_key)] is not None)
        and (not mobile_permissions[(m.portal_code, m.menu_key)]
             or mobile_permissions[(m.portal_code, m.menu_key)] in permission_keys)
    }


_SYSTEM_READ = Grant(prefixes=("organization:", "department:"), actions=("list", "detail"))
# 教务只读：不含学费（学费读权限只给财务室与班主任，需求 88）。
_EDU_READ = Grant(modules=("education",), actions=READ_ACTIONS, excluded_keys=_FEE_KEYS)
# 班主任专用：在教务只读基础上保留 education:fee:view，用于「本班欠费名单」（数据范围 related 收窄到本班）。
_EDU_READ_FEE = Grant(modules=("education",), actions=READ_ACTIONS, excluded_keys=("education:payroll:view",))
_AFFAIRS_READ = Grant(modules=("student_affairs",), actions=READ_ACTIONS)
# 班主任只执行预警帮扶，不随学生事务整模块授权获得分派、复核和规则维护。
_HOMEROOM_AFFAIRS = Grant(
    modules=("student_affairs",),
    prefixes=("todo:create", "education:grade:entry", "student_digital_resume:review"),
    excluded_keys=(
    "dormitory:duty:manage",
    "leave:approve", "student:exit:complete", "student:exit:confirm:education",
    "student_warning:assign", "student_warning:review", "student_warning:rule", "student_league:mobile",
    "student_digital_resume:mobile",
    "student_league_record:view", "student_league_record:manage",
    ),
)
_APPROVE = Grant(prefixes=("workflow_task:",))
# 待办只读：消息中心可拉列表与详情；不含办理（complete）
_TODO_READ = Grant(prefixes=("workflow_task:",), actions=("list", "detail"))
_TODO_HANDLE = Grant(prefixes=("workflow_task:",), actions=("complete",))
_NOTICE_READ = Grant(modules=("notify",), actions=("list", "detail"))
_LOGISTICS_READ = Grant(modules=("canteen", "logistics"), actions=("list", "detail", "view"))
_REPAIR_REPORT = Grant(prefixes=("repair_order:create", "repair_order:accept"))
_REPAIR_READ = Grant(prefixes=("repair_order:list", "repair_order:detail", "repair_order:export"))
_REPAIR_HANDLE = Grant(prefixes=("repair_order:handle",))
_MATERIAL_REQUEST = Grant(prefixes=("inventory_requisition:create",))
_LEADERSHIP_MEAL_RECORD = Grant(prefixes=("leadership_meal:",), actions=("create", "list", "view_all"))
_LEADERSHIP_MEAL_READ = Grant(prefixes=("leadership_meal:",), actions=("list", "view_all", "export"))
_ASSET_HANDOVER_RECEIPT = Grant(prefixes=("asset_handover:mine",))
# 家长可为自己的孩子发起、撤销请假；学生不能自行请假，只读
_LEAVE_APPLY = Grant(prefixes=("student_leave:",), actions=("create", "cancel"))
# 应收计费（ar_）授权：读 / 按收费计划写 / 全部
# 应收/收费（L2 `ar`）只给财务室：教务科不再持有任何 `ar_*`（需求 87：缴费登记仅财务有权）。
_AR_ALL = Grant(prefixes=("ar_",))
# 教育学费（L3）：收费计划与学期出账
_FEE_PLAN = Grant(prefixes=("education:fee:",))
# 家长/学生查看本人或子女学费（数据范围 self 收窄）
_TEACHING_HOMEWORK = Grant(prefixes=("homework_collection:manage", "homework_collection:review", "homework_collection:download"))
_OWN_SCHEDULING = Grant(prefixes=("education:teacher-scheduling:manage",))
_LEARNER_HOMEWORK = Grant(prefixes=("homework_collection:submit", "homework_collection:download"))
_MOBILE_LEARNING = Grant(prefixes=("courseware:mobile", "education:grade:mobile", "education:student-work:view"))
_FEE_SELF = Grant(prefixes=("education:fee:",), actions=("view",))
_TASTE_SURVEY_RESPOND = Grant(prefixes=("canteen:survey:respond",))
_SATISFACTION_RESPOND = Grant(prefixes=("education:satisfaction:respond",))
_PARENT_CLASS_LOG = Grant(prefixes=("class_log:",), actions=("parent",))
_ANONYMOUS_REPORT_SUBMIT = Grant(prefixes=("anonymous_report:",), actions=("submit",))

ROLE_SPECS = [
    RoleSpec("principal", "校长", "organization", "学校校长：查看全校各业务数据，审批事项", (Grant(actions=READ_ACTIONS, modules=("education", "student_affairs", "admission", "fee", "ar", "inventory", "workflow", "notify")), _LOGISTICS_READ, Grant(prefixes=("canteen:analytics:",), actions=("export",)), _SYSTEM_READ, _APPROVE, _REPAIR_REPORT, _REPAIR_READ, _MATERIAL_REQUEST), ("principal",)),
    RoleSpec(
        "academic_office",
        "教务处",
        "organization",
        "教务处管理人员：维护教务数据（不含收费；收费计划/账单/收款归财务室，需求 87/88）",
        (
            Grant(modules=("education",), excluded_keys=(*_FEE_KEYS, 'education:grade:entry')),
            _AFFAIRS_READ,
            _SYSTEM_READ,
            _APPROVE,
            _NOTICE_READ,
            _REPAIR_REPORT,
            _MATERIAL_REQUEST,
        ),
        ("staff",),
    ),
    RoleSpec("student_affairs", "学生科", "organization", "学生科管理人员：维护学生事务数据及陪餐记录", (Grant(modules=("student_affairs", "student_safety"), excluded_keys=("student_league:mobile", "student_digital_resume:mobile", "student_league_record:manage")), _LEADERSHIP_MEAL_RECORD, _EDU_READ, _SYSTEM_READ, _APPROVE, _NOTICE_READ, _REPAIR_REPORT, _MATERIAL_REQUEST), ("staff",)),
    RoleSpec(
        "league_committee", "团委", "organization",
        "团委工作人员：办理本组织入团登记、查阅材料及办理团委谈心谈话",
        (
            Grant(prefixes=("student:list", "student:update", "student_league:register", "student_league:draft", "student_league:approve",
                            "class_log:list", "class_log:detail", "class_log:create",
                            "class_log:update", "class_log:league_interview", "student_league_record:")),
            _NOTICE_READ, Grant(prefixes=("workflow_task:list", "workflow_task:detail", "workflow_task:complete")),
        ),
        ("staff",),
        miniapp_menu_keys=frozenset({"home", "todo", "messages", "profile", "edu_class_log"}),
    ),
    RoleSpec(
        "gate_guard", "门卫", "organization",
        "核验本组织学生外出通行码",
        (Grant(prefixes=("student_leave:",), actions=("gate_verify",)),),
        ("staff",),
        miniapp_menu_keys=frozenset({"home", "profile", "edu_leave_gate"}),
    ),
    RoleSpec("homeroom_teacher", "班主任", "related", "班主任：查看与处理本班学生（含本班欠费，需求 88；关联关系数据范围）", (_EDU_READ_FEE, Grant(prefixes=("education:collection:view", "education:collection:manage")), _MOBILE_LEARNING, _TEACHING_HOMEWORK, _OWN_SCHEDULING, Grant(prefixes=("education:employment:rectify", "education:employment:register", "education:fee:class-status", "courseware:create", "education:schedule-change:apply", "education:lesson-evaluation:score", "education:student-work:manage", "education:student-work:publish")), _HOMEROOM_AFFAIRS, _APPROVE, _NOTICE_READ, _REPAIR_REPORT, _MATERIAL_REQUEST, _ASSET_HANDOVER_RECEIPT), ("teacher",)),
    RoleSpec("teacher", "任课教师", "related", "任课教师：查看所教班级与课程（关联关系数据范围）", (_EDU_READ, _MOBILE_LEARNING, _TEACHING_HOMEWORK, _OWN_SCHEDULING, Grant(prefixes=("education:employment:register", "education:employment:rectify", "education:course-chapter:manage", "education:question-bank:write", "courseware:create", "education:schedule-change:apply", "education:lesson-evaluation:score", "education:student-work:manage", "education:student-work:publish")), _NOTICE_READ, _TODO_READ, _REPAIR_REPORT, _MATERIAL_REQUEST, _ASSET_HANDOVER_RECEIPT), ("teacher",)),
    RoleSpec(
        "admissions_office",
        "招生办",
        "organization",
        "招生办：管理本组织招生老师、工作记录、核算、简章计划、申请及入学办理",
        (Grant(modules=("admission",), excluded_keys=("admission_commission:list",)), _EDU_READ, _NOTICE_READ, _TODO_READ),
        ("staff",),
        miniapp_menu_keys=ADMISSIONS_OFFICE_MINIAPP_MENU_KEYS,
    ),
    RoleSpec(
        "admissions_teacher",
        "招生老师",
        "organization",
        "招生老师：录入招生信息、登记工作留痕",
        (_EDU_READ, Grant(modules=("admission",), excluded_keys=("admission_commission:list", "admission_settlement:export", "admission_settlement:manage_all", "admission_settlement:register", "admission_teacher:manage_accounts",
            "admission_teacher:create", "admission_teacher:update", "admission_teacher:delete", "admission_work_log:manage_all")),
         _NOTICE_READ, _TODO_READ, _REPAIR_REPORT, _MATERIAL_REQUEST),
        ("staff",),
        miniapp_menu_keys=ADMISSIONS_TEACHER_MINIAPP_MENU_KEYS,
    ),
    RoleSpec(
        "logistics",
        "后勤科",
        "organization",
        "后勤科：处理设备报修、管理物资、食堂和巡查",
        (Grant(modules=("logistics", "inventory", "canteen"), excluded_keys=("inventory_warehouse:delete", "leadership_meal:create", "leadership_meal:delete")), _LEADERSHIP_MEAL_READ, Grant(prefixes=("patrol_point:",)),
         Grant(prefixes=("patrol_record:",), actions=("list", "detail", "create", "mine", "export")),
         Grant(prefixes=("patrol_hazard:",), actions=("list", "create", "rectify")),
         _REPAIR_READ, _REPAIR_HANDLE, _SYSTEM_READ, _NOTICE_READ, _TODO_READ),
        ("staff",),
    ),
    RoleSpec(
        "finance",
        "财务室",
        "organization",
        "财务室：维护收费计划与学期出账、登记缴费、处理退费与账单调整，查看全部收费数据（需求 87/88）",
        (_AR_ALL, _FEE_PLAN, Grant(prefixes=("education:collection:view", "education:collection:review", "admission_commission:list")), _SYSTEM_READ, _NOTICE_READ, _TODO_READ, _TODO_HANDLE, _REPAIR_REPORT),
        ("staff",),
    ),
    RoleSpec("parent", "家长", "related", "学生家长：查看自己孩子的数据（关联关系数据范围）", (Grant(modules=("education", "student_affairs"), actions=("list", "detail")), _FEE_SELF, _MOBILE_LEARNING, _LEARNER_HOMEWORK, _LEAVE_APPLY, _PARENT_CLASS_LOG, _NOTICE_READ, _TODO_READ), ("parent",), miniapp_menu_keys=PARENT_MINIAPP_MENU_KEYS),
    RoleSpec("student", "学生", "self", "学生：查看本人数据", (Grant(modules=("education", "student_affairs"), actions=("list", "detail"), excluded_keys=("phone:list", "phone:detail")), Grant(prefixes=("phone:submit",)), _LEAVE_APPLY, _FEE_SELF, _MOBILE_LEARNING, _LEARNER_HOMEWORK, _TASTE_SURVEY_RESPOND, _SATISFACTION_RESPOND, _ANONYMOUS_REPORT_SUBMIT, _NOTICE_READ, _TODO_READ), ("student",), miniapp_menu_keys=STUDENT_MINIAPP_MENU_KEYS),
    RoleSpec(
        "digital_resume_demo_student",
        "数字分身学生",
        "self",
        "用于 student@example.com 指定账号的本人数字分身功能",
        (Grant(prefixes=("student_digital_resume:mobile",)),),
        ("student",),
        miniapp_menu_keys=frozenset({"home", "todo", "messages", "profile", "edu_student_digital_resume"}),
    ),
]


# 只用于 seed 的初始授权，不作为运行时角色判断。已确认的三类角色沿用上面的清单。
_MOBILE_COMMON = frozenset({"home", "todo", "messages", "profile"})
_MOBILE_APPROVAL = _MOBILE_COMMON | {"todo"}
ROLE_MINIAPP_MENU_KEYS = {
    "principal": _MOBILE_APPROVAL | {"edu_attendance", "edu_timetable", "edu_dorm_check", "edu_safety", "edu_patrol", "edu_repair", "material_requisition"},
    "academic_office": _MOBILE_APPROVAL | {"edu_timetable", "edu_timetable_query", "edu_schedule_change", "edu_teacher_leave", "edu_grades", "edu_courseware", "edu_student_works", "edu_rollcall", "edu_safety", "edu_repair", "material_requisition"},
    "student_affairs": _MOBILE_APPROVAL | {"leadership_meal", "edu_homeroom_ledger", "edu_attendance", "edu_dorm_check", "edu_phone", "edu_leave", "edu_safety", "edu_student_warning", "edu_family_receipts", "edu_repair", "material_requisition", "edu_student_patrol", "edu_student_hazard"},
    "homeroom_teacher": _MOBILE_APPROVAL | {"edu_attendance", "edu_rollcall", "edu_timetable", "edu_schedule_change", "edu_teacher_leave", "edu_grades", "edu_courseware", "edu_student_works", "edu_hygiene", "edu_stay", "edu_phone", "edu_leave", "edu_holiday", "edu_class_log", "edu_duty", "edu_dorm_check", "edu_student_warning", "edu_family_receipts", "edu_class_fee_status", "edu_fee_collection", "edu_repair", "material_requisition", "edu_student_portrait"},
    "teacher": _MOBILE_COMMON | {"edu_dorm_check", "edu_rollcall", "edu_timetable", "edu_schedule_change", "edu_teacher_leave", "edu_grades", "edu_courseware", "edu_student_works", "edu_safety", "edu_repair", "material_requisition"},
    "logistics": _MOBILE_COMMON | {"repair_order_handle", "inventory_stock_alert", "edu_patrol", "edu_safety", "material_requisition"},
    "finance": _MOBILE_COMMON | {"edu_repair", "edu_fee_collection"},
}
ROLE_SPECS = [replace(spec, miniapp_menu_keys=frozenset(ROLE_MINIAPP_MENU_KEYS[spec.role_no]))
              if spec.role_no in ROLE_MINIAPP_MENU_KEYS else spec for spec in ROLE_SPECS]
ROLE_SPECS = [replace(spec, grants=(*spec.grants, Grant(prefixes=("student_portrait:mobile", "student_insurance:mobile"))),
                      miniapp_menu_keys=spec.miniapp_menu_keys | {"edu_insurance_record"})
              if spec.role_no in {"student", "parent", "homeroom_teacher"} else spec for spec in ROLE_SPECS]
ROLE_SPECS = [replace(spec, grants=(*spec.grants, Grant(prefixes=("student_league:mobile",))))
              if spec.role_no == "student" else spec for spec in ROLE_SPECS]
# 学校工作人员均可成为审批人；招生老师不属于校内工作人员。
# 真正办理仍由运行时校验任务候选、组织和当前授权。
# 这只维护演示角色配置，不在运行时按角色名旁路鉴权。
ROLE_SPECS = [replace(spec, grants=(*spec.grants, _TODO_HANDLE))
              if spec.role_no not in {"student", "parent", "admissions_teacher", "league_committee", "gate_guard", "digital_resume_demo_student"} else spec for spec in ROLE_SPECS]


# 请假月报暂仅向管理员开放，避免演示角色的整模块/只读授权自动包含新权限。
_LEAVE_SUMMARY_KEYS = ("education:teacher-leave-summary:view", "education:teacher-leave-summary:export")
ROLE_SPECS = [replace(spec, grants=tuple(replace(grant,
    excluded_keys=tuple(dict.fromkeys((*grant.excluded_keys, *_LEAVE_SUMMARY_KEYS))))
    for grant in spec.grants)) for spec in ROLE_SPECS]


@dataclass(frozen=True)
class AccountSpec:
    email: str
    display_name: str
    department_no: str | None
    role_nos: tuple[str, ...]
    org_access_mode_code: str = "primary_only"


ACCOUNTS = [
    AccountSpec("homeroom@example.com", "班主任演示", "academic", ("teacher", "homeroom_teacher")),
    AccountSpec("teacher@example.com", "任课教师演示", "academic", ("teacher",)),
    AccountSpec("affairs@example.com", "学生科演示", "students", ("student_affairs",)),
    AccountSpec("gate@example.com", "门卫演示", "logistics", ("gate_guard",)),
    AccountSpec("league@example.com", "团委演示", "students", ("league_committee",)),
    AccountSpec("academic@example.com", "教务处演示", "academic", ("academic_office",)),
    AccountSpec("logistics@example.com", "后勤科演示", "logistics", ("logistics",)),
    AccountSpec("finance@example.com", "财务室演示", "finance", ("finance",)),
    AccountSpec("admissions@example.com", "招生教师演示", "admissions", ("admissions_teacher",)),
    AccountSpec("principal@example.com", "校长演示", "school_level", ("principal",), "all"),
    AccountSpec("student@example.com", "学生演示", None, ("student", "digital_resume_demo_student")),
    AccountSpec("parent@example.com", "家长演示", None, ("parent",)),
]


async def _ensure_school(session: AsyncSession, root_org_id: UUID, user_id: UUID) -> SysOrg:
    """确保根组织为启用的学校节点（单级）。"""
    org = await session.get(SysOrg, root_org_id)
    if org is None:
        raise RuntimeError("租户根组织不存在")
    org.org_name = org.org_name or "示例学校"
    if org.org_name in {"示例组织", "默认组织"}:
        org.org_name = "示例学校"
    org.org_type_code = "school"
    org.parent_id = None
    org.is_active = True
    org.deleted_at = None
    org.deleted_by = None
    org.updated_at = utc_now()
    org.updated_by = user_id
    session.add(org)
    await session.flush()
    return org


async def _ensure_departments(session: AsyncSession, school_id: UUID, user_id: UUID) -> dict[str, SysDepartment]:
    rows = (
        await session.exec(select(SysDepartment).where(SysDepartment.org_id == school_id))
    ).scalars().all()
    active = {row.department_no: row for row in rows if row.deleted_at is None}
    deleted = {row.department_no: row for row in rows if row.deleted_at is not None}
    result: dict[str, SysDepartment] = {}
    for department_no, department_name, sort_no in DEPARTMENTS:
        dept = active.get(department_no) or deleted.get(department_no)
        if dept is None:
            dept = SysDepartment(
                org_id=school_id,
                department_no=department_no,
                department_name=department_name,
                sort_no=sort_no,
                created_by=user_id,
                updated_by=user_id,
            )
            session.add(dept)
            await session.flush()
        else:
            dept.department_name = department_name
            dept.sort_no = sort_no
            dept.is_active = True
            dept.deleted_at = None
            dept.deleted_by = None
            dept.updated_at = utc_now()
            dept.updated_by = user_id
        result[department_no] = dept
    return result


async def _ensure_roles(
    session: AsyncSession,
    user_id: UUID,
    *,
    revoke_keys: tuple[str, ...] = (),
) -> None:
    """按 ``ROLE_SPECS`` 补齐演示角色的权限/菜单/小程序菜单。

    默认**只增不删**——bootstrap 反复调用不会动学校在后台的手工调整。

    ``revoke_keys`` 只在「权限口径收紧」时使用：仅回收**权限键命中**（等于或以该元组中
    某一项为前缀）且已不再被 ``grants`` 命中的授权，以及由这些权限键决定可见性的菜单。

    **不能做无差别回收**：``education/tenant_setup_*.py`` 等模块级 ``setup_tenant`` 同样会
    按角色编号补授权（课件、学生作品、教案、作业、就业、巡查……），这些授权不在
    ``ROLE_SPECS`` 里，无差别回收会把它们一起删掉。
    """
    permissions = (
        await session.exec(select(SysPermission).where(SysPermission.deleted_at.is_(None), SysPermission.is_active.is_(True)))
    ).scalars().all()
    menus = (await session.exec(select(SysMenu).where(SysMenu.deleted_at.is_(None)))).scalars().all()
    miniapp_menus = (await session.exec(select(SysMiniappMenu).where(SysMiniappMenu.deleted_at.is_(None)))).scalars().all()
    menu_by_id = {menu.id: menu for menu in menus}
    # 权限键 / 菜单所属权限键：回收范围按 key 过滤，避免误删模块级 setup_tenant 的授权。
    permission_key_by_id = {row.id: row.permission_key for row in permissions}
    # 只有绑了权限键的菜单，其可见性才完全由 permission_ids 决定（可安全回收）。
    governed_menu_key_by_id = {
        menu.id: permission_key_by_id.get(menu.permission_id, "") for menu in menus if menu.permission_id
    }
    roles = {
        role.role_no: role
        for role in (await session.exec(select(SysRole).where(SysRole.deleted_at.is_(None)))).scalars().all()
    }
    mobile_permissions = {(m.portal_code, m.menu_key): getattr(m, "permission_key", None) for m in collect_catalog().miniapp_menus}
    for spec in ROLE_SPECS:
        role = roles.get(spec.role_no)
        if role is None:
            role = SysRole(
                role_no=spec.role_no,
                role_name=spec.role_name,
                description=spec.description,
                data_scope_code=spec.data_scope_code,
                created_by=user_id,
                updated_by=user_id,
            )
            session.add(role)
            await session.flush()

        permission_ids = {p.id for p in permissions if any(grant.match(p) for grant in spec.grants)}
        have = set((await session.exec(select(SysRolePermission.permission_id).where(SysRolePermission.role_id == role.id))).scalars().all())
        session.add_all(
            SysRolePermission(role_id=role.id, permission_id=pid, created_by=user_id, updated_by=user_id)
            for pid in permission_ids - have
        )
        stale_permissions = {
            pid
            for pid in have - permission_ids
            if any(permission_key_by_id.get(pid, "").startswith(prefix) for prefix in revoke_keys)
        }
        if stale_permissions:
            for row in (
                await session.exec(
                    select(SysRolePermission).where(
                        SysRolePermission.role_id == role.id,
                        SysRolePermission.permission_id.in_(stale_permissions),
                    )
                )
            ).scalars().all():
                await session.delete(row)

        # 菜单：所需权限已授予的菜单及其上级目录
        menu_ids: set[UUID] = set()
        for menu in menus:
            if menu.permission_id and menu.permission_id in permission_ids:
                current = menu
                while current is not None and current.id not in menu_ids:
                    menu_ids.add(current.id)
                    current = menu_by_id.get(current.parent_id) if current.parent_id else None
        have = set((await session.exec(select(SysRoleMenu.menu_id).where(SysRoleMenu.role_id == role.id))).scalars().all())
        session.add_all(SysRoleMenu(role_id=role.id, menu_id=mid, created_by=user_id, updated_by=user_id) for mid in menu_ids - have)
        stale_menus = {
            mid
            for mid in (have & governed_menu_key_by_id.keys()) - menu_ids
            if any(governed_menu_key_by_id[mid].startswith(prefix) for prefix in revoke_keys)
        }
        if stale_menus:
            for row in (
                await session.exec(
                    select(SysRoleMenu).where(
                        SysRoleMenu.role_id == role.id,
                        SysRoleMenu.menu_id.in_(stale_menus),
                    )
                )
            ).scalars().all():
                await session.delete(row)

        role_permission_keys = {permission_key_by_id[pid] for pid in permission_ids}
        miniapp_ids = _miniapp_menu_ids(spec, miniapp_menus, role_permission_keys, mobile_permissions)
        have = set(
            (await session.exec(select(SysRoleMiniappMenu.miniapp_menu_id).where(SysRoleMiniappMenu.role_id == role.id))).scalars().all()
        )
        session.add_all(
            SysRoleMiniappMenu(role_id=role.id, miniapp_menu_id=mid, created_by=user_id, updated_by=user_id)
            for mid in miniapp_ids - have
        )
        if spec.miniapp_menu_keys is not None:
            # 仅收敛显式白名单角色的代码目录菜单；保留自定义入口及其他门户，不回收接口权限。
            managed_ids = {m.id for m in miniapp_menus if m.portal_code == "standard"
                           and (m.portal_code, m.menu_key) in mobile_permissions}
            await miniapp_role_repository.remove(session, role.id, (have & managed_ids) - miniapp_ids)
    await session.flush()


async def _ensure_accounts(session: AsyncSession, ctx, school: SysOrg, departments: dict[str, SysDepartment], user_id: UUID) -> None:
    for spec in ACCOUNTS:
        department = departments.get(spec.department_no) if spec.department_no else None
        user, person = await ensure_tenant_user(
            session,
            tenant_id=ctx.tenant.id,
            org_id=school.id,
            display_name=spec.display_name,
            password=DEMO_PASSWORD,
            email=spec.email,
            role_nos=list(spec.role_nos),
            department_id=department.id if department else None,
            org_access_mode_code=spec.org_access_mode_code,
            created_by=user_id,
        )
        if user.org_access_mode_code != spec.org_access_mode_code:
            user.org_access_mode_code = spec.org_access_mode_code
            user.updated_by = user_id
            session.add(user)
        if "admissions_teacher" in spec.role_nos:
            from app.modules.admission.models import AdmTeacher
            teacher = (await session.exec(select(AdmTeacher.id).where(AdmTeacher.org_id == school.id,
                AdmTeacher.party_id == person.party_id, AdmTeacher.deleted_at.is_(None)))).first()
            if teacher is None:
                session.add(AdmTeacher(org_id=school.id, party_id=person.party_id, teacher_no=f"ZS{person.party_id.hex}",
                    employment_type_code="regular", created_by=user_id, updated_by=user_id))
        await session.flush()


async def seed_demo(session: AsyncSession, ctx) -> None:
    user_id = ctx.admin_user_id
    admin = await session.get(SysUser, user_id)
    if admin is None:
        return
    school = await _ensure_school(session, ctx.root_org_id, user_id)
    departments = await _ensure_departments(session, school.id, user_id)
    await _ensure_roles(session, user_id)
    await _ensure_accounts(session, ctx, school, departments, user_id)
