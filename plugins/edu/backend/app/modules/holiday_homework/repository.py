from datetime import timedelta
from sqlalchemy import or_, delete
from sqlalchemy.orm import defer
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, format_display_datetime
from app.framework.db.models import utc_now
from app.modules.education.models import EduClass, EduClassMember, EduStudent, EduGuardian, EduStudentGuardian, EduAcademicYear, EduTerm
from app.modules.education.scope import head_teacher_class_ids, _open
from app.modules.masterdata.models import MdPerson, MdPersonContact
from app.modules.file.service import DOCUMENT_MAX_BYTES, PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as file_service
from .models import HolidayBatch as Batch, HolidayBatchClass as BatchClass, HolidaySubmission as Submission



# 作业照片统一使用文件模块（file-attachment-design.md）；照片数按关联的附件数统计
BUSINESS_TYPE = "edu_res_holiday_homework_submission"
SCENE_PHOTO = "holiday_homework_photo"
register_file_scene(SCENE_PHOTO, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=6)
ASSIGNMENT_TYPE = "edu_res_holiday_homework_batch"
ASSIGNMENT_SCENE = "holiday_homework_attachment"
register_file_scene(ASSIGNMENT_SCENE, kinds={"image", "document"}, max_bytes=DOCUMENT_MAX_BYTES, max_count=6)

def family_condition(user):
    wards = select(EduStudentGuardian.student_party_id).join(EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id).where(
        EduGuardian.party_id == user.party_id, EduGuardian.deleted_at.is_(None),
        EduGuardian.org_id == EduStudent.org_id, EduStudentGuardian.org_id == EduStudent.org_id,
        _open(EduStudentGuardian, local_now().date())).correlate(EduStudent)
    return or_(EduStudent.party_id == user.party_id, EduStudent.party_id.in_(wards)) if user.party_id else EduStudent.id.in_([])


async def family_batches(session, user, batch_id=None):
    stmt = select(Batch).join(BatchClass, BatchClass.batch_id == Batch.id)\
        .join(EduClass, EduClass.id == BatchClass.class_id).join(EduClassMember, EduClassMember.class_id == BatchClass.class_id)\
        .join(EduStudent, EduStudent.id == EduClassMember.student_id).where(
            family_condition(user), EduStudent.deleted_at.is_(None), EduStudent.is_active,
            EduClass.deleted_at.is_(None), EduClass.is_active, EduStudent.org_id == Batch.org_id,
            EduClassMember.org_id == Batch.org_id, EduClassMember.valid_from <= Batch.end_date,
            or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > Batch.start_date))
    if batch_id is not None:
        stmt = stmt.where(Batch.id == batch_id)
    return (await session.exec(stmt.distinct().order_by(Batch.start_date.desc(), Batch.id))).all()


def class_query(user, action):
    if action == "teacher":
        return select(EduClass).where(EduClass.deleted_at.is_(None), EduClass.is_active, EduClass.id.in_(head_teacher_class_ids(user)))
    permission = f"holiday_homework:{action}"
    scope = resolve_effective_data_scope(user, permission)
    stmt = select(EduClass).where(*scoped_conditions(EduClass, user, permission,
        data_scope="related" if scope == "self" else scope), EduClass.is_active)
    if scope in ("self", "related"):
        stmt = stmt.where(EduClass.id.in_(head_teacher_class_ids(user)))
    return stmt


async def classes(session, user, action="list"):
    return (await session.exec(class_query(user, action).order_by(EduClass.class_name, EduClass.id))).all()


async def batch_classes(session, batch_id):
    return (await session.exec(select(EduClass).join(BatchClass, BatchClass.class_id == EduClass.id)
        .where(BatchClass.batch_id == batch_id, EduClass.deleted_at.is_(None))
        .order_by(EduClass.class_name, EduClass.id))).all()


