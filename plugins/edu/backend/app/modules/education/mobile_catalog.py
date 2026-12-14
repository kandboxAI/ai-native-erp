"""教育插件在 standard 门户登记业务菜单；角色名不作为授权依据。"""
from dataclasses import replace

from app.framework.catalog import MiniappMenuDef

MINIAPP_MENUS = [
    MiniappMenuDef("standard", "edu_my_payslips", "我的工资条", path="/pages/payslip/index", group_key="finance", group_name="财务服务", sort_no=10, permission_key="education:payroll:mine"),
    MiniappMenuDef("standard", "edu_teacher_leave", "教师请假", path="/pages/teacher-leave/index", group_key="education", group_name="教务管理", sort_no=13, permission_key="education:teacher-leave:view"),
    MiniappMenuDef("standard", "edu_lesson_resources", "课程资源保障", path="/pages/lesson-resources/index", group_key="education", group_name="教务管理", sort_no=12, permission_key="education:lab:confirm"),
    MiniappMenuDef("standard", "edu_homeroom_ledger", "督察记录", path="/pages/eval-ledger/index", group_key='students', group_name='学生管理', sort_no=36, permission_key="homeroom_ledger:list"),
    MiniappMenuDef('standard','edu_teaching_logs','课堂教学日志',path='/pages/teaching-logs/index',group_key='education',group_name='教务管理',sort_no=23,permission_key='teaching_log:view'),
    MiniappMenuDef("standard", "edu_family_receipts", "家校通知与回执", path="/pages/family-receipts/index", group_key='system', group_name='系统管理', sort_no=35, permission_key="notification_center:list"),
    MiniappMenuDef("standard", "edu_holiday_safety_notices", "放假与安全通知", path="/pages/family-receipts/index?scene=education.holiday.safety", group_key='students', group_name='学生管理', sort_no=36, permission_key="education:safety-notice:view"),
    MiniappMenuDef("standard", "edu_student_warning", "学业预警与帮扶", path="/pages/student-warning/index", group_key='risk_warning', group_name='风险预警中心', sort_no=34, permission_key="student_warning:list"),
    MiniappMenuDef("standard", "edu_class_fee_status", "班级缴费情况", path="/pages/fee-status/index", group_key='students', group_name='学生管理', sort_no=33, permission_key="education:fee:class-status"),
    MiniappMenuDef("standard", 'edu_attendance', '学生考勤', path="/pages/attendance/index", group_key='students', group_name='学生管理', sort_no=10),
    MiniappMenuDef("standard", 'edu_rollcall', '课堂点名', path="/pages/rollcall/index", group_key='students', group_name='学生管理', sort_no=11),
    MiniappMenuDef("standard", 'edu_timetable', '课表', path="/pages/timetable/index", group_key="education", group_name="教务管理", sort_no=12),
    MiniappMenuDef("standard", "edu_timetable_query", "课表查询", path="/pages/timetable-query/index", group_key="education", group_name="教务管理", sort_no=12, permission_key="education:schedule:view"),
    MiniappMenuDef("standard", 'edu_schedule_change', '调代课', path="/pages/schedule-change/index", group_key="education", group_name="教务管理", sort_no=13, permission_key="education:schedule-change:view"),
    MiniappMenuDef("standard", 'edu_grades', '考试成绩', path="/pages/grades/index", group_key="education", group_name="教务管理", sort_no=14, permission_key="education:grade:mobile"),
    MiniappMenuDef("standard", 'edu_courseware', '课件云盘', path="/pages/courseware/index", group_key="education", group_name="教务管理", sort_no=15, permission_key="courseware:mobile"),
    MiniappMenuDef("standard", 'edu_homework', '作业收集', path="/pages/homework/index", group_key="education", group_name="教务管理", sort_no=33, permission_key="homework_collection:list"),
    MiniappMenuDef("standard", "edu_leave", "学生请假", path="/pages/apply/index", group_key='students', group_name='学生管理', sort_no=16, permission_key="student_leave:list"),
    MiniappMenuDef("standard", "edu_leave_gate", "外出通行核验", path="/pages/leave-detail/gate", group_key="students", group_name="学生管理", sort_no=17, permission_key="student_leave:gate_verify"),
    MiniappMenuDef("standard", 'edu_satisfaction', '满意度调查', path="/pages/satisfaction/index", group_key="education", group_name="教务管理", sort_no=17, permission_key="education:satisfaction:respond"),
    MiniappMenuDef("standard", 'edu_hygiene', '公共区卫生', path="/pages/hygiene/index", group_key='students', group_name='学生管理', sort_no=18),
    MiniappMenuDef("standard", 'edu_stay', '周末留宿', path="/pages/stay/index", group_key='students', group_name='学生管理', sort_no=19, permission_key="dormitory:stay:manage"),
    MiniappMenuDef("standard", 'edu_phone', '手机收发', path="/pages/phone/index", group_key='students', group_name='学生管理', sort_no=20, permission_key="phone:list"),
    MiniappMenuDef("standard", "edu_phone_submit", "手机上交", path="/pages/phone-submit/index", group_key='students', group_name='学生管理', sort_no=20, permission_key="phone:submit"),
    MiniappMenuDef("standard", 'edu_holiday', '假期作业', path="/pages/holiday-homework/index", group_key='students', group_name='学生管理', sort_no=21),
    MiniappMenuDef("standard", 'edu_holiday_checkin', '假期作业提交', path="/pages/holiday-checkin/index", group_key='students', group_name='学生管理', sort_no=22),
    MiniappMenuDef("standard", 'edu_student_works', '学生作品', path="/pages/student-works/index", group_key="education", group_name="教务管理", sort_no=23, permission_key="education:student-work:view"),
    MiniappMenuDef("standard", 'edu_class_log', '班务日志', path="/pages/class-log/index", group_key='students', group_name='学生管理', sort_no=24),
    MiniappMenuDef("standard", 'edu_parent_feed', '家校动态', path="/pages/parent-feed/index", group_key='students', group_name='学生管理', sort_no=25),
    MiniappMenuDef("standard", "edu_insurance_record", "保险记录", path="/pages/insurance-record/index", group_key="students", group_name="学生管理", sort_no=26, permission_key="student_insurance:mobile"),
    MiniappMenuDef("standard", "edu_student_portrait", "学生画像", path="/pages/student-portrait/index", group_key="students", group_name="学生管理", sort_no=25, permission_key="student_portrait:mobile"),
    MiniappMenuDef("standard", "edu_student_digital_resume", "数字分身", path="/pages/student-digital-resume-demo/index", group_key="students", group_name="学生管理", sort_no=27, permission_key="student_digital_resume:mobile"),
    MiniappMenuDef("standard", "edu_student_league", "团员申请", path="/pages/league-application/index", group_key="students", group_name="学生管理", sort_no=26, permission_key="student_league:mobile"),
    MiniappMenuDef("standard", 'edu_safety', '安全事件', path="/pages/safety-incident/index", group_key='students', group_name='学生管理', sort_no=26),
    MiniappMenuDef("standard", "edu_student_patrol", "巡查打卡", "/pages/patrol/index?student=1", "students", "学生管理", 27, "student_patrol_record:create"),
    MiniappMenuDef("standard", "edu_student_hazard", "隐患上报", "/pages/safety-incident/index?hazard=1", "students", "学生管理", 28, "student_hazard:list"),
    MiniappMenuDef("standard", 'edu_duty', '一天八到', path="/pages/duty-eight/index", group_key='students', group_name='学生管理', sort_no=27),
    MiniappMenuDef("standard", 'edu_anonymous', '匿名上报', path="/pages/anonymous-report/index", group_key='students', group_name='学生管理', sort_no=28),
    MiniappMenuDef("standard", 'edu_dorm_check', '宿舍检查', path="/pages/dorm-check/index", group_key='students', group_name='学生管理', sort_no=29),
    MiniappMenuDef("standard", 'edu_taste', '菜品调研', path="/pages/taste-survey/index", group_key='logistics', group_name='后勤管理', sort_no=30, permission_key="canteen:survey:respond"),
    MiniappMenuDef("standard", 'edu_patrol', '现场巡查', path="/pages/patrol/index", group_key='logistics', group_name='后勤管理', sort_no=31),
    MiniappMenuDef("standard", "edu_fee_collection", "班级收款登记", path="/pages/fee-collection/index", group_key='students', group_name='学生管理', sort_no=34, permission_key="education:collection:view"),
]

# 兼容原混合分组及上一版统一名称后的分组；保留菜单 ID、路径和授权。
MINIAPP_MENUS = [
    replace(item, previous_groups=(
        (("education", "教育业务"),)
        + ((("education", "教务管理"),) if item.group_key != "education" else ())
    ))
    for item in MINIAPP_MENUS
]
