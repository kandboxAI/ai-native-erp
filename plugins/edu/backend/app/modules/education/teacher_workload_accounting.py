"""个人课时对账：以课次为单位，不将请假天数换算为课时。"""


def lesson_accounting(lesson, teacher_id, *, on_leave=False):
    if lesson.get('is_fixed_duty'):
        if lesson.get('source_code') == 'self_study_patrol':
            return dict(base=0, added=0, reduced=0, actual=0, reason='自习巡视')
        return dict(base=0, added=0, reduced=0, actual=0, reason=lesson.get('course_name','固定活动')+'值班' if lesson.get('source_code')=='fixed_weekly_activity' else '早读值班')
    code = lesson.get("occurrence_code", "regular")
    original = {lesson.get("original_lead_teacher_id", lesson.get("lead_teacher_id")),
                lesson.get("original_assistant_teacher_id", lesson.get("assistant_teacher_id"))}
    current = {lesson.get("lead_teacher_id"), lesson.get("assistant_teacher_id")}
    incoming = code in {"moved_in", "extra"} or (code in {"substituted", "cancelled"} and lesson.get("actual_kind") in {"moved", "extra"})
    periods = int(lesson.get("consecutive_periods") or 1)
    teaching = teacher_id in current and code not in {"cancelled", "moved_out", "self_study"} and not on_leave
    base = periods if teacher_id in original and not incoming else 0
    actual = periods if teaching else 0
    added = max(actual - base, 0)
    reduced = max(base - actual, 0)
    reason = "原排授课"
    if on_leave: reason = "请假"
    elif code == "substituted": reason = "帮人代课" if added else "由他人代课" if reduced else "原排授课"
    else: reason = {"moved_in": "调入", "extra": "补课", "moved_out": "调出",
                    "cancelled": "停课", "self_study": "改自习"}.get(code, reason)
    return dict(base=base, added=added, reduced=reduced, actual=actual, reason=reason)


def merge_joint_lessons(rows):
    """同一联合班、同一时段的共同课次仅计一次，保留全部班级名称。"""
    result, seen = [], {}
    for row in rows:
        group = row.get('joint_group_no')
        if not group:
            result.append(row)
            continue
        key = (group, row['course_name'], row['start_time'], row['end_time'],
               row['change_type_code'], tuple(row['accounting'].values()))
        if key in seen:
            existing = seen[key]
            names = existing['class_name'].split('、')
            if row['class_name'] not in names:
                existing['class_name'] += '、' + row['class_name']
        else:
            seen[key] = row
            result.append(row)
    return result
