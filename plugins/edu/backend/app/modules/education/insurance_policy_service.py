from collections import defaultdict

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now
from app.framework.db.ids import uuid7
from app.modules.file.service import DOCUMENT_MAX_BYTES, register_file_access, register_file_scene, service as files
from app.modules.operation_log.service import append_entity_change

from . import insurance_policy_repository as repo
from .import_excel import parse_import_workbook
from .import_models import EducationImportError
from .insurance_policy_models import EduInsurancePolicy as Policy
from .insurance_policy_schemas import INSURANCE_FLAGS, INSURANCE_TYPES
from .master_data_audit import commit_changes
from .mobile_context_repository import mobile_students

VIEW = "student_insurance_policy:view"
MANAGE = "student_insurance_policy:manage"
IMPORT = "student_insurance_policy:import"
MOBILE_VIEW = "student_insurance:mobile"
SCENE = "student_insurance_policy_attachment"
BUSINESS = Policy.__tablename__
ROSTER_CHANGE_KEY = "studentInsuranceRoster"


def policy_fields(policy):
    return {
        **policy.model_dump(include={"id", "org_id", "insurer_name", "policy_no", "remark"}),
        "effective_at": format_display_datetime(policy.effective_at),
        "expiry_at": format_display_datetime(policy.expiry_at),
    }


async def require_policy(session, policy_id, user, permission=VIEW, *, lock=False):
    policy = await repo.get_policy(session, policy_id, user, permission, lock=lock)
    if policy is None:
        raise AppException("保单不存在或无权访问", status_code=404)
    return policy


async def options(session, user):
    organizations = await repo.organizations(session, user, MANAGE) if MANAGE in user.permissions else []
    return {"organizations": [{"id": org_id, "name": name} for org_id, name in organizations],
            "default_org_id": user.org_id}


async def mobile_records(session, user, *, year, keyword, page, page_size):
    year = year or local_now().year
    rows, total, can_search = await mobile_students(session, user, MOBILE_VIEW, keyword.strip(), page, page_size)
    students = [student for student, _, _ in rows]
    records, policies = await repo.mobile_insurance_records(session, students, year)
    waivers = {(row.student_id, row.insurance_type_code) for row in await repo.insurance_waivers(session, students, year=year)}
    items = []
    for student, name, _ in rows:
        record = records.get(student.id)
        by_type = defaultdict(list)
        if record is not None:
            for policy in policies.get(record.id, []):
                by_type[policy["insurance_type_code"]].append(policy)
        items.append({
            "student_id": student.id,
            "student_name": name,
            "student_no": student.student_no,
            "insurance": [
                {
                    "type_code": code,
                    "type_name": INSURANCE_TYPES[code],
                    "is_registered": bool(record and getattr(record, flag)),
                    "has_waiver": (student.id, code) in waivers,
                    "policies": by_type[code],
                }
                for code, flag in INSURANCE_FLAGS.items()
            ],
        })
    return {"items": items, "total": total, "can_search": can_search, "year": year}


async def list_policies(session, user, **query):
    rows, total = await repo.list_policies(session, user, VIEW, **query)
    ids = [policy.id for policy, _ in rows]
    types = defaultdict(list)
    for row in await repo.policy_types(session, ids):
        types[row.policy_id].append(row.insurance_type_code)
    attachment_counts = defaultdict(int)
    for row in await files.list_for_business(session, BUSINESS, ids, scene_code=SCENE):
        attachment_counts[row.business_id] += 1
    students = await repo.enrollment_counts(session, ids, user, VIEW)
    return {"list": [
        {**policy_fields(policy), "org_name": name, "type_codes": types[policy.id],
         "attachment_count": attachment_counts[policy.id], "student_count": students.get(policy.id, 0)}
        for policy, name in rows
    ], "total": total}


async def detail(session, policy_id, user):
    policy = await require_policy(session, policy_id, user)
    types = await repo.policy_types(session, [policy.id])
    attachments = await files.items_for_business(session, BUSINESS, [policy.id], scene_code=SCENE)
    return {**policy_fields(policy), "type_codes": [row.insurance_type_code for row in types],
            "attachments": attachments.get(policy.id, [])}


async def linked_students(session, policy_id, user, *, keyword, page, page_size):
    await require_policy(session, policy_id, user)
    rows, total = await repo.linked_students(
        session, policy_id, user, VIEW, keyword=keyword.strip(), page=page, page_size=page_size,
    )
    return {"list": rows, "total": total}


async def read_parse_attachment(session, policy_id, file_id, user):
    await require_policy(session, policy_id, user)
    policy = await require_policy(session, policy_id, user, MANAGE)
    _, content = await files.read_bound_for_ingest(
        session, file_id, org_id=policy.org_id, scene_code=SCENE,
        business_type_code=BUSINESS, business_id=policy.id,
    )
    return content


