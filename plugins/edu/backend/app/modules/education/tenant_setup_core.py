"""教务基础（学年学期、学生学籍、班级、教师、开课课表、调代课、考勤、监护与家校、导入）的租户开通数据（可重复执行）。"""


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    from app.modules.dictionary.service import ensure_builtin_definitions
    await ensure_builtin_definitions(session, [
        ("edu_league_draft_kind", "入团文书类型", [("application", "入团申请书"), ("volunteer", "入团志愿书")]),
        ("edu_league_generation_status", "入团文书生成状态", [("queued", "等待生成"), ("generating", "生成中"), ("succeeded", "已生成"), ("failed", "生成失败"), ("skipped", "已跳过")]),
        ("edu_league_record_type", "团委工作记录类型", [("league_lesson", "团课学习"), ("league_activity", "团组织活动")]),
        ("edu_res_chat_turn_status", "课程协作 AI 执行状态", [
            ("queued", "已排队"), ("running", "执行中"), ("stopping", "停止中"), ("completed", "已完成"),
            ("cancelled", "已停止"), ("failed", "失败"), ("expired", "租约过期"),
        ]),
    ])


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    from app.modules.role_permission.service import service as role_permissions
    await role_permissions.ensure_default_grants(session, {
        "dormitory:duty:view": {"student_affairs", "homeroom_teacher"},
        "dormitory:duty:manage": {"student_affairs"},
        "student_league:draft": {"league_committee", "student_affairs", "homeroom_teacher"},
        "student_league:approve": {"league_committee"},
        "workflow_task:list": {"league_committee"},
        "workflow_task:detail": {"league_committee"},
        "workflow_task:complete": {"league_committee"},
        "student_league_record:view": {"league_committee", "student_affairs"},
        "student_league_record:manage": {"league_committee"},
        # 创建待办仍由业务处理器校验本班学生范围。
        "todo:create": {"homeroom_teacher"},
        "attendance:review:list": {"homeroom_teacher"},
        "attendance:review:handle": {"homeroom_teacher"},
        "student_warning:list": {"homeroom_teacher"},
        "student_warning:handle": {"homeroom_teacher"},
        "education:safety-notice:view": {"homeroom_teacher"},
        "education:safety-notice:publish": {"homeroom_teacher"},
    }, actor_id=getattr(ctx, "admin_user_id", None))
    from app.modules.role_menu.service import service as role_menus
    await role_menus.grant_for_permission(session, "StuDormitoryWeekendDuty", "dormitory:duty:view",
        actor_id=getattr(ctx, "admin_user_id", None))
    await role_menus.grant_for_permission(session, "StuLeagueRecord", "student_league_record:view",
        actor_id=getattr(ctx, "admin_user_id", None))
    await role_menus.grant_for_permission(session, "RiskWarningAI", "student_warning:list",
        actor_id=getattr(ctx, "admin_user_id", None))
    await role_menus.grant_for_permission(session, "StuSafetyNotices", "education:safety-notice:view",
        actor_id=getattr(ctx, "admin_user_id", None))
