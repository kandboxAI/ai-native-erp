<script setup lang="ts">
import ApprovedDateSchedule from "./ApprovedDateSchedule.vue";
import { hasPermission } from "@/utils/permissions";
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { getDailyTimetableForMobile } from "@plugins/edu/miniprogram/src/api/eduMobile";
import {
  appStore,
  bootstrapStore,
  refreshEducationContext,
} from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import type {
  PublishedTimetable,
  TimetableEntry,
  TimetableView,
} from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";

bootstrapStore();

const weekdays = [
  { value: 1, short: "一", label: "星期一" },
  { value: 2, short: "二", label: "星期二" },
  { value: 3, short: "三", label: "星期三" },
  { value: 4, short: "四", label: "星期四" },
  { value: 5, short: "五", label: "星期五" },
  { value: 6, short: "六", label: "星期六" },
  { value: 7, short: "日", label: "星期日" },
];
const loading = ref(false);
const timetable = ref<PublishedTimetable>();
const selectedDate = ref(formatDate(new Date()));
const todayDate = ref(formatDate(new Date()));
const selectedDay = computed(
  () => new Date(`${selectedDate.value}T12:00:00`).getDay() || 7,
);
let loadSequence = 0;
const teacherView = ref<TimetableView>("teacher");
const loadError = ref("");

const role = computed(() => appStore.state.currentRole);
const profile = appStore.currentProfile;
const canView = computed(() =>
  ["student", "parent", "teacher"].includes(role.value),
);
const contextReady = ref(false);
const personalMode = ref(false);
const canQuerySchool = computed(() => hasPermission("education:schedule:view") &&
  (role.value === "staff" || hasPermission("education:schedule-change:approve") || hasPermission("education:schedule:publish")));
const showSchoolQuery = computed(() => !canView.value || (canQuerySchool.value && !personalMode.value));

function chooseTimetableMode(personal: boolean) {
  personalMode.value = personal;
  void loadTimetable();
}
const effectiveView = computed<TimetableView>(() =>
  role.value === "teacher" ? teacherView.value : "class",
);
const selectedDayLabel = computed(
  () => weekdays.find((item) => item.value === selectedDay.value)?.label || "",
);
const selectedDateText = computed(() => {
  const [year, month, day] = selectedDate.value.split("-");
  return `${year}年${Number(month)}月${Number(day)}日`;
});
const weekDates = computed(() =>
  weekdays.map((day) => {
    const date = new Date(`${selectedDate.value}T12:00:00`);
    date.setDate(date.getDate() + day.value - selectedDay.value);
    return { ...day, date: formatDate(date), dayNo: date.getDate() };
  }),
);
const weekRange = computed(
  () =>
    `${weekDates.value[0]!.date.slice(5).replace("-", "/")} — ${weekDates.value[6]!.date.slice(5).replace("-", "/")}`,
);
const dayEntries = computed(() => timetable.value?.entries || []);
const lessonCount = computed(
  () =>
    new Set(
      dayEntries.value
        .filter((item) => item.isTeaching !== false)
        .flatMap((item) => item.occupiedSlotIds),
    ).size,
);

function formatDate(day: Date) {
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
}
function selectDate(event: { detail: { value: string } }) {
  changeDate(event.detail.value);
}
function changeDate(value: string) {
  if (value === selectedDate.value) return;
  selectedDate.value = value;
  void loadTimetable();
}
function shiftDate(offset: number) {
  const target = new Date(`${selectedDate.value}T12:00:00`);
  target.setDate(target.getDate() + offset);
  changeDate(formatDate(target));
}
function goToday() {
  todayDate.value = formatDate(new Date());
  changeDate(todayDate.value);
}
function selectWeekday(day: number) {
  const target = new Date(`${selectedDate.value}T12:00:00`);
  target.setDate(target.getDate() + day - selectedDay.value);
  changeDate(formatDate(target));
}

