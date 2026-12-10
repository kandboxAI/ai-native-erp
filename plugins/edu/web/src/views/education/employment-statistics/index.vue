<script setup lang="ts">
import { useRoute, useRouter } from "vue-router";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http/index";
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import type { UploadFile, UploadFiles, UploadUserFile } from "element-plus";
import {
  CircleCheck,
  CloseBold,
  Download,
  EditPen,
  Phone,
  Plus,
  RefreshRight,
  Search,
  UploadFilled,
  View
} from "@element-plus/icons-vue";
import { useUserStoreHook } from "@/store/modules/user";
import { isEmployedDestination } from "./types";
import StatisticsCharts from "@plugins/edu/web/src/views/education/employment-statistics/StatisticsCharts.vue";
import {
  cohortToNumber,
  createEmploymentExport,
  createEmploymentFollowup,
  getEmploymentOptions,
  getFollowupDestination,
  isOk,
  listEmploymentFollowups,
  listEmploymentStudents,
  downloadEmploymentEvidence,
  patchEmploymentFollowup,
  reviewEmploymentStudent,
  saveEmploymentStudent,
  uploadEmploymentEvidence
} from "@plugins/edu/web/src/api/eduEmployment";
import type { EmploymentOptions } from "@plugins/edu/web/src/api/eduEmployment";
import type {
  DestinationType,
  EmploymentState,
  EmploymentStudent,
  FollowUpRecord,
  FollowUpStatus,
  MaterialStatus
} from "@plugins/edu/web/src/views/education/employment-statistics/types";

defineOptions({ name: "EduEmploymentStatistics" });

const userStore = useUserStoreHook();
/** 教务科/管理员：拥有审核、回访与跨班级查看的管理职责 */
const canReview = computed(() => userStore.permissions.includes("education:employment:review"));
const isManager = computed(() => userStore.permissions.includes("education:employment:manage"));
const canRectify = computed(() =>
  userStore.permissions.includes("education:employment:rectify")
);
const currentName = computed(
  () => userStore.nickname || userStore.username || "当前用户"
);

const state = reactive<EmploymentState>({
  students: [],
  followUps: [],
  exports: []
});
const loading = ref(false);
/** 教学主数据选项（届别/专业/班级），由 /options 提供，不再从已登记记录反推 */
const options = ref<EmploymentOptions | null>(null);

/**
 * 数据范围（#1）：是否可见全校毕业生名单。
 * 优先采用后端按角色数据范围推导的结果（教务科=organization、管理员=all、校领导=organization），
 * 前端角色判断只作为选项未加载时的兜底。
 */
const seesAllScope = computed(() => options.value?.scopeAll ?? isManager.value);
/** 班主任所带班级（后端按 edu_class_head_teacher 真实任职推导）；全校范围时为空 */
const assignedClasses = computed(() =>
  seesAllScope.value
    ? []
    : (options.value?.scopeClasses || []).map(item => item.name)
);
const scopeLabel = computed(() => {
  if (seesAllScope.value) return "全校数据";
  return assignedClasses.value.length
    ? `所带班级：${assignedClasses.value.join("、")}`
    : "暂无班主任任职班级";
});

const employmentRoute = useRoute();
const employmentRouter = useRouter();
const activeTab = computed(() => String(employmentRoute.meta.menuView || "overview"));
const isRegistration = computed(() => activeTab.value === "students");
const menuContext = { ...employmentRoute.query };
const query = reactive({
  cohort: String(menuContext.cohort || ""),
  major: String(menuContext.major || ""),
  className: String(menuContext.class_name || ""),
  keyword: String(menuContext.keyword || ""),
  materialStatus: "" as MaterialStatus | ""
});
const groupDimension = ref<"major" | "className">("major");
const studentPage = ref(1);
const studentPageSize = ref(20);

async function loadOptions() {
  try {
    const res = await getEmploymentOptions();
    if (isOk(res)) {
      options.value = res.data;
      ensureDefaultCohort();
    }
  } catch (error) {
    message(getHttpErrorMessage(error, "读取就业选项失败"), { type: "error" });
  }
}

/** 届别默认不限定；保留有效的显式跳转条件，无效值清空。 */
function ensureDefaultCohort() {
  if (query.cohort && !cohortOptions.value.includes(query.cohort)) query.cohort = "";
}

async function reloadData() {
  loading.value = true;
  try {
    const [studentsRes, followupsRes] = await Promise.all([
      listEmploymentStudents({ page: 1, page_size: 500 }),
      activeTab.value === "followups" ? listEmploymentFollowups() : null
    ]);
    state.students = studentsRes.data?.list || [];
    state.followUps = followupsRes?.data || [];
  } catch {
    ElMessage.error("就业升学数据加载失败，请稍后重试");
  } finally {
    loading.value = false;
  }
}

watch(activeTab, () => { studentPage.value = 1; void reloadData(); });

const rateRuleText =
  "就业率 = 已就业人数 / 毕业生总数（含灵活就业、自主创业），升学率 = 升学人数 / 毕业生总数";

const destinationMeta: Record<
  DestinationType,
  { label: string; type: "success" | "primary" | "warning" | "danger" | "info" }
> = {
  employed: { label: "已就业", type: "success" },
  further_study: { label: "已升学", type: "primary" },
  flexible: { label: "灵活就业", type: "warning" },
  entrepreneurship: { label: "自主创业", type: "warning" },
  unemployed: { label: "待就业", type: "danger" },
  not_seeking: { label: "暂不就业", type: "info" }
};

const materialMeta: Record<
  MaterialStatus,
  { label: string; type: "success" | "warning" | "danger" | "info" }
> = {
  none: { label: "未提交", type: "info" },
  submitted: { label: "待审核", type: "warning" },
  approved: { label: "已通过", type: "success" },
  rejected: { label: "已驳回", type: "danger" }
};

/** 名单里的学生可能还没登记去向（destinationType 为空），统一兜底标签 */
const UNREGISTERED_META = {
  label: "未登记",
  type: "info" as const
};
function destinationMetaOf(type: DestinationType | "") {
  return type ? destinationMeta[type] : UNREGISTERED_META;
}

const followUpMeta: Record<
  FollowUpStatus,
  { label: string; type: "primary" | "warning" | "success" | "danger" }
> = {
  pending_visit: { label: "待回访", type: "primary" },
  rectifying: { label: "待整改", type: "danger" },
  corrected: { label: "已整改", type: "warning" },
  verified: { label: "已复核", type: "success" }
};

const followUpTypeLabels = {
  superior_check: "上级检查",
  phone_follow_up: "电话回访",
  onsite_follow_up: "实地回访"
} as const;

const allowedClassNames = computed(() =>
  seesAllScope.value ? null : new Set(assignedClasses.value)
);
const cohortNumber = computed(() => cohortToNumber(query.cohort));

/** 数据范围内（不含届别筛选）的班级，用于推导届别/专业/班级三个下拉 */
const scopedClassOptions = computed(() =>
  (options.value?.classes || []).filter(
    item => !allowedClassNames.value || allowedClassNames.value.has(item.name)
  )
);
/** 三个筛选下拉全部来自教学主数据（/options），与系统内的班级/专业/届别联动 */
const cohortOptions = computed(() => {
  const cohorts = seesAllScope.value
    ? options.value?.cohorts || []
    : scopedClassOptions.value.map(item => item.cohort);
  return [
    ...new Set(
      cohorts
        .filter(item => item !== null && item !== undefined)
        .map(item => `${item}届`)
    )
  ];
});
const visibleClassOptions = computed(() =>
  scopedClassOptions.value.filter(
    item => !cohortNumber.value || item.cohort === cohortNumber.value
  )
);
function classMajorNames(item: { major: string; majors?: string[] }) {
  if (item.majors?.length) return item.majors.filter(Boolean);
  return item.major ? item.major.split("、").filter(Boolean) : [];
}
const majorOptions = computed(() => [
  ...new Set(visibleClassOptions.value.flatMap(item => classMajorNames(item)))
]);
const classOptions = computed(() =>
  visibleClassOptions.value
    .filter(
      item => !query.major || classMajorNames(item).includes(query.major)
    )
    .map(item => item.name)
);
/** 当前所选班级对应的班级 id（导出时下发给后端，保证导出范围与屏幕筛选一致） */
const selectedClassId = computed(() =>
  query.className
    ? visibleClassOptions.value.find(item => item.name === query.className)?.id
    : undefined
);

