<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import dayjs from "dayjs";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import ReListPagination from "@/components/ReListPagination";
import ReListHeading from "@/components/ReListHeading";
import ReListTable from "@/components/ReListTable";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import {
  familyReadingDetails,
  type ReadingDetails,
} from "@/api/notificationCenter";
import { getHttpErrorMessage } from "@/utils/http/index";
import {
  safetyOptions,
  safetyTargetStudents,
  listSafetyHolidays,
  saveSafetyTemplate,
  deleteSafetyTemplate,
  deleteSafetyNotice,
  saveSafetyHoliday,
  previewSafetyHoliday,
  previewSafetyDraft,
  sendSafetyHoliday,
  setSafetyActive,
  generateSafetyContent,
  safetyHomeCheckins,
  type HomeCheckinStats,
  type Holiday,
  type SafetyOptions,
  type SafetyTargetStudent,
  type SafetyTemplate,
  type NoticePreview,
} from "@plugins/edu/web/src/api/safetyNotices";

defineOptions({ name: "StuSafetyNotices" });
const busy = ref(false),
  error = ref(""),
  org = ref(""),
  page = ref(1),
  total = ref(0);
const rows = ref<Holiday[]>([]),
  templates = ref<SafetyTemplate[]>([]);
const options = ref<SafetyOptions>({ orgs: [], classes: [] });
const canManage = computed(() => hasPerms("education:safety-notice:manage"));
const canPublish = computed(
  () => canManage.value || hasPerms("education:safety-notice:publish"),
);
const classes = computed(() =>
  options.value.classes.filter((c) => c.org_id === org.value),
);
const editing = ref(false),
  templateVisible = ref(false),
  templateEditing = ref(false),
  previewVisible = ref(false);
const selectedTemplate = ref("");
const permanent = ref(false);
const preview = ref<NoticePreview>(),
  previewIndex = ref(0),
  previewAction = ref(false);
const previewTarget = ref<Holiday>();
const templateForm = ref<SafetyTemplate>({
  template_key: "holiday",
  template_name: "",
  title_template: "",
  standard_content: "",
});
const filter = ref("all");
const filterClass = ref("");
const createdRange = ref<[string, string] | null>(null);
const aiVisible = ref(false),
  aiRequirements = ref(""),
  aiResult = ref("");
function todayDate() {
  return new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
}
const blank = (): Holiday => ({
  org_id: org.value,
  holiday_name: "",
  school_timezone: "Asia/Shanghai",
  class_ids: canManage.value ? [] : classes.value.map((c) => c.value),
  school_duty_phone: "",
  publisher_name: "",
  notice_kind_key: "holiday",
  send_mode_key: "immediate",
  title_template: "关于{{假期名称}}放假安排的通知",
  is_active: false,
  safety_content: "",
  holiday_start_date: null,
  holiday_end_date: null,
  return_date: null,
  schedule_start_date: todayDate(),
  schedule_end_date: null,
  send_weekday: 4,
  send_month_day: 1,
  send_time: "08:00:00",
  holiday_start_offset: 0,
  holiday_end_offset: 2,
  return_offset: 3,
  can_receive_student: true,
  can_receive_guardian: true,
  is_home_checkin_required: true,
});
const form = ref<Holiday>(blank());
const recipientGroups = [
  {
    label: "学生",
    enabled: "can_receive_student",
    targets: "student_target_ids",
    placeholder: "搜索学生姓名",
  },
  {
    label: "家长",
    enabled: "can_receive_guardian",
    targets: "guardian_student_target_ids",
    placeholder: "按学生姓名搜索家长",
  },
] as const;
type RecipientGroup = (typeof recipientGroups)[number];

function recipientMode(group: RecipientGroup) {
  if (!form.value[group.enabled]) return "none";
  return form.value[group.targets] == null ? "all" : "selected";
}

function changeRecipientMode(group: RecipientGroup, mode: unknown) {
  form.value[group.enabled] = mode === "all" || mode === "selected";
  if (mode === "all") form.value[group.targets] = null;
  if (mode === "selected") form.value[group.targets] ??= [];
}

const targetStudents = ref<SafetyTargetStudent[]>([]);
const targetLoading = ref(false);
const targetError = ref("");
const usesTargetStudents = computed(() =>
  recipientGroups.some(group => recipientMode(group) === "selected"),
);
watch(
  () => editing.value && usesTargetStudents.value && form.value.class_ids.length
    ? { orgId: form.value.org_id, classIds: [...form.value.class_ids] }
    : null,
  async (selection, _, onCleanup) => {
    targetStudents.value = [];
    targetError.value = "";
    targetLoading.value = !!selection;
    if (!selection) return;
    let current = true;
    onCleanup(() => { current = false; });
    try {
      const { data } = await safetyTargetStudents(selection.orgId, selection.classIds);
      if (current) targetStudents.value = [...new Map(data.map(item => [item.value, item])).values()];
    } catch {
      if (current) targetError.value = "收件名单加载失败，请重新选择班级后重试。";
    } finally {
      if (current) targetLoading.value = false;
    }
  },
);
function targetLabel(item: SafetyTargetStudent, guardian = false) {
  const className = classes.value.find(c => c.value === item.class_id)?.label;
  return `${item.label}${guardian ? "学生家长" : ""}${className ? `（${className}）` : ""}`;
}
function isPeriodic(row: Holiday) {
  return ["daily", "weekly", "monthly"].includes(row.send_mode_key || "");
}
function holidayExample() {
  const today = dayjs(todayDate());
  let sendDay = today;
  let sending = `今天（${today.format("M月D日")}）发送`;
  if (form.value.send_mode_key === "weekly") {
    const weekday = form.value.send_weekday;
    if (weekday == null) return "请选择发送星期后查看放假日期示例。";
    if (
      form.value.schedule_start_date &&
      dayjs(form.value.schedule_start_date).isAfter(sendDay)
    ) {
      sendDay = dayjs(form.value.schedule_start_date);
    }
    sendDay = sendDay.add((weekday + 1 - sendDay.day() + 7) % 7, "day");
    const nowTime = new Date().toLocaleTimeString("sv-SE", {
      timeZone: "Asia/Shanghai",
      hour12: false,
    });
    if (
      sendDay.isSame(today, "day") &&
      form.value.send_time &&
      form.value.send_time < nowTime
    ) {
      sendDay = sendDay.add(7, "day");
    }
    if (
      form.value.schedule_end_date &&
      sendDay.isAfter(dayjs(form.value.schedule_end_date), "day")
    ) {
      return "生效日期范围内没有可发送的时间，请调整计划日期。";
    }
    sending = `每周${"一二三四五六日"[weekday]}发送，下次为${sendDay.format("M月D日")}`;
  }
  const start = sendDay.add(form.value.holiday_start_offset ?? 0, "day");
  const end = sendDay.add(form.value.holiday_end_offset ?? 2, "day");
  return `例如：${sending}，放假时间为${start.format("M月D日")}至${end.format("M月D日")}。0表示发送当天。`;
}
const sendMode = computed({
  get: () => (isPeriodic(form.value) ? "periodic" : form.value.send_mode_key),
  set: (value: "immediate" | "once" | "periodic") => {
    form.value.send_mode_key = value === "periodic" ? "weekly" : value;
  },
});
const readingVisible = ref(false);
const readingLoading = ref(false);
const readingData = ref<ReadingDetails>(),
  readingError = ref("");
