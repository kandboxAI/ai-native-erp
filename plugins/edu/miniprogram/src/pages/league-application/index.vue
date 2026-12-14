<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow, onHide, onUnload } from "@dcloudio/uni-app";
import { requestApi } from "@/api/client";
import { hasPermission, showApiError } from "@/utils/permissions";

type DraftKind = "application" | "volunteer";
type Generation = { state: string; remaining: number; can_generate: boolean; message?: string | null };
type Drafts = Record<DraftKind, string | null> & {
  student_no: string; student_id: string; status: string;
  application_id?: string; has_approval: boolean;
  generation: Record<DraftKind, Generation>;
};

const templates: Record<DraftKind, string> = {
  application: [
    "入团申请书",
    "敬爱的团组织：",
    "我申请加入中国共产主义青年团。",
    "【写下你对共青团的认识，以及申请入团的原因。】",
    "【结合自己的学习、集体活动或志愿服务，写一两件具体经历，并说明今后的努力方向。】",
    "请团组织考验我。",
    "此致\n敬礼！",
    "申请人：________\n日期：____年__月__日",
  ].join("\n\n"),
  volunteer: [
    "入团志愿书 · 入团志愿栏参考",
    "我志愿加入中国共产主义青年团。",
    "【写下你对团组织的认识、入团动机，以及对团员责任和义务的理解。】",
    "【结合自己的经历说明目前的表现、需要改进的地方，以及入团后打算如何行动。】",
    "填写人：________\n日期：____年__月__日",
  ].join("\n\n"),
};
const canView = computed(() => hasPermission("student_league:mobile"));
const documents = ref<Drafts[]>([]);
const loading = ref(true);
const failed = ref(false);
const selected = ref(0);
const requestedStudentId = ref("");
onLoad(options => { requestedStudentId.value = String(options?.student_id || ""); });
const current = computed(() => documents.value[selected.value]);
const materialKind = computed<DraftKind | null>(() => {
  const status = current.value?.status;
  if (["interview_pending", "volunteer_pending"].includes(status || "")) return "volunteer";
  if (status === "not_applied" || status === "application_submitted" || status === "rejected") return "application";
  return null;
});
const busy = ref(false);
const generating = ref(false);
const generation = computed(() => materialKind.value ? current.value?.generation?.[materialKind.value] : undefined);
const generationPending = computed(() => ["queued", "generating"].includes(generation.value?.state || ""));
let pollTimer: ReturnType<typeof setTimeout> | undefined;
let active = false;
let loadRequest = 0;
function stopPoll() { if (pollTimer) clearTimeout(pollTimer); pollTimer = undefined; }
function leavePage() { active = false; ++loadRequest; stopPoll(); }
function schedulePoll() {
  stopPoll();
  if (active && documents.value.some(row => Object.values(row.generation || {}).some(item => ["queued", "generating"].includes(item.state)))) {
    pollTimer = setTimeout(() => { void load(true); }, 3000);
  }
}
async function generateDraft() {
  const document = current.value, kind = materialKind.value;
  if (!document || !kind || generating.value || busy.value || !generation.value?.can_generate) return;
  generating.value = true;
  try {
    await requestApi({method: "POST", path: `/api/education/league/mobile/${document.student_id}/${kind}/generate`});
    if (!active) return;
    await load(true);
    if (active) uni.showToast({title: "已开始生成，请稍候", icon: "none"});
  } catch (error) { showApiError(error); }
  finally { generating.value = false; }
}
const progressLabels: Record<string, string> = {
  not_applied: "未申请", application_submitted: "入团申请审批中", rejected: "申请已驳回",
  interview_pending: "入团申请已通过 · 等待谈心谈话",
  volunteer_pending: "谈话已完成 · 待交志愿书", volunteer_submitted: "已确认上交 · 等待团委确认收件",
  interview_completed: "等待团委确认志愿书收件", volunteer_received: "团委已收件 · 待入团登记", joined: "已入团",
};
const canSubmit = computed(() => ["not_applied", "rejected"].includes(current.value?.status || ""));
const canConfirmVolunteer = computed(() => current.value?.status === "volunteer_pending");
type ApprovalStep = {
  action_code: string;
  action_label: string;
  task_name?: string | null;
  occurred_at?: string | null;
  actor_name?: string | null;
  assignee_names?: string[];
  comment?: string | null;
};
const approval = ref<ApprovalStep[]>([]);
const approvalOpen = ref(false);
const approvalLoading = ref(false);
const approvalFailed = ref(false);
let approvalRequest = 0;

function resetApproval() {
  ++approvalRequest;
  approval.value = [];
  approvalOpen.value = approvalLoading.value = approvalFailed.value = false;
}