/** 全校范围直接使用后端名单；班主任再由前端按所带班级过滤一次（双保险） */
const scopedStudents = computed(() =>
  seesAllScope.value
    ? state.students
    : state.students.filter(item =>
        assignedClasses.value.includes(item.className)
      )
);

const filteredStudents = computed(() => {
  const keyword = query.keyword.trim().toLowerCase();
  return scopedStudents.value.filter(item => {
    const matchKeyword =
      !keyword ||
      [
        item.studentNo,
        item.studentName,
        item.companySchool,
        item.positionMajor,
        item.industry
      ].some(value => String(value).toLowerCase().includes(keyword));
    return (
      (!query.cohort || item.cohort === query.cohort) &&
      (!query.major || item.major === query.major) &&
      (!query.className || item.className === query.className) &&
      (!query.materialStatus || activeTab.value !== "students" || item.materialStatus === query.materialStatus) &&
      matchKeyword
    );
  });
});

watch(
  () => [query.cohort, query.major, query.className, query.keyword, query.materialStatus],
  () => {
    studentPage.value = 1;
  }
);
watch(
  () => query.major,
  () => {
    if (query.className && !classOptions.value.includes(query.className)) {
      query.className = "";
    }
  }
);

const pagedStudents = computed(() => {
  const start = (studentPage.value - 1) * studentPageSize.value;
  return filteredStudents.value.slice(start, start + studentPageSize.value);
});

function average(values: number[]) {
  return values.length
    ? Math.round(values.reduce((sum, value) => sum + value, 0) / values.length)
    : 0;
}

function median(values: number[]) {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2
    ? sorted[middle]
    : Math.round((sorted[middle - 1] + sorted[middle]) / 2);
}

const summary = computed(() => {
  const rows = filteredStudents.value;
  const employed = rows.filter(item =>
    isEmployedDestination(item.destinationType)
  ).length;
  const further = rows.filter(
    item => item.destinationType === "further_study"
  ).length;
  const registered = rows.filter(item => item.registered).length;
  const salaries = rows
    .map(item => item.monthlySalary)
    .filter((value): value is number => Number(value) > 0);
  return {
    total: rows.length,
    registered,
    unregistered: rows.length - registered,
    employed,
    employmentRate: rows.length ? (employed / rows.length) * 100 : 0,
    further,
    furtherRate: rows.length ? (further / rows.length) * 100 : 0,
    averageSalary: average(salaries),
    medianSalary: median(salaries),
    pendingMaterials: rows.filter(item => item.materialStatus === "submitted")
      .length,
    // 材料通过率只看已登记去向的学生（未登记的没有材料可审）
    materialRate: registered
      ? (rows.filter(item => item.materialStatus === "approved").length /
          registered) *
        100
      : 0
  };
});

const groupRows = computed(() => {
  const groups = new Map<string, EmploymentStudent[]>();
  filteredStudents.value.forEach(item => {
    const key = item[groupDimension.value];
    groups.set(key, [...(groups.get(key) || []), item]);
  });
  return Array.from(groups, ([name, rows]) => {
    const employed = rows.filter(item =>
      isEmployedDestination(item.destinationType)
    ).length;
    const further = rows.filter(
      item => item.destinationType === "further_study"
    ).length;
    const registered = rows.filter(item => item.registered).length;
    const salaries = rows
      .map(item => item.monthlySalary)
      .filter((value): value is number => Number(value) > 0);
    return {
      name,
      total: rows.length,
      registered,
      employed,
      employmentRate: rows.length ? (employed / rows.length) * 100 : 0,
      further,
      furtherRate: rows.length ? (further / rows.length) * 100 : 0,
      averageSalary: average(salaries),
      materialRate: registered
        ? (rows.filter(item => item.materialStatus === "approved").length /
            registered) *
          100
        : 0
    };
  });
});

/** 已登记去向的学生（材料审核只针对这些人） */
const registeredStudents = computed(() =>
  filteredStudents.value.filter(item => item.registered)
);
/** 回访记录按**学生 id** 关联（不是就业记录 id），否则列表恒为空 */
const visibleStudentIds = computed(
  () =>
    new Set(filteredStudents.value.map(item => item.studentId).filter(Boolean))
);
const filteredFollowUps = computed(() =>
  state.followUps.filter(item => visibleStudentIds.value.has(item.studentId))
);
const pendingAuditCount = computed(
  () =>
    filteredStudents.value.filter(item => item.materialStatus === "submitted")
      .length
);

function resetFilters() {
  query.cohort = "";
  query.major = "";
  query.className = "";
  query.keyword = "";
  query.materialStatus = "";
}

function formatRate(value: number) {
  return `${value.toFixed(1)}%`;
}

function formatMoney(value: number | null | undefined) {
  return value ? `¥${value.toLocaleString()}` : "—";
}

function nowText() {
  return new Date()
    .toLocaleString("zh-CN", { hour12: false })
    .replaceAll("/", "-");
}

function today() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

const studentDialogVisible = ref(false);
const destinationFollowup = ref<FollowUpRecord>();
function followupSections(row?: FollowUpRecord) {
  const rectification = Boolean(row?.rectification?.trim());
  return {
    result: Boolean(row?.result?.trim() || row?.issue?.trim()),
    rectification,
    review: Boolean(row?.returnReason?.trim() || (rectification && (row?.verifiedAt || row?.verifiedBy)))
  };
}
const destinationFollowupSections = computed(() => followupSections(destinationFollowup.value));

const isFollowupReview = ref(false);
const destinationLoading = ref(false);
const studentReadOnly = ref(false);
const editingStudent = reactive<EmploymentStudent>({} as EmploymentStudent);
const uploadFiles = ref<UploadUserFile[]>([]);
const evidencePreview = reactive({ visible: false, url: "", name: "", kind: "" });
let evidenceRequest = 0;
function releaseEvidencePreview() {
  evidenceRequest++;
  if (evidencePreview.url) URL.revokeObjectURL(evidencePreview.url);
  evidencePreview.url = "";
}
onBeforeUnmount(releaseEvidencePreview);
async function previewEvidence(source: unknown, file: { id: string; name: string }) {
  const row = source as EmploymentStudent;
  releaseEvidencePreview();
  const request = evidenceRequest;
  try {
    const blob = await downloadEmploymentEvidence(row.id, file.id);
    if (request !== evidenceRequest) return;
    showEvidenceBlob(blob, file.name);
  } catch (error) {
    message(getHttpErrorMessage(error, "读取佐证材料失败"), { type: "error" });
  }
}
function showEvidenceBlob(blob: Blob, name: string) {
  const extension = name.split(".").pop()?.toLowerCase();
  const mime = extension === "pdf" ? "application/pdf" : extension === "png" ? "image/png" : ["jpg", "jpeg"].includes(extension || "") ? "image/jpeg" : "";
  evidencePreview.kind = mime === "application/pdf" ? "pdf" : mime.startsWith("image/") ? "image" : "";
  evidencePreview.url = URL.createObjectURL(new Blob([blob], { type: mime || "application/octet-stream" }));
  evidencePreview.name = name;
  evidencePreview.visible = true;
}
function previewUploadedEvidence(file: UploadFile) {
  if (file.raw) {
    releaseEvidencePreview();
    showEvidenceBlob(file.raw, file.name);
  } else if (editingStudent) {
    const id = (file.response as { evidenceId?: string } | undefined)?.evidenceId;
    if (id) void previewEvidence(editingStudent, { id, name: file.name });
  }
}
function downloadPreview() {
  const link = document.createElement("a");
  link.href = evidencePreview.url;
  link.download = evidencePreview.name;
  link.click();
}


function openStudent(source: unknown, readOnly = false) {
  destinationFollowup.value = undefined;
  isFollowupReview.value = false;
  studentReadOnly.value = readOnly;
  const row = source as EmploymentStudent;
  Object.assign(editingStudent, JSON.parse(JSON.stringify(row)));
  uploadFiles.value = row.materials.map((file, index) => ({
    name: file.name,
    response: { evidenceId: file.id },
    uid: Date.now() + index,
    status: "success",
    size: 0
  }));
  studentDialogVisible.value = true;
}

