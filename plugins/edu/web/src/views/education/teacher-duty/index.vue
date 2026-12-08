<script setup lang="ts">
import { useMenuView } from "@/utils/menuView";
import {
  computed,
  nextTick,
  onMounted,
  onUnmounted,
  reactive,
  ref,
  watch
} from "vue";
import { ElMessageBox } from "element-plus";
import {
  Bell,
  Calendar,
  CircleCheck,
  Clock,
  DataAnalysis,
  Download,
  Location,
  Plus,
  Refresh,
  Setting,
  Upload,
  UploadFilled,
  UserFilled,
  View
} from "@element-plus/icons-vue";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http/index";
import HistoryCharts from "@plugins/edu/web/src/views/education/teacher-duty/HistoryCharts.vue";
import {
  addAccessRecord,
  downloadDutyAccessTemplate,
  exportDutyAccessRecords,
  dutyAccessPager,
  dutyRuleOrganizations,
  dutyDetailWarnings,
  dutyTeacherDirectory,
  dutyWarningPager,
  dutyWarningFilters,
  dutyWarningPending,
  dutyExpectedToday,
  dutyToday,
  dutyWarningTodayPending,
  dutyWarningTodayTotal,
  formatDate,
  formatMonth,
  getMonthlyStats,
  getTeacherDailyStats,
  handleDutyWarning,
  hydrateTeacherDuty,
  importDutyAccessFile,
  loadDutyAccessPage,
  loadDutyTeachers,
  loadDutyWarningsOf,
  loadDutyWarningsPage,
  loadMoreDutyTeachers,
  recomputeDutyRange,
  saveAccessPoint,
  saveDutyRule,
  teacherDutyState
} from "./mock";
import { hasPerms } from "@/utils/auth";
import { attendanceDistribution, matchesMonthlySummary } from "./monthlySummary";
import type {
  AccessPoint,
  AccessRecord,
  DailyDutyRecord,
  DutyRule,
  DutyWarning,
  TeacherMonthlyStat
} from "@plugins/edu/web/src/views/education/teacher-duty/types";

defineOptions({ name: "EduTeacherDuty" });

const activeTab = useMenuView("today", ["today","warnings","access","history"]);
/**
 * 「今天」用后端业务日期：本地时钟与服务器不一致时，用本地日期过滤日汇总会整页落空
 * （管理员账号看不到今日数据的一个诱因）。后端在 `/duty/dashboard` 下发 `today`。
 */
const today = computed(() => dutyToday.value);
const loading = ref(false);
/** 重算单独一个 loading：它是写操作，重复点击会让两个请求并发撞唯一索引。 */
const recomputing = ref(false);
/** 批量导入门禁打卡（模板下载 + 上传），权限 `education:duty:import`。 */
const canImportAccess = computed(() => hasPerms("education:duty:import"));
const exportingAccess = ref(false);
async function exportAccess() {
  exportingAccess.value = true;
  try {
    await exportDutyAccessRecords(accessFilters());
  } catch (error: any) {
    message(getHttpErrorMessage(error, "打卡流水导出失败"), { type: "error" });
  } finally {
    exportingAccess.value = false;
  }
}
/**
 * 重算要 `education:duty:recompute`（演示数据里只有教务处有）。
 * 之前按钮裸露在外，其它角色点了必然 403，页面看起来就是「点了没反应、数据还是空」。
 */
const canRecompute = computed(() => hasPerms("education:duty:recompute"));
const importVisible = ref(false);
const importFile = ref<File | null>(null);
const importUpdateExisting = ref(false);
const importing = ref(false);
const downloadingTemplate = ref(false);

const teacherMap = computed(() =>
  Object.fromEntries(teacherDutyState.teachers.map(item => [item.id, item]))
);
const pointMap = computed(() =>
  Object.fromEntries(teacherDutyState.points.map(item => [item.id, item]))
);
/** 导入提示：把可用点位编号与一个真实教师工号摆出来，省得拿设备编码去填「点位编号」。 */
const pointNoOptions = computed(() =>
  teacherDutyState.points.map(item => item.pointNo).filter(Boolean)
);
const teacherNoHint = computed(
  () =>
    teacherDutyState.teachers.find(item => item.employeeNo)?.employeeNo || "—"
);
/** 部门下拉：优先用 `/duty/teachers` 带回的**全量**部门（与分页无关），
 *  再退回已加载教师的部门。教师人数超过单页时不能靠教师列表反推选项。 */
const departments = computed(() => {
  if (dutyTeacherDirectory.departments.length)
    return dutyTeacherDirectory.departments;
  return Array.from(
    new Set(
      teacherDutyState.teachers
        .filter(item => item.active && item.department)
        .map(item => item.department)
    )
  );
});

/** 打卡录入的教师下拉：远程搜索 + 滚动到底加载下一页（真分页）。 */
const teacherSelectRef = ref();
const teacherOptions = computed(() =>
  dutyTeacherDirectory.items.filter(item => item.active)
);

async function onTeacherKeyword(keyword: string) {
  await loadDutyTeachers({ keyword: keyword?.trim() || "", page: 1 });
}

/** 下拉打开后给滚动容器挂「触底加载下一页」。 */
async function bindTeacherSelectScroll() {
  await nextTick();
  const wrap = teacherSelectRef.value?.$el?.querySelector?.(
    ".el-select-dropdown__wrap"
  ) as HTMLElement | null;
  if (!wrap || wrap.dataset.dutyMoreBound === "1") return;
  wrap.dataset.dutyMoreBound = "1";
  wrap.addEventListener("scroll", () => {
    if (
      wrap.scrollTop + wrap.clientHeight >= wrap.scrollHeight - 20 &&
      dutyTeacherDirectory.hasMore
    )
      void loadMoreDutyTeachers();
  });
}

/** 「今日在岗」是客户端分页（看板一次返回整月），预警 / 打卡流水走后端真分页。 */
const todayPage = ref(1);
const todayPageSize = ref(20);
const pagedTodayRows = computed(() => {
  const start = (todayPage.value - 1) * todayPageSize.value;
  return filteredTodayRows.value.slice(start, start + todayPageSize.value);
});

const todayQuery = reactive({ keyword: "", department: "", status: "" });
const warningQuery = reactive({
  date: "",
  keyword: "",
  department: "",
  type: "",
  status: ""
});
const accessQuery = reactive({
  date: today.value,
  keyword: "",
  pointId: "",
  method: "",
  direction: ""
});
function accessFilters() {
  const methods: Record<string, string> = {
    刷脸: "face",
    指纹: "fingerprint",
    刷卡: "card",
    手工: "manual"
  };
  return {
    date_from: accessQuery.date || undefined,
    date_to: accessQuery.date || undefined,
    keyword: accessQuery.keyword.trim() || undefined,
    point_id: accessQuery.pointId || undefined,
    method_code: methods[accessQuery.method],
    direction_code:
      accessQuery.direction === "进入"
        ? "enter"
        : accessQuery.direction === "离开"
          ? "leave"
          : undefined
  };
}
let accessFilterTimer: ReturnType<typeof setTimeout> | undefined;
watch(accessQuery, () => {
  if (accessFilterTimer) clearTimeout(accessFilterTimer);
  accessFilterTimer = setTimeout(() => {
    loadDutyAccessPage(1, dutyAccessPager.pageSize, accessFilters()).catch(
      error =>
        message(getHttpErrorMessage(error, "查询打卡流水失败"), {
          type: "error"
        })
    );
  }, 250);
});
onUnmounted(() => {
  if (accessFilterTimer) clearTimeout(accessFilterTimer);
});
const historyQuery = reactive({
  month: formatMonth(),
  orgId: "",
  keyword: ""
});

function teacherOf(id: string) {
  return teacherMap.value[id];
}

function pointOf(id: string) {
  return pointMap.value[id];
}

const filteredTodayRows = computed(() => {
  const keyword = todayQuery.keyword.trim().toLowerCase();
  return teacherDutyState.dailyRecords.filter(row => {
    const teacher = teacherOf(row.teacherId);
    return (
      row.date === today.value &&
      (!keyword ||
        `${teacher?.name || ""}${teacher?.employeeNo || ""}${teacher?.subject || ""}`
          .toLowerCase()
          .includes(keyword)) &&
      (!todayQuery.department ||
        teacher?.department === todayQuery.department) &&
      (!todayQuery.status || row.currentStatus === todayQuery.status)
    );
  });
});

const todaySummary = computed(() => {
  const rows = teacherDutyState.dailyRecords.filter(
    row => row.date === today.value
  );
  /**
   * 「应坐班教师」用后端实时口径（当天命中生效坐班规则的教师数）。
   * 不能数今日日汇总行数——日汇总只有「重算」之后才落库，当天没人重算就是 0；
   * 后端拿不到时再退回行数，保证旧版本接口也能正常显示。
   */
  const expected = dutyExpectedToday.value || rows.length;
  const active = rows.filter(row =>
    ["在岗", "迟到"].includes(row.currentStatus)
  ).length;
  const exception = rows.filter(row => row.currentStatus === "有效例外").length;
  const abnormal = rows.filter(row =>
    ["离岗", "未到岗", "早退", "迟到"].includes(row.currentStatus)
  ).length;
  // 预警是后端分页的，当前页只有一页：待核实数量用分页接口的 total（见 loadWarningCounts）
  const pending = dutyWarningTodayPending.value;
  return [
    {
      label: "应坐班教师",
      value: expected,
      suffix: "人",
      note: `全校 ${departments.value.length} 个教学部门`,
      tone: "blue",
      icon: UserFilled
    },
    {
      label: "当前在岗",
      value: active,
      suffix: "人",
      note: `有效例外 ${exception} 人`,
      tone: "green",
      icon: CircleCheck
    },
    {
      label: "今日异常",
      value: abnormal,
      suffix: "人",
      note: "含迟到、离岗、未到岗与早退",
      tone: "orange",
      icon: Bell
    },
    {
      label: "待核实预警",
      value: pending,
      suffix: "条",
      note: `今日共 ${dutyWarningTodayTotal.value} 条`,
      tone: "red",
      icon: Clock
    }
  ];
});

