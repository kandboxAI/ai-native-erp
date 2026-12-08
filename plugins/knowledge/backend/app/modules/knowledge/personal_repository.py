"""个人资料查询始终限定当前账号。"""

from sqlalchemy import and_, func, or_
from sqlmodel import select

from app.modules.file.models import STATUS_BOUND, FileAttachment
from .models import AiKnowledgeConnection, KbPersonalDocument, KbPersonalFolder

SCENE = "knowledge_personal_file"
BUSINESS_TYPE = "knowledge_personal_library"


def _connection_scope_condition(model, connection_id, cutoff_at=None):
    tagged = model.flex_form["connection_id"].astext
    if cutoff_at is None:
        return or_(tagged == str(connection_id), tagged.is_(None))
    return or_(tagged == str(connection_id), and_(tagged.is_(None), model.created_at >= cutoff_at))


async def latest_deleted_connection_at(session, org_id):
    return (await session.exec(select(func.max(AiKnowledgeConnection.deleted_at)).where(
        AiKnowledgeConnection.org_id == org_id,
        AiKnowledgeConnection.deleted_at.is_not(None),
    ))).one()


async def lock_library(session, user):
    key = f"knowledge:personal:{user.tenant_id}:{user.user_id}"
    await session.exec(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


async def active_connections(session, org_id):
    return (await session.exec(select(AiKnowledgeConnection).where(
        AiKnowledgeConnection.org_id == org_id,
        AiKnowledgeConnection.is_active.is_(True),
        AiKnowledgeConnection.deleted_at.is_(None),
    ).limit(2))).all()


async def folder(session, owner_user_id, folder_id, *, connection_id=None, cutoff_at=None):
    conditions = [KbPersonalFolder.owner_user_id == owner_user_id, KbPersonalFolder.id == folder_id]
    if connection_id is not None:
        conditions.append(_connection_scope_condition(KbPersonalFolder, connection_id, cutoff_at))
    return (await session.exec(select(KbPersonalFolder).where(*conditions))).first()


async def online_document(session, owner_user_id, file_id):
    return (await session.exec(select(KbPersonalDocument).where(
        KbPersonalDocument.owner_user_id == owner_user_id, KbPersonalDocument.file_id == file_id,
    ))).first()


async def online_documents_by_files(session, owner_user_id, file_ids):
    if not file_ids:
        return {}
    rows = (await session.exec(select(KbPersonalDocument).where(
        KbPersonalDocument.owner_user_id == owner_user_id,
        KbPersonalDocument.file_id.in_(file_ids),
    ))).all()
    return {row.file_id: row for row in rows}


async def personal_file(session, owner_user_id, org_id, file_id, *, connection_id=None, cutoff_at=None):
    conditions = [
        FileAttachment.id == file_id, FileAttachment.org_id == org_id, FileAttachment.business_id == owner_user_id,
        FileAttachment.business_type_code == BUSINESS_TYPE, FileAttachment.scene_code == SCENE,
        FileAttachment.status_code == STATUS_BOUND,
    ]
    if connection_id is not None:
        conditions.append(_connection_scope_condition(FileAttachment, connection_id, cutoff_at))
    return (await session.exec(select(FileAttachment).where(*conditions).with_for_update())).first()


async def find_by_content_md5(session, owner_user_id, org_id, content_md5, *, exclude_file_id=None, connection_id=None, cutoff_at=None):
    if not content_md5:
        return None
    conditions = [
        FileAttachment.org_id == org_id, FileAttachment.business_id == owner_user_id,
        FileAttachment.business_type_code == BUSINESS_TYPE, FileAttachment.scene_code == SCENE,
        FileAttachment.status_code == STATUS_BOUND, FileAttachment.content_md5 == content_md5,
    ]
    if exclude_file_id is not None:
        conditions.append(FileAttachment.id != exclude_file_id)
    if connection_id is not None:
        conditions.append(_connection_scope_condition(FileAttachment, connection_id, cutoff_at))
    return (await session.exec(select(FileAttachment).where(*conditions).order_by(
        FileAttachment.bound_at.desc(), FileAttachment.id.desc(),
    ).limit(1))).first()


async def child_folders(session, owner_user_id, parent_id, *, connection_id=None, cutoff_at=None):
    conditions = [KbPersonalFolder.owner_user_id == owner_user_id, KbPersonalFolder.parent_id == parent_id]
    if connection_id is not None:
        conditions.append(_connection_scope_condition(KbPersonalFolder, connection_id, cutoff_at))
    return (await session.exec(select(KbPersonalFolder).where(*conditions).order_by(KbPersonalFolder.folder_name, KbPersonalFolder.id))).all()


async def all_folders(session, owner_user_id, *, connection_id=None, cutoff_at=None):
    conditions = [KbPersonalFolder.owner_user_id == owner_user_id]
    if connection_id is not None:
        conditions.append(_connection_scope_condition(KbPersonalFolder, connection_id, cutoff_at))
    return list((await session.exec(select(KbPersonalFolder).where(*conditions))).all())


async def matching_files_by_names(session, owner_user_id, org_id, file_names, *, connection_id=None, cutoff_at=None):
    if not file_names:
        return []
    conditions = [
        FileAttachment.org_id == org_id,
        FileAttachment.business_id == owner_user_id,
        FileAttachment.business_type_code == BUSINESS_TYPE,
        FileAttachment.scene_code == SCENE,
        FileAttachment.status_code == STATUS_BOUND,
        FileAttachment.original_file_name.in_(file_names),
    ]
    if connection_id is not None:
        conditions.append(_connection_scope_condition(FileAttachment, connection_id, cutoff_at))
    return list((await session.exec(select(FileAttachment).where(*conditions).order_by(
        FileAttachment.bound_at.desc(), FileAttachment.id.desc(),
    ))).all())


async def file_page(session, owner_user_id, folder_id, query, page, page_size, *, recent=False, connection_id=None, cutoff_at=None):
    conditions = [
        FileAttachment.business_type_code == BUSINESS_TYPE, FileAttachment.business_id == owner_user_id,
        FileAttachment.scene_code == SCENE, FileAttachment.status_code == STATUS_BOUND,
    ]
    if connection_id is not None:
        conditions.append(_connection_scope_condition(FileAttachment, connection_id, cutoff_at))
    if query:
        conditions.append(FileAttachment.original_file_name.icontains(query, autoescape=True))
    elif not recent:
        conditions.append(FileAttachment.business_sub_id == folder_id)
    total = (await session.exec(select(func.count()).select_from(FileAttachment).where(*conditions))).one()
    records = (await session.exec(select(FileAttachment).where(*conditions).order_by(
        FileAttachment.bound_at.desc(), FileAttachment.id.desc(),
    ).offset((page - 1) * page_size).limit(page_size))).all()
    return records, total


async def owns_file(session, user_id, file_id, *, connection_id=None, cutoff_at=None):
    conditions = [
        FileAttachment.id == file_id, FileAttachment.business_id == user_id,
        FileAttachment.business_type_code == BUSINESS_TYPE, FileAttachment.scene_code == SCENE,
        FileAttachment.status_code == STATUS_BOUND,
    ]
    if connection_id is not None:
        conditions.append(_connection_scope_condition(FileAttachment, connection_id, cutoff_at))
    return (await session.exec(select(FileAttachment.id).where(*conditions))).first() is not None


async def readable_personal_files(session, owner_user_id, org_id, file_ids=None, *, connection_id=None, cutoff_at=None, limit=200):
    """只读查询当前登录账号在有效连接下的个人知识库文件，不加行锁。"""
    if file_ids is not None and len(file_ids) == 0:
        return []
    conditions = [
        FileAttachment.org_id == org_id,
        FileAttachment.business_id == owner_user_id,
        FileAttachment.business_type_code == BUSINESS_TYPE,
        FileAttachment.scene_code == SCENE,
        FileAttachment.status_code == STATUS_BOUND,
    ]
    if connection_id is not None:
        conditions.append(_connection_scope_condition(FileAttachment, connection_id, cutoff_at))
    if file_ids is not None:
        conditions.append(FileAttachment.id.in_(file_ids))
    statement = select(FileAttachment).where(*conditions).order_by(
        FileAttachment.bound_at.desc(), FileAttachment.id.desc(),
    )
    if file_ids is None:
        statement = statement.limit(limit)
    return list((await session.exec(statement)).all())


async def has_personal_files(session, owner_user_id, org_id, *, connection_id=None, cutoff_at=None) -> bool:
    conditions = [
        FileAttachment.org_id == org_id,
        FileAttachment.business_id == owner_user_id,
        FileAttachment.business_type_code == BUSINESS_TYPE,
        FileAttachment.scene_code == SCENE,
        FileAttachment.status_code == STATUS_BOUND,
    ]
    if connection_id is not None:
        conditions.append(_connection_scope_condition(FileAttachment, connection_id, cutoff_at))
    return (await session.exec(select(FileAttachment.id).where(*conditions).limit(1))).first() is not None


async def search_personal_file_options(session, owner_user_id, org_id, query, limit, *, connection_id=None, cutoff_at=None):
    conditions = [
        FileAttachment.org_id == org_id,
        FileAttachment.business_id == owner_user_id,
        FileAttachment.business_type_code == BUSINESS_TYPE,
        FileAttachment.scene_code == SCENE,
        FileAttachment.status_code == STATUS_BOUND,
    ]
    if connection_id is not None:
        conditions.append(_connection_scope_condition(FileAttachment, connection_id, cutoff_at))
    if query:
        conditions.append(FileAttachment.original_file_name.icontains(query, autoescape=True))
    return list((await session.exec(select(FileAttachment).where(*conditions).order_by(
        FileAttachment.bound_at.desc(), FileAttachment.id.desc(),
    ).limit(limit))).all())


async def cleanup_orphaned_sibling_folder(session, owner_user_id, parent_id, folder_name, *, connection_id, cutoff_at):
    """新建目录时若存在已失效连接遗留的同名隐藏目录，先安全移除（仅当其下无子目录时）。"""
    rows = list((await session.exec(select(KbPersonalFolder).where(
        KbPersonalFolder.owner_user_id == owner_user_id,
        KbPersonalFolder.parent_id == parent_id,
        KbPersonalFolder.folder_name == folder_name,
    ))).all())
    for row in rows:
        tagged = (row.flex_form or {}).get("connection_id")
        is_orphaned = (tagged is not None and tagged != str(connection_id)) or (
            tagged is None and cutoff_at is not None and row.created_at < cutoff_at
        )
        if not is_orphaned:
            continue
        has_child = (await session.exec(select(KbPersonalFolder.id).where(
            KbPersonalFolder.parent_id == row.id,
        ).limit(1))).first() is not None
        if not has_child:
            await session.delete(row)
            await session.flush()


async def cleanup_connection_personal_data(session, org_id, connection_id, *, cleanup_untagged: bool = False):
    """删除知识引擎连接时清理该连接对应的 ERP 个人知识库记录（不删除 WeKnora 远端数据）。"""
    from app.modules.file.service import service as file_service

    def belongs(row) -> bool:
        tagged = (row.flex_form or {}).get("connection_id")
        if tagged is not None:
            return tagged == str(connection_id)
        return cleanup_untagged

    docs = [row for row in (await session.exec(select(KbPersonalDocument).where(
        KbPersonalDocument.org_id == org_id,
    ))).all() if belongs(row)]
    for doc in docs:
        await session.delete(doc)
    if docs:
        await session.flush()

    attachments = [row for row in (await session.exec(select(FileAttachment).where(
        FileAttachment.org_id == org_id,
        FileAttachment.business_type_code == BUSINESS_TYPE,
        FileAttachment.scene_code == SCENE,
        FileAttachment.status_code == STATUS_BOUND,
    ))).all() if belongs(row)]
    removed_files = []
    for attachment in attachments:
        removed = await file_service.remove_bound_reference(
            session, attachment.id, org_id=org_id, scene_code=SCENE,
            business_type_code=BUSINESS_TYPE, business_id=attachment.business_id,
        )
        removed_files.append(removed)

    folders = [row for row in (await session.exec(select(KbPersonalFolder).where(
        KbPersonalFolder.org_id == org_id,
    ))).all() if belongs(row)]
    if folders:
        remaining = {row.id: row for row in folders}
        # 自底向上删除目录，满足 parent_id 的 ON DELETE RESTRICT 外键约束。
        while remaining:
            parent_ids = {row.parent_id for row in remaining.values() if row.parent_id in remaining}
            leaves = [row for row_id, row in remaining.items() if row_id not in parent_ids]
            if not leaves:
                break
            for leaf in leaves:
                await session.delete(leaf)
                remaining.pop(leaf.id, None)
            await session.flush()
    return removed_files
