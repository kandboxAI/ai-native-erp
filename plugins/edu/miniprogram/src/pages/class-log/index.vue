<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { onShow, onReachBottom } from "@dcloudio/uni-app";
import {
  listLogs,
  type ClassLog,
} from "@plugins/edu/miniprogram/src/api/eduClassLog";
import { hasPermission, showApiError } from "@/utils/permissions";
const rows = ref<ClassLog[]>([]),
  typeIndex = ref(0),
  page = ref(1),
  total = ref(0),
  loading = ref(false);
const typeFilters = [
  "全部",
  "访谈",
  "催促缴费",
  "家访",
  "主题班会",
  "催促早起",
  "陪同跑操",
  "带领早读",
  "自习课守堂",
  "管理午休",
  "校园安全巡查",
  "寝室卫生检查",
  "违禁物品清查",
  "安全教育",
  "安全隐患排查",
  "其他",
];
const filtered = computed(() => rows.value);
let generation = 0;
async function load(reset = true) {
  if (!hasPermission("class_log:list")) {
    rows.value = [];
    uni.showToast({ title: "无权查询班务日志", icon: "none" });
    return;
  }
  if (!reset && (loading.value || rows.value.length >= total.value)) return;
  const request = ++generation;
  const next = reset ? 1 : page.value + 1;
  loading.value = true;
  try {
    const data = await listLogs({
      page: next,
      page_size: 20,
      log_type: typeIndex.value ? typeFilters[typeIndex.value] : "",
    });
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
watch(typeIndex, () => load());
onShow(() => load());
onReachBottom(() => load(false));
function openDetail(row: ClassLog) {
  if (!hasPermission("class_log:detail")) {
    uni.showToast({ title: "无权查看详情", icon: "none" });
    return;
  }
  uni.navigateTo({ url: `/pages/class-log-detail/index?id=${row.id}` });
}
function openForm() {
  uni.navigateTo({ url: "/pages/class-log-form/index" });
}
</script>

<template>
  <view class="page-shell">
    <view class="card hero">
      <text class="kicker">班务日志</text>
      <text class="title">访谈、家访、班会</text>
    </view>
    <scroll-view scroll-x class="chips">
      <text
        v-for="(item, index) in typeFilters"
        :key="item"
        class="chip"
        :class="{ active: typeIndex === index }"
        @tap="typeIndex = index"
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
        <text class="type">{{ row.log_type }}</text>
        <text class="muted">{{ row.date }}</text>
      </view>
      <text class="name">{{ row.title }}</text>
      <text class="meta"
        >{{ row.class_name }} · {{ row.student_name || "全班" }} ·
        {{ row.photos.length }} 张照片 ·
        {{ row.parent_visible ? "已发家长" : "未发家长" }}</text
      >
    </view>
    <view v-if="loading" class="empty muted">加载中…</view>
    <view v-else-if="!filtered.length" class="empty muted">暂无日志</view>
    <button
      v-if="hasPermission('class_log:create')"
      class="btn-primary fab"
      @tap="openForm"
    >
      记日志
    </button>
  </view>
</template>

<style scoped lang="scss">
.hero .kicker {
  display: block;
  color: #8a96a8;
  font-size: 22rpx;
}
.hero .title {
  display: block;
  margin-top: 8rpx;
  font-size: 34rpx;
  font-weight: 720;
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
  color: #1769e0;
  background: #eaf2ff;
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
.meta,
.type {
  font-size: 22rpx;
}
.type {
  color: #1769e0;
}
.empty {
  margin-top: 48rpx;
  text-align: center;
}
.fab {
  margin-top: 32rpx;
}
</style>