async def require_batch(session, batch_id, user, action="list", mobile=False, lock=False):
    stmt = select(Batch).where(Batch.id == batch_id)
    if not mobile:
        allowed = class_query(user, action).with_only_columns(EduClass.id)
        stmt = stmt.where(Batch.id.in_(select(BatchClass.batch_id).where(BatchClass.class_id.in_(allowed))))
    row = (await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None:
        raise AppException("作业不存在或无权访问", 404)
    return row


async def batch_item(session, row, user, action="list"):
    assigned = await batch_classes(session, row.id)
    visible_ids = {c.id for c in await classes(session, user, action)}
    visible = [c for c in assigned if c.id in visible_ids]
    writable = {c.id for c in await classes(session, user, "update")} if "holiday_homework:update" in user.permissions else set()
    data = {key: getattr(row, key) for key in ("academic_year", "academic_term", "kind", "title", "deadline", "alert_days", "assignment", "version")}
    data.update(id=str(row.id), start_date=str(row.start_date), end_date=str(row.end_date),
        created_at=format_display_datetime(row.created_at), class_ids=[str(c.id) for c in visible],
        class_names=[c.class_name for c in visible], classes=[{"value": str(c.id), "label": c.class_name} for c in visible],
        can_edit=bool(assigned) and all(c.id in writable for c in assigned),
        status="draft" if local_now().date() < row.start_date else "closed" if local_now().date() > row.end_date else "active")
    return data


async def list_batches(session, user, action="list"):
    allowed = class_query(user, action).with_only_columns(EduClass.id)
    rows = (await session.exec(select(Batch).where(Batch.id.in_(select(BatchClass.batch_id).where(BatchClass.class_id.in_(allowed))))
        .order_by(Batch.start_date.desc(), Batch.created_at.desc(), Batch.id))).all()
    attachments = await file_service.items_for_business(session, ASSIGNMENT_TYPE, [row.id for row in rows])
    return [{**await batch_item(session, row, user, action), "attachments": attachments[row.id]} for row in rows]


async def options(session, user, action):
    cls = await classes(session, user, action)
    orgs = {c.org_id for c in cls}
    years = (await session.exec(select(EduAcademicYear).where(EduAcademicYear.org_id.in_(orgs), EduAcademicYear.deleted_at.is_(None))
        .order_by(EduAcademicYear.start_date.desc()))).all()
    terms = (await session.exec(select(EduTerm).where(EduTerm.org_id.in_(orgs), EduTerm.deleted_at.is_(None), EduTerm.is_active)
        .order_by(EduTerm.start_date.desc()))).all()
    year_names = {y.id: y.academic_year_no for y in years}
    current = next((t for t in terms if t.is_current), terms[0] if terms else None)
    return {"classes": [{"value": str(c.id), "label": c.class_name, "org_id": str(c.org_id)} for c in cls],
        "academicYear": list({y.academic_year_no: {"value": y.academic_year_no, "label": y.academic_year_no} for y in years}.values()),
        "academicTerm": list({(t.term_name, year_names.get(t.academic_year_id)): {"value": t.term_name, "label": t.term_name, "academic_year": year_names.get(t.academic_year_id)} for t in terms}.values()),
        "current_academic_year": year_names.get(current.academic_year_id, "") if current else "",
        "current_academic_term": current.term_name if current else "", "server_time": local_now().isoformat()}


async def save_batch(session, user, body, row=None):
    permitted = {c.id: c for c in await classes(session, user, "update" if row else "create")}
    if row and any(c.id not in permitted for c in await batch_classes(session, row.id)):
        raise AppException("无权修改该作业的全部布置班级", 403)
    if any(cid not in permitted for cid in body.class_ids):
        raise AppException("布置班级不存在或无权布置该班作业", 403)
    orgs = {permitted[cid].org_id for cid in body.class_ids}
    if len(orgs) != 1:
        raise AppException("一次作业只能布置给同一组织的班级", 422)
    org_id = next(iter(orgs))
    term = (await session.exec(select(EduTerm.id).join(EduAcademicYear, EduAcademicYear.id == EduTerm.academic_year_id)
        .where(EduTerm.org_id == org_id, EduTerm.deleted_at.is_(None), EduTerm.is_active,
            EduTerm.term_name == body.academic_term, EduAcademicYear.org_id == org_id,
            EduAcademicYear.deleted_at.is_(None), EduAcademicYear.academic_year_no == body.academic_year))).first()
    if term is None:
        raise AppException("学年与学期不匹配或不属于布置班级的组织，请重新选择", 422)
    if row and row.org_id != org_id:
        raise AppException("不能更改作业所属组织", 422)
    if row:
        # 已上传的日期和班级不能被编辑排除，避免产生孤立上传记录。
        excluded = (await session.exec(select(Submission.id).where(Submission.batch_id == row.id,
            or_(Submission.date < body.start_date, Submission.date > body.end_date, Submission.class_id.not_in(body.class_ids))))).first()
        if excluded:
            raise AppException("调整后的日期或班级会排除已有上传记录，请保留这些日期和班级", 422)
    values = body.model_dump(exclude={"class_ids", "expected_version", "attachment_ids"})
    values["title"] = body.academic_term + ("寒假" if body.kind == "winter" else "暑假")
    if row is None:
        row = Batch(org_id=org_id, created_by=user.user_id, **values)
    else:
        for key, val in values.items(): setattr(row, key, val)
        row.version += 1
        row.updated_at, row.updated_by = utc_now(), user.user_id
    session.add(row)
    await session.flush()
    # 保留仍在布置范围内的班级关联，知识文档沿用同一归档标识。
    existing = await assignment_classes(session, row.id)
    await session.exec(delete(BatchClass).where(BatchClass.batch_id == row.id, BatchClass.class_id.not_in(body.class_ids)))
    existing_ids = {link.class_id for link in existing}
    for cid in body.class_ids:
        if cid not in existing_ids:
            session.add(BatchClass(org_id=org_id, batch_id=row.id, class_id=cid))
    await session.flush()
    return row


async def assignment_classes(session, batch_id):
    return (await session.exec(select(BatchClass).where(BatchClass.batch_id == batch_id).order_by(BatchClass.class_id))).all()


async def roster(session, batch, user, action="list", class_id=None, mobile=False):
    assigned = await batch_classes(session, batch.id)
    allowed = {c.id for c in assigned if c.is_active} if mobile else {c.id for c in await classes(session, user, action)} & {c.id for c in assigned}
    if class_id and class_id not in allowed: raise AppException("班级不存在或无权查看该班作业", 404)
    if class_id: allowed = {class_id}
    stmt = select(EduStudent, MdPerson.full_name, EduClass, EduClassMember).join(MdPerson, MdPerson.party_id == EduStudent.party_id)\
        .join(EduClassMember, EduClassMember.student_id == EduStudent.id).join(EduClass, EduClass.id == EduClassMember.class_id)\
        .where(EduClass.id.in_(allowed), EduStudent.org_id == batch.org_id, EduClassMember.org_id == batch.org_id,
            EduStudent.deleted_at.is_(None), EduStudent.is_active, MdPerson.deleted_at.is_(None),
            EduClassMember.valid_from <= batch.end_date, or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > batch.start_date))
    if mobile: stmt = stmt.where(family_condition(user))
    records = (await session.exec(stmt.order_by(EduClassMember.valid_from.desc(), EduStudent.id))).all()
    result = {}
    for student, name, cls, member in records:
        key = str(student.id)
        if key not in result:
            result[key] = {"student_id": key, "student_no": student.student_no, "student_name": name, "class_id": str(cls.id), "class_name": cls.class_name,
                "party_id": student.party_id, "memberships": []}
        result[key]["memberships"].append({"class_id": str(cls.id), "start": max(batch.start_date, member.valid_from),
            "end": min(batch.end_date, member.valid_to-timedelta(days=1)) if member.valid_to else batch.end_date})
    return list(result.values())


