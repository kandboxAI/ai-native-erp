<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import ImageUploadPicker from "@/components/ImageUploadPicker.vue";
import ElevatorCycleForm from "@plugins/edu/miniprogram/src/components/ElevatorCycleForm.vue";
import ElevatorHazardEntry from "@plugins/edu/miniprogram/src/components/ElevatorHazardEntry.vue";
import { hazardRegistration } from "@plugins/edu/miniprogram/src/utils/elevatorHazard";
import {
  getPatrolPointOptions,
  submitPatrolCheckin,
  type ElevatorChecklist,
  type PatrolPoint,
  type CycleChecklist,
  type HazardDraft,
  type HazardRegistration,
} from "@plugins/edu/miniprogram/src/api/eduPatrol";
import type { ImageUploadItem } from "@plugins/edu/miniprogram/src/api/eduFile";

const student = ref(false);
const resumeElevatorId = ref("");
const inspectionType = ref<"daily" | "weekly" | "monthly">("daily");
const cycleChecklists = ref<Record<string, CycleChecklist>>({});
const cycleForm = ref<InstanceType<typeof ElevatorCycleForm>>();
const cycleMode = computed(() => !!elevatorId.value && inspectionType.value !== "daily");
const activeCycleChecklist = computed(() => cycleMode.value ? cycleChecklists.value[inspectionType.value] : undefined);
onLoad(options => {
  student.value = options?.student === "1";
  if (student.value) uni.setNavigationBarTitle({ title: "巡查打卡" });
  if (!student.value && options?.cycle_id) {
    resumeElevatorId.value = String(options.elevator_id || "");
    inspectionType.value = options.inspection_type === "monthly" ? "monthly" : "weekly";
  }
});
const points = ref<PatrolPoint[]>([]);
const selectedIndex = ref(0);
const loading = ref(false);
const loadError = ref("");
let loadSequence = 0;
const locating = ref(false);
const submitting = ref(false);
const photos = ref<ImageUploadItem[]>([]);
const resultCode = ref<"normal" | "abnormal">("normal");
const remark = ref("");
const checklist = ref<ElevatorChecklist>();
const elevatorId = ref<string | null>(null);
const itemResults = ref<Record<string, string>>({});
const handlingResult = ref("");
const hazardDrafts = ref<Record<string, HazardDraft | null>>({});
const canBackfill = ref(false);
const businessDate = ref("");
const inspectionDate = ref("");
const backfillReason = ref("");
const outsideReason = ref("");
const serverRequiresOutsideReason = ref(false);
const locationAvailable = ref(false);
// #ifdef MP-WEIXIN
locationAvailable.value = true;
// #endif
const location = ref<{
  latitude: number;
  longitude: number;
  accuracy?: number;
} | null>(null);

const selectedPoint = computed(() => points.value[selectedIndex.value] || null);
const elevators = computed(() => selectedPoint.value?.elevators || []);
const elevatorChoices = computed(() => [
  { id: "", label: "普通巡查" },
  ...elevators.value.map(item => ({ id: item.id, label: item.elevator_name })),
]);
const selectedElevator = computed(() => elevatorChoices.value.find(item => item.id === elevatorId.value));
const elevatorChoiceIndex = computed(() => Math.max(0, elevatorChoices.value.findIndex(item => item.id === elevatorId.value)));
const checkedCount = computed(() => Object.keys(itemResults.value).length);
const elevatorResult = computed(() =>
  Object.values(itemResults.value).some(code => code !== "normal") ? "abnormal" : "normal",
);
const isBackfill = computed(() => !!inspectionDate.value && inspectionDate.value < businessDate.value);

function resetElevatorAnswers() {
  itemResults.value = {};
  hazardDrafts.value = {};
  handlingResult.value = "";
  inspectionDate.value = "";
  backfillReason.value = "";
  remark.value = "";
}

function setDailyResult(key: string, code: string) {
  if (submitting.value) return;
  itemResults.value[key] = code;
  if (code === "normal") hazardDrafts.value[key] = null;
}

