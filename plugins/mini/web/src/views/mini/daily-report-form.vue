<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  shallowReactive,
  shallowRef,
  watch,
} from "vue";
import { useEventListener, useResizeObserver } from "@vueuse/core";
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  useRoute,
  useRouter,
} from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import type { AffixInstance } from "element-plus";
import { Editor, Toolbar } from "@wangeditor/editor-for-vue";
import type { IDomEditor, IToolbarConfig } from "@wangeditor/editor";
import "@wangeditor/editor/dist/css/style.css";
import {
  dailyReportApi,
  type DailyReportInput,
  type DailyReportOptions,
  type DailyReportTaskLink,
  type PreviousPlan,
} from "@plugins/mini/web/src/api/miniDailyReport";
import { feedbackRows, feedbackUpdates, pendingTasks, previousLabel, priorityLabels, taskLine, type TargetSection } from "./components/dailyReportTasks";
import { reportHtml, reportText } from "./components/dailyReportContent";

const route = useRoute();
const router = useRouter();
const editingId =
  route.query.mode === "edit" ? String(route.query.id || "") : "";
const reportId = ref(editingId);
const options = ref<DailyReportOptions>();
const loading = ref(true);
const ready = ref(false);
const failure = ref("");
const saving = ref(false);
const confirming = ref(false);
const reviewText = ref("");
const analysisError = ref("");
const reviewId = ref("");
const feedback = ref<ReturnType<typeof feedbackRows>>([]);
const updates = computed(() => feedbackUpdates(feedback.value));
const addedHours = computed(() => Number(updates.value.reduce((sum, item) => sum + item.added_hours, 0).toFixed(2)));
const linkedTasks = ref<DailyReportTaskLink[]>([]);
const unreportedTasks = ref<DailyReportTaskLink[]>([]);
const analyzedSnapshot = ref("");
const serverCanConfirm = ref(false);
const previous = shallowRef<PreviousPlan | null>(null);
const previousError = ref("");
const previousBusy = ref(false);
let previousRequest = 0;
const fixedHeader = shallowRef<HTMLElement>();
const toolbarOffset = ref(0);
function updateToolbarOffset() {
  toolbarOffset.value = Math.max(
    0,
    fixedHeader.value?.getBoundingClientRect().bottom || 0,
  );
}
useResizeObserver(fixedHeader, updateToolbarOffset);
useEventListener(window, "resize", updateToolbarOffset);
const form = reactive<DailyReportInput>({
  report_date: "",
  work_content: "",
  next_plan: "",
  blockers: "",
});
const sections = [
  {
    key: "work_content",
    label: "今日工作",
    placeholder: "填写今日完成的工作、进展和结果",
    limit: 10000,
  },
  {
    key: "next_plan",
    label: "明日计划",
    placeholder: "填写明日的工作安排与目标",
    limit: 5000,
  },
  {
    key: "blockers",
    label: "问题阻碍",
    placeholder: "填写遇到的问题及需要协调的帮助",
    limit: 5000,
  },
] as const;
type ContentKey = (typeof sections)[number]["key"];
const editors = shallowReactive<Partial<Record<ContentKey, IDomEditor>>>({});
const activeSection = ref<ContentKey | null>(null);
const toolbarAffixes = shallowReactive<
  Partial<Record<ContentKey, AffixInstance>>
