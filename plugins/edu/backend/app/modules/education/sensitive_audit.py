"""EDU 的敏感数据审计声明；不向通用日志中间件硬编码教育业务路径。"""
from app.modules.operation_log.policy import SensitiveAuditRule, register_sensitive_rule, register_sensitive_router


def install_sensitive_audit(routers):
    query_id_labels = {
        "term_id": "学期 ID", "class_id": "班级 ID", "major_id": "专业 ID", "course_id": "课程 ID",
        "student_id": "学生 ID", "teacher_id": "教师 ID", "exam_id": "考试 ID", "sheet_id": "成绩单 ID",
        "session_id": "考勤场次 ID", "record_id": "记录 ID", "review_id": "复核单 ID",
        "row_id": "明细 ID", "bill_id": "账单 ID", "payment_id": "收款 ID", "fee_standard_id": "收费标准 ID",
    }
    targets = {
        "payroll_router": ("hr_payroll_import", "工资条"),
        "grade_router": ("score", "成绩"), "fee_router": ("edu_fee_bill", "缴费"),
        "attendance_router": ("attendance_record", "考勤"),
        "attendance_review_router": ("attendance_record", "考勤核验"),
        "portrait_router": ("teacher_portrait", "教师画像"),
        "student_portrait_router": ("student_portrait", "学生画像"),
        "warning_router": ("student_warning", "学生预警"),
        "report_router": ("education_report", "教育统计报表"),
        "family_router": ("student", "家校学生数据"),
        "safety_notice_router": ("edu_sched_holiday", "放假安排与安全通知"),
        "student_archive_router": ("student", "学生档案及离校"),
    }
    for name, (target, label) in targets.items():
        register_sensitive_router(routers[name], prefix="/api/education", module_code="education",
                                  target_type_code=target, label=label, query_id_labels=query_id_labels)
    entities = {name: ("student", "学生档案") for name in ("student", "registration", "registrationChange", "studentPhysicalExam", "studentInsurance")}
    entities.update({"score": ("score", "成绩"), "attendance": ("attendance_record", "考勤"),
        "attendanceSession": ("attendance_record", "点名场次"), "attendanceRecord": ("attendance_record", "考勤记录"),
        "feeBill": ("edu_fee_bill", "缴费"), "paymentRecord": ("ar_payment", "收款"), "refundRecord": ("ar_refund", "退费")})
    for path, methods in {"list": {"POST"}, "detail": {"GET"}, "save": {"POST"}, "delete": {"POST"}, "export": {"POST"}}.items():
        register_sensitive_rule(SensitiveAuditRule(f"/api/education/{path}", frozenset(methods), "education", "student", "教育基础数据", entity_targets=entities,
            action_code={"list": "read", "detail": "read", "save": "update", "delete": "delete", "export": "export"}[path]))
    for path, methods, target, label, action in (
        ("league/mobile/{student_id}/{kind}/generate", {"POST"}, "student", "学生入团文书生成", "update"),
        ("league/mobile/drafts", {"GET"}, "student", "学生本人入团文书查看", "read"),
        ("league/drafts/{student_id}/{kind}/generate", {"POST"}, "student", "入团文书AI起草", "update"),
        ("league/drafts/{student_id}/{kind}", {"GET"}, "student", "入团文书查看", "read"),
        ("league/drafts/{student_id}/{kind}", {"PUT"}, "student", "入团文书保存", "update"),
        ("student-profile", {"GET"}, "student", "学生综合档案", "read"),
        ("registration-comparison/{org_id}", {"GET"}, "student", "查看学籍对比结果", "read"),
        ("registration-comparison", {"POST"}, "student", "执行学籍对比", "update"),
        ("attendance/roster", {"POST"}, "attendance_record", "考勤名单", "read"),
        ("attendance/take", {"POST"}, "attendance_record", "考勤登记", "update"),
    ):
        register_sensitive_rule(SensitiveAuditRule(f"/api/education/{path}", frozenset(methods), "education", target, label,
                                                   action_code=action, query_id_labels=query_id_labels))
