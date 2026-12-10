"""学生基础档案组合查询与原子保存。SQL 仅在仓储中执行。"""
from datetime import date
from uuid import UUID
from sqlalchemy import func
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPersonContact
from .models import EduStudent, EduStudentGuardian, EduGuardian
from .student_models import EduStudentInsurance, EduStudentPhysicalExam


async def has_current_class(session, student, class_id, today):
    """基础档案表单原样回传班级时保持关系不动，不以元数据保存修复历史冲突。"""
    if class_id is None:
        return False
    from .models import EduClassMember
    from .scope import _open
    statement = select(EduClassMember.id).where(
        EduClassMember.student_id == student.id, EduClassMember.org_id == student.org_id,
        EduClassMember.class_id == class_id, _open(EduClassMember, today),
    ).limit(1)
    return (await session.exec(statement)).first() is not None


async def sync_student_foundation(session, student, payload, user):
    from .repository import set_mobile
    if "mobile" in payload:
        await set_mobile(session, student.party_id, payload["mobile"], user.user_id)
    if "address" in payload:
        old = (await session.exec(select(MdPersonContact).where(
            MdPersonContact.party_id == student.party_id, MdPersonContact.contact_type_code == "address",
            MdPersonContact.is_primary.is_(True), MdPersonContact.deleted_at.is_(None),
        ))).first()
        if old:
            old.deleted_at, old.deleted_by = utc_now(), user.user_id
            session.add(old)
        if payload["address"]:
            session.add(MdPersonContact(party_id=student.party_id, contact_type_code="address", contact_value=payload["address"], is_primary=True, created_by=user.user_id, updated_by=user.user_id))
    keys = {"insurance_student", "insurance_family", "insurance_campus", "insurance_remark"}
    if keys.intersection(payload):
        year = payload.get("insurance_year") or date.today().year
        record = (await session.exec(select(EduStudentInsurance).where(
            EduStudentInsurance.student_id == student.id, EduStudentInsurance.insurance_year == year,
            EduStudentInsurance.deleted_at.is_(None),
        ).with_for_update())).first()
        if record is None:
            record = EduStudentInsurance(org_id=student.org_id, student_id=student.id, insurance_year=year, created_by=user.user_id)
        for key in keys.intersection(payload):
            setattr(record, key, payload[key])
        record.updated_at, record.updated_by = utc_now(), user.user_id
        session.add(record)
    await session.flush()

async def enrich_student_foundation(session, rows):
    from .repository import primary_mobiles
    ids = {UUID(str(row["id"])) for row in rows}
    parties = {UUID(str(row["party_id"])) for row in rows}
    if not ids:
        return
    mobiles = await primary_mobiles(session, parties)
    addresses = {}
    for item in (await session.exec(select(MdPersonContact).where(MdPersonContact.party_id.in_(parties), MdPersonContact.contact_type_code == "address", MdPersonContact.is_primary.is_(True), MdPersonContact.deleted_at.is_(None)))).all():
        addresses[item.party_id] = item.contact_value
    insurance = {item.student_id: item for item in (await session.exec(select(EduStudentInsurance).where(EduStudentInsurance.student_id.in_(ids), EduStudentInsurance.insurance_year == date.today().year, EduStudentInsurance.deleted_at.is_(None)))).all()}
    dates = dict((await session.exec(select(EduStudentPhysicalExam.student_id, func.max(EduStudentPhysicalExam.exam_date)).where(EduStudentPhysicalExam.student_id.in_(ids), EduStudentPhysicalExam.deleted_at.is_(None)).group_by(EduStudentPhysicalExam.student_id))).all())
    from .dormitory_models import EduDormAssignment
    boarding = set((await session.exec(select(EduDormAssignment.student_id).where(
        EduDormAssignment.student_id.in_(ids), EduDormAssignment.checkout_at.is_(None),
    ))).all())
    for row in rows:
        row["mobile"] = mobiles.get(UUID(str(row["party_id"])))
        row["address"] = addresses.get(UUID(str(row["party_id"])))
        row["latest_exam_date"] = dates.get(UUID(str(row["id"])))
        row["insurance_year"] = date.today().year
        record = insurance.get(UUID(str(row["id"])))
        for key in ("insurance_student", "insurance_family", "insurance_campus", "insurance_remark"):
            row[key] = getattr(record, key) if record else (None if key.endswith("remark") else False)
        row["residence_type"] = "寄宿" if UUID(str(row["id"])) in boarding else "走读"

async def profile(session, student_id, user):
    # 档案入口与学生列表使用同一查询授权，不能在内部切到未配置的 student:detail 范围。
    student = (await session.exec(select(EduStudent).where(
        EduStudent.id == UUID(str(student_id)), *scoped_conditions(EduStudent, user, "student:list")
    ))).one_or_none()
    if student is None:
        raise AppException("学生不存在或无权访问", status_code=404)
    return await profile_for_student(session, student, user, include_policies=True)


