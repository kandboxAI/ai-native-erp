<script setup lang="ts">
import { onMounted, ref } from "vue";
import {
  getElevatorCycle,
  type ElevatorCycle,
} from "@plugins/edu/miniprogram/src/api/eduPatrol";
import { fileUrl } from "@plugins/edu/miniprogram/src/api/eduFile";
const props = defineProps<{ id: string }>();
const row = ref<ElevatorCycle>(),
  loading = ref(true),
  error = ref("");
async function load() {
  loading.value = true;
  try {
    row.value = await getElevatorCycle(props.id);
    error.value = "";
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : "加载失败";
  } finally {
    loading.value = false;
  }
}
function preview(photos: { url: string }[], url: string) {
  uni.previewImage({
    urls: photos.map((photo) => fileUrl(photo.url)),
    current: fileUrl(url),
  });
}
onMounted(load);
</script>
<template>
  <view v-if="loading">正在加载…</view
  ><view v-else-if="error" @click="load">{{ error }}，点击重试</view>
  <template v-else-if="row">
    <view class="card"
      ><text class="title"
        >{{ row.elevator_name }} · {{ row.inspection_type_label }}</text
      ><text class="line">{{ row.status_label }}</text
      ><text class="line">检查日期 {{ row.inspection_date }}</text
      ><text class="line"
        >周期 {{ row.period_start }} 至 {{ row.period_end }}</text
      ><text class="line"
        >检查人 {{ row.inspector_name }}　复核人
        {{ row.reviewer_name || "" }}</text
      ><text v-if="row.backfill_reason" class="line"
        >补录原因 {{ row.backfill_reason }}</text
      ></view
    >
    <view class="card"
      ><view v-for="item in row.items" :key="item.item_key" class="item"
        ><text class="title"
          >{{ item.item_name }} · {{ item.result_label || "未填写" }}</text
        ><text class="line">{{ item.content }}</text
        ><text v-if="item.issue_description" class="line"
          >问题 {{ item.issue_description }}</text
        ><text v-if="item.action_taken" class="line"
          >措施 {{ item.action_taken }}</text
        ><text v-if="item.remark" class="line"
          >备注 {{ item.remark }}</text
        ></view
      ></view
    >
    <view class="card"
      ><view v-for="event in row.events" :key="event.id" class="item"
        ><text class="line">{{ event.created_at }}　{{ event.actor_name }}</text
        ><text class="line">{{ event.note }}</text
        ><image
          v-for="photo in event.photos"
          :key="photo.id"
          :src="fileUrl(photo.url)"
          mode="aspectFill"
          @tap="preview(event.photos, photo.url)" /></view
    ></view>

  </template>
</template>
<style scoped>
.card {
  margin-bottom: 20rpx;
}
.title,
.line {
  display: block;
}
.title {
  font-size: 26rpx;
  font-weight: 600;
}
.line {
  margin-top: 12rpx;
  font-size: 23rpx;
  color: #617087;
  white-space: pre-wrap;
  word-break: break-all;
}
.item {
  padding: 20rpx 0;
  border-bottom: 1rpx solid #e7edf3;
}
image {
  width: 150rpx;
  height: 150rpx;
  margin: 10rpx;
}
</style>
