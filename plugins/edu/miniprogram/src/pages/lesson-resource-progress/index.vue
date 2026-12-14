<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { onLoad, onShow, onPullDownRefresh } from "@dcloudio/uni-app";
import {
  hasPermission,
  confirmAction,
  showApiError,
} from "@/utils/permissions";
import { formatLocalDateTime } from "@/utils/dateTime";
import RepairImageGallery from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/RepairImageGallery.vue";
import { repairStatusLabel } from "@plugins/edu/miniprogram/src/api/eduRepairOrder";
import {
  courseFaultProgress,
  decideCourseFault,
  resourceSessionKey,
  type LessonRef,
  type CourseProgress,
} from "@plugins/edu/miniprogram/src/api/eduLessonResources";
const row = ref<CourseProgress | null>(null),
  loading = ref(false),
  saving = ref(false),
  error = ref(""),
  note = ref("");
let faultId = "",
  refFor: LessonRef = { org_id: "", day: "", occurrence_key: "" },
  sequence = 0;
const canAccept = computed(
  () =>
    row.value?.can_accept &&
    hasPermission("repair_order:accept") &&
    row.value.status_code === "pending_acceptance",
);
async function load() {
  if (saving.value) return;
  const request = ++sequence,
    actor = resourceSessionKey();
  row.value = null;
  loading.value = true;
  error.value = "";
  note.value = "";
  try {
    if (
      !hasPermission("education:lab:confirm") &&
      !hasPermission("education:lab:reserve")
    )
      throw new Error("暂无课程维修进度查看权限");
    if (
      !faultId ||
      !refFor.org_id ||
      !refFor.occurrence_key ||
      !/^\d{4}-\d{2}-\d{2}$/.test(refFor.day)
    )
      throw new Error("工单来源信息不完整，请从课程或我的课程报障重新进入");
    const result = await courseFaultProgress(faultId, refFor);
    if (request === sequence && actor === resourceSessionKey())
      row.value = result;
  } catch (reason) {
    if (request === sequence)
      error.value =
        reason instanceof Error ? reason.message : "维修进度加载失败";
  } finally {
    if (request === sequence) loading.value = false;
    uni.stopPullDownRefresh();
  }
}
async function decide(approved: boolean) {
  const actor = resourceSessionKey();
  const current = row.value;
  if (!current || !canAccept.value || saving.value) return;
  if (!approved && !note.value.trim())
    return uni.showToast({ title: "退回维修必须填写原因", icon: "none" });
  if (
    !(await confirmAction(
      approved ? "确认验收通过" : "确认退回维修",
      approved
        ? "请确认机器已经恢复正常使用。"
        : "将反馈原因并交由后勤继续维修。",
    ))
  )
    return;
  if (saving.value || row.value !== current || actor !== resourceSessionKey())
    return;
  saving.value = true;
  try {
    await decideCourseFault(faultId, approved, {
      ...refFor,
      version_no: current.version_no,
      note: note.value.trim(),
    });
    if (actor !== resourceSessionKey()) return;
    saving.value = false;
    await load();
    uni.showToast({
      title: approved ? "验收已通过，请重新核对课程资源" : "已退回维修",
      icon: "none",
    });
  } catch (reason) {
    showApiError(reason, "操作失败，请刷新工单后重试");
  } finally {
    saving.value = false;
  }
}
watch(resourceSessionKey, () => {
  ++sequence;
  row.value = null;
  note.value = "";
  loading.value = false;
});
onLoad((query) => {
  faultId = String(query?.fault_id || "");
  refFor = {
    org_id: String(query?.org_id || ""),
    day: String(query?.day || ""),
    occurrence_key: String(query?.occurrence_key || ""),
  };
});
onShow(() => void load());
onPullDownRefresh(() => void load());
</script>
<template>
  <view class="page">
    <view v-if="loading" class="state">加载维修进度中…</view>
    <view v-else-if="error" class="state error" @tap="load"
      >{{ error }}，点击重试</view
    >
    <template v-else-if="row">
      <view class="card"
        ><view class="between"
          ><text class="title">{{ row.order_no }}</text
          ><text class="badge">{{
            repairStatusLabel(row.status_code)
          }}</text></view
        ><text class="meta">{{ row.fault_description }}</text
        ><text class="meta">维修负责人：{{ row.handler_name || "待安排" }}</text
        ><text class="meta"
          >预计完成：{{ formatLocalDateTime(row.expected_completed_at) }}</text
        ><button size="mini" :disabled="saving" @tap="load">
          刷新进度
        </button></view
      >
      <view class="card"
        ><text class="section">报障现场照片</text
        ><RepairImageGallery :images="row.report_images" /><text
          v-if="!row.report_images.length"
          class="meta"
          >暂无照片</text
        ></view
      >
      <view
        v-if="row.completion_note || row.completion_images.length"
        class="card"
        ><text class="section">维修完工情况</text
        ><text class="meta">{{ row.completion_note || "暂无完工说明" }}</text
        ><RepairImageGallery :images="row.completion_images"
      /></view>
      <view v-if="canAccept" class="card"
        ><text class="section">现场验收</text
        ><text class="meta"
          >请核实机器可正常使用后验收；退回维修时必须说明原因。</text
        ><textarea
          v-model="note"
          :maxlength="2000"
          :disabled="saving"
          placeholder="填写验收意见或退回原因"
        /><view class="actions"
          ><button :loading="saving" :disabled="saving" @tap="decide(false)">
            退回维修</button
          ><button
            class="primary"
            :loading="saving"
            :disabled="saving"
            @tap="decide(true)"
          >
            验收通过
          </button></view
        ></view
      >
      <view
        v-else-if="row.status_code === 'pending_acceptance'"
        class="card meta"
        >工单待原报障人验收；验收需独立授权。</view
      >
      <view class="card"
        ><text class="section">维修时间线</text
        ><view v-for="item in row.progress" :key="item.id" class="event"
          ><text class="meta"
            >{{ formatLocalDateTime(item.created_at) }} ·
            {{ item.operator_name_snapshot }}</text
          ><text class="event-note">{{ item.note }}</text
          ><RepairImageGallery :images="item.images || []" /></view
        ><text v-if="!row.progress.length" class="meta"
          >暂无处理记录</text
        ></view
      >
    </template>
  </view>
