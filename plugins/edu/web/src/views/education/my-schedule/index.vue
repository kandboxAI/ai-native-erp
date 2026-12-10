<script setup lang="ts">
import { getHttpErrorMessage } from "@/utils/http/index";
/**
 * 教师个人课表（需求 3 / B-3「并为教师提供个人课表与上课提醒」）。
 *
 * 与「课表查询」的区别：这里的课表是**当前登录教师自己的**，
 * 并且**已叠加当日生效的调代课**（`edu_sched_change` 状态 approved）——
 * 保留改自习、被代课和调出的原安排并注明结果；统计只计算本人实际授课。
 *
 * 后端 `GET /education/schedule/my-schedule` 是**单日**接口（不传 `day` 取今天），
 * 本页通过范围接口一次读取周一至周日；
 * 任一天取数失败只让那天显示异常，不整页崩。
 */
import { computed, onMounted, ref, watch } from "vue";
import ScheduleDay from "./ScheduleDay.vue";
import { summarizeWorkload, type WorkloadKey } from "./workload";
import ListPagination from "@/components/ListPagination/index.vue";
import { ElMessage } from "element-plus";
import {
  dispatchClassReminders,
  getMySchedule,
  getMyCalendar,
  type MyLesson,
  type MyScheduleResult,
} from "@plugins/edu/web/src/api/educationScheduling";
import { hasPerms } from "@/utils/auth";
import { useRouter } from "vue-router";

defineOptions({ name: "EduMySchedule" });

const WEEKDAYS = [1, 2, 3, 4, 5, 6, 7];
const WEEKDAY_LABELS: Record<number, string> = {
  1: "星期一",
  2: "星期二",
  3: "星期三",
  4: "星期四",
  5: "星期五",
  6: "星期六",
  7: "星期日",
};

type DayPane = {
  date: string;
  weekday: number;
  weekdayLabel: string;
  lessons: MyLesson[];
  changes: NonNullable<MyScheduleResult["changes"]>;
  changedPeriods: number;
  error: string;
  calendarNote: string;
  leaves: NonNullable<MyScheduleResult["leaves"]>;
};

const router = useRouter();
const canOpenQuery = computed(() => hasPerms("education:schedule:view") && router.hasRoute("EduTimetableQuery"));
const loading = ref(false);
const hasTeacher = ref(true);
const weekError = ref("");
const anchor = ref(new Date());
const viewMode = ref<"week" | "month">("month");
const selectedDate = ref("");
const dayDialogVisible = ref(false);
const selectedPane = computed(() => days.value.find(d => d.date === selectedDate.value));
function openDay(pane: DayPane) { selectedDate.value = pane.date; dayDialogVisible.value = true; }
const canRemind = ref(false);
const termName = ref("");
const teacherNo = ref("");
const days = ref<DayPane[]>([]);

const todayKey = toKey(new Date());
let weekRequest = 0;
watch([anchor, viewMode], () => { dayDialogVisible.value = false; loadWeek(); });
const monthPadding = computed(() => (new Date(anchor.value.getFullYear(), anchor.value.getMonth(), 1).getDay() + 6) % 7);
const monthEndPadding = computed(() => (7 - (monthPadding.value + days.value.length) % 7) % 7);
const monthLabel = computed(() => `${anchor.value.getFullYear()}年${anchor.value.getMonth() + 1}月`);
function periods(pane: DayPane, substitute = false) {
  return pane.lessons.filter(l => l.is_teaching !== false && (!substitute || l.role_code === "substitute"))
    .reduce((total, l) => total + (l.periods || 1), 0);
}
const monthLeaveDays = computed(() => days.value.filter(d => d.leaves.length).length);
const substitutePeriods = computed(() => days.value.reduce((total, d) => total + periods(d, true), 0));

