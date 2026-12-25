import { http } from "@/utils/http";
import type { WorkflowStarterChoices, WorkflowStartRequirements } from "@/api/workflowRuntime";

export type KnowledgeAccessCheck = {
  checks: { label: string; passed: boolean }[];
  can_request_retrieval: boolean;
  message: string;
};
export const checkKnowledgeAccess = (documentId: string, userId: string) =>
  http.request<{ code: number; data: KnowledgeAccessCheck; message: string }>(
    "get",
    `/api/knowledge/documents/${documentId}/access-check`,
    { params: { subject_user_id: userId } },
  );

type Reply<T> = { code: number; message: string; data: T };

export type Connection = {
  id: string;
  org_id: string;
  connection_name: string;
  base_url: string;
  credential_binding_id: string;
  weknora_tenant_no: string | null;
  weknora_rerank_model_no: string | null;
  weknora_vision_model_no: string | null;
  weknora_embedding_model_no: string | null;
  weknora_summary_model_no: string | null;
  is_question_generation_enabled?: boolean;
  question_generation_count?: number;
  is_active: boolean;
  updated_at: string;
};
export type Credential = {
  id: string;
  org_id: string;
  name: string;
  origin: string;
  weknora_tenant_no: string | null;
};
export type Base = {
  id: string;
  org_id: string;
  connection_id: string;
  weknora_base_no: string;
  knowledge_base_name: string;
  owner_key: string | null;
  owner_entity_id: string | null;
  is_active: boolean;
  is_review_exempt: boolean;
  review_definition_id?: string | null;
  can_manage?: boolean;
  can_contribute?: boolean;
};
export type Document = {
  id: string;
  org_id: string;
  knowledge_base_id: string;
  folder_id?: string | null;
  knowledge_base_name?: string;
  created_by_name?: string | null;
  document_name: string;
  weknora_knowledge_no: string | null;
  source_hash_snapshot: string;
  is_model_safe: boolean;
  is_active: boolean;
  owner_key?: string | null;
  engine_status?:
    "ready" | "missing" | "unavailable" | "unknown" | "unpublished";
  is_managed_markdown: boolean;
  has_external_changes: boolean;
  document_type: "manual" | "file" | "url" | "unknown";
  can_edit: boolean;
  can_contribute?: boolean;
  edit_unavailable_reason?: string;
  can_delete?: boolean;
  delete_unavailable_reason?: string;
  latest_version_id?: string;
  latest_version_no?: number;
  published_version_no?: number | null;
  published_version_id?: string | null;
  version_status_code?: string;
  publish_status_code?: string;
  is_engine_baseline?: boolean;
  is_base_permissions_inherited: boolean;
  read_access?: DocumentReadAccess | null;
};
export type DocumentReadAccess = {
  requires_review?: boolean;
  document_id: string;
  is_base_permissions_inherited: boolean;
  has_read_grants: boolean;
  subjects: {
    subject_type: "user" | "role" | "department" | "position";
    subject_id: string;
    subject_name: string;
    grant_source: "base" | "document" | "creator";
  }[];
};
export type Grant = {
  id: string;
  document_id: string | null;
  knowledge_base_id: string | null;
  is_inherited?: boolean;
  user_id: string | null;
  role_id: string | null;
  department_id: string | null;
  is_active: boolean;
};
export type Subject = { id: string; label: string };
export type DocumentEditor = {
  document_name: string;
  content: string | null;
  source_hash_snapshot: string;
  change_reason?: string;
  force_overwrite_remote?: boolean;
};

export type DocumentVersion = {
  can_manage_publication?: boolean;
  reviewed_by?: string | null;
  id: string;
  org_id: string;
  document_id: string;
  version_no: number;
  restored_from_version_id?: string | null;
  is_business_generated?: boolean;
  document_name: string;
  source_kind_key: "manual" | "file" | "url";
  is_engine_baseline: boolean;
  content: string | null;
  file_id: string | null;
  file_hash_snapshot?: string | null;
  change_reason: string;
  content_hash_snapshot: string;
  status_code: string;
  publish_status_code: string;
  publication_error: string | null;
  reviewed_at: string | null;
  reviewed_by_name?: string | null;
  review_comment: string | null;
  withdrawal_reason?: string | null;
  published_at: string | null;
  weknora_knowledge_no?: string | null;
};

