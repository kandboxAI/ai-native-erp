"""知识管理与受控读取入口；请求不接受客户端身份、schema 或外部检索范围。"""

import asyncio
from uuid import UUID
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, Field, StringConstraints

from app.auth.dependencies import require_any_permissions, require_permissions, require_plugin_enabled
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.core.response import success_response
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from app.modules.operation_log.policy import SensitiveAuditRule, register_sensitive_rule
from .sensitive_routes import SensitiveRequestRoute

from . import service, governance, publication, workflow, configuration, folders, personal  # noqa: F401 注册知识版本的公共审批适配
from . import collaboration_export, collaboration_service
from .collaboration_schemas import (
    CollaborationAuthorRead, CollaborationBrowse, CollaborationCreate, CollaborationExport, CollaborationRead, CollaborationRun, CollaborationSend, CollaborationSync, CollaborationTitle, CollaborationUsage,
)
from .models import AiKnowledgeConnection, KbDocument, KbKnowledgeBase, KbReadGrant
from .schemas import (
    ConnectionAccess, FileDocumentUpload, FileDocumentUploadBind, FolderCreate, FolderImport, FolderMove, PositionMemoryRead, PositionMemoryWrite, RequestModel,
    MarkdownBody, UploadSubmission, BaseOptionsRequest, BaseGrantWrite, BaseGovernanceWrite, VersionRestore, ConnectionSetup, ConnectionWrite, DocumentEdit, DocumentUpdate, DocumentInheritanceWrite, FileDocumentCreate, FileDocumentRevision, GrantBatch, GrantWrite, KnowledgeBaseCreate, ManualDocumentCreate,
    KnowledgeBaseEdit, KnowledgeBaseWrite, PositionBindingWrite, PublicationReconcile, ReadRequest, ReferenceOptionsRequest, SearchRequest, VersionAction, VersionPublish, VersionStatusRequest, VersionSubmit, VersionWithdrawal,
)
from .catalog import PERSONAL_PERMISSION

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])
ConnectionManager = Depends(require_permissions([service.CONNECTION]))
AuthorizationManager = Depends(require_permissions([service.AUTHORIZATION]))
Contributor = Depends(require_any_permissions([service.AUTHORIZATION, service.CONTRIBUTE]))
LibraryUser = Depends(require_any_permissions([service.READ, service.AUTHORIZATION, service.CONTRIBUTE]))
Reader = Depends(require_permissions([service.READ]))
ReaderOrPersonal = Depends(require_any_permissions([service.READ, PERSONAL_PERMISSION]))
setup_router = APIRouter(route_class=SensitiveRequestRoute)
PersonalUser = Depends(require_plugin_enabled("knowledge"))


def require_human_library():
    if is_model_request():
        raise AppException("此知识库入口仅限人工操作", status_code=403)


material_router = APIRouter(prefix="/material-library", dependencies=[Depends(require_human_library)])


class PersonalFolderCreate(RequestModel):
    folder_id: UUID | None = None
    folder_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class PersonalBrowse(RequestModel):
    folder_id: UUID | None = None
    query: str = Field(default="", max_length=128)
    page: int = Field(default=1, ge=1)
    recent: bool = False


class PersonalUpload(FileDocumentUpload):
    folder_id: UUID | None = None


class PersonalFileBind(RequestModel):
    folder_id: UUID | None = None
    file_id: UUID


class PersonalMatchRequest(RequestModel):
    file_names: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]] = Field(min_length=1, max_length=50)


class PersonalReplaceUpload(FileDocumentUpload):
    target_file_id: UUID


class PersonalReplaceBind(RequestModel):
    target_file_id: UUID
    file_id: UUID


class SharedLibraryBrowse(RequestModel):
    base_id: UUID
    folder_id: UUID | None = None
    page: int = Field(default=1, ge=1)


class SharedLibraryUpload(PersonalUpload):
    base_id: UUID


class SharedLibraryFileBind(RequestModel):
    base_id: UUID
    folder_id: UUID | None = None
    uploaded_file_id: UUID


class SharedLibraryMatchRequest(RequestModel):
    base_id: UUID
    file_names: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]] = Field(min_length=1, max_length=50)


class SharedLibraryRevisionUpload(FileDocumentUpload):
    base_id: UUID
    document_id: UUID
    base_source_hash_snapshot: str = Field(pattern=r"^(|[0-9a-f]{64})$")
    change_reason: str = Field(default="", max_length=2000)


class SharedLibraryRevisionBind(RequestModel):
    base_id: UUID
    document_id: UUID
    base_source_hash_snapshot: str = Field(pattern=r"^(|[0-9a-f]{64})$")
    uploaded_file_id: UUID
    change_reason: str = Field(default="", max_length=2000)


class PersonalRevisionContribution(RequestModel):
    base_id: UUID
    document_id: UUID
    base_source_hash_snapshot: str = Field(pattern=r"^(|[0-9a-f]{64})$")
    file_id: UUID
    change_reason: str = Field(default="", max_length=2000)


class BaseDocumentMatchRequest(RequestModel):
    file_names: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]] = Field(min_length=1, max_length=50)


