<script setup lang="ts">
import { computed } from "vue";
import { Bell, Calendar, DataAnalysis, MagicStick } from "@element-plus/icons-vue";
import { message } from "@/utils/message";
import type { PortraitOverview } from "@plugins/edu/web/src/api/educationPortrait";

const assistantName = __PRODUCT_BRANDING__.assistant_name;
const props = defineProps<{
  overview: Pick<PortraitOverview, "preparation" | "monthly_preparation" | "workload" | "period">;
  tasks: { title: string; period: string; status: string }[];
  totalTasks: number;
  tasksLoading: boolean;
  tasksUnavailable: boolean;
  canManage: boolean;
}>();
const emit = defineEmits<{ showTasks: []; generateTask: [title: string] }>();
const preparation = computed(() => props.overview.monthly_preparation || {
  status: "empty", expected_count: null, submitted_count: null, rate: null });
const outstanding = computed(() => preparation.value.expected_count === null || preparation.value.submitted_count === null
  ? null : Math.max(0, preparation.value.expected_count - preparation.value.submitted_count));
const nextTask = computed(() => props.tasks[0]);
const actionTitle = computed(() => {
  if (props.tasksLoading || props.tasksUnavailable) return "核对近期教学安排";
  if (nextTask.value) return "推进待办成长任务";
  if (outstanding.value) return "核对并补齐教案";
  return "制定下一阶段教学改进计划";
});
const taskStatus = computed(() => {
  if (props.tasksLoading) return "正在读取成长任务";
  if (props.tasksUnavailable) return "暂未读取到成长任务";
  return nextTask.value ? `${props.tasks.length} 项待推进` : "暂无待推进任务";
});

function askAssistant() {
  const plan = outstanding.value === null
    ? "本月暂无可用的教案提交统计"
    : `本月仍有 ${outstanding.value} 项教案待补齐`;
  const tasks = props.tasksLoading || props.tasksUnavailable
    ? "成长任务统计暂不可用" : `有 ${props.tasks.length} 项待推进的成长任务`;
  const question = `请根据以下信息，给出一周内可执行的教师成长计划。
${plan}，${tasks}。请优先安排临近截止的任务，并给出可验证的完成标准。`;
  if (window.AgentRuntimeWidget?.ask(question)) return;
  message(`${assistantName}正在初始化，请稍后再试`, { type: "warning" });
}
</script>

<template>
  <section class="surface-card ai-companion-card">
    <header class="ai-companion-header">
      <div class="ai-identity">
        <span class="ai-mark"><MagicStick /></span>
        <div>
          <div class="ai-title-line">
            <h3>{{ assistantName }} · 教师成长陪伴</h3>
            <el-tag size="small" effect="plain">AI 成长助手</el-tag>
          </div>
          <p>结合正式课表、教案提交与成长任务，安排下一步教学改进。</p>
        </div>
      </div>
    </header>

    <div class="ai-assessment-summary">
      <div class="assessment-copy">
        <span>建议优先事项</span>
        <strong>{{ actionTitle }}</strong>
        <p>可与{{ assistantName }}讨论具体步骤和完成标准。</p>
      </div>
      <dl class="assessment-meta">
        <div><dt>当前学期</dt><dd>{{ overview.period?.term_name || "未设置" }}</dd></div>
        <div><dt>成长任务</dt><dd>{{ taskStatus }}</dd></div>
      </dl>
    </div>

    <div class="ai-capability-rail">
      <article class="ai-capability-item decision">
        <span class="capability-icon"><DataAnalysis /></span>
        <div class="capability-copy">
          <span>本月教案提交</span>
          <strong v-if="preparation.expected_count">已提交 {{ preparation.submitted_count }} / {{ preparation.expected_count }} 项</strong>
          <strong v-else>{{ preparation.status === "no_period" ? "暂未设置学期" : "暂无应交教案" }}</strong>
          <p v-if="outstanding">还有 {{ outstanding }} 项可核对或补齐。</p>
        </div>
      </article>
      <article class="ai-capability-item resource">
        <span class="capability-icon"><Calendar /></span>
        <div class="capability-copy">
          <span>本周任课</span>
          <strong v-if="overview.workload.periods !== null">{{ overview.workload.periods }} 节</strong>
          <strong v-else>课时暂不可统计</strong>
          <p>{{ overview.workload.message }}</p>
        </div>
      </article>
      <article class="ai-capability-item alert">
        <span class="capability-icon"><Bell /></span>
        <div class="capability-copy">
          <span>成长任务</span>
          <strong>{{ nextTask?.title || taskStatus }}</strong>
          <p v-if="nextTask">{{ nextTask.period }} · {{ nextTask.status }}</p>
          <el-button v-if="totalTasks" link type="primary" @click="emit('showTasks')">查看任务</el-button>
        </div>
      </article>
    </div>

    <footer class="ai-action-bar">
      <div>
        <span class="action-mark"><MagicStick /></span>
        <p><span>下一步</span><strong>{{ actionTitle }}</strong></p>
      </div>
      <div class="ai-action-buttons">
        <el-button data-action="primary" class="discussion-button" @click="askAssistant">
          与{{ assistantName }}讨论
        </el-button>
        <el-button v-if="canManage" data-action="primary" type="primary" @click="emit('generateTask', actionTitle)">
          生成成长任务
        </el-button>
      </div>
    </footer>
  </section>
