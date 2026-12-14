<script setup lang="ts">
import { uploadFile } from "@plugins/edu/web/src/api/eduFile";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import WorkflowStarterSelector from "@/components/WorkflowStarterSelector/index.vue";
import type { WorkflowStartRequirements } from "@/api/workflowRuntime";
import { computed, h, nextTick, onMounted, reactive, ref, watch } from "vue";
import { useRouter } from "vue-router";
import {
  ElMessageBox,
  type UploadFile,
  type UploadUserFile
} from "element-plus";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { getListQuery, listQuerySymbol } from "@/utils/listState";
import { hasPerms } from "@/utils/auth";
import {
  addCoursewareToKnowledge,
  coursewareExternalUrl,
  createCoursewareFolder,
  deleteCourseware,
  deleteCoursewareFolder,
  downloadCourseware,
  downloadCoursewareFolder,
  formatCoursewareSize,
  getCoursewareExternalLink,
  getCoursewareKnowledgeOptions,
  getCoursewareKnowledgeReviewRequirements,
  getCoursewareFolderShares,
  getCoursewareOptions,
  getCoursewareSharedUsers,
  listCourseware,
  listMyCoursewareShares,
  moveCourseware,
  publishCoursewareExternalLink,
  renameCourseware,
  renameCoursewareFolder,
  replaceCoursewareFile,
  retryCoursewareKnowledgeSync,
  revokeCoursewareExternalLink,
  revokeMyCoursewareShare,
  searchCoursewareFolderRecipients,
  searchCoursewareRecipients,
  updateCoursewareFolderShares,
  updateCoursewareShares,
  uploadCourseware,
  type CoursewareClassOption,
  type CoursewareExternalLink,
  type CoursewareFileType,
  type CoursewareFolder,
  type CoursewareItem,
  type CoursewareKnowledgeStatus,
  type CoursewareKnowledgeSync,
  type CoursewareMyShare,
  type CoursewareOption,
  type CoursewareOptions,
  type CoursewareRecipient
} from "@plugins/edu/web/src/api/eduCourseware";

defineOptions({ name: "EduCourseware" });

type FolderRow = CoursewareFolder & {
  kind: "folder";
  name: string;
  courseName: string;
};
type FileRow = CoursewareItem & { kind: "file" };
type CoursewareRow = FolderRow | FileRow;

const router = useRouter();
const keyword = ref("");
const courseFilter = ref("");
const typeFilter = ref<CoursewareFileType | "">("");
const shareFilter = ref<"" | "shared" | "private">("");
const uploadVisible = ref(false);
const replacingItem = ref<CoursewareItem | null>(null);
const downloadingFolderId = ref("");
const shareVisible = ref(false);
const externalVisible = ref(false);
const externalItem = ref<{ id: string; name: string; folder: boolean } | null>(null);
const mySharesVisible = ref(false);
const myShares = ref<CoursewareMyShare[]>([]);
const mySharesPage = ref(1);
const mySharesPageSize = 10;
const mySharesTotal = ref(0);
const mySharesLoading = ref(false);
const mySharesRevoking = ref(false);
const mySharesError = ref("");
const externalLink = ref<CoursewareExternalLink | null>(null);
const externalPassword = ref("");
const externalBusy = ref(false);
const externalLoadError = ref("");
const externalUrl = computed(() => externalLink.value ? coursewareExternalUrl(externalLink.value.link_token) : "");
const detailVisible = ref(false);
const uploading = ref(false);
const uploadProgress = ref(0);
const loading = ref(false);
const sharing = ref(false);
const uploadFiles = ref<UploadUserFile[]>([]);
const activeItem = ref<CoursewareItem | null>(null);
const sharingFolder = ref<CoursewareFolder | null>(null);
const savedFolderClasses = ref<CoursewareClassOption[]>([]);
const shareTargetId = computed(() => sharingFolder.value?.id ?? activeItem.value?.id);
const items = ref<CoursewareItem[]>([]);
const folders = ref<CoursewareFolder[]>([]);
const activeFolder = ref<CoursewareFolder | null>(null);
const foldersById = computed(() => new Map(folders.value.map(folder => [folder.id, folder])));
const activePath = computed(() => activeFolder.value ? folderPath(activeFolder.value) : []);
const folderDialog = ref(false);
const folderForm = reactive({ id: "", course_id: "", folder_name: "", parent_folder_id: null as string | null });
const folderSaving = ref(false);
const movingItems = ref<FileRow[]>([]);
const moveDialog = ref(false);
const destinationId = ref("root");
const dragFiles = ref<FileRow[]>([]);
const dropTarget = ref("");
const knowledgeItem = ref<FileRow | null>(null);
const knowledgeOptions = ref<CoursewareOption[]>([]);
const knowledgeBaseId = ref("");
const knowledgeLoading = ref(false);
const savingKnowledge = ref(false);
const knowledgeReviewRequirements = ref<WorkflowStartRequirements>();
const knowledgeReviewerSelector = ref<InstanceType<typeof WorkflowStarterSelector>>();
const changing = ref(false);
const total = ref(0);
const page = ref(1);
const pageSize = ref(20);
const tableRef = ref<{ clearSelection: () => void }>();
const selection = ref<CoursewareRow[]>([]);
const visibleFolders = computed(() => {
  if (typeFilter.value) return [];
  const search = keyword.value.trim().toLowerCase();
  const parentId = activeFolder.value?.id ?? null;
  const searchAllFolders = !parentId && Boolean(search);
  return folders.value.filter(folder =>
    (searchAllFolders || (folder.parent_folder_id ?? null) === parentId) &&
    (!courseFilter.value || folder.course_id === courseFilter.value) &&
    (!shareFilter.value || (shareFilter.value === "shared") === isSharedFolder(folder)) &&
    (!search || [folder.folder_name, folder.course_name].some(name => name.toLowerCase().includes(search)))
  );
});
const tableRows = computed<CoursewareRow[]>(() => {
  // 文件夹集中显示在第一页，分页按课件计数。
  const rows: CoursewareRow[] = [
    ...(page.value === 1 ? visibleFolders.value.map(folder => ({
      ...folder,
      kind: "folder" as const,
      name: folder.folder_name,
      courseName: folder.course_name
    })) : []),
    ...items.value.map(item => ({ ...item, kind: "file" as const }))
  ];
  // 即使当前只有文件夹，也保留通用表格的服务端排序契约。
  Object.defineProperty(rows, listQuerySymbol, { value: getListQuery(items.value) });
  return rows;
});
const selectedIds = computed(() => new Set(selection.value.map(row => row.id)));
const selectedFiles = computed(() =>
  selection.value.filter((row): row is FileRow => row.kind === "file")
);
const replacementTarget = computed(() => {
  const row = selection.value[0];
  return selection.value.length === 1 && row?.kind === "file" && row.canShare ? row : null;
});
const shareSelectionTarget = computed(() => {
  if (selection.value.length !== 1) return null;
  const [row] = selection.value;
  return (row.kind === "folder" ? row.can_manage : row.canShare) ? row : null;
});
const canMoveSelection = computed(() =>
  selectedFiles.value.length === selection.value.length && canMoveFiles(selectedFiles.value)
);
const canDeleteSelection = computed(() =>
  selection.value.length > 0 && selection.value.every(canDeleteRow)
);
const moveFolders = computed(() => commonMoveFolders(movingItems.value));
type MoveNode = { id: string; label: string; disabled?: boolean; children: MoveNode[] };
const moveTree = computed<MoveNode[]>(() => {
  const root: MoveNode = { id: "root", label: "根目录", children: [] };
  if (!moveFolders.value.length) return [root];
  const course: MoveNode = { id: "course", label: movingItems.value[0].courseName, disabled: true, children: [] };
  root.children.push(course);
  const nodes = new Map(moveFolders.value.map(folder => [folder.id, {
    id: folder.id, label: destinationLabel(folder), children: [] as MoveNode[]
  }]));
  for (const folder of moveFolders.value) {
    const parent = folder.parent_folder_id ? nodes.get(folder.parent_folder_id) : undefined;
    (parent ?? course).children.push(nodes.get(folder.id)!);
  }
  return [root];
});
const pendingMoves = computed(() =>
  movingItems.value.filter(item => (item.folder_id || "root") !== destinationId.value)
);
const options = ref<CoursewareOptions>({
  courses: [],
  classes: [],
  canUpload: false,
  manageAll: false
});
const summary = reactive({
  totalCount: 0,
  totalSize: 0,
  sharedCount: 0,
  sharedClassCount: 0
});
const isHighAccess = computed(() => options.value.manageAll);
const courseOptions = computed(() => options.value.courses);
const allowedClasses = computed(() => options.value.classes);
const shareClasses = computed(() => {
  const orgId = sharingFolder.value?.org_id ?? activeItem.value?.org_id;
  const allowed = allowedClasses.value.filter(item => item.org_id === orgId);
  if (!sharingFolder.value) return allowed;
  // 已分享的班级仍可从文件夹中撤回，即使它已不在可新增的班级范围。
  return [...new Map([...savedFolderClasses.value, ...allowed].map(item => [item.value, item])).values()];
});
const shareUserOptions = ref<CoursewareRecipient[]>([]);
const loadingShareUsers = ref(false);
const searchingShareUsers = ref(false);
let shareSearchRequest = 0;

