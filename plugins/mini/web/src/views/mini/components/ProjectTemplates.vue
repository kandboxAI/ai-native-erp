<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { getHttpErrorMessage } from "@/utils/http";
import { useBusinessContext } from "@plugins/mini/web/src/api/miniContext";
import {
  projectPriorities, useSampleApi, type ProjectRow, type ProjectTemplate,
  type TemplateSummary, type TemplateTask,
} from "@plugins/mini/web/src/api/mini";

defineProps<{ projects: ProjectRow[] }>();
const emit = defineEmits<{ use: [template: TemplateSummary] }>();
const context = useBusinessContext();
const { templates } = useSampleApi();
const visible = ref(false);
const busy = ref(false);
const catalog = ref<TemplateSummary[]>([]);
const source = ref("");
const draft = ref<ProjectTemplate>();
const selection = ref(0);
const tab = ref<"tasks" | "marks">("tasks");
const tasks = computed(() => draft.value?.plan_config.tasks ?? []);
const marks = computed(() => draft.value?.plan_config.milestones ?? []);
const task = computed(() => tasks.value[selection.value]);
const mark = computed(() => marks.value[selection.value]);
const parents = computed(() => new Set(tasks.value.map(t => t.number.split(".").slice(0, -1).join("."))));
const leaves = computed(() => tasks.value.filter(t => !parents.value.has(t.number)));
const linked = computed(() => new Set([
  ...tasks.value.flatMap(t => t.predecessors.length ? [t.number, ...t.predecessors] : []),
  ...marks.value.flatMap(m => m.task_numbers),
]));
const hours = computed(() => leaves.value.reduce((total, t) => total + Number(t.estimated_hours || 0), 0).toFixed(2));
const orgName = (id: string) => context?.organizations.value.find(o => o.id === id)?.org_name || "所属组织";
const templateRow = (row: unknown) => row as TemplateSummary;
const boundaries = [
  { label: "开始", day: "start_day", time: "start_time", initial: "09:00:00" },
  { label: "截止", day: "end_day", time: "end_time", initial: "18:00:00" },
] as const;
let original = "";

async function run(action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  try {
    await action();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "模板操作失败，请重试"));
  } finally {
    busy.value = false;
  }
}
async function refresh() {
  const result = await templates.list();
  if (result.code !== 0) throw new Error(result.message);
  catalog.value = result.data;
}
function open(project?: ProjectRow) {
  if (busy.value) return;
  visible.value = true;
  draft.value = undefined;
  catalog.value = [];
  source.value = project?.id ?? "";
  if (project) void edit();
  else void run(refresh);
}
defineExpose({ open });
function edit(row?: TemplateSummary, copy = false) {
  return run(async () => {
    const result = row ? await templates.detail(row) : await templates.draft(source.value);
    if (result.code !== 0) throw new Error(result.message);
    const value = result.data;
    if (copy) {
      delete value.id;
      delete value.updated_at;
      value.template_name = value.template_name.slice(0, 124) + " 副本";
      value.is_active = true;
    }
    draft.value = value;
    original = JSON.stringify(value);
    tab.value = tasks.value.length ? "tasks" : "marks";
    selection.value = 0;
  });
}
async function leave(close = false) {
  if (busy.value) return;
  if (draft.value && original !== JSON.stringify(draft.value)) {
    try {
      await ElMessageBox.confirm("放弃尚未保存的模板修改？", "离开编辑", { type: "warning" });
    } catch { return; }
  }
  draft.value = undefined;
  if (close) visible.value = false;
  else await run(refresh);
}
function save() {
  if (!draft.value?.template_name.trim()) return ElMessage.warning("请输入模板名称");
  if (!tasks.value.length && !marks.value.length) return ElMessage.warning("至少保留一个任务或里程碑");
  for (const [i, item] of tasks.value.entries()) {
    if (!item.task_name.trim() || item.estimated_hours == null ||
      boundaries.some(b => (item[b.day] == null) !== !item[b.time]) ||
      (item.start_day != null && item.end_day != null && (item.start_day > item.end_day ||
        (item.start_day === item.end_day && item.start_time > item.end_time)))) {
      tab.value = "tasks";
      selection.value = i;
      return ElMessage.warning("请检查任务名称、预计工时和起止时间");
    }
  }
  for (const [i, item] of marks.value.entries()) {
    if (!item.title.trim() || item.due_day == null || !item.acceptance_criteria.trim()) {
      tab.value = "marks";
      selection.value = i;
      return ElMessage.warning("请补充里程碑名称、计划日期和验收标准");
    }
  }
  void run(async () => {
    const result = await templates.save(draft.value);
    if (result.code !== 0) throw new Error(result.message);
    ElMessage.success("项目模板已保存");
    draft.value = undefined;
    source.value = "";
    await refresh();
  });
}
function addTask(parent?: TemplateTask) {
  const prefix = parent ? parent.number + "." : "";
  const depth = prefix.split(".").length;
  const count = tasks.value.filter(t => t.number.startsWith(prefix) && t.number.split(".").length === depth).length;
  let index = tasks.value.length;
  if (parent) {
    index = selection.value + 1;
    while (tasks.value[index]?.number.startsWith(prefix)) index++;
  }
  tasks.value.splice(index, 0, {
    number: prefix + (count + 1), task_name: "", priority_code: "normal", estimated_hours: 0,
    start_day: null, start_time: null, end_day: null, end_time: null, predecessors: [],
  });
  selection.value = index;
}
function removeTask() {
  if (parents.value.has(task.value.number) || linked.value.has(task.value.number)) return;
  tasks.value.splice(selection.value, 1);
  // 删除后按原顺序重排局部编号，依赖和验收引用同步重映射。
  const numbers = new Map<string, string>();
  const counts = new Map<string, number>();
  for (const item of tasks.value) {
    const parent = item.number.split(".").slice(0, -1).join(".");
    const count = (counts.get(parent) ?? 0) + 1;
    counts.set(parent, count);
    numbers.set(item.number, (parent ? numbers.get(parent) + "." : "") + count);
  }
  for (const item of tasks.value) {
    item.number = numbers.get(item.number);
    item.predecessors = item.predecessors.map(n => numbers.get(n));
  }
  for (const item of marks.value) item.task_numbers = item.task_numbers.map(n => numbers.get(n));
  selection.value = Math.max(0, selection.value - 1);
}
function addMark() {
  marks.value.push({ title: "", due_day: 0, acceptance_criteria: "", task_numbers: [] });
  selection.value = marks.value.length - 1;
}
</script>

