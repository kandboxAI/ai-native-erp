from __future__ import annotations

import io
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from app.core.exceptions import AppException
from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE
from app.modules.dictionary.builtin_dicts import CORE_DICTS

from .import_models import EducationImportError
from .dictionary_specs import DICTIONARIES


MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_INSURANCE_IMPORT_MB = 20
MAX_TEMPLATE_ROWS = 2000
ARCHIVE_IMPORT_ENTITIES = {"studentInsurance", "physicalExam", "studentEmployment"}
FLEXIBLE_HEADER_ENTITIES = {"teacher", "class", "student", "dormRoom", "dormCheckIn", "guardian", "feeTreatmentMembers", "policyRoster", *ARCHIVE_IMPORT_ENTITIES}


@dataclass(frozen=True)
class ImportColumn:
    field: str
    label: str
    required: bool = False
    kind: str = "text"
    choices: dict[str, Any] | None = None
    comment: str = ""


YES_NO = {"是": True, "否": False}
INSURANCE_ROSTER_COLUMNS = [
    ImportColumn("identity_no", "身份证号码", True),
    ImportColumn("insurance_purchased", "（是/否）购买保险", True, "choice", YES_NO),
]
GUARDIAN_RELATIONS = {"父亲": "father", "母亲": "mother", "祖父母或外祖父母": "grandparent", "其他亲属": "other_relative", "其他": "other"}
GENDERS = {"男": "male", "女": "female", "未说明": "unknown"}
ETHNICITIES = {name: code for code, name in next(spec["items"] for spec in CORE_DICTS if spec["dict_code"] == "md_ethnicity")}
TEACHER_TYPES = {"专任": "full_time", "兼职": "part_time", "企业导师": "enterprise", "外聘": "external"}
# 教师职称导入为聘任职称等级（字典 hr_title_level，系列固定为教师）
TEACHER_TITLES = {"无": "none", "初级": "assistant", "中级": "intermediate", "高级": "associate_senior", "正高级": "senior"}
EDUCATION_LEVELS = {"高中及以下": "high_school", "大专": "junior_college", "本科": "bachelor", "硕士": "master", "博士": "doctor"}
EMPLOYMENT_STATUSES = {"试用": "probation", "在职": "active", "停薪留职": "suspended", "离职": "resigned", "退休": "retired"}
COURSE_TYPES = {"专业课": "professional", "公共基础课": "public", "活动课": "activity", "自习": "self_study"}
CAPABILITY_TYPES = {"主讲": "primary", "可讲": "qualified", "可代课": "substitute"}
ROOM_TYPES = {name: code for code, name in next(d['items'] for d in DICTIONARIES if d['dict_code'] == 'edu_room_type')}


def room_type_columns(columns, room_types):
    """每次请求使用当前租户选项，不修改全局模板，避免租户间串用。"""
    return [replace(c, choices=room_types) if c.field == 'room_type_code' and room_types is not None else c for c in columns]
CLASS_TYPES = {"行政班": "administrative", "教学班": "teaching"}
TARGET_SCOPES = {"整班": "whole_class", "专业方向组": "major_group"}
DELIVERY_MODES = {"线下": "offline", "线上": "online", "线上联班": "online_joint"}
OFFERING_STATUSES = {"草稿": "draft", "已确认": "ready", "已停用": "disabled"}
RULE_TYPES = {"硬约束": "hard", "软约束": "soft"}
STUDENT_STATUSES = {"在校": "enrolled", "休学": "suspended", "已离校": "left", "已毕业": "graduated"}
WEEKDAYS = {"星期一": 1, "星期二": 2, "星期三": 3, "星期四": 4, "星期五": 5, "星期六": 6, "星期日": 7}
LAB_REQUIREMENTS = {"继承课程设置": None, "是": True, "否": False}
TERM_NOS = {"第一学期": 1, "第二学期": 2}


ACADEMIC_IMPORT_EXAMPLES: dict[str, dict[str, Any]] = {
    "academicYear": {"academic_year_no": "EXAMPLE-2026-2027", "start_date": date(2026, 9, 1), "end_date": date(2027, 8, 31)},
    "term": {"academic_year_no": "EXAMPLE-2026-2027", "term_no": "第一学期", "term_name": "2026秋季学期（示例）",
             "start_date": date(2026, 9, 1), "end_date": date(2027, 1, 15), "teaching_weeks": 20, "is_current": "否", "is_active": "是"},
    "major": {"major_no": "EXAMPLE-M001", "major_name": "电子商务（示例，请修改或删除）", "is_active": "是"},
    "course": {"course_no": "EXAMPLE-C001", "course_name": "电子商务基础（示例）", "major_no": "EXAMPLE-M001",
               "course_type_code": "专业课", "is_lab_required": "否", "default_consecutive_periods": 2, "is_active": "是"},
    "class": {"class_no": "EXAMPLE-CL001", "class_name": "2026级电商一班（示例）", "cohort": 2026, "grade_level": 1,
              "head_teacher_no": "EXAMPLE-T001", "default_room_no": "EXAMPLE-R001", "major_nos": "EXAMPLE-M001", "is_active": "是"},
    "room": {"room_no": "EXAMPLE-R001", "room_name": "教学楼101（示例）", "room_type_code": "普通教室", "capacity": 50, "is_active": "是"},
    "courseOffering": {"offering_no": "EXAMPLE-OP001", "academic_year_no": "EXAMPLE-2026-2027", "term_name": "2026秋季学期（示例）",
                       "class_no": "EXAMPLE-CL001", "target_scope_code": "整班", "course_no": "EXAMPLE-C001", "weekly_periods": 4,
                       "total_periods": 80, "lead_teacher_no": "EXAMPLE-T001", "delivery_mode_code": "线下",
                       "is_lab_required": "继承课程设置", "consecutive_periods": 2, "fixed_room_no": "EXAMPLE-R001", "priority": 10, "status_code": "草稿"},
    "teacherScheduleProfile": {"teacher_no": "EXAMPLE-T001", "can_teach_offline": "是", "can_teach_online": "否",
                               "max_online_classes": 1, "max_weekly_periods": 20, "is_active": "是"},
    "teacher": {"teacher_no": "EXAMPLE-T001", "full_name": "示例教师（请修改或删除）", "login_mobile": "",
                "email": "teacher@example.com", "is_head_teacher": "是", "is_labor_dispatch": "否", "gender_code": "女", "teacher_type_code": "专任",
                "title_level_code": "初级", "education_level_code": "本科", "birth_date": date(1990, 1, 1),
                "hire_date": date(2026, 9, 1), "employment_status_code": "在职", "course_capabilities": "EXAMPLE-C001:主讲"},
}
IMPORT_EXAMPLE_NOTICE = "第2行是示例数据，导入前请修改为真实数据，或删除整行示例后再填写。系统不会自动忽略示例行。"


