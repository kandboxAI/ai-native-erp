<script setup lang="ts">
import { computed, ref } from "vue";
import SubstituteTeacherPicker from "@plugins/edu/miniprogram/src/components/SubstituteTeacherPicker.vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { getMobileScheduleChangeDetail, reviewMobileScheduleChange, getMobileSubstitutes } from "@plugins/edu/miniprogram/src/api/eduMobile";
import { requestReviewOpinion } from "@plugins/edu/miniprogram/src/api/reviewOpinion";
import { appStore, bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import type { ScheduleChangeItem } from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";

import { confirmScheduleChange } from "../schedule-change/confirm";

bootstrapStore();
const id = ref("");
const orgId = ref("");
const item = ref<ScheduleChangeItem>();
const loading = ref(true);
const confirming = ref(false);
const candidates = ref<import("@plugins/edu/miniprogram/src/api/teacherLeave").SubstituteRecommendation["candidates"]>([]);
const assignedTeacher = ref("");
const assignmentError = ref("");
const canReview = computed(() => item.value?.status === "pending_approval"
  && appStore.state.account?.permissions.includes("education:schedule-change:approve"));

function tone(status?: string) {
  if (status === "approved") return "success";
  if (["rejected", "counterpart_rejected"].includes(status || ""))
    return "danger";
  if (status === "withdrawn") return "muted";
  return "pending";
}

async function loadData() {
  if (!id.value) return;
  loading.value = true;
  try {
    item.value = await getMobileScheduleChangeDetail(id.value, orgId.value);
    candidates.value = []; assignedTeacher.value = ""; assignmentError.value = "";
    if (canReview.value && item.value.changeType === "substitute" && !item.value.counterpartInstructorId) {
      try {
        const data = await getMobileSubstitutes({ entry_id: item.value.originalEntry.id, on_date: item.value.originalDate,
          change_id: item.value.id, org_id: orgId.value || undefined });
        candidates.value = data.candidates;
      } catch (error) { assignmentError.value = error instanceof Error ? error.message : "读取空闲教师失败"; }
    }
  } catch (error: any) {
    uni.showToast({ title: error?.message || "读取详情失败", icon: "none" });
  } finally {
    loading.value = false;
  }
}

async function decide(approved: boolean) {
  if (!item.value?.canConfirm || confirming.value) return;
  confirming.value = true;
  try {
    if (await confirmScheduleChange(item.value.id, approved, orgId.value)) {
      item.value.canConfirm = false;
      await loadData();
    }
  } catch (error: any) {
    uni.showToast({ title: error?.message || "处理失败", icon: "none" });
  } finally {
    confirming.value = false;
  }
}

async function review(approved: boolean) {
  if (!item.value || !canReview.value || confirming.value) return;
  if (approved && item.value.changeType === "substitute" && !item.value.counterpartInstructorId && !assignedTeacher.value) {
    uni.showToast({ title: "请先选择代课教师", icon: "none" }); return;
  }
  const changeId = item.value.id;
  confirming.value = true;
  try {
    const note = await requestReviewOpinion(approved, "调代课申请");
    if (note === null) return;
    await reviewMobileScheduleChange(changeId, approved, note, orgId.value, assignedTeacher.value || undefined);
    item.value = undefined;
    uni.showToast({ title: approved ? "已通过" : "已驳回", icon: "success" });
    await loadData();
  } catch (error) {
    uni.showToast({ title: error instanceof Error ? error.message : "审批失败", icon: "none" });
  } finally {
    confirming.value = false;
  }
}

onLoad((query) => {
  id.value = String(query?.id || "");
  orgId.value = String(query?.org_id || "");
});
onShow(loadData);
</script>

<template>
  <view class="page-shell">
    <view v-if="loading" class="state">正在读取详情…</view>
    <view v-else-if="!item" class="state">申请不存在或已失效</view>
    <view v-else class="content">
      <view class="hero">
        <view
          ><text>{{ item.requestNo }}</text
          ><strong>{{ item.changeTypeLabel }}申请</strong></view
        >
        <text class="status" :class="tone(item.status)">{{
          item.statusLabel
        }}</text>
      </view>
      <view class="card detail-card">
        <view class="row"
          ><text>申请教师</text
          ><strong
            >{{ item.applicantInstructorName }}（{{
              item.applicantInstructorCode
            }}）</strong
          ></view
        >
        <view class="row"
          ><text>班级课程</text
          ><strong
            >{{ item.originalEntry.className }} ·
            {{ item.originalEntry.courseName }}</strong
          ></view
        >
        <view class="row"
          ><text>原上课安排</text
          ><strong
            >{{ item.originalDate }} · {{ item.originalEntry.slotName }} ·
            {{ item.originalEntry.roomName }}</strong
          ></view
        >
        <view v-if="item.changeType === 'swap'" class="row"
          ><text>互换安排</text
          ><strong
            >{{ item.targetEntry?.courseName }} · {{ item.targetDate }} ·
            {{ item.targetEntry?.slotName }}</strong
          ></view
        >
        <view v-else-if="item.changeType === 'substitute'" class="row"
          ><text>代课教师</text
          ><strong
            >{{ item.counterpartInstructorName ? `${item.counterpartInstructorName}（${item.counterpartInstructorCode || ''}）` : '听从安排' }}</strong
          ></view
        >
        <view v-else class="row"
          ><text>调整结果</text><strong>班级自习 · 固定教室</strong></view
        >
        <view class="row reason-row"
          ><text>申请原因</text><strong>{{ item.reason }}</strong></view
        >
        <view v-if="item.counterpartNote" class="row reason-row"
          ><text>教师意见</text
          ><strong>{{ item.counterpartNote }}</strong></view
        >
        <view v-if="item.reviewNote" class="row reason-row"
          ><text>教务意见</text><strong>{{ item.reviewNote }}</strong></view
        >
      </view>

      <view class="section-title">流程记录</view>
      <view class="timeline card">
        <view
          v-for="(audit, index) in item.audits"
          :key="audit.id"
          class="timeline-row"
        >
          <view class="rail"
            ><view
              class="dot"
              :class="{
                done:
                  index < item.audits.length - 1 || item.status === 'approved',
              }" /><view v-if="index < item.audits.length - 1" class="line"
          /></view>
          <view class="event"
            ><strong>{{ audit.actionLabel }}</strong
            ><text>{{ audit.createdAt?.replace("T", " ").slice(0, 16) }}</text>
            <p>{{ audit.note || audit.toStatusLabel }}</p></view
          >
        </view>
        <view
          v-if="
            ['pending_counterpart', 'pending_approval'].includes(item.status)
          "
          class="timeline-row"
        >
          <view class="rail"><view class="dot current" /></view>
          <view class="event"
            ><strong>{{ item.statusLabel }}</strong
            ><text>等待处理</text>
            <p>
              {{
                item.status === "pending_counterpart"
                  ? `当前处理人：${item.counterpartInstructorName}`
                  : "当前处理部门：教务科"
              }}
            </p></view
          >
        </view>
      </view>
      <view v-if="canReview && item.changeType === 'substitute' && !item.counterpartInstructorId" class="card">
        <strong>安排代课教师</strong>
        <text v-if="assignmentError">{{ assignmentError }}</text>
        <SubstituteTeacherPicker v-model="assignedTeacher" :candidates="candidates" :disabled="confirming" :context-key="item.id" />
        <text v-if="!candidates.length && !assignmentError">该时段暂无可安排教师，请核对安排后再审批。</text>
      </view>
      <view v-if="item.canConfirm" class="confirm-actions">
        <button :disabled="confirming" @tap="decide(false)">拒绝安排</button>
        <button type="primary" :disabled="confirming" @tap="decide(true)">同意安排</button>
      </view>
      <view v-else-if="canReview" class="confirm-actions">
        <button :disabled="confirming" @tap="review(false)">驳回申请</button>
        <button type="primary" :disabled="confirming" @tap="review(true)">审批通过</button>
      </view>
      <view class="notice"
        >审批通过后，相关教师及班级课表会显示本次临时调整提醒。</view
      >
    </view>
  </view>