const workloadScope = ref<"elapsed" | "month">("month");
const workload = computed(() => summarizeWorkload(days.value, workloadScope.value));
const workloadDialog = ref(false);
const workloadCategory = ref<WorkloadKey>("actual");
const workloadPage = ref(1);
const workloadLabels: Record<WorkloadKey, string> = { base: "原排课时", added: "增加课时", reduced: "减少课时", actual: "最终课时" };
const workloadRows = computed(() => workload.value.rows.filter(row => row.accounting[workloadCategory.value] > 0));
const pagedWorkloadRows = computed(() => workloadRows.value.slice((workloadPage.value - 1) * 20, workloadPage.value * 20));
function showWorkload(key: WorkloadKey) { workloadCategory.value = key; workloadPage.value = 1; workloadDialog.value = true; }
watch([anchor, viewMode, workloadScope], () => { workloadDialog.value = false; });

/** 该周周一（ISO 周，周一为一周之首） */
function mondayOf(base: Date): Date {
  const copy = new Date(base.getFullYear(), base.getMonth(), base.getDate());
  const weekday = copy.getDay() === 0 ? 7 : copy.getDay();
  copy.setDate(copy.getDate() - (weekday - 1));
  return copy;
}

function toKey(day: Date): string {
  const month = `${day.getMonth() + 1}`.padStart(2, "0");
  const date = `${day.getDate()}`.padStart(2, "0");
  return `${day.getFullYear()}-${month}-${date}`;
}

function shiftWeek(step: number) {
  if (viewMode.value === "month") {
    anchor.value = new Date(anchor.value.getFullYear(), anchor.value.getMonth() + step, 1);
    return;
  }
  const next = new Date(anchor.value);
  next.setDate(next.getDate() + step * 7);
  anchor.value = next;
}

const weekRangeLabel = computed(() => {
  const monday = mondayOf(anchor.value);
  const friday = new Date(monday);
  friday.setDate(friday.getDate() + 6);
  return `${toKey(monday)} ~ ${toKey(friday)}`;
});

const isCurrentWeek = computed(
  () => toKey(mondayOf(anchor.value)) === toKey(mondayOf(new Date())),
);

/** 当天课数 + 全周总节次，用于顶部概览 */
const weekTotals = computed(() => {
  const perDay = days.value.map((item) => item.lessons.filter(lesson => lesson.is_teaching !== false).length);
  return {
    lessons: perDay.reduce((sum, value) => sum + value, 0),
    periods: days.value.reduce(
      (sum, item) =>
        sum + item.lessons.filter(lesson => lesson.is_teaching !== false).reduce((n, lesson) => n + (lesson.periods || 1), 0),
      0,
    ),
    changed: days.value.reduce((sum, item) => sum + item.changedPeriods, 0),
  };
});

async function loadWeek() {
  const request = ++weekRequest;
  loading.value = true;
  days.value = [];
  weekError.value = "";
  termName.value = "";
  teacherNo.value = "";
  const first = viewMode.value === "month" ? new Date(anchor.value.getFullYear(), anchor.value.getMonth(), 1) : mondayOf(anchor.value);
  const count = viewMode.value === "month" ? new Date(anchor.value.getFullYear(), anchor.value.getMonth() + 1, 0).getDate() : 7;
  const targets = Array.from({ length: count }, (_, index) => {
    const day = new Date(first);
    day.setDate(day.getDate() + index);
    return day;
  });
  let results: { pane: DayPane; data: MyScheduleResult | null }[] = [];
  try {
    const { data } = await getMyCalendar(
      toKey(targets[0]),
      toKey(targets[targets.length - 1]),
    );
    if (request !== weekRequest) return;
    hasTeacher.value = data.has_teacher !== false;
    if (!hasTeacher.value) {
      loading.value = false;
      return;
    }
    results = targets.map((day) => {
      const hit = data.days.find((item) => item.date === toKey(day));
      return {
        pane: toPane(
          day,
          hit,
          hit?.error || (hit ? "" : "未返回该日期的课表，请刷新重试"),
        ),
        data: hit || null,
      };
    });
  } catch (error) {
    if (request === weekRequest) {
      weekError.value = getHttpErrorMessage(error, "读取课表失败，请刷新重试");
      loading.value = false;
    }
    return;
  }
  if (request !== weekRequest) return;
  days.value = results.map((item) => item.pane);
  if (!days.value.some(d => d.date === selectedDate.value))
    selectedDate.value = days.value.find(d => d.date === todayKey)?.date || days.value[0]?.date || "";
  // 学期名与工号取任意一次成功响应的即可（同一周同一学期）
  const hit = results.find((item) => item.data?.term_name);
  if (hit?.data?.term_name) termName.value = hit.data.term_name;
  if (hit?.data?.teacher?.teacher_no)
    teacherNo.value = hit.data.teacher.teacher_no;
  loading.value = false;
}