IMPORT_SPECS: dict[str, tuple[str, list[ImportColumn]]] = {
    "feeTreatmentMembers": ("收费待遇名单", [
        ImportColumn("student_no", "学号", True, comment="按当前学校/校区的学号匹配；设置为文本以保留前导零"),
        ImportColumn("student_name", "姓名", False, comment="可选；填写时校验姓名与学号一致，不按姓名匹配学生"),
    ]),
    "feeStructure": ("收费标准", [
        ImportColumn("standard_name", "标准名称", True, comment="同一机构按标准名称匹配；名称请保持唯一"),
        ImportColumn("item_type_code", "项目类型", True, "choice", {"学费": "tuition", "住宿费": "accommodation", "教材费": "textbook", "代收费": "agency", "押金": "deposit", "其他": "other", "生活费": "living", "餐费": "meal"}),
        ImportColumn("unit_price", "单价", True, comment="非负金额，最多两位小数"),
        ImportColumn("billing_cycle_code", "计费周期", True, "choice", {"一次性": "once", "月": "month", "季": "quarter", "学期": "term", "学年": "academic_year", "年": "year"}),
        ImportColumn("valid_from", "生效日期", True, "date"),
        ImportColumn("valid_to", "失效日期", False, "date"),
        ImportColumn("major_names", "适用专业", comment="填写专业编号或名称，多个用中文顿号分隔；空表示全部专业"),
        ImportColumn("is_refundable", "可退", True, "choice", YES_NO),
        ImportColumn("grade_level", "适用年级", False, "int", comment="选填；更新时留空保留原设置"),
        ImportColumn("cohort", "入学年份", False, "int", comment="选填；更新时留空保留原设置"),
        ImportColumn("priority", "同级优先级", False, "int", comment="选填；较大值优先；更新时留空保留原设置"),
    ]),
    "dormRoom": (
        "宿舍",
        [
            ImportColumn("building", "楼栋", True),
            ImportColumn("floor", "楼层", True),
            ImportColumn("room_no", "房间号", True, comment="文本格式，如 001；同一学校内楼栋和房间号共同唯一"),
            ImportColumn("gender", "性别", True, "choice", {"男": "男", "女": "女"}),
            ImportColumn("bed_count", "床位数", True, "int", comment="1—100，自动创建 01、02……床位"),
            ImportColumn("manager", "宿管"),
        ],
    ),
    "dormCheckIn": (
        "入住",
        [
            ImportColumn("student_no", "学号", True, comment="当前学校已有学生，系统按学号匹配"),
            ImportColumn("student_name", "姓名", False, comment="供人工核对，不写入入住记录；留空不影响导入"),
            ImportColumn("building", "楼栋", True, comment="填写已有宿舍的楼栋"),
            ImportColumn("room_no", "房间号", True, comment="文本格式，与宿舍房间号一致，如 001"),
            ImportColumn("bed_no", "床位号", True, comment="与建宿舍时的床位号一致，如 01；只填 1 时按 01 匹配"),
            ImportColumn("check_in_date", "入住日期", True, "date", comment="不能晚于今天"),
        ],
    ),
    "academicYear": (
        "学年",
        [
            ImportColumn("academic_year_no", "学年编号", True, comment="例如：2026-2027"),
            ImportColumn("start_date", "开始日期", True, "date"),
            ImportColumn("end_date", "结束日期", True, "date"),
        ],
    ),
    "term": (
        "学期",
        [
            ImportColumn("academic_year_no", "学年编号", True, comment="填写系统中已有学年编号"),
            ImportColumn("term_no", "学期序号", True, "choice", TERM_NOS),
            ImportColumn("term_name", "学期名称", True, comment="例如：2026秋季学期"),
            ImportColumn("start_date", "开始日期", True, "date"),
            ImportColumn("end_date", "结束日期", True, "date"),
            ImportColumn("teaching_weeks", "教学周数", False, "int"),
            ImportColumn("is_current", "当前学期", False, "choice", YES_NO),
            ImportColumn("is_active", "启用", False, "choice", YES_NO),
        ],
    ),
    "timeSlot": (
        "作息节次", [
            ImportColumn("slot_name", "节次名称", True),
            ImportColumn("sort_no", "排序号", True, "int"),
            ImportColumn("start_time", "开始时间", True, "time"),
            ImportColumn("end_time", "结束时间", True, "time"),
            ImportColumn("slot_type_code", "节次类型", True, "choice", {"上课": "class", "自习": "self_study", "课间/作息": "break", "活动": "activity"}),
            ImportColumn("is_shown_in_timetable", "课表展示", False, "choice", YES_NO),
            ImportColumn("is_schedulable", "允许排课", False, "choice", YES_NO),
            ImportColumn("is_teaching", "计入教学课时", False, "choice", YES_NO),
            ImportColumn("is_active", "启用", False, "choice", YES_NO),
        ],
    ),
    "studentMajor": (
        "班内学生专业", [
            ImportColumn("student_no", "学号", True),
            ImportColumn("class_no", "班级编号", True, comment="仅维护学生当前所在班级，不通过此入口转班"),
            ImportColumn("major_no", "专业编号", True, comment="必须是该班级已绑定的专业"),
        ],
    ),
    "major": (
        "专业",
        [
            ImportColumn("major_no", "专业编号", True),
            ImportColumn("major_name", "专业名称", True),
            ImportColumn("is_active", "启用", False, "choice", YES_NO),
        ],
    ),
    "teacher": (
        "教师",
        [
            ImportColumn("teacher_no", "教师工号", True),
            ImportColumn("full_name", "姓名", True),
            ImportColumn("login_mobile", "登录手机号", False, comment="新增或未关联账号的教师必填；按本校教师工号更新。已有账号保持原登录身份，空白不清空。"),
            ImportColumn("email", "邮箱", False, comment="同步到关联用户的登录邮箱；留空不修改已有邮箱。"),
            ImportColumn("is_head_teacher", "是否班主任", False, "choice", YES_NO, comment="填是时追加班主任角色；不替代班级班主任任职，填否不会撤销其他入口授予的角色。"),
            ImportColumn("is_labor_dispatch", "是否劳务派遣", False, "choice", YES_NO, comment="填写是或否；新增留空默认否，按工号更新时留空保留原值。"),
            ImportColumn("gender_code", "性别", False, "choice", GENDERS),
            ImportColumn("teacher_type_code", "教师类型", True, "choice", TEACHER_TYPES),
            ImportColumn("title_level_code", "职称", False, "choice", TEACHER_TITLES),
            ImportColumn("education_level_code", "学历", False, "choice", EDUCATION_LEVELS),
            ImportColumn("birth_date", "出生日期", False, "date"),
            ImportColumn("hire_date", "入职日期", False, "date"),
            ImportColumn("employment_status_code", "在职状态", False, "choice", EMPLOYMENT_STATUSES),
            ImportColumn("course_capabilities", "课程能力", False, comment="填写课程编号:能力，多个用英文分号分隔；例 DEMO-CHN:主讲;DEMO-MATH:可讲。能力可填主讲、可讲、可代课；仅填编号默认主讲。空白不修改已有能力。"),
        ],
    ),
    "course": (
        "课程",
        [
            ImportColumn("course_no", "课程编号", True),
            ImportColumn("course_name", "课程名称", True),
            ImportColumn("major_no", "所属专业编号", False),
            ImportColumn("course_type_code", "课程类型", True, "choice", COURSE_TYPES),
            ImportColumn("is_lab_required", "需要机房", False, "choice", YES_NO),
            ImportColumn("default_consecutive_periods", "默认连排节数", True, "int"),
            ImportColumn("is_active", "启用", False, "choice", YES_NO),
        ],
    ),
    "teacherCourse": (
        "教师课程能力",
        [
            ImportColumn("teacher_no", "教师工号", True),
            ImportColumn("course_no", "课程编号", True),
            ImportColumn("capability_code", "课程能力", True, "choice", CAPABILITY_TYPES),
            ImportColumn("is_preferred", "首选教师", False, "choice", YES_NO),
        ],
    ),
    "room": (
        "教室场地",
        [
            ImportColumn("room_no", "场地编号", True),
            ImportColumn("room_name", "场地名称", True),
            ImportColumn("room_type_code", "场地类型", True, "choice", ROOM_TYPES),
            ImportColumn("capacity", "容纳人数", True, "int"),
            ImportColumn("is_active", "启用", False, "choice", YES_NO),
        ],
    ),
    "class": (
        "班级",
        [
            ImportColumn("class_no", "班级编号", True),
            ImportColumn("class_name", "班级名称", True),
            ImportColumn("cohort", "届", True, "int", comment="入学年份，如 2026"),
            ImportColumn("grade_level", "当前年级", False, "int"),
            ImportColumn("head_teacher_no", "班主任工号", False, comment="填写本校或本校校区的在任教师工号，无需提前标记班主任；保存任职后自动补齐班主任身份及已绑定账号的班主任角色。"),
            ImportColumn("default_room_no", "固定教室编号", False),
            ImportColumn("major_nos", "专业编号", False, comment="多个专业编号用英文分号分隔，第一个为主专业；空白不修改已有班级专业。专业须已导入同一机构。"),
            ImportColumn("is_active", "启用", False, "choice", YES_NO),
        ],
    ),
    "classMajor": (
        "班级专业",
        [
            ImportColumn("class_no", "班级编号", True),
            ImportColumn("major_no", "专业编号", True),
            ImportColumn("is_primary", "主专业", False, "choice", YES_NO),
            ImportColumn("group_name", "专业方向组名称", False),
        ],
    ),
    "teacherScheduleProfile": (
        "教师排课配置",
        [
            ImportColumn("teacher_no", "教师工号", True),
            ImportColumn("can_teach_offline", "可线下授课", False, "choice", YES_NO),
            ImportColumn("can_teach_online", "可线上授课", False, "choice", YES_NO),
            ImportColumn("max_online_classes", "最多线上班级数", True, "int"),
            ImportColumn("max_weekly_periods", "每周最多课时", True, "int"),
            ImportColumn("is_active", "启用", False, "choice", YES_NO),
        ],
    ),
    "courseOffering": (
        "开课计划",
        [
            ImportColumn("offering_no", "开课编号", True),
            ImportColumn("academic_year_no", "学年编号", True),
            ImportColumn("term_name", "学期名称", True),
            ImportColumn("class_no", "班级编号", True),
            ImportColumn("target_scope_code", "授课对象", True, "choice", TARGET_SCOPES),
            ImportColumn("target_major_no", "方向组专业编号", False, comment="仅专业方向组授课填写"),
            ImportColumn("course_no", "课程编号", True),
            ImportColumn("weekly_periods", "周课时", False, "int"),
            ImportColumn("total_periods", "学期总课时", False, "int"),
            ImportColumn("lead_teacher_no", "主讲教师工号", True),
            ImportColumn("assistant_teacher_no", "协助教师工号", False),
            ImportColumn("delivery_mode_code", "授课方式", True, "choice", DELIVERY_MODES),
            ImportColumn("joint_group_no", "联班组编号", False),
            ImportColumn("is_lab_required", "需要机房", False, "choice", LAB_REQUIREMENTS),
            ImportColumn("consecutive_periods", "连排节数", False, "int"),
            ImportColumn("fixed_room_no", "固定场地编号", False),
            ImportColumn("priority", "排课优先级", True, "int"),
            ImportColumn("status_code", "状态", True, "choice", OFFERING_STATUSES),
        ],
    ),
    "teacherUnavailable": (
        "教师不可排时间",
        [
            ImportColumn("academic_year_no", "学年编号", True),
            ImportColumn("term_name", "学期名称", True),
            ImportColumn("teacher_no", "教师工号", True),
            ImportColumn("weekday", "星期", True, "choice", WEEKDAYS),
            ImportColumn("slot_name", "节次名称", True),
            ImportColumn("reason", "原因", False),
        ],
    ),
    "schedulingRule": (
        "排课规则",
        [
            ImportColumn("academic_year_no", "学年编号", True),
            ImportColumn("term_name", "学期名称", True),
            ImportColumn("rule_no", "规则编号", True),
            ImportColumn("rule_name", "规则名称", True),
            ImportColumn("rule_type_code", "约束类型", True, "choice", RULE_TYPES),
            ImportColumn("is_active", "启用", False, "choice", YES_NO),
            ImportColumn("weight", "权重", True, "int"),
            ImportColumn("description", "说明", False),
        ],
    ),
    "student": (
        "学生",
        [
            ImportColumn("student_no", "学号", True),
            ImportColumn("full_name", "姓名", True),
            ImportColumn("gender_code", "性别", False, "choice", GENDERS),
            # ⚠️ 用**班级编号**而不是名称：班级名称可能重复（同名不同届/不同专业），
            # 按名称匹配会「取创建时间最早的那条」⇒ 学生被分到错误的班。
            ImportColumn("class_no", "班级编号", False, comment="填班级编号（如 2024-CBEC-01），不要填班级名称；重名班级按名称会匹配错"),
            ImportColumn("major_no", "专业编号", False, comment="混班必填，填该生本人的专业编号；班级只关联一个专业时可不填，系统自动带入"),
            ImportColumn("mobile", "手机", True, comment="填写学生本人的 11 位手机号，用于开通登录账号"),
            ImportColumn("admission_date", "入学日期", False, "date"),
            ImportColumn("registration_status_code", "学籍状态", False, "choice", {"在籍": "enrolled", "毕业": "graduated"}),
            ImportColumn("political_status", "政治面貌", False, "choice", {v: v for v in ("群众", "共青团员", "中共党员", "其他")}),
            # 同理：招生老师用**工号**（唯一）而不是姓名（可能重名）
            ImportColumn("admissions_teacher_no", "招生老师工号", False, comment="填教师工号，不要填姓名；同名教师按姓名会匹配错"),
            ImportColumn("insurance_student", "学平险", False, "choice", YES_NO),
            ImportColumn("insurance_family", "家责险", False, "choice", YES_NO),
            ImportColumn("insurance_campus", "校责险", False, "choice", YES_NO),
            ImportColumn("insurance_remark", "保险备注", False),
            ImportColumn("is_active", "启用", False, "choice", YES_NO),
            ImportColumn("identity_no", "身份证号", comment="18 位居民身份证号，必须使用文本格式；留空保留原值，填写需有身份证维护权限"),
            ImportColumn("registration_no", "全国学籍号", comment="使用文本格式；留空保留原值"),
            ImportColumn("ethnicity_code", "民族", kind="choice", choices=ETHNICITIES),
            ImportColumn("native_place", "籍贯", comment="按学籍原文填写，最多 128 字；留空保留原值"),
            ImportColumn("birth_date", "出生日期", kind="date", comment="日期格式 YYYY-MM-DD；留空保留原值"),
        ],
    ),
    "guardian": (
        "监护人",
        [
            ImportColumn("full_name", "姓名", True),
            ImportColumn("gender_code", "性别", False, "choice", GENDERS),
            ImportColumn("mobile", "手机", True, comment="按文本填写，11 位手机号。新建时用它开通家长登录账号，请管理员为新账号重置并安全交付临时密码；已有账号不重置密码"),
            ImportColumn("occupation", "职业", False),
            ImportColumn("work_unit", "工作单位", False),
            ImportColumn("student_no", "学号", True, comment="填写当前账号可维护的学生学号。新建监护人归属该学生所在校区，关联也记在该校区"),
            ImportColumn("relation_code", "关系", True, "choice", GUARDIAN_RELATIONS),
        ],
    ),
    "policyRoster": (
        "参保名单",
        [
            ImportColumn("student_no", "学号", True, comment="按文本填写，保留前导零"),
            ImportColumn("student_name", "姓名", False, comment="仅供人工核对"),
        ],
    ),
    "studentInsurance": (
        "保险",
        [
            ImportColumn("student_no", "学号", True, comment="填写当前学校已有学生的学号，按文本填写以保留前导零"),
            ImportColumn("student_name", "姓名", False, comment="供人工核对，系统按学号匹配，不写入档案；留空不影响导入"),
            ImportColumn("insurance_year", "保险年度", True, "int", comment="2000—2200，同一学生同一年度只能有一条"),
            ImportColumn("insurance_student", "学平险", False, "choice", YES_NO),
            ImportColumn("insurance_family", "家责险", False, "choice", YES_NO),
            ImportColumn("insurance_campus", "校责险", False, "choice", YES_NO),
            ImportColumn("insurance_remark", "备注"),
        ],
    ),
    "physicalExam": (
        "体检",
        [
            ImportColumn("student_no", "学号", True, comment="填写当前学校已有学生的学号，按文本填写以保留前导零"),
            ImportColumn("student_name", "姓名", False, comment="供人工核对，系统按学号匹配，不写入档案；留空不影响导入"),
            ImportColumn("exam_date", "体检日期", True, "date"),
            ImportColumn("exam_no", "报告编号", False, comment="填写后按学号和报告编号更新；留空则按学号和体检日期更新最早一条"),
            ImportColumn("hospital_name", "体检机构"),
            ImportColumn("conclusion", "结论", False, "choice", {"合格": "合格", "复查": "复查", "不合格": "不合格"}, comment="留空时新增默认为合格"),
            ImportColumn("height_cm", "身高cm", False, "decimal"),
            ImportColumn("weight_kg", "体重kg", False, "decimal"),
            ImportColumn("blood_pressure_systolic", "收缩压", False, "int"),
            ImportColumn("blood_pressure_diastolic", "舒张压", False, "int"),
            ImportColumn("pulse", "脉搏", False, "int"),
            ImportColumn("left_vision", "左眼视力"),
            ImportColumn("right_vision", "右眼视力"),
            ImportColumn("left_corrected_vision", "左眼矫正"),
            ImportColumn("right_corrected_vision", "右眼矫正"),
            ImportColumn("color_vision", "色觉", False, "choice", {"正常": "正常", "色弱": "色弱", "色盲": "色盲"}),
            ImportColumn("hearing_left", "听力左", False, "choice", {"正常": "正常", "异常": "异常"}),
            ImportColumn("hearing_right", "听力右", False, "choice", {"正常": "正常", "异常": "异常"}),
            ImportColumn("dental", "口腔"),
            ImportColumn("internal_medicine", "内科"),
            ImportColumn("surgery", "外科"),
            ImportColumn("chest_xray", "胸部X光"),
            ImportColumn("liver_function", "肝功能"),
            ImportColumn("other_findings", "其他检查"),
            ImportColumn("doctor_advice", "医生建议"),
        ],
    ),
    "studentEmployment": (
        "就业",
        [
            ImportColumn("student_no", "学号", True, comment="填写当前学校已有学生的学号，按文本填写以保留前导零"),
            ImportColumn("student_name", "姓名", False, comment="供人工核对，系统按学号匹配，不写入档案；留空不影响导入"),
            ImportColumn("type", "类型", True, "choice", {"实习": "实习", "就业": "就业", "升学": "升学", "意向": "意向"}),
            ImportColumn("company", "单位", True),
            ImportColumn("position", "岗位"),
            ImportColumn("start_date", "开始日期", True, "date"),
            ImportColumn("end_date", "结束日期", False, "date"),
            ImportColumn("status", "状态", True, "choice", {"在岗": "在岗", "实习中": "实习中", "跟踪中": "跟踪中", "未就业": "未就业", "已结束": "已结束"}),
            ImportColumn("note", "备注"),
        ],
    ),
}


