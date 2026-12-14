<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import LocalQrCode from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/LocalQrCode.vue";
import {
  getPhoneBatch,
  getPhoneClassCode,
  phoneOptions,
  sessionLabel,
  sessionOptions,
  updatePhoneMissingReason,
  type PhoneBatch,
  type PhoneClass,
  type PhoneClassCode,
  type PhoneRecord,
} from "@plugins/edu/miniprogram/src/api/eduStudentPhone";
import { bootstrapStore } from "@/store/app";
import { hasPermission, showApiError } from "@/utils/permissions";

bootstrapStore();
const classes = ref<PhoneClass[]>([]);
const selected = ref("");
const code = ref<PhoneClassCode | null>(null);
const batch = ref<PhoneBatch | null>(null);
const loading = ref(false);
const batchId = ref("");
const requestedDate = ref("");
const editingStudentId = ref("");
const reasonDraft = ref("");
const savingReason = ref(false);
const reasonLength = computed(() => Array.from(reasonDraft.value).length);
const classIndex = computed(() => Math.max(0, classes.value.findIndex(item => item.value === selected.value)));
const className = computed(() => classes.value[classIndex.value]?.label || "暂无可操作班级");

onLoad(options => {
  selected.value = String(options?.class_id || "");
  batchId.value = String(options?.id || "");
  requestedDate.value = String(options?.date || "");
});
onShow(async () => {
  if (!hasPermission("phone:list")) return;
  loading.value = true;
  try {
    if (batchId.value) {
      if (hasPermission("phone:detail")) batch.value = await getPhoneBatch(batchId.value);
      return;
    }
    classes.value = await phoneOptions();
    if (!classes.value.some(item => item.value === selected.value)) {
      selected.value = classes.value[0]?.value || "";
    }
    await loadCode();
  } catch (error) {
    showApiError(error, "手机收缴加载失败");
  } finally {
    loading.value = false;
  }
});

let codeRequest = 0;
async function loadCode() {
  const request = ++codeRequest;
  code.value = null;
  if (!selected.value) return;
  try {
    const result = await getPhoneClassCode(selected.value);
    if (request === codeRequest) code.value = result;
  } catch (error) {
    if (request === codeRequest) showApiError(error, "班级二维码加载失败");
  }
}
function selectClass(value: unknown) {
  selected.value = classes.value[Number(value)]?.value || "";
  void loadCode();
}
function openRecords() {
  const date = requestedDate.value ? "&date=" + encodeURIComponent(requestedDate.value) : "";
  uni.navigateTo({ url: "/pages/phone-records/index?class_id=" + encodeURIComponent(selected.value) + date });
}
function openReasonEditor(row: PhoneRecord) {
  if (!hasPermission("phone:detail") || row.collected_at) return;
  editingStudentId.value = row.student_id;
  reasonDraft.value = row.remark || "";
}
function toggleReasonEditor(row: PhoneRecord) {
  if (editingStudentId.value === row.student_id) {
    editingStudentId.value = "";
    reasonDraft.value = "";
    return;
  }
  openReasonEditor(row);
}
function viewReason(row: PhoneRecord) {
  if (!row.remark) return;
  const canEdit = hasPermission("phone:detail");
  uni.showModal({
    title: "未交手机原因",
    content: row.remark,
    showCancel: canEdit,
    confirmText: canEdit ? "修改" : "关闭",
    cancelText: "关闭",
    success: result => {
      if (result.confirm) openReasonEditor(row);
    },
  });
}
function compactReason(value: string) {
  const characters = Array.from(value);
  return characters.length > 8 ? `${characters.slice(0, 8).join("")}...` : value;
}
function cancelReasonEdit() {
  editingStudentId.value = "";
  reasonDraft.value = "";
}
async function saveReason(row: PhoneRecord) {
  const reason = reasonDraft.value.trim();
  if (!reason) {
    uni.showToast({ title: "请填写未交原因", icon: "none" });
    return;
  }
  if (Array.from(reason).length > 20) {
    uni.showToast({ title: "原因不能超过20字", icon: "none" });
    return;
  }
  savingReason.value = true;
  try {
    await updatePhoneMissingReason(batchId.value, row.student_id, reason);
    row.remark = reason;
    cancelReasonEdit();
    uni.showToast({ title: "原因已保存", icon: "success" });
  } catch (error) {
    showApiError(error, "保存未交原因失败");
  } finally {
    savingReason.value = false;
  }
}
function timeRange(value: string) {
  const [hour = 0, minute = 0] = value.split(":").map(Number);
  const end = hour * 60 + minute + 30;
  return value.slice(0, 5) + "–" + String(Math.floor(end / 60)).padStart(2, "0") + ":" + String(end % 60).padStart(2, "0");
}
</script>