export type BaseOperationGrant = {
  id: string;
  operation_key: "contribute" | "manage";
  user_id: string | null;
  role_id: string | null;
  department_id: string | null;
  is_creator_grant?: boolean;
};
export type BaseGovernance = {
  review_definition_id: string | null;
  review_definitions: { id: string; name: string }[];
  grants: BaseOperationGrant[];
};
export const getBaseGovernance = (id: string) =>
  http.request<Reply<BaseGovernance>>("get", `${root}/bases/${id}/governance`);
export const saveBaseGovernance = (
  id: string,
  review_definition_id: string | null,
) =>
  http.request<Reply<BaseGovernance>>("put", `${root}/bases/${id}/governance`, {
    data: { review_definition_id },
  });
export const addBaseOperationGrants = (
  id: string,
  data: Omit<BaseOperationGrant, "id" | "is_creator_grant">[],
) =>
  http.request<Reply<BaseGovernance>>(
    "post",
    `${root}/bases/${id}/operation-grants`,
    { data },
  );
export const removeBaseOperationGrant = (id: string, grant: string) =>
  http.request<Reply<BaseGovernance>>(
    "delete",
    `${root}/bases/${id}/operation-grants/${grant}`,
  );
export const restoreDocumentVersion = (
  row: DocumentVersion,
  document: Document,
  reason: string,
) =>
  http.request<Reply<{ version_id: string; version_no: number }>>(
    "post",
    `${root}/versions/${row.id}/restore`,
    {
      data: {
        content_hash_snapshot: row.content_hash_snapshot,
        base_source_hash_snapshot: document.source_hash_snapshot,
        reason,
      },
    },
  );
export const archiveMarkdown = (id: string) =>
  http.request<Reply<object>>(
    "post",
    `${root}/documents/${id}/archive-markdown`,
  );
export const importExternalMarkdown = (id: string) =>
  http.request<Reply<object>>(
    "post",
    `${root}/documents/${id}/import-external`,
  );
export const convertMarkdownFile = (id: string) =>
  http.request<Reply<object>>(
    "post",
    `${root}/documents/${id}/convert-markdown`,
  );
export const getKnowledgeReviewRequirements = (id: string) =>
  http.request<
    Reply<import("@/api/workflowRuntime").WorkflowStartRequirements>
  >("get", `${root}/documents/${id}/review-requirements`);

export const getKnowledgeUploadReviewRequirements = (baseId: string) =>
  http.request<Reply<WorkflowStartRequirements | null>>(
    "get", `${root}/bases/${baseId}/upload-review-requirements`,
  );

export const listDocumentVersions = (id: string) =>
  http.request<Reply<DocumentVersion[]>>(
    "get",
    `${root}/documents/${id}/versions`,
  );
export const getDocumentReadAccess = (id: string) =>
  http.request<Reply<DocumentReadAccess>>(
    "get",
    `${root}/documents/${id}/read-access`,
  );
export const submitDocumentVersion = (
  row: DocumentVersion,
  starterChoices: Record<string, string[]>,
) =>
  http.request<Reply<object>>("post", `${root}/versions/${row.id}/submit`, {
    data: {
      content_hash_snapshot: row.content_hash_snapshot,
      starter_choices: starterChoices,
    },
  });
export const setVersionOverwriteRemote = (
  row: DocumentVersion,
  forceOverwriteRemote: boolean,
) =>
  http.request<Reply<{ version_id: string; force_overwrite_remote: boolean }>>(
    "post",
    `${root}/versions/${row.id}/overwrite-remote`,
    {
      data: {
        content_hash_snapshot: row.content_hash_snapshot,
        force_overwrite_remote: forceOverwriteRemote,
      },
    },
  );
export const publishDocumentVersion = (
  row: DocumentVersion,
  forceOverwriteRemote = false,
) =>
  http.request<Reply<object>>("post", `${root}/versions/${row.id}/publish`, {
    data: {
      content_hash_snapshot: row.content_hash_snapshot,
      ...(forceOverwriteRemote ? { force_overwrite_remote: true } : {}),
    },
  });