async def submissions(session, batch_id, student_ids, full=False):
    stmt = select(Submission).where(Submission.batch_id == batch_id, Submission.student_id.in_(student_ids))
    if not full: stmt = stmt.options(defer(Submission.note))
    return (await session.exec(stmt.order_by(Submission.submitted_at.desc(), Submission.id))).all()


async def submission(session, batch_id, student_id, day):
    return (await session.exec(select(Submission).where(Submission.batch_id == batch_id, Submission.student_id == student_id, Submission.date == day))).first()


async def guardian(session, party_id, org_id):
    rows = (await session.exec(select(EduStudentGuardian, MdPerson.full_name, EduGuardian.party_id)
        .join(EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id)
        .join(MdPerson, MdPerson.party_id == EduGuardian.party_id)
        .where(EduStudentGuardian.student_party_id == party_id, EduStudentGuardian.org_id == org_id,
            EduGuardian.org_id == org_id, EduGuardian.deleted_at.is_(None), MdPerson.deleted_at.is_(None), _open(EduStudentGuardian, local_now().date()))
        .order_by(EduStudentGuardian.created_at, EduStudentGuardian.id))).all()
    if not rows: return {"guardian_name": "", "relation": "", "mobile": ""}
    relation, name, guardian_party_id = rows[0]
    phone = (await session.exec(select(MdPersonContact.contact_value).where(MdPersonContact.party_id == guardian_party_id,
        MdPersonContact.deleted_at.is_(None), MdPersonContact.contact_type_code.in_(["mobile", "phone"]))
        .order_by(MdPersonContact.is_primary.desc(), MdPersonContact.id))).first()
    return {"guardian_name": name, "relation": {"father": "父亲", "mother": "母亲", "grandfather": "祖父", "grandmother": "祖母", "other": "其他"}.get(relation.relation_code, relation.relation_code), "mobile": phone or ""}


