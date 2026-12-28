"""知识管理请求只接受 ERP 对象标识，检索调用不接受外部知识库/文档编号。"""

import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator, model_validator

from app.integrations.knowledge.weknora import MAX_MANUAL_CONTENT_CHARS


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def markdown_body(value: str) -> str:
    if not value.strip():
        raise ValueError("请输入 Markdown 正文")
    return value


# Markdown 的首行缩进与末尾换行属于正文，不沿用普通名称字段的自动 trim。
MarkdownBody = Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=MAX_MANUAL_CONTENT_CHARS), AfterValidator(markdown_body)]


class ConnectionDefaults(RequestModel):
    weknora_vision_model_no: str | None = Field(default=None, min_length=1, max_length=128)
    weknora_embedding_model_no: str | None = Field(default=None, min_length=1, max_length=128)
    weknora_summary_model_no: str | None = Field(default=None, min_length=1, max_length=128)
    is_question_generation_enabled: bool | None = None
    question_generation_count: int | None = Field(default=None, ge=1, le=10)


class ConnectionWrite(ConnectionDefaults):
    org_id: UUID | None = None
    connection_name: str = Field(min_length=1, max_length=128)
    credential_binding_id: UUID
    weknora_rerank_model_no: str | None = Field(default=None, min_length=1, max_length=128)
    is_active: bool = True


class ConnectionAccess(RequestModel):
    org_id: UUID | None = None
    base_url: str = Field(min_length=1, max_length=512)
    api_key: SecretStr | None = Field(default=None, repr=False)
    weknora_tenant_no: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,63}$")


class ConnectionSetup(ConnectionDefaults, ConnectionAccess):
    connection_name: str = Field(min_length=1, max_length=128)
    weknora_rerank_model_no: str | None = Field(default=None, min_length=1, max_length=128)
    is_active: bool = True


class KnowledgeBaseWrite(RequestModel):
    connection_id: UUID
    weknora_base_no: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    knowledge_base_name: str = Field(min_length=1, max_length=128)
    is_active: bool = True
    is_review_exempt: bool = False


class KnowledgeBaseCreate(RequestModel):
    connection_id: UUID
    knowledge_base_name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)
    embedding_model_no: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    summary_model_no: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    vision_model_no: str | None = Field(default=None, min_length=1, max_length=128)
    chunk_size: int = Field(default=512, ge=128, le=8192)
    chunk_overlap: int = Field(default=50, ge=0, le=4096)
    is_question_generation_enabled: bool = True
    question_generation_count: int = Field(default=3, ge=1, le=10)
    is_review_exempt: bool = False

    @model_validator(mode="after")
    def validate_overlap(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("分块重叠长度必须小于分块长度")
        return self


class KnowledgeBaseEdit(RequestModel):
    knowledge_base_name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    source_hash_snapshot: str = Field(pattern=r"^[0-9a-f]{64}$")
    is_active: bool | None = None
    is_review_exempt: bool | None = None
    embedding_model_no: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    summary_model_no: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    vision_model_no: str | None = Field(default=None, min_length=1, max_length=128)
    is_vision_enabled: bool | None = None


class DocumentUpdate(RequestModel):
    is_model_safe: bool
    is_active: bool

    @model_validator(mode="after")
    def require_model_approval(self):
        if self.is_active and not self.is_model_safe:
            raise ValueError("启用文档前须确认内容允许进入模型")
        return self


class GrantWrite(RequestModel):
    document_id: UUID | None = None
    knowledge_base_id: UUID | None = None
    user_id: UUID | None = None
    role_id: UUID | None = None
    department_id: UUID | None = None

    @model_validator(mode="after")
    def require_one_subject(self):
        if (self.document_id is None) == (self.knowledge_base_id is None):
            raise ValueError("文档与知识库必须且只能选择一项")
        if sum(value is not None for value in (self.user_id, self.role_id, self.department_id)) != 1:
            raise ValueError("用户、角色与部门必须且只能选择一项")
        return self


class GrantBatch(RequestModel):
    document_ids: list[UUID] = Field(default_factory=list, max_length=200)
    knowledge_base_id: UUID | None = None
    user_ids: list[UUID] = Field(default_factory=list, max_length=50)
    role_ids: list[UUID] = Field(default_factory=list, max_length=50)
    department_ids: list[UUID] = Field(default_factory=list, max_length=50)
    action: Literal["grant", "revoke"] = "grant"

    @model_validator(mode="after")
    def validate_batch(self):
        self.document_ids = list(dict.fromkeys(self.document_ids))
        self.user_ids = list(dict.fromkeys(self.user_ids))
        self.role_ids = list(dict.fromkeys(self.role_ids))
        self.department_ids = list(dict.fromkeys(self.department_ids))
        if bool(self.document_ids) == (self.knowledge_base_id is not None):
            raise ValueError("请选择一组文档或一个知识库")
        count = len(self.user_ids) + len(self.role_ids) + len(self.department_ids)
        if not count or max(1, len(self.document_ids)) * count > 2000:
            raise ValueError("请选择用户或角色，单次文档与授权对象组合不能超过 2000 项")
        return self


class DocumentInheritanceWrite(RequestModel):
    document_ids: list[UUID] = Field(min_length=1, max_length=200)
    is_base_permissions_inherited: bool


class DocumentReplacement(RequestModel):
    # 精确匹配时缩进、换行和空格都有意义；空替换文本表示删除该片段。
    before: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=MAX_MANUAL_CONTENT_CHARS)]
    after: Annotated[str, StringConstraints(strip_whitespace=False, max_length=MAX_MANUAL_CONTENT_CHARS)]


