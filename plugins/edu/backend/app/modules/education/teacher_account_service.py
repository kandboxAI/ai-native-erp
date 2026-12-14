"""教师账号联动编排，所有身份和账号写入复用L1公开服务。"""
from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.modules.masterdata.repository import repository as people
from app.modules.user_profile.person_login_service import ensure_person_login, sync_person_login_details

MANAGE = "education:teacher-account:manage"


async def prepare_account(session, *, existing, existing_data, values, actor):
    mode = values.pop("account_link_mode", "auto")
    mobile = values.pop("login_mobile", None)
    current = existing_data.get("user_id")
    is_head_teacher = bool(values.get("is_head_teacher", False))
    if existing is not None and is_head_teacher != bool(existing_data.get("is_head_teacher")) and MANAGE not in actor.permissions:
        raise AppException("修改班主任身份需要教师账号开通与关联权限", 403)
    if mode == "auto" and values.get("user_id") and not current and not mobile:
        mode = "existing"  # 兼容原来显式提交 user_id 的手动关联接口。
    selected = values.get("user_id") if mode == "existing" else None
    if mode == "auto" and current:
        if values.get("user_id") and str(values["user_id"]) != str(current):
            raise AppException("自动联动不会更换已关联账号，请选择关联已有账号并核对", 409)
        values.pop("user_id", None)
        await sync_person_login_details(session, user_id=current, email=values.get("email", ...),
            role_nos=["homeroom_teacher"] if is_head_teacher else [], actor=actor, permission=MANAGE)
        return {"status": "exists"}
    if MANAGE not in actor.permissions:
        raise AppException("开通或关联教师账号需要“教师账号开通与关联”权限，请联系管理员授权", 403)
    org_id = resolve_write_org_id(actor, values["org_id"], MANAGE)
    if mode == "existing" and not selected:
        raise AppException("请选择要关联的现有账号", 422)
    if current and (not selected or str(selected) != str(current)):
        raise AppException("该教师已关联账号，普通保存不能更换；请先核对原账号关联", 409)
    person = await people.get_person(session, existing.party_id) if existing is not None else None
    from .repository import repository, TEACHER_EMPLOYEE_TYPES
    if existing is None and values.get("teacher_type_code") in TEACHER_EMPLOYEE_TYPES:
        from app.modules.hr.models import LEFT_STATUSES
        from app.modules.hr.service import employee_identity_by_no
        employee = await employee_identity_by_no(session, org_id=org_id, employee_no=values["teacher_no"])
        if employee is not None:
            person = await people.get_person(session, employee.party_id)
            if person is None or person.full_name.strip() != values["full_name"].strip():
                raise AppException("该教师工号已关联其他人事档案，请核对教师工号和姓名", 409)
            if employee.employment_status_code in LEFT_STATUSES:
                raise AppException("该工号对应员工已离职或退休，请先办理重新入职再关联教师", 409)
    user, result = await ensure_person_login(session, person=person, mobile=mobile,
        selected_user_id=selected, full_name=values.get("full_name") or existing_data.get("full_name"),
        org_id=org_id, actor=actor, permission=MANAGE,
        role_nos=["teacher", "homeroom_teacher"] if is_head_teacher else ["teacher"])
    if await repository.teacher_account_used(session, user.id, existing.id if existing is not None else None):
        raise AppException("该账号已有教师档案，请使用原教师工号更新，不要重复新增", 409)
    values["user_id"] = user.id
    await sync_person_login_details(session, user_id=user.id, email=values.get("email", ...),
        role_nos=[], actor=actor, permission=MANAGE)
    return result