function queryCode() {
  if (effectiveView.value === "teacher") return profile.value.teacherCode || "";
  return (
    (role.value === "teacher"
      ? profile.value.headTeacherClassCode
      : profile.value.classCode) || ""
  );
}

function slotEntries(slotId: string) {
  return dayEntries.value.filter((item) =>
    item.occupiedSlotIds.includes(slotId),
  );
}

function entryPeriodText(entry: TimetableEntry) {
  if (entry.consecutivePeriods <= 1) return "单节课程";
  return `${entry.consecutivePeriods}节连排`;
}

function showDetail(entry: TimetableEntry) {
  const teachers = entry.assistantInstructorName
    ? `${entry.leadInstructorName}（主讲）\n${entry.assistantInstructorName}（协助）`
    : entry.leadInstructorName;
  uni.showModal({
    title: entry.courseName,
    content: `${entry.className}\n${entry.changeLabel || ""}\n${teachers}\n${entry.roomName}\n${
      entry.deliveryMode === "online_joint"
        ? "线上联班"
        : entry.deliveryMode === "online"
          ? "线上授课"
          : "线下授课"
    } · ${entryPeriodText(entry)}${entry.remark ? `\n${entry.remark}` : ""}`,
    showCancel: false,
    confirmText: "知道了",
    confirmColor: "#1769e0",
  });
}

function openResources(entry?: TimetableEntry) {
  if (!hasPermission("education:lab:confirm")) return;
  const query = `day=${encodeURIComponent(selectedDate.value)}`;
  if (!entry) {
    uni.navigateTo({ url: `/pages/lesson-resources/index?${query}` });
    return;
  }
  if (entry.isTeaching === false) return;
  const identity = entry.occurrenceKey
    ? `occurrence_key=${encodeURIComponent(entry.occurrenceKey)}`
    : `entry_id=${encodeURIComponent(entry.id)}&class_id=${encodeURIComponent(entry.classId)}`;
  uni.navigateTo({
    url: `/pages/lesson-resource-detail/index?${query}&${identity}`,
  });
}

