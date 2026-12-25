"""业务归档文档的限定查询；跨域实体条件由注册的只读契约提供。"""
from sqlalchemy import and_, func, literal, tuple_
from sqlmodel import select
from .models import KbDocument, KbDocumentVersion, KbKnowledgeBase, AiKnowledgeConnection
from .business_scope import document_condition
from app.auth.scope_filters import scoped_conditions
from app.modules.file.models import FileAttachment


async def entity_visible(session, condition):
    return (await session.exec(select(literal(True)).where(condition))).first() is True


async def archive_target(session, org_id, base_id, *, lock=False):
    base = None
    if base_id:
        statement = select(KbKnowledgeBase).where(KbKnowledgeBase.id == base_id,
            KbKnowledgeBase.org_id == org_id, KbKnowledgeBase.deleted_at.is_(None),
            KbKnowledgeBase.is_active.is_(True))
        base = (await session.exec(statement.with_for_update() if lock else statement)).first()
    query = select(AiKnowledgeConnection).where(AiKnowledgeConnection.org_id == org_id,
        AiKnowledgeConnection.deleted_at.is_(None), AiKnowledgeConnection.is_active.is_(True))
    if base:
        query = query.where(AiKnowledgeConnection.id == base.connection_id, AiKnowledgeConnection.org_id == base.org_id)
    connection = (await session.exec(query.limit(1))).first()
    return base, connection


async def find_archived_attachment(session, base_id, source_id, *, lock=False):
    statement = select(KbDocument, KbDocumentVersion).join(
        KbDocumentVersion, KbDocumentVersion.document_id == KbDocument.id,
    ).join(FileAttachment, FileAttachment.id == KbDocumentVersion.file_id).where(
        KbDocument.knowledge_base_id == base_id, KbDocument.deleted_at.is_(None),
        KbDocumentVersion.deleted_at.is_(None), FileAttachment.business_sub_id == source_id,
    ).order_by(KbDocumentVersion.version_no.desc(), KbDocumentVersion.created_at.desc()).limit(1)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return (await session.exec(statement)).first()


async def owner_attachment_versions(session, owner_key, owner_org_ids, source_ids):
    archived = select(KbDocument.knowledge_base_id, KbDocument.org_id, FileAttachment.business_sub_id,
        KbDocumentVersion.version_no, KbDocumentVersion.created_at,
        KbDocumentVersion.status_code, KbDocumentVersion.publish_status_code,
        KbDocumentVersion.id.label("version_id"),
        FileAttachment.original_file_name, FileAttachment.content_md5, FileAttachment.file_size,
    ).select_from(FileAttachment).join(KbDocumentVersion, KbDocumentVersion.file_id == FileAttachment.id).join(
        KbDocument, KbDocument.id == KbDocumentVersion.document_id,
    ).where(FileAttachment.business_sub_id.in_(source_ids), KbDocumentVersion.deleted_at.is_(None),
        KbDocument.deleted_at.is_(None)).subquery()
    source = archived.c
    statement = select(KbKnowledgeBase.owner_entity_id, KbKnowledgeBase.org_id, source.business_sub_id,
        source.status_code, source.publish_status_code, source.original_file_name, source.content_md5, source.file_size,
        source.version_id,
    ).select_from(KbKnowledgeBase).outerjoin(archived, and_(
        source.knowledge_base_id == KbKnowledgeBase.id, source.org_id == KbKnowledgeBase.org_id,
    )).where(
        KbKnowledgeBase.owner_key == owner_key, KbKnowledgeBase.deleted_at.is_(None), KbKnowledgeBase.is_active.is_(True),
        tuple_(KbKnowledgeBase.owner_entity_id, KbKnowledgeBase.org_id).in_(owner_org_ids),
    ).distinct(KbKnowledgeBase.owner_entity_id, KbKnowledgeBase.org_id, source.business_sub_id).order_by(
        KbKnowledgeBase.owner_entity_id, KbKnowledgeBase.org_id, source.business_sub_id,
        source.version_no.desc().nulls_last(), source.created_at.desc().nulls_last(),
    )
    return (await session.exec(statement)).all()


async def find_document(session, owner_key, entity_id, org_id, *, user=None, lock=False):
    stmt = select(KbDocument).where(KbDocument.owner_key == owner_key, KbDocument.owner_entity_id == entity_id,
        KbDocument.org_id == org_id, KbDocument.deleted_at.is_(None))
    if user is not None:
        stmt = stmt.where(document_condition(user))
    return (await session.exec(stmt.with_for_update() if lock else stmt)).first()


async def maximum_version(session, document_id):
    return (await session.exec(select(func.max(KbDocumentVersion.version_no)).where(
        KbDocumentVersion.document_id == document_id))).one() or 0


async def has_open_version(session, document_id):
    return (await session.exec(select(KbDocumentVersion.id).where(KbDocumentVersion.document_id == document_id,
        KbDocumentVersion.deleted_at.is_(None), KbDocumentVersion.status_code.in_(["draft", "review", "approved"])))).first() is not None


async def snapshots(session, document_id, *, version_id=None, page=1, page_size=20):
    from .repository import require_version_schema
    await require_version_schema(session)
    conditions = [KbDocumentVersion.document_id == document_id, KbDocumentVersion.deleted_at.is_(None),
        KbDocumentVersion.is_business_generated.is_(True)]
    if version_id is not None:
        conditions.append(KbDocumentVersion.id == version_id)
    total = (await session.exec(select(func.count()).select_from(KbDocumentVersion).where(*conditions))).one()
    rows = (await session.exec(select(KbDocumentVersion).where(*conditions)
        .order_by(KbDocumentVersion.business_generated_at.desc().nulls_last(), KbDocumentVersion.version_no.desc())
        .offset((page - 1) * page_size).limit(page_size))).all()
    return list(rows), total


async def snapshot_backup(session, user, owner_key):
    documents = list((await session.exec(select(KbDocument).where(KbDocument.owner_key == owner_key,
        *scoped_conditions(KbDocument, user, "knowledge:authorization:manage"),
        document_condition(user)))).all())
    versions = list((await session.exec(select(KbDocumentVersion).where(
        KbDocumentVersion.document_id.in_([d.id for d in documents])))).all()) if documents else []
    return {"kb_document": [d.model_dump(mode="json") for d in documents],
        "kb_document_version": [v.model_dump(mode="json") for v in versions]}


async def owner_reference_versions(session, user, base, version_ids):
    """只读取当前仍有正式版阅读授权的来源元数据，不返回历史正文。"""
    from sqlalchemy.orm import aliased
    from .repository import readable_statement

    current = aliased(KbDocumentVersion)
    readable = readable_statement(user, knowledge_base_ids=[base.id], include_creator=True,
                                  human_preview=True).with_only_columns(KbDocument.id).order_by(None).correlate(None)
    source = KbDocumentVersion
    statement = select(source.id, source.version_no, current.id, current.version_no,
                       current.document_id, current.document_name, current.source_kind_key).select_from(source).join(
        current, current.document_id == source.document_id,
    ).where(source.id.in_(version_ids), source.document_id.in_(readable),
            source.org_id == base.org_id, current.org_id == base.org_id,
            source.deleted_at.is_(None), current.deleted_at.is_(None),
            source.status_code.in_(("published", "superseded")), current.status_code == "published")
    return (await session.exec(statement)).all()