async function viewApproval() {
  if (approvalOpen.value && !approvalFailed.value) {
    resetApproval();
    return;
  }
  const applicationId = current.value?.application_id;
  if (!applicationId) return;
  const request = ++approvalRequest;
  approvalOpen.value = approvalLoading.value = true;
  approvalFailed.value = false;
  try {
    const data = await requestApi<{ items: ApprovalStep[] }>({
      path: "/api/workflow_task/timeline",
      data: { business_type_code: "student_league", business_id: applicationId },
    });
    if (request === approvalRequest) approval.value = data.items;
  } catch (error) {
    if (request === approvalRequest) {
      approvalFailed.value = true;
      showApiError(error);
    }
  } finally {
    if (request === approvalRequest) approvalLoading.value = false;
  }
}

async function submit(kind: DraftKind) {
  if (!current.value || busy.value || !(kind === "application" ? canSubmit.value : canConfirmVolunteer.value)) return;
  const studentId = current.value.student_id;
  busy.value = true;
  try {
    await requestApi({ method: "POST", path: `/api/education/league/mobile/${studentId}/${kind}` });
    await load();
    uni.showToast({ title: kind === "volunteer" ? "已确认，等待团委确认收件" : "已发起入团申请", icon: "none" });
  } catch (error) {
    showApiError(error);
  } finally {
    busy.value = false;
  }
}

async function load(silent = false) {
  const request = ++loadRequest;
  stopPoll();
  if (!silent) { resetApproval(); loading.value = true; failed.value = false; }
  try {
    const data = await requestApi<Drafts[]>({ path: "/api/education/league/mobile/drafts" });
    if (request !== loadRequest) return;
    if (requestedStudentId.value) {
      const index = data.findIndex(item => item.student_id === requestedStudentId.value);
      if (index < 0) throw new Error("未找到本人对应的学生记录");
      selected.value = index;
      requestedStudentId.value = "";
    }
    documents.value = data;
    if (!current.value) selected.value = 0;
  } catch (error) {
    if (request !== loadRequest) return;
    if (!silent) { documents.value = []; failed.value = true; showApiError(error); }
  } finally {
    if (request === loadRequest) { loading.value = false; schedulePoll(); }
  }
}

onShow(() => {
  active = true;
  if (canView.value) void load();
});
onHide(leavePage);
onUnload(leavePage);
</script>

<template>
  <view class="league-page" :class="{ 'with-confirm-action': canView && !loading && (canSubmit || canConfirmVolunteer) }">
    <view v-if="canView" class="league-inner">
      <picker v-if="documents.length > 1" :disabled="busy || generating" :range="documents" range-key="student_no" :value="selected"
        @change="selected = Number($event.detail.value); resetApproval()">
        <view class="draft-card">学号 {{ current?.student_no }} ›</view>
      </picker>
      <view v-if="current" class="draft-card">
        <view class="stage-heading">
          <text class="stage-title">{{ progressLabels[current.status] || current.status }}</text>
          <text v-if="['interview_pending', 'volunteer_pending', 'volunteer_submitted', 'volunteer_received'].includes(current.status)" class="stage-badge">入团积极分子</text>
        </view>
        <text v-if="canConfirmVolunteer" class="stage-hint">请将纸质入团志愿书交给团委。</text>
        <text v-else-if="current.status === 'interview_pending'" class="stage-hint">请先完成班主任安排的团委谈心谈话，谈话完成后再上交志愿书。</text>
        <text v-else-if="canSubmit" class="stage-hint">请先将纸质入团申请书交给团委。</text>
        <button v-if="current.has_approval" class="approval-link" :loading="approvalLoading" @tap="viewApproval">
          {{ approvalFailed ? "重试加载" : approvalOpen ? "收起" : "查看" }}{{ current.status === "application_submitted" ? "审批进度" : "审批记录" }}{{ approvalOpen ? "" : " ›" }}
        </button>
        <view v-if="approvalOpen && !approvalLoading && !approvalFailed" class="approval-timeline">
          <text v-if="!approval.length" class="approval-meta">暂无审批记录</text>
          <view v-for="(item, index) in approval" :key="index" class="approval-step"
            :class="{ 'approval-pending': item.action_code === 'pending' }">
            <view class="approval-heading">
              <text>{{ item.task_name || item.action_label }}</text>
              <text v-if="item.task_name && item.task_name !== item.action_label" class="approval-status">{{ item.action_label }}</text>
            </view>
            <text v-if="item.occurred_at" class="approval-meta">{{ item.occurred_at }}</text>
            <text v-if="item.actor_name" class="approval-meta">{{ item.actor_name }}</text>
            <text v-else-if="item.assignee_names?.length" class="approval-meta">
              {{ item.action_code === "pending" ? "待办理人" : "计划办理人" }}：{{ item.assignee_names.join("、") }}
            </text>
            <text v-if="item.comment" class="approval-comment">{{ item.comment }}</text>
          </view>
        </view>
      </view>
      <view v-if="loading" class="draft-state">正在检查个人参考稿…</view>
      <button v-else-if="failed" class="draft-state" @tap="load()">个人参考稿加载失败，点击重试</button>
      <view v-else-if="current && materialKind" class="draft-card draft-writing-card">
        <view class="draft-toolbar">
          <text class="draft-label">{{ current[materialKind] ? "个人参考稿" : "通用写作模板" }}</text>
          <button v-if="generation?.can_generate || generationPending || generating" class="generate-button"
            :loading="generating || generationPending" :disabled="busy || generating || generationPending" @tap="generateDraft">
            {{ generating || generationPending ? "AI生成中…" : generation?.state === "failed" ? "重试生成" : `AI生成${materialKind === 'application' ? '申请书' : '志愿书'}` }}
          </button>
        </view>
        <text v-if="generationPending" class="generation-hint">正在准备个人参考稿，完成后自动显示。</text>
        <text v-else-if="generation?.can_generate" class="generation-hint">本份文书可成功生成一次；失败不消耗机会。</text>
        <text v-else-if="generation?.remaining === 0" class="generation-hint">本份文书的AI生成机会已使用，如需修改请联系老师。</text>
        <text v-if="generation?.message" class="generation-hint">{{ generation.message }}</text>
        <scroll-view :key="`${current.student_id}:${materialKind}`" scroll-y class="draft-scroll">
          <text class="draft-content" selectable user-select>{{ current[materialKind] || templates[materialKind] }}</text>
        </scroll-view>
      </view>
      <view v-if="!loading && (canSubmit || canConfirmVolunteer)" class="confirm-action">
        <button class="btn-primary" :loading="busy" :disabled="busy || generating" @tap="submit(canSubmit ? 'application' : 'volunteer')">
          {{ canSubmit ? "我已确认上交入团申请书，发起入团申请" : "我已上交入团志愿书" }}
        </button>
      </view>
    </view>
    <view v-else class="draft-state">当前账号没有查看团员申请的权限。</view>
  </view>