async function loadTimetable() {
  const sequence = ++loadSequence;
  loading.value = true;
  timetable.value = undefined;
  loadError.value = "";
  try {
    await refreshEducationContext();
    if (sequence !== loadSequence) return;
    contextReady.value = true;
    uni.setNavigationBarTitle({ title: showSchoolQuery.value ? "课表查询" : "我的课表" });
    if (showSchoolQuery.value) return;
    const resourceCode = queryCode();
    if (!resourceCode) throw new Error("当前账号未绑定班级或教师编号");
    const published = await getDailyTimetableForMobile({
      view: effectiveView.value,
      resourceCode,
      date: selectedDate.value,
    });
    if (sequence === loadSequence) timetable.value = published;
  } catch (error) {
    if (sequence !== loadSequence) return;
    loadError.value = error instanceof Error ? error.message : "课表加载失败";
    uni.showToast({ title: loadError.value, icon: "none" });
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}

async function switchTeacherView(view: TimetableView) {
  if (view === teacherView.value) return;
  teacherView.value = view;
  await loadTimetable();
}

onLoad((options) => {
  if (/^\d{4}-\d{2}-\d{2}$/.test(String(options?.day || "")))
    selectedDate.value = String(options!.day);
  if (options?.view === "class" && role.value === "teacher") {
    teacherView.value = "class";
  }
});

onShow(() => {
  todayDate.value = formatDate(new Date());
  bootstrapStore();
  if (!appStore.state.loggedIn) {
    uni.reLaunch({ url: "/pages/login/index" });
    return;
  }
  void loadTimetable();
});
</script>

<template>
  <view class="page-shell timetable-page">
    <view v-if="contextReady && canQuerySchool && canView" class="view-switch query-mode">
      <view class="view-option" :class="{ active: showSchoolQuery }" @tap="chooseTimetableMode(false)">课表查询</view>
      <view class="view-option" :class="{ active: !showSchoolQuery }" @tap="chooseTimetableMode(true)">我的课表</view>
    </view>
    <ApprovedDateSchedule v-if="contextReady && showSchoolQuery && canQuerySchool" :initial-day="selectedDate" />
    <view v-else-if="!contextReady || showSchoolQuery" class="query-state">
      {{ loadError || (contextReady ? "当前账号无权查询课表" : "正在读取课表…") }}
    </view>
    <view v-else class="hero">
      <view class="hero-top">
        <view>
          <text class="title">我的课表</text>
        </view>
        <view v-if="timetable?.available" class="status-pill">
          <view class="status-dot" />已发布
        </view>
      </view>
      <text class="resource-name">
        {{ timetable?.resource?.label || profile.className || profile.name }}
      </text>
      <text class="term-name">
        {{ timetable?.plan?.termName || "当前学期" }}
        <template v-if="timetable?.plan">
          · V{{ timetable.plan.versionNo }}
        </template>
      </text>
    </view>

    <view
      v-if="hasPermission('education:lab:confirm')"
      class="resource-entry"
      @tap="openResources()"
    >
      <view
        ><text class="resource-entry-title">课程资源保障</text
        ><text class="resource-entry-hint">课前确认 · 报障 · 待验收</text></view
      ><text class="resource-entry-arrow">›</text>
    </view>

    <view v-if="contextReady && !showSchoolQuery" class="content">
      <view class="calendar-panel card">
        <view v-if="role === 'teacher'" class="view-switch">
          <view
            class="view-option"
            :class="{ active: effectiveView === 'teacher' }"
            @tap="switchTeacherView('teacher')"
            >我的授课</view
          >
          <view
            class="view-option"
            :class="{ active: effectiveView === 'class' }"
            @tap="switchTeacherView('class')"
            >所带班级</view
          >
        </view>

        <view class="date-navigation">
          <button
            class="date-step previous-day"
            aria-label="上一天"
            @tap="shiftDate(-1)"
          >
            ‹
          </button>
          <picker
            class="date-picker"
            mode="date"
            :value="selectedDate"
            @change="selectDate"
          >
            <view class="date-picker-trigger"
              ><text class="date-value">{{ selectedDateText }}</text
              ><view class="date-caption"
                ><text>{{ selectedDayLabel }}</text
                ><view class="date-select-action"
                  ><text>选择日期</text
                  ><view class="date-chevron" aria-hidden="true" /></view></view
            ></view>
          </picker>
          <button
            class="date-step next-day"
            aria-label="下一天"
            @tap="shiftDate(1)"
          >
            ›
          </button>
        </view>
        <view class="calendar-tools"
          ><text>{{ weekRange }}</text
          ><button
            class="today-button"
            :class="{ 'is-current': selectedDate === todayDate }"
            @tap="goToday"
          >
            {{ selectedDate === todayDate ? "今天" : "回到今天" }}
          </button></view
        >
        <view class="week-switch">
          <view
            v-for="day in weekDates"
            :key="day.date"
            class="day-item"
            :class="{
              active: selectedDate === day.date,
              'is-today': todayDate === day.date,
            }"
            @tap="selectWeekday(day.value)"
          >
            <text class="day-weekday">周{{ day.short }}</text>
            <text class="day-number">{{ day.dayNo }}</text>
            <view class="day-dot" />
          </view>
        </view>
      </view>
      <view
        v-if="!loading && timetable?.calendarNote"
        class="adjustment-panel card"
      >
        {{ timetable.calendarNote }}
      </view>

      <view class="day-summary">
        <view>
          <text class="summary-title">{{ selectedDayLabel }}</text>
          <text class="summary-subtitle">
            {{ lessonCount ? `${lessonCount} 节课程` : "暂无普通课程" }}
          </text>
        </view>
        <text class="readonly-label">只读课表</text>
      </view>

      <view v-if="loading" class="state-card card">正在读取课表…</view>
      <view v-else-if="loadError" class="state-card card">
        <text class="state-icon">!</text>
        <text class="state-title">课表暂时不可用</text>
        <text class="state-desc">{{ loadError }}</text>
        <button class="retry-button" @tap="loadTimetable">重新加载</button>
      </view>
      <view v-else-if="!timetable?.available" class="state-card card">
        <text class="state-icon">课</text>
        <text class="state-title">所选日期暂无已发布课表</text>
        <text class="state-desc">教务科发布后会自动显示在这里</text>
      </view>
      <view v-else class="timeline">
        <view
          v-for="slot in timetable.timeSlots"
          :key="slot.id"
          class="timeline-row"
        >
          <view class="time-column">
            <text class="slot-time">{{ slot.startTime }}–{{ slot.endTime }}</text>
            <text class="slot-name">{{
              slot.name.replace("（固定活动）", "")
            }}</text>
          </view>
          <view class="timeline-line">
            <view class="line-dot" :class="{ activity: slot.fixedActivity }" />
          </view>
          <view v-if="slotEntries(slot.id).length" class="lesson-list">
            <view
              v-for="(entry, entryIndex) in slotEntries(slot.id)"
              :key="`${entry.id}-${entryIndex}`"
              class="lesson-card pressable"
              @tap="showDetail(entry)"
            >
              <view class="lesson-head">
                <text class="course-name">{{ entry.courseName }}</text>
                <view class="course-tags">
                  <text
                    v-if="entry.consecutivePeriods > 1"
                    class="course-tag period-tag"
                    >{{ entry.consecutivePeriods }}节连排</text
                  >
                  <text
                    v-if="entry.deliveryMode !== 'offline'"
                    class="course-tag"
                    >{{
                      entry.deliveryMode === "online_joint" ? "联班" : "线上"
                    }}</text
                  >
                </view>
              </view>
              <text class="lesson-meta">
                {{ entry.roomName }} ·
                {{ entry.leadInstructorName }}
              </text>
              <text v-if="entry.changeLabel" class="lesson-class">
                {{ entry.changeLabel }}
              </text>
              <text v-if="effectiveView === 'teacher'" class="lesson-class">
                {{ entry.className }}
              </text>
              <text
                v-if="
                  hasPermission('education:lab:confirm') &&
                  entry.isTeaching !== false
                "
                class="resource-action"
                @tap.stop="openResources(entry)"
                >查看课程资源 →</text
              >
            </view>
          </view>
          <view v-else class="lesson-card empty-lesson">
            <text>本节无课</text>
          </view>
        </view>
      </view>

      <view class="footer-note">
        显示所选日期生效课表，包含已批准的调代课和校历调整
      </view>
    </view>

    <view v-else class="content">
      <view class="state-card card">
        <text class="state-icon">限</text>
        <text class="state-title">当前身份没有个人课表</text>
        <text class="state-desc">请切换为学生、家长或教师身份</text>
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.query-mode { margin: 20rpx 24rpx; }
.query-state { padding: 46rpx 24rpx; color: #526a83; text-align: center; }
.resource-entry {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin: 16rpx 0 18rpx;
  padding: 16rpx 20rpx;
  border: 1rpx solid #dce9fa;
  border-radius: 18rpx;
  color: #1769d2;
  background: #edf4ff;
}
.resource-entry-title,
.resource-entry-hint {
  display: block;
}
.resource-entry > view {
  display: flex;
  flex: 1;
  align-items: center;
  flex-wrap: wrap;
  gap: 6rpx 16rpx;
  min-width: 0;
}
.resource-entry-title {
  font-size: 24rpx;
  font-weight: 600;
}
.resource-entry-hint {
  color: #7089aa;
  font-size: 20rpx;
}
.resource-entry-arrow {
  font-size: 40rpx;
  line-height: 1;
}
.resource-action {
  display: block;
  margin-top: 12rpx;
  padding-top: 10rpx;
  border-top: 1rpx solid #edf2f8;
  color: #1769d2;
  font-size: 23rpx;
}
.page-shell.timetable-page {
  box-sizing: border-box;
  min-height: 100vh;
  padding: 24rpx 24rpx calc(36rpx + env(safe-area-inset-bottom));
  color: #18324a;
  background: #f3f6fa;
}

.hero {
  padding: 24rpx 28rpx;
  border-radius: 24rpx;
  color: #fff;
  background: linear-gradient(145deg, #1262c8 0%, #2389df 65%, #56b7e9 100%);
}

.hero-top,
.lesson-head,
.day-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
}

.eyebrow,
.title,
.resource-name,
.term-name {
  display: block;
}

.eyebrow {
  opacity: 0.76;
  font-size: 19rpx;
  letter-spacing: 2rpx;
}

.title {
  font-size: 34rpx;
  font-weight: 700;
}

.status-pill {
  display: flex;
  gap: 10rpx;
  align-items: center;
  padding: 10rpx 18rpx;
  border: 1rpx solid rgb(255 255 255 / 28%);
  border-radius: 28rpx;
  font-size: 22rpx;
  background: rgb(255 255 255 / 14%);
  flex-shrink: 0;
}

.status-dot {
  width: 12rpx;
  height: 12rpx;
  border-radius: 50%;
  background: #83f2bd;
}

.resource-name {
  margin-top: 12rpx;
  font-size: 28rpx;
  font-weight: 600;
}

.term-name {
  margin-top: 6rpx;
  opacity: 0.8;
  font-size: 23rpx;
}

.demo-tip {
  margin-top: 18rpx;
  padding: 12rpx 16rpx;
  border-radius: 10rpx;
  font-size: 21rpx;
  background: rgb(0 0 0 / 12%);
}

.content {
  min-width: 0;
  padding: 0;
  margin-top: 22rpx;
}

.card {
  border: 1rpx solid #e6ecf3;
  border-radius: 22rpx;
  background: #fff;
  box-shadow: 0 10rpx 30rpx rgb(31 70 108 / 6%);
}

.view-switch {
  display: flex;
  margin-bottom: 18rpx;
  padding: 6rpx;
  border-radius: 16rpx;
  background: #f2f5fa;
}

.view-option {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  min-height: 44px;
  padding: 16rpx 10rpx;
  border-radius: 16rpx;
  color: #6e7f91;
  text-align: center;
  font-size: 25rpx;
}

.view-option.active {
  color: #1769d2;
  font-weight: 600;
  background: #fff;
  box-shadow: 0 3rpx 10rpx rgb(31 70 108 / 7%);
}
.calendar-panel {
  padding: 18rpx;
}
.date-navigation {
  display: flex;
  align-items: center;
  gap: 12rpx;
}
.date-step {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  min-width: 44px;
  min-height: 44px;
  margin: 0;
  padding: 0;
  border-radius: 16rpx;
  color: #36618e;
  background: #f2f6fc;
  font-size: 44rpx;
  line-height: 1;
}
.date-step::after,
.today-button::after {
  border: 0;
}
.date-step:active {
  background: #e2edfb;
}
.date-picker {
  flex: 1;
  min-width: 0;
}
.date-picker-trigger {
  display: flex;
  min-height: 88px;
  box-sizing: border-box;
  flex-direction: column;
  justify-content: center;
  padding: 6rpx 0;
  text-align: center;
}
.date-value {
  display: block;
  font-size: 34rpx;
  font-weight: 650;
  line-height: 1.5;
}
.date-caption {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: center;
  gap: 4px 8px;
  margin-top: 6rpx;
  color: #8795a7;
  font-size: 24rpx;
  line-height: 1.5;
}
.date-select-action {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  box-sizing: border-box;
  min-width: 88px;
  min-height: 44px;
  padding: 0 8px;
  border-radius: 12rpx;
  color: #627fa0;
  font-size: 24rpx;
  line-height: 20px;
}
.date-select-action:active {
  background: #f2f6fc;
}
.date-chevron {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 12px;
  height: 20px;
}
.date-chevron::after {
  width: 6px;
  height: 6px;
  margin-top: -4px;
  border-right: 1.5px solid currentColor;
  border-bottom: 1.5px solid currentColor;
  transform: rotate(45deg);
  content: "";
}
.calendar-tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
  margin: 12rpx 4rpx;
  color: #8a98aa;
  font-size: 22rpx;
}
.today-button {
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  min-height: 44px;
  min-width: 64px;
  margin: 0;
  padding: 0 8px;
  border-radius: 12rpx;
  color: #627fa0;
  background: transparent;
  font-size: 24rpx;
  line-height: 1.5;
}
.today-button.is-current {
  color: #8795a7;
}
.today-button:active {
  background: #f2f6fc;
}

