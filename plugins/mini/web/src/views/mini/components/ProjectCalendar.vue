<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { ElMessage } from "element-plus";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  useSampleApi, type GanttData, type ProjectTaskOptions, type ProjectTaskRow,
} from "@plugins/mini/web/src/api/mini";
import { dateOf, dayOf } from "./ganttTimeline";
import {
  adjacent, calendarDays, calendarEntries, calendarItems, dayLabel,
  type CalendarItem, type Period,
} from "./projectCalendar";

const props = defineProps<{
  projectId: string;
  version: number;
  assignees: ProjectTaskOptions["assignees"];
  statuses: ProjectTaskOptions["statuses"];
  displayView?: string;
  viewDisabled?: boolean;
}>();
const emit = defineEmits<{
  detail: [task: ProjectTaskRow];
  edit: [task: { id: string; project_id: string }];
  milestones: [];
  view: [name: string];
}>();
const { getGantt, getProjectTask } = useSampleApi();
const data = shallowRef<GanttData>();
const busy = ref(false);
const failed = ref(false);
const now = ref(Date.now());
const today = computed(() => dayOf(now.value));
const anchor = ref(today.value);
const period = ref<Period>("month");
const owner = ref("");
const showMarks = ref(true);
const agenda = ref<number | "late" | "unplanned" | null>(null);
const days = computed(() => calendarDays(anchor.value, period.value));
const month = computed(() => dateOf(anchor.value).slice(0, 7));
const caption = computed(() => period.value === "month"
  ? month.value.replace("-", " 年 ") + " 月"
  : dateOf(days.value[0]) + " 至 " + dateOf(days.value[6]));
const names = computed(() => new Map(props.assignees.map(a => [a.id, a.full_name])));
const statuses = computed(() => new Map(props.statuses.map(s => [s.value, s.label])));
const all = computed(() => data.value ? calendarItems(data.value, now.value) : []);
const owners = computed(() => Array.from(new Set(all.value.map(i => i.owner).filter(Boolean))));
const filtered = computed(() => all.value.filter(i => i.kind === "milestone" ? showMarks.value
  : !owner.value || (i.owner ?? "unassigned") === owner.value));
const cells = computed(() => calendarEntries(days.value, filtered.value));
const nearest = computed(() => {
  let result: number | null = null;
  for (const item of filtered.value) {
    for (const day of [item.start, item.end]) {
      if (day !== null && (result === null || Math.abs(day - anchor.value) < Math.abs(result - anchor.value)))
        result = day;
    }
  }
  return result;
});
const late = computed(() => filtered.value.filter(i => i.late).sort((a, b) => a.end - b.end));
const unplanned = computed(() => filtered.value.filter(i => i.start === null && i.end === null));
const agendaItems = computed(() => agenda.value === "late" ? late.value :
  agenda.value === "unplanned" ? unplanned.value : cells.value.find(c => c.day === agenda.value)?.items ?? []);
const agendaTitle = computed(() => agenda.value === "late" ? "全部延期事项" :
  agenda.value === "unplanned" ? "未排期任务" : agenda.value === null ? "" : dateOf(agenda.value));
const weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
function person(item: CalendarItem) {
  return item.owner ? names.value.get(item.owner) || "负责人不可用" : "未分配";
}
function state(item: CalendarItem) {
  if (item.kind === "task") return statuses.value.get(item.status) ?? item.status;
  return item.status === "accepted" ? "已验收" : item.status === "submitted" ? "待验收" : "进行中";
}
function info(item: CalendarItem) {
  const range = item.kind === "milestone" ? "里程碑 · " + dateOf(item.end) :
    [person(item), item.start !== null && "开始 " + dateOf(item.start),
      item.end !== null && "截止 " + dateOf(item.end)].filter(Boolean).join(" · ");
  return (item.late ? "已延期 · " : "") + state(item) + " · " + range;
}
function locate(item: CalendarItem) {
  anchor.value = item.end ?? item.start;
  agenda.value = null;
}
function edit(item: CalendarItem) {
  agenda.value = null;
  emit("edit", { id: item.id, project_id: props.projectId });
}
let request = 0;
let timer: ReturnType<typeof setInterval>;
onMounted(() => { timer = setInterval(() => { now.value = Date.now(); }, 60000); });
onBeforeUnmount(() => { ++request; clearInterval(timer); });
async function load() {
  const token = ++request;
  busy.value = true;
  agenda.value = null;
  try {
    const response = await getGantt(props.projectId);
    if (token !== request) return;
    if (response.code !== 0) throw new Error(response.message);
    data.value = response.data;
    now.value = Date.now();
    if (owner.value && owner.value !== "unassigned" && !owners.value.includes(owner.value)) owner.value = "";
    failed.value = false;
  } catch (error) {
    if (token !== request) return;
    data.value = undefined;
    failed.value = true;
    ElMessage.error(error instanceof Error ? error.message : "项目日历加载失败");
  } finally {
    if (token === request) busy.value = false;
  }
}
watch(() => props.version, load, { immediate: true });
async function open(item: CalendarItem) {
  if (busy.value) return;
  if (item.kind === "milestone") {
    agenda.value = null;
    emit("milestones");
    return;
  }
  const token = ++request;
  busy.value = true;
  try {
    const response = await getProjectTask(props.projectId, item.id);
    if (token !== request) return;
    if (response.code !== 0) throw new Error(response.message);
    agenda.value = null;
    emit("detail", response.data);
  } catch (error) {
    if (token === request) ElMessage.error(error instanceof Error ? error.message : "任务读取失败");
  } finally {
    if (token === request) busy.value = false;
  }
}
</script>