</template>

<style scoped lang="scss">
.confirm-actions { display: flex; gap: 16rpx; margin: 24rpx 0; }
.confirm-actions button { flex: 1; }
.page-shell {
  min-height: 100vh;
  color: #19344d;
  background: #f3f6fa;
}
.content {
  padding: 24rpx;
}
.state {
  display: flex;
  min-height: 70vh;
  align-items: center;
  justify-content: center;
  color: #8793a1;
}
.card {
  border: 1rpx solid #e5ebf2;
  border-radius: 22rpx;
  background: #fff;
  box-shadow: 0 8rpx 28rpx rgba(28, 68, 105, 0.05);
}
.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 29rpx;
  color: #fff;
  border-radius: 24rpx;
  background: linear-gradient(140deg, #125dbd, #2a87df);
}
.hero view > text,
.hero strong {
  display: block;
}
.hero view > text {
  font-size: 18rpx;
  opacity: 0.72;
}
.hero strong {
  margin-top: 6rpx;
  font-size: 31rpx;
}
.status {
  padding: 9rpx 15rpx;
  border-radius: 17rpx;
  font-size: 20rpx;
  background: rgba(255, 255, 255, 0.18);
}
.detail-card {
  margin-top: 20rpx;
  padding: 7rpx 24rpx;
}
.row {
  display: flex;
  gap: 22rpx;
  padding: 22rpx 0;
  border-bottom: 1rpx solid #edf0f4;
  font-size: 21rpx;
}
.row:last-child {
  border-bottom: 0;
}
.row > text {
  width: 120rpx;
  flex: 0 0 auto;
  color: #8794a3;
}
.row strong {
  flex: 1;
  font-weight: 550;
  line-height: 1.55;
}
.reason-row strong {
  color: #52677b;
  font-weight: 400;
}
.section-title {
  margin: 31rpx 6rpx 16rpx;
  font-size: 27rpx;
  font-weight: 700;
}
.timeline {
  padding: 25rpx;
}
.timeline-row {
  display: grid;
  min-height: 112rpx;
  grid-template-columns: 40rpx 1fr;
}
.rail {
  position: relative;
}
.dot {
  position: relative;
  z-index: 1;
  width: 16rpx;
  height: 16rpx;
  margin-top: 7rpx;
  border: 6rpx solid #dbe8f7;
  border-radius: 50%;
  background: #4c8ed6;
}
.dot.done {
  border-color: #d6f1e6;
  background: #1fa06e;
}
.dot.current {
  border-color: #ffedc8;
  background: #df931e;
}
.line {
  position: absolute;
  top: 26rpx;
  bottom: -8rpx;
  left: 10rpx;
  width: 2rpx;
  background: #e0e7ef;
}
.event strong,
.event text,
.event p {
  display: block;
}
.event strong {
  font-size: 24rpx;
}
.event text {
  margin-top: 4rpx;
  color: #9aa4b0;
  font-size: 17rpx;
}
.event p {
  margin-top: 9rpx;
  color: #657689;
  font-size: 20rpx;
  line-height: 1.5;
}
.notice {
  margin: 20rpx 0 35rpx;
  padding: 19rpx 21rpx;
  color: #6c7d8f;
  border-radius: 17rpx;
  background: #eaf3ff;
  font-size: 20rpx;
  line-height: 1.55;
}
</style>
