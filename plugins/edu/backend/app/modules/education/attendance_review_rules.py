"""缺勤核验的纯业务规则，不访问数据库，也不改写考勤事实。"""

from app.core.exceptions import AppException

ABNORMAL_CODES = {"absent", "late", "early_leave"}


def issue_of(code, conflicting=False):
    # 已审批请假优先沿用现有匹配结果；未登记和草稿不会进入核验。
    if code == "on_leave":
        return None
    if conflicting:
        return "conflict"
    return {"absent": "unexcused", "late": "late", "early_leave": "early_leave"}.get(code)


def has_conflict(rows):
    opinions = {}
    for row in rows:
        if row.source_code == "correction":
            break  # 经明确修正后，旧登记不再反复触发冲突；历史仍完整保留。
        if row.created_by is not None:
            opinions.setdefault(row.created_by, row.attendance_status_code)
    codes = set(opinions.values())
    return len(codes) > 1 and bool(codes & ABNORMAL_CODES)


def validate_close(review, record, item):
    if not review.is_location_confirmed or not review.student_location:
        raise AppException("请先核实学生去向与安全情况，并填写学生去向", status_code=409)
    if review.needs_parent_contact and not (review.contact_result and review.is_parent_contact_completed):
        raise AppException("此任务要求联系家长，请先记录完成联系的结果；通知已读或确认不能代替核实", status_code=409)
    if item.conclusion_code == "corrected" and record.attendance_status_code != "present":
        raise AppException("请先通过已有考勤修正功能将错误登记更正为出勤", status_code=409)
    if item.conclusion_code == "leave" and not record.leave_request_id:
        raise AppException("请假结论必须有覆盖考勤时间的已审批请假单", status_code=409)
    if item.conclusion_code == "verified" and record.attendance_status_code not in ABNORMAL_CODES:
        raise AppException("当前考勤已无缺勤、迟到或早退，请选择相符的结论", status_code=409)