</template>

<style scoped>
.league-page { box-sizing: border-box; min-height: 100vh; padding: 28rpx; background: #f4f7fb; color: #172c45; }
.with-confirm-action { display: flex; padding-bottom: 0; }
.league-inner { max-width: 760px; margin: auto; }
.with-confirm-action .league-inner { display: flex; flex-direction: column; flex: 1; min-width: 0; margin-block: 0; }
.with-confirm-action .draft-writing-card { display: flex; flex: 1 0 auto; flex-direction: column; margin-bottom: 0; }
.with-confirm-action .draft-scroll { flex: 1 0 auto; max-height: none; }
.draft-state::after { border: 0; }
.draft-state, .draft-card { box-sizing: border-box; width: 100%; margin: 0 0 20rpx; padding: 30rpx; border-radius: 20rpx; background: #fff; }
.draft-state { color: #53657a; font-size: 28rpx; text-align: center; }
.draft-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 16rpx; margin-bottom: 16rpx; }
.generate-button { flex: 0 0 auto; margin: 0; padding: 10rpx 18rpx; border-radius: 12rpx; color: #1768c3; background: #e7f1ff; font-size: 24rpx; line-height: 1.6; }
.generate-button::after { border: 0; }
.generation-hint { display: block; margin-bottom: 16rpx; color: #66758a; font-size: 23rpx; line-height: 1.6; }
.draft-label { display: block; color: #53657a; font-size: 24rpx; }
.stage-heading { display: flex; align-items: center; justify-content: space-between; gap: 12rpx; flex-wrap: wrap; }
.stage-title { font-size: 32rpx; font-weight: 650; }
.stage-badge { padding: 6rpx 14rpx; border-radius: 20rpx; background: #e7f1ff; color: #1768c3; font-size: 22rpx; }
.stage-hint { display: block; margin-top: 12rpx; color: #53657a; font-size: 26rpx; }
.approval-link { display: inline-flex; align-items: center; margin: 12rpx 0 0; padding: 0; background: transparent; color: #1768c3; font-size: 25rpx; line-height: 1.8; }
.approval-link::after { border: 0; }
.draft-scroll { height: 42vh; max-height: 680rpx; }
.draft-content { display: block; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 29rpx; line-height: 1.8; }
.confirm-action {
  position: sticky;
  bottom: 0;
  z-index: 10;
  box-sizing: border-box;
  padding: 16rpx 0 calc(16rpx + env(safe-area-inset-bottom));
  border-top: 1rpx solid #eaf0f8;
  background: #fff;
}
.confirm-action button { max-width: 760px; }
.approval-timeline { margin: 24rpx 0; }
.approval-step { padding: 6rpx 0 24rpx 22rpx; border-left: 4rpx solid #dce5ef; }
.approval-step:last-child { padding-bottom: 6rpx; }
.approval-pending { border-left-color: #1768c3; }
.approval-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 10rpx; font-size: 27rpx; font-weight: 600; }
.approval-status { padding: 4rpx 10rpx; border-radius: 8rpx; background: #eef3f8; color: #465c75; font-size: 22rpx; font-weight: 400; }
.approval-pending .approval-status { background: #e7f1ff; color: #1768c3; }
.approval-meta, .approval-comment { display: block; margin-top: 7rpx; font-size: 24rpx; overflow-wrap: anywhere; }
.approval-meta { color: #53657a; }
</style>