const readingAudience = ref("学生本人");
const readingFilter = ref("未读");
const readingDescending = ref(false);
const readingOriginal = ref(false);
const readingPage = ref(1);
const previewItem = computed(() => preview.value?.previews[previewIndex.value]);
const checkinsVisible = ref(false);
const checkinsLoading = ref(false);
const checkinsError = ref("");
const checkins = ref<HomeCheckinStats>();
const checkinFilter = ref("未打卡");
const checkinPage = ref(1);
const statsPageSize = 20;
const statusTone: Record<string, "primary" | "info" | "success" | "warning" | "danger"> = {
  未读: "warning",
  已读: "success",
  未打卡: "warning",
  无可用账号: "info",
  已打卡: "success",
};
const readingOrder = ["未读", "无可用账号", "已读"];
const checkinOrder = ["未打卡", "已打卡"];

function statusOrder(a: string, b: string, statuses: string[], descending: boolean) {
  const aIndex = statuses.indexOf(a);
  const bIndex = statuses.indexOf(b);
  const difference = (aIndex < 0 ? statuses.length : aIndex) - (bIndex < 0 ? statuses.length : bIndex);
  return descending ? -difference : difference;
}

const readingAudienceRows = computed(() =>
  (readingData.value?.reading_details || []).filter((row) => row.audience_name === readingAudience.value),
);

function matchesReading(row: ReadingDetails["reading_details"][number], filter: string) {
  return filter === "全部" || row.status === filter;
}

function matchesCheckin(row: HomeCheckinStats["items"][number], filter: string) {
  if (filter === "全部") return true;
  if (filter === "无可用账号") return !row.has_account;
  if (filter === "未打卡") return row.has_account && row.status === filter;
  return row.status === filter;
}

const readingFilters = computed(() =>
  ["全部", "未读", "已读", "无可用账号"].map((status) => ({
    status, count: readingAudienceRows.value.filter((row) => matchesReading(row, status)).length,
  })),
);
const checkinFilters = computed(() => {
  const statuses = ["全部", ...checkinOrder];
  if (checkins.value?.no_account_count) statuses.push("无可用账号");
  return statuses.map((status) => ({
    status, count: (checkins.value?.items || []).filter((row) => matchesCheckin(row, status)).length,
  }));
});
const readingRows = computed(() =>
  readingAudienceRows.value.filter((row) => matchesReading(row, readingFilter.value))
    .sort((a, b) => statusOrder(a.status, b.status, readingOrder, readingDescending.value)),
);
const checkinRows = computed(() =>
  (checkins.value?.items || []).filter((row) => matchesCheckin(row, checkinFilter.value)),
);

async function openCheckins(notificationId: string) {
  if (checkinsLoading.value) return;
  checkins.value = undefined;
  checkinsError.value = "";
  checkinFilter.value = "未打卡";
  checkinPage.value = 1;
  checkinsVisible.value = true;
  checkinsLoading.value = true;
  try {
    checkins.value = (await safetyHomeCheckins(notificationId)).data;
  } catch (e) {
    checkinsError.value = getHttpErrorMessage(e, "到家情况加载失败");
  } finally {
    checkinsLoading.value = false;
  }
}

async function act(action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await action();
  } catch (e) {
    error.value = getHttpErrorMessage(e, "操作失败，请重试");
  } finally {
    busy.value = false;
  }
}
function search() {
  page.value = 1;
  void act(load);
}
function resetQuery() {
  filter.value = "all";
  filterClass.value = "";
  createdRange.value = null;
  search();
}
async function load() {
  if (!org.value) return;
  const { data } = await listSafetyHolidays(
    org.value,
    page.value,
    filter.value,
    {
      class_id: filterClass.value || undefined,
      created_from: createdRange.value?.[0],
      created_to: createdRange.value?.[1],
    },
  );
  rows.value = data.items;
  total.value = data.total;
  templates.value = data.templates;
}
onMounted(
  () =>
    void act(async () => {
      options.value = (await safetyOptions()).data;
      org.value =
        options.value.default_org_id || options.value.orgs[0]?.value || "";
      await load();
    }),
);

function holidayInput(row: Holiday): Holiday {
  const {
    batches,
    previews,
    version_no,
    can_edit,
    created_by_name,
    created_at,
    holiday_date_range,
    ...input
  } = row;
  return { ...input, class_ids: [...row.class_ids] };
}
function applyTemplate() {
  const item = templates.value.find(
    (t) => t.template_key === selectedTemplate.value,
  );
  if (!item) return;
  form.value.title_template = item.title_template || blank().title_template;
  form.value.safety_content = item.standard_content;
}
function applyDefaultTemplate() {
  selectedTemplate.value = templates.value[0]?.template_key || "";
  applyTemplate();
}
function edit(row?: Holiday) {
  form.value = row ? holidayInput(row) : blank();
  form.value.schedule_start_date ||= todayDate();
  if (
    form.value.notice_kind_key === "holiday" &&
    form.value.send_mode_key === "monthly"
  ) {
    form.value.send_mode_key = "weekly";
  }
  if (form.value.notice_kind_key === "holiday" && !form.value.title_template) {
    form.value.title_template = blank().title_template;
  }
  selectedTemplate.value = "";
  if (!row) applyDefaultTemplate();
  permanent.value = isPeriodic(form.value) && !form.value.schedule_end_date;
  editing.value = true;
}
function changeKind() {
  form.value.is_home_checkin_required =
    form.value.notice_kind_key === "holiday";
  if (
    form.value.notice_kind_key === "holiday" &&
    form.value.send_mode_key === "monthly"
  ) {
    form.value.send_mode_key = "weekly";
  }
  selectedTemplate.value = "";
  form.value.safety_content = "";
  form.value.title_template =
    form.value.notice_kind_key === "holiday" ? blank().title_template : "";
  if (form.value.notice_kind_key === "holiday") applyDefaultTemplate();
}
function draft(): Holiday {
  if (!form.value.holiday_name.trim()) {
    throw new Error(form.value.notice_kind_key === "general" ? "请填写通知标题" : "请填写假期名称");
  }
  if (!form.value.class_ids.length) {
    throw new Error("请至少选择一个接收班级");
  }
  if (!form.value.can_receive_student && !form.value.can_receive_guardian) {
    throw new Error("请至少选择一种接收对象");
  }
  if (form.value.can_receive_student && form.value.student_target_ids?.length === 0) {
    throw new Error("请选择接收通知的学生");
  }
  if (form.value.can_receive_guardian && form.value.guardian_student_target_ids?.length === 0) {
    throw new Error("请选择接收通知的学生家长");
  }
  if (
    isPeriodic(form.value) &&
    !permanent.value &&
    !form.value.schedule_end_date
  ) {
    throw new Error("请选择计划结束日期，或勾选长期有效");
  }
  return {
    ...holidayInput(form.value),
    student_target_ids: form.value.can_receive_student ? form.value.student_target_ids : null,
    guardian_student_target_ids: form.value.can_receive_guardian ? form.value.guardian_student_target_ids : null,
    is_active: false,
  };
}