/**
 * 登记入口（#3）：未登记的学生一律显示"登记去向"；
 * 教务科/管理员同样可以直接登记（便于演示与代录），班主任登记自己所带班级的学生。
 */
const canRegister = computed(() => Boolean(options.value?.canRegister));

function studentActionLabel(row: EmploymentStudent) {
  return row.registered ? "编辑去向" : "登记去向";
}

function handleEvidenceChange(file: UploadFile, files: UploadFiles) {
  if (!file.raw) return;
  const suffix = file.name.split(".").pop()?.toLowerCase();
  if (!["pdf", "jpg", "jpeg", "png"].includes(suffix || "")) {
    uploadFiles.value = files.filter(item => item.uid !== file.uid);
    ElMessage.warning("佐证材料仅支持 PDF、JPG、PNG 文件");
    return;
  }
  if (file.raw.size > 10 * 1024 * 1024) {
    uploadFiles.value = files.filter(item => item.uid !== file.uid);
    ElMessage.warning("单个文件不能超过 10 MB");
  }
}

async function openFollowupDestination(source: unknown, review = false) {
  if (destinationLoading.value) return;
  const followup = source as FollowUpRecord;
  destinationLoading.value = true;
  try {
    const res = await getFollowupDestination(followup.id);
    if (!isOk(res) || !res.data?.id) {
      ElMessage.error(res?.message || "读取去向登记失败");
      return;
    }
    openStudent(res.data, canReview.value || !canRegister.value);
    destinationFollowup.value = followup;
    isFollowupReview.value = review;
  } catch (error) {
    message(getHttpErrorMessage(error, "读取去向登记失败"), { type: "error" });
  } finally {
    destinationLoading.value = false;
  }
}

async function saveStudent() {
  if (studentReadOnly.value || !canRegister.value) return;
  if (!editingStudent.destinationType) {
    ElMessage.warning("请选择毕业去向");
    return;
  }
  if (
    !["unemployed", "not_seeking"].includes(editingStudent.destinationType) &&
    !editingStudent.companySchool.trim()
  ) {
    ElMessage.warning("请填写就业单位或升学院校");
    return;
  }
  if (!uploadFiles.value.length) {
    ElMessage.warning("请上传至少一份佐证材料");
    return;
  }
  if (!editingStudent.studentId) {
    ElMessage.warning("缺少学生标识，无法提交");
    return;
  }
  if (editingStudent.destinationType === "further_study") {
    editingStudent.monthlySalary = null;
    editingStudent.industry = "教育";
    editingStudent.organizationType = "高等院校";
  }
  if (["unemployed", "not_seeking"].includes(editingStudent.destinationType)) {
    editingStudent.companySchool = "";
    editingStudent.positionMajor = "";
    editingStudent.industry = "";
    editingStudent.region = "";
    editingStudent.organizationType = "";
    editingStudent.monthlySalary = null;
    editingStudent.confirmedAt = "";
  }
  try {
    const saved = await saveEmploymentStudent({
      student_id: editingStudent.studentId,
      cohort: cohortToNumber(editingStudent.cohort),
      phone: editingStudent.phone || undefined,
      destination_type_code: editingStudent.destinationType,
      employer_or_school: editingStudent.companySchool || undefined,
      position_major: editingStudent.positionMajor || undefined,
      industry: editingStudent.industry || undefined,
      region: editingStudent.region || undefined,
      organization_type: editingStudent.organizationType || undefined,
      monthly_salary: editingStudent.monthlySalary ?? null
    });
    if (!isOk(saved) || !saved.data?.id) {
      ElMessage.error(saved?.message || "提交失败，请稍后重试");
      return;
    }
    const newFiles = uploadFiles.value
      .map(file => file.raw)
      .filter((file): file is UploadFile["raw"] & File => !!file);
    if (newFiles.length) {
      const uploaded = await uploadEmploymentEvidence(saved.data.id, newFiles);
      if (!isOk(uploaded)) {
        ElMessage.error(uploaded?.message || "去向已保存，但新材料上传失败，请重试上传");
        return;
      }
    }
    studentDialogVisible.value = false;
    await reloadData();
    ElMessage.success("填报信息与佐证材料已提交审核");
  } catch {
    ElMessage.error("提交失败，请稍后重试");
  }
}

const reviewDialogVisible = ref(false);
const reviewMode = ref<"approve" | "reject">("approve");
const reviewingStudent = ref<EmploymentStudent>();
const reviewNote = ref("");

function openReview(source: unknown, mode: "approve" | "reject") {
  if (!canReview.value) return;
  const row = source as EmploymentStudent;
  reviewingStudent.value = row;
  reviewMode.value = mode;
  reviewNote.value = "";
  reviewDialogVisible.value = true;
}

async function submitReview() {
  if (!canReview.value) return;
  const row = reviewingStudent.value;
  if (!row) return;
  if (reviewMode.value === "reject" && !reviewNote.value.trim()) {
    ElMessage.warning("请填写驳回原因");
    return;
  }
  try {
    const res = await reviewEmploymentStudent(row.id, {
      material_status_code:
        reviewMode.value === "approve" ? "approved" : "rejected",
      review_note: reviewNote.value.trim() || "材料完整，信息与佐证一致"
    });
    if (!isOk(res)) {
      ElMessage.error(res?.message || "审核失败，请稍后重试");
      return;
    }
    reviewDialogVisible.value = false;
    if (studentDialogVisible.value && editingStudent.id === res.data?.id) {
      Object.assign(editingStudent, res.data);
    }
    await reloadData();
    ElMessage.success(
      reviewMode.value === "approve" ? "材料审核已通过" : "材料已驳回修改"
    );
  } catch {
    ElMessage.error("审核失败，请稍后重试");
  }
}

const followUpDialogVisible = ref(false);
const followUpForm = reactive({
  studentId: "",
  type: "phone_follow_up" as FollowUpRecord["type"],
  method: "电话",
  contact: "学生本人",
  plannedAt: today(),
  owner: ""
});

function openFollowUp(source?: unknown) {
  const row = source as EmploymentStudent | undefined;
  followUpForm.studentId = row?.id || registeredStudents.value[0]?.id || "";
  followUpForm.type = "phone_follow_up";
  followUpForm.method = "电话";
  followUpForm.contact = "学生本人";
  followUpForm.plannedAt = today();
  followUpForm.owner = currentName.value;
  followUpDialogVisible.value = true;
}

async function createFollowUp() {
  const student = state.students.find(
    item => item.id === followUpForm.studentId
  );
  if (!student || !followUpForm.plannedAt || !followUpForm.contact.trim()) {
    ElMessage.warning("请完整填写检查或回访信息");
    return;
  }
  if (!student.studentId) {
    ElMessage.warning("缺少学生标识，无法建立回访任务");
    return;
  }
  try {
    const res = await createEmploymentFollowup({
      student_id: student.studentId,
      cohort: cohortToNumber(student.cohort),
      followup_type_code: followUpForm.type,
      method: followUpForm.method,
      contact: followUpForm.contact,
      planned_at: followUpForm.plannedAt,
      status_code: "pending_visit",
      owner: followUpForm.owner
    });
    if (!isOk(res)) {
      ElMessage.error(res?.message || "建立回访任务失败，请稍后重试");
      return;
    }
    followUpDialogVisible.value = false;
    if (activeTab.value !== "followups" && employmentRouter.hasRoute("EduEmploymentFollowups")) {
      await employmentRouter.push({ name: "EduEmploymentFollowups", query: { cohort: query.cohort, major: query.major, class_name: query.className } });
      ElMessage.success("检查回访任务已建立");
      return;
    }
    await reloadData();
    ElMessage.success("检查回访任务已建立");
  } catch {
    ElMessage.error("建立回访任务失败，请稍后重试");
  }
}

