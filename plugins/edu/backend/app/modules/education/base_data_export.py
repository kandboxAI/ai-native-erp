"""基础资料列表导出字段边界；不返回隐藏身份或联系方式等无关个人字段。"""
EXPORT_FIELDS = {
    "academicYear": ("academic_year_no", "start_date", "end_date"),
    "term": ("academic_year_id", "term_name", "term_no", "start_date", "end_date", "teaching_weeks", "is_current", "is_active"),
    "timeSlot": ("slot_name", "sort_no", "start_time", "end_time", "slot_type_code", "is_shown_in_timetable", "is_schedulable", "is_teaching", "is_active"),
    "major": ("major_no", "major_name", "is_active"),
    "teacher": ("teacher_no", "full_name", "gender_code", "teacher_type_code", "title_level_code", "education_level_code", "employment_status_code"),
    "course": ("course_no", "course_name", "major_id", "course_type_code", "is_lab_required", "default_consecutive_periods", "is_active"),
    "teacherCourse": ("teacher_id", "course_id", "capability_code", "is_preferred"),
    "room": ("room_no", "room_name", "room_type_code", "capacity", "is_active"),
    "class": ("class_no", "class_name", "org_name", "major_names", "cohort", "grade_level", "head_teacher_id", "student_count", "default_room_id", "is_active"),
    "classMajor": ("class_id", "major_id", "is_primary", "group_name", "group_size"),
    "studentMajor": ("student_no", "full_name", "class_id", "major_name"),
}
