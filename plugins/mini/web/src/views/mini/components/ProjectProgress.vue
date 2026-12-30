<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import ListPagination from "@/components/ListPagination/index.vue";
import { useRouter } from "vue-router";
import { getHttpErrorMessage } from "@/utils/http";
import { useSampleApi, type ProgressBrief, type ProgressPeriod, type ProgressRecord, type ProgressFilter } from "@plugins/mini/web/src/api/mini";
import { projectLocation } from "./projectNavigation";

const props = defineProps<{ current?: { id: string; project_name: string } }>();
const { projectProgress, progressHistory, progressDetail, saveProgress } = useSampleApi();
const router = useRouter();
const busy = ref(false);
const project = ref({ id: "", project_name: "" });
const period = ref<ProgressPeriod>("recent");
const question = ref("");
const result = ref<ProgressBrief>();
const draft = ref("");
const showResult = ref(false);
const edited = computed(() => !!result.value && draft.value !== result.value.summary_text);
const modes = [
  { label: "进度分析", value: "recent" },
  { label: "本周周报", value: "this_week" },
  { label: "上周周报", value: "last_week" },
];
const historyVisible = ref(false);
const historyLoading = ref(false);
const historyError = ref(false);
const filter = ref<ProgressFilter>("all");
const page = ref(1);
const total = ref(0);
const records = ref<ProgressRecord[]>([]);
const fromHistory = ref(false);
let listRequest = 0;
let request = 0;

function label(row: ProgressRecord) {
  if (row.finalized_at) return "正式周报";
  if (row.is_weekly === null) return "早期记录";
  return row.is_weekly ? "周报草稿" : "进度分析";
}
function generated(value: string) {
  return new Date(value).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false });
}
async function history(p = 1) {
  const seq = ++listRequest;
  historyVisible.value = true;
  historyLoading.value = true;
  historyError.value = false;
  page.value = p;
  records.value = [];
  try {
    const response = await progressHistory(project.value.id, filter.value, p);
    if (seq !== listRequest) return;
    if (response.code !== 0) throw new Error(response.message);
    records.value = response.data.items;
    total.value = response.data.total;
  } catch (error) {
    if (seq === listRequest) {
      historyError.value = true;
      ElMessage.error(getHttpErrorMessage(error, "历史记录加载失败"));
    }
  } finally {
    if (seq === listRequest) historyLoading.value = false;
  }
}
async function readRecord(row: ProgressRecord) {
  if (busy.value) return;
  if (row.id === result.value?.id && edited.value) {
    historyVisible.value = false;
    showResult.value = true;
    return;
  }
  if (!(await discard())) return;
  const token = ++request;
  busy.value = true;
  try {
    const response = await progressDetail(project.value.id, row.id);
    if (token !== request || !historyVisible.value) return;
    if (response.code !== 0) return ElMessage.error(response.message);
    result.value = response.data;
    draft.value = response.data.summary_text;
    fromHistory.value = true;
    historyVisible.value = false;
    showResult.value = true;
  } catch (error) {
    if (token === request) ElMessage.error(getHttpErrorMessage(error, "读取失败，请重试"));
  } finally {
    if (token === request) busy.value = false;
  }
}
async function save(finalize: boolean) {
  const row = result.value;
  if (busy.value || !row?.can_edit || !draft.value.trim()) return;
  if (finalize) {
    const ok = await ElMessageBox.confirm(
      `统计期为 ${row.since} 至 ${row.until}。定稿后，本项目负责人和授权管理人员可查看正文和关联依据。每周仅一份，定稿后不可修改，请核对敏感信息。`,
      "确认定稿", { confirmButtonText: "确认定稿", cancelButtonText: "再检查一下", type: "warning" }
    ).then(() => true).catch(() => false);
    if (!ok || row !== result.value) return;
  }
  const token = ++request;
  busy.value = true;
  try {
    const response = await saveProgress(project.value.id, row.id, row.revision, draft.value, finalize);
    if (token !== request) return;
    if (response.code !== 0) return ElMessage.error(response.message);
    result.value = { ...row, ...response.data };
    draft.value = response.data.summary_text;
    ElMessage.success(finalize ? "周报已定稿" : "已保存修改");
  } catch (error) {
    if (token === request) ElMessage.error(getHttpErrorMessage(error, "保存失败，编辑内容已保留"));
  } finally {
    if (token === request) busy.value = false;
  }
}
function open(row: { id: string; project_name: string }) {
  request++;
  listRequest++;
  historyVisible.value = fromHistory.value = false;
  project.value = { id: row.id, project_name: row.project_name };
  period.value = "recent";
  question.value = draft.value = "";
  showResult.value = false;
  result.value = undefined;
  busy.value = false;
}
if (props.current) open(props.current);
defineExpose({ open, canLeave: discard });
async function discard() {
  if (busy.value) return false;
  if (!edited.value) return true;
  return ElMessageBox.confirm("正文有未保存的修改，确定放弃吗？", "放弃修改")
    .then(() => true).catch(() => false);
}
async function change(value: ProgressPeriod) {
  if (busy.value || value === period.value || !(await discard())) return;
  period.value = value;
  showResult.value = false;
  result.value = undefined;
  draft.value = "";
}
async function generate() {
  if (busy.value || !(await discard())) return;
  const token = ++request;
  busy.value = true;
  try {
    const response = await projectProgress(project.value.id, question.value.trim(), period.value);
    if (token !== request) return;
    if (response.code !== 0) return ElMessage.error(response.message);
    result.value = response.data;
    fromHistory.value = false;
    draft.value = response.data.summary_text;
    showResult.value = true;
  } catch (error) {
    if (request === token) ElMessage.error(getHttpErrorMessage(error, "生成失败，请稍后重试"));
  } finally {
    if (request === token) busy.value = false;
  }
}
async function copy() {
  try {
    await navigator.clipboard.writeText(draft.value);
    ElMessage.success("已复制");
  } catch {
    ElMessage.warning("无法访问剪贴板，请选中正文手动复制");
  }
}
async function follow(task_id: string) {
  if (!(await discard())) return;
  draft.value = result.value?.summary_text ?? "";
  void router.push(projectLocation(router, project.value.id, "list", { task_id }));
}
</script>

