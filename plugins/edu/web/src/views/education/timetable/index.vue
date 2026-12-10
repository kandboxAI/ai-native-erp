<script setup lang="ts">
import PublicationConsole from "./PublicationConsole.vue";
import ResourcePlanDialog from "../../training-room/components/ResourcePlanDialog.vue";
import SolveSolutionDialog from "./SolveSolutionDialog.vue";
import type { SolveProblem } from "./solveSolutions";
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { onBeforeRouteLeave, useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http/index";
import { hasPerms } from "@/utils/auth";
import {
  copyTimetablePlan,
  deleteTimetableEntry,
  deleteTimetablePlan,
  downloadTimetableImportTemplate,
  exportTimetable,
  getEduOptions,
  getTimetablePlans,
  getTimetableWorkspace,
  importTimetable,
  publishTimetablePlan,
  saveTimetableEntry,
  saveTimetablePlan,
  validateTimetablePlan,
  type TimetableIssue,
  type TimetablePlan,
  type TimetableWorkspace,
} from "@plugins/edu/web/src/api/education";
import {
  applyScheduleSolve,
  getScheduleCapacity,
  previewScheduleSolve,
  type SolveApplyResult,
  type SolveResult,
} from "@plugins/edu/web/src/api/educationScheduling";

defineOptions({ name: "EduTimetable" });
const resourcePlanVisible = ref(false);
const resourceEntryId = ref("");
function openResourcePlan() {
  const stored = workspace.value?.entries.find(row => row.id === entryForm.id);
  if (!stored || stored.room_id !== entryForm.room_id || stored.start_slot_id !== entryForm.start_slot_id
      || stored.weekday !== entryForm.weekday || stored.consecutive_periods !== entryForm.consecutive_periods
      || stored.offering_id !== entryForm.offering_id) {
    ElMessage.warning("请先保存课程的场地与时间，再配置资源预占"); return;
  }
  resourceEntryId.value = entryForm.id;
  resourcePlanVisible.value = true;
}

type ViewType = "class" | "teacher" | "room";

const loading = ref(false);
const plans = ref<TimetablePlan[]>([]);
const selectedPlanId = ref("");
const route = useRoute();
const router = useRouter();
const workspace = ref<TimetableWorkspace>();
const resourceRoomName = computed(() => {
  const entry = workspace.value?.entries.find(row => row.id === resourceEntryId.value);
  return workspace.value?.rooms.find(room => room.value === entry?.room_id)?.label || "";
});
const termOptions = ref<{ label: string; value: string }[]>([]);
const currentView = ref<ViewType>("class");
const resourceId = ref("");
const planDialogVisible = ref(false);
const entryDialogVisible = ref(false);
const entryRoomType = ref("");
const roomTypeOptions = [
  { label: "普通教室", value: "classroom" },
  { label: "机房", value: "computer_lab" },
  { label: "实训室", value: "training_room" },
  { label: "操场", value: "playground" },
  { label: "礼堂", value: "hall" },
];
const entryRoomOptions = computed(() =>
  (workspace.value?.rooms || []).filter(
    (room) => !entryRoomType.value || room.room_type_code === entryRoomType.value,
  ),
);

function onEntryRoomTypeChange() {
  if (!entryRoomOptions.value.some(room => room.value === entryForm.room_id))
    entryForm.room_id = "";
}
const validationVisible = ref(false);
const validationResult = ref<{
  valid: boolean;
  summary: { offerings: number; entries: number; hard: number; soft: number };
  issues: TimetableIssue[];
}>();
const importInput = ref<HTMLInputElement>();
const importing = ref(false);

const planForm = reactive({
  id: "",
  term_id: "",
  plan_no: "",
  plan_name: "",
  description: "",
});

const entryForm = reactive({
  id: "",
  plan_id: "",
  offering_id: "",
  weekday: 1,
  start_slot_id: "",
  consecutive_periods: 1,
  room_id: "",
  remark: "",
});

const weekdayLabels = ["星期一", "星期二", "星期三", "星期四", "星期五"];
const currentPlan = computed(() => workspace.value?.plan);
const publicationConsole = ref<InstanceType<typeof PublicationConsole>>();
const publishable = computed(
  () =>
    currentPlan.value?.status_code === "draft" &&
    [undefined, "draft", "finalized"].includes(
      currentPlan.value.publication_status,
    ),
);
const editable = computed(
  () =>
    currentPlan.value?.status_code === "draft" &&
    (!currentPlan.value.publication_status ||
      currentPlan.value.publication_status === "draft"),
);
const canCreate = computed(() => hasPerms("education:create"));
const canUpdate = computed(() => hasPerms("education:update"));
const canDelete = computed(() => hasPerms("education:delete"));
const canImport = computed(() => hasPerms("education:import"));
const canExport = computed(() => hasPerms("education:export"));
const canPublish = computed(() => hasPerms("education:schedule:publish"));
const publicationBlock = computed(() => {
  const other = plans.value.find(
    (plan) =>
      plan.term_id === currentPlan.value?.term_id &&
      plan.id !== currentPlan.value?.id &&
      ["pending", "scheduled"].includes(plan.publication_status || ""),
  );
  return other
    ? `本学期已有“${other.plan_name}”${other.publication_status === "pending" ? "正在审批" : "等待启用"}，暂不能发布其他方案`
    : "";
});
// 自动排课求解（需求 3 / B-3）：教务科专用，与手工编排在权限上分开
const canSolve = computed(() => hasPerms("education:schedule:solve"));
const solveDiagnosticTitles: Record<string, string> = {
  ROOM_CAPACITY_SHORTAGE: "场地总量",
  NO_MATCHING_ROOM: "场地匹配",
  OFFLINE_JOINT_ROOM_REQUIRED: "线下合班",
  TEACHER_CAPACITY_SHORTAGE: "教师课时",
};

// ───────── 自动排课（需求 3 / B-3） ─────────
// 两步走：先试算（只出方案不落库，人工确认），确认后再应用到草稿方案。
// 这是主任务书 B-P1「单年级试点 + 人工确认」的口径，不要改成一步到位。
const solveVisible = ref(false);
const capacityVisible = ref(false);
const solving = ref(false);
const solvePhase = ref<"preview" | "apply">("preview");
const solveConfirming = ref(false);
const solveElapsed = ref(0);
let solveTimer: ReturnType<typeof setInterval> | undefined;
const solveElapsedText = computed(() => {
  const minutes = Math.floor(solveElapsed.value / 60);
  const seconds = solveElapsed.value % 60;
  return minutes ? `${minutes}分${seconds}秒` : `${seconds}秒`;
});
function preventSolveUnload(event: BeforeUnloadEvent) {
  event.preventDefault();
  event.returnValue = "";
}
function clearSolveTimer() {
  if (solveTimer !== undefined) clearInterval(solveTimer);
  solveTimer = undefined;
  window.removeEventListener("beforeunload", preventSolveUnload);
}
watch(solving, (busy) => {
  clearSolveTimer();
  if (!busy) return;
  solveElapsed.value = 0;
  const startedAt = Date.now();
  solveTimer = setInterval(() => {
    solveElapsed.value = Math.floor((Date.now() - startedAt) / 1000);
  }, 1000);
  window.addEventListener("beforeunload", preventSolveUnload);
}, { flush: "sync" });
onBeforeUnmount(clearSolveTimer);
onBeforeRouteLeave(() => {
  if (!solving.value && !solveConfirming.value) return true;
  ElMessage.warning("排课操作正在处理中，请完成后再离开");
  return false;
});
function beforeSolveClose(done: () => void) {
  if (solving.value || solveConfirming.value) return;
  done();
}
const solvingCapacity = ref(false);
const solveResult = ref<SolveResult | null>(null);
const solveSolutionVisible = ref(false);
const solveSolutionProblem = ref<SolveProblem>();
const solveSolutionDiagnostics = ref<SolveResult["diagnostics"]>([]);
const solveApplied = ref<SolveApplyResult | null>(null);
const capacityReport = ref<
  Awaited<ReturnType<typeof getScheduleCapacity>>["data"] | null
>(null);
const solveForm = reactive({
  plan_id: "",
  class_ids: [] as string[],
  max_periods_per_offering: 0,
  replace: false,
});
watch(
  () => [solveForm.plan_id, solveForm.class_ids.join(","), solveForm.replace],
  () => {
    solveResult.value = null;
    solveApplied.value = null;
    capacityReport.value = null;
  },
);

function openSolveDialog() {
  solveResult.value = null;
  solveApplied.value = null;
  solveForm.plan_id = selectedPlanId.value;
  solveForm.class_ids = [];
  solveForm.max_periods_per_offering = 0;
  solveForm.replace = true;
  solveVisible.value = true;
}

function openCourseOfferings() {
  solveVisible.value = false;
  void router.push("/education/course-offerings");
}

function openSolveSolution(
  problem: Record<string, unknown>,
  result?: { diagnostics?: SolveResult["diagnostics"] } | null,
) {
  const { offering_no, reason, class_name, course_name, detail } = problem;
  if (typeof offering_no !== "string" || typeof reason !== "string") return;
  solveSolutionProblem.value = {
    offering_no,
    reason,
    class_name: typeof class_name === "string" ? class_name : undefined,
    course_name: typeof course_name === "string" ? course_name : undefined,
    detail: typeof detail === "string" ? detail : undefined,
  };
  solveSolutionDiagnostics.value = result?.diagnostics || [];
  solveSolutionVisible.value = true;
}

function closeSolveDialogs() {
  solveVisible.value = false;
  capacityVisible.value = false;
}

async function runSolvePreview() {
  if (solving.value || solveConfirming.value) return;
  if (!currentPlan.value) {
    ElMessage.warning("请先选择要写入的课表方案");
    return;
  }
  solvePhase.value = "preview";
  solving.value = true;
  solveResult.value = undefined;
  solveApplied.value = undefined;
  const requestScope = JSON.stringify([
    currentPlan.value.id,
    solveForm.class_ids,
    solveForm.replace,
  ]);
  try {
    const { data } = await previewScheduleSolve({
      plan_id: currentPlan.value.id,
      class_ids: solveForm.class_ids.length ? solveForm.class_ids : undefined,
      replace: solveForm.replace,
    });
    if (
      requestScope !==
      JSON.stringify([
        currentPlan.value?.id,
        solveForm.class_ids,
        solveForm.replace,
      ])
    )
      return;
    solveResult.value = data;
    const incomplete = data.unplaced.length || data.skipped.length || data.self_study?.issues.length;
    (incomplete ? ElMessage.warning : ElMessage.success)(
      incomplete
        ? data.stats.solution_status === "UNKNOWN"
          ? "本轮搜索尚未找到完整课表，原课表保持不变，可重新试算"
          : `试算完成：排入 ${data.blocks.length} 个课块，${data.unplaced.length} 个开课计划尚未排入`
        : `试算完成：${data.blocks.length} 个课块全部排入`,
    );
  } catch (error: any) {
    ElMessage.error(getHttpErrorMessage(error, "试算失败"));
  } finally {
    solving.value = false;
  }
}

async function runSolveApply() {
  if (solving.value || solveConfirming.value || !currentPlan.value || !solveResult.value || solveResult.value.stats.complete === false) return;
  solveConfirming.value = true;
  try {
    await ElMessageBox.confirm(
      solveResult.value?.unplaced.length || solveResult.value?.skipped.length
        ? "本轮尚未排完，将仅写入已排出的课块；覆盖重排会替换所选范围的旧自动条目。手工条目保留，确认应用？"
        : "将把试算结果写入当前草稿方案（手工条目不覆盖）。确认应用？",
      "应用到课表",
      {
        confirmButtonClass: "app-button-warning",
        type: "warning"
      },
    );
  } catch {
    return;
  } finally {
    solveConfirming.value = false;
  }
  solvePhase.value = "apply";
  solving.value = true;
  try {
    const { data } = await applyScheduleSolve({
      plan_id: currentPlan.value.id,
      class_ids: solveForm.class_ids.length ? solveForm.class_ids : undefined,
      replace: solveForm.replace,
    });
    solveApplied.value = data;
    ElMessage.success(`已写入 ${data.applied} 条自动排课条目`);
    await loadWorkspace();
  } catch (error: any) {
    ElMessage.error(getHttpErrorMessage(error, "应用失败"));
  } finally {
    solving.value = false;
  }
}

async function runCapacityCheck() {
  if (solvingCapacity.value) return;
  solvingCapacity.value = true;
  capacityVisible.value = true;
  capacityReport.value = null;
  const scope = JSON.stringify([
    selectedPlanId.value,
    solveForm.class_ids,
    solveForm.replace,
  ]);
  try {
    const response = await getScheduleCapacity({
      plan_id: selectedPlanId.value || undefined,
      class_ids: solveForm.class_ids.length ? solveForm.class_ids : undefined,
      replace: solveForm.replace,
    });
    if (
      scope !==
      JSON.stringify([
        selectedPlanId.value,
        solveForm.class_ids,
        solveForm.replace,
      ])
    )
      return;
    if (response?.code !== 0 || !response.data) {
      throw new Error(
        (response as any)?.detail ||
          response?.message ||
          "容量核对未返回有效结果",
      );
    }
    const { data } = response;
    if (
      !Array.isArray(data.classes) ||
      !Array.isArray(data.skipped) ||
      !Array.isArray(data.unplaced)
    ) {
      throw new Error(
        "容量核对接口版本与页面不一致，请重启后端并刷新页面后重试",
      );
    }
    capacityReport.value = data;
    capacityVisible.value = true;
  } catch (error: any) {
    ElMessage.error(getHttpErrorMessage(error, "容量核对失败"));
  } finally {
    solvingCapacity.value = false;
  }
}

const resourceOptions = computed(() => {
  if (!workspace.value) return [];
  if (currentView.value === "class") return workspace.value.classes;
  if (currentView.value === "teacher") return workspace.value.teachers;
  return workspace.value.rooms;
});

const selectedResourceName = computed(
  () =>
    resourceOptions.value.find((item) => item.value === resourceId.value)
      ?.label || "",
);

const visibleOfferings = computed(() => {
  if (!workspace.value) return [];
  if (currentView.value === "class") {
    return workspace.value.offerings.filter(
      (item) => item.class_id === resourceId.value,
    );
  }
  if (currentView.value === "teacher") {
    return workspace.value.offerings.filter(
      (item) =>
        item.lead_teacher_id === resourceId.value ||
        item.assistant_teacher_id === resourceId.value,
    );
  }
  return workspace.value.offerings;
});

function defaultResourceId() {
  const options = resourceOptions.value;
  if (currentView.value === "room") return options[0]?.value || "";
  const offerings = workspace.value?.offerings || [];
  const matches = (item: TimetableWorkspace["offerings"][number], id: string) =>
    currentView.value === "class"
      ? item.class_id === id
      : item.lead_teacher_id === id || item.assistant_teacher_id === id;
  for (const candidates of [
    offerings.filter(item => item.ready && item.remaining_periods > 0),
    offerings
  ]) {
    const option = options.find(option => candidates.some(item => matches(item, option.value)));
    if (option) return option.value;
  }
  return options[0]?.value || "";
}

const entryOfferingNotice = computed(() => {
  const term = currentPlan.value?.term_name || "当前学期";
  if (!workspace.value?.offerings.length)
    return `“${term}”暂无可读取的开课计划，请核对开课计划与课表方案的归属机构、学期是否一致，并确认计划未停用。`;
  if (!visibleOfferings.value.length)
    return `当前${currentView.value === "class" ? "班级" : "教师"}“${selectedResourceName.value}”没有开课计划，请关闭弹窗，在课表上方切换到要排课的班级或教师。`;
  if (!visibleOfferings.value.some(item => item.ready))
    return "当前开课计划暂不可排课，请先在“开课计划”中将状态设为“已确认”，并补齐周课时和有效主讲教师，再返回安排课程。";
  if (!entryForm.id && !visibleOfferings.value.some(item => item.ready && item.remaining_periods > 0))
    return "当前可排课计划的周课时已排满，请核对已有安排或调整开课计划的周课时。";
  return "";
});

function statusLabel(status?: string) {
  return (
    {
      draft: "草稿",
      published: "使用中",
      archived: "已归档",
      pending: "审批中",
      active: "使用中",
      scheduled: "待启用",
      returned: "已退回",
      cancelled: "已撤销",
      finalized: "已定稿",
    }[status || ""] || status
  );
}

function entryMatchesView(entry: Record<string, any>) {
  if (currentView.value === "class") return entry.class_id === resourceId.value;
  if (currentView.value === "teacher") {
    return [entry.lead_teacher_id, entry.assistant_teacher_id].includes(
      resourceId.value,
    );
  }
  return entry.room_id === resourceId.value;
}

function cellEntries(weekday: number, slotId: string) {
  return (workspace.value?.entries || []).filter(
    (entry) =>
      entry.weekday === weekday &&
      entry.occupied_slot_ids.includes(slotId) &&
      entryMatchesView(entry),
  );
}

function entryCellText(entry: Record<string, any>) {
  if (currentView.value === "class") {
    return [entry.course_name, entry.lead_teacher_name, entry.room_name];
  }
  if (currentView.value === "teacher") {
    return [entry.course_name, entry.class_name, entry.room_name];
  }
  return [entry.course_name, entry.class_name, entry.lead_teacher_name];
}

async function loadPlans(preferredId = "") {
  const { data } = await getTimetablePlans();
  plans.value = data.list;
  const linkedPlanId =
    typeof route.query.plan_id === "string" ? route.query.plan_id : "";
  const requestedId = preferredId || linkedPlanId;
  if (requestedId && !data.list.some((item) => item.id === requestedId)) {
    selectedPlanId.value = "";
    workspace.value = undefined;
    ElMessage.error("待查看的课表不存在或无查看权限，请核对审批记录");
    return;
  }
  const nextId =
    requestedId ||
    selectedPlanId.value ||
    data.list.find((item) => item.is_current)?.id ||
    data.list[0]?.id ||
    "";
  selectedPlanId.value = nextId;
  if (nextId) await loadWorkspace();
  else workspace.value = undefined;
}

async function loadWorkspace() {
  if (!selectedPlanId.value) return;
  loading.value = true;
  try {
    const { data } = await getTimetableWorkspace(selectedPlanId.value);
    workspace.value = data;
    if (
      !resourceOptions.value.some((item) => item.value === resourceId.value)
    ) {
      resourceId.value = defaultResourceId();
    }
  } finally {
    loading.value = false;
  }
}

function openPlanDialog(edit = false) {
  Object.assign(planForm, {
    id: edit ? currentPlan.value?.id || "" : "",
    term_id: edit
      ? currentPlan.value?.term_id || ""
      : "",
    plan_no: edit ? currentPlan.value?.plan_no || "" : "",
    plan_name: edit ? currentPlan.value?.plan_name || "" : "",
    description: edit ? currentPlan.value?.description || "" : "",
  });
  planDialogVisible.value = true;
}

async function submitPlan() {
  if (!planForm.term_id && !planForm.id) {
    message("请选择学期", { type: "warning" });
    return;
  }
  try {
    const { data } = await saveTimetablePlan({ ...planForm });
    message("课表方案已保存", { type: "success" });
    planDialogVisible.value = false;
    await loadPlans(data.id);
  } catch (error) {
    message(getHttpErrorMessage(error, "保存方案失败"), { type: "error" });
  }
}

async function copyPlan() {
  if (!currentPlan.value) return;
  try {
    const { data } = await copyTimetablePlan(currentPlan.value.id);
    message("已创建调整草稿，修改完成后点击发布", { type: "success" });
    await loadPlans(data.id);
  } catch (error) {
    message(getHttpErrorMessage(error, "创建调整草稿失败"), { type: "error" });
  }
}

async function removePlan() {
  if (!currentPlan.value) return;
  await ElMessageBox.confirm(
    "删除后方案和全部课表明细将无法恢复，是否继续？",
    "删除方案",
    {
      confirmButtonClass: "app-button-danger",
      type: "warning"
    },
  );
  try {
    await deleteTimetablePlan(currentPlan.value.id);
    selectedPlanId.value = "";
    message("草稿方案已删除", { type: "success" });
    await loadPlans();
  } catch (error) {
    message(getHttpErrorMessage(error, "删除方案失败"), { type: "error" });
  }
}

async function openEntryDialog(
  weekday: number,
  slotId: string,
  entry?: Record<string, any>,
) {
  if (entry?.is_fixed_duty) return;
  if (
    !editable.value ||
    (!canCreate.value && !entry) ||
    (!canUpdate.value && entry)
  )
    return;
  await loadWorkspace();
  entryRoomType.value = "";
  if (entry) {
    Object.assign(entryForm, {
      id: entry.id,
      plan_id: currentPlan.value?.id || "",
      offering_id: entry.offering_id,
      weekday: entry.weekday,
      start_slot_id: entry.start_slot_id,
      consecutive_periods: entry.consecutive_periods,
      room_id: entry.room_id,
      remark: entry.remark || "",
    });
  } else {
    const firstOffering = visibleOfferings.value.find(
      (item) => item.ready && item.remaining_periods > 0,
    );
    Object.assign(entryForm, {
      id: "",
      plan_id: currentPlan.value?.id || "",
      offering_id: firstOffering?.id || "",
      weekday,
      start_slot_id: slotId,
      consecutive_periods: firstOffering?.default_consecutive_periods || 1,
      room_id:
        currentView.value === "room"
          ? resourceId.value
          : firstOffering?.fixed_room_id || "",
      remark: "",
    });
  }
  entryRoomType.value =
    workspace.value?.rooms.find((room) => room.value === entryForm.room_id)
      ?.room_type_code || "";
  entryDialogVisible.value = true;
}

function onOfferingChange(value: string) {
  const offering = workspace.value?.offerings.find((item) => item.id === value);
  if (!offering) return;
  entryForm.consecutive_periods = offering.default_consecutive_periods || 1;
  if (currentView.value !== "room")
    entryForm.room_id = offering.fixed_room_id || "";
  entryRoomType.value =
    workspace.value?.rooms.find((room) => room.value === entryForm.room_id)
      ?.room_type_code || "";
}

async function submitEntry() {
  if (!entryForm.offering_id || !entryForm.room_id) {
    message("请选择开课计划和场地", { type: "warning" });
    return;
  }
  try {
    const { data } = await saveTimetableEntry({ ...entryForm });
    entryDialogVisible.value = false;
    if (data.warnings.length) {
      await ElMessageBox.alert(
        data.warnings.map((item) => item.message).join("\n"),
        "已保存，存在软约束提示",
        { type: "warning" },
      );
    } else {
      message(
        data.saved > 1
          ? `线上联班 ${data.saved} 个班级已同步安排`
          : "课程已安排",
        {
          type: "success",
        },
      );
    }
    await loadWorkspace();
    if (!entryForm.id && hasPerms('education:lab:reserve') && data.entry_ids?.length &&
        ['training_room', 'computer_lab'].includes(workspace.value?.rooms.find(room => room.value === entryForm.room_id)?.room_type_code || '')) {
      resourceEntryId.value = data.entry_ids[0];
      resourcePlanVisible.value = true;
    }
  } catch (error) {
    message(getHttpErrorMessage(error, "排课失败"), { type: "error" });
  }
}

async function removeEntry() {
  if (!entryForm.id) return;
  await ElMessageBox.confirm(
    "线上联班课程会同步删除同一时段的所有班级，是否继续？",
    "删除课程",
    {
      confirmButtonClass: "app-button-danger",
      type: "warning"
    },
  );
  try {
    await deleteTimetableEntry(entryForm.id);
    entryDialogVisible.value = false;
    message("课程已删除", { type: "success" });
    await loadWorkspace();
  } catch (error) {
    message(getHttpErrorMessage(error, "删除课程失败"), { type: "error" });
  }
}

async function runValidation(show = true) {
  if (!currentPlan.value) return undefined;
  try {
    const { data } = await validateTimetablePlan(currentPlan.value.id);
    validationResult.value = data;
    if (show) validationVisible.value = true;
    return data;
  } catch (error) {
    message(getHttpErrorMessage(error, "课表校验失败"), { type: "error" });
  }
}

async function publishPlan() {
  await publicationConsole.value?.openPublish();
}

function saveBlob(blob: Blob, filename: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}

async function downloadTemplate() {
  try {
    saveBlob(await downloadTimetableImportTemplate(), "课表明细导入模板.xlsx");
  } catch (error) {
    message(getHttpErrorMessage(error, "模板下载失败"), { type: "error" });
  }
}

async function onImportFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  importing.value = true;
  try {
    const { data } = await importTimetable(file);
    if (data.failed) {
      await ElMessageBox.alert(
        data.errors
          .slice(0, 12)
          .map((item) => `第 ${item.row} 行：${item.message}`)
          .join("\n"),
        `导入完成，成功 ${data.created + data.updated} 条，失败 ${data.failed} 条`,
        { type: "warning" },
      );
    } else {
      message(`导入完成：新增 ${data.created} 条，更新 ${data.updated} 条`, {
        type: "success",
      });
    }
    await loadWorkspace();
  } catch (error) {
    message(getHttpErrorMessage(error, "导入失败"), { type: "error" });
  } finally {
    importing.value = false;
  }
}