function toPane(day: Date, data?: MyScheduleResult, error = ""): DayPane {
  const weekday = day.getDay() === 0 ? 7 : day.getDay();
  return {
    date: toKey(day),
    weekday,
    weekdayLabel: data?.weekday_label || WEEKDAY_LABELS[weekday] || "",
    lessons: data?.list || [],
    changes: data?.changes || [],
    changedPeriods:
      data?.changed_periods ??
      (data?.list || [])
        .filter((lesson) => lesson.is_changed)
        .reduce((n, lesson) => n + (lesson.periods || 1), 0),
    error,
    calendarNote: data?.calendar_note || "",
    leaves: data?.leaves || [],
  };
}

/** 单独刷新某一天（今日概览用） */
async function refreshDay(pane: DayPane) {
  try {
    const { data } = await getMySchedule(pane.date);
    pane.lessons = data.list || [];
    pane.changes = data.changes || [];
    pane.changedPeriods =
      data.changed_periods ??
      pane.lessons
        .filter((lesson) => lesson.is_changed)
        .reduce((n, lesson) => n + (lesson.periods || 1), 0);
    pane.error = "";
    pane.calendarNote = data.calendar_note || "";
    if (data.term_name) termName.value = data.term_name;
    if (data.teacher?.teacher_no) teacherNo.value = data.teacher.teacher_no;
  } catch (error: any) {
    pane.error = getHttpErrorMessage(error, "读取失败");
  }
}

async function dispatchReminders() {
  try {
    const { data } = await dispatchClassReminders();
    ElMessage.success(
      `已派发今日课表提醒 ${data.daily} 条、课前提醒 ${data.upcoming} 条`,
    );
  } catch (error: any) {
    ElMessage.error(getHttpErrorMessage(error, "派发提醒失败"));
  }
}

onMounted(async () => {
  canRemind.value = hasPerms(["education:schedule:remind"]);
  await loadWeek();
});
</script>

