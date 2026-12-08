"""小程序学生画像的关系校验与展示字段。"""
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.db.models import utc_now
from app.modules.class_log.service import service as class_logs

from . import student_portrait_repository as repository
from .student_avatar_repository import student_avatar_urls
from .student_portrait_text import editable_portrait_text
from .student_repository import profile_for_student


PROFILE_FIELDS = {
    "grades": "course assessment_group total_score maximum_score",
    "attendance": "date student_group status remark",
    "leaves": "from_date to_date reason status",
    "certificates": "title category issue_date status level issuer",
    "skills": "title assessment_date level note",
    "employment": "company position start_date status",
    "disciplines": "title level date status note",
    "dormChecks": "date building room bed_no status inspector note",
    "honors": "title honor_level awarded_date issuer note",
    "posts": "title org_name post_kind valid_from valid_to note",
    "fees": "item_name bill_date bill_no period_label grand_total paid_amount outstanding_amount",
}


def student_label(student, name):
    return {"id": str(student.id), "student_name": name, "student_no": student.student_no}


async def students(user, keyword, page, page_size):
    async with get_session_context() as session:
        rows, total, can_search = await repository.mobile_students(session, user, keyword.strip(), page, page_size)
    return {"items": [student_label(student, name) for student, name, _ in rows], "total": total,
            "can_search": can_search}


def metadata(version, is_homeroom):
    result = repository.version_metadata(version)
    if not is_homeroom:
        result.pop("source_counts")
        result.pop("source_cutoff_at")
    return result


async def version_payload(session, version, *, is_homeroom, can_manage, can_read_sources):
    payload = await repository.revision_payload(session, version, include_sources=can_read_sources)
    result = {**metadata(version, is_homeroom), "plain_text": payload["plain_text"], "items": payload["items"]}
    result['requires_regeneration'] = payload['requires_regeneration']
    for field in ("headline", "report_summary", "advisor_comment", "resume_self_intro"):
        result[field] = payload[field]
    if can_manage:
        result["editable_text"] = editable_portrait_text(version.plain_text, payload["items"])
    if can_read_sources:
        result["source_log_ids"] = list(dict.fromkeys(row["log_id"] for row in payload["sources"]))
    return result


async def detail(user, student_id):
    async with get_session_context() as session:
        student, name, is_homeroom = await repository.mobile_student(session, user, student_id)
        can_manage = False
        if is_homeroom and {"student:list", "student:update"}.issubset(user.permissions):
            try:
                await repository.visible_student(session, user, student.id, "student:list")
                await repository.visible_student(session, user, student.id, "student:update")
                can_manage = True
            except AppException as error:
                if error.status_code != 404:
                    raise
        can_read_sources = is_homeroom and "class_log:detail" in user.permissions
        profile = await profile_for_student(session, student, user)
        from .student_portrait_scope_repository import filter_profile
        profile = await filter_profile(session, student, profile)
        basic = profile["student"]
        student_fields = ("major_name", "class_name", "cohort", "joining_date", "residence_type", "head_teacher_name")
        basic_data = {key: basic.get(key) for key in student_fields}
        basic_data["registration_status_code"] = basic.get("registration_status_code")
        basic_data["avatar_url"] = (await student_avatar_urls(session, {student.id})).get(student.id)
        if is_homeroom:
            basic_data["student_mobile_number"] = basic.get("mobile")
            basic_data["guardians"] = [row.get("guardian_name") or row.get("full_name") for row in profile["guardians"]]
        can_view_fees = bool((profile.get("capabilities") or {}).get("fees"))
        sections = {
            key: [{field: row.get(field) for field in fields.split()} for row in profile.get(key, [])]
            for key, fields in PROFILE_FIELDS.items()
        }
        # 已有关联的家长/学生可看画像，校园记录中的内部过程说明仍由原业务接口控制。
        if not is_homeroom:
            for key, fields in {"attendance": ("remark",), "leaves": ("reason",), "disciplines": ("note",),
                                "dormChecks": ("inspector", "note")}.items():
                for row in sections[key]:
                    for field in fields:
                        row.pop(field)
            # 收费明细仅档案收费权限可见；家长/学生端不展示金额字段。
            sections["fees"] = []
            can_view_fees = False
        if can_read_sources:
            sections["recent_interviews"] = await class_logs.recent_student_interviews(session, user, student.id, student.org_id)
        versions, _ = await repository.versions(session, student, page_size=1)
        latest = None
        changed_interviews = 0
        if versions:
            latest = await version_payload(session, versions[0], is_homeroom=is_homeroom,
                                           can_manage=can_manage, can_read_sources=can_read_sources)
            if can_manage:
                sources = await class_logs.confirmed_portrait_sources(session, user, student.id, student.org_id, utc_now())
                changed_interviews = await repository.changed_interviews(session, versions[0].id, sources)
        return {"student": {**student_label(student, name), **basic_data}, "sections": sections, "latest": latest,
                "changed_interviews": changed_interviews, "can_manage": can_manage,
                "can_send": can_manage and "notification_center:publish" in user.permissions,
                "can_view_fees": can_view_fees}


async def history(user, student_id, page, page_size):
    async with get_session_context() as session:
        student, _, is_homeroom = await repository.mobile_student(session, user, student_id)
        rows, total = await repository.versions(session, student, page=page, page_size=page_size)
        return {"items": [metadata(row, is_homeroom) for row in rows], "total": total}


async def revision(user, student_id, portrait_id):
    async with get_session_context() as session:
        student, _, is_homeroom = await repository.mobile_student(session, user, student_id)
        rows, _ = await repository.versions(session, student, portrait_id=portrait_id, page_size=1)
        if not rows:
            raise AppException("画像版本不存在或无权访问", 404)
        return await version_payload(session, rows[0], is_homeroom=is_homeroom, can_manage=False,
                                     can_read_sources=is_homeroom and "class_log:detail" in user.permissions)
