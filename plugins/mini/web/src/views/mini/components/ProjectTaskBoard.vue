<script setup lang="ts">
import { ref, watch } from "vue";
import {
  useSampleApi,
  type ProjectTaskPage,
  type ProjectTaskQuery,
  type ProjectTaskRow,
} from "@plugins/mini/web/src/api/mini";

type Choice = { value: string; label: string; color: string };
type Lane = Choice & {
  rows: ProjectTaskRow[];
  total: number;
  page: number;
  loading: boolean;
  failed: boolean;
};
const props = defineProps<{
  data: ProjectTaskPage;
  query: ProjectTaskQuery;
  statuses: Choice[];
  priorities: Choice[];
  busy: boolean;
  overdue: (row: ProjectTaskRow) => boolean;
}>();
const emit = defineEmits<{
  detail: [row: ProjectTaskRow];
  move: [row: ProjectTaskRow, status: string];
}>();
const { listTasks } = useSampleApi();
const lanes = ref<Lane[]>([]);
const dragged = ref<ProjectTaskRow>();
const target = ref("");
const deadline = new Intl.DateTimeFormat("zh-CN", {
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

async function loadMore(lane: Lane) {
  if (lane.loading) return;
  lane.loading = true;
  lane.failed = false;
  try {
    const response = await listTasks({
      ...props.query,
      status_code: lane.value,
      page: lane.page + 1,
    });
    if (response.code !== 0) throw new Error(response.message);
    const known = new Set(lane.rows.map((row) => row.id));
    lane.rows.push(...response.data.items.filter((row) => !known.has(row.id)));
    lane.total = response.data.total;
    lane.page++;
  } catch {
    lane.failed = true;
  } finally {
    lane.loading = false;
  }
}

watch(
  () => props.query,
  (query) => {
    clearDrag();
    // Small projects need only the shared list request. Larger boards page by status.
    const complete = props.data.total <= props.data.items.length;
    lanes.value = props.statuses.map((status) => {
      const rows = props.data.items.filter(
        (row) => row.status_code === status.value,
      );
      return {
        ...status,
        rows,
        total: rows.length,
        page: 0,
        loading: false,
        failed: false,
      };
    });
    if (complete) return;
    for (const lane of lanes.value) {
      if (query.status_code && query.status_code !== lane.value) continue;
      if (query.status_code) {
        lane.page = 1;
        lane.total = props.data.total;
      } else {
        lane.rows = [];
        lane.total = 0;
        void loadMore(lane);
      }
    }
  },
  { immediate: true },
);

function start(event: DragEvent, row: ProjectTaskRow) {
  if (!event.dataTransfer || props.busy) return;
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", row.id);
  dragged.value = row;
}
function clearDrag() {
  dragged.value = undefined;
  target.value = "";
}
function move(row: ProjectTaskRow, status: string) {
  if (row.can_update_status && !props.busy && row.status_code !== status) emit("move", row, status);
}
function drop(status: string) {
  if (dragged.value) move(dragged.value, status);
  clearDrag();
}
</script>

<template>
  <div class="board" v-loading="busy">
    <section
      v-for="lane in lanes"
      :key="lane.value"
      class="lane"
      :class="{ target: target === lane.value }"
      :aria-label="lane.label"
      @dragover.prevent="
        target = dragged && dragged.status_code !== lane.value ? lane.value : ''
      "
      @drop.prevent="drop(lane.value)"
    >
      <header>
        <i :style="{ backgroundColor: lane.color }" />
        <strong>{{ lane.label }}</strong>
        <span>{{
          lane.page === 0 && (lane.loading || lane.failed) ? "—" : lane.total
        }}</span>
      </header>
      <article
        v-for="row in lane.rows"
        :key="row.id"
        :draggable="!busy && !!row.can_update_status"
        @dragstart="start($event, row)"
        @dragend="clearDrag"
      >
        <div class="meta">
          <span
            :style="{
              color: priorities.find((p) => p.value === row.priority_code)
                ?.color,
            }"
          >
            {{
              priorities.find((p) => p.value === row.priority_code)?.label ||
              row.priority_code
            }}
          </span>
          <el-dropdown
            :disabled="busy || !row.can_update_status"
            trigger="click"
            @command="move(row, $event)"
          >
            <el-button
              text
              size="small"
              :aria-label="'修改状态 ' + row.task_name"
              >移动至 ▾</el-button
            >
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item
                  v-for="status in statuses"
                  :key="status.value"
                  :command="status.value"
                  :disabled="status.value === row.status_code"
                >
                  {{ status.label }}
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
        <small v-if="!query.project_id">{{ row.project_name }}</small>
        <button
          class="title"
          :disabled="busy"
          @click="emit('detail', row)"
        >
          {{ row.task_name }}
        </button>
        <div v-if="row.tags.length" class="tags">
          <el-tag v-for="tag in row.tags" :key="tag" size="small" type="info">{{
            tag
          }}</el-tag>
        </div>
        <footer>
          <span>{{ row.assignee_name || "未分配" }}</span>
          <time v-if="row.planned_end_at" :class="{ late: overdue(row) }">
            {{ overdue(row) ? "逾期" : "截止" }}
            {{ deadline.format(new Date(row.planned_end_at)) }}
          </time>
        </footer>
      </article>
      <p v-if="lane.loading">加载中…</p>
      <el-button
        v-else-if="lane.failed"
        link
        type="danger"
        @click="loadMore(lane)"
        >加载失败，点击重试</el-button
      >
      <p v-else-if="query.status_code && query.status_code !== lane.value">
        已按状态筛除
      </p>
      <p v-else-if="!lane.total">暂无任务</p>
      <el-button
        v-else-if="lane.page * query.page_size < lane.total && lane.page > 0"
        link
        type="primary"
        :disabled="busy"
        @click="loadMore(lane)"
        >加载更多</el-button
      >
    </section>
  </div>
</template>

<style scoped>
.board {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(252px, 1fr);
  gap: 14px;
  overflow-x: auto;
  padding-bottom: 14px;
}
.lane {
  padding: 12px;
  border-radius: 8px;
  background: var(--el-fill-color-light);
  min-height: 300px;
}
.target {
  background: var(--el-color-primary-light-9);
  box-shadow: inset 0 0 0 2px var(--el-color-primary-light-5);
}
header,
footer,
.meta,
.tags {
  display: flex;
  align-items: center;
  gap: 8px;
}
header {
  margin: 4px 2px 16px;
}
header i {
  width: 9px;
  height: 9px;
  border-radius: 50%;
}
header span,
small,
footer,
p {
  color: var(--el-text-color-secondary);
}
footer,
.meta {
  justify-content: space-between;
  font-size: 12px;
  flex-wrap: wrap;
}
article {
  padding: 12px 14px;
  margin-bottom: 10px;
  border-radius: 8px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  cursor: grab;
  overflow-wrap: anywhere;
}
.title {
  display: block;
  margin: 6px 0 12px;
  text-align: left;
  color: var(--el-text-color-primary);
  font-size: 15px;
  font-weight: 600;
  background: transparent;
  border: 0;
  padding: 0;
}
button.title:hover {
  color: var(--el-color-primary);
  cursor: pointer;
}
.tags {
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.late {
  color: var(--el-color-danger);
}
p {
  text-align: center;
  font-size: 13px;
  margin: 28px 0;
}
</style>