const uploadForm = reactive({
  name: "",
  courseId: "",
  folderId: "",
  description: "",
  file: null as File | null
});

const shareForm = reactive({
  classIds: [] as string[],
  userIds: [] as string[]
});

function ownFolders(courseId: string) {
  return folders.value.filter(folder => folder.can_manage && folder.course_id === courseId);
}

function isSharedFolder(folder: CoursewareFolder) {
  return Boolean(folder.shared_class_count || folder.shared_user_count);
}

function folderPath(folder: CoursewareFolder) {
  const path = [folder];
  let parentId = folder.parent_folder_id;
  while (parentId) {
    const parent = foldersById.value.get(parentId);
    if (!parent) break;
    path.push(parent);
    parentId = parent.parent_folder_id;
  }
  return path.reverse();
}

function destinationLabel(folder: CoursewareFolder) {
  return isSharedFolder(folder) ? `${folder.folder_name}（已共享）` : folder.folder_name;
}

function uploadFolderLabel(folder: CoursewareFolder) {
  return [...folderPath(folder).slice(0, -1).map(parent => parent.folder_name), destinationLabel(folder)].join(" / ");
}

function clearSelection() {
  selection.value = [];
  tableRef.value?.clearSelection();
}

function tableRowClass({ row }: { row: { id: string } }) {
  if (dropTarget.value === row.id) return "courseware-drop-target";
  return selectedIds.value.has(row.id) ? "courseware-row-selected" : "";
}

function commonMoveFolders(files: FileRow[]) {
  const courseId = files[0]?.courseId;
  if (!courseId || !files.every(file => file.courseId === courseId)) return [];
  return ownFolders(courseId);
}

function canMoveFiles(files: FileRow[]) {
  return files.length > 0
    && files.every(file => file.canShare)
    && (files.some(file => !!file.folder_id) || commonMoveFolders(files).length > 0);
}

function canDeleteRow(row: CoursewareRow) {
  return row.kind === "folder" ? row.can_manage : row.canDelete;
}

const fileTypeMeta: Record<
  CoursewareFileType,
  { label: string; icon: string; tone: string }
> = {
  ppt: { label: "演示文稿", icon: "ri:file-ppt-2-line", tone: "orange" },
  pdf: { label: "PDF", icon: "ri:file-pdf-2-line", tone: "red" },
  word: { label: "文档", icon: "ri:file-word-2-line", tone: "blue" },
  image: { label: "图片", icon: "ri:image-2-line", tone: "green" },
  video: { label: "视频", icon: "ri:video-line", tone: "purple" }
};

function classNameOf(id: string) {
  return allowedClasses.value.find(item => item.value === id)?.label || id;
}

function formatDateTime(value?: string) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false
  }).format(new Date(value));
}

async function loadOptions() {
  const result = await getCoursewareOptions();
  options.value = result.data;
}

let listRequest = 0;
let searchTimer = 0;
async function loadList() {
  window.clearTimeout(searchTimer);
  clearSelection();
  const request = ++listRequest;
  const search = keyword.value.trim();
  loading.value = true;
  try {
    const result = await listCourseware({
      page: page.value,
      page_size: pageSize.value,
      keyword: search || undefined,
      folder_id: activeFolder.value?.id ?? (search ? undefined : "root"),
      course_id: courseFilter.value || undefined,
      file_type: typeFilter.value || undefined,
      share_status: shareFilter.value || undefined
    });
    if (request !== listRequest) return;
    items.value = result.data.list;
    folders.value = result.data.folders ?? [];
    total.value = result.data.total;
    Object.assign(summary, result.data.summary);
  } finally {
    if (request === listRequest) loading.value = false;
  }
}

function resetFilters() {
  keyword.value = "";
  courseFilter.value = "";
  typeFilter.value = "";
  shareFilter.value = "";
  page.value = 1;
}

function openUpload(target: CoursewareItem | null = null) {
  replacingItem.value = target;
  uploadForm.name = "";
  uploadForm.courseId = activeFolder.value?.course_id || courseFilter.value || courseOptions.value[0]?.value || "";
  uploadForm.folderId = activeFolder.value?.can_manage ? activeFolder.value.id : "";
  uploadForm.description = "";
  uploadForm.file = null;
  uploadFiles.value = [];
  uploadProgress.value = 0;
  uploadVisible.value = true;
}

function openFolder(folder: CoursewareFolder | null) {
  activeFolder.value = folder;
  resetFilters();
  items.value = [];
  total.value = 0;
  return loadList();
}

function openFolderEditor(folder?: CoursewareFolder) {
  folderForm.id = folder?.id || "";
  folderForm.parent_folder_id = folder ? folder.parent_folder_id : activeFolder.value?.id ?? null;
  folderForm.course_id = folder?.course_id || activeFolder.value?.course_id || courseFilter.value || courseOptions.value[0]?.value || "";
  folderForm.folder_name = folder?.folder_name || "";
  folderDialog.value = true;
}

async function saveFolder() {
  const folder_name = folderForm.folder_name.trim();
  if (!folderForm.course_id || !folder_name || folderSaving.value) return;
  folderSaving.value = true;
  const isRename = Boolean(folderForm.id);
  let sync: CoursewareKnowledgeSync | null = null;
  try {
    if (isRename) sync = (await renameCoursewareFolder(folderForm.id, folder_name)).data.knowledge_sync;
    else await createCoursewareFolder({
      course_id: folderForm.course_id,
      folder_name,
      parent_folder_id: folderForm.parent_folder_id
    });
  } catch (error) {
    message(getHttpErrorMessage(error, "保存文件夹失败"), { type: "error" });
    return;
  } finally {
    folderSaving.value = false;
  }
  folderDialog.value = false;
  if (sync?.failed) message("文件夹已重命名，部分课件目录未同步到知识库", { type: "warning" });
  else message(isRename ? "文件夹已重命名" : "文件夹已新建", { type: "success" });
  if (!isRename) page.value = 1;
  await loadList();
}

function openMove(files: FileRow[]) {
  if (!canMoveFiles(files)) return;
  movingItems.value = files;
  destinationId.value = "root";
  moveDialog.value = true;
}

async function submitMove() {
  const folderId = destinationId.value === "root" ? null : destinationId.value;
  if (!pendingMoves.value.length || (folderId && !moveFolders.value.some(folder => folder.id === folderId))) return;
  const files = pendingMoves.value;
  moveDialog.value = false;
  await moveFilesTo(files, folderId);
}

async function moveFilesTo(files: FileRow[], folderId: string | null) {
  let syncFailures = 0;
  await applyChanges(files, "移动", async row => {
    const result = await moveCourseware(row.id, folderId);
    syncFailures += result.data?.knowledge_sync?.failed ?? 0;
    return result;
  });
  if (syncFailures) message(`${syncFailures} 项课件目录未同步到知识库`, { type: "warning" });
}

function startDrag(event: DragEvent, row: FileRow) {
  const files = selectedIds.value.has(row.id) && canMoveSelection.value ? selectedFiles.value : [row];
  if (!event.dataTransfer || !canMoveFiles(files) || changing.value) {
    event.preventDefault();
    return;
  }
  dragFiles.value = files;
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("application/x-courseware", row.id);
}

function endDrag() {
  dragFiles.value = [];
  dropTarget.value = "";
}

function canDrop(folder: CoursewareFolder | null) {
  const files = dragFiles.value;
  if (!files.length || changing.value) return false;
  return folder
    ? folder.can_manage && files.every(file => file.courseId === folder.course_id)
      && files.some(file => file.folder_id !== folder.id)
    : files.some(file => !!file.folder_id);
}

function dragOver(event: DragEvent, folder: CoursewareFolder | null) {
  if (!canDrop(folder)) return;
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
  dropTarget.value = folder?.id || "root";
}

function dragLeave(event: DragEvent) {
  if (event.relatedTarget instanceof Node && (event.currentTarget as HTMLElement).contains(event.relatedTarget)) return;
  dropTarget.value = "";
}

async function dropFiles(event: DragEvent, folder: CoursewareFolder | null) {
  if (!canDrop(folder)) return;
  event.preventDefault();
  const folderId = folder?.id || null;
  const files = dragFiles.value.filter(file => (file.folder_id || null) !== folderId);
  endDrag();
  await moveFilesTo(files, folderId);
}

function handleUploadChange(uploadFile: UploadFile) {
  const raw = uploadFile.raw;
  if (!raw) return;
  const extension = raw.name.split(".").pop()?.toLowerCase() || "";
  const supported = [
    "ppt",
    "pptx",
    "pdf",
    "doc",
    "docx",
    "png",
    "jpg",
    "jpeg",
    "webp",
    "mp4",
    "webm"
  ];
  if (!supported.includes(extension)) {
    uploadFiles.value = [];
    uploadForm.file = null;
    message("暂不支持该文件类型", { type: "warning" });
    return;
  }
  if (raw.size > 100 * 1024 * 1024) {
    uploadFiles.value = [];
    uploadForm.file = null;
    message("单个文件不能超过 100 MB", { type: "warning" });
    return;
  }
  uploadForm.file = raw;
  uploadForm.name = raw.name.replace(/\.[^.]+$/, "");
}

function handleUploadRemove() {
  uploadForm.file = null;
  uploadForm.name = "";
}

