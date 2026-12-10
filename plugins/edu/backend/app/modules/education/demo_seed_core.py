"""教务基础演示数据（可重复执行）：学年学期、作息节次、场地、专业、课程、教师、班级、学生学籍、监护、开课任课、课表、调代课、考勤。

学校：根学校组织（org_no=default / 示例学校）。
演示账号：homeroom@example.com 为教师（T002 班主任演示）并任 2024-CBEC-01 班主任；student@example.com 为该班学生；
parent@example.com 为该学生的监护人（账号由 ensure_tenant_user 确保存在）；teacher@example.com 为任课教师 T006。
学号为 STU2025xxxx，student@example.com 为 STU20250001。该生另有证书、技能、荣誉、班级与部门职位、一条安全事件违纪记录、一次体检和一条晚归查寝。
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from sqlmodel import select

from app.framework.db.models import utc_now
from app.modules.department.models import SysDepartment
from app.modules.organization.models import SysOrg
from app.modules.user_profile.provisioning import ensure_tenant_user

from .models import (
    EduAcademicYear,
    EduAttendanceRecord,
    EduAttendanceSession,
    EduClass,
    EduClassHeadTeacher,
    EduClassMajor,
    EduClassMember,
    EduCourse,
    EduCourseOffering,
    EduGuardian,
    EduMajor,
    EduOfferingTeacher,
    EduRegistration,
    EduRoom,
    EduScheduleEntry,
    EduSchedulePlan,
    EduSchedulingRule,
    EduStudent,
    EduStudentGuardian,
    EduTeacher,
    EduTeacherCourse,
    EduTeacherScheduleProfile,
    EduTeacherUnavailable,
    EduTerm,
    EduTimeSlot,
)
from app.modules.hr.service import hire as hr_hire

from .repository import TEACHER_EMPLOYEE_TYPES, ensure_person
from .dormitory_models import EduDormAssignment, EduDormBed, EduDormCheck, EduDormCheckLine, EduDormRoom
from .student_archive_models import EduStudentCertificate, EduStudentHonor, EduStudentPost, EduStudentSkill
from .student_models import EduStudentPhysicalExam
from app.modules.safety_incident.models import EduSafetyIncident, EduSafetyIncidentAction, EduSafetyIncidentStudent
from app.modules.user_profile.models import SysUser

# 演示数据中的教师职称 → 聘任职称等级（字典 hr_title_level）
DEMO_TITLE_LEVELS = {"none": "none", "junior": "assistant", "intermediate": "intermediate", "senior": "associate_senior", "professor": "senior"}
from .schedule_change_models import EduScheduleChange
from .schedule_change_repository import schedule_change_repository

DEMO_PASSWORD = "Demo@123456"
SCHOOL_ORG_NO = "default"
CURRENT_YEAR = "2026-2027"
CURRENT_TERM = "2026秋季学期"

ACADEMIC_YEARS = [
    ("2025-2026", date(2025, 9, 1), date(2026, 8, 31)),
    ("2026-2027", date(2026, 9, 1), date(2027, 8, 31)),
]
TERMS = [
    ("2025-2026", 2, "2026春季学期", date(2026, 2, 23), date(2026, 7, 10), 20, False),
    ("2026-2027", 1, "2026秋季学期", date(2026, 9, 1), date(2027, 1, 22), 20, True),
    ("2026-2027", 2, "2027春季学期", date(2027, 2, 22), date(2027, 7, 9), 20, False),
]
# 名称、排序、开始、结束、类型（字典 edu_slot_type）、课表展示、可排课、计入课时
TIME_SLOTS = [
    ("起床、洗漱（内务）", 10, "06:30", "07:00", "break", False, False, False),
    ("晨练", 20, "07:00", "07:20", "activity", False, False, False),
    ("早餐、小扫除（第一批07:10/第二批07:20）", 30, "07:10", None, "break", False, False, False),
    ("预备铃", 40, "07:50", None, "break", False, False, False),
    ("宿舍锁门", 50, "07:55", None, "break", False, False, False),
    ("早读", 60, "08:00", "08:20", "self_study", True, True, False),
    ("第1节", 70, "08:25", "09:10", "class", True, True, True),
    ("第2节", 80, "09:20", "10:05", "class", True, True, True),
    ("课间操（眼保健操）", 90, "10:05", "10:35", "activity", True, False, False),
    ("第3节", 100, "10:35", "11:20", "class", True, True, True),
    ("第4节", 110, "11:30", "12:15", "class", True, True, True),
    ("午餐（错峰安排，以班主任通知为准）", 120, "12:05", "12:50", "break", True, False, False),
    ("午休", 130, "12:50", "14:10", "break", True, False, False),
    ("课前准备（预备铃、内务整理、小扫除、宿舍锁门及班主任训话）", 140, "14:10", "14:30", "break", True, False, False),
    ("第5节", 150, "14:30", "15:15", "class", True, True, True),
    ("眼保健操及课间休息", 160, "15:15", "15:30", "break", True, False, False),
    ("第6节", 170, "15:30", "16:15", "class", True, True, True),
    ("第7节（社团活动课）", 180, "16:25", "17:10", "activity", True, True, False),
    ("晚餐", 190, "17:10", "18:10", "break", True, False, False),
    ("小扫除、生活料理及锻炼", 200, "18:10", "18:50", "break", True, False, False),
    ("晚间课前准备（预备铃、班主任训话）", 210, "18:50", "19:00", "break", True, False, False),
    ("第8节", 220, "19:00", "19:45", "class", True, True, True),
    ("第9节", 230, "19:55", "20:40", "class", True, True, True),
    ("寝室关门、班主任查寝", 240, "21:00", None, "break", False, False, False),
    ("熄灯就寝", 250, "21:30", None, "break", False, False, False),
]
MAJORS = [("CBEC", "跨境电子商务"), ("ECOM", "电子商务"), ("COMP", "计算机应用")]
# 工号、姓名、类型、职称、学历、入职日期
TEACHERS = [
    ("T001", "演示人员20", "part_time", "none", "bachelor", date(2024, 9, 1)),
    ("T002", "班主任演示", "full_time", "intermediate", "bachelor", date(2021, 8, 20)),
    ("T003", "演示人员26", "full_time", "senior", "bachelor", date(2019, 8, 20)),
    ("T004", "演示人员48", "full_time", "intermediate", "master", date(2022, 8, 22)),
    ("T005", "演示人员37", "full_time", "intermediate", "bachelor", date(2020, 8, 24)),
    ("T260201-HT", "2602-1班主任（待完善）", "full_time", "junior", "bachelor", date(2026, 9, 1)),
    ("T007", "演示人员33", "full_time", "junior", "bachelor", date(2026, 9, 1)),
    ("T008", "演示人员18", "full_time", "junior", "bachelor", date(2026, 9, 1)),
    ("T009", "演示人员31", "full_time", "junior", "bachelor", date(2026, 9, 1)),
    ("T010", "演示人员13", "full_time", "junior", "bachelor", date(2026, 9, 1)),
    ("T011", "演示人员11", "full_time", "junior", "bachelor", date(2026, 9, 1)),
    ("T012", "演示人员25", "full_time", "junior", "bachelor", date(2026, 9, 1)),
    ("T013", "演示人员46", "full_time", "junior", "bachelor", date(2026, 9, 1)),
    ("T014", "演示人员32", "full_time", "junior", "bachelor", date(2026, 9, 1)),
    ("T015", "演示人员15", "full_time", "junior", "bachelor", date(2026, 9, 1)),
    ("T006", "任课教师演示", "full_time", "intermediate", "bachelor", date(2023, 8, 20)),
]
HOMEROOM_TEACHER_NO = "T002"
SUBJECT_TEACHER_NO = "T006"  # 演示账号 teacher@example.com
ROOMS = [
    ("JX101", "教学楼101", "classroom", 50),
    ("JX102", "教学楼102", "classroom", 50),
    ("JX201", "教学楼201", "classroom", 50),
    ("JF301", "计算机房301", "computer_lab", 50),
    ("JF302", "计算机房302", "computer_lab", 50),
    ("SX401", "电商实训室401", "training_room", 50),
    ("CL260201", "2602-1教室", "classroom", 50),
    ("ECOM-LAB5", "电商实训室5", "training_room", 50),
    ("PC-LAB2", "公共机房2", "computer_lab", 50),
]
COURSES = [
    ("CBEC-OPS", "跨境电商运营", "CBEC", "professional", True, 2),
    ("CBEC-LIVE", "跨境直播实务", "CBEC", "professional", True, 2),
    ("EC-DATA", "电商数据分析", "ECOM", "professional", True, 2),
    ("COMP-OFFICE", "计算机应用基础", "COMP", "professional", True, 2),
    ("PUBLIC-CHN", "语文", None, "public", False, 1),
    ("PUBLIC-MATH", "数学", None, "public", False, 1),
    ("PUBLIC-ENG", "英语", None, "public", False, 1),
    ("SELF-STUDY", "自习", None, "self_study", False, 1),
    ("FIXED-ACT", "体育锻炼/劳动·心理健康", None, "activity", False, 1),
    ("ECOM-PRACTICE", "电商实训", "ECOM", "professional", True, 2),
    ("PUBLIC-SPORT", "体育", None, "public", False, 1),
    ("PUBLIC-IT", "信息技术", None, "public", False, 1),
    ("PUBLIC-ART", "艺术", None, "public", False, 1),
    ("ECOM-INTRO", "电商概论", "ECOM", "professional", False, 1),
    ("PUBLIC-SAFETY", "安全教育", None, "activity", False, 1),
    ("PUBLIC-CLEANUP", "大扫除", None, "activity", False, 1),
    ("PUBLIC-IDEOLOGY", "思政", None, "public", False, 1),
    ("MORNING-ASSEMBLY", "升旗/素养", None, "activity", False, 1),
    ("MORNING-CHN", "语文早读", None, "activity", False, 1),
    ("MORNING-ENG", "英语早读", None, "activity", False, 1),
    ("ACT-EXERCISE", "体育锻炼", None, "activity", False, 1),
    ("ACT-LABOR-MENTAL", "劳动/心理健康", None, "activity", False, 1),
]
TEACHER_COURSES = [
    ("T001", "CBEC-OPS", "primary", True), ("T001", "CBEC-LIVE", "primary", True),
    ("T002", "CBEC-OPS", "qualified", False), ("T002", "PUBLIC-CHN", "primary", True),
    ("T003", "PUBLIC-MATH", "primary", True), ("T003", "EC-DATA", "qualified", False),
    ("T004", "PUBLIC-ENG", "primary", True), ("T004", "PUBLIC-CHN", "substitute", False),
    # 线上联班协助教师同样需要具备该课程能力。
    ("T003", "CBEC-OPS", "qualified", False), ("T004", "CBEC-OPS", "qualified", False),
    ("T005", "COMP-OFFICE", "primary", True), ("T005", "EC-DATA", "substitute", False),
    *[("T260201-HT", code, "primary", True) for code in (
        "SELF-STUDY", "PUBLIC-SAFETY", "PUBLIC-CLEANUP", "MORNING-ASSEMBLY", "MORNING-CHN", "MORNING-ENG", "ACT-EXERCISE", "ACT-LABOR-MENTAL"
    )],
    ("T007", "ECOM-PRACTICE", "primary", True), ("T008", "PUBLIC-MATH", "primary", True),
    ("T009", "PUBLIC-CHN", "primary", True), ("T010", "PUBLIC-SPORT", "primary", True),
    ("T011", "PUBLIC-IT", "primary", True), ("T012", "PUBLIC-ART", "primary", True),
    ("T013", "ECOM-INTRO", "primary", True), ("T014", "PUBLIC-ENG", "primary", True),
    ("T015", "PUBLIC-IDEOLOGY", "primary", True),
    ("T006", "PUBLIC-MATH", "qualified", False), ("T006", "PUBLIC-CHN", "substitute", False),
]
# 班级编号、名称、届、年级、班主任、学生人数、固定教室
CLASSES = [
    ("2024-CBEC-01", "2024级跨境电子商务1班", 2024, 3, "T002", 12, "JX101"),
    ("2025-CBEC-01", "2025级跨境电子商务1班", 2025, 2, "T003", 10, "JX102"),
    ("2026-ECOM-01", "2026级电子商务1班", 2026, 1, "T004", 10, "JX201"),
    ("2024-MIX-01", "2024级跨境电商/电子商务综合班", 2024, 3, "T005", 10, "JX201"),
    ("2602-1", "2602-1（电商）", 2026, 1, "T260201-HT", 10, "CL260201"),
]
CLASS_MAJORS = [
    ("2024-CBEC-01", "CBEC", True, None, None), ("2025-CBEC-01", "CBEC", True, None, None),
    ("2026-ECOM-01", "ECOM", True, None, None), ("2602-1", "ECOM", True, None, None),
    ("2024-MIX-01", "CBEC", True, "跨境电商组", 5), ("2024-MIX-01", "ECOM", False, "电子商务组", 5),
]
SCHEDULE_PROFILES = [
    ("T001", False, True, 4, 20), ("T002", True, False, 1, 24), ("T003", True, False, 1, 24), ("T004", True, False, 1, 24),
    ("T005", True, False, 1, 24), ("T260201-HT", True, False, 1, 24), ("T007", True, False, 1, 30),
    *[(code, True, False, 1, 24) for code in ("T006", "T008", "T009", "T010", "T011", "T012", "T013", "T014", "T015")],
]
# 开课编号、班级、授课对象、方向组专业、课程、周课时、主讲、协助、授课方式、联班组、连排、场地、优先级
OFFERINGS = [
    ("OPS-J01-A", "2024-CBEC-01", "whole_class", None, "CBEC-OPS", 4, "T001", "T002", "online_joint", "OPS-ONLINE-01", 4, "JF301", 90),
    ("OPS-J01-B", "2025-CBEC-01", "whole_class", None, "CBEC-OPS", 4, "T001", "T003", "online_joint", "OPS-ONLINE-01", 4, "JF302", 70),
    ("OPS-J01-C", "2026-ECOM-01", "whole_class", None, "CBEC-OPS", 4, "T001", "T004", "online_joint", "OPS-ONLINE-01", 4, "SX401", 70),
    ("MIX-DATA-01", "2024-MIX-01", "major_group", "ECOM", "EC-DATA", 4, "T003", None, "offline", None, 4, "JF302", 95),
    ("CHN-CBEC24-01", "2024-CBEC-01", "whole_class", None, "PUBLIC-CHN", 3, "T002", None, "offline", None, 1, "JX101", 50),
    ("MATH-CBEC24-01", "2024-CBEC-01", "whole_class", None, "PUBLIC-MATH", 2, "T003", "T006", "offline", None, 1, "JX101", 55),
    ("MATH-CBEC25-01", "2025-CBEC-01", "whole_class", None, "PUBLIC-MATH", 3, "T003", None, "offline", None, 1, "JX102", 50),
    ("ENG-EC26-01", "2026-ECOM-01", "whole_class", None, "PUBLIC-ENG", 3, "T004", None, "offline", None, 1, "JX201", 50),
    ("260201-MORN-ASSEMBLY", "2602-1", "whole_class", None, "MORNING-ASSEMBLY", 1, "T260201-HT", None, "offline", None, 1, "CL260201", 30),
    ("260201-MORN-CHN", "2602-1", "whole_class", None, "MORNING-CHN", 2, "T260201-HT", None, "offline", None, 1, "CL260201", 30),
    ("260201-MORN-ENG", "2602-1", "whole_class", None, "MORNING-ENG", 2, "T260201-HT", None, "offline", None, 1, "CL260201", 30),
    ("260201-ECOM-PRACTICE", "2602-1", "whole_class", None, "ECOM-PRACTICE", 18, "T007", None, "offline", None, 2, "ECOM-LAB5", 95),
    ("260201-MATH", "2602-1", "whole_class", None, "PUBLIC-MATH", 2, "T008", None, "offline", None, 1, "CL260201", 60),
    ("260201-CHN", "2602-1", "whole_class", None, "PUBLIC-CHN", 2, "T009", None, "offline", None, 1, "CL260201", 60),
    ("260201-SPORT", "2602-1", "whole_class", None, "PUBLIC-SPORT", 2, "T010", None, "offline", None, 1, "CL260201", 50),
    ("260201-IT", "2602-1", "whole_class", None, "PUBLIC-IT", 3, "T011", None, "offline", None, 1, "PC-LAB2", 55),
    ("260201-SELF-STUDY", "2602-1", "whole_class", None, "SELF-STUDY", 4, "T260201-HT", None, "offline", None, 1, "CL260201", 35),
    ("260201-ART", "2602-1", "whole_class", None, "PUBLIC-ART", 1, "T012", None, "offline", None, 1, "CL260201", 45),
    ("260201-ECOM-INTRO", "2602-1", "whole_class", None, "ECOM-INTRO", 2, "T013", None, "offline", None, 1, "CL260201", 55),
    ("260201-ENG", "2602-1", "whole_class", None, "PUBLIC-ENG", 2, "T014", None, "offline", None, 1, "CL260201", 60),
    ("260201-SAFETY", "2602-1", "whole_class", None, "PUBLIC-SAFETY", 1, "T260201-HT", None, "offline", None, 1, "CL260201", 30),
    ("260201-CLEANUP", "2602-1", "whole_class", None, "PUBLIC-CLEANUP", 1, "T260201-HT", None, "offline", None, 1, "CL260201", 30),
    ("260201-IDEOLOGY", "2602-1", "whole_class", None, "PUBLIC-IDEOLOGY", 2, "T015", None, "offline", None, 1, "CL260201", 55),
    ("260201-EXERCISE", "2602-1", "whole_class", None, "ACT-EXERCISE", 4, "T260201-HT", None, "offline", None, 1, "CL260201", 30),
    ("260201-LABOR-MENTAL", "2602-1", "whole_class", None, "ACT-LABOR-MENTAL", 1, "T260201-HT", None, "offline", None, 1, "CL260201", 30),
]
TEACHER_UNAVAILABLE = [
    ("T001", 1, "第1节", "企业兼职教师该时段不可授课"),
    ("T001", 3, "第6节", "企业会议"),
    ("T002", 2, "第5节", "教研活动"),
    ("T004", 5, "第1节", "固定值班"),
]
RULES = [
    ("NO_RESOURCE_CONFLICT", "教师、班级、场地不可冲突", "hard", 100, "同一时段不得重复占用线下教师、协助教师、班级或场地"),
    ("TEACHER_UNAVAILABLE", "遵守教师不可排时间", "hard", 100, "不得排入已登记的教师不可排时段"),
    ("ONLINE_JOINT_LIMIT", "线上联班数量不超上限", "hard", 100, "线上主讲可同时覆盖多个班级，但不得超过教师配置上限"),
    ("ONLINE_ASSISTANT_REQUIRED", "线上课堂必须有协助教师", "hard", 100, "每个线上班级配置一位现场协助教师管理纪律"),
    ("LAB_CONSECUTIVE", "上机课至少两节连排", "hard", 100, "需要机房的课程至少两节连续安排"),
    ("FIXED_ACTIVITY_PERIOD", "第七节固定活动", "hard", 100, "第七节周一、周二、周四、周五为体育锻炼，周三为劳动/心理健康，不安排普通课程"),
    ("ROOM_CAPACITY", "场地容量充足", "hard", 100, "班级或分组人数不得超过场地容量"),
    ("SENIOR_LAB_FIRST", "三年级优先使用机房", "soft", 95, "三年级临近就业，同等条件下优先安排机房"),
    ("SENIOR_FOUR_PERIODS", "三年级专业课优先四节连排", "soft", 90, "三年级专业实训课程优先四节连排"),
    ("PROFESSIONAL_FIRST", "先排专业课后排公共课", "soft", 85, "优先满足专业课，再安排语文、数学、英语等公共课"),
    ("CLASS_FIXED_ROOM", "公共课与自习使用固定教室", "soft", 80, "语数英等公共课程和自习优先使用班级固定教室"),
    ("FIXED_CLASS_TEACHER", "优先使用班级固定教师", "soft", 75, "同一班级同一课程优先保持固定主讲教师"),
]
PUBLISHED_PLAN_NO = "TT-20262027-V1"
DRAFT_PLAN_NO = "TT-20262027-V2"
# 开课编号、星期、开始节次、连排、场地、备注
ENTRIES = [
    ("OPS-J01-A", 2, "第1节", 4, "JF301", "线上联班示范"),
    ("OPS-J01-B", 2, "第1节", 4, "JF302", "线上联班示范"),
    ("OPS-J01-C", 2, "第1节", 4, "SX401", "跨专业线上联班示范"),
    ("MIX-DATA-01", 1, "第1节", 4, "JF302", "双专业班级专业分组"),
    ("CHN-CBEC24-01", 1, "第5节", 1, "JX101", None),
    ("CHN-CBEC24-01", 3, "第1节", 1, "JX101", None),
    ("CHN-CBEC24-01", 5, "第1节", 1, "JX101", None),
    ("MATH-CBEC24-01", 3, "第5节", 1, "JX101", None),
    ("MATH-CBEC24-01", 5, "第5节", 1, "JX101", None),
    ("MATH-CBEC25-01", 1, "第5节", 1, "JX102", None),
    ("MATH-CBEC25-01", 3, "第6节", 1, "JX102", None),
    ("MATH-CBEC25-01", 5, "第6节", 1, "JX102", None),
    ("ENG-EC26-01", 1, "第1节", 1, "JX201", None),
    ("ENG-EC26-01", 3, "第1节", 1, "JX201", None),
    ("ENG-EC26-01", 5, "第5节", 1, "JX201", None),
    ("260201-MORN-ASSEMBLY", 1, "早读", 1, "CL260201", "来源：2026年秋季课表（9月20日）"),
    ("260201-MORN-CHN", 2, "早读", 1, "CL260201", "原表：（语文）班主任"),
    ("260201-MORN-CHN", 4, "早读", 1, "CL260201", "原表：（语文）班主任"),
    ("260201-MORN-ENG", 3, "早读", 1, "CL260201", "原表：（英语）班主任"),
    ("260201-MORN-ENG", 5, "早读", 1, "CL260201", "原表：（英语）班主任"),
    ("260201-ECOM-PRACTICE", 1, "第1节", 2, "ECOM-LAB5", None),
    ("260201-ECOM-PRACTICE", 2, "第1节", 4, "ECOM-LAB5", None),
    ("260201-ECOM-PRACTICE", 2, "第8节", 2, "ECOM-LAB5", None),
    ("260201-ECOM-PRACTICE", 3, "第1节", 4, "ECOM-LAB5", None),
    ("260201-ECOM-PRACTICE", 4, "第1节", 2, "ECOM-LAB5", None),
    ("260201-ECOM-PRACTICE", 4, "第5节", 2, "ECOM-LAB5", None),
    ("260201-ECOM-PRACTICE", 4, "第8节", 2, "ECOM-LAB5", None),
    ("260201-MATH", 5, "第1节", 1, "CL260201", None),
    ("260201-MATH", 2, "第6节", 1, "CL260201", None),
    ("260201-CHN", 5, "第2节", 1, "CL260201", None),
    ("260201-CHN", 3, "第8节", 1, "CL260201", None),
    ("260201-SPORT", 1, "第3节", 1, "CL260201", None),
    ("260201-SPORT", 2, "第5节", 1, "CL260201", None),
    ("260201-IT", 1, "第4节", 1, "PC-LAB2", None),
    ("260201-IT", 5, "第8节", 2, "PC-LAB2", None),
    ("260201-SELF-STUDY", 4, "第3节", 1, "CL260201", None),
    ("260201-SELF-STUDY", 5, "第3节", 1, "CL260201", None),
    ("260201-SELF-STUDY", 3, "第5节", 1, "CL260201", None),
    ("260201-SELF-STUDY", 1, "第6节", 1, "CL260201", None),
    ("260201-ART", 4, "第4节", 1, "CL260201", None),
    ("260201-ECOM-INTRO", 5, "第4节", 1, "CL260201", None),
    ("260201-ECOM-INTRO", 1, "第9节", 1, "CL260201", None),
    ("260201-ENG", 1, "第5节", 1, "CL260201", None),
    ("260201-ENG", 3, "第9节", 1, "CL260201", None),
    ("260201-SAFETY", 5, "第5节", 1, "CL260201", None),
    ("260201-CLEANUP", 5, "第6节", 1, "CL260201", None),
    ("260201-IDEOLOGY", 3, "第6节", 1, "CL260201", None),
    ("260201-IDEOLOGY", 1, "第8节", 1, "CL260201", None),
    *[("260201-EXERCISE", day, "第7节（社团活动课）", 1, "CL260201", None) for day in (1, 2, 4, 5)],
    ("260201-LABOR-MENTAL", 3, "第7节（社团活动课）", 1, "CL260201", None),
]
# 申请编号、类型、申请教师、原开课/星期/节次/日期、被调开课/星期/节次/日期、对方教师、原因、状态、事件（事件、对方或审批意见）
SCHEDULE_CHANGES = [
    ("TK-DEMO-001", "substitute", "T002", ("CHN-CBEC24-01", 5, "第1节", date(2026, 9, 25)), None, "T004",
     "参加市级教研活动，申请由演示人员48老师代课。", "approved",
     [("counterpart_confirmed", "时间无冲突，同意代课"), ("approved", "同意，按调整后的安排执行")]),
    ("TK-DEMO-002", "swap", "T003", ("MATH-CBEC24-01", 3, "第5节", date(2026, 10, 14)), ("CHN-CBEC24-01", 3, "第1节", date(2026, 10, 14)),
     "T002", "下午参加培训，申请与当天上午语文课互换。", "pending_counterpart", []),
    ("TK-DEMO-003", "self_study", "T003", ("MATH-CBEC25-01", 5, "第6节", date(2026, 10, 16)), None, None,
     "临时就医且暂无合适代课教师，申请改为班级自习。", "pending_approval", []),
    ("TK-DEMO-004", "substitute", "T002", ("CHN-CBEC24-01", 1, "第5节", date(2026, 9, 28)), None, "T004",
     "校外会议，申请由演示人员48老师代课。", "rejected", [("counterpart_rejected", "当天已有教学任务，无法代课")]),
    ("TK-DEMO-005", "swap", "T002", ("CHN-CBEC24-01", 5, "第1节", date(2026, 10, 2)), ("MATH-CBEC24-01", 5, "第5节", date(2026, 10, 2)),
     "T003", "参加公开课展示，申请当天语文与数学互换。", "rejected",
     [("counterpart_confirmed", "同意互换"), ("rejected", "当日教学检查安排不宜调整")]),
]
SURNAMES = "王李张刘陈杨黄赵吴周徐孙马朱胡郭何高林罗"
GIVEN_NAMES = ["子涵", "欣怡", "梓轩", "雨桐", "浩然", "诗涵", "宇航", "佳怡", "俊杰", "思琪", "晨阳", "雅婷"]


def _t(value: str | None) -> time | None:
    return datetime.strptime(value, "%H:%M").time() if value else None


class _Seeder:
    def __init__(self, session, ctx) -> None:
        self.session = session
        self.ctx = ctx
        self.actor: UUID | None = ctx.admin_user_id
        self.org_id: UUID = ctx.root_org_id

    async def first(self, model, **where):
        statement = select(model)
        for key, value in where.items():
            statement = statement.where(getattr(model, key) == value)
        if hasattr(model, "deleted_at"):
            statement = statement.where(model.deleted_at.is_(None))
        return (await self.session.exec(statement)).first()

    async def upsert(self, model, where: dict[str, Any], values: dict[str, Any] | None = None):
        row = await self.first(model, **where)
        values = values or {}
        if row is None:
            row = model(**where, **values, created_by=self.actor, updated_by=self.actor)
            if hasattr(model, "org_id") and "org_id" not in where and "org_id" not in values:
                row.org_id = self.org_id
            self.session.add(row)
        else:
            for key, value in values.items():
                setattr(row, key, value)
            self.session.add(row)
        await self.session.flush()
        return row

    async def school(self) -> None:
        campus = (
            await self.session.exec(select(SysOrg).where(SysOrg.org_no == SCHOOL_ORG_NO, SysOrg.deleted_at.is_(None)))
        ).first()
        if campus is not None:
            self.org_id = campus.id

    async def account(self, email: str, name: str, role_nos: list[str], department_id: UUID | None = None):
        return await ensure_tenant_user(
            self.session,
            tenant_id=self.ctx.tenant.id,
            org_id=self.org_id,
            display_name=name,
            password=DEMO_PASSWORD,
            email=email,
            role_nos=role_nos,
            department_id=department_id,
            created_by=self.actor,
        )

    async def run(self) -> None:
        await self.school()
        academic = await self.first(SysDepartment, org_id=self.org_id, department_no="academic")
        department_id = academic.id if academic else None

        years = {}
        for no, start, end in ACADEMIC_YEARS:
            years[no] = await self.upsert(EduAcademicYear, {"org_id": self.org_id, "academic_year_no": no}, {"start_date": start, "end_date": end})
        terms = {}
        for year_no, term_no, name, start, end, weeks, current in TERMS:
            terms[name] = await self.upsert(
                EduTerm,
                {"org_id": self.org_id, "academic_year_id": years[year_no].id, "term_no": term_no},
                {"term_name": name, "start_date": start, "end_date": end, "teaching_weeks": weeks, "is_current": current, "is_active": True},
            )
        term = terms[CURRENT_TERM]

        slots = {}
        for name, sort_no, start, end, type_code, shown, schedulable, teaching in TIME_SLOTS:
            slots[name] = await self.upsert(
                EduTimeSlot,
                {"org_id": self.org_id, "slot_name": name},
                {
                    "sort_no": sort_no,
                    "start_time": _t(start),
                    "end_time": _t(end) or _t(start),
                    "slot_type_code": type_code,
                    "is_shown_in_timetable": shown,
                    "is_schedulable": schedulable,
                    "is_teaching": teaching,
                    "is_active": True,
                },
            )
        rooms = {
            no: await self.upsert(EduRoom, {"org_id": self.org_id, "room_no": no}, {"room_name": name, "room_type_code": kind, "capacity": capacity, "is_active": True})
            for no, name, kind, capacity in ROOMS
        }
        majors = {
            no: await self.upsert(EduMajor, {"org_id": self.org_id, "major_no": no}, {"major_name": name, "department_id": department_id, "is_active": True})
            for no, name in MAJORS
        }
        courses = {}
        for no, name, major_no, kind, lab, periods in COURSES:
            courses[no] = await self.upsert(
                EduCourse,
                {"org_id": self.org_id, "course_no": no},
                {
                    "course_name": name,
                    "major_id": majors[major_no].id if major_no else None,
                    "course_type_code": kind,
                    "is_lab_required": lab,
                    "default_consecutive_periods": periods,
                    "is_active": True,
                },
            )

        # 教师：T002 与演示账号 homeroom@example.com 为同一人员
        homeroom_user, homeroom_person = await self.account("homeroom@example.com", "班主任演示", ["teacher", "homeroom_teacher"], department_id)
        _, subject_person = await self.account("teacher@example.com", "任课教师演示", ["teacher"], department_id)
        teachers = {}
        for no, name, kind, title, level, hire in TEACHERS:
            row = await self.first(EduTeacher, teacher_no=no)
            if row is None:
                if no == HOMEROOM_TEACHER_NO:
                    party_id = homeroom_person.party_id
                elif no == SUBJECT_TEACHER_NO:
                    party_id = subject_person.party_id
                else:
                    party_id = (await ensure_person(self.session, full_name=name, actor_id=self.actor)).party_id
                row = EduTeacher(org_id=self.org_id, party_id=party_id, teacher_no=no, created_by=self.actor, updated_by=self.actor)
            row.teacher_type_code = kind
            row.is_active = True
            self.session.add(row)
            await self.session.flush()
            if row.employee_id is None and kind in TEACHER_EMPLOYEE_TYPES:
                # 专任、兼职教师：先有员工与主岗任职（hr_），教师引用员工
                employee = await hr_hire(
                    self.session, org_id=self.org_id, party_id=row.party_id, department_id=department_id, actor_id=self.actor,
                    values={"employee_no": no, "employee_type_code": TEACHER_EMPLOYEE_TYPES[kind], "employment_status_code": "active",
                            "hire_date": hire, "highest_education_code": level, "title_series_code": "teacher",
                            "title_level_code": DEMO_TITLE_LEVELS[title]},
                )
                row.employee_id = employee.id
                self.session.add(row)
                await self.session.flush()
            teachers[no] = row

        for teacher_no, course_no, capability, preferred in TEACHER_COURSES:
            await self.upsert(
                EduTeacherCourse,
                {"teacher_id": teachers[teacher_no].id, "course_id": courses[course_no].id},
                {"org_id": self.org_id, "capability_code": capability, "is_preferred": preferred},
            )
        for teacher_no, offline, online, max_online, max_weekly in SCHEDULE_PROFILES:
            await self.upsert(
                EduTeacherScheduleProfile,
                {"teacher_id": teachers[teacher_no].id},
                {"org_id": self.org_id, "can_teach_offline": offline, "can_teach_online": online,
                 "max_online_classes": max_online, "max_weekly_periods": max_weekly, "is_active": True},
            )

        classes = {}
        for no, name, cohort, grade, head_no, _, room_no in CLASSES:
            klass = await self.upsert(
                EduClass,
                {"org_id": self.org_id, "class_no": no},
                {"class_name": name, "cohort": cohort, "grade_level": grade, "class_type_code": "administrative",
                 "default_room_id": rooms[room_no].id, "is_active": True},
            )
            classes[no] = klass
            await self.upsert(
                EduClassHeadTeacher,
                {"class_id": klass.id, "teacher_id": teachers[head_no].id, "valid_from": term.start_date},
                {"org_id": self.org_id},
            )
        class_majors = {}
        for class_no, major_no, primary, group_name, group_size in CLASS_MAJORS:
            class_majors[(class_no, major_no)] = await self.upsert(
                EduClassMajor,
                {"class_id": classes[class_no].id, "major_id": majors[major_no].id},
                {"org_id": self.org_id, "is_primary": primary, "study_mode_code": "full_time", "group_name": group_name, "group_size": group_size},
            )

        await self.students(classes, majors)
        await self.student_conduct(classes)

        offerings = {}
        for (no, class_no, scope, major_no, course_no, weekly, lead, assistant, mode, joint, consecutive, room_no, priority) in OFFERINGS:
            offering = await self.upsert(
                EduCourseOffering,
                {"org_id": self.org_id, "offering_no": no},
                {
                    "term_id": term.id,
                    "class_id": classes[class_no].id,
                    "course_id": courses[course_no].id,
                    "class_major_id": class_majors[(class_no, major_no)].id if major_no else None,
                    "target_scope_code": scope,
                    "weekly_periods": weekly,
                    "total_periods": weekly * (term.teaching_weeks or 20),
                    "delivery_mode_code": mode,
                    "joint_group_no": joint,
                    "consecutive_periods": consecutive,
                    "fixed_room_id": rooms[room_no].id,
                    "priority": priority,
                    "status_code": "ready",
                },
            )
            offerings[no] = offering
            for role, teacher_no in (("lead", lead), ("assistant", assistant)):
                if teacher_no:
                    await self.upsert(
                        EduOfferingTeacher,
                        {"offering_id": offering.id, "teacher_role_code": role, "teacher_id": teachers[teacher_no].id},
                        {"org_id": self.org_id, "valid_from": term.start_date},
                    )
        for teacher_no, weekday, slot_name, reason in TEACHER_UNAVAILABLE:
            await self.upsert(
                EduTeacherUnavailable,
                {"term_id": term.id, "teacher_id": teachers[teacher_no].id, "weekday": weekday, "time_slot_id": slots[slot_name].id},
                {"org_id": self.org_id, "reason": reason},
            )
        for no, name, kind, weight, description in RULES:
            await self.upsert(
                EduSchedulingRule,
                {"term_id": term.id, "rule_no": no},
                {"org_id": self.org_id, "rule_name": name, "rule_type_code": kind, "weight": weight, "description": description, "is_active": True},
            )

        entries = await self.plans(term, offerings, slots, rooms)
        await self.schedule_changes(teachers, offerings, slots, entries)
        await self.attendance(classes, slots, homeroom_user.id)

    async def students(self, classes: dict[str, EduClass], majors: dict[str, EduMajor]) -> None:
        from .relationship_governance_repository import has_overlap
        student_user, student_person = await self.account("student@example.com", "学生演示", ["student"])
        _, parent_person = await self.account("parent@example.com", "家长演示", ["parent"])
        major_of = {"2024-CBEC-01": "CBEC", "2025-CBEC-01": "CBEC", "2026-ECOM-01": "ECOM", "2024-MIX-01": "CBEC", "2602-1": "ECOM"}
        serial = 1
        demo_student = None
        for class_no, _, cohort, _, _, count, _ in CLASSES:
            klass = classes[class_no]
            for index in range(count):
                student_no = f"STU2025{serial:04d}"
                serial += 1
                is_demo = student_no == "STU20250001"
                student = await self.first(EduStudent, org_id=self.org_id, student_no=student_no)
                admission = date(cohort, 9, 1)
                if student is None:
                    if is_demo:
                        party_id = student_person.party_id
                    else:
                        name = SURNAMES[(serial * 7) % len(SURNAMES)] + GIVEN_NAMES[(serial * 5 + index) % len(GIVEN_NAMES)]
                        party_id = (
                            await ensure_person(self.session, full_name=name, gender_code="male" if serial % 2 else "female",
                                                birth_date=date(cohort - 15, (serial % 12) + 1, (serial % 27) + 1), actor_id=self.actor)
                        ).party_id
                    student = EduStudent(org_id=self.org_id, party_id=party_id, student_no=student_no, admission_date=admission,
                                         status_code="enrolled", created_by=self.actor, updated_by=self.actor)
                    self.session.add(student)
                    await self.session.flush()
                if is_demo:
                    demo_student = student
                await self.upsert(
                    EduRegistration,
                    {"student_id": student.id, "valid_from": admission},
                    {"org_id": self.org_id, "registration_no": f"G{cohort}{serial:08d}", "cohort": cohort,
                     "major_id": majors[major_of[class_no]].id, "study_years": 3, "study_mode_code": "full_time", "status_code": "enrolled"},
                )
                membership = {"class_id": klass.id, "student_id": student.id, "valid_from": admission}
                if not await has_overlap(self.session, EduClassMember, membership):
                    await self.upsert(
                        EduClassMember, membership,
                        {"org_id": self.org_id, "member_role_code": "monitor" if index == 0 else "student"},
                    )

        # 家长：监护人身份 + 监护关系
        guardian = await self.upsert(EduGuardian, {"party_id": parent_person.party_id}, {"org_id": self.org_id, "occupation": "职员"})
        await self.upsert(
            EduStudentGuardian,
            {"student_party_id": demo_student.party_id, "guardian_id": guardian.id},
            {"org_id": self.org_id, "relation_code": "mother", "valid_from": date(2024, 9, 1)},
        )

    async def student_conduct(self, classes: dict[str, EduClass]) -> None:
        """学生演示（STU20250001）的证书、技能、荣誉、职位、违纪、体检和查寝。可重复执行。"""
        student = await self.first(EduStudent, org_id=self.org_id, student_no="STU20250001")
        if student is None:
            return
        klass = classes["2024-CBEC-01"]
        for title, category, level, issuer, issued, certificate_no in (
            ("电子商务数据分析职业技能等级证书", "技能证书", "中级", "工业和信息化部教育与考试中心", date(2026, 6, 18), "EDU-DEMO-CERT-001"),
            ("网店运营实务", "职业资格", "初级", "学校实训中心", date(2026, 5, 12), "EDU-DEMO-CERT-002"),
        ):
            await self.upsert(
                EduStudentCertificate,
                {"org_id": self.org_id, "student_id": student.id, "title": title},
                {"category": category, "level": level, "issuer": issuer, "issue_date": issued,
                 "certificate_no": certificate_no, "status": "有效"},
            )
        for title, level, assessed, note in (
            ("跨境店铺运营实操", "良好", date(2026, 6, 20), "独立完成店铺上架与基础推广"),
            ("商品详情页设计", "合格", date(2026, 5, 16), "能按模板完成主图与详情页"),
        ):
            await self.upsert(
                EduStudentSkill,
                {"org_id": self.org_id, "student_id": student.id, "title": title},
                {"level": level, "assessment_date": assessed, "assessor": "班主任演示", "note": note},
            )
        for title, level, issuer, awarded, note in (
            ("校级三好学生", "校级", "学生处", date(2026, 9, 20), "2026秋季学期综合表现"),
            ("班级学习标兵", "班级", klass.class_name, date(2026, 6, 30), "学期学业表现"),
        ):
            await self.upsert(
                EduStudentHonor,
                {"org_id": self.org_id, "student_id": student.id, "title": title},
                {"honor_level": level, "issuer": issuer, "awarded_date": awarded, "note": note},
            )
        for title, kind, org_name, start, note in (
            ("班长", "class", klass.class_name, date(2024, 9, 1), "负责班级日常事务"),
            ("学生会学习部委员", "department", "学生会学习部", date(2025, 9, 1), "协助组织学习活动"),
        ):
            await self.upsert(
                EduStudentPost,
                {"org_id": self.org_id, "student_id": student.id, "title": title, "post_kind": kind},
                {"org_name": org_name, "valid_from": start, "valid_to": None, "note": note},
            )
        await self.upsert(
            EduStudentPhysicalExam,
            {"org_id": self.org_id, "student_id": student.id, "exam_date": date(2026, 9, 8)},
            {
                "exam_no": "EDU-DEMO-EXAM-001",
                "hospital_name": "市中职体检中心",
                "conclusion": "合格",
                "height_cm": 172,
                "weight_kg": 62,
                "bmi": 21.0,
                "blood_pressure_systolic": 118,
                "blood_pressure_diastolic": 74,
                "pulse": 76,
                "left_vision": "5.0",
                "right_vision": "4.6",
                "color_vision": "正常",
                "internal_medicine": "未见异常",
                "surgery": "未见异常",
                "doctor_advice": "右眼视力略低，注意用眼卫生",
            },
        )
        await self._demo_dorm_check(student, klass)
        title = "晚自习使用手机"
        incident = await self.first(EduSafetyIncident, org_id=self.org_id, class_id=klass.id, title=title, incident_kind_key="incident")
        if incident is not None:
            return
        incident = EduSafetyIncident(
            org_id=self.org_id,
            class_id=klass.id,
            class_name=klass.class_name,
            happened_at=datetime(2026, 10, 8, 19, 20).astimezone(),
            category="其他",
            title=title,
            location="教学楼 JX101",
            description="晚自习期间使用手机，经班主任提醒后收起。",
            reporter="班主任演示",
            status="已处置",
            process_note="已批评教育并通知家长。",
            parent_contacted=True,
            result="书面检查，本学期班级服务一次",
            created_by=self.actor,
            updated_by=self.actor,
        )
        self.session.add(incident)
        await self.session.flush()
        self.session.add(EduSafetyIncidentStudent(
            org_id=self.org_id, incident_id=incident.id, student_id=student.id, student_name="学生演示", sort_no=0,
        ))
        self.session.add(EduSafetyIncidentAction(
            org_id=self.org_id, incident_id=incident.id, to_status="已上报", note="登记上报",
            actor_name="班主任演示", created_by=self.actor,
        ))
        self.session.add(EduSafetyIncidentAction(
            org_id=self.org_id, incident_id=incident.id, from_status="已上报", to_status="已处置",
            note="已批评教育并通知家长。", parent_contacted=True, result=incident.result,
            actor_name="班主任演示", created_by=self.actor,
        ))
        await self.session.flush()

    async def _demo_dorm_check(self, student: EduStudent, klass: EduClass) -> None:
        """学生演示的一次晚归。没有在住记录时写入演示宿舍；床位已被他人占用时不覆盖。"""
        assignment = await self.first(EduDormAssignment, student_id=student.id, checkout_at=None)
        if assignment is None:
            room = await self.upsert(
                EduDormRoom,
                {"org_id": self.org_id, "building": "学生公寓", "room_no": "DEMO-305"},
                {"floor": "3", "gender": "男", "manager": "宿管演示", "is_active": True},
            )
            bed = await self.upsert(
                EduDormBed,
                {"room_id": room.id, "bed_no": "1"},
                {"org_id": self.org_id, "is_active": True},
            )
            occupied = await self.first(EduDormAssignment, bed_id=bed.id, checkout_at=None)
            if occupied is not None:
                return
            assignment = EduDormAssignment(
                org_id=self.org_id,
                student_id=student.id,
                bed_id=bed.id,
                check_in_at=datetime(2024, 9, 1, 8, 0).astimezone(),
                created_by=self.actor,
                updated_by=self.actor,
            )
            self.session.add(assignment)
            await self.session.flush()
        else:
            bed = await self.first(EduDormBed, id=assignment.bed_id)
            room = await self.first(EduDormRoom, id=bed.room_id) if bed is not None else None
            if bed is None or room is None:
                return
        check_day = date(2026, 10, 12)
        existing = (
            await self.session.exec(
                select(EduDormCheckLine)
                .join(EduDormCheck, EduDormCheck.id == EduDormCheckLine.check_id)
                .where(
                    EduDormCheckLine.student_id == student.id,
                    EduDormCheck.check_date == check_day,
                    EduDormCheckLine.status == "晚归",
                )
            )
        ).first()
        if existing is not None:
            return
        inspector = (
            await self.session.exec(select(SysUser).where(SysUser.display_name == "班主任演示", SysUser.deleted_at.is_(None)))
        ).first()
        inspector_id = inspector.id if inspector else self.actor
        check = EduDormCheck(
            org_id=self.org_id,
            room_id=room.id,
            check_date=check_day,
            version=1,
            remark="",
            source="pc",
            created_by=inspector_id,
            updated_by=inspector_id,
        )
        self.session.add(check)
        await self.session.flush()
        self.session.add(EduDormCheckLine(
            org_id=self.org_id,
            check_id=check.id,
            assignment_id=assignment.id,
            student_id=student.id,
            student_name="学生演示",
            student_no=student.student_no,
            class_name=klass.class_name,
            bed_no=bed.bed_no,
            status="晚归",
            created_by=inspector_id,
            updated_by=inspector_id,
        ))
        await self.session.flush()

    async def plans(self, term: EduTerm, offerings, slots, rooms) -> dict[tuple, EduScheduleEntry]:
        await self.session.flush()
        published = await self.upsert(
            EduSchedulePlan,
            {"org_id": self.org_id, "plan_no": PUBLISHED_PLAN_NO},
            {"term_id": term.id, "plan_name": "2026秋季学期示范课表", "version_no": 1, "status_code": "published", "is_current": True,
             "description": "当前已发布课表，用于管理端和小程序查询"},
        )
        if published.published_at is None:
            published.published_at = utc_now()
            published.published_by = self.actor
        draft = await self.upsert(
            EduSchedulePlan,
            {"org_id": self.org_id, "plan_no": DRAFT_PLAN_NO},
            {"term_id": term.id, "plan_name": "2026秋季学期课表（调整草稿）", "version_no": 2, "status_code": "draft", "is_current": False,
             "description": "由当前发布版本复制，可继续演示人工调整与再次发布"},
        )
        entries = {}
        for plan in (published, draft):
            for offering_no, weekday, slot_name, consecutive, room_no, remark in ENTRIES:
                entry = await self.upsert(
                    EduScheduleEntry,
                    {"plan_id": plan.id, "offering_id": offerings[offering_no].id, "weekday": weekday, "start_slot_id": slots[slot_name].id},
                    {"org_id": self.org_id, "consecutive_periods": consecutive, "room_id": rooms[room_no].id,
                     "week_pattern_code": "every", "source_code": "manual", "remark": remark},
                )
                if plan is published:
                    entries[(offering_no, weekday, slot_name)] = entry
        return entries

    async def schedule_changes(self, teachers, offerings, slots, entries) -> None:
        for change_no, kind, applicant, original, target, counterpart, reason, status, events in SCHEDULE_CHANGES:
            if await self.first(EduScheduleChange, org_id=self.org_id, change_no=change_no) is not None:
                continue
            original_entry = entries[original[:3]]
            target_entry = entries[target[:3]] if target else None
            submitted = datetime.combine(original[3] - timedelta(days=2), time(8, 30)).astimezone()
            row = EduScheduleChange(
                org_id=self.org_id,
                change_no=change_no,
                change_type_code=kind,
                original_entry_id=original_entry.id,
                original_date=original[3],
                target_entry_id=target_entry.id if target_entry else None,
                target_date=target[3] if target else None,
                applicant_teacher_id=teachers[applicant].id,
                counterpart_teacher_id=teachers[counterpart].id if counterpart else None,
                reason=reason,
                status_code=status,
                submitted_at=submitted,
                counterpart_confirmed_at=submitted + timedelta(hours=1) if any(e.startswith("counterpart") for e, _ in events) else None,
                created_by=self.actor,
                updated_by=self.actor,
            )
            self.session.add(row)
            await self.session.flush()
            first_status = "pending_approval" if kind == "self_study" else "pending_counterpart"
            await schedule_change_repository.add_audit(
                self.session, row, event="submitted", action_code="submit", actor_user_id=self.actor,
                actor_teacher_id=teachers[applicant].id, from_status=None, to_status=first_status, note=reason,
            )
            state = first_status
            for event, note in events:
                next_state = {"counterpart_confirmed": "pending_approval", "counterpart_rejected": "rejected"}.get(event, event)
                await schedule_change_repository.add_audit(
                    self.session, row, event=event, action_code="approve", actor_user_id=self.actor,
                    from_status=state, to_status=next_state, note=note,
                )
                state = next_state

    async def attendance(self, classes, slots, homeroom_user_id: UUID) -> None:
        """2024-CBEC-01 在 2026-09-28 早读的点名样例。"""
        klass = classes["2024-CBEC-01"]
        session_row = await self.upsert(
            EduAttendanceSession,
            {"class_id": klass.id, "session_date": date(2026, 9, 28), "session_type_code": "morning_reading", "time_slot_id": slots["早读"].id},
            {"org_id": self.org_id, "taken_by": homeroom_user_id, "taken_at": datetime(2026, 9, 28, 8, 5).astimezone()},
        )
        members = (
            await self.session.exec(
                select(EduClassMember).where(EduClassMember.class_id == klass.id).order_by(EduClassMember.created_at)
            )
        ).all()
        statuses = ["present", "present", "late", "present", "on_leave", "present", "absent"]
        for index, member in enumerate(members):
            await self.upsert(
                EduAttendanceRecord,
                {"session_id": session_row.id, "student_id": member.student_id},
                {"org_id": self.org_id, "attendance_status_code": statuses[index % len(statuses)]},
            )


async def seed_demo(session, ctx) -> None:
    from .relationship_governance_repository import lock_relationships

    await lock_relationships(session)
    await _Seeder(session, ctx).run()
