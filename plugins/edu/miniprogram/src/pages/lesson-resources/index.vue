<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  onLoad,
  onShow,
  onPullDownRefresh,
  onReachBottom,
} from "@dcloudio/uni-app";
import { hasPermission } from "@/utils/permissions";
import { formatLocalDateTime } from "@/utils/dateTime";
import {
  resourceContext,
  resourceWorkspace,
  myCourseFaults,
  progressUrl,
  checkLabels,
  faultLabels,
  resourceSessionKey,
  type ResourceLesson,
  type OwnCourseFault,
} from "@plugins/edu/miniprogram/src/api/eduLessonResources";
const day = ref(formatLocalDateTime(new Date().toISOString()).slice(0, 10));
const tab = ref("all"),
  loading = ref(false),
  error = ref("");
const lessons = ref<ResourceLesson[]>([]),
  faults = ref<OwnCourseFault[]>([]);
const pendingCount = ref(0),
  total = ref(0),
  page = ref(1);
const countsReady = ref(false);
let org = "",
  sequence = 0;
const allowed = computed(() => hasPermission("education:lab:confirm"));
const tabs = [
  { key: "all", label: "当日课程" },
  { key: "pending", label: "待确认" },
  { key: "shortage", label: "资源异常" },
  { key: "mine", label: "我的报障", title: "我的课程报障" },
  { key: "acceptance", label: "待验收" },
];
const isHistory = computed(() => ["mine", "acceptance"].includes(tab.value));
const listTitle = computed(() => {
  const item = tabs.find((item) => item.key === tab.value);
  return item?.title || item?.label;
});
const visibleLessons = computed(() =>
  lessons.value.filter((row) =>
    tab.value === "pending"
      ? row.can_confirm && row.check_status === "unconfirmed"
      : tab.value === "shortage"
        ? row.check_status === "shortage" || !row.assessment.ready
        : true,
  ),
);
const unconfirmedCount = computed(
  () =>
    lessons.value.filter(
      (row) => row.can_confirm && row.check_status === "unconfirmed",
    ).length,
);
const abnormalCount = computed(
  () =>
    lessons.value.filter(
      (row) => row.check_status === "shortage" || !row.assessment.ready,
    ).length,
);
async function load(more = false) {
  if (!allowed.value) {
    lessons.value = [];
    faults.value = [];
    return;
  }
  if (more && (loading.value || faults.value.length >= total.value)) return;
  const request = ++sequence,
    actor = resourceSessionKey();
  loading.value = true;
  error.value = "";
  if (!more) {
    faults.value = [];
    page.value = 1;
  }
  try {
    org = (await resourceContext()).org_id;
    const next = more ? page.value + 1 : 1;
    const mine = await myCourseFaults(org, {
      page: next,
      pending_only: tab.value === "acceptance",
    });
    const workspace = ["mine", "acceptance"].includes(tab.value)
      ? null
      : await resourceWorkspace(org, day.value);
    if (request !== sequence || actor !== resourceSessionKey()) return;
    if (workspace) {
      lessons.value = workspace.lessons;
      countsReady.value = true;
    }
    faults.value = more ? [...faults.value, ...mine.items] : mine.items;
    pendingCount.value = mine.pending_count;
    total.value = mine.total;
    page.value = next;
  } catch (reason) {
    if (request === sequence)
      error.value =
        reason instanceof Error ? reason.message : "课程资源加载失败";
  } finally {
    if (request === sequence) loading.value = false;
    uni.stopPullDownRefresh();
  }
}
watch(resourceSessionKey, () => {
  ++sequence;
  lessons.value = [];
  faults.value = [];
  pendingCount.value = 0;
  countsReady.value = false;
  total.value = 0;
  org = "";
  loading.value = false;
});
function selectTab(value: string) {
  tab.value = value;
  void load();
}
function openLesson(row: ResourceLesson) {
  uni.navigateTo({
    url: `/pages/lesson-resource-detail/index?day=${encodeURIComponent(day.value)}&occurrence_key=${encodeURIComponent(row.occurrence_key)}`,
  });
}
function openFault(row: OwnCourseFault) {
  uni.navigateTo({ url: progressUrl(row) });
}
function setDay(event: any) {
  day.value = event.detail.value;
  lessons.value = [];
  countsReady.value = false;
  void load();
}
onLoad((options) => {
  if (/^\d{4}-\d{2}-\d{2}$/.test(String(options?.day || "")))
    day.value = String(options!.day);
  if (options?.tab === "acceptance") tab.value = "acceptance";
});
onShow(() => void load());
onPullDownRefresh(() => void load());
onReachBottom(() => {
  if (["mine", "acceptance"].includes(tab.value)) void load(true);
});
</script>
<template>
  <view class="page resource-page">
    <view class="hero">
      <text class="title">课程资源保障</text>
      <text class="hint">课前核对 · 现场报障 · 维修验收</text>
    </view>
    <view v-if="!allowed" class="state"
      >暂无课程资源确认权限，请联系管理员授权。</view
    >
    <template v-else>
      <view class="date-row">
        <picker class="date-picker" mode="date" :value="day" @change="setDay">
          <view class="date-trigger">
            <text class="date-label">上课日期</text>
            <text class="date-value">{{ day }}</text>
            <view class="date-chevron" aria-hidden="true" />
          </view>
        </picker>
        <button
          class="refresh-button"
          :loading="loading"
          :disabled="loading"
          @tap="load()"
        >
          刷新
        </button>
      </view>
      <view class="metrics">
        <view class="metric" @tap="selectTab('pending')">
          <text class="metric-value">{{
            countsReady ? unconfirmedCount : "—"
          }}</text>
          <text class="metric-label">当日待确认</text>
        </view>
        <view class="metric" @tap="selectTab('shortage')">
          <text
            class="metric-value"
            :class="{ 'has-warning': countsReady && abnormalCount > 0 }"
            >{{ countsReady ? abnormalCount : "—" }}</text
          >
          <text class="metric-label">当日资源异常</text>
        </view>
        <view class="metric" @tap="selectTab('acceptance')">
          <text class="metric-value">{{ pendingCount }}</text>
          <text class="metric-label">我的待验收</text>
        </view>
      </view>
      <view class="tabs">
        <view class="tab-row">
          <view
            v-for="item in tabs"
            :id="`resource-tab-${item.key}`"
            :key="item.key"
            class="resource-tab"
            :class="{ active: tab === item.key }"
            @tap="selectTab(item.key)"
            >{{ item.label }}</view
          >
        </view>
      </view>
      <view class="list-heading">
        <text class="list-title">{{ listTitle }}</text>
        <text class="list-count">{{
          loading
            ? "正在更新…"
            : `共 ${isHistory ? total : visibleLessons.length} ${isHistory ? "单" : "节"}`
        }}</text>
      </view>
      <text v-if="isHistory" class="history-hint"
        >查看本人课程报障，不受所选日期限制</text
      >
      <view v-if="error" class="state error" @tap="load()"
        >{{ error }}，点击重试</view
      >
      <view v-if="loading && !faults.length && !lessons.length" class="state"
        ><view class="loading-mark" /><text>正在加载课程资源…</text></view
      >
      <template v-else-if="isHistory">
        <view
          v-for="row in faults"
          :key="`${row.id}:${row.lesson_ref.occurrence_key}`"
          class="card fault-card"
          @tap="openFault(row)"
          ><view class="between"
            ><text class="name">{{ row.device_name }}</text
            ><text
              class="badge"
              :class="{ warning: row.status_code === 'pending_acceptance' }"
              >{{ faultLabels[row.status_code] || row.status_code }}</text
            ></view
          ><view class="detail-row"
            ><text class="detail-label">故障单</text
            ><text class="detail-value">{{ row.fault_no }}</text></view
          ><view class="detail-row"
            ><text class="detail-label">原课次</text
            ><text class="detail-value">{{ row.lesson_ref.day }}</text></view
          ><view class="detail-row"
            ><text class="detail-label">上报时间</text
            ><text class="detail-value">{{
              formatLocalDateTime(row.reported_at)
            }}</text></view
          ><view class="card-footer"
            ><text class="link">查看进度与验收 →</text></view
          ></view
        >
        <view v-if="!loading && !faults.length && !error" class="state"
          >暂无{{ tab === "acceptance" ? "待验收工单" : "课程报障记录" }}</view
        >
        <button
          v-if="faults.length < total"
          class="load-more"
          :loading="loading"
          @tap="load(true)"
        >
          加载更多
        </button>
      </template>
      <template v-else>
        <view
          v-for="row in visibleLessons"
          :key="row.occurrence_key"
          class="card lesson-card"
          @tap="openLesson(row)"
          ><view class="between"
            ><text class="name">{{ row.course_name }}</text
            ><text
              class="badge"
              :class="{ warning: row.check_status === 'shortage' }"
              >{{ checkLabels[row.check_status] || row.check_status }}</text
            ></view
          ><view class="course-time"
            ><text class="time-label">上课时间</text
            ><text class="time-value"
              >{{ formatLocalDateTime(row.starts_at).slice(11) }}–{{
                formatLocalDateTime(row.ends_at).slice(11)
              }}</text
            ></view
          ><view class="detail-row"
            ><text class="detail-label">班级</text
            ><text class="detail-value">{{ row.class_name }}</text></view
          ><view class="detail-row"
            ><text class="detail-label">场地</text
            ><text class="detail-value">{{ row.room_name }}</text></view
          ><view v-if="row.assessment.issues.length" class="issues"
            ><text
              v-for="issue in row.assessment.issues"
              :key="issue"
              class="issue"
              >{{ issue }}</text
            ></view
          ><view class="card-footer"
            ><text class="link">查看课程资源</text
            ><text class="footer-hint">确认 / 报障 / 进度</text
            ><text class="footer-arrow">›</text></view
          ></view
        >
        <view v-if="!loading && !visibleLessons.length && !error" class="state"
          >暂无符合条件的实训室或机房课程</view
        >
      </template>
    </template>
  </view>
