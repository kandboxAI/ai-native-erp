"""成绩、听评课、满意度调查的租户开通数据（可重复执行）：成绩录入默认授权、根组织的默认成绩等级规则、默认听评课模板。

授权口径（与 ``tenant_setup_scheduling`` / ``tenant_setup_payroll`` 同一范式：只补缺失、不覆盖学校手工调整）：

- 班主任默认拥有 ``education:grade:entry``，按当前班主任关系录入本班成绩。
- 管理员额外拥有 ``education:grade:entry:all``，可代录授权学校内全部班级；
  运行时依据真实权限和数据范围判断，不依管理员角色名旁路。
- 教务审核权限不自动获得全班代录能力。

``setup_tenant`` 末尾调用 ``grant_default_permissions``，因此新建租户与既有租户补跑都能生效。
"""

from __future__ import annotations

from datetime import date

from sqlmodel import select

from app.modules.permission.models import SysPermission
from app.modules.role.models import SysRole
from app.modules.role_permission.models import SysRolePermission

from .evaluation_support import alive
from .grade_models import EduScoreLevelRule
from .grade_service import DEFAULT_LEVEL_RULES
from .lesson_evaluation_models import EduLessonEvaluationTemplate
from .lesson_evaluation_service import DEFAULT_DIMENSIONS, DEFAULT_TEMPLATE_NAME

DEFAULT_RULES_VALID_FROM = date(2000, 1, 1)

#: 成绩模块的默认授权：权限键 → 角色编号集合
GRADE_PERMISSION_DEFAULTS: dict[str, set[str]] = {
    # 保留已有授权；新整班录分由服务层按当前班主任关系及录入权限范围收敛。
    "education:grade:entry": {"homeroom_teacher", "teacher"},
    "education:grade:view": {"teacher", "homeroom_teacher"},
    "education:grade:entry:all": {"admin"},
}


async def grant_default_permissions(session) -> None:
    """只补缺失的角色-权限关系，不回收也不覆盖学校手工调整。"""
    permissions = (
        await session.exec(
            select(SysPermission).where(
                SysPermission.permission_key.in_(tuple(GRADE_PERMISSION_DEFAULTS)),
                SysPermission.deleted_at.is_(None),
            )
        )
    ).all()
    roles = (
        await session.exec(
            select(SysRole).where(SysRole.deleted_at.is_(None), SysRole.is_active.is_(True))
        )
    ).all()
    existing = set(
        (await session.exec(select(SysRolePermission.role_id, SysRolePermission.permission_id))).all()
    )
    for permission in permissions:
        for role in roles:
            relation = (role.id, permission.id)
            if role.role_no in GRADE_PERMISSION_DEFAULTS[permission.permission_key] and relation not in existing:
                session.add(SysRolePermission(role_id=role.id, permission_id=permission.id))
                existing.add(relation)
    await session.flush()


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    org_id = ctx.root_org_id
    from .exam_register_repository import seed_subjects
    await seed_subjects(session,org_id)
    has_rules = (
        await session.exec(select(EduScoreLevelRule.id).where(EduScoreLevelRule.org_id == org_id, *alive(EduScoreLevelRule)).limit(1))
    ).first()
    if has_rules is None:
        for level_code, label, min_score, max_score in DEFAULT_LEVEL_RULES:
            session.add(
                EduScoreLevelRule(
                    org_id=org_id,
                    level_code=level_code,
                    level_label=label,
                    min_score=min_score,
                    max_score=max_score,
                    valid_from=DEFAULT_RULES_VALID_FROM,
                )
            )
    template = (
        await session.exec(
            select(EduLessonEvaluationTemplate.id).where(
                EduLessonEvaluationTemplate.org_id == org_id,
                EduLessonEvaluationTemplate.template_name == DEFAULT_TEMPLATE_NAME,
                *alive(EduLessonEvaluationTemplate),
            )
        )
    ).first()
    if template is None:
        session.add(
            EduLessonEvaluationTemplate(
                org_id=org_id,
                template_name=DEFAULT_TEMPLATE_NAME,
                description="系统默认模板，可复制后调整评分项。",
                dimension_config=DEFAULT_DIMENSIONS,
                is_active=True,
            )
        )
    await session.flush()
    from types import SimpleNamespace
    from .exam_register_models import EduExamRegister
    from .exam_register_repository import rows
    from .exam_register_service import ensure_exam_rules
    for exam in await rows(session,EduExamRegister,org_id):
        await ensure_exam_rules(session,exam,SimpleNamespace(user_id=getattr(ctx,'admin_user_id',None)))
    from .exam_register_subject_service import seed_legacy_arrangements
    await seed_legacy_arrangements(session,org_id,SimpleNamespace(user_id=getattr(ctx,'admin_user_id',None)))


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    await grant_default_permissions(session)
    from app.modules.role_menu.service import service as role_menu_service
    await role_menu_service.grant_for_permission(session,'EduGradeSheets','education:grade:entry')
    await role_menu_service.grant_for_permission(session,'EduExamGrades','education:grade:review')
    await role_menu_service.grant_for_permission(session,'EduExamGradeStatistics','education:grade:review')
    await role_menu_service.grant_for_permission(session,'EduExamGradeStatistics','education:grade:entry')
    await role_menu_service.reconcile_permission_grants(session,{'EduExamGradeStatistics':('education:grade:review','education:grade:entry')})
    await role_menu_service.reconcile_permission_grants(session,{'EduGradeSheets':('education:grade:entry',),'EduExamGrades':('education:grade:review',)})


__all__ = ["DEFAULT_RULES_VALID_FROM", "GRADE_PERMISSION_DEFAULTS", "grant_default_permissions", "setup_tenant"]
