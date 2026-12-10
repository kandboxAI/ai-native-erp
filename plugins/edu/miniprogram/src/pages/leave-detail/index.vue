<script setup lang="ts">
import StudentAvatar from "@plugins/edu/miniprogram/src/components/StudentAvatar.vue";
import { computed, ref } from "vue";
import { onHide, onLoad, onShow, onUnload } from "@dcloudio/uni-app";
import { fileUrl } from "@/api/systemFile";
import LocalQrCode from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/LocalQrCode.vue";
import StatusBadge from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/StatusBadge.vue";
import {
  getStudentLeaveDetail,
  extendStudentLeave,
  cancelStudentLeave,
  returnStudentLeave,
  checkInStudentLeave,
  getStudentGatePass,
  leaveStatusLabel,
  type StudentLeaveRow,
} from "@plugins/edu/miniprogram/src/api/eduStudentLeave";

import { appStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import {
  hasPermission,
  confirmAction,
  showApiError,
} from "@/utils/permissions";
const acting = ref(false);
const id = ref("");
const loading = ref(true);
const row = ref<StudentLeaveRow | null>(null);
const consentUrls = computed(() => (row.value?.guardian_consent_files ?? []).map(file => fileUrl(file.url)));

function previewConsent(url: string) {
  uni.previewImage({ current: url, urls: consentUrls.value });
}

function openGuardianConfirmation() {
  const taskId = row.value?.guardian_confirmation_task_id;
  if (taskId) uni.navigateTo({ url: `/pages/todo-detail/index?id=${taskId}` });
}
const gateToken = ref("");
const gateVisible = ref(false);
const gateLoading = ref(false);
const gateExpiresAt = ref(0);
const clock = ref(Date.now());
let clockTimer: ReturnType<typeof setInterval> | undefined;
let gateRequest = 0;

function leaveTime(value: string) {
  const iso = value.replace(" ", "T");
  return Date.parse(/(?:Z|[+-]\d{2}:?\d{2})$/.test(iso) ? iso : `${iso}+08:00`);
}

const canCheckInNow = computed(() => !!row.value?.can_check_in && clock.value >= leaveTime(row.value.from_at));
const canShowGate = computed(() => canCheckInNow.value && !!row.value && clock.value < leaveTime(row.value.to_at));
const gateSeconds = computed(() => Math.max(0, Math.ceil((gateExpiresAt.value - clock.value) / 1000)));

function closeGatePass() {
  ++gateRequest;
  gateVisible.value = false;
  gateLoading.value = false;
  gateToken.value = "";
  gateExpiresAt.value = 0;
}

function updateClock() {
  clock.value = Date.now();
  if (!canShowGate.value && gateVisible.value) closeGatePass();
}

function stopGateDisplay() {
  clearInterval(clockTimer);
  closeGatePass();
}
onHide(stopGateDisplay);
onUnload(stopGateDisplay);

async function showGatePass() {
  updateClock();
  if (!row.value || !canShowGate.value || acting.value || gateLoading.value) return;
  gateVisible.value = true;
  gateLoading.value = true;
  const request = ++gateRequest;
  const requestedAt = clock.value;
  try {
    const result = await getStudentGatePass(row.value.id);
    if (request !== gateRequest) return;
    updateClock();
    if (request !== gateRequest) return;
    gateToken.value = result.token;
    gateExpiresAt.value = requestedAt + result.expires_in * 1000;
  } catch (error) {
    if (request === gateRequest) {
      closeGatePass();
      showApiError(error, "获取通行码失败");
    }
  } finally {
    if (request === gateRequest) gateLoading.value = false;
  }
}
async function checkIn() {
  if (!row.value || acting.value) return;
  acting.value = true;
  const leaveId = row.value.id;
  try {
    const location = await new Promise<UniApp.GetLocationSuccess>((resolve, reject) =>
      uni.getLocation({ type: "gcj02", isHighAccuracy: true, success: resolve,
        fail: () => reject(new Error("无法获取当前位置，请检查微信定位权限后重试")) }),
    );
    await checkInStudentLeave(leaveId, { latitude: location.latitude, longitude: location.longitude, accuracy: location.accuracy });
    closeGatePass();
    uni.showToast({ title: "回校打卡成功", icon: "success" });
    await loadDetail();
  } catch (error) {
    showApiError(error, "回校打卡失败");
  } finally {
    acting.value = false;
  }
}
const extensionVisible = ref(false);
const extensionDate = ref("");
const extensionTime = ref("17:00");
const extensionReason = ref("");
const extensionKeyboardHeight = ref(0);

function updateExtensionKeyboard(event: { detail: { height: number } }) {
  extensionKeyboardHeight.value = extensionVisible.value ? Math.max(0, event.detail.height || 0) : 0;
}

function hideExtension() {
  if (extensionKeyboardHeight.value > 0) uni.hideKeyboard();
  extensionKeyboardHeight.value = 0;
  extensionVisible.value = false;
}

function openExtension() {
  extensionDate.value = row.value?.to_at.slice(0, 10) || "";
  extensionTime.value = row.value?.to_at.slice(11, 16) || "17:00";
  extensionReason.value = "";
  extensionKeyboardHeight.value = 0;
  extensionVisible.value = true;
}
function closeExtension() {
  if (!acting.value) hideExtension();
}
async function submitExtension() {
  if (!row.value || acting.value) return;
  if (!extensionReason.value.trim()) {
    uni.showToast({ title: "请填写续假原因", icon: "none" });
    return;
  }
  acting.value = true;
  try {
    await extendStudentLeave(row.value.id, {
      to_at: `${extensionDate.value}T${extensionTime.value}:00`,
      reason: extensionReason.value.trim(),
    });
    hideExtension();
    uni.showToast({ title: "续假已提交班主任审批", icon: "none" });
    await loadDetail();
  } catch (error) {
    showApiError(error);
  } finally {
    acting.value = false;
  }
}
const applicantLabel = computed(
  () =>
    ({ homeroom: "教师代录", parent: "家长申请", student: "本人申请" })[
      row.value?.applicant_type || "student"
    ],
);

onLoad((options) => {
  id.value = String(options?.id || "");
});
onShow(() => {
  updateClock();
  clearInterval(clockTimer);
  clockTimer = setInterval(updateClock, 1000);
  void loadDetail();
});

async function loadDetail() {
  if (!id.value) {
    loading.value = false;
    return;
  }
  loading.value = true;
  try {
    row.value = await getStudentLeaveDetail(id.value);
  } catch (error) {
    uni.showToast({
      title: (error as Error).message || "请假详情加载失败",
      icon: "none",
    });
  } finally {
    loading.value = false;
  }
}
const canCancel = computed(
  () =>
    row.value?.status === "submitted" &&
    row.value.applicant_user_id === appStore.state.account?.userId &&
    hasPermission("student_leave:cancel"),
);
const canReturn = computed(
  () =>
    row.value?.status === "approved" && hasPermission("student_leave:return"),
);
async function act(action: "cancel" | "return") {
  if (!row.value || acting.value) return;
  if (
    !(await confirmAction(
      action === "cancel" ? "撤回请假" : "确认销假",
      action === "cancel"
        ? "确认撤回本次请假申请？"
        : "确认学生已返校？销假会同步更新对应考勤。",
    ))
  )
    return;
  acting.value = true;
  try {
    row.value = await (action === "cancel"
      ? cancelStudentLeave(row.value.id)
      : returnStudentLeave(row.value.id));
  } catch (error) {
    showApiError(error);
  } finally {
    acting.value = false;
  }
}
</script>

<template>
  <view class="page-shell">
    <view v-if="loading" class="empty-state"><text>加载中...</text></view>
    <template v-else-if="row">
      <view class="card student">
        <StudentAvatar :url="row.student_avatar_url" :name="row.student_name" :size="84" />
        <view class="grow">
          <view class="row between">
            <text class="name">{{ row.student_name }}</text>
            <StatusBadge :status="leaveStatusLabel(row.status)" />
          </view>
          <text class="meta">{{ row.class_name }} · {{ row.student_no }}</text>
        </view>
      </view>

      <view class="card">
        <view class="info"
          ><text>单号</text><text>{{ row.request_no }}</text></view
        >
        <view class="info"
          ><text>类型</text><text>{{ row.leave_type }}</text></view
        >
        <view v-if="row.leave_scope_code" class="info">
          <text>请假范围</text><text>{{ row.leave_scope_code === "off_campus" ? "外出请假" : "校内请假" }}</text>
        </view>
        <view class="info">
          <text>时段</text>
          <view class="leave-period">
            <view>{{ row.from_at }} ~ {{ row.to_at }}（{{ row.leave_days }}天）</view>
            <button v-if="row.can_extend" class="leave-text-button leave-extension-button" :disabled="acting" @tap="openExtension">
              申请续假
            </button>
          </view>
        </view>
        <view class="info"
          ><text>来源</text><text>{{ applicantLabel }}</text></view
        >
        <view class="info"
          ><text>申请人</text><text>{{ row.applicant_name }}</text></view
        >
        <view v-if="row.current_task_name" class="info"
          ><text>当前节点</text><text>{{ row.current_task_name }}</text></view
        >
        <view v-if="row.returned_at && row.leave_scope_code !== 'off_campus'" class="info"
          ><text>回校确认时间</text><text>{{ row.returned_at }}</text></view
        >
        <view class="info"
          ><text>提交时间</text><text>{{ row.created_at }}</text></view
        >
        <view class="reason">
          <text>事由</text>
          <text>{{ row.reason }}</text>
        </view>
      </view>

      <view v-if="row.guardian_confirmation_task_id || consentUrls.length" class="card">
        <button v-if="row.guardian_confirmation_task_id" class="btn-primary"
          @tap="openGuardianConfirmation">
          办理家长同意确认
        </button>
        <template v-if="consentUrls.length">
          <text class="title-md">家长同意凭证</text>
          <image v-for="url in consentUrls" :key="url" :src="url" class="consent-image"
            mode="aspectFill" @tap="previewConsent(url)" />
        </template>
      </view>

      <view v-if="row.can_check_in || (row.leave_scope_code === 'off_campus' && row.returned_at)" class="card">
        <text class="title-md">外出通行</text>
        <view v-if="row.returned_at" class="return-status">
          <text>已回校</text>
          <text class="muted text-sm">回校确认时间 {{ row.returned_at }}</text>
        </view>
        <template v-else>
          <view v-if="canCheckInNow" class="leave-actions">
            <button v-if="canShowGate" class="btn-primary" :disabled="acting" @tap="showGatePass">
              出示通行码
            </button>
            <button :class="canShowGate ? 'btn-ghost' : 'btn-primary'" :loading="acting" :disabled="acting" @tap="checkIn">
              回校打卡
            </button>
          </view>
          <text v-else class="muted text-sm leave-actions">尚未到允许外出的时间</text>
        </template>
      </view>
      <view v-if="row.return_reminder_closed_at" class="card">
        <text class="title-md">未归核实记录</text>
        <view class="info"><text>关闭提醒时间</text><text>{{ row.return_reminder_closed_at }}</text></view>
        <view class="reason"><text>核实说明</text><text>{{ row.return_reminder_close_reason }}</text></view>
        <text v-if="!row.returned_at" class="muted text-sm">已关闭自动提醒，尚未销假；学生返校后仍需打卡或由老师确认销假。</text>
      </view>
      <view v-if="row.extensions?.length" class="card">
        <text class="title-md">续假记录</text>
        <view
          v-for="extension in row.extensions"
          :key="extension.id"
          class="log"
        >
          <text>{{ extension.previous_to_at }} → {{ extension.to_at }}</text>
          <StatusBadge :status="leaveStatusLabel(extension.status_code)" />
          <text v-if="extension.is_overdue" class="muted text-sm"
            >逾期续假</text
          >
          <text>{{ extension.reason }}</text>
          <text class="muted text-sm">申请时间 {{ extension.created_at }}</text>
        </view>
      </view>
      <view v-if="canCancel || canReturn" class="card"
        ><button
          v-if="canCancel"
          class="btn-ghost"
          :disabled="acting"
          @tap="act('cancel')"
        >
          撤回申请</button
        ><button
          v-if="canReturn"
          class="btn-primary"
          :loading="acting"
          @tap="act('return')"
        >
          确认返校销假
        </button></view
      >
      <view class="card">
        <text class="title-md">审批记录</text>
        <view v-if="row.approval_logs?.length" class="logs">
          <view
            v-for="(item, index) in row.approval_logs"
            :key="index"
            class="log"
          >
            <text class="log-title">{{ item.role }} · {{ item.action }}</text>
            <text class="log-meta">{{ item.at }}</text>
            <text v-if="item.note" class="log-note">{{ item.note }}</text>
          </view>
        </view>
        <view v-else class="muted text-sm">暂无审批记录</view>
      </view>
    </template>
    <view v-else class="empty-state"><text>未找到请假记录</text></view>
    <view v-if="extensionVisible && row && row.can_extend" class="leave-sheet-overlay"
      :style="{ bottom: `${extensionKeyboardHeight}px` }">
      <view class="leave-sheet-mask" @tap="closeExtension" @touchmove.stop.prevent />
      <view class="leave-sheet extension-sheet" :class="{ 'extension-sheet-keyboard': extensionKeyboardHeight > 0 }"
        role="dialog" aria-label="申请续假">
        <view class="extension-sheet-heading">
          <text class="title-md">申请续假</text>
          <button class="leave-text-button" :disabled="acting" @tap="closeExtension">关闭</button>
        </view>
        <view class="extension-fields">
          <text class="muted text-sm">当前批准至 {{ row.to_at }}</text>
          <view class="extension-end-fields">
            <picker mode="date" :start="row.to_at.slice(0, 10)" :value="extensionDate" :disabled="acting"
              @change="extensionDate = $event.detail.value">
              <text>新的结束日期</text>
              <view class="extension-input">{{ extensionDate }}</view>
            </picker>
            <picker mode="time" :value="extensionTime" :disabled="acting" @change="extensionTime = $event.detail.value">
              <text>新的结束时间</text>
              <view class="extension-input">{{ extensionTime }}</view>
            </picker>
          </view>
          <text class="extension-reason-label">续假原因</text>
          <textarea v-model="extensionReason" class="extension-input extension-reason"
            :fixed="true" :adjust-position="false" :disabled="acting" maxlength="500"
            placeholder="请填写续假原因" @keyboardheightchange="updateExtensionKeyboard" />
        </view>
        <button class="btn-primary extension-submit" :loading="acting" :disabled="acting" @tap="submitExtension">
          提交班主任审批
        </button>
      </view>
    </view>
    <view v-if="gateVisible" class="leave-sheet-overlay">
      <view class="leave-sheet-mask" @tap="closeGatePass" @touchmove.stop.prevent />
      <view class="leave-sheet leave-pass-sheet" role="dialog" aria-label="外出通行码" @touchmove.stop.prevent>
        <button class="leave-pass-close leave-text-button" aria-label="关闭通行码" @tap="closeGatePass">关闭</button>
        <view class="leave-pass-body">
          <LocalQrCode v-if="gateToken && gateSeconds > 0" :text="gateToken" />
          <text v-else-if="gateLoading" class="muted">正在获取通行码…</text>
          <button v-else class="btn-primary" @tap="showGatePass">刷新通行码</button>
        </view>
        <text v-if="gateToken && gateSeconds > 0" class="muted text-sm">{{ gateSeconds }} 秒后失效</text>
        <text v-else-if="!gateLoading" class="muted text-sm">通行码已过期</text>
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.consent-image {
  width: 144rpx;
  height: 144rpx;
  margin-right: 12rpx;
  border-radius: 12rpx;
}

.leave-actions {
  display: flex;
  flex-direction: column;
  gap: 12rpx;
  margin-top: 16rpx;
}
.leave-actions button {
  width: 100%;
  margin: 0;
}
.leave-period {
  flex: 1;
  min-width: 0;
  color: #24344c;
}
.leave-text-button {
  padding: 0 16rpx;
  color: #25568e;
  background: transparent;
  font-size: 27rpx;
}
.leave-extension-button {
  width: fit-content;
  margin: 4rpx 0 0;
  padding: 0;
}
.leave-text-button::after {
  border: 0;
}
.return-status {
  display: flex;
  flex-direction: column;
  gap: 6rpx;
  margin-top: 12rpx;
}
.leave-sheet-overlay {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: flex;
  align-items: flex-end;
  justify-content: center;
}
.leave-sheet-mask {
  position: absolute;
  inset: 0;
  background: rgb(14 25 43 / 48%);
}
.leave-sheet {
  position: relative;
  box-sizing: border-box;
  width: 100%;
  max-width: 520px;
  padding: 24rpx 24rpx calc(30rpx + env(safe-area-inset-bottom));
  border-radius: 26rpx 26rpx 0 0;
  background: white;
}
.leave-pass-sheet {
  padding-top: 58rpx;
  text-align: center;
}
.extension-sheet {
  display: flex;
  flex-direction: column;
  max-height: min(85vh, 100%);
}
.extension-sheet-keyboard {
  padding-bottom: 24rpx;
}
.extension-fields {
  min-height: 0;
  overflow-y: auto;
}
.extension-sheet-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
}
.extension-sheet-heading button {
  margin: 0;
}
.extension-end-fields {
  display: flex;
  gap: 16rpx;
  margin-top: 24rpx;
  font-size: 25rpx;
}
.extension-end-fields picker {
  flex: 1;
  min-width: 0;
}
.extension-input {
  box-sizing: border-box;
  width: 100%;
  margin-top: 8rpx;
  padding: 16rpx;
  border-radius: 12rpx;
  background: #f2f5f9;
  font-size: 27rpx;
}
.extension-reason-label {
  display: block;
  margin-top: 20rpx;
  font-size: 25rpx;
}
.extension-reason {
  height: 144rpx;
}
.extension-submit {
  margin-top: 20rpx;
  flex-shrink: 0;
}
.leave-pass-close {
  position: absolute;
  top: 8rpx;
  right: 16rpx;
}
.leave-pass-body {
  min-height: 220px;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 8rpx;
}
.student {
  display: flex;
  align-items: center;
  gap: 18rpx;
}
.name {
  font-size: 30rpx;
  font-weight: 700;
}
.meta {
  display: block;
  margin-top: 8rpx;
  color: #8d97a6;
  font-size: 21rpx;
}
.info {
  display: flex;
  padding: 16rpx 0;
  border-bottom: 1rpx solid #f0f3f7;
  font-size: 24rpx;
}
.info text:first-child {
  width: 160rpx;
  color: #8a95a5;
}
.info text:last-child {
  flex: 1;
  color: #24344c;
}
.reason {
  display: flex;
  flex-direction: column;
  gap: 10rpx;
  margin-top: 18rpx;
  padding: 18rpx;
  background: #f6f8fb;
  border-radius: 16rpx;
  font-size: 24rpx;
}
.reason text:first-child {
  color: #8a95a5;
  font-size: 21rpx;
}
.logs {
  margin-top: 18rpx;
}
.log + .log {
  margin-top: 16rpx;
  padding-top: 16rpx;
  border-top: 1rpx solid #eef1f5;
}
.log-title {
  display: block;
  font-size: 25rpx;
  font-weight: 650;
}
.log-meta,
.log-note {
  display: block;
  margin-top: 6rpx;
  color: #8a95a5;
  font-size: 21rpx;
}
</style>