.adjustment-panel {
  margin-top: 20rpx;
  padding: 23rpx;
  border-color: #f0dca8;
  background: #fffaf0;
}

.adjustment-heading,
.adjustment-row {
  display: flex;
  align-items: center;
}

.adjustment-heading {
  justify-content: space-between;
  padding-bottom: 17rpx;
}

.adjustment-heading text,
.adjustment-heading small,
.adjustment-main text,
.adjustment-main small,
.adjustment-date strong,
.adjustment-date small {
  display: block;
}

.adjustment-heading text {
  font-size: 25rpx;
  font-weight: 700;
}

.adjustment-heading small {
  margin-top: 4rpx;
  color: #98794a;
  font-size: 18rpx;
}

.adjustment-count {
  display: flex !important;
  width: 42rpx;
  height: 42rpx;
  align-items: center;
  justify-content: center;
  color: #9a6817;
  border-radius: 13rpx;
  background: #ffebbb;
}

.adjustment-row {
  gap: 16rpx;
  padding: 17rpx 0;
  border-top: 1rpx solid #f0e2bf;
}

.adjustment-date {
  width: 78rpx;
  color: #805b1c;
  text-align: center;
}

.adjustment-date strong {
  font-size: 23rpx;
}

.adjustment-date small,
.adjustment-main small {
  margin-top: 4rpx;
  color: #98794a;
  font-size: 18rpx;
}

