<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { ElMessage } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  useSampleApi, type ProjectTaskOptions, type ProjectTaskRow,
  type TaskNode, type TaskOutline,
} from "@plugins/mini/web/src/api/mini";

const props = defineProps<{
  projectId: string;
  version: number;
  statuses: ProjectTaskOptions["statuses"];
  assignees: ProjectTaskOptions["assignees"];
  displayView?: string;
  viewDisabled?: boolean;
}>();
const emit = defineEmits<{
  create: [];
  child: [row: TaskNode];
  edit: [row: { id: string; project_id: string }];
  detail: [row: ProjectTaskRow];
  remove: [row: ProjectTaskRow];
  view: [name: string];
}>();
const { getTaskOutline, getProjectTask, moveProjectTask } = useSampleApi();
const tree = shallowRef<TaskOutline>();
const busy = ref(false);
const failed = ref(false);
const collapsed = ref(new Set<string>());
const keyword = ref("");
const moving = shallowRef<TaskNode>();
const parent = ref("");
const before = ref("");
const names = computed(() => new Map(props.assignees.map(a => [a.id, a.full_name])));
const labels = computed(() => new Map(props.statuses.map(s => [s.value, s.label])));
const depth = (row: TaskNode) => row.number.split(".").length;
function flatten(nodes: TaskNode[], visible: boolean): TaskNode[] {
  return nodes.flatMap(row => visible && collapsed.value.has(row.id)
    ? [row] : [row, ...flatten(row.children, visible)]);
}
const all = computed(() => flatten(tree.value?.items ?? [], false));
const rows = computed(() => {
  const list = flatten(tree.value?.items ?? [], true);
  const value = keyword.value.trim().toLowerCase();
  return value
    ? list.filter((row) =>
        (row.number + " " + row.task_name).toLowerCase().includes(value),
      )
    : list;
});
const parents = computed(() => {
  const task = moving.value;
  if (!task || !tree.value) return [];
  const height = flatten([task], false).reduce((h, n) => Math.max(h, depth(n)), 0) - depth(task) + 1;
  const limit = tree.value.max_depth - height;
  return all.value.filter(n => depth(n) <= limit && n.id !== task.id &&
    !n.number.startsWith(task.number + "."));
});
const siblings = computed(() => all.value.filter(n =>
  (n.parent_task_id ?? "root") === parent.value && n.id !== moving.value?.id));
function toggle(id: string) {
  if (collapsed.value.has(id)) collapsed.value.delete(id);
  else collapsed.value.add(id);
}
function startMove(row: TaskNode) {
  moving.value = row;
  parent.value = row.parent_task_id ?? "root";
  const peers = all.value.filter(n => n.parent_task_id === row.parent_task_id);
  before.value = peers[peers.findIndex(n => n.id === row.id) + 1]?.id ?? "last";
}
let request = 0;
onBeforeUnmount(() => ++request);
async function load() {
  const token = ++request;
  busy.value = true;
  moving.value = undefined;
  try {
    const result = await getTaskOutline(props.projectId);
    if (token !== request) return;
    if (result.code !== 0) throw new Error(result.message);
    tree.value = result.data;
    failed.value = false;
  } catch (error) {
    if (token !== request) return;
    tree.value = undefined;
    failed.value = true;
    ElMessage.error(error instanceof Error ? error.message : "任务分解加载失败");
  } finally {
    if (token === request) busy.value = false;
  }
}
watch(() => props.version, () => {
  collapsed.value.clear();
  void load();
}, { immediate: true });
async function open(row: TaskNode, remove = false) {
  if (busy.value) return;
  const token = ++request;
  busy.value = true;
  try {
    const result = await getProjectTask(props.projectId, row.id);
    if (token !== request) return;
    if (result.code !== 0) throw new Error(result.message);
    if (remove) emit("remove", result.data);
    else emit("detail", result.data);
  } catch (error) {
    if (token === request) ElMessage.error(error instanceof Error ? error.message : "任务读取失败");
  } finally {
    if (token === request) busy.value = false;
  }
}
async function move() {
  if (!moving.value || !tree.value || busy.value) return;
  busy.value = true;
  const token = ++request;
  try {
    const result = await moveProjectTask(props.projectId, moving.value.id, {
      parent_task_id: parent.value === "root" ? null : parent.value,
      before_task_id: before.value === "last" ? null : before.value,
      revision: tree.value.revision,
    });
    if (token !== request) return;
    if (result.code !== 0) throw new Error(result.message);
    collapsed.value.clear();
    ElMessage.success("任务位置已更新");
    await load();
  } catch (error) {
    if (token === request) ElMessage.error(error instanceof Error ? error.message : "移动失败，请刷新后重试");
  } finally {
    if (token === request) busy.value = false;
  }
}
</script>

