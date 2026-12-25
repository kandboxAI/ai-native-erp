<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { useSampleApi, type GanttData, type ProjectTaskOptions, type ProjectTaskRow } from "@plugins/mini/web/src/api/mini";
import { dateOf, dayOf, outlineLines, timeline, type Line, type Scale } from "./ganttTimeline";

const props = defineProps<{
  projectId: string;
  version: number;
  statuses: ProjectTaskOptions["statuses"];
  displayView?: string;
  viewDisabled?: boolean;
}>();
const emit = defineEmits<{
  edit: [task: { id: string; project_id: string }];
  detail: [task: ProjectTaskRow];
  milestones: [];
  view: [name: string];
}>();
const { getGantt, shiftSchedule, getProjectTask } = useSampleApi();
const data = shallowRef<GanttData>();
const folded = ref(new Set<string>());
const busy = ref(false);
const failed = ref(false);
const now = ref(Date.now());
const today = computed(() => dayOf(now.value));
const scale = ref<Scale>("week");
const anchor = ref(today.value - 7);
const scroller = ref<HTMLElement>();
const axis = computed(() => timeline(anchor.value, scale.value));
const rows = computed(() => data.value ? outlineLines(data.value, folded.value, now.value) : []);
const labels = computed(() => new Map(props.statuses.map(s => [s.value, s.label])));
const drag = ref<{ id: string; x: number; days: number; pointer: number }>();
const rowHeight = 46;
const x = (day: number) => (day - axis.value.first) * axis.value.width;
const within = (day: number) => day >= axis.value.first && day < axis.value.end;
const pad = () => ({ day: 2, week: 7, month: 30 }[scale.value]);
function focus(day: number) {
  anchor.value = day - pad();
  if (scroller.value) scroller.value.scrollLeft = 0;
}
function step(direction: number) {
  if (scale.value === "month") {
    const month = new Date(dateOf(axis.value.first));
    month.setUTCMonth(month.getUTCMonth() + 4 * direction);
    anchor.value = dayOf(month.getTime());
  } else {
    anchor.value = axis.value.first + direction * (scale.value === "day" ? 7 : 28);
  }
  if (scroller.value) scroller.value.scrollLeft = 0;
}
function zoom(next: Scale) {
  const left = axis.value.first + Math.floor((scroller.value?.scrollLeft ?? 0) / axis.value.width);
  scale.value = next;
  anchor.value = left;
  if (scroller.value) scroller.value.scrollLeft = 0;
}
function toggle(id: string) {
  if (folded.value.has(id)) folded.value.delete(id);
  else folded.value.add(id);
}
const marks = computed(() => {
  const grouped = new Map<number, string[]>();
  for (const m of data.value?.milestones ?? []) {
    const day = dayOf(m.due_date);
    if (!within(day)) continue;
    const state = m.status_code === "accepted" ? "已验收" : m.status_code === "submitted" ? "待验收"
      : day < today.value ? "已延期" : "进行中";
    if (!grouped.has(day)) grouped.set(day, []);
    grouped.get(day).push(m.title + "（" + state + "）");
  }
  return [...grouped].sort(([a], [b]) => a - b).map(([day, titles], i, entries) => ({
    day, title: dateOf(day) + " · " + titles.join("、"),
    label: titles.length > 1 ? titles.length + " 项" : titles[0],
    width: Math.max(0, x(entries[i + 1]?.[0] ?? axis.value.end) - x(day) - 18),
  }));
});
const bars = computed(() => rows.value.map((row, index) => {
  const delta = drag.value?.id === row.task.id ? drag.value.days : 0;
  const start = row.start === null ? null : row.start + delta;
  const end = row.end === null ? null : row.end + delta;
  const left = start === null ? 0 : x(start);
  const right = end === null ? 0 : x(end + 1);
  const visible = right > 0 && left < axis.value.pixels;
  const range = start === null ? "未排期" : dateOf(start) + (start !== end ? " 至 " + dateOf(end) : "");
  const group = !!row.task.children.length;
  const status = (group ? row.task.done + "/" + row.task.total + " 完成" : labels.value.get(row.task.status_code)) + " · " + row.task.progress_rate + "%";
  const hint = [row.task.task_name, status, range, row.partial && start !== null ? "日期不完整" : "", row.late ? "已延期" : ""].filter(Boolean).join(" · ");
  return { row, group, status, hint, visible, left, right, index, range,
    movable: !!data.value.can_manage && row.complete && !group,
    width: Math.min(axis.value.pixels, right) - Math.max(0, left) };
}));
const arrows = computed(() => {
  const byId = new Map(bars.value.map(b => [b.row.task.id, b]));
  return (data.value?.dependencies ?? []).flatMap(edge => {
    const a = byId.get(edge.from_id), b = byId.get(edge.to_id);
    if (!a?.visible || !b?.visible || !a.row.complete || !b.row.complete ||
        a.right > axis.value.pixels || b.left < 0) return [];
    const y1 = (a.index + 0.5) * rowHeight, y2 = (b.index + 0.5) * rowHeight;
    const mid = y1 + Math.sign(y2 - y1) * rowHeight / 2;
    const path = a.right + 20 < b.left
      ? `M${a.right} ${y1} H${b.left - 10} V${y2} H${b.left}`
      : `M${a.right} ${y1} h8 V${mid} H${b.left - 8} V${y2} H${b.left}`;
    return [{ id: edge.from_id + edge.to_id, path }];
  });
});
let token = 0;
let timer: ReturnType<typeof setInterval>;
onMounted(() => { timer = setInterval(() => { now.value = Date.now(); }, 60000); });
onBeforeUnmount(() => { ++token; clearInterval(timer); });
async function load() {
  const request = ++token;
  busy.value = true;
  drag.value = undefined;
  try {
    const result = await getGantt(props.projectId);
    if (request !== token) return;
    if (result.code !== 0) throw new Error(result.message);
    const initial = !data.value;
    data.value = result.data;
    failed.value = false;
    now.value = Date.now();
    if (initial) {
      const dates = [...rows.value.map(r => r.start), ...result.data.milestones.map(m => dayOf(m.due_date))]
        .filter(d => d !== null).sort((a, b) => a - b);
      if (dates.length && !rows.value.some(r => r.start !== null && r.start <= today.value && r.end >= today.value))
        focus(dates.find(d => d >= today.value) ?? dates.at(-1));
    }
  } catch (error) {
    if (request !== token) return;
    failed.value = true;
    data.value = undefined;
    ElMessage.error(error instanceof Error ? error.message : "甘特图加载失败");
  } finally {
    if (request === token) busy.value = false;
  }
}
watch(() => props.version, load, { immediate: true });
async function detail(row: Line) {
  if (busy.value) return;
  const request = ++token;
  busy.value = true;
  try {
    const result = await getProjectTask(props.projectId, row.task.id);
    if (request !== token) return;
    if (result.code !== 0) throw new Error(result.message);
    emit("detail", result.data);
  } catch (error) {
    if (request === token) ElMessage.error(error instanceof Error ? error.message : "任务读取失败");
  } finally {
    if (request === token) busy.value = false;
  }
}
function begin(event: PointerEvent, row: Line) {
  if (busy.value || drag.value || event.button !== 0 || !event.isPrimary) return;
  (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
  drag.value = { id: row.task.id, x: event.clientX, pointer: event.pointerId, days: 0 };
}
function preview(event: PointerEvent) {
  if (drag.value?.pointer === event.pointerId)
    drag.value.days = Math.round((event.clientX - drag.value.x) / axis.value.width);
}
async function finish(event: PointerEvent, row: Line) {
  if (drag.value?.pointer !== event.pointerId) return;
  preview(event);
  const days = drag.value.days;
  drag.value = undefined;
  if (!days) return;
  const request = ++token;
  const plan = data.value.schedule[row.task.id];
  const range = (offset: number) => dateOf(row.start + offset) + " 至 " + dateOf(row.end + offset);
  try {
    busy.value = true;
    await ElMessageBox.confirm(
      `「${row.task.task_name}」从 ${range(0)} 调整为 ${range(days)}。其他任务和里程碑保持原日期。`,
      "确认调整排期", { confirmButtonText: "保存排期", cancelButtonText: "取消" },
    );
    if (request !== token) return;
    const result = await shiftSchedule(props.projectId, row.task.id, days, plan.updated_at);
    if (request !== token) return;
    if (result.code !== 0) throw new Error(result.message);
    ElMessage.success("排期已更新");
    await load();
  } catch (error) {
    if (request === token && error !== "cancel" && error !== "close")
      ElMessage.error(error instanceof Error ? error.message : "保存失败，请刷新核对");
  } finally {
    if (request === token) busy.value = false;
  }
}
</script>

<template>
  <section v-loading="busy" class="list-page gantt">
    <el-form :inline="true" class="list-filters" @submit.prevent="load">
      <el-form-item v-if="displayView" label="视图：">
        <el-radio-group
          :model-value="displayView"
          :disabled="viewDisabled"
          aria-label="计划展示方式"
          @change="emit('view', String($event))"
        >
          <el-radio-button value="gantt">甘特图</el-radio-button>
          <el-radio-button value="calendar">日历</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="尺度：">
        <el-radio-group :model-value="scale" aria-label="时间尺度" @change="zoom($event as Scale)">
          <el-radio-button value="day">日</el-radio-button>
          <el-radio-button value="week">周</el-radio-button>
          <el-radio-button value="month">月</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="日期：">
        <el-date-picker type="date" :model-value="dateOf(axis.first)" value-format="YYYY-MM-DD"
          :clearable="false" style="width: 148px" @change="focus(dayOf($event))" />
      </el-form-item>
      <el-form-item>
        <el-button data-list-query="search" type="primary" :icon="useRenderIcon('ri/search-line')" :loading="busy" @click="load">搜索</el-button>
        <el-button data-list-query="reset" :icon="useRenderIcon('ri/refresh-line')" @click="scale = 'week'; focus(today); load()">重置</el-button>
      </el-form-item>
    </el-form>
    <div class="list-card-toolbar list-card-toolbar-compact">
      <div class="list-card-actions">
        <el-button-group>
          <el-button aria-label="上一段时间" @click="step(-1)">上一段</el-button>
          <el-button @click="focus(today)">今天</el-button>
          <el-button aria-label="下一段时间" @click="step(1)">下一段</el-button>
        </el-button-group>
        <span v-if="drag">{{ bars.find(b => b.row.task.id === drag.id)?.range }}（{{ drag.days > 0 ? "+" : "" }}{{ drag.days }} 天）</span>
        <span v-else>北京时间 · 点击任务名查看详情{{ data?.can_manage ? "，拖动任务条调整排期" : "" }}</span>
      </div>
    </div>
    <el-alert v-if="failed" type="error" title="加载失败，请重新加载" :closable="false" />
    <div v-else-if="data" ref="scroller" class="scroll">
      <div class="canvas" :style="{ width: 'calc(var(--side) + ' + axis.pixels + 'px)' }">
        <header>
          <div class="line">
            <strong class="side">任务 / 进度 · {{ dateOf(axis.first).slice(0, 4) }}</strong>
            <div v-for="cell in axis.cells" :key="cell.day" class="cell" :class="{ weekend: cell.weekend }"
              :style="{ width: cell.width + 'px' }" :title="dateOf(cell.day)">{{ cell.label }}</div>
          </div>
          <div class="line">
            <button class="side link" @click="emit('milestones')">◆ 里程碑 · {{ data.milestones.length }}</button>
            <div class="track">
              <button v-for="mark in marks" :key="mark.day" class="mark" :title="mark.title"
                :style="{ left: x(mark.day) + 'px' }" @click="emit('milestones')">
                ◆ <span :style="{ maxWidth: mark.width + 'px' }">{{ mark.label }}</span>
              </button>
            </div>
          </div>
        </header>
        <div class="body">
          <div class="grid" :style="{ width: axis.pixels + 'px' }">
            <div v-for="cell in axis.cells" :key="cell.day" class="cell" :class="{ weekend: cell.weekend }"
              :style="{ width: cell.width + 'px' }" />
            <div v-if="within(today)" class="today" :style="{ left: x(today + .5) + 'px' }" />
          </div>
          <div v-for="bar in bars" :key="bar.row.task.id" class="line" :style="{ height: rowHeight + 'px' }">
            <div class="side" :style="{ paddingLeft: 8 + (bar.row.task.number.split('.').length - 1) * 12 + 'px' }">
              <button v-if="bar.group" class="toggle" :aria-expanded="!folded.has(bar.row.task.id)"
                aria-label="展开或折叠下级任务" @click="toggle(bar.row.task.id)">
                {{ folded.has(bar.row.task.id) ? "▸" : "▾" }}
              </button>
              <button class="name" :title="bar.hint" @click="detail(bar.row)">
                <b>{{ bar.row.task.number }} {{ bar.row.task.task_name }}</b>
                <small :class="{ warn: bar.row.late }">
                  {{ bar.row.late ? "延期 · " : "" }}{{ bar.status }}{{ bar.row.partial && bar.row.start !== null ? " · 缺日期" : "" }}
                </small>
              </button>
              <button v-if="bar.row.start !== null" class="link locate" :title="bar.range"
                @click="focus(bar.row.start)">{{ bar.range.slice(5, 10) }}</button>
              <button v-if="data.can_manage && !bar.group" class="link"
                @click="emit('edit', { id: bar.row.task.id, project_id: projectId })">排期</button>
            </div>
            <div class="track">
              <button v-if="bar.visible || drag?.id === bar.row.task.id" class="bar" :title="bar.hint"
                :aria-label="bar.hint"
                :class="[bar.row.task.status_code, { group: bar.group, movable: bar.movable, late: bar.row.late,
                  partial: bar.row.partial, dragging: drag?.id === bar.row.task.id }]"
                :style="{ left: Math.max(0, bar.left) + 'px', width: Math.max(3, bar.width) + 'px' }"
                @pointerdown="bar.movable && begin($event, bar.row)" @pointermove="preview"
                @pointerup="finish($event, bar.row)" @pointercancel="drag = undefined"
                @lostpointercapture="drag = undefined" @keydown.enter.prevent="detail(bar.row)"
                @click="!bar.movable && detail(bar.row)">
                <i v-if="bar.row.task.progress_rate" :style="{ width: bar.row.task.progress_rate + '%' }" />
                <span v-if="bar.width > 68">{{ bar.group ? bar.status : bar.row.task.task_name }}</span>
              </button>
              <span v-else-if="bar.row.start === null" class="unscheduled">未排期</span>
            </div>
          </div>
          <svg class="wires" :width="axis.pixels" :height="bars.length * rowHeight" aria-hidden="true">
            <defs>
              <marker id="mini-gantt-arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">
                <path d="M0 0 L6 3 L0 6 Z" fill="currentColor" />
              </marker>
            </defs>
            <path v-for="edge in arrows" :key="edge.id" :d="edge.path" fill="none"
              stroke="currentColor" stroke-width="1.3" marker-end="url(#mini-gantt-arrow)" />
          </svg>
        </div>
      </div>
      <el-empty v-if="!rows.length" description="暂无任务，可前往「任务」新建" />
    </div>
    <footer v-if="data">
      <span>蓝色为计划，绿色为已完成，橙色为阻塞，红色为延期，虚线为日期不完整。</span>
      <span>连线表示前置依赖，仅显示当前范围内有完整排期的任务关系。</span>
    </footer>
  </section>