class PersonalContribution(RequestModel):
    base_id: UUID
    folder_id: UUID | None = None
    file_id: UUID


class LibraryFileLink(RequestModel):
    file_id: UUID


class PersonalMarkdownWrite(RequestModel):
    file_id: UUID | None = None
    folder_id: UUID | None = None
    file_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)] | None = None
    content: str = Field(max_length=200_000)


class SharedMarkdownCreate(ManualDocumentCreate, UploadSubmission):
    base_id: UUID
    folder_id: UUID | None = None


class SharedMarkdownEdit(RequestModel):
    document_id: UUID
    source_hash_snapshot: str = Field(pattern=r"^[0-9a-f]{64}$")
    content: MarkdownBody
    change_reason: str = Field(default="", max_length=2000)


class SharedEditorRequest(RequestModel):
    document_id: UUID


class SharedLibraryRead(RequestModel):
    document_id: UUID
    page: int = Field(default=1, ge=1)


@material_router.post("/mine")
async def material_mine(payload: PersonalBrowse, user: AuthenticatedUser = PersonalUser):
    return success_response(await personal.browse(
        user, payload.folder_id, payload.query.strip(), payload.page, 20, recent=payload.recent,
    ))


@material_router.post("/folder")
async def material_folder(payload: PersonalFolderCreate, user: AuthenticatedUser = PersonalUser):
    return success_response(await personal.create_folder(user, payload.folder_id, payload.folder_name))


@material_router.post("/save")
async def material_save(payload: PersonalUpload | PersonalFileBind, user: AuthenticatedUser = PersonalUser):
    if isinstance(payload, PersonalFileBind):
        return success_response(await personal.save_file(user, payload.folder_id, payload.file_id))
    return success_response(await personal.upload_file(user, payload))


@material_router.post("/match-personal")
async def material_match_personal(payload: PersonalMatchRequest, user: AuthenticatedUser = PersonalUser):
    return success_response(await personal.match_files(user, payload.file_names))


@material_router.post("/replace-personal")
async def material_replace_personal(
    payload: PersonalReplaceUpload | PersonalReplaceBind,
    user: AuthenticatedUser = PersonalUser,
):
    if isinstance(payload, PersonalReplaceBind):
        return success_response(await personal.replace_file(user, payload.target_file_id, payload.file_id))
    return success_response(await personal.replace_uploaded_file(user, payload))


@material_router.post("/download")
async def material_download(payload: LibraryFileLink, user: AuthenticatedUser = PersonalUser):
    return success_response(await personal.file_link(user, payload.file_id))


@material_router.post("/delete")
async def material_delete(payload: LibraryFileLink, user: AuthenticatedUser = PersonalUser):
    return success_response(await personal.delete_file(user, payload.file_id))


@material_router.post("/preview-file")
async def material_preview_file(payload: LibraryFileLink, user: AuthenticatedUser = PersonalUser):
    return success_response(await personal.preview_text(user, payload.file_id))


@material_router.post("/write-markdown")
async def material_write_markdown(payload: PersonalMarkdownWrite, user: AuthenticatedUser = PersonalUser):
    return success_response(await personal.write_markdown(user, payload))


@material_router.post("/bases")
async def material_bases(user: AuthenticatedUser = PersonalUser):
    if not {service.READ, service.AUTHORIZATION, service.CONTRIBUTE}.intersection(user.permissions):
        return success_response([])
    return success_response(await service.material_bases(user))


@material_router.post("/collaboration-sessions")
async def collaboration_sessions(payload: CollaborationBrowse, user: AuthenticatedUser = LibraryUser):
    service.library_permission(user)
    return success_response(await collaboration_service.list_chats(user, payload.base_id, payload.before))


@material_router.post("/collaboration-create")
async def collaboration_create(payload: CollaborationCreate, user: AuthenticatedUser = LibraryUser):
    service.library_permission(user)
    return success_response(await collaboration_service.create(user, payload))


@material_router.post("/collaboration-events")
async def collaboration_events(payload: CollaborationRead, user: AuthenticatedUser = LibraryUser):
    service.library_permission(user)
    return success_response(await collaboration_service.read(user, payload))


@material_router.post("/collaboration-send")
async def collaboration_send(payload: CollaborationSend, user: AuthenticatedUser = LibraryUser):
    service.library_permission(user)
    return success_response(await collaboration_service.send(user, payload))


@material_router.post("/collaboration-usage")
async def collaboration_usage(payload: CollaborationUsage, user: AuthenticatedUser = LibraryUser):
    return success_response(await collaboration_service.sync_usage(user, payload))


@material_router.post("/collaboration-sync")
async def collaboration_sync(payload: CollaborationSync, user: AuthenticatedUser = LibraryUser):
    """同步由会话创建者从 DSH 共享知识库入口发起的聊天记录。"""
    return success_response(await collaboration_service.sync(user, payload))


@material_router.post("/collaboration-title")
async def collaboration_title(payload: CollaborationTitle, user: AuthenticatedUser = LibraryUser):
    """同步 DSH 本地会话生成或更新后的共享会话标题。"""
    service.library_permission(user)
    return success_response(await collaboration_service.update_title(user, payload))