function warningFilters() {
  const types: Record<string, string> = {
    迟到: "late",
    未到岗: "absent",
    中途离岗: "temporary_leave",
    早退: "early_leave"
  };
  return {
    keyword: warningQuery.keyword.trim() || undefined,
    department_id: warningQuery.department || undefined,
    warning_type_code: types[warningQuery.type],
    status_code:
      warningQuery.status === "待核实"
        ? "pending"
        : warningQuery.status === "已处置"
          ? "handled"
          : undefined,
    date_from: warningQuery.date || undefined,
    date_to: warningQuery.date || undefined
  };
}
let warningFilterTimer: ReturnType<typeof setTimeout> | undefined;
watch(warningQuery, () => {
  if (warningFilterTimer) clearTimeout(warningFilterTimer);
  warningFilterTimer = setTimeout(() => {
    loadDutyWarningsPage(1, dutyWarningPager.pageSize, warningFilters()).catch(
      error =>
        message(getHttpErrorMessage(error, "查询异常预警失败"), {
          type: "error"
        })
    );
  }, 250);
});
onUnmounted(() => {
  if (warningFilterTimer) clearTimeout(warningFilterTimer);
});
const filteredWarnings = computed(() => teacherDutyState.warnings);

const filteredAccessRecords = computed(() =>
  [...teacherDutyState.accessRecords].sort((a, b) =>
    b.occurredAt.localeCompare(a.occurredAt)
  )
);

const statusTypes: Record<
  string,
  "success" | "warning" | "danger" | "info" | "primary"
> = {
  在岗: "success",
  已结束: "info",
  有效例外: "primary",
  迟到: "warning",
  离岗: "danger",
  未到岗: "danger",
  早退: "danger",
  正常: "success",
  未登记: "info"
};

const warningTypes: Record<string, "success" | "warning" | "danger" | "info"> =
  {
    待核实: "warning",
    已处置: "success",
    一般: "warning",
    重要: "danger"
  };

const detailVisible = ref(false);
const currentDaily = ref<DailyDutyRecord | null>(null);
const currentTeacherAccess = computed(() =>
  currentDaily.value
    ? [...teacherDutyState.accessRecords]
        .filter(
          row =>
            row.teacherId === currentDaily.value?.teacherId &&
            row.occurredAt.startsWith(currentDaily.value.date)
        )
        .sort((a, b) => a.occurredAt.localeCompare(b.occurredAt))
    : []
);
const currentException = computed(() =>
  currentDaily.value
    ? teacherDutyState.exceptions.find(
        item =>
          item.teacherId === currentDaily.value?.teacherId &&
          item.date === currentDaily.value?.date
      )
    : undefined
);
// 详情抽屉的预警单独按「教师 + 日期」查，不能从已分页的列表里 filter
const currentWarnings = computed(() => dutyDetailWarnings.value);

function openDailyDetail(row: Record<string, any>) {
  currentDaily.value = row as DailyDutyRecord;
  detailVisible.value = true;
  void loadDutyWarningsOf(String(row.teacherId || ""), String(row.date || ""));
}

const warningDialogVisible = ref(false);
const currentWarning = ref<DutyWarning | null>(null);
const warningForm = reactive({ conclusion: "", note: "" });
const conclusions = [
  "确认违规",
  "正常上课",
  "已请假/出差",
  "公务外出",
  "门禁漏打/设备异常",
  "误报"
];

function openWarningHandle(row: Record<string, any>) {
  currentWarning.value = row as DutyWarning;
  warningForm.conclusion = row.conclusion || "";
  warningForm.note = row.note || "";
  warningDialogVisible.value = true;
}

async function submitWarning() {
  if (!currentWarning.value || !warningForm.conclusion || !warningForm.note) {
    message("请选择处置结论并填写核实说明", { type: "warning" });
    return;
  }
  loading.value = true;
  try {
    await handleDutyWarning(currentWarning.value.id, warningForm);
    warningDialogVisible.value = false;
    message("预警已完成核实处置", { type: "success" });
  } catch (error: any) {
    message(`预警处置失败：${getHttpErrorMessage(error, "请稍后重试")}`, {
      type: "error"
    });
  } finally {
    loading.value = false;
  }
}

const accessDialogVisible = ref(false);
const accessForm = reactive<{
  teacherId: string;
  pointId: string;
  occurredAt: string;
  direction: AccessRecord["direction"];
  method: AccessRecord["method"];
  result: AccessRecord["result"];
  note: string;
}>({
  teacherId: "",
  pointId: "P001",
  occurredAt: "",
  direction: "进入",
  method: "刷脸",
  result: "成功",
  note: ""
});