def build_import_template(entity: str, *, room_types: dict[str, str] | None = None) -> bytes:
    spec = IMPORT_SPECS.get(entity)
    if spec is None:
        raise AppException(f"不支持的导入类型：{entity}")
    sheet_name, columns = spec
    columns = room_type_columns(columns, room_types)
    wb = Workbook()
    readme = wb.active
    readme.title = "导入说明"
    notes = [
        f"{sheet_name}导入说明",
        "1. 黄色表头为必填字段，蓝色表头为选填字段。",
        "2. 编号用于识别和更新已有数据，请保持同一学校内唯一。",
        "3. 关联字段必须引用系统中已经存在的数据；第二阶段数据请在第一阶段基础资料完成后，按教师排课配置、开课计划、教师不可排时间、排课规则的顺序导入。",
        "4. 日期使用 YYYY-MM-DD，时间使用 HH:mm。",
    ]
    if entity == "policyRoster":
        notes = ["参保名单：每行一名学生，学号必填，姓名选填。保单、险种和登记年度在页面选择。"]
    if entity == "feeTreatmentMembers":
        notes = [
            "收费待遇名单：一行一名学生，学号必填，姓名可选；最多5000行、5MB，仅支持.xlsx。",
            "学号按当前组所属学校/校区及授权范围匹配，建议使用文本格式以保留前导零；填写姓名时必须与学号一致。",
            "仅新增：加入文件中的新成员，保留原名单，已有成员不重复加入。",
            "覆盖：以文件作为本组完整名单，文件外的原成员移出，保留加入/退出历史；不改变其他组或历史收费金额。",
            "任何错误整批不应用；文件重复学号须先修正，空文件不能清空名单。",
        ]
    if entity == "feeStructure":
        notes = [
            "收费标准导入说明：请在‘收费标准’工作表填写，一行一个标准；最多2000行、5MB，仅支持.xlsx。",
            "标准名称在当前机构内用于匹配；仅新增模式不覆盖已有标准，允许更新时替换该标准的金额、类型、有效期、适用专业及可退设置。",
            "项目类型、计费周期、可退从下拉选择；金额为非负数，最多两位小数；日期填写YYYY-MM-DD，失效日不包含在有效期内。",
            "适用专业填写当前机构的专业编号或唯一名称，多个用顿号分隔；留空表示全部专业。",
            "逐行保存，错误行不写入，成功行会保留；请按导入结果修正失败行后重试。导入不会自动出账。",
        ]
    if entity == "dormRoom":
        notes = [
            "宿舍导入说明：一行代表一间宿舍，红字黄色表头必填，蓝色表头选填。",
            "只新增当前登录学校/校区的宿舍；楼栋和房间号组合不能重复，已有宿舍不覆盖。",
            "床位数为 1—100 的整数，自动创建 01、02……床位；房间号请按文本填写以保留前导零。",
            "整批校验通过才保存，任一行错误整批不导入；空行忽略，最多 2000 行、5MB，仅支持 .xlsx。",
            "本模板不办理学生入住；入住请在入住记录页导入，调宿与退宿请在对应页面操作。",
        ]
    if entity == "dormCheckIn":
        notes = [
            "入住导入说明：一行是一名已有学生入住一个已有床位。红字黄色表头必填，蓝色表头选填。",
            "1. 学号必须是当前学校已有、启用的在校学生，系统按学号匹配。姓名供人工核对，不写入记录，留空不影响导入。",
            "2. 楼栋、房间号、床位号必须对应已建宿舍。房间号按文本填写；床位号与自动生成的 01、02 一致，只填 1 时按 01 匹配。",
            "3. 学生性别须与宿舍性别一致。学生已有在住床位，或床位已有在住学生时，该行不能导入。调宿和退宿不在本模板办理。",
            "4. 入住日期不能晚于今天。整批校验通过才保存，任一行错误整批不导入；空行忽略，最多 2000 行、5MB，仅支持 .xlsx。",
        ]
    if entity == "guardian":
        notes = [
            "监护人导入说明：一行同时维护一名监护人及其与一名学生的关联。红字黄色表头必填，蓝色表头选填。",
            "1. 学号在当前账号可维护的学生中匹配，不使用登录账号的主组织。同一监护人绑定多名学生时，姓名和手机保持一致并各占一行。",
            "2. 手机必填。有手机号时按手机号合并已有监护人，不限校区；新建监护人同时开通家长登录账号，请管理员为新账号重置并安全交付临时密码。已有账号不重置密码。",
            "3. 新建的监护人记在该学生所在校区，关联也记在该校区。已有监护人档案保持原组织，不因导入改到另一个校区。",
            "4. 仅新增时，已有关联不覆盖；允许更新时，按学号更新关系，选填单元格留空保留旧值。",
            "5. 整批校验通过才保存，任一行错误整批不导入；空行忽略，最多 2000 行、5MB，仅支持 .xlsx。",
        ]
    if entity == "student":
        notes = [
            "学生导入说明：字段按学生列表中可填写字段的顺序排列，红字黄色表头必填。",
            "1. 学号、姓名和学生本人手机号必填。新生使用手机号登录；允许更新时按学号匹配学生。",
            "2. 班级、招生老师填写当前学校中已有的编号。",
            "3. 选填单元格留空保留旧值；日期格式 YYYY-MM-DD。学号、手机、身份证号和全国学籍号按文本填写，填写身份证号需有身份证维护权限。",
            "4. 住宿类型、缴费状态、最近体检由业务记录汇总，不通过模板填写；保险选项对应本年度保险记录。",
            "5. 仅支持在籍、毕业登记；休学、复学、转学、退学请通过学籍审批办理。请使用当前模板，不接受已移除的字段。",
        ]
    if entity == "studentInsurance":
        notes = [
            "保险导入说明：一行是一名已有学生的一个年度保险。红字黄色表头必填，蓝色表头选填。",
            "1. 学号必须是当前学校已有学生，系统按学号匹配。姓名供人工核对，不写入档案，留空不影响导入。同一学生同一年度只能有一条记录。",
            "2. 仅新增时，已有年度不覆盖；允许更新时按学号和保险年度更新，选填单元格留空保留旧值。",
            f"3. 整批校验通过才保存，任一行错误整批不导入；空行忽略，最多 2000 行、{MAX_INSURANCE_IMPORT_MB} MB，仅支持 .xlsx。",
            "4. 也可直接导入带「身份证号码」「（是/否）购买保险」的名单。先在页面选择险种，填「是」只登记选中的险种，填「否」跳过。名单按行导入，错误行在结果中提示。",
        ]
    if entity == "physicalExam":
        notes = [
            "体检导入说明：一行是一名已有学生的一次体检。红字黄色表头必填，蓝色表头选填。",
            "1. 学号必须是当前学校已有学生，系统按学号匹配。姓名供人工核对，不写入档案，留空不影响导入。填写报告编号时按学号和报告编号更新；未填时按学号和体检日期更新最早一条。",
            "2. 结论留空时新增默认为合格。身高、体重用于计算 BMI。附件请在学生档案中单独上传。",
            "3. 仅新增时不覆盖已有记录；允许更新时，选填单元格留空保留旧值。",
            "4. 整批校验通过才保存，任一行错误整批不导入；空行忽略，最多 2000 行、5MB，仅支持 .xlsx。",
        ]
    if entity == "studentEmployment":
        notes = [
            "就业导入说明：一行是一名已有学生的一条实习、就业、升学或意向记录。红字黄色表头必填，蓝色表头选填。",
            "1. 学号必须是当前学校已有学生，系统按学号匹配。姓名供人工核对，不写入档案，留空不影响导入。按学号、类型、单位和开始日期匹配已有记录。",
            "2. 结束日期不能早于开始日期。不导入就业回访和统计扩展字段。",
            "3. 仅新增时不覆盖已有记录；允许更新时，选填单元格留空保留旧值。",
            "4. 整批校验通过才保存，任一行错误整批不导入；空行忽略，最多 2000 行、5MB，仅支持 .xlsx。",
        ]
    example = ACADEMIC_IMPORT_EXAMPLES.get(entity)
    if example:
        notes.insert(1, IMPORT_EXAMPLE_NOTICE)
        notes.append("示例中的 EXAMPLE 编号仅用于展示填写方式；关联编号请替换为当前学校实际已有的编号。")
    for note in notes:
        readme.append([note])
    readme.column_dimensions["A"].width = 110
    if example:
        notice_cell = readme.cell(2, 1)
        notice_cell.font = Font(bold=True, color="9C0006")
        notice_cell.fill = PatternFill("solid", fgColor="FFF2CC")
        notice_cell.alignment = Alignment(wrap_text=True, vertical="center")
        readme.row_dimensions[2].height = 42

    ws = wb.create_sheet(sheet_name)
    required_fill = PatternFill("solid", fgColor="FFF2CC")
    optional_fill = PatternFill("solid", fgColor="1F4E79")
    optional_font = Font(color="FFFFFF", bold=True)
    for index, column in enumerate(columns, 1):
        cell = ws.cell(1, index, column.label)
        cell.fill = required_fill if column.required else optional_fill
        cell.font = Font(bold=True, color="FF0000") if column.required else optional_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        if column.comment:
            cell.comment = Comment(column.comment, "系统")
        ws.column_dimensions[get_column_letter(index)].width = max(14, min(len(column.label) + 10, 26))
        if column.kind == "text":
            ws.column_dimensions[get_column_letter(index)].number_format = "@"
        if column.choices:
            formula = f'"{",".join(column.choices.keys())}"'
            if column.field == 'room_type_code':
                # 可扩展类型避免 Excel 内联列表的255字符限制及名称中的逗号。
                source = wb.create_sheet('场地类型选项')
                source.sheet_state = 'hidden'
                for option_row, label in enumerate(column.choices, 1):
                    source.cell(option_row, 1, label)
                formula = f"'场地类型选项'!$A$1:$A${len(column.choices)}"
            validation = DataValidation(type="list", formula1=formula, allow_blank=not column.required)
            validation.error = "请从下拉列表中选择"
            validation.showErrorMessage = True
            ws.add_data_validation(validation)
            letter = get_column_letter(index)
            validation.add(f"{letter}2:{letter}{MAX_TEMPLATE_ROWS + 1}")
    if example:
        for index, column in enumerate(columns, 1):
            cell = ws.cell(2, index, example.get(column.field))
            cell.fill = PatternFill("solid", fgColor="FFF8E1")
            cell.font = Font(color="7F6000", italic=True)
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            cell.comment = Comment(IMPORT_EXAMPLE_NOTICE, "系统")
            if column.kind == "text":
                cell.number_format = "@"
            elif column.kind == "date":
                cell.number_format = "yyyy-mm-dd"
        ws.row_dimensions[2].height = 42
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}1"
    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def import_max_bytes(entity: str) -> int:
    return MAX_INSURANCE_IMPORT_MB * 1024 * 1024 if entity in {"studentInsurance", "policyRoster"} else MAX_IMPORT_BYTES


