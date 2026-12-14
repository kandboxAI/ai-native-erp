"""读取和保存学生画像快照。查询与写入都限制在当前用户可见的学生范围内。"""

from uuid import UUID

from sqlmodel import select
from sqlalchemy import func, inspect
from .student_portrait_text import render_portrait_text
from app.framework.db.tenant import get_tenant_schema

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException

from app.modules.masterdata.models import MdPerson
from . import mobile_context_repository
from .models import EduClass, EduClassMember, EduStudent
from .scope import _open
from .student_portrait_interview import GuideContent, INTERVIEW_GUIDE_KIND
from .student_portrait_models import EduStuPortrait, EduStuPortraitItem
from .student_portrait_revision_models import EduStuPortraitSource

MOBILE_PORTRAIT_PERMISSION = "student_portrait:mobile"


def mobile_student_query(user):
    return mobile_context_repository.mobile_student_query(user, MOBILE_PORTRAIT_PERMISSION)


async def mobile_students(session, user, keyword, page, page_size):
    return await mobile_context_repository.mobile_students(
        session, user, MOBILE_PORTRAIT_PERMISSION, keyword, page, page_size,
    )


async def mobile_student(session, user, student_id):
    row = (await session.exec(mobile_student_query(user).where(EduStudent.id == student_id))).one_or_none()
    if row is None:
        raise AppException("学生不存在或无权访问", 404)
    return row


async def local_version_schema_ready(session):
    def check(sync_session):
        connection = sync_session.connection()
        schema = get_tenant_schema() if connection.dialect.name == "postgresql" else None
        inspector = inspect(connection)
        if not inspector.has_table("edu_stu_portrait", schema=schema):
            return False
        columns = {column["name"]: column for column in inspector.get_columns("edu_stu_portrait", schema=schema)}
        # 新列仍可空或旧关联尚在，都表示独立存储迁移未完成。
        return "knowledge_version_id" not in columns and all(
            name in columns and not columns[name]["nullable"] for name in ("version_no", "plain_text"))
    return await session.run_sync(check)


async def visible_student(session, user: AuthenticatedUser, student_id: str, permission: str, *, lock=False) -> EduStudent:
    try:
        student_uuid = UUID(str(student_id))
    except ValueError:
        raise AppException("学生不存在或无权访问", status_code=404) from None
    statement = select(EduStudent).where(
                EduStudent.id == student_uuid,
                *scoped_conditions(EduStudent, user, permission),
            )
    student = (await session.exec(statement.with_for_update() if lock else statement)).one_or_none()
    if student is None:
        raise AppException("学生不存在或无权访问", status_code=404)
    return student


def version_query(student):
    return select(EduStuPortrait).where(EduStuPortrait.student_id == student.id,
        EduStuPortrait.org_id == student.org_id, EduStuPortrait.deleted_at.is_(None))


async def versions(session, student, *, portrait_id=None, page=1, page_size=20):
    stmt = version_query(student)
    if portrait_id is not None:
        stmt = stmt.where(EduStuPortrait.id == UUID(str(portrait_id)))
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (await session.exec(stmt.order_by(EduStuPortrait.version_no.desc())
        .offset((page - 1) * page_size).limit(page_size))).all()
    return rows, total


async def latest_writing_text(session, student):
    """文书起草只读最新完整文本，不读取事实快照或两项展示条目。"""
    statement = select(EduStuPortrait.id, EduStuPortrait.version_no, EduStuPortrait.plain_text).where(
        EduStuPortrait.student_id == student.id, EduStuPortrait.org_id == student.org_id,
        EduStuPortrait.scope_revision == student.portrait_scope_revision,
        EduStuPortrait.deleted_at.is_(None),
    ).order_by(EduStuPortrait.version_no.desc(), EduStuPortrait.id.desc()).limit(1)
    return (await session.exec(statement)).first()


async def notice_context(session, student):
    name = (await session.exec(select(MdPerson.full_name).where(
        MdPerson.party_id == student.party_id, MdPerson.deleted_at.is_(None),
    ))).first()
    membership = (await session.exec(select(EduClass.id, EduClass.class_name)
        .join(EduClassMember, EduClassMember.class_id == EduClass.id)
        .where(EduClassMember.student_id == student.id, EduClassMember.org_id == student.org_id,
               EduClass.org_id == student.org_id, EduClass.deleted_at.is_(None), _open(EduClassMember))
        .order_by(EduClassMember.valid_from.desc(), EduClassMember.id.desc()).limit(1))).first()
    class_id, class_name = membership or (None, "")
    return name or "", class_id, class_name