function currentDateTime() {
  const date = new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${formatDate(date)} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function openAccessForm() {
  Object.assign(accessForm, {
    teacherId: "",
    pointId:
      teacherDutyState.points.find(item => item.status === "启用")?.id || "",
    occurredAt: currentDateTime(),
    direction: "进入",
    method: "刷脸",
    result: "成功",
    note: ""
  });
  // 教师下拉回到第一页（教师人数超过单页，下拉走远程分页）
  void loadDutyTeachers({ keyword: "", page: 1 });
  accessDialogVisible.value = true;
}

async function submitAccessRecord() {
  if (!accessForm.teacherId || !accessForm.pointId || !accessForm.occurredAt) {
    message("请完整填写教师、门禁点位和打卡时间", { type: "warning" });
    return;
  }
  loading.value = true;
  try {
    await addAccessRecord({
      ...accessForm,
      // 后端 `confidence` 是整数百分比，别传 98.8 这类小数
      confidence: accessForm.method === "刷脸" ? 99 : undefined
    });
    accessDialogVisible.value = false;
    message("打卡记录已写入，可重算日汇总与预警", { type: "success" });
  } catch (error: any) {
    message(`打卡记录写入失败：${getHttpErrorMessage(error, "请稍后重试")}`, {
      type: "error"
    });
  } finally {
    loading.value = false;
  }
}

const ruleDrawerVisible = ref(false);
const ruleForm = reactive<DutyRule>({ ...teacherDutyState.rule });

function openRuleDrawer() {
  Object.assign(ruleForm, teacherDutyState.rule);
  ruleDrawerVisible.value = true;
}

async function submitRule() {
  if (
    !ruleForm.orgId ||
    !ruleForm.startTime ||
    !ruleForm.endTime ||
    !ruleForm.lateTime ||
    !ruleForm.absentTime ||
    !ruleForm.earlyLeaveTime
  ) {
    message("请选择所属学校并完整配置坐班与预警时间（含早退判定时间）", {
      type: "warning"
    });
    return;
  }
  if (ruleForm.allowedLeaveMinutes < 1) {
    message("允许离岗时长至少为 1 分钟", { type: "warning" });
    return;
  }
  loading.value = true;
  try {
    await saveDutyRule(ruleForm);
    ruleDrawerVisible.value = false;
    message("坐班规则已保存，仅影响后续判定", { type: "success" });
  } catch (error: any) {
    message(`坐班规则保存失败：${getHttpErrorMessage(error, "请稍后重试")}`, {
      type: "error"
    });
  } finally {
    loading.value = false;
  }
}

const pointDrawerVisible = ref(false);
const pointDialogVisible = ref(false);
const pointForm = reactive<AccessPoint>({
  id: "",
  pointNo: "",
  name: "",
  type: "校门",
  deviceCode: "",
  area: "",
  status: "启用",
  remark: ""
});

function openPointForm(row?: Record<string, any>) {
  Object.assign(pointForm, {
    id: row?.id || "",
    pointNo: row?.pointNo || "",
    name: row?.name || "",
    type: row?.type || "校门",
    deviceCode: row?.deviceCode || "",
    area: row?.area || "",
    status: row?.status || "启用",
    remark: row?.remark || ""
  });
  pointDialogVisible.value = true;
}

async function submitPoint() {
  if (!pointForm.name || !pointForm.deviceCode || !pointForm.area) {
    message("请完整填写点位名称、设备编号和所属区域", { type: "warning" });
    return;
  }
  const duplicate = teacherDutyState.points.find(
    item => item.deviceCode === pointForm.deviceCode && item.id !== pointForm.id
  );
  if (duplicate) {
    message("设备编号已存在", { type: "warning" });
    return;
  }
  loading.value = true;
  try {
    await saveAccessPoint(pointForm);
    pointDialogVisible.value = false;
    message("门禁点位已保存", { type: "success" });
  } catch (error: any) {
    message(`门禁点位保存失败：${getHttpErrorMessage(error, "请稍后重试")}`, {
      type: "error"
    });
  } finally {
    loading.value = false;
  }
}

/** 重新从服务端加载（原「重置演示数据」：接线真实后端后语义变为回源刷新）。 */
async function reloadFromServer() {
  await ElMessageBox.confirm(
    "将重新从服务端加载坐班规则、门禁点位、打卡流水与日汇总，确定继续吗？",
    "重新加载坐班数据",
    {
      confirmButtonClass: "app-button-warning",
      type: "warning",
      confirmButtonText: "确认加载"
    }
  );
  await loadTeacherDuty();
  message("坐班数据已从服务端重新加载", { type: "success" });
}

/** 重算本月坐班日汇总与预警（后端幂等，已处置的预警不会被覆盖）。 */
async function recomputeCurrentMonth() {
  if (recomputing.value) return;
  const month = historyQuery.month;
  await ElMessageBox.confirm(
    `将按坐班规则重算 ${month} 的日汇总与离岗预警，确定继续吗？`,
    "重算日汇总与预警",
    {
      confirmButtonClass: "app-button-warning",
      type: "warning",
      confirmButtonText: "确认重算"
    }
  );
  recomputing.value = true;
  loading.value = true;
  try {
    // 业务日期以后端为准，且与 `today` 计算属性同名会遮蔽，这里单独取名
    const businessDay = today.value;
    const dateTo = businessDay.startsWith(month) ? businessDay : `${month}-28`;
    const result = await recomputeDutyRange(`${month}-01`, dateTo);
    await loadTeacherDuty();
    if (!result?.daily_written) {
      message(
        `未生成日汇总：${result?.teachers ?? 0} 位教师，${result?.skipped_no_rule ?? 0} 个教师工作日未匹配生效规则，${result?.skipped_weekend ?? 0} 个周末教师日跳过。请检查规则所属学校、适用部门及生效日期。`,
        { type: "warning" }
      );
      return;
    }
    message(
      `重算完成：日汇总 ${result?.daily_written ?? 0} 条，预警 ${
        result?.warnings_written ?? 0
      } 条`,
      { type: "success" }
    );
  } catch (error: any) {
    message(`重算失败：${getHttpErrorMessage(error, "请稍后重试")}`, {
      type: "error"
    });
  } finally {
    loading.value = false;
    recomputing.value = false;
  }
}

/** 下载门禁打卡导入模板（列由后端固定，勿自造表头）。 */
async function downloadAccessTemplate() {
  downloadingTemplate.value = true;
  try {
    await downloadDutyAccessTemplate();
  } catch (error: any) {
    message(`模板下载失败：${getHttpErrorMessage(error, "请稍后重试")}`, {
      type: "error"
    });
  } finally {
    downloadingTemplate.value = false;
  }
}

function onImportFileChange(uploadFile: any) {
  const raw = uploadFile?.raw as File | undefined;
  if (!raw) return;
  if (!/\.(xlsx|csv)$/i.test(raw.name)) {
    message("请选择 .xlsx 或 .csv 文件", { type: "warning" });
    return;
  }
  importFile.value = raw;
}

/** el-upload `limit=1` 时再次选文件会走 exceed：把新文件直接替换进去，而不是静默忽略。 */
function onImportExceed(files: File[]) {
  if (files?.length) onImportFileChange({ raw: files[0] });
}

/** 提交导入：后端按外部流水号幂等，重复行计入 `skipped`。 */
async function submitAccessImport() {
  if (!importFile.value || importing.value) return;
  importing.value = true;
  try {
    const result = await importDutyAccessFile(
      importFile.value,
      importUpdateExisting.value
    );
    await loadTeacherDuty();
    message(
      `导入完成：共解析 ${result?.total_rows ?? 0} 行，写入 ${
        result?.created ?? 0
      } 条，更正 ${result?.updated ?? 0} 条，跳过重复 ${result?.skipped ?? 0} 条`,
      { type: "success" }
    );
    const changed =
      result?.duplicate_details?.filter(item => item.changed) || [];
    if (changed.length) {
      message(
        changed
          .map(
            item =>
              `${item.external_no}：已有 ${item.existing_time}，本次 ${item.incoming_time}`
          )
          .join("；") + "。如需更正原记录，请勾选允许更正后重新导入。",
        { type: "warning", duration: 10000 }
      );
      return;
    }
    importVisible.value = false;
    importFile.value = null;
    importUpdateExisting.value = false;
  } catch (error: any) {
    message(`导入失败：${getHttpErrorMessage(error, "请检查文件内容")}`, {
      type: "error",
      duration: 6000,
      showClose: true
    });
  } finally {
    importing.value = false;
  }
}

const allMonthlyStats = computed(() => getMonthlyStats(historyQuery.month));
const filteredMonthlyStats = computed(() => {
  const keyword = historyQuery.keyword.trim().toLowerCase();
  return allMonthlyStats.value.filter(row => {
    const teacher = teacherOf(row.teacherId);
    return (
      (!historyQuery.orgId || teacher?.orgId === historyQuery.orgId) &&
      (!keyword ||
        `${teacher?.name || ""}${teacher?.employeeNo || ""}${teacher?.subject || ""}`
          .toLowerCase()
          .includes(keyword))
    );
  });
});

const monthlyPage = ref(1);
const monthlyPageSize = ref(20);
const monthlyListQuery = reactive({ status: "", rate: "" });
const monthlyRows = computed(() =>
  filteredMonthlyStats.value.filter(row => matchesMonthlySummary(row, monthlyListQuery))
);
watch(
  () => [historyQuery.month, historyQuery.orgId, historyQuery.keyword,
    monthlyListQuery.status, monthlyListQuery.rate, monthlyPageSize.value],
  () => { monthlyPage.value = 1; }
);
watch(() => monthlyRows.value.length, total => {
  monthlyPage.value = Math.min(monthlyPage.value, Math.max(1, Math.ceil(total / monthlyPageSize.value)));
});
function searchMonthlySummary() {
  monthlyPage.value = 1;
}
function resetMonthlySummary() {
  Object.assign(monthlyListQuery, { status: "", rate: "" });
  monthlyPage.value = 1;
}

const historyMetrics = computed(() => {
  const rows = filteredMonthlyStats.value;
  const abnormal = rows.reduce(
    (sum, row) =>
      sum +
      row.lateCount +
      row.absentCount +
      row.temporaryLeaveCount +
      row.earlyLeaveCount,
    0
  );
  const averageRate = rows.length
    ? Number(
        (
          rows.reduce((sum, row) => sum + row.attendanceRate, 0) / rows.length
        ).toFixed(1)
      )
    : 0;
  return [
    {
      label: "统计教师",
      value: rows.length,
      suffix: "人",
      note: "当前筛选范围",
      tone: "blue",
      icon: UserFilled
    },
    {
      label: "平均在岗率",
      value: averageRate,
      suffix: "%",
      note: "正常与有效例外计入",
      tone: "green",
      icon: DataAnalysis
    },
    {
      label: "累计异常",
      value: abnormal,
      suffix: "次",
      note: "四类规则触发合计",
      tone: "orange",
      icon: Bell
    },
    {
      label: "累计离岗",
      value: rows.reduce((sum, row) => sum + row.leaveMinutes, 0),
      suffix: "分钟",
      note: "含规则内短时离岗",
      tone: "purple",
      icon: Clock
    }
  ];
});

const trendData = computed(() => {
  const map = new Map<
    string,
    { date: string; normal: number; abnormal: number }
  >();
  filteredMonthlyStats.value.forEach(stat => {
    getTeacherDailyStats(stat.teacherId, historyQuery.month).forEach(row => {
      const item = map.get(row.date) || {
        date: row.date,
        normal: 0,
        abnormal: 0
      };
      if (["正常", "有效例外"].includes(row.status)) item.normal += 1;
      else item.abnormal += 1;
      map.set(row.date, item);
    });
  });
  return Array.from(map.values()).sort((a, b) => a.date.localeCompare(b.date));
});

const warningDistribution = computed(() => {
  const rows = filteredMonthlyStats.value;
  return [
    { name: "迟到", value: rows.reduce((sum, row) => sum + row.lateCount, 0) },
    {
      name: "未到岗",
      value: rows.reduce((sum, row) => sum + row.absentCount, 0)
    },
    {
      name: "中途离岗",
      value: rows.reduce((sum, row) => sum + row.temporaryLeaveCount, 0)
    },
    {
      name: "早退",
      value: rows.reduce((sum, row) => sum + row.earlyLeaveCount, 0)
    }
  ];
});

const attendanceRateDistribution = computed(() => attendanceDistribution(filteredMonthlyStats.value));

function organizationName(orgId?: string) {
  return dutyRuleOrganizations.find(item => item.id === orgId)?.org_name || "—";
}

const historyDrawerVisible = ref(false);
const currentMonthly = ref<TeacherMonthlyStat | null>(null);
const currentMonthDaily = computed(() =>
  currentMonthly.value
    ? getTeacherDailyStats(
        currentMonthly.value.teacherId,
        currentMonthly.value.month
      )
    : []
);

function openHistoryDetail(row: Record<string, any>) {
  currentMonthly.value = row as TeacherMonthlyStat;
  historyDrawerVisible.value = true;
}

/** 真实后端数据加载（P1-3 · S-4）：坐班规则 / 门禁点位 / 打卡流水 / 日汇总 / 预警全部来自接口。 */
async function loadTeacherDuty(month?: string) {
  loading.value = true;
  try {
    for (const key of Object.keys(dutyWarningFilters))
      delete dutyWarningFilters[key];
    Object.assign(dutyWarningFilters, warningFilters());
    await hydrateTeacherDuty(month || historyQuery.month);
    await loadDutyAccessPage(1, dutyAccessPager.pageSize, accessFilters());
    Object.assign(ruleForm, teacherDutyState.rule);
  } catch (error: any) {
    message(
      `坐班数据加载失败：${getHttpErrorMessage(error, "请检查后端服务与坐班权限")}`,
      { type: "error" }
    );
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  loadTeacherDuty();
});
function searchList() {
  todayPage.value = 1;
  return loadTeacherDuty();
}

function resetList() {
  Object.assign(todayQuery, { keyword: "", department: "", status: "" });
  return searchList();
}

function searchList1() {
  if (warningFilterTimer) clearTimeout(warningFilterTimer);
  return loadDutyWarningsPage(1, dutyWarningPager.pageSize, warningFilters());
}

function resetList1() {
  Object.assign(warningQuery, {
    date: "",
    keyword: "",
    department: "",
    type: "",
    status: ""
  });
  return searchList1();
}

function searchList2() {
  if (accessFilterTimer) clearTimeout(accessFilterTimer);
  return loadDutyAccessPage(1, dutyAccessPager.pageSize, accessFilters());
}

function resetList2() {
  Object.assign(accessQuery, {
    date: today.value,
    keyword: "",
    pointId: "",
    method: "",
    direction: ""
  });
  return searchList2();
}

function searchList3() {
  monthlyPage.value = 1;
  return loadTeacherDuty(historyQuery.month);
}

function resetList3() {
  resetMonthlySummary();
  Object.assign(historyQuery, {
    month: formatMonth(),
    orgId: "",
    keyword: ""
  });
  return searchList3();
}
</script>

<template>
  <ReListPresentation>
  <div v-loading="loading" class="teacher-duty-page list-page list-presentation-container">
    <section class="list-section">
      <ReMenuViews v-model="activeTab" class="duty-tabs list-tabs">
        <section class="rule-strip">
          <div class="rule-strip__icon"><Clock /></div>
          <div>
            <strong>当前坐班规则</strong>
            <span>
              工作日 {{ teacherDutyState.rule.startTime }}—{{
                teacherDutyState.rule.endTime
              }}，{{ teacherDutyState.rule.absentTime }} 未到岗预警，中途离岗超过
              {{ teacherDutyState.rule.allowedLeaveMinutes }} 分钟预警
            </span>
          </div>
          <el-button data-action="edit" link type="primary" @click="openRuleDrawer"
            >调整规则</el-button
          >
        </section>

        <el-tab-pane name="today">
          <template #label
            ><span class="tab-label"><View />今日监管</span></template
          >
          <ReListHeading data-list-key="index-0">
            <template #title>今日监管</template>
          </ReListHeading>
<div class="metric-grid list-page-summary">
            <article
              v-for="item in todaySummary"
              :key="item.label"
              class="metric-card"
              :class="`metric-card--${item.tone}`"
            >
              <div class="metric-card__icon"><component :is="item.icon" /></div>
              <div>
                <span>{{ item.label }}</span>
                <strong
                  >{{ item.value }}<small>{{ item.suffix }}</small></strong
                >
                <p>{{ item.note }}</p>
              </div>
            </article>
          </div>


          <section class="list-query-panel">
            <div class="toolbar list-filters">
              <div class="toolbar__filters">
                <el-input
                  v-model="todayQuery.keyword"
                  clearable
                  placeholder="请输入教师姓名、工号或任教学科"
                  style="width: 260px"
                />
                <el-select
                  v-model="todayQuery.department"
                  clearable
                  placeholder="请选择部门"
                  style="width: 160px"
                >
                  <el-option
                    v-for="item in departments"
                    :key="item"
                    :label="item"
                    :value="item"
                  />
                </el-select>
                <el-select
                  v-model="todayQuery.status"
                  clearable
                  placeholder="请选择状态"
                  style="width: 140px"
                >
                  <el-option
                    v-for="item in [
                      '在岗',
                      '迟到',
                      '离岗',
                      '未到岗',
                      '早退',
                      '有效例外',
                    ]"
                    :key="item"
                    :label="item"
                    :value="item"
                  />
                </el-select>
              <div class="list-query-actions">
                <el-button data-list-query="search" type="primary" @click="searchList"
                  >查询</el-button
                >
                <el-button data-list-query="reset" @click="resetList">重置</el-button>
              </div>
