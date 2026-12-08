<script setup lang="ts">
import { ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  deleteLeadershipMealRecord,
  getLeadershipMealRecord,
  leadershipMealPhotoUrl,
  type LeadershipMealRecord,
} from "@plugins/edu/miniprogram/src/api/eduLeadershipMeal";
import { bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { confirmAction, showApiError } from "@/utils/permissions";

bootstrapStore();

const recordId = ref("");
const record = ref<LeadershipMealRecord | null>(null);
const localPhotos = ref<string[]>([]);
const loading = ref(true);

onLoad((options) => {
  recordId.value = String(options?.id || "");
  load();
});

async function load() {
  if (!recordId.value) {
    uni.showToast({ title: "记录ID缺失", icon: "none" });
    return;
  }
  loading.value = true;
  try {
    record.value = await getLeadershipMealRecord(recordId.value);
    localPhotos.value = record.value.photos.map(leadershipMealPhotoUrl);
  } catch (error) {
    showApiError(error, "详情加载失败");
  } finally {
    loading.value = false;
  }
}

function preview(index: number) {
  uni.previewImage({ current: localPhotos.value[index], urls: localPhotos.value });
}

async function remove() {
  if (!record.value?.can_delete) return;
  const confirmed = await confirmAction(
    "删除陪餐记录",
    "删除后普通用户将无法查看该记录，是否继续？",
  );
  if (!confirmed) return;
  try {
    await deleteLeadershipMealRecord(record.value.id);
    uni.showToast({ title: "已删除", icon: "success" });
    setTimeout(() => uni.navigateBack(), 400);
  } catch (error) {
    showApiError(error, "删除失败");
  }
}
</script>

<template>
  <view class="page-shell detail-page">
    <view v-if="loading" class="empty">正在加载...</view>
    <template v-else-if="record">
      <view class="summary-card">
        <view>
          <text class="date">{{ record.service_date }}</text>
          <text class="meal">{{ record.meal_type_label }}</text>
        </view>
        <text class="submitted">{{ record.submitted_at }}</text>
      </view>
      <view class="card">
        <view class="row"><text class="label">陪餐领导</text><text class="value">{{ record.leader_names }}</text></view>
        <view class="block"><text class="label">陪餐食品</text><text class="paragraph">{{ record.food_names_snapshot || "未记录" }}</text></view>
        <view class="block"><text class="label">陪餐情况</text><text class="paragraph">{{ record.dining_summary }}</text></view>
        <view class="block"><text class="label">发现的问题</text><text class="paragraph">{{ record.issues || "未发现问题" }}</text></view>
      </view>
      <view class="card">
        <text class="section-title">现场照片</text>
        <view v-if="localPhotos.length" class="photo-grid">
          <image v-for="(src, index) in localPhotos" :key="src" :src="src" class="photo" mode="aspectFill" @tap="preview(index)" />
        </view>
        <text v-else class="photo-loading">照片加载失败，请稍后重试</text>
      </view>
      <view class="card audit">
        <text class="section-title">上报留痕</text>
        <view class="row"><text class="label">填报人</text><text class="value">{{ record.reporter_name }}</text></view>
        <view class="row"><text class="label">提交时间</text><text class="value">{{ record.submitted_at }}</text></view>
      </view>
      <button v-if="record.can_delete" class="delete" @tap="remove">管理员删除记录</button>
    </template>
  </view>
</template>

<style scoped lang="scss">
.detail-page { padding-bottom:48rpx; }
.summary-card { display:flex; align-items:center; justify-content:space-between; padding:30rpx; color:#fff; background:linear-gradient(135deg,#1769e0,#174ea6); border-radius:24rpx; }
.date { font-size:34rpx; font-weight:700; }
.meal { margin-left:14rpx; padding:5rpx 12rpx; color:#1769e0; background:#fff; border-radius:16rpx; font-size:20rpx; }
.submitted { font-size:20rpx; opacity:.8; }
.card,.empty { margin-top:20rpx; padding:28rpx; background:#fff; border-radius:24rpx; }
.row { display:flex; justify-content:space-between; gap:24rpx; padding:18rpx 0; border-bottom:1rpx solid #edf0f4; }
.row:last-child { border-bottom:0; }
.label { flex-shrink:0; color:#7a8699; font-size:23rpx; }
.value { color:#273449; font-size:25rpx; text-align:right; }
.block { padding:20rpx 0; border-bottom:1rpx solid #edf0f4; }
.block:last-child { border-bottom:0; }
.paragraph { display:block; margin-top:12rpx; color:#273449; font-size:25rpx; line-height:1.65; white-space:pre-wrap; }
.section-title { display:block; margin-bottom:20rpx; font-size:28rpx; font-weight:700; }
.photo-grid { display:flex; flex-wrap:wrap; gap:16rpx; }
.photo { width:200rpx; height:200rpx; border-radius:16rpx; }
.photo-loading,.empty { display:block; color:#8a94a6; text-align:center; font-size:23rpx; }
.audit .row { padding:14rpx 0; }
.delete { margin-top:28rpx; color:#c83e3e; background:#fff3f3; border:0; }
</style>

