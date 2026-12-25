<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ElMessage,
  ElMessageBox,
  type UploadFile,
  type UploadFiles,
  type UploadInstance,
  type UploadProps,
  genFileId,
} from "element-plus";
import {
  listConnections,
  getKnowledgeDocument,
  getKnowledgeVersionDocument,
  archiveMarkdown,
  importExternalMarkdown,
  convertMarkdownFile,
  listBases,
  getBaseCatalog,
  createBase,
  createEngineBase,
  getBaseModels,
  getBaseEditor,
  saveBaseEditor,
  deleteBase,
  syncBase,
  listDocumentPage,
  updateDocument,
  deleteDocument,
  getDocumentEditor,
  getDocumentReadAccess,
  getKnowledgeReviewRequirements,
  getKnowledgeUploadReviewRequirements,
  listDocumentVersions,
  submitDocumentVersion,
  setVersionOverwriteRemote,
  saveDocumentEditor,
  createManualDocument,
  createFileRevision,
  importFileDocument,
  matchKnowledgeDocuments,
  listKnowledgeFolders,
  listKnowledgeRootFolders,
  createKnowledgeFolder,
  clearKnowledgeFolder,
  previewKnowledgeFolderDeletion,
  importKnowledgeFolder,
  moveKnowledgeDocuments,
  setDocumentInheritance,
  type Connection,
  type Base,
  type Document,
  type DocumentMatchCandidate,
  type EngineModel,
  type KnowledgeFolder,
  type KnowledgeRootFolder,
} from "@plugins/knowledge/web/src/api/knowledge";
import { uploadFile } from "@/api/systemFile";
import ActionButton from "@/components/ActionButton/index.vue";
import WorkflowStarterSelector from "@/components/WorkflowStarterSelector/index.vue";
import type { WorkflowStartRequirements } from "@/api/workflowRuntime";
import { getHttpErrorMessage } from "@/utils/http";
import KnowledgeMarkdownEditor from "@/components/KnowledgeMarkdownEditor/index.vue";
import { hasPerms } from "@/utils/auth";
import DocumentValidation from "./DocumentValidation.vue";
import DocumentVersions from "./DocumentVersions.vue";
import ReadAuthorization from "./ReadAuthorization.vue";
import BaseReviewWorkflow from "./BaseReviewWorkflow.vue";
import { describeReadAccess } from "../readAccess";
import { directoryPicker, documentAccept, documentFile, readFolderImport } from "./folderImport";

defineOptions({ name: "KnowledgeLibrary" });
const props = defineProps<{ embedded?: boolean; knowledgeBaseId?: string }>();
const emit = defineEmits<{
  changed: [];
}>();
const route = useRoute();
const router = useRouter();
// 从业务页面进入时固定当前库，查询和重置均不扩大到其他库。
const scopedBaseId = computed(() => props.embedded
  ? props.knowledgeBaseId || ""
  : typeof route.query.knowledge_base_id === "string" ? route.query.knowledge_base_id : "");
const isBaseScoped = computed(() => props.embedded || !!scopedBaseId.value);
const loading = ref(false);
const canManage = computed(() => hasPerms("knowledge:authorization:manage"));
const reviewWorkflowDialog = ref<InstanceType<typeof BaseReviewWorkflow>>();
const validationDialog = ref<InstanceType<typeof DocumentValidation>>();
const versionDialog = ref<InstanceType<typeof DocumentVersions>>();
const uploadRevision = ref<Document>();
const versionLabels: Record<string, string> = {
  generated: "业务生成归档",
  draft: "草稿",
  review: "审核中",
  approved: "待发布 / 自动发布中",
  rejected: "已驳回 / 撤回",
  published: "已发布",
  superseded: "已被取代",
};
const editorFullscreen = ref(false);
const bases = ref<Base[]>([]);
const managedBases = computed(() =>
  bases.value.filter((row) => row.can_manage),
);
const managementQuery = ref("");
const filteredManagedBases = computed(() => {
  const query = managementQuery.value.trim().toLowerCase();
  return managedBases.value.filter(row =>
    row.knowledge_base_name.toLowerCase().includes(query),
  );
});
function canManageDocument(row: Pick<Document, "knowledge_base_id">) {
  return (
    canManage.value &&
    bases.value.some(
      (base) => base.id === row.knowledge_base_id && base.can_manage,
    )
  );
}
const connections = ref<Connection[]>([]);
const documents = ref<Document[]>([]);
const authorizationDialog = ref<InstanceType<typeof ReadAuthorization>>();
const documentQuery = ref("");
const documentPage = ref(1);
const documentPageSize = ref(20);
const documentTotal = ref(0);
const selectedBase = ref(scopedBaseId.value);
const documentBases = computed(() => isBaseScoped.value
  ? bases.value.filter(base => base.id === selectedBase.value)
  : bases.value);
const writableBases = computed(() => documentBases.value.filter(base => base.can_contribute));
const canCreateDocument = computed(() => writableBases.value.length > 0);
const canWriteFolders = computed(() => writableBases.value.some(base => base.id === selectedBase.value));
const folders = ref<KnowledgeFolder[]>([]);
const rootFolders = ref<KnowledgeRootFolder[]>([]);
const selectedFolder = ref("");
const folderBreadcrumbs = computed(() => {
  const byId = new Map(folders.value.map(folder => [folder.id, folder]));
  const path: KnowledgeFolder[] = [];
  let current = byId.get(selectedFolder.value);
  while (current) {
    path.unshift(current);
    current = current.parent_id ? byId.get(current.parent_id) : undefined;
  }
  return path;
});
const currentFolderName = computed(() => folderBreadcrumbs.value.at(-1)?.folder_name);
const childFolders = computed(() => {
  const baseId = selectedBase.value;
  if (!baseId) return rootFolders.value;
  const baseName = bases.value.find(base => base.id === baseId)?.knowledge_base_name || "";
  return folders.value
    .filter(folder => folder.parent_id === (selectedFolder.value || null))
    .map(folder => ({ ...folder, knowledge_base_id: baseId, knowledge_base_name: baseName }));
});
type FolderRow = {
  id: string;
  is_folder: true;
  document_name: string;
  knowledge_base_id: string;
  knowledge_base_name?: string;
  created_by_name?: string | null;
};
type LibraryRow = Document | FolderRow;
const selectedRows = ref<LibraryRow[]>([]);
const selectedFolders = computed(() => selectedRows.value.filter((row): row is FolderRow => "is_folder" in row));
const selectedDocuments = computed(() => selectedRows.value.filter((row): row is Document => !("is_folder" in row)));
const documentRows = computed(() => {
  if (documentPage.value !== 1) return documents.value;
  return [
    ...childFolders.value.map((folder): FolderRow => ({
      id: folder.id,
      is_folder: true,
      document_name: folder.folder_name,
      knowledge_base_id: folder.knowledge_base_id,
      knowledge_base_name: folder.knowledge_base_name,
      created_by_name: folder.created_by_name,
    })),
    ...documents.value,
  ];
});
type FolderNode = { value: string; label: string; children: FolderNode[] };
function buildFolderTree(items: KnowledgeFolder[]) {
  const root: FolderNode = { value: "root", label: "知识库根目录", children: [] };
  const nodes = new Map(items.map(folder => [
    folder.id, { value: folder.id, label: folder.folder_name, children: [] } as FolderNode,
  ]));
  for (const folder of items) {
    const parent = folder.parent_id ? nodes.get(folder.parent_id) : root;
    parent?.children.push(nodes.get(folder.id)!);
  }
  return [root];
}
const folderTree = computed(() => buildFolderTree(folders.value));
type LibraryTreeNode = FolderNode & { baseId?: string };
const libraryTree = computed<LibraryTreeNode[]>(() => documentBases.value.map(base => ({
  value: base.id,
  label: base.knowledge_base_name,
  baseId: base.id,
  children: base.id === selectedBase.value ? folderTree.value[0].children : [],
})));
const selectedBaseName = computed(() =>
  documentBases.value.find(base => base.id === selectedBase.value)?.knowledge_base_name || "根目录",
);
const treePath = computed(() => [
  selectedBase.value,
  ...folderBreadcrumbs.value.map(folder => folder.id),
]);

function selectTreeNode(node: LibraryTreeNode) {
  if (loading.value) return;
  const folderId = node.baseId ? "" : node.value;
  const baseId = node.baseId ?? selectedBase.value;
  if (folderId !== selectedFolder.value || baseId !== selectedBase.value) {
    return browseFolder(folderId, baseId);
  }
}

const canMoveDocument = (row: Document) =>
  row.can_contribute && !row.owner_key;
