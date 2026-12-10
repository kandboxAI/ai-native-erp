<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import ReviewPanel from "./ReviewPanel.vue";
import StatusBadge from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/StatusBadge.vue";
import AppTabBar from "@/components/AppTabBar.vue";
import { appStore, bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { dateKey, friendlyDate } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";
import { isScheduledAttendanceDay } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/attendance";
import { consumeAttendanceEntryIntent } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/attendance-navigation";
import type { AttendanceRecord } from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";
import {
  attendanceOptions,
  listAttendanceSessions,
  listAttendanceRecords,
  attendanceDetail,
  saveAttendance,
  attendanceLabel,
  type AttendanceOptions,
  type AttendanceSession as ServerSession,
} from "@plugins/edu/miniprogram/src/api/eduStudentAttendance";
import { hasPermission, showApiError } from "@/utils/permissions";
type AttendanceSession = ServerSession & {
  session_type: string;
  source: string;
};
const sourceLabel = (_source: string) => "人工登记";
const statusLabel = (status: string) =>
  status === "confirmed" ? "已确认" : "草稿";
import { isEmployeeRole } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";

bootstrapStore();
const activeTab = ref<"calendar" | "list">("calendar");
const selectedDate = ref(dateKey());
const refreshKey = ref(0);
const sessions = ref<AttendanceSession[]>([]);
const apiRecords = ref<AttendanceRecord[]>([]);
const options = ref<AttendanceOptions>({
  classes: [],
  session_types: [],
  attendance_statuses: [],
});
const attendanceClassNames = computed(() =>
  options.value.classes.map((item) => item.class_name),
);
const sessionTypeOptions = computed(() => options.value.session_types);
const canCreate = computed(() => hasPermission("attendance:create"));
const canUpdate = computed(() => hasPermission("attendance:update") && hasPermission("attendance:detail"));
const loading = ref(false);
const reviewId = ref("");
const reviewPanel = ref<InstanceType<typeof ReviewPanel> | null>(null);
onLoad(params => { reviewId.value = String(params?.review_id || ""); });
const classFilter = ref("");
const sessionFilter = ref("");
onShow(() => {
  refreshKey.value += 1;
  void reviewPanel.value?.refresh();
  if (isEmployeeRole()) {
    uni.setNavigationBarTitle({ title: "考勤记录" });
    reloadSessions();
    return;
  }
  reloadSessions();
  const entryIntent = consumeAttendanceEntryIntent();
  if (!entryIntent) return;
  setTimeout(() => {
    uni.pageScrollTo({
      selector:
        entryIntent === "exceptions"
          ? "#attendance-exceptions"
          : "#attendance-statistics",
      duration: 320,
    });
  }, 80);
});

const isEmployee = computed(() => isEmployeeRole());
const isFamily = computed(() =>
  ["student", "parent"].includes(appStore.state.currentRole),
);
const isStaff = computed(() => appStore.state.currentRole === "teacher");
const classFilterLabels = computed(() => [
  "全部班级",
  ...attendanceClassNames.value,
]);
const sessionFilterLabels = computed(() => [
  "全部场次",
  ...sessionTypeOptions.value.map((item) => item.label),
]);
const filteredSessions = computed(() =>
  sessions.value.filter((item) => {
    if (classFilter.value && item.class_name !== classFilter.value)
      return false;
    if (sessionFilter.value && item.session_type_code !== sessionFilter.value)
      return false;
    return true;
  }),
);
const todaySessions = computed(() =>
  filteredSessions.value.filter((item) =>
    item.checked_at.startsWith(dateKey()),
  ),
);
const draftCount = computed(
  () => filteredSessions.value.filter((item) => item.status === "draft").length,
);

async function reloadSessions() {
  if (loading.value) return;
  loading.value = true;
  try {
    options.value = await attendanceOptions();
    if (isEmployee.value) {
      const listed: ServerSession[] = [];
      for (let page = 1; ; page++) {
        const data = await listAttendanceSessions({ page, page_size: 100 });
        listed.push(...data.items);
        if (!data.items.length || listed.length >= data.total) break;
      }
      sessions.value = listed.map((row) => ({
        ...row,
        session_type:
          options.value.session_types.find(
            (t) => t.value === row.session_type_code,
          )?.label || row.session_type_code,
        source: "homeroom",
      }));
    } else {
      const now = new Date();
      const date_from = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-01`;
      const all: Awaited<ReturnType<typeof listAttendanceRecords>>["items"] =
        [];
      for (let page = 1; ; page++) {
        const data = await listAttendanceRecords({
          page,
          page_size: 100,
          date_from,
          date_to: dateKey(),
        });
        all.push(...data.items);
        if (!data.items.length || all.length >= data.total) break;
      }
      apiRecords.value = all.map((row) => ({
        id: row.id,
        studentId: row.student_id,
        studentName: row.student_name,
        className: row.class_name,
        date: row.checked_at.slice(0, 10),
        session:
          options.value.session_types.find(
            (t) => t.value === row.session_type_code,
          )?.label || row.session_type_code,
        checkIn: row.checked_at.slice(11),
        status: attendanceLabel(
          row.attendance_status_code,
        ) as AttendanceRecord["status"],
        source: "教师登记",
        disposition: "无需处理",
        note: row.remark || "",
      }));
    }
  } catch (error) {
    showApiError(error, "考勤加载失败");
  } finally {
    loading.value = false;
  }
}
function openCreate() {
  uni.navigateTo({ url: "/pages/attendance-form/index" });
}

function openEdit(id: string) {
  uni.navigateTo({ url: `/pages/attendance-form/index?id=${id}` });
}

async function confirmRow(id: string) {
  try {
    const { session, records } = await attendanceDetail(id);
    await saveAttendance({
      session_id: id,
      class_id: session.class_id,
      checked_at: session.checked_at,
      session_type_code: session.session_type_code,
      time_slot_id: session.time_slot_id,
      schedule_entry_id: session.schedule_entry_id,
      expected_updated_at: session.updated_at,
      status: "confirmed",
      records: records.map((r) => ({
        student_id: r.student_id,
        attendance_status_code: r.attendance_status_code,
        remark: r.remark,
      })),
    });
    await reloadSessions();
    uni.showToast({ title: "已确认", icon: "success" });
  } catch (error) {
    showApiError(error);
  }
}
function onClassFilter(event: { detail: { value: string } }) {
  const index = Number(event.detail.value);
  classFilter.value =
    index <= 0 ? "" : attendanceClassNames.value[index - 1] || "";
}

function onSessionFilter(event: { detail: { value: string } }) {
  const index = Number(event.detail.value);
  sessionFilter.value =
    index <= 0 ? "" : sessionTypeOptions.value[index - 1]?.value || "";
}
const records = computed(() => apiRecords.value);
const attendanceRate = computed(() =>
  records.value.length
    ? Math.round(
        (records.value.filter((r) => r.status === "正常").length /
          records.value.length) *
          100,
      )
    : 0,
);
const attendanceScopeTitle = computed(
  () => appStore.currentProfile.value.className || "所带班级",
);
const todayRecords = computed(() =>
  records.value.filter((item) => item.date === dateKey()),
);
const exceptionRecords = computed(() =>
  records.value.filter((item) => item.disposition === "待处理"),
);
const monthLabel = computed(() => {
  const date = new Date();
  return `${date.getFullYear()}年${date.getMonth() + 1}月`;
});
const calendarDays = computed(() => {
  refreshKey.value;
  const now = new Date();
  const year = now.getFullYear();
  const month = now.getMonth();
  const total = new Date(year, month + 1, 0).getDate();
  const first = new Date(year, month, 1).getDay();
  const list: { day: number | null; status?: string; date?: string }[] = [];
  const mondayOffset = first === 0 ? 6 : first - 1;
  for (let index = 0; index < mondayOffset; index += 1)
    list.push({ day: null });
  for (let day = 1; day <= total; day += 1) {
    const key = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    const record = records.value.find((item) => item.date === key);
    list.push({ day, date: key, status: record?.status });
  }
  return list;
});
const selectedRecords = computed(() =>
  records.value.filter((item) => item.date === selectedDate.value),
);
const selectedDateLabel = computed(() => friendlyDate(selectedDate.value));
const selectedEmptyText = computed(() => {
  if (selectedDate.value > dateKey()) return "该日期尚未到达，暂无考勤记录";
  return "当日暂无考勤记录，教师确认登记后可在此查看";
});

function statusClass(status?: string) {
  if (["正常", "出勤"].includes(status || "")) return "normal";
  if (status === "请假") return "leave";
  if (["迟到", "早退"].includes(status || "")) return "warning";
  if (["缺卡", "缺勤"].includes(status || "")) return "danger";
  return "";
}

function selectCalendarDay(item: { day: number | null; date?: string }) {
  if (!item.date) return;
  selectedDate.value = item.date;
}

function goRollCall() {
  uni.navigateTo({ url: "/pages/attendance-form/index" });
}
</script>

<template>
  <view class="page-shell attendance-page">
    <ReviewPanel v-if="hasPermission('attendance:review:list')" ref="reviewPanel" :review-id="reviewId" />
    <template v-if="isEmployee">
      <view class="summary-card">
        <view class="row between">
          <view>
            <text class="summary-kicker">学生考勤 · 考勤记录</text>
            <text class="summary-title">场次登记</text>
          </view>
          <button
            v-if="canCreate"
            class="btn-sm rollcall-btn pressable"
            @tap="openCreate"
          >
            登记考勤
          </button>
        </view>
        <view class="summary-stats">
          <view
            ><text class="summary-value">{{ todaySessions.length }}</text
            ><text>今日场次</text></view
          >
          <view
            ><text class="summary-value green">{{
              filteredSessions.filter((item) => item.status === "confirmed")
                .length
            }}</text
            ><text>已确认</text></view
          >
          <view
            ><text class="summary-value orange">{{ draftCount }}</text
            ><text>草稿</text></view
          >
        </view>
      </view>
      <view class="filter-row">
        <picker :range="classFilterLabels" @change="onClassFilter">
          <view class="filter-chip">{{ classFilter || "全部班级" }} ▾</view>
        </picker>
        <picker :range="sessionFilterLabels" @change="onSessionFilter">
          <view class="filter-chip"
            >{{
              sessionTypeOptions.find((t) => t.value === sessionFilter)
                ?.label || "全部场次"
            }}
            ▾</view
          >
        </picker>
      </view>
      <view v-if="filteredSessions.length" class="record-list">
        <view
          v-for="item in filteredSessions"
          :key="item.id"
          class="session-card card pressable"
          @tap="canUpdate && openEdit(item.id)"
        >
          <view class="row between">
            <text class="record-name"
              >{{ item.class_name }} · {{ item.session_type }}</text
            >
            <StatusBadge :status="statusLabel(item.status)" />
          </view>
          <text class="record-meta"
            >{{ item.checked_at }} · {{ sourceLabel(item.source) }} · 实到
            {{ item.present_count }}/{{ item.class_size }} · 缺勤
            {{ item.absent_count }}</text
          >
          <view
            v-if="canUpdate && item.status === 'draft'"
            class="session-actions"
            @tap.stop
          >
            <button class="btn-sm handle-btn" @tap="confirmRow(item.id)">
              确认
            </button>
          </view>
        </view>
      </view>
      <view v-else class="empty-state"
        ><view class="empty-icon">◎</view><text>暂无考勤场次</text></view
      >
    </template>
    <template v-else>
      <view v-if="isStaff" id="attendance-statistics" class="summary-card">
        <view class="row between">
          <view
            ><text class="summary-kicker">今日班级考勤</text
            ><text class="summary-title">{{ attendanceScopeTitle }}</text></view
          >
          <button
            v-if="canCreate"
            class="btn-sm rollcall-btn pressable"
            @click="goRollCall"
          >
            开始点名
          </button>
        </view>
        <view class="summary-stats">
          <view
            ><text class="summary-value">{{ todayRecords.length || 8 }}</text
            ><text>已登记</text></view
          >
          <view
            ><text class="summary-value green">{{
              todayRecords.filter((i) => ["正常", "请假"].includes(i.status))
                .length
            }}</text
            ><text>正常/请假</text></view
          >
          <view
            ><text class="summary-value orange">{{
              exceptionRecords.length
            }}</text
            ><text>待处置</text></view
          >
        </view>
      </view>

      <view v-else class="personal-hero card">
        <view class="row between">
          <view
            ><text class="summary-kicker">本月出勤表现</text
            ><text class="personal-rate"
              >{{ attendanceRate }}<text class="rate-unit">%</text></text
            ></view
          >
        </view>
        <view class="personal-bars">
          <view
            ><text>正常</text
            ><text class="metric-value">{{
              records.filter((i) => i.status === "正常").length
            }}</text></view
          >
          <view
            ><text>迟到</text
            ><text class="metric-value orange">{{
              records.filter((i) => i.status === "迟到").length
            }}</text></view
          >
          <view
            ><text>请假</text
            ><text class="metric-value blue">{{
              records.filter((i) => i.status === "请假").length
            }}</text></view
          >
          <view
            ><text>缺卡/缺勤</text
            ><text class="metric-value red">{{
              records.filter((i) => ["缺卡", "缺勤"].includes(i.status)).length
            }}</text></view
          >
        </view>
      </view>

      <view v-if="!isStaff" class="segmented">
        <view
          :class="{ active: activeTab === 'calendar' }"
          @click="activeTab = 'calendar'"
          >月历</view
        >
        <view
          :class="{ active: activeTab === 'list' }"
          @click="activeTab = 'list'"
          >记录</view
        >
      </view>

      <view v-if="!isStaff && activeTab === 'calendar'" class="calendar card">
        <view class="row between calendar-head"
          ><text class="title-md">{{ monthLabel }}</text
          ><text class="calendar-tip">点击日期查看详情</text></view
        >
        <view class="week-row"
          ><text
            v-for="item in ['一', '二', '三', '四', '五', '六', '日']"
            :key="item"
            >{{ item }}</text
          ></view
        >
        <view class="days-grid">
          <view
            v-for="(item, index) in calendarDays"
            :key="index"
            class="day-cell"
            :class="{
              today: item.date === dateKey(),
              selected: item.date === selectedDate,
              clickable: !!item.date,
            }"
            :hover-class="item.date ? 'day-cell--pressed' : 'none'"
            @tap="selectCalendarDay(item)"
          >
            <text v-if="item.day" class="day-number">{{ item.day }}</text>
            <view
              v-if="item.status"
              class="day-dot"
              :class="statusClass(item.status)"
            />
          </view>
        </view>
        <view class="calendar-legend">
          <text><text class="legend-dot normal" />正常</text
          ><text><text class="legend-dot warning" />迟到/早退</text
          ><text><text class="legend-dot leave" />请假</text
          ><text><text class="legend-dot danger" />缺卡/缺勤</text>
        </view>
        <view class="calendar-detail">
          <view class="row between detail-head">
            <view
              ><text class="detail-title">{{ selectedDateLabel }}</text
              ><text class="detail-subtitle">考勤详情</text></view
            >
            <text v-if="selectedDate === dateKey()" class="today-tag"
              >今天</text
            >
          </view>
          <view v-if="selectedRecords.length" class="detail-records">
            <view
              v-for="record in selectedRecords"
              :key="record.id"
              class="detail-record"
            >
              <view class="row between">
                <text class="detail-session">{{ record.session }}</text>
                <StatusBadge :status="record.status" />
              </view>
              <view class="detail-times">
                <view
                  ><text>登记时间</text
                  ><text>{{ record.checkIn || "--:--" }}</text></view
                >
              </view>
              <text class="detail-source">记录来源：{{ record.source }}</text>
              <text v-if="record.note" class="detail-note">{{
                record.note
              }}</text>
            </view>
          </view>
          <view v-else class="detail-empty">
            <text class="detail-empty-icon">◎</text>
            <text>{{ selectedEmptyText }}</text>
          </view>
        </view>
      </view>

      <view id="attendance-exceptions" class="section-title-row">
        <text class="title-md">{{
          isStaff
            ? "异常待处置"
            : activeTab === "calendar"
              ? "最近记录"
              : "全部考勤记录"
        }}</text>
        <text v-if="isStaff" class="count-badge">{{
          exceptionRecords.length
        }}</text>
      </view>

      <view
        v-if="(isStaff ? exceptionRecords : records).length"
        class="record-list"
      >
        <view
          v-for="record in isStaff ? exceptionRecords : records"
          :key="record.id"
          class="record-card card"
        >
          <view class="record-datebox"
            ><text>{{ record.date.slice(8) }}</text
            ><text class="record-month"
              >{{ record.date.slice(5, 7) }}月</text
            ></view
          >
          <view class="grow">
            <view class="row"
              ><text class="record-name">{{
                isStaff ? record.studentName : record.session
              }}</text
              ><StatusBadge :status="record.status"
            /></view>
            <text class="record-meta"
              >{{ isStaff ? record.session + " · " : "" }}{{ record.source }} ·
              {{ record.checkIn || "--:--"
              }}{{ record.checkOut ? " / " + record.checkOut : "" }}</text
            >
            <text v-if="record.note" class="record-note">{{
              record.note
            }}</text>
          </view>
        </view>
      </view>
      <view v-else class="empty-state"
        ><view class="empty-icon">◎</view
        ><text>{{ isFamily ? "暂无考勤记录" : "暂无待处理记录" }}</text></view
      >
    </template>
    <AppTabBar current="secondary" />
  </view>
</template>

<style scoped lang="scss">
.attendance-page {
  padding-bottom: 150rpx;
}
.summary-card {
  padding: 34rpx;
  color: #fff;
  background: linear-gradient(135deg, #0d58bd, #1a79e5);
  border-radius: 28rpx;
  box-shadow: 0 15rpx 36rpx rgba(23, 105, 224, 0.22);
}
.summary-kicker {
  display: block;
  margin-bottom: 9rpx;
  color: inherit;
  font-size: 22rpx;
  opacity: 0.7;
}
.summary-title {
  font-size: 32rpx;
  font-weight: 700;
}
.rollcall-btn {
  color: #1262ce;
  background: #fff;
  line-height: 60rpx;
}
.summary-stats {
  display: flex;
  justify-content: space-between;
  margin-top: 36rpx;
  padding-top: 26rpx;
  border-top: 1rpx solid rgba(255, 255, 255, 0.15);
}
.summary-stats view {
  display: flex;
  flex-direction: column;
  color: rgba(255, 255, 255, 0.65);
  font-size: 20rpx;
}
.summary-value {
  margin-bottom: 5rpx;
  color: #fff;
  font-size: 36rpx;
  font-weight: 750;
}
.summary-value.green {
  color: #75e7b9;
}
.summary-value.orange {
  color: #ffd088;
}
.personal-hero {
  background: linear-gradient(145deg, #fff, #f5f9ff);
}
.personal-rate {
  display: block;
  margin-top: 7rpx;
  color: #1769e0;
  font-size: 66rpx;
  font-weight: 750;
}
.personal-rate .rate-unit {
  font-size: 26rpx;
}
.trend-badge {
  padding: 12rpx 17rpx;
  color: #138b59;
  background: #e7f8ef;
  border-radius: 99rpx;
  font-size: 21rpx;
}
.personal-bars {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  margin-top: 28rpx;
  padding-top: 24rpx;
  border-top: 1rpx solid #ebeff4;
}
.personal-bars view {
  display: flex;
  flex-direction: column;
  align-items: center;
  color: #8b96a5;
  font-size: 20rpx;
}
.personal-bars .metric-value {
  margin-top: 8rpx;
  color: #18253a;
  font-size: 29rpx;
  font-weight: 700;
}
.personal-bars .orange {
  color: #d27a0b;
}
.personal-bars .blue {
  color: #1769e0;
}
.personal-bars .red {
  color: #d73d4a;
}
.segmented {
  display: flex;
  height: 72rpx;
  margin: 26rpx 0;
  padding: 6rpx;
  background: #e9eef5;
  border-radius: 20rpx;
}
.segmented view {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  color: #7c889a;
  font-size: 25rpx;
}
.segmented .active {
  color: #1769e0;
  background: #fff;
  border-radius: 15rpx;
  font-weight: 650;
  box-shadow: 0 4rpx 12rpx rgba(28, 55, 90, 0.08);
}
.calendar-head {
  margin-bottom: 28rpx;
}
.calendar-tip {
  color: #7d899a;
  font-size: 19rpx;
}
.week-row,
.days-grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  text-align: center;
}
.week-row {
  margin-bottom: 14rpx;
  color: #98a1af;
  font-size: 20rpx;
}
.day-cell {
  position: relative;
  display: flex;
  height: 70rpx;
  align-items: center;
  justify-content: center;
  color: #344157;
  font-size: 23rpx;
  border-radius: 16rpx;
}
.day-cell.clickable {
  cursor: pointer;
}
.day-cell--pressed {
  background: #edf4ff;
}
.day-cell.selected:not(.today) {
  color: #1769e0;
  background: #edf4ff;
  font-weight: 650;
}
.day-cell.today .day-number {
  display: flex;
  width: 50rpx;
  height: 50rpx;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: #1769e0;
  border-radius: 16rpx;
  font-weight: 650;
}
.day-cell.selected.today {
  box-shadow: inset 0 0 0 3rpx rgba(23, 105, 224, 0.2);
}
.day-dot {
  position: absolute;
  bottom: 3rpx;
  width: 7rpx;
  height: 7rpx;
  border-radius: 50%;
}
.day-dot.normal,
.calendar-legend .normal {
  background: #1baa6e;
}
.day-dot.warning,
.calendar-legend .warning {
  background: #f0a020;
}
.day-dot.leave,
.calendar-legend .leave {
  background: #6d61d7;
}
.day-dot.danger,
.calendar-legend .danger {
  background: #e84b55;
}
.calendar-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 22rpx;
  margin-top: 24rpx;
  padding-top: 20rpx;
  border-top: 1rpx solid #edf0f4;
  color: #7f8a9a;
  font-size: 19rpx;
}
.calendar-legend > text {
  display: flex;
  align-items: center;
  gap: 7rpx;
}
.calendar-legend .legend-dot {
  display: inline-block;
  width: 9rpx;
  height: 9rpx;
  border-radius: 50%;
}
.calendar-detail {
  margin-top: 24rpx;
  padding: 24rpx;
  background: #f6f9fd;
  border: 1rpx solid #e6edf6;
  border-radius: 20rpx;
}
.detail-head {
  margin-bottom: 18rpx;
}
.detail-title {
  display: block;
  color: #1a2940;
  font-size: 25rpx;
  font-weight: 700;
}
.detail-subtitle {
  display: block;
  margin-top: 5rpx;
  color: #8a96a6;
  font-size: 19rpx;
}
.today-tag {
  padding: 7rpx 14rpx;
  color: #1769e0;
  background: #e6f0ff;
  border-radius: 99rpx;
  font-size: 18rpx;
}
.detail-record + .detail-record {
  margin-top: 18rpx;
  padding-top: 18rpx;
  border-top: 1rpx solid #e3eaf3;
}
.detail-session {
  color: #29374c;
  font-size: 23rpx;
  font-weight: 650;
}
.detail-times {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 14rpx;
  margin-top: 17rpx;
}
.detail-times view {
  display: flex;
  flex-direction: column;
  padding: 16rpx;
  color: #8894a4;
  background: #fff;
  border-radius: 14rpx;
  font-size: 18rpx;
}
.detail-times view text + text {
  margin-top: 5rpx;
  color: #223149;
  font-size: 25rpx;
  font-weight: 700;
}
.detail-source,
.detail-note {
  display: block;
  margin-top: 13rpx;
  color: #7f8b9c;
  font-size: 19rpx;
}
.detail-note {
  padding: 13rpx 15rpx;
  color: #5f6c7f;
  background: #fff;
  border-radius: 12rpx;
}
.detail-empty {
  display: flex;
  min-height: 92rpx;
  align-items: center;
  justify-content: center;
  gap: 12rpx;
  color: #8591a1;
  font-size: 20rpx;
  text-align: center;
}
.detail-empty-icon {
  color: #a8b5c6;
  font-size: 30rpx;
}
.section-title-row {
  display: flex;
  align-items: center;
  gap: 13rpx;
  margin: 34rpx 2rpx 20rpx;
}
.count-badge {
  display: flex;
  min-width: 36rpx;
  height: 36rpx;
  align-items: center;
  justify-content: center;
  padding: 0 9rpx;
  color: #fff;
  background: #e84b55;
  border-radius: 99rpx;
  font-size: 19rpx;
}
.record-card {
  display: flex;
  align-items: center;
  gap: 20rpx;
  padding: 23rpx;
}
.record-card + .record-card {
  margin-top: 16rpx;
}
.record-datebox {
  display: flex;
  width: 70rpx;
  height: 76rpx;
  flex: 0 0 auto;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: #1769e0;
  background: #eff5fd;
  border-radius: 18rpx;
}
.record-datebox > text:first-child {
  font-size: 28rpx;
  font-weight: 750;
}
.record-datebox .record-month {
  font-size: 17rpx;
}
.record-name {
  margin-right: 12rpx;
  font-size: 27rpx;
  font-weight: 650;
}
.record-meta {
  display: block;
  margin-top: 10rpx;
  color: #8b95a5;
  font-size: 20rpx;
}
.record-note {
  display: block;
  margin-top: 8rpx;
  color: #657187;
  font-size: 20rpx;
}
.handle-btn {
  margin-left: 8rpx;
  color: #1769e0;
  background: #eaf2ff;
  line-height: 60rpx;
}
.filter-row {
  display: flex;
  gap: 12rpx;
  margin: 22rpx 0 8rpx;
}
.filter-chip {
  display: flex;
  align-items: center;
  height: 64rpx;
  padding: 0 22rpx;
  color: #41536b;
  background: #fff;
  border-radius: 16rpx;
  font-size: 23rpx;
}
.session-card {
  padding: 24rpx;
}
.session-card + .session-card {
  margin-top: 16rpx;
}
.session-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16rpx;
  margin-top: 18rpx;
}
.session-actions .btn-sm {
  width: 100%;
  margin: 0;
  padding: 0;
}
.danger-btn {
  color: #c83241;
  background: #fff0f1;
  line-height: 60rpx;
}
.floating-checkin {
  position: fixed;
  right: 28rpx;
  bottom: calc(118rpx + env(safe-area-inset-bottom));
  z-index: 3;
  height: 76rpx;
  padding: 0 34rpx;
  color: #fff;
  background: linear-gradient(135deg, #2178e9, #0f59c5);
  border-radius: 99rpx;
  font-size: 25rpx;
  font-weight: 650;
  line-height: 76rpx;
  box-shadow: 0 12rpx 28rpx rgba(23, 105, 224, 0.28);
}
</style>