.adjustment-main {
  flex: 1;
}

.adjustment-main text {
  font-size: 23rpx;
  font-weight: 650;
}

.approved-chip {
  padding: 6rpx 11rpx;
  color: #19825c;
  border-radius: 13rpx;
  background: #e4f6ed;
  font-size: 17rpx;
}

.week-switch {
  display: flex;
  gap: 6rpx;
  padding: 0;
}

.day-item {
  display: flex;
  flex: 1;
  min-width: 0;
  min-height: 52px;
  box-sizing: border-box;
  align-items: center;
  color: #8290a0;
  font-size: 22rpx;
  flex-direction: column;
  gap: 7rpx;
  padding: 10rpx 0 8rpx;
  border-radius: 16rpx;
}
.day-number {
  font-size: 29rpx;
  font-weight: 600;
  line-height: 1.3;
}
.day-item.is-today {
  color: #1769d2;
  background: #f2f7ff;
}
.day-item.is-today .day-dot {
  background: #1769d2;
}
.day-item:active {
  background: #edf4ff;
}
.day-weekday {
  line-height: 1.5;
  white-space: nowrap;
}
.day-item.active {
  color: #fff;
  background: #1769d2;
  font-weight: 700;
}

.day-dot {
  width: 6rpx;
  height: 6rpx;
  border-radius: 50%;
  background: transparent;
}

