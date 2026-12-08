<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  createLeadershipMealRecord,
  getLeadershipMealFoods,
  getLeadershipMealLeaders,
  uploadLeadershipMealPhoto,
  type LeadershipMealType,
  type LeadershipMealFoodOptions,
  type LeadershipMealLeaderOption,
} from "@plugins/edu/miniprogram/src/api/eduLeadershipMeal";
import { bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { dateKey } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";
import { hasPermission, showApiError } from "@/utils/permissions";

bootstrapStore();

const serviceDate = ref(dateKey());
const mealType = ref<LeadershipMealType>("lunch");
const selectedLeaders = ref<LeadershipMealLeaderOption[]>([]);
const leaderOptions = ref<LeadershipMealLeaderOption[]>([]);
const leaderPickerOpen = ref(false);
const leaderKeyword = ref("");
const leadersLoading = ref(false);
const leadersError = ref("");
const leadersHasMore = ref(false);
let leaderRequest = 0;
const foodOptions = ref<LeadershipMealFoodOptions | null>(null);
const selectedRecipeIds = ref<string[]>([]);
const manualFoodNames = ref("");
const foodsLoading = ref(false);
const foodsError = ref("");
let foodRequest = 0;
const manualNames = computed(() => manualFoodNames.value.split(/\r?\n/).map(name => name.trim()).filter(Boolean));
const diningSummary = ref("");
const issues = ref("");
const photos = ref<string[]>([]);
const submitting = ref(false);

onLoad(() => {
  if (!hasPermission("leadership_meal:create")) {
    uni.showToast({ title: "暂无领导陪餐填报权限", icon: "none" });
    setTimeout(() => uni.navigateBack(), 600);
    return;
  }
  void loadFoods();
});

async function loadFoods() {
  if (submitting.value) return;
  const request = ++foodRequest;
  foodsLoading.value = true;
  foodsError.value = "";
  foodOptions.value = null;
  selectedRecipeIds.value = [];
  manualFoodNames.value = "";
  try {
    const result = await getLeadershipMealFoods(serviceDate.value, mealType.value);
    if (request === foodRequest) foodOptions.value = result;
  } catch (error) {
    if (request === foodRequest) foodsError.value = error instanceof Error ? error.message : "当餐食谱加载失败";
  } finally {
    if (request === foodRequest) foodsLoading.value = false;
  }
}

function toggleFood(recipeId: string) {
  if (submitting.value || foodsLoading.value) return;
  if (selectedRecipeIds.value.includes(recipeId)) {
    selectedRecipeIds.value = selectedRecipeIds.value.filter(id => id !== recipeId);
  } else if (selectedRecipeIds.value.length < 50) {
    selectedRecipeIds.value = [...selectedRecipeIds.value, recipeId];
  } else {
    uni.showToast({ title: "最多选择50种食品", icon: "none" });
  }
}

function changeMeal(value: LeadershipMealType) {
  if (submitting.value || value === mealType.value) return;
  mealType.value = value;
  void loadFoods();
}

function openLeaderPicker() {
  if (submitting.value) return;
  leaderPickerOpen.value = true;
  void loadLeaders();
}

async function loadLeaders() {
  const request = ++leaderRequest;
  leadersLoading.value = true;
  leadersError.value = "";
  leaderOptions.value = [];
  leadersHasMore.value = false;
  try {
    const result = await getLeadershipMealLeaders(leaderKeyword.value.trim());
    if (request !== leaderRequest) return;
    leaderOptions.value = result.items;
    leadersHasMore.value = result.has_more;
  } catch (error) {
    if (request !== leaderRequest) return;
    leadersError.value = error instanceof Error ? error.message : "陪餐领导账号加载失败";
  } finally {
    if (request === leaderRequest) leadersLoading.value = false;
  }
}

function isLeaderSelected(userId: string) {
  return selectedLeaders.value.some(item => item.user_id === userId);
}

function removeLeader(userId: string) {
  if (!submitting.value)
    selectedLeaders.value = selectedLeaders.value.filter(item => item.user_id !== userId);
}

function toggleLeader(account: LeadershipMealLeaderOption) {
  if (submitting.value) return;
  if (isLeaderSelected(account.user_id)) return removeLeader(account.user_id);
  if (selectedLeaders.value.length >= 20) {
    uni.showToast({ title: "最多选择20位陪餐领导", icon: "none" });
    return;
  }
  selectedLeaders.value = [...selectedLeaders.value, account];
}

function changeDate(event: { detail: { value: string } }) {
  if (submitting.value || event.detail.value === serviceDate.value) return;
  serviceDate.value = event.detail.value;
  void loadFoods();
}

function choosePhotos() {
  if (submitting.value) return;
  uni.chooseImage({
    count: 3 - photos.value.length,
    sizeType: ["compressed"],
    sourceType: ["camera"],
    success: (result) => {
      photos.value = [...photos.value, ...result.tempFilePaths].slice(0, 3);
    },
  });
}

function removePhoto(index: number) {
  if (submitting.value) return;
  photos.value.splice(index, 1);
}

async function submit() {
  if (submitting.value) return;
  if (!selectedLeaders.value.length) {
    uni.showToast({ title: "请选择陪餐领导账号", icon: "none" });
    return;
  }
  if (foodsLoading.value || foodsError.value || !foodOptions.value) {
    uni.showToast({ title: foodsLoading.value ? "当餐食谱加载中" : "请先重试加载当餐食谱", icon: "none" });
    return;
  }
  if (foodOptions.value.can_manual ? !manualNames.value.length : !selectedRecipeIds.value.length) {
    uni.showToast({ title: foodOptions.value.can_manual ? "请填写陪餐食品，每行一种" : "请选择陪餐食品", icon: "none" });
    return;
  }
  if (foodOptions.value.can_manual && (manualNames.value.length > 50 || manualNames.value.some(name => name.length > 200) || new Set(manualNames.value).size !== manualNames.value.length)) {
    uni.showToast({ title: "最多50种食品，每种不超过200字且不能重复", icon: "none" });
    return;
  }
  if (!diningSummary.value.trim()) {
    uni.showToast({ title: "请填写陪餐情况", icon: "none" });
    return;
  }
  if (!photos.value.length) {
    uni.showToast({ title: "请拍摄至少一张现场照片", icon: "none" });
    return;
  }
  const payload = {
    service_date: serviceDate.value,
    meal_type_code: mealType.value,
    leader_user_ids: selectedLeaders.value.map(item => item.user_id),
    menu_plan_id: foodOptions.value.menu_plan_id || undefined,
    recipe_ids: foodOptions.value.can_manual ? [] : [...selectedRecipeIds.value],
    manual_food_names: foodOptions.value.can_manual ? [...manualNames.value] : [],
    dining_summary: diningSummary.value.trim(),
    issues: issues.value.trim() || undefined,
  };
  submitting.value = true;
  uni.showLoading({ title: "正在提交", mask: true });
  try {
    const uploaded = [];
    for (const filePath of photos.value)
      uploaded.push(await uploadLeadershipMealPhoto(filePath));
    await createLeadershipMealRecord({
      ...payload,
      photo_ids: uploaded,
    });
    uni.showToast({ title: "提交成功", icon: "success" });
    setTimeout(() => uni.navigateBack(), 500);
  } catch (error) {
    showApiError(error, "提交失败");
  } finally {
    uni.hideLoading();
    submitting.value = false;
  }
}
</script>

<template>
  <view class="page-shell form-page">
    <view class="notice">正式提交后不可修改，请确认内容和照片准确。</view>
    <view class="card">
      <view class="field">
        <text class="field-label required">陪餐日期</text>
        <picker mode="date" :value="serviceDate" :disabled="submitting" @change="changeDate">
          <view class="picker-value">{{ serviceDate }}</view>
        </picker>
      </view>
      <view class="field">
        <text class="field-label required">餐次</text>
        <view class="meal-options">
          <view
            v-for="item in [
              { value: 'lunch', label: '午餐' },
              { value: 'dinner', label: '晚餐' },
            ]"
            :key="item.value"
            class="meal-option"
            :class="{ active: mealType === item.value }"
            @tap="changeMeal(item.value as LeadershipMealType)"
          >{{ item.label }}</view>
        </view>
      </view>
      <view class="field">
        <text class="field-label required">陪餐领导</text>
        <view class="picker-value location-picker" @tap="openLeaderPicker">
          <text :class="{ placeholder: !selectedLeaders.length }">{{ selectedLeaders.length ? `已选择${selectedLeaders.length}位陪餐领导` : "请选择陪餐领导（可多选）" }}</text>
          <text class="picker-arrow">⌄</text>
        </view>
        <view v-if="selectedLeaders.length" class="leader-tags">
          <view v-for="leader in selectedLeaders" :key="leader.user_id" class="leader-tag">
            <text>{{ leader.display_name }}</text>
            <text class="leader-remove" @tap="removeLeader(leader.user_id)">×</text>
          </view>
        </view>
      </view>
      <view class="field">
        <text class="field-label required">陪餐食品</text>
        <text v-if="foodsLoading" class="leader-status">正在加载当餐食谱...</text>
        <view v-else-if="foodsError" class="location-hint error">
          <text>{{ foodsError }}</text>
          <text class="location-retry" @tap="loadFoods">重试</text>
        </view>
        <template v-else-if="foodOptions?.can_manual">
          <text class="photo-hint">当天该餐次暂无食谱，请手动填写食品，每行一种。</text>
          <textarea v-model="manualFoodNames" class="textarea" :disabled="submitting" maxlength="10050" placeholder="例如：红烧肉&#10;油麦菜&#10;米饭" />
        </template>
        <view v-else class="food-grid">
          <view v-for="food in foodOptions?.items || []" :key="food.recipe_id" class="food-option"
            :class="{ selected: selectedRecipeIds.includes(food.recipe_id) }" @tap="toggleFood(food.recipe_id)">
            <text>{{ selectedRecipeIds.includes(food.recipe_id) ? "✓ " : "" }}{{ food.food_name }}</text>
          </view>
          <text v-if="foodOptions && !foodOptions.items.length" class="leader-status">当餐食谱暂无可选食品，请刷新或联系食堂管理人员。</text>
        </view>
      </view>
      <view class="field">
        <text class="field-label required">陪餐情况</text>
        <textarea v-model="diningSummary" class="textarea" maxlength="2000" placeholder="记录现场秩序、菜品及师生反馈等情况" />
      </view>
      <view class="field">
        <text class="field-label">发现的问题（选填）</text>
        <textarea v-model="issues" class="textarea short" maxlength="2000" placeholder="没有问题可不填写" />
      </view>
      <view class="field no-margin">
        <text class="field-label required">现场照片（1～3张）</text>
        <text class="photo-hint">仅允许调用相机现场拍摄</text>
        <view class="photo-grid">
          <view v-for="(src, index) in photos" :key="src" class="photo-wrap">
            <image :src="src" class="photo" mode="aspectFill" />
            <view class="remove" @tap="removePhoto(index)">×</view>
          </view>
          <view v-if="photos.length < 3" class="upload" @tap="choosePhotos">
            <text class="plus">＋</text>
            <text>现场拍照</text>
          </view>
        </view>
      </view>
    </view>
    <button class="btn-primary submit" :disabled="submitting || foodsLoading || !!foodsError || !foodOptions" @tap="submit">
      {{ submitting ? "正在提交..." : "提交陪餐记录" }}
    </button>
    <view v-if="leaderPickerOpen" class="leader-mask" @tap="leaderPickerOpen = false">
      <view class="leader-panel" @tap.stop>
        <view class="leader-panel-title">
          <text>选择陪餐领导</text>
          <text class="location-retry" @tap="leaderPickerOpen = false">完成（{{ selectedLeaders.length }}）</text>
        </view>
        <view class="leader-search">
          <input v-model="leaderKeyword" class="input" maxlength="100" confirm-type="search" placeholder="搜索账号姓名" @confirm="loadLeaders" />
          <text class="location-retry" @tap="loadLeaders">搜索</text>
        </view>
        <text v-if="leadersLoading" class="leader-status">正在加载账号...</text>
        <view v-else-if="leadersError" class="location-hint error">
          <text>{{ leadersError }}</text><text class="location-retry" @tap="loadLeaders">重试</text>
        </view>
        <text v-else-if="!leaderOptions.length" class="leader-status">暂无可选账号，请调整搜索词或联系管理员核对账号状态和权限范围。</text>
        <scroll-view v-else scroll-y class="leader-list">
          <view v-for="account in leaderOptions" :key="account.user_id" class="leader-row" @tap="toggleLeader(account)">
            <view class="leader-check" :class="{ checked: isLeaderSelected(account.user_id) }">{{ isLeaderSelected(account.user_id) ? "✓" : "" }}</view>
            <view class="leader-account">
              <text>{{ account.display_name }}</text>
              <text v-if="account.department_name" class="leader-department">{{ account.department_name }}</text>
            </view>
          </view>
        </scroll-view>
        <text v-if="leadersHasMore" class="leader-status">仅显示前50个账号，请输入姓名缩小范围。</text>
        <text class="leader-status">可多选，最多20位；再次点击可取消选择。</text>
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.form-page { padding-bottom:48rpx; }
.notice { padding:20rpx 24rpx; color:#8a5b12; background:#fff7e8; border-radius:18rpx; font-size:22rpx; }
.card { margin-top:20rpx; padding:28rpx; background:#fff; border-radius:24rpx; }
.field { margin-bottom:26rpx; }
.no-margin { margin-bottom:0; }
.field-label { display:block; margin-bottom:12rpx; color:#4d5b70; font-size:24rpx; }
.required::after { content:" *"; color:#d4534b; }
.input,.textarea,.picker-value { width:100%; padding:20rpx; background:#f6f8fb; border-radius:16rpx; font-size:26rpx; box-sizing:border-box; }
.textarea { min-height:180rpx; }
.textarea.short { min-height:130rpx; }
.food-grid { display:flex; flex-wrap:wrap; gap:16rpx; }
.food-option { padding:18rpx 24rpx; border:2rpx solid #e5eaf1; border-radius:16rpx; font-size:25rpx; }
.food-option.selected { color:#1769e0; border-color:#1769e0; background:#eef5ff; }
.location-picker { display:flex; align-items:center; justify-content:space-between; gap:16rpx; }
.placeholder,.picker-arrow { color:#8a94a6; }
.location-hint { display:flex; align-items:center; gap:16rpx; margin-top:12rpx; color:#8a94a6; font-size:22rpx; }
.location-hint.error { color:#d4534b; }
.location-retry { flex-shrink:0; color:#1769e0; }
.leader-tags { display:flex; flex-wrap:wrap; gap:12rpx; margin-top:14rpx; }
.leader-tag { display:flex; align-items:center; gap:16rpx; padding:10rpx 16rpx; color:#1769e0; background:#eef5ff; border-radius:12rpx; font-size:24rpx; }
.leader-remove { font-size:30rpx; }
.leader-mask { position:fixed; inset:0; z-index:100; display:flex; align-items:flex-end; background:rgba(25,32,43,.45); }
.leader-panel { width:100%; max-height:80vh; padding:28rpx 28rpx calc(28rpx + env(safe-area-inset-bottom)); box-sizing:border-box; background:#fff; border-radius:24rpx 24rpx 0 0; }
.leader-panel-title,.leader-search { display:flex; align-items:center; justify-content:space-between; gap:20rpx; margin-bottom:20rpx; font-size:28rpx; }
.leader-search .input { flex:1; min-width:0; }
.leader-list { height:40vh; }
.leader-row { display:flex; align-items:center; gap:20rpx; padding:22rpx 0; border-bottom:1rpx solid #eef1f5; font-size:28rpx; }
.leader-check { flex-shrink:0; width:36rpx; height:36rpx; line-height:36rpx; text-align:center; border:2rpx solid #ccd6e2; border-radius:8rpx; color:#fff; }
.leader-check.checked { border-color:#1769e0; background:#1769e0; }
.leader-account { display:flex; flex-direction:column; gap:6rpx; }
.leader-department,.leader-status { color:#8a94a6; font-size:22rpx; }
.leader-status { display:block; margin-top:16rpx; }
.meal-options { display:flex; gap:16rpx; }
.meal-option { flex:1; padding:20rpx; color:#607086; background:#f6f8fb; border:2rpx solid transparent; border-radius:16rpx; text-align:center; font-size:26rpx; }
.meal-option.active { color:#1769e0; border-color:#1769e0; background:#eef5ff; font-weight:700; }
.photo-hint { display:block; margin-top:-4rpx; margin-bottom:14rpx; color:#8a94a6; font-size:20rpx; }
.photo-grid { display:flex; flex-wrap:wrap; gap:16rpx; }
.photo-wrap { position:relative; width:180rpx; height:180rpx; }
.photo,.upload { width:180rpx; height:180rpx; border-radius:16rpx; }
.upload { display:flex; flex-direction:column; align-items:center; justify-content:center; color:#66758b; background:#f7f9fc; border:2rpx dashed #ccd6e2; font-size:21rpx; box-sizing:border-box; }
.plus { color:#1769e0; font-size:44rpx; line-height:1.2; }
.remove { position:absolute; top:-10rpx; right:-10rpx; display:flex; width:40rpx; height:40rpx; align-items:center; justify-content:center; color:#fff; background:rgba(25,32,43,.75); border-radius:50%; font-size:30rpx; }
.submit { margin-top:28rpx; }
</style>

