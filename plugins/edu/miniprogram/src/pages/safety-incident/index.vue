<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { onLoad, onShow, onReachBottom } from "@dcloudio/uni-app";
import {
  INCIDENT_STATUSES,
  listIncidents,
  type SafetyIncident,
} from "@plugins/edu/miniprogram/src/api/eduSafetyIncident";
import { hasPermission, showApiError } from "@/utils/permissions";
const hazard = ref(false);
const permission = (action: string) => hasPermission(`${hazard.value ? "student_hazard" : "safety_incident"}:${action}`);
onLoad(options => {
  hazard.value = options?.hazard === "1";
  if (hazard.value) uni.setNavigationBarTitle({ title: "隐患上报" });
});
const rows = ref<SafetyIncident[]>([]),
  statusIndex = ref(0),
  page = ref(1),
  total = ref(0),
  loading = ref(false);
const statusFilters = ["全部", ...INCIDENT_STATUSES];
const filtered = computed(() => rows.value);
let generation = 0;
async function load(reset = true) {
  if (!permission("list")) {
    rows.value = [];
    uni.showToast({ title: hazard.value ? "无权查看隐患上报" : "无权查询安全事件", icon: "none" });
    return;
  }
  if (!reset && (loading.value || rows.value.length >= total.value)) return;
  const request = ++generation,
    next = reset ? 1 : page.value + 1;
  loading.value = true;
  try {
    const data = await listIncidents({
      page: next,
      page_size: 20,
      status: statusIndex.value ? statusFilters[statusIndex.value] : "",
    }, hazard.value);
    if (request === generation) {
      rows.value = reset ? data.items : [...rows.value, ...data.items];
      total.value = data.total;
      page.value = next;
    }
  } catch (error) {
    showApiError(error);
  } finally {
    if (request === generation) loading.value = false;
  }
}
onShow(() => load());
onReachBottom(() => load(false));
watch(statusIndex, () => load());
function openDetail(row: SafetyIncident) {
  if (!permission("detail")) {
    uni.showToast({ title: "无权查看详情", icon: "none" });
    return;
  }
  uni.navigateTo({ url: `/pages/safety-incident-detail/index?id=${row.id}${hazard.value ? "&hazard=1" : ""}` });
}
function openForm() {
  uni.navigateTo({ url: hazard.value ? "/pages/safety-incident-form/index?hazard=1" : "/pages/safety-incident-form/index" });
}
function tone(status: string) {
  return status === "已处置" ? "ok" : status === "已上报" ? "info" : "warn";
}
</script>

<template>
  <view class="page-shell">
    <view class="card hero">
      <view class="hero-header">
        <view class="hero-copy">
          <text class="kicker">{{ hazard ? "学生安全" : "安全事件" }}</text>
          <text class="title">{{ hazard ? "隐患上报" : "安全事件上报与处置" }}</text>
        </view>
        <button
          v-if="permission('create')"
          class="btn-primary btn-sm hero-action"
          @tap="openForm"
        >
          {{ hazard ? "登记隐患" : "登记事件" }}
        </button>
      </view>
      <text class="hint">{{ hazard ? "登记隐患，跟进整改与验收。" : "登记事件、跟进处理并保留办理记录。" }}</text>
    </view>
    <scroll-view scroll-x class="chips">
      <text
        v-for="(item, index) in statusFilters"
        :key="item"
        class="chip"
        :class="{ active: statusIndex === index }"
        @tap="statusIndex = index"
        >{{ item }}</text
      >
    </scroll-view>
    <view
      v-for="row in filtered"
      :key="row.id"
      class="card row-card pressable"
      @tap="openDetail(row)"
    >
      <view class="row between">
        <text class="type">{{ row.category }}</text>
        <text class="status" :class="tone(row.status)">{{ row.status }}</text>
      </view>
      <text class="name">{{ row.title }}</text>
      <text class="meta"
        >{{ hazard ? row.location : [row.class_name, row.student_names.join("、")].filter(Boolean).join(" · ") }} ·
        {{ row.happened_at }}</text
      >
    </view>
    <view v-if="loading" class="empty muted">加载中…</view>
    <view v-else-if="!filtered.length" class="empty muted">{{ hazard ? "暂无隐患" : "暂无事件" }}</view>
  </view>
</template>

<style scoped lang="scss">
.hero-header {
  display: flex;
  align-items: center;
  gap: 20rpx;
}
.hero-copy {
  flex: 1;
  min-width: 0;
}
.hero-action {
  flex-shrink: 0;
  margin: 0;
  white-space: nowrap;
}
.hero .kicker,
.hero .hint,
.meta,
.type {
  display: block;
  font-size: 22rpx;
}
.hero .kicker {
  color: #8a96a8;
}
.hero .title {
  display: block;
  margin-top: 8rpx;
  font-size: 32rpx;
  font-weight: 720;
}
.hero .hint {
  margin-top: 8rpx;
  color: #8792a3;
}
.chips {
  white-space: nowrap;
  margin: 18rpx 0;
}
.chip {
  display: inline-block;
  margin-right: 12rpx;
  padding: 10rpx 22rpx;
  color: #66758a;
  background: #fff;
  border-radius: 999rpx;
  font-size: 24rpx;
}
.chip.active {
  color: #c45d1a;
  background: #fff1e3;
  font-weight: 650;
}
.row-card {
  margin-top: 16rpx;
}
.name {
  display: block;
  margin-top: 10rpx;
  font-size: 30rpx;
  font-weight: 650;
}
.meta {
  margin-top: 8rpx;
  color: #8792a3;
}
.type {
  color: #c45d1a;
}
.status.ok {
  color: #138b5a;
}
.status.warn {
  color: #c7720c;
}
.status.info {
  color: #1769e0;
}
.empty {
  margin-top: 48rpx;
  text-align: center;
}
</style>
