<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from "vue";
import RepairImagePicker from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/RepairImagePicker.vue";
import {
  createRepairOrder, getRepairOptions, getRepairFormContext, listRepairAssets,
  type RepairAssetOption, type RepairOptions, type RepairUploadItem,
} from "@plugins/edu/miniprogram/src/api/eduRepairOrder";
import { appStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";

const submitting = ref(false);
const optionsLoading = ref(false);
const optionsError = ref("");
const options = ref<RepairOptions>({ categories: [], urgencies: [], statuses: [] });
const contactLoading = ref(false);
const contactError = ref("");
const contactEdited = reactive({ name: false, phone: false });
const reportImages = ref<RepairUploadItem[]>([]);
const manualMode = ref(false);
const selectedAsset = ref<RepairAssetOption | null>(null);
const chooserOpen = ref(true);
const assetKeyword = ref("");
const searchedKeyword = ref("");
const assets = ref<RepairAssetOption[]>([]);
const assetsLoading = ref(false);
const assetsError = ref("");
const assetPage = ref(0);
const assetTotal = ref(0);
let assetRequest = 0;
let disposed = false;
const account = appStore.state.account;
const form = reactive({
  device_name: "",
  category_code: "",
  location_detail: "",
  location_note: "",
  fault_description: "",
  urgency_code: "normal",
  contact_name: account?.displayName || "",
  contact_phone: "",
});
const categoryIndex = computed(() => options.value.categories.findIndex(item => item.value === form.category_code));
const categoryLabel = computed(() => options.value.categories.find(item => item.value === selectedAsset.value?.category_code)?.label || "加载中");
const needsCategory = computed(() => manualMode.value || (selectedAsset.value && !selectedAsset.value.category_code));
const canLoadMore = computed(() => assets.value.length < assetTotal.value);

async function loadOptions() {
  optionsLoading.value = true;
  optionsError.value = "";
  try {
    const result = await getRepairOptions();
    if (!disposed) options.value = result;
  } catch (error: any) { if (!disposed) optionsError.value = error?.message || "选项加载失败，请重试"; }
  finally { if (!disposed) optionsLoading.value = false; }
}

async function loadContact() {
  contactLoading.value = true;
  contactError.value = "";
  try {
    const result = await getRepairFormContext();
    if (disposed || appStore.state.account !== account) return;
    if (!contactEdited.name) form.contact_name = result.contact.contact_name;
    if (!contactEdited.phone) form.contact_phone = result.contact.contact_phone;
  } catch (error: any) { if (!disposed) contactError.value = error?.message || "联系信息加载失败，可重试或手动填写"; }
  finally { if (!disposed) contactLoading.value = false; }
}

async function loadAssets(reset = true) {
  if (manualMode.value || (!reset && (assetsLoading.value || !canLoadMore.value))) return;
  const request = ++assetRequest;
  const page = reset ? 1 : assetPage.value + 1;
  if (reset) searchedKeyword.value = assetKeyword.value.trim();
  if (reset) { assets.value = []; assetPage.value = 0; assetTotal.value = 0; }
  assetsLoading.value = true;
  assetsError.value = "";
  try {
    const result = await listRepairAssets({ keyword: searchedKeyword.value, page, page_size: 20 });
    if (disposed || request !== assetRequest) return;
    assets.value = reset ? result.items : [...assets.value, ...result.items];
    assetPage.value = page;
    assetTotal.value = result.total;
  } catch (error: any) {
    if (!disposed && request === assetRequest) assetsError.value = error?.message || "设备加载失败，请重试";
  } finally { if (!disposed && request === assetRequest) assetsLoading.value = false; }
}

function chooseAsset(asset: RepairAssetOption) {
  if (selectedAsset.value?.id !== asset.id) form.location_note = "";
  selectedAsset.value = asset;
  form.category_code = asset.category_code || "";
  chooserOpen.value = false;
}

function setMode(manual: boolean) {
  manualMode.value = manual;
  selectedAsset.value = null;
  form.device_name = form.category_code = form.location_detail = form.location_note = "";
  ++assetRequest;
  assetsLoading.value = false;
  if (!manual) { chooserOpen.value = true; void loadAssets(); }
}

function changeAsset() { chooserOpen.value = true; void loadAssets(); }

function showAssetNumber(assetNo: string) {
  uni.showModal({ title: "资产编号", content: assetNo, showCancel: false, confirmText: "知道了" });
}

async function submit() {
  if (submitting.value || optionsLoading.value || contactLoading.value) return;
  if (!manualMode.value && !selectedAsset.value) {
    uni.showToast({ title: "请先选择资产设备", icon: "none" }); return;
  }
  if (manualMode.value && (!form.device_name.trim() || !form.location_detail.trim())) {
    uni.showToast({ title: "请填写设施名称和具体故障位置", icon: "none" }); return;
  }
  if (!manualMode.value && !selectedAsset.value?.location_detail && !form.location_note.trim()) {
    uni.showToast({ title: "该设备未维护位置，请补充实际故障位置", icon: "none" }); return;
  }
  if (!form.category_code || !form.fault_description.trim() || !form.contact_name.trim() || !form.contact_phone.trim()) {
    uni.showToast({ title: "请完整填写必填项", icon: "none" }); return;
  }
  if (form.contact_phone.trim().length < 5) {
    uni.showToast({ title: "请填写有效的联系电话", icon: "none" }); return;
  }
  if (!reportImages.value.length) {
    uni.showToast({ title: "请至少添加1张现场照片", icon: "none" }); return;
  }
  if (reportImages.value.some(item => item.status === "uploading" || item.status === "pending")) {
    uni.showToast({ title: "图片仍在上传，请稍候", icon: "none" }); return;
  }
  if (reportImages.value.some(item => item.status === "failed" || !item.attachment?.id)) {
    uni.showToast({ title: "存在上传失败的图片，请重试或删除", icon: "none" }); return;
  }
  submitting.value = true;
  try {
    const row = await createRepairOrder({
      ...(manualMode.value
        ? { device_name: form.device_name.trim(), location_detail: form.location_detail.trim() }
        : { asset_id: selectedAsset.value!.id, location_note: form.location_note.trim() || undefined }),
      category_code: form.category_code,
      fault_description: form.fault_description.trim(),
      urgency_code: form.urgency_code,
      contact_name: form.contact_name.trim(),
      contact_phone: form.contact_phone.trim(),
      report_image_ids: reportImages.value.map(item => item.attachment!.id),
    });
    reportImages.value = [];
    uni.showToast({ title: "报修已提交", icon: "success" });
    setTimeout(() => uni.redirectTo({ url: `/pages/repair-detail/index?id=${row.id}` }), 500);
  } catch (error: any) {
    uni.showToast({ title: error?.message || "提交失败", icon: "none" });
  } finally { submitting.value = false; }
}

onMounted(() => { void loadOptions(); void loadContact(); void loadAssets(); });
onUnmounted(() => { disposed = true; ++assetRequest; });
</script>

<template>
  <view class="page">
    <view class="notice"><text class="notice-icon">i</text><text>选择设备，描述故障并上传现场照片</text></view>
    <view class="card form-card">
      <view class="section-heading"><view class="section-label"><text class="section-number">01</text><text class="section-title">{{ manualMode ? '设施信息' : '资产设备' }}</text></view><button class="text-button" @tap="setMode(!manualMode)">{{ manualMode ? '返回选择资产' : '其他设施报修' }}</button></view>
      <template v-if="!manualMode">
        <view v-if="selectedAsset" class="asset-summary">
          <view class="selected-heading"><view class="device-icon"><view class="device-screen" /></view><view class="device-title"><text class="asset-name">{{ selectedAsset.device_name }}</text><text v-if="selectedAsset.category_code" class="category-tag">{{ categoryLabel }}</text></view><button class="text-button change-button" @tap="changeAsset">更换</button></view>
          <view class="asset-meta"><text class="meta-label">资产编号</text><view class="asset-number" @tap="showAssetNumber(selectedAsset.asset_no)"><text class="asset-code">{{ selectedAsset.asset_no }}</text><text class="number-expand">查看</text></view></view>
          <view class="asset-meta"><text class="meta-label">登记位置</text><text class="meta-value" :class="{ 'missing-location': !selectedAsset.location_detail }">{{ selectedAsset.location_detail || '未登记，请在下方补充' }}</text></view>
        </view>
        <view v-if="chooserOpen" class="asset-chooser">
          <view class="asset-search"><view class="search-icon" /><input v-model="assetKeyword" maxlength="128" confirm-type="search" placeholder="设备名称 / 编号 / 位置" @confirm="loadAssets()" /><button class="search-button" :disabled="assetsLoading" @tap="loadAssets()">搜索</button></view>
          <view class="chooser-caption"><text class="hint">选择需要报修的设备</text><button v-if="selectedAsset" class="text-button" @tap="chooserOpen = false">收起</button></view>
          <scroll-view scroll-y class="asset-list">
            <button v-for="asset in assets" :key="asset.id" class="asset-option" @tap="chooseAsset(asset)">
              <view class="option-content"><text class="asset-name">{{ asset.device_name }}</text><text class="asset-code">{{ asset.asset_no }}</text><text class="summary-line">{{ asset.location_detail || '位置待补充' }}</text></view><text class="option-arrow">›</text>
            </button>
            <view v-if="assetsLoading" class="empty-state loading-state"><view class="loading-indicator" />正在获取可报修设备…</view>
            <view v-else-if="assetsError" class="empty-state error">{{ assetsError }}<button class="text-button" @tap="loadAssets(assetPage === 0)">重试</button></view>
            <view v-else-if="!assets.length" class="empty-state">未找到可选设备<text class="hint">试试其他关键词，或选择“其他设施报修”</text></view>
            <button v-else-if="canLoadMore" class="text-button more-button" @tap="loadAssets(false)">加载更多设备</button>
          </scroll-view>
        </view>
        <view v-if="selectedAsset" class="field location-field"><text>{{ selectedAsset.location_detail ? '位置补充（选填）' : '实际故障位置 *' }}</text><input v-model="form.location_note" maxlength="120" :placeholder="selectedAsset.location_detail ? '如：移至实训楼 302 室使用' : '请输入楼栋、房间或具体使用地点'" /></view>
      </template>
      <template v-else>
        <view class="hint">适用于无资产档案的水电、门窗等设施。</view>
        <view class="field"><text>设施名称 *</text><input v-model="form.device_name" maxlength="128" placeholder="例如：走廊照明灯" /></view>
        <view class="field"><text>具体故障位置 *</text><input v-model="form.location_detail" maxlength="255" placeholder="例如：东校区教学楼3楼走廊" /></view>
      </template>
      <view v-if="needsCategory" class="field"><text>设备类别 *</text><picker :range="options.categories" range-key="label" :value="Math.max(0, categoryIndex)" @change="form.category_code = options.categories[Number($event.detail.value)]?.value || ''"><view class="picker">{{ categoryIndex >= 0 ? options.categories[categoryIndex]?.label : '请选择设备类别' }} ›</view></picker></view>
    </view>
    <view class="card form-card">
      <view class="section-label"><text class="section-number">02</text><text class="section-title">故障信息</text></view>
      <view class="field description-field"><view class="field-heading"><text>故障描述 <text class="required-mark">*</text></text><text class="character-count">{{ form.fault_description.length }}/2000</text></view><textarea v-model="form.fault_description" maxlength="2000" placeholder="例如：按下电源后无法启动，指示灯不亮，影响正常教学。" /></view>
      <view class="field urgency-field"><text>紧急程度</text><view class="urgency-options"><button v-for="item in options.urgencies" :key="item.value" class="urgency-option" :class="{ selected: form.urgency_code === item.value, urgent: item.value !== 'normal' }" @tap="form.urgency_code = item.value">{{ item.label }}</button><text v-if="!options.urgencies.length" class="hint">正在加载…</text></view></view>
      <view class="photo-field"><RepairImagePicker v-model="reportImages" scene="repair_report" title="现场照片" required :max="6" /></view>
    </view>
    <view class="card form-card">
      <view class="section-heading"><view class="section-label"><text class="section-number">03</text><text class="section-title">联系信息</text></view><text class="autofill-tag">账号自动带入</text></view>
      <text class="hint contact-hint">可修改本次联系人，方便维修人员联系</text>
      <view v-if="contactLoading" class="hint">正在获取联系信息…</view>
      <view v-if="contactError" class="error">{{ contactError }}<button class="text-button" @tap="loadContact">重新获取</button></view>
      <view class="contact-grid"><view class="field"><text>联系人 *</text><input v-model="form.contact_name" maxlength="128" placeholder="姓名" @input="contactEdited.name = true" /></view><view class="field"><text>联系电话 *</text><input v-model="form.contact_phone" type="text" maxlength="32" placeholder="请补填联系电话" @input="contactEdited.phone = true" /></view></view>
    </view>
    <view v-if="optionsError" class="error">{{ optionsError }}<button class="text-button" @tap="loadOptions">重新加载</button></view>
    <view class="form-actions"><text class="submit-hint">提交后可在“我的报修”查看进度</text><button class="submit" :disabled="submitting || optionsLoading || contactLoading || !options.categories.length" :loading="submitting" @tap="submit">提交报修</button></view>
  </view>
</template>

<style scoped lang="scss">
.page { min-height: 100vh; padding: 24rpx; padding-bottom: calc(36rpx + env(safe-area-inset-bottom)); box-sizing: border-box; color: #24364c; background: #f4f6f9; }
.notice { display: flex; align-items: center; gap: 12rpx; margin-bottom: 20rpx; padding: 16rpx 20rpx; color: #53749a; border-radius: 14rpx; background: #eaf2fc; font-size: 23rpx; line-height: 1.5; }
.notice-icon { flex-shrink: 0; width: 26rpx; height: 26rpx; color: #6488b3; border: 2rpx solid #93afd0; border-radius: 50%; font-size: 20rpx; font-weight: 600; text-align: center; line-height: 26rpx; }
.card { margin-bottom: 20rpx; padding: 26rpx; border: 1rpx solid #e8edf3; border-radius: 22rpx; background: #fff; box-shadow: 0 4rpx 16rpx rgba(32, 54, 85, .025); }
.section-heading, .section-label, .selected-heading { display: flex; align-items: center; }
.section-heading { justify-content: space-between; gap: 12rpx; }
.section-label { gap: 12rpx; }
.section-number { color: #7792b4; font-size: 22rpx; font-weight: 600; }
.section-title { font-size: 29rpx; font-weight: 700; line-height: 1.5; }
.field { min-width: 0; padding-top: 24rpx; }
.field > text, .field-heading { display: block; margin-bottom: 12rpx; color: #526174; font-size: 25rpx; line-height: 1.5; }
input, .picker { width: 100%; height: 76rpx; padding: 0 18rpx; box-sizing: border-box; border: 1rpx solid #e9edf3; border-radius: 12rpx; background: #f8f9fb; color: #24364c; font-size: 27rpx; line-height: 76rpx; }
.picker { display: flex; align-items: center; justify-content: space-between; }
.field-heading { display: flex; align-items: center; justify-content: space-between; }
.required-mark { color: #d15555; }
.character-count { color: #9aa6b5; font-size: 22rpx; }
textarea { display: block; width: 100%; height: 208rpx; min-height: 208rpx; padding: 18rpx; box-sizing: border-box; border: 1rpx solid #e9edf3; border-radius: 14rpx; background: #f8f9fb; color: #24364c; font-size: 27rpx; line-height: 1.65; }
.hint, .summary-line { display: block; color: #8592a3; font-size: 23rpx; line-height: 1.6; overflow-wrap: anywhere; }
.asset-summary { margin-top: 20rpx; padding: 22rpx; border: 1rpx solid #e0eaf7; border-radius: 16rpx; background: #f7faff; }
.selected-heading { gap: 16rpx; margin-bottom: 22rpx; }
.device-icon { display: flex; flex-shrink: 0; align-items: center; justify-content: center; width: 72rpx; height: 72rpx; border-radius: 16rpx; background: #e7effd; }
.device-screen { position: relative; width: 36rpx; height: 25rpx; margin-bottom: 8rpx; border: 3rpx solid #5280c0; border-radius: 5rpx; }
.device-screen::after { position: absolute; left: 5rpx; right: 5rpx; bottom: -11rpx; height: 3rpx; border-radius: 3rpx; background: #5280c0; content: ""; }
.device-title { flex: 1; min-width: 0; }
.asset-name { display: block; color: #24364c; font-size: 29rpx; font-weight: 600; line-height: 1.5; overflow-wrap: anywhere; }
.category-tag { display: inline-block; margin-top: 5rpx; color: #6380a6; font-size: 22rpx; line-height: 1.5; }
.asset-meta { display: grid; grid-template-columns: 108rpx minmax(0, 1fr); gap: 12rpx; align-items: start; margin-top: 12rpx; font-size: 23rpx; line-height: 1.6; }
.meta-label { color: #8895a6; }
.meta-value { color: #586a80; overflow-wrap: anywhere; }
.missing-location { color: #ac7d40; }
.asset-number { display: flex; align-items: center; gap: 12rpx; min-width: 0; }
.asset-code { display: block; min-width: 0; overflow: hidden; color: #78879b; font-size: 23rpx; line-height: 1.6; text-overflow: ellipsis; white-space: nowrap; }
.asset-number .asset-code { flex: 1; }
.number-expand { flex-shrink: 0; color: #3c72ba; font-size: 22rpx; }
.asset-search { display: flex; align-items: center; gap: 16rpx; margin-top: 22rpx; padding: 8rpx 8rpx 8rpx 20rpx; border: 1rpx solid #e4eaf2; border-radius: 14rpx; background: #f8f9fb; }
.asset-search input { flex: 1; min-width: 0; height: 64rpx; padding: 0; border: 0; border-radius: 0; font-size: 25rpx; line-height: 64rpx; }
.search-icon { position: relative; flex-shrink: 0; width: 22rpx; height: 22rpx; box-sizing: border-box; border: 2rpx solid #97a6b8; border-radius: 50%; }
.search-icon::after { position: absolute; right: -7rpx; bottom: -4rpx; width: 10rpx; height: 2rpx; background: #97a6b8; transform: rotate(45deg); content: ""; }
.chooser-caption { display: flex; align-items: center; justify-content: space-between; margin: 16rpx 0 4rpx; }
.asset-list { max-height: 440rpx; }
.asset-option { display: flex; align-items: center; justify-content: space-between; width: 100%; margin: 0; padding: 20rpx 0; border-radius: 0; background: #fff; color: inherit; text-align: left; line-height: 1.5; border-bottom: 1rpx solid #edf1f5; }
.option-content { flex: 1; min-width: 0; }
.asset-option .asset-code { margin: 6rpx 0 2rpx; }
.option-arrow { flex-shrink: 0; margin-left: 18rpx; color: #9caec4; font-size: 38rpx; }
.asset-option::after, .text-button::after, .search-button::after, .urgency-option::after { border: 0; }
.text-button { flex-shrink: 0; margin: 0; padding: 10rpx 0; color: #3474c8; background: transparent; font-size: 24rpx; line-height: 1.5; }
.change-button { align-self: flex-start; padding-top: 2rpx; }
.search-button { flex-shrink: 0; min-width: 100rpx; height: 64rpx; margin: 0; padding: 0 20rpx; color: #fff; border-radius: 10rpx; background: #2f73cf; font-size: 25rpx; line-height: 64rpx; }
.empty-state { padding: 30rpx 8rpx; color: #73839a; font-size: 25rpx; line-height: 1.6; text-align: center; }
.empty-state .hint { margin-top: 8rpx; }
.loading-state { display: flex; align-items: center; justify-content: center; gap: 14rpx; }
.loading-indicator { width: 22rpx; height: 22rpx; border: 3rpx solid #dce8f8; border-top-color: #548bd1; border-radius: 50%; }
.more-button { width: 100%; text-align: center; }
.urgency-field { display: flex; align-items: center; gap: 20rpx; padding-top: 22rpx; }
.urgency-field > text { flex-shrink: 0; margin: 0; }
.urgency-options { display: flex; flex: 1; gap: 12rpx; min-width: 0; }
.urgency-option { flex: 1; min-width: 0; height: 64rpx; margin: 0; padding: 0 8rpx; border: 1rpx solid #e5eaf1; border-radius: 11rpx; background: #fff; color: #78889c; font-size: 24rpx; line-height: 62rpx; }
.urgency-option.selected { border-color: #9cbeed; background: #edf4ff; color: #2d6dc4; font-weight: 600; }
.urgency-option.urgent.selected { border-color: #e9bf9c; background: #fff5ea; color: #ad6a32; }
.photo-field { margin-top: 24rpx; padding-top: 20rpx; border-top: 1rpx solid #edf1f5; }
.photo-field :deep(.repair-image-picker) { margin-top: 0; }
.photo-field :deep(.picker-title) { color: #526174; font-size: 25rpx; }
.photo-field :deep(.hint) { margin: 8rpx 0 16rpx; font-size: 21rpx; }
.photo-field :deep(.grid) { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16rpx; }
.photo-field :deep(.photo-wrap), .photo-field :deep(.photo), .photo-field :deep(.upload) { width: 100%; height: 150rpx; border-radius: 12rpx; }
.photo-field :deep(.upload) { border-color: #c8d7eb; background: #f8faff; }
.autofill-tag { color: #8598af; font-size: 22rpx; }
.contact-hint { margin-top: 10rpx; }
.contact-grid { display: grid; grid-template-columns: minmax(0, .8fr) minmax(0, 1.2fr); gap: 20rpx; }
.error { color: #b94343; font-size: 24rpx; line-height: 1.6; }
.form-actions { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 20rpx; margin-top: 40rpx; }
.submit-hint { flex: 1; min-width: 200rpx; color: #8b98aa; font-size: 22rpx; line-height: 1.6; }
.submit { flex-shrink: 0; min-width: 260rpx; height: 88rpx; margin: 0; padding: 0 40rpx; color: #fff; border-radius: 16rpx; background: #2e73d2; font-size: 29rpx; font-weight: 500; line-height: 88rpx; }
.submit[disabled] { opacity: .55; }
</style>