async function submitUpload() {
  if (uploading.value) return;
  const target = replacingItem.value;
  if (!uploadForm.file) {
    message("请先选择课件文件", { type: "warning" });
    return;
  }
  if (!target && (!uploadForm.name.trim() || !uploadForm.courseId)) {
    message("请填写课件名称并选择课程", { type: "warning" });
    return;
  }
  uploading.value = true;
  uploadProgress.value = 0;
  try {
    // 课件文件先直传到文件中心（场景 courseware），再提交课件信息
    const file = await uploadFile(uploadForm.file, "courseware");
    uploadProgress.value = 70;
    const { data } = target ? await replaceCoursewareFile(target.id, file.id) : await uploadCourseware({
      name: uploadForm.name.trim(),
      course_id: uploadForm.courseId,
      folder_id: uploadForm.folderId || null,
      description: uploadForm.description.trim(),
      file_id: file.id
    });
    uploadProgress.value = 100;
    uploadVisible.value = false;
    const action = target ? "原件已覆盖" : "课件已上传";
    notifyKnowledgeSync(data.knowledge_sync, action);
    if (target) {
      await loadList();
    } else {
      const destination = folders.value.find(folder => folder.id === uploadForm.folderId) || null;
      if (destination?.id !== activeFolder.value?.id) await openFolder(destination);
      else {
        page.value = 1;
        await loadList();
      }
    }
  } catch (error) {
    message(getHttpErrorMessage(error, uploadVisible.value ? "上传失败" : "刷新列表失败"), { type: "error" });
  } finally {
    uploading.value = false;
  }
}

const knowledgeStatusLabel: Record<CoursewareKnowledgeStatus, string> = {
  unsynced: "未同步", draft: "已归档 · 草稿", review: "审核中",
  syncing: "发布中", synced: "已同步", failed: "发布失败",
  uncertain: "待核对发布结果", rejected: "已驳回 / 撤回"
};

function openKnowledgeVersion(id: string) {
  return router.push({ name: "KnowledgeAuthorization", query: { id } });
}

function notifyKnowledgeSync(sync: CoursewareKnowledgeSync | null | undefined, action: string) {
  if (sync?.failed) message(`${action}，知识库同步未完成`, { type: "warning" });
  else if (sync?.drafts) {
    const reason = sync.draft_reasons?.join("；") || "请在知识库中查看草稿的提交条件";
    message(`${action}，已归档为知识库草稿。${reason}`, { type: "warning" });
  }
  else if (sync?.archived) message(`${action}，已归档到知识库`, { type: "success" });
  else message(action, { type: "success" });
}

async function syncKnowledge(item: FileRow) {
  if (changing.value) return;
  changing.value = true;
  try {
    const { data } = await retryCoursewareKnowledgeSync(item.id);
    notifyKnowledgeSync(data.knowledge_sync, "同步请求已处理");
    await loadList();
  } catch (error) {
    message(getHttpErrorMessage(error, "知识库同步失败"), { type: "error" });
  } finally {
    changing.value = false;
  }
}

function openPresentation(item: any) {
  router.push("/education/courseware/presentation/" + item.id);
}

function openDetail(item: any) {
  activeItem.value = item;
  detailVisible.value = true;
}

async function downloadItem(item: any) {
  // 后端鉴权后签发临时链接，文件直接从文件中心下载
  const { data } = await downloadCourseware(item.id);
  startDownload(data.url, item.fileName, true);
  message("文件已开始下载", { type: "success" });
}

function startDownload(url: string, name: string, newTab = false) {
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  if (newTab) link.target = "_blank";
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
}

async function downloadFolder(folder: CoursewareFolder) {
  if (downloadingFolderId.value) return;
  downloadingFolderId.value = folder.id;
  try {
    const blob = await downloadCoursewareFolder(folder.id);
    const url = URL.createObjectURL(blob);
    startDownload(url, `${folder.folder_name}.zip`);
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    message(getHttpErrorMessage(error, "下载文件夹失败"), { type: "error" });
  } finally {
    downloadingFolderId.value = "";
  }
}

function openShare(item: CoursewareItem | CoursewareFolder) {
  if ("folder_name" in item) {
    if (!item.can_manage) return;
    sharingFolder.value = item;
    savedFolderClasses.value = [];
    shareForm.classIds = [];
    shareVisible.value = true;
    return;
  }
  if (!item.canShare) return;
  sharingFolder.value = null;
  activeItem.value = item;
  shareForm.classIds = item.sharedClassIds.filter(id =>
    allowedClasses.value.some(option => option.value === id)
  );
  shareVisible.value = true;
}

async function loadSharedUsers() {
  const id = shareTargetId.value;
  if (!id) return;
  shareSearchRequest += 1;
  searchingShareUsers.value = false;
  loadingShareUsers.value = true;
  shareForm.userIds = [];
  shareUserOptions.value = [];
  try {
    if (sharingFolder.value) {
      const { data } = await getCoursewareFolderShares(id);
      if (shareTargetId.value !== id) return;
      savedFolderClasses.value = data.classes;
      shareForm.classIds = data.classes.map(item => item.value);
      shareUserOptions.value = data.users;
    } else {
      const { data } = await getCoursewareSharedUsers(id);
      if (shareTargetId.value !== id) return;
      shareUserOptions.value = data;
    }
    shareForm.userIds = shareUserOptions.value.map(item => item.id);
    void searchShareUsers("");
  } catch (error) {
    message(getHttpErrorMessage(error, "读取个人分享失败"), { type: "error" });
    shareVisible.value = false;
  } finally {
    loadingShareUsers.value = false;
  }
}

async function searchShareUsers(keyword: string) {
  const request = ++shareSearchRequest;
  const id = shareTargetId.value;
  const searchRecipients = sharingFolder.value ? searchCoursewareFolderRecipients : searchCoursewareRecipients;
  const search = keyword.trim();
  searchingShareUsers.value = Boolean(id);
  try {
    const data = id ? (await searchRecipients(id, search)).data : [];
    if (request !== shareSearchRequest || shareTargetId.value !== id) return;
    const selected = shareUserOptions.value.filter(item => shareForm.userIds.includes(item.id));
    shareUserOptions.value = [...new Map([...selected, ...data].map(item => [item.id, item])).values()];
  } catch (error) {
    if (request === shareSearchRequest) message(getHttpErrorMessage(error, "搜索接收人失败"), { type: "error" });
  } finally {
    if (request === shareSearchRequest) searchingShareUsers.value = false;
  }
}

function openExternalShare(item: CoursewareItem | CoursewareFolder) {
  if (externalBusy.value) return;
  shareVisible.value = false;
  externalItem.value = "folder_name" in item
    ? { id: item.id, name: item.folder_name, folder: true }
    : { id: item.id, name: item.name, folder: false };
  externalPassword.value = "";
  externalLink.value = null;
  externalLoadError.value = "";
  externalVisible.value = true;
  void loadExternalLink();
}

async function loadMyShares(page = 1) {
  mySharesLoading.value = true;
  mySharesError.value = "";
  try {
    let { data } = await listMyCoursewareShares(page, mySharesPageSize);
    const lastPage = Math.max(1, Math.ceil(data.total / mySharesPageSize));
    if (page > lastPage) {
      page = lastPage;
      ({ data } = await listMyCoursewareShares(page, mySharesPageSize));
    }
    mySharesPage.value = page;
    myShares.value = data.list;
    mySharesTotal.value = data.total;
  } catch (error) {
    mySharesError.value = getHttpErrorMessage(error, "读取我的分享失败");
  } finally {
    mySharesLoading.value = false;
  }
}

function openMyShares() {
  mySharesVisible.value = true;
  void loadMyShares();
}

async function revokeMyShare(row: CoursewareMyShare, channel: "internal" | "external") {
  if (mySharesLoading.value || mySharesRevoking.value) return;
  const action = channel === "external" ? "撤回外链" : "取消站内分享";
  mySharesRevoking.value = true;
  try {
    try {
      await ElMessageBox.confirm(`确认${action}「${row.name}」？`, action, { type: "warning" });
    } catch {
      return;
    }
    await revokeMyCoursewareShare(row, channel);
    message(`${action}成功`, { type: "success" });
    await Promise.all([loadMyShares(mySharesPage.value), loadList()]);
  } catch (error) {
    message(getHttpErrorMessage(error, `${action}失败`), { type: "error" });
  } finally {
    mySharesRevoking.value = false;
  }
}

async function loadExternalLink() {
  if (!externalItem.value) return;
  externalBusy.value = true;
  externalLoadError.value = "";
  try {
    const { data } = await getCoursewareExternalLink(externalItem.value.id, externalItem.value.folder);
    externalLink.value = data;
  } catch (error) {
    externalLoadError.value = getHttpErrorMessage(error, "读取外部分享失败");
  } finally {
    externalBusy.value = false;
  }
}

async function publishExternalLink() {
  if (!externalItem.value || externalBusy.value) return;
  const password = externalPassword.value;
  if (password && (password.trim().length < 6 || new TextEncoder().encode(password).length > 72)) {
    message("访问密码至少 6 个字符，且最多 72 字节", { type: "warning" });
    return;
  }
  externalBusy.value = true;
  try {
    const { data } = await publishCoursewareExternalLink(externalItem.value.id, password, externalItem.value.folder);
    externalLink.value = data;
    externalPassword.value = "";
    message("外部链接已生成", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "生成外部链接失败"), { type: "error" });
  } finally {
    externalBusy.value = false;
  }
}

