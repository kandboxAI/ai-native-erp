"""教务基础（学年学期、学生学籍、班级、教师、开课课表、调代课、考勤、监护与家校、导入）的权限与菜单。

后台页面为前端静态路由（web/src/router/modules/education.ts、students.ts），按 meta.permissions 控制可见，这里不声明菜单。
通用基础数据接口 /api/education/list|save|delete 按实体前缀校验权限：
- education:*：学年、学期、节次、场地、专业、课程、教师、班级、开课、任课、排课规则等；
- student:*：学生、学籍基础资料、班级成员；
- guardian:* / student_guardian:*：监护人资料 / 人工关联；
- registration_change:*：学籍申请；phone:*：手机收发；
- attendance:*：考勤场次与记录。
"""

from app.framework.catalog import MenuDef, PermissionDef
from .student_permissions import MANAGE_IDENTITY, PERMISSIONS as STUDENT_PERMISSIONS

_CRUD = [("list", "查询"), ("detail", "查看"), ("create", "新增"), ("update", "修改"), ("delete", "删除"), ("import", "导入"), ("export", "导出")]

PERMISSIONS: list[PermissionDef] = [
    *STUDENT_PERMISSIONS,
    *[PermissionDef(f"education:{action}", f"{label}教务基础数据", "education") for action, label in _CRUD],
    PermissionDef("education:student-major:update", "修改班内学生专业", "education"),
    PermissionDef("education:student-major:import", "导入班内学生专业", "education"),
    PermissionDef("education:room:transfer", "修改场地归属机构", "education"),
    PermissionDef("education:question-bank:write", "维护并提交本人题库草稿", "education"),
    PermissionDef("education:teacher-account:manage", "教师账号开通与关联", "education"),
    PermissionDef("education:course-chapter:manage", "维护课程章节", "education"),
    PermissionDef("education:schedule:view", "查看已发布课表", "education"),
    PermissionDef("education:schedule:publish", "发布和撤回课表", "education"),
    # 需求 3 / B-3：自动排课求解器（试算 / 应用到草稿课表 / 容量核对）与上课提醒
    PermissionDef("education:schedule:solve", "执行自动排课与容量核对", "education"),
    PermissionDef("education:schedule:remind", "发送上课提醒", "education"),
    # 需求 3 / B-3：排考（考试按一节课排入课表并自动生成成绩单）
    PermissionDef("education:exam-schedule:view", "查看排考安排", "education"),
    PermissionDef("education:exam-schedule:manage", "排考与推进考试场次", "education"),
    # 教师坐班（需求 10 / P1-3）：规则与点位是主数据（走通用 CRUD），打卡/汇总/预警走专用接口
    PermissionDef("education:duty:list", "查询教师坐班", "education"),
    PermissionDef("education:duty:detail", "查看教师坐班详情", "education"),
    PermissionDef("education:duty:create", "新增坐班规则与门禁点位", "education"),
    PermissionDef("education:duty:update", "修改坐班规则与门禁点位", "education"),
    PermissionDef("education:duty:delete", "删除坐班规则与门禁点位", "education"),
    PermissionDef("education:duty:import", "录入与批量导入教师打卡数据", "education"),
    PermissionDef("education:duty:export", "导出教师打卡流水", "education"),
    PermissionDef("education:duty:recompute", "重算坐班日汇总与离岗预警", "education"),
    PermissionDef("education:duty:handle", "处置离岗预警", "education"),
    PermissionDef("education:schedule-change:view", "查看调代课申请", "education"),
    PermissionDef("education:schedule-change:apply", "发起调代课申请", "education"),
    PermissionDef("education:schedule-change:approve", "审批调代课申请", "education"),
    # 需求 4：教师请假（教师发起 → 教务科单级审批 → 联动排课生成代课）。
    # 与 `education:schedule-change:*` 分开：请假是「人」的动作，调代课是「课次」的动作。
    PermissionDef("education:teacher-leave:view", "查看教师请假", "education"),
    PermissionDef("education:teacher-leave-summary:view", "查看教师请假汇总", "education"),
    PermissionDef("education:teacher-leave-summary:export", "导出教师请假汇总", "education"),
    PermissionDef("education:teacher-leave:apply", "发起与撤回本人请假", "education"),
    PermissionDef("education:teacher-leave:approve", "审批教师请假并安排代课", "education"),
    # 需求 84 后半段 / B-1：教师薪酬与工资核算（财务室维护标准，核算后审批）
    PermissionDef("education:payroll:view", "查看月度工资表", "education"),
    PermissionDef("education:payroll:standard", "维护薪酬标准与考勤扣款规则", "education"),
    PermissionDef("education:payroll:calculate", "导入工资表与核对接收账号", "education"),
    PermissionDef("education:payroll:review", "发布及撤回工资条", "education"),
    PermissionDef("education:payroll:export", "导出工资核算表", "education"),
    *[PermissionDef(f"student:{action}", f"{label}学生学籍", "student_affairs") for action, label in _CRUD],
    PermissionDef(MANAGE_IDENTITY, "维护学生身份证号", "student_affairs"),
    PermissionDef("student:registration:compare", "对比学校学籍名单", "student_affairs"),
    PermissionDef("attendance:list", "查询考勤", "student_affairs"),
    PermissionDef("attendance:detail", "查看考勤", "student_affairs"),
    PermissionDef("attendance:create", "考勤点名", "student_affairs"),
    PermissionDef("attendance:update", "修改考勤", "student_affairs"),
    PermissionDef("attendance:delete", "删除考勤", "student_affairs"),
    PermissionDef("attendance:review:list", "查询缺勤核验", "student_affairs"),
    PermissionDef("attendance:review:handle", "处理缺勤核验", "student_affairs"),
    PermissionDef("attendance:review:assign", "分派缺勤核验", "student_affairs"),
    PermissionDef("attendance:review:reopen", "重开缺勤核验", "student_affairs"),
    PermissionDef("courseware:list", "查询课件云盘", "education"),
    PermissionDef("courseware:detail", "查看课件详情", "education"),
    PermissionDef("courseware:create", "上传课件", "education"),
    PermissionDef("courseware:update", "维护课件分享范围", "education"),
    PermissionDef("courseware:delete", "删除课件", "education"),
    PermissionDef("courseware:export", "下载课件", "education"),
    # 移动端（小程序）课件：学生/家长看「分享给本人/子女所在班级」的课件。
    # 走独立的可见性判定（不是 `courseware:list` 的数据范围）——后者在 self/related 下
    # 分别落到 `created_by` / `uploader_user_id`，学生与家长都会恒空。
    PermissionDef("courseware:mobile", "移动端查看课件（本人或子女所在班级）", "education"),
    PermissionDef("lesson_plan:list", "查看教案检查任务", "education"),
    PermissionDef("lesson_plan:manage", "发布教案检查任务", "education"),
    PermissionDef("lesson_plan:submit", "提交教案", "education"),
    PermissionDef("lesson_plan:review", "审核教案", "education"),
    PermissionDef("lesson_plan:download", "下载教案附件", "education"),
    PermissionDef("homework_collection:list", "查看作业收集任务", "education"),
    PermissionDef("teaching_log:view", "查看课堂教学日志", "education"),
    PermissionDef("teaching_log:write", "填写与修订本人课堂教学日志", "education"),
    PermissionDef("homework_collection:manage", "发布作业收集任务", "education"),
    PermissionDef("homework_collection:submit", "提交学生作业", "education"),
    PermissionDef("homework_collection:review", "批阅和抽查学生作业", "education"),
    PermissionDef("homework_collection:download", "下载学生作业附件", "education"),
    PermissionDef("education:student-work:view", "查看学生作品", "education"),
    PermissionDef("education:student-work:manage", "维护学生作品与评分", "education"),
    PermissionDef("education:student-work:publish", "发布学生作品给家长", "education"),
    PermissionDef("education:offboarding:view", "查看离职交接", "education"),
    PermissionDef("education:offboarding:apply", "发起本人离职申请", "education"),
    PermissionDef("education:offboarding:manage", "办理离职交接", "education"),
    PermissionDef("education:offboarding:review", "确认离职交接闭环", "education"),
    PermissionDef("education:inspection:view", "查看迎检资料", "education"),
    PermissionDef("education:inspection:template", "维护迎检模板", "education"),
    PermissionDef("education:inspection:manage", "办理迎检任务与上传材料", "education"),
    PermissionDef("education:inspection:export", "导出迎检资料包", "education"),
    PermissionDef("education:employment:view", "查看就业升学统计", "education"),
    PermissionDef("education:employment:manage", "登记就业去向与材料", "education"),
    PermissionDef("education:employment:register", "登记所带班级就业去向与材料", "education"),
    PermissionDef("education:employment:review", "审核就业材料", "education"),
    PermissionDef("education:employment:rectify", "提交所带班级就业回访整改", "education"),
    PermissionDef("education:employment:export", "导出就业升学数据", "education"),
]
MENUS: list[MenuDef] = []

PERMISSIONS += [
    PermissionDef("student:fees:view", "查看学生档案收费", "student_affairs"),
    PermissionDef("student:exit:complete", "完成离校联办", "student_affairs"),
    PermissionDef("student:exit:asset_check:view", "查看离校资产核查", "student_affairs"),
    PermissionDef("student:exit:asset_check:inspect", "办理离校资产与宿舍复查", "student_affairs"),
    *[PermissionDef(f"student:exit:confirm:{code}", f"离校{label}确认", "student_affairs") for code, label in (("education", "教务"), ("finance", "财务"), ("logistics", "后勤"), ("assets", "资产"))]
]

PERMISSIONS.append(PermissionDef("education:payroll:mine", "查看本人工资条", "education"))

PERMISSIONS.extend([PermissionDef("education:fee-ledger:view","查看独立学费台账","education"),PermissionDef("education:fee-ledger:manage","导入与维护独立学费台账","education")])
