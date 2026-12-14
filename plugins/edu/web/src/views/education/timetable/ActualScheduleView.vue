<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from "vue";
import { useRoute } from "vue-router";
import { hasPerms } from "@/utils/auth";
import AttendanceContextPanel from "./AttendanceContextPanel.vue";
import {
  getCalendarTimetable,
  type DailyLesson,
  type DailyTimetable,
} from "@plugins/edu/web/src/api/education";
import type { ActualLesson } from "@plugins/edu/web/src/api/scheduleLifecycle";
import { getHttpErrorMessage } from "@/utils/http/index";
const props = defineProps<{
  orgId: string;
  classes: { value: string; label: string }[];
  teachers: { value: string; label: string }[];
  rooms: { value: string; label: string }[];
  courses: { value: string; label: string }[];
  manage?: boolean;
}>();
const emit = defineEmits<{
  change: [row: ActualLesson];
  legacy: [date: string];
}>();
type Mode = "day" | "week" | "range";
const showLessonActions = false;
function iso(date: Date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}
function parseDay(value: string) {
  return new Date(`${value}T12:00:00`);
}
function shift(value: string, days: number) {
  const date = parseDay(value);
  date.setDate(date.getDate() + days);
  return iso(date);
}
const today = () =>
  new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
const calendarDate = ref(parseDay(today()));
const mode = ref<Mode>("week");
const dates = ref<[string, string]>(weekOf(today()));
function weekOf(value: string): [string, string] {
  const start = shift(value, 1 - (parseDay(value).getDay() || 7));
  return [start, shift(start, 6)];
}
const route = useRoute();
const view = ref<"class" | "teacher" | "room">("class");
const resource = ref("");
const loading = ref(false);
const days = ref<DailyTimetable[]>([]);
const error = ref("");
const loaded = ref(false);
const attendanceLesson = ref<ActualLesson | null>(null);
const attendanceOpen = ref(false);
function closeAttendance() {
  attendanceOpen.value = false;
  attendanceLesson.value = null;
}
function showAttendance(row: ActualLesson) {
  if (!hasPerms("attendance:list")) return;
  attendanceLesson.value = row;
  attendanceOpen.value = true;
}
const options = computed(
  () =>
    (view.value === "class"
      ? props.classes
      : view.value === "teacher"
        ? props.teachers
        : props.rooms) || [],
);
const resourceLabel = computed(
  () =>
    options.value.find((r) => r.value === resource.value)?.label ||
    "请选择查看对象",
);
const labels: Record<string, string> = {
  regular: "正常上课",
  moved_in: "调入",
  moved_out: "已调走",
  extra: "补课",
  substituted: "代课",
  self_study: "自习",
  cancelled: "停课",
};
const displayDays = computed(() =>
  days.value.map((day) => ({
    ...day,
    lessons: [...day.lessons].sort((a, b) =>
      lessonTime(a).localeCompare(lessonTime(b)),
    ),
  })),
);
function lessonTime(row: DailyLesson) {
  const clock = (value?: string) =>
    value
      ? new Date(value).toLocaleTimeString("zh-CN", {
          timeZone: "Asia/Shanghai",
          hour12: false,
          hour: "2-digit",
          minute: "2-digit",
        })
      : "";
  const start = row.start_time || clock(row.starts_at);
  const end = row.end_time || clock(row.ends_at);
  return start
    ? `${start}${end ? "–" + end : ""}`
    : row.slot_name || "时间待核对";
}
function dateLabel(value: string) {
  return parseDay(value).toLocaleDateString("zh-CN", {
    month: "long",
    day: "numeric",
    weekday: "long",
  });
}
function actual(row: DailyLesson, day: string): ActualLesson | null {
  if (
    !row.source_request_id ||
    !row.occurrence_key ||
    !row.starts_at ||
    !row.ends_at ||
    !row.class_id ||
    !row.course_id ||
    !row.offering_id
  )
    return null;
  return {
    occurrence_key: row.occurrence_key,
    related_occurrence_key: null,
    source_request_id: row.source_request_id,
    entry_id: row.id,
    class_id: row.class_id,
    course_id: row.course_id,
    offering_id: row.offering_id,
    room_id: row.room_id || null,
    execution_date: day,
    starts_at: row.starts_at,
    ends_at: row.ends_at,
    duties: [
      ...(row.lead_teacher_id
        ? [{ teacher_id: row.lead_teacher_id, role: "lead" }]
        : []),
      ...(row.assistant_teacher_id
        ? [{ teacher_id: row.assistant_teacher_id, role: "assistant" }]
        : []),
    ],
    scheduled_teaching_periods: row.teaching_periods || 0,
    kind: row.actual_kind || "regular",
  };
}
function openAttendance(row: DailyLesson, day: string) {
  const lesson = actual(row, day);
  if (lesson) showAttendance(lesson);
}
function requestChange(row: DailyLesson, day: string) {
  const lesson = actual(row, day);
  if (lesson) emit("change", lesson);
}
let sequence = 0;
function invalidate() {
  closeAttendance();
  sequence++;
  days.value = [];
  loaded.value = false;
  error.value = "";
  loading.value = false;
}
async function load() {
  invalidate();
  if (!props.orgId || !resource.value) return;
  if (!dates.value?.[0] || !dates.value?.[1]) {
    error.value = "请从日历选择日期或起止范围";
    return;
  }
  const count =
    (parseDay(dates.value[1]).getTime() - parseDay(dates.value[0]).getTime()) /
    86400000;
  if (count < 0 || count > 30) {
    error.value = "一次可查看最多31天，请调整日期范围";
    return;
  }
  const request = sequence;
  loading.value = true;
  try {
    const { data } = await getCalendarTimetable({
      org_id: props.orgId,
      date_from: dates.value[0],
      date_to: dates.value[1],
      view: view.value,
      resource_id: resource.value,
    });
    if (request === sequence) {
      days.value = data.days;
      loaded.value = true;
    }
  } catch (e) {
    if (request === sequence)
      error.value = getHttpErrorMessage(e, "课表暂时未能加载，请重试");
  } finally {
    if (request === sequence) loading.value = false;
  }
}
function selectDate(value: Date) {
  const date = iso(value);
  dates.value = mode.value === "week" ? weekOf(date) : [date, date];
  void load();
}
function selectMode(value: Mode) {
  mode.value = value;
  selectDate(calendarDate.value);
}
function rangeChanged() {
  if (dates.value?.[0]) calendarDate.value = parseDay(dates.value[0]);
  void load();
}
function navigate(direction: number) {
  if (!dates.value?.[0]) return;
  const span =
    mode.value === "week"
      ? 7
      : mode.value === "day"
        ? 1
        : Math.round(
            (parseDay(dates.value[1]).getTime() -
              parseDay(dates.value[0]).getTime()) /
              86400000,
          ) + 1;
  dates.value = [
    shift(dates.value[0], span * direction),
    shift(dates.value[1], span * direction),
  ];
  calendarDate.value = parseDay(dates.value[0]);
  void load();
}
function goToday() {
  calendarDate.value = parseDay(today());
  selectDate(calendarDate.value);
}
function changeView() {
  resource.value = options.value[0]?.value || "";
  void load();
}
function printTimetable() {
  window.print();
}
watch(() => props.orgId, invalidate);
let appliedTeacher = "";
watch(
  () => [props.orgId, options.value, props.teachers, route.query.teacher_id] as const,
  () => {
    const teacherId = route.query.teacher_id;
    if (typeof teacherId === "string" && teacherId !== appliedTeacher &&
        props.teachers.some(option => option.value === teacherId)) {
      appliedTeacher = teacherId;
      view.value = "teacher";
      resource.value = teacherId;
    }
    if (!options.value.some((r) => r.value === resource.value))
      resource.value = options.value[0]?.value || "";
    void load();
  },
  { immediate: true },
);
onBeforeUnmount(invalidate);
defineExpose({ load });
</script>
<template>
  <section class="calendar-workspace">
    <aside class="date-sidebar no-print">
      <el-calendar v-model="calendarDate">
        <template #date-cell="{ data }">
          <button
            type="button"
            class="calendar-day"
            :class="{
              'in-range':
                dates?.[0] && data.day >= dates[0] && data.day <= dates[1],
              'is-today': data.day === today(),
            }"
            :aria-label="data.day"
            @click="selectDate(parseDay(data.day))"
          >
            {{ Number(data.day.slice(-2)) }}
          </button>
        </template>
      </el-calendar>
      <p>点击日期查看当天或所在周；也可选择一段日期。</p>
    </aside>
    <main class="schedule-content" v-loading="loading">
      <div class="calendar-filters no-print list-filters" data-list-context="calendar-resource">
        <el-radio-group v-model="view" @change="changeView"
          ><el-radio-button value="class">班级</el-radio-button
          ><el-radio-button value="teacher">教师</el-radio-button
          ><el-radio-button value="room">教室</el-radio-button></el-radio-group
        >
        <el-select
          v-model="resource"
          filterable
          placeholder="请选择查看对象"
          class="resource-select"
          @change="load"
          ><el-option
            v-for="item in options"
            :key="item.value"
            :value="item.value"
            :label="item.label"
        /></el-select>
        <el-button data-action="primary" @click="load">刷新</el-button
        ><el-button data-action="export" @click="printTimetable">打印</el-button>
      </div>
      <div class="calendar-toolbar no-print list-filters" data-list-context="calendar-navigation">
        <el-radio-group v-model="mode" @change="selectMode"
          ><el-radio-button value="day">日</el-radio-button
          ><el-radio-button value="week">周</el-radio-button
          ><el-radio-button value="range"
            >日期范围</el-radio-button
          ></el-radio-group
        >
        <el-date-picker
          v-if="mode === 'range'"
          v-model="dates"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          :clearable="false"
          @change="rangeChanged"
        />
        <div class="date-navigation">
          <el-button data-action="neutral" aria-label="上一段日期" @click="navigate(-1)"
            >上一{{
              mode === "week" ? "周" : mode === "day" ? "天" : "段"
            }}</el-button
          ><el-button data-action="neutral" @click="goToday">今天</el-button
          ><el-button data-action="neutral" aria-label="下一段日期" @click="navigate(1)"
            >下一{{
              mode === "week" ? "周" : mode === "day" ? "天" : "段"
            }}</el-button
          >
        </div>
      </div>
      <header class="schedule-heading">
        <div>
          <h2>{{ resourceLabel }}</h2>
          <p>
            {{ dates?.[0]
            }}<template v-if="dates?.[1] !== dates?.[0]">
              至 {{ dates?.[1] }}</template
            >
          </p>
        </div>
        <span>已纳入批准的调代课、停课与调休</span>
      </header>
      <el-alert
        v-if="error"
        :title="error"
        type="error"
        :closable="false"
        show-icon
        ><el-button data-action="primary" link @click="load">重新加载</el-button></el-alert
      >
      <el-empty v-if="!resource" description="暂无可查看的班级、教师或教室" />
      <div v-else-if="loaded" class="days-scroll">
        <div class="days-board" :class="mode">
          <section
            v-for="day in displayDays"
            :key="day.date"
            class="day-column"
            :class="{ 'today-column': day.date === today() }"
          >
            <header class="day-heading">
              <h3>{{ dateLabel(day.date) }}</h3>
              <small v-if="day.date === today()">今天</small
              ><span v-if="day.plan"
                >V{{ day.plan.version_no }} ·
                {{ day.lessons.length }}项安排</span
              >
            </header>
            <p v-if="day.calendar_note" class="change-reason">学校安排：{{day.calendar_note}}</p>
            <p v-if="!day.lessons.length" class="day-empty">
              {{ day.available ? "当天没有课程安排" : "当天没有已发布课表" }}
            </p>
            <article
              v-for="row in day.lessons"
              :key="row.occurrence_key || row.id"
              class="lesson-card"
              :class="row.occurrence_code"
            >
              <div class="lesson-top">
                <strong>{{ lessonTime(row) }}</strong
                ><span
                  v-if="row.occurrence_code !== 'regular'"
                  class="lesson-status"
                  >{{ row.is_fixed_duty ? "班主任值班" : labels[row.occurrence_code] || "已调整" }}</span
                >
              </div>
              <h4>{{ row.course_name || "历史课程" }}</h4>
              <p v-if="view !== 'class'">{{ row.class_name }}</p>
              <p>
                {{
                  [row.lead_teacher_name, row.assistant_teacher_name]
                    .filter(Boolean)
                    .join(" / ") ||
                  (row.occurrence_code === "cancelled"
                    ? "本节停课"
                    : row.occurrence_code === "self_study"
                      ? "自主学习"
                      : "未安排教师")
                }}
              </p>
              <p>{{ row.room_name || "未指定教室" }}</p>
              <p v-if="row.change?.reason" class="change-reason">
                {{ row.change.reason }}
              </p>
              <p
                v-if="
                  row.occurrence_code === 'moved_out' && row.change?.target_date
                "
                class="change-reason"
              >
                已调至 {{ row.change.target_date }}
              </p>
              <footer
                v-if="
                  showLessonActions &&
                  actual(row, day.date) &&
                  !['cancelled', 'moved_out'].includes(row.occurrence_code)
                "
                class="no-print"
              >
                <el-button
                  data-action="neutral"
                  v-if="hasPerms('attendance:list')"
                  link
                  type="primary"
                  @click="openAttendance(row, day.date)"
                  >考勤核对</el-button
                ><el-button
                  data-action="primary"
                  v-if="
                    manage &&
                    row.occurrence_code === 'regular' &&
                    day.date >= today()
                  "
                  link
                  type="primary"
                  @click="requestChange(row, day.date)"
                  >申请调整</el-button
                >
              </footer>
            </article>
          </section>
        </div>
      </div>
      <el-dialog
        v-model="attendanceOpen"
        title="同班当日考勤核对"
        width="90%"
        destroy-on-close
        @closed="closeAttendance"
        ><AttendanceContextPanel
          v-if="attendanceOpen && attendanceLesson"
          :lesson="attendanceLesson"
      /></el-dialog>
    </main>
  </section>