</div>
              <div class="business-date"><Calendar />业务日期：{{ today }}</div>
            </div>

            <ReListTable
              :list-heading="false"
              list-key="index-0"
              :list-local-data="filteredTodayRows"
              :list-page="todayPage"
              :list-page-size="todayPageSize"
              @sort-change="todayPage = 1"
              :data="pagedTodayRows"
              stripe
            >
              <el-table-column
                prop="teacherId"
                label="教师"
                min-width="150"
                fixed
              >
                <template #default="{ row }">
                  <div class="teacher-cell">
                    <span class="teacher-avatar">{{
                      teacherOf(row.teacherId)?.name.slice(-1)
                    }}</span>
                    <div>
                      <strong>{{ teacherOf(row.teacherId)?.name }}</strong
                      ><small>{{ teacherOf(row.teacherId)?.employeeNo }}</small>
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column prop="teacherId" label="部门" min-width="125">
                <template #default="{ row }">{{
                  teacherOf(row.teacherId)?.department
                }}</template>
              </el-table-column>
              <el-table-column prop="schedule" label="坐班时段" width="120" />
              <el-table-column
                prop="firstArrival"
                label="首次到岗"
                width="100"
                align="center"
              />
              <el-table-column
                prop="currentStatus"
                label="当前状态"
                width="105"
                align="center"
              >
                <template #default="{ row }"
                  ><el-tag
                    :type="statusTypes[row.currentStatus]"
                    effect="light"
                    >{{ row.currentStatus }}</el-tag
                  ></template
                >
              </el-table-column>
              <el-table-column
                prop="currentLocation"
                label="当前位置"
                min-width="125"
              >
                <template #default="{ row }"
                  ><span
                    :class="{
                      'danger-text': ['离岗', '未到岗', '早退'].includes(
                        row.currentStatus,
                      ),
                    }"
                    >{{ row.currentLocation }}</span
                  ></template
                >
              </el-table-column>
              <el-table-column
                prop="latestAccessLabel"
                label="最近门禁"
                min-width="190"
              >
                <template #default="{ row }"
                  ><div class="access-cell">
                    <span>{{ row.latestAccessLabel }}</span
                    ><small v-if="row.latestAccessAt !== '—'">{{
                      row.latestAccessAt
                    }}</small>
                  </div></template
                >
              </el-table-column>
              <el-table-column
                prop="totalLeaveMinutes"
                label="累计离岗"
                width="105"
                align="center"
              >
                <template #default="{ row }">{{
                  row.totalLeaveMinutes ? `${row.totalLeaveMinutes} 分钟` : "—"
                }}</template>
              </el-table-column>
              <el-table-column
                prop="alertCount"
                label="异常"
                width="96"
                align="center"
              >
                <template #default="{ row }">
                  <el-tag
                    v-if="row.alertCount"
                    type="danger"
                    effect="plain"
                    size="small"
                    class="alert-count-tag"
                  >
                    {{ row.alertCount }} 条
                  </el-tag>
                  <span v-else class="empty-value">—</span>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="90" fixed="right">
                <template #default="{ row }"
                  ><el-button data-action="view" link type="primary" @click="openDailyDetail(row)"
                    >详情</el-button
                  ></template
                >
              </el-table-column>

              <template #list-actions
                ><div class="hero-actions">
                  <el-button data-action="neutral" :icon="Setting" @click="openRuleDrawer"
                    >规则设置</el-button
                  >
                  <el-button data-action="primary" :icon="Refresh" @click="reloadFromServer"
                    >刷新记录</el-button
                  >
                </div></template
              >

              <template #list-pagination
                ><div class="list-pager">
                  <ReListPagination
                    v-model:current-page="todayPage"
                    v-model:page-size="todayPageSize"
                    :total="filteredTodayRows.length"
                  /></div
              ></template>
            </ReListTable>
          </section>
        </el-tab-pane>

        <el-tab-pane name="warnings">
          <template #label
            ><span class="tab-label"
              ><Bell />异常预警<el-badge
                :value="dutyWarningPending"
                :hidden="!dutyWarningPending" /></span
          ></template>
          <ReListHeading data-list-key="index-1">
            <template #title>异常预警</template>
          </ReListHeading>
          <section class="list-query-panel">
            <div class="toolbar list-filters">
              <div class="toolbar__filters">
                <el-date-picker
                  v-model="warningQuery.date"
                  type="date"
                  value-format="YYYY-MM-DD"
                  clearable
                  placeholder="请选择预警日期"
                  style="width: 150px"
                />
                <el-input
                  v-model="warningQuery.keyword"
                  clearable
                  placeholder="请输入预警编号、教师或证据"
                  style="width: 250px"
                />
                <el-select
                  v-model="warningQuery.department"
                  clearable
                  placeholder="请选择部门"
                  style="width: 155px"
                >
                  <el-option
                    v-for="item in dutyTeacherDirectory.departmentOptions"
                    :key="item.id"
                    :label="item.name"
                    :value="item.id"
                  />
                </el-select>
                <el-select
                  v-model="warningQuery.type"
                  clearable
                  placeholder="请选择类型"
                  style="width: 140px"
                >
                  <el-option
                    v-for="item in ['迟到', '未到岗', '中途离岗', '早退']"
                    :key="item"
                    :label="item"
                    :value="item"
                  />
                </el-select>
                <el-select
                  v-model="warningQuery.status"
                  clearable
                  placeholder="请选择处置状态"
                  style="width: 130px"
                >
                  <el-option label="待核实" value="待核实" /><el-option
                    label="已处置"
                    value="已处置"
                  />
                </el-select>
              <div class="list-query-actions">
                <el-button data-list-query="search" type="primary" @click="searchList1"
                  >查询</el-button
                >
                <el-button data-list-query="reset" @click="resetList1">重置</el-button>
              </div>
</div>
            </div>
            <ReListTable
              :list-heading="false"
              list-key="index-1"
              :list-refresh="() => loadDutyWarningsPage()"
              :data="filteredWarnings"
              stripe
            >
              <el-table-column
                prop="warningNo"
                label="预警编号"
                width="145"
                fixed
              />
              <el-table-column prop="teacherId" label="教师" width="130">
                <template #default="{ row }"
                  ><strong>{{ teacherOf(row.teacherId)?.name }}</strong
                  ><small class="block-subtext">{{
                    teacherOf(row.teacherId)?.department
                  }}</small></template
                >
              </el-table-column>
              <el-table-column prop="type" label="类型" width="105" align="center"
                ><template #default="{ row }"
                  ><el-tag
                    :type="row.severity === '重要' ? 'danger' : 'warning'"
                    effect="plain"
                    >{{ row.type }}</el-tag
                  ></template
                ></el-table-column
              >
              <el-table-column prop="triggeredAt" label="触发时间" width="155" />
              <el-table-column
                prop="durationMinutes"
                label="时长"
                width="90"
                align="center"
                ><template #default="{ row }">{{
                  row.durationMinutes ? `${row.durationMinutes} 分钟` : "—"
                }}</template></el-table-column
              >
              <el-table-column
                prop="evidence"
                label="触发证据"
                min-width="260"
                show-overflow-tooltip
              />
              <el-table-column
                prop="status"
                label="状态"
                width="95"
                align="center"
                ><template #default="{ row }"
                  ><el-tag :type="warningTypes[row.status]">{{
                    row.status
                  }}</el-tag></template
                ></el-table-column
              >
              <el-table-column prop="conclusion" label="处置结果" min-width="160"
                ><template #default="{ row }"
                  >{{ row.conclusion || "—"
                  }}<small v-if="row.handler" class="block-subtext"
                    >{{ row.handler }} · {{ row.handledAt }}</small
                  ></template
                ></el-table-column
              >
              <el-table-column label="操作" width="95" fixed="right"
                ><template #default="{ row }"
                  ><el-button
                    data-action="view"
                    link
                    type="primary"
                    @click="openWarningHandle(row)"
                    >{{
                      row.status === "待核实" ? "核实处置" : "查看"
                    }}</el-button
                  ></template
                ></el-table-column
              >

              <template #list-actions
                ><div class="hero-actions">
                  <el-button data-action="primary" :icon="Refresh" @click="reloadFromServer"
                    >刷新记录</el-button
                  >
                  <el-button
                    data-action="warning"
                    v-if="canRecompute"
                    type="primary"
                    :icon="Clock"
                    :loading="recomputing"
                    :disabled="recomputing"
                    @click="recomputeCurrentMonth"
                    >重算日汇总与预警</el-button
                  >
                </div></template
              >

              <template #list-pagination
                ><div class="list-pager">
                  <ReListPagination
                    v-model:current-page="dutyWarningPager.page"
                    v-model:page-size="dutyWarningPager.pageSize"
                    :total="dutyWarningPager.total"
                    @current-change="(page) => loadDutyWarningsPage(page)"
                    @size-change="(size) => loadDutyWarningsPage(1, size)"
                  /></div
              ></template>
            </ReListTable>
          </section>
        </el-tab-pane>

        <el-tab-pane name="access">
          <template #label
            ><span class="tab-label"><Location />打卡流水</span></template
          >
          <ReListHeading data-list-key="index-2">
            <template #title>打卡流水</template>
          </ReListHeading>
          <section class="list-query-panel">
            <div class="toolbar list-filters">
              <div class="toolbar__filters">
                <el-date-picker
                  v-model="accessQuery.date"
                  type="date"
                  value-format="YYYY-MM-DD"
                  placeholder="请选择日期"
                  style="width: 150px"
                />
                <el-input
                  v-model="accessQuery.keyword"
                  clearable
                  placeholder="请输入教师姓名或工号"
                  style="width: 210px"
                />
                <el-select
                  v-model="accessQuery.pointId"
                  clearable
                  placeholder="请选择门禁"
                  style="width: 180px"
                  ><el-option
                    v-for="item in teacherDutyState.points"
                    :key="item.id"
                    :label="item.name"
                    :value="item.id"
                /></el-select>
                <el-select
                  v-model="accessQuery.method"
                  clearable
                  placeholder="请选择打卡方式"
                  style="width: 120px"
                  ><el-option label="刷脸" value="刷脸" /><el-option
                    label="指纹"
                    value="指纹" /><el-option
                    label="刷卡"
                    value="刷卡" /><el-option label="手工" value="手工"
                /></el-select>
                <el-select
                  v-model="accessQuery.direction"
                  clearable
                  placeholder="请选择进出方向"
                  style="width: 120px"
                  ><el-option label="进入" value="进入" /><el-option
                    label="离开"
                    value="离开"
                /></el-select>
              <div class="list-query-actions">
                <el-button data-list-query="search" type="primary" @click="searchList2"
                  >查询</el-button
                >
                <el-button data-list-query="reset" @click="resetList2">重置</el-button>
              </div>
