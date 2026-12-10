"""班级知识动态资格：仅当前有效班主任；查询限同租户、库与班级同组织。"""
from sqlalchemy import or_
from sqlmodel import select

from app.framework.datetime_local import local_now
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser
from .models import EduClass, EduClassHeadTeacher, EduTeacher


def member_statement(entity_id, org_id):
    today = local_now().date()
    return select(SysUser.id).select_from(EduClass).join(
        EduClassHeadTeacher, EduClassHeadTeacher.class_id == EduClass.id,
    ).join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id).join(
        MdPerson, MdPerson.party_id == EduTeacher.party_id,
    ).join(SysUser, SysUser.id == MdPerson.user_id).where(
        EduClass.id == entity_id, EduClass.org_id == org_id,
        EduClass.is_active.is_(True), EduClass.deleted_at.is_(None),
        EduClassHeadTeacher.org_id == EduClass.org_id,
        EduClassHeadTeacher.valid_from <= today,
        or_(EduClassHeadTeacher.valid_to.is_(None), EduClassHeadTeacher.valid_to > today),
        EduTeacher.is_active.is_(True), EduTeacher.deleted_at.is_(None),
        MdPerson.deleted_at.is_(None), SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
    )


def member_condition(user, entity_id, org_id):
    if "edu" not in user.enabled_plugin_keys:
        from sqlalchemy import false
        return false()
    return member_statement(entity_id, org_id).where(SysUser.id == user.user_id).correlate_except(
        EduClass, EduClassHeadTeacher, EduTeacher, MdPerson, SysUser).exists()


async def has_account_binding(session, user, *, enabled_plugin_keys):
    if not {"edu", "knowledge"}.issubset(enabled_plugin_keys):
        return False
    from app.modules.knowledge.models import KbKnowledgeBase
    return (await session.exec(select(KbKnowledgeBase.id).where(
        KbKnowledgeBase.owner_key == "education.class", KbKnowledgeBase.org_id == user.org_id,
        KbKnowledgeBase.is_active.is_(True), KbKnowledgeBase.deleted_at.is_(None),
        member_statement(KbKnowledgeBase.owner_entity_id, KbKnowledgeBase.org_id).where(
            SysUser.id == user.id).correlate_except(
                EduClass, EduClassHeadTeacher, EduTeacher, MdPerson, SysUser).exists(),
    ).limit(1))).first() is not None


async def audience_rows(session, document_ids):
    from app.modules.knowledge.models import KbDocument, KbKnowledgeBase
    # 与读取条件共用有效成员查询，保证班主任可直接提交，且读取对象摘要一致。
    statement = member_statement(KbKnowledgeBase.owner_entity_id, KbKnowledgeBase.org_id).with_only_columns(
        KbDocument.id, SysUser.id, SysUser.display_name, KbKnowledgeBase.id,
    ).join(KbKnowledgeBase, KbKnowledgeBase.owner_entity_id == EduClass.id).join(
        KbDocument, KbDocument.knowledge_base_id == KbKnowledgeBase.id,
    ).where(KbKnowledgeBase.owner_key == "education.class",
        KbKnowledgeBase.is_active.is_(True), KbKnowledgeBase.deleted_at.is_(None),
        KbDocument.id.in_(document_ids), KbDocument.org_id == KbKnowledgeBase.org_id,
        KbDocument.deleted_at.is_(None), KbDocument.is_base_permissions_inherited.is_(True))
    return [(document_id, user_id, None, None, base_id, "班主任·" + name)
        for document_id, user_id, name, base_id in (await session.execute(statement)).all()]
