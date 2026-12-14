"""学籍变更查询、审批回写及离校联办衔接。"""
from uuid import UUID
from sqlalchemy import func, or_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.datetime_local import local_now
from app.modules.masterdata.models import MdPerson
from .models import EduClass, EduStudent, EduRegistration, EduRegistrationChange, EduClassMember, EduGuardian, EduStudentGuardian
from .repository import open_condition, primary_mobiles
from .student_archive_models import EduStudentExit

LABELS = {"suspend": "休学", "resume": "复学", "withdraw": "退学", "transfer_out": "转学"}


async def approval_class_id(session, change):
    """定位变更学生当前唯一的行政班，重复的同班历史关系只算一个班。"""
    stmt = (
        select(EduClass.id)
        .join(EduClassMember, EduClassMember.class_id == EduClass.id)
        .join(EduRegistration, EduRegistration.student_id == EduClassMember.student_id)
        .where(
            EduRegistration.id == change.registration_id,
            EduClass.org_id == change.org_id,
            EduClassMember.org_id == change.org_id,
            EduClass.class_type_code == "administrative",
            EduClass.deleted_at.is_(None),
            open_condition(EduClassMember, local_now().date()),
        )
        .distinct()
    )
    ids = (await session.exec(stmt)).all()
    if len(ids) > 1:
        raise AppException("学生有多个有效行政班，请先核对班级成员关系", status_code=409)
    return ids[0] if ids else None


async def student(session, student_id, user, permission="registration_change:create", *, lock=True):
    statement = select(EduStudent).where(EduStudent.id == student_id, *scoped_conditions(EduStudent, user, permission))
    row = (await session.exec(statement.with_for_update() if lock else statement)).first()
    if row is None:
        raise AppException("学生不存在或无权操作", status_code=404)
    return row


async def guardian_options(session, stu):
    """已校验学生范围后，只读取该学生当前有效关系的监护人姓名与主手机号。"""
    rows = (await session.exec(
        select(EduGuardian, EduStudentGuardian, MdPerson.full_name)
        .join(EduStudentGuardian, EduStudentGuardian.guardian_id == EduGuardian.id)
        .join(MdPerson, MdPerson.party_id == EduGuardian.party_id)
        .where(
            EduStudentGuardian.student_party_id == stu.party_id,
            EduStudentGuardian.org_id == stu.org_id,
            EduGuardian.org_id == stu.org_id,
            open_condition(EduStudentGuardian, local_now().date()),
            EduGuardian.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
        )
        .order_by(MdPerson.full_name, EduStudentGuardian.id)
    )).all()
    mobiles = await primary_mobiles(session, {guardian.party_id for guardian, _, _ in rows})
    return [{"id": str(guardian.id), "full_name": name,
             "mobile": mobiles.get(guardian.party_id) or "", "relation_code": relation.relation_code}
            for guardian, relation, name in rows]


async def active_registration(session, stu):
    rows = (await session.exec(select(EduRegistration).where(EduRegistration.student_id == stu.id, EduRegistration.org_id == stu.org_id, EduRegistration.deleted_at.is_(None), EduRegistration.valid_from <= local_now().date(), EduRegistration.valid_to.is_(None)).with_for_update())).all()
    if len(rows) != 1:
        raise AppException("学生必须有且只有一条当前有效学籍", status_code=409)
    return rows[0]


async def validate_target(session, stu, reg, payload, exclude_id=None):
    if not stu.is_active or stu.status_code in {"left", "graduated"}:
        raise AppException("已离校学生不能发起学籍变更", status_code=409)
    if payload.effective_date < reg.valid_from:
        raise AppException("生效日期不能早于学籍开始日期", status_code=400)
    if payload.change_type_code == "resume" and reg.status_code != "suspended":
        raise AppException("只有休学学籍可以申请复学", status_code=409)
    if payload.change_type_code == "suspend":
        if reg.status_code != "enrolled":
            raise AppException("只有在籍学籍可以申请休学", status_code=409)
        if payload.end_date is None or payload.end_date <= payload.effective_date:
            raise AppException("休学结束日期必须晚于生效日期", status_code=400)
    if payload.change_type_code in {"withdraw", "transfer_out"} and reg.status_code not in {"enrolled", "suspended"}:
        raise AppException("仅在籍或休学学籍可以申请退学或转学", status_code=409)
    stmt = select(EduRegistrationChange.id).where(EduRegistrationChange.registration_id == reg.id, or_(EduRegistrationChange.status_code.in_(["draft", "submitted"]), (EduRegistrationChange.status_code == "approved") & (EduRegistrationChange.flex_form["execution_status"].as_string() == "pending")), EduRegistrationChange.wf_instance_id.is_not(None))
    if exclude_id:
        stmt = stmt.where(EduRegistrationChange.id != exclude_id)
    if (await session.exec(stmt)).first():
        raise AppException("该学生已有待审批的学籍变更", status_code=409)
    if (await session.exec(select(EduStudentExit.id).where(EduStudentExit.student_id == stu.id, EduStudentExit.deleted_at.is_(None), EduStudentExit.status == "pending"))).first():
        raise AppException("该学生正在办理离校，请先完成或撤销离校申请", status_code=409)