>({});
watch(activeSection, async (key) => {
  if (!key) return;
  await nextTick();
  toolbarAffixes[key]?.updateRoot();
});
function hideToolbarOutside(event: Event) {
  const target = event.target;
  if (
    !(target instanceof Element) ||
    !target.closest(".report-editor, .report-toolbar")
  ) {
    activeSection.value = null;
  }
}
useEventListener(document, "click", hideToolbarOutside);
useEventListener(document, "keyup", (event) => {
  if (event.key === "Tab") hideToolbarOutside(event);
});
const toolbarConfig: Partial<IToolbarConfig> = {
  toolbarKeys: [
    "undo",
    "redo",
    "|",
    "headerSelect",
    "fontSize",
    "|",
    "bold",
    "italic",
    "underline",
    "through",
    "color",
    "bgColor",
    "clearStyle",
    "|",
    "bulletedList",
    "numberedList",
    "justifyLeft",
    "justifyCenter",
    "justifyRight",
    "indent",
    "delIndent",
    "blockquote",
  ],
};
const initialSnapshot = ref("");
let active = true;
const dirty = computed(
  () =>
    ready.value &&
    initialSnapshot.value !== "" &&
    JSON.stringify(form) !== initialSnapshot.value,
);
const linksCurrent = computed(
  () =>
    analyzedSnapshot.value !== "" &&
    analyzedSnapshot.value === JSON.stringify(form),
);
const pending = computed(() => pendingTasks(unreportedTasks.value, options.value?.today || form.report_date));
const taskGroups = computed(() => [
  ...sections.map(section => ({
    key: section.key, title: section.label, items: linkedTasks.value.filter(task => task.sections?.includes(section.key)),
  })),
  { key: "legacy", title: "未分类关联", items: linkedTasks.value.filter(task => !task.sections?.length) },
].filter(group => group.items.length));
const plain = computed(() => ({
  work_content: reportText(form.work_content),
  next_plan: reportText(form.next_plan),
}));
const addedLines = computed(() => ({
  work_content: new Set(plain.value.work_content.split("\n").map(line => line.trim())),
  next_plan: new Set(plain.value.next_plan.split("\n").map(line => line.trim())),
}));
function alreadyAdded(key: TargetSection, item: DailyReportTaskLink) {
  return addedLines.value[key].has(taskLine(item)) ||
    (linksCurrent.value && linkedTasks.value.some(t => t.id === item.id && t.sections?.includes(key)));
}
function appendTask(key: TargetSection, item: DailyReportTaskLink) {
  const editor = editors[key];
  if (!editor || saving.value || confirming.value || alreadyAdded(key, item)) return;
  const paragraph = document.createElement("p");
  paragraph.textContent = taskLine(item);
  const html = (plain.value[key] ? editor.getHtml() : "") + paragraph.outerHTML;
  if (html.length > sections.find(s => s.key === key)!.limit) {
    ElMessage.warning("本栏内容过长，请精简后再添加");
    return;
  }
  editor.setHtml(html);
  form[key] = editor.getHtml();
  ElMessage.success(key === "work_content" ? "已加入今日工作，请补充实际进展" : "已加入明日计划");
}
async function loadPrevious() {
  const request = ++previousRequest;
  previous.value = null;
  previousError.value = "";
  previousBusy.value = ready.value && !!form.report_date;
  if (!previousBusy.value) return;
  try {
    const res = await dailyReportApi.previousPlan(form.report_date, reportId.value || undefined);
    if (!active || request !== previousRequest) return;
    if (res.code !== 0) throw new Error(res.message);
    previous.value = res.data;
  } catch {
    if (active && request === previousRequest) previousError.value = "计划回顾暂时不可用";
  } finally {
    if (request === previousRequest) previousBusy.value = false;
  }
}
watch([ready, () => form.report_date], loadPrevious);
const taskStatusOptions = [
  { value: "todo", label: "待开始" },
  { value: "in_progress", label: "进行中" },
  { value: "blocked", label: "已阻塞" },
  { value: "done", label: "已完成" },
  { value: "cancelled", label: "已取消" },
];
const statusSaving = ref("");
function taskStatusText(code: string) {
  return taskStatusOptions.find((item) => item.value === code)?.label || code;
}
const canConfirm = computed(
  () =>
    serverCanConfirm.value &&
    analyzedSnapshot.value !== "" &&
    analyzedSnapshot.value === JSON.stringify(form) &&
    !confirming.value && !statusSaving.value && addedHours.value <= 24,
);

