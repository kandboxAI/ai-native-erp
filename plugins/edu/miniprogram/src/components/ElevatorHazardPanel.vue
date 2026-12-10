<script setup lang="ts">
import { onMounted, ref } from "vue";
import { appStore } from "@/store/app";
import { fileUrl } from "@plugins/edu/miniprogram/src/api/eduFile";
import {
  getElevatorHazard,
  getElevatorHazards,
  type ElevatorHazard,
} from "@plugins/edu/miniprogram/src/api/eduPatrol";
const rows = ref<ElevatorHazard[]>([]),
  total = ref(0),
  page = ref(1),
  loading = ref(false);
const detail = ref<ElevatorHazard>(),
  error = ref(""),
  mine = ref(false),
  riskIndex = ref(0);
const risks = ["全部等级", "待核定", "一般", "较大", "重大"],
  riskCodes = ["", "unassessed", "general", "larger", "major"];
let sequence = 0;
async function load(reset = false) {
  if (loading.value && !reset) return;
  const request = ++sequence;
  if (reset) {
    page.value = 1;
    rows.value = [];
  }
  loading.value = true;
  error.value = "";
  const requestedPage = page.value;
  try {
    const userId = appStore.state.account?.userId;
    if (mine.value && !userId)
      throw new Error("请重新登录后查看本人发现的隐患");
    const data = await getElevatorHazards({
      page: requestedPage,
      page_size: 20,
      risk_level_code: riskCodes[riskIndex.value] || undefined,
      discoverer_user_id: mine.value ? userId : undefined,
    });
    if (request !== sequence) return;
    rows.value =
      requestedPage === 1 ? data.list : [...rows.value, ...data.list];
    total.value = data.total;
  } catch (failure) {
    if (request === sequence) {
      error.value = failure instanceof Error ? failure.message : "加载失败";
      if (requestedPage > 1) page.value--;
    }
  } finally {
    if (request === sequence) loading.value = false;
  }
}
async function more() {
  if (loading.value) return;
  page.value++;
  await load();
}
async function open(row: ElevatorHazard) {
  try {
    detail.value = await getElevatorHazard(row.id);
  } catch (failure) {
    uni.showToast({
      title: failure instanceof Error ? failure.message : "加载失败",
      icon: "none",
    });
  }
}
function preview(photos: { url: string }[], url: string) {
  uni.previewImage({
    urls: photos.map((photo) => fileUrl(photo.url)),
    current: fileUrl(url),
  });
}
onMounted(() => load());
</script>
<template>
  <template v-if="!detail">
    <view class="filters">
      <switch
        :checked="mine"
        @change="
          mine = $event.detail.value;
          load(true);
        "
      /><text>只看我发现</text>
      <picker
        :range="risks"
        :value="riskIndex"
        @change="
          riskIndex = Number($event.detail.value);
          load(true);
        "
        ><text>{{ risks[riskIndex] }}　›</text></picker
      >
    </view>
    <text v-if="error" class="line" @click="load(true)"
      >{{ error }}，点击重试</text
    >
    <view v-for="row in rows" :key="row.id" class="card" @click="open(row)">
      <text class="title"
        >{{ row.elevator_name }} · {{ row.risk_level_label }}</text
      >
      <text class="line">{{ row.description }}</text>
      <text class="line"
        >{{ row.discovered_on }}　发现人
        {{ row.discoverer_name || "未记录" }}</text
      >
    </view>
    <text v-if="!rows.length && !loading && !error" class="line"
      >暂无符合条件的隐患</text
    >
    <button v-if="rows.length < total" :loading="loading" @click="more">
      加载更多
    </button>
  </template>
  <template v-else>
    <button @click="detail = undefined">返回隐患列表</button>
    <view class="card">
      <text class="title"
        >{{ detail.elevator_name }} · {{ detail.risk_level_label }}</text
      >
      <text class="line">{{ detail.description }}</text>
      <text class="line">发现日期 {{ detail.discovered_on }}</text>
      <text class="line">发现人 {{ detail.discoverer_name || "未记录" }}</text>
      <text class="line">登记时间 {{ detail.created_at }}</text>
      <text class="line">整改及复查信息在导出表格上人工填写。</text>
    </view>
    <view
      v-for="source in detail.sources"
      :key="source.record_id + source.item_name"
      class="card"
    >
      <text class="title"
        >{{
          { daily: "日管控", weekly: "周排查", monthly: "月调度" }[
            source.inspection_type_code
          ]
        }}
        · {{ source.item_name }}</text
      >
      <text class="line">{{ source.inspection_date }}</text>
      <image
        v-for="photo in source.photos"
        :key="photo.id"
        :src="fileUrl(photo.url)"
        mode="aspectFill"
        @tap="preview(source.photos, photo.url)"
      />
    </view>
    <view v-if="detail.events?.length" class="card">
      <view v-for="event in detail.events" :key="event.id" class="event">
        <text class="line">{{ event.created_at }}　{{ event.actor_name }}</text>
        <text class="line">{{ event.note }}</text>
      </view>
    </view>
  </template>
</template>
<style scoped>
.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 16rpx;
  align-items: center;
  margin: 20rpx 0;
}
.filters picker {
  margin-left: auto;
}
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
  font-size: 23rpx;
  margin: 14rpx 0;
  white-space: pre-wrap;
  word-break: break-all;
  color: #5c6c82;
}
.event {
  padding-bottom: 20rpx;
  border-bottom: 1rpx solid #e6edf3;
}
image {
  width: 150rpx;
  height: 150rpx;
  margin: 10rpx;
  border-radius: 12rpx;
}
</style>