</template>
<style scoped>
.calendar-workspace {
  display: grid;
  grid-template-columns: 290px minmax(0, 1fr);
  gap: 22px;
  align-items: start;
}
.date-sidebar {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  padding: 6px;
  background: var(--el-fill-color-blank);
}
.date-sidebar p {
  font-size: 13px;
  line-height: 1.8;
  margin: 12px;
  color: var(--el-text-color-secondary);
}
.date-sidebar :deep(.el-calendar) {
  --el-calendar-cell-width: 36px;
}
.date-sidebar :deep(.el-calendar__header) {
  padding: 12px 6px;
  flex-wrap: wrap;
  gap: 8px;
}
.date-sidebar :deep(.el-calendar__body) {
  padding: 10px 4px;
}
.date-sidebar :deep(.el-calendar-day) {
  height: 36px;
  padding: 0;
}
.calendar-day {
  width: 100%;
  height: 100%;
  border: 0;
  background: transparent;
  color: inherit;
  cursor: pointer;
  border-radius: 6px;
}
.calendar-day.in-range {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
}
.calendar-day.is-today {
  font-weight: 800;
  box-shadow: inset 0 0 0 1px var(--el-color-primary);
}
.schedule-content {
  min-width: 0;
}
.calendar-filters,
.calendar-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}
.resource-select {
  width: 220px;
}
.date-navigation {
  margin-left: auto;
  display: flex;
  gap: 6px;
}
.date-navigation :deep(.el-button + .el-button) {
  margin-left: 0;
}
.schedule-heading {
  display: flex;
  gap: 16px;
  justify-content: space-between;
  align-items: center;
  margin: 20px 0;
}
.schedule-heading h2 {
  margin: 0;
  font-size: 22px;
}
.schedule-heading p,
.schedule-heading > span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.days-scroll {
  overflow: auto;
  padding-bottom: 10px;
}
.days-board {
  display: grid;
  gap: 12px;
  align-items: start;
}
.days-board.week {
  grid-template-columns: repeat(7, minmax(175px, 1fr));
}
.days-board.day {
  grid-template-columns: minmax(260px, 660px);
}
.days-board.range {
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
}
.day-column {
  min-height: 250px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  padding: 10px;
}
.today-column {
  border-color: var(--el-color-primary-light-5);
}
.day-heading {
  min-height: 64px;
  padding: 4px 2px 12px;
}
.day-heading h3 {
  margin: 0 0 8px;
  font-size: 15px;
}
.day-heading span,
.day-heading small {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.day-heading small {
  color: var(--el-color-primary);
  margin-right: 8px;
}
.day-empty {
  text-align: center;
  margin: 32px 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.lesson-card {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-left: 3px solid var(--el-color-primary);
  border-radius: 8px;
  padding: 12px;
  margin-bottom: 10px;
}
.lesson-top {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 6px;
  font-size: 12px;
}
.lesson-status {
  color: var(--el-color-warning-dark-2);
}
.lesson-card h4 {
  font-size: 16px;
  line-height: 1.5;
  margin: 12px 0 8px;
}
.lesson-card p {
  font-size: 13px;
  line-height: 1.6;
  margin: 5px 0;
  color: var(--el-text-color-regular);
}
.lesson-card.cancelled,
.lesson-card.moved_out {
  border-left-color: var(--el-color-info);
  background: var(--el-fill-color-light);
}
.cancelled h4,
.moved_out h4 {
  text-decoration: line-through;
  color: var(--el-text-color-secondary);
}
.lesson-card.substituted {
  border-left-color: var(--el-color-warning);
}
.lesson-card.moved_in,
.lesson-card.extra {
  border-left-color: var(--el-color-success);
}
.lesson-card .change-reason {
  border-top: 1px dashed var(--el-border-color);
  padding-top: 8px;
  margin-top: 8px;
  font-size: 12px;
}
.lesson-card footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}
.lesson-card footer :deep(.el-button + .el-button) {
  margin-left: 0;
}
@media (max-width: 1100px) {
  .calendar-workspace {
    grid-template-columns: 1fr;
  }
  .date-sidebar {
    max-width: 360px;
  }
  .schedule-heading {
    align-items: start;
    flex-direction: column;
  }
}
@media print {
  .no-print {
    display: none !important;
  }
  .calendar-workspace {
    display: block;
  }
  .days-scroll {
    overflow: visible;
  }
  .days-board.week {
    grid-template-columns: repeat(7, minmax(0, 1fr));
  }
  .day-column {
    padding: 4px;
  }
  .lesson-card {
    padding: 6px;
    break-inside: avoid;
  }
  .lesson-card h4 {
    font-size: 12px;
  }
  .schedule-heading {
    margin-top: 0;
  }
}
</style>