export const discardDocumentVersion = (row: DocumentVersion) =>
  http.request<Reply<object>>("post", `${root}/versions/${row.id}/discard`, {
    data: { content_hash_snapshot: row.content_hash_snapshot },
  });

export const withdrawVersionApproval = (row: DocumentVersion, reason: string) =>
  http.request<Reply<object>>(
    "post",
    `${root}/versions/${row.id}/withdraw-approval`,
    { data: { content_hash_snapshot: row.content_hash_snapshot, reason } },
  );
export type FileSubmission = {
  status_code: "draft" | "review" | "approved";
  publish_status_code?: string | null;
  submission_error?: string | null;
};
export type DocumentMatchCandidate = {
  document_id: string;
  document_name: string;
  folder_id?: string | null;
  folder_path: string;
  document_type: "file" | "manual";
  current_version_no: number;
  version_status_code: string;
  publish_status_code?: string;
  base_source_hash_snapshot: string;
  can_revise: boolean;
  conflict_reason: string | null;
};
export type DocumentMatchResult = {
  base_id: string;
  knowledge_base_name: string;
  items: { file_name: string; matches: DocumentMatchCandidate[] }[];
};
export const matchKnowledgeDocuments = (baseId: string, fileNames: string[]) =>
  http.request<Reply<DocumentMatchResult>>(
    "post",
    `${root}/bases/${baseId}/match-documents`,
    { data: { file_names: fileNames } },
  );
export const createFileRevision = (
  row: Pick<Document, "id" | "source_hash_snapshot">,
  fileId: string,
  starterChoices: WorkflowStarterChoices,
) =>
  http.request<Reply<FileSubmission>>(
    "post",
    `${root}/documents/${row.id}/file-version`,
    {
      timeout: 120000,
      data: {
        file_id: fileId,
        base_source_hash_snapshot: row.source_hash_snapshot,
        starter_choices: starterChoices,
      },
    },
  );
export const reconcileDocumentVersion = (
  row: DocumentVersion,
  externalNo?: string,
) =>
  http.request<
    Reply<{
      version_id: string;
      publish_status_code: string;
      publication_error?: string | null;
    }>
  >(
    "post",
    `${root}/versions/${row.id}/reconcile`,
    {
      data: {
        content_hash_snapshot: row.content_hash_snapshot,
        weknora_knowledge_no: externalNo,
      },
      timeout: 60000,
    },
  );
export type EngineModel = {
  external_no: string;
  name: string;
  type: "Embedding" | "KnowledgeQA" | "VLLM";
  display_name?: string;
  supports_vision?: boolean;
  is_default?: boolean;
};
export type NewKnowledgeBase = {
  connection_id: string;
  knowledge_base_name: string;
  description: string;
  embedding_model_no: string;
  summary_model_no: string | null;
  chunk_size: number;
  chunk_overlap: number;
  is_review_exempt: boolean;
};
export type KnowledgeBaseEditor = {
  knowledge_base_name: string;
  description: string;
  source_hash_snapshot: string;
  is_active: boolean;
  is_review_exempt: boolean;
  embedding_model_no?: string;
  summary_model_no?: string;
  vision_model_no?: string;
  is_vision_enabled?: boolean;
  default_vision_model_no?: string | null;
  can_change_embedding?: boolean;
};
export type ConnectionModelOptions = {
  rerank_models: { external_no: string; name: string }[];
  vision_models: EngineModel[];
  embedding_models: EngineModel[];
  summary_models: EngineModel[];
};
export type Inspection = ConnectionModelOptions & {
  version: string;
  knowledge_bases: { external_no: string; name: string }[];
};
export type Hit = {
  chunk_no: string | null;
  document_id: string;
  document_name: string;
  source_hash_snapshot: string;
  chunk_index: number | null;
  content: string;
  truncated: boolean;
  score: number;
};
export type SearchResult = {
  results: Hit[];
  recall_state: string;
  diagnostics: {
    applied: boolean;
    outcome: string;
    candidate_count?: number;
    result_count?: number;
  }[];
};
const root = "/api/knowledge";

export const listConnections = () =>
  http.request<Reply<Connection[]>>("get", `${root}/connections`);