async function revokeExternalLink() {
  if (!externalItem.value || externalBusy.value) return;
  externalBusy.value = true;
  try {
    await revokeCoursewareExternalLink(externalItem.value.id, externalItem.value.folder);
    externalLink.value = null;
    message("外部链接已撤回", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "撤回外部链接失败"), { type: "error" });
  } finally {
    externalBusy.value = false;
  }
}

async function copyExternalLink(url: string) {
  try {
    await navigator.clipboard.writeText(url);
    message("链接已复制", { type: "success" });
  } catch {
    void ElMessageBox.prompt("请选中链接后手动复制", "复制链接", {
      inputValue: url,
      showCancelButton: false,
      confirmButtonText: "关闭"
    }).catch(() => undefined);
  }
}

async function submitShare() {
  const id = shareTargetId.value;
  if (!id || loadingShareUsers.value || sharing.value) return;
  const saveShares = sharingFolder.value ? updateCoursewareFolderShares : updateCoursewareShares;
  sharing.value = true;
  try {
    const selectedClasses = shareForm.classIds.filter(id => shareClasses.value.some(item => item.value === id));
    await saveShares(id, selectedClasses, shareForm.userIds);
    shareVisible.value = false;
    await loadList();
    message("分享范围已保存", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "保存分享范围失败"), { type: "error" });
  } finally {
    sharing.value = false;
  }
}

async function openRename(item: FileRow) {
  const input = await ElMessageBox.prompt("请输入新的课件名称", "重命名", {
    inputValue: item.name,
    inputValidator: value => !!value?.trim() && value.trim().length <= 128 || "请输入 1 至 128 个字符",
    confirmButtonText: "保存",
    cancelButtonText: "取消"
  }).catch(() => null);
  if (input) await applyChanges([item], "重命名", () => renameCourseware(item.id, input.value.trim()));
}

async function openKnowledge(item: FileRow) {
  knowledgeItem.value = item;
  knowledgeBaseId.value = "";
  knowledgeOptions.value = [];
  knowledgeLoading.value = true;
  try {
    const { data } = await getCoursewareKnowledgeOptions(item.id);
    knowledgeOptions.value = data;
    if (data.length === 1) knowledgeBaseId.value = data[0].value;
  } catch (error) {
    knowledgeItem.value = null;
    message(getHttpErrorMessage(error, "读取知识库失败"), { type: "error" });
  } finally {
    knowledgeLoading.value = false;
  }
}

async function submitKnowledge() {
  const item = knowledgeItem.value;
  const baseId = knowledgeBaseId.value;
  if (!item || !baseId || savingKnowledge.value) return;
  savingKnowledge.value = true;
  try {
    let requirements: WorkflowStartRequirements | null = null;
    try {
      requirements = (await getCoursewareKnowledgeReviewRequirements(item.id, baseId)).data;
    } catch (error) {
      // 审核流程未配置时仍可复制文件，由提交结果说明原因。
      if ((error as { response?: { status?: number } }).response?.status !== 400) throw error;
    }
    let choices = {};
    if (requirements?.selection_nodes.length) {
      knowledgeReviewRequirements.value = requirements;
      await nextTick();
      const selected = await knowledgeReviewerSelector.value?.collect(item.org_id);
      if (!selected) return;
      choices = selected;
    }
    const { data } = await addCoursewareToKnowledge(item.id, baseId, choices);
    knowledgeItem.value = null;
    if (data.submission_error || data.status_code === "draft") {
      message(`课件已保存在知识库，提交未完成。${data.submission_error || "请在版本与发布中检查状态。"}`, { type: "warning", duration: 6000 });
    } else if (data.publish_status_code === "failed") {
      message("课件发布失败，请在目标知识库查看发布记录。", { type: "warning" });
    } else if (data.status_code === "review") {
      message("课件已提交审核", { type: "success" });
    } else if (data.status_code === "approved") {
      message("课件已加入发布队列", { type: "success" });
    } else {
      message("目标知识库已有此课件，请在版本与发布中查看。", { type: "info" });
    }
  } catch (error) {
    message(getHttpErrorMessage(error, "添加到知识库失败"), { type: "error" });
  } finally {
    savingKnowledge.value = false;
  }
}

async function removeRows(rows: CoursewareRow[]) {
  if (changing.value || !rows.length || !rows.every(canDeleteRow)) return;
  const folderRows = rows.filter(row => row.kind === "folder");
  const fileRows = rows.filter(row => row.kind === "file");
  const target = rows.length === 1 ? `「${rows[0].name}」` : `选中的 ${rows.length} 项`;
  const tips = [`确认删除${target}？`];
  if (folderRows.length) tips.push("含有课件或子文件夹的文件夹会保留。");
  if (fileRows.some(row => row.sharedClassIds.length || row.shared_user_count || row.inherited_share)) {
    tips.push("删除已分享的课件后，接收人将无法继续查看。");
  }
  try {
    await ElMessageBox.confirm(tips.join(""), "确认删除", {
      confirmButtonClass: "app-button-danger",
      type: "warning",
      confirmButtonText: "确认删除",
      cancelButtonText: "取消"
    });
  } catch {
    return;
  }
  // 先删除文件夹，保证混选时仍按操作前的目录内容判断是否为空。
  await applyChanges([...folderRows, ...fileRows], "删除", row =>
    row.kind === "folder" ? deleteCoursewareFolder(row.id) : deleteCourseware(row.id)
  );
}

async function applyChanges(
  rows: CoursewareRow[],
  action: string,
  request: (row: CoursewareRow) => Promise<{ code: number; message: string }>
) {
  if (changing.value) return;
  changing.value = true;
  const failures: string[] = [];
  try {
    for (const row of rows) {
      try {
        const result = await request(row);
        if (result.code !== 0) throw new Error(result.message);
      } catch (error) {
        failures.push(`${row.name}：${getHttpErrorMessage(error)}`);
      }
    }
    try {
      await loadList();
      page.value = Math.min(page.value, Math.max(1, Math.ceil(total.value / pageSize.value)));
    } catch (error) {
      message(getHttpErrorMessage(error, "刷新列表失败"), { type: "warning" });
    }
  } finally {
    changing.value = false;
  }
  const succeeded = rows.length - failures.length;
  if (!failures.length) {
    message(`已${action} ${succeeded} 项`, { type: "success" });
    return;
  }
  await ElMessageBox.alert(
    h("ul", { style: { maxHeight: "240px", overflowY: "auto" } },
      failures.map(failure => h("li", failure))
    ),
    `${action}成功 ${succeeded} 项，失败 ${failures.length} 项`,
    { type: "warning", confirmButtonText: "知道了" }
  ).catch(() => undefined);
}

watch([keyword, courseFilter, typeFilter, shareFilter], () => {
  clearSelection();
  page.value = 1;
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(loadList, 250);
});
watch([page, pageSize], loadList);
onMounted(async () => {
  await loadOptions();
  await loadList();
});
function searchList() {
  page.value = 1;
  return loadList();
}