def parse_import_workbook(
    entity: str,
    content: bytes,
    filename: str,
    *, room_types: dict[str, str] | None = None,
) -> tuple[list[tuple[int, dict[str, Any]]], list[EducationImportError]]:
    spec = IMPORT_SPECS.get(entity)
    if spec is None:
        raise AppException(f"不支持的导入类型：{entity}")
    max_bytes = import_max_bytes(entity)
    if len(content) > max_bytes:
        raise AppException(f"Excel 文件过大（上限 {max_bytes // (1024 * 1024)} MB）")
    if not filename.lower().endswith(".xlsx"):
        raise AppException("仅支持 .xlsx 导入模板")
    try:
        workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:
        raise AppException("Excel 文件损坏或格式不正确") from exc

    sheet_name, columns = spec
    columns = room_type_columns(columns, room_types)
    if entity not in {"studentInsurance", "policyRoster"} and sheet_name not in workbook.sheetnames:
        workbook.close()
        return [], [EducationImportError(row=1, message=f"缺少「{sheet_name}」工作表")]
    if entity == "policyRoster" and sheet_name not in workbook.sheetnames and "保险" in workbook.sheetnames:
        sheet_name = "保险"
    sheet = workbook[sheet_name] if sheet_name in workbook.sheetnames else workbook.worksheets[0]
    header_row = 1
    insurance_roster = False
    if entity in {"studentInsurance", "policyRoster"}:
        aliases = {"身份证号": "身份证号码", "是否购买保险": "（是/否）购买保险", "购买保险": "（是/否）购买保险"}
        for row_no, values in enumerate(sheet.iter_rows(max_row=2, values_only=True), 1):
            headers = [str(value or "").strip() for value in values]
            headers = [aliases.get(label, label) for label in headers]
            if all(column.label in headers for column in INSURANCE_ROSTER_COLUMNS):
                insurance_roster = True
                columns = INSURANCE_ROSTER_COLUMNS
                header_row = row_no
                break
            if entity == "policyRoster" and INSURANCE_ROSTER_COLUMNS[0].label in headers:
                insurance_roster = True
                columns = INSURANCE_ROSTER_COLUMNS[:1]
                header_row = row_no
                break
        if entity == "studentInsurance" and not insurance_roster and sheet_name not in workbook.sheetnames:
            workbook.close()
            return [], [EducationImportError(row=1, message="请上传保险模板或包含「身份证号码」「（是/否）购买保险」的名单")]
    # 部分合法的第三方 Excel 不保存 dimension；只读模式须先计算有效范围。
    if sheet.max_column is None or sheet.max_row is None:
        sheet.calculate_dimension(force=True)
    expected = [column.label for column in columns]
    if entity in FLEXIBLE_HEADER_ENTITIES:
        if not insurance_roster:
            headers = [str(sheet.cell(1, index).value or "").strip() for index in range(1, sheet.max_column + 1)]
        # 保险名单仅使用学生证件和购买状态，忽略监护人等其他列。
        nonempty = [h for h in headers if h and (
            (not insurance_roster and entity != "policyRoster") or h in expected)]
        missing = [c.label for c in columns if c.required and c.label not in headers]
        unknown = [h for h in nonempty if h not in expected]
        if missing or unknown or len(nonempty) != len(set(nonempty)):
            message = "；".join(filter(None, [f"缺少必填列：{'、'.join(missing)}" if missing else "",
                f"无法识别的列：{'、'.join(unknown)}" if unknown else "", "表头重复" if len(nonempty) != len(set(nonempty)) else ""]))
            workbook.close()
            return [], [EducationImportError(row=header_row, message=message)]
        column_map = {c.label: c for c in columns}
        positions = [(i, column_map[h]) for i, h in enumerate(headers) if h in column_map]
    else:
        positions = list(enumerate(columns))
    actual = [str(sheet.cell(1, index).value or "").strip() for index in range(1, len(columns) + 1)]
    if entity not in FLEXIBLE_HEADER_ENTITIES and actual != expected:
        workbook.close()
        return [], [EducationImportError(row=1, message="模板表头已被修改，请重新下载模板")]

    rows: list[tuple[int, dict[str, Any]]] = []
    errors: list[EducationImportError] = []
    first_data_row = header_row + 1
    for row_no, values in enumerate(sheet.iter_rows(min_row=first_data_row, max_col=sheet.max_column if entity in FLEXIBLE_HEADER_ENTITIES else len(columns), values_only=True), first_data_row):
        if not any(value is not None and str(value).strip() for value in values):
            continue
        payload: dict[str, Any] = {}
        max_rows = 5000 if entity == "feeTreatmentMembers" else MAX_TEMPLATE_ROWS
        if len(rows) >= max_rows:
            workbook.close()
            raise AppException(f"单次最多导入 {max_rows} 条数据")
        for index, column in positions:
            raw_value = values[index] if index < len(values) else None
            if entity in FLEXIBLE_HEADER_ENTITIES and not column.required and (raw_value is None or str(raw_value).strip() == ""):
                continue
            try:
                value = _convert(raw_value, column)
            except ValueError as exc:
                errors.append(EducationImportError(row=row_no, field=column.label, message=f"{column.label}：{exc}"))
                continue
            if column.required and value in (None, ""):
                errors.append(EducationImportError(row=row_no, field=column.label, message=f"请填写：{column.label}"))
            payload[column.field] = value
        rows.append((row_no, payload))
    workbook.close()
    return rows, errors