.day-item.active .day-dot {
  background: #fff;
}

.day-summary {
  padding: 28rpx 4rpx 18rpx;
}

.summary-title,
.summary-subtitle {
  display: block;
}

.summary-title {
  font-size: 32rpx;
  font-weight: 700;
}

.summary-subtitle {
  margin-top: 7rpx;
  color: #8290a0;
  font-size: 23rpx;
}

.readonly-label {
  padding: 8rpx 15rpx;
  border-radius: 18rpx;
  color: #17805b;
  font-size: 21rpx;
  background: #e9f8f2;
}

.timeline-row {
  display: grid;
  min-height: 118rpx;
  grid-template-columns: 146rpx 28rpx minmax(0, 1fr);
}

.time-column {
  min-width: 0;
  padding-top: 18rpx;
  text-align: right;
}

.slot-name,
.slot-time {
  display: block;
}

.slot-name {
  margin-top: 8rpx;
  color: #94a0ae;
  font-size: 20rpx;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.slot-time {
  color: #25354a;
  font-size: 24rpx;
  font-weight: 600;
  white-space: nowrap;
}

.timeline-line {
  position: relative;
}

.timeline-line::after {
  position: absolute;
  top: 38rpx;
  bottom: -20rpx;
  left: 13rpx;
  width: 2rpx;
  background: #dfe7f0;
  content: "";
}

.timeline-row:last-child .timeline-line::after {
  display: none;
}

.line-dot {
  position: relative;
  z-index: 1;
  width: 16rpx;
  height: 16rpx;
  margin: 30rpx auto 0;
  border: 6rpx solid #dcecff;
  border-radius: 50%;
  background: #2679d9;
}

.line-dot.activity {
  border-color: #fff0cb;
  background: #d69623;
}

.lesson-card {
  align-self: start;
  min-width: 0;
  margin: 8rpx 0 18rpx 6rpx;
  padding: 20rpx;
  border: 1rpx solid #dce9f7;
  border-left: 7rpx solid #2d7ed7;
  border-radius: 18rpx;
  background: #fff;
  box-shadow: 0 8rpx 24rpx rgb(36 79 120 / 6%);
}

.course-name {
  flex: 1;
  min-width: 0;
  font-size: 28rpx;
  font-weight: 700;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.lesson-list {
  min-width: 0;
}
.course-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6rpx;
  justify-content: flex-end;
}
.period-tag {
  color: #1769d2;
  background: #edf4ff;
  white-space: nowrap;
}
.lesson-head {
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 10rpx;
}

.course-tag {
  padding: 5rpx 12rpx;
  border-radius: 14rpx;
  color: #7551bd;
  font-size: 19rpx;
  background: #f0eaff;
}

.lesson-meta,
.lesson-class {
  display: block;
  margin-top: 12rpx;
  color: #6f8092;
  font-size: 22rpx;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.lesson-class {
  color: #2e70bb;
}

.empty-lesson {
  border-left-color: #d9e0e8;
  color: #a3aeba;
  background: #f8fafc;
  box-shadow: none;
  padding: 20rpx;
  font-size: 24rpx;
  line-height: 1.5;
}

.activity-card {
  border-color: #f2dfae;
  border-left-color: #d69623;
  background: #fffaf0;
}

.activity-tag {
  color: #9a6a16;
  background: #ffedbd;
}

.state-card {
  display: flex;
  min-height: 360rpx;
  align-items: center;
  justify-content: center;
  color: #7c8b9b;
  text-align: center;
  flex-direction: column;
}

.state-icon {
  display: flex;
  width: 82rpx;
  height: 82rpx;
  align-items: center;
  justify-content: center;
  border-radius: 24rpx;
  color: #2875cf;
  font-size: 34rpx;
  background: #eaf3ff;
}

.state-title {
  margin-top: 25rpx;
  color: #354b61;
  font-size: 28rpx;
  font-weight: 600;
}

.state-desc {
  margin-top: 10rpx;
  font-size: 22rpx;
}
.retry-button {
  margin-top: 24rpx;
  color: #1769d2;
  background: #edf4ff;
  font-size: 24rpx;
}

.footer-note {
  padding: 32rpx 16rpx 8rpx;
  color: #929eac;
  text-align: center;
  font-size: 21rpx;
}

.pressable:active {
  opacity: 0.72;
  transform: scale(0.99);
}
</style>