async function save() {
  await act(async () => {
    const { data } = await saveSafetyHoliday(draft());
    form.value = holidayInput(data);
    editing.value = false;
    ElMessage.success("草稿已保存，尚未发送");
    await load();
  });
}
async function previewDraft() {
  await act(async () => {
    const input = draft();
    preview.value = (await previewSafetyDraft(input)).data;
    previewTarget.value = input;
    previewAction.value = true;
    previewIndex.value = 0;
    previewVisible.value = true;
  });
}
function generate(row: Holiday) {
  void act(async () => {
    const data = (await previewSafetyHoliday(row.id!)).data;
    preview.value = {
      previews: data.previews || [],
      notify_at: data.notify_at!,
    };
    previewTarget.value = row;
    previewAction.value = false;
    previewIndex.value = 0;
    previewVisible.value = true;
  });
}
async function publishPreview() {
  const target = previewTarget.value;
  if (!target) return;
  try {
    await ElMessageBox.confirm(
      `接收范围：${classNames(target)}；接收对象：${audience(target)}。${scheduleLabel(target, preview.value?.notify_at)}，确认发布？`,
      "确认发布通知",
    );
  } catch {
    return;
  }
  await act(async () => {
    const { data } = await saveSafetyHoliday({ ...target, is_active: false });
    // 先保留已保存ID，发送失败时重试同一记录，避免新建重复通知。
    form.value = holidayInput(data);
    previewTarget.value = holidayInput(data);
    if (data.send_mode_key === "immediate") {
      const sent = (await sendSafetyHoliday(data.id!)).data;
      if (
        sent.batches?.some(
          (b) => b.version_no === sent.version_no && b.error_note,
        )
      ) {
        throw new Error("通知已保存，部分班级发送失败，请查看发送记录后重试");
      }
      ElMessage.success("通知已下发，可查看发送记录及阅读回执");
    } else {
      await setSafetyActive(data.id!, true);
      ElMessage.success("发送计划已启用");
    }
    previewVisible.value = false;
    editing.value = false;
    await load();
  });
}
async function toggleAuto(row: Holiday) {
  if (!row.is_active) {
    try {
      await ElMessageBox.confirm(
        `${scheduleLabel(row)}，确认启用？`,
        "启用发送计划",
      );
    } catch {
      return;
    }
  }
  await act(async () => {
    await setSafetyActive(row.id!, !row.is_active);
    ElMessage.success(row.is_active ? "发送计划已暂停" : "发送计划已启用");
    await load();
  });
}
async function removeNotice(row: Holiday) {
  try {
    await ElMessageBox.confirm(
      `删除“${row.holiday_name}”？删除后停止后续发送，已发送的消息不撤回。`,
      "删除通知",
      { type: "warning" },
    );
  } catch {
    return;
  }
  await act(async () => {
    await deleteSafetyNotice(row.id!);
    if (rows.value.length === 1 && page.value > 1) page.value -= 1;
    await load();
    ElMessage.success("通知已删除，后续发送已停止");
  });
}

async function send(row: Holiday) {
  try {
    await ElMessageBox.confirm(
      `立即向${classNames(row)}的${audience(row)}发送？`,
      "确认发送",
    );
  } catch {
    return;
  }
  await act(async () => {
    const { data } = await sendSafetyHoliday(row.id!);
    if (currentBatches(data).some((b) => b.error_note))
      throw new Error("部分班级发送失败，请查看发送记录");
    ElMessage.success("通知已下发");
    await load();
  });
}
async function generateBody() {
  if (!aiRequirements.value.trim()) {
    ElMessage.warning("请填写生成要求");
    return;
  }
  await act(async () => {
    const { data } = await generateSafetyContent({
      org_id: form.value.org_id,
      notice_kind_key: form.value.notice_kind_key,
      holiday_start_date: isPeriodic(form.value)
        ? null
        : form.value.holiday_start_date,
      holiday_end_date: isPeriodic(form.value)
        ? null
        : form.value.holiday_end_date,
      requirements: aiRequirements.value,
    });
    aiResult.value = data.safety_content;
  });
}
async function copyAiResult() {
  try {
    await navigator.clipboard.writeText(aiResult.value);
    ElMessage.success("已复制，可粘贴到通知正文后自行编辑");
  } catch {
    ElMessage.warning("复制失败，请选中生成结果手动复制");
  }
}
function chooseTemplate(key: string) {
  const item = templates.value.find((t) => t.template_key === key);
  if (item) {
    templateForm.value = { ...item };
    templateEditing.value = true;
  }
}
function newTemplate() {
  templateForm.value = {
    template_key: `template_${crypto.randomUUID().replaceAll("-", "")}`,
    template_name: "",
    title_template: "",
    standard_content: "",
  };
  templateEditing.value = true;
}
const templateHelp =
  "可用占位：{{假期名称}}、{{放假开始日期}}、{{放假结束日期}}、{{返校日期}}、{{开始星期}}、{{结束星期}}、{{返校星期}}、{{放假天数}}、{{班主任电话}}、{{落款日期}}。返校日期为放假结束次日；班主任电话自动查询，缺少时隐藏该行。学校值班电话和发布单位请直接写在模板正文中。";