<template>
  <ReListPresentation>
  <div v-loading="loading" class="my-schedule list-presentation-container">
    <ReListHeading title="我的课表">
      <template #actions>
        <el-tag v-if="teacherNo" effect="plain">工号 {{ teacherNo }}</el-tag>
        <el-radio-group v-model="viewMode"><el-radio-button value="week">周视图</el-radio-button><el-radio-button value="month">月视图</el-radio-button></el-radio-group>
        <el-date-picker v-if="viewMode === 'month'" v-model="anchor" type="month" :clearable="false" format="YYYY年MM月" style="width:160px" />
        <el-button-group v-if="hasTeacher">
          <el-button data-action="neutral" @click="shiftWeek(-1)">{{ viewMode === 'month' ? '上一月' : '上一周' }}</el-button>
          <el-button data-action="neutral" @click="anchor = new Date()">
            {{ viewMode === 'month' ? '本月' : '本周' }}
          </el-button>
          <el-button data-action="neutral" @click="shiftWeek(1)">{{ viewMode === 'month' ? '下一月' : '下一周' }}</el-button>
        </el-button-group>
        <el-button data-action="primary" type="primary" @click="loadWeek">刷新</el-button>
        <el-button
          data-action="primary"
          v-if="hasTeacher && canRemind"
          type="success"
          plain
          @click="dispatchReminders"
        >
          手动派发上课提醒
        </el-button>
      </template>
    </ReListHeading>

    <el-alert v-if="weekError" title="课表读取失败" :description="weekError" type="error" show-icon :closable="false" />
    <el-empty v-else-if="!hasTeacher" description="当前账号没有关联教师档案，暂无个人课表">
      <el-button v-if="canOpenQuery" type="primary" @click="router.push({ name: 'EduTimetableQuery' })">前往课表查询</el-button>
    </el-empty>
    <template v-else>
    <section v-if="viewMode === 'week'" class="summary-grid list-page-summary">
      <div class="summary-card">
        <span>所在周</span>
        <strong>{{ weekRangeLabel }}</strong>
        <small>{{ isCurrentWeek ? '本周' : '非本周' }}</small>
      </div>
      <div class="summary-card">
        <span>所在学期</span>
        <strong>{{ termName || "— 未在学期内" }}</strong>
        <small>按当前学期课表计算</small>
      </div>
      <div class="summary-card">
        <span>本周需授课</span>
        <strong>{{ weekTotals.lessons }} 次</strong>
        <small>合计 {{ weekTotals.periods }} 课时</small>
      </div>
      <div class="summary-card">
        <span>调代课影响</span>
        <strong>{{ weekTotals.changed }} 节</strong>
        <small>含调入、调出及代课影响的课时</small>
      </div>
    </section>
    <section v-if="viewMode === 'month'" class="workload-overview">
      <div class="workload-heading"><div><h3>{{ monthLabel }} · 课时核对</h3><span>{{ termName || '未在学期内' }}</span></div>
        <el-radio-group v-model="workloadScope" size="small"><el-radio-button value="elapsed">截至今日</el-radio-button><el-radio-button value="month">整月预计</el-radio-button></el-radio-group>
      </div>
      <div class="workload-cards">
        <button class="workload-card workload-main" @click="showWorkload('actual')"><span>{{ workloadScope === 'month' ? '本月预计课时' : '截至今日课时' }}</span><strong>{{ workload.incomplete || loading ? '—' : workload.total.actual }} <small>节</small></strong><em>{{ workloadScope === 'month' ? '按已生效课表' : '按已结束课次，非考勤结果' }}</em></button>
        <button v-for="key in (['base', 'added', 'reduced'] as const)" :key="key" class="workload-card" @click="showWorkload(key)"><span>{{ workloadLabels[key] }}</span><strong>{{ workload.incomplete || loading ? '—' : workload.total[key] }} <small>节</small></strong><em>{{ key === 'base' ? '原有课程安排' : key === 'added' ? '代课、补课、调入' : '请假、被代课、调出等' }}</em></button>
      </div>
      <div class="workload-equation"><span>原排 + 增加 − 减少 = 最终课时</span><span>{{ workload.incomplete ? '部分日期数据不完整' : '点击数值查看明细' }}</span></div>
    </section>

    <el-alert
      v-if="days.some((item) => item.error)"
      type="warning"
      show-icon
      :closable="false"
      title="部分日期读取失败"
      :description="
        viewMode === 'month' ? `${days.filter(item => item.error).length} 天数据不完整，请点选日期查看并重试。` : days
          .filter((item) => item.error)
          .map((item) => `${item.date}：${item.error}`)
          .join('；')
      "
    />

    <el-empty
      v-if="viewMode === 'week' && !loading && !termName"
      description="当前不在学期范围内，或未找到你的教师档案"
    />

    <section v-if="viewMode === 'month'" class="month-board">
      <div v-for="label in ['一','二','三','四','五','六','日']" :key="label" class="month-weekday">星期{{ label }}</div>
      <div v-for="n in monthPadding" :key="`pad-${n}`" class="month-pad" />
      <button v-for="pane in days" :key="pane.date" class="month-day" :class="{ selected: selectedDate === pane.date, today: pane.date === todayKey }" @click="openDay(pane)">
        <span class="month-number">{{ Number(pane.date.slice(-2)) }}<small v-if="pane.date === todayKey">今天</small></span>
        <span v-if="pane.error" class="month-unavailable">数据未完整</span>
        <strong v-else-if="periods(pane)">{{ periods(pane) }} <small>课时</small></strong>
        <span v-else class="month-rest">{{ pane.lessons.some(l => l.is_fixed_duty) ? "无授课" : "无课" }}</span>
        <span v-if="pane.lessons.some(l => l.is_fixed_duty)" class="month-substitute">班主任值班</span>
        <span v-if="periods(pane, true)" class="month-substitute">代课 {{ periods(pane, true) }} 节</span>
        <span v-if="pane.leaves.length" class="month-leave">请假</span>
      </button>
      <div v-for="n in monthEndPadding" :key="`end-${n}`" class="month-pad" />
    </section>
    <section v-if="viewMode === 'week' && termName" class="week-board">
      <ScheduleDay v-for="pane in days" :key="pane.date" :pane="pane" :today="pane.date === todayKey" @retry="refreshDay(pane)" />
    </section>
    <el-dialog v-model="workloadDialog" :title="`${monthLabel} · ${workloadLabels[workloadCategory]}`" width="min(1000px, 95vw)" destroy-on-close>
      <p class="workload-detail-caption">{{ workloadScope === 'month' ? '整月预计' : '截至今日 · 已结束课次' }} · {{ workload.incomplete ? '数据不完整，以下为已读取明细' : `合计 ${workload.total[workloadCategory]} 节` }}</p>
      <div class="erp-list-panel"><el-table :data="pagedWorkloadRows" max-height="50vh">
        <el-table-column prop="date" label="日期" width="115" />
        <el-table-column label="时间" width="125"><template #default="{ row }">{{ row.start_time }}–{{ row.end_time }}</template></el-table-column>
        <el-table-column prop="course_name" label="课程" min-width="110" /><el-table-column prop="class_name" label="班级" min-width="150" />
        <el-table-column v-for="key in (['base', 'added', 'reduced', 'actual'] as const)" :key="key" :prop="`accounting.${key}`" :label="workloadLabels[key]" width="90" />
        <el-table-column prop="accounting.reason" label="核对事项" min-width="110" />
      </el-table><ListPagination v-model:current-page="workloadPage" :page-size="20" :total="workloadRows.length" layout="total, prev, pager, next" /></div>
      <template #footer><div class="erp-form-actions"><el-button @click="workloadDialog = false">关闭</el-button></div></template>
    </el-dialog>
    <el-dialog v-model="dayDialogVisible" :title="selectedPane ? `${selectedPane.date} · 课程安排` : '课程安排'" width="min(760px, 94vw)" destroy-on-close class="schedule-detail-dialog">
      <div class="dialog-day-scroll"><ScheduleDay v-if="selectedPane" :pane="selectedPane" expanded :today="selectedPane.date === todayKey" @retry="selectedPane && refreshDay(selectedPane)" /></div>
      <template #footer><div class="erp-form-actions"><el-button @click="dayDialogVisible = false">关闭</el-button></div></template>
    </el-dialog>
    </template>
  </div>

  </ReListPresentation>