function created(key: ContentKey, editor: IDomEditor) {
  editors[key] = editor;
  form[key] = editor.getHtml();
  if (Object.keys(editors).length === sections.length) {
    initialSnapshot.value = JSON.stringify(form);
    if (reviewText.value) analyzedSnapshot.value = initialSnapshot.value;
  }
}
function paste(
  editor: IDomEditor,
  event: ClipboardEvent,
  callback: (allow: boolean) => void,
) {
  event.preventDefault();
  callback(false);
  const html = event.clipboardData?.getData("text/html");
  const text = event.clipboardData?.getData("text/plain");
  if (html || text)
    editor.dangerouslyInsertHtml(reportHtml(html || text, Boolean(html)));
}
function back() {
  const { mode, id, ...query } = route.query;
  void router.push({ path: route.path, query });
}
async function canLeave() {
  if (saving.value || confirming.value) return false;
  if (!dirty.value) return true;
  try {
    await ElMessageBox.confirm(
      "尚有未保存的日报内容，是否放弃并离开？",
      "离开日报",
      { type: "warning" },
    );
    return true;
  } catch {
    return false;
  }
}
onBeforeRouteLeave(canLeave);
onBeforeRouteUpdate(canLeave);
function beforeUnload(event: BeforeUnloadEvent) {
  if (dirty.value || saving.value || confirming.value) {
    event.preventDefault();
    event.returnValue = "";
  }
}
onMounted(async () => {
  fixedHeader.value =
    document.querySelector<HTMLElement>(".main-container .fixed-header") ||
    undefined;
  updateToolbarOffset();
  window.addEventListener("beforeunload", beforeUnload);
  try {
    const response = await dailyReportApi.options();
    if (!active) return;
    if (response.code !== 0) throw new Error(response.message);
    options.value = response.data;
    if (!response.data.can_write)
      throw new Error(
        response.data.write_unavailable_reason || "当前账号无法填写日报",
      );
    form.report_date = response.data.today;
    if (route.query.mode === "edit") {
      if (!editingId) throw new Error("缺少日报编号，请从列表重新进入");
      const detail = await dailyReportApi.detail(editingId);
      if (!active) return;
      if (detail.code !== 0) throw new Error(detail.message);
      if (!detail.data.can_edit)
        throw new Error("只能修改本人当前任职组织的日报");
      const row = detail.data;
      reviewText.value = row.review_text || "";
      serverCanConfirm.value = row.can_confirm;
      reviewId.value = row.review_id || "";
      analysisError.value = "";
      linkedTasks.value = row.linked_tasks || [];
      unreportedTasks.value = row.unreported_tasks || [];
      Object.assign(form, {
        report_date: row.report_date,
        work_content: reportHtml(row.work_content),
        next_plan: reportHtml(row.next_plan),
        blockers: reportHtml(row.blockers),
      });
    }
    ready.value = true;
  } catch (error) {
    if (active)
      failure.value =
        error instanceof Error ? error.message : "日报加载失败，请返回列表重试";
  } finally {
    if (active) loading.value = false;
  }
});
watch([saving, confirming], () =>
  Object.values(editors).forEach((editor) =>
    saving.value || confirming.value ? editor.disable() : editor.enable(),
  ),
);
onBeforeUnmount(() => {
  active = false;
  window.removeEventListener("beforeunload", beforeUnload);
  Object.values(editors).forEach((editor) => editor.destroy());
});
function reportPayload() {
  if (!form.report_date || !reportText(form.work_content)) {
    ElMessage.warning("请填写日期和今日工作内容");
    return null;
  }
  const content = Object.fromEntries(
    sections.map((section) => [
      section.key,
      reportText(form[section.key]) ? reportHtml(form[section.key]) : null,
    ]),
  ) as Pick<DailyReportInput, ContentKey>;
  for (const section of sections) {
    if ((content[section.key]?.length || 0) > section.limit) {
      ElMessage.warning(
        `${section.label}内容过长（含排版格式最多 ${section.limit} 字符），请精简后保存`,
      );
      activeSection.value = section.key;
      editors[section.key]?.focus();
      return null;
    }
  }
  return { ...form, ...content };
}
async function save() {
  if (saving.value || confirming.value || !ready.value) return;
  const payload = reportPayload();
  if (!payload) return;
  saving.value = true;
  analysisError.value = "";
  serverCanConfirm.value = false;
  try {
    const response = await dailyReportApi.save(reportId.value, payload);
    if (response.code !== 0) throw new Error(response.message);
    reportId.value = response.data.id;
    serverCanConfirm.value = response.data.can_confirm;
    analysisError.value = response.data.analysis_error || "";
    initialSnapshot.value = JSON.stringify(form);
    if (serverCanConfirm.value) {
      reviewText.value = response.data.review_text || "";
      linkedTasks.value = response.data.linked_tasks || [];
      reviewId.value = response.data.review_id || "";
      feedback.value = feedbackRows(linkedTasks.value);
      unreportedTasks.value = response.data.unreported_tasks || [];
      analyzedSnapshot.value = initialSnapshot.value;
    }
    ElMessage.success(
      analysisError.value ? "日报已保存为草稿，分析未完成" : "分析完成，请阅读评审后确认提交",
    );
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "日报分析失败，请重试",
    );
  } finally {
    saving.value = false;
  }
}
async function changeTaskStatus(item: DailyReportTaskLink, status: string) {
  if (!status || status === item.status_code || statusSaving.value) return;
  statusSaving.value = item.id;
  try {
    const response = await dailyReportApi.updateTaskStatus(item.id, status);
    if (response.code !== 0) throw new Error(response.message);
    item.status_code = response.data.status_code;
    await loadPrevious();
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "任务状态修改失败，请重试",
    );
  } finally {
    statusSaving.value = "";
  }
}
async function confirmReport() {
  if (!canConfirm.value || !reportId.value) return;
  confirming.value = true;
  try {
    const response = await dailyReportApi.confirm(reportId.value, reviewId.value, updates.value);
    if (response.code !== 0) throw new Error(response.message);
    initialSnapshot.value = JSON.stringify(form);
    ElMessage.success(updates.value.length ? `日报已提交，已同步 ${updates.value.length} 项任务` : "日报已提交");
    confirming.value = false;
    back();
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "日报提交失败，请重新分析后再试",
    );
  } finally {
    confirming.value = false;
  }
}
</script>