function templateSummary(value: string) {
  return value
    .replace(/\{\{([^{}]+)\}\}/g, "【$1】")
    .replace(/\s+/g, " ")
    .trim();
}
function openTemplates() {
  templateVisible.value = true;
}
async function saveTemplate() {
  if (
    !templateForm.value.template_name.trim() ||
    !templateForm.value.standard_content.trim()
  ) {
    ElMessage.warning("请填写模板名称和完整正文");
    return;
  }
  await act(async () => {
    await saveSafetyTemplate({ ...templateForm.value, org_id: org.value });
    await load();
    templateEditing.value = false;
    ElMessage.success("模板已保存");
  });
}
async function removeTemplate(item: SafetyTemplate) {
  try {
    await ElMessageBox.confirm(
      `删除“${item.template_name}”模板？已有通知及发送计划不受影响。`,
      "删除模板",
      { type: "warning" },
    );
  } catch {
    return;
  }
  await act(async () => {
    await deleteSafetyTemplate(org.value, item.template_key);
    await load();

    if (selectedTemplate.value === item.template_key)
      selectedTemplate.value = "";
    ElMessage.success("模板已删除");
  });
}

async function openReading(id: string) {
  if (readingLoading.value) return;
  readingVisible.value = true;
  readingLoading.value = true;
  readingData.value = undefined;
  readingError.value = "";
  readingAudience.value = "学生本人";
  readingFilter.value = "未读";
  readingDescending.value = false;
  readingPage.value = 1;
  readingOriginal.value = false;
  try {
    readingData.value = (await familyReadingDetails(id)).data;
  } catch (e) {
    readingError.value = getHttpErrorMessage(e, "阅读统计加载失败");
  } finally {
    readingLoading.value = false;
  }
}
function state(row: Holiday) {
  if (currentBatches(row).some((b) => b.error_note)) return "发送失败";
  if (row.is_active) return isPeriodic(row) ? "周期计划" : "待发送";
  if (isPeriodic(row) && row.batches?.length) return "已暂停 / 已结束";
  return currentBatches(row).some((b) => b.notification_id) ? "已发送" : "草稿";
}
function audience(row: Holiday) {
  return [
    row.can_receive_student !== false ? (row.student_target_ids ? `指定学生（${row.student_target_ids.length} 人）` : "学生") : "",
    row.can_receive_guardian !== false ? (row.guardian_student_target_ids ? `指定家长（${row.guardian_student_target_ids.length} 名学生）` : "家长") : "",
  ]
    .filter(Boolean)
    .join("及");
}
function scheduleLabel(row: Holiday, planned = row.notify_at) {
  if (row.send_mode_key === "immediate") return "立即发送";
  if (isPeriodic(row)) {
    const frequency =
      row.send_mode_key === "daily"
        ? "每天"
        : row.send_mode_key === "monthly"
          ? `每月${row.send_month_day ?? 1}日`
          : `每周${"一二三四五六日"[row.send_weekday ?? 4]}`;
    return `${frequency} ${row.send_time?.slice(0, 5)}，${row.schedule_end_date ? `至${row.schedule_end_date}` : "长期有效"}，下次 ${shortTime(planned)}`;
  }
  return `定时发送：${shortTime(planned)}`;
}
function shortTime(value?: string | null) {
  if (!value) return "—";
  return new Date(value).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    month: "long",
    day: "numeric",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}
function classNames(row: Holiday) {
  return options.value.classes
    .filter((c) => row.class_ids.includes(c.value))
    .map((c) => c.label)
    .join("、");
}
function currentBatches(row: Holiday) {
  return (row.batches || []).filter((b) => b.version_no === row.version_no);
}
</script>

