<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useRouter } from "vue-router";
import { getHttpErrorMessage } from "@/utils/http";
import { useSampleApi, type ProgressBrief, type ProgressPeriod } from "@plugins/mini/web/src/api/mini";
import { projectLocation } from "./projectNavigation";

const { projectProgress } = useSampleApi();
const router = useRouter();
const visible = ref(false);
const busy = ref(false);
const project = ref({ id: "", project_name: "" });
const period = ref<ProgressPeriod>("recent");
const question = ref("");
const result = ref<ProgressBrief>();
const draft = ref("");
const edited = computed(() => !!result.value && draft.value !== result.value.summary_text);
const modes = [
  { label: "进度分析", value: "recent" },
  { label: "本周周报", value: "this_week" },
  { label: "上周周报", value: "last_week" },
];
let request = 0;
function open(row: { id: string; project_name: string }) {
  request++;
  project.value = { id: row.id, project_name: row.project_name };
  period.value = "recent";
  question.value = draft.value = "";
  result.value = undefined;
  busy.value = false;
  visible.value = true;
}
defineExpose({ open });
async function discard() {
  if (!edited.value) return true;
  return ElMessageBox.confirm("编辑内容仅保留在此窗口，请先复制需要的文字。确定放弃修改？", "放弃修改")
    .then(() => true).catch(() => false);
}
async function close(done: () => void) {
  if (await discard()) {
    request++;
    done();
  }
}
async function change(value: ProgressPeriod) {
  if (busy.value || value === period.value || !(await discard())) return;
  period.value = value;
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
    draft.value = response.data.summary_text;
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
  visible.value = false;
  void router.push(projectLocation(router, project.value.id, "list", { task_id }));
}
</script>

<template>
  <el-dialog v-model="visible" :title="project.project_name + ' · 分析与周报'" append-to-body
    width="min(760px, 96vw)" top="5vh" :close-on-click-modal="false" :before-close="close">
    <div class="brief">
      <el-radio-group :model-value="period" :disabled="busy" @update:model-value="change($event as ProgressPeriod)">
        <el-radio-button v-for="m in modes" :key="m.value" :value="m.value">{{ m.label }}</el-radio-button>
      </el-radio-group>
      <span class="note">{{ period === "recent" ? "近 21 天" : period === "this_week" ? "本周一至今天" : "上周一至周日" }}的已提交日报与任务完成记录 · 风险按当前状态计算</span>
      <el-input v-model="question" maxlength="200" show-word-limit :disabled="busy" clearable
        placeholder="可选，填写关注点，例如哪些任务需要我协调？" />
      <template v-if="result">
        <el-alert v-if="result.warning" :title="result.warning" type="warning" :closable="false" />
        <div class="stats">
          <span>本期完成 <b>{{ result.facts.completed }}</b></span>
          <span>关联日报 <b>{{ result.report_count }}</b></span>
          <span>当前逾期 <b>{{ result.facts.overdue }}</b></span>
          <span>当前阻塞 <b>{{ result.facts.blocked }}</b></span>
        </div>
        <el-input v-model="draft" type="textarea" :autosize="{ minRows: 7, maxRows: 14 }" :disabled="busy" />
        <span class="note">可编辑后复制，修改仅保留在本窗口。请核实内容后再分享。</span>
        <details v-if="result.risks.length" open>
          <summary>需跟进的任务（{{ result.risks.length }}）</summary>
          <div class="scroll">
            <div v-for="r in result.risks" :key="r.task_id" class="risk">
              <el-button type="primary" link :disabled="busy" @click="follow(r.task_id)">{{ r.task_name }}</el-button>
              <span>{{ r.status }} · {{ r.planned_end_on || "未排期" }} {{ r.overdue ? "已逾期" : "" }}</span>
            </div>
          </div>
        </details>
        <details v-if="result.sources.length">
          <summary>日报依据（{{ result.since }} 至 {{ result.until }}）</summary>
          <div class="scroll">
            <div v-for="(row, i) in result.sources" :key="i" class="source">
              <b>{{ row.report_date }}</b>
              <span v-if="row.work_tasks.length">工作 · {{ row.work_tasks.join("、") }}</span>
              <span v-if="row.blocked_tasks.length">阻碍 · {{ row.blocked_tasks.join("、") }}</span>
            </div>
          </div>
        </details>
        <span v-if="result.task_count > 80 || result.report_count > 40" class="note">统计覆盖全部记录，AI 参考最多 80 项任务和 40 份日报。</span>
      </template>
    </div>
    <template #footer>
      <div class="erp-form-actions">
        <el-button v-if="result" :disabled="busy || !draft.trim()" @click="copy">复制正文</el-button>
        <el-button type="primary" :loading="busy" @click="generate">
          {{ result ? "重新生成" : period === "recent" ? "分析进度" : "生成周报" }}
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.brief { display: grid; gap: 12px; grid-template-columns: minmax(0, 1fr); }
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
