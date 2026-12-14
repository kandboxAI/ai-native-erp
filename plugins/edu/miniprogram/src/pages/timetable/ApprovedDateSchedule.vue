<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { requestApi } from "@/api/client";
import { hasPermission } from "@/utils/permissions";
const props = defineProps<{ initialDay?: string }>();
const loading = ref(false),
  error = ref(""),
  loaded = ref(false);
const date = ref(/^\d{4}-\d{2}-\d{2}$/.test(props.initialDay || "") ? props.initialDay! : new Date().toLocaleDateString("sv-SE"));
const view = ref(0),
  resource = ref(0),
  org = ref("");
type Option = { value: string; label: string };
type Lesson = {
  occurrence_key: string;
  class_id: string;
  course_id: string | null;
  course_name?: string;
  is_fixed_duty?: boolean;
  room_id: string | null;
  starts_at: string;
  ends_at: string;
  kind: string;
  duties: { teacher_id: string; role: string }[];
  scheduled_teaching_periods: number;
};
const options = ref<{
  classes: Option[];
  teachers: Option[];
  rooms: Option[];
  courses: Option[];
}>({ classes: [], teachers: [], rooms: [], courses: [] });
const lessons = ref<Lesson[]>([]);
const optionsLoading = ref(false);
const optionsError = ref("");
let optionsRequest: Promise<void> | undefined;
const calendarNote = ref("");
const views = [
  { label: "按班级", object: "班级", key: "class", options: "classes" },
  { label: "按教师", object: "教师", key: "teacher", options: "teachers" },
  { label: "按教室", object: "教室", key: "room", options: "rooms" },
] as const;
const canQuery = computed(() => hasPermission("education:schedule:view"));
const canOpenResources = computed(() => hasPermission("education:lab:confirm"));
const currentView = computed(() => views[view.value]!);
const resources = computed(() => options.value[currentView.value.options]);
const selectedResource = computed(() => resources.value[resource.value]);
const dateCaption = computed(() => {
  const day = new Date(`${date.value}T12:00:00`).getDay();
  return `${date.value} ${["周日", "周一", "周二", "周三", "周四", "周五", "周六"][day] || ""}`;
});
const periodTotal = computed(() => lessons.value.reduce((sum, row) => sum + row.scheduled_teaching_periods, 0));
const statuses: Record<string, { label: string; tone: string }> = {
  regular: { label: "正常", tone: "normal" },
  moved: { label: "调课", tone: "changed" },
  moved_in: { label: "调入", tone: "changed" },
  moved_out: { label: "已调出", tone: "inactive" },
  extra: { label: "补课", tone: "changed" },
  substituted: { label: "代课", tone: "changed" },
  self_study: { label: "自习", tone: "study" },
  cancelled: { label: "停课", tone: "inactive" },
};
const defaultStatus = statuses.regular!;
const cards = computed(() => lessons.value.map((row) => ({
  row,
  course: row.course_name || name(row.course_id, options.value.courses),
  classroom: name(row.class_id, options.value.classes),
  room: name(row.room_id, options.value.rooms),
  teachers: row.duties.map((duty) => name(duty.teacher_id, options.value.teachers) +
    (duty.role === "assistant" ? "（协助）" : "")).join("、"),
  status: row.is_fixed_duty ? {label:"班主任值班",tone:"study"} : statuses[row.kind] || defaultStatus,
})));
function name(id: string | null, list: Option[]) {
  return (
    list.find((r) => r.value === id)?.label || (id ? "历史资源" : "未指定")
  );
}
function openResources(row: Lesson) {
  if (!canOpenResources.value || !row.scheduled_teaching_periods) return;
  uni.navigateTo({ url: `/pages/lesson-resource-detail/index?day=${encodeURIComponent(date.value)}&occurrence_key=${encodeURIComponent(row.occurrence_key)}` });
}
function time(v: string) {
  return v?.slice(0, 5) || "";
}
function invalidate() {
  lessons.value = [];
  calendarNote.value = "";
  loaded.value = false;
  error.value = "";
  loading.value = false;
}
let sequence = 0;
function loadOptions() {
  if (org.value) return Promise.resolve();
  if (optionsRequest) return optionsRequest;
  optionsLoading.value = true;
  optionsRequest = (async () => {
    try {
      const context = await requestApi<{ org_id: string }>({ path: "/api/education/schedule-lifecycle/context" });
      options.value = await requestApi({
        path: "/api/education/schedule-lifecycle/options",
        data: { org_id: context.org_id },
      });
      org.value = context.org_id;
    } finally {
      optionsLoading.value = false;
      optionsRequest = undefined;
    }
  })();
  return optionsRequest;
}

