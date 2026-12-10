"""招生已授权的入学动作：建立监护人与登录，同学生建档共用事务。"""
from app.core.exceptions import AppException
from app.auth.scope_filters import ensure_org_access
from app.modules.user_profile.person_login_service import ensure_person_login
from app.modules.user_profile.provisioning import guardian_login_mobile
from app.modules.masterdata.service import update_person_contact
from . import enrollment_guardian_repository as repository


async def validate_guardian(session, *, name, mobile, student_party_id, org_id):
    if not name and not mobile:
        return None
    if not name or not mobile:
        raise AppException("家长姓名和家长手机号请一并填写", 422)
    mobile = guardian_login_mobile(mobile)
    people = await repository.persons_by_mobile(session, mobile)
    if len(people) > 1 or any(person.full_name.strip() != name.strip() for person in people):
        raise AppException("家长手机号对应人员姓名不一致或存在重复资料，请先核对", 409)
    person = people[0] if people else None
    if person is not None:
        if person.party_id == student_party_id:
            raise AppException("家长手机号不能使用学生本人的账号", 409)
        guardian = await repository.guardian_by_party(session, person.party_id)
        if guardian is not None and guardian.org_id != org_id:
            raise AppException("家长监护人身份属于其他组织，请先核对", 409)
    return person


async def enroll_guardian(session, *, student, name, mobile, day, actor, permission):
    if not name and not mobile:
        return None
    if permission not in actor.permissions:
        raise AppException("没有办理入学的权限", 403)
    ensure_org_access(actor, student.org_id, permission)
    person = await validate_guardian(session, name=name, mobile=mobile,
        student_party_id=student.party_id, org_id=student.org_id)
    try:
        user, _ = await ensure_person_login(session, person=person, mobile=mobile,
            selected_user_id=None, full_name=name, org_id=student.org_id, actor=actor,
            permission=permission, role_nos=["parent"])
    except AppException as exc:
        raise AppException(exc.message.replace("教师", "家长"), exc.status_code) from None
    if not await repository.account_can_access_org(session, user.id, student.org_id):
        raise AppException("家长账号尚不能访问学生所属组织，请先核对账号组织范围", 409)
    person = await repository.person_by_user(session, user.id)
    if person.party_id == student.party_id:
        raise AppException("家长手机号不能使用学生本人的账号", 409)
    await update_person_contact(session, party_id=person.party_id,
        changes={"mobile": guardian_login_mobile(mobile)}, actor_id=actor.user_id)
    return await repository.ensure_guardian_and_link(session, person=person, student=student,
        day=day, actor_id=actor.user_id)