async def get(session, application_id, user=None, permission="registration_change:detail", lock=False):
    stmt = select(EduRegistrationChange).join(EduRegistration, EduRegistration.id == EduRegistrationChange.registration_id).join(EduStudent, EduStudent.id == EduRegistration.student_id).where(EduRegistrationChange.id == application_id, EduRegistrationChange.org_id == EduStudent.org_id, EduRegistration.org_id == EduStudent.org_id, EduRegistration.deleted_at.is_(None))
    if user:
        stmt = stmt.where(*scoped_conditions(EduStudent, user, permission))
    return (await session.exec(stmt.with_for_update(of=EduRegistrationChange) if lock else stmt)).first()


async def item(session, row, user=None):
    reg = await session.get(EduRegistration, row.registration_id)
    stu = await session.get(EduStudent, reg.student_id)
    person = await session.get(MdPerson, stu.party_id)
    return {**row.model_dump(mode="json"), **row.flex_form, "student_id": str(stu.id), "student_name": person.full_name if person else "", "student_no": stu.student_no, "change_type": LABELS.get(row.change_type_code, row.change_type_code), "is_applicant": bool(user and row.created_by == user.user_id)}


async def list_rows(session, user, page, page_size, keyword, status_code, change_type_code):
    stmt = select(EduRegistrationChange).join(EduRegistration, EduRegistration.id == EduRegistrationChange.registration_id).join(EduStudent, EduStudent.id == EduRegistration.student_id).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(*scoped_conditions(EduStudent, user, "registration_change:list"), EduRegistration.deleted_at.is_(None), EduRegistrationChange.org_id == EduStudent.org_id, EduRegistration.org_id == EduStudent.org_id, EduRegistrationChange.flex_form["application"].as_boolean().is_(True))
    if keyword:
        stmt = stmt.where(or_(MdPerson.full_name.ilike(f"%{keyword}%"), EduStudent.student_no.ilike(f"%{keyword}%")))
    if status_code:
        stmt = stmt.where(EduRegistrationChange.status_code == status_code)
    if change_type_code:
        stmt = stmt.where(EduRegistrationChange.change_type_code == change_type_code)
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (await session.exec(stmt.order_by(EduRegistrationChange.created_at.desc()).offset((page-1)*page_size).limit(page_size))).all()
    return {"items": [await item(session, row, user) for row in rows], "total": total, "page": page, "page_size": page_size}


async def add(session, row):
    session.add(row)
    await session.flush()
    return row