<template>
  <section v-loading="busy" class="list-page calendar">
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
      <el-form-item label="周期：">
        <el-radio-group v-model="period" aria-label="日历周期">
          <el-radio-button value="month">月历</el-radio-button>
          <el-radio-button value="week">周历</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="日期：">
        <el-date-picker :model-value="dateOf(anchor)" type="date" value-format="YYYY-MM-DD"
          :clearable="false" style="width: 148px" aria-label="跳转日期" @change="anchor = dayOf($event)" />
      </el-form-item>
      <el-form-item label="负责人：">
        <el-select v-model="owner" clearable filterable placeholder="全部负责人" aria-label="负责人" style="width: 160px">
          <el-option value="unassigned" label="未分配" />
          <el-option v-for="id in owners" :key="id" :value="id" :label="names.get(id) || '负责人不可用'" />
        </el-select>
      </el-form-item>
      <el-form-item label="里程碑：">
        <el-checkbox v-model="showMarks">显示项目里程碑</el-checkbox>
      </el-form-item>
      <el-form-item>
        <el-button data-list-query="search" type="primary" :icon="useRenderIcon('ri/search-line')" :loading="busy" @click="load">搜索</el-button>
        <el-button data-list-query="reset" :icon="useRenderIcon('ri/refresh-line')" @click="period = 'month'; anchor = today; owner = ''; showMarks = true; load()">重置</el-button>
      </el-form-item>
    </el-form>
    <div class="list-card-toolbar list-card-toolbar-compact">
      <div class="list-card-actions">
        <el-button-group>
          <el-button :aria-label="period === 'month' ? '上个月' : '上一周'" @click="anchor = adjacent(anchor, period, -1)">{{ period === "month" ? "上个月" : "上一周" }}</el-button>
          <el-button @click="anchor = today">今天</el-button>
          <el-button :aria-label="period === 'month' ? '下个月' : '下一周'" @click="anchor = adjacent(anchor, period, 1)">{{ period === "month" ? "下个月" : "下一周" }}</el-button>
        </el-button-group>
      </div>
    </div>
    <el-alert v-if="failed" type="error" title="加载失败，请重新加载" :closable="false" />
    <template v-if="data">
      <div class="heading">
        <h3>{{ caption }}</h3>
        <el-button link :type="late.length ? 'danger' : 'info'" :disabled="!late.length" @click="agenda = 'late'">
          延期 {{ late.length }}
        </el-button>
        <el-button link type="primary" :disabled="!unplanned.length" @click="agenda = 'unplanned'">
          未排期 {{ unplanned.length }}
        </el-button>
      </div>
      <div v-if="cells.every(c => !c.items.length)" class="empty">
        当前{{ period === 'month' ? '月历' : '周历' }}没有安排
        <el-button v-if="nearest !== null" link type="primary" @click="anchor = nearest">
          跳到 {{ dateOf(nearest) }}
        </el-button>
        <el-button v-else-if="unplanned.length" link type="primary" @click="agenda = 'unplanned'">
          查看未排期任务
        </el-button>
      </div>
      <div class="scroll">
        <div class="grid" :class="period">
          <strong v-for="label in weekdays" :key="label">{{ label }}</strong>
          <div v-for="cell in cells" :key="cell.day" class="day"
            :class="{ outside: period === 'month' && !dateOf(cell.day).startsWith(month), today: cell.day === today }">
            <button class="date" :aria-label="dateOf(cell.day) + '，' + cell.items.length + ' 项'"
              @click="agenda = cell.day">
              <b>{{ period === 'week' || dateOf(cell.day).endsWith('-01') ? dateOf(cell.day).slice(5) : Number(dateOf(cell.day).slice(-2)) }}</b>
              <span v-if="cell.day === today">今天</span>
            </button>
            <button v-for="item in period === 'month' ? cell.items.slice(0, 3) : cell.items" :key="item.id"
              class="event" :class="[item.kind, item.status, { late: item.late }]"
              :title="item.title + ' · ' + info(item)" @click="open(item)">
              <span>{{ dayLabel(item, cell.day) }} · {{ item.title }}</span>
              <small v-if="period === 'week'">{{ item.late ? "延期 · " : "" }}{{ item.kind === 'task' ? person(item) : state(item) }}</small>
            </button>
            <button v-if="period === 'month' && cell.items.length > 3" class="more"
              @click="agenda = cell.day">还有 {{ cell.items.length - 3 }} 项</button>
          </div>
        </div>
      </div>
      <p>北京时间 · 点击日期查看当天全部事项。红色表示延期，◆ 表示里程碑。延期和未排期统计涵盖筛选范围内的所有日期。</p>
    </template>
    <el-dialog :model-value="agenda !== null" :title="agendaTitle" width="min(600px, 94vw)"
      @close="agenda = null">
      <el-empty v-if="!agendaItems.length" description="当天没有安排" />
      <div v-for="item in agendaItems" :key="item.id" class="agenda">
        <button class="entry" @click="open(item)">
          {{ item.kind === 'milestone' ? '◆ ' : '' }}{{ item.title }}
          <small :class="{ warning: item.late }">{{ info(item) }}</small>
        </button>
        <el-button v-if="agenda === 'late'" link @click="locate(item)">定位</el-button>
        <el-button v-if="data?.can_manage && item.kind === 'task'" link type="primary" @click="edit(item)">排期</el-button>
      </div>
    </el-dialog>
  </section>