<template>
  <section>
    <div class="heading">
      <h3>AI 进度分析与周报</h3>
      <el-button link type="primary" :disabled="busy" @click="history()">历史记录</el-button>
    </div>
    <div class="brief">
      <el-radio-group :model-value="period" :disabled="busy" @update:model-value="change($event as ProgressPeriod)">
        <el-radio-button v-for="m in modes" :key="m.value" :value="m.value">{{ m.label }}</el-radio-button>
      </el-radio-group>
      <span class="note">{{ period === "recent" ? "近 21 天" : period === "this_week" ? "本周一至今天" : "上周一至周日" }}的已提交日报与任务完成记录 · 风险按当前状态计算</span>
      <el-input v-model="question" maxlength="200" show-word-limit :disabled="busy" clearable
        placeholder="可选，填写关注点" />
    </div>
    <div class="erp-form-actions">
      <el-button v-if="result" :disabled="busy" @click="showResult = true">查看结果</el-button>
      <el-button type="primary" :loading="busy" @click="generate">
        {{ result && !fromHistory ? "重新生成" : period === "recent" ? "分析进度" : "生成周报" }}
      </el-button>
    </div>
    <el-drawer v-model="historyVisible" title="历史记录" append-to-body size="min(480px, 96vw)">
      <p class="note">{{ project.project_name }} · 我的记录及项目正式周报</p>
      <el-radio-group v-model="filter" class="filters" :disabled="busy" @change="history()">
        <el-radio-button value="all">全部</el-radio-button>
        <el-radio-button value="analysis">进度分析</el-radio-button>
        <el-radio-button value="weekly">周报</el-radio-button>
        <el-radio-button value="final">已定稿</el-radio-button>
      </el-radio-group>
      <div v-loading="historyLoading || busy" class="records">
        <el-button v-if="historyError" @click="history(page)">重新加载</el-button>
        <el-empty v-else-if="!records.length && !historyLoading" description="暂无记录" />
        <button v-for="row in records" :key="row.id" type="button" class="record" @click="readRecord(row)">
          <span><el-tag :type="row.finalized_at ? 'success' : 'info'" size="small">{{ label(row) }}</el-tag>
            {{ row.since ? row.since + " 至 " + row.until : "" }}</span>
          <span v-if="row.question" class="question">{{ row.question }}</span>
          <span class="note">生成于 {{ generated(row.generated_at) }}</span>
        </button>
      </div>
      <ListPagination v-if="total > 10 && !historyError" layout="prev, pager, next" :total="total" :current-page="page"
        :page-size="10" :disabled="historyLoading || busy" @current-change="history" />
    </el-drawer>
    <el-dialog v-model="showResult" append-to-body width="min(840px, 94vw)" align-center
      :title="project.project_name + ' · ' + (result ? label(result) : '')">
      <div v-if="result" class="brief report">
        <div class="note">生成于 {{ generated(result.generated_at) }}
          <span v-if="result.finalized_at"> · 定稿于 {{ generated(result.finalized_at) }}</span>
        </div>
        <el-alert v-if="result.warning" :title="result.warning" type="warning" :closable="false" />
        <div v-if="result.facts" class="stats">
          <span>本期完成 <b>{{ result.facts.completed }}</b></span>
          <span>关联日报 <b>{{ result.report_count }}</b></span>
          <span>当前逾期 <b>{{ result.facts.overdue }}</b></span>
          <span>当前阻塞 <b>{{ result.facts.blocked }}</b></span>
        </div>
        <el-input v-model="draft" type="textarea" :autosize="{ minRows: 7, maxRows: 14 }" :readonly="!result.can_edit" :disabled="busy" />
        <span class="note">{{ !result.can_edit ? "正式周报已定稿，只读。" : edited ? "有未保存的修改" : "正文已保存在历史记录中" }}</span>
        <details v-if="result.tasks?.length">
          <summary>关联任务（{{ result.tasks.length }}）</summary>
          <div class="scroll">
            <div v-for="(task, i) in result.tasks" :key="i" class="risk">
              <el-button v-if="task.task_id" link type="primary" @click="follow(task.task_id)">{{ task.name }}</el-button>
              <span v-else>{{ task.name }}</span>
            </div>
          </div>
        </details>
        <details v-if="result.reports?.length">
          <summary>关联日报（{{ result.reports.length }}）</summary>
          <div class="scroll">
            <div v-for="(report, i) in result.reports" :key="i" class="source">
              <b>{{ report.report_date || "日报已不可用" }}</b><span>{{ report.tasks }}</span>
            </div>
          </div>
        </details>
        <details v-if="result.risks?.length" open>
          <summary>需跟进的任务（{{ result.risks.length }}）</summary>
          <div class="scroll">
            <div v-for="r in result.risks" :key="r.task_id" class="risk">
              <el-button type="primary" link :disabled="busy" @click="follow(r.task_id)">{{ r.task_name }}</el-button>
              <span>{{ r.status }} · {{ r.planned_end_on || "未排期" }} {{ r.overdue ? "已逾期" : "" }}</span>
            </div>
          </div>
        </details>
        <details v-if="result.sources?.length">
          <summary>日报依据（{{ result.since }} 至 {{ result.until }}）</summary>
          <div class="scroll">
            <div v-for="(row, i) in result.sources" :key="i" class="source">
              <b>{{ row.report_date }}</b>
              <span v-if="row.work_tasks.length">工作 · {{ row.work_tasks.join("、") }}</span>
              <span v-if="row.blocked_tasks.length">阻碍 · {{ row.blocked_tasks.join("、") }}</span>
            </div>
          </div>
        </details>
        <span v-if="(result.task_count ?? 0) > 80 || (result.report_count ?? 0) > 40" class="note">统计覆盖全部记录，AI 参考最多 80 项任务和 40 份日报。</span>
      </div>
      <template #footer>
        <el-button @click="showResult = false">关闭</el-button>
        <el-button :disabled="!draft.trim()" @click="copy">复制正文</el-button>
        <el-button v-if="result?.can_edit" :type="result.is_weekly ? 'default' : 'primary'"
          :disabled="!edited || !draft.trim() || busy" @click="save(false)">保存修改</el-button>
        <el-button v-if="result?.is_weekly && result.can_edit" type="primary"
          :disabled="!draft.trim() || busy" @click="save(true)">定稿</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.heading { display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; }