async def hook(session, ctx, event):
    identity = await get(session, ctx.business_id)
    if identity is None or not identity.flex_form.get("application") or identity.org_id != ctx.org_id:
        raise AppException("学籍变更不存在或组织不匹配", status_code=404)
    reg = await session.get(EduRegistration, identity.registration_id)
    stu = (await session.exec(select(EduStudent).where(EduStudent.id == reg.student_id).with_for_update())).one()
    row = await get(session, ctx.business_id, lock=True)
    actor = ctx.current_user.user_id if ctx.current_user else None
    if event == "started":
        if actor != row.created_by or row.status_code not in {"draft", "rejected"}:
            raise AppException("只有申请人可以提交草稿或已驳回的学籍变更", status_code=409)
        from .status_schemas import StatusApplicationCreate
        payload = StatusApplicationCreate(student_id=stu.id, change_type_code=row.change_type_code, effective_date=row.effective_date, reason=row.reason, **{k: row.flex_form.get(k) for k in ("end_date", "guardian_name", "guardian_mobile", "transfer_school")})
        await student(session, stu.id, ctx.current_user)
        await validate_target(session, stu, await active_registration(session, stu), payload, row.id)
        row.wf_instance_id = ctx.instance_id
    elif row.wf_instance_id != ctx.instance_id or row.status_code != "submitted":
        raise AppException("审批实例与申请不匹配", status_code=409)
    if event == "completed":
        if not stu.is_active or reg.valid_to is not None or reg.deleted_at is not None:
            raise AppException("学籍已失效，不能执行异动", status_code=409)
        if row.change_type_code in {"suspend", "resume"}:
            expected = "suspended" if row.change_type_code == "resume" else "enrolled"
            if reg.status_code != expected:
                raise AppException("学籍状态已变化，不能批准此申请", status_code=409)
            # 未来生效的批准单由业务页在到期后办理，避免提前改变学籍。
            if row.effective_date <= local_now().date():
                await execute(session, row, reg, stu, actor, ctx.current_user)
    row.status_code = {"started": "submitted", "task_completed": "submitted", "completed": "approved", "rejected": "rejected", "cancelled": "cancelled"}[event]
    row.updated_at, row.updated_by = utc_now(), actor
    session.add(row)
    return row


async def execute(session, row, reg, stu, actor, current_user=None):
    if row.registration_id != reg.id:
        raise AppException("申请对应学籍已变化", status_code=409)
    if row.change_type_code not in {"suspend", "resume"}:
        raise AppException("仅休学、复学申请可在此办理生效", status_code=409)
    if row.flex_form.get("execution_status") == "completed":
        raise AppException("此申请已经办理", status_code=409)
    if row.effective_date > local_now().date():
        raise AppException("尚未到达生效日期", status_code=409)
    expected = "suspended" if row.change_type_code == "resume" else "enrolled"
    if reg.status_code != expected or reg.valid_to is not None or not stu.is_active:
        raise AppException("当前学籍状态已变化，不能执行此申请", status_code=409)
    # 休学：状态挂起 + 停登录 + 有在住则自动退宿（不走离校单）。复学：恢复在籍与登录；班级关系保留，宿舍另行办理。
    if row.change_type_code == "suspend" and current_user is not None:
        from .dormitory_service import dormitory_service
        await dormitory_service.checkout_on_suspend(session, stu.id, stu.org_id, current_user)
    elif row.change_type_code == "resume":
        await _ensure_resume_class(session, stu)
    reg.status_code = "enrolled" if row.change_type_code == "resume" else "suspended"
    reg.updated_at, reg.updated_by = utc_now(), actor
    session.add(reg)
    stu.status_code = reg.status_code
    stu.updated_at, stu.updated_by = reg.updated_at, actor
    session.add(stu)
    row.flex_form = {**row.flex_form, "execution_status": "completed", "executed_at": utc_now().isoformat()}
    row.updated_at, row.updated_by = utc_now(), actor
    session.add(row)
    if current_user is not None:
        from .student_account import set_student_account_active
        await set_student_account_active(session, stu.party_id, row.change_type_code == "resume", current_user)


async def _ensure_resume_class(session, stu):
    """复学要求仍有当前有效行政班；班级在休学期间不断开，若已失效则拒绝办理。"""
    day = local_now().date()
    class_ids = (
        await session.exec(
            select(EduClass.id)
            .join(EduClassMember, EduClassMember.class_id == EduClass.id)
            .where(
                EduClassMember.student_id == stu.id,
                EduClassMember.org_id == stu.org_id,
                EduClass.org_id == stu.org_id,
                EduClass.class_type_code == "administrative",
                EduClass.deleted_at.is_(None),
                EduClass.is_active.is_(True),
                open_condition(EduClassMember, day),
            )
            .distinct()
        )
    ).all()
    if not class_ids:
        raise AppException("复学失败：学生没有当前有效行政班，请先维护班级成员后再办理", status_code=409)
    if len(class_ids) > 1:
        raise AppException("复学失败：学生有多个有效行政班，请先核对班级成员关系", status_code=409)


async def update(session, row, payload, actor):
    row.change_type_code, row.effective_date, row.reason = payload.change_type_code, payload.effective_date, payload.reason
    extra = payload.model_dump(mode="json", exclude={"student_id", "change_type_code", "effective_date", "reason", "starter_choices"})
    row.flex_form = {**row.flex_form, **extra}
    row.updated_at, row.updated_by = utc_now(), actor
    session.add(row)
