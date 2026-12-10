"""教务模块的权限与菜单：汇总教务基础（catalog_core）与成绩、评课、满意度（catalog_evaluation）、学费（catalog_fee）、实训室（catalog_lab）、教材（catalog_materials）。"""

from app.framework.catalog import MenuPlacementDef, PermissionDef
from app.framework.menu_composition import MenuViewRequirement

from .catalog_core import MENUS as CORE_MENUS, PERMISSIONS as CORE_PERMISSIONS
from .catalog_evaluation import MENUS as EVALUATION_MENUS, PERMISSIONS as EVALUATION_PERMISSIONS
from .catalog_fee import PERMISSIONS as FEE_PERMISSIONS
from .catalog_lab import PERMISSIONS as LAB_PERMISSIONS
from .catalog_materials import PERMISSIONS as MATERIALS_PERMISSIONS
from .dormitory_permissions import PERMISSIONS as DORMITORY_PERMISSIONS
from .logistics_navigation import LEGACY_WAREHOUSE_PAGES, WAREHOUSE_PLACEMENTS

PERMISSIONS = [
    *CORE_PERMISSIONS,
    *EVALUATION_PERMISSIONS,
    *FEE_PERMISSIONS,
    *DORMITORY_PERMISSIONS,
    *LAB_PERMISSIONS,
    *MATERIALS_PERMISSIONS,
    PermissionDef("education:course-chat:view", "参加已授权的课程协作", "education"),
    PermissionDef("education:course-chat:manage", "配置课程协作成员与执行账号", "education"),
    PermissionDef("education:course-chat:run", "领取并执行课程协作 AI 轮次", "education"),
]
RETIRED_MENU_KEYS = (*LEGACY_WAREHOUSE_PAGES, "LogisticsPatrolPoints", "LogisticsWarehouseInboundForm", "LogisticsStockOrderTypes",
                     "FinSalaryStandards", "FinSalaryDeductRules", "EduSalesInvoice", "EduSalesOrder", "AdmEnrollment", "EduFamilyBindings", "StuFamilyBinding",
                     "EduEmploymentAudit", "EduEmploymentStudents", "EduEmploymentExports", "EduEmploymentOverview", "EduMyOffboarding",
                     "StuRegistrationComparison", "EduGradeLevelRules", "LogisticsCanteenSales", "LogisticsCanteenFeedback",
                     "EduMaterialPreReviews", "StuMaterialPreReviews",
                     "EducationProgram", "EducationInstructor", "EducationCourse", "EducationTeacherCourse", "EducationRoom")
MENUS = [*CORE_MENUS, *EVALUATION_MENUS]
PERMISSIONS.append(PermissionDef("education:schedule:approve", "审批课表版本与课次变更", "education"))
PERMISSIONS.append(PermissionDef("education:teacher-scheduling:manage", "维护本人排课配置与不可排时间", "education"))

# 教育后勤使用共享库存的默认仓库视图，不被其他组合导航替换。
MENU_VIEW_REQUIREMENTS = [MenuViewRequirement(plugin_key="edu", menu_key="Inventory")]

# EDU 依赖 inv：教育组合启用时，把资产台账与交接入口纳入后勤的“设备与资产”；
# inv 单独部署时仍使用其所属模块声明的“物资与库存 → 资产管理”布局。
MENU_PLACEMENTS = [
    *WAREHOUSE_PLACEMENTS,
    MenuPlacementDef("AssetManagementLedger", "LogisticsEquipmentAssets", 1),
    MenuPlacementDef("AssetHandovers", "LogisticsEquipmentAssets", 3),
]