<template>
  <ReListPresentation>
    <section
      class="notice-page list-page list-presentation-container"
      v-loading="busy"
    >
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <ReListHeading title="放假与安全通知" />
      <section class="list-query-panel">
        <el-form
          class="erp-query-form list-filters"
          inline
          @submit.prevent="search"
        >
          <el-form-item v-if="options.orgs.length > 1" label="学校 / 校区">
            <el-select
              v-model="org"
              @change="
                filterClass = '';
                search();
              "
              ><el-option
                v-for="o in options.orgs"
                :key="o.value"
                :label="o.label"
                :value="o.value"
            /></el-select>
          </el-form-item>
          <el-form-item label="状态"
            ><el-select
              v-model="filter"
              @change="
                page = 1;
                act(load);
              "
              ><el-option
                v-for="s in [
                  'all',
                  '草稿',
                  '待发送',
                  '周期计划',
                  '已发送',
                  '发送失败',
                  '已暂停 / 已结束',
                ]"
                :key="s"
                :value="s"
                :label="s === 'all' ? '全部' : s" /></el-select
          ></el-form-item>
          <el-form-item label="创建日期">
            <el-date-picker
              v-model="createdRange"
              type="daterange"
              value-format="YYYY-MM-DD"
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
            />
          </el-form-item>
          <el-form-item label="班级">
            <el-select v-model="filterClass" clearable placeholder="全部班级">
              <el-option
                v-for="item in classes"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item
            ><div class="list-query-actions">
              <el-button
                data-list-query="search"
                type="primary"
                native-type="submit"
                :disabled="busy"
                >查询</el-button
              >
              <el-button
                data-list-query="reset"
                :disabled="busy"
                @click="resetQuery"
                >重置</el-button
              >
            </div></el-form-item
          >
        </el-form>
        <ReListTable
          list-key="safety-notices"
          list-title="放假与安全通知"
          :list-heading="false"
          :list-refresh="load"
          row-key="id"
          :data="rows"
          empty-text="暂无通知，点击新建通知开始填写"
        >
          <template #list-actions>
            <ActionButton
              intent="create"
              :disabled="busy || !org || !canPublish"
              :title="canPublish ? '新建通知' : '需要本班发布或学校维护权限'"
              @click="edit()"
              >新建通知</ActionButton
            >
            <el-button
              v-if="canManage"
              :disabled="busy || !org"
              @click="openTemplates"
              >模板管理</el-button
            >
          </template>

          <el-table-column type="expand">
            <template #default="{ row }">
              <div class="delivery-detail">
                <p v-if="!row.batches?.length">暂无发送记录</p>
                <div
                  v-for="b in row.batches"
                  :key="b.id"
                  class="delivery-record"
                >
                  <span>第{{ b.version_no }}批 · {{ b.class_name }}</span>
                  <el-tag :type="b.notification_id ? 'success' : 'danger'">{{
                    b.notification_id ? "已下发" : "发送失败"
                  }}</el-tag>
                  <span>{{ b.error_note }}</span>
                  <el-button
                    v-if="b.notification_id"
                    link
                    type="primary"
                    @click="openReading(b.notification_id)"
                    >阅读统计</el-button
                  >
                  <el-button
                    v-if="b.notification_id && b.has_home_checkin"
                    link
                    type="primary"
                    @click="openCheckins(b.notification_id)"
                  >到家情况</el-button>
                </div>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="通知标题 / 类型" min-width="220"
            ><template #default="{ row }"
              ><span>{{ row.holiday_name }}</span>
              <div class="secondary">
                {{
                  row.notice_kind_key === "general" ? "普通通知" : "放假通知"
                }}
              </div></template
            ></el-table-column
          >
          <el-table-column label="接收范围" min-width="200"
            ><template #default="{ row }"
              ><div class="class-summary" :title="classNames(row as Holiday)">
                {{ classNames(row as Holiday) }}
              </div>
              <div class="secondary">
                {{ row.class_ids.length }}个班 ·
                {{ audience(row as Holiday) }}
              </div></template
            ></el-table-column
          >
          <el-table-column label="发送方式 / 下次发送" min-width="240"
            ><template #default="{ row }">{{
              scheduleLabel(row as Holiday)
            }}</template></el-table-column
          >
          <el-table-column label="放假日期" min-width="170">
            <template #default="{ row }">
              <template v-if="row.holiday_date_range">
                <div>开始 {{ row.holiday_date_range[0] || "—" }}</div>
                <div>结束 {{ row.holiday_date_range[1] || "—" }}</div>
                <div v-if="isPeriodic(row as Holiday)" class="secondary">
                  按计划发送日计算
                </div>
              </template>
              <span v-else>—</span>
            </template>
          </el-table-column>
          <el-table-column
            prop="created_by_name"
            label="创建人 / 创建时间"
            min-width="162"
          >
            <template #default="{ row }">
              <div>{{ row.created_by_name || "—" }}</div>
              <div class="secondary">{{ row.created_at || "—" }}</div>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="140"
            ><template #default="{ row }"
              ><el-tag :type="row.is_active ? 'success' : 'info'">{{
                state(row as Holiday)
              }}</el-tag></template
            ></el-table-column
          >
          <el-table-column label="操作" width="360" fixed="right"
            ><template #default="{ row }"
              ><div class="notice-actions">
                <el-button link type="primary" @click="generate(row as Holiday)"
                  >预览正文</el-button
                >
                <el-button
                  v-if="row.can_edit"
                  link
                  @click="edit(row as Holiday)"
                  >编辑</el-button
                >
                <el-button
                  v-if="row.can_edit && row.send_mode_key !== 'immediate'"
                  link
                  type="primary"
                  :disabled="busy"
                  @click="toggleAuto(row as Holiday)"
                  >{{ row.is_active ? "暂停计划" : "启用计划" }}</el-button
                >
                <el-button
                  v-if="row.can_edit"
                  link
                  type="danger"
                  :disabled="busy"
                  @click="removeNotice(row as Holiday)"
                  >删除</el-button
                >
                <el-dropdown
                  v-if="row.can_edit && !isPeriodic(row as Holiday)"
                  trigger="click"
                  ><el-button link>更多 ▾</el-button
                  ><template #dropdown
                    ><el-dropdown-menu>
                      <el-dropdown-item
                        v-if="!isPeriodic(row as Holiday)"
                        @click="send(row as Holiday)"
                        >立即发送</el-dropdown-item
                      >
                    </el-dropdown-menu></template
                  ></el-dropdown
                >
              </div></template
            ></el-table-column
          >
          <template #list-pagination
            ><ReListPagination
              v-model:current-page="page"
              :total="total"
              :page-size="20"
              fixed-page-size
              :disabled="busy"
              @current-change="act(load)"
          /></template>
        </ReListTable>
      </section>
    </section>

    <el-dialog
      v-model="editing"
      title="编辑通知"
      width="min(860px, 96vw)"
      :close-on-click-modal="false"
    >
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <el-form label-position="top" :disabled="busy">
        <el-form-item label="通知类型"
          ><el-radio-group v-model="form.notice_kind_key" @change="changeKind"
            ><el-radio-button value="holiday">放假通知</el-radio-button
            ><el-radio-button value="general"
              >普通通知</el-radio-button
            ></el-radio-group
          ></el-form-item
        >
        <el-form-item
          :label="form.notice_kind_key === 'general' ? '通知标题' : '假期名称'"
          required
          ><el-input
            v-model="form.holiday_name"
            maxlength="128"
            placeholder="例如：2026年寒假 / 本周五活动安排变更"
        /></el-form-item>
        <el-form-item v-if="form.notice_kind_key === 'holiday'" label="标题模板"
          ><el-input v-model="form.title_template" maxlength="256"
        /></el-form-item>
        <el-form-item label="发送方式"
          ><el-radio-group v-model="sendMode"
            ><el-radio-button value="immediate">立即发送</el-radio-button
            ><el-radio-button value="once">定时发送</el-radio-button
            ><el-radio-button value="periodic"
              >周期发送</el-radio-button
            ></el-radio-group
          ></el-form-item
        >
        <el-form-item
          v-if="form.send_mode_key === 'once'"
          label="发送时间"
          required
          ><el-date-picker
            v-model="form.notify_at"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ssZ"
        /></el-form-item>
        <template v-if="isPeriodic(form)">
          <el-form-item label="发送周期" required>
            <el-radio-group v-model="form.send_mode_key">
              <el-radio-button value="daily">天</el-radio-button>
              <el-radio-button value="weekly">周</el-radio-button>
              <el-radio-button
                v-if="form.notice_kind_key === 'general'"
                value="monthly"
                >月</el-radio-button
              >
            </el-radio-group>
          </el-form-item>
          <div class="field-row">
            <el-form-item
              v-if="form.send_mode_key === 'weekly'"
              label="发送星期"
              required
              ><el-select v-model="form.send_weekday"
                ><el-option
                  v-for="(w, i) in ['一', '二', '三', '四', '五', '六', '日']"
                  :key="i"
                  :value="i"
                  :label="`周${w}`" /></el-select
            ></el-form-item>
            <el-form-item
              v-if="form.send_mode_key === 'monthly'"
              label="每月发送日"
              required
            >
              <el-select
                v-model="form.send_month_day"
                placeholder="选择每月几日"
              >
                <el-option
                  v-for="day in 31"
                  :key="day"
                  :value="day"
                  :label="`${day}日`"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="发送时间" required
              ><el-time-picker
                v-model="form.send_time"
                value-format="HH:mm:ss"
                format="HH:mm"
            /></el-form-item>
          </div>
          <p v-if="form.send_mode_key === 'monthly'" class="period-hint">
            不足指定日的月份按月末发送。
          </p>
          <div class="field-row">
            <el-form-item label="计划生效日期" required
              ><el-date-picker
                v-model="form.schedule_start_date"
                type="date"
                value-format="YYYY-MM-DD" /></el-form-item
            ><el-form-item label="计划结束日期" :required="!permanent">
              <div class="schedule-end-controls">
                <el-checkbox
                  v-model="permanent"
                  @change="permanent && (form.schedule_end_date = null)"
                  >长期有效</el-checkbox
                >
                <el-date-picker
                  v-if="!permanent"
                  v-model="form.schedule_end_date"
                  type="date"
                  value-format="YYYY-MM-DD"
                />
              </div>
            </el-form-item>
          </div>
        </template>
        <template v-if="form.notice_kind_key === 'holiday'">
          <div v-if="!isPeriodic(form)" class="field-row">
            <el-form-item label="放假开始日期" required
              ><el-date-picker
                v-model="form.holiday_start_date"
                type="date"
                value-format="YYYY-MM-DD" /></el-form-item
            ><el-form-item label="放假结束日期" required
              ><el-date-picker
                v-model="form.holiday_end_date"
                type="date"
                value-format="YYYY-MM-DD"
            /></el-form-item>
          </div>
          <div v-else>
            <div class="field-row holiday-offset">
              <el-form-item label="放假开始（发送后天数）"
                ><el-input-number
                  v-model="form.holiday_start_offset"
                  :min="0"
                  :max="6" /></el-form-item
              ><el-form-item label="放假结束（发送后天数）"
                ><el-input-number
                  v-model="form.holiday_end_offset"
                  :min="0"
                  :max="13"
              /></el-form-item>
            </div>
            <p class="period-hint">{{ holidayExample() }}</p>
          </div>
        </template>
        <el-form-item
          v-if="form.notice_kind_key === 'holiday'"
          label="通知模板（选填）"
          ><el-select
            v-model="selectedTemplate"
            clearable
            @change="applyTemplate"
            placeholder="可不使用模板，选择后填入标题和正文"
            ><el-option
              v-for="t in templates"
              :key="t.template_key"
              :label="t.template_name"
              :value="t.template_key" /></el-select
        ></el-form-item>
        <el-form-item label="通知正文" required class="notice-content-field">
          <template #label>
            <span>通知正文</span>
            <el-button
              class="notice-content-action"
              type="primary"
              link
              @click.prevent="
                aiRequirements = '';
                aiResult = '';
                aiVisible = true;
              "
              >AI辅助生成</el-button
            >
          </template>
          <el-input
            v-model="form.safety_content"
            type="textarea"
            :rows="15"
            maxlength="6000"
            show-word-limit
            placeholder="填写完整正文，普通通知将原样发送"
          />
        </el-form-item>
        <el-form-item label="接收班级" required class="notice-content-field">
          <template #label>
            <span>接收班级</span>
            <el-button class="notice-content-action" type="primary" link
              @click.prevent="form.class_ids = classes.map(c => c.value)">
              {{ canManage ? "选择本学校 / 校区全部班级" : "选择全部所带班级" }}
            </el-button>
          </template>
          <el-select v-model="form.class_ids" multiple filterable collapse-tags
            collapse-tags-tooltip :max-collapse-tags="3" class="wide" placeholder="选择接收班级">
            <el-option
              v-for="c in classes"
              :key="c.value"
              :label="c.label"
              :value="c.value"
            />
          </el-select>
        </el-form-item>
        <div class="recipient-fields">
          <el-form-item v-for="group in recipientGroups" :key="group.enabled" :label="group.label">
            <el-radio-group
              :aria-label="`${group.label}接收范围`"
              :model-value="recipientMode(group)"
              @update:model-value="changeRecipientMode(group, $event)"
            >
              <el-radio-button value="none">不发送</el-radio-button>
              <el-radio-button value="all">全班{{ group.label }}</el-radio-button>
              <el-radio-button value="selected">指定{{ group.label }}</el-radio-button>
            </el-radio-group>
            <el-select
              v-if="recipientMode(group) === 'selected'"
              v-model="form[group.targets]"
              multiple filterable collapse-tags collapse-tags-tooltip :max-collapse-tags="2"
              class="wide recipient-select"
              :aria-label="`指定${group.label}`"
              :loading="targetLoading" :disabled="!form.class_ids.length"
              :placeholder="form.class_ids.length ? group.placeholder : '请先选择接收班级'"
              no-data-text="所选班级暂无可选人员"
            >
              <el-option v-for="item in targetStudents" :key="item.value"
                :label="targetLabel(item, group.enabled === 'can_receive_guardian')" :value="item.value" />
            </el-select>
          </el-form-item>
        </div>
        <el-alert v-if="targetError" :title="targetError" type="error" :closable="false" />
        <el-form-item v-if="form.notice_kind_key === 'holiday'" label="到家打卡">
          <el-checkbox v-model="form.is_home_checkin_required">
            需要确认安全到家
          </el-checkbox>
          <div v-if="form.is_home_checkin_required" class="secondary wide">
            学生本人或收到通知的家长提交一次即可。
          </div>
        </el-form-item>
      </el-form>
      <template #footer
        ><div class="erp-form-actions">
          <div class="erp-form-actions__primary">
            <el-button :disabled="busy" @click="editing = false">取消</el-button
            ><el-button :loading="busy" @click="save">保存草稿</el-button
            ><el-button type="primary" :loading="busy" @click="previewDraft"
              >预览并发布</el-button
            >
          </div>
        </div></template
      >
    </el-dialog>

    <el-dialog
      v-model="previewVisible"
      title="通知正文预览"
      width="min(900px, 96vw)"
      :close-on-click-modal="false"
    >
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <div v-if="previewTarget" class="preview-meta">
        <p>
          接收范围：{{ classNames(previewTarget) }} ·
          {{ audience(previewTarget) }}
        </p>
        <p>{{ scheduleLabel(previewTarget, preview?.notify_at) }}</p>
        <p v-if="preview?.account_count !== undefined">
          当前可接收账号 {{ preview.account_count }} 个；无账号关系
          {{ preview.no_account_count }} 条。定时发送时按所选范围核对有效学生及家长关系。
        </p>
        <p v-if="previewTarget.is_home_checkin_required">
          发布时会向选中的学生及家长账号分配到家打卡待办，同一学生只需确认一次。
          <template v-if="preview?.checkin_count !== undefined">
            当前应打卡 {{ preview.checkin_count }} 人，可发待办 {{ preview.checkin_account_count }} 人，
            无可用账号 {{ preview.checkin_count - (preview.checkin_account_count || 0) }} 人。
          </template>
        </p>
      </div>
      <el-select
        v-if="(preview?.previews.length || 0) > 1"
        v-model="previewIndex"
        aria-label="切换班级预览"
        ><el-option
          v-for="(item, i) in preview?.previews"
          :key="i"
          :label="item.class_name"
          :value="i"
      /></el-select>
      <p v-if="previewItem?.student_targets">
        指定学生：{{ previewItem.student_targets.join("、") || "本班无指定学生" }}
      </p>
      <p v-if="previewItem?.guardian_targets">
        指定家长：{{ previewItem.guardian_targets.join("、") || "本班无指定家长" }}
      </p>
      <article v-if="previewItem" class="notice-paper">
        <h2>{{ previewItem.title }}</h2>
        <pre>{{ previewItem.content }}</pre>
      </article>
      <template #footer
        ><div class="erp-form-actions">
          <div class="erp-form-actions__primary">
            <el-button @click="previewVisible = false">{{
              previewAction ? "返回修改" : "关闭"
            }}</el-button
            ><el-button
              v-if="previewAction"
              type="primary"
              :loading="busy"
              @click="publishPreview"
              >{{
                previewTarget?.send_mode_key === "immediate"
                  ? "确认发送"
                  : "确认启用发送计划"
              }}</el-button
            >
          </div>
        </div></template
      >
    </el-dialog>

    <el-dialog
      v-model="templateVisible"
      title="放假通知模板管理"
      width="min(1000px, 96vw)"
      :close-on-click-modal="false"
    >
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <div class="template-toolbar">
        <ActionButton intent="create" :disabled="busy" @click="newTemplate"
          >新增模板</ActionButton
        >
      </div>
      <el-table
        :data="templates"
        row-key="template_key"
        empty-text="暂无模板，点击“新增模板”创建"
        v-loading="busy"
      >
        <el-table-column
          prop="template_name"
          label="模板名称"
          min-width="150"
        />
        <el-table-column label="正文摘要" min-width="320" show-overflow-tooltip
          ><template #default="{ row }">{{
            templateSummary(row.standard_content)
          }}</template></el-table-column
        >
        <el-table-column label="操作" width="150"
          ><template #default="{ row }"
            ><div class="notice-actions">
              <el-button
                link
                type="primary"
                :disabled="busy"
                @click="chooseTemplate(row.template_key)"
                >编辑</el-button
              ><el-button
                link
                type="danger"
                :disabled="busy"
                @click="removeTemplate(row as SafetyTemplate)"
                >删除</el-button
              >
            </div></template
          ></el-table-column
        >
      </el-table>
      <template #footer
        ><div class="erp-form-actions">
          <div class="erp-form-actions__primary">
            <el-button @click="templateVisible = false">关闭</el-button>
          </div>
        </div></template
      >
    </el-dialog>

    <el-dialog
      v-model="templateEditing"
      :title="
        templates.some((t) => t.template_key === templateForm.template_key)
          ? '编辑通知模板'
          : '新增通知模板'
      "
      width="min(820px, 96vw)"
      :close-on-click-modal="false"
    >
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <el-form label-position="top" :disabled="busy">
        <el-form-item label="模板名称" required
          ><el-input
            v-model="templateForm.template_name"
            maxlength="128"
            placeholder="例如：周末安全通知"
        /></el-form-item>
        <el-form-item label="通知标题（选填）"
          ><el-input
            v-model="templateForm.title_template"
            maxlength="256"
            placeholder="留空时，发布通知将根据假期名称自动生成标题"
        /></el-form-item>
        <el-form-item label="完整正文" required
          ><el-input
            v-model="templateForm.standard_content"
            type="textarea"
            :rows="12"
            maxlength="6000"
            placeholder="填写完整通知正文，保存后可在新建通知时选择使用"
        /></el-form-item>
        <el-collapse
          ><el-collapse-item title="自动填充说明（选填）" name="help"
            ><p>
              假期名称、放假日期等标记会在发送通知时替换为实际内容，无需填写内部编号。
            </p>
            <p>{{ templateHelp }}</p></el-collapse-item
          ></el-collapse
        >
      </el-form>
      <template #footer
        ><div class="erp-form-actions">
          <div class="erp-form-actions__primary">
            <el-button :disabled="busy" @click="templateEditing = false"
              >取消</el-button
            ><el-button type="primary" :loading="busy" @click="saveTemplate"
              >保存模板</el-button
            >
          </div>
        </div></template
      >
    </el-dialog>

    <el-dialog
      v-model="aiVisible"
      title="AI辅助生成"
      width="min(520px, 96vw)"
      :close-on-click-modal="false"
    >
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <el-form label-position="top"
        ><el-form-item label="描述与生成要求" required
          ><el-input
            v-model="aiRequirements"
            type="textarea"
            :rows="5"
            maxlength="2000"
            placeholder="描述通知事项或安全提醒要求，生成后可编辑并复制，自行粘贴到正文"
        /></el-form-item>
        <el-form-item v-if="aiResult" label="生成结果（可编辑）">
          <el-input
            v-model="aiResult"
            type="textarea"
            :rows="10"
            maxlength="6000"
          />
        </el-form-item>
      </el-form>
      <template #footer
        ><div class="erp-form-actions">
          <div class="erp-form-actions__primary">
            <el-button :disabled="busy" @click="aiVisible = false"
              >关闭</el-button
            ><el-button
              :disabled="busy || !aiResult.trim()"
              @click="copyAiResult"
              >一键复制</el-button
            ><el-button type="primary" :loading="busy" @click="generateBody"
              >生成</el-button
            >
          </div>
        </div></template
      >
    </el-dialog>

    <el-dialog
      v-model="readingVisible"
      title="阅读统计"
      width="min(900px, 96vw)"
      destroy-on-close
    >
      <div v-loading="readingLoading" class="statistics-content">
        <el-alert
          v-if="readingError"
          :title="readingError"
          type="error"
          :closable="false"
        />
        <template v-if="readingData">
          <div class="statistics-heading">
            <el-radio-group
              v-model="readingAudience"
              aria-label="阅读统计对象"
              @change="readingFilter = '未读'; readingPage = 1"
            >
              <el-radio-button value="学生本人">学生</el-radio-button>
              <el-radio-button value="家长">家长</el-radio-button>
            </el-radio-group>
            <el-button
              v-if="readingData.content"
              type="primary"
              link
              :aria-expanded="readingOriginal"
              @click="readingOriginal = !readingOriginal"
            >{{ readingOriginal ? "收起通知原文" : "查看通知原文" }}</el-button>
          </div>
          <article v-if="readingOriginal" class="notice-paper">
            <h2>{{ readingData.title }}</h2>
            <pre>{{ readingData.content }}</pre>
          </article>
          <div class="statistics-filters" role="group" aria-label="阅读状态筛选">
            <button
              v-for="{ status, count } in readingFilters"
              :key="status"
              type="button"
              class="statistics-filter"
              :aria-pressed="readingFilter === status"
              :style="{ '--statistics-tone': `var(--el-color-${statusTone[status] || 'primary'})` }"
              @click="readingFilter = status; readingPage = 1"
            >
              <span>{{ status }}</span>
              <strong>{{ count }}</strong>
            </button>
          </div>
          <section class="erp-list-panel">
            <el-table
              :data="readingRows.slice((readingPage - 1) * statsPageSize, readingPage * statsPageSize)"
              :default-sort="{ prop: 'status', order: 'ascending' }"
              stripe
              max-height="48vh"
              empty-text="当前条件下没有阅读记录"
              @sort-change="readingDescending = $event.order === 'descending'; readingPage = 1"
            >
              <el-table-column prop="context_name" label="学生" min-width="110" />
              <el-table-column v-if="readingAudience === '家长'" prop="recipient_name" label="家长" min-width="110" />
              <el-table-column prop="status" label="阅读状态" min-width="130" sortable="custom" :sort-orders="['ascending', 'descending']">
                <template #default="{ row }"><el-tag :type="statusTone[row.status] || 'info'">{{ row.status }}</el-tag></template>
              </el-table-column>
              <el-table-column label="首次阅读时间" min-width="165">
                <template #default="{ row }">{{ shortTime(row.read_at) }}</template>
              </el-table-column>
            </el-table>
            <ListPagination
              v-if="readingRows.length > statsPageSize"
              v-model:current-page="readingPage"
              :page-size="statsPageSize"
              :total="readingRows.length"
              layout="total, prev, pager, next"
            />
          </section>
        </template>
      </div>
    </el-dialog>
    <el-dialog v-model="checkinsVisible" title="到家情况" width="min(900px, 96vw)" destroy-on-close>
      <div v-loading="checkinsLoading" class="statistics-content">
        <el-alert v-if="checkinsError" :title="checkinsError" type="error" :closable="false" />
        <template v-if="checkins">
          <div class="statistics-heading">
            <strong>{{ checkins.class_name }}</strong>
          </div>
          <div class="statistics-filters" role="group" aria-label="打卡状态筛选">
            <button
              v-for="{ status, count } in checkinFilters"
              :key="status"
              type="button"
              class="statistics-filter"
              :aria-pressed="checkinFilter === status"
              :style="{ '--statistics-tone': `var(--el-color-${statusTone[status] || 'primary'})` }"
              @click="checkinFilter = status; checkinPage = 1"
            >
              <span>{{ status }}</span>
              <strong>{{ count }}</strong>
            </button>
          </div>
          <section class="erp-list-panel">
            <el-table
              :data="checkinRows.slice((checkinPage - 1) * statsPageSize, checkinPage * statsPageSize)"
              row-key="student_id"
              stripe
              max-height="48vh"
              empty-text="当前条件下没有学生"
            >
              <el-table-column prop="student_name" label="学生" min-width="110" />
              <el-table-column prop="status" label="打卡状态" min-width="130">
                <template #default="{ row }"><el-tag :type="statusTone[row.status] || 'info'">{{ row.status }}</el-tag></template>
              </el-table-column>
              <el-table-column v-if="checkins.no_account_count" label="账号" min-width="130">
                <template #default="{ row }">
                  <el-tag v-if="!row.has_account" type="info">无可用账号</el-tag>
                  <span v-else>—</span>
                </template>
              </el-table-column>
              <el-table-column label="提交时间" min-width="160">
                <template #default="{ row }">{{ shortTime(row.checked_in_at) }}</template>
              </el-table-column>
            </el-table>
            <ListPagination
              v-if="checkinRows.length > statsPageSize"
              v-model:current-page="checkinPage"
              :page-size="statsPageSize"
              :total="checkinRows.length"
              layout="total, prev, pager, next"
            />
          </section>
        </template>
      </div>
    </el-dialog>
  </ReListPresentation>