</template>
<style scoped lang="scss">
.page {
  padding: 28rpx 24rpx calc(32rpx + env(safe-area-inset-bottom));
  background: #f3f6fb;
  min-height: 100vh;
  box-sizing: border-box;
}
.hero {
  margin: 8rpx 4rpx 24rpx;
}
.title {
  display: block;
  font-size: 20px;
  font-weight: 700;
  color: #172c48;
}
.hint {
  display: block;
  margin-top: 10rpx;
  color: #73839a;
  font-size: 12px;
  line-height: 1.6;
}
.date-row,
.between {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
}
.date-row {
  background: #fff;
  padding: 4rpx 8rpx 4rpx 24rpx;
  border: 1rpx solid #e6edf6;
  border-radius: 18rpx;
}
.date-picker {
  flex: 1;
  min-width: 0;
}
.date-trigger {
  display: flex;
  align-items: center;
  gap: 16rpx;
  min-height: 44px;
}
.date-label {
  color: #73839a;
  font-size: 12px;
}
.date-value {
  color: #263c58;
  font-size: 14px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.date-chevron {
  width: 5px;
  height: 5px;
  margin: -3px 4px 0;
  border-right: 1.5px solid #8795a7;
  border-bottom: 1.5px solid #8795a7;
  transform: rotate(45deg);
}
.refresh-button,
.load-more {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 64px;
  margin: 0;
  padding: 0 12rpx;
  color: #627fa0;
  background: transparent;
  font-size: 13px;
  line-height: 1.5;
}
.refresh-button::after,
.load-more::after {
  border: 0;
}
.refresh-button:active,
.load-more:active {
  background: #f2f6fc;
}
.metrics {
  display: flex;
  margin: 20rpx 0 24rpx;
  background: #fff;
  border-radius: 18rpx;
  padding: 28rpx 0;
}
.metric {
  display: flex;
  flex: 1;
  min-width: 0;
  min-height: 60px;
  flex-direction: column;
  justify-content: center;
  gap: 10rpx;
  text-align: center;
}
.metric + .metric {
  border-left: 1rpx solid #e9eef5;
}
.metric-label {
  display: block;
  font-size: 12px;
  color: #73839a;
}
.metric-value {
  display: block;
  font-size: 24px;
  line-height: 1.2;
  font-weight: 600;
  color: #1769d2;
}
.metric-value.has-warning {
  color: #bf5b17;
}
.tabs {
  white-space: nowrap;
  border-radius: 16rpx;
  background: #eaf0f8;
  overflow: hidden;
}
.tab-row {
  display: flex;
  gap: 4rpx;
  padding: 6rpx;
  box-sizing: border-box;
}
.resource-tab {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 1;
  box-sizing: border-box;
  min-height: 44px;
  min-width: 0;
  padding: 0 4px;
  border-radius: 12rpx;
  font-size: 12px;
  color: #73839a;
}
.resource-tab.active {
  color: #1769d2;
  background: #fff;
  font-weight: 600;
  box-shadow: 0 2rpx 8rpx rgb(36 70 110 / 5%);
}
.list-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin: 28rpx 4rpx 18rpx;
}
.list-title {
  color: #263c58;
  font-size: 15px;
  font-weight: 600;
}
.list-count,
.history-hint {
  color: #8795a7;
  font-size: 12px;
}
.history-hint {
  display: block;
  margin: -4rpx 4rpx 20rpx;
  line-height: 1.6;
}
.card {
  background: #fff;
  padding: 26rpx 26rpx 0;
  margin-bottom: 20rpx;
  border: 1rpx solid #e6edf6;
  border-radius: 20rpx;
  box-shadow: 0 8rpx 24rpx rgb(31 70 108 / 4%);
  overflow: hidden;
}
.between {
  align-items: flex-start;
  flex-wrap: wrap;
}
.name {
  flex: 1;
  min-width: 120px;
  font-size: 16px;
  line-height: 1.5;
  font-weight: 600;
  overflow-wrap: anywhere;
  color: #263c58;
}
.badge {
  flex-shrink: 0;
  max-width: 100%;
  box-sizing: border-box;
  padding: 6rpx 12rpx;
  border-radius: 8rpx;
  color: #1769d2;
  background: #edf4ff;
  font-size: 11px;
  line-height: 1.5;
  white-space: normal;
}
.course-time {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 16rpx;
  margin: 20rpx 0 18rpx;
  padding: 16rpx 20rpx;
  border-radius: 12rpx;
  background: #f5f8fc;
}
.time-label,
.detail-label {
  font-size: 12px;
  color: #8795a7;
}
.time-value {
  color: #3d5879;
  font-size: 14px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.detail-row {
  display: flex;
  align-items: baseline;
  gap: 16rpx;
  margin-top: 12rpx;
  line-height: 1.6;
}
.detail-label {
  width: 52px;
  flex-shrink: 0;
}
.detail-value {
  flex: 1;
  min-width: 0;
  color: #62758e;
  font-size: 13px;
  overflow-wrap: anywhere;
}
.warning,
.issue {
  color: #bf5b17;
}
.issue {
  display: block;
  font-size: 12px;
  line-height: 1.6;
}
.warning,
.issues {
  background: #fff4e9;
}
.issues {
  padding: 16rpx 20rpx;
  margin-top: 20rpx;
  border-radius: 12rpx;
}
.card-footer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8rpx 16rpx;
  min-height: 48px;
  padding: 8rpx 0;
  box-sizing: border-box;
  margin-top: 24rpx;
  border-top: 1rpx solid #edf1f7;
}
.link {
  flex: 1;
  color: #1769d2;
  font-size: 13px;
}
.footer-hint {
  color: #8795a7;
  font-size: 11px;
}
.footer-arrow {
  color: #8795a7;
  font-size: 22px;
}
.state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 24rpx;
  min-height: 150px;
  padding: 32rpx 24rpx;
  box-sizing: border-box;
  border: 1rpx solid #e6edf6;
  border-radius: 20rpx;
  background: #fff;
  text-align: center;
  color: #73839a;
  font-size: 13px;
  line-height: 1.7;
}
.loading-mark {
  width: 22px;
  height: 22px;
  border: 2px solid #e6edf6;
  border-top-color: #6095d4;
  border-radius: 50%;
  animation: resource-loading 0.8s linear infinite;
}
@keyframes resource-loading {
  to {
    transform: rotate(360deg);
  }
}
.error {
  color: #bf4d36;
}
</style>