class DocumentEdit(RequestModel):
    document_name: str | None = Field(default=None, min_length=1, max_length=256)
    content: MarkdownBody | None = None
    replacements: list[DocumentReplacement] | None = Field(default=None, min_length=1, max_length=20)
    source_hash_snapshot: str = Field(pattern=r"^[0-9a-f]{64}$")
    change_reason: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_edit(self):
        if self.content is not None and self.replacements is not None:
            raise ValueError("完整正文与片段替换不能同时提交")
        if self.document_name is None and self.content is None and self.replacements is None:
            raise ValueError("请提供新标题、完整正文或待替换片段")
        return self


class ManualDocumentCreate(RequestModel):
    document_name: str = Field(min_length=1, max_length=256)
    content: MarkdownBody
    change_reason: str = Field(default="", max_length=2000)


class PositionMemoryRead(RequestModel):
    position_id: UUID


class PositionMemoryWrite(PositionMemoryRead):
    source_hash_snapshot: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    content: MarkdownBody | None = None
    replacements: list[DocumentReplacement] | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_change(self):
        if self.source_hash_snapshot is None:
            if self.content is None or self.replacements is not None:
                raise ValueError("首次建立岗位记忆须提供正文")
        elif self.replacements is None or self.content is not None:
            raise ValueError("已有岗位记忆只能按读取版本精确修订片段")
        return self


class UploadSubmission(RequestModel):
    starter_choices: dict[str, list[UUID]] | None = None


class FileDocumentCreate(UploadSubmission):
    file_id: UUID
    change_reason: str = Field(default="", max_length=2000)
    folder_id: UUID | None = None


FolderPath = Annotated[str, StringConstraints(strip_whitespace=False, max_length=1024)]


class FolderCreate(RequestModel):
    parent_id: UUID | None = None
    folder_name: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=255)]


class FolderImportFile(RequestModel):
    file_id: UUID
    folder_path: FolderPath


class FolderImport(UploadSubmission):
    parent_id: UUID | None = None
    directories: list[FolderPath] = Field(max_length=1000)
    files: list[FolderImportFile] = Field(max_length=200)


class FolderMove(RequestModel):
    folder_id: UUID | None
    document_ids: list[UUID] = Field(min_length=1, max_length=200)


class FileDocumentUpload(RequestModel):
    file_name: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=128)
    content_base64: str = Field(min_length=4, max_length=27962028)


class FileDocumentUploadBind(RequestModel):
    uploaded_file_id: UUID
    expected_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class FileDocumentRevision(UploadSubmission):
    file_id: UUID
    change_reason: str = Field(default="", max_length=2000)
    base_source_hash_snapshot: str = Field(pattern=r"^(|[0-9a-f]{64})$")


class VersionAction(RequestModel):
    content_hash_snapshot: str = Field(pattern=r"^[0-9a-f]{64}$")


class VersionPublish(VersionAction):
    force_overwrite_remote: bool = False


class VersionSubmit(VersionAction):
    starter_choices: dict[str, list[UUID]] | None = None


class VersionWithdrawal(VersionAction):
    reason: str = Field(min_length=1, max_length=2000)


class VersionRestore(VersionAction):
    base_source_hash_snapshot: str = Field(pattern=r"^(|[0-9a-f]{64})$")
    reason: str = Field(min_length=1, max_length=2000)


class BaseGrantWrite(RequestModel):
    operation_key: Literal["contribute", "manage"]
    user_id: UUID | None = None
    role_id: UUID | None = None
    department_id: UUID | None = None

    @model_validator(mode="after")
    def one_subject(self):
        if sum(value is not None for value in (self.user_id, self.role_id, self.department_id)) != 1:
            raise ValueError("用户、角色与部门必须且只能选择一项")
        return self


class BaseGovernanceWrite(RequestModel):
    review_definition_id: UUID | None = None


class PositionBindingWrite(RequestModel):
    knowledge_base_id: UUID | None
    overview_document_id: UUID | None = None
    is_active: bool = True


class PublicationReconcile(VersionAction):
    weknora_knowledge_no: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,128}$")


class VersionStatusRequest(RequestModel):
    document_id: UUID