</template>

<style scoped>
.gantt { --side: clamp(190px, 28vw, 330px); font-size: 13px; }
.tools, footer { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; color: var(--el-text-color-secondary); }
.tools span { margin-right: auto; }
footer { margin-top: 12px; font-size: 12px; }
.scroll { max-height: 66vh; overflow: auto; border: 1px solid var(--el-border-color-lighter); border-radius: 8px; }
header { position: sticky; top: 0; z-index: 5; background: var(--el-fill-color-light); }
.line, .grid { display: flex; }
.line { height: 38px; border-bottom: 1px solid var(--el-border-color-lighter); box-sizing: border-box; }
.body, .track { position: relative; }
.track { flex: 1; overflow: hidden; }
.grid, .wires { position: absolute; left: var(--side); inset-block: 0; pointer-events: none; }
.wires { color: var(--el-text-color-secondary); }
.cell { border-right: 1px solid var(--el-border-color-lighter); box-sizing: border-box; text-align: center; font-size: 12px; line-height: 38px; }
.weekend { background: var(--el-fill-color-lighter); color: var(--el-text-color-secondary); }
.today { position: absolute; top: 0; bottom: 0; border-left: 2px solid var(--el-color-danger); z-index: 1; }
.side { box-sizing: border-box; position: sticky; left: 0; z-index: 2; display: flex; align-items: center; gap: 6px; flex: none;
  width: var(--side); background: var(--el-bg-color); padding: 0 10px; border-right: 1px solid var(--el-border-color); }
