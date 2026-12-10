"""批量入学：招生登记结清核验，同事务建档、编班、可选入住、账号与录取回写。"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, time
from hashlib import sha256
import json

from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE
from app.framework.db.ids import uuid7
from app.framework.db.models import utc_now
from app.modules.education.dormitory_repository import enrollment_bed, enroll_check_in
from app.modules.education.enrollment_support import create_student_from_party, enrollment_class_options
from app.modules.education.models import EduStudent
from app.modules.education.relationship_governance_repository import lock_relationships
from app.modules.masterdata.models import MdPerson

from .enrollment_schemas import BatchEnrollmentBody, BatchEnrollmentConfirm, BatchEnrollmentResult, EnrollmentItemResult
from .models import AdmApplication, AdmLead, AdmOffer
from .ledger_payment_service import payment_statuses
from app.modules.education.enrollment_guardian_service import enroll_guardian, validate_guardian

PERMISSION = "admission_enrollment:create"
BOARDING = "boarding"
APPLICATION_ENROLLED_STATUS = "approved"
OFFER_ENROLLED = "enrolled"
LEAD_ENROLLED = "enrolled"


async def _choose_class(session, options, planned_counts, reserved_beds, row, person, *, lock):
    ranked = sorted(options, key=lambda item: item[1] + planned_counts[item[0].id])
    if row.residence_type_code != BOARDING:
        return ranked[0][0], None, None
    if person.gender_code not in {"male", "female"}:
        raise AppException("寄宿入学要求学生已设置性别，才能按班级自动分床", 409)
    for klass, _ in ranked:
        try:
            bed, room = await enrollment_bed(
                session, class_id=klass.id, gender_code=person.gender_code, org_id=row.org_id,
                reserved=reserved_beds, lock=lock,
            )
        except AppException as exc:
            if exc.status_code != 409 or len(ranked) == 1:
                raise
        else:
            return klass, bed, room
    raise AppException("匹配的班级均无适合该学生的空床，请核对班级宿舍绑定和床位", 409)


async def _plan_enrollment(session, body, user, *, lock=False):
    ids = list(dict.fromkeys(body.application_ids))
    query = select(AdmApplication).where(
        AdmApplication.id.in_(ids), *scoped_conditions(AdmApplication, user, PERMISSION)
    ).order_by(AdmApplication.id)
    apps = (await session.exec(query.with_for_update() if lock else query)).all()
    if len(apps) != len(ids):
        raise AppException("报名记录不存在或无权办理入学", status_code=404)
    payments = await payment_statuses(session, apps, lock=lock)

    results = []
    assignments = []
    reserved_beds = set()
    planned_students = set()
    class_options = {}
    planned_counts = Counter()
    guardian_names = {}
    for row in sorted(apps, key=lambda app: app.residence_type_code != BOARDING):
        person = await session.get(MdPerson, row.party_id) if row.party_id else None
        item = {"application_id": str(row.id), "name": person.full_name if person else "申请人",
                "guardian_name": row.guardian_name, "guardian_mobile": row.guardian_mobile,
                "class_name": None, "room_name": None, "bed_no": None,
                "is_boarding": row.residence_type_code == BOARDING, "problem": None}
        results.append(item)
        try:
            if row.status_code == "cancelled":
                raise AppException("申请已取消", 409)
            if row.status_code == "interested" and not payments[row.id]["confirmed"]:
                raise AppException(payments[row.id]["problem"] if payments[row.id]["registered"] else "申请仍为有意向，请先编辑进度并补齐身份证号", 409)
            if row.guardian_mobile:
                if row.guardian_mobile in guardian_names and guardian_names[row.guardian_mobile] != row.guardian_name:
                    raise AppException("本批次同一家长手机号对应不同姓名，请先核对", 409)
                guardian_names[row.guardian_mobile] = row.guardian_name
            await validate_guardian(session, name=row.guardian_name, mobile=row.guardian_mobile,
                student_party_id=row.party_id, org_id=row.org_id)
            if not payments[row.id]["confirmed"]:
                raise AppException(payments[row.id]["problem"], 409)
            if person is None or person.deleted_at is not None:
                raise AppException("缺少有效人员档案", 409)
            if row.cohort is None:
                raise AppException("未填写届（入学年份）", 409)

            offer_query = select(AdmOffer).where(AdmOffer.application_id == row.id, AdmOffer.org_id == row.org_id)
            offers = (await session.exec(offer_query.with_for_update() if lock else offer_query)).all()
            if any(offer.student_id is not None for offer in offers):
                raise AppException("已办理报到，不能重复入学", 409)
            if len(offers) > 1:
                raise AppException("存在多条录取记录，请先核对", 409)

            identity = (row.org_id, row.party_id)
            existing = (await session.exec(select(EduStudent.id).where(
                EduStudent.org_id == row.org_id, EduStudent.party_id == row.party_id,
                EduStudent.deleted_at.is_(None),
            ))).first()
            if existing is not None or identity in planned_students:
                raise AppException("人员已在本校建档或在本批次重复，不能重复入学", 409)

            class_key = (row.org_id, row.major_id, row.cohort)
            if class_key not in class_options:
                class_options[class_key] = await enrollment_class_options(
                    session, org_id=row.org_id, major_id=row.major_id, cohort=row.cohort,
                )
            klass, bed, room = await _choose_class(
                session, class_options[class_key], planned_counts, reserved_beds, row, person, lock=lock,
            )
            planned_counts[klass.id] += 1
            item["class_name"] = klass.class_name
            if bed is not None:
                reserved_beds.add(bed.id)
                item.update(room_name=f"{room.building} {room.room_no}".strip(), bed_no=bed.bed_no)
            planned_students.add(identity)
            assignments.append((row, offers[0] if offers else None, klass.id, bed.id if bed else None))
        except AppException as exc:
            item["problem"] = exc.message

    return results, assignments


def _preview_key(body, assignments):
    # 摘要包含确认日期和全部会影响入学分配的业务标识。
    values = [body.enrollment_date, [
        (row.id, row.org_id, row.party_id, row.term_id, row.updated_at,
         row.major_id, row.cohort, row.teacher_id, row.residence_type_code,
         row.guardian_name, row.guardian_mobile,
         offer.id if offer else None, class_id, bed_id)
        for row, offer, class_id, bed_id in assignments
    ]]
    return sha256(json.dumps(values, default=str, separators=(",", ":")).encode()).hexdigest()


async def preview_enrollment(session, body: BatchEnrollmentBody, user) -> dict:
    items, assignments = await _plan_enrollment(session, body, user)
    key = _preview_key(body, assignments) if len(items) == len(assignments) else None
    return {"items": items, "preview_key": key}


async def batch_enroll(session, body: BatchEnrollmentConfirm, user) -> dict:
    await lock_relationships(session)
    items, assignments = await _plan_enrollment(session, body, user, lock=True)
    problem = next((item for item in items if item["problem"]), None)
    if problem:
        raise AppException(f"{problem['name']}：{problem['problem']}。请重新预览。", 409)
    if body.preview_key != _preview_key(body, assignments):
        raise AppException("拟分配的班级、床位或申请信息已变化，请重新预览", 409)

    results: list[EnrollmentItemResult] = []
    for row, offer, class_id, bed_id in assignments:
        student = await create_student_from_party(
            session,
            party_id=row.party_id,
            org_id=row.org_id,
            admission_date=body.enrollment_date,
            class_id=class_id,
            major_id=row.major_id,
            cohort=int(row.cohort),
            current_user=user,
            permission=PERMISSION,
            admissions_teacher_id=row.teacher_id,
        )
        from .ledger_payment_service import attach_enrollment
        await attach_enrollment(session, application=row, student=student, actor_id=user.user_id)
        guardian = await enroll_guardian(session, student=student, name=row.guardian_name,
            mobile=row.guardian_mobile, day=body.enrollment_date, actor=user, permission=PERMISSION)

        if bed_id is not None:
            check_in_at = datetime.combine(body.enrollment_date, time.min, tzinfo=LOCAL_TIMEZONE)
            await enroll_check_in(session, student=student, bed_id=bed_id, user=user, check_in_at=check_in_at)

        now = utc_now()
        if offer is None:
            offer = AdmOffer(
                org_id=row.org_id,
                offer_no="LQ" + uuid7().hex,
                application_id=row.id,
                major_id=row.major_id,
                offered_at=now,
                offer_status_code=OFFER_ENROLLED,
                student_id=student.id,
                created_by=user.user_id,
                updated_by=user.user_id,
            )
        else:
            offer.offer_status_code = OFFER_ENROLLED
            offer.student_id = student.id
            offer.major_id = row.major_id
            offer.updated_by = user.user_id
            offer.updated_at = now
        session.add(offer)

        row.status_code = APPLICATION_ENROLLED_STATUS
        row.updated_by = user.user_id
        row.updated_at = now
        session.add(row)

        if row.lead_id is not None:
            lead = await session.get(AdmLead, row.lead_id)
            if lead is not None and lead.deleted_at is None:
                lead.status_code = LEAD_ENROLLED
                lead.party_id = lead.party_id or row.party_id
                lead.updated_by = user.user_id
                lead.updated_at = now
                session.add(lead)

        await session.flush()
        results.append(
            EnrollmentItemResult(
                application_id=row.id,
                student_id=student.id,
                student_no=student.student_no,
                class_id=class_id,
                offer_id=offer.id,
                bed_id=bed_id,
                guardian_id=guardian.id if guardian else None,
            )
        )

    payload = BatchEnrollmentResult(count=len(results), items=results)
    return payload.model_dump(mode="json")
