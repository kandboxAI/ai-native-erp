<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import AiEntry from "@/components/AiEntry/index.vue";
import { reportText } from "./dailyReportContent";
import {
  useSampleApi,
  type TaskCollaboration,
  type ProjectTaskRow,
  type ProjectTaskOptions,
  type TaskNode,
} from "@plugins/mini/web/src/api/mini";

const props = defineProps<{
  task: ProjectTaskRow;
  statuses: ProjectTaskOptions["statuses"];
  canManage: boolean;
  status: string;
  priority: string;
}>();
const emit = defineEmits<{ close: []; edit: [] }>();
const { taskCollaboration, getTaskOutline } = useSampleApi();
const api = taskCollaboration(
  props.task.project_id,
  props.task.id,
);
const data = ref<TaskCollaboration>({
  subtasks: [],
  activities: [],
  has_more: false,
});
const subtasks = computed(() => data.value.subtasks ?? []);
const done = computed(
  () => subtasks.value.filter((item) => item.is_done).length,
);
const busy = ref(false);
const failed = ref(false);
const title = ref("");
const comment = ref("");
const selected = ref("");
const choosing = ref(false);
const choices = ref<TaskNode[]>([]);
const names = computed(() => new Map(props.statuses.map(s => [s.value, s.label])));
const groups = computed(() => [
  { title: "前置任务", successor: false, rows: data.value.predecessors ?? [] },
  { title: "后置任务", successor: true, rows: data.value.successors ?? [] },
]);
const pending = computed(() => data.value.predecessors?.filter(n => n.status_code !== "done").length ?? 0);
async function choose() {
  busy.value = true;
  try {
    const result = await getTaskOutline(props.task.project_id);
    if (result.code !== 0) throw new Error(result.message);
    const excluded = new Set([props.task.id, ...groups.value.flatMap(g => g.rows.map(n => n.id))]);
    function leaves(items: TaskNode[]): TaskNode[] {
      return items.flatMap(n => n.children.length ? leaves(n.children) : excluded.has(n.id) ? [] : [n]);
    }
    choices.value = leaves(result.data.items);
    selected.value = "";
    choosing.value = true;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "可选任务加载失败");
  } finally {
    busy.value = false;
  }
}