async def insert_portrait(session, user, student, parsed, counts, *, cutoff=None, sources=(), facts=None):
    # 调用方持有学生行锁；包括软删除历史在内递增，避免复用版本号。
    maximum = (await session.exec(select(func.max(EduStuPortrait.version_no)).where(
        EduStuPortrait.student_id == student.id))).one() or 0
    portrait = EduStuPortrait(org_id=student.org_id, student_id=student.id,
        scope_revision=student.portrait_scope_revision,
        version_no=maximum + 1, plain_text=parsed["plain_text"] if "plain_text" in parsed else render_portrait_text(parsed),
        source_cutoff_at=cutoff, facts_snapshot=facts or {},
        **{key: parsed[key] for key in ("headline", "report_summary", "advisor_comment", "model_name")},
        resume_self_intro=str(parsed.get("resume_self_intro") or "").strip(),
        source_counts=counts, created_by=user.user_id, updated_by=user.user_id)
    session.add(portrait)
    await session.flush()
    for row in parsed["items"]:
        session.add(EduStuPortraitItem(org_id=student.org_id, portrait_id=portrait.id,
            **row, created_by=user.user_id, updated_by=user.user_id))
    guide = parsed["interview_guide"]
    if guide is not None:
        session.add(EduStuPortraitItem(org_id=student.org_id, portrait_id=portrait.id,
            item_kind_key=INTERVIEW_GUIDE_KIND, content=guide.model_dump_json(),
            created_by=user.user_id, updated_by=user.user_id))
    for source in sources:
        for recording_id in source["recording_ids"] or [None]:
            session.add(EduStuPortraitSource(org_id=student.org_id, portrait_id=portrait.id,
                log_id=source["log_id"], recording_id=recording_id, source_hash_snapshot=source["hash"],
                created_by=user.user_id, updated_by=user.user_id))
    await session.flush()
    return portrait


def version_metadata(row):
    return {"id": str(row.id), "version_no": row.version_no,
        "generated_at": row.created_at.isoformat(),
        "source_counts": row.source_counts or {},
        "source_cutoff_at": row.source_cutoff_at.isoformat() if row.source_cutoff_at else None}


async def revision_payload(session, row, *, include_sources=True):
    student = await session.get(EduStudent, row.student_id)
    requires_regeneration = student is None or student.org_id != row.org_id or row.scope_revision != student.portrait_scope_revision
    items = (await session.exec(select(EduStuPortraitItem).where(
        EduStuPortraitItem.portrait_id == row.id, EduStuPortraitItem.org_id == row.org_id,
        EduStuPortraitItem.item_kind_key != INTERVIEW_GUIDE_KIND,
        EduStuPortraitItem.deleted_at.is_(None)).order_by(EduStuPortraitItem.item_kind_key, EduStuPortraitItem.sort_no))).all()
    sources = []
    if include_sources:
        sources = (await session.exec(select(EduStuPortraitSource).where(EduStuPortraitSource.portrait_id == row.id,
            EduStuPortraitSource.org_id == row.org_id, EduStuPortraitSource.deleted_at.is_(None)))).all()
    return {**version_metadata(row), "requires_regeneration": requires_regeneration, "student_id": str(row.student_id), "plain_text": row.plain_text,
        "source_cutoff_at": row.source_cutoff_at.isoformat() if row.source_cutoff_at else None,
        "model_name": row.model_name,
        "headline": row.headline, "report_summary": row.report_summary, "advisor_comment": row.advisor_comment,
        "resume_self_intro": row.resume_self_intro or "",
        "source_counts": row.source_counts or {},
        "items": [{"item_kind_key": i.item_kind_key, "content": i.content, "sort_no": i.sort_no} for i in items],
        "sources": [{"log_id": str(s.log_id), "recording_id": str(s.recording_id) if s.recording_id else None,
            "source_hash_snapshot": s.source_hash_snapshot} for s in sources]}


async def read_interview_guide(session, version):
    content = (await session.exec(select(EduStuPortraitItem.content).where(
        EduStuPortraitItem.portrait_id == version.id, EduStuPortraitItem.org_id == version.org_id,
        EduStuPortraitItem.item_kind_key == INTERVIEW_GUIDE_KIND,
        EduStuPortraitItem.deleted_at.is_(None)))).one_or_none()
    return GuideContent.model_validate_json(content) if content is not None else None


async def changed_interviews(session, version_id, sources):
    existing = (await session.exec(select(EduStuPortraitSource.log_id, EduStuPortraitSource.source_hash_snapshot)
        .join(EduStuPortrait, EduStuPortrait.id == EduStuPortraitSource.portrait_id)
        .where(EduStuPortrait.id == UUID(str(version_id)),
            EduStuPortraitSource.deleted_at.is_(None), EduStuPortrait.deleted_at.is_(None)))).all()
    before = dict(existing)
    after = {s["log_id"]: s["hash"] for s in sources}
    return sum(before.get(key) != after.get(key) for key in before.keys() | after.keys())