function canSelectRow(row: LibraryRow) {
  if (loading.value) return false;
  if ("is_folder" in row) {
    return canManageDocument(row) || writableBases.value.some(base => base.id === row.knowledge_base_id);
  }
  return canManageDocument(row) || canMoveDocument(row);
}
const folderDialog = ref(false);
const folderName = ref("");
const folderBaseId = ref("");
const folderParentId = computed(() =>
  folderBaseId.value === selectedBase.value ? selectedFolder.value || undefined : undefined,
);
const folderParentName = computed(() =>
  folderParentId.value ? currentFolderName.value : "知识库根目录",
);
const scannedFolder = ref<Awaited<ReturnType<typeof readFolderImport>>>();
const moveFolderDialog = ref(false);
const moveDestination = ref("root");
const moveFolderTree = ref<FolderNode[]>([]);
const moveTarget = ref<{ baseId: string; documentIds: string[] }>();
const movableSelection = computed(() =>
  !!selectedDocuments.value.length && selectedDocuments.value.every(row =>
    row.knowledge_base_id === selectedBase.value && canMoveDocument(row),
  ),
);
const manageableSelection = computed(() =>
  !!selectedDocuments.value.length && selectedDocuments.value.every(canManageDocument),
);
const baseDialog = ref(false);
const baseManagementDialog = ref(false);
const selectedManagementBases = ref<Base[]>([]);
const baseManagementTable = ref();
const documentTable = ref();
const uploadControl = ref<UploadInstance>();
const uploadFiles = ref<UploadFiles>([]);
const uploadStage = ref("");
const uploadReviewerSelector = ref<InstanceType<typeof WorkflowStarterSelector>>();
const uploadReviewRequirements = ref<WorkflowStartRequirements>();
const engineBaseDialog = ref(false);
const editingBaseId = ref("");
const canChangeEmbedding = ref(true);
const baseModels = ref<EngineModel[]>([]);
const visionModels = computed(() => baseModels.value.filter(item =>
  item.type === "VLLM" || (item.type === "KnowledgeQA" && item.supports_vision === true),
));
const wasVisionEnabled = ref(false);
const engineBaseForm = reactive({
  connection_id: "",
  knowledge_base_name: "",
  description: "",
  embedding_model_no: "",
  summary_model_no: "",
  vision_model_no: "",
  is_vision_enabled: false,
  default_vision_model_no: null as string | null,
  chunk_size: 512,
  chunk_overlap: 50,
  source_hash_snapshot: "",
  is_active: true,
  is_review_exempt: false,
});
const remoteBases = ref<{ external_no: string; name: string }[]>([]);
const baseForm = reactive({
  connection_id: "",
  weknora_base_no: "",
  knowledge_base_name: "",
  is_review_exempt: false,
});
const editDialog = ref(false);
const editingDocumentId = ref("");
const editingDocumentManageable = ref(false);
const editorRequiresReview = ref(true);
const editorBaseId = ref("");
const uploadDialog = ref(false);
const uploadBaseId = ref("");
const uploadDocument = ref<File>();
const pendingFileId = ref("");
const uploadMatches = ref<DocumentMatchCandidate[]>([]);
const uploadMatchTarget = ref<string>("create");
const uploadMatchConflict = ref("");
const uploadMatchChecking = ref(false);
let uploadMatchSeq = 0;
const uploadRevisableMatches = computed(() =>
  uploadMatches.value.filter(
    (item) => item.can_revise && item.document_type === "file",
  ),
);
const documentTypeLabel = {
  manual: "在线文档",
  file: "上传文件",
  url: "外部网页",
  unknown: "来源未核实",
};
const editForm = reactive({
  document_name: "",
  content: null as string | null,
  source_hash_snapshot: "",
  change_reason: "",
  force_overwrite_remote: false,
});
const currentBase = computed(() =>
  selectedManagementBases.value.length === 1
    ? selectedManagementBases.value[0]
    : undefined,
);

async function action(run: () => Promise<void>) {
  loading.value = true;
  try {
    await run();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "操作失败"));
  } finally {
    loading.value = false;
  }
}
async function loadDocuments() {
  selectedRows.value = [];
  if (isBaseScoped.value && !selectedBase.value) {
    documents.value = [];
    documentTotal.value = 0;
    return;
  }
  const reply = await listDocumentPage({
    knowledge_base_id: selectedBase.value || undefined,
    folder_id: selectedBase.value || !documentQuery.value.trim()
      ? selectedFolder.value || "root"
      : undefined,
    query: documentQuery.value,
    page: documentPage.value,
    page_size: documentPageSize.value,
  });
  documentTotal.value = reply.data.total;
  // 删除、筛选或同步后页数可能收缩，回到最后一个有效页。
  if (
    documentPage.value > 1 &&
    (documentPage.value - 1) * documentPageSize.value >= documentTotal.value
  ) {
    documentPage.value = Math.max(
      1,
      Math.ceil(documentTotal.value / documentPageSize.value),
    );
    return loadDocuments();
  }
  documents.value = reply.data.items;
  emit("changed");
}
function searchDocuments() {
  documentPage.value = 1;
  return action(loadDocuments);
}
function browseFolder(folderId: string, baseId = selectedBase.value) {
  if (isBaseScoped.value && baseId !== scopedBaseId.value) return;
  const enteringLibrary = selectedBase.value !== baseId;
  selectedBase.value = baseId;
  selectedFolder.value = folderId;
  documentQuery.value = "";
  if (enteringLibrary) {
    folders.value = [];
    documents.value = [];
    documentTotal.value = 0;
    documentPage.value = 1;
    return action(refreshDocumentsAndFolders);
  }
  return searchDocuments();
}
async function loadFolders() {
  const baseId = selectedBase.value;
  if (baseId) {
    const rows = (await listKnowledgeFolders(baseId)).data;
    if (selectedBase.value === baseId) folders.value = rows;
  } else if (!isBaseScoped.value) {
    rootFolders.value = (await listKnowledgeRootFolders()).data;
  }
}
async function refreshDocumentsAndFolders() {
  await loadFolders();
  await loadDocuments();
}
function changeBase() {
  documentQuery.value = "";
  documents.value = [];
  documentTotal.value = 0;
  selectedFolder.value = "";
  folders.value = [];
  documentPage.value = 1;
  return action(refreshDocumentsAndFolders);
}

function openFolderCreate() {
  folderBaseId.value = canWriteFolders.value ? selectedBase.value : writableBases.value[0]?.id || "";
  folderName.value = "";
  folderDialog.value = true;
}

function saveFolder() {
  const baseId = folderBaseId.value;
  const parentId = folderParentId.value;
  if (!baseId) return ElMessage.warning("请选择目标知识库");
  if (!folderName.value.trim()) return ElMessage.warning("请输入文件夹名称");
  return action(async () => {
    await createKnowledgeFolder(baseId, folderName.value.trim(), parentId);
    folderDialog.value = false;
    selectedBase.value = baseId;
    selectedFolder.value = parentId || "";
    documentQuery.value = "";
    documentPage.value = 1;
    await refreshDocumentsAndFolders();
  });
}

function pickFolder() {
  return action(async () => {
    try {
      if (directoryPicker) {
        const handle = await directoryPicker();
        clearUpload();
        scannedFolder.value = await readFolderImport(handle);
      }
    } catch (error) {
      if (!(error instanceof DOMException && error.name === "AbortError")) throw error;
    }
  });
}

function handleUploadDrop(event: DragEvent) {
  const items = Array.from(event.dataTransfer?.items || []);
  const entry = items.map(item => item.webkitGetAsEntry?.()).find(item => item?.isDirectory);
  if (!entry) return; // 普通文件继续交给 el-upload 处理。
  event.preventDefault();
  event.stopPropagation();
  if (loading.value) return;
  if (uploadRevision.value) return ElMessage.warning("请拖入一份文件作为新版本");
  if (items.length !== 1) return ElMessage.warning("请一次拖入一个文件夹");
  return action(async () => {
    clearUpload();
    scannedFolder.value = await readFolderImport(entry as FileSystemDirectoryEntry);
  });
}

async function collectUploadReviewers(baseId: string) {
  let requirements: WorkflowStartRequirements | null;
  try {
    requirements = uploadRevision.value
      ? (await getKnowledgeReviewRequirements(uploadRevision.value.id)).data
      : (await getKnowledgeUploadReviewRequirements(baseId)).data;
  } catch (error) {
    // 审核流程尚未配置时仍允许保存原件，由提交接口告知待处理原因。
    if ((error as { response?: { status?: number } }).response?.status === 400) return {};
    throw error;
  }
  if (!requirements?.selection_nodes?.length) return {};
  uploadReviewRequirements.value = requirements;
  await nextTick();
  return uploadReviewerSelector.value.collect(bases.value.find(base => base.id === baseId)?.org_id);
}

function uploadKnowledgeFolder() {
  const folder = scannedFolder.value;
  const baseId = uploadBaseId.value;
  const parentId = baseId === selectedBase.value ? selectedFolder.value || undefined : undefined;
  if (!folder || !baseId) return;
  return action(async () => {
    const choices = folder.files.length ? await collectUploadReviewers(baseId) : {};
    if (choices === null) return;
    for (const [index, item] of folder.files.entries()) {
      if (item.id) continue;
      uploadStage.value = `正在上传 ${index + 1}/${folder.files.length}：${item.file.name}`;
      item.id = (await uploadFile(item.file, "knowledge_document")).id;
    }
    uploadStage.value = "正在保存目录并提交文档…";
    const result = await importKnowledgeFolder(baseId, {
      parent_id: parentId,
      directories: folder.directories,
      files: folder.files.map(item => ({ file_id: item.id!, folder_path: item.folderPath })),
      starter_choices: choices,
    });
    uploadDialog.value = false;
    selectedBase.value = baseId;
    selectedFolder.value = parentId || "";
    documentQuery.value = "";
    documentPage.value = 1;
    const counts = result.data.submission_counts;
    const summary = [counts.review && `${counts.review} 份已送审`,
      counts.approved && `${counts.approved} 份已排队发布`,
      counts.draft && `${counts.draft} 份待处理`].filter(Boolean).join("，");
    if (counts.draft) {
      ElMessage.warning(`目录已导入，${summary}。复核提示：${result.data.submission_error}`);
    } else {
      ElMessage.success(summary ? `目录已导入，${summary}` : "目录已导入");
    }
    await refreshDocumentsAndFolders();
  });
}

function openDocumentMove(rows: Document[]) {
  const baseId = rows[0]?.knowledge_base_id;
  if (!baseId || !rows.every(row => row.knowledge_base_id === baseId && canMoveDocument(row))) return;
  return action(async () => {
    moveFolderTree.value = baseId === selectedBase.value
      ? folderTree.value
      : buildFolderTree((await listKnowledgeFolders(baseId)).data);
    moveTarget.value = { baseId, documentIds: rows.map(row => row.id) };
    moveDestination.value = "root";
    moveFolderDialog.value = true;
  });
}