</template>

<style scoped>
.workload-overview { border:1px solid var(--el-border-color-lighter);border-radius:14px;background:var(--el-bg-color);padding:22px; }
.workload-heading { display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:20px; }.workload-heading h3 { font-size:17px;margin:0 0 5px;font-weight:600; }.workload-heading span,.workload-detail-caption { color:var(--el-text-color-secondary);font-size:13px; }
.workload-cards { display:grid;grid-template-columns:1.25fr repeat(3,1fr);gap:14px; }.workload-card { font-family:inherit;text-align:left;cursor:pointer;border:1px solid var(--el-border-color-lighter);border-radius:12px;background:var(--el-fill-color-extra-light);color:var(--el-text-color-primary);padding:20px;display:flex;flex-direction:column;gap:12px; }.workload-card:hover { border-color:var(--el-color-primary); }.workload-card strong { font-size:32px;line-height:1.2; }.workload-card small { font-size:13px;font-weight:400; }.workload-card>span { font-size:13px; }.workload-card em { font-size:12px;font-style:normal;color:var(--el-text-color-secondary); }.workload-main { background:var(--el-color-primary-light-9);border-color:var(--el-color-primary-light-7); }.workload-main strong { color:var(--el-color-primary); }.workload-equation { display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-top:18px;color:var(--el-text-color-secondary);font-size:12px; }
@media(max-width:850px) { .workload-cards { grid-template-columns:repeat(2,minmax(0,1fr)); }.workload-overview { padding:16px; }.workload-card { padding:16px; } }