@material_router.post("/collaboration-author")
async def collaboration_author(payload: CollaborationAuthorRead, user: AuthenticatedUser = LibraryUser):
    service.library_permission(user)
    return success_response(await collaboration_service.local_author(user, payload))


@material_router.post("/collaboration-participants")
async def collaboration_participants(payload: CollaborationRead, user: AuthenticatedUser = LibraryUser):
    service.library_permission(user)
    return success_response(await collaboration_service.participants(user, payload))


@material_router.post("/collaboration-join")
async def collaboration_join(payload: CollaborationRead, user: AuthenticatedUser = LibraryUser):
    service.library_permission(user)
    return success_response(await collaboration_service.join(user, payload))


class CollaborationFiles(RequestModel):
    session_id: UUID
    document_id: UUID | None = None
    page: int = Field(default=1, ge=1)
    since: AwareDatetime | None = None
    until: AwareDatetime | None = None
    after_id: UUID | None = None
    prefer_url: bool = False


@material_router.post("/collaboration-files")
async def collaboration_files(payload: CollaborationFiles, user: AuthenticatedUser = Reader):
    member = await collaboration_service.join(user, payload)
    return success_response(await governance.collaboration_files(
        UUID(member["base_id"]), payload.document_id, payload.page, user,
        since=payload.since, until=payload.until, after_id=payload.after_id,
        prefer_url=payload.prefer_url,
    ))


@material_router.post("/collaboration-export")
async def collaboration_export_zip(payload: CollaborationExport, user: AuthenticatedUser = LibraryUser):
    service.library_permission(user)
    return success_response(await collaboration_export.export(user, payload))


@material_router.post("/collaboration-run")
async def collaboration_run_status(payload: CollaborationRun, user: AuthenticatedUser = LibraryUser):
    service.library_permission(user)
    return success_response(await collaboration_service.run_status(user, payload))


@material_router.post("/shared")
async def material_shared(payload: SharedLibraryBrowse, user: AuthenticatedUser = LibraryUser):
    directory, documents = await asyncio.gather(
        folders.list_folders(payload.base_id, user),
        service.document_page(
            user,
            payload.base_id,
            "",
            payload.page,
            20,
            folder_id=payload.folder_id or "root",
            include_engine_metadata=False,
            include_read_access=False,
        ),
    )
    documents["items"] = [{key: row.get(key) for key in (
        "id", "document_name", "updated_at", "document_type", "can_edit", "can_replace",
        "replace_unavailable_reason", "base_source_hash_snapshot", "version_status_code",
        "publish_status_code", "latest_version_no", "published_version_no", "is_active", "has_external_changes",
        "updated_by_name", "updated_by_avatar_url", "can_delete", "delete_unavailable_reason",
    )} | {"can_read": service.READ in user.permissions and bool(row.get("published_version_no") or row.get("is_active"))}
        for row in documents["items"]]
    return success_response({"folders": [row for row in directory if row["parent_id"] == payload.folder_id],
                             "documents": documents})


@material_router.post("/contribute")
async def material_contribute(
    payload: SharedLibraryUpload | SharedLibraryFileBind | PersonalContribution,
    user: AuthenticatedUser = Contributor,
):
    if isinstance(payload, SharedLibraryFileBind):
        return success_response(await governance.contribute_uploaded_file(
            payload.base_id, payload.uploaded_file_id, user, folder_id=payload.folder_id, submit_on_upload=True,
        ))
    upload = await personal.copy_for_contribution(user, payload.file_id) if isinstance(payload, PersonalContribution) else payload
    return success_response(await governance.upload_document(
        payload.base_id, upload, user, folder_id=payload.folder_id, submit_on_upload=True,
    ))


@material_router.post("/match-documents")
async def material_match_documents(payload: SharedLibraryMatchRequest, user: AuthenticatedUser = Contributor):
    return success_response(await governance.match_documents(payload.base_id, payload.file_names, user))


@material_router.post("/revise")
async def material_revise(
    payload: SharedLibraryRevisionUpload | SharedLibraryRevisionBind | PersonalRevisionContribution,
    user: AuthenticatedUser = Contributor,
):
    if isinstance(payload, SharedLibraryRevisionBind):
        return success_response(await governance.revise_document_from_file(
            payload.base_id,
            payload.document_id,
            payload.uploaded_file_id,
            user,
            base_source_hash_snapshot=payload.base_source_hash_snapshot,
            change_reason=payload.change_reason,
            submit_on_upload=True,
        ))
    if isinstance(payload, PersonalRevisionContribution):
        copied = await personal.copy_for_contribution(user, payload.file_id)
        upload = SharedLibraryRevisionUpload(
            base_id=payload.base_id,
            document_id=payload.document_id,
            base_source_hash_snapshot=payload.base_source_hash_snapshot,
            change_reason=payload.change_reason,
            file_name=copied.file_name,
            content_type=copied.content_type,
            content_base64=copied.content_base64,
        )
    else:
        upload = payload
    return success_response(await governance.upload_document_revision(
        payload.base_id, payload.document_id, upload, user, submit_on_upload=True,
    ))