header .side, .body .line:hover .side { background: var(--el-fill-color-light); }
.canvas button { font: inherit; cursor: pointer; color: inherit; border: 0; }
.canvas button:not(.side) { padding: 0; }
.name, .toggle, .locate, .side .link, .mark { background: transparent; }
.name { flex: 1; min-width: 0; text-align: left; }
.name b, .name small, .bar span, .mark span { display: block; text-overflow: ellipsis; overflow: hidden; white-space: nowrap; }
.name b { font-weight: 500; }
.name small, .unscheduled { color: var(--el-text-color-secondary); font-size: 12px; }
.unscheduled { line-height: 46px; padding-left: 14px; }
.name .warn { color: var(--el-color-danger); }
.canvas .link, .canvas .name:hover { color: var(--el-color-primary); flex-shrink: 0; }
.canvas .name:hover { flex-shrink: 1; }
.canvas .mark { height: 100%; display: flex; align-items: center; gap: 3px; position: absolute; color: var(--el-color-warning-dark-2); }
.canvas .bar { position: absolute; top: 11px; height: 24px; border-radius: 5px; background: var(--el-color-primary);
  color: white; overflow: hidden; box-sizing: border-box; font-size: 12px; }
.bar span { position: relative; margin-inline: 6px; }
.bar.group { background: var(--el-color-primary-dark-2); border-radius: 2px; }
.bar i { position: absolute; inset: 0 auto 0 0; background: var(--el-color-success-dark-2); }
.bar.done { background: var(--el-color-success-dark-2); }
.bar.cancelled { background: var(--el-color-info); }
.bar.blocked { background: var(--el-color-warning-dark-2); }
.bar.late { background: var(--el-color-danger); }
.bar.partial { border: 1px dashed var(--el-text-color-primary); }
.bar.movable { touch-action: none; cursor: grab; user-select: none; }
.bar.dragging { cursor: grabbing; opacity: .75; }
@media (max-width: 600px) {
  .gantt { --side: 160px; }
  .locate { display: none; }
}
</style>