</template>

<style scoped>
.tools, .heading, .agenda { display: flex; align-items: center; gap: 10px; }
.tools, .heading { flex-wrap: wrap; }
.heading { margin-bottom: 12px; }
.empty { padding: 10px 12px; margin-bottom: 12px; background: var(--el-fill-color-light);
  color: var(--el-text-color-secondary); font-size: 13px; }
h3 { margin: 0 auto 0 0; font-size: 17px; }
.scroll { overflow: auto; border: 1px solid var(--el-border-color-lighter); border-radius: 8px; }
.grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); min-width: 770px;
  gap: 1px; background: var(--el-border-color-lighter); }
.grid strong { background: var(--el-fill-color-light); text-align: center; padding: 9px; font-size: 13px; }
.day { background: var(--el-bg-color); padding: 5px; min-height: 128px; }
.week .day { min-height: 330px; }
.outside { background: var(--el-fill-color-lighter); color: var(--el-text-color-placeholder); }
.today { box-shadow: inset 0 0 0 1px var(--el-color-primary); }
.grid button, .entry { display: block; width: 100%; text-align: left; cursor: pointer; font: inherit;
  background: transparent; border: 0; color: inherit; border-radius: 4px; padding: 4px 6px; }
.grid .date { display: flex; align-items: center; justify-content: space-between; font-size: 13px; }
.today .date, .grid .more, .entry { color: var(--el-color-primary); }
.grid .event, .grid .more { margin-top: 3px; font-size: 12px; }
.grid .event { color: var(--el-color-primary); background: var(--el-color-primary-light-9); }
.event span, .event small { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.week .event span { white-space: normal; overflow-wrap: anywhere; }
.grid .milestone, .grid .blocked { color: var(--el-color-warning-dark-2); background: var(--el-color-warning-light-9); }
.grid .done, .grid .accepted { color: var(--el-color-success-dark-2); background: var(--el-color-success-light-9); }
.grid .cancelled { color: var(--el-text-color-secondary); background: var(--el-fill-color-light); text-decoration: line-through; }
.grid .late { color: var(--el-color-danger); background: var(--el-color-danger-light-9); }
.grid button:hover, .entry:hover { box-shadow: inset 0 0 0 1px currentColor; }
.agenda { padding: 8px 0; border-bottom: 1px solid var(--el-border-color-lighter); }
.entry { flex: 1; overflow-wrap: anywhere; }
small, p { display: block; margin: 6px 0 0; color: var(--el-text-color-secondary); font-size: 12px; }
.warning { color: var(--el-color-danger); }
</style>
