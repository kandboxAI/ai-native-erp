"""ERP 维护目录树，已发布文档向 WeKnora 同步相同的目录路径。"""

import re

from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.integrations.knowledge.weknora import source_snapshot

from . import repository as repo, service as access
from .models import AiKnowledgeConnection, KbDocument, KbDocumentFolder, KbKnowledgeBase
from .schemas import FileDocumentCreate


def path_parts(path):
    parts = path.split("/")
    if len(path) > 1024 or any(
        not part or part in {".", ".."} or part != part.strip() or len(part) > 255
        or re.search(r"[\\\x00-\x1f\x7f]", part)
        for part in parts
    ):
        raise AppException("文件夹路径无效，请检查目录名或层级长度", status_code=422)
    return parts


def ancestors(rows_by_id, folder_id):
    while folder_id is not None:
        row = rows_by_id.get(folder_id)
        if row is None:
            raise AppException("文件夹不存在或不属于当前知识库", status_code=404)
        yield row
        folder_id = row.parent_id


def folder_path(rows_by_id, folder_id):
    return "/".join(reversed([row.folder_name for row in ancestors(rows_by_id, folder_id)]))


async def path_for_document(session, document):
    folder_id = getattr(document, "folder_id", None)
    if folder_id is None:
        return ""
    rows = await repo.document_folders(session, document.knowledge_base_id, document.org_id)
    return folder_path({row.id: row for row in rows}, folder_id)


async def folder_creator_names(session, rows):
    # 只读取已确认可见目录的创建人显示名，沿用文档列表的人工展示边界。
    if is_model_request():
        return {}
    return await repo.audit_user_names(session, {row.created_by for row in rows if row.created_by})


async def list_folders(base_id, user):
    access.library_permission(user)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        org_id = await repo.folder_base_org(session, base_id)
        if org_id is None:
            return []
        can_write = False
        if {access.AUTHORIZATION, access.CONTRIBUTE}.intersection(user.permissions):
            can_write = await repo.get_row(session, KbKnowledgeBase, base_id, user, access.contribution_permission(user)) is not None
        visible = None if can_write else await repo.visible_document_folder_ids(session, user, base_id)
        if visible == set():
            return []
        rows = await repo.document_folders(session, base_id, org_id)
        if visible is not None:
            by_id = {row.id: row for row in rows}
            visible = {row.id for item in visible for row in ancestors(by_id, item)}
            rows = [row for row in rows if row.id in visible]
        creator_names = await folder_creator_names(session, rows)
        return [
            {"id": row.id, "parent_id": row.parent_id, "folder_name": row.folder_name,
             "created_by_name": creator_names.get(row.created_by)}
            for row in rows
        ]


async def list_root_folders(user):
    access.library_permission(user)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        rows = await repo.library_root_folders(session, user)
        creator_names = await folder_creator_names(session, (folder for folder, _ in rows))
        return [
            {"id": folder.id, "parent_id": None, "folder_name": folder.folder_name,
             "knowledge_base_id": folder.knowledge_base_id, "knowledge_base_name": base_name,
             "created_by_name": creator_names.get(folder.created_by)}
            for folder, base_name in rows
        ]


async def create_folder(base_id, payload, user):
    result = await save_tree(base_id, payload.parent_id, [payload.folder_name], [], user, single=True)
    return result["folder_ids"][payload.folder_name]


async def folder_deletion_target(session, base_id, user):
    for permission in (access.AUTHORIZATION, access.CONTRIBUTE):
        if permission not in user.permissions:
            continue
        try:
            base = await access.get(session, KbKnowledgeBase, base_id, user, permission)
            connection = await access.get(session, AiKnowledgeConnection, base.connection_id, user, permission)
        except AppException as error:
            if error.status_code not in {403, 404}:
                raise
        else:
            return base, connection
    raise AppException("知识库不在你的维护范围内", status_code=403)


async def clear_folder(base_id, folder_id, user, *, preview=False, expected_count=None):
    access.contribution_permission(user)
    if is_model_request():
        raise AppException("清空知识库文件夹仅允许人工在 ERP 办理", status_code=403)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        base, connection = await folder_deletion_target(session, base_id, user)
        rows = await repo.document_folders(session, base.id, base.org_id)
        if not any(row.id == folder_id for row in rows):
            raise AppException("文件夹不存在或不属于当前知识库", status_code=404)
        children = {}
        for row in rows:
            children.setdefault(row.parent_id, []).append(row.id)
        folder_ids = [folder_id]
        for current_id in folder_ids:
            folder_ids.extend(children.get(current_id, []))
        documents = await repo.base_documents_for_deletion(
            session, base.id, folder_ids=folder_ids, for_update=not preview,
        )
        if expected_count is not None and expected_count != len(documents):
            raise AppException("文件夹文档数量已变化，请重新确认后清空", status_code=409)
        if documents:
            ids = {document.id for document in documents}
            if await repo.document_ids_in_deletion_scope(session, user, ids) != ids:
                raise AppException("文件夹中有文档不在当前用户的删除范围内", status_code=403)
            versions = await access.validate_documents_for_deletion(session, documents, user)
            if not preview:
                await access.remove_document_copies(session, base, connection, documents, versions, user)
                await session.commit()
        return {"document_count": len(documents)}


