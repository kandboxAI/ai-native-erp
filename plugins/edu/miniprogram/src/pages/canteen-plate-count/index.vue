<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { onHide, onShow, onUnload } from "@dcloudio/uni-app";
import {
  getPlateCountDay, savePlateCount,
  type PlateCountDay, type PlateMeal,
} from "@plugins/edu/miniprogram/src/api/eduCanteenPlateCount";
import { bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { confirmAction, hasPermission, showApiError } from "@/utils/permissions";
import { ApiError } from "@/api/client";

bootstrapStore();

// 与后端一致，按北京时间确定业务日期，不受设备所在时区影响。
function todayInShanghai() {
  return new Date(Date.now() + 8 * 60 * 60 * 1000).toISOString().slice(0, 10);
}
const today = ref(todayInShanghai());
const selectedDate = ref(today.value);
const day = ref<PlateCountDay | null>(null);
const drafts = reactive<Record<PlateMeal, string>>({ breakfast: "", lunch: "", dinner: "" });
const meals: Array<{ key: PlateMeal; label: string }> = [
  { key: "breakfast", label: "早餐" },
  { key: "lunch", label: "午餐" },
  { key: "dinner", label: "晚餐" },
];
const loading = ref(false);
const saving = ref<PlateMeal | null>(null);
const errorText = ref("");
const canView = computed(() => hasPermission("canteen_plate_count:list"));
const canWrite = computed(() => hasPermission("canteen_plate_count:update"));
const isToday = computed(() => selectedDate.value === today.value);
const canEdit = computed(() => canWrite.value && isToday.value && day.value?.is_editable === true);
const archived = computed(() => selectedDate.value < today.value || day.value?.is_archived === true);
const displayDate = computed(() => `${Number(selectedDate.value.slice(5, 7))}月${Number(selectedDate.value.slice(8))}日`);
const busy = computed(() => loading.value || saving.value !== null);
const ready = computed(() => day.value?.service_date === selectedDate.value && !errorText.value);
const recordFor = (key: PlateMeal) => day.value?.records.find(row => row.meal_type_code === key);
const isDirty = () => meals.some(({ key }) => drafts[key] !== String(recordFor(key)?.plate_count ?? ""));

async function load() {
  if (!canView.value) return;
  loading.value = true;
  errorText.value = "";
  try {
    day.value = await getPlateCountDay(selectedDate.value);
    for (const { key } of meals) drafts[key] = String(recordFor(key)?.plate_count ?? "");
  } catch (error) {
    day.value = null;
    errorText.value = error instanceof Error ? error.message : "点盘记录加载失败";
  } finally {
    loading.value = false;
  }
}

let midnightTimer: ReturnType<typeof setTimeout> | undefined;
function stopMidnightTimer() {
  if (midnightTimer) clearTimeout(midnightTimer);
  midnightTimer = undefined;
}
function updateToday() {
  stopMidnightTimer();
  today.value = todayInShanghai();
  const nextMidnight = Date.parse(`${today.value}T00:00:00+08:00`) + 86400000;
  midnightTimer = setTimeout(updateToday, Math.max(100, nextMidnight - Date.now() + 100));
}
onHide(stopMidnightTimer);
onUnload(stopMidnightTimer);
onShow(() => {
  updateToday();
  if (!busy.value && !isDirty()) void load();
});

async function selectDate(value: string) {
  if (busy.value || value === selectedDate.value) return;
  if (isDirty() && !await confirmAction("切换日期", "有尚未保存的盘数，切换日期将放弃这些修改，是否继续？")) return;
  selectedDate.value = value;
  await load();
}

async function save(key: PlateMeal) {
  today.value = todayInShanghai();
  if (busy.value || !ready.value || !canEdit.value) return;
  const value = drafts[key].trim();
  if (!/^\d+$/.test(value) || Number(value) > 1_000_000) {
    uni.showToast({ title: "请填写0至1000000的整数盘数", icon: "none" });
    return;
  }
  saving.value = key;
  try {
    const saved = await savePlateCount({
      service_date: selectedDate.value, meal_type_code: key,
      plate_count: Number(value), expected_revision: recordFor(key)?.revision ?? 0,
    });
    // 只更新已保存餐次，保留其他餐次尚未保存的输入。
    const records = [...(day.value?.records || []).filter(row => row.meal_type_code !== key), saved];
    day.value = {
      ...day.value!, records, reported_meals: records.length,
      total_count: records.reduce((sum, row) => sum + row.plate_count, 0),
    };
    drafts[key] = String(saved.plate_count);
    uni.showToast({ title: "已保存", icon: "success" });
  } catch (error) {
    if (error instanceof ApiError && error.statusCode === 409) {
      errorText.value = "本餐记录已变化，请刷新记录后重新填写。";
    }
    if (error instanceof ApiError && error.statusCode === 403 && !isToday.value) {
      errorText.value = "日期已变更，历史记录已归档，请切换到今天填报。";
    }
    showApiError(error, "保存失败");
  } finally {
    saving.value = null;
  }
}

async function refresh() {
  if (busy.value) return;
  if (isDirty() && !await confirmAction("刷新记录", "刷新会放弃尚未保存的修改，是否继续？")) return;
  await load();
}
</script>

<template>
  <view class="page-shell plate-page">
    <view class="page-heading">
      <text class="heading-title">每日就餐登记</text>
      <text class="heading-note">餐后点盘 · 一盘计一人次</text>
    </view>
    <view v-if="!canView" class="plate-card empty">暂无食堂点盘查看权限，请联系管理员</view>
    <template v-else>
      <view class="date-bar">
        <picker mode="date" :value="selectedDate" :end="today" :disabled="busy" @change="selectDate($event.detail.value)">
          <view class="date-picker"><text class="calendar-icon">日</text><text>{{ selectedDate }}</text></view>
        </picker>
        <view class="date-actions">
          <button v-if="!isToday" class="text-button" :disabled="busy" @tap="selectDate(today)">回到今天</button>
          <button class="refresh-button" aria-label="刷新记录" :disabled="busy" @tap="refresh">↻</button>
        </view>
      </view>
      <view v-if="errorText" class="plate-card error">
        <text>{{ errorText }}</text>
        <button size="mini" :disabled="busy" @tap="refresh">重新加载</button>
      </view>
      <view v-if="loading" class="plate-card empty">正在加载点盘记录…</view>
      <template v-else-if="ready && day">
        <view class="summary-card">
          <view class="summary-heading"><text>{{ isToday ? '今日' : displayDate }}就餐人次</text><text class="progress-badge">已报 {{ day.reported_meals }}/3 餐</text></view>
          <view v-if="day.reported_meals > 0" class="summary-value"><text class="total-number">{{ day.total_count.toLocaleString() }}</text><text class="unit">人次</text></view>
          <view v-else class="summary-value"><text class="summary-empty">当日尚未填报</text></view>
          <view class="meal-progress">
            <view v-for="meal in meals" :key="meal.key" :class="['progress-item', { done: recordFor(meal.key) }]">
              <text>{{ recordFor(meal.key) ? '✓' : '·' }}</text><text>{{ meal.label }}</text>
            </view>
          </view>
        </view>
        <view v-if="archived" class="archive-notice"><text class="archive-mark">已归档</text><text>历史盘数仅供查看，不可补报或修改</text></view>
        <view class="plate-card meal-card">
          <view class="section-heading"><text class="section-title">{{ canEdit ? '填写餐次盘数' : '餐次记录' }}</text><text class="muted">单位：盘</text></view>
          <view v-for="meal in meals" :key="meal.key" class="meal-row">
            <view class="meal-heading">
              <view class="meal-name"><text :class="['meal-icon', meal.key]">{{ meal.key === 'breakfast' ? '早' : meal.key === 'lunch' ? '午' : '晚' }}</text><text class="meal-label">{{ meal.label }}</text></view>
              <text v-if="canEdit" :class="recordFor(meal.key) ? 'reported' : 'pending'">{{ recordFor(meal.key) ? '已填报' : '未填报' }}</text>
              <view v-else-if="recordFor(meal.key)" class="meal-readonly"><text>{{ recordFor(meal.key)!.plate_count }}</text><text class="muted">盘</text></view>
              <text v-else class="pending">未填报</text>
            </view>
            <view v-if="canEdit" class="meal-editor">
              <view class="count-input">
                <input v-model="drafts[meal.key]" type="number" :maxlength="7" :disabled="busy" :aria-label="`${meal.label}盘子总数`" placeholder="输入盘数" />
                <text>盘</text>
              </view>
              <button class="save-button" :loading="saving === meal.key" :disabled="busy" @tap="save(meal.key)">{{ recordFor(meal.key) ? '保存修改' : '保存' }}</button>
            </view>
          </view>
          <text class="entry-note">{{ archived ? '记录按供餐日期自动归档保留。' : canWrite ? '仅当天可填报或修改，次日自动归档。' : '当前为只读模式，填报需由管理员授予权限。' }}</text>
        </view>
        <text class="scope-note">按所属组织统计 · 未填报不计入合计 · 跨餐不去重</text>
      </template>
    </template>
  </view>
</template>

<style scoped>
.plate-page { padding: 28rpx 28rpx 48rpx; color: #24354b; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }
.page-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 12rpx; margin-bottom: 24rpx; }
.heading-title { font-size: 32rpx; font-weight: 700; }
.heading-note { color: #77879a; font-size: 22rpx; }
.plate-card { margin-top: 20rpx; padding: 28rpx; background: #fff; border: 1rpx solid #e8edf3; border-radius: 24rpx; }
.date-bar, .date-picker, .date-actions { display: flex; align-items: center; }
.date-bar { justify-content: space-between; gap: 12rpx; margin-bottom: 22rpx; }
.date-picker { gap: 12rpx; font-size: 27rpx; font-weight: 600; }
.calendar-icon { padding: 4rpx 8rpx; border: 2rpx solid #cad5e2; border-top-width: 6rpx; border-radius: 6rpx; color: #708299; font-size: 18rpx; line-height: 22rpx; }
.date-actions { gap: 14rpx; }
.text-button, .refresh-button { margin: 0; padding: 0; background: transparent; color: #3970a1; font-size: 23rpx; line-height: 56rpx; }
.text-button[disabled] { color: #9aa9b9; background: transparent; }
.refresh-button { width: 56rpx; color: #5c7189; font-size: 38rpx; }
button::after { border: 0; }
.summary-card { padding: 28rpx 32rpx; color: #fff; background: #165f78; border-radius: 24rpx; }
.summary-heading { display: flex; align-items: center; justify-content: space-between; gap: 12rpx; color: #dcecf1; font-size: 25rpx; }
.progress-badge { padding: 8rpx 14rpx; border-radius: 12rpx; background: #ffffff1a; font-size: 21rpx; }
.summary-value { display: flex; align-items: baseline; gap: 12rpx; margin: 10rpx 0 18rpx; }
.total-number { font-size: 68rpx; line-height: 1.2; font-weight: 700; font-variant-numeric: tabular-nums; }
.summary-empty { padding: 8rpx 0; font-size: 34rpx; line-height: 1.6; font-weight: 600; }
.unit { color: #dcecf1; font-size: 24rpx; }
.meal-progress { display: flex; gap: 32rpx; padding-top: 18rpx; border-top: 1rpx solid #ffffff26; }
.progress-item { display: flex; align-items: center; gap: 10rpx; color: #c3d7df; font-size: 22rpx; }
.progress-item.done { color: #c0f2dc; }
.archive-notice { display: flex; align-items: center; gap: 14rpx; margin-top: 22rpx; color: #7c684c; font-size: 22rpx; line-height: 1.6; }
.archive-mark { flex-shrink: 0; padding: 5rpx 12rpx; background: #f3ebdf; border-radius: 8rpx; font-weight: 600; }
.section-heading, .meal-heading { display: flex; align-items: center; justify-content: space-between; gap: 14rpx; }
.section-title { font-size: 29rpx; font-weight: 650; }
.muted { color: #8693a3; font-size: 22rpx; }
.meal-row { padding: 26rpx 0; border-bottom: 1rpx solid #edf1f5; }
.meal-name { display: flex; align-items: center; gap: 14rpx; }
.meal-icon { display: inline-flex; align-items: center; justify-content: center; width: 44rpx; height: 44rpx; border-radius: 12rpx; font-size: 21rpx; font-weight: 650; }
.breakfast { color: #b47d24; background: #fff4dc; }
.lunch { color: #ba6543; background: #fff0e8; }
.dinner { color: #646ca0; background: #eef0fd; }
.meal-label { font-size: 28rpx; font-weight: 600; }
.reported, .pending { font-size: 22rpx; }
.reported { color: #328268; }
.pending { color: #a18b69; }
.meal-editor { display: flex; align-items: center; gap: 18rpx; margin-top: 18rpx; }
.count-input { display: flex; flex: 1; align-items: center; min-width: 0; gap: 14rpx; padding: 12rpx 20rpx; background: #f4f7fa; border: 1rpx solid #e8edf3; border-radius: 14rpx; color: #8491a2; font-size: 23rpx; }
.count-input input { flex: 1; width: 100%; min-width: 0; height: 48rpx; color: #263e55; font-size: 30rpx; font-weight: 600; }
.save-button { flex-shrink: 0; min-width: 128rpx; margin: 0; padding: 0 20rpx; color: #fff; background: #165f78; border-radius: 14rpx; font-size: 24rpx; line-height: 74rpx; }
.save-button[disabled] { color: #fff; background: #165f78; opacity: .5; }
.meal-readonly { display: flex; align-items: baseline; gap: 10rpx; color: #2e435a; font-size: 32rpx; font-weight: 650; }
.entry-note { display: block; margin-top: 22rpx; color: #7a8999; font-size: 21rpx; line-height: 1.5; }
.scope-note { display: block; margin: 18rpx 4rpx 0; color: #8b97a6; text-align: center; font-size: 20rpx; line-height: 1.6; }
.empty { display: block; color: #7c8b9c; text-align: center; font-size: 24rpx; }
.error { color: #b65c4d; font-size: 25rpx; }
.error button { margin: 20rpx 0 0 auto; }
@media (max-width: 350px) {
  .plate-page { padding-right: 20rpx; padding-left: 20rpx; }
  .heading-note { font-size: 20rpx; }
  .plate-card { padding: 24rpx; }
  .save-button { min-width: 112rpx; padding: 0 14rpx; }
}
</style>