# 教育向 L2 应收与计费（ar_）字典登记的行业取值（ar-billing-design.md §7）
DICT_ITEMS = {
    "wf_business_type": [("edu_att_review", "缺勤核验"), ("edu_stu_portrait", "学生画像")],
    "ar_account_type": [("student", "学生账户")],
    "ar_fee_item_type": [("tuition", "学费"), ("accommodation", "住宿费"), ("textbook", "教材费"), ("agency", "代收费"), ("living", "生活费"), ("meal", "餐费")],
    "ar_billing_cycle": [("term", "学期"), ("academic_year", "学年")],
    "ar_adjustment_type": [("financial_aid", "助学减免"), ("scholarship", "奖学抵扣"), ("policy", "政策免除")],
    "ar_source_type": [("edu_term_tuition", "学期学费"), ("edu_month_fee", "教育月度收费"), ("edu_class_collection", "班主任交款"), ("edu_fee_plan", "教育收费计划")],
    # 教育向 L2 人事、L1 职务登记的取值（hr-employee-design.md §5、§7）
    "hr_title_series": [("teacher", "中小学教师"), ("higher_ed_teacher", "高校教师")],
    # 教材物品领用（需求 11 / P2-4）：教育向下层字典登记行业取值
    # md_unit：教材按「本」、教具按「盒」计量，通用字典只到「箱/包/套」，这里补两个教育常用单位。
    "md_unit": [("book", "本"), ("box_small", "盒")],
    # inv_source_doc_type：教务教材入库单在 inv_stock_order 上的来源标记，用于把教材入库与
    # 后勤采购入库分开列示（同一张库存单据表，不另建单据）。
    "inv_source_doc_type": [("edu_textbook_in", "教材入库")],
}

PERMISSIONS.append(PermissionDef("notification_center:fee_remind", "发送欠费提醒", "education"))
PERMISSIONS.append(PermissionDef("education:safety-notice:manage", "管理家校通知、模板及发送计划", "education"))
PERMISSIONS.append(PermissionDef("education:safety-notice:view", "查看家校通知及本班阅读回执", "education"))
PERMISSIONS.append(PermissionDef("education:safety-notice:publish", "发布本人所带班级的家校通知", "education"))
DICT_ITEMS["wf_business_type"].append(("edu_sched_holiday", "家校通知"))
PERMISSIONS.extend([
    PermissionDef("student_insurance:mobile", "查看小程序保险记录与购买通知", "student_affairs"),
    PermissionDef("student_insurance_notice:manage", "发布保险购买通知与查看放弃记录", "student_affairs"),
    PermissionDef("student_insurance_policy:view", "查看保单台账与原件", "student_affairs"),
    PermissionDef("student_insurance_policy:manage", "登记保单和补传附件", "student_affairs"),
    PermissionDef("student_insurance_policy:import", "导入保单参保名单", "student_affairs"),
    PermissionDef("student_portrait:mobile", "查看小程序学生画像", "student_affairs"),
    PermissionDef("student_digital_resume:mobile", "管理本人数字分身", "student_affairs"),
    PermissionDef("student_digital_resume:review", "核验指定学生成长证据", "student_affairs"),
    PermissionDef("student_league:mobile", "查看本人入团文书", "student_affairs"),
    PermissionDef("student_league:approve", "审批入团申请（团委）", "student_affairs"),
    PermissionDef("student_league:register", "登记团员与查阅入团材料", "student_affairs"),
    PermissionDef("student_league:draft", "起草与保存学生入团申请书、志愿书", "student_affairs"),
    PermissionDef("student_league_record:view", "查看团委工作记录与留档附件", "student_affairs"),
    PermissionDef("student_league_record:manage", "维护团委工作记录与参与学生", "student_affairs"),
    PermissionDef("student_warning:list", "查询学业预警与帮扶", "student_affairs"),
    PermissionDef("student_warning:handle", "核实与执行学生帮扶", "student_affairs"),
    PermissionDef("student_warning:assign", "分派学生帮扶责任人", "student_affairs"),
    PermissionDef("student_warning:review", "复核高等级预警、特殊结案及作废", "student_affairs"),
    PermissionDef("student_warning:rule", "维护学业预警规则", "student_affairs"),
])

from .mobile_catalog import MINIAPP_MENUS

# 101 检查统计与整改分别授权，运行时不按角色名放行。
PERMISSIONS += [PermissionDef("education:teaching-check:"+key, name, "education") for key, name in [("view", "查看教学检查整改"), ("stats", "查看周月教学检查统计"), ("manage", "生成检查与派发整改"), ("submit", "提交本人教学整改"), ("review", "复核和重开教学整改")]]