async function canClose() {
  if (busy.value) return false;
  if (!title.value.trim() && !comment.value.trim()) return true;
  try {
    await ElMessageBox.confirm(
      "检查项或评论尚未提交，确定放弃草稿？",
      "离开任务详情",
      { type: "warning" },
    );
    return true;
  } catch {
    return false;
  }
}
defineExpose({ canClose });
async function leave(edit = false) {
  if (!(await canClose())) return;
  if (edit) emit("edit");
  else emit("close");
}
async function load(more = false) {
  busy.value = true;
  try {
    const response = await api.load(
      more ? data.value.activities.at(-1)?.id : undefined,
    );
    if (response.code !== 0) throw new Error(response.message);
    if (more) {
      data.value.activities.push(...response.data.activities);
      data.value.has_more = response.data.has_more;
    } else {
      data.value = response.data;
      choosing.value = false;
    }
    failed.value = false;
  } catch {
    failed.value = !more;
    ElMessage.error("任务协作信息加载失败，请重试");
  } finally {
    busy.value = false;
  }
}
onMounted(() => load());
async function save(
  action: () => ReturnType<typeof api.comment>,
  clear?: "title" | "comment",
) {
  if (busy.value) return;
  busy.value = true;
  try {
    const response = await action();
    if (response.code !== 0) throw new Error(response.message);
    if (clear === "title") title.value = "";
    if (clear === "comment") comment.value = "";
    await load();
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "保存失败，请刷新核对",
    );
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <el-drawer
    :model-value="true"
    title="任务详情"
    size="min(720px, 96vw)"
    :before-close="() => leave()"
    :close-on-click-modal="false"
  >
    <section class="detail">
      <header>
        <el-tag>{{ task.has_children ? "父任务" : status }}</el-tag>
        <span>{{ priority }}优先级</span>
        <AiEntry
          v-if="!task.has_children && !comment.trim() && !title.trim() && !busy"
          appearance="button"
          subject-key="mini.task"
          subject-title="当前任务"
          :questions="[{ key: 'review', label: '分析任务风险',
            prompt: '用 GET /api/mini/task-insights 传当前 project_id 和 task_id，根据状态、截止时间和工时分析任务风险。仅依据返回数据，给出下一步建议。' }]"
        />
        <el-button
          v-if="canManage"
          link
          type="primary"
          :disabled="busy"
          @click="leave(true)"
          >编辑任务</el-button
        >
      </header>
      <h2>{{ task.task_name }}</h2>
      <p v-if="!task.has_children">执行进度 {{ task.progress_rate ?? 0 }}% · 实际 {{ task.actual_hours }} / 预计 {{ task.estimated_hours }} 小时</p>
      <p v-if="task.has_children">分解前为{{ status }}，预计 {{ task.estimated_hours }} h，实际 {{ task.actual_hours }} h。以上记录不计入汇总，当前进度见「任务 → 分解树」。</p>
      <p>
        {{ task.project_name }} · 负责人 {{ task.assignee_name || "未分配" }}
      </p>
      <p v-if="task.planned_end_at">
        计划完成 {{ new Date(task.planned_end_at).toLocaleString("zh-CN") }}
      </p>
      <div v-if="task.description" class="description">
        {{ reportText(task.description) }}
      </div>
      <el-alert
        v-if="failed"
        title="协作信息加载失败"
        type="error"
        :closable="false"
      >
        <el-button link @click="load()">重新加载</el-button>
      </el-alert>
      <div v-else v-loading="busy">
        <template v-if="!task.has_children">
          <h3 v-if="data.requirements?.length">关联需求</h3>
          <div v-for="item in data.requirements" :key="item.requirement_no" class="description">
            <strong>{{ item.requirement_no }} · {{ item.title }}</strong>
            <p v-if="item.description">{{ item.description }}</p>
            <p>验收标准 · {{ item.acceptance_criteria || "暂未填写" }}</p>
          </div>
          <h3>
            任务依赖
            <el-button v-if="canManage && !choosing" type="primary" link :disabled="busy" @click="choose">
              添加前置任务
            </el-button>
          </h3>
          <el-alert v-if="pending" type="warning" :closable="false"
            :title="`还有 ${pending} 项前置任务未完成，暂时不能开始或完成本任务`" />
          <p v-else-if="data.predecessors?.length">前置任务已全部完成</p>
          <p v-else-if="!data.successors?.length">暂无依赖。前置任务全部完成后，才能开始当前任务。</p>
          <form v-if="choosing" @submit.prevent="selected && save(() => api.addPredecessor(selected))">
            <el-select v-model="selected" filterable placeholder="搜索编号或任务名称" no-data-text="没有可添加的最末级任务">
              <el-option v-for="n in choices" :key="n.id" :value="n.id"
                :label="n.number + ' ' + n.task_name + ' · ' + names.get(n.status_code)" />
            </el-select>
            <el-button :disabled="busy" @click="choosing = false">取消</el-button>
            <ActionButton intent="create" native-type="submit" :disabled="busy || !selected">添加</ActionButton>
          </form>
          <template v-for="group in groups" :key="group.title">
            <p v-if="group.rows.length">{{ group.title }} · {{ group.rows.length }}</p>
            <div v-for="n in group.rows" :key="n.id" class="item">
              <el-tag :type="n.status_code === 'done' ? 'success' : 'info'">{{ names.get(n.status_code) }}</el-tag>
              <span>{{ n.task_name }}</span>
              <el-popconfirm v-if="canManage" title="确认解除这条依赖？"
                @confirm="save(() => api.unlink(n.id, group.successor))">
                <template #reference><el-button link type="danger" :disabled="busy">解除</el-button></template>
              </el-popconfirm>
            </div>
          </template>
        </template>
        <h3>
          检查清单 <small>{{ done }} / {{ subtasks.length }}</small>
        </h3>
        <el-progress
          v-if="subtasks.length"
          :percentage="Math.round((100 * done) / subtasks.length)"
          :show-text="false"
        />
        <div v-for="item in subtasks" :key="item.id" class="item">
          <el-checkbox
            :model-value="item.is_done"
            :disabled="busy"
            :class="{ finished: item.is_done }"
            @change="
              (value) => save(() => api.complete(item.id, Boolean(value)))
            "
            >{{ item.title }}</el-checkbox
          >
          <el-popconfirm
            v-if="canManage"
            title="删除这条检查项？"
            @confirm="save(() => api.remove(item.id))"
          >
            <template #reference
              ><el-button link type="danger" :disabled="busy"
                >删除</el-button
              ></template
            >
          </el-popconfirm>
        </div>
        <p v-if="!canManage && !subtasks.length">暂无检查项</p>
        <form
          v-if="canManage"
          @submit.prevent="
            title.trim() && save(() => api.add(title.trim()), 'title')
          "
        >
          <el-input
            v-model="title"
            :disabled="busy"
            maxlength="200"
            placeholder="输入检查项"
          />
          <ActionButton
            intent="create"
            native-type="submit"
            :disabled="busy || !title.trim()"
            >添加检查项</ActionButton
          >
        </form>
        <h3>
          评论与动态
          <el-button link type="primary" :disabled="busy" @click="load()"
            >刷新</el-button
          >
        </h3>
        <el-input
          v-model="comment"
          :disabled="busy"
          type="textarea"
          :rows="3"
          maxlength="2000"
          show-word-limit
          placeholder="留下进展、问题或反馈"
        />
        <div class="erp-form-actions">
          <el-button
            type="primary"
            :disabled="busy || !comment.trim()"
            @click="save(() => api.comment(comment.trim()), 'comment')"
            >发表评论</el-button
          >
        </div>
        <p v-if="!data.activities.length && !busy">暂无评论或动态</p>
        <article v-for="event in data.activities" :key="event.id">
          <header>
            <strong>{{ event.actor_name || "项目用户" }}</strong>
            <time>{{
              new Date(event.created_at).toLocaleString("zh-CN")
            }}</time>
          </header>
          <div :class="{ comment: event.event_key === 'comment' }">
            {{ event.content }}
          </div>
        </article>
        <el-button
          v-if="data.has_more"
          link
          type="primary"
          :disabled="busy"
          @click="load(true)"
          >查看更早的动态</el-button
        >
      </div>
    </section>
  </el-drawer>
</template>
<style scoped>
.detail {
  overflow-wrap: anywhere;
}
header,
.item,
form,
h3 {
  display: flex;
  align-items: center;
  gap: 12px;
}
header .el-button,
.item .el-button,
h3 .el-button {
  margin-left: auto;
}
h2 {
  margin: 14px 0 6px;
  font-size: 21px;
}
p,
small,
time,
header span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
h3 {
  margin: 24px 0 12px;
  font-size: 16px;
}
.item {
  margin-top: 8px;
}
.item :deep(.el-checkbox) {
  height: auto;
  min-width: 0;
  white-space: normal;
}
.item :deep(.el-checkbox__label) {
  overflow-wrap: anywhere;
  min-width: 0;
}
.finished {
  text-decoration: line-through;
}
form {
  margin-top: 14px;
}
article {
  border-top: 1px solid var(--el-border-color-lighter);
  padding: 16px 0;
}
article div,
.description {
  white-space: pre-wrap;
  margin-top: 8px;
  line-height: 1.7;
}
.comment,
.description {
  padding: 12px;
  border-radius: 8px;
  background: var(--el-fill-color-light);
}
</style>