class SearchRequest(RequestModel):
    query: str = Field(min_length=1, max_length=2000)
    document_ids: list[UUID] | None = Field(default=None, max_length=100)
    knowledge_base_ids: list[UUID] | None = Field(default=None, max_length=100)
    reference_union: bool = False
    include_personal: bool = False
    personal_file_ids: list[UUID] | None = Field(default=None, max_length=100)
    limit: int = Field(default=5, ge=1, le=12)

    @field_validator("query")
    @classmethod
    def nonempty_question(cls, value: str) -> str:
        if not re.search(r"\S", value):
            raise ValueError("请输入查询问题")
        return value


class ReadRequest(RequestModel):
    document_id: UUID
    scope: Literal["shared", "personal"] = "shared"
    page: int = Field(default=1, ge=1, le=10000)
    page_size: int = Field(default=10, ge=1, le=20)
    source_hash_snapshot: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    chunk_no: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,128}$")


class BaseOptionsRequest(RequestModel):
    query: str = Field(default="", max_length=256)
    offset: int = Field(default=0, ge=0, le=10000)
    limit: int = Field(default=20, ge=1, le=50)


class ReferenceOptionsRequest(RequestModel):
    query: str = Field(default="", max_length=256)
    include_personal: bool = True
    limit: int = Field(default=50, ge=1, le=50)


class SafeOutput(BaseModel):
    """Harness 明确批准的知识结果契约；额外字段丢弃，结构变化拒绝输出。"""

    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)


class BaseOption(SafeOutput):
    knowledge_base_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    knowledge_base_name: str = Field(max_length=128)


class BaseOptionsOutput(SafeOutput):
    bases: list[BaseOption] = Field(max_length=50)
    has_more: bool
    next_offset: int | None = Field(default=None, ge=0)


class ReferenceBaseOption(SafeOutput):
    scope: Literal["shared", "personal"]
    knowledge_base_id: str = Field(pattern=r"^(personal|[0-9a-f-]{36})$")
    knowledge_base_name: str = Field(max_length=128)


class ReferenceDocumentOption(SafeOutput):
    scope: Literal["shared", "personal"]
    document_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    document_name: str = Field(max_length=256)
    knowledge_base_name: str = Field(max_length=128)


class ReferenceOptionsOutput(SafeOutput):
    bases: list[ReferenceBaseOption] = Field(max_length=50)
    documents: list[ReferenceDocumentOption] = Field(max_length=50)


class CreatedDocumentOutput(SafeOutput):
    document_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    version_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    status_code: Literal["draft"]


class VersionStatusItem(SafeOutput):
    version_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    version_no: int = Field(ge=1)
    status_code: str = Field(pattern=r"^(generated|draft|review|approved|rejected|published|superseded)$")
    publish_status_code: str = Field(pattern=r"^(idle|queued|creating|indexing|complete|failed|uncertain)$")
    content_hash_snapshot: str = Field(pattern=r"^[0-9a-f]{64}$")


class VersionStatusOutput(SafeOutput):
    requires_review: bool = True
    document_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    knowledge_base_id: str | None = Field(default=None, pattern=r"^[0-9a-f-]{36}$")
    edit_token: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    versions: list[VersionStatusItem] = Field(max_length=50)


class KnowledgeChunk(SafeOutput):
    chunk_no: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,128}$")
    chunk_index: int | None
    content: str = Field(max_length=2000)
    truncated: bool


class KnowledgeHit(KnowledgeChunk):
    scope: Literal["shared", "personal"] = "shared"
    document_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    document_name: str = Field(max_length=256)
    source_hash_snapshot: str = Field(pattern=r"^[0-9a-f]{64}$")
    score: float


class RerankDiagnostic(SafeOutput):
    applied: bool
    outcome: str = Field(max_length=64, pattern=r"^[a-z_]+$")
    model_id: str | None = Field(default=None, max_length=128)
    model_source: str | None = Field(default=None, pattern=r"^(request|tenant|auto)$")
    threshold: float | None = None
    effective_threshold: float | None = None
    top_score: float | None = None
    candidate_count: int | None = Field(default=None, ge=0, le=100000)
    result_count: int | None = Field(default=None, ge=0, le=100000)


class SearchOutput(SafeOutput):
    results: list[KnowledgeHit] = Field(max_length=12)
    diagnostics: list[RerankDiagnostic] = Field(max_length=6)
    recall_state: str = Field(pattern=r"^(empty_authorized_scope|matched|no_confident_match)$")


class ContentOutput(SafeOutput):
    scope: Literal["shared", "personal"] = "shared"
    document_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    document_name: str = Field(max_length=256)
    source_hash_snapshot: str = Field(pattern=r"^[0-9a-f]{64}$")
    page: int = Field(ge=1, le=10000)
    page_size: int = Field(ge=1, le=20)
    total_chunks: int = Field(ge=0)
    chunks: list[KnowledgeChunk] = Field(max_length=20)