@material_router.post("/create-shared-markdown")
async def material_create_shared_markdown(payload: SharedMarkdownCreate, user: AuthenticatedUser = Contributor):
    async with get_session_context() as session:
        base = await service.get(session, KbKnowledgeBase, payload.base_id, user, service.contribution_permission(user))
        if base.org_id != user.org_id:
            raise AppException("只能向当前组织的知识库投稿", status_code=403)
    return success_response(await governance.create_document(
        payload.base_id, payload, user, folder_id=payload.folder_id, submit_on_upload=True,
    ))


@material_router.post("/edit-shared-markdown")
async def material_edit_shared_markdown(payload: SharedEditorRequest, user: AuthenticatedUser = Contributor):
    return success_response(await service.document_editor(payload.document_id, user))


@material_router.post("/save-shared-markdown")
async def material_save_shared_markdown(payload: SharedMarkdownEdit, user: AuthenticatedUser = Contributor):
    return success_response(await service.edit_document(payload.document_id, DocumentEdit(
        source_hash_snapshot=payload.source_hash_snapshot, content=payload.content, change_reason=payload.change_reason,
    ), user))


@material_router.post("/delete-shared")
async def material_delete_shared(payload: SharedEditorRequest, user: AuthenticatedUser = Contributor):
    await service.remove(payload.document_id, user, KbDocument, service.AUTHORIZATION)
    return success_response({"id": str(payload.document_id), "deleted": True})


@material_router.post("/read")
async def material_read(payload: SharedLibraryRead, user: AuthenticatedUser = Reader):
    return success_response(await service.material_read_document(payload.document_id, user, payload.page, 8))


@material_router.post("/shared-excel-link")
async def material_shared_excel_link(payload: SharedEditorRequest, user: AuthenticatedUser = Reader):
    return success_response(await governance.published_excel_link(payload.document_id, user))


@material_router.post("/shared-image-link")
async def material_shared_image_link(payload: SharedEditorRequest, user: AuthenticatedUser = Reader):
    return success_response(await governance.published_image_link(payload.document_id, user))


@material_router.post("/shared-document-link")
async def material_shared_document_link(payload: SharedEditorRequest, user: AuthenticatedUser = Reader):
    return success_response(await governance.published_document_link(payload.document_id, user))


@material_router.post("/shared-file-link")
async def material_shared_file_link(payload: SharedEditorRequest, user: AuthenticatedUser = Reader):
    return success_response(await governance.published_file_link(payload.document_id, user))


router.include_router(material_router)
# 私有资料可审计操作，文件正文、搜索词和原件链接不进入通用操作日志。
for action, audit_action in (
    ("mine", "read"), ("folder", "create"), ("save", "update"), ("match-personal", "read"),
    ("replace-personal", "update"), ("download", "read"),
    ("preview-file", "read"), ("write-markdown", "update"),
):
    register_sensitive_rule(SensitiveAuditRule(
        f"{router.prefix}{material_router.prefix}/{action}", frozenset({"POST"}),
        "knowledge", "knowledge_personal_library", "个人知识库", action_code=audit_action,
    ))


for action in ("shared-excel-link", "shared-file-link"):
    register_sensitive_rule(SensitiveAuditRule(
        f"{router.prefix}{material_router.prefix}/{action}", frozenset({"POST"}),
        "knowledge", "kb_document", "共享知识文档", action_code="read",
    ))


@setup_router.get("/connection-setup", summary="人工读取自助接入准备状态与允许来源，不返回密钥")
async def connection_setup(user: AuthenticatedUser = ConnectionManager):
    return success_response(await configuration.options(user))


@setup_router.post("/connections/configure", summary="人工测试并保存当前租户的 WeKnora 连接，密钥加密存储")
async def configure_connection(payload: ConnectionSetup, user: AuthenticatedUser = ConnectionManager):
    return success_response(await configuration.configure(payload, user))


@setup_router.post("/connections/preview-models", summary="人工读取表单连接的搜索排序、向量、摘要和视觉模型")
async def preview_connection_models(payload: ConnectionAccess, item_id: UUID | None = None,
                                    user: AuthenticatedUser = ConnectionManager):
    return success_response(await configuration.preview_models(payload, user, item_id))


@setup_router.put("/connections/{item_id}/configure", summary="人工测试并更新 WeKnora 配置，留空保持密钥，替换后重新核验文档")
async def reconfigure_connection(item_id: UUID, payload: ConnectionSetup, user: AuthenticatedUser = ConnectionManager):
    return success_response(await configuration.configure(payload, user, item_id))


router.include_router(setup_router)


@router.post("/position-memory/read", summary="读取本人有效岗位的共同工作记忆")
async def read_position_memory(payload: PositionMemoryRead, user: AuthenticatedUser = Reader):
    from .position_memory import read
    return success_response(await read(payload, user))


@router.post("/position-memory/update", summary="自动修订并发布本人岗位共同记忆，无需人工确认或审核")
async def update_position_memory(payload: PositionMemoryWrite, user: AuthenticatedUser = Contributor):
    from .position_memory import update
    return success_response(await update(payload, user))