function saveDocumentMove() {
  const target = moveTarget.value;
  if (!target) return;
  return action(async () => {
    const result = await moveKnowledgeDocuments(
      target.baseId, target.documentIds,
      moveDestination.value === "root" ? null : moveDestination.value,
    );
    moveFolderDialog.value = false;
    ElMessage.success(`已移动 ${result.data.document_count} 份文档`);
    await loadDocuments();
  });
}
async function changeSelectedInheritance(value: boolean) {
  const ids = selectedDocuments.value.map((row) => row.id);
  if (!ids.length) return;
  try {
    await ElMessageBox.confirm(
      value
        ? `为所选 ${ids.length} 份文档开启知识库授权继承，保留直接授权。`
        : `为所选 ${ids.length} 份文档关闭继承，此后仅文档直接授权有效。`,
      value ? "批量开启继承" : "批量关闭继承",
      {
        confirmButtonClass: value ? "app-button-success" : "app-button-warning",
        type: "warning"
      },
    );
  } catch {
    return;
  }
  await action(async () => {
    await setDocumentInheritance(ids, value);
    ElMessage.success(
      `已${value ? "开启" : "关闭"} ${ids.length} 份文档的授权继承`,
    );
    await loadDocuments();
  });
}
async function load() {
  if (props.embedded && !scopedBaseId.value) return;
  const [baseReply, connectionReply] = await Promise.all([
    listBases(props.embedded ? scopedBaseId.value : undefined),
    canManage.value && !props.embedded
      ? listConnections()
      : Promise.resolve({ data: [] as Connection[] }),
  ]);
  bases.value = baseReply.data;
  connections.value = connectionReply.data;
  if (
    selectedBase.value &&
    !bases.value.some((row) => row.id === selectedBase.value)
  )
    if (props.embedded || route.query.knowledge_base_id) throw new Error("该知识库不可用或无权访问，请核对知识库授权");
    else selectedBase.value = "";
  await refreshDocumentsAndFolders();
}
function openBase() {
  Object.assign(baseForm, {
    connection_id: "",
    weknora_base_no: "",
    knowledge_base_name: "",
    is_review_exempt: false,
  });
  remoteBases.value = [];
  baseDialog.value = true;
}
async function chooseConnection() {
  baseForm.weknora_base_no = "";
  remoteBases.value = [];
  if (baseForm.connection_id)
    await action(async () => {
      remoteBases.value = (await getBaseCatalog(baseForm.connection_id)).data;
    });
}
async function addBase() {
  const remote = remoteBases.value.find(
    (row) => row.external_no === baseForm.weknora_base_no,
  );
  if (!remote) return ElMessage.warning("请选择知识库");
  await action(async () => {
    const reply = await createBase({
      ...baseForm,
      knowledge_base_name: remote.name || remote.external_no,
    });
    selectedBase.value = reply.data.id;
    selectedFolder.value = "";
    baseDialog.value = false;
    ElMessage.success(
      `已关联知识库，同步 ${reply.data.directory_sync.document_count} 份文档`,
    );
    await load();
    await authorizationDialog.value.open({ base: reply.data });
  });
}
async function chooseEngineConnection() {
  baseModels.value = [];
  engineBaseForm.embedding_model_no = "";
  engineBaseForm.summary_model_no = "";
  if (engineBaseForm.connection_id)
    await action(async () => {
      baseModels.value = (
        await getBaseModels(engineBaseForm.connection_id)
      ).data;
      engineBaseForm.embedding_model_no = baseModels.value.find(
        row => row.type === "Embedding" && row.is_default,
      )?.external_no || "";
      engineBaseForm.summary_model_no = baseModels.value.find(
        row => row.type === "KnowledgeQA" && row.is_default,
      )?.external_no || "";
    });
}
async function openCreateBase() {
  editingBaseId.value = "";
  canChangeEmbedding.value = true;
  Object.assign(engineBaseForm, {
    connection_id:
      currentBase.value?.connection_id ||
      connections.value.find((row) => row.is_active)?.id ||
      "",
    knowledge_base_name: "",
    description: "",
    embedding_model_no: "",
    summary_model_no: "",
    chunk_size: 512,
    chunk_overlap: 50,
    source_hash_snapshot: "",
    is_active: true,
    is_review_exempt: false,
  });
  engineBaseDialog.value = true;
  await chooseEngineConnection();
}
async function openEditBase() {
  if (!currentBase.value) return;
  const id = currentBase.value.id;
  await action(async () => {
    const [reply, models] = await Promise.all([
      getBaseEditor(id),
      getBaseModels(currentBase.value!.connection_id),
    ]);
    baseModels.value = models.data;
    canChangeEmbedding.value = reply.data.can_change_embedding !== false;
    Object.assign(engineBaseForm, reply.data);
    wasVisionEnabled.value = reply.data.is_vision_enabled === true;
    engineBaseForm.is_vision_enabled = wasVisionEnabled.value;
    editingBaseId.value = id;
    engineBaseDialog.value = true;
  });
}
async function saveEngineBase() {
  if (!engineBaseForm.knowledge_base_name.trim())
    return ElMessage.warning("请输入知识库名称");
  if (
    !engineBaseForm.embedding_model_no ||
    (!editingBaseId.value && !engineBaseForm.connection_id)
  )
    return ElMessage.warning("请选择知识库服务和检索模型");
  if (editingBaseId.value && engineBaseForm.is_vision_enabled && !engineBaseForm.vision_model_no && !wasVisionEnabled.value)
    return ElMessage.warning("启用图片多模态前，请选择一个视觉模型");
  if (
    !editingBaseId.value &&
    engineBaseForm.chunk_overlap >= engineBaseForm.chunk_size
  )
    return ElMessage.warning("分块重叠长度必须小于分块长度");
  await action(async () => {
    const reply = editingBaseId.value
      ? await saveBaseEditor(editingBaseId.value, {
          knowledge_base_name: engineBaseForm.knowledge_base_name,
          description: engineBaseForm.description,
          source_hash_snapshot: engineBaseForm.source_hash_snapshot,
          is_active: engineBaseForm.is_active,
          is_review_exempt: engineBaseForm.is_review_exempt,
          embedding_model_no: engineBaseForm.embedding_model_no,
          summary_model_no: engineBaseForm.summary_model_no || undefined,
          is_vision_enabled: engineBaseForm.is_vision_enabled,
          vision_model_no: engineBaseForm.is_vision_enabled ? engineBaseForm.vision_model_no || undefined : undefined,
        })
      : await createEngineBase({
          connection_id: engineBaseForm.connection_id,
          knowledge_base_name: engineBaseForm.knowledge_base_name,
          description: engineBaseForm.description,
          embedding_model_no: engineBaseForm.embedding_model_no,
          summary_model_no: engineBaseForm.summary_model_no || null,
          chunk_size: engineBaseForm.chunk_size,
          chunk_overlap: engineBaseForm.chunk_overlap,
          is_review_exempt: engineBaseForm.is_review_exempt,
        });
    selectedBase.value = reply.data.id;
    selectedFolder.value = "";
    engineBaseDialog.value = false;
    ElMessage.success(
      editingBaseId.value ? "知识库已更新" : "知识库已新建并登记",
    );
    await load();
    if (!editingBaseId.value) {
      await authorizationDialog.value.open({ base: reply.data });
    }
  });
}
async function sync(baseId = currentBase.value?.id) {
  if (!baseId) return;
  await action(async () => {
    const reply = await syncBase(baseId);
    ElMessage.success(
      `已同步 ${reply.data.document_count} 份文档${reply.data.requires_confirmation ? `，${reply.data.requires_confirmation} 份文档暂不可用，请检查来源` : ""}`,
    );
    await loadDocuments();
  });
}
async function removeBase() {
  const targets = [...selectedManagementBases.value];
  if (loading.value || !targets.length) return;
  const deletedIds = new Set<string>();
  const failures: string[] = [];
  try {
    await ElMessageBox.confirm(
      `将删除所选 ${targets.length} 个知识库（${targets.map(row => row.knowledge_base_name).join("、")}）在 WeKnora 中的全部内容（包括尚未同步到 ERP 的文件），并移除 ERP 登记。保留 ERP 版本记录和来源业务历史，确认删除？`,
      targets.length > 1 ? "批量删除知识库" : "删除知识库",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning",
        closeOnClickModal: false,
        closeOnPressEscape: false,
        showClose: false,
        // 删除期间把等待状态留在最上层确认框，避免被遮罩挡住。
        beforeClose: async (boxAction, instance, done) => {
          if (instance.confirmButtonLoading) return;
          if (boxAction !== "confirm") return done();
          instance.confirmButtonLoading = true;
          instance.confirmButtonText = "删除中…";
          instance.showCancelButton = false;
          await action(async () => {
            // 复用单库校验，失败不影响其他库；只从列表移除删除成功的项。
            for (const row of targets) {
              try {
                await deleteBase(row.id);
                deletedIds.add(row.id);
              } catch (error) {
                failures.push(`${row.knowledge_base_name}：${getHttpErrorMessage(error, "删除失败")}`);
              }
            }
          });
          instance.confirmButtonLoading = false;
          done();
        }
      },
    );
  } catch {
    return;
  }
  await action(async () => {
    for (const row of targets) {
      if (deletedIds.has(row.id)) baseManagementTable.value?.toggleRowSelection(row, false);
    }
    bases.value = bases.value.filter(row => !deletedIds.has(row.id));
    selectedManagementBases.value = targets.filter(row => !deletedIds.has(row.id));
    if (deletedIds.has(selectedBase.value)) selectedBase.value = "";
    if (failures.length) {
      await ElMessageBox.alert(
        `成功删除 ${deletedIds.size} 个，失败 ${failures.length} 个。\n${failures.join("\n")}`,
        "知识库删除结果",
        { type: "warning", customStyle: { whiteSpace: "pre-line" } },
      ).catch(() => {});
    } else {
      ElMessage.success(`已删除 ${deletedIds.size} 个知识库`);
    }
    await load();
  });
}
async function changeDocument(row: Document, active = !row.is_active) {
  if (active) {
    const enableAiOnly = row.is_active;
    try {
      await ElMessageBox.confirm(
        enableAiOnly
          ? "请确认本附件适合供 AI 检索。AI 只能为有读取许可的用户引用该内容。"
          : "确认恢复访问？已获授权的用户将可以读取当前已发布的内容并使用 AI 检索。",
        enableAiOnly ? "开启 AI 检索" : `启用“${row.document_name}”`,
        {
          confirmButtonClass: "app-button-success",
          type: "warning"
        },
      );
    } catch {
      return;
    }
  }
  await action(async () => {
    await updateDocument(row.id, {
      is_active: active,
      is_model_safe: active,
    });
    await loadDocuments();
  });
}
async function removeDocument(row: Document) {
  if (!row.can_delete)
    return ElMessage.warning(row.delete_unavailable_reason || "当前文档不可删除");
  try {
    await ElMessageBox.confirm(
      row.owner_key
        ? "将删除知识中心中的归档文档及关联引擎原件，保留来源业务数据及其历史和知识版本记录。确认删除？"
        : "将删除此知识文档及关联引擎原件，保留知识版本记录，所有人将无法读取此文档。确认删除？",
      `删除“${row.document_name}”`,
      { type: "warning", confirmButtonText: "删除" },
    );
  } catch {
    return;
  }
  await action(async () => {
    await deleteDocument(row.id);
    await loadDocuments();
  });
}
function clearCurrentFolder() {
  if (!selectedBase.value || !selectedFolder.value) return;
  return clearFolders([{
    id: selectedFolder.value,
    knowledge_base_id: selectedBase.value,
    document_name: currentFolderName.value || "文件夹",
  }]);
}
async function clearFolders(targets: Pick<FolderRow, "id" | "knowledge_base_id" | "document_name">[]) {
  if (!targets.length || loading.value) return;
  await action(async () => {
    const foldersToClear = await Promise.all(targets.map(async folder => {
      const { data } = await previewKnowledgeFolderDeletion(folder.knowledge_base_id, folder.id);
      return { ...folder, count: data.document_count };
    }));
    const count = foldersToClear.reduce((total, folder) => total + folder.count, 0);
    if (count === 0) {
      ElMessage.info("所选文件夹及子文件夹内没有文档");
      return;
    }
    try {
      await ElMessageBox.confirm(
        `将删除所选文件夹及各级子文件夹中的 ${count} 份文档和关联引擎原件，保留目录结构及 ERP 版本记录。确认清空？`,
        targets.length === 1 ? `清空“${targets[0].document_name}”` : `清空 ${targets.length} 个文件夹`,
        { type: "warning", confirmButtonText: "清空" },
      );
    } catch {
      return;
    }
    let deleted = 0;
    try {
      for (const folder of foldersToClear) {
        if (!folder.count) continue;
        const { data } = await clearKnowledgeFolder(folder.knowledge_base_id, folder.id, folder.count);
        deleted += data.document_count;
      }
      ElMessage.success(`已删除 ${deleted} 份文档`);
    } finally {
      if (deleted > 0) {
        if (deleted < count) ElMessage.warning(`已删除 ${deleted} 份文档，其余文件夹尚未清空`);
        await loadDocuments();
      }
    }
  });
}
async function editDocument(row: Document) {
  if (!row.can_edit)
    return ElMessage.warning(
      row.edit_unavailable_reason || "该来源不支持在线编辑",
    );
  await action(async () => {
    const [reply, audience] = await Promise.all([
      getDocumentEditor(row.id),
      getDocumentReadAccess(row.id),
    ]);
    const manageable = canManageDocument(row);
    Object.assign(editForm, {
      ...reply.data,
      force_overwrite_remote: Boolean(
        manageable &&
          (reply.data.force_overwrite_remote || row.has_external_changes),
      ),
    });
    editingDocumentManageable.value = manageable;
    editorRequiresReview.value = audience.data.requires_review !== false;
    editingDocumentId.value = row.id;
    editDialog.value = true;
  });
}
function openManualDocument() {
  editingDocumentId.value = "";
  editingDocumentManageable.value = false;
  editorRequiresReview.value = true;
  editorBaseId.value = selectedBase.value || writableBases.value[0]?.id || "";
  Object.assign(editForm, {
    document_name: "",
    content: "",
    source_hash_snapshot: "",
    change_reason: "",
    force_overwrite_remote: false,
  });
  editDialog.value = true;
}
function openFileUpload() {
  uploadRevision.value = undefined;
  uploadBaseId.value = canWriteFolders.value ? selectedBase.value : writableBases.value[0]?.id || "";
  clearUpload();
  uploadDialog.value = true;
}
function openFileRevision(row: Document) {
  openFileUpload();
  uploadRevision.value = row;
  uploadBaseId.value = row.knowledge_base_id;
}
async function openSavedVersion(documentId: string) {
  documentPage.value = 1;
  documentQuery.value = "";
  await loadDocuments();
  const row =
    documents.value.find((item) => item.id === documentId) ||
    (await getKnowledgeDocument(documentId)).data;
  await versionDialog.value.open(
    row,
    bases.value.find((base) => base.id === row.knowledge_base_id),
  );
}
function clearUpload() {
  uploadMatchSeq += 1;
  pendingFileId.value = "";
  uploadDocument.value = undefined;
  uploadFiles.value = [];
  uploadStage.value = "";
  scannedFolder.value = undefined;
  uploadMatches.value = [];
  uploadMatchTarget.value = "create";
  uploadMatchConflict.value = "";
  uploadMatchChecking.value = false;
}
function targetUploadFolderId() {
  return uploadBaseId.value === selectedBase.value && selectedFolder.value
    ? selectedFolder.value
    : null;
}
async function checkUploadMatches() {
  const seq = ++uploadMatchSeq;
  uploadMatches.value = [];
  uploadMatchTarget.value = "create";
  uploadMatchConflict.value = "";
  if (uploadRevision.value || !uploadBaseId.value || !uploadDocument.value) {
    uploadMatchChecking.value = false;
    return;
  }
  uploadMatchChecking.value = true;
  try {
    const { data } = await matchKnowledgeDocuments(uploadBaseId.value, [
      uploadDocument.value.name,
    ]);
    if (seq !== uploadMatchSeq) return;
    const matches = data.items[0]?.matches ?? [];
    uploadMatches.value = matches;
    const currentFolderId = targetUploadFolderId();
    const fileRevisable = matches.filter(
      (item) => item.can_revise && item.document_type === "file",
    );
    const preferred =
      fileRevisable.find((item) => (item.folder_id ?? null) === currentFolderId) ||
      fileRevisable[0];
    if (preferred) {
      uploadMatchTarget.value = preferred.document_id;
      return;
    }
    const blocked =
      matches.find(
        (item) =>
          !item.can_revise &&
          item.conflict_reason &&
          (item.folder_id ?? null) === currentFolderId,
      ) || matches.find((item) => !item.can_revise && item.conflict_reason);
    if (blocked?.conflict_reason) {
      uploadMatchTarget.value = "blocked";
      uploadMatchConflict.value = blocked.conflict_reason;
    }
  } catch {
    if (seq === uploadMatchSeq) {
      uploadMatches.value = [];
      uploadMatchTarget.value = "create";
      uploadMatchConflict.value = "";
    }
  } finally {
    if (seq === uploadMatchSeq) uploadMatchChecking.value = false;
  }
}
watch(uploadBaseId, () => {
  if (uploadDialog.value && uploadDocument.value && !uploadRevision.value) {
    void checkUploadMatches();
  }
});
function chooseFile(selected: UploadFile) {
  pendingFileId.value = "";
  uploadDocument.value = undefined;
  const file = selected.raw;
  if (!file) return;
  scannedFolder.value = undefined;
  try {
    uploadDocument.value = documentFile(file);
  } catch (error) {
    clearUpload();
    return ElMessage.warning((error as Error).message);
  }
  if (!uploadDocument.value) {
    clearUpload();
    return ElMessage.warning("请选择 PDF、Office、Markdown、TXT 或 JPG、PNG、WebP 图片");
  }
  uploadStage.value = `${file.name} · ${(file.size / 1024 / 1024).toFixed(2)} MB`;
  void checkUploadMatches();
}
const replaceUpload: UploadProps["onExceed"] = (files) => {
  if (files.length !== 1) return ElMessage.warning("每次请选择一份文件");
  uploadControl.value?.clearFiles();
  const file = files[0] as Parameters<UploadInstance["handleStart"]>[0];
  file.uid = genFileId();
  uploadControl.value?.handleStart(file);
};
function openBaseManagement() {
  managementQuery.value = "";
  selectedManagementBases.value = [];
  baseManagementDialog.value = true;
}
function clearSelection() {
  documentTable.value?.clearSelection();
  selectedRows.value = [];
}
function baseForDocument(row: Document) {
  return bases.value.find((base) => base.id === row.knowledge_base_id);
}
function accessLabel(row: Document) {
  if (row.engine_status === "missing") return "引擎文档缺失";
  if (row.engine_status === "unknown") return "引擎未核实";
  if (row.engine_status === "unavailable") return "引擎不可用";
  if (row.has_external_changes) return "外部变更待核对";
  if (row.publish_status_code === "failed") return "发布失败";
  if (!row.published_version_no) return "未发布";
  if (!row.is_active) return "已停用";
  return "已启用";
}
async function uploadKnowledgeFile() {
  if (!uploadBaseId.value) return ElMessage.warning("请选择目标知识库");
  if (!uploadDocument.value) return ElMessage.warning("请选择原始文件");
  await action(async () => {
    const choices = await collectUploadReviewers(uploadBaseId.value);
    if (choices === null) return;
    uploadStage.value = pendingFileId.value ? "正在保存草稿…" : "正在上传文件…";
    if (!pendingFileId.value)
      pendingFileId.value = (
        await uploadFile(uploadDocument.value, "knowledge_document")
      ).id;
    uploadStage.value = "正在保存文件并提交…";
    let documentId: string;
    let status: string | undefined;
    let submissionError: string | null | undefined;
    const matchedRevision =
      !uploadRevision.value && uploadMatchTarget.value !== "create" && uploadMatchTarget.value !== "blocked"
        ? uploadRevisableMatches.value.find(
            (item) => item.document_id === uploadMatchTarget.value,
          )
        : undefined;
    if (uploadRevision.value) {
      const { data } = await createFileRevision(uploadRevision.value, pendingFileId.value, choices);
      documentId = uploadRevision.value.id;
      status = data.status_code;
      submissionError = data.submission_error;
    } else if (matchedRevision) {
      const { data } = await createFileRevision(
        {
          id: matchedRevision.document_id,
          source_hash_snapshot: matchedRevision.base_source_hash_snapshot,
        },
        pendingFileId.value,
        choices,
      );
      documentId = matchedRevision.document_id;
      status = data.status_code;
      submissionError = data.submission_error;
    } else {
      const { data } = await importFileDocument(
        uploadBaseId.value, pendingFileId.value,
        uploadBaseId.value === selectedBase.value ? selectedFolder.value || undefined : undefined,
        choices,
      );
      documentId = data.id;
      status = data.version_status_code;
      submissionError = data.submission_error;
    }
    uploadDialog.value = false;
    if (submissionError || status === "draft") {
      ElMessage.warning(`文件已保存。${submissionError || "请在版本与发布中检查提交状态"}`);
      await openSavedVersion(documentId);
    } else {
      ElMessage.success(status === "approved" ? "文件已加入发布队列" : "文件已提交审核");
      await loadDocuments();
    }
  });
}
async function markdownAction(
  row: Document,
  operation: "archive" | "external" | "convert",
) {
  try {
    await ElMessageBox.confirm(
      operation === "archive"
        ? "归档当前完整原文并纳入版本管理；无法获取的旧原文仍不可恢复。"
        : operation === "external"
          ? "将外部正文导入新草稿，保留原发布历史；确认提交并完成发布后生效（岗位库免审核）。"
          : "将上传的 Markdown 原件导入在线文档草稿，原件保留，发布完成后切换检索内容（岗位库免审核）。",
      "确认操作",
    );
  } catch {
    return;
  }
  await action(async () => {
    await (operation === "archive"
      ? archiveMarkdown(row.id)
      : operation === "external"
        ? importExternalMarkdown(row.id)
        : convertMarkdownFile(row.id));
    await openSavedVersion(row.id);
    ElMessage.success(
      operation === "archive" ? "正文已归档" : "草稿已保存，请核对后确认提交",
    );
  });
}
async function saveDocument() {
  if (!editingDocumentId.value && !editorBaseId.value)
    return ElMessage.warning("请选择目标知识库");
  if (!editForm.document_name.trim())
    return ElMessage.warning("请输入文档标题");
  const content = editForm.content;
  if (content === null || !content.trim())
    return ElMessage.warning("请输入文档正文");
  await action(async () => {
    let documentId = editingDocumentId.value;
    let versionId: string | undefined;
    if (documentId) {
      const payload = {
        document_name: editForm.document_name,
        content: editForm.content,
        source_hash_snapshot: editForm.source_hash_snapshot,
        change_reason: editForm.change_reason,
      };
      const result = await saveDocumentEditor(documentId, payload);
      versionId = result.data.version_id;
    } else
      documentId = (
        await createManualDocument(editorBaseId.value, {
          document_name: editForm.document_name,
          content,
          change_reason: editForm.change_reason,
          folder_id: editorBaseId.value === selectedBase.value ? selectedFolder.value || undefined : undefined,
        })
      ).data.id;
    editDialog.value = false;
    if (versionId && (editingDocumentManageable.value || !editorRequiresReview.value)) {
      try {
        const history = await listDocumentVersions(documentId);
        const version = history.data.find(row => row.id === versionId);
        if (!version) throw new Error("未找到刚保存的草稿，请刷新版本后重试");
        if (editingDocumentManageable.value) {
          await setVersionOverwriteRemote(version, editForm.force_overwrite_remote);
        }
        if (!editorRequiresReview.value) {
          // 提交刚保存的草稿，沿用服务端的读取授权、版本校验和免审发布规则。
          await submitDocumentVersion(version, {});
          ElMessage.success("已保存并加入发布队列，无需审核");
        } else {
          ElMessage.success("草稿已保存，请确认读取范围后确认提交");
        }
      } catch (error) {
        ElMessage.error(`草稿已保存，后续提交未成功：${getHttpErrorMessage(error, "请在版本窗口重试")}`);
      }
    } else {
      ElMessage.success("草稿已保存，请确认读取范围后确认提交");
    }
    await openSavedVersion(documentId);
  });
}
onMounted(() => action(load));

