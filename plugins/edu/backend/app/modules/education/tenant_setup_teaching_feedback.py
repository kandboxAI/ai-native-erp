"""教务验证新增功能的预置角色授权；不授予学生档案整表写权限。"""
from app.modules.role_permission.service import service as role_permissions

READ_ROLES={"academic_office","homeroom_teacher","teacher"}
DEFAULTS={
    "education:teacher-account:manage":{"admin","academic_office"},
    "education:schedule-change:apply":{"homeroom_teacher","teacher"},
    "education:lesson-evaluation:score":{"homeroom_teacher","teacher"},
    "education:student-work:manage":{"homeroom_teacher","teacher"},
    "education:student-work:publish":{"homeroom_teacher","teacher"},
    "education:employment:register":{"homeroom_teacher","teacher"},
    "courseware:create":{"homeroom_teacher","teacher"},
    "education:student-major:update":{"academic_office"},
    "education:student-major:import":{"academic_office"},
    "education:duty:export":{"academic_office"},
    "education:grade:export":READ_ROLES,
    "education:employment:rectify":{"homeroom_teacher","teacher"},
    "education:employment:view":READ_ROLES,
    "education:employment:manage":{"academic_office"},
    "education:employment:review":{"academic_office"},
    "education:question-bank:write":{"teacher","homeroom_teacher","academic_office"},
    "education:course-chapter:manage":{"teacher","homeroom_teacher","academic_office"},
}


async def setup_tenant(session, ctx):
    """可重复维护基础配置；不修改学校角色授权。"""
    return None


async def initialize_default_grants(session, ctx):
    """仅首次开通或显式恢复时初始化默认授权。"""
    await role_permissions.ensure_default_grants(session,DEFAULTS,actor_id=getattr(ctx,"admin_user_id",None))
