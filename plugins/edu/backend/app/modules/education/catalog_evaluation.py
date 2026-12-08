"""成绩、听评课、满意度调查的权限与菜单。

后台页面为前端静态路由（web/src/router/modules/education.ts），按 meta.permissions 控制可见，这里不再声明菜单。
"""

from app.framework.catalog import MenuDef, PermissionDef

PERMISSIONS: list[PermissionDef] = [
    # 考试与成绩
    PermissionDef("education:grade:view", "查看考试成绩", "education"),
    PermissionDef("education:grade:export", "导出可查看成绩单的学生分数", "education"),
    PermissionDef("education:grade:entry", "录入考试成绩", "education"),
    PermissionDef("education:grade:entry:all", "代录授权范围内全部班级成绩", "education"),
    PermissionDef("education:grade:review", "审核发布考试成绩", "education"),
    PermissionDef("education:grade:config", "维护考试与成绩等级规则", "education"),
    PermissionDef("education:grade:mobile", "查看本人或子女成绩", "education"),
    # 听评课
    PermissionDef("education:lesson-evaluation:view", "查看听评课", "education"),
    PermissionDef("education:lesson-evaluation:manage", "安排和管理听评课", "education"),
    PermissionDef("education:lesson-evaluation:score", "填写听评课", "education"),
    PermissionDef("education:lesson-evaluation:approve", "审核听评课", "education"),
    PermissionDef("education:lesson-evaluation:template", "管理听评课模板", "education"),
    # 满意度调查
    PermissionDef("education:satisfaction:manage", "管理满意度调查", "education"),
    PermissionDef("education:satisfaction:view", "查看本人满意度结果", "education"),
    PermissionDef("education:satisfaction:respond", "填写本人满意度调查", "education"),
    PermissionDef("education:satisfaction:export", "导出满意度调查", "education"),
    PermissionDef("education:satisfaction:force-delete", "删除历史满意度调查", "education"),
    # 教学质量评估（需求 16 / P2-1）：聚合听评课/满意度/教案/成绩/作业/坐班六路数据
    PermissionDef("education:quality:view", "查看教学质量评估", "education"),
    PermissionDef("education:quality:manage", "管理评估任务与指标", "education"),
    PermissionDef("education:quality:aggregate", "聚合评估并补录人工评分", "education"),
    PermissionDef("education:quality:publish", "发布与归档教学质量评估", "education"),
    PermissionDef("education:quality:export", "导出教学质量评估结果", "education"),
    # 教师画像（需求 2 / P2-2）：教师只看本人且不含考核打分；教务看汇总
    PermissionDef("education:portrait:view", "查看教师画像（本人或权限范围内）", "education"),
    PermissionDef("education:portrait:manage", "维护画像维度与指标", "education"),
    PermissionDef("education:portrait:aggregate", "计算教师画像快照与成长任务", "education"),
    PermissionDef("education:portrait:summary", "查看教务科汇总画像", "education"),
    PermissionDef("education:portrait:teaching-assessment", "核定教师教学常规考核", "education"),
    PermissionDef("education:portrait:export", "导出教师画像", "education"),
]
MENUS: list[MenuDef] = []
