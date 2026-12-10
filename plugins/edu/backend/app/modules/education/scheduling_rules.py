"""Shared scheduling semantics; offline joint classes share one physical room."""
import re
import unicodedata


def period_number(slot):
    """节次名称标识，不使用包含早读、午休等条目的排序编号。"""
    name = unicodedata.normalize('NFKC', str(getattr(slot, 'slot_name', '')))
    match = re.search(r'(?<![0-9一二三四五六七八九十])(?:第\s*)?([0-9]+|[一二三四五六七八九十]+)\s*节', name)
    if not match: return None
    value = match.group(1)
    return int(value) if value.isdigit() else ('一二三四五六七八九'.index(value)+1 if len(value)==1 and value!='十' else None)


def is_evening_slot(slot):
    return period_number(slot) in {8, 9} or '晚自习' in str(getattr(slot, 'slot_name', ''))


def is_sports_course(course):
    return bool(course and '体育' in (getattr(course, 'course_name', '') or ''))


def sports_slots_allowed(course, slots):
    return not is_sports_course(course) or all(slot.is_teaching and not is_evening_slot(slot) and period_number(slot) in {2, 3, 4, 5, 6} for slot in slots)


def is_joint(offering):
    return bool(getattr(offering, "joint_group_no", None) and offering.delivery_mode_code in {"offline", "online_joint"})


def same_joint(first, second):
    return bool(is_joint(first) and is_joint(second) and first.joint_group_no == second.joint_group_no
        and first.delivery_mode_code == second.delivery_mode_code and getattr(first, "course_id", None) == getattr(second, "course_id", None))


def expected_size(context, offering):
    if offering.target_scope_code == "major_group" and offering.class_major_id in context.class_majors:
        group = context.class_majors[offering.class_major_id]
        if group.group_size is not None:
            return group.group_size
    return context.class_sizes.get(offering.class_id, 0)


def joint_size(context, offerings):
    # Whole-class membership supersedes individual major groups of that class.
    whole = {row.class_id for row in offerings if row.target_scope_code == "whole_class"}
    sizes = {("class", value): context.class_sizes.get(value, 0) for value in whole}
    for row in offerings:
        if row.class_id not in whole:
            sizes[("major", row.class_major_id)] = expected_size(context, row)
    return sum(sizes.values())


FRIDAY_ACTIVITY_NAMES = {5: '安全教育', 6: '大扫除'}

def friday_activity_name(slot, weekday):
    return FRIDAY_ACTIVITY_NAMES.get(period_number(slot), '') if weekday == 5 else ''
