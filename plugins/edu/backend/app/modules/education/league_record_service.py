from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.file.service import (
    DOCUMENT_MAX_BYTES, PHOTO_MAX_BYTES, register_file_access, register_file_scene,
    service as files,
)
from app.modules.dictionary.service import validate_dictionary_item_reference

from . import league_record_repository as repository
from .league_record_models import EduStuLeagueRecord

BUSINESS_TYPE = "edu_stu_league_record"
PHOTO_SCENE = "edu_league_record_photo"
DOCUMENT_SCENE = "edu_league_record_document"
register_file_scene(PHOTO_SCENE, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=9)
register_file_scene(DOCUMENT_SCENE, kinds={"document"}, max_bytes=DOCUMENT_MAX_BYTES, max_count=10)


def item(row):
    return {"id": str(row.id), "org_id": str(row.org_id), "record_type_code": row.record_type_code,
        "title": row.title, "record_date": row.record_date.isoformat(), "location": row.location or "",
        "content": row.content, "recorder_name": row.recorder_name_snapshot,
        "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat()}


async def require_record(session, record_id, user, *, write=False):
    row = await repository.record(session, record_id, user, write=write)
    if row is None:
        raise AppException("团委工作记录不存在或无权操作", 404)
    return row


async def list_records(query, user):
    async with get_session_context() as session:
        rows, total, editable, counts = await repository.records(session, query, user)
        return {"items": [{**item(row), "can_manage": row.id in editable,
            "participant_count": counts.get(row.id, 0)} for row in rows],
            "total": total, "page": query.page, "page_size": query.page_size}


async def detail(record_id, user):
    async with get_session_context() as session:
        row = await require_record(session, record_id, user)
        people = await repository.participants(session, row)
        photo_map = await files.items_for_business(session, BUSINESS_TYPE, [row.id], scene_code=PHOTO_SCENE)
        document_map = await files.items_for_business(session, BUSINESS_TYPE, [row.id], scene_code=DOCUMENT_SCENE)
        can_manage = repository.MANAGE in user.permissions and await repository.record(session, row.id, user, write=True, lock=False) is not None
        return {**item(row), "can_manage": can_manage,
            "students": [{"id": str(p.student_id), "student_name": p.student_name_snapshot} for p in people],
            "photos": photo_map[row.id], "attachments": document_map[row.id]}


async def student_options(user, keyword, org_id):
    org_id = ensure_org_access(user, org_id or user.org_id, repository.MANAGE)
    async with get_session_context() as session:
        rows = await repository.available_students(session, user, org_id, keyword)
        return {"items": [{"id": str(student_id), "label": f"{name}（{number}）"}
            for student_id, number, name in rows]}


async def save_record(payload, user, record_id=None):
    async with get_session_context() as session:
        if not await validate_dictionary_item_reference(session, current_user=user,
            dict_code="edu_league_record_type", item_code=payload.record_type_code, lock=True):
            raise AppException("记录类型不存在或已停用，请刷新后重试", 422)
        if record_id:
            row = await require_record(session, record_id, user, write=True)
            existing = {p.student_id for p in await repository.participants(session, row)}
        else:
            org_id = ensure_org_access(user, user.org_id, repository.MANAGE)
            ensure_org_access(user, org_id, repository.VIEW)
            row = EduStuLeagueRecord(org_id=org_id, recorder_name_snapshot=user.display_name or "未命名用户",
                created_by=user.user_id, updated_by=user.user_id)
            existing = set()
        additions = set(payload.student_ids) - existing
        students = await repository.available_students(session, user, row.org_id, ids=additions) if additions else []
        if {student_id for student_id, _, _ in students} != additions:
            raise AppException("所选学生不在本组织、已离校或无权选择，请重新选择", 422)
        for field in ("record_type_code", "title", "record_date", "location", "content"):
            setattr(row, field, getattr(payload, field))
        row.updated_at, row.updated_by = utc_now(), user.user_id
        await repository.save(session, row)
        await repository.sync_participants(session, row, payload.student_ids, students, user)
        # 先核验并绑定两组新增文件，避免错误的文件ID导致旧附件先被删除。
        scenes = [(PHOTO_SCENE, payload.photo_ids), (DOCUMENT_SCENE, payload.attachment_ids)]
        for scene, wanted in scenes:
            current = {f.id for f in await files.list_for_business(session, BUSINESS_TYPE, [row.id], scene_code=scene)}
            await files.bind(session, [fid for fid in wanted if fid not in current], user=user,
                org_id=row.org_id, scene_code=scene, business_type_code=BUSINESS_TYPE, business_id=row.id)
        await repository.save(session, row)
        for scene, wanted in scenes:
            await files.replace(session, wanted, user=user, org_id=row.org_id,
                scene_code=scene, business_type_code=BUSINESS_TYPE, business_id=row.id)
        await session.commit()
        return {"id": str(row.id)}


async def delete_record(record_id, user):
    async with get_session_context() as session:
        row = await require_record(session, record_id, user, write=True)
        row.deleted_at, row.deleted_by = utc_now(), user.user_id
        row.updated_at, row.updated_by = row.deleted_at, user.user_id
        await repository.save(session, row)
        await session.commit()
        return {"id": str(row.id)}


async def can_read_files(session, user, record_id):
    if repository.VIEW not in user.permissions:
        return False
    return await repository.record(session, record_id, user) is not None


register_file_access(BUSINESS_TYPE, can_read_files)