<template>
  <section v-loading="loading" class="daily-report-form">
    <header class="page-heading">
      <h2>{{ editingId ? "修改日报" : "新建日报" }}</h2>
    </header>
    <el-alert
      v-if="failure"
      :title="failure"
      type="error"
      :closable="false"
      show-icon
    />
    <template v-if="ready">
      <el-form class="report-meta" label-position="top" :disabled="saving">
        <el-form-item label="汇报人"
          ><span>{{ options?.employee_name }}</span></el-form-item
        >
        <el-form-item label="日期" required>
          <el-date-picker
            v-model="form.report_date"
            type="date"
            value-format="YYYY-MM-DD"
            :clearable="false"
            :disabled-date="
              (date) =>
                date.getTime() >
                new Date(`${options?.today}T23:59:59`).getTime()
            "
          />
        </el-form-item>
      </el-form>
      <div class="report-workspace">
      <div class="report-main">
      <article class="report-paper">
        <h1>日报</h1>
        <section
          v-for="section in sections"
          :key="section.key"
          class="report-block"
          :class="[
            `report-block--${section.key}`,
            { 'is-active': activeSection === section.key },
          ]"
        >
          <h3>
            {{ section.label
            }}<span v-if="section.key === 'work_content'" class="required">
              *</span
            >
          </h3>
          <el-affix
            :ref="
              (instance) => {
                toolbarAffixes[section.key] = instance as AffixInstance;
              }
            "
            v-show="activeSection === section.key"
            :target="`.report-block--${section.key}`"
            :offset="toolbarOffset"
            :z-index="100"
            :teleported="activeSection === section.key"
          >
            <!-- 保留实例和选区，只显示当前内容区的工具栏。 -->
            <div
              v-show="activeSection === section.key"
              class="report-toolbar"
              :class="{ 'is-saving': saving }"
            >
              <Toolbar
                v-if="editors[section.key]"
                :editor="editors[section.key]"
                :default-config="toolbarConfig"
                mode="default"
              />
            </div>
          </el-affix>
          <Editor
            v-model="form[section.key]"
            class="report-editor"
            :default-config="{
              placeholder: section.placeholder,
              maxLength: section.limit,
              autoFocus: false,
              scroll: false,
              hoverbarKeys: {},
            }"
            mode="default"
            @on-created="created(section.key, $event)"
            @on-focus="activeSection = section.key"
            @click="activeSection = section.key"
            @custom-paste="paste"
          />
        </section>
      </article>
      <section v-if="analysisError || reviewText" class="review-panel">
        <h3>{{ reviewText && !linksCurrent ? "上次 AI 评审" : "AI 评审" }}</h3>
        <el-alert
          v-if="analysisError"
          :title="analysisError"
          type="error"
          :closable="false"
          show-icon
        />
        <p v-if="reviewText">{{ reviewText }}</p>
      </section>
      </div>
      <aside class="report-assist">
        <section v-loading="previousBusy">
          <h3>{{ previous ? previousLabel(form.report_date, previous.report_date) : "计划回顾" }}</h3>
          <p v-if="previousError" class="assist-hint">
            {{ previousError }} <el-button link type="primary" @click="loadPrevious">重试</el-button>
          </p>
          <template v-else-if="previous">
            <span class="assist-hint">{{ previous.report_date }} 已提交 · 任务显示当前状态</span>
            <p class="previous-plan">{{ reportText(previous.next_plan) || "未填写明日计划" }}</p>
            <ul v-if="previous.tasks.length">
              <li v-for="item in previous.tasks" :key="item.id">
                <div class="task-line">
                  <strong>{{ item.task_name }}</strong>
                  <el-tag size="small" :type="item.status_code === 'done' ? 'success' : 'info'">
                    {{ taskStatusText(item.status_code) }}
                  </el-tag>
                </div>
                <span>{{ item.project_name }}</span>
                <div class="add-line">
                  <el-button link type="primary" :disabled="saving || confirming || alreadyAdded('work_content', item)"
                    @click="appendTask('work_content', item)">加入今日工作</el-button>
                  <el-button v-if="!['done', 'cancelled'].includes(item.status_code)"
                    link type="primary" :disabled="saving || confirming || alreadyAdded('next_plan', item)"
                    @click="appendTask('next_plan', item)">延续到明天</el-button>
                </div>
              </li>
            </ul>
          </template>
          <p v-else-if="!previousBusy" class="assist-hint">此前暂无已提交的日报。</p>
        </section>
        <el-alert v-if="analyzedSnapshot && !linksCurrent" type="warning" :closable="false"
          title="正文已修改，以下保留上次分析结果。补充完毕后请重新分析。" />
        <section v-if="feedback.length && linksCurrent && serverCanConfirm" class="feedback">
          <h3>同步任务进展 · 已选 {{ updates.length }} 项</h3>
          <p class="assist-hint">核对后勾选，随日报一次提交。未勾选的任务保持原样。阻塞原因将写入项目成员可见的任务动态。</p>
          <el-form label-position="top" size="small" :disabled="saving || confirming">
            <div v-for="row in feedback" :key="row.task.id" class="feedback-row">
              <el-checkbox v-model="row.selected">{{ row.task.task_name }}</el-checkbox>
              <el-tag v-if="row.task.suggestion" size="small" effect="plain">AI 建议</el-tag>
              <p class="assist-hint">{{ row.task.project_name }} · {{ taskStatusText(row.task.status_code) }} · 当前 {{ row.task.progress_rate }}% · 累计 {{ row.task.actual_hours }} h</p>
              <div class="feedback-fields">
                <el-form-item label="同步状态">
                  <el-select v-model="row.status" :disabled="!row.work" placeholder="不变"
                    @change="row.rate = row.status === 'done' ? 100 : row.rate === 100 ? undefined : row.rate">
                    <el-option label="不变" value="" />
                    <el-option v-for="item in taskStatusOptions.slice(1, 4)" :key="item.value"
                      :label="item.label" :value="item.value" />
                  </el-select>
                </el-form-item>
                <el-form-item v-if="row.work" label="执行进度 %">
                  <el-input-number v-model="row.rate" placeholder="不变" :min="0" :max="100"
                    :precision="0" :controls="false" :disabled="row.status === 'done'"
                    @change="value => { if (value === 100) row.status = 'done'; else if (value && !row.status && ['todo', 'done'].includes(row.task.status_code)) row.status = 'in_progress'; }" />
                </el-form-item>
                <el-form-item v-if="row.work" label="新增工时 h">
                  <el-input-number v-model="row.hours" :min="0" :max="24" :precision="2" :controls="false" />
                </el-form-item>
              </div>
              <el-input v-if="row.status === 'blocked'" v-model="row.blocker" maxlength="300"
                type="textarea" :rows="2" placeholder="阻塞原因（项目成员可见）" />
            </div>
          </el-form>
          <el-alert v-if="addedHours > 24" type="warning" :closable="false" title="新增工时合计不能超过 24 小时" />
        </section>
        <p v-if="linksCurrent && linkedTasks.some(t => t.is_synced)" class="assist-hint">此前已同步的任务不会重复登记。</p>
        <p v-if="linksCurrent && !feedback.length && linkedTasks.some(t => !t.updated_at)" class="assist-hint">重新分析日报可获得最新的任务同步建议。</p>
        <section v-if="!taskGroups.length">
          <h3>关联任务</h3>
          <p class="assist-hint">{{ analyzedSnapshot ? "上次分析未匹配到任务。" :
            "分析后按今日工作、明日计划和问题阻碍展示任务，并提供其他待办供参考。" }}</p>
        </section>
        <section v-for="group in taskGroups" :key="group.title">
          <h3>{{ group.title }} · {{ group.items.length }}</h3>
          <ul>
            <li v-for="item in group.items" :key="item.id">
              <div class="task-line">
                <div class="task-copy">
                  <strong>{{ item.task_name }}</strong>
                  <span>{{ item.project_name }}</span>
                </div>
                <span v-if="feedback.some(row => row.task.id === item.id)" class="task-status">{{ taskStatusText(item.status_code) }}</span>
                <el-dropdown v-else
                  trigger="click"
                  :disabled="!!statusSaving || saving || confirming"
                  @command="changeTaskStatus(item, $event)"
                >
                  <button
                    type="button"
                    class="task-status"
                    :class="`is-${item.status_code}`"
                    :disabled="!!statusSaving || saving || confirming"
                    :aria-label="`${item.task_name}的状态`"
                  >
                    {{ taskStatusText(item.status_code) }}
                  </button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item
                        v-for="option in taskStatusOptions"
                        :key="option.value"
                        :command="option.value"
                        :disabled="option.value === item.status_code"
                      >
                        {{ option.label }}
                      </el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </div>
              <div v-if="group.key === 'work_content' && !['done','cancelled'].includes(item.status_code)" class="add-line">
                <el-button link type="primary" :disabled="saving || confirming || alreadyAdded('next_plan', item)"
                  @click="appendTask('next_plan', item)">延续到明天</el-button>
              </div>
            </li>
          </ul>
        </section>
        <section v-if="analyzedSnapshot">
          <h3>其他待办任务 · {{ pending.length }}</h3>
          <p class="assist-hint">仅供回忆和安排工作，无需逐项汇报。截止日期按北京时间显示。</p>
          <p v-if="!pending.length" class="assist-hint">暂无其他待办。</p>
          <ul v-else>
            <li v-for="{ item, label, days } in pending" :key="item.id">
              <strong>{{ item.task_name }}</strong>
              <span>{{ item.project_name }} · {{ taskStatusText(item.status_code) }}</span>
              <div :class="{ overdue: days < 0, soon: days >= 0 && days <= 1 }">{{ label }}</div>
              <span>{{ priorityLabels[item.priority_code] || "普通" }}优先级 ·
                {{ Number(item.estimated_hours) ? "预计 " + Number(item.estimated_hours) + "h" : "未估时" }}</span>
              <span :class="{ waiting: item.pending_predecessors }">
                {{ item.pending_predecessors ? item.pending_predecessors + " 项前置任务未完成" : "前置条件已满足" }}
              </span>
              <div class="add-line">
                <el-button link type="primary" :disabled="saving || confirming || alreadyAdded('work_content', item)"
                  @click="appendTask('work_content', item)">加入今日工作</el-button>
                <el-button link type="primary" :disabled="saving || confirming || alreadyAdded('next_plan', item)"
                  @click="appendTask('next_plan', item)">加入明日计划</el-button>
              </div>
            </li>
          </ul>
        </section>
      </aside>
      </div>
    </template>
    <div class="erp-form-actions report-actions">
      <div class="erp-form-actions__primary">
        <el-button :disabled="saving || confirming" @click="back">{{
          ready ? "取消" : "返回列表"
        }}</el-button>
        <el-button v-if="ready" :loading="saving" :disabled="confirming" @click="save"
          >分析日报</el-button
        >
        <el-button
          v-if="ready"
          type="primary"
          :loading="confirming"
          :disabled="!canConfirm"
          @click="confirmReport"
          >{{ updates.length && linksCurrent ? `提交并同步 ${updates.length} 项 · +${addedHours} h` : "确认提交" }}</el-button
        >
      </div>
    </div>
  </section>
