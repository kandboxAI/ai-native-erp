<script setup lang="ts">
import { ref } from "vue";
import { onLoad, onShow, onReachBottom } from "@dcloudio/uni-app";
import StatusBadge from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/StatusBadge.vue";
import {
  listPhoneBatches,
  sessionLabel,
  statusLabel,
  type PhoneBatch,
} from "@plugins/edu/miniprogram/src/api/eduStudentPhone";
import { hasPermission, showApiError } from "@/utils/permissions";
import { dateKey } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";
const keyword = ref("");
const classId = ref("");
const date = ref("");
onLoad(options => {
  classId.value = String(options?.class_id || "");
  date.value = String(options?.date || (classId.value ? dateKey() : ""));
});
const statusFilter = ref("全部");
const batches = ref<PhoneBatch[]>([]);
const loading = ref(false),
  total = ref(0),
  page = ref(1);
async function load(reset = false) {
  if (loading.value || !hasPermission("phone:list")) return;
  if (reset) page.value = 1;
  loading.value = true;
  try {
    const data = await listPhoneBatches({
      page: page.value,
      page_size: 20,
      keyword: keyword.value,
      class_id: classId.value || undefined,
      date: date.value || undefined,
      status: { 进行中: "active", 已结束: "closed" }[statusFilter.value],
    });
    batches.value = reset ? data.items : [...batches.value, ...data.items];
    total.value = data.total;
    page.value += 1;
  } catch (error) {
    showApiError(error);
  } finally {
    loading.value = false;
  }
}
onShow(() => load(true));
onReachBottom(() => {
  if (batches.value.length < total.value) load();
});
function selectStatus(value: string) {
  statusFilter.value = value;
  load(true);
}
function openBatch(batch: PhoneBatch) {
  if (batch.is_empty || !hasPermission("phone:detail")) return;
  uni.navigateTo({ url: `/pages/phone/index?id=${batch.id}` });
}
</script>

<template>
  <view class="page-shell records-page">
    <view class="card">
      <view class="row between">
        <text class="title-md">批次记录</text>
        <text class="muted text-sm">{{ total }} 条</text>
      </view>
      <input
        v-model="keyword"
        class="input"
        placeholder="搜索批次 / 班级 / 班主任"
        confirm-type="search"
        @confirm="load(true)"
      />
      <view class="row">
        <picker mode="date" :value="date" :disabled="loading" @change="date = String($event.detail.value); load(true)">
          <view class="input">{{ date || '选择日期' }}</view>
        </picker>
        <button v-if="date" size="mini" :disabled="loading" @tap="date = ''; load(true)">查看全部日期</button>
      </view>
      <view class="session">
        <text
          v-for="item in ['全部', '进行中', '已结束'] as const"
          :key="item"
          :class="{ active: statusFilter === item }"
          @tap="selectStatus(item)"
          >{{ item }}</text
        >
      </view>
    </view>

    <view v-if="batches.length">
      <view
        v-for="item in batches"
        :key="item.id"
        class="card batch pressable"
        @tap="openBatch(item)"
      >
        <view class="row between">
          <text class="strong">{{ item.class_name }}</text>
          <StatusBadge :status="statusLabel(item.status)" />
        </view>
        <text class="hint"
          >{{ item.date }} · {{ sessionLabel(item.session) }}收手机 ·
          {{ item.is_empty ? '0 人' : progressText(item) }} · {{ item.teacher }}</text
        >
        <text class="hint hint—2">
        备注：应缴 {{ item.expected_count }} 人 · 实缴 {{ item.collected_count }} 人</text>
        <text v-if="item.remark" class="remark">{{ item.remark }}</text>
      </view>
    </view>
    <view v-else class="empty-state">
      <view class="empty-icon">◇</view>
      <text>暂无收发批次</text>
    </view>
  </view>
</template>

<style scoped lang="scss">
.records-page {
  padding-bottom: 48rpx;
}
.card {
  margin-top: 0;
}
.card + .card,
.batch {
  margin-top: 16rpx;
}
.input {
  margin: 16rpx 0 12rpx;
}
.session {
  display: flex;
  gap: 12rpx;
}
.session text {
  flex: 1;
  padding: 16rpx 0;
  color: #607086;
  background: #eef1f5;
  border-radius: 14rpx;
  text-align: center;
  font-size: 24rpx;
}
.session text.active {
  color: #1a4f8b;
  background: #e8f1fb;
  font-weight: 650;
}
.strong {
  font-size: 28rpx;
  font-weight: 700;
}
.hint {
  display: block;
  margin-top: 10rpx;
  color: #8b95a4;
  font-size: 20rpx;
}
.hint—2{
  font-size:13rpx
}
.remark {
  display: block;
  margin-top: 8rpx;
  color: #657187;
  font-size: 21rpx;
}
</style>