export type ConnectionSetupOptions = {
  encryption_ready: boolean;
  schema_ready: boolean;
  allowed_origins: string[];
};
type WeKnoraConnectionAccess = {
  org_id: string | null;
  base_url: string;
  api_key: string | null;
  weknora_tenant_no: string | null;
};
export type WeKnoraConfiguration = WeKnoraConnectionAccess & {
  connection_name: string;
  weknora_rerank_model_no: string | null;
  weknora_vision_model_no: string | null;
  weknora_embedding_model_no: string | null;
  weknora_summary_model_no: string | null;
  is_question_generation_enabled?: boolean;
  question_generation_count?: number;
  is_active: boolean;
};
export const getConnectionSetup = () =>
  http.request<Reply<ConnectionSetupOptions>>(
    "get",
    `${root}/connection-setup`,
  );
export const configureWeKnora = (data: WeKnoraConfiguration, id?: string) =>
  http.request<Reply<{ connection: Connection; inspection: Inspection }>>(
    id ? "put" : "post",
    `${root}/connections${id ? `/${id}` : ""}/configure`,
    { data, timeout: 90000 },
  );
export const listCredentials = () =>
  http.request<Reply<Credential[]>>("get", `${root}/credentials`);
export const saveConnection = (
  data: Pick<
    Connection,
    | "connection_name"
    | "credential_binding_id"
    | "weknora_rerank_model_no"
    | "is_active"
  > & Partial<Pick<Connection, "weknora_vision_model_no" | "weknora_embedding_model_no" | "weknora_summary_model_no">>
    & { org_id: string | null },
  id?: string,
) =>
  http.request<Reply<Connection>>(
    id ? "put" : "post",
    `${root}/connections${id ? `/${id}` : ""}`,
    { data },
  );
export const testConnection = (id: string) =>
  http.request<Reply<Inspection>>("post", `${root}/connections/${id}/test`);
export const previewConnectionModels = (data: WeKnoraConnectionAccess, id?: string) =>
  http.request<Reply<ConnectionModelOptions>>("post", `${root}/connections/preview-models`, {
    data,
    params: id ? { item_id: id } : undefined,
    timeout: 30000,
  });
export type ConnectionBackfillResult = {
  total: number;
  updated: number;
  skipped: number;
  synced_descriptions: number;
  errors: { knowledge_base_id: string; knowledge_base_name: string; message: string }[];
  is_question_generation_enabled: boolean;
  question_generation_count: number;
};
export const applyConnectionDefaults = (id: string) =>
  http.request<Reply<ConnectionBackfillResult>>(
    "post",
    `${root}/connections/${id}/apply-defaults`,
    { timeout: 180000 },
  );
export const deleteConnection = (id: string) =>
  http.request<Reply<object>>("delete", `${root}/connections/${id}`);
export const listBases = (knowledgeBaseId?: string) =>
  http.request<Reply<Base[]>>("get", `${root}/bases`, { params: { knowledge_base_id: knowledgeBaseId } });
export const getBaseCatalog = (id: string) =>
  http.request<Reply<{ external_no: string; name: string }[]>>(
    "get",
    `${root}/connections/${id}/catalog`,
  );
export const createBase = (
  data: Pick<Base, "connection_id" | "weknora_base_no" | "knowledge_base_name"> & { is_review_exempt?: boolean },
) =>
  http.request<
    Reply<
      Base & {
        directory_sync: {
          document_count: number;
          baseline_count: number;
          requires_confirmation: number;
        };
      }
    >
  >("post", `${root}/bases`, { data, timeout: 150000 });
export const getBaseModels = (id: string) =>
  http.request<Reply<EngineModel[]>>("get", `${root}/connections/${id}/models`);
export const createEngineBase = (data: NewKnowledgeBase) =>
  http.request<Reply<Base>>("post", `${root}/bases/create`, { data });
export const getBaseEditor = (id: string) =>
  http.request<Reply<KnowledgeBaseEditor>>("get", `${root}/bases/${id}/edit`);
export const saveBaseEditor = (id: string, data: KnowledgeBaseEditor) =>
  http.request<Reply<Base>>("put", `${root}/bases/${id}`, { data });
export const syncBase = (id: string) =>
  http.request<
    Reply<{
      document_count: number;
      baseline_count: number;
      requires_confirmation: number;
    }>
  >("post", `${root}/bases/${id}/sync`);
