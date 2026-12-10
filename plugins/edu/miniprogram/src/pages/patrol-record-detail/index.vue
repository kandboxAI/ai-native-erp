<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import ElevatorCycleDetail from "@plugins/edu/miniprogram/src/components/ElevatorCycleDetail.vue";
import {
  getMyPatrolRecord,
  patrolPhotoUrls,
  type PatrolRecord,
} from "@plugins/edu/miniprogram/src/api/eduPatrol";

const loading = ref(true);
const cycleId = ref("");
const record = ref<PatrolRecord | null>(null);
const photoPaths = computed(() =>
  record.value ? patrolPhotoUrls(record.value) : [],
);

onLoad(async (options) => {
  const id = String(options?.id || "");
  if (options?.cycle === "1" && id) { cycleId.value = id; loading.value = false; return; }
  if (!id) {
    loading.value = false;
    return;
  }
  try {
    record.value = await getMyPatrolRecord(id, options?.student === "1");
  } catch (error) {
    uni.showToast({
      title: error instanceof Error ? error.message : "巡查记录加载失败",
      icon: "none",
    });
  } finally {
    loading.value = false;
  }
});

function preview(index: number) {
  const current = photoPaths.value[index];
  if (current) uni.previewImage({ urls: photoPaths.value, current });
}
</script>

<template>
  <view class="page-shell detail-page">
    <ElevatorCycleDetail v-if="cycleId" :id="cycleId" />
    <view v-else-if="loading" class="empty">正在加载…</view>
    <view v-else-if="!record" class="empty">巡查记录不存在</view>
    <template v-else>
      <view class="card summary">
        <view class="row between"
          ><text class="point">{{ record.point_name }}</text
          ><text
            class="result"
            :class="{ danger: record.result_code === 'abnormal' }"
            >{{ record.elevator?.voided_at ? "已作废" : record.result_label }}</text
          ></view
        >
        <text class="time">{{ record.checked_at }}</text>
      </view>
      <view class="card details">
        <view
          ><text>巡查人员</text><text>{{ record.inspector_name }}</text></view
        >
        <view
          ><text>所属部门</text
          ><text>{{ record.department_name || "—" }}</text></view
        >
        <view
          ><text>定位状态</text
          ><text :class="{ warning: record.range_status_code === 'outside' }">{{
            record.range_status_label
          }}</text></view
        >
        <view
          ><text>打卡距离</text><text>{{ record.distance_m }} 米</text></view
        >
        <view
          ><text>定位精度</text
          ><text>{{
            record.location_accuracy_m == null
              ? "—"
              : `${record.location_accuracy_m} 米`
          }}</text></view
        >
        <view
          ><text>经纬度</text
          ><text>{{ record.latitude }}, {{ record.longitude }}</text></view
        >
        <view
          ><text>情况说明</text><text>{{ record.remark || "—" }}</text></view
        >
        <view v-if="record.range_status_code === 'outside'"
          ><text>范围外原因</text
          ><text>{{ record.outside_reason || "—" }}</text></view
        >
      </view>
      <view v-if="record.elevator" class="card details">
        <text class="heading">电梯日管控</text>
        <view><text>电梯</text><text>{{ record.elevator.elevator_name }}</text></view>
        <view><text>检查日期</text><text>{{ record.elevator.inspection_date }}</text></view>
        <view v-for="item in record.elevator.items" :key="item.item_key">
          <text>{{ item.item_name }}</text><text>{{ item.result_label }}</text>
        </view>
        <view v-if="record.elevator.handling_result"><text>处理结果</text><text>{{ record.elevator.handling_result }}</text></view>
        <view v-if="record.elevator.backfill_reason"><text>补录原因</text><text>{{ record.elevator.backfill_reason }}</text></view>
        <view v-if="record.elevator.voided_at"><text>作废原因</text><text>{{ record.elevator.void_reason }}</text></view>
      </view>
      <view class="card photo-card">
        <text class="heading">现场照片（{{ photoPaths.length }}）</text>
        <view v-if="photoPaths.length" class="photo-grid">
          <image
            v-for="(path, index) in photoPaths"
            :key="path"
            :src="path"
            mode="aspectFill"
            @tap="preview(index)"
          />
        </view>
        <view v-else class="photo-empty">暂无现场照片</view>
      </view>
    </template>
  </view>
</template>

<style scoped lang="scss">
.detail-page {
  padding-bottom: 36rpx;
}
.empty {
  padding: 120rpx 0;
  color: #8a96a6;
  text-align: center;
}
.point {
  font-size: 29rpx;
  font-weight: 750;
}
.result {
  padding: 6rpx 14rpx;
  color: #13794c;
  background: #e7f8ef;
  border-radius: 99rpx;
  font-size: 19rpx;
}
.result.danger {
  color: #bd2938;
  background: #fff0f1;
}
.time {
  display: block;
  margin-top: 12rpx;
  color: #6b798c;
  font-size: 21rpx;
}
.details {
  margin-top: 18rpx;
}
.details > view {
  display: flex;
  justify-content: space-between;
  gap: 24rpx;
  padding: 18rpx 0;
  border-bottom: 1rpx solid #edf0f4;
  font-size: 21rpx;
}
.details > view:last-child {
  border-bottom: 0;
}
.details > view > text:first-child {
  flex: 0 0 130rpx;
  color: #8390a1;
}
.details > view > text:last-child {
  color: #2e3b4c;
  text-align: right;
  word-break: break-all;
}
.warning {
  color: #b56d08 !important;
}
.photo-card {
  margin-top: 18rpx;
}
.heading {
  display: block;
  margin-bottom: 16rpx;
  font-size: 25rpx;
  font-weight: 700;
}
.photo-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 14rpx;
}
.photo-grid image,
.photo-empty {
  width: 190rpx;
  height: 190rpx;
  border-radius: 18rpx;
}
.photo-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  color: #98a2af;
  background: #f3f6f9;
}
</style>