watch(
  () => !props.embedded && route.name === "KnowledgeAuthorization" ? route.query.knowledge_base_id : null,
  async baseId => {
    if (props.embedded || route.name !== "KnowledgeAuthorization") return;
    selectedBase.value = typeof baseId === "string" ? baseId : "";
    selectedFolder.value = "";
    documents.value = [];
    selectedRows.value = [];
    documentPage.value = 1;
    await action(load);
  },
);

watch(
  () => !props.embedded && route.name === "KnowledgeAuthorization" ? route.query.id : null,
  async versionId => {
    if (typeof versionId !== "string" || !versionId) return;
    try {
      const version = await getKnowledgeVersionDocument(versionId);
      const document = await getKnowledgeDocument(version.data.document_id);
      if (route.name !== "KnowledgeAuthorization" || route.query.id !== versionId) return;
      await versionDialog.value?.open(document.data, undefined, versionId);
    } catch (error) {
      if (route.name === "KnowledgeAuthorization" && route.query.id === versionId)
        ElMessage.error(getHttpErrorMessage(error, "无法打开该审核版本"));
    } finally {
      if (route.name === "KnowledgeAuthorization" && route.query.id === versionId) {
        const query = { ...route.query };
        delete query.id;
        void router.replace({ name: "KnowledgeAuthorization", query });
      }
    }
  },
  { immediate: true },
);
function searchList1() {
  return searchDocuments();
}