</template>

<style scoped>
.feedback-row { padding: 10px 0; border-top: 1px solid var(--el-border-color-lighter); }
.feedback-row .el-tag { margin-left: 8px; }
.feedback-fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(88px, 1fr)); gap: 8px; }
.feedback-fields :deep(.el-input-number) { width: 100%; }
.feedback-row :deep(.el-checkbox__label) { white-space: normal; overflow-wrap: anywhere; }
.feedback-row :deep(.el-checkbox) { height: auto; max-width: 100%; }
.daily-report-form {
  margin: 16px;
  min-width: 0;
}
.page-heading {
  margin-bottom: 20px;
}
.page-heading h2 {
  margin: 0;
  font-size: 20px;
}
.report-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 20px;
  align-items: start;
}
.report-assist {
  position: sticky;
  top: 16px;
  display: grid;
  gap: 16px;
  min-width: 0;
  max-height: calc(100vh - 150px);
  overflow: auto;
  overflow-wrap: anywhere;
}
.previous-plan { white-space: pre-line; line-height: 1.6; margin: 8px 0; }
.add-line { display: flex; flex-wrap: wrap; row-gap: 6px; }
.overdue { color: var(--el-color-danger); }
.soon, .report-assist li .waiting { color: var(--el-color-warning); }
.report-assist section {
  padding: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}