const resultDialogVisible = ref(false);
const activeFollowUp = ref<FollowUpRecord>();
const resultForm = reactive({ result: "", issue: "", deadline: "" });
const resultDestination = ref<EmploymentStudent>();
const resultDestinationLoading = ref(false);
const resultDestinationError = ref("");
let resultDestinationRequest = 0;
function cancelResultDestination() {
  resultDestinationRequest++;
  resultDestinationLoading.value = false;
}
onBeforeUnmount(cancelResultDestination);
async function loadResultDestination(followupId: string) {
  const request = ++resultDestinationRequest;
  resultDestinationLoading.value = true;
  resultDestinationError.value = "";
  resultDestination.value = undefined;
  try {
    const res = await getFollowupDestination(followupId);
    if (request !== resultDestinationRequest || !resultDialogVisible.value || activeFollowUp.value?.id !== followupId) return;
    if (isOk(res) && res.data?.id) resultDestination.value = res.data;
    else resultDestinationError.value = res?.message || "读取去向信息失败，请重试";
  } catch (error) {
    if (request === resultDestinationRequest) resultDestinationError.value = getHttpErrorMessage(error, "读取去向信息失败，请重试");
  } finally {
    if (request === resultDestinationRequest) resultDestinationLoading.value = false;
  }
}


function openResult(source: unknown) {
  const row = source as FollowUpRecord;
  activeFollowUp.value = row;
  resultForm.result = row.result;
  resultForm.issue = row.issue;
  resultForm.deadline = row.deadline;
  resultDialogVisible.value = true;
  void loadResultDestination(row.id);
}

async function saveResult() {
  const row = activeFollowUp.value;
  if (!row || !resultForm.result.trim()) {
    ElMessage.warning("请填写检查或回访结果");
    return;
  }
  if (resultForm.issue.trim() && !resultForm.deadline) {
    ElMessage.warning("存在问题时请设置整改期限");
    return;
  }
  const issue = resultForm.issue.trim();
  try {
    const res = await patchEmploymentFollowup(row.id, {
      result: resultForm.result.trim(),
      issue,
      deadline: resultForm.deadline || undefined,
      completed_at: today(),
      status_code: issue ? "rectifying" : "verified",
      owner: currentName.value
    });
    if (!isOk(res)) {
      ElMessage.error(res?.message || "结果登记失败，请稍后重试");
      return;
    }
    resultDialogVisible.value = false;
    await reloadData();
    ElMessage.success(issue ? "结果已登记，已转入整改" : "回访完成并归档");
  } catch {
    ElMessage.error("结果登记失败，请稍后重试");
  }
}

const rectificationDialogVisible = ref(false);
const rectificationText = ref("");

function openRectification(source: unknown) {
  const row = source as FollowUpRecord;
  activeFollowUp.value = row;
  rectificationText.value = row.rectification;
  rectificationDialogVisible.value = true;
}

async function submitRectification() {
  const row = activeFollowUp.value;
  if (!row || !rectificationText.value.trim()) {
    ElMessage.warning("请填写整改情况");
    return;
  }
  try {
    const res = await patchEmploymentFollowup(row.id, {
      rectification: rectificationText.value.trim(),
      status_code: "corrected"
    });
    if (!isOk(res)) {
      ElMessage.error(res?.message || "整改提交失败，请稍后重试");
      return;
    }
    rectificationDialogVisible.value = false;
    await reloadData();
    ElMessage.success("整改结果已提交，等待复核");
  } catch {
    ElMessage.error("整改提交失败，请稍后重试");
  }
}

const returnFollowupSaving = ref(false);
async function returnFollowUp(source: unknown) {
  const row = source as FollowUpRecord;
  if (!canReview.value || row.status !== "corrected" || returnFollowupSaving.value) return;
  returnFollowupSaving.value = true;
  try {
    const { value } = await ElMessageBox.prompt("请说明需要继续整改的内容，教师将按此原因修改并重新提交。", "打回整改", {
      inputType: "textarea",
      inputPlaceholder: "请填写打回原因（最多500字）",
      confirmButtonText: "打回整改",
      cancelButtonText: "取消",
      type: "warning",
      inputValidator: value => !value?.trim() ? "请填写打回整改原因" : value.trim().length > 500 ? "打回原因不能超过500字" : true
    });
    const res = await patchEmploymentFollowup(row.id, { status_code: "rectifying", return_reason: value.trim() });
    if (!isOk(res)) {
      ElMessage.error(res?.message || "打回整改失败，请稍后重试");
      return;
    }
    studentDialogVisible.value = false;
    await reloadData();
    ElMessage.success("已打回整改，等待教师修改后重新提交");
  } catch (error) {
    if (error !== "cancel" && error !== "close") message(getHttpErrorMessage(error, "打回整改失败，请稍后重试"), { type: "error" });
  } finally {
    returnFollowupSaving.value = false;
  }
}

function verifyFollowUp(source: unknown) {
  const row = source as FollowUpRecord;
  ElMessageBox.confirm("确认问题已完成整改并通过复核？", "整改复核", {
    confirmButtonClass: "app-button-success",
    type: "success"
  })
    .then(async () => {
      const res = await patchEmploymentFollowup(row.id, {
        status_code: "verified"
      });
      if (!isOk(res)) {
        ElMessage.error(res?.message || "复核失败，请稍后重试");
        return;
      }
      await reloadData();
      if (destinationFollowup.value?.id === row.id) studentDialogVisible.value = false;
      ElMessage.success("整改已复核归档");
    })
    .catch(() => undefined);
}

function followUpWaitingText(source: unknown) {
  const row = source as FollowUpRecord;
  if (row.status === "verified") return "已归档";
  if (row.status === "pending_visit") return "待教务回访";
  if (row.status === "rectifying") return "待教师整改";
  return "待教务复核";
}