function resetList() {
  resetFilters();
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <div class="courseware-page list-page list-presentation-container">
    <ReListHeading data-list-key="index-0">
      <template #title>课件云盘</template>
    </ReListHeading>
<section class="metrics-grid list-page-summary">
      <div class="metric-card">
        <span class="metric-icon metric-icon--blue">
          <IconifyIconOnline icon="ri:file-copy-2-line" />
        </span>
        <div>
          <span>课件总数</span><strong>{{ summary.totalCount }}</strong>
        </div>
      </div>
      <div class="metric-card">
        <span class="metric-icon metric-icon--green">
          <IconifyIconOnline icon="ri:share-forward-line" />
        </span>
        <div>
          <span>已分享课件</span><strong>{{ summary.sharedCount }}</strong>
        </div>
      </div>
      <div class="metric-card">
        <span class="metric-icon metric-icon--purple">
          <IconifyIconOnline icon="ri:group-line" />
        </span>
        <div>
          <span>覆盖班级</span><strong>{{ summary.sharedClassCount }}</strong>
        </div>
      </div>
      <div class="metric-card">
        <span class="metric-icon metric-icon--orange">
          <IconifyIconOnline icon="ri:database-2-line" />
        </span>
        <div>
          <span>已用空间</span><strong>{{ formatCoursewareSize(summary.totalSize) }}</strong>
        </div>
      </div>
    </section>

    <section class="list-section">

      <section class="list-query-panel">
        <div class="filter-bar list-filters">
          <el-input
            v-model="keyword"
            clearable
            placeholder="请输入文件夹、课件、课程或上传人"
            class="keyword-input"
          >
            <template #prefix
              ><IconifyIconOnline icon="ri:search-line"
            /></template>
          </el-input>
          <el-select
            v-model="courseFilter" filterable
            clearable
            :disabled="!!activeFolder"
            placeholder="请选择课程"
            class="filter-select"
          >
            <el-option
              v-for="course in courseOptions"
              :key="course.value"
              :label="course.label"
              :value="course.value"
            />
          </el-select>
          <el-select
            v-model="typeFilter"
            clearable
            placeholder="请选择类型"
            class="filter-select"
          >
            <el-option
              v-for="(meta, key) in fileTypeMeta"
              :key="key"
              :label="meta.label"
              :value="key"
            />
          </el-select>
          <el-select
            v-model="shareFilter"
            clearable
            placeholder="请选择分享状态"
            class="filter-select"
          >
            <el-option label="已分享" value="shared" />
            <el-option label="未分享" value="private" />
          </el-select>
          <div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchList"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetList">重置</el-button>
          </div>
        </div>

        <ReListTable
          ref="tableRef"
          :list-heading="false"
          list-key="index-0"
          :list-refresh="loadList"
          v-loading="loading || changing"
          :data="tableRows"
          row-key="id"
          :row-class-name="tableRowClass"
          class="courseware-table"
          empty-text="暂无文件夹或课件"
          @selection-change="selection = $event"
        >
          <el-table-column type="selection" width="48" />
          <el-table-column prop="courseName" label="课程" min-width="130" />
          <el-table-column prop="name" label="名称" min-width="280">
            <template #default="{ row }">
              <button
                v-if="row.kind === 'folder'"
                class="file-cell"
                type="button"
                @click="openFolder(row as FolderRow)"
                @dragover="dragOver($event, row as FolderRow)"
                @dragleave="dragLeave"
                @drop="dropFiles($event, row as FolderRow)"
              >
                <span class="file-icon file-icon--folder"><IconifyIconOnline icon="ri:folder-3-fill" /></span>
                <span class="file-copy"><strong>{{ row.name }}</strong><small>文件夹</small></span>
              </button>
              <button
                v-else
                class="file-cell"
                type="button"
                :draggable="canMoveFiles([row as FileRow])"
                @click="openDetail(row)"
                @dragstart="startDrag($event, row as FileRow)"
                @dragend="endDrag"
              >
                <span
                  class="file-icon"
                  :class="'file-icon--' + fileTypeMeta[row.fileType].tone"
                >
                  <IconifyIconOnline :icon="fileTypeMeta[row.fileType].icon" />
                </span>
                <span class="file-copy">
                  <strong>{{ row.name }}</strong>
                  <small
                    >{{ row.fileName }} ·
                    {{ formatCoursewareSize(row.size) }}</small
                  >
                </span>
              </button>
            </template>
          </el-table-column>
          <el-table-column
            prop="uploaderName"
            v-if="isHighAccess"
            label="上传人"
            min-width="120"
          >
            <template #default="{ row }">
              <div v-if="row.kind === 'file'" class="teacher-cell">
                <el-avatar :key="row.uploader_avatar_url" :size="28" :src="row.uploader_avatar_url || undefined" aria-hidden="true">
                  <IconifyIconOnline icon="ri:user-line" />
                </el-avatar>
                {{ row.uploaderName }}
              </div>
              <span v-else class="empty-cell">—</span>
            </template>
          </el-table-column>
          <el-table-column prop="sharedClassIds" label="分享对象" min-width="250">
            <template #default="{ row }">
              <template v-if="row.kind === 'folder'">
                <div v-if="row.shared_class_count || row.shared_user_count" class="class-tags">
                  <el-tag v-if="row.shared_class_count" effect="plain" round>{{ row.shared_class_count }} 个班级</el-tag>
                  <el-tag v-if="row.shared_user_count" type="success" effect="plain" round>{{ row.shared_user_count }} 位指定人员</el-tag>
                </div>
                <span v-else class="empty-cell">—</span>
              </template>
              <div v-else-if="row.sharedClassIds.length || row.shared_user_count || row.inherited_share" class="class-tags">
                <el-tag v-if="row.inherited_share" type="info" effect="plain" round>随文件夹共享</el-tag>
                <el-tag v-if="row.shared_user_count" type="success" effect="plain" round>
                  {{ row.shared_user_count }} 位指定人员
                </el-tag>
                <el-tag
                  v-for="classId in row.sharedClassIds.slice(0, 2)"
                  :key="classId"
                  effect="plain"
                  round
                >
                  {{ classNameOf(classId) }}
                </el-tag>
                <el-tag v-if="row.sharedClassIds.length > 2" type="info" round>
                  +{{ row.sharedClassIds.length - 2 }}
                </el-tag>
              </div>
              <span v-else class="private-state"
                ><IconifyIconOnline icon="ri:lock-line" /> 仅自己可见</span
              >
            </template>
          </el-table-column>
          <el-table-column prop="updated_at" label="修改时间" min-width="175">
            <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
          </el-table-column>
          <el-table-column label="知识库" min-width="130">
            <template #default="{ row }">
              <el-tag v-if="row.knowledge_status" :type="row.knowledge_status === 'synced' ? 'success' : ['failed', 'uncertain', 'rejected'].includes(row.knowledge_status) ? 'warning' : 'info'" effect="plain">
                {{ knowledgeStatusLabel[(row as FileRow).knowledge_status!] }}
              </el-tag>
              <span v-else class="empty-cell">{{ row.kind === 'file' ? '未绑定' : '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="144" fixed="right">
            <template #default="{ row }">
              <div class="courseware-row-actions">
                <el-tooltip v-if="row.kind === 'folder' ? row.can_manage : row.canShare" content="分享" placement="top">
                  <el-button class="row-icon-button" link aria-label="分享" @click="openShare(row as CoursewareRow)">
                    <IconifyIconOnline icon="ri:share-line" />
                  </el-button>
                </el-tooltip>
                <el-tooltip :content="row.kind === 'folder' ? '下载 ZIP' : '下载'" placement="top">
                  <el-button class="row-icon-button" link :aria-label="row.kind === 'folder' ? '下载 ZIP' : '下载'"
                    :loading="downloadingFolderId === row.id" :disabled="row.kind === 'folder' && !!downloadingFolderId"
                    @click="row.kind === 'folder' ? downloadFolder(row as FolderRow) : downloadItem(row)">
                    <IconifyIconOnline icon="ri:download-2-line" />
                  </el-button>
                </el-tooltip>
                <el-dropdown
                  v-if="canDeleteRow(row as CoursewareRow) || (row.kind === 'file' && (row.canShare || row.knowledge_version_id))"
                  trigger="click"
                  placement="bottom-end"
                >
                  <el-button class="row-icon-button" link aria-label="更多操作" title="更多操作">
                    <IconifyIconOnline icon="ri:more-fill" />
                  </el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item v-if="row.kind === 'file' && row.canShare" @click="openUpload(row as FileRow)">
                        <IconifyIconOnline class="menu-icon" icon="ri:upload-cloud-2-line" />覆盖上传
                      </el-dropdown-item>
                      <el-dropdown-item v-if="row.kind === 'folder'" @click="openFolderEditor(row as FolderRow)">
                        <IconifyIconOnline class="menu-icon" icon="ri:pencil-line" />重命名
                      </el-dropdown-item>
                      <el-dropdown-item v-if="row.kind === 'file' && row.canShare" @click="openRename(row as FileRow)">
                        <IconifyIconOnline class="menu-icon" icon="ri:pencil-line" />重命名
                      </el-dropdown-item>
                      <el-dropdown-item v-if="row.kind === 'file' && canMoveFiles([row as FileRow])" @click="openMove([row as FileRow])">
                        <IconifyIconOnline class="menu-icon" icon="ri:folder-transfer-line" />移动到
                      </el-dropdown-item>
                      <el-dropdown-item v-if="row.kind === 'file' && row.canShare && row.knowledge_status && ['unsynced', 'draft', 'synced'].includes(row.knowledge_status)" @click="syncKnowledge(row as FileRow)">
                        <IconifyIconOnline class="menu-icon" icon="ri:refresh-line" />同步到课程知识库
                      </el-dropdown-item>
                      <el-dropdown-item v-if="row.kind === 'file' && row.knowledge_version_id" @click="openKnowledgeVersion(row.knowledge_version_id)">
                        <IconifyIconOnline class="menu-icon" icon="ri:file-list-2-line" />查看发布详情
                      </el-dropdown-item>
                      <el-dropdown-item v-if="row.kind === 'file' && row.can_add_knowledge && !row.knowledge_status" @click="openKnowledge(row as FileRow)">
                        <IconifyIconOnline class="menu-icon" icon="ri:book-2-line" />添加到知识库
                      </el-dropdown-item>
                      <el-dropdown-item v-if="canDeleteRow(row as CoursewareRow)" data-action="danger" @click="removeRows([row as CoursewareRow])">
                        <IconifyIconOnline class="menu-icon" icon="ri:delete-bin-line" />删除
                      </el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </div>
            </template>
          </el-table-column>

          <template #list-actions>
            <div class="list-action-group">
              <div class="folder-location">
                <nav class="folder-path" aria-label="课件目录">
                  <el-button
                    v-if="activeFolder"
                    class="folder-path-button"
                    :class="{ 'root-drop-target': dropTarget === 'root' }"
                    link
                    @click="openFolder(null)"
                    @dragover="dragOver($event, null)"
                    @dragleave="dragLeave"
                    @drop="dropFiles($event, null)"
                  >根目录</el-button>
                  <span v-else aria-current="location">根目录</span>
                  <span v-for="(folder, index) in activePath" :key="folder.id" class="folder-path-segment">
                    <span class="folder-path-separator" aria-hidden="true">/</span>
                    <span v-if="index === activePath.length - 1" aria-current="location">{{ folder.folder_name }}</span>
                    <el-button v-else class="folder-path-button" link @click="openFolder(folder)">{{ folder.folder_name }}</el-button>
                  </span>
                </nav>
                <el-tag v-if="activeFolder" class="folder-course-tag" effect="plain">{{ activeFolder.course_name }}</el-tag>
              </div>
              <el-button v-if="activeFolder?.can_manage && !selection.length" @click="openShare(activeFolder)">
                <template #icon><IconifyIconOnline icon="ri:share-line" /></template>
                分享
              </el-button>
              <div v-if="selection.length" class="selection-toolbar">
                <span aria-live="polite">已选 {{ selection.length }} 项</span>
                <el-button v-if="shareSelectionTarget" :disabled="changing" @click="openShare(shareSelectionTarget)">
                  <template #icon><IconifyIconOnline icon="ri:share-line" /></template>
                  分享
                </el-button>
                <ActionButton v-if="replacementTarget" intent="upload" :disabled="changing" @click="openUpload(replacementTarget)">
                  <template #icon><IconifyIconOnline icon="ri:upload-cloud-2-line" /></template>
                  覆盖上传
                </ActionButton>
                <el-button v-if="canMoveSelection" :disabled="changing" @click="openMove(selectedFiles)">
                  <template #icon><IconifyIconOnline icon="ri:folder-transfer-line" /></template>
                  移动到
                </el-button>
                <el-button v-if="canDeleteSelection" type="danger" plain :disabled="changing" @click="removeRows(selection)">
                  <template #icon><IconifyIconOnline icon="ri:delete-bin-line" /></template>
                  删除
                </el-button>
                <el-button link :disabled="changing" @click="clearSelection">取消选择</el-button>
              </div>
              <template v-else>
                <el-button v-if="hasPerms('courseware:create') || hasPerms('courseware:update')" @click="openMyShares">
                  <template #icon><IconifyIconOnline icon="ri:share-forward-line" /></template>
                  我的分享
                </el-button>
                <ActionButton v-if="options.canUpload && (!activeFolder || activeFolder.can_manage)" intent="upload" @click="openUpload()">
                  <template #icon><IconifyIconOnline icon="ri:upload-cloud-2-line" /></template>
                  上传课件
                </ActionButton>
                <ActionButton v-if="options.canUpload && (activeFolder ? activeFolder.can_manage : courseOptions.length > 0)" intent="create" @click="openFolderEditor()">
                  <template #icon><IconifyIconOnline icon="ri:folder-add-line" /></template>
                  新建文件夹
                </ActionButton>
              </template>
            </div>
          </template>

          <template #list-pagination
            ><div class="table-footer">

              <span v-if="visibleFolders.length" class="list-item-count">
                {{ visibleFolders.length }} 个文件夹，课件按页显示
              </span>
              <ReListPagination
                v-model:current-page="page"
                v-model:page-size="pageSize"
                :total="total"
                :disabled="changing"
              /></div
          ></template>
        </ReListTable>
      </section>
    </section>

    <el-dialog v-model="folderDialog" :title="folderForm.id ? '重命名文件夹' : '新建文件夹'" width="min(440px, 92vw)" append-to-body>
      <el-form label-position="top" @submit.prevent="saveFolder">
        <el-form-item v-if="!folderForm.id" label="所属课程" required>
          <el-select v-model="folderForm.course_id" :disabled="!!folderForm.parent_folder_id" placeholder="请选择课程">
            <el-option v-for="course in courseOptions" :key="course.value" :label="course.label" :value="course.value" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="!folderForm.id" label="新建位置">
          {{ ["根目录", ...activePath.map(folder => folder.folder_name)].join(" / ") }}
        </el-form-item>
        <el-form-item label="文件夹名称" required>
          <el-input v-model="folderForm.folder_name" maxlength="128" placeholder="请输入文件夹名称" />
        </el-form-item>
        <div class="erp-form-actions">
          <el-button @click="folderDialog = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="folderSaving" :disabled="!folderForm.course_id || !folderForm.folder_name.trim()">保存</el-button>
        </div>
      </el-form>
    </el-dialog>

    <el-dialog v-model="moveDialog" :title="`移动 ${movingItems.length} 份课件`" width="min(440px, 92vw)" append-to-body>
      <el-form label-position="top" @submit.prevent="submitMove">
        <el-form-item label="选择目标文件夹">
          <el-tree
            class="move-folder-tree"
            :data="moveTree"
            node-key="id"
            default-expand-all
            :expand-on-click-node="false"
            :current-node-key="destinationId"
            @node-click="node => { if (!node.disabled) destinationId = node.id }"
          >
            <template #default="{ data }">
              <span class="move-folder-node" :class="{ 'move-folder-node-selected': data.id === destinationId }">
                <IconifyIconOnline :icon="data.disabled ? 'ri:book-open-line' : 'ri:folder-3-line'" />
                {{ data.label }}
              </span>
            </template>
          </el-tree>
        </el-form-item>
        <div class="erp-form-actions">
          <el-button @click="moveDialog = false">取消</el-button>
          <el-button type="primary" native-type="submit" :disabled="!pendingMoves.length || changing">确认移动</el-button>
        </div>
      </el-form>
    </el-dialog>

    <el-dialog
      :model-value="!!knowledgeItem"
      title="添加到知识库"
      width="min(440px, 92vw)"
      append-to-body
      :show-close="!knowledgeLoading && !savingKnowledge"
      :close-on-click-modal="false"
      :close-on-press-escape="!knowledgeLoading && !savingKnowledge"
      @close="knowledgeItem = null"
    >
      <el-form label-position="top" @submit.prevent="submitKnowledge">
        <el-form-item label="目标知识库">
          <el-select v-model="knowledgeBaseId" :loading="knowledgeLoading" :disabled="savingKnowledge" placeholder="请选择知识库" class="w-full">
            <el-option v-for="item in knowledgeOptions" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <p class="share-tip">
          {{ !knowledgeLoading && !knowledgeOptions.length ? "当前组织暂无可添加的知识库。" : "复制后立即提交。免审库直接排队发布，其他知识库审批通过后发布。" }}
        </p>
        <div class="erp-form-actions">
          <el-button :disabled="knowledgeLoading || savingKnowledge" @click="knowledgeItem = null">取消</el-button>
          <el-button type="primary" native-type="submit" :disabled="!knowledgeBaseId" :loading="savingKnowledge">复制并提交</el-button>
        </div>
      </el-form>
    </el-dialog>

    <WorkflowStarterSelector
      ref="knowledgeReviewerSelector"
      business-type="kb_document_version"
      :requirements="knowledgeReviewRequirements"
    />

    <el-dialog
      v-model="uploadVisible"
      :title="replacingItem ? '覆盖上传' : '上传课件'"
      width="620px"
      :show-close="!uploading"
      :close-on-click-modal="!uploading"
      :close-on-press-escape="!uploading"
      destroy-on-close
    >
      <p v-if="replacingItem" class="share-tip">新文件将替换「{{ replacingItem.name }}」的原件，现有分享将打开新文件。</p>
      <el-upload
        v-model:file-list="uploadFiles"
        drag
        :auto-upload="false"
        :limit="1"
        :disabled="uploading"
        accept=".ppt,.pptx,.pdf,.doc,.docx,.png,.jpg,.jpeg,.webp,.mp4,.webm"
        :on-change="handleUploadChange"
        :on-remove="handleUploadRemove"
      >
        <IconifyIconOnline
          icon="ri:upload-cloud-2-line"
          class="upload-cloud-icon"
        />
        <div class="el-upload__text">
          将课件拖到此处，或 <em>点击选择文件</em>
        </div>
        <template #tip>
          <div class="el-upload__tip">
            支持 PPT、PDF、Word、图片和视频，单个文件不超过 100 MB
          </div>
        </template>
      </el-upload>
      <el-form v-if="!replacingItem" label-position="top" class="upload-form" :disabled="uploading">
        <div class="form-grid">
          <el-form-item label="课件名称" required>
            <el-input
              v-model="uploadForm.name"
              maxlength="60"
              show-word-limit
              placeholder="请输入课件名称"
            />
          </el-form-item>
          <el-form-item label="所属课程" required>
            <el-select
              v-model="uploadForm.courseId"
              filterable
              placeholder="请选择课程"
              @change="uploadForm.folderId = ''"
            >
              <el-option
                v-for="course in courseOptions"
                :key="course.value"
                :label="course.label"
                :value="course.value"
              />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item v-if="ownFolders(uploadForm.courseId).length" label="保存位置">
          <el-select v-model="uploadForm.folderId">
            <el-option label="根目录" value="" />
            <el-option v-for="folder in ownFolders(uploadForm.courseId)" :key="folder.id" :label="uploadFolderLabel(folder)" :value="folder.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="课件说明">
          <el-input
            v-model="uploadForm.description"
            type="textarea"
            :rows="3"
            maxlength="160"
            show-word-limit
            placeholder="简要说明课件内容（选填）"
          />
        </el-form-item>
      </el-form>
      <el-progress
        v-if="uploading"
        :percentage="uploadProgress"
        :stroke-width="10"
      />
      <template #footer>
        <el-button data-action="neutral" :disabled="uploading" @click="uploadVisible = false"
          >取消</el-button
        >
        <el-button data-action="import" type="primary" :loading="uploading" @click="submitUpload"
          >{{ replacingItem ? '确认覆盖' : '确认上传' }}</el-button
        >
      </template>
    </el-dialog>

    <el-dialog v-model="shareVisible" title="分享" width="560px" @open="loadSharedUsers">
      <div v-if="sharingFolder" class="share-summary">
        <span class="file-icon file-icon--folder"><IconifyIconOnline icon="ri:folder-3-fill" /></span>
        <div><strong>{{ sharingFolder.folder_name }}</strong><small>{{ sharingFolder.course_name }}</small></div>
      </div>
      <div v-else-if="activeItem" class="share-summary">
        <span
          class="file-icon"
          :class="'file-icon--' + fileTypeMeta[activeItem.fileType].tone"
        >
          <IconifyIconOnline :icon="fileTypeMeta[activeItem.fileType].icon" />
        </span>
        <div>
          <strong>{{ activeItem.name }}</strong
          ><small
            >{{ activeItem.courseName }} · {{ activeItem.uploaderName }}</small
          >
        </div>
      </div>
      <el-form label-position="top" class="share-form">
        <el-form-item label="接收班级">
          <el-select
            v-model="shareForm.classIds"
            multiple
            collapse-tags
            :max-collapse-tags="2"
            :disabled="loadingShareUsers || sharing"
            placeholder="请选择班级"
            class="w-full"
          >
            <el-option
              v-for="item in shareClasses"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            >
              <div class="class-option">
                <span>{{ item.label }}</span
                ><small>{{ item.grade }}</small>
              </div>
            </el-option>
          </el-select>
        </el-form-item>
        <el-form-item label="接收人">
          <el-select
            v-model="shareForm.userIds"
            multiple
            filterable
            remote
            collapse-tags
            :max-collapse-tags="2"
            :multiple-limit="100"
            :remote-method="searchShareUsers"
            :loading="loadingShareUsers || searchingShareUsers"
            :disabled="loadingShareUsers || sharing"
            placeholder="请选择接收人，或输入姓名搜索"
            no-data-text="没有可选接收人"
            class="w-full"
          >
            <el-option v-for="item in shareUserOptions" :key="item.id" :value="item.id" :label="item.name">
              <div class="class-option">
                <span>{{ item.name }}</span><small v-if="item.department_name">{{ item.department_name }}</small>
              </div>
            </el-option>
          </el-select>
        </el-form-item>
      </el-form>
      <p v-if="sharingFolder" class="share-tip">
        选中的班级和人员可查看此文件夹及直接存放的课件。子文件夹可单独分享。课件移入时获得文件夹授权，移出时撤回这部分授权。
      </p>
      <p v-else class="share-tip">
        可同时分享给班级和指定人员。接收人可在有权限的课件入口中查看或下载。
        <template v-if="activeItem?.inherited_share">这份课件也随文件夹共享，可到文件夹单独修改该范围。</template>
      </p>
      <template #footer>
        <el-button v-if="sharingFolder || activeItem" :disabled="sharing" @click="openExternalShare(sharingFolder ?? activeItem!)">
          外部分享
        </el-button>
        <el-button data-action="neutral" @click="shareVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="sharing" :disabled="loadingShareUsers" @click="submitShare"
          >保存分享范围</el-button
        >
      </template>
    </el-dialog>

    <el-dialog v-model="mySharesVisible" title="我的分享" width="min(720px, 94vw)">
      <div v-if="mySharesError">
        <el-alert :title="mySharesError" type="error" :closable="false" />
        <el-button link type="primary" @click="loadMyShares(mySharesPage)">重试</el-button>
      </div>
      <template v-else>
        <el-table v-loading="mySharesLoading" :data="myShares" empty-text="暂无分享">
          <el-table-column prop="name" label="名称" min-width="150" show-overflow-tooltip />
          <el-table-column label="类型" width="82">
            <template #default="{ row }">{{ row.folder ? "文件夹" : "课件" }}</template>
          </el-table-column>
          <el-table-column label="分享方式" min-width="130">
            <template #default="{ row }">
              {{ [row.internal && "站内分享", row.link_token && "外部链接"].filter(Boolean).join("、") }}
            </template>
          </el-table-column>
          <el-table-column label="操作" min-width="230">
            <template #default="{ row }">
              <el-button v-if="row.internal" link type="danger" :disabled="mySharesRevoking || mySharesLoading" @click="revokeMyShare(row as CoursewareMyShare, 'internal')">取消站内分享</el-button>
              <el-button v-if="row.link_token" link type="primary" :disabled="mySharesRevoking || mySharesLoading" @click="copyExternalLink(coursewareExternalUrl(row.link_token))">复制链接</el-button>
              <el-button v-if="row.link_token" link type="danger" :disabled="mySharesRevoking || mySharesLoading" @click="revokeMyShare(row as CoursewareMyShare, 'external')">撤回外链</el-button>
            </template>
          </el-table-column>
        </el-table>
        <div class="erp-form-actions" v-if="mySharesTotal > mySharesPageSize">
          <ListPagination
            :current-page="mySharesPage"
            :page-size="mySharesPageSize"
            :total="mySharesTotal"
            :disabled="mySharesLoading || mySharesRevoking"
            layout="total, prev, pager, next"
            @update:current-page="loadMyShares"
          />
        </div>
      </template>
    </el-dialog>

    <el-dialog v-model="externalVisible" title="外部分享" width="min(560px, 92vw)" :close-on-click-modal="false">
      <div v-loading="externalBusy">
        <div v-if="externalLoadError">
          <el-alert :title="externalLoadError" type="error" :closable="false" />
          <el-button link type="primary" @click="loadExternalLink">重试</el-button>
        </div>
        <template v-else>
          <div class="share-summary"><strong>{{ externalItem?.name }}</strong></div>
          <el-form label-position="top" @submit.prevent="publishExternalLink">
            <el-form-item v-if="externalLink" label="分享链接">
              <el-input :model-value="externalUrl" readonly>
                <template #append><el-button @click="copyExternalLink(externalUrl)">复制链接</el-button></template>
              </el-input>
              <small>{{ externalLink.expires_at ? `有效至 ${formatDateTime(externalLink.expires_at)}` : "永久有效" }} · {{ externalLink.has_password ? "已设置密码" : "无需密码" }}</small>
            </el-form-item>
            <el-form-item :label="externalLink ? '重新生成时使用的密码（选填）' : '访问密码（选填）'">
              <el-input v-model="externalPassword" type="password" show-password autocomplete="new-password" placeholder="至少 6 个字符，留空则无需密码" />
            </el-form-item>
            <p class="share-tip">新链接永久有效，可随时撤回。访客打开链接即可查看和下载课件。重新生成会使旧链接失效。</p>
            <p v-if="externalItem?.folder" class="share-tip">
              {{ externalLink && !externalLink.is_recursive
                ? "当前链接仅分享直属课件。重新生成后可浏览子文件夹。"
                : "链接会保留子文件夹层级，后续新增或移入的课件也可访问。" }}
            </p>
            <div class="erp-form-actions">
              <el-button v-if="externalLink" @click="revokeExternalLink">撤回链接</el-button>
              <el-button type="primary" native-type="submit" :disabled="externalBusy">{{ externalLink ? "重新生成" : "生成链接" }}</el-button>
            </div>
          </el-form>
        </template>
      </div>
    </el-dialog>

    <el-drawer v-model="detailVisible" title="课件详情" size="460px">
      <template v-if="activeItem">
        <div
          class="detail-cover"
          :class="'detail-cover--' + fileTypeMeta[activeItem.fileType].tone"
        >
          <IconifyIconOnline :icon="fileTypeMeta[activeItem.fileType].icon" />
          <strong>{{ activeItem.name }}</strong>
          <span
            >{{ activeItem.extension }} ·
            {{ formatCoursewareSize(activeItem.size) }}</span
          >
        </div>
        <el-descriptions :column="1" border class="detail-descriptions">
          <el-descriptions-item label="所属课程">{{
            activeItem.courseName
          }}</el-descriptions-item>
          <el-descriptions-item label="上传人">{{
            activeItem.uploaderName
          }}</el-descriptions-item>
          <el-descriptions-item label="修改时间">{{ formatDateTime(activeItem.updated_at) }}</el-descriptions-item>
          <el-descriptions-item label="课件页数"
            >约 {{ activeItem.pageCount }} 页</el-descriptions-item
          >
          <el-descriptions-item label="分享范围">
            {{
              activeItem.sharedClassIds.length
                ? activeItem.sharedClassIds.map(classNameOf).join("、")
                : activeItem.shared_user_count || activeItem.inherited_share ? "" : "仅自己可见"
            }}
            <span v-if="activeItem.shared_user_count">
              {{ activeItem.sharedClassIds.length ? " · " : "" }}{{ activeItem.shared_user_count }} 位指定人员
            </span>
            <el-tag v-if="activeItem.inherited_share" type="info" effect="plain">随文件夹共享</el-tag>
          </el-descriptions-item>
        </el-descriptions>
        <div class="detail-section">
          <h4>课件说明</h4>
          <p>{{ activeItem.description }}</p>
        </div>
        <div class="drawer-actions">
          <!--          <el-button type="primary" @click="openPresentation(activeItem)"-->
          <!--            >打开授课</el-button-->
          <!--          >-->
          <el-button data-action="export" @click="downloadItem(activeItem)">下载文件</el-button>
        </div>
      </template>
    </el-drawer>
  </div>

  </ReListPresentation>
</template>

<style scoped lang="scss">
.folder-location {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  max-width: 100%;
  min-height: 32px;
  padding-inline-end: 8px;
  border-inline-end: 1px solid var(--el-border-color-light);
}

.folder-path,
.folder-path-segment {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
  line-height: 1.5;
}

.folder-path {
  flex-wrap: wrap;
  overflow-wrap: anywhere;
}

.folder-path-button {
  height: auto;
  padding: 0;
  white-space: normal;
}

.folder-path-separator {
  color: var(--el-text-color-secondary);
}

.folder-course-tag {
  flex-shrink: 0;
}

.root-drop-target {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-8);
}

.selection-toolbar,
.courseware-row-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.selection-toolbar {
  flex-wrap: wrap;
  padding: 4px 8px;
  color: var(--el-text-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 6px;
}

.selection-toolbar > span {
  margin-inline: 4px;
  font-weight: 600;
}

.selection-toolbar .el-button + .el-button {
  margin-left: 0;
}

.courseware-row-actions .row-icon-button {
  width: 28px;
  height: 28px;
  margin: 0;
  font-size: 17px;
  color: var(--el-text-color-regular);
  border-radius: 5px;
}

.row-icon-button:hover,
.row-icon-button:focus-visible {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-8);
}

.menu-icon {
  margin-inline-end: 6px;
  vertical-align: -0.1em;
}

.empty-cell {
  color: var(--el-text-color-placeholder);
}

.courseware-table :deep(.courseware-row-selected) {
  --el-table-tr-bg-color: var(--el-color-primary-light-9);
  --el-table-row-hover-bg-color: var(--el-color-primary-light-8);
}

.courseware-table :deep(.courseware-drop-target) {
  --el-table-tr-bg-color: var(--el-color-primary-light-8);
  --el-table-row-hover-bg-color: var(--el-color-primary-light-8);
}

.move-folder-tree {
  width: 100%;
  max-height: 260px;
  overflow: auto;
  padding: 6px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 6px;
}

.move-folder-node {
  display: flex;
  flex: 1;
  gap: 8px;
  align-items: center;
  padding: 0 6px;
}

.move-folder-node-selected {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}
.courseware-page {
  min-height: 100%;
  padding-bottom: 24px;
  color: #172033;
}

.courseware-hero {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 180px;
  padding: 30px 38px;
  overflow: hidden;
  color: #fff;
  background: linear-gradient(118deg, #0a4ca4 0%, #176fe0 52%, #328fea 100%);
  border-radius: 18px;
  box-shadow: 0 18px 48px rgb(18 91 185 / 20%);
}

.hero-copy {
  position: relative;
  z-index: 2;
  max-width: 740px;
}

.hero-badge {
  display: inline-flex;
  gap: 7px;
  align-items: center;
  padding: 6px 12px;
  margin-bottom: 13px;
  font-size: 13px;
  background: rgb(255 255 255 / 14%);
  border: 1px solid rgb(255 255 255 / 20%);
  border-radius: 999px;
}

.hero-copy h1 {
  margin: 0 0 10px;
  font-size: 32px;
  font-weight: 750;
  letter-spacing: 1px;
}

.hero-copy p {
  margin: 0;
  font-size: 15px;
  line-height: 1.7;
  color: rgb(255 255 255 / 78%);
}

.hero-orbit {
  position: absolute;
  border: 1px solid rgb(255 255 255 / 13%);
  border-radius: 50%;
}

.hero-orbit--one {
  top: -160px;
  right: 80px;
  width: 330px;
  height: 330px;
}

.hero-orbit--two {
  right: -75px;
  bottom: -190px;
  width: 360px;
  height: 360px;
}

.metrics-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin: 18px 0;
}

.metric-card {
  display: flex;
  gap: 15px;
  align-items: center;
  padding: 20px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 14px;
  box-shadow: 0 8px 28px rgb(30 65 110 / 5%);
}

.metric-card div {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.metric-card strong {
  font-size: 24px;
  line-height: 1.2;
  color: var(--el-text-color-primary);
}

.metric-card span {
  margin-top: 5px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.metric-icon {
  display: flex;
  flex: 0 0 48px;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  font-size: 23px;
  border-radius: 14px;
}

.metric-icon--blue {
  color: #1769df;
  background: #eaf2ff;
}

.metric-icon--green {
  color: #159466;
  background: #e8f8f1;
}

.metric-icon--purple {
  color: #7a55cd;
  background: #f1edff;
}

.metric-icon--orange {
  color: #d97920;
  background: #fff2e5;
}

.content-card {
  border-radius: 16px;
}

.content-card :deep(.el-card__body) {
  padding: 0;
}

.content-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 24px 26px 18px;
}

.content-head h2 {
  margin: 0 0 6px;
  font-size: 20px;
}

.content-head p {
  margin: 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.permission-badge {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 7px 12px;
  font-size: 13px;
  color: #1769df;
  background: #edf4ff;
  border-radius: 999px;
}

.filter-bar {
  display: flex;
  gap: 10px;
  padding: 0 26px 20px;
}

.keyword-input {
  width: min(360px, 32vw);
}

.filter-select {
  width: 150px;
}

.courseware-table {
  border-top: 1px solid var(--el-border-color-lighter);
}

.courseware-table :deep(.el-table__cell) {
  padding: 14px 0;
}

.file-cell {
  display: flex;
  gap: 12px;
  align-items: center;
  width: 100%;
  padding: 0;
  color: inherit;
  text-align: left;
  cursor: pointer;
  background: none;
  border: 0;
}

.file-cell:hover strong,
.file-cell:focus-visible strong {
  color: var(--el-color-primary);
}

.file-cell[draggable="true"] {
  cursor: grab;
}

.file-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.file-copy strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 650;
  color: var(--el-text-color-primary);
  white-space: nowrap;
}

.file-copy small {
  margin-top: 5px;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.file-icon {
  display: inline-flex;
  flex: 0 0 43px;
  align-items: center;
  justify-content: center;
  width: 43px;
  height: 43px;
  font-size: 23px;
  border-radius: 12px;
}

.file-icon--orange {
  color: #dc6f16;
  background: #fff0df;
}

.file-icon--folder {
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
}

.file-icon--red {
  color: #df4452;
  background: #ffebed;
}

.file-icon--blue {
  color: #1769df;
  background: #eaf2ff;
}

.file-icon--green {
  color: #118a61;
  background: #e7f7f0;
}

.file-icon--purple {
  color: #7550c6;
  background: #f0ebff;
}

.teacher-cell {
  display: flex;
  gap: 8px;
  align-items: center;
}

.teacher-cell :deep(.el-avatar) {
  flex: none;
  color: #1769df;
  background: #eaf2ff;
}

.class-tags {
  display: flex;
  gap: 5px;
  overflow: hidden;
}

.private-state {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.table-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 20px;
  padding: 15px 26px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  border-top: 1px solid var(--el-border-color-lighter);
}

.list-item-count {
  white-space: nowrap;
}

.upload-cloud-icon {
  margin-bottom: 9px;
  font-size: 54px;
  color: #1769df;
}

.upload-form {
  margin-top: 22px;
}

.form-grid {
  display: grid;
  grid-template-columns: 1fr 0.72fr;
  gap: 14px;
}

.share-summary {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 0 0 18px;
}

.share-summary > div {
  display: flex;
  flex-direction: column;
}

.share-summary small {
  margin-top: 5px;
  color: var(--el-text-color-secondary);
}

.share-form {
  margin-top: 20px;
}

.share-tip {
  margin: -2px 0 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}

.class-option {
  display: flex;
  justify-content: space-between;
  width: 100%;
}

.class-option small {
  color: var(--el-text-color-secondary);
}

.detail-cover {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 190px;
  padding: 26px;
  text-align: center;
  border-radius: 16px;
}

.detail-cover > svg {
  margin-bottom: 15px;
  font-size: 54px;
}

.detail-cover strong {
  font-size: 19px;
}

.detail-cover span {
  margin-top: 8px;
  opacity: 0.72;
}

.detail-cover--orange {
  color: #bc5c11;
  background: linear-gradient(145deg, #fff4e9, #ffe8cf);
}

.detail-cover--red {
  color: #c83947;
  background: linear-gradient(145deg, #fff0f1, #ffdde1);
}

.detail-cover--blue {
  color: #145cbf;
  background: linear-gradient(145deg, #eff6ff, #dceaff);
}

.detail-cover--green {
  color: #117451;
  background: linear-gradient(145deg, #edfaf4, #d9f2e7);
}

.detail-cover--purple {
  color: #6542ae;
  background: linear-gradient(145deg, #f5f1ff, #e8dfff);
}

.detail-descriptions {
  margin-top: 20px;
}

.detail-section {
  margin-top: 22px;
}

.detail-section h4 {
  margin: 0 0 9px;
}

.detail-section p {
  margin: 0;
  line-height: 1.75;
  color: var(--el-text-color-regular);
}

.drawer-actions {
  display: flex;
  margin-top: 26px;
}

@media (width <= 1100px) {
  .metrics-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .filter-bar {
    flex-wrap: wrap;
  }

  .keyword-input {
    width: 100%;
  }
}

@media (width <= 720px) {
  .courseware-hero {
    flex-direction: column;
    gap: 20px;
    align-items: flex-start;
    padding: 25px;
  }

  .metrics-grid {
    grid-template-columns: 1fr;
  }

  .filter-select {
    flex: 1;
  }

}
</style>