.dialog-day-scroll { max-height:62vh;overflow-y:auto;padding-right:4px;scrollbar-gutter:stable; }
.my-schedule { display:flex;flex-direction:column;gap:20px; }
.summary-grid { display:grid;grid-template-columns:1.3fr 1.2fr 1fr 1fr;gap:0;border:1px solid var(--el-border-color-lighter);border-radius:14px;background:var(--el-bg-color);padding:20px 8px; }
.summary-card { padding:0 20px;display:flex;flex-direction:column;gap:8px;min-width:0; }.summary-card+.summary-card { border-left:1px solid var(--el-border-color-lighter); }.summary-card>span { color:var(--el-text-color-secondary);font-size:12px; }.summary-card strong { font-size:18px;line-height:1.4;font-weight:600; }.summary-card:nth-child(n+3) strong { color:var(--el-color-primary);font-size:24px; }.summary-card small { color:var(--el-text-color-placeholder);font-size:12px; }
.month-extra { display:flex;justify-content:flex-end;gap:24px;flex-wrap:wrap;color:var(--el-text-color-secondary);font-size:13px; }.month-extra strong { margin-left:5px;color:var(--el-text-color-primary);font-weight:600; }
.week-board { display:grid;grid-template-columns:repeat(7,minmax(148px,1fr));gap:10px;overflow-x:auto;padding-bottom:8px;align-items:start; }
.month-board { display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:1px;background:var(--el-border-color-lighter);border:1px solid var(--el-border-color-lighter);border-radius:14px;overflow:hidden;box-shadow:0 3px 16px #102e4c04; }
.month-weekday { padding:15px 10px;text-align:center;color:var(--el-text-color-secondary);font-size:13px;font-weight:500;background:var(--el-fill-color-extra-light); }.month-weekday:nth-child(7n),.month-weekday:nth-child(6) { color:var(--el-text-color-placeholder); }
.month-day,.month-pad { min-height:124px;background:var(--el-bg-color); }.month-pad { background:var(--el-fill-color-extra-light); }
.month-day { display:flex;position:relative;flex-direction:column;align-items:flex-start;gap:7px;padding:14px 16px;border:0;cursor:pointer;color:var(--el-text-color-primary);text-align:left;font-family:inherit;transition:background .15s; }
.month-day:hover { background:var(--el-color-primary-light-9); }.month-day:focus-visible { outline:2px solid var(--el-color-primary);outline-offset:-3px; }.month-day.today { background:var(--el-color-primary-light-9); }
.month-number { display:flex;gap:8px;align-items:center;font-size:14px;font-weight:500;line-height:24px; }.month-day.today .month-number { color:var(--el-color-primary);font-weight:700; }.month-number small { font-size:10px;font-weight:500; }
.month-day strong { font-size:25px;font-weight:600;line-height:1.2;letter-spacing:-.5px; }.month-day strong small { font-size:11px;font-weight:400;color:var(--el-text-color-secondary);letter-spacing:0; }.month-rest { font-size:12px;color:var(--el-text-color-placeholder);line-height:30px; }.month-substitute,.month-leave { font-size:11px;line-height:18px;padding:0 7px;border-radius:4px; }.month-substitute { color:var(--el-color-success-dark-2);background:var(--el-color-success-light-9); }.month-leave { color:var(--el-color-warning-dark-2);background:var(--el-color-warning-light-9); }.month-unavailable { font-size:12px;color:var(--el-text-color-secondary); }
@media(max-width:1000px) { .summary-grid { grid-template-columns:repeat(2,minmax(0,1fr));row-gap:20px; }.summary-card:nth-child(3) { border-left:0; }.month-day { padding:10px;min-height:110px; } }
@media(max-width:600px) { .month-day { padding:7px 5px;min-height:104px;gap:4px; }.month-weekday { padding:12px 0;font-size:11px; }.month-day strong { font-size:20px; }.month-number { font-size:12px; }.month-number small { display:none; }.summary-card { padding:0 12px; }.summary-card strong { font-size:15px; } }
</style>
