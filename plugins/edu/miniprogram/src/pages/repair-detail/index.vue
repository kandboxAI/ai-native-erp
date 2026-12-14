<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import StatusBadge from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/StatusBadge.vue";
import RepairImageGallery from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/RepairImageGallery.vue";
import RepairImagePicker from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/RepairImagePicker.vue";
import { appStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { resourceContext, myCourseFaults, progressUrl } from "@plugins/edu/miniprogram/src/api/eduLessonResources";
import {
  acceptRepairOrder,
  acceptRepairResult,
  addRepairProgress,
  cancelRepairOrder,
  getRepairOrder,
  outsourceRepairOrder,
  rejectRepairOrder,
  rejectRepairResult,
  repairStatusLabel,
  submitRepairAcceptance,
  type RepairOrder,
  type RepairUploadItem,
} from "@plugins/edu/miniprogram/src/api/eduRepairOrder";

type ActionMode = "" | "accept" | "progress" | "outsource" | "complete" | "reject" | "acceptance-reject";
const id = ref("");
const handleMode = ref(false);
const loading = ref(true);
const acting = ref(false);
const row = ref<RepairOrder | null>(null);
const actionMode = ref<ActionMode>("");
const progressImages = ref<RepairUploadItem[]>([]);
const completionImages = ref<RepairUploadItem[]>([]);
const form = reactive({
  handler_name: "",
  expected_date: "",
  note: "",
  outsource_unit: "",
  outsource_person: "",
  outsource_phone: "",
  outsource_reason: "",
  outsource_cost: "",
  completion_note: "",
  reason: "",
});
const permissions = computed(() => appStore.state.account?.permissions || []);
const canHandle = computed(() => permissions.value.includes("repair_order:handle") || permissions.value.includes("*:*:*"));
const isReporter = computed(() => row.value?.reporter_user_id === appStore.state.account?.userId);
const actionImagesUploading = computed(() => {
  const items = actionMode.value === "progress"
    ? progressImages.value
    : actionMode.value === "complete"
      ? completionImages.value
      : [];
  return items.some(item => item.status === "pending" || item.status === "uploading");
});
const actionSubmitDisabled = computed(() => acting.value || actionImagesUploading.value);
const actionTitle = computed(() => {
  const titles: Record<string, string> = {
    accept: "受理工单",
    progress: "记录维修进度",
    outsource: "登记外派维修",
    complete: "提交验收",
    reject: "驳回工单",
    "acceptance-reject": "验收不通过",
  };
  return titles[actionMode.value] || "处理工单";
});

onLoad((options) => {
  id.value = String(options?.id || "");
  handleMode.value = options?.mode === "handle";
});
onShow(load);

async function load() {
  if (!id.value) return;
  loading.value = true;
  try {
    // 通知沿用工单链接；原课程报障人转入教育侧进度，避免要求后勤详情权限。
    if (!handleMode.value && permissions.value.includes("education:lab:confirm")) {
      try {
        const context = await resourceContext();
        const mine = await myCourseFaults(context.org_id, { order_id: id.value });
        if (mine.items[0]) { uni.redirectTo({ url: progressUrl(mine.items[0]) }); return; }
      } catch (reason) {
        if (!permissions.value.includes("repair_order:create") && !permissions.value.includes("repair_order:detail")) throw reason;
      }
    }
    row.value = await getRepairOrder(id.value);
  }
  catch (error: any) { uni.showToast({ title: error?.message || "工单加载失败", icon: "none" }); }
  finally { loading.value = false; }
}

function openAction(mode: ActionMode) {
  if (!row.value) return;
  Object.assign(form, {
    handler_name: row.value.handler_name || appStore.state.account?.displayName || "",
    expected_date: row.value.expected_completed_at?.slice(0, 10) || "",
    note: "",
    outsource_unit: "",
    outsource_person: "",
    outsource_phone: "",
    outsource_reason: "",
    outsource_cost: "",
    completion_note: "",
    reason: "",
  });
  progressImages.value = [];
  completionImages.value = [];
  actionMode.value = mode;
}

function readyImageIds(items: RepairUploadItem[], requiredLabel?: string): string[] | null {
  if (items.some(item => item.status === "uploading" || item.status === "pending")) {
    uni.showToast({ title: "图片仍在上传，请稍候", icon: "none" });
    return null;
  }
  if (items.some(item => item.status === "failed")) {
    uni.showToast({ title: "存在上传失败的图片，请重试或删除", icon: "none" });
    return null;
  }
  const ids = items.map(item => item.attachment!.id);
  if (requiredLabel && !ids.length) {
    uni.showToast({ title: `请至少上传一张${requiredLabel}`, icon: "none" });
    return null;
  }
  return ids;
}

function closeAction() {
  progressImages.value = [];
  completionImages.value = [];
  actionMode.value = "";
}

function expectedAt() {
  return form.expected_date ? `${form.expected_date}T18:00:00` : null;
}

function urgencyLabel(value: string) {
  const labels: Record<string, string> = {
    normal: "普通",
    urgent: "紧急",
    emergency: "非常紧急",
  };
  return labels[value] || value;
}

async function submitAction() {
  if (!row.value || acting.value) return;
  const version_no = row.value.version_no;
  let task: Promise<RepairOrder>;
  if (actionMode.value === "accept") {
    if (!form.handler_name.trim()) return uni.showToast({ title: "请填写维修负责人", icon: "none" });
    task = acceptRepairOrder(row.value.id, { version_no, handler_name: form.handler_name, expected_completed_at: expectedAt(), note: form.note || null });
  } else if (actionMode.value === "progress") {
    if (!form.note.trim()) return uni.showToast({ title: "请填写进度说明", icon: "none" });
    const image_ids = readyImageIds(progressImages.value, "进度照片");
    if (image_ids === null) return;
    task = addRepairProgress(row.value.id, { version_no, note: form.note, expected_completed_at: expectedAt(), image_ids });
  } else if (actionMode.value === "outsource") {
    if (!form.outsource_unit.trim() || !form.outsource_person.trim() || !form.outsource_phone.trim() || !form.outsource_reason.trim()) return uni.showToast({ title: "请完整填写外派信息", icon: "none" });
    task = outsourceRepairOrder(row.value.id, { version_no, outsource_unit: form.outsource_unit, outsource_person: form.outsource_person, outsource_phone: form.outsource_phone, outsource_reason: form.outsource_reason, outsource_cost: form.outsource_cost ? Number(form.outsource_cost) : null, expected_completed_at: expectedAt() });
  } else if (actionMode.value === "complete") {
    if (!form.completion_note.trim()) return uni.showToast({ title: "请填写完工说明", icon: "none" });
    const completion_image_ids = readyImageIds(completionImages.value, "完工照片");
    if (completion_image_ids === null) return;
    task = submitRepairAcceptance(row.value.id, { version_no, completion_note: form.completion_note, completion_image_ids });
  } else if (actionMode.value === "reject") {
    if (!form.reason.trim()) return uni.showToast({ title: "请填写驳回原因", icon: "none" });
    task = rejectRepairOrder(row.value.id, { version_no, reason: form.reason });
  } else {
    if (!form.reason.trim()) return uni.showToast({ title: "请填写验收不通过原因", icon: "none" });
    task = rejectRepairResult(row.value.id, { version_no, note: form.reason });
  }
  acting.value = true;
  try {
    row.value = await task;
    progressImages.value = [];
    completionImages.value = [];
    actionMode.value = "";
    uni.showToast({ title: "操作成功", icon: "success" });
  }
  catch (error: any) { uni.showToast({ title: error?.message || "操作失败", icon: "none" }); }
  finally { acting.value = false; }
}

async function approveResult() {
  if (!row.value) return;
  const current = row.value;
  const confirmed = await new Promise<boolean>((resolve) => uni.showModal({ title: "确认验收通过", content: "确认设备已恢复正常并完成本次报修？", success: (result) => resolve(Boolean(result.confirm)), fail: () => resolve(false) }));
  if (!confirmed) return;
  acting.value = true;
  try { row.value = await acceptRepairResult(current.id, { version_no: current.version_no, note: "上报人验收通过" }); uni.showToast({ title: "验收完成", icon: "success" }); }
  catch (error: any) { uni.showToast({ title: error?.message || "验收失败", icon: "none" }); }
  finally { acting.value = false; }
}

async function cancelOrder() {
  if (!row.value) return;
  const current = row.value;
  const confirmed = await new Promise<boolean>((resolve) => uni.showModal({ title: "撤销报修", content: "仅待受理工单可以撤销，是否继续？", success: (result) => resolve(Boolean(result.confirm)), fail: () => resolve(false) }));
  if (!confirmed) return;
  acting.value = true;
  try { row.value = await cancelRepairOrder(current.id, "上报人主动撤销"); uni.showToast({ title: "已撤销", icon: "success" }); }
  catch (error: any) { uni.showToast({ title: error?.message || "撤销失败", icon: "none" }); }
  finally { acting.value = false; }
}
</script>

<template>
  <view class="page">
    <view v-if="loading" class="empty">正在加载…</view>
    <template v-else-if="row">
      <view class="hero"><view><text class="device">{{ row.device_name }}</text><text class="no">{{ row.order_no }}</text></view><StatusBadge :status="repairStatusLabel(row.status_code)" /></view>
      <view class="card">
        <text class="section">报修信息</text>
        <view class="info"><text>故障地点</text><text>{{ [row.campus_name,row.building_name,row.room_name,row.location_detail].filter(Boolean).join(' · ') }}</text></view>
        <view class="info"><text>上报人</text><text>{{ row.reporter_name_snapshot }} · {{ row.contact_phone }}</text></view>
        <view class="info"><text>紧急程度</text><text>{{ urgencyLabel(row.urgency_code) }}</text></view>
        <view class="description"><text>故障描述</text><text>{{ row.fault_description }}</text></view>
        <view v-if="row.report_images.length" class="photo-section"><text>现场照片</text><RepairImageGallery :images="row.report_images" /></view>
      </view>
      <view class="card">
        <text class="section">处理信息</text>
        <view class="info"><text>维修负责人</text><text>{{ row.handler_name || '待受理' }}</text></view>
        <view class="info"><text>处理方式</text><text>{{ row.processing_mode_code === 'external' ? '外派维修' : '内部维修' }}</text></view>
        <view class="info"><text>预计完成</text><text :class="{ danger: row.overdue }">{{ row.expected_completed_at || '未设置' }}{{ row.overdue ? '（已逾期）' : '' }}</text></view>
        <template v-if="row.processing_mode_code === 'external'">
          <view class="info"><text>外派单位</text><text>{{ row.outsource_unit }}</text></view>
          <view v-if="'outsource_person' in row" class="info"><text>外派人员</text><text>{{ row.outsource_person }}</text></view>
          <view v-if="'outsource_phone' in row" class="info"><text>外派电话</text><text>{{ row.outsource_phone }}</text></view>
          <view class="description"><text>外派原因</text><text>{{ row.outsource_reason }}</text></view>
        </template>
        <view v-if="row.completion_note" class="description"><text>完工说明</text><text>{{ row.completion_note }}</text></view>
        <view v-if="row.completion_images.length" class="photo-section"><text>完工照片</text><RepairImageGallery :images="row.completion_images" /></view>
        <view v-if="row.status_code === 'rejected'" class="description danger-box"><text>驳回原因</text><text>{{ row.reject_reason }}</text></view>
      </view>
      <view class="card"><text class="section">维修进度</text><view v-for="(item,index) in row.progress" :key="item.id" class="timeline"><view class="dot" :class="{last:index===row.progress.length-1}"></view><view class="grow"><text class="timeline-note">{{ item.note }}</text><text class="timeline-meta">{{ item.operator_name_snapshot }} · {{ item.created_at }}</text><RepairImageGallery :images="item.images" /></view></view></view>

      <view v-if="actionMode" class="card action-panel">
        <text class="section">{{ actionTitle }}</text>
        <template v-if="actionMode === 'accept'"><view class="field"><text>维修负责人 *</text><input v-model="form.handler_name" /></view><view class="field"><text>预计完成日期</text><picker mode="date" :value="form.expected_date" @change="form.expected_date=String($event.detail.value)"><view class="picker">{{ form.expected_date || '请选择' }} ›</view></picker></view><view class="field"><text>受理说明</text><textarea v-model="form.note" /></view></template>
        <template v-else-if="actionMode === 'progress'"><view class="field"><text>进度说明 *</text><textarea v-model="form.note" /></view><view class="field"><text>预计完成日期</text><picker mode="date" :value="form.expected_date" @change="form.expected_date=String($event.detail.value)"><view class="picker">{{ form.expected_date || '请选择' }} ›</view></picker></view><RepairImagePicker v-model="progressImages" scene="repair_progress" title="进度照片" required :max="6" /></template>
        <template v-else-if="actionMode === 'outsource'"><view class="field"><text>外派单位 *</text><input v-model="form.outsource_unit" /></view><view class="field"><text>外派人员 *</text><input v-model="form.outsource_person" /></view><view class="field"><text>联系电话 *</text><input v-model="form.outsource_phone" type="number" /></view><view class="field"><text>外派原因 *</text><textarea v-model="form.outsource_reason" /></view><view class="field"><text>预计完成日期</text><picker mode="date" :value="form.expected_date" @change="form.expected_date=String($event.detail.value)"><view class="picker">{{ form.expected_date || '请选择' }} ›</view></picker></view><view class="field"><text>维修费用</text><input v-model="form.outsource_cost" type="digit" placeholder="选填" /></view></template>
        <template v-else-if="actionMode === 'complete'"><view class="field"><text>完工说明 *</text><textarea v-model="form.completion_note" /></view><RepairImagePicker v-model="completionImages" scene="repair_completion" title="完工照片" required :max="6" /></template>
        <template v-else><view class="field"><text>{{ actionMode === 'reject' ? '驳回原因' : '验收不通过原因' }} *</text><textarea v-model="form.reason" /></view></template>
        <view class="form-actions"><button class="ghost" @tap="closeAction">取消</button><button class="primary" :loading="acting" :disabled="actionSubmitDisabled" @tap="submitAction">{{ actionImagesUploading ? '图片上传中' : '确认提交' }}</button></view>
      </view>

      <view v-if="!actionMode" class="bottom-actions">
        <template v-if="canHandle && handleMode"><button v-if="row.status_code==='pending'" class="primary" @tap="openAction('accept')">受理</button><button v-if="row.status_code==='pending'" class="danger-btn" @tap="openAction('reject')">驳回</button><button v-if="['processing','outsourced'].includes(row.status_code)" class="primary" @tap="openAction('progress')">记录进度</button><button v-if="row.status_code==='processing'" class="warning" @tap="openAction('outsource')">转外派</button><button v-if="['processing','outsourced'].includes(row.status_code)" class="success" @tap="openAction('complete')">提交验收</button></template>
        <template v-else-if="isReporter"><button v-if="row.status_code==='pending'" class="ghost" @tap="cancelOrder">撤销报修</button><template v-if="permissions.includes('repair_order:accept')"><button v-if="row.status_code==='pending_acceptance'" class="danger-btn" @tap="openAction('acceptance-reject')">验收不通过</button><button v-if="row.status_code==='pending_acceptance'" class="success" :loading="acting" @tap="approveResult">验收通过</button></template></template>
      </view>
    </template>
    <view v-else class="empty">工单不存在或无权查看</view>
  </view>
</template>

<style scoped lang="scss">
.page{min-height:100vh;padding:22rpx;padding-bottom:140rpx;color:#263c53;background:#f3f6fa}.hero{display:flex;align-items:center;justify-content:space-between;margin-bottom:18rpx;padding:28rpx;color:#fff;border-radius:22rpx;background:linear-gradient(145deg,#175bb7,#2784d9)}.device,.no{display:block}.device{font-size:34rpx;font-weight:720}.no{margin-top:7rpx;font-size:19rpx;opacity:.72}.card{margin-bottom:18rpx;padding:25rpx;border:1rpx solid #e5ebf2;border-radius:22rpx;background:#fff}.section{display:block;margin-bottom:12rpx;font-size:28rpx;font-weight:700}.info{display:flex;padding:15rpx 0;border-bottom:1rpx solid #edf1f5;font-size:22rpx}.info text:first-child{width:160rpx;color:#8995a5}.info text:last-child{flex:1}.description{margin-top:17rpx;padding:18rpx;border-radius:15rpx;background:#f6f8fb}.description text{display:block;font-size:22rpx}.description text:first-child{margin-bottom:8rpx;color:#8793a3;font-size:20rpx}.photo{display:flex;justify-content:space-between;margin-top:17rpx;padding:20rpx;color:#91a0af;border:2rpx dashed #d1dae6;border-radius:15rpx;font-size:20rpx}.danger{color:#d34848}.danger-box{color:#c44343;background:#fff0f0}.timeline{position:relative;display:flex;gap:18rpx;padding:10rpx 0 24rpx}.dot{width:18rpx;height:18rpx;margin-top:7rpx;border:5rpx solid #d9e8fb;border-radius:50%;background:#1769d2}.dot::after{position:absolute;top:31rpx;bottom:0;left:9rpx;width:2rpx;background:#dfe7f0;content:""}.dot.last::after{display:none}.grow{flex:1}.timeline-note,.timeline-meta{display:block}.timeline-note{font-size:23rpx}.timeline-meta{margin-top:7rpx;color:#94a0ae;font-size:18rpx}.field{padding:16rpx 0;border-bottom:1rpx solid #edf1f5}.field>text{display:block;margin-bottom:10rpx;color:#69798b;font-size:21rpx}.field input,.picker{height:66rpx;font-size:24rpx;line-height:66rpx}.field textarea{width:100%;min-height:150rpx;padding:15rpx;box-sizing:border-box;border-radius:14rpx;background:#f6f8fb;font-size:23rpx}.form-actions,.bottom-actions{display:flex;gap:14rpx}.form-actions{margin-top:22rpx}.form-actions button,.bottom-actions button{flex:1;font-size:22rpx}.bottom-actions{position:fixed;right:0;bottom:0;left:0;z-index:5;padding:18rpx 22rpx calc(18rpx + env(safe-area-inset-bottom));background:#fff;box-shadow:0 -6rpx 20rpx rgba(20,45,75,.08)}.primary,.success,.warning,.danger-btn,.ghost{border:0;border-radius:16rpx}.primary{color:#fff;background:#1769d2}.success{color:#fff;background:#159869}.warning{color:#7c5610;background:#fff0cc}.danger-btn{color:#ba4141;background:#ffebeb}.ghost{color:#55677a;background:#edf1f5}.empty{display:flex;min-height:500rpx;align-items:center;justify-content:center;color:#8793a2}
.photo-section{margin-top:17rpx;padding:18rpx;border-radius:15rpx;background:#f6f8fb}.photo-section>text{color:#718096;font-size:21rpx}
.form-actions button[disabled]{opacity:.55}
</style>