function resetList1() {
  selectedBase.value = scopedBaseId.value;
  return changeBase();
}
</script>

<template>
  <ReListPresentation :register-context="!embedded">
    <div class="list-page list-presentation-container" :class="{ main: !embedded }">
      <ReListHeading v-if="!embedded" data-list-key="authorization-0" />
      <section class="list-section">
        <section class="list-query-panel">
          <div class="document-search list-filters">
            <el-select
              v-if="!isBaseScoped"
              v-model="selectedBase"
              clearable
              filterable
              placeholder="请选择知识库"
              :disabled="loading"
              style="width: 240px"
              @change="changeBase"
            >
              <el-option
                v-for="row in documentBases"
                :key="row.id"
                :label="row.knowledge_base_name"
                :value="row.id"
              />
            </el-select>
            <el-input
              v-model="documentQuery"
              clearable
              placeholder="请输入文档名称"
              :disabled="loading"
              style="width: 320px"
              @keyup.enter="searchList1"
              @clear="searchDocuments"
            />
            <div class="list-query-actions">
              <el-button
                data-list-query="search"
                type="primary"
                :disabled="loading"
                @click="searchList1"
                >查询</el-button
              >
              <el-button
                data-list-query="reset"
                :disabled="loading"
                @click="resetList1"
                >重置</el-button
              >
            </div>
            <span class="hint">
              <template v-if="childFolders.length">{{ childFolders.length }} 个文件夹，</template>
              共 {{ documentTotal }} 份文档
            </span>
          </div>
          <nav v-if="selectedBase" class="folder-browser" aria-label="知识库文件夹路径">
            <template v-if="!isBaseScoped">
              <el-button link :disabled="loading" @click="browseFolder('', '')">全部知识库</el-button>
              <span aria-hidden="true">/</span>
            </template>
            <span v-if="!selectedFolder" aria-current="location">{{ selectedBaseName }}</span>
            <el-button v-else link :disabled="loading" @click="browseFolder('')">{{ selectedBaseName }}</el-button>
            <template v-for="folder in folderBreadcrumbs" :key="folder.id">
              <span aria-hidden="true">/</span>
              <span v-if="folder.id === selectedFolder" aria-current="location">{{ folder.folder_name }}</span>
              <el-button v-else link :disabled="loading" @click="browseFolder(folder.id)">
                {{ folder.folder_name }}
              </el-button>
            </template>
          </nav>
          <div
            v-if="selectedRows.length"
            class="batch-toolbar"
          >
            <span>已选 {{ [
              selectedFolders.length ? `${selectedFolders.length} 个文件夹` : "",
              selectedDocuments.length ? `${selectedDocuments.length} 份文档` : "",
            ].filter(Boolean).join("、") }}（当前页）</span>
            <el-button link type="primary" @click="clearSelection"
              >取消选择</el-button
            >
            <el-button
              v-if="movableSelection"
              :disabled="loading"
              @click="openDocumentMove(selectedDocuments)"
              >移动到文件夹</el-button
            >
            <el-button
              v-if="selectedFolders.length"
              type="danger"
              plain
              :disabled="loading"
              @click="clearFolders(selectedFolders)"
              >清空所选文件夹</el-button
            >
            <el-button
              v-if="manageableSelection"
              :disabled="loading"
              @click="
                authorizationDialog.open({
                  documents: selectedDocuments,
                  batch: true,
                })
              "
              >读取授权</el-button
            >
            <el-dropdown v-if="manageableSelection" :disabled="loading">
              <el-button :disabled="loading"
                >读取范围设置 <IconifyIconOnline icon="ri:arrow-down-s-line"
              /></el-button>
              <template #dropdown
                ><el-dropdown-menu>
                  <el-dropdown-item @click="changeSelectedInheritance(true)"
                    >使用各知识库默认范围</el-dropdown-item
                  >
                  <el-dropdown-item @click="changeSelectedInheritance(false)"
                    >仅使用文档直接授权</el-dropdown-item
                  >
                </el-dropdown-menu></template
              >
            </el-dropdown>
          </div>
          <el-alert
            v-if="documents.some((row) => row.engine_status === 'missing')"
            title="引擎文档缺失：恢复访问不能找回已删除的内容。可在“版本与发布”中以已归档正文建立恢复草稿，确认提交后重新发布（岗位库免审核）；没有完整归档时需重新提供原文，或删除。"
            type="warning"
            :closable="false"
          />
          <ReListTable
            ref="documentTable"
            :list-heading="false"
            list-key="authorization-0"
            :list-refresh="refreshDocumentsAndFolders"
            v-loading="loading"
            :data="documentRows"
            row-key="id"
            @selection-change="selectedRows = $event"
          >
            <el-table-column
              v-if="canManage || canCreateDocument"
              type="selection"
              width="48"
              :selectable="canSelectRow"
            />
            <el-table-column
              prop="document_name"
              label="名称"
              min-width="240"
              show-overflow-tooltip
            >
              <template #default="{ row }">
                <el-button v-if="row.is_folder" link type="primary" :disabled="loading" @click="browseFolder(row.id, row.knowledge_base_id)">
                  <IconifyIconOnline icon="ri:folder-line" class="document-folder-icon" />
                  {{ row.document_name }}
                </el-button>
                <span v-else>{{ row.document_name }}</span>
              </template>
            </el-table-column>
            <el-table-column
              prop="knowledge_base_name"
              label="所属知识库"
              min-width="150"
              show-overflow-tooltip
            />
            <el-table-column
              prop="created_by_name"
              label="创建人"
              min-width="120"
              show-overflow-tooltip
              ><template #default="{ row }">{{
                row.created_by_name || "—"
              }}</template></el-table-column
            >
            <el-table-column
              prop="read_access"
              label="读取范围"
              min-width="240"
              show-overflow-tooltip
              ><template #default="{ row }">{{
                row.is_folder ? "—" : row.can_contribute ? describeReadAccess(row.read_access) : '已获得读取权限'
              }}</template></el-table-column
            >
            <el-table-column label="来源" width="145"
              ><template #default="{ row }">{{
                row.is_folder ? "文件夹" : documentTypeLabel[(row as Document).document_type]
              }}</template></el-table-column
            >
            <el-table-column label="使用状态" width="110"
              ><template #default="{ row }">
                <el-tag
                  v-if="!row.is_folder"
                  :type="
                    accessLabel(row as Document) === '已启用'
                      ? 'success'
                      : accessLabel(row as Document) === '发布失败'
                        ? 'danger'
                        : 'info'
                  "
                  effect="plain"
                  >{{ accessLabel(row as Document) }}</el-tag
                >
              </template></el-table-column
            >
            <el-table-column prop="latest_version_no" label="版本" width="170"
              ><template #default="{ row }">{{
                row.is_folder ? "—" : row.latest_version_no
                  ? `v${row.latest_version_no} · ${row.is_engine_baseline ? "已同步" : versionLabels[row.version_status_code] || row.version_status_code}`
                  : "待同步"
              }}</template></el-table-column
            >
            <el-table-column label="操作" :width="$slots.documentActions ? 340 : 240"
              ><template #default="{ row }">
                <template v-if="!row.is_folder">
                <slot name="documentActions" :document="row as Document" :busy="loading" />
                <el-button v-if="hasPerms('knowledge:read') && row.is_active && row.published_version_no" link type="primary" :disabled="loading" @click="validationDialog.openReader(row as Document)">查看</el-button
                ><el-button
                  data-list-action="edit"
                  v-if="row.can_edit"
                  link
                  type="primary"
                  :disabled="loading"
                  @click="editDocument(row as Document)"
                  >编辑</el-button
                ><el-button
                  data-action="primary"
                  v-if="row.can_contribute"
                  link
                  type="primary"
                  :disabled="loading"
                  @click="
                    versionDialog.open(
                      row as Document,
                      baseForDocument(row as Document),
                    )
                  "
                  >{{
                    row.latest_version_no ? "版本与发布" : "同步文档"
                  }}</el-button
                ><el-button
                  v-if="canMoveDocument(row as Document)"
                  link
                  type="primary"
                  :disabled="loading"
                  @click="openDocumentMove([row as Document])"
                  >移动到文件夹</el-button
                ><el-button
                  data-action="import"
                  v-if="row.can_contribute && row.document_type === 'file' && row.latest_version_no"
                  link
                  type="primary"
                  :disabled="
                    loading ||
                    ['draft', 'review', 'approved'].includes(
                      row.version_status_code,
                    )
                  "
                  @click="openFileRevision(row as Document)"
                  >上传新版本</el-button
                ><el-button
                  data-action="primary"
                  link
                  type="primary"
                  :disabled="loading"
                  v-if="canManageDocument(row as Document)"
                  @click="
                    authorizationDialog.open({ documents: [row as Document] })
                  "
                  >读取授权</el-button
                ><el-button
                  v-if="canManage || row.can_contribute || row.can_delete"
                  link
                  :type="row.can_delete ? 'danger' : 'info'"
                  :title="row.delete_unavailable_reason"
                  :disabled="loading"
                  @click="removeDocument(row as Document)"
                  >{{ row.can_delete ? "删除" : "删除受限" }}</el-button
                ><el-button
                  :data-action="row.is_active ? 'warning' : 'success'"
                  v-if="canManageDocument(row as Document) && row.published_version_no"
                  link
                  type="primary"
                  :disabled="loading || (!row.is_active && row.engine_status !== 'ready')"
                  @click="changeDocument(row as Document)"
                  >{{ row.is_active ? "停用" : "恢复访问" }}</el-button
                ><el-button
                  v-if="
                    canManageDocument(row as Document) &&
                    row.document_type === 'file' &&
                    row.is_active &&
                    !row.is_model_safe &&
                    row.version_status_code === 'published' &&
                    row.engine_status === 'ready' &&
                    !row.has_external_changes
                  "
                  link
                  type="primary"
                  :disabled="loading"
                  @click="changeDocument(row as Document, true)"
                  >开启 AI 检索</el-button
                ><el-button
                  v-if="hasPerms('knowledge:read')"
                  link
                  type="primary"
                  :disabled="
                    loading || !row.is_active || !row.published_version_no
                  "
                  @click="validationDialog.open(row as Document)"
                  >校验文档</el-button
                >
                <el-button
                  v-if="
                    canManageDocument(row as Document) &&
                    !row.owner_key &&
                    row.document_type === 'manual' &&
                    !row.is_managed_markdown
                  "
                  link
                  @click="markdownAction(row as Document, 'archive')"
                  >归档完整正文</el-button
                >
                <el-button
                  v-if="
                    canManageDocument(row as Document) &&
                    row.has_external_changes
                  "
                  link
                  @click="markdownAction(row as Document, 'external')"
                  >核对外部修订</el-button
                >
                <el-button
                  v-if="
                    row.can_contribute && !row.owner_key &&
                    row.document_type === 'file' &&
                    row.document_name.toLowerCase().endsWith('.md')
                  "
                  link
                  @click="markdownAction(row as Document, 'convert')"
                  >导入在线文档</el-button
                >
                </template>
              </template></el-table-column
            >

            <template v-if="libraryTree.length" #list-sidebar>
              <aside class="library-sidebar" aria-label="知识库目录">
                <h3>目录</h3>
                <el-tree
                  :data="libraryTree"
                  node-key="value"
                  :current-node-key="selectedFolder || selectedBase || undefined"
                  :default-expanded-keys="treePath"
                  :expand-on-click-node="false"
                  :inert="loading"
                  highlight-current
                  @node-click="selectTreeNode"
                >
                  <template #default="{ data }">
                    <span class="library-tree-label">
                      <IconifyIconOnline
                        :icon="data.baseId ? 'ri:archive-line' : 'ri:folder-line'"
                        aria-hidden="true"
                      />
                      <span :title="data.label">{{ data.label }}</span>
                    </span>
                  </template>
                </el-tree>
              </aside>
            </template>

            <template #list-actions>
              <ActionButton v-if="canCreateDocument" intent="create" :disabled="loading" @click="openFolderCreate">
                新建文件夹
              </ActionButton>
              <el-button
                data-list-action="create"
                v-if="canCreateDocument"
                type="primary"
                :disabled="loading || !bases.length || (embedded && !selectedBase)"
                @click="openManualDocument"
                ><IconifyIconOnline icon="ri:add-line" />新建文档</el-button
              >
              <ActionButton
                v-if="canCreateDocument"
                intent="upload"
                :disabled="loading || !bases.length || (embedded && !selectedBase)"
                @click="openFileUpload"
                ><IconifyIconOnline
                  icon="ri:upload-cloud-2-line"
                />上传</ActionButton
              >
              <el-button
                v-if="canManage && !isBaseScoped"
                :disabled="loading"
                @click="openBaseManagement"
                ><IconifyIconOnline
                  icon="ri:settings-3-line"
                />知识库管理</el-button
              >
              <el-button
                v-if="selectedFolder && (canManage || canWriteFolders)"
                type="danger"
                plain
                :disabled="loading"
                @click="clearCurrentFolder"
              >
                清空文件夹
              </el-button>
            </template>

            <template #list-pagination
              ><ReListPagination

                v-model:current-page="documentPage"
                v-model:page-size="documentPageSize"
                :disabled="loading"
                :total="documentTotal"
                class="document-pagination"
                @size-change="searchDocuments"
                @current-change="action(loadDocuments)"
            /></template>
          </ReListTable>
        </section>

        <el-empty
          v-if="!loading && (!bases.length || (embedded && !selectedBase))"
          :description="canManage && !embedded ? '请先选择或新建知识库' : '暂无可访问的知识库'"
        />
      </section>
      <el-dialog
        v-model="baseManagementDialog"
        title="知识库管理"
        width="860px"
        destroy-on-close
        :close-on-press-escape="!loading"
        :show-close="!loading"
        :close-on-click-modal="false"
      >
        <div class="base-management-actions">
          <el-button type="primary" :disabled="loading" @click="openCreateBase"
            >新建知识库</el-button
          >
          <el-button :disabled="loading" @click="openBase">关联已有知识库</el-button>
        </div>
        <el-input
          v-model="managementQuery"
          placeholder="搜索知识库名称"
          aria-label="搜索知识库名称"
          clearable
          :disabled="loading"
        />
        <p class="hint">已选 {{ selectedManagementBases.length }} 个（含搜索隐藏项）；选中一个可管理，多选仅可删除。</p>
        <div class="base-management-actions">
          <el-button :disabled="loading || !currentBase" @click="authorizationDialog.open({ base: currentBase })"
            >权限设置</el-button
          >
          <el-button :disabled="loading || !currentBase" @click="reviewWorkflowDialog.open(currentBase)"
            >审核流程</el-button
          >
          <el-button :disabled="loading || !currentBase" @click="openEditBase">编辑知识库</el-button>
          <el-button :disabled="loading || !currentBase" @click="sync()">同步文档目录</el-button>
          <el-button type="danger" plain :loading="loading" :disabled="loading || !selectedManagementBases.length" @click="removeBase"
            >{{ selectedManagementBases.length > 1 ? "批量删除" : "删除知识库" }}</el-button
          >
        </div>
        <el-table
          ref="baseManagementTable"
          :data="filteredManagedBases"
          row-key="id"
          max-height="420"
          @selection-change="selectedManagementBases = $event"
        >
          <el-table-column type="selection" width="48" :reserve-selection="true" :selectable="() => !loading" />
          <el-table-column prop="knowledge_base_name" label="知识库名称" min-width="220" show-overflow-tooltip />
          <el-table-column prop="is_review_exempt" label="是否免审批" width="120">
            <template #default="{ row }">{{ row.is_review_exempt ? "是" : "否" }}</template>
          </el-table-column>
          <el-table-column label="状态" width="90">
            <template #default="{ row }">{{ row.is_active ? "启用" : "停用" }}</template>
          </el-table-column>
        </el-table>
      </el-dialog>
      <el-dialog
        v-model="engineBaseDialog"
        :title="editingBaseId ? '编辑知识库' : '新建文档知识库'"
        width="650px"
        :close-on-click-modal="false"
        :close-on-press-escape="!loading"
        :show-close="!loading"
      >
        <el-form label-width="110px" :disabled="loading">
          <el-form-item v-if="!editingBaseId" label="知识库服务" required>
            <el-select
              v-model="engineBaseForm.connection_id"
              class="w-full"
              @change="chooseEngineConnection"
            >
              <el-option
                v-for="row in connections.filter((item) => item.is_active)"
                :key="row.id"
                :label="row.connection_name"
                :value="row.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="知识库名称" required
            ><el-input
              v-model="engineBaseForm.knowledge_base_name"
              maxlength="128"
          /></el-form-item>
          <el-form-item label="描述"
            ><el-input
              v-model="engineBaseForm.description"
              type="textarea"
              :rows="4"
              maxlength="2000"
              show-word-limit
          /></el-form-item>
          <el-form-item label="检索模型" required>
            <el-select
              v-model="engineBaseForm.embedding_model_no"
              :disabled="!!editingBaseId && !canChangeEmbedding"
              class="w-full"
              placeholder="请选择用于文档搜索的模型"
            >
              <el-option
                v-for="row in baseModels.filter(
                  (item) => item.type === 'Embedding',
                )"
                :key="row.external_no"
                :label="row.name"
                :value="row.external_no"
              />
            </el-select>
            <span v-if="editingBaseId && !canChangeEmbedding" class="text-xs text-[var(--el-text-color-secondary)]">
              已有文档，不能更换向量模型
            </span>
          </el-form-item>
          <el-form-item label="摘要模型">
            <el-select
              v-model="engineBaseForm.summary_model_no"
              class="w-full"
              :clearable="!editingBaseId"
              placeholder="可选，选择用于生成摘要的模型"
            >
              <el-option
                v-for="row in baseModels.filter(
                  (item) => item.type === 'KnowledgeQA',
                )"
                :key="row.external_no"
                :label="row.name"
                :value="row.external_no"
              />
            </el-select>
          </el-form-item>
          <el-form-item v-if="editingBaseId" label="图片多模态">
            <el-switch v-model="engineBaseForm.is_vision_enabled" />
          </el-form-item>
          <el-form-item v-if="editingBaseId" label="视觉模型" :required="engineBaseForm.is_vision_enabled">
            <el-select v-model="engineBaseForm.vision_model_no" filterable class="w-full"
              :disabled="!engineBaseForm.is_vision_enabled" placeholder="选择 WeKnora 的视觉模型"
              no-data-text="当前 WeKnora 连接暂无视觉模型">
              <el-option v-if="engineBaseForm.vision_model_no && !visionModels.some(item => item.external_no === engineBaseForm.vision_model_no)"
                :value="engineBaseForm.vision_model_no" label="已保存模型（当前不可用）" disabled />
              <el-option v-for="row in visionModels"
                :key="row.external_no" :label="row.display_name || row.name" :value="row.external_no" />
            </el-select>
            <el-button v-if="!engineBaseForm.vision_model_no && visionModels.some(item => item.external_no === engineBaseForm.default_vision_model_no)"
              link type="primary" @click="engineBaseForm.vision_model_no = engineBaseForm.default_vision_model_no || ''; engineBaseForm.is_vision_enabled = true">使用连接默认视觉模型</el-button>
          </el-form-item>
          <el-collapse v-if="!editingBaseId">
            <el-collapse-item title="高级设置" name="advanced">
              <el-form-item label="分块长度"
                ><el-input-number
                  v-model="engineBaseForm.chunk_size"
                  :min="128"
                  :max="8192"
                  :precision="0"
              /></el-form-item>
              <el-form-item label="重叠长度"
                ><el-input-number
                  v-model="engineBaseForm.chunk_overlap"
                  :min="0"
                  :max="4096"
                  :precision="0"
              /></el-form-item>
            </el-collapse-item>
          </el-collapse>
          <p v-if="!editingBaseId" class="hint">创建后即可添加文档，并设置谁可以读取。</p>
          <el-form-item label="审批设置">
            <el-checkbox v-model="engineBaseForm.is_review_exempt">免审批</el-checkbox>
          </el-form-item>
          <p class="hint">勾选后，本库文档改动提交即进入发布队列。</p>
          <template v-if="editingBaseId">
            <el-form-item label="允许访问"
              ><el-switch
                v-model="engineBaseForm.is_active"
                active-text="启用"
                inactive-text="停用"
            /></el-form-item>
            <p class="hint">修改名称和描述不会影响已有文档。</p>
          </template>
        </el-form>
        <template #footer>
          <el-button data-action="neutral" :disabled="loading" @click="engineBaseDialog = false"
            >取消</el-button
          >
          <el-button
            data-action="primary" type="primary"
            :loading="loading"
            @click="saveEngineBase"
            >{{ editingBaseId ? "保存" : "创建并登记" }}</el-button
          >
        </template>
      </el-dialog>
      <el-dialog
        v-model="editDialog"
        :title="editingDocumentId ? '编辑在线文档' : '新建在线文档'"
        width="min(1180px, 95vw)"
        :fullscreen="editorFullscreen"
        destroy-on-close
        :close-on-click-modal="false"
        :close-on-press-escape="!loading"
        :show-close="!loading"
      >
        <template #header>
          <div class="editor-heading">
            <span>{{
              editingDocumentId ? "编辑在线文档" : "新建在线文档"
            }}</span>
            <el-button
              data-action="neutral"
            size="small"
              :disabled="loading"
              @click="editorFullscreen = !editorFullscreen"
              >{{ editorFullscreen ? "退出全屏" : "全屏编辑" }}</el-button
            >
          </div>
        </template>
        <el-form label-width="85px">
          <el-form-item v-if="!editingDocumentId && !isBaseScoped" label="目标知识库" required>
            <el-select
              v-model="editorBaseId"
              filterable
              placeholder="请选择目标知识库"
              class="w-full"
              :disabled="loading"
              ><el-option
                v-for="row in writableBases"
                :key="row.id"
                :label="row.knowledge_base_name"
                :value="row.id"
            /></el-select>
          </el-form-item>
          <el-form-item
            v-if="!editingDocumentId && editorBaseId === selectedBase && currentFolderName"
            label="目标文件夹"
          >
            {{ currentFolderName }}
          </el-form-item>
          <el-form-item label="文档标题" required>
            <el-input
              v-model="editForm.document_name"
              maxlength="256"
              :disabled="loading"
            />
          </el-form-item>
          <el-form-item v-if="editForm.content !== null" label="正文" required>
            <KnowledgeMarkdownEditor
              v-model="editForm.content"
              :height="editorFullscreen ? 'calc(100dvh - 300px)' : '460px'"
              :disabled="loading"
            />
          </el-form-item>
          <el-form-item label="变更原因"
            ><el-input
              v-model="editForm.change_reason"
              maxlength="2000"
              :disabled="loading"
              placeholder="说明本次新增或修订的原因，供审核人判断"
          /></el-form-item>
          <el-form-item
            v-if="editingDocumentId && editingDocumentManageable"
            label="覆盖远端"
          >
            <el-checkbox
              v-model="editForm.force_overwrite_remote"
              :disabled="loading"
            >
              强制覆盖 WeKnora 远端文档（以本次 ERP 正文为准，忽略远端外部变更）
            </el-checkbox>
          </el-form-item>
          <p class="hint">
            正文最多 20 万个字符。{{ editorRequiresReview ? "保存为草稿后可继续编辑，确认提交并发布后生效。" : "保存后直接加入发布队列，无需审核；发布完成后生效，保留版本历史及当前读取范围。" }}
          </p>
        </el-form>
        <template #footer>
          <el-button data-action="neutral" :disabled="loading" @click="editDialog = false"
            >取消</el-button
          >
          <el-button data-action="primary" type="primary" :loading="loading" @click="saveDocument"
            >{{ editorRequiresReview ? "保存" : "保存并发布" }}</el-button
          >
        </template>
      </el-dialog>
      <el-dialog
        v-model="uploadDialog"
        :title="uploadRevision ? '上传文件新版本' : '上传'"
        width="560px"
        destroy-on-close
        :close-on-click-modal="false"
        :close-on-press-escape="!loading"
        :show-close="!loading"
      >
        <el-form label-position="top"
          ><el-form-item label="目标知识库" required>
            <el-select
              v-model="uploadBaseId"
              filterable
              placeholder="请选择目标知识库"
              class="w-full"
              :disabled="loading || !!uploadRevision"
            >
              <el-option
                v-for="row in writableBases"
                :key="row.id"
                :label="row.knowledge_base_name"
                :value="row.id"
              />
            </el-select> </el-form-item
        ></el-form>
        <p v-if="uploadRevision">
          关联文档：{{ uploadRevision.document_name }}
        </p>
        <p v-else-if="uploadBaseId === selectedBase && currentFolderName">
          目标文件夹 · {{ currentFolderName }}
        </p>
        <div @drop.capture="handleUploadDrop">
          <el-upload
            ref="uploadControl"
            v-model:file-list="uploadFiles"
            drag
            :auto-upload="false"
            :limit="1"
            :accept="documentAccept"
            :disabled="loading"
            :on-change="chooseFile"
            :on-remove="clearUpload"
            :on-exceed="replaceUpload"
          >
            <IconifyIconOnline
              icon="ri:upload-cloud-2-line"
              class="upload-cloud-icon"
            />
            <div class="el-upload__text">
              {{ uploadRevision ? "将文件拖到此处" : "将文件或文件夹拖到此处" }}，或 <em>点击选择文件</em>
            </div>
            <template #tip>
              <div class="el-upload__tip">
                支持 PDF、Word、Excel、PPT、Markdown、TXT，单个文件不超过 20 MB
              </div>
            </template>
          </el-upload>
        </div>
        <el-button v-if="!uploadRevision && directoryPicker" :disabled="loading" @click="pickFolder">
          选择文件夹
        </el-button>
        <p v-if="scannedFolder" role="status">
          {{ scannedFolder.directories[0] }}，共 {{ scannedFolder.directories.length }} 个目录、
          {{ scannedFolder.files.length }} 份文档
          <span v-if="scannedFolder.skipped">，跳过 {{ scannedFolder.skipped }} 个不支持的文件</span>
        </p>
        <p v-if="scannedFolder" class="hint">保留空目录，每次最多导入 200 份文档。</p>
        <p v-if="uploadStage" class="hint" role="status">{{ uploadStage }}</p>
        <el-form v-if="!uploadRevision && !scannedFolder && uploadRevisableMatches.length > 0" label-position="top">
          <el-form-item label="检测到同名文档，上传方式">
            <el-select v-model="uploadMatchTarget" class="w-full" :disabled="loading">
              <el-option
                v-for="item in uploadRevisableMatches"
                :key="item.document_id"
                :label="
                  item.folder_path
                    ? `更新为 v${item.current_version_no + 1}（${item.folder_path}）`
                    : `更新为 v${item.current_version_no + 1}`
                "
                :value="item.document_id"
              />
              <el-option label="另存为新文档" value="create" />
            </el-select>
          </el-form-item>
        </el-form>
        <div
          v-if="!uploadRevision && !scannedFolder && uploadMatchTarget === 'blocked' && uploadMatchConflict"
          class="hint"
          role="alert"
        >
          <span>已有同名文档暂不可直接覆盖：{{ uploadMatchConflict }}</span>
          <el-button link type="primary" :disabled="loading || uploadMatchChecking" @click="checkUploadMatches">
            刷新状态
          </el-button>
          <el-button link type="warning" :disabled="loading" @click="uploadMatchTarget = 'create'">
            改用新建
          </el-button>
        </div>
        <p class="hint">上传后自动提交。免审核的文档直接排队发布，其余文档按知识库流程审核。</p>
        <template #footer>
          <el-button data-action="neutral" :disabled="loading" @click="uploadDialog = false">取消</el-button>
          <el-button
            data-action="import"
            type="primary"
            :loading="loading"
            :disabled="(!uploadDocument && !scannedFolder) || !uploadBaseId || uploadMatchChecking || uploadMatchTarget === 'blocked'"
            @click="scannedFolder ? uploadKnowledgeFolder() : uploadKnowledgeFile()"
          >上传并提交</el-button>
        </template>
      </el-dialog>
      <el-dialog v-model="folderDialog" title="新建文件夹" width="480px" :close-on-click-modal="false">
        <el-form label-position="top" @submit.prevent="saveFolder">
          <el-form-item label="目标知识库" required>
            <el-select v-model="folderBaseId" class="w-full" :disabled="loading || isBaseScoped">
              <el-option v-for="base in writableBases" :key="base.id" :label="base.knowledge_base_name" :value="base.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="上级目录">{{ folderParentName }}</el-form-item>
          <el-form-item label="文件夹名称" required>
            <el-input v-model="folderName" maxlength="255" :disabled="loading" />
          </el-form-item>
          <footer class="erp-form-actions">
            <div class="erp-form-actions__primary">
              <el-button :disabled="loading" @click="folderDialog = false">取消</el-button>
              <el-button type="primary" native-type="submit" :loading="loading">创建</el-button>
            </div>
          </footer>
        </el-form>
      </el-dialog>
      <el-dialog v-model="moveFolderDialog" title="移动到文件夹" width="480px" :close-on-click-modal="false">
        <el-form label-position="top" @submit.prevent="saveDocumentMove">
          <el-form-item label="目标目录">
            <el-tree-select v-model="moveDestination" :data="moveFolderTree" :default-expanded-keys="['root']" check-strictly class="w-full" :disabled="loading" />
          </el-form-item>
          <footer class="erp-form-actions">
            <div class="erp-form-actions__primary">
              <el-button :disabled="loading" @click="moveFolderDialog = false">取消</el-button>
              <el-button type="primary" native-type="submit" :loading="loading">移动</el-button>
            </div>
          </footer>
        </el-form>
      </el-dialog>
      <el-dialog v-model="baseDialog" title="关联已有知识库" width="520px">
        <el-form label-width="100px">
          <el-form-item label="知识库服务"
            ><el-select
              v-model="baseForm.connection_id"
              class="w-full"
              @change="chooseConnection"
              ><el-option
                v-for="row in connections.filter((item) => item.is_active)"
                :key="row.id"
                :label="row.connection_name"
                :value="row.id" /></el-select
          ></el-form-item>
          <el-form-item label="知识库"
            ><el-select
              v-model="baseForm.weknora_base_no"
              class="w-full"
              :loading="loading"
              ><el-option
                v-for="row in remoteBases"
                :key="row.external_no"
                :label="row.name || row.external_no"
                :value="row.external_no" /></el-select
          ></el-form-item>
          <el-form-item label="审批设置">
            <el-checkbox v-model="baseForm.is_review_exempt">免审批</el-checkbox>
          </el-form-item>
        </el-form>
        <template #footer
          ><el-button data-action="neutral" @click="baseDialog = false">取消</el-button
          ><el-button data-action="primary" type="primary" :loading="loading" @click="addBase"
            >登记</el-button
          ></template
        >
      </el-dialog>
      <ReadAuthorization
        ref="authorizationDialog"
        @changed="action(loadDocuments)"
      />
      <BaseReviewWorkflow ref="reviewWorkflowDialog" />
      <WorkflowStarterSelector
        ref="uploadReviewerSelector"
        business-type="kb_document_version"
        :requirements="uploadReviewRequirements"
      />
      <DocumentValidation ref="validationDialog" />
      <DocumentVersions
        ref="versionDialog"
        @changed="action(loadDocuments)"
        @sync="(baseId) => sync(baseId)"
      />
    </div>
  </ReListPresentation>