async function refreshOptions() {
  if (!canQuery.value) return;
  optionsError.value = "";
  try { await loadOptions(); }
  catch (e) { optionsError.value = e instanceof Error ? e.message : "查询选项读取失败"; }
}

onMounted(refreshOptions);

async function load() {
  const token = ++sequence;
  invalidate();
  loading.value = true;
  try {
    await loadOptions();
    if (token !== sequence) return;
    const resourceId = selectedResource.value?.value;
    if (!resourceId) throw new Error("当前没有可查询的资源");
    const result = await requestApi<{
      days: Array<{
        calendar_note?: string;
        lessons?: Array<{
          id: string;
          occurrence_key?: string;
          class_id: string;
          course_id: string | null;
          course_name?: string;
          is_fixed_duty?: boolean;
          room_id: string | null;
          start_time: string;
          end_time: string;
          occurrence_code: string;
          consecutive_periods: number;
          lead_teacher_id?: string;
          assistant_teacher_id?: string;
        }>;
      }>;
    }>({
      path: "/api/education/timetable/published/calendar",
      data: {
        org_id: org.value,
        date_from: date.value,
        date_to: date.value,
        view: currentView.value.key,
        resource_id: resourceId,
      },
    });
    if (token === sequence) {
      calendarNote.value = result.days[0]?.calendar_note || "";
      lessons.value = (result.days[0]?.lessons || []).map((row, index) => ({
        occurrence_key: row.occurrence_key || `${row.id}-${index}`,
        class_id: row.class_id,
        course_id: row.course_id,
        course_name: row.course_name,
        is_fixed_duty: row.is_fixed_duty,
        room_id: row.room_id,
        starts_at: row.start_time,
        ends_at: row.end_time,
        kind: row.occurrence_code,
        scheduled_teaching_periods: [
          "cancelled",
          "moved_out",
          "self_study",
        ].includes(row.occurrence_code)
          ? 0
          : row.consecutive_periods,
        duties: [
          row.lead_teacher_id
            ? { teacher_id: row.lead_teacher_id, role: "lead" }
            : null,
          row.assistant_teacher_id
            ? { teacher_id: row.assistant_teacher_id, role: "assistant" }
            : null,
        ].filter((row): row is { teacher_id: string; role: string } => !!row),
      }));
      loaded.value = true;
    }
  } catch (e) {
    if (token === sequence) error.value = (e as Error).message || "查询失败";
  } finally {
    if (token === sequence) loading.value = false;
  }
}
function setDate(value: string) {
  if (!value || value === date.value) return;
  date.value = value;
  sequence++;
  invalidate();
}
function setView(index: number) {
  if (index === view.value) return;
  view.value = index;
  resource.value = 0;
  sequence++;
  invalidate();
}
function setResource(index: number) {
  if (index === resource.value) return;
  resource.value = index;
  sequence++;
  invalidate();
}
function messages() {
  uni.switchTab({ url: "/pages/messages/index" });
}
</script>
<template>
  <view v-if="canQuery" class="schedule">
    <view class="hero">
      <view class="hero-top">
        <text class="hero-kicker">教务 · 日程</text>
        <button class="notice-button" size="mini" @tap="messages">通知与确认 <text>›</text></button>
      </view>
      <text class="hero-title">课表查询</text>
      <text class="hero-copy">按日期查看当天课次与已生效的调代课安排</text>
    </view>

    <view class="filters">
      <text class="filter-title">查询条件</text>
      <view class="tabs">
        <view
          v-for="(item, index) in views"
          :key="item.key"
          class="tab"
          :class="{ 'tab-active': view === index }"
          @tap="setView(index)"
        >{{ item.label }}</view>
      </view>
      <view class="fields">
        <picker mode="date" :value="date" @change="setDate($event.detail.value)">
          <text class="field-label">上课日期</text>
          <view class="field">
            <text class="field-value">{{ dateCaption }}</text>
            <text class="field-arrow">⌄</text>
          </view>
        </picker>
        <picker
          :range="resources"
          range-key="label"
          :value="resource"
          :disabled="optionsLoading || !resources.length"
          @change="setResource(Number($event.detail.value))"
        >
          <text class="field-label">{{ currentView.object }}</text>
          <view class="field">
            <text class="field-value" :class="{ 'field-placeholder': !selectedResource }">
              {{ optionsLoading ? "加载中…" : selectedResource?.label || `暂无可选${currentView.object}` }}
            </text>
            <text class="field-arrow">⌄</text>
          </view>
        </picker>
      </view>
      <view v-if="optionsError" class="filter-error">
        <text>{{ optionsError }}</text>
        <button size="mini" @tap="refreshOptions">重试</button>
      </view>
      <button class="query-button" type="primary" :loading="loading" :disabled="loading || optionsLoading || !selectedResource" @tap="load">
        {{ loading ? "正在查询" : "查询课表" }}
      </button>
    </view>

    <view v-if="loading" class="state">
      <text class="state-title">正在读取当天课表</text>
      <text class="state-copy">正在获取课程及已生效的调整</text>
    </view>
    <view v-else-if="error" class="state">
      <text class="state-title">课表查询失败</text>
      <text class="state-copy">{{ error }}</text>
      <button class="retry-button" size="mini" @tap="load">重新查询</button>
    </view>
    <template v-else-if="loaded">
      <view class="result-heading">
        <view class="result-context">
          <text class="result-title">{{ selectedResource?.label }}</text>
          <text class="result-date">{{ dateCaption }}</text>
        </view>
        <view class="summary"><text class="summary-value">{{ periodTotal }}</text><text> 节教学</text></view>
      </view>
      <view v-if="calendarNote" class="calendar-note">
        <text class="note-label">校历</text><text>{{ calendarNote }}</text>
      </view>
      <view v-if="!cards.length" class="state">
        <text class="state-title">当天没有课程安排</text>
        <text class="state-copy">可以切换日期或查询对象</text>
      </view>
      <view v-else class="agenda">
        <view v-for="{ row, course, classroom, room, teachers, status } in cards" :key="row.occurrence_key" class="agenda-row">
          <view class="time-column">
            <text class="start-time">{{ time(row.starts_at) || "—" }}</text>
            <text v-if="row.ends_at" class="end-time">{{ time(row.ends_at) }}</text>
          </view>
          <view class="track"><view class="track-dot" :class="'dot-' + status.tone" /></view>
          <view class="lesson-card">
            <view class="lesson-heading">
              <text class="lesson-title">{{ course }}</text>
              <text class="status" :class="'status-' + status.tone">{{ status.label }}</text>
            </view>
            <view class="lesson-details">
              <view class="detail-line"><text class="detail-label">班级</text><text>{{ classroom }}</text></view>
              <view class="detail-line"><text class="detail-label">教室</text><text>{{ room }}</text></view>
              <view class="detail-line"><text class="detail-label">教师</text><text>{{ teachers || "未安排" }}</text></view>
            </view>
            <view v-if="row.scheduled_teaching_periods" class="lesson-footer">
              <text class="period-label">{{ row.scheduled_teaching_periods }} 节教学</text>
              <button v-if="canOpenResources" size="mini" class="resource-button" @tap="openResources(row)">查看课程资源 ›</button>
            </view>
          </view>
        </view>
      </view>
    </template>
    <view v-else-if="!optionsLoading && !optionsError" class="state">
      <text class="state-title">{{ selectedResource ? "准备好查询" : "暂无可查询对象" }}</text>
      <text class="state-copy">{{ selectedResource ? "选好日期和对象后，点击「查询课表」" : "请切换查询方式，查看其他可用对象" }}</text>
    </view>
  </view>
