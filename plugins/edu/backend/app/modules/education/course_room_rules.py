"""排课与手工课表共用的场地要求和预计人数规则。"""
LAB_TYPES={'computer_lab','training_room'}


def allows_single_lab_period(course):
    """公共信息技术允许单节或2＋1；专业上机和实训仍执行至少两连排。"""
    return bool(course and course.course_type_code == 'public'
                and course.course_name.strip() == '信息技术')


def parallel_sports(room, course):
    """操场体育允许多班同时使用；其他场地和非体育课仍独占。"""
    from .scheduling_rules import is_sports_course
    return bool(room and room.room_type_code=='playground' and is_sports_course(course))


def default_public_room(student_class,course,offering=None):
    """普通公共课带入班级教室；体育、上机和特殊类型场地不套用教室。"""
    from .scheduling_rules import is_sports_course
    if not student_class or not course or course.course_type_code!='public' or is_sports_course(course):return None
    override=getattr(offering,'is_lab_required',None)
    if override is True or (override is None and course.is_lab_required):return None
    if getattr(course,'required_room_type_code',None) not in {None,'','classroom'}:return None
    return student_class.default_room_id


def expected_students(context,offering):
    size=context.class_sizes.get(offering.class_id,0)
    if offering.target_scope_code=='major_group' and offering.class_major_id in context.class_majors:
        group=context.class_majors[offering.class_major_id]
        if group.group_size is not None:size=group.group_size
    return size if size>0 else (getattr(offering,'expected_student_count',None) or 0)


def room_matches(context,offering,course,room):
    required=getattr(course,'required_room_type_code',None) if course else None
    override=offering.is_lab_required
    if (override is False and required in LAB_TYPES) or (override is True and required not in LAB_TYPES):required=None
    needs_lab=override if override is not None else bool(course and course.is_lab_required)
    if required and room.room_type_code!=required:return False
    if not required and needs_lab and room.room_type_code not in LAB_TYPES:return False
    pool=getattr(context,'course_room_ids',{}).get(offering.course_id,set())
    if required=='training_room' and not pool:return False
    return not pool or room.id in pool