<template>
  <view class="page-shell">
    <view v-if="!hasPermission('phone:list')" class="card">
      <text class="hint">当前账号没有手机收缴查看权限。</text>
      <navigator v-if="hasPermission('phone:submit')" url="/pages/phone-submit/index">前往手机上交</navigator>
    </view>
    <template v-else-if="batchId">
      <view v-if="batch" class="card">
        <text class="title-md">{{ batch.class_name }}</text>
        <text class="hint">{{ batch.date }} · {{ sessionLabel(batch.session) }} · 已上交 {{ batch.collected_count }} 人</text>
        <view v-for="row in batch.roster" :key="row.student_id" class="record">
          <view class="record-row" :class="{ clickable: !row.collected_at && hasPermission('phone:detail') }" @tap="toggleReasonEditor(row)">
            <view class="record-info">
              <text class="student-name">{{ row.student_name }} · {{ row.student_no }}</text>
              <text class="hint">{{ row.collected_at || '未上交' }}</text>
            </view>
            <text
              v-if="!row.collected_at && row.remark"
              class="reason-preview"
              @tap.stop="viewReason(row)"
            >{{ compactReason(row.remark) }}</text>
            <text
              v-else-if="!row.collected_at && hasPermission('phone:detail')"
              class="reason-action"
              @tap.stop="openReasonEditor(row)"
            >填写原因</text>
          </view>
          <view v-if="editingStudentId === row.student_id" class="reason-editor">
            <textarea
              v-model="reasonDraft"
              class="reason-input"
              maxlength="20"
              auto-height
              placeholder="填写未交手机原因（最多20字）"
            />
            <view class="reason-footer">
              <text class="reason-count">{{ reasonLength }}/20</text>
              <view class="btn-group">
                <button size="mini" :disabled="savingReason" @tap="cancelReasonEdit">取消</button>
                <button size="mini" type="primary" :disabled="savingReason" @tap="saveReason(row)">
                  {{ row.remark ? "保存修改" : "提交" }}
                </button>
              </view>
            </view>
          </view>
        </view>
      </view>
      <view v-else class="card hint">{{ loading ? '加载中…' : '暂无可查看明细' }}</view>
    </template>
    <template v-else>
      <view class="card">
        <text class="title-md">班级二维码</text>
        <picker :range="classes" range-key="label" :value="classIndex" :disabled="loading || !classes.length" @change="selectClass($event.detail.value)">
          <view class="input class-picker">{{ className }} ⌄</view>
        </picker>
        <view v-if="code" class="qr-panel">
          <LocalQrCode :text="code.token" />
          <text class="hint">请学生打开「手机上交」扫码，三个时段共用此码。</text>
          <text v-for="slot in sessionOptions" :key="slot.value" class="hint">{{ slot.label }} {{ timeRange(code.windows[slot.value]) }}</text>
        </view>
        <button v-if="selected && !code && !loading" class="btn-ghost" @tap="loadCode">重新加载二维码</button>
      </view>
      <button class="btn-primary" :disabled="loading" @tap="openRecords">查看批次记录</button>
    </template>
  </view>
</template>

<style scoped>
.title-md { font-size: 32rpx; font-weight: 700; }
.hint { display: block; color: var(--hq-body); font-size: 24rpx; margin-top: 10rpx; }
.class-picker { margin-top: 20rpx; }
.qr-panel { display: flex; flex-direction: column; align-items: center; margin-top: 22rpx; text-align: center; }
.record { padding: 18rpx 0; border-bottom: 1px solid var(--hq-line); }
.record-row { display: flex; align-items: center; gap: 16rpx; }
.record-row.clickable { cursor: pointer; }
.record-info { flex: 1; min-width: 0; }
.student-name { display: block; overflow-wrap: anywhere; }
.reason-preview, .reason-action { flex: none; max-width: 240rpx; color: #1a4f8b; font-size: 24rpx; }
.reason-action { color: #738198; }
.reason-editor { margin-top: 14rpx; padding: 16rpx; background: #f5f7fb; border-radius: 12rpx; }
.reason-input { width: 100%; min-height: 88rpx; box-sizing: border-box; font-size: 26rpx; }
.reason-footer { display: flex; justify-content: flex-end; align-items: center; gap: 4rpx; margin-top: 10rpx; }
.reason-count { margin-right: auto; color: #8993a2; font-size: 22rpx; }
.footer-footer {
  display: flex;
  justify-content: space-between; /* 左边文字，右边按钮组，自动撑开 */
  align-items: center;
  margin-top: 10rpx;
}

/* 2. 右侧按钮组：内部紧凑排列 */
.btn-group {
  display: flex;
  align-items: center;
  gap: 12rpx; /* 这里才是控制“取消”和“提交”之间距离的地方，觉得宽就改小 */
}
.btn-primary { margin-top: 20rpx; }
</style>