watch(elevatorId, () => {
  resetElevatorAnswers();
  photos.value = [];
}, { flush: "sync" });
const distance = computed(() => {
  if (!selectedPoint.value || !location.value) return null;
  return Math.round(
    haversineDistance(
      selectedPoint.value.latitude,
      selectedPoint.value.longitude,
      location.value.latitude,
      location.value.longitude,
    ),
  );
});
const isOutside = computed(
  () =>
    distance.value != null &&
    !!selectedPoint.value &&
    distance.value > selectedPoint.value.radius_m,
);
const needsOutsideReason = computed(
  () => isOutside.value || serverRequiresOutsideReason.value,
);
const locationDescription = computed(() => {
  if (!locationAvailable.value) return "H5端暂未开放定位，请使用微信小程序";
  if (distance.value == null)
    return `允许半径 ${selectedPoint.value?.radius_m || 200} 米`;
  return `距巡查点约 ${distance.value} 米 · 定位精度 ${Math.round(location.value?.accuracy || 0)} 米`;
});
const locationActionLabel = computed(() => {
  if (!locationAvailable.value) return "暂未开放";
  return location.value ? "重新定位" : "获取定位";
});

function haversineDistance(
  lat1: number,
  lon1: number,
  lat2: number,
  lon2: number,
) {
  const toRad = (value: number) => (value * Math.PI) / 180;
  const earthRadius = 6371000;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return earthRadius * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

async function loadPoints() {
  const request = ++loadSequence;
  const area = student.value;
  const selectedLocation = selectedPoint.value?.location_id || selectedPoint.value?.id;
  loading.value = true;
  loadError.value = "";
  try {
    const result = await getPatrolPointOptions(area);
    if (request !== loadSequence || area !== student.value) return;
    points.value = result.list;
    checklist.value = result.elevator_checklist;
    cycleChecklists.value = result.elevator_cycle_checklists || {};
    canBackfill.value = !!result.can_backfill;
    businessDate.value = result.business_date || "";
    const index = points.value.findIndex(item => (item.location_id || item.id) === selectedLocation);
    selectedIndex.value = index >= 0 ? index : 0;
    if (elevatorId.value && !elevators.value.some(item => item.id === elevatorId.value))
      elevatorId.value = null;
    if (resumeElevatorId.value) {
      const resumeIndex = points.value.findIndex(point => point.elevators?.some(item => item.id === resumeElevatorId.value));
      if (resumeIndex >= 0) { selectedIndex.value = resumeIndex; elevatorId.value = resumeElevatorId.value; resumeElevatorId.value = ""; }
      else uni.showToast({ title: "该电梯当前不可打卡，请核对档案和位置状态", icon: "none" });
    }
  } catch (error) {
    if (request !== loadSequence || area !== student.value) return;
    points.value = [];
    loadError.value = error instanceof Error ? error.message : "位置加载失败，请重试";
    uni.showToast({
      title: loadError.value,
      icon: "none",
    });
  } finally {
    if (request === loadSequence) loading.value = false;
  }
}

function changePoint(event: any) {
  if (Number(event.detail.value || 0) === selectedIndex.value) return;
  selectedIndex.value = Number(event.detail.value || 0);
  elevatorId.value = null;

  outsideReason.value = "";
  serverRequiresOutsideReason.value = false;
}

function changeElevator(event: any) {

  elevatorId.value = elevatorChoices.value[Number(event.detail.value)]?.id || "";
}

function changeInspectionType(event: any) {
  inspectionType.value = (["daily", "weekly", "monthly"] as const)[Number(event.detail.value)] || "daily";
  photos.value = [];
}

function cycleSubmitted(id: string) {
  photos.value = [];
  uni.showModal({ title: "提交成功", content: "巡查记录已保存，可直接导出后人工核验。", showCancel: false,
    success: () => uni.navigateTo({ url: `/pages/patrol-record-detail/index?id=${encodeURIComponent(id)}&cycle=1` }) });
}

function changeInspectionDate(event: any) {
  inspectionDate.value = event.detail.value || "";
  if (!isBackfill.value) backfillReason.value = "";
}

function locate() {
  if (!locationAvailable.value) {
    uni.showToast({
      title: "H5端暂未开放定位，请使用微信小程序",
      icon: "none",
    });
    return;
  }
  // #ifdef MP-WEIXIN
  locating.value = true;
  uni.getLocation({
    type: "gcj02",
    isHighAccuracy: true,
    highAccuracyExpireTime: 5000,
    success(result) {
      location.value = {
        latitude: result.latitude,
        longitude: result.longitude,
        accuracy: result.accuracy,
      };
      serverRequiresOutsideReason.value = false;
      uni.showToast({ title: "定位已更新", icon: "success" });
    },
    fail(error) {
      uni.showModal({
        title: "无法获取定位",
        content: error.errMsg || "请在系统设置中允许小程序使用定位权限后重试。",
        showCancel: false,
      });
    },
    complete() {
      locating.value = false;
    },
  });
  // #endif
}

function openHistory() {
  uni.navigateTo({ url: student.value ? "/pages/patrol-records/index?student=1" : "/pages/patrol-records/index" });
}

async function submit() {
  if (submitting.value) return;
  const point = selectedPoint.value;
  if (!point) return uni.showToast({ title: "暂无可用巡查地点", icon: "none" });
  if (elevators.value.length && elevatorId.value === null)
    return uni.showToast({ title: "请选择普通巡查或具体电梯", icon: "none" });
  if (!location.value)
    return uni.showToast({ title: "请先获取当前位置", icon: "none" });
  if (!photos.value.length)
    return uni.showToast({ title: "请至少上传一张现场照片", icon: "none" });
  if (
    photos.value.some(
      (item) => item.status === "pending" || item.status === "uploading",
    )
  )
    return uni.showToast({ title: "图片仍在上传，请稍候", icon: "none" });
  if (photos.value.some((item) => item.status === "failed"))
    return uni.showToast({
      title: "存在上传失败的图片，请重试或删除",
      icon: "none",
    });
  if (cycleMode.value) {
    if (needsOutsideReason.value && !outsideReason.value.trim()) return uni.showToast({ title: "请填写范围外原因", icon: "none" });
    try {
      if (!cycleForm.value) throw new Error("检查表尚未加载，请稍候");
      await cycleForm.value.submit({ latitude: location.value.latitude, longitude: location.value.longitude,
        outside_reason: outsideReason.value.trim() || undefined, photo_ids: photos.value.map(item => item.attachment!.id) });
    } catch (error) { uni.showToast({ title: error instanceof Error ? error.message : "提交失败", icon: "none", duration: 3000 }); }
    return;
  }
  const deviceId = elevatorId.value;
  const isElevator = !!deviceId;
  const result = isElevator ? elevatorResult.value : resultCode.value;
  if (isElevator && (!checklist.value || checkedCount.value !== checklist.value.items.length))
    return uni.showToast({ title: "请完成全部电梯检查项", icon: "none" });
  if (result === "abnormal" && !remark.value.trim())
    return uni.showToast({ title: "请填写异常说明", icon: "none" });
  if (isElevator && isBackfill.value && !backfillReason.value.trim())
    return uni.showToast({ title: "请填写补录原因", icon: "none" });
  if (needsOutsideReason.value && !outsideReason.value.trim())
    return uni.showToast({ title: "请填写范围外原因", icon: "none" });

  const hazards: (HazardRegistration & { item_key: string })[] = isElevator
    ? Object.entries(itemResults.value).filter(([, code]) => code !== "normal")
      .map(([key]) => ({ ...hazardRegistration(hazardDrafts.value[key]), item_key: key }))
    : [];
  submitting.value = true;
  try {
    const system = uni.getSystemInfoSync();
    const record = await submitPatrolCheckin(
      photos.value.map((item) => item.attachment!.id),
      {
        point_id: point.id,
        location_id: point.location_id || undefined,
        latitude: location.value.latitude,
        longitude: location.value.longitude,
        location_accuracy_m: location.value.accuracy,
        result_code: result,
        remark: remark.value.trim() || undefined,
        elevator: deviceId ? {
          elevator_id: deviceId,
          results: itemResults.value,
          handling_result: result === "abnormal" ? handlingResult.value.trim() : undefined,
          inspection_date: isBackfill.value ? inspectionDate.value : undefined,
          backfill_reason: isBackfill.value ? backfillReason.value.trim() : undefined,
          hazards,
        } : undefined,
        outside_reason: outsideReason.value.trim() || undefined,
        device_info:
          `${system.platform || ""} ${system.system || ""} ${system.model || ""}`.trim(),
      },
      student.value,
    );
    photos.value = [];
    await nextTick();
    remark.value = "";
    outsideReason.value = "";
    serverRequiresOutsideReason.value = false;
    resultCode.value = "normal";
    if (isElevator) resetElevatorAnswers();
    uni.showModal({
      title: "巡查打卡成功",
      content: `${record.elevator?.elevator_name || record.point_name}\n${record.range_status_label} · 距离 ${record.distance_m} 米`,
      showCancel: false,
      confirmText: "查看记录",
      success(result) {
        if (result.confirm)
          uni.navigateTo({
            url: `/pages/patrol-record-detail/index?id=${record.id}${student.value ? "&student=1" : ""}`,
          });
      },
    });
  } catch (error) {
    if (error instanceof Error && error.message.includes("范围外原因"))
      serverRequiresOutsideReason.value = true;
    uni.showToast({
      title: error instanceof Error ? error.message : "巡查打卡失败",
      icon: "none",
      duration: 3000,
    });
  } finally {
    submitting.value = false;
  }
}

onShow(loadPoints);
</script>

<template>
  <view class="page-shell patrol-page">
    <view class="hero">
      <view>
        <text class="kicker">后勤巡查</text>
        <text class="title">到达现场，拍照留痕</text>
        <text class="desc">定位距离由服务器复核，提交时间以服务器为准</text>
      </view>
      <button class="history-btn" @click="openHistory">我的记录</button>
    </view>

    <view class="card form-card">
      <text class="section-title">巡查地点</text>
      <picker
        :range="points"
        range-key="point_name"
        :value="selectedIndex"
        :disabled="loading || submitting || !points.length"
        @change="changePoint"
      >
        <view class="picker-field">
          <view
            ><text class="point-name">{{
              selectedPoint?.point_name ||
              (loading ? "加载中…" : loadError ? "位置加载失败" : "暂无可用地点")
            }}</text
            ><text class="point-desc">{{
              selectedPoint ? `允许打卡半径 ${selectedPoint.radius_m} 米` :
              (loadError || "请核对位置启用状态及账号的组织访问范围")
            }}</text></view
          >
          <text>›</text>
        </view>
      </picker>

      <template v-if="elevators.length">
        <text class="section-title result-title">巡查类型 / 电梯</text>
        <picker :range="elevatorChoices" range-key="label" :value="elevatorChoiceIndex" :disabled="loading || submitting" @change="changeElevator">
          <view class="picker-field">
            <text>{{ selectedElevator?.label || "请选择巡查类型" }}</text><text>›</text>
          </view>
        </picker>
      </template>

      <picker v-if="elevatorId" :range="['日管控','周排查','月调度']" :value="['daily','weekly','monthly'].indexOf(inspectionType)" :disabled="submitting" @change="changeInspectionType"><view class="picker-field result-title"><text>检查类型 {{ {daily:'日管控',weekly:'周排查',monthly:'月调度'}[inspectionType] }}</text><text>›</text></view></picker>

      <view class="location-box" :class="{ outside: isOutside }">
        <view class="grow">
          <text class="location-title">{{
            location
              ? isOutside
                ? "当前位置超出范围"
                : "当前位置在有效范围内"
              : "尚未获取当前位置"
          }}</text>
          <text class="location-desc">{{ locationDescription }}</text>
        </view>
        <button
          class="mini-btn"
          :loading="locating"
          :disabled="!locationAvailable"
          @click="locate"
        >
          {{ locationActionLabel }}
        </button>
      </view>

      <view class="photo-field">
        <ImageUploadPicker
          v-model="photos"
          :key="cycleMode ? 'cycle' : 'daily'"
          :scene="cycleMode ? 'patrol_elevator_evidence' : 'patrol_photo'"
          title="现场照片"
          required
          camera-only
          :max="6"
          :max-mb="2"
          :disabled="submitting"
        />
      </view>

      <ElevatorCycleForm v-if="cycleMode && elevatorId && activeCycleChecklist" ref="cycleForm" :key="`${elevatorId}-${inspectionType}`" :elevator-id="elevatorId" :inspection-type="inspectionType" :checklist="activeCycleChecklist" :business-date="businessDate" :can-backfill="canBackfill" @busy="submitting=$event" @submitted="cycleSubmitted"/>
      <view v-else-if="cycleMode" class="cycle-template-error">
        <text>{{ inspectionType === 'weekly' ? '周排查' : '月调度' }}检查清单尚未加载，请刷新重试。</text>
        <button class="mini-btn" :loading="loading" @click="loadPoints">重新加载检查清单</button>
      </view>
      <template v-else-if="elevatorId && checklist">
        <text class="section-title result-title">电梯日管控 · {{ checkedCount }}/{{ checklist.items.length }}</text>
        <picker
          v-if="canBackfill"
          mode="date"
          :value="inspectionDate || businessDate"
          :end="businessDate"
          :disabled="submitting"
          @change="changeInspectionDate"
        >
          <view class="picker-field">
            <text>检查日期 {{ inspectionDate || businessDate }}</text><text>›</text>
          </view>
        </picker>
        <textarea v-if="isBackfill" v-model="backfillReason" class="textarea" placeholder="请填写补录原因（必填）" maxlength="1000" />
        <text class="point-desc">√ 正常　× 不正常　○ 调试、维修　△ 已通知维保公司维修</text>
        <view v-for="item in checklist.items" :key="item.item_key" class="elevator-item">
          <text>{{ item.item_name }}</text>
          <view class="result-options elevator-options">
            <view
              v-for="option in checklist.results"
              :key="option.result_code"
              :aria-label="option.label"
              :class="{ active: itemResults[item.item_key] === option.result_code,
                        danger: itemResults[item.item_key] === option.result_code && option.result_code !== 'normal' }"
              @click="setDailyResult(item.item_key, option.result_code)"
            >{{ option.symbol }}</view>
          </view>
          <ElevatorHazardEntry
            v-if="itemResults[item.item_key] && itemResults[item.item_key] !== 'normal'"
            v-model="hazardDrafts[item.item_key]"
            :disabled="submitting"
            details
          />
        </view>
      </template>
      <template v-else-if="!cycleMode">
        <text class="section-title result-title">巡查结果</text>
        <view class="result-options">
          <view :class="{ active: resultCode === 'normal' }" @click="resultCode = 'normal'">正常</view>
          <view
            :class="{ active: resultCode === 'abnormal', danger: resultCode === 'abnormal' }"
            @click="resultCode = 'abnormal'"
          >异常</view>
        </view>
      </template>
      <textarea
        v-if="!cycleMode"
        v-model="remark"
        class="textarea"
        :placeholder="
          (elevatorId ? elevatorResult : resultCode) === 'abnormal'
            ? '请填写异常情况（必填）'
            : '巡查备注（选填）'
        "
        maxlength="2000"
      />
      <textarea
        v-if="!cycleMode && elevatorId && elevatorResult === 'abnormal'"
        v-model="handlingResult"
        class="textarea"
        placeholder="请填写异常情况处理结果（选填，可线下填写）"
        maxlength="2000"
      />
      <textarea
        v-if="needsOutsideReason"
        v-model="outsideReason"
        class="textarea outside-reason"
        placeholder="当前位置超出范围，请填写原因（必填）"
        maxlength="1000"
      />
    </view>

    <button
      class="btn-primary submit-btn"
      :loading="submitting"
      :disabled="loading || submitting || !points.length || !locationAvailable || (cycleMode && !activeCycleChecklist)"
      @click="submit"
    >
      {{ cycleMode ? '保存巡查记录' : '提交巡查打卡' }}
    </button>
  </view>
