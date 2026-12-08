<script setup lang="ts">
import { computed, ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import {
  deleteLeadershipMealRecord,
  getLeadershipMealRecords,
  getLeadershipMealTodayStatus,
  type LeadershipMealRecord,
  type LeadershipMealTodayStatus,
  type LeadershipMealType,
} from "@plugins/edu/miniprogram/src/api/eduLeadershipMeal";
import { bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import {
  confirmAction,
  hasPermission,
  showApiError,
} from "@/utils/permissions";

bootstrapStore();

const rows = ref<LeadershipMealRecord[]>([]);
const status = ref<LeadershipMealTodayStatus | null>(null);
const loading = ref(false);
const serviceDate = ref("");
const mealType = ref<"" | LeadershipMealType>("");
const canCreate = computed(() => hasPermission("leadership_meal:create"));
const canDelete = computed(() => hasPermission("leadership_meal:delete"));

async function load() {
  if (!hasPermission("leadership_meal:create") || !hasPermission("leadership_meal:list")) {
    uni.showToast({ title: "暂无领导陪餐查看权限", icon: "none" });
    setTimeout(() => uni.navigateBack(), 600);
    return;
  }
  loading.value = true;
  try {
    const [records, today] = await Promise.all([
      getLeadershipMealRecords({
        serviceDate: serviceDate.value || undefined,
        mealType: mealType.value || undefined,
      }),
      getLeadershipMealTodayStatus(),
    ]);
    rows.value = records.items;
    status.value = today;
  } catch (error) {
    showApiError(error, "陪餐记录加载失败");
  } finally {
    loading.value = false;
  }
}

onShow(load);

function selectMeal(value: "" | LeadershipMealType) {
  mealType.value = value;
  load();
}

function changeDate(event: { detail: { value: string } }) {
  serviceDate.value = event.detail.value;
  load();
}

function clearDate() {
  serviceDate.value = "";
  load();
}

function openForm() {
  uni.navigateTo({ url: "/pages/leadership-meal/form" });
}

function openDetail(id: string) {
  uni.navigateTo({ url: `/pages/leadership-meal/detail?id=${id}` });
}

async function remove(row: LeadershipMealRecord) {
  if (!canDelete.value) return;
  const confirmed = await confirmAction(
    "删除陪餐记录",
    `确定删除${row.service_date}${row.meal_type_label}的陪餐记录吗？`,
  );
  if (!confirmed) return;
  try {
    await deleteLeadershipMealRecord(row.id);
    uni.showToast({ title: "已删除", icon: "success" });
    await load();
  } catch (error) {
    showApiError(error, "删除失败");
  }
}
</script>

<template>
  <view class="page-shell meal-page">
    <view class="hero">
      <view>
        <text class="hero-kicker">陪餐记录</text>
        <text class="hero-title">领导陪餐</text>
        <text class="hero-desc">午、晚餐现场拍照上报留痕</text>
      </view>
      <button v-if="canCreate" class="hero-button" @tap="openForm">新增</button>
    </view>

    <view class="today-card">
      <text class="section-title">今日上报</text>
      <view class="today-items">
        <view class="today-item">
          <text>午餐</text>
          <text :class="status?.lunch_submitted ? 'done' : 'pending'">
            {{ status?.lunch_submitted ? "已上报" : "待上报" }}
          </text>
        </view>
        <view class="today-item">
          <text>晚餐</text>
          <text :class="status?.dinner_submitted ? 'done' : 'pending'">
            {{ status?.dinner_submitted ? "已上报" : "待上报" }}
          </text>
        </view>
      </view>
    </view>

    <view class="filters">
      <picker mode="date" :value="serviceDate" @change="changeDate">
        <view class="filter-chip">{{ serviceDate || "选择日期" }}</view>
      </picker>
      <view v-if="serviceDate" class="filter-chip muted" @tap="clearDate">清除</view>
      <view
        v-for="item in [
          { value: '', label: '全部餐次' },
          { value: 'lunch', label: '午餐' },
          { value: 'dinner', label: '晚餐' },
        ]"
        :key="item.value"
        class="filter-chip"
        :class="{ active: mealType === item.value }"
        @tap="selectMeal(item.value as '' | LeadershipMealType)"
      >
        {{ item.label }}
      </view>
    </view>

    <view v-if="loading" class="empty">正在加载...</view>
    <view v-else-if="!rows.length" class="empty">
      <text class="empty-title">暂无陪餐记录</text>
      <text>完成现场陪餐后，请及时拍照上报。</text>
    </view>
    <view
      v-for="row in rows"
      v-else
      :key="row.id"
      class="record-card pressable"
      @tap="openDetail(row.id)"
    >
      <view class="record-head">
        <view>
          <text class="record-date">{{ row.service_date }}</text>
          <text class="meal-badge">{{ row.meal_type_label }}</text>
        </view>
        <text class="arrow">›</text>
      </view>
      <text class="record-leader">{{ row.leader_names }}</text>
      <text class="record-food">{{ row.food_names_snapshot || "食品未记录" }}</text>
      <view class="record-foot">
        <text>{{ row.reporter_name }} · {{ row.submitted_at }}</text>
        <text>{{ row.photos.length }}张照片</text>
      </view>
      <button
        v-if="canDelete && row.can_delete"
        class="delete-button"
        size="mini"
        @tap.stop="remove(row)"
      >
        删除
      </button>
    </view>
  </view>
</template>

<style scoped lang="scss">
.meal-page { padding-bottom: 48rpx; }
.hero { display:flex; align-items:center; justify-content:space-between; padding:32rpx; color:#fff; background:linear-gradient(135deg,#1769e0,#174ea6); border-radius:28rpx; }
.hero-kicker,.hero-title,.hero-desc { display:block; }
.hero-kicker { font-size:20rpx; opacity:.75; }
.hero-title { margin-top:6rpx; font-size:38rpx; font-weight:700; }
.hero-desc { margin-top:8rpx; font-size:22rpx; opacity:.82; }
.hero-button { margin:0; padding:0 28rpx; color:#1769e0; background:#fff; font-size:24rpx; line-height:64rpx; border-radius:32rpx; }
.today-card,.record-card,.empty { margin-top:20rpx; padding:28rpx; background:#fff; border-radius:24rpx; }
.section-title { display:block; font-size:28rpx; font-weight:700; }
.today-items { display:flex; gap:18rpx; margin-top:20rpx; }
.today-item { display:flex; flex:1; justify-content:space-between; padding:20rpx; background:#f6f8fb; border-radius:16rpx; font-size:24rpx; }
.done { color:#15945f; font-weight:700; }
.pending { color:#d97706; font-weight:700; }
.filters { display:flex; flex-wrap:wrap; gap:12rpx; margin-top:20rpx; }
.filter-chip { padding:14rpx 20rpx; color:#536176; background:#fff; border:2rpx solid #e5eaf1; border-radius:30rpx; font-size:22rpx; }
.filter-chip.active { color:#1769e0; border-color:#1769e0; background:#eef5ff; }
.filter-chip.muted { color:#8a94a6; }
.empty { color:#8a94a6; text-align:center; font-size:23rpx; }
.empty-title { display:block; margin-bottom:8rpx; color:#374151; font-size:28rpx; font-weight:700; }
.record-head,.record-foot { display:flex; align-items:center; justify-content:space-between; }
.record-date { font-size:28rpx; font-weight:700; }
.meal-badge { margin-left:14rpx; padding:5rpx 12rpx; color:#1769e0; background:#eef5ff; border-radius:16rpx; font-size:20rpx; }
.arrow { color:#9aa5b4; font-size:40rpx; }
.record-leader { display:block; margin-top:18rpx; font-size:28rpx; font-weight:600; }
.record-food { display:block; margin-top:8rpx; color:#607086; font-size:23rpx; white-space:pre-wrap; }
.record-foot { margin-top:20rpx; padding-top:18rpx; color:#8a94a6; border-top:1rpx solid #edf0f4; font-size:20rpx; }
.delete-button { margin:18rpx 0 0 auto; color:#c83e3e; background:#fff3f3; border:0; }
</style>