</template>
<style scoped lang="scss">
.page {
  padding: 26rpx;
  background: #f3f6fb;
  min-height: 100vh;
  box-sizing: border-box;
  padding-bottom: calc(36rpx + env(safe-area-inset-bottom));
}
.card {
  background: #fff;
  border-radius: 18rpx;
  padding: 28rpx;
  margin-bottom: 22rpx;
}
.between,
.actions {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 18rpx;
  flex-wrap: wrap;
}
.title {
  color: #183456;
  font-size: 29rpx;
  font-weight: 700;
  overflow-wrap: anywhere;
}
.badge {
  color: #1769d2;
  background: #edf4ff;
  border-radius: 8rpx;
  padding: 8rpx 12rpx;
  font-size: 23rpx;
}
.section {
  font-size: 29rpx;
  font-weight: 600;
  color: #223b59;
}
.meta {
  display: block;
  margin-top: 16rpx;
  font-size: 24rpx;
  color: #73839a;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.card > button {
  margin: 22rpx 0 0;
  color: #1769d2;
}
.event {
  padding: 18rpx 0;
  border-bottom: 1rpx solid #edf1f7;
}
.event-note {
  display: block;
  margin-top: 12rpx;
  font-size: 27rpx;
  color: #30465f;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.7;
}
textarea {
  width: 100%;
  height: 180rpx;
  box-sizing: border-box;
  background: #f8fafc;
  border: 1rpx solid #dce4ef;
  border-radius: 12rpx;
  font-size: 26rpx;
  line-height: 1.6;
  padding: 18rpx;
  margin-top: 20rpx;
}
.actions {
  margin-top: 22rpx;
}
.actions button {
  flex: 1;
  font-size: 26rpx;
  margin: 0;
}
.primary {
  background: #1769d2;
  color: #fff;
}
.state {
  padding: 60rpx 20rpx;
  text-align: center;
  color: #73839a;
  font-size: 26rpx;
  line-height: 1.8;
}
.error {
  color: #bf5b17;
}
</style>