</template>

<style scoped lang="scss">
.cycle-template-error {
  display: flex;
  flex-direction: column;
  gap: 16rpx;
  margin-top: 28rpx;
  color: #bc2838;
  font-size: 24rpx;
  line-height: 1.6;
}
.elevator-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  padding: 14rpx 0;
  border-bottom: 1rpx solid #edf0f4;
}
.patrol-page {
  padding-bottom: 48rpx;
}
.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 30rpx;
  color: #fff;
  background: linear-gradient(135deg, #2376dc, #0d4da0);
  border-radius: 28rpx;
}
.kicker,
.title,
.desc {
  display: block;
}
.kicker {
  font-size: 19rpx;
  opacity: 0.72;
}
.title {
  margin-top: 7rpx;
  font-size: 31rpx;
  font-weight: 750;
}
.desc {
  margin-top: 7rpx;
  font-size: 18rpx;
  opacity: 0.72;
}
.history-btn {
  min-width: 120rpx;
  padding: 0 16rpx;
  color: #fff;
  background: rgba(255, 255, 255, 0.15);
  border: 1rpx solid rgba(255, 255, 255, 0.35);
  border-radius: 16rpx;
  font-size: 20rpx;
  line-height: 62rpx;
}
.form-card {
  margin-top: 22rpx;
}
.section-title {
  display: block;
  margin-bottom: 14rpx;
  font-size: 25rpx;
  font-weight: 700;
}
.picker-field,
.location-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 20rpx;
  background: #f5f8fc;
  border-radius: 18rpx;
}
.point-name,
.point-desc,
.location-title,
.location-desc {
  display: block;
}
.point-name,
.location-title {
  color: #26364a;
  font-size: 23rpx;
  font-weight: 650;
}
.point-desc,
.location-desc {
  margin-top: 6rpx;
  color: #8491a3;
  font-size: 18rpx;
}
.location-box {
  margin-top: 16rpx;
  border: 1rpx solid #d8e7fa;
}
.location-box.outside {
  background: #fff8e9;
  border-color: #f0c36e;
}
.grow {
  flex: 1;
  min-width: 0;
}
.mini-btn {
  margin-left: 16rpx;
  padding: 0 18rpx;
  color: #1769d2;
  background: #e8f2ff;
  border-radius: 14rpx;
  font-size: 20rpx;
  line-height: 58rpx;
}
.result-title {
  margin-top: 28rpx;
}
.photo-field {
  margin-top: 28rpx;
}
.result-options {
  display: flex;
  gap: 14rpx;
}
.result-options view {
  flex: 1;
  padding: 17rpx 0;
  color: #6f7c8e;
  background: #eef2f6;
  border-radius: 14rpx;
  text-align: center;
}
.result-options view.active {
  color: #147147;
  background: #e5f7ee;
  font-weight: 700;
}
.result-options view.danger {
  color: #bd2938;
  background: #fff0f1;
}
.elevator-options {
  flex: 0 0 45%;
  gap: 8rpx;
}
.elevator-options > view {
  min-width: 0;
}
.textarea {
  box-sizing: border-box;
  width: 100%;
  height: 150rpx;
  margin-top: 16rpx;
  padding: 18rpx;
  background: #f5f8fc;
  border-radius: 16rpx;
  font-size: 22rpx;
}
.outside-reason {
  background: #fff8e9;
}
.submit-btn {
  margin-top: 24rpx;
}
</style>