</template>

<style lang="scss" scoped>
.ai-companion-card {
  padding: 0;
  margin-bottom: 18px;
  overflow: hidden;
}

.ai-companion-header {
  display: flex;
  gap: 22px;
  align-items: center;
  padding: 18px 22px;
  background: linear-gradient(90deg, #f5f9fe, #fbfdff);
  border-bottom: 1px solid #e8eff7;
}

.ai-identity {
  display: flex;
  flex: 1;
  gap: 12px;
  align-items: center;
  min-width: 0;
}

.ai-mark,
.action-mark {
  display: grid;
  flex: none;
  place-items: center;
  color: #fff;
  background: linear-gradient(135deg, #1f66aa, #5a9ddb);
  box-shadow: 0 6px 14px rgb(35 103 169 / 20%);
}

.ai-mark {
  width: 40px;
  height: 40px;
  border-radius: 12px;
}

.ai-mark svg,
.action-mark svg {
  width: 19px;
  height: 19px;
}

.ai-title-line {
  display: flex;
  gap: 9px;
  align-items: center;
}

.ai-title-line h3 {
  margin: 0;
  font-size: 17px;
  color: #173f67;
}

.ai-title-line :deep(.el-tag) {
  color: #4b78a5;
  background: #fff;
  border-color: #cfe0f1;
}

.ai-identity p {
  margin: 5px 0 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: #7f92a8;
  white-space: nowrap;
}

.ai-assessment-summary {
  display: flex;
  gap: 26px;
  align-items: center;
  justify-content: space-between;
  padding: 20px 24px 18px;
}

.assessment-copy {
  min-width: 0;
}

.assessment-copy > span,
.capability-copy > span,
.ai-action-bar p > span {
  display: block;
  margin-bottom: 5px;
  font-size: 11px;
  color: #8598ad;
}

.assessment-copy > strong {
  display: block;
  font-size: 18px;
  color: #1e456d;
}

.assessment-copy > p {
  margin: 7px 0 0;
  font-size: 12px;
  line-height: 1.65;
  color: #8192a6;
}

.assessment-meta {
  display: grid;
  flex: none;
  grid-template-columns: repeat(3, minmax(105px, 1fr));
  gap: 0;
  margin: 0;
}

.assessment-meta div {
  padding: 0 19px;
  border-left: 1px solid #e4ebf3;
}

.assessment-meta dt {
  margin-bottom: 5px;
  font-size: 11px;
  color: #95a4b5;
}

.assessment-meta dd {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: #3c5a78;
}

.ai-capability-rail {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin: 0 24px;
  background: #fbfcfe;
  border: 1px solid #e8eef5;
  border-radius: 12px;
}

.ai-capability-item {
  display: flex;
  gap: 12px;
  min-width: 0;
  padding: 18px 20px;
}

.ai-capability-item + .ai-capability-item {
  border-left: 1px solid #e7edf4;
}

.capability-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  color: #2874bc;
  background: #eaf4ff;
  border-radius: 10px;
}

.capability-icon svg {
  width: 17px;
  height: 17px;
}

.resource .capability-icon {
  color: #278f76;
  background: #e9f8f3;
}

.alert .capability-icon {
  color: #d88824;
  background: #fff3e2;
}

.capability-copy {
  min-width: 0;
}

.capability-copy strong {
  display: block;
  min-height: 40px;
  font-size: 13px;
  line-height: 1.55;
  color: #3b5773;
}

.capability-copy strong em {
  display: inline-block;
  padding: 1px 6px;
  margin-left: 6px;
  font-size: 10px;
  font-style: normal;
  font-weight: 500;
  color: #cc7d17;
  background: #fff4e3;
  border-radius: 6px;
}

.capability-copy p {
  min-height: 38px;
  margin: 7px 0 3px;
  font-size: 11px;
  line-height: 1.65;
  color: #8b9aac;
}

.capability-copy :deep(.el-button) {
  padding: 0;
  font-size: 12px;
}

.ai-action-bar {
  display: flex;
  gap: 20px;
  align-items: center;
  justify-content: space-between;
  padding: 16px 24px 18px;
}

.ai-action-bar > div:first-child {
  display: flex;
  gap: 11px;
  align-items: center;
  min-width: 0;
}

.action-mark {
  width: 34px;
  height: 34px;
  border-radius: 10px;
}

.ai-action-bar p {
  display: grid;
  grid-template-columns: auto auto;
  column-gap: 8px;
  align-items: baseline;
  margin: 0;
}

.ai-action-bar p > span {
  grid-column: 1 / -1;
  margin-bottom: 2px;
}

.ai-action-bar p > strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  color: #3c5874;
  white-space: nowrap;
}