def _convert(value: Any, column: ImportColumn) -> Any:
    if value is None or (isinstance(value, str) and not value.strip()):
        if column.field in {"is_active", "can_teach_offline"}:
            return True
        if column.field in {"is_current", "is_preferred", "is_primary", "can_teach_online", "is_lab_required"}:
            return None if column.choices is LAB_REQUIREMENTS else False
        return None
    if column.field == "identity_no":
        from app.modules.masterdata.identity import normalize_id_card

        if not isinstance(value, str):
            raise ValueError("必须按文本填写，避免 Excel 丢失精度")
        number = normalize_id_card(value)
        if number is None:
            raise ValueError("格式或校验位无效")
        return number
    if column.kind == "choice":
        key = str(value).strip()
        if not column.choices or key not in column.choices:
            raise ValueError("请从下拉列表中选择")
        return column.choices[key]
    if column.kind == "decimal":
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("必须填写数字") from exc
    if column.kind == "int":
        try:
            number = float(value)
            if not number.is_integer():
                raise ValueError()
            return int(number)
        except (TypeError, ValueError) as exc:
            raise ValueError("必须填写整数") from exc
    if column.kind == "date":
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
            try:
                return datetime.strptime(str(value).strip(), fmt).date()
            except ValueError:
                continue
        raise ValueError("日期格式应为 YYYY-MM-DD")
    if column.kind == "time":
        if isinstance(value, datetime):
            return value.time().replace(second=0, microsecond=0)
        if isinstance(value, time):
            return value.replace(second=0, microsecond=0)
        for fmt in ("%H:%M", "%H:%M:%S"):
            try:
                return datetime.strptime(str(value).strip(), fmt).time()
            except ValueError:
                continue
        raise ValueError("时间格式应为 HH:mm")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if column.field in {"student_no", "registration_no", "admissions_teacher_no", "class_no", "major_no"} and abs(value) >= 10**15:
            raise ValueError("长编号必须按文本填写，避免 Excel 丢失精度")
        if isinstance(value, int) or value.is_integer():
            return str(int(value))
    return str(value).strip()


__all__ = [
    "IMPORT_SPECS",
    "XLSX_MEDIA_TYPE",
    "build_import_template",
    "parse_import_workbook",
]
