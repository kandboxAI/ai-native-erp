"""课程库的读取和编辑资格来自当前学期已确认的开课计划。"""

from sqlalchemy import or_
from sqlmodel import select

from app.auth.data_scope import ORG_ACCESS_ALL
from app.framework.datetime_local import local_now
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser, SysUserOrg

from .models import EduCourse, EduCourseOffering, EduOfferingTeacher, EduTeacher, EduTerm

OWNER_KEY = "education.course"


def member_statement(course_id, org_id):
    today = local_now().date()
    return select(SysUser.id).select_from(EduCourse).join(
        EduCourseOffering, EduCourseOffering.course_id == EduCourse.id,
    ).join(EduTerm, EduTerm.id == EduCourseOffering.term_id).join(
        EduOfferingTeacher, EduOfferingTeacher.offering_id == EduCourseOffering.id,
    ).join(EduTeacher, EduTeacher.id == EduOfferingTeacher.teacher_id).join(
        MdPerson, MdPerson.party_id == EduTeacher.party_id,
    ).join(SysUser, SysUser.id == MdPerson.user_id).where(
        EduCourse.id == course_id, EduCourse.org_id == org_id,
        EduCourse.is_active.is_(True), EduCourse.deleted_at.is_(None),
        EduCourseOffering.org_id == EduCourse.org_id, EduCourseOffering.status_code == "ready",
        EduTerm.org_id == EduCourse.org_id, EduTerm.is_current.is_(True),
        EduTerm.is_active.is_(True), EduTerm.deleted_at.is_(None),
        EduOfferingTeacher.org_id == EduCourse.org_id,
        EduOfferingTeacher.teacher_role_code.in_(("lead", "assistant")),
        EduOfferingTeacher.valid_from <= today,
        or_(EduOfferingTeacher.valid_to.is_(None), EduOfferingTeacher.valid_to > today),
        EduTeacher.is_active.is_(True), EduTeacher.deleted_at.is_(None),
        MdPerson.deleted_at.is_(None), SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
        or_(SysUser.org_access_mode_code == ORG_ACCESS_ALL, SysUser.org_id == EduCourse.org_id,
            select(SysUserOrg.id).where(SysUserOrg.user_id == SysUser.id,
                SysUserOrg.org_id == EduCourse.org_id).exists()),
    ).correlate_except(EduCourse, EduCourseOffering, EduTerm, EduOfferingTeacher, EduTeacher, MdPerson, SysUser)


def member_condition(user, course_id, org_id):
    return "edu" in user.enabled_plugin_keys and member_statement(course_id, org_id).where(
        SysUser.id == user.user_id).exists()


async def has_account_binding(session, user, *, enabled_plugin_keys):
    if not {"edu", "knowledge"}.issubset(enabled_plugin_keys):
        return False
    from app.modules.knowledge.models import KbKnowledgeBase

    statement = select(KbKnowledgeBase.id).where(
        KbKnowledgeBase.owner_key == OWNER_KEY,
        KbKnowledgeBase.is_active.is_(True), KbKnowledgeBase.deleted_at.is_(None),
        member_statement(KbKnowledgeBase.owner_entity_id, KbKnowledgeBase.org_id).where(
            SysUser.id == user.id).exists(),
    ).limit(1)
    return (await session.exec(statement)).first() is not None


async def audience_rows(session, document_ids):
    from app.modules.knowledge.models import KbDocument, KbKnowledgeBase

    # 多个班级可以由同一教师授课，读取对象只显示一次。
    statement = member_statement(KbKnowledgeBase.owner_entity_id, KbKnowledgeBase.org_id).with_only_columns(
        KbDocument.id, SysUser.id, SysUser.display_name, KbKnowledgeBase.id,
    ).join(KbKnowledgeBase, KbKnowledgeBase.owner_entity_id == EduCourse.id).join(
        KbDocument, KbDocument.knowledge_base_id == KbKnowledgeBase.id,
    ).where(
        KbKnowledgeBase.owner_key == OWNER_KEY,
        KbKnowledgeBase.is_active.is_(True), KbKnowledgeBase.deleted_at.is_(None),
        KbDocument.id.in_(document_ids), KbDocument.org_id == KbKnowledgeBase.org_id,
        KbDocument.deleted_at.is_(None), KbDocument.is_base_permissions_inherited.is_(True),
    ).distinct()
    return [(document_id, user_id, None, None, base_id, "任课教师·" + name)
            for document_id, user_id, name, base_id in (await session.execute(statement)).all()]
