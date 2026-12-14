"""教务模块的租户开通数据。"""

from . import (tenant_setup_archive,
               tenant_setup_core,
               tenant_setup_courseware,
               tenant_setup_evaluation,
               tenant_setup_employment,
               tenant_setup_fee,
               tenant_setup_homework,
               tenant_setup_inspection,
               tenant_setup_lesson_plan,
               tenant_setup_materials,
               tenant_setup_portrait,
               tenant_setup_quality,
               tenant_setup_student_work,
               tenant_setup_payroll,
               tenant_setup_scheduling,
               tenant_setup_teacher_leave,
               tenant_setup_teacher_offboarding
               )


async def setup_tenant(session, ctx) -> None:
    from .tenant_setup_lesson_resources import setup_tenant as setup_lesson_resources
    await setup_lesson_resources(session, ctx)
    from .tenant_setup_teacher_scheduling import setup_tenant as setup_teacher_scheduling
    await setup_teacher_scheduling(session, ctx)
    from .tenant_setup_inventory import setup_tenant as setup_inventory
    await setup_inventory(session, ctx)
    from .tenant_setup_teaching_check import setup_tenant as setup_teaching_check
    await setup_teaching_check(session, ctx)
    from .tenant_setup_teaching_feedback import setup_tenant as setup_feedback
    await setup_feedback(session,ctx)
    await tenant_setup_core.setup_tenant(session, ctx)
    await tenant_setup_evaluation.setup_tenant(session, ctx)
    await tenant_setup_quality.setup_tenant(session, ctx)
    await tenant_setup_portrait.setup_tenant(session, ctx)
    await tenant_setup_archive.setup_tenant(session, ctx)
    await tenant_setup_courseware.setup_tenant(session, ctx)
    await tenant_setup_student_work.setup_tenant(session, ctx)
    await tenant_setup_teacher_offboarding.setup_tenant(session, ctx)
    await tenant_setup_inspection.setup_tenant(session, ctx)
    await tenant_setup_employment.setup_tenant(session, ctx)
    await tenant_setup_fee.setup_tenant(session, ctx)
    await tenant_setup_materials.setup_tenant(session, ctx)
    await tenant_setup_lesson_plan.setup_tenant(session, ctx)
    await tenant_setup_homework.setup_tenant(session, ctx)
    await tenant_setup_scheduling.setup_tenant(session, ctx)
    from .tenant_setup_mobile import setup_tenant as setup_mobile
    await setup_mobile(session, ctx)
    # 需求 4：教师请假（教师发起 → 教务科单级审批）
    await tenant_setup_teacher_leave.setup_tenant(session, ctx)
    # 需求 84 后半段 / B-1：教师薪酬与工资核算（财务室维护标准与核算）
    await tenant_setup_payroll.setup_tenant(session, ctx)
    from .tenant_setup_fee_ledger import setup_tenant as setup_fee_ledger
    await setup_fee_ledger(session,ctx)
    # 插件单独开通时，底座 workflow 模块不在本次模块集合中。
    from app.modules.workflow.tenant_setup import setup_tenant as setup_workflow

    await setup_workflow(session, ctx, only={"education"})


async def initialize_default_grants(session, ctx):
    """教育子模块默认授权；由租户首次开通或显式恢复入口调用。"""
    from importlib import import_module
    names = (
        "lesson_resources", "teacher_scheduling", "inventory", "teaching_check",
        "teaching_feedback", "core", "evaluation", "portrait", "employment",
        "fee", "materials", "lesson_plan", "homework", "mobile",
        "teacher_leave", "teacher_offboarding", "payroll", "fee_ledger", "scheduling",
    )
    for name in names:
        module = import_module(f"{__package__}.tenant_setup_{name}")
        await module.initialize_default_grants(session, ctx)