</template>

<style scoped>
.statistics-content {
  min-height: 64px;
}
.statistics-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 16px;
  margin-bottom: 16px;
}
.statistics-filters {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(104px, 1fr));
  gap: 8px;
  margin: 0 0 20px;
}
.statistics-filter {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  background: var(--el-bg-color);
  color: var(--el-text-color-regular);
  text-align: left;
  font-size: 13px;
  cursor: pointer;
}
.statistics-filter strong {
  color: var(--statistics-tone);
  font-size: 24px;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
}
.statistics-filter:hover,
.statistics-filter:focus-visible,
.statistics-filter[aria-pressed="true"] {
  border-color: var(--el-color-primary);
}
.statistics-filter[aria-pressed="true"] {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  font-weight: 600;
}
.statistics-content > .notice-paper {
  margin-bottom: 16px;
}
.template-toolbar {
  display: flex;
  gap: 8px;
  margin-bottom: 20px;
}
.notice-actions {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 12px;
}
.notice-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
.notice-actions :deep(.el-dropdown) {
  display: inline-flex;
  align-items: center;
}
.notice-page :deep(.list-card-body > .el-table) {
  min-height: max(400px, calc(100vh - 360px));
}
.el-alert {
  margin-bottom: 20px;
}
.secondary,
.preview-meta {
  color: var(--el-text-color-secondary);
  line-height: 1.7;
}
.secondary {
  margin-top: 6px;
  font-size: 12px;
}
.class-summary {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.field-row {
  display: flex;
  flex-wrap: wrap;
  gap: 20px;
}
.field-row > * {
  flex: 1 1 200px;
}
.recipient-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));
  column-gap: 20px;
}
.recipient-fields > * {
  min-width: 0;
}
.recipient-select {
  margin-top: 8px;
}
.schedule-end-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.schedule-end-controls :deep(.el-checkbox) {
  margin-right: 0;
}
.holiday-offset :deep(.el-form-item) {
  margin-bottom: 8px;
}
.period-hint {
  margin: 0 0 20px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}
.notice-content-field :deep(.el-form-item__label) {
  display: flex;
  align-items: center;
}
.notice-content-action {
  margin-left: auto;
}
.wide {
  width: 100%;
}
.delivery-detail {
  padding: 0 24px 16px;
}
.delivery-record {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 12px;
}
.notice-paper {
  padding: 28px;
  margin-top: 20px;
  border: 1px solid var(--el-border-color-light);
}
.notice-paper h2 {
  text-align: center;
  color: var(--el-text-color-primary);
  margin: 0 0 24px;
  font-size: 21px;
}
.notice-paper pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font: inherit;
  line-height: 1.9;
}
</style>