<template>
  <section v-loading="busy" class="list-page">
    <el-form :inline="true" class="list-filters" @submit.prevent="load">
      <el-form-item v-if="displayView" label="视图：">
        <el-radio-group
          :model-value="displayView"
          :disabled="viewDisabled"
          aria-label="任务展示方式"
          @change="emit('view', String($event))"
        >
          <el-radio-button value="list">列表</el-radio-button>
          <el-radio-button value="board">看板</el-radio-button>
          <el-radio-button value="wbs">分解树</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="关键词：">
        <el-input v-model="keyword" clearable placeholder="请输入任务编号或名称" />
      </el-form-item>
      <el-form-item>
        <el-button data-list-query="search" type="primary" :icon="useRenderIcon('ri/search-line')" :loading="busy" @click="load">搜索</el-button>
        <el-button data-list-query="reset" :icon="useRenderIcon('ri/refresh-line')" @click="keyword = ''; collapsed.clear(); load()">重置</el-button>
      </el-form-item>
    </el-form>
    <div class="list-card-toolbar list-card-toolbar-compact">
      <div class="list-card-actions">
        <el-button @click="collapsed.clear()">全部展开</el-button>
        <el-button @click="collapsed = new Set(all.filter(n => n.children.length).map(n => n.id))">全部折叠</el-button>
        <ActionButton v-if="tree?.can_manage" intent="create" @click="emit('create')">新建顶层任务</ActionButton>
      </div>
      <span class="outline-hint">进度和工时只统计最末级任务。父任务原有记录可在详情查看。</span>
    </div>
    <el-table :data="rows" row-key="id" :tree-props="{ children: 'unused' }"
      :header-cell-style="{ background: 'var(--el-fill-color-light)', color: 'var(--el-text-color-primary)' }"
      :empty-text="failed ? '加载失败，请重新加载' : '暂无任务'">
      <el-table-column label="编号 / 任务名称" min-width="310">
        <template #default="{ row }">
          <div class="name" :style="{ paddingLeft: (depth(row as TaskNode) - 1) * 18 + 'px' }">
            <el-button v-if="row.children.length" link :aria-expanded="!collapsed.has(row.id)"
              :aria-label="collapsed.has(row.id) ? '展开' : '折叠'" @click="toggle(row.id)">
              {{ collapsed.has(row.id) ? "▶" : "▼" }}
            </el-button>
            <i v-else />
            <span>{{ row.number }}</span>
            <button :class="{ group: row.children.length }" @click="open(row as TaskNode)">{{ row.task_name }}</button>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="负责人" width="110" show-overflow-tooltip>
        <template #default="{ row }">{{ names.get(row.assignee_employee_id) || "—" }}</template>
      </el-table-column>
      <el-table-column label="进度 / 状态" width="155">
        <template #default="{ row }">
          <template v-if="row.children.length">
            {{ row.done }} / {{ row.total }} 完成
            <el-progress :percentage="Math.round(100 * row.done / row.total)" :show-text="false" />
          </template>
          <el-tag v-else :type="row.status_code === 'done' ? 'success' : row.status_code === 'blocked' ? 'danger' : 'info'">
            {{ labels.get(row.status_code) || row.status_code }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="预计 / 实际 (h)" width="135" align="right">
        <template #default="{ row }">{{ row.estimated_hours }} / {{ row.actual_hours }}</template>
      </el-table-column>
      <el-table-column v-if="tree?.can_manage" label="操作" width="230" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" :disabled="depth(row as TaskNode) >= (tree?.max_depth ?? 0)" @click="emit('child', row as TaskNode)">加下级</el-button>
          <el-button link type="primary" @click="emit('edit', { id: row.id, project_id: projectId })">编辑</el-button>
          <el-button link type="primary" @click="startMove(row as TaskNode)">移动</el-button>
          <el-button link type="danger" :disabled="!!row.children.length" @click="open(row as TaskNode, true)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-dialog :model-value="!!moving" title="移动任务" width="min(480px, 94vw)"
      :close-on-click-modal="false" :show-close="!busy" :close-on-press-escape="!busy" @close="moving = undefined">
      <p>{{ moving?.number }} {{ moving?.task_name }} 将连同全部下级一起移动，编号和汇总随之更新。</p>
      <el-form label-position="top">
        <el-form-item label="上级任务">
          <el-select v-model="parent" filterable @change="before = 'last'">
            <el-option value="root" label="项目顶层" />
            <el-option v-for="n in parents" :key="n.id" :value="n.id" :label="n.number + ' ' + n.task_name" />
          </el-select>
        </el-form-item>
        <el-form-item label="同级位置">
          <el-select v-model="before" filterable>
            <el-option value="last" label="排在最后" />
            <el-option v-for="n in siblings" :key="n.id" :value="n.id" :label="'放在 ' + n.number + ' ' + n.task_name + ' 之前'" />
          </el-select>
        </el-form-item>
        <div class="erp-form-actions">
          <el-button :disabled="busy" @click="moving = undefined">取消</el-button>
          <el-button type="primary" :loading="busy" @click="move">确认移动</el-button>
        </div>
      </el-form>
    </el-dialog>
  </section>
</template>

<style scoped>
.outline-hint { color: var(--el-text-color-secondary); font-size: 13px; }
.name { display: flex; align-items: center; gap: 8px; }
.name span { color: var(--el-text-color-secondary); font-size: 13px; }
.name i, .name .el-button { width: 18px; flex: none; font-size: 11px; }
.name button:not(.el-button) {
  padding: 0; border: 0; background: transparent; color: var(--el-color-primary);
  text-align: left; overflow-wrap: anywhere; cursor: pointer; font-size: 14px;
}
.group { font-weight: 600; }
p { margin-bottom: 16px; overflow-wrap: anywhere; }
</style>
