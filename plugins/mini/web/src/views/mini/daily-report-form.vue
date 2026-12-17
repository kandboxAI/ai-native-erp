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
} from "@plugins/mini/web/src/api/miniDailyReport";
import { reportHtml, reportText } from "./components/dailyReportContent";

const route = useRoute();
const router = useRouter();
const editingId =
  route.query.mode === "edit" ? String(route.query.id || "") : "";
const options = ref<DailyReportOptions>();
const loading = ref(true);
const ready = ref(false);
const failure = ref("");
const saving = ref(false);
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
  project_id: null,
  task_id: null,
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
const tasks = computed(
  () =>
    options.value?.tasks.filter(
      (item) => item.project_id === form.project_id,
    ) || [],
);
const initialSnapshot = ref("");
let active = true;
const dirty = computed(
  () =>
    ready.value &&
    initialSnapshot.value !== "" &&
    JSON.stringify(form) !== initialSnapshot.value,
);

function created(key: ContentKey, editor: IDomEditor) {
  editors[key] = editor;
  form[key] = editor.getHtml();
  if (Object.keys(editors).length === sections.length)
    initialSnapshot.value = JSON.stringify(form);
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
  if (saving.value) return false;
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
  if (dirty.value || saving.value) {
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
      Object.assign(form, {
        report_date: row.report_date,
        project_id: row.project_id,
        task_id: row.task_id,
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
watch(saving, (value) =>
  Object.values(editors).forEach((editor) =>
    value ? editor.disable() : editor.enable(),
  ),
);
onBeforeUnmount(() => {
  active = false;
  window.removeEventListener("beforeunload", beforeUnload);
  Object.values(editors).forEach((editor) => editor.destroy());
});
async function save() {
  if (saving.value || !ready.value) return;
  if (!form.report_date || !reportText(form.work_content)) {
    ElMessage.warning("请填写日期和今日工作内容");
    return;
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
      return;
    }
  }
  saving.value = true;
  try {
    const response = await dailyReportApi.save(editingId, {
      ...form,
      ...content,
      project_id: form.project_id || null,
      task_id: form.task_id || null,
    });
    if (response.code !== 0) throw new Error(response.message);
    initialSnapshot.value = JSON.stringify(form);
    ElMessage.success("日报已汇报");
    saving.value = false;
    back();
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "日报保存失败，请重试",
    );
  } finally {
    saving.value = false;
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
        <el-form-item label="关联项目">
          <el-select
            v-model="form.project_id"
            filterable
            clearable
            placeholder="可不关联"
            @change="form.task_id = null"
          >
            <el-option
              v-for="item in options?.projects"
              :key="item.id"
              :label="item.project_name"
              :value="item.id"
            />
            <el-option
              v-if="
                form.project_id &&
                !options?.projects.some((item) => item.id === form.project_id)
              "
              :value="form.project_id"
              label="原项目已不可用，请重新选择或清空"
              disabled
            />
          </el-select>
        </el-form-item>
        <el-form-item label="关联任务">
          <el-select
            v-model="form.task_id"
            filterable
            clearable
            :disabled="!form.project_id"
            placeholder="选择本人负责或参与的任务"
          >
            <el-option
              v-for="item in tasks"
              :key="item.id"
              :label="item.task_name"
              :value="item.id"
            />
            <el-option
              v-if="
                form.task_id && !tasks.some((item) => item.id === form.task_id)
              "
              :value="form.task_id"
              label="原任务已不可用，请重新选择或清空"
              disabled
            />
          </el-select>
        </el-form-item>
      </el-form>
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
    </template>
    <div class="erp-form-actions report-actions">
      <div class="erp-form-actions__primary">
        <el-button :disabled="saving" @click="back">{{
          ready ? "取消" : "返回列表"
        }}</el-button>
        <el-button v-if="ready" type="primary" :loading="saving" @click="save"
          >保存汇报</el-button
        >
      </div>
    </div>
  </section>
</template>

<style scoped>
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
.report-meta {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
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
.report-actions {
  justify-content: center;
}
.report-actions .erp-form-actions__primary {
  justify-content: center;
  margin-left: 0;
}
.is-active .report-editor {
  box-shadow: 0 1px var(--el-color-primary-light-7);
}
@media (max-width: 900px) {
  .report-meta {
    grid-template-columns: repeat(2, minmax(0, 1fr));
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