</div>
            </div>
            <ReListTable
              :list-heading="false"
              list-key="index-2"
              :list-refresh="() => loadDutyAccessPage()"
              :data="filteredAccessRecords"
              stripe
            >
              <el-table-column
                prop="occurredAt"
                label="打卡时间"
                width="165"
                fixed
              />
              <el-table-column prop="teacherId" label="教师" min-width="150"
                ><template #default="{ row }"
                  ><strong>{{ teacherOf(row.teacherId)?.name }}</strong
                  ><small class="inline-subtext">{{
                    teacherOf(row.teacherId)?.employeeNo
                  }}</small></template
                ></el-table-column
              >
              <el-table-column prop="pointId" label="门禁点位" min-width="170"
                ><template #default="{ row }"
                  >{{ pointOf(row.pointId)?.name || "已停用点位"
                  }}<small class="block-subtext">{{
                    pointOf(row.pointId)?.deviceCode
                  }}</small></template
                ></el-table-column
              >
              <el-table-column
                prop="direction"
                label="方向"
                width="80"
                align="center"
                ><template #default="{ row }"
                  ><el-tag
                    :type="row.direction === '进入' ? 'success' : 'info'"
                    effect="plain"
                    >{{ row.direction }}</el-tag
                  ></template
                ></el-table-column
              >
              <el-table-column
                prop="method"
                label="方式"
                width="85"
                align="center"
              />
              <el-table-column
                prop="result"
                label="识别结果"
                width="100"
                align="center"
                ><template #default="{ row }"
                  ><el-tag :type="row.result === '成功' ? 'success' : 'danger'">{{
                    row.result
                  }}</el-tag></template
                ></el-table-column
              >
              <el-table-column
                prop="confidence"
                label="可信度"
                width="90"
                align="center"
                ><template #default="{ row }">{{
                  row.confidence ? `${row.confidence}%` : "—"
                }}</template></el-table-column
              >
              <el-table-column
                prop="note"
                label="备注"
                min-width="180"
                show-overflow-tooltip
              />

              <template #list-actions
                ><div class="hero-actions">
                  <el-button data-action="neutral" :icon="Location" @click="pointDrawerVisible = true">
                    门禁点位
                  </el-button>
                  <el-button data-action="primary" :icon="Refresh" @click="reloadFromServer"
                    >刷新记录</el-button
                  >
                  <el-button
                    data-list-action="create"
                    v-if="canImportAccess"
                    type="primary"
                    :icon="Plus"
                    @click="openAccessForm"
                    >录入打卡记录</el-button
                  >
                  <el-button
                    data-list-action="import"
                    v-if="canImportAccess"
                    :icon="Upload"
                    @click="importVisible = true"
                    >导入打卡</el-button
                  >
                </div>
                <el-button
                  data-list-action="export"
                  v-if="hasPerms('education:duty:export')"
                  :icon="Download"
                  :loading="exportingAccess"
                  @click="exportAccess"
                  >导出打卡记录</el-button
                ></template
              >

              <template #list-pagination
                ><div class="list-pager">
                  <ReListPagination
                    v-model:current-page="dutyAccessPager.page"
                    v-model:page-size="dutyAccessPager.pageSize"
                    :total="dutyAccessPager.total"
                    @current-change="(page) => loadDutyAccessPage(page)"
                    @size-change="(size) => loadDutyAccessPage(1, size)"
                  /></div
              ></template>
            </ReListTable>
          </section>
        </el-tab-pane>

        <el-tab-pane name="history">
          <template #label
            ><span class="tab-label"><DataAnalysis />历史统计</span></template
          >
          <ReListHeading data-list-key="index-3">
            <template #title>历史统计</template>
          </ReListHeading>
          <div class="toolbar history-toolbar list-filters">
            <div class="toolbar__filters">
              <el-date-picker
                v-model="historyQuery.month"
                type="month"
                value-format="YYYY-MM"
                placeholder="请选择统计月份"
                style="width: 155px"
              />
              <el-select
                v-model="historyQuery.orgId"
                clearable
                placeholder="请选择归属机构"
                style="width: 160px"
                ><el-option
                  v-for="item in dutyRuleOrganizations"
                  :key="item.id"
                  :label="item.org_name"
                  :value="item.id"
              /></el-select>
              <el-input
                v-model="historyQuery.keyword"
                clearable
                placeholder="请输入教师姓名、工号或学科"
                style="width: 240px"
              />
            <div class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="searchList3"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetList3">重置</el-button>
            </div>