</template>

<style scoped>
:deep(.list-table-with-sidebar) {
  display: flex;
}

.library-sidebar {
  flex: 0 0 220px;
  min-width: 0;
  max-height: 70vh;
  padding: 16px 12px;
  overflow: auto;
  border-inline-end: 1px solid var(--el-border-color-lighter);
}

.library-sidebar h3 {
  margin: 0 0 12px;
  font-size: 14px;
  font-weight: 600;
}

.library-sidebar :deep(.el-tree-node__content) {
  height: 32px;
  border-radius: var(--el-border-radius-base);
}

.library-tree-label {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.library-tree-label > span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

:deep(.list-table-with-sidebar__content) {
  flex: 1;
  min-width: 0;
}

.folder-browser {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 0 0 20px;
}

@media (max-width: 900px) {
  :deep(.list-table-with-sidebar) {
    flex-direction: column;
  }

  .library-sidebar {
    flex: auto;
    max-height: 240px;
    border-inline-end: 0;
    border-bottom: 1px solid var(--el-border-color-lighter);
  }
}

.document-folder-icon {
  margin-right: 6px;
}

.document-search,
.batch-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}
.batch-toolbar {
  padding: 10px 14px;
  border-radius: var(--el-border-radius-base);
  background: var(--el-color-primary-light-9);
}
.base-management-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 20px;
}
.upload-cloud-icon {
  font-size: 48px;
  color: var(--el-color-primary);
  margin-bottom: 12px;
}
.document-pagination {
  justify-content: flex-end;
  margin-top: 16px;
}
.editor-heading {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding-right: 24px;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}

.hint {
  margin: 12px 0;
  color: var(--el-text-color-secondary);
}
</style>