async function downloadExport() {
  if (!currentPlan.value || !resourceId.value) {
    message("请先选择查看对象", { type: "warning" });
    return;
  }
  try {
    const blob = await exportTimetable(
      currentPlan.value.id,
      currentView.value,
      resourceId.value,
    );
    saveBlob(
      blob,
      `${currentPlan.value.term_name}-${selectedResourceName.value}周课表.xlsx`,
    );
  } catch (error) {
    message(getHttpErrorMessage(error, "导出失败"), { type: "error" });
  }
}

function printTimetable() {
  if (!resourceId.value) {
    message("请先选择查看对象", { type: "warning" });
    return;
  }
  window.print();
}

watch(currentView, () => {
  resourceId.value = defaultResourceId();
});

watch(selectedPlanId, async (value, oldValue) => {
  if (value && value !== oldValue) await loadWorkspace();
});

onMounted(async () => {
  const { data } = await getEduOptions("term");
  termOptions.value = (data.term || []) as typeof termOptions.value;
  await loadPlans();
});
watch(
  () => route.query.plan_id,
  () => loadPlans(),
);
</script>

<template>
  <ReListPresentation>
  <div v-loading="loading" class="timetable-page list-presentation-container">
    <ReListHeading title="课表编制" class="no-print" />
    <PublicationConsole
      ref="publicationConsole"
      :plan="currentPlan"
      :plans="plans"
      @changed="loadPlans(currentPlan?.id)"
    />
    <div class="toolbar no-print list-filters" data-list-context="schedule-editor">
      <div class="toolbar-main">
        <el-select
          v-model="selectedPlanId"
          filterable
          placeholder="请选择课表方案"
          aria-label="切换课表方案"
          class="plan-select"
        >
          <el-option
            v-for="plan in plans"
            :key="plan.id"
            :value="plan.id"
            :label="`${plan.plan_name} · ${plan.term_name || '未标注学期'} · V${plan.version_no} · ${statusLabel(plan.publication_status || plan.status_code)}`"
          />
        </el-select>
        <el-button
          data-list-action="create"
          v-if="canCreate"
          type="primary"
          @click="openPlanDialog(false)"
        >
          新建方案
        </el-button>
        <el-button data-action="edit" v-if="currentPlan && canCreate" @click="copyPlan"
          >调整课表</el-button
        >
      </div>
      <div v-if="currentPlan" class="toolbar-actions">
        <el-button data-action="primary" v-if="canSolve" type="primary" @click="openSolveDialog">
          自动排课
        </el-button>
        <el-button data-action="primary" @click="runValidation(true)">完整校验</el-button>
        <el-button
          data-action="success"
          v-if="publishable && canPublish"
          type="success"
          :disabled="Boolean(publicationBlock)"
          @click="publishPlan"
        >
          发布课表
        </el-button>
        <el-dropdown trigger="click">
          <el-button data-action="neutral">更多操作 ▾</el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item
                v-if="editable && canUpdate"
                @click="openPlanDialog(true)"
              >编辑方案</el-dropdown-item>
              <el-dropdown-item
                v-if="canSolve"
                :disabled="solvingCapacity"
                @click="runCapacityCheck"
              >{{ solvingCapacity ? '容量核对中…' : '容量核对' }}</el-dropdown-item>
              <el-dropdown-item @click="publicationConsole?.openHistory()">
                版本记录
              </el-dropdown-item>
              <el-dropdown-item
                v-if="canPublish"
                :disabled="!publicationConsole?.hasFormalCalendar"
                :title="publicationConsole?.hasFormalCalendar
                  ? '批量提交学校日期调整及查看审批'
                  : '本学期尚无正式课表，请先发布课表'"
                @click="publicationConsole?.openCalendar()"
              >学期安排</el-dropdown-item>
              <el-dropdown-item
                v-if="editable && canDelete"
                divided
                class="delete-plan-action"
                @click="removePlan"
              >删除草稿</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
      <p v-if="publishable && publicationBlock" class="publication-block" role="status">
        {{ publicationBlock }}
      </p>
    </div>

    <template v-if="workspace">
      <el-alert v-if="workspace.self_study_issues?.length" title="自习巡视尚未排满" type="warning" :closable="false" class="mb-5">
        <div v-for="issue in workspace.self_study_issues" :key="issue.message">{{ issue.message }}</div>
      </el-alert>
      <div class="content-grid">
        <aside class="offering-panel no-print">
          <div class="panel-title">开课计划完成度</div>
          <div class="offering-list">
            <div
              v-for="item in workspace.offerings"
              :key="item.id"
              class="offering-item"
              :class="{ completed: item.remaining_periods === 0 }"
            >
              <div class="offering-name">{{ item.course_name }}</div>
              <div class="offering-class">
                {{ item.class_name }} · {{ item.offering_no }}
              </div>
              <el-progress
                :percentage="
                  item.planned_periods
                    ? Math.min(
                        100,
                        Math.round(
                          (item.arranged_periods / item.planned_periods) * 100,
                        ),
                      )
                    : 0
                "
                :status="item.remaining_periods === 0 ? 'success' : undefined"
              />
              <div class="offering-periods">
                已排 {{ item.arranged_periods }} / 计划
                {{ item.planned_periods }} 节
              </div>
            </div>
          </div>
        </aside>

        <main class="schedule-panel">
          <div class="view-toolbar no-print list-filters" data-list-context="schedule-resource">
            <el-segmented
              v-model="currentView"
              :options="[
                { label: '班级课表', value: 'class' },
                { label: '教师课表', value: 'teacher' },
                { label: '教室课表', value: 'room' },
              ]"
            />
            <el-select
              v-model="resourceId"
              filterable
              placeholder="请选择查看对象"
              class="resource-select"
            >
              <el-option
                v-for="item in resourceOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <input
              ref="importInput"
              type="file"
              accept=".xlsx"
              class="hidden"
              @change="onImportFile"
            />
            <el-dropdown
              v-if="false && canImport"
              split-button
              @click="importInput?.click()"
            >
              <span v-loading="importing">导入课表</span>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item data-action="export" @click="downloadTemplate"
                    >下载模板</el-dropdown-item
                  >
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button
              data-list-action="export"
              v-if="canExport"
              @click="downloadExport"
              >导出课表</el-button
            >
            <!-- 暂时隐藏导入和 A4 打印入口，保留功能以便恢复。 -->
            <el-button data-action="export" v-if="false" @click="printTimetable">A4 打印</el-button>
          </div>

          <div class="print-heading">
            <h2>
              {{ currentPlan?.term_name }} · {{ selectedResourceName }}周课表
            </h2>
            <p>{{ currentPlan?.plan_name }} · V{{ currentPlan?.version_no }}</p>
          </div>

          <div class="schedule-table-wrap">
            <table class="schedule-table">
              <thead>
                <tr>
                  <th>节次</th>
                  <th v-for="label in weekdayLabels" :key="label">
                    {{ label }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="slot in workspace.time_slots"
                  :key="slot.id"
                  :class="{ 'break-row': slot.full_width }"
                >
                  <td v-if="slot.full_width" colspan="6" class="break-cell">
                    <strong>{{ slot.slot_name }}</strong>
                    <span v-if="slot.start_time">
                      {{ slot.start_time }}–{{ slot.end_time }}
                    </span>
                  </td>
                  <template v-else>
                    <th class="slot-cell">{{ slot.slot_name }}</th>
                    <td
                      v-for="weekday in 5"
                      :key="`${weekday}-${slot.id}`"
                      :class="{
                        'fixed-activity': (slot.fixed_activity && (!slot.fixed_activity_weekdays || slot.fixed_activity_weekdays.includes(weekday))),
                        clickable:
                          slot.is_schedulable &&
                          !(slot.fixed_activity && (!slot.fixed_activity_weekdays || slot.fixed_activity_weekdays.includes(weekday))) &&
                          editable,
                      }"
                      @click="
                        slot.is_schedulable &&
                        !(slot.fixed_activity && (!slot.fixed_activity_weekdays || slot.fixed_activity_weekdays.includes(weekday))) &&
                        !cellEntries(weekday, slot.id).length
                          ? openEntryDialog(weekday, slot.id)
                          : undefined
                      "
                    >
                      <div v-if="slot.fixed_activity && (!slot.fixed_activity_weekdays || slot.fixed_activity_weekdays.includes(weekday))" class="fixed-text">
                        {{
                          (slot.fixed_activity_weekdays?.length === 1 && slot.fixed_activity_names?.[weekday]) ||
                          cellEntries(weekday, slot.id)[0]?.course_name ||
                          slot.fixed_activity_names?.[weekday] ||
                          slot.fixed_activity_name
                        }}
                      </div>
                      <template v-else>
                        <button
                          v-for="entry in cellEntries(weekday, slot.id)"
                          :key="entry.id"
                          type="button"
                          class="course-block"
                          :class="{
                            joint: !!entry.joint_group_no,
                          }"
                          @click.stop="openEntryDialog(weekday, slot.id, entry)"
                        >
                          <strong>{{ entryCellText(entry)[0] }}</strong>
                          <span>{{ entryCellText(entry)[1] }}</span>
                          <span>{{ entryCellText(entry)[2] }}</span>
                          <em v-if="entry.joint_group_no">联班</em>
                        </button>
                      </template>
                    </td>
                  </template>
                </tr>
              </tbody>
            </table>
          </div>
        </main>
      </div>
    </template>

    <el-empty v-else description="尚未创建课表方案">
      <el-button data-action="primary" v-if="canCreate" type="primary" @click="openPlanDialog(false)">
        创建第一个方案
      </el-button>
    </el-empty>

    <el-dialog
      v-model="planDialogVisible"
      :title="planForm.id ? '编辑课表方案' : '新建课表方案'"
      width="520px"
    >
      <el-form label-width="100px">
        <el-form-item label="学期" required>
          <el-select
            v-model="planForm.term_id"
            class="w-full"
            :disabled="Boolean(planForm.id)"
          >
            <el-option
              v-for="item in termOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="方案编码">
          <el-input v-model="planForm.plan_no" placeholder="留空则自动生成" />
        </el-form-item>
        <el-form-item label="方案名称">
          <el-input v-model="planForm.plan_name" placeholder="留空则自动生成" />
        </el-form-item>
        <el-form-item label="方案说明">
          <el-input v-model="planForm.description" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="planDialogVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" @click="submitPlan">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="entryDialogVisible"
      title="安排课程"
      width="min(560px, calc(100vw - 32px))"
    >
      <div class="entry-context">
        <span>学期：{{ currentPlan?.term_name }}</span>
        <span>{{ currentView === 'class' ? '班级' : currentView === 'teacher' ? '教师' : '场地' }}：{{ selectedResourceName }}</span>
      </div>
      <el-alert v-if="entryOfferingNotice" :title="entryOfferingNotice" type="warning"
        show-icon :closable="false" class="entry-offering-notice" />
      <el-form label-width="110px">
        <el-form-item label="开课计划" required>
          <el-select
            v-model="entryForm.offering_id"
            filterable
            class="w-full"
            :disabled="Boolean(entryForm.id)"
            @change="onOfferingChange"
          >
            <el-option
              v-for="item in visibleOfferings"
              :key="item.id"
              :value="item.id"
              :disabled="
                !item.ready || (!entryForm.id && item.remaining_periods <= 0)
              "
              :label="`${item.class_name} · ${item.course_name} · 剩余${item.remaining_periods}节${item.ready ? '' : '（尚未确认或资料不完整）'}`"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="星期" required>
          <el-select v-model="entryForm.weekday" class="w-full">
            <el-option
              v-for="(label, index) in weekdayLabels"
              :key="label"
              :label="label"
              :value="index + 1"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="开始节次" required>
          <el-select v-model="entryForm.start_slot_id" class="w-full">
            <el-option
              v-for="slot in workspace?.time_slots.filter(
                (item) => item.is_schedulable && !item.fixed_activity,
              )"
              :key="slot.id"
              :label="slot.slot_name"
              :value="slot.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="连排节数" required>
          <el-input-number
            v-model="entryForm.consecutive_periods"
            :min="1"
            :max="4"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="场地类型">
          <el-select
            v-model="entryRoomType"
            clearable
            placeholder="全部类型"
            class="w-full"
            @change="onEntryRoomTypeChange"
          >
            <el-option
              v-for="type in roomTypeOptions"
              :key="type.value"
              :label="type.label"
              :value="type.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="实际场地" required>
          <el-select v-model="entryForm.room_id" filterable class="w-full">
            <el-option
              v-for="item in entryRoomOptions"
              :key="item.value"
              :label="`${item.label}（${item.code}）${item.is_active === false ? ' · 暂不可用' : ''}`"
              :value="item.value"
              :disabled="item.is_active === false"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="entryForm.remark" type="textarea" :rows="2" />
        </el-form-item>
        <el-alert
          v-if="
            workspace?.offerings.find(
              (item) => item.id === entryForm.offering_id,
            )?.joint_group_no
          "
          title="线下合班或线上联班课程会同步安排或移动整个联班组；线下合班共用同一场地"
          type="info"
          :closable="false"
          show-icon
        />
      </el-form>
      <template #footer>
        <el-button
          data-list-action="delete"
          v-if="entryForm.id && canDelete"
          type="danger"
          plain
          @click="removeEntry"
        >
          删除课程
        </el-button>
        <el-button v-if="entryForm.id && hasPerms('education:lab:reserve')" @click="openResourcePlan">课程资源预占</el-button>
        <el-button data-action="neutral" @click="entryDialogVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" @click="submitEntry">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="validationVisible" title="课表完整校验" width="780px">
      <template v-if="validationResult">
        <el-alert
          :title="`开课计划 ${validationResult.summary.offerings} 项，课表明细 ${validationResult.summary.entries} 条，硬约束 ${validationResult.summary.hard} 条，软约束 ${validationResult.summary.soft} 条`"
          :type="validationResult.valid ? 'success' : 'error'"
          :closable="false"
          show-icon
          class="mb-4"
        />
        <ReListTable
          list-key="index-0"
          :list-controls="false"
          v-if="validationResult.issues.length"
          :data="validationResult.issues"
          border
          max-height="480"
        >
          <el-table-column prop="severity" label="级别" width="90">
            <template #default="{ row }">
              <el-tag :type="row.severity === 'hard' ? 'danger' : 'warning'">
                {{ row.severity === "hard" ? "硬约束" : "软约束" }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="message" label="校验结果" min-width="380" />
          <el-table-column prop="offering_nos" label="开课计划" min-width="170">
            <template #default="{ row }">{{
              row.offering_nos.join("、")
            }}</template>
          </el-table-column>
        </ReListTable>
        <el-empty v-else description="课表完整且无冲突，可以发布" />
      </template>
      <template #footer>
        <el-button data-action="neutral" type="primary" @click="validationVisible = false"
          >知道了</el-button
        >
      </template>
    </el-dialog>

    <!-- 自动排课：试算 → 人工确认 → 应用到草稿方案 -->
    <el-dialog v-model="solveVisible" title="自动排课" width="860px"
      :close-on-click-modal="!solving" :close-on-press-escape="!solving"
      :show-close="!solving" :before-close="beforeSolveClose">
      <el-alert
        type="info"
        show-icon
        :closable="false"
        title="两步走：先试算，再应用"
        :description="`试算只出方案不落库；确认无误后再写入下方草稿方案。手工条目不会被覆盖。排课范围为该方案所属学期，可以给下学期提前排课。`"
        class="mb-4"
      />
      <el-form label-width="120px" :disabled="solving">
        <el-form-item label="写入方案">
          <el-select v-model="solveForm.plan_id" class="full-width" disabled>
            <el-option
              :label="
                currentPlan
                  ? `${currentPlan.plan_name} · V${currentPlan.version_no}`
                  : ''
              "
              :value="solveForm.plan_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="所属学期">
          <el-tag type="info" effect="plain">
            {{ currentPlan?.term_name || "-" }}
          </el-tag>
          <span class="ml-2 text-xs text-gray-500">
            排课范围以方案所属学期为准（可给下学期提前排）
          </span>
        </el-form-item>
        <el-form-item label="限定班级">
          <el-select
            v-model="solveForm.class_ids"
            class="full-width"
            multiple
            collapse-tags
            placeholder="不选＝全校（建议先单年级试点）"
          >
            <el-option
              v-for="item in workspace?.classes || []"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="覆盖重排">
          <el-switch
            v-model="solveForm.replace"
            active-text="仅替换所选范围的旧自动条目，保留手工条目"
          />
        </el-form-item>
      </el-form>

      <el-button data-action="primary" type="primary" :loading="solving && solvePhase === 'preview'" :disabled="solving" @click="runSolvePreview">
        {{ solving && solvePhase === 'preview' ? '正在试算…' : '开始试算' }}
      </el-button>

      <template v-if="solveResult">
        <el-alert v-if="solveResult.stats.solution_status && solveResult.stats.complete === false" type="warning" :closable="false" class="mb-5"
          :title="solveResult.stats.solution_status === 'INFEASIBLE' ? '当前配置存在无法同时满足的约束' : solveResult.stats.solution_status === 'INVALID' ? '请先处理已有安排或配置问题' : '本轮尚未找到完整课表，原课表保持不变'" />
        <el-alert v-if="solveResult.self_study" :type="solveResult.self_study.issues.length ? 'warning' : 'success'" :closable="false" class="mb-5"
          :title="`自习巡视已安排 ${solveResult.self_study.arranged_periods} 节（按班级计，不计教师授课课时）`">
          <div v-for="issue in solveResult.self_study.issues" :key="issue.message">{{ issue.message }}</div>
        </el-alert>
        <section
          class="solve-result"
          :class="{
            'solve-result--warning':
              solveResult.unplaced.length || solveResult.skipped.length || solveResult.self_study?.issues.length,
          }"
          aria-label="试算结果"
          aria-live="polite"
        >
          <header class="solve-result__heading">
            <span class="solve-result__status" aria-hidden="true">{{
              solveResult.unplaced.length || solveResult.skipped.length || solveResult.self_study?.issues.length
                ? "!"
                : "✓"
            }}</span>
            <div>
              <h4>
                {{
                  solveResult.unplaced.length || solveResult.skipped.length || solveResult.self_study?.issues.length
                    ? "试算完成，仍有待处理项"
                    : "试算完成，全部课程已排入"
                }}
              </h4>
              <p>
                本次参与
                {{ solveResult.stats.selected_classes ?? "—" }} 个班级、{{
                  solveResult.stats.selected_offerings ?? "—"
                }}
                条开课计划
              </p>
            </div>
          </header>
          <div class="solve-result__metrics">
            <div>
              <strong>{{ solveResult.blocks.length }}</strong
              ><span>生成课块</span>
            </div>
            <div>
              <strong
                >{{ solveResult.stats.scheduled_periods
                }}<small>节</small></strong
              ><span>已排课时</span>
            </div>
            <div :class="{ 'is-pending': solveResult.unplaced.length }">
              <strong>{{ solveResult.unplaced.length }}</strong
              ><span>未排完计划</span>
            </div>
            <div :class="{ 'is-pending': solveResult.skipped.length }">
              <strong>{{ solveResult.skipped.length }}</strong
              ><span>跳过计划</span>
            </div>
          </div>
          <p class="solve-result__meta">
            搜索 {{ solveResult.stats.attempts ?? 1 }} 轮 · 调整
            {{ solveResult.stats.repair_moves ?? 0 }} 个课块 · 已有占用
            {{ solveResult.stats.locked_entries }} 条
          </p>
        </section>

        <section
          v-if="solveResult.diagnostics?.length"
          class="solve-diagnostics"
          aria-label="资源核对问题"
        >
          <div class="solve-diagnostics__heading">
            <h4>需要关注的资源问题</h4>
            <span>{{ solveResult.diagnostics.length }} 项</span>
          </div>
          <ul>
            <li
              v-for="issue in solveResult.diagnostics"
              :key="issue.code + issue.message"
            >
              <span class="solve-diagnostics__label">{{
                solveDiagnosticTitles[issue.code] || "资源核对"
              }}</span>
              <p>{{ issue.message }}</p>
            </li>
          </ul>
        </section>
        <p
          v-if="solveResult.unplaced.length || solveResult.skipped.length || solveResult.self_study?.issues.length"
          class="solve-result__tip"
        >
          请点击下方记录的“解决方案”查看处理步骤，修改资料后重新试算。未排完表示本轮尚未找到完整解，不代表已证明无解。
        </p>

        <ReListTable
          list-key="index-1"
          :list-controls="false"
          v-if="solveResult.unplaced.length"
          :data="solveResult.unplaced"
          border
          max-height="260"
          class="mb-4"
        >
          <el-table-column prop="offering_no" label="开课计划" min-width="150">
            <template #default="{ row }">
              {{ row.offering_no }} · {{ row.class_name }}
            </template>
          </el-table-column>
          <el-table-column prop="course_name" label="课程" min-width="120" />
          <el-table-column prop="scheduled_periods" label="课时" width="110">
            <template #default="{ row }">
              {{ row.scheduled_periods }} / {{ row.planned_periods }}
            </template>
          </el-table-column>
          <el-table-column prop="reason" label="未排原因" min-width="200" />
          <el-table-column label="处理建议" width="110" fixed="right">
            <template #default="{ row }">
              <el-button
                link
                type="primary"
                @click="openSolveSolution(row, solveResult)"
                >解决方案</el-button
              >
            </template>
          </el-table-column>
        </ReListTable>
        <ReListTable
          list-key="index-2"
          :list-controls="false"
          v-if="solveResult.skipped.length"
          :data="solveResult.skipped"
          border
          max-height="200"
          class="mb-4"
        >
          <el-table-column prop="offering_no" label="跳过" min-width="200">
            <template #default="{ row }">
              {{ row.offering_no }} · {{ row.class_name }} ·
              {{ row.course_name }}
            </template>
          </el-table-column>
          <el-table-column prop="reason" label="原因" min-width="180" />
          <el-table-column label="处理建议" width="110" fixed="right">
            <template #default="{ row }">
              <el-button
                link
                type="primary"
                @click="openSolveSolution(row, solveResult)"
                >解决方案</el-button
              >
            </template>
          </el-table-column>
        </ReListTable>

        <div v-if="solveApplied">
          <el-alert
            :type="solveApplied.validation.valid ? 'success' : 'error'"
            show-icon
            :closable="false"
            :title="`已写入 ${solveApplied.applied} 条；校验硬约束 ${solveApplied.validation.summary.hard} 条、软约束 ${solveApplied.validation.summary.soft} 条`"
          />
          <ReListTable
            list-key="index-3"
            :list-controls="false"
            v-if="solveApplied.validation.issues.length"
            :data="solveApplied.validation.issues"
            border
            max-height="200"
          >
            <el-table-column prop="severity" label="级别" width="90">
              <template #default="{ row }">
                <el-tag :type="row.severity === 'hard' ? 'danger' : 'warning'">
                  {{ row.severity === "hard" ? "硬约束" : "软约束" }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="message" label="校验结果" min-width="320" />
          </ReListTable>
        </div>
      </template>

      <template #footer>
        <el-button data-action="neutral" :disabled="solving || solveConfirming" @click="solveVisible = false">关闭</el-button>
        <el-button
          v-if="solveResult?.unplaced.length && !solving"
          @click="openCourseOfferings"
        >
          前往开课计划
        </el-button>
        <el-button
          data-action="primary"
          type="primary"
          :loading="solving && solvePhase === 'apply'"
          :disabled="solving || solveConfirming || !solveResult || solveResult.stats.complete === false"
          @click="runSolveApply"
        >
          {{ solving && solvePhase === 'apply' ? '正在安排到课表…' : '应用到草稿方案' }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog :model-value="solving" width="480px" align-center append-to-body
      :show-close="false" :close-on-click-modal="false" :close-on-press-escape="false"
      :before-close="() => {}" class="solve-progress-dialog" aria-label="排课处理进度">
      <div class="solve-progress" role="status" aria-live="polite" aria-busy="true">
        <div class="solve-progress__spinner" aria-hidden="true" />
        <h2>{{ solvePhase === 'preview' ? '正在自动排课' : '正在安排到课表' }}</h2>
        <p class="solve-progress__description">
          {{ solvePhase === 'preview' ? '正在统筹课程、教师和场地，计算可行的排课方案。' : '正在计算、校验并保存课表安排，完成后将自动刷新。' }}
        </p>
        <div class="solve-progress__elapsed" aria-live="off">已用时 <strong>{{ solveElapsedText }}</strong></div>
        <p class="solve-progress__notice">全校排课可能耗时较长，请保持当前页面，勿刷新或重复操作。</p>
        <p v-if="solveElapsed >= 90" class="solve-progress__waiting">本次处理时间较长，仍在等待服务器返回结果…</p>
      </div>
    </el-dialog>

    <el-dialog v-model="capacityVisible" title="排课容量核对" width="980px">
      <el-form label-width="90px" class="mb-4">
        <el-form-item label="核对班级">
          <el-select
            v-model="solveForm.class_ids"
            multiple
            filterable
            collapse-tags
            collapse-tags-tooltip
            class="full-width"
            placeholder="不选则核对当前方案学期的全部班级"
          >
            <el-option
              v-for="item in workspace?.classes || []"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="核对方式">
          <el-switch
            v-model="solveForm.replace"
            active-text="重新试排所选范围，保留手工条目"
            inactive-text="保留现有课表，仅补排剩余课时"
          />
          <el-button
            data-action="primary"
            class="ml-4"
            :loading="solvingCapacity"
            @click="runCapacityCheck"
            >重新核对</el-button
          >
        </el-form-item>
      </el-form>
      <template v-if="capacityReport">
        <el-alert
          show-icon
          :closable="false"
          class="mb-4"
          :type="
            capacityReport.remaining_periods || capacityReport.skipped.length
              ? 'warning'
              : capacityReport.selected_offerings
                ? 'success'
                : 'info'
          "
          :title="
            !capacityReport.selected_offerings
              ? '当前范围没有开课计划'
              : capacityReport.remaining_periods
                ? `本次试排还差 ${capacityReport.remaining_periods} 节，请查看下方明细`
                : capacityReport.skipped.length
                  ? '存在未参与试排的计划，请先完善资料'
                  : '本次试排已覆盖全部开课计划'
          "
          description="核对只做试算，不修改课表。总量充足仍可能因教师、场地或连排限制排不下；试排未排完不等于已经证明无解。"
        />
        <el-descriptions :column="3" border class="mb-4">
          <el-descriptions-item label="学期">{{
            capacityReport.term_name
          }}</el-descriptions-item>
          <el-descriptions-item label="核对班级"
            >{{ capacityReport.class_count }} 个</el-descriptions-item
          >
          <el-descriptions-item label="开课计划"
            >{{ capacityReport.selected_offerings }} 条</el-descriptions-item
          >
          <el-descriptions-item label="计划课时合计"
            >{{
              capacityReport.classes.reduce(
                (sum, row) => sum + row.required_periods,
                0,
              )
            }}
            节</el-descriptions-item
          >
          <el-descriptions-item label="试排后已覆盖"
            >{{ capacityReport.scheduled_periods }} 节</el-descriptions-item
          >
          <el-descriptions-item label="仍缺课时"
            >{{ capacityReport.remaining_periods }} 节</el-descriptions-item
          >
        </el-descriptions>
        <el-alert
          v-for="issue in capacityReport.diagnostics || []"
          :key="issue.code + issue.message"
          type="warning"
          :closable="false"
          :title="issue.message"
          class="mb-2"
        />
        <h4>逐班核对（未排完的班级优先）</h4>
        <p class="mb-3 text-sm text-gray-500">
          课时合计按开课计划相加，分组课可能同时上课。“普通课需求”按整班课加最大专业组计算最低时段需求，“可用”只计普通教学节次，不含早读、活动；仅用于总量参考。
        </p>
        <ReListTable
          list-key="index-4"
          :list-controls="false"
          :data="capacityReport.classes"
          border
          max-height="360"
        >
          <el-table-column prop="class_name" label="班级" min-width="170" />
          <el-table-column prop="offering_count" label="开课数" width="80" />
          <el-table-column
            prop="required_periods"
            label="课时合计"
            width="95"
          />
          <el-table-column prop="scheduled_periods" label="已覆盖" width="80" />
          <el-table-column prop="remaining_periods" label="仍缺" width="85"
            ><template #default="{ row }"
              ><el-tag :type="row.remaining_periods ? 'danger' : 'success'"
                >{{ row.remaining_periods }} 节</el-tag
              ></template
            ></el-table-column
          >
          <el-table-column
            prop="normal_required_periods"
            label="普通课需求 / 可用"
            min-width="160"
            ><template #default="{ row }"
              ><el-tag
                :type="
                  row.normal_required_periods > row.normal_capacity
                    ? 'danger'
                    : 'info'
                "
                >{{ row.normal_required_periods }} /
                {{ row.normal_capacity }} 节</el-tag
              ></template
            ></el-table-column
          >
        </ReListTable>
        <template v-if="capacityReport.unplaced.length">
          <h4 class="mt-4">仍未排完的课程</h4>
          <ReListTable
            list-key="index-5"
            :list-controls="false"
            :data="capacityReport.unplaced"
            border
            max-height="260"
          >
            <el-table-column prop="class_name" label="班级" min-width="150" />
            <el-table-column prop="course_name" label="课程" min-width="100" />
            <el-table-column
              prop="remaining_periods"
              label="缺少节数"
              width="90"
            />
            <el-table-column prop="reason" label="未排原因" min-width="220" />
            <el-table-column label="处理建议" width="110" fixed="right">
              <template #default="{ row }">
                <el-button
                  link
                  type="primary"
                  @click="openSolveSolution(row, capacityReport)"
                  >解决方案</el-button
                >
              </template>
            </el-table-column>
          </ReListTable>
        </template>
        <template v-if="capacityReport.skipped.length">
          <h4 class="mt-4">未参与试排的计划（请先完善资料）</h4>
          <ReListTable
            list-key="index-6"
            :list-controls="false"
            :data="capacityReport.skipped"
            border
            ><el-table-column
              prop="offering_no"
              label="开课编号"
            /><el-table-column prop="reason" label="原因" />
            <el-table-column label="处理建议" width="110" fixed="right">
              <template #default="{ row }">
                <el-button
                  link
                  type="primary"
                  @click="openSolveSolution(row, capacityReport)"
                  >解决方案</el-button
                >
              </template>
            </el-table-column>
          </ReListTable>
        </template>
      </template>
      <template #footer
        ><el-button data-action="neutral" type="primary" @click="capacityVisible = false"
          >关闭</el-button
        ></template
      >
    </el-dialog>
    <SolveSolutionDialog
      v-model="solveSolutionVisible"
      :problem="solveSolutionProblem"
      :diagnostics="solveSolutionDiagnostics"
      @navigate="closeSolveDialogs"
    />
  </div>

    <ResourcePlanDialog v-model="resourcePlanVisible" :entry-id="resourceEntryId" :room-name="resourceRoomName" />
  </ReListPresentation>
</template>

<style scoped lang="scss">
.solve-progress {
  padding: 12px 16px 24px;
  text-align: center;

  h2 {
    margin: 24px 0 12px;
    font-size: 23px;
    font-weight: 650;
    color: var(--el-text-color-primary);
  }

  &__spinner {
    width: 64px;
    height: 64px;
    margin: 0 auto;
    border: 6px solid var(--el-color-primary-light-8);
    border-top-color: var(--el-color-primary);
    border-radius: 50%;
    animation: solve-progress-spin 1s linear infinite;
  }

  &__description {
    margin: 0;
    line-height: 1.8;
    color: var(--el-text-color-regular);
  }

  &__elapsed {
    padding: 14px;
    margin: 24px 0 18px;
    font-variant-numeric: tabular-nums;
    color: var(--el-color-primary);
    background: var(--el-color-primary-light-9);
    border-radius: 10px;

    strong { margin-left: 8px; font-size: 20px; }
  }

  &__notice, &__waiting {
    margin: 0;
    font-size: 13px;
    line-height: 1.8;
    color: var(--el-text-color-secondary);
  }

  &__waiting { margin-top: 10px; color: var(--el-color-warning); }
}

@keyframes solve-progress-spin { to { transform: rotate(360deg); } }

@media (prefers-reduced-motion: reduce) {
  .solve-progress__spinner { animation: none; }
}

.entry-context {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  margin-bottom: 14px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.entry-offering-notice {
  margin-bottom: 16px;
}

.solve-result {
  padding: 20px;
  margin: 24px 0 18px;
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.solve-result__heading {
  display: flex;
  align-items: flex-start;
  gap: 12px;

  h4 {
    margin: 0 0 6px;
    font-size: 15px;
    font-weight: 600;
    line-height: 1.6;
    color: var(--el-text-color-primary);
  }

  p {
    margin: 0;
    font-size: 12px;
    line-height: 1.8;
    color: var(--el-text-color-secondary);
  }
}

.solve-result__status {
  display: grid;
  flex: 0 0 28px;
  height: 28px;
  font-size: 16px;
  font-weight: 600;
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
  border-radius: 50%;
  place-items: center;
}

.solve-result--warning .solve-result__status {
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
}

.solve-result__metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-top: 18px;

  > div {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 14px 16px;
    background: var(--el-bg-color-overlay);
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 8px;
  }

  strong {
    font-size: 24px;
    font-weight: 600;
    line-height: 1.3;
    color: var(--el-text-color-primary);
  }

  small {
    margin-left: 5px;
    font-size: 12px;
    font-weight: 400;
    color: var(--el-text-color-secondary);
  }

  span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  .is-pending {
    background: var(--el-color-warning-light-9);
    border-color: var(--el-color-warning-light-7);

    strong {
      color: var(--el-color-warning);
    }
  }
}

.solve-result__meta {
  margin: 14px 0 0;
  font-size: 12px;
  line-height: 1.8;
  color: var(--el-text-color-secondary);
}

.solve-diagnostics {
  margin-bottom: 16px;

  ul {
    display: grid;
    gap: 10px;
    padding: 0;
    margin: 0;
    list-style: none;
  }

  li {
    display: flex;
    align-items: flex-start;
    gap: 12px;
    padding: 14px 16px;
    background: var(--el-fill-color-extra-light);
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 8px;
  }

  p {
    margin: 0;
    font-size: 13px;
    line-height: 1.85;
    color: var(--el-text-color-regular);
    overflow-wrap: anywhere;
  }
}

.solve-diagnostics__heading {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-bottom: 12px;

  h4 {
    margin: 0;
    font-size: 14px;
    font-weight: 600;
    color: var(--el-text-color-primary);
  }

  > span {
    padding: 2px 7px;
    font-size: 11px;
    color: var(--el-text-color-secondary);
    background: var(--el-fill-color);
    border-radius: 5px;
  }
}

.solve-diagnostics__label {
  flex-shrink: 0;
  padding: 3px 8px;
  font-size: 11px;
  line-height: 1.6;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 5px;
}

.solve-result__tip {
  padding-left: 12px;
  margin: 0 0 16px;
  font-size: 12px;
  line-height: 1.8;
  color: var(--el-text-color-secondary);
  border-left: 2px solid var(--el-border-color);
}

@media (max-width: 640px) {
  .solve-result__metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .solve-diagnostics li {
    flex-direction: column;
    gap: 8px;
  }
}

.timetable-page {
  min-height: calc(100vh - 110px);
}

.toolbar,
.view-toolbar,
.content-grid {
  display: flex;
  gap: 12px;
}

.toolbar {
  flex-wrap: wrap;
  height: auto;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  padding: 16px;
  margin-bottom: 12px;
  background: var(--el-bg-color);
  border-radius: 8px;
}

.toolbar-main,
.toolbar-actions,
.view-toolbar {
  display: flex;
  flex-wrap: wrap;
  min-width: 0;
  max-width: 100%;
  gap: 8px;
  align-items: center;
}

.toolbar-main {
  flex: 1 1 480px;
}

.toolbar-actions {
  margin-left: auto;
}

.plan-select {
  flex: 1 1 280px;
  width: 360px;
  min-width: 0;
  max-width: 480px;
}

.toolbar,
.view-toolbar {
  :deep(.el-button + .el-button) {
    margin-left: 0;
  }
}

.publication-block {
  flex-basis: 100%;
  margin: 0;
  font-size: 12px;
  color: var(--el-color-warning);
  overflow-wrap: anywhere;
}

.delete-plan-action {
  color: var(--el-color-danger);
}

.content-grid {
  align-items: flex-start;
  min-width: 0;
}

.offering-panel {
  flex: 0 0 280px;
  padding: 16px;
  background: var(--el-bg-color);
  border-radius: 8px;
}

.panel-title {
  margin-bottom: 12px;
  font-weight: 600;
}

.offering-list {
  max-height: calc(100vh - 310px);
  overflow: auto;
}

.offering-item {
  padding: 12px;
  margin-bottom: 10px;
  background: var(--el-fill-color-light);
  border-left: 3px solid var(--el-color-warning);
  border-radius: 5px;

  &.completed {
    border-left-color: var(--el-color-success);
  }
}

.offering-name {
  font-weight: 600;
}

.offering-class,
.offering-periods {
  margin: 4px 0 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.schedule-panel {
  flex: 1;
  min-width: 0;
  padding: 16px;
  background: var(--el-bg-color);
  border-radius: 8px;
}

.view-toolbar {
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.resource-select {
  width: 260px;
  max-width: 100%;
}

@media (max-width: 1200px) {
  .offering-panel {
    flex-basis: 220px;
  }
}

@media (max-width: 760px) {
  .toolbar-main {
    flex-basis: 100%;
  }

  .toolbar-actions {
    margin-left: 0;
  }

  .plan-select {
    flex-basis: 100%;
    width: 100%;
    max-width: 100%;
  }

  .content-grid {
    flex-direction: column;
  }

  .offering-panel,
  .schedule-panel {
    box-sizing: border-box;
    flex: none;
    width: 100%;
  }

  .offering-list {
    max-height: 200px;
  }
}

.print-heading {
  margin-bottom: 14px;
  text-align: center;

  h2 {
    margin: 0;
    font-size: 20px;
  }

  p {
    margin: 5px 0 0;
    color: var(--el-text-color-secondary);
  }
}

.schedule-table-wrap {
  overflow: auto;
}

.schedule-table {
  width: 100%;
  min-width: 920px;
  table-layout: fixed;
  border-collapse: collapse;

  th,
  td {
    height: 92px;
    padding: 6px;
    vertical-align: middle;
    border: 1px solid var(--el-border-color);
  }

  thead th {
    height: 44px;
    color: #fff;
    background: #2f75b5;
  }

  .slot-cell {
    width: 120px;
    height: 64px;
    background: var(--el-fill-color-light);
  }

  .break-cell {
    height: 46px;
    color: #7c5b18;
    text-align: center;
    background: #fff7df;

    span {
      margin-left: 10px;
      font-size: 12px;
      font-weight: 400;
      color: #9a7a3c;
    }
  }

  td.clickable:hover {
    cursor: pointer;
    background: var(--el-color-primary-light-9);
  }
}

.fixed-activity {
  background: #e2f0d9;
}

.fixed-text {
  font-size: 12px;
  font-weight: 600;
  color: #3f6212;
  text-align: center;
}

.course-block {
  display: flex;
  flex-direction: column;
  width: 100%;
  padding: 7px;
  margin: 2px 0;
  color: #0f3d68;
  text-align: left;
  cursor: pointer;
  background: #eaf3fb;
  border: 1px solid #a9cce8;
  border-radius: 5px;

  span,
  em {
    margin-top: 2px;
    font-size: 11px;
    font-style: normal;
  }

  em {
    color: #7c3aed;
  }

  &.joint {
    background: #f3e8ff;
    border-color: #c4b5fd;
  }
}

@media print {
  @page {
    size: a4 landscape;
    margin: 8mm;
  }

  .no-print,
  :deep(.el-overlay) {
    display: none !important;
  }

  .timetable-page,
  .schedule-panel,
  .schedule-table-wrap {
    padding: 0;
    overflow: visible;
    background: #fff;
  }

  .content-grid {
    display: block;
  }

  .schedule-table {
    min-width: 0;
    font-size: 10px;

    th,
    td {
      height: 55px;
      padding: 3px;
    }
  }

  .course-block {
    padding: 3px;
    color: #000;
    background: transparent;
    border: 0;
  }
}
</style>