export const deleteBase = (id: string) =>
  http.request<Reply<object>>("delete", `${root}/bases/${id}`, {
    timeout: 120000,
  });
export const listDocuments = (id?: string) =>
  http.request<Reply<Document[]>>("get", `${root}/documents`, {
    params: { knowledge_base_id: id },
    timeout: 120000,
  });
export const listDocumentPage = (params: {
  knowledge_base_id?: string;
  folder_id?: string;
  query: string;
  page: number;
  page_size: number;
}) =>
  http.request<Reply<{ items: Document[]; total: number }>>(
    "get",
    `${root}/document-page`,
    { params, timeout: 120000 },
  );
export const createManualDocument = (
  baseId: string,
  { folder_id, ...data }: { document_name: string; content: string; change_reason?: string; folder_id?: string },
) =>
  http.request<Reply<Document>>(
    "post",
    `${root}/bases/${baseId}${folder_id ? `/folders/${folder_id}` : ""}/documents/manual`,
    { data, timeout: 90000 },
  );
export const importFileDocument = (baseId: string, fileId: string, folderId: string | undefined, starterChoices: WorkflowStarterChoices) =>
  http.request<Reply<Document & Pick<FileSubmission, "submission_error">>>(
    "post",
    `${root}/bases/${baseId}/documents/file`,
    { data: { file_id: fileId, folder_id: folderId, starter_choices: starterChoices }, timeout: 120000 },
  );
export type KnowledgeFolder = {
  id: string;
  parent_id: string | null;
  folder_name: string;
  created_by_name?: string | null;
};
export type KnowledgeRootFolder = KnowledgeFolder & {
  knowledge_base_id: string;
  knowledge_base_name: string;
};

export const listKnowledgeRootFolders = () =>
  http.request<Reply<KnowledgeRootFolder[]>>("get", `${root}/folders`);

export const listKnowledgeFolders = (baseId: string) =>
  http.request<Reply<KnowledgeFolder[]>>("get", `${root}/bases/${baseId}/folders`);

export const previewKnowledgeFolderDeletion = (baseId: string, folderId: string) =>
  http.request<Reply<{ document_count: number }>>("get", `${root}/bases/${baseId}/folders/${folderId}/documents/deletion-preview`);

export const clearKnowledgeFolder = (baseId: string, folderId: string, expectedCount: number) =>
  http.request<Reply<{ document_count: number }>>("delete", `${root}/bases/${baseId}/folders/${folderId}/documents`, {
    params: { expected_count: expectedCount },
  });

export const createKnowledgeFolder = (baseId: string, folderName: string, parentId?: string) =>
  http.request<Reply<{ id: string }>>("post", `${root}/bases/${baseId}/folders`, {
    data: { folder_name: folderName, parent_id: parentId },
  });

export const importKnowledgeFolder = (baseId: string, data: {
  parent_id?: string;
  directories: string[];
  files: { file_id: string; folder_path: string }[];
  starter_choices: WorkflowStarterChoices;
}) =>
  http.request<Reply<{
    document_count: number;
    folder_ids: Record<string, string>;
    submission_counts: Record<FileSubmission["status_code"], number>;
    submission_error: string | null;
  }>>("post", `${root}/bases/${baseId}/folders/import`, {
    data,
    timeout: 600000,
  });

export const moveKnowledgeDocuments = (baseId: string, documentIds: string[], folderId: string | null) =>
  http.request<Reply<{ document_count: number }>>("post", `${root}/bases/${baseId}/folders/move-documents`, {
    data: { document_ids: documentIds, folder_id: folderId },
    timeout: 120000,
  });
export const updateDocument = (
  id: string,
  data: Pick<Document, "is_active" | "is_model_safe">,
) =>
  http.request<Reply<Document>>("patch", `${root}/documents/${id}`, { data });
export const deleteDocument = (id: string) =>
  http.request<Reply<unknown>>("delete", `${root}/documents/${id}`, {
    timeout: 120000,
  });
export const getDocumentEditor = (id: string) =>
  http.request<Reply<DocumentEditor>>("get", `${root}/documents/${id}/edit`, {
    timeout: 60000,
  });