</template>

<style scoped>
.schedule { color: #1d2d42; }
.hero { position: relative; padding: 25rpx 28rpx 68rpx; overflow: hidden; border-radius: 28rpx; color: #fff; background: linear-gradient(125deg, #164174, #165caa 68%, #237acb); }
.hero-top, .lesson-heading, .lesson-footer, .filter-error { display: flex; align-items: center; justify-content: space-between; gap: 12rpx; }
.hero-kicker { font-size: 23rpx; letter-spacing: 2rpx; color: #d7eaff; }
.notice-button { margin: 0; padding: 0 18rpx; background: #ffffff20; color: #fff; border-radius: 26rpx; font-size: 23rpx; }
.notice-button::after, .resource-button::after { border: none; }
.hero-title { display: block; margin: 14rpx 0 8rpx; font-size: 46rpx; font-weight: 700; }
.hero-copy { display: block; color: #e1efff; font-size: 24rpx; line-height: 1.6; }
.filters { position: relative; margin: -40rpx 14rpx 0; padding: 24rpx; border-radius: 22rpx; background: #fff; box-shadow: 0 8rpx 26rpx #16417412; }
.filter-title { display: block; margin-bottom: 16rpx; font-size: 28rpx; font-weight: 650; }
.tabs { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6rpx; padding: 6rpx; border-radius: 14rpx; background: #edf3f9; }
.tab { padding: 15rpx 4rpx; text-align: center; border-radius: 10rpx; color: #51677f; font-size: 25rpx; }
.tab-active { color: #145db4; background: #fff; box-shadow: 0 2rpx 8rpx #16417414; font-weight: 650; }
.fields { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 14rpx; margin: 20rpx 0; }
.field-label { display: block; margin-bottom: 8rpx; color: #52677e; font-size: 23rpx; }
.field { display: flex; align-items: center; justify-content: space-between; gap: 6rpx; min-height: 72rpx; padding: 0 12rpx; border: 1rpx solid #e0e8f2; border-radius: 12rpx; background: #f8fafd; }
.field-value { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 24rpx; }
.field-placeholder, .field-arrow { color: #60748b; }
.field-arrow { flex-shrink: 0; font-size: 22rpx; }
.filter-error { margin: 0 0 12rpx; font-size: 24rpx; color: #9b312e; }
.filter-error button { margin: 0; flex-shrink: 0; }
.query-button { margin: 0; border-radius: 12rpx; background: #1766bf; color: #fff; font-size: 28rpx; }
.query-button[disabled] { background: #e7eef6; color: #62768b; }
.result-heading { display: flex; align-items: center; justify-content: space-between; gap: 12rpx; margin: 30rpx 6rpx 16rpx; }
.result-context { min-width: 0; }
.result-title { display: block; overflow-wrap: anywhere; font-size: 32rpx; font-weight: 700; }
.result-date { display: block; margin-top: 6rpx; color: #566b82; font-size: 23rpx; }
.summary { flex-shrink: 0; padding: 10rpx 14rpx; border-radius: 14rpx; background: #e5f0fd; color: #165aa6; font-size: 23rpx; }
.summary-value { font-size: 29rpx; font-weight: 700; }
.calendar-note { display: flex; align-items: flex-start; gap: 12rpx; margin-bottom: 16rpx; padding: 15rpx 20rpx; border-radius: 14rpx; color: #275987; background: #eaf3fc; font-size: 24rpx; line-height: 1.55; }
.note-label { flex-shrink: 0; font-weight: 650; }
.agenda-row { display: grid; grid-template-columns: 81rpx 22rpx minmax(0, 1fr); column-gap: 8rpx; }
.time-column { padding: 22rpx 0 0; text-align: center; }
.start-time, .end-time { display: block; font-variant-numeric: tabular-nums; }
.start-time { font-size: 25rpx; font-weight: 700; }
.end-time { margin-top: 6rpx; color: #65788e; font-size: 21rpx; }
.track { position: relative; }
.track::before { position: absolute; top: 0; bottom: 0; left: 10rpx; width: 2rpx; background: #d6e4f4; content: ""; }
.agenda-row:first-child .track::before { top: 35rpx; }
.agenda-row:last-child .track::before { bottom: auto; height: 35rpx; }
.agenda-row:only-child .track::before { display: none; }
.track-dot { position: relative; width: 14rpx; height: 14rpx; margin: 27rpx auto 0; border: 3rpx solid #f4f7fb; border-radius: 50%; background: #2679ca; }
.dot-changed { background: #b66a19; }
.dot-inactive { background: #78859a; }
.dot-study { background: #7862bd; }
.lesson-card { min-width: 0; margin-bottom: 14rpx; padding: 20rpx; border: 1rpx solid #e6edf6; border-radius: 18rpx; background: #fff; }
.lesson-heading { align-items: flex-start; }
.lesson-title { min-width: 0; font-size: 30rpx; font-weight: 650; line-height: 1.35; overflow-wrap: anywhere; }
.status { flex-shrink: 0; padding: 5rpx 11rpx; border-radius: 10rpx; font-size: 21rpx; line-height: 1.3; }
.status-normal { color: #196842; background: #e7f6ed; }
.status-changed { color: #895016; background: #fff0d9; }
.status-inactive { color: #57657a; background: #edf0f4; }
.status-study { color: #6346a2; background: #f0ebfd; }
.lesson-details { display: grid; gap: 8rpx; margin-top: 14rpx; }
.detail-line { display: grid; grid-template-columns: 60rpx minmax(0, 1fr); gap: 8rpx; color: #344c65; font-size: 24rpx; line-height: 1.5; overflow-wrap: anywhere; }
.detail-label { color: #61768d; }
.lesson-footer { margin-top: 14rpx; padding-top: 12rpx; border-top: 1rpx solid #edf1f6; }
.period-label { font-size: 22rpx; color: #566b82; }
.resource-button, .retry-button { margin: 0; padding: 0 14rpx; border-radius: 10rpx; font-size: 22rpx; color: #165aa6; background: #eaf3fc; }
.state { margin: 24rpx 14rpx 0; padding: 32rpx 20rpx; border: 1rpx solid #e6edf6; border-radius: 18rpx; background: #fff; text-align: center; }
.state-title, .state-copy { display: block; }
.state-title { color: #29415b; font-size: 28rpx; font-weight: 650; }
.state-copy { margin-top: 8rpx; color: #60758c; font-size: 24rpx; line-height: 1.5; }
.retry-button { margin-top: 14rpx; }
</style>