async def persist_submission(session, batch, student, body, user, source, at):
    row = await submission(session, batch.id, body.student_id, body.date)
    if (row and row.version != body.expected_version) or (not row and body.expected_version is not None):
        raise AppException("上传记录已更新，请刷新后重试", 409)
    if row is None:
        row = Submission(org_id=batch.org_id, batch_id=batch.id, student_id=body.student_id, class_id=student["class_id"],
            date=body.date, source=source, created_by=user.user_id)
    else:
        row.version += 1
        row.updated_by = user.user_id
    row.note, row.source = body.note, source
    row.submitted_at, row.updated_at = at, at
    session.add(row)
    await session.flush()
    await file_service.replace(session, body.photo_ids, user=user, org_id=row.org_id, scene_code=SCENE_PHOTO,
        business_type_code=BUSINESS_TYPE, business_id=row.id)
    return row


async def _can_read_homework_files(session, user, submission_id) -> bool:
    """作业照片：上传人本人，或能在该批次名单中看到该学生的人（管理端、班主任、家长、学生本人）。"""
    row = await session.get(Submission, submission_id)
    if row is None:
        return False
    if row.created_by == user.user_id:
        return True
    for action, mobile in (("detail", False), ("teacher", True), ("submit", True)):
        try:
            batch = await require_batch(session, row.batch_id, user, action, mobile=mobile)
            people = await roster(session, batch, user, action, mobile=mobile)
        except AppException:
            continue
        if any(person["student_id"] == str(row.student_id) for person in people):
            return True
    return False


register_file_access(BUSINESS_TYPE, _can_read_homework_files)


async def _can_read_assignment_files(session, user, batch_id) -> bool:
    if "edu" not in user.enabled_plugin_keys:
        return False
    actions = ["teacher"]
    if "holiday_homework:list" in user.permissions:
        actions.append("list")
    for action in actions:
        try:
            await require_batch(session, batch_id, user, action)
        except AppException as error:
            if error.status_code != 404:
                raise
        else:
            return True
    return bool(await family_batches(session, user, batch_id))


register_file_access(ASSIGNMENT_TYPE, _can_read_assignment_files)