export const saveDocumentEditor = (id: string, data: DocumentEditor) =>
  http.request<
    Reply<{ version_id: string; version_no: number; status_code: string }>
  >("put", `${root}/documents/${id}/edit`, {
    data,
    timeout: 90000,
  });
export const listSubjects = () =>
  http.request<
    Reply<{ users: Subject[]; roles: Subject[]; departments: Subject[] }>
  >("get", `${root}/subjects`);
export const listGrants = (target: {
  document_id?: string;
  knowledge_base_id?: string;
}) =>
  http.request<Reply<Grant[]>>("get", `${root}/grants`, {
    params: target,
  });
export const createGrant = (data: {
  document_id?: string;
  knowledge_base_id?: string;
  user_id?: string;
  role_id?: string;
}) => http.request<Reply<Grant>>("post", `${root}/grants`, { data });
export const deleteGrant = (id: string) =>
  http.request<Reply<object>>("delete", `${root}/grants/${id}`);
export const batchReadGrants = (data: {
  document_ids?: string[];
  knowledge_base_id?: string;
  user_ids: string[];
  role_ids: string[];
  department_ids?: string[];
  action: "grant" | "revoke";
}) =>
  http.request<Reply<{ document_count: number; changed_count: number }>>(
    "post",
    `${root}/grants/batch`,
    { data },
  );
export const setDocumentInheritance = (
  document_ids: string[],
  is_base_permissions_inherited: boolean,
) =>
  http.request<Reply<{ document_count: number }>>(
    "post",
    `${root}/documents/inheritance`,
    {
      data: { document_ids, is_base_permissions_inherited },
    },
  );
export const searchKnowledge = (query: string, documentIds?: string[]) =>
  http.request<Reply<SearchResult>>("post", `${root}/search`, {
    data: { query, document_ids: documentIds },
  });
export const readPublishedMarkdown = (id: string) =>
  http.request<Reply<{
    document_id: string;
    document_name: string;
    version_no: number;
    content: string;
  }>>("get", `${root}/documents/${id}/markdown`);

export const readPublishedImageLink = (documentId: string) =>
  http.request<
    Reply<{
      id: string;
      document_id: string;
      file_name: string;
      name: string;
      content_type: string;
      file_kind: string;
      file_size: number;
      width?: number | null;
      height?: number | null;
      url: string;
    }>
  >("post", `${root}/material-library/shared-image-link`, {
    data: { document_id: documentId },
  });

export const readKnowledgeDocument = (id: string, page = 1) =>
  http.request<
    Reply<{
      document_name: string;
      page: number;
      page_size: number;
      total_chunks: number;
      chunks: {
        chunk_no?: string;
        chunk_index: number | null;
        content: string;
        truncated: boolean;
      }[];
    }>
  >("get", `${root}/documents/${id}/content`, {
    params: { page, page_size: 10 },
  });

export const prepareBusinessVersion = (id: string) =>
  http.request<Reply<{ version_id: string }>>(
    "post",
    `${root}/versions/${id}/prepare-business`,
  );
export const getKnowledgeDocument = (id: string) =>
  http.request<Reply<Document>>("get", `${root}/documents/${id}`);

export const getKnowledgeVersionDocument = (id: string) =>
  http.request<Reply<{ document_id: string }>>(
    "get",
    `${root}/versions/${id}/document`,
  );

export type PositionKnowledgeMember = {
  user_id: string;
  display_name: string;
  position_name: string;
};
export const listPositionKnowledgeMembers = (baseId: string) =>
  http.request<Reply<PositionKnowledgeMember[]>>(
    "get",
    `${root}/bases/${baseId}/position-members`,
  );

export type BusinessKnowledgeMember = {
  user_id: string;
  display_name: string;
  role_key: string;
  role_label: string;
  source_label: string;
  maintain_hint: string;
  permissions: Array<"read" | "contribute" | "manage">;
};
export type BusinessKnowledgeMembers = {
  is_managed_by_owner: boolean;
  owner_key: string | null;
  members: BusinessKnowledgeMember[];
};
export const listBusinessKnowledgeMembers = (baseId: string) =>
  http.request<Reply<BusinessKnowledgeMembers>>(
    "get",
    `${root}/bases/${baseId}/business-members`,
  );