.report-assist h3 {
  margin: 0 0 12px;
  font-size: 16px;
}
.report-assist ul {
  margin: 0;
  padding: 0;
  list-style: none;
}
.report-assist li {
  display: grid;
  gap: 4px;
  padding: 10px 0;
  border-top: 1px solid var(--el-border-color-lighter);
}
.task-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.task-copy {
  min-width: 0;
  display: grid;
  gap: 2px;
}
.task-copy strong {
  line-height: 1.4;
}
.task-line :deep(.el-dropdown) {
  flex: none;
}
.task-status {
  border: 0;
  border-radius: 4px;
  padding: 2px 8px;
  color: var(--el-color-white);
  background: var(--el-color-primary);
  font-size: 12px;
  line-height: 18px;
  white-space: nowrap;
  cursor: pointer;
}
.task-status.is-in_progress {
  background: var(--el-color-success);
}
.task-status.is-blocked {
  background: var(--el-color-danger);
}
.task-status.is-done,
.task-status.is-cancelled {
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-dark);
}
.task-status:disabled {
  cursor: default;
  opacity: 0.6;
}
.report-assist li span,
.assist-hint {
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}
.assist-hint {
  margin: 0;
}
.report-meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(220px, 320px));
  gap: 20px;
  padding: 20px;
  background: var(--el-bg-color);
  border-radius: 8px;
  margin-bottom: 20px;
}
.report-meta :deep(.el-form-item) {
  margin-bottom: 0;
  min-width: 0;
}
.report-meta :deep(.el-date-editor),
.report-meta :deep(.el-select) {
  width: 100%;
}
.report-toolbar {
  border: 1px solid var(--el-border-color);
  background: var(--el-bg-color);
  --w-e-toolbar-bg-color: var(--el-bg-color);
  --w-e-toolbar-color: var(--el-text-color-primary);
  --w-e-toolbar-active-bg-color: var(--el-fill-color);
}
.report-toolbar.is-saving {
  pointer-events: none;
  opacity: 0.6;
}
.report-paper {
  width: 100%;
  box-sizing: border-box;
  margin: 24px 0 0;
  padding: 32px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  box-shadow: var(--el-box-shadow-lighter);
}
.report-paper h1 {
  margin: 0 0 32px;
  padding-bottom: 24px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  font-size: 30px;
}
.report-block {
  padding: 12px 0 24px;
}
.report-block h3 {
  margin: 0 0 12px;
  font-size: 18px;
}
.required {
  color: var(--el-color-danger);
}
.report-editor {
  min-height: 160px;
  --w-e-textarea-bg-color: var(--el-bg-color);
  --w-e-textarea-color: var(--el-text-color-primary);
  --w-e-textarea-border-color: var(--el-border-color);
}
.report-editor :deep(.w-e-text-container) {
  min-height: 160px;
}
.report-editor :deep(.w-e-text-placeholder) {
  top: 0;
  left: 0;
  line-height: 1.5;
  font-style: normal;
}
.report-editor :deep(.w-e-text-container [data-slate-editor]) {
  border-top: 0;
  padding: 0;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.report-editor :deep(.w-e-text-container [data-slate-editor] p) {
  margin: 0 0 4px;
  line-height: 1.5;
}
.review-panel {
  margin-top: 20px;
  padding: 20px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
}
.review-panel h3 {
  margin: 0 0 12px;
  font-size: 16px;
}
.review-panel p {
  margin: 12px 0 0;
  white-space: pre-wrap;
  line-height: 1.7;
}
.is-active .report-editor {
  box-shadow: 0 1px var(--el-color-primary-light-7);
}
@media (max-width: 900px) {
  .report-workspace,
  .report-meta {
    grid-template-columns: 1fr;
  }
  .report-assist {
    position: static;
    max-height: none;
  }
  .report-paper {
    padding: 28px;
  }
}
@media (max-width: 560px) {
  .report-meta {
    grid-template-columns: 1fr;
  }
  .report-paper {
    padding: 20px 16px;
  }
}
</style>