</div>
            <span class="history-tip"
              >周一至周五纳入统计，节假日与调休日由校历口径处理</span
            >
          </div>
          <div class="metric-grid history-metrics">
            <article
              v-for="item in historyMetrics"
              :key="item.label"
              class="metric-card"
              :class="`metric-card--${item.tone}`"
            >
              <div class="metric-card__icon"><component :is="item.icon" /></div>
              <div>
                <span>{{ item.label }}</span
                ><strong
                  >{{ item.value }}<small>{{ item.suffix }}</small></strong
                >
                <p>{{ item.note }}</p>
              </div>
            </article>
          </div>
          <HistoryCharts
            :trend="trendData"
            :warning-data="warningDistribution"
            :attendance-data="attendanceRateDistribution"
          />
          <section class="table-section list-section">
            <div class="section-heading">
              <div>
                <strong>教师月度汇总</strong
                ><span>点击详情查看逐日坐班结果</span>
              </div>
            </div>
            <div class="toolbar list-filters">
              <div class="toolbar__filters">
                <el-select v-model="monthlyListQuery.status" clearable placeholder="请选择出勤情况" style="width: 175px">
                  <el-option label="正常（有记录且无异常）" value="normal" />
                  <el-option label="有异常" value="abnormal" />
                  <el-option label="迟到" value="late" />
                  <el-option label="未到岗" value="absent" />
                  <el-option label="中途离岗" value="temporary_leave" />
                  <el-option label="早退" value="early_leave" />
                  <el-option label="有效例外" value="exception" />
                  <el-option label="未登记" value="unregistered" />
                </el-select>
                <el-select v-model="monthlyListQuery.rate" clearable placeholder="请选择在岗率" style="width: 160px">
                  <el-option label="低于80%" value="low" />
                  <el-option label="80%至不足100%" value="partial" />
                  <el-option label="100%" value="full" />
                </el-select>
              </div>
              <div class="list-query-actions">
                <el-button data-list-query="search" type="primary" @click="searchMonthlySummary">查询</el-button>
                <el-button data-list-query="reset" @click="resetMonthlySummary">重置</el-button>
              </div>
            </div>
            <ReListTable
              :list-heading="false"
              list-key="index-3"
              list-local
              :data="monthlyRows"
              :list-local-data="monthlyRows"
              :list-page="monthlyPage"
              :list-page-size="monthlyPageSize"
              stripe
            >
              <el-table-column
                prop="teacherId"
                label="教师"
                min-width="145"
                fixed
                ><template #default="{ row }"
                  ><strong>{{ teacherOf(row.teacherId)?.name }}</strong
                  ><small class="block-subtext">{{
                    teacherOf(row.teacherId)?.employeeNo
                  }}</small></template
                ></el-table-column
              >
              <el-table-column prop="teacherId" label="归属机构" min-width="150"
                ><template #default="{ row }">{{
                  organizationName(teacherOf(row.teacherId)?.orgId)
                }}</template></el-table-column
              >
              <el-table-column
                prop="requiredDays"
                label="应坐班"
                width="82"
                align="center"
              />
              <el-table-column
                prop="normalDays"
                label="正常"
                width="72"
                align="center"
              />
              <el-table-column
                prop="lateCount"
                label="迟到"
                width="72"
                align="center"
              />
              <el-table-column
                prop="absentCount"
                label="未到岗"
                width="82"
                align="center"
              />
              <el-table-column
                prop="temporaryLeaveCount"
                label="中途离岗"
                width="92"
                align="center"
              />
              <el-table-column
                prop="earlyLeaveCount"
                label="早退"
                width="72"
                align="center"
              />
              <el-table-column
                prop="exceptionDays"
                label="有效例外"
                width="92"
                align="center"
              />
              <el-table-column
                prop="leaveMinutes"
                label="累计离岗"
                width="105"
                align="center"
                ><template #default="{ row }"
                  >{{ row.leaveMinutes }} 分钟</template
                ></el-table-column
              >
              <el-table-column
                prop="attendanceRate"
                label="在岗率"
                width="125"
                align="center"
                ><template #default="{ row }"
                  ><div class="rate-cell">
                    <el-progress
                      :percentage="row.attendanceRate"
                      :stroke-width="7"
                      :show-text="false"
                    /><span>{{ row.attendanceRate }}%</span>
                  </div></template
                ></el-table-column
              >
              <el-table-column label="操作" width="85" fixed="right"
                ><template #default="{ row }"
                  ><el-button
                    data-action="view"
                    link
                    type="primary"
                    @click="openHistoryDetail(row)"
                    >详情</el-button
                  ></template
                ></el-table-column
              >

              <template #list-actions
                ><div class="hero-actions">
                  <el-button data-action="primary" :icon="Refresh" @click="reloadFromServer"
                    >刷新汇总</el-button
                  >
                  <el-button
                    data-action="warning"
                    v-if="canRecompute"
                    type="primary"
                    :icon="Clock"
                    :loading="recomputing"
                    :disabled="recomputing"
                    @click="recomputeCurrentMonth"
                    >重算本月汇总</el-button
                  >
                </div></template
              >
              <template #list-pagination>
                <div class="list-pager">
                  <ReListPagination
                    v-model:current-page="monthlyPage"
                    v-model:page-size="monthlyPageSize"
                    :total="monthlyRows.length"
                  />
                </div>
              </template>
            </ReListTable>
          </section>
        </el-tab-pane>
      </ReMenuViews>
    </section>

    <el-drawer v-model="detailVisible" title="坐班详情" size="620px">
      <template v-if="currentDaily">
        <div class="drawer-teacher">
          <span class="drawer-avatar">{{
            teacherOf(currentDaily.teacherId)?.name.slice(-1)
          }}</span>
          <div>
            <h3>{{ teacherOf(currentDaily.teacherId)?.name }}</h3>
            <p>
              {{ teacherOf(currentDaily.teacherId)?.employeeNo }} ·
              {{ teacherOf(currentDaily.teacherId)?.department }} ·
              {{ teacherOf(currentDaily.teacherId)?.subject }}
            </p>
          </div>
          <el-tag
            :type="statusTypes[currentDaily.currentStatus]"
            size="large"
            >{{ currentDaily.currentStatus }}</el-tag
          >
        </div>
        <el-descriptions :column="2" border class="detail-descriptions">
          <el-descriptions-item label="业务日期">{{
            currentDaily.date
          }}</el-descriptions-item>
          <el-descriptions-item label="坐班时段">{{
            currentDaily.schedule
          }}</el-descriptions-item>
          <el-descriptions-item label="首次到岗">{{
            currentDaily.firstArrival
          }}</el-descriptions-item>
          <el-descriptions-item label="累计离岗"
            >{{ currentDaily.totalLeaveMinutes }} 分钟</el-descriptions-item
          >
          <el-descriptions-item label="当前位置">{{
            currentDaily.currentLocation
          }}</el-descriptions-item>
          <el-descriptions-item label="最近门禁">{{
            currentDaily.latestAccessLabel
          }}</el-descriptions-item>
        </el-descriptions>
        <el-alert
          v-if="currentException"
          type="success"
          :closable="false"
          class="detail-alert"
        >
          <template #title
            >{{ currentException.type }} · {{ currentException.startTime }}—{{
              currentException.endTime
            }}</template
          >
          {{ currentException.source }}：{{ currentException.description }}
        </el-alert>
        <div v-if="currentWarnings.length" class="detail-section">
          <h4>关联预警</h4>
          <div
            v-for="item in currentWarnings"
            :key="item.id"
            class="warning-item"
          >
            <div>
              <el-tag :type="warningTypes[item.status]" size="small">{{
                item.status
              }}</el-tag
              ><strong>{{ item.type }}</strong
              ><span>{{ item.triggeredAt }}</span>
            </div>
            <p>{{ item.evidence }}</p>
          </div>
        </div>
        <div class="detail-section">
          <h4>当日门禁时间轴</h4>
          <el-timeline v-if="currentTeacherAccess.length"
            ><el-timeline-item
              v-for="item in currentTeacherAccess"
              :key="item.id"
              :timestamp="item.occurredAt"
              :type="
                item.result === '成功'
                  ? item.direction === '进入'
                    ? 'success'
                    : 'warning'
                  : 'danger'
              "
              placement="top"
              ><strong
                >{{ pointOf(item.pointId)?.name }} ·
                {{ item.direction }}</strong
              >
              <p>
                {{ item.method }}识别 · {{ item.result
                }}<span v-if="item.note"> · {{ item.note }}</span>
              </p></el-timeline-item
            ></el-timeline
          ><el-empty
            v-else
            description="当日暂无有效门禁记录"
            :image-size="80"
          />
        </div>
      </template>
    </el-drawer>

    <el-dialog
      v-model="warningDialogVisible"
      :title="
        currentWarning?.status === '待核实' ? '预警核实处置' : '预警处置详情'
      "
      width="620px"
    >
      <template v-if="currentWarning">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="预警编号">{{
            currentWarning.warningNo
          }}</el-descriptions-item>
          <el-descriptions-item label="教师"
            >{{ teacherOf(currentWarning.teacherId)?.name }} ·
            {{
              teacherOf(currentWarning.teacherId)?.department
            }}</el-descriptions-item
          >
          <el-descriptions-item label="预警类型">{{
            currentWarning.type
          }}</el-descriptions-item>
          <el-descriptions-item label="触发时间">{{
            currentWarning.triggeredAt
          }}</el-descriptions-item>
          <el-descriptions-item label="触发证据" :span="2">{{
            currentWarning.evidence
          }}</el-descriptions-item>
        </el-descriptions>
        <el-form label-position="top" class="dialog-form">
          <el-form-item label="处置结论" required
            ><el-select
              v-model="warningForm.conclusion"
              :disabled="currentWarning.status === '已处置'"
              placeholder="请选择核实结果"
              style="width: 100%"
              ><el-option
                v-for="item in conclusions"
                :key="item"
                :label="item"
                :value="item" /></el-select
          ></el-form-item>
          <el-form-item label="核实说明" required
            ><el-input
              v-model="warningForm.note"
              :disabled="currentWarning.status === '已处置'"
              type="textarea"
              :rows="4"
              maxlength="200"
              show-word-limit
              placeholder="请说明核实过程、事实依据和处理意见"
          /></el-form-item>
          <el-alert
            v-if="currentWarning.handler"
            type="success"
            :closable="false"
            :title="`${currentWarning.handler} 于 ${currentWarning.handledAt} 完成处置`"
          />
        </el-form>
      </template>
      <template #footer
        ><el-button data-action="neutral" @click="warningDialogVisible = false">关闭</el-button
        ><el-button
          data-action="success"
          v-if="currentWarning?.status === '待核实'"
          type="primary"
          @click="submitWarning"
          >确认完成处置</el-button
        ></template
      >
    </el-dialog>

    <el-dialog v-model="accessDialogVisible" title="录入打卡记录" width="580px">
      <el-alert
        title="手工录入的打卡数据会写入后端门禁流水，重算后计入日汇总与离岗预警。"
        type="info"
        :closable="false"
      />
      <el-form label-position="top" class="dialog-form">
        <div class="form-grid">
          <el-form-item label="教师" required
            ><el-select
              ref="teacherSelectRef"
              v-model="accessForm.teacherId"
              filterable
              remote
              clearable
              reserve-keyword
              :remote-method="onTeacherKeyword"
              :loading="dutyTeacherDirectory.loading"
              placeholder="输入姓名或工号搜索，滚动到底自动加载更多"
              style="width: 100%"
              @visible-change="(open) => open && bindTeacherSelectScroll()"
              ><el-option
                v-for="item in teacherOptions"
                :key="item.id"
                :label="`${item.name} · ${item.employeeNo}`"
                :value="item.id"
              /><template #footer
                ><div class="select-tip">
                  {{
                    dutyTeacherDirectory.hasMore
                      ? `已加载 ${teacherOptions.length} / ${dutyTeacherDirectory.total} 人，滚动到底加载更多`
                      : `共 ${dutyTeacherDirectory.total} 位在任教师`
                  }}
                </div></template
              ></el-select
            ></el-form-item
          ><el-form-item label="门禁点位" required
            ><el-select
              v-model="accessForm.pointId"
              placeholder="请选择门禁"
              style="width: 100%"
              ><el-option
                v-for="item in teacherDutyState.points.filter(
                  (row) => row.status === '启用',
                )"
                :key="item.id"
                :label="item.name"
                :value="item.id" /></el-select
          ></el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="打卡时间" required
            ><el-date-picker
              v-model="accessForm.occurredAt"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm"
              format="YYYY-MM-DD HH:mm"
              style="width: 100%" /></el-form-item
          ><el-form-item label="识别结果"
            ><el-select v-model="accessForm.result" style="width: 100%"
              ><el-option label="成功" value="成功" /><el-option
                label="失败"
                value="失败" /></el-select
          ></el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="进出方向"
            ><el-radio-group v-model="accessForm.direction"
              ><el-radio-button value="进入">进入</el-radio-button
              ><el-radio-button value="离开"
                >离开</el-radio-button
              ></el-radio-group
            ></el-form-item
          ><el-form-item label="打卡方式"
            ><el-radio-group v-model="accessForm.method"
              ><el-radio-button value="刷脸">刷脸</el-radio-button
              ><el-radio-button value="指纹">指纹</el-radio-button
              ><el-radio-button value="刷卡">刷卡</el-radio-button
              ><el-radio-button value="手工"
                >手工</el-radio-button
              ></el-radio-group
            ></el-form-item
          >
        </div>
        <el-form-item label="备注"
          ><el-input
            v-model="accessForm.note"
            placeholder="可填写识别失败、人工核验等说明"
        /></el-form-item>
      </el-form>
      <template #footer
        ><el-button data-action="neutral" @click="accessDialogVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" @click="submitAccessRecord"
          >写入记录</el-button
        ></template
      >
    </el-dialog>

    <el-drawer v-model="ruleDrawerVisible" title="坐班规则设置" size="520px">
      <el-alert
        title="规则按生效日期适用。保存后请重算对应日期的日汇总与预警；早于生效日期的打卡不会按该规则汇总。"
        type="warning"
        :closable="false"
      />
      <el-form label-position="top" class="drawer-form">
        <el-form-item label="所属学校 / 校区" required>
          <el-select
            v-model="ruleForm.orgId"
            placeholder="请选择与教师一致的所属学校"
            style="width: 100%"
          >
            <el-option
              v-for="org in dutyRuleOrganizations"
              :key="org.id"
              :label="org.org_name"
              :value="org.id"
            />
          </el-select>
        </el-form-item>
        <div class="form-grid">
          <el-form-item label="生效日期"
            ><el-date-picker
              v-model="ruleForm.effectiveFrom"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="默认今天"
          /></el-form-item>
          <el-form-item label="结束日期"
            ><el-date-picker
              v-model="ruleForm.effectiveTo"
              type="date"
              value-format="YYYY-MM-DD"
              clearable
              placeholder="持续有效"
          /></el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="坐班开始时间" required
            ><el-time-select
              v-model="ruleForm.startTime"
              start="00:00"
              step="00:05"
              end="23:55"
              style="width: 100%" /></el-form-item
          ><el-form-item label="坐班结束时间" required
            ><el-time-select
              v-model="ruleForm.endTime"
              start="00:00"
              step="00:05"
              end="23:55"
              style="width: 100%"
          /></el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="迟到判定时间" required
            ><el-time-select
              v-model="ruleForm.lateTime"
              start="00:00"
              step="00:01"
              end="23:55"
              style="width: 100%" /></el-form-item
          ><el-form-item label="未到岗预警时间" required
            ><el-time-select
              v-model="ruleForm.absentTime"
              start="00:00"
              step="00:01"
              end="23:55"
              style="width: 100%"
          /></el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="早退判定时间" required
            ><el-time-select
              v-model="ruleForm.earlyLeaveTime"
              start="00:00"
              step="00:05"
              end="23:55"
              style="width: 100%" /></el-form-item
          ><el-form-item label="规则编号"
            ><el-input
              v-model="ruleForm.ruleNo"
              placeholder="留空自动生成"
              clearable
          /></el-form-item>
        </div>
        <el-form-item label="允许中途离岗时长"
          ><el-input-number
            v-model="ruleForm.allowedLeaveMinutes"
            :min="1"
            :max="120"
          /><span class="form-unit">分钟</span></el-form-item
        >
        <div class="switch-list">
          <div>
            <span>迟到预警</span><small>超过迟到判定时间首次到岗</small
            ><el-switch v-model="ruleForm.enableLate" />
          </div>
          <div>
            <span>未到岗预警</span><small>到达预警时间仍无有效进校记录</small
            ><el-switch v-model="ruleForm.enableAbsent" />
          </div>
          <div>
            <span>中途离岗预警</span
            ><small>离校或进入教师宿舍超过允许时长</small
            ><el-switch v-model="ruleForm.enableTemporaryLeave" />
          </div>
          <div>
            <span>早退预警</span><small>坐班结束前离开且未返回</small
            ><el-switch v-model="ruleForm.enableEarlyLeave" />
          </div>
        </div>
        <p class="update-meta">
          最近更新：{{ teacherDutyState.rule.updatedBy }} ·
          {{ teacherDutyState.rule.updatedAt }}
        </p>
      </el-form>
      <template #footer
        ><el-button data-action="neutral" @click="ruleDrawerVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" @click="submitRule"
          >保存规则</el-button
        ></template
      >
    </el-drawer>

    <el-drawer v-model="pointDrawerVisible" title="门禁点位管理" size="720px">
      <div class="drawer-toolbar">
        <div>
          <strong>已接入点位</strong
          ><span
            >校门用于识别出入校，宿舍进入记录用于判断中途离岗；「点位编号」是导入打卡模板里要填的那一列（不是设备编号）</span
          >
        </div>
        <el-button
          data-list-action="create"
          type="primary"
          :icon="Plus"
          @click="openPointForm()"
          >新增点位</el-button
        >
      </div>
      <ReListTable
        list-key="index-4"
        :list-controls="false"
        :data="teacherDutyState.points"
        stripe
      >
        <el-table-column prop="pointNo" label="点位编号" min-width="120">
          <template #default="{ row }"
            ><span class="point-no">{{ row.pointNo || "-" }}</span></template
          >
        </el-table-column>
        <el-table-column prop="name" label="点位名称" min-width="155" />
        <el-table-column prop="type" label="类型" width="80" />
        <el-table-column prop="deviceCode" label="设备编号" min-width="145" />
        <el-table-column prop="area" label="所属区域" min-width="120" />
        <el-table-column prop="status" label="状态" width="80"
          ><template #default="{ row }"
            ><el-tag :type="row.status === '启用' ? 'success' : 'info'">{{
              row.status
            }}</el-tag></template
          ></el-table-column
        >
        <el-table-column label="操作" width="75"
          ><template #default="{ row }"
            ><el-button
              data-list-action="edit"
              link
              type="primary"
              @click="openPointForm(row)"
              >编辑</el-button
            ></template
          ></el-table-column
        >
      </ReListTable>
    </el-drawer>

    <el-dialog
      v-model="pointDialogVisible"
      :title="pointForm.id ? '编辑门禁点位' : '新增门禁点位'"
      width="560px"
    >
      <el-form label-position="top"
        ><div class="form-grid">
          <el-form-item label="点位名称" required
            ><el-input v-model="pointForm.name" /></el-form-item
          ><el-form-item label="点位类型" required
            ><el-select v-model="pointForm.type" style="width: 100%"
              ><el-option
                v-for="item in ['校门', '宿舍', '教学楼', '其他']"
                :key="item"
                :label="item"
                :value="item" /></el-select
          ></el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="设备编号" required
            ><el-input v-model="pointForm.deviceCode" /></el-form-item
          ><el-form-item label="所属区域" required
            ><el-input v-model="pointForm.area"
          /></el-form-item>
        </div>
        <el-form-item label="启用状态"
          ><el-radio-group v-model="pointForm.status"
            ><el-radio value="启用">启用</el-radio
            ><el-radio value="停用">停用</el-radio></el-radio-group
          ></el-form-item
        ><el-form-item label="备注"
          ><el-input
            v-model="pointForm.remark"
            type="textarea"
            :rows="3" /></el-form-item
      ></el-form>
      <template #footer
        ><el-button data-action="neutral" @click="pointDialogVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" @click="submitPoint"
          >保存</el-button
        ></template
      >
    </el-dialog>

    <el-drawer
      v-model="historyDrawerVisible"
      title="教师月度坐班明细"
      size="720px"
    >
      <template v-if="currentMonthly">
        <div class="drawer-teacher">
          <span class="drawer-avatar">{{
            teacherOf(currentMonthly.teacherId)?.name.slice(-1)
          }}</span>
          <div>
            <h3>{{ teacherOf(currentMonthly.teacherId)?.name }}</h3>
            <p>
              {{ teacherOf(currentMonthly.teacherId)?.employeeNo }} ·
              {{ teacherOf(currentMonthly.teacherId)?.department }} ·
              {{ currentMonthly.month }}
            </p>
          </div>
          <div class="drawer-rate">
            <strong>{{ currentMonthly.attendanceRate }}%</strong
            ><span>在岗率</span>
          </div>
        </div>
        <div class="mini-metrics">
          <div>
            <span>应坐班</span
            ><strong>{{ currentMonthly.requiredDays }} 天</strong>
          </div>
          <div>
            <span>正常</span><strong>{{ currentMonthly.normalDays }} 天</strong>
          </div>
          <div>
            <span>有效例外</span
            ><strong>{{ currentMonthly.exceptionDays }} 天</strong>
          </div>
          <div>
            <span>异常</span
            ><strong
              >{{
                currentMonthly.lateCount +
                currentMonthly.absentCount +
                currentMonthly.temporaryLeaveCount +
                currentMonthly.earlyLeaveCount
              }}
              次</strong
            >
          </div>
        </div>
        <ReListTable
          list-key="index-5"
          :list-controls="false"
          :data="currentMonthDaily"
          stripe
          max-height="620"
          ><el-table-column
            prop="date"
            label="日期"
            width="115"
            fixed /><el-table-column
            prop="weekday"
            label="星期"
            width="70" /><el-table-column prop="status" label="结果" width="100"
            ><template #default="{ row }"
              ><el-tag :type="statusTypes[row.status]" effect="light">{{
                row.status
              }}</el-tag></template
            ></el-table-column
          ><el-table-column
            prop="firstArrival"
            label="首次到岗"
            width="90" /><el-table-column
            prop="lastDeparture"
            label="最后离开"
            width="90" /><el-table-column
            prop="leaveMinutes"
            label="离岗时长"
            width="100"
            ><template #default="{ row }">{{
              row.leaveMinutes ? `${row.leaveMinutes} 分钟` : "—"
            }}</template></el-table-column
          ><el-table-column
            prop="warning"
            label="异常"
            min-width="100" /><el-table-column
            prop="exception"
            label="有效例外"
            min-width="110"
        /></ReListTable>
      </template>
    </el-drawer>

    <el-dialog
      v-model="importVisible"
      title="批量导入门禁打卡"
      width="560px"
      append-to-body
    >
      <el-alert
        type="warning"
        :closable="false"
        show-icon
        class="mb-4"
        title="每条打卡事件使用唯一外部流水号；相同流水号默认跳过。更正时间等内容时，请明确勾选允许更正。更正后须重算受影响日期的日汇总与预警。"
      />
      <el-checkbox v-model="importUpdateExisting" class="mb-4"
        >允许更正已有记录（按同组织的外部流水号匹配，保留原记录及审计信息）</el-checkbox
      >
      <div class="import-hint mb-4">
        <div>
          「点位编号」列要填门禁点位的<b>点位编号</b>（在「门禁点位」里查看），不是设备编号；当前可用：
          <template v-if="pointNoOptions.length"
            ><code v-for="no in pointNoOptions" :key="no">{{
              no
            }}</code></template
          ><template v-else><span>暂无门禁点位，请先新增点位</span></template>
        </div>
        <div>
          「教师工号」列要填教师工号（如
          {{ teacherNoHint }}）；打卡时间必须早于当前时间。
        </div>
      </div>
      <div class="mb-4">
        <el-button
          data-list-action="export"
          :icon="Download"
          :loading="downloadingTemplate"
          @click="downloadAccessTemplate"
          >下载模板</el-button
        >
      </div>
      <el-upload
        drag
        action="#"
        accept=".xlsx,.csv"
        :auto-upload="false"
        :limit="1"
        :show-file-list="false"
        :on-change="onImportFileChange"
        :on-exceed="onImportExceed"
      >
        <el-icon class="upload-icon"><UploadFilled /></el-icon>
        <div>
          {{ importFile ? importFile.name : "拖拽或点击选择填写好的文件" }}
        </div>
      </el-upload>
      <template #footer>
        <el-button data-action="neutral" @click="importVisible = false">取消</el-button>
        <el-button
          data-action="import"
          type="primary"
          :loading="importing"
          :disabled="!importFile"
          @click="submitAccessImport"
          >确认导入</el-button
        >
      </template>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<style scoped lang="scss">
