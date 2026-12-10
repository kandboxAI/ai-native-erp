"""教务管理的三层菜单编排；页面标识、路径及权限继续使用原声明。"""

# 一级教务管理 → 二级业务分组 → 三级页面。详情页及嵌入配置不增加可见层级。
EDUCATION_GROUPS = (
    ('EduFoundation', '基础资料', '/education/foundation', 'ri:folder-info-line', (
        'EduAcademicYears', 'EduPrograms', 'EduCourses', 'EduInstructors',
        'EduRooms', 'EduClasses', 'EduTimeSlots',
    )),
    ('EduSchedulingPreparation', '排课与调课', '/education/scheduling-preparation', 'ri:calendar-schedule-line', (
        'EduCourseOfferings', 'EduTeacherScheduleProfiles', 'EduSchedulingRules',
        'EduTimetable', 'EduTimetableQuery', 'EduScheduleChanges', 'EduMySchedule',
    )),
    ('EduTeachingOperation', '课堂与作业', '/education/teaching-operation', 'ri:book-open-line', (
        'EduTeachingLogs', 'EduHomeworkCollection', 'EduStudentWorks',
    )),
    ('EduTeachingEvaluation', '教研与评价', '/education/teaching-evaluation', 'ri:survey-line', (
        'EduLessonPlanCheck', 'EduTeachingChecks', 'EduTeachingCheckStatistics', 'EduLessonEvaluations',
        'EduTeachingQualityEvaluation', 'EduTeacherSatisfaction',
        'EduInspectionMaterialTasks', 'EduInspectionMaterialsTemplates',
    )),
    ('EduExamSecurity', '考试与成绩', '/education/exam-security', 'ri:file-check-line', (
        'EduExamQuestionBank', 'EduExamQuestionReview', 'EduAiPaperGenerate',
        'EduExamPaperManagement', 'EduExamPaperLogs', 'EduExamSchedule', 'EduGradeSheets', 'EduExamGrades',
        'EduGradeExams', 'EduExamGradeStatistics',
    )),
    ('EduTeacherAffairs', '教师事务', '/education/teacher-affairs', 'ri:presentation-line', (
        'EduTeacherLeaves', 'EduTeacherLeaveSummary', 'EduTeacherOffboarding',
    )),
    ('EduEmployment', '就业登记与统计', '/education/employment', 'ri:briefcase-4-line', (
        'EduEmploymentRegistration', 'EduEmploymentFollowups', 'EduEmploymentStatistics',
    )),
    ('EduTeachingResources', '教学资源', '/education/teaching-resources', 'ri:book-open-line', (
        'EduCourseware', 'EduTrainingRoom', 'EduLessonResources', 'EduAcademicMaterialApply',
        'EduAcademicMaterialStock', 'EduAcademicMaterialInbound',
        'EduAcademicMaterialApproval', 'EduAcademicMaterialMovements',
    )),
    ('EduTeachingAnalytics', '统计与画像', '/education/teaching-analytics', 'ri:bar-chart-box-line', (
        'EduMyTeacherPortrait', 'EduTeacherPortraitSummary',
    )),
    ('EduTeacherDuty', '教师坐班管理', '/education/teacher-duty', 'ri:user-location-line', (
        'EduDutyToday', 'EduDutyWarnings', 'EduDutyAccess', 'EduDutyHistory',
    )),
)

EMBEDDED_PAGES = {
    'EduQualityOverview': 'EduTeachingQualityEvaluation',
    'EduQualityTasks': 'EduTeachingQualityEvaluation',
    'EduQualityMetrics': 'EduTeachingQualityEvaluation',
    'EduAvailableMaterials': 'EduAcademicMaterialApply',
    'EduMyMaterialRequests': 'EduAcademicMaterialApply',
    'EduTrainingLabs': 'EduTrainingRoom',
    'EduTrainingSchedules': 'EduTrainingRoom',
    'EduTrainingFaults': 'EduTrainingRoom',

    'EduAcademicTerms': 'EduAcademicYears',
    'EduTeacherCourses': 'EduInstructors',
    'EduClassMajors': 'EduClasses',
    'EduStudentMajors': 'EduClasses',
    'EduTeacherUnavailable': 'EduTeacherScheduleProfiles',
    'EduLessonEvaluationTemplates': 'EduLessonEvaluations',
    'EduLabRepairOrders': 'EduTrainingRoom',
}


def reorganize_education_rows(rows):
    """只改教务布局；记录旧默认值，供既有租户安全迁移，不覆盖自定义布局。"""
    by_key = {row[0]: row for row in rows}
    counters, previous_sort = {}, {}
    for row in rows:
        parent = row[3]
        if parent is not None:
            counters[parent] = counters.get(parent, 0) + 1
            previous_sort[row[0]] = counters[parent]
    targets, order, group_rows = {}, {}, {}
    for group_index, (key, name, path, icon, children) in enumerate(EDUCATION_GROUPS, 1):
        group_rows[key] = (key, name, 'directory', 'Education', path, icon,
                           by_key[key][6] if key in by_key else None)
        order[key] = group_index * 10
        for index, child in enumerate(children, 1):
            if child not in by_key:
                raise ValueError(f'教务菜单未登记：{child}')
            targets[child], order[child] = key, index * 10
    for index, (child, owner) in enumerate(EMBEDDED_PAGES.items(), 1):
        targets[child], order[child] = targets[owner], order[owner] + index
    previous_parents = {key: by_key[key][3] for key, parent in targets.items()
                        if by_key[key][3] != parent}
    previous_names = {key: by_key[key][1] for key, row in group_rows.items()
                      if key in by_key and by_key[key][1] != row[1]}
    previous_sorts = {key: previous_sort[key] for key, value in order.items()
                      if key in previous_sort and previous_sort[key] != value}
    arranged = [group_rows.get(row[0], (*row[:2], 'menu' if row[0] in set(EMBEDDED_PAGES.values()) else row[2], targets.get(row[0], row[3]), *row[4:]))
                for row in rows]
    arranged.extend(row for key, row in group_rows.items() if key not in by_key)
    return arranged, order, previous_parents, previous_names, previous_sorts