async def profile_for_student(session, student, user, *, include_policies=False):
    """读取已通过调用方范围校验的学生档案。"""
    from .repository import ENTITY_SPECS, open_condition
    spec = ENTITY_SPECS["student"]
    student_data = (await spec.repository.enrich(session, [student.model_dump(mode="json")]))[0]
    statement = select(EduStudentGuardian, EduGuardian).join(EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id).where(
        EduStudentGuardian.student_party_id == student.party_id, EduStudentGuardian.org_id == student.org_id,
        EduGuardian.deleted_at.is_(None),
        open_condition(EduStudentGuardian),
    )
    links = (await session.exec(statement)).all()
    guardian_spec = ENTITY_SPECS["guardian"]
    guardians = await guardian_spec.repository.enrich(session, [g.model_dump(mode="json") for _, g in links])
    guardian_data = [{**g, "guardian_id": str(link.guardian_id), "id": str(link.id), "relation_code": link.relation_code, "valid_from": link.valid_from} for (link, _), g in zip(links, guardians)]
    exams = (await session.exec(select(EduStudentPhysicalExam).where(EduStudentPhysicalExam.student_id == student.id, EduStudentPhysicalExam.org_id == student.org_id, EduStudentPhysicalExam.deleted_at.is_(None)).order_by(EduStudentPhysicalExam.exam_date.desc(), EduStudentPhysicalExam.created_at.desc()))).all()
    insurance_records = (await session.exec(select(EduStudentInsurance).where(
        EduStudentInsurance.student_id == student.id, EduStudentInsurance.org_id == student.org_id,
        EduStudentInsurance.deleted_at.is_(None),
    ).order_by(EduStudentInsurance.insurance_year.desc()))).all()
    from .student_archive_repository import archive_profile
    archive = await archive_profile(session, student, user)
    if archive.get("exit") and archive["exit"]["status"] == "completed":
        for key in ("date_of_leaving", "leaving_type", "destination", "leaving_certificate_number", "reason_for_leaving"):
            student_data[key] = archive["exit"][key]
    policies = {}
    waivers = []
    if include_policies:
        from .insurance_policy_repository import insurance_waivers, student_policies

        if insurance_records:
            policies = await student_policies(session, [record.id for record in insurance_records], student.org_id)
        waivers = [
            {"id": row.id, "insurance_year": row.insurance_year, "insurance_type_code": row.insurance_type_code,
             "guardian_name": row.guardian_name_snapshot, "confirmed_at": format_display_datetime(row.confirmed_at),
             "statement": row.statement_snapshot}
            for row in await insurance_waivers(session, [student])
        ]
    return {"student": student_data, "guardians": guardian_data, "physicalExams": await ENTITY_SPECS["physicalExam"].repository.enrich(session, [e.model_dump(mode="json") for e in exams]), "insuranceRecords": [
        {**record.model_dump(mode="json"), **({"policies": policies.get(record.id, [])} if include_policies else {})}
        for record in insurance_records
    ], **({"insuranceWaivers": waivers} if include_policies else {}), **archive, "pendingSections": ["warningTickets"]}

async def require_student_reference(session, spec, payload, user, action):
    """子记录的目标学生也必须在本次写入权限范围内，不能借外键绕过数据范围。"""
    table = EduStudent
    permission = f"{spec.permission_prefix}:{action}"
    stmt = select(table).where(*scoped_conditions(table, user, permission))
    if payload.get("student_id"):
        stmt = stmt.where(table.id == payload["student_id"])
    elif payload.get("student_party_id"):
        stmt = stmt.where(table.party_id == payload["student_party_id"])
    else:
        return
    student = (await session.exec(stmt.with_for_update())).first()
    if student is None:
        raise AppException("学生不存在或无权维护", status_code=403)
    # 监护关系、体检等子记录跟随学生所在校区，不使用账号主组织。
    payload["org_id"] = student.org_id
    if spec.key == "studentGuardian":
        from .repository import open_condition
        from app.auth.scope_filters import resolve_effective_data_scope
        from .scope import _party_id
        from sqlalchemy import or_
        if resolve_effective_data_scope(user, permission) == "related":
            guardian = (await session.exec(select(EduGuardian).where(
                EduGuardian.id == payload["guardian_id"], EduGuardian.deleted_at.is_(None),
                or_(EduGuardian.created_by == user.user_id, EduGuardian.party_id == _party_id(user),
                    EduGuardian.id.in_(select(EduStudentGuardian.guardian_id).where(
                        open_condition(EduStudentGuardian),
                        EduStudentGuardian.student_party_id.in_(select(EduStudent.party_id).where(*scoped_conditions(EduStudent, user, permission))),
                    )),
                ),
            ))).first()
            if guardian is None:
                raise AppException("监护人不存在或无权关联", status_code=403)
        duplicate = (await session.exec(select(EduStudentGuardian).where(
            EduStudentGuardian.student_party_id == student.party_id,
            EduStudentGuardian.guardian_id == payload["guardian_id"],
            open_condition(EduStudentGuardian),
        ))).first()
        if duplicate and (not payload.get("id") or str(duplicate.id) != str(payload["id"])):
            raise AppException("该监护人已关联此学生", status_code=409)
    return student



async def require_student_class(session, payload, user, action):
    from app.auth.scope_filters import ensure_org_access, scoped_conditions, resolve_effective_data_scope
    from .models import EduClass
    permission = f"student:{action}"
    if not payload.get("class_id"):
        if action in {"create", "import"} and resolve_effective_data_scope(user, permission) == "related":
            raise AppException("当前数据范围下新增学生必须选择关联班级", status_code=403)
        return
    klass = (await session.exec(select(EduClass).where(EduClass.id == payload["class_id"], *scoped_conditions(EduClass, user, permission)))).first()
    if klass is None:
        raise AppException("班级不存在或无权维护该班级学生", status_code=403)
    # 学生归属跟所选班级的学校/校区。管理员主组织不一定是班级所在校区。
    payload["org_id"] = ensure_org_access(user, klass.org_id, permission)