.teacher-duty-page {
  min-height: 100%;
  color: var(--el-text-color-primary);
}

.page-hero {
  display: flex;
  gap: 24px;
  align-items: center;
  justify-content: space-between;
  padding: 22px 26px;
  margin-bottom: 14px;
  color: #fff;
  background: linear-gradient(120deg, #1f5f9f 0%, #2f7cc6 55%, #3a8a9e 100%);
  border-radius: 14px;
  box-shadow: 0 9px 25px rgb(31 95 159 / 18%);
}

.title-line {
  display: flex;
  gap: 10px;
  align-items: center;
}

.title-line h1 {
  margin: 0;
  font-size: 25px;
  letter-spacing: 0.5px;
}

.page-hero p {
  max-width: 760px;
  margin: 8px 0 0;
  font-size: 14px;
  color: rgb(255 255 255 / 82%);
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  justify-content: flex-end;
}

.hero-actions .el-button {
  margin: 0;
  color: #fff;
  background: rgb(255 255 255 / 12%);
  border-color: rgb(255 255 255 / 35%);
}

.rule-strip {
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: center;
  padding: 12px 18px;
  margin-bottom: 14px;
  background: var(--el-color-primary-light-9);
  border: 1px solid var(--el-color-primary-light-7);
  border-radius: 10px;
}

.rule-strip__icon {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  color: var(--el-color-primary);
  background: var(--el-bg-color);
  border-radius: 9px;
}

.rule-strip strong,
.rule-strip span {
  display: block;
}

.rule-strip strong {
  margin-bottom: 3px;
  font-size: 14px;
}

.rule-strip span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.content-card {
  border-radius: 13px;
}

.content-card :deep(.el-card__body) {
  padding: 0 20px 20px;
}

.duty-tabs :deep(.el-tabs__header) {
  margin-bottom: 18px;
}

.tab-label {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 0 4px;
}

.tab-label > svg {
  width: 15px;
}

.tab-label :deep(.el-badge__content) {
  top: 2px;
  margin-left: 6px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 18px;
}

.metric-card {
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr);
  gap: 13px;
  align-items: center;
  min-height: 112px;
  padding: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 11px;
}

