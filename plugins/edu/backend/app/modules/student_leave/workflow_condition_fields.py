from app.modules.workflow.condition_fields import ConditionField

CONDITION_FIELDS = {
    "student_leave": (
        ConditionField("applicant_type_code", "申请人类型（student/parent/homeroom）", "string", "parent"),
        ConditionField("leave_days", "请假天数", "number", 1),
        ConditionField("leave_scope_code", "请假范围（on_campus/off_campus）", "string", "off_campus"),
    ),
}
