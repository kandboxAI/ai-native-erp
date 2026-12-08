"""班主任任职保存后补齐身份与固定角色，与任职动作共用事务。"""
from app.core.exceptions import AppException
from app.modules.masterdata.repository import repository as people
from app.modules.user_profile.person_login_service import sync_person_login_details
from .relationship_governance_repository import head_teacher_identity, mark_head_teacher


async def sync_head_teacher_identity(session, teacher_id, actor, permission):
    teacher = await head_teacher_identity(session, teacher_id, actor, permission)
    if teacher is None:
        raise AppException("班主任教师不存在或无权维护", 404)
    # 结束任职或保留既有停用教师的历史信息时，不补授权、不清除身份。
    if not teacher.is_active:
        return
    person = await people.get_person(session, teacher.party_id)
    if person is None:
        raise AppException("班主任教师的人员资料不存在，请先核对教师信息", 409)
    if person.user_id:
        # 任职维护权限只允许追加固定班主任角色，不开放任意角色或账号创建。
        await sync_person_login_details(session, user_id=person.user_id, email=...,
            role_nos=["homeroom_teacher"], actor=actor, permission=permission)
    if not teacher.is_head_teacher:
        from .repository import ENTITY_SPECS
        from .master_data_repository import audit_snapshot
        from .master_data_audit import stage_change
        spec = ENTITY_SPECS["teacher"]
        before = await audit_snapshot(session, spec, teacher.id)
        await mark_head_teacher(session, teacher, actor.user_id)
        after = await audit_snapshot(session, spec, teacher.id)
        await stage_change(session, spec, actor, before, after, "update")