.metric-card__icon {
  display: grid;
  place-items: center;
  width: 46px;
  height: 46px;
  border-radius: 12px;
}

.metric-card__icon svg {
  width: 22px;
  height: 22px;
}

.metric-card span,
.metric-card strong,
.metric-card p {
  display: block;
}

.metric-card span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.metric-card strong {
  margin: 3px 0 1px;
  font-size: 25px;
  line-height: 1.2;
}

.metric-card strong small {
  margin-left: 4px;
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.metric-card p {
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-text-color-placeholder);
  white-space: nowrap;
}

.metric-card--blue .metric-card__icon {
  color: #3178c6;
  background: #edf5ff;
}

.metric-card--green .metric-card__icon {
  color: #28976a;
  background: #ebf8f2;
}

.metric-card--orange .metric-card__icon {
  color: #d88728;
  background: #fff5e8;
}

.metric-card--red .metric-card__icon {
  color: #dc5963;
  background: #fff0f1;
}

.metric-card--purple .metric-card__icon {
  color: #7158ba;
  background: #f3efff;
}

.toolbar {
  display: flex;
  gap: 14px;
  align-items: center;
  justify-content: space-between;
  padding: 14px 15px;
  margin-bottom: 14px;
  background: var(--el-fill-color-lighter);
  border-radius: 9px;
}

.toolbar__filters {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.business-date {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.business-date svg {
  width: 16px;
}

.teacher-cell {
  display: flex;
  gap: 9px;
  align-items: center;
}

.teacher-avatar,
.drawer-avatar {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  color: #fff;
  background: linear-gradient(135deg, #478bd0, #47a0a4);
  border-radius: 50%;
}

.teacher-avatar {
  width: 32px;
  height: 32px;
  font-size: 13px;
}

.teacher-cell strong,
.teacher-cell small {
  display: block;
}

.teacher-cell small,
.block-subtext,
.inline-subtext {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}

.inline-subtext {
  margin-left: 7px;
}

.block-subtext {
  display: block;
  margin-top: 3px;
}

.access-cell {
  display: flex;
  flex-direction: column;
  gap: 3px;
  align-items: flex-start;
  line-height: 1.35;
}

.access-cell small {
  display: block;
  color: var(--el-text-color-secondary);
}

.danger-text {
  color: var(--el-color-danger);
}

.alert-count-tag {
  justify-content: center;
  min-width: 48px;
}

.empty-value {
  color: var(--el-text-color-placeholder);
}

.history-tip {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.history-metrics {
  margin-top: 2px;
}

.table-section {
  padding: 17px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
}

.section-heading strong,
.section-heading span {
  display: block;
}

.section-heading span {
  margin-top: 3px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.rate-cell {
  display: grid;
  grid-template-columns: minmax(45px, 1fr) 42px;
  gap: 7px;
  align-items: center;
}

.rate-cell span {
  font-size: 12px;
}

.drawer-teacher {
  display: grid;
  grid-template-columns: 54px minmax(0, 1fr) auto;
  gap: 14px;
  align-items: center;
  padding: 16px;
  margin-bottom: 18px;
  background: var(--el-fill-color-lighter);
  border-radius: 11px;
}

.drawer-avatar {
  width: 52px;
  height: 52px;
  font-size: 20px;
}

.drawer-teacher h3 {
  margin: 0 0 4px;
  font-size: 18px;
}

.drawer-teacher p {
  margin: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.detail-descriptions {
  margin-bottom: 15px;
}

.detail-alert {
  margin-bottom: 16px;
}

.detail-section {
  margin-top: 22px;
}

.detail-section h4 {
  padding-left: 9px;
  margin: 0 0 13px;
  border-left: 3px solid var(--el-color-primary);
}

.warning-item {
  padding: 12px 14px;
  margin-bottom: 9px;
  background: var(--el-fill-color-lighter);
  border-radius: 8px;
}

.warning-item > div {
  display: flex;
  gap: 8px;
  align-items: center;
}

.warning-item span {
  margin-left: auto;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.warning-item p,
.el-timeline-item p {
  margin: 7px 0 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.dialog-form,
.drawer-form {
  margin-top: 18px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.form-unit {
  margin-left: 9px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.switch-list {
  overflow: hidden;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 9px;
}

.switch-list > div {
  display: grid;
  grid-template-columns: 120px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: center;
  padding: 14px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.switch-list > div:last-child {
  border-bottom: 0;
}

.switch-list span {
  font-size: 14px;
  font-weight: 600;
}

.switch-list small {
  color: var(--el-text-color-secondary);
}

.update-meta {
  margin-top: 15px;
  font-size: 12px;
  color: var(--el-text-color-placeholder);
}

.drawer-toolbar {
  display: flex;
  gap: 14px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.drawer-toolbar strong,
.drawer-toolbar span {
  display: block;
}

.drawer-toolbar span {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.drawer-rate {
  text-align: right;
}

.drawer-rate strong,
.drawer-rate span {
  display: block;
}

.drawer-rate strong {
  font-size: 24px;
  color: var(--el-color-primary);
}

.drawer-rate span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.mini-metrics {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
  margin-bottom: 18px;
}

.mini-metrics > div {
  padding: 12px;
  text-align: center;
  background: var(--el-fill-color-lighter);
  border-radius: 8px;
}

.mini-metrics span,
.mini-metrics strong {
  display: block;
}

.mini-metrics span {
  margin-bottom: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

@media (width <= 1280px) {
  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .page-hero {
    align-items: flex-start;
  }

  .hero-actions {
    max-width: 330px;
  }
}

@media (width <= 900px) {
  .page-hero,
  .toolbar {
    flex-direction: column;
    align-items: stretch;
  }

  .hero-actions {
    justify-content: flex-start;
    max-width: none;
  }

  .metric-grid {
    grid-template-columns: 1fr;
  }

  .rule-strip {
    grid-template-columns: 38px minmax(0, 1fr);
  }

  .rule-strip .el-button {
    grid-column: 2;
    justify-self: start;
  }

  .form-grid {
    grid-template-columns: 1fr;
    gap: 0;
  }
}

.list-pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 2px 2px;
}

.select-tip {
  padding: 6px 12px 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  border-top: 1px solid var(--el-border-color-lighter);
}

.point-no {
  font-family: var(
    --el-font-family-mono,
    ui-monospace,
    Menlo,
    Consolas,
    monospace
  );
  color: var(--el-text-color-primary);
}

.import-hint {
  padding: 8px 12px;
  margin-bottom: 12px;
  font-size: 12px;
  line-height: 1.9;
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-light);
  border-radius: 4px;

  code {
    padding: 1px 6px;
    margin-right: 6px;
    font-family: var(
      --el-font-family-mono,
      ui-monospace,
      Menlo,
      Consolas,
      monospace
    );
    color: var(--el-color-primary);
    background: var(--el-color-primary-light-9);
    border-radius: 3px;
  }
}
</style>