async def ensure_paths(session, base, parent_id, paths, user):
    rows = await repo.document_folders(session, base.id, base.org_id)
    parent_path = folder_path({row.id: row for row in rows}, parent_id)
    children = {(row.parent_id, row.folder_name): row.id for row in rows}
    folder_ids = {}
    for path, parts in paths.items():
        path_parts(f"{parent_path}/{path}" if parent_path else path)
        current = parent_id
        for name in parts:
            key = (current, name)
            if key not in children:
                row = await repo.save(session, KbDocumentFolder, {
                    "org_id": base.org_id, "knowledge_base_id": base.id,
                    "parent_id": current, "folder_name": name,
                }, user)
                children[key] = row.id
            current = children[key]
        folder_ids[path] = current
    return folder_ids


async def save_tree(base_id, parent_id, directories, files, user, *, single=False, starter_choices=None):
    from .governance import save_new_document, submit_uploaded_file

    permission = access.contribution_permission(user)
    if single and "/" in directories[0]:
        raise AppException("单级文件夹名称不能包含斜杠", status_code=422)
    paths = {path: path_parts(path) for path in [*directories, *(item.folder_path for item in files)]}
    if not paths:
        raise AppException("请选择要导入的文件夹", status_code=422)
    if len({item.file_id for item in files}) != len(files):
        raise AppException("同一原件不能在一次导入中重复使用", status_code=422)
    async with get_session_context() as session:
        await repo.require_version_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, permission, for_update=True)
        folder_ids = await ensure_paths(session, base, parent_id, paths, user)
        # 目录、草稿和原件绑定一起提交，单份原件失败时整批仍可重试。
        drafts = []
        for item in files:
            draft = FileDocumentCreate(file_id=item.file_id)
            saved, content_hash = await save_new_document(
                session, base, draft, user, from_file=True, folder_id=folder_ids[item.folder_path],
            )
            drafts.append((saved["latest_version_id"], content_hash))
        await session.commit()
    submission_counts = {"review": 0, "approved": 0, "draft": 0}
    first_error = None
    for version_id, content_hash in drafts:
        result = await submit_uploaded_file(version_id, content_hash, user, starter_choices)
        status = result["status_code"]
        submission_counts[status if status in submission_counts else "review"] += 1
        first_error = first_error or result.get("submission_error")
    return {"folder_ids": folder_ids, "document_count": len(files),
            "submission_counts": submission_counts, "submission_error": first_error}


async def move_documents(base_id, payload, user):
    permission = access.contribution_permission(user)
    async with get_session_context() as session:
        await repo.require_access_schema(session)
        base = await access.get(session, KbKnowledgeBase, base_id, user, permission, for_update=True)
        rows = await repo.document_folders(session, base.id, base.org_id)
        path = folder_path({row.id: row for row in rows}, payload.folder_id)
        ids = set(payload.document_ids)
        documents = await repo.documents_for_folder_move(session, user, base.id, ids)
        if len(documents) != len(ids):
            raise AppException("只能移动本知识库中可维护的普通文档", status_code=422)
        documents = [row for row in documents if row.folder_id != payload.folder_id]
        await move_rows(session, base, documents, payload.folder_id, path, user, permission=permission)
        await session.commit()
        return {"document_count": len(documents)}


async def move_rows(session, base, documents, folder_id, path, user, *, permission=None, connection=None):
    """移动调用方已确认可维护的文档，并核实已发布副本的目录。"""
    remote = [row for row in documents if row.weknora_knowledge_no]
    # 移动已发布文档会改变来源时间戳，发布中的版本还依赖原来源快照。
    if documents and await repo.folder_move_has_open_version(
        session, [row.id for row in documents], [row.id for row in remote],
    ):
        raise AppException("所选文档有待处理的版本，请先完成发布或撤销该版本后再移动", status_code=409)
    snapshots = {}
    if remote:
        if permission is not None:
            connection = await access.get(session, AiKnowledgeConnection, base.connection_id, user, permission)
        if connection is None:
            raise AppException("知识库连接不可用", status_code=409)
        engine = await access.client(connection, user)
        ids = [row.weknora_knowledge_no for row in remote]
        document_bases = dict.fromkeys(ids, base.weknora_base_no)
        before = await engine.document_metadata(document_bases)
        await engine.move_documents_to_folder(base.weknora_base_no, ids, path)
        after = await engine.document_metadata(document_bases)
        for row in remote:
            old = before.get(row.weknora_knowledge_no, {})
            new = after.get(row.weknora_knowledge_no, {})
            if new.get("knowledge_base_id") != base.weknora_base_no or (new.get("folder_path") or "") != path:
                raise AppException("未能核实引擎目录，请重试移动", status_code=502)
            # 引擎移动会更新修改时间，只为原本一致的来源更新快照。
            if source_snapshot(old) == row.source_hash_snapshot and all(
                old.get(key) == new.get(key) for key in ("file_hash", "enable_status", "parse_status")
            ):
                snapshots[row.id] = source_snapshot(new)
    for row in documents:
        values = {"folder_id": folder_id}
        if row.id in snapshots:
            values["source_hash_snapshot"] = snapshots[row.id]
        await repo.save(session, KbDocument, values, user, row)