.ai-action-bar p > em {
  font-size: 11px;
  font-style: normal;
  color: #96a4b5;
}

.ai-action-buttons {
  display: flex;
  flex: none;
  align-items: center;
}

.discussion-button {
  --el-button-text-color: #fff;
  --el-button-bg-color: #8064dc;
  --el-button-border-color: #8064dc;
  --el-button-hover-text-color: #fff;
  --el-button-hover-bg-color: #7054ca;
  --el-button-hover-border-color: #7054ca;
}

@media (width <= 1180px) {
  .ai-companion-header {
    flex-wrap: wrap;
  }

  .ai-identity {
    flex-basis: calc(100% - 150px);
  }

  .assessment-schedule {
    order: 3;
    width: 100%;
  }

  .ai-assessment-summary {
    align-items: flex-start;
  }

  .assessment-meta {
    grid-template-columns: 1fr;
    gap: 8px;
    min-width: 190px;
  }

  .assessment-meta div {
    padding: 0 0 0 14px;
  }
}

@media (width <= 900px) {
  .ai-assessment-summary,
  .ai-action-bar {
    flex-direction: column;
    align-items: stretch;
  }

  .assessment-meta {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .ai-capability-rail {
    grid-template-columns: 1fr;
  }

  .ai-capability-item + .ai-capability-item {
    border-top: 1px solid #e7edf4;
    border-left: 0;
  }

  .capability-copy strong,
  .capability-copy p {
    min-height: 0;
  }

  .ai-action-buttons {
    justify-content: flex-end;
  }
}

@media (width <= 620px) {
  .ai-companion-header {
    padding: 17px;
  }

  .ai-identity {
    flex-basis: 100%;
  }

  .ai-identity p {
    white-space: normal;
  }

  .ai-assessment-summary {
    padding: 18px;
  }

  .assessment-meta {
    grid-template-columns: 1fr;
  }

  .ai-capability-rail {
    margin: 0 16px;
  }

  .ai-capability-item {
    padding: 16px;
  }

  .ai-action-bar {
    padding: 16px 18px 18px;
  }

  .ai-action-bar p {
    grid-template-columns: 1fr;
  }

  .ai-action-bar p > strong {
    white-space: normal;
  }

  .ai-action-buttons {
    display: grid;
    grid-template-columns: 1fr 1fr;
  }
}
</style>