async function exportStudents() {
  const scope = [
    query.cohort || "全部届别",
    query.major || "全部专业",
    query.className || "全部班级"
  ].join(" / ");
  try {
    const blob = await createEmploymentExport({
      scope,
      cohort: cohortToNumber(query.cohort),
      major: query.major || undefined,
      class_id: selectedClassId.value,
      material_status: isRegistration.value ? query.materialStatus || undefined : undefined
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `就业升学统计_${today()}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    ElMessage.success(
      `已导出 ${filteredStudents.value.length} 条学生明细（CSV，含导出记录）`
    );
  } catch {
    ElMessage.error("导出失败，请稍后重试");
  }
}

onMounted(async () => {
  await loadOptions();
  await reloadData();
});
function searchList() {
  studentPage.value = 1;
  return reloadData();
}

function resetList() {
  resetFilters();
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <main class="employment-page list-page list-presentation-container">
    <div class="employment-content">
      <ReListHeading v-if="activeTab === 'overview'" title="统计看板" />
      <ReListHeading v-if="activeTab === 'students'" data-list-key="index-1">
        <template #title>去向登记</template>
        <template #default>
          <header>
            <div>
              <span>共 {{ filteredStudents.length }} 人</span>
            </div>
          </header>
          <section>
            <div>
              <div>
                <el-tag effect="plain" type="primary">{{ scopeLabel }}</el-tag>
              </div>
              <p>
                {{ query.cohort || "全部届别" }} · 数据更新时间
                {{ nowText() }}
                <span>统计口径：{{ rateRuleText }}</span>
              </p>
            </div>
          </section>
        </template>
      </ReListHeading>
      <ReListHeading v-if="activeTab === 'followups'" data-list-key="index-3">
        <template #title>检查与回访</template>
        <template #default>
          <header>
            <div>
              <span>共 {{ filteredFollowUps.length }} 项</span>
            </div>
          </header>
          <section>
            <div>
              <div>
                <el-tag effect="plain" type="primary">{{ scopeLabel }}</el-tag>
              </div>
              <p>
                {{ query.cohort || "全部届别" }} · 数据更新时间
                {{ nowText() }}
                <span>统计口径：{{ rateRuleText }}</span>
              </p>
            </div>
          </section>
        </template>
      </ReListHeading>

      <section
        v-if="activeTab === 'overview'"
        class="metric-grid list-page-summary"
      >
        <article class="metric-item tone-blue">
          <span>毕业生人数</span>
          <strong>{{ summary.total }}</strong>
          <small>
            已登记 {{ summary.registered }} 人 · 未登记
            {{ summary.unregistered }} 人
          </small>
        </article>
        <article class="metric-item tone-green">
          <span>就业率</span>
          <strong>{{ formatRate(summary.employmentRate) }}</strong>
          <small>{{ summary.employed }} 人已就业</small>
        </article>
        <article class="metric-item tone-violet">
          <span>升学率</span>
          <strong>{{ formatRate(summary.furtherRate) }}</strong>
          <small>{{ summary.further }} 人已升学</small>
        </article>
        <article class="metric-item tone-orange">
          <span>平均月薪</span>
          <strong>{{ formatMoney(summary.averageSalary) }}</strong>
          <small>中位数 {{ formatMoney(summary.medianSalary) }}</small>
        </article>
        <article class="metric-item tone-red">
          <span>待审核材料</span>
          <strong>{{ summary.pendingMaterials }}</strong>
          <small>审核通过率 {{ formatRate(summary.materialRate) }}</small>
        </article>
      </section>
      <section class="list-query-panel">
        <section class="filter-band list-filters">
          <el-form class="" :inline="true" :model="query">
            <el-form-item label="毕业届别">
              <el-select v-model="query.cohort" class="field-compact" clearable>
                <el-option
                  v-for="item in cohortOptions"
                  :key="item"
                  :label="item"
                  :value="item"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="专业">
              <el-select v-model="query.major" class="field-normal" clearable>
                <el-option
                  v-for="item in majorOptions"
                  :key="item"
                  :label="item"
                  :value="item"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="班级">
              <el-select v-model="query.className" class="field-normal" clearable>
                <el-option
                  v-for="item in classOptions"
                  :key="item"
                  :label="item"
                  :value="item"
                />
              </el-select>
            </el-form-item>
            <el-form-item v-if="isRegistration" label="审核状态">
              <el-select v-model="query.materialStatus" class="field-normal" clearable placeholder="全部状态">
                <el-option v-for="(item, code) in materialMeta" :key="code" :label="item.label" :value="code" />
              </el-select>
            </el-form-item>
            <el-form-item label="关键词">
              <el-input
                v-model="query.keyword"
                class="field-search"
                clearable
                :prefix-icon="Search"
                placeholder="请输入姓名、学号、单位"
              />
            </el-form-item>
          <el-form-item><div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchList"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetList">重置</el-button>
          </div></el-form-item>
</el-form>
        </section>
      </section>

        <section v-if="activeTab === 'overview'">

          <StatisticsCharts :records="filteredStudents" />

          <section class="table-panel summary-panel list-section">
            <ReListTable
              list-key="index-0"
              list-local
              :list-refresh="reloadData"
              :data="groupRows"
              stripe
            >
              <el-table-column
                prop="name"
                :label="groupDimension === 'major' ? '专业' : '班级'"
                min-width="160"
              />
              <el-table-column
                prop="total"
                label="毕业生"
                width="90"
                align="center"
              />
              <el-table-column
                prop="employed"
                label="已就业"
                width="90"
                align="center"
              />
              <el-table-column
                prop="employmentRate"
                label="就业率"
                width="110"
                align="center"
              >
                <template #default="{ row }">{{
                  formatRate(row.employmentRate)
                }}</template>
              </el-table-column>
              <el-table-column
                prop="further"
                label="已升学"
                width="90"
                align="center"
              />
              <el-table-column
                prop="furtherRate"
                label="升学率"
                width="110"
                align="center"
              >
                <template #default="{ row }">{{
                  formatRate(row.furtherRate)
                }}</template>
              </el-table-column>
              <el-table-column
                prop="averageSalary"
                label="平均月薪"
                width="120"
                align="right"
              >
                <template #default="{ row }">{{
                  formatMoney(row.averageSalary)
                }}</template>
              </el-table-column>
              <el-table-column label="材料通过率" min-width="180">
                <template #default="{ row }">
                  <el-progress
                    :percentage="Number(row.materialRate.toFixed(1))"
                    :stroke-width="8"
                  />
                </template>
              </el-table-column>

              <template #list-title>维度汇总</template>
              <template #list-description
                ><header>
                  <div><span>当前筛选范围内实时计算</span></div>
                </header>
                <section>
                  <div>
                    <div>
                      <el-tag effect="plain" type="primary">{{
                        scopeLabel
                      }}</el-tag>
                    </div>
                    <p>
                      {{ query.cohort || "全部届别" }} · 数据更新时间
                      {{ nowText() }}
                      <span>统计口径：{{ rateRuleText }}</span>
                    </p>
                  </div>
                </section></template
              >

              <template #list-actions
                ><div class="heading-actions">
                  <el-button data-action="neutral" :icon="RefreshRight" @click="resetFilters"
                    >重置筛选</el-button
                  >
                  <el-button data-action="primary" v-if="isManager" @click="reloadData"
                    >刷新数据</el-button
                  >
                  <el-button
                    data-list-action="export"
                    type="primary"
                    :icon="Download"
                    @click="exportStudents"
                  >
                    导出就业升学统计
                  </el-button>
                </div>
                <el-segmented
                  v-model="groupDimension"
                  :options="[
                    { label: '按专业', value: 'major' },
                    { label: '按班级', value: 'className' },
                  ]"
              /></template>
            </ReListTable>
          </section>
        </section>

        <section v-if="activeTab === 'students'">
          <section class="table-panel list-section">
            <ReListTable
              :list-heading="false"
              list-key="index-1"
              :list-local-data="filteredStudents"
              :list-page="studentPage"
              :list-page-size="studentPageSize"
              @sort-change="studentPage = 1"
              :list-refresh="reloadData"
              v-loading="loading"
              :data="pagedStudents"
              stripe
              height="560"
            >
              <el-table-column
                prop="studentNo"
                label="学号"
                width="120"
                fixed="left"
              />
              <el-table-column
                prop="studentName"
                label="姓名"
                width="90"
                fixed="left"
              />
              <el-table-column
                prop="major"
                label="专业"
                min-width="130"
                show-overflow-tooltip
              />
              <el-table-column
                prop="className"
                label="班级"
                min-width="145"
                show-overflow-tooltip
              />
              <el-table-column
                prop="destinationType"
                label="毕业去向"
                width="105"
                align="center"
              >
                <template #default="{ row }">
                  <el-tag
                    :type="destinationMetaOf(row.destinationType).type"
                    effect="light"
                  >
                    {{ destinationMetaOf(row.destinationType).label }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column
                prop="companySchool"
                label="单位/院校"
                min-width="190"
                show-overflow-tooltip
              >
                <template #default="{ row }">{{
                  row.companySchool || "—"
                }}</template>
              </el-table-column>
              <el-table-column
                prop="positionMajor"
                label="岗位/专业"
                min-width="150"
                show-overflow-tooltip
              >
                <template #default="{ row }">{{
                  row.positionMajor || "—"
                }}</template>
              </el-table-column>
              <el-table-column prop="region" label="地区" width="100">
                <template #default="{ row }">{{ row.region || "—" }}</template>
              </el-table-column>
              <el-table-column
                prop="monthlySalary"
                label="月薪"
                width="105"
                align="right"
              >
                <template #default="{ row }">{{
                  formatMoney(row.monthlySalary)
                }}</template>
              </el-table-column>
              <el-table-column
                prop="materialStatus"
                label="审核状态"
                width="105"
                align="center"
              >
                <template #default="{ row }">
                  <el-tag
                    :type="materialMeta[row.materialStatus].type"
                    effect="plain"
                  >
                    {{ materialMeta[row.materialStatus].label }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="佐证材料" min-width="200">
                <template #default="{ row }">
                  <div v-if="row.materials.length" class="file-list">
                    <el-link v-for="file in row.materials" :key="file.id" type="primary" @click="previewEvidence(row, file)">{{ file.name }}</el-link>
                  </div>
                  <span v-else class="muted">未上传</span>
                </template>
              </el-table-column>
              <el-table-column prop="submittedAt" label="提交时间" width="165">
                <template #default="{ row }">{{ row.submittedAt || "—" }}</template>
              </el-table-column>
              <el-table-column prop="reviewNote" label="审核意见" min-width="180" show-overflow-tooltip>
                <template #default="{ row }">{{ row.reviewNote || "—" }}</template>
              </el-table-column>
              <el-table-column label="操作" :width="canReview ? 330 : 190" fixed="right">
                <template #default="{ row }">
                  <el-button
                    data-action="edit"
                    link
                    type="primary"
                    :icon="EditPen"
                    v-if="canRegister"
                    @click="openStudent(row)"
                  >
                    {{ studentActionLabel(row as EmploymentStudent) }}
                  </el-button>
                  <el-button v-if="!canRegister && row.registered" data-action="view" link type="primary" :icon="View" @click="openStudent(row, true)">查看</el-button>
                  <template v-if="canReview && row.materialStatus === 'submitted'">
                    <el-button data-action="success" link type="success" :icon="CircleCheck" @click="openReview(row, 'approve')">通过</el-button>
                    <el-button data-action="warning" link type="danger" :icon="CloseBold" @click="openReview(row, 'reject')">驳回</el-button>
                  </template>
                  <el-button
                    data-action="primary"
                    v-if="isManager && row.registered"
                    link
                    type="primary"
                    :icon="Phone"
                    @click="openFollowUp(row)"
                  >
                    发起回访
                  </el-button>
                </template>
              </el-table-column>

              <template #list-actions
                ><div class="heading-actions">
                  <el-button v-if="canReview" type="primary" plain @click="query.materialStatus = 'submitted'; studentPage = 1">待审核</el-button>
                  <el-button v-if="!isRegistration" data-action="neutral" :icon="RefreshRight" @click="resetFilters"
                    >重置筛选</el-button
                  >
                  <el-button data-action="primary" v-if="isManager && !isRegistration" @click="reloadData"
                    >刷新数据</el-button
                  >
                  <el-button
                    data-list-action="export"
                    type="primary"
                    :icon="Download"
                    @click="exportStudents"
                  >
                    {{ isRegistration ? "导出数据" : "导出就业升学统计" }}
                  </el-button>
                </div>
              </template>

              <template #list-pagination
                ><footer class="pagination-row">
                  <ReListPagination
                    v-model:current-page="studentPage"
                    v-model:page-size="studentPageSize"
                    :total="filteredStudents.length"
                  /></footer
              ></template>
            </ReListTable>
          </section>
        </section>

        <section v-if="activeTab === 'followups'">
          <el-alert
            title="流程：教务登记回访结果；发现问题后，由学生当前班级的班主任账号提交整改；提交后教务复核归档。教师仅可处理所带班级，整改权限需由管理员分配。"
            type="info"
            :closable="false"
            show-icon
          />
          <section class="table-panel list-section">
            <ReListTable
              :list-heading="false"
              list-key="index-3"
              list-local
              :list-refresh="reloadData"
              :data="filteredFollowUps"
              stripe
              height="600"
            >
              <el-table-column
                prop="studentName"
                label="学生"
                width="90"
                fixed="left"
              />
              <el-table-column prop="className" label="班级" min-width="145" />
              <el-table-column prop="type" label="类型" width="105">
                <template #default="{ row }">{{
                  followUpTypeLabels[row.type]
                }}</template>
              </el-table-column>
              <el-table-column prop="method" label="方式" width="100" />
              <el-table-column prop="contact" label="联系对象" min-width="145" />
              <el-table-column prop="plannedAt" label="计划日期" width="110" />
              <el-table-column
                prop="result"
                label="检查/回访结果"
                min-width="220"
              >
                <template #default="{ row }">{{ row.result || "—" }}</template>
              </el-table-column>
              <el-table-column prop="issue" label="发现问题" min-width="190">
                <template #default="{ row }">{{ row.issue || "—" }}</template>
              </el-table-column>
              <el-table-column prop="returnReason" label="打回原因" min-width="180" show-overflow-tooltip>
                <template #default="{ row }">{{ row.returnReason || "—" }}</template>
              </el-table-column>
              <el-table-column prop="deadline" label="整改期限" width="110">
                <template #default="{ row }">{{ row.deadline || "—" }}</template>
              </el-table-column>
              <el-table-column
                prop="status"
                label="状态"
                width="100"
                align="center"
              >
                <template #default="{ row }">
                  <el-tag :type="followUpMeta[row.status].type">{{
                    followUpMeta[row.status].label
                  }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="245" fixed="right">
                <template #default="{ row }">
                  <el-button v-if="canRegister || canReview" link type="primary" :loading="destinationLoading" @click="openFollowupDestination(row)">{{ canReview ? '查看' : '编辑去向' }}</el-button>
                  <el-button
                    data-action="primary"
                    v-if="isManager && row.status === 'pending_visit'"
                    link
                    type="primary"
                    :icon="EditPen"
                    @click="openResult(row)"
                    >登记结果</el-button
                  >
                  <el-button
                    data-action="primary"
                    v-else-if="
                      canRectify && row.status === 'rectifying'
                    "
                    link
                    type="primary"
                    :icon="UploadFilled"
                    @click="openRectification(row)"
                    >提交整改</el-button
                  >
                  <el-button
                    data-action="view"
                    v-else-if="canReview && row.status === 'corrected'"
                    link
                    type="success"
                    :icon="CircleCheck"
                    @click="openFollowupDestination(row, true)"
                    >复核</el-button
                  >
                  <span v-else class="muted">{{
                    followUpWaitingText(row as FollowUpRecord)
                  }}</span>
                </template>
              </el-table-column>

              <template #list-actions
                ><div class="heading-actions">
                  <el-button
                    data-list-action="export"
                    type="primary"
                    :icon="Download"
                    @click="exportStudents"
                  >
                    导出数据
                  </el-button>
                </div>
</template
              >
            </ReListTable>
          </section>
        </section>

    </div>

    <el-dialog v-model="evidencePreview.visible" :title="evidencePreview.name" width="80%" append-to-body destroy-on-close @closed="releaseEvidencePreview">
      <iframe v-if="evidencePreview.kind === 'pdf'" :src="evidencePreview.url" title="佐证材料预览" style="width: 100%; height: 65vh; border: 0" />
      <img v-else-if="evidencePreview.kind === 'image'" :src="evidencePreview.url" :alt="evidencePreview.name" style="display: block; max-width: 100%; max-height: 65vh; margin: auto" />
      <p v-else>该文件暂不支持在线预览，请下载查看。</p>
      <template #footer>
        <el-button @click="evidencePreview.visible = false">关闭</el-button>
        <el-button type="primary" :icon="Download" @click="downloadPreview">下载材料</el-button>
      </template>
    </el-dialog>
    <el-dialog
      v-model="studentDialogVisible"
      :title="isFollowupReview ? '回访复核' : studentReadOnly ? '查看去向登记' : '登记学生就业/升学信息'"
      width="760px"
      destroy-on-close
    >
      <el-form
        :model="editingStudent"
        :disabled="studentReadOnly"
        label-width="118px"
        class="dialog-form"
      >
        <div class="form-grid">
          <el-form-item label="学生">
            <el-input
              :model-value="`${editingStudent.studentName}（${editingStudent.studentNo}）`"
              disabled
            />
          </el-form-item>
          <el-form-item label="专业班级">
            <el-input
              :model-value="`${editingStudent.major} / ${editingStudent.className}`"
              disabled
            />
          </el-form-item>
          <el-form-item label="毕业去向" required>
            <el-select v-model="editingStudent.destinationType" class="w-full">
              <el-option
                v-for="(meta, key) in destinationMeta"
                :key="key"
                :label="meta.label"
                :value="key"
              />
            </el-select>
          </el-form-item>
          <el-form-item
            :label="
              editingStudent.destinationType === 'further_study'
                ? '升学院校'
                : '就业单位'
            "
            required
          >
            <el-input v-model="editingStudent.companySchool" />
          </el-form-item>
          <el-form-item
            :label="
              editingStudent.destinationType === 'further_study'
                ? '升学专业'
                : '就业岗位'
            "
          >
            <el-input v-model="editingStudent.positionMajor" />
          </el-form-item>
          <el-form-item label="落实日期">
            <el-date-picker
              v-model="editingStudent.confirmedAt"
              value-format="YYYY-MM-DD"
              class="w-full!"
            />
          </el-form-item>
          <el-form-item label="就业行业">
            <el-input
              v-model="editingStudent.industry"
              :disabled="editingStudent.destinationType === 'further_study'"
            />
          </el-form-item>
          <el-form-item label="就业地区">
            <el-input v-model="editingStudent.region" />
          </el-form-item>
          <el-form-item label="单位性质">
            <el-select
              v-model="editingStudent.organizationType"
              clearable
              class="w-full"
            >
              <el-option
                v-for="item in [
                  '国有企业',
                  '民营企业',
                  '事业单位',
                  '高等院校',
                  '个体经营',
                  '自主创业',
                ]"
                :key="item"
                :label="item"
                :value="item"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="月薪（元）">
            <el-input-number
              v-model="editingStudent.monthlySalary"
              :disabled="editingStudent.destinationType === 'further_study'"
              :min="0"
              :max="50000"
              :step="100"
              class="w-full!"
              controls-position="right"
            />
          </el-form-item>
        </div>
        <el-form-item v-if="!studentReadOnly" label="佐证材料" required>
          <el-upload
            v-model:file-list="uploadFiles"
            action="#"
            multiple
            :auto-upload="false"
            :on-change="handleEvidenceChange"
            :on-preview="previewUploadedEvidence"
          >
            <el-button data-action="neutral" v-if="!studentReadOnly" :icon="UploadFilled"
              >选择文件</el-button
            >
            <template #tip
              ><span class="upload-tip"
                >PDF、JPG、PNG，单个文件不超过 10 MB</span
              ></template
            >
          </el-upload>
        </el-form-item>
        <el-form-item v-if="editingStudent.reviewNote" label="审核意见">
          <el-alert
            :title="editingStudent.reviewNote"
            :type="
              editingStudent.materialStatus === 'rejected' ? 'error' : 'success'
            "
            :closable="false"
            show-icon
          />
        </el-form-item>
      </el-form>
      <el-descriptions v-if="studentReadOnly" :column="1" border class="mb-4">
        <el-descriptions-item label="佐证材料">
          <div class="file-list">
            <el-link v-for="file in editingStudent.materials" :key="file.id" type="primary" @click="previewEvidence(editingStudent, file)">{{ file.name }}</el-link>
            <span v-if="!editingStudent.materials?.length">暂无材料</span>
          </div>
        </el-descriptions-item>
      </el-descriptions>
      <div v-if="studentReadOnly && destinationFollowup" class="rectification-context">
        <section v-if="destinationFollowupSections.result">
          <el-divider content-position="left">回访结果</el-divider>
          <el-descriptions :column="1" border class="mb-4">
            <el-descriptions-item label="回访方式">{{ destinationFollowup.method || '—' }}</el-descriptions-item>
            <el-descriptions-item v-if="destinationFollowup.completedAt" label="回访日期">{{ destinationFollowup.completedAt }}</el-descriptions-item>
            <el-descriptions-item label="回访结果">{{ destinationFollowup.result || '—' }}</el-descriptions-item>
            <el-descriptions-item v-if="destinationFollowup.issue" label="发现问题">{{ destinationFollowup.issue }}</el-descriptions-item>
            <el-descriptions-item v-if="destinationFollowup.deadline" label="整改期限">{{ destinationFollowup.deadline }}</el-descriptions-item>
          </el-descriptions>
        </section>
        <section v-if="destinationFollowupSections.rectification">
          <el-divider content-position="left">整改情况</el-divider>
          <el-descriptions :column="1" border class="mb-4">
            <el-descriptions-item label="整改说明">{{ destinationFollowup.rectification }}</el-descriptions-item>
            <el-descriptions-item label="当前状态">{{ followUpMeta[destinationFollowup.status].label }}</el-descriptions-item>
          </el-descriptions>
        </section>
        <section v-if="destinationFollowupSections.review">
          <el-divider content-position="left">复核信息</el-divider>
          <el-descriptions :column="1" border class="mb-4">
            <el-descriptions-item label="复核状态">{{ destinationFollowup.status === 'verified' ? '复核通过' : destinationFollowup.status === 'corrected' ? '待复核' : '已打回整改' }}</el-descriptions-item>
            <el-descriptions-item v-if="destinationFollowup.returnReason" label="最近打回原因">{{ destinationFollowup.returnReason }}</el-descriptions-item>
            <el-descriptions-item v-if="destinationFollowup.verifiedAt" label="复核时间">{{ destinationFollowup.verifiedAt }}</el-descriptions-item>
            <el-descriptions-item v-if="destinationFollowup.verifiedBy" label="复核人">{{ destinationFollowup.verifiedBy }}</el-descriptions-item>
          </el-descriptions>
        </section>
      </div>
      <template #footer>
        <el-button data-action="neutral" @click="studentDialogVisible = false">关闭</el-button>
        <template v-if="studentReadOnly && canReview && editingStudent.materialStatus === 'submitted'">
          <el-button type="success" @click="openReview(editingStudent, 'approve')">去向审核通过</el-button>
          <el-button type="danger" @click="openReview(editingStudent, 'reject')">驳回去向</el-button>
        </template>
        <el-button v-if="isFollowupReview && destinationFollowup?.status === 'corrected' && canReview" type="warning" :loading="returnFollowupSaving" @click="returnFollowUp(destinationFollowup)">打回整改</el-button>
        <el-button v-if="isFollowupReview && destinationFollowup?.status === 'corrected' && canReview" type="success" :disabled="returnFollowupSaving" @click="verifyFollowUp(destinationFollowup)">回访复核通过</el-button>

        <el-button
          data-action="primary"
          v-if="!studentReadOnly && canRegister"
          type="primary"
          @click="saveStudent"
          >提交审核</el-button
        >
      </template>
    </el-dialog>

    <el-dialog
      v-model="reviewDialogVisible"
      :title="reviewMode === 'approve' ? '审核通过' : '驳回材料'"
      width="520px"
    >
      <el-descriptions v-if="reviewingStudent" :column="1" border class="mb-4">
        <el-descriptions-item label="学生">{{
          reviewingStudent.studentName
        }}</el-descriptions-item>
        <el-descriptions-item label="毕业去向">{{
          destinationMetaOf(reviewingStudent.destinationType).label
        }}</el-descriptions-item>
        <el-descriptions-item label="单位/院校">{{
          reviewingStudent.companySchool || "—"
        }}</el-descriptions-item>
        <el-descriptions-item label="佐证材料">
          <div class="file-list">
            <el-link v-for="file in reviewingStudent.materials" :key="file.id" type="primary" @click="previewEvidence(reviewingStudent, file)">{{ file.name }}</el-link>
            <span v-if="!reviewingStudent.materials.length">暂无材料</span>
          </div>
        </el-descriptions-item>
      </el-descriptions>
      <el-form label-width="84px">
        <el-form-item
          :label="reviewMode === 'approve' ? '审核意见' : '驳回原因'"
          :required="reviewMode === 'reject'"
        >
          <el-input
            v-model="reviewNote"
            type="textarea"
            :rows="4"
            :placeholder="
              reviewMode === 'approve' ? '可填写审核备注' : '请说明需修改的内容'
            "
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="reviewDialogVisible = false">取消</el-button>
        <el-button
          :data-action="reviewMode === 'approve' ? 'success' : 'warning'"
          v-if="canReview"
          :type="reviewMode === 'approve' ? 'success' : 'danger'"
          @click="submitReview"
          >确认{{ reviewMode === "approve" ? "通过" : "驳回" }}</el-button
        >
      </template>
    </el-dialog>

    <el-dialog
      v-model="followUpDialogVisible"
      title="新建检查/回访任务"
      width="560px"
    >
      <el-form :model="followUpForm" label-width="100px">
        <el-form-item label="学生" required>
          <el-select v-model="followUpForm.studentId" filterable class="w-full">
            <el-option
              v-for="item in registeredStudents"
              :key="item.id"
              :label="`${item.studentName} · ${item.className}`"
              :value="item.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="任务类型" required>
          <el-select v-model="followUpForm.type" class="w-full">
            <el-option
              v-for="(label, key) in followUpTypeLabels"
              :key="key"
              :label="label"
              :value="key"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="回访方式" required
          ><el-input v-model="followUpForm.method"
        /></el-form-item>
        <el-form-item label="联系对象" required
          ><el-input v-model="followUpForm.contact"
        /></el-form-item>
        <el-form-item label="计划日期" required
          ><el-date-picker
            v-model="followUpForm.plannedAt"
            value-format="YYYY-MM-DD"
            class="w-full!"
        /></el-form-item>
        <el-form-item label="负责人"
          ><el-input v-model="followUpForm.owner"
        /></el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="followUpDialogVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" @click="createFollowUp">创建任务</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="resultDialogVisible"
      title="登记检查/回访结果"
      width="800px"
      @close="cancelResultDestination"
    >
      <section v-loading="resultDestinationLoading" class="result-destination rectification-context">
        <el-divider content-position="left">去向登记信息</el-divider>
        <el-alert v-if="resultDestinationError" :title="resultDestinationError" type="error" :closable="false" show-icon class="mb-4">
          <el-button v-if="activeFollowUp" link type="primary" @click="loadResultDestination(activeFollowUp.id)">重新读取去向</el-button>
        </el-alert>
        <el-descriptions v-if="resultDestination" :column="2" border class="mb-4">
          <el-descriptions-item label="学生">{{ resultDestination.studentName }}（{{ resultDestination.studentNo }}）</el-descriptions-item>
          <el-descriptions-item label="专业班级">{{ resultDestination.major }} / {{ resultDestination.className }}</el-descriptions-item>
          <el-descriptions-item label="毕业去向">{{ destinationMetaOf(resultDestination.destinationType).label }}</el-descriptions-item>
          <el-descriptions-item label="联系手机号">{{ resultDestination.phone || '—' }}</el-descriptions-item>
          <el-descriptions-item :label="resultDestination.destinationType === 'further_study' ? '升学院校' : '就业单位'">{{ resultDestination.companySchool || '—' }}</el-descriptions-item>
          <el-descriptions-item :label="resultDestination.destinationType === 'further_study' ? '升学专业' : '就业岗位'">{{ resultDestination.positionMajor || '—' }}</el-descriptions-item>
          <el-descriptions-item label="地区">{{ resultDestination.region || '—' }}</el-descriptions-item>
          <el-descriptions-item label="行业">{{ resultDestination.industry || '—' }}</el-descriptions-item>
          <el-descriptions-item label="单位性质">{{ resultDestination.organizationType || '—' }}</el-descriptions-item>
          <el-descriptions-item label="月薪（元）">{{ formatMoney(resultDestination.monthlySalary) }}</el-descriptions-item>
          <el-descriptions-item label="落实时间">{{ resultDestination.confirmedAt || '—' }}</el-descriptions-item>
          <el-descriptions-item label="审核状态">{{ materialMeta[resultDestination.materialStatus].label }}</el-descriptions-item>
          <el-descriptions-item label="佐证材料" :span="2">
            <div class="file-list">
              <el-link v-for="file in resultDestination.materials" :key="file.id" type="primary" @click="previewEvidence(resultDestination, file)">{{ file.name }}</el-link>
              <span v-if="!resultDestination.materials.length">暂无材料</span>
            </div>
          </el-descriptions-item>
        </el-descriptions>
      </section>
      <el-divider content-position="left">登记回访结果</el-divider>
      <el-form :model="resultForm" label-width="100px">
        <el-form-item label="结果记录" required
          ><el-input v-model="resultForm.result" type="textarea" :rows="3"
        /></el-form-item>
        <el-form-item label="发现问题"
          ><el-input
            v-model="resultForm.issue"
            type="textarea"
            :rows="3"
            placeholder="无问题可留空，任务将直接归档"
        /></el-form-item>
        <el-form-item v-if="resultForm.issue" label="整改期限" required
          ><el-date-picker
            v-model="resultForm.deadline"
            value-format="YYYY-MM-DD"
            class="w-full!"
        /></el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="resultDialogVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :disabled="resultDestinationLoading" @click="saveResult">保存结果</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="rectificationDialogVisible"
      title="提交整改结果"
      width="680px"
    >
      <el-descriptions v-if="activeFollowUp" :column="1" border class="mb-4 rectification-context">
        <el-descriptions-item label="学生">{{ activeFollowUp.studentName }}（{{ activeFollowUp.studentNo }}）</el-descriptions-item>
        <el-descriptions-item label="班级">{{ activeFollowUp.className || '—' }}</el-descriptions-item>
        <el-descriptions-item label="检查/回访类型">{{ followUpTypeLabels[activeFollowUp.type] || '—' }}</el-descriptions-item>
        <el-descriptions-item label="回访方式">{{ activeFollowUp.method || '—' }}</el-descriptions-item>
        <el-descriptions-item label="回访结果">{{ activeFollowUp.result || '尚未填写' }}</el-descriptions-item>
        <el-descriptions-item label="发现问题">{{ activeFollowUp.issue || '未记录问题' }}</el-descriptions-item>
        <el-descriptions-item label="整改期限">{{ activeFollowUp.deadline || '未设置' }}</el-descriptions-item>
      </el-descriptions>
      <el-alert v-if="activeFollowUp?.returnReason" :title="`打回原因：${activeFollowUp.returnReason}`" type="warning" :closable="false" show-icon class="mb-4" />
      <el-form label-width="100px">
        <el-form-item label="整改情况" required
          ><el-input
            v-model="rectificationText"
            type="textarea"
            :rows="5"
            placeholder="填写已采取的措施与补充材料情况"
        /></el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="rectificationDialogVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" @click="submitRectification"
          >提交复核</el-button
        >
      </template>
    </el-dialog>
  </main>

  </ReListPresentation>
</template>

<style scoped lang="scss">
.employment-page {
  min-width: 980px;
  color: var(--el-text-color-primary);
}

.page-heading,
.section-header,
.heading-line,
.heading-actions {
  display: flex;
  align-items: center;
}

.page-heading {
  gap: 24px;
  justify-content: space-between;
  padding: 4px 2px 16px;

  h1 {
    margin: 0;
    font-size: 22px;
    font-weight: 650;
    letter-spacing: 0;
  }

  p {
    margin: 6px 0 0;
    font-size: 13px;
    color: var(--el-text-color-secondary);
  }
}

.rate-rule {
  display: block;
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-placeholder);
}

.heading-line,
.heading-actions {
  gap: 10px;
}

.filter-band {
  padding: 14px 16px 0;
  margin-bottom: 12px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 6px;
}

.field-compact {
  width: 126px;
}

.field-normal {
  width: 176px;
}

.field-search {
  width: 220px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(150px, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.metric-item {
  position: relative;
  min-width: 0;
  padding: 15px 16px 14px 19px;
  overflow: hidden;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 6px;

  &::before {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0;
    width: 4px;
    content: "";
    background: var(--tone);
  }

  span,
  small {
    display: block;
    color: var(--el-text-color-secondary);
  }

  span {
    font-size: 13px;
  }

  strong {
    display: block;
    margin: 8px 0 5px;
    font-size: 25px;
    line-height: 1;
    color: var(--el-text-color-primary);
  }

  small {
    font-size: 12px;
  }
}

.tone-blue {
  --tone: #2f7dd1;
}

.tone-green {
  --tone: #25a36f;
}

.tone-violet {
  --tone: #7467c7;
}

.tone-orange {
  --tone: #e5962d;
}

.tone-red {
  --tone: #d65b64;
}

.table-panel {
  overflow: hidden;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 6px;
}

.summary-panel {
  margin-top: 12px;
}

.section-header {
  justify-content: space-between;
  min-height: 58px;
  padding: 0 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);

  div:first-child {
    display: flex;
    gap: 10px;
    align-items: baseline;
  }

  b {
    font-size: 15px;
  }

  span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}

.pagination-row {
  display: flex;
  justify-content: flex-end;
  padding: 14px 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.file-list {
  display: flex;
  flex-direction: column;
  gap: 3px;

  span {
    display: flex;
    gap: 4px;
    align-items: center;
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--el-color-primary);
    white-space: nowrap;
  }
}

.muted,
.upload-tip {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.result-destination {
  min-height: 90px;
}

.rectification-context {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.dialog-form {
  padding-right: 8px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 12px;
}

@media (width <= 1280px) {
  .metric-grid {
    grid-template-columns: repeat(3, minmax(150px, 1fr));
  }
}
</style>
