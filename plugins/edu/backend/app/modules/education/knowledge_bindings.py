"""班级与课程知识库动态资格，以及遗留画像文档范围保护。"""
from sqlalchemy import false
from sqlmodel import select
from . import class_knowledge_repository as class_knowledge
from . import course_knowledge_repository as course_knowledge


def student_portrait_scope(user, entity_id, org_id, *, for_write=False):
    from app.auth.scope_filters import scoped_conditions
    from .models import EduStudent
    permission = "student:update" if for_write else "student:list"
    if "edu" not in getattr(user, "enabled_plugin_keys", ()) or permission not in user.permissions:
        return false()
    return select(EduStudent.id).where(EduStudent.id == entity_id, EduStudent.org_id == org_id,
        *scoped_conditions(EduStudent, user, permission)).exists()


BINDINGS = {"student_portrait": student_portrait_scope}


async def student_portrait_deletion_reason(session, user, entity_id, org_id):
    from app.core.exceptions import AppException
    from . import student_portrait_repository as repository

    if "edu" not in user.enabled_plugin_keys or "student:update" not in user.permissions:
        return "清理遗留画像归档需要学生修改权限及对应学生的数据范围"
    try:
        student = await repository.visible_student(session, user, entity_id, "student:update")
    except AppException as error:
        if error.status_code != 404:
            raise
        return "学生不存在或不在可管理范围内，不能清理画像归档"
    if student.org_id != org_id:
        return "画像归档与学生的组织不一致，不能清理"
    if not await repository.local_version_schema_ready(session):
        return "学生画像独立存储迁移尚未完成，请先完成历史正文回填及EDU数据库升级"
    return ""


DELETION_CHECKS = {"student_portrait": student_portrait_deletion_reason}

# 按班主任任职和开课计划实时计算资格，不复制永久的个人授权。
BASE_MEMBERS = {"education.class": class_knowledge.member_condition, course_knowledge.OWNER_KEY: course_knowledge.member_condition}
BASE_PERMISSION_SCOPES = {"education.class": class_knowledge.has_account_binding, course_knowledge.OWNER_KEY: course_knowledge.has_account_binding}
BASE_AUDIENCES = {"education.class": class_knowledge.audience_rows, course_knowledge.OWNER_KEY: course_knowledge.audience_rows}
