"""教学安排的人事资料提示；不替代按授课日期进行的教学有效性校验。"""

PERSONNEL_NOTICE = (
    "员工关联、部门或主岗资料不完整时可继续发布，请后续补充人事资料；"
    "教师停任、已离职、授课日期早于入职日期或课程能力不符时仍不能通过。"
)


def teacher_personnel_notices(teachers):
    """仅消费调用方已按组织/权限读取的教师最小信息，不读取HR档案。"""
    notices = []
    for teacher in teachers:
        internal = teacher.teacher_type_code in {"full_time", "part_time"}
        if internal and teacher.employee_id is None:
            notices.append(f"教师 {teacher.teacher_no} 尚未关联员工，可继续发布；请后续补充人事资料。")
        elif teacher.teacher_type_code in {"external", "enterprise"} and teacher.employee_id is not None:
            notices.append(f"教师 {teacher.teacher_no} 的教师类型与员工关联需核对，可继续发布；仍会检查实际雇佣状态。")
    return notices