async def save(session, payload, user, policy_id=None):
    if policy_id:
        policy = await require_policy(session, policy_id, user, MANAGE, lock=True)
        if payload.org_id != policy.org_id:
            raise AppException("已有保单的所属组织不能修改", status_code=409)
    else:
        if not await repo.organizations(session, user, MANAGE, payload.org_id):
            raise AppException("所属组织不存在、已停用或无权维护", status_code=403)
        policy = Policy(org_id=payload.org_id, created_by=user.user_id)
    current = {row.insurance_type_code: row for row in await repo.policy_types(session, [policy.id])}
    removed = [row for code, row in current.items() if code not in payload.type_codes]
    if removed and await repo.enrolled_type_ids(session, [row.id for row in removed]):
        raise AppException("已有学生关联的险种不能移除", status_code=409)
    fields = payload.model_dump(exclude={"attachment_ids", "type_codes", "org_id"})
    if policy_id and payload.attachment_ids:
        if await files.list_for_business(session, BUSINESS, [policy.id], scene_code=SCENE):
            raise AppException("一张保单只允许上传一份回执", status_code=409)
    try:
        await repo.save_policy(session, policy, fields, user.user_id)
        await repo.update_policy_types(session, policy, removed, payload.type_codes - current.keys(), user.user_id)
        if payload.attachment_ids:
            await files.bind(session, payload.attachment_ids, user=user, org_id=policy.org_id, scene_code=SCENE,
                             business_type_code=BUSINESS, business_id=policy.id)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise AppException("保单保存冲突，请检查保险公司和保单号是否已登记", status_code=409) from exc
    return {"id": policy.id}


async def import_roster(session, policy_id, payload, content, filename, user, *, preview, request_id=None):
    await require_policy(session, policy_id, user)
    policy = await require_policy(session, policy_id, user, IMPORT, lock=not preview)
    types = [row for row in await repo.policy_types(session, [policy.id])
             if row.insurance_type_code in payload.type_codes]
    if len(types) != len(payload.type_codes):
        raise AppException("本次导入险种必须在保单承保范围内", status_code=422)
    rows, errors = parse_import_workbook("policyRoster", content, filename)
    invalid = {error.row for error in errors}
    candidates = [(row, raw) for row, raw in rows if row not in invalid and raw.get("insurance_purchased", True)]
    by_no, by_identity, other_org = await repo.roster_matches(
        session, policy.org_id, payload.insurance_year,
        {str(raw["student_no"]) for _, raw in candidates if "student_no" in raw},
        {raw["identity_no"] for _, raw in candidates if "identity_no" in raw}, user, IMPORT,
    )
    matched = {}
    for row, raw in candidates:
        ids = (by_identity.get(raw["identity_no"], ()) if "identity_no" in raw
               else by_no.get(str(raw["student_no"]), ()))
        student_id = next(iter(ids)) if len(ids) == 1 else None
        if student_id is None:
            errors.append(EducationImportError(row=row, message="未匹配到唯一可维护的学生"))
        elif student_id in other_org:
            errors.append(EducationImportError(row=row, message="学生已有其他所属组织的同年度保险登记"))
        elif student_id in matched:
            errors.append(EducationImportError(row=row, message="同一学生在文件中重复，已使用首次匹配"))
        else:
            matched[student_id] = row
    matched_students = []
    changed = 0
    if preview:
        details = await repo.roster_student_details(session, list(matched), policy.org_id, user, IMPORT)
        matched_students = [
            {"row": row, **details[student_id]}
            for student_id, row in matched.items() if student_id in details
        ]
    elif matched:
        type_by_id = {row.id: row.insurance_type_code for row in types}
        old_flags, added_links = await repo.update_enrollment(
            session, matched, policy.org_id, payload.insurance_year, list(type_by_id),
            {INSURANCE_FLAGS[code]: True for code in type_by_id.values()}, user,
        )
        changes = defaultdict(list)
        for student_id, before in old_flags.items():
            for code, label in INSURANCE_TYPES.items():
                flag = INSURANCE_FLAGS[code]
                if flag in before:
                    changes[student_id].append({"field": flag, "label": label, "before": before[flag], "after": True})
        for student_id, type_id in added_links:
            code = type_by_id[type_id]
            changes[student_id].append({"field": f"policy.{code}", "label": f"{INSURANCE_TYPES[code]}关联保单",
                                        "before": None, "after": policy.policy_no})
        request_id = request_id or uuid7()
        for student_id, fields in changes.items():
            append_entity_change(session, module_code="education", entity_key=ROSTER_CHANGE_KEY,
                                 target_id=student_id, org_id=policy.org_id, user=user, action="import",
                                 target_label=f"{payload.insurance_year} 年参保登记", changes=fields, request_id=request_id)
        changed = len(changes)
        await commit_changes(session)
    return {"rows": len(rows), "matched": len(matched), "changed": changed, "matched_students": matched_students,
            "skipped": len(rows) - len(invalid) - len(candidates) if rows else 0,
            "errors": sorted(errors, key=lambda error: error.row)}


async def _can_read_files(session, user, policy_id):
    return VIEW in user.permissions and await repo.get_policy(session, policy_id, user, VIEW) is not None


register_file_scene(SCENE, kinds={"image"}, extra_content_types={"application/pdf": "pdf"},
                    max_bytes=DOCUMENT_MAX_BYTES, max_count=1)
register_file_access(BUSINESS, _can_read_files)