.heading h3 { margin: 0; font-size: 16px; }
.filters { margin: 16px 0; }
.records { min-height: 100px; margin-bottom: 20px; }
.record { display: grid; gap: 8px; width: 100%; padding: 14px 8px; text-align: left; color: var(--el-text-color-primary); background: transparent; border: 0; border-bottom: 1px solid var(--el-border-color-lighter); cursor: pointer; }
.record:hover { background: var(--el-fill-color-light); }
.question { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.brief { display: grid; gap: 12px; grid-template-columns: minmax(0, 1fr); }
.report { max-height: 68vh; overflow-y: auto; }
.note { font-size: 13px; color: var(--el-text-color-secondary); }
.stats, .risk, .source { display: flex; flex-wrap: wrap; gap: 8px 16px; justify-content: space-between; }
.stats { background: var(--el-fill-color-light); padding: 14px; border-radius: 6px; }
.stats b { font-size: 18px; margin-left: 4px; }
summary { cursor: pointer; font-weight: 600; padding: 6px 0; }
.scroll { max-height: 180px; overflow: auto; }
.risk, .source { padding: 8px 0; border-top: 1px solid var(--el-border-color-lighter); overflow-wrap: anywhere; }
.risk .el-button { white-space: normal; text-align: left; }
.source { justify-content: flex-start; }
</style>