<template>
  <el-drawer v-model="visible" size="min(930px, 97vw)" destroy-on-close :close-on-click-modal="false"
    :title="draft ? (draft.id ? '编辑项目模板' : '保存为项目模板') : '项目模板'"
    :before-close="() => leave(true)">
    <section v-loading="busy" class="list-page">
      <template v-if="!draft">
        <el-form :inline="true" class="list-filters" @submit.prevent="run(refresh)">
          <el-form-item label="已有项目：">
            <el-select v-model="source" filterable clearable placeholder="选择已有项目" style="width: 300px">
              <el-option v-for="p in projects" :key="p.id" :value="p.id" :label="p.project_name + ' · ' + p.org_name" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button data-list-query="search" type="primary" :icon="useRenderIcon('ri/search-line')" :loading="busy" @click="run(refresh)">搜索</el-button>
            <el-button data-list-query="reset" :icon="useRenderIcon('ri/refresh-line')" :disabled="busy" @click="source = ''; run(refresh)">重置</el-button>
          </el-form-item>
        </el-form>
        <div class="list-card-toolbar list-card-toolbar-compact">
          <div class="list-card-actions">
            <ActionButton intent="create" :disabled="!source" @click="edit()">提取模板</ActionButton>
          </div>
        </div>
        <el-table
          :data="catalog"
          row-key="id"
          :empty-text="busy ? '加载中' : '从已有项目提取第一份模板'"
          :header-cell-style="{ background: 'var(--el-fill-color-light)', color: 'var(--el-text-color-primary)' }"
        >
          <el-table-column prop="template_name" label="模板" min-width="180" show-overflow-tooltip />
          <el-table-column label="所属组织" min-width="140">
            <template #default="{ row }">{{ orgName(row.org_id) }}</template>
          </el-table-column>
          <el-table-column label="任务节点" width="100">
            <template #default="{ row }">{{ row.task_count }}</template>
          </el-table-column>
          <el-table-column label="里程碑" width="90">
            <template #default="{ row }">{{ row.milestone_count }}</template>
          </el-table-column>
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.is_active ? 'success' : 'info'" size="small">{{ row.is_active ? "启用" : "已停用" }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="220" fixed="right" align="center">
            <template #default="{ row }">
              <el-button link type="primary" @click="edit(templateRow(row))">编辑</el-button>
              <el-button link type="primary" @click="edit(templateRow(row), true)">复制</el-button>
              <el-button link type="primary" :disabled="!row.is_active" @click="visible = false; emit('use', templateRow(row))">使用模板</el-button>
            </template>
          </el-table-column>
        </el-table>
      </template>
      <template v-else>
        <div class="tools">
          <el-input v-model="draft.template_name" maxlength="128" placeholder="模板名称" style="max-width: 360px" />
          <el-switch v-model="draft.is_active" active-text="启用" inactive-text="停用" />
          <span>{{ orgName(draft.org_id) }}</span>
        </div>
        <p>只复制计划。请检查任务名称和验收标准中的客户信息。人员、实际进度、评论、财务数据不会复制。</p>
        <p>偏移 0 天为新项目计划开始日，负数表示提前。原项目未设开始日时以最早计划日期为基准。最末级预计共 {{ hours }} 小时。</p>
        <div class="tools">
          <el-radio-group v-model="tab" @change="selection = 0">
            <el-radio-button value="tasks">任务分解 {{ tasks.length }}</el-radio-button>
            <el-radio-button value="marks">里程碑 {{ marks.length }}</el-radio-button>
          </el-radio-group>
          <ActionButton v-if="tab === 'tasks'" intent="create" @click="addTask()">添加顶层任务</ActionButton>
          <ActionButton v-else intent="create" @click="addMark">添加里程碑</ActionButton>
        </div>
        <div class="editor">
          <nav v-if="tab === 'tasks'">
            <button v-for="(t, i) in tasks" :key="t.number" :class="{ selected: i === selection }"
              :style="{ paddingLeft: 8 + 12 * (t.number.split('.').length - 1) + 'px' }" @click="selection = i">
              {{ t.number }} {{ t.task_name || '未命名任务' }}
            </button>
          </nav>
          <nav v-else>
            <button v-for="(m, i) in marks" :key="i" :class="{ selected: i === selection }" @click="selection = i">
              ◆ {{ m.title || '未命名里程碑' }}
            </button>
          </nav>
          <el-form v-if="tab === 'tasks' && task" :key="task.number" label-position="top">
            <el-form-item :label="'任务 ' + task.number" required><el-input v-model="task.task_name" maxlength="200" /></el-form-item>
            <div class="tools">
              <el-form-item label="优先级"><el-select v-model="task.priority_code" style="width: 120px">
                <el-option v-for="opt in projectPriorities" :key="opt.value" v-bind="opt" />
              </el-select></el-form-item>
              <el-form-item label="预计工时 (h)"><el-input-number :model-value="Number(task.estimated_hours)"
                :min="0" :max="99999999.99" :precision="2" @update:model-value="task.estimated_hours = $event ?? 0" /></el-form-item>
            </div>
            <template v-if="!parents.has(task.number)">
              <el-form-item v-for="b in boundaries" :key="b.day" :label="b.label + '偏移（天）及北京时间'">
                <el-input-number v-model="task[b.day]" :precision="0" placeholder="未安排"
                  @change="v => task[b.time] = v == null ? null : task[b.time] || b.initial" />
                <el-time-picker v-model="task[b.time]" value-format="HH:mm:ss" :disabled="task[b.day] == null"
                  :clearable="false" style="width: 135px" />
                <el-button link @click="task[b.day] = null; task[b.time] = null">清空</el-button>
              </el-form-item>
              <el-form-item label="前置任务">
                <el-select v-model="task.predecessors" multiple filterable>
                  <el-option v-for="t in leaves.filter(t => t.number !== task.number)" :key="t.number" :value="t.number" :label="t.number + ' ' + t.task_name" />
                </el-select>
              </el-form-item>
            </template>
            <p v-else>父任务按最末级任务汇总，原预计工时不计入总数。</p>
            <p v-if="linked.has(task.number)">请先解除前后置依赖和里程碑关联，再分解或移除。</p>
            <ActionButton intent="create" :disabled="task.number.split('.').length >= 5 || linked.has(task.number)" @click="addTask(task)">添加下级</ActionButton>
            <el-button link type="danger" :disabled="parents.has(task.number) || linked.has(task.number)" @click="removeTask">移除任务</el-button>
          </el-form>
          <el-form v-else-if="tab === 'marks' && mark" :key="selection" label-position="top">
            <el-form-item label="里程碑名称" required><el-input v-model="mark.title" maxlength="128" /></el-form-item>
            <el-form-item label="计划完成偏移（天）" required><el-input-number v-model="mark.due_day" :precision="0" /></el-form-item>
            <el-form-item label="验收标准" required><el-input v-model="mark.acceptance_criteria" type="textarea" :rows="4" maxlength="2000" /></el-form-item>
            <el-form-item label="关联任务"><el-select v-model="mark.task_numbers" multiple filterable>
              <el-option v-for="t in leaves" :key="t.number" :value="t.number" :label="t.number + ' ' + t.task_name" />
            </el-select></el-form-item>
            <el-button link type="danger" @click="marks.splice(selection, 1); selection = 0">移除里程碑</el-button>
          </el-form>
          <el-empty v-else description="暂无内容，可在上方添加" />
        </div>
      </template>
    </section>
    <template #footer>
      <div v-if="draft" class="erp-form-actions">
        <el-button :disabled="busy" @click="leave()">返回模板库</el-button>
        <el-button type="primary" :loading="busy" @click="save">保存模板</el-button>
      </div>
    </template>
  </el-drawer>
</template>

<style scoped>
.tools { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
p { margin: 8px 0 14px; color: var(--el-text-color-secondary); font-size: 13px; }
.editor { display: grid; grid-template-columns: minmax(220px, 35%) minmax(0, 1fr); gap: 20px; margin-top: 20px; }
nav { max-height: 50vh; overflow: auto; background: var(--el-fill-color-light); padding: 5px; }
nav button { width: 100%; text-align: left; border: none; background: transparent; color: inherit; padding: 10px; cursor: pointer; overflow-wrap: anywhere; }
nav button:hover, nav .selected { background: var(--el-color-primary-light-9); color: var(--el-color-primary); }
.editor :deep(.el-form-item__content) { gap: 6px; }
@media (max-width: 760px) {
  .editor { grid-template-columns: minmax(0, 1fr); }
  nav { max-height: 22vh; }
}
</style>