@router.get("/position-bindings/{position_id}", summary="人工读取岗位知识绑定与同组织可管理知识库")
async def position_configuration(position_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    from .positions import configuration
    return success_response(await configuration(position_id, user))


@router.put("/position-bindings/{position_id}", summary="人工绑定岗位专用知识库，不更改实际任职或功能权限")
async def configure_position(position_id: UUID, payload: PositionBindingWrite, user: AuthenticatedUser = AuthorizationManager):
    from .positions import configure
    return success_response(await configure(position_id, payload, user))


@router.get("/credentials")
async def credentials(user: AuthenticatedUser = ConnectionManager):
    return success_response(await service.credential_options(user))


@router.get("/connections")
async def connections(user: AuthenticatedUser = Depends(require_any_permissions([service.CONNECTION, service.AUTHORIZATION]))):
    return success_response(await service.connections(user))


@router.post("/connections")
async def create_connection(payload: ConnectionWrite, user: AuthenticatedUser = ConnectionManager):
    return success_response(await service.write_connection(payload, user))


@router.put("/connections/{item_id}")
async def update_connection(item_id: UUID, payload: ConnectionWrite, user: AuthenticatedUser = ConnectionManager):
    return success_response(await service.write_connection(payload, user, item_id))


@router.post("/connections/{item_id}/test")
async def test_connection(item_id: UUID, user: AuthenticatedUser = ConnectionManager):
    return success_response(await service.inspect_connection(item_id, user))


@router.post("/connections/{item_id}/apply-defaults", summary="按连接默认设置批量补齐已有知识库的问题生成并同步描述")
async def apply_connection_defaults(item_id: UUID, user: AuthenticatedUser = ConnectionManager):
    return success_response(await service.apply_connection_defaults_to_bases(item_id, user))


@router.delete("/connections/{item_id}")
async def delete_connection(item_id: UUID, user: AuthenticatedUser = ConnectionManager):
    await service.remove(item_id, user, AiKnowledgeConnection, service.CONNECTION)
    return success_response({})


@router.get("/bases")
async def bases(user: AuthenticatedUser = LibraryUser, knowledge_base_id: UUID | None = None):
    return success_response(await service.bases(user, knowledge_base_id))


@router.post("/base-options", summary="查询当前用户可贡献或管理的知识库名称和标识，供新建文档选择目标")
async def base_options(payload: BaseOptionsRequest, user: AuthenticatedUser = Contributor):
    return success_response(await service.base_options(payload, user))


@router.post("/readable-base-options", summary="查询当前用户有已发布文档读取权限的知识库，供问答选择来源")
async def readable_base_options(payload: BaseOptionsRequest, user: AuthenticatedUser = Reader):
    return success_response(await service.readable_base_options(payload, user))


@router.post("/readable-reference-options", summary="查询当前用户可引用的知识库（含个人库）和知识文档，供 @kb: 补全")
async def readable_reference_options(payload: ReferenceOptionsRequest, user: AuthenticatedUser = ReaderOrPersonal):
    return success_response(await service.readable_reference_options(payload, user))


@router.get("/connections/{item_id}/catalog")
async def base_catalog(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.base_catalog(item_id, user))


@router.post("/bases", summary="关联已有 WeKnora 知识库并同步生效基线，无需 ERP 审核，读取仍需授权")
async def create_base(payload: KnowledgeBaseWrite, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.write_base(payload, user))


@router.get("/connections/{item_id}/models", summary="选择当前引擎连接已配置的向量和摘要模型")
async def base_models(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.base_models(item_id, user))


@router.post("/bases/create", summary="在当前租户的引擎连接中新建文档知识库，并登记到 ERP")
async def create_engine_base(payload: KnowledgeBaseCreate, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.create_engine_base(payload, user))


@router.get("/bases/{item_id}/edit", summary="读取知识库名称、描述及模型配置供管理界面编辑")
async def base_editor(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.base_editor(item_id, user))


@router.put("/bases/{item_id}", summary="修改知识库名称、描述和模型，已有文档时禁止更换已配置的向量模型")
async def edit_base(item_id: UUID, payload: KnowledgeBaseEdit, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.edit_base(item_id, payload, user))


@router.delete("/bases/{item_id}", summary="人工同步删除 WeKnora 知识库及全部内容，保留 ERP 历史")
async def delete_base(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    await service.remove(item_id, user, KbKnowledgeBase, service.AUTHORIZATION)
    return success_response({})


@router.post("/bases/{item_id}/sync")
async def sync_base(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.sync_base(item_id, user))


@router.get("/documents")
async def documents(knowledge_base_id: UUID | None = None, user: AuthenticatedUser = LibraryUser):
    return success_response(await service.documents(user, knowledge_base_id))


@router.get("/document-page", summary="分页搜索知识文档，管理大量文件")
async def document_page(knowledge_base_id: UUID | None = None, query: str = Query(default="", max_length=256), page: int = Query(default=1, ge=1), page_size: int = Query(default=20, ge=1, le=200), folder_id: UUID | Literal["root"] | None = None, user: AuthenticatedUser = LibraryUser):
    return success_response(await service.document_page(user, knowledge_base_id, query.strip(), page, page_size, folder_id=folder_id))


@router.get("/bases/{item_id}/folders", summary="读取知识库的可见文件夹")
async def list_folders(item_id: UUID, user: AuthenticatedUser = LibraryUser):
    return success_response(await folders.list_folders(item_id, user))


@router.get("/folders", summary="读取全部知识库中的可见顶层文件夹")
async def list_root_folders(user: AuthenticatedUser = LibraryUser):
    return success_response(await folders.list_root_folders(user))


@router.post("/bases/{item_id}/folders", summary="新建知识库文件夹")
async def create_folder(item_id: UUID, payload: FolderCreate, user: AuthenticatedUser = Contributor):
    return success_response({"id": await folders.create_folder(item_id, payload, user)})


@router.post("/bases/{item_id}/folders/import", summary="保留目录结构并批量提交文件")
async def import_folder(item_id: UUID, payload: FolderImport, user: AuthenticatedUser = Contributor):
    return success_response(await folders.save_tree(
        item_id, payload.parent_id, payload.directories, payload.files, user, starter_choices=payload.starter_choices,
    ))


@router.post("/bases/{item_id}/folders/move-documents", summary="移动同一知识库中的文档")
async def move_documents(item_id: UUID, payload: FolderMove, user: AuthenticatedUser = Contributor):
    return success_response(await folders.move_documents(item_id, payload, user))


@router.get("/bases/{item_id}/folders/{folder_id}/documents/deletion-preview", summary="校验文件夹清空权限并统计待删除文档")
async def preview_folder_deletion(item_id: UUID, folder_id: UUID, user: AuthenticatedUser = Contributor):
    return success_response(await folders.clear_folder(item_id, folder_id, user, preview=True))


@router.delete("/bases/{item_id}/folders/{folder_id}/documents", summary="人工清空文件夹及子文件夹中的文档，保留目录")
async def clear_folder_documents(item_id: UUID, folder_id: UUID, expected_count: int = Query(ge=1), user: AuthenticatedUser = Contributor):
    return success_response(await folders.clear_folder(item_id, folder_id, user, expected_count=expected_count))


@router.post("/documents/inheritance", summary="批量开启或关闭知识库授权继承，不改变文档直接授权")
async def document_inheritance(payload: DocumentInheritanceWrite, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.set_document_inheritance(payload, user))


@router.post("/bases/{item_id}/documents/manual", summary="新建 ERP 在线 Markdown 草稿，审核发布前不进入引擎")
async def create_manual_document(item_id: UUID, payload: ManualDocumentCreate, user: AuthenticatedUser = Contributor):
    return success_response(await service.create_document(item_id, payload, user))


@router.post("/bases/{item_id}/folders/{folder_id}/documents/manual", summary="在 ERP 文件夹内新建在线 Markdown 草稿")
async def create_folder_manual_document(item_id: UUID, folder_id: UUID, payload: ManualDocumentCreate, user: AuthenticatedUser = Contributor):
    return success_response(await governance.create_document(item_id, payload, user, folder_id=folder_id))


@router.post("/bases/{item_id}/match-documents", summary="按文件名预检知识库中已有同名文档及可覆盖状态")
async def match_base_documents(item_id: UUID, payload: BaseDocumentMatchRequest, user: AuthenticatedUser = Contributor):
    return success_response(await governance.match_documents(item_id, payload.file_names, user))


@router.post("/bases/{item_id}/documents/file", summary="登记上传的文件并自动提交审核或发布")
async def create_file_document(item_id: UUID, payload: FileDocumentCreate, user: AuthenticatedUser = Contributor):
    return success_response(await governance.create_document(
        item_id, payload, user, from_file=True, folder_id=payload.folder_id, submit_on_upload=True,
    ))


@router.post("/bases/{item_id}/documents/upload", summary="上传原件并保存为待送审的 ERP 文件草稿")
async def upload_file_document(
    item_id: UUID,
    payload: FileDocumentUpload | FileDocumentUploadBind,
    user: AuthenticatedUser = Contributor,
):
    if isinstance(payload, FileDocumentUploadBind):
        return success_response(await governance.upload_document_from_file(
            item_id, payload.uploaded_file_id, payload.expected_sha256, user,
        ))
    return success_response(await governance.upload_document(item_id, payload, user))


@router.patch("/documents/{item_id}")
async def update_document(item_id: UUID, payload: DocumentUpdate, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.update_document(item_id, payload, user))


@router.delete("/documents/{item_id}", summary="人工同步删除 WeKnora 文档及历史原件，保留 ERP 版本记录")
async def delete_document(item_id: UUID, user: AuthenticatedUser = Contributor):
    await service.remove(item_id, user, KbDocument, service.AUTHORIZATION)
    return success_response({})


@router.get("/subjects")
async def subjects(user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.subjects(user))


@router.get("/documents/{item_id}/edit", summary="读取知识文档编辑原文，仅管理界面使用")
async def document_editor(item_id: UUID, user: AuthenticatedUser = Contributor):
    return success_response(await service.document_editor(item_id, user))


@router.put("/documents/{item_id}/edit", summary="保存 ERP 在线文档草稿，不修改 WeKnora 或旧版可读状态")
async def edit_document(item_id: UUID, payload: DocumentEdit, user: AuthenticatedUser = Contributor):
    return success_response(await service.edit_document(item_id, payload, user))


@router.get("/grants")
async def grants(document_id: UUID | None = None, knowledge_base_id: UUID | None = None, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.grants(user, document_id, knowledge_base_id))


@router.get("/documents/{item_id}/versions", summary="人工查看完整版本、审核记录和发布状态")
async def versions(item_id: UUID, user: AuthenticatedUser = Contributor):
    return success_response(await governance.history(item_id, user))


@router.get("/versions/{item_id}/document", summary="定位可查看的知识文档版本")
async def version_document(item_id: UUID, user: AuthenticatedUser = Contributor):
    return success_response(await governance.version_document(item_id, user))


@router.get("/documents/{item_id}", summary="读取已鉴权的知识文档元数据，不返回正文")
async def document_metadata(item_id: UUID, user: AuthenticatedUser = Contributor):
    return success_response(await service.document_metadata(item_id, user))


@router.get("/documents/{item_id}/read-access", summary="人工核对文档当前有效的用户、角色读取许可及继承来源")
async def document_read_access(item_id: UUID, user: AuthenticatedUser = Contributor):
    return success_response(await service.document_read_access(item_id, user))


@router.get("/documents/{item_id}/access-check", summary="人工逐项检查指定用户的 ERP 读取条件，不返回正文")
async def document_access_check(item_id: UUID, subject_user_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    from .access_check import check
    return success_response(await check(item_id, subject_user_id, user))


@router.post("/version-status", summary="查询知识文档的版本编号、并发令牌和审核发布进度，不返回草稿正文")
async def version_status(payload: VersionStatusRequest, user: AuthenticatedUser = Contributor):
    return success_response(await governance.status(payload.document_id, user))


@router.get("/bases/{item_id}/governance", summary="人工查看知识库贡献、管理许可与审核配置")
async def base_governance(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    from .contribution import base_governance
    return success_response(await base_governance(item_id, user))


@router.put("/bases/{item_id}/governance", summary="人工指定知识库审核流程")
async def configure_base_governance(item_id: UUID, payload: BaseGovernanceWrite, user: AuthenticatedUser = AuthorizationManager):
    from .contribution import base_governance
    return success_response(await base_governance(item_id, user, payload=payload))


@router.post("/bases/{item_id}/operation-grants", summary="人工配置知识库贡献或管理许可（管理许可包含读取与编辑）")
async def create_operation_grant(
    item_id: UUID,
    payload: BaseGrantWrite | Annotated[list[BaseGrantWrite], Field(min_length=1, max_length=150)],
    user: AuthenticatedUser = AuthorizationManager,
):
    from .contribution import base_governance
    return success_response(await base_governance(item_id, user, grants=payload if isinstance(payload, list) else [payload]))


@router.delete("/bases/{item_id}/operation-grants/{grant_id}", summary="人工撤销知识库操作许可")
async def delete_operation_grant(item_id: UUID, grant_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    from .contribution import base_governance
    return success_response(await base_governance(item_id, user, revoke_id=grant_id))


@router.post("/versions/{item_id}/restore", summary="以旧版正文或原件建立恢复草稿，重新人工审核后生效")
async def restore_version(item_id: UUID, payload: VersionRestore, user: AuthenticatedUser = Contributor):
    from .markdown_versions import restore
    return success_response(await restore(item_id, payload, user))


@router.post("/documents/{item_id}/archive-markdown", summary="人工归档当前完整 Markdown 正文并纳管")
async def archive_markdown(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    from .markdown_versions import archive
    return success_response(await archive(item_id, user))


@router.post("/documents/{item_id}/import-external", summary="人工将同一引擎文档的外部修订导入待审核草稿")
async def import_external(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    from .markdown_versions import import_external
    return success_response(await import_external(item_id, user))


@router.post("/documents/{item_id}/convert-markdown", summary="将已上传 Markdown 原件显式导入在线文档草稿")
async def convert_markdown(item_id: UUID, user: AuthenticatedUser = Contributor):
    from .markdown_versions import convert_file
    return success_response(await convert_file(item_id, user))


@router.get("/documents/{item_id}/review-requirements", summary="人工读取审核要求；免审批文档返回免审标记")
async def review_requirements(item_id: UUID, user: AuthenticatedUser = Contributor):
    from app.framework.db.session import get_session_context
    from app.modules.workflow.runtime.service import workflow_runtime_service
    async with get_session_context() as session:
        permission = service.contribution_permission(user)
        document = await service.get(session, service.KbDocument, item_id, user, permission)
        base = await service.get(session, KbKnowledgeBase, document.knowledge_base_id, user, permission)
        if not await governance.requires_review(session, document, base):
            return success_response({"requires_review": False})
    return success_response(await workflow_runtime_service.start_requirements(
        business_type_code=governance.BUSINESS_TYPE, org_id=base.org_id, definition_id=base.review_definition_id))


@router.get("/bases/{item_id}/upload-review-requirements", summary="查询上传时需选择的审批流程人员")
async def upload_review_requirements(item_id: UUID, user: AuthenticatedUser = Contributor):
    return success_response(await governance.upload_review_requirements(item_id, user))


@router.post("/versions/{item_id}/submit", summary="确认提交并冻结正文：免审文档排队发布，其他知识走审核")
async def submit_version(item_id: UUID, payload: VersionSubmit, user: AuthenticatedUser = Contributor):
    return success_response(await governance.submit(item_id, payload, user))


@router.post("/versions/{item_id}/prepare-business", summary="人工将不可变业务归档转为送审状态，沿用原版本")
async def prepare_business_version(item_id: UUID, user: AuthenticatedUser = Contributor):
    from .business_documents import prepare_snapshot
    from app.framework.db.session import get_session_context
    async with get_session_context() as session:
        result = await prepare_snapshot(session, user, item_id)
        await session.commit()
        return success_response(result)


@router.post("/versions/{item_id}/discard", summary="人工撤销未提交草稿，保留历史记录")
async def discard_version(item_id: UUID, payload: VersionAction, user: AuthenticatedUser = Contributor):
    return success_response(await governance.discard(item_id, payload, user))


@router.post("/documents/{item_id}/file-version", summary="登记替代原件并自动提交，保持旧版可读")
async def file_version(item_id: UUID, payload: FileDocumentRevision, user: AuthenticatedUser = Contributor):
    return success_response(await governance.save_file_revision(item_id, payload, user, submit_on_upload=True))


@router.post("/versions/{item_id}/publish", summary="人工重试已获发布资格的版本，岗位贡献者仅处理本人免审任务")
async def publish_version(item_id: UUID, payload: VersionPublish, user: AuthenticatedUser = Depends(require_any_permissions([governance.PUBLISH, service.AUTHORIZATION, service.CONTRIBUTE]))):
    return success_response(await governance.request_publish(item_id, payload, user))


@router.post("/versions/{item_id}/overwrite-remote", summary="人工标记草稿或待发布版本在发布时强制覆盖远端文档")
async def mark_version_overwrite_remote(item_id: UUID, payload: VersionPublish, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await governance.set_version_force_overwrite(item_id, payload, user))


@router.post("/versions/{item_id}/withdraw-approval", summary="人工撤销未发布版本的批准，保留审核历史并阻止发布生效")
async def withdraw_approval(item_id: UUID, payload: VersionWithdrawal, user: AuthenticatedUser = Depends(require_permissions([governance.REVIEW]))):
    return success_response(await governance.withdraw_approval(item_id, payload, user))


@router.post("/versions/{item_id}/reconcile", summary="人工核对写入结果不确定的发布任务，严格校验原文档更新或新建文档来源")
async def reconcile_version(item_id: UUID, payload: PublicationReconcile, user: AuthenticatedUser = Depends(require_any_permissions([governance.PUBLISH, service.AUTHORIZATION, service.CONTRIBUTE]))):
    return success_response(await publication.reconcile(item_id, payload, user))


@router.post("/grants")
async def grant(payload: GrantWrite, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.write_grant(payload, user))


@router.delete("/grants/{item_id}")
async def revoke_grant(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    await service.remove(item_id, user, KbReadGrant, service.AUTHORIZATION)
    return success_response({})


@router.post("/grants/batch", summary="批量管理整库或文档读取许可；撤销文档直接许可不影响继承许可")
async def batch_grants(payload: GrantBatch, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.batch_grants(payload, user))


@router.post("/search", summary="在当前用户已获授权的文档内检索知识")
async def search(payload: SearchRequest, user: AuthenticatedUser = ReaderOrPersonal):
    return success_response(await service.search(payload, user))


@router.get("/documents/{item_id}/markdown", summary="人工读取已授权文档的完整正式 Markdown，不返回草稿或检索分块")
async def published_markdown(item_id: UUID, user: AuthenticatedUser = Reader):
    return success_response(await service.read_published_markdown(item_id, user))


@router.get("/documents/{item_id}/content")
async def read_document(item_id: UUID, page: int = Query(default=1, ge=1, le=10000), page_size: int = Query(default=10, ge=1, le=20), user: AuthenticatedUser = Reader):
    return success_response(await service.read_document(item_id, user, page, page_size, human_preview=True))


@router.post("/read", summary="读取当前用户已获授权的知识文档正文")
async def read_for_harness(payload: ReadRequest, user: AuthenticatedUser = ReaderOrPersonal):
    return success_response(await service.read_document(
        payload.document_id, user, payload.page, payload.page_size,
        source_hash_snapshot=payload.source_hash_snapshot, chunk_no=payload.chunk_no,
        scope=payload.scope,
    ))


@router.get("/bases/{item_id}/position-members", summary="人工查看知识库当前岗位继承账号，不新增手动授权")
async def position_members(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    from .positions import members
    return success_response(await members(item_id, user))


@router.get("/bases/{item_id}/business-members", summary="人工查看知识库由项目协作等业务动态关联的成员与权限")
async def business_members(item_id: UUID, user: AuthenticatedUser = AuthorizationManager):
    return success_response(await service.base_business_members(item_id, user))
