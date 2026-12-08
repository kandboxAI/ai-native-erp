<script setup lang="ts">
import { ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import { showApiError } from "@/utils/permissions";
import {
  confirmPurchaseWaiver, getFamilyPurchaseNotice, type PurchaseNoticeStudent
} from "@plugins/edu/miniprogram/src/api/insurancePurchaseNotice";

const noticeId = ref("");
const detail = ref<Awaited<ReturnType<typeof getFamilyPurchaseNotice>>>();
const loading = ref(false);
const saving = ref(false);

async function load() {
  if (!noticeId.value) return;
  loading.value = true;
  try {
    detail.value = await getFamilyPurchaseNotice(noticeId.value);
  } catch (error) {
    showApiError(error);
  } finally {
    loading.value = false;
  }
}

async function decline(student: PurchaseNoticeStudent) {
  const current = detail.value;
  if (!current || !student.can_decline || saving.value) return;
  saving.value = true;
  try {
    const accepted = await new Promise<boolean>(resolve => {
      uni.showModal({
        title: "确认不购买",
        content: [student.student_name, current.notice.insurance_year + " 年", current.notice.insurance_type_name].join(" · ")
          + "\n\n" + current.statement,
        success: result => resolve(result.confirm),
        fail: () => resolve(false)
      });
    });
    if (!accepted) return;
    await confirmPurchaseWaiver(student.target_id, current.statement_key);
    student.is_declined = true;
    student.can_decline = false;
    uni.showToast({ title: "确认已保存", icon: "success" });
  } catch (error) {
    showApiError(error);
  } finally {
    saving.value = false;
  }
}

onLoad(options => {
  noticeId.value = options?.notice_id || "";
  void load();
});
</script>

<template>
  <view class="notice-page">
    <template v-if="detail">
      <view class="notice-card">
        <text class="title">{{ detail.notice.insurance_year }} 年 · {{ detail.notice.insurance_type_name }}</text>
        <text class="muted">{{ detail.notice.class_name }}</text>
        <text class="instructions">{{ detail.notice.purchase_instructions }}</text>
        <text class="muted">不购买确认截止 {{ detail.notice.closes_at.slice(0, 16) }}</text>
      </view>
      <view v-for="student in detail.students" :key="student.target_id" class="student-card">
        <text class="student">{{ student.student_name }}</text>
        <text v-if="student.is_declined" class="muted">已确认不购买</text>
        <button v-else-if="student.can_decline" :disabled="saving" @tap="decline(student)">确认不购买</button>
        <text v-else class="muted">确认已截止</text>
      </view>
    </template>
    <view v-else-if="loading" class="empty">正在加载…</view>
    <button v-else-if="noticeId" class="retry" @tap="load()">加载失败，点击重试</button>
    <view v-else class="empty">请从保险购买通知打开</view>
  </view>
</template>

<style scoped>
.notice-page { min-height: 100vh; box-sizing: border-box; padding: 28rpx; background: #f5f7fa; color: #172b45; }
.notice-card, .student-card { margin-bottom: 22rpx; padding: 24rpx; border-radius: 20rpx; background: #fff; }
.notice-card { display: flex; flex-direction: column; gap: 12rpx; }
.student-card { display: flex; align-items: center; justify-content: space-between; gap: 14rpx; }
.title, .student { font-size: 30rpx; font-weight: 600; }
.instructions { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 28rpx; }
.muted { color: #5f7084; font-size: 24rpx; }
.student-card button { margin: 0; color: #215b9a; font-size: 25rpx; line-height: 56rpx; }
.empty, .retry { padding: 20rpx; color: #526982; text-align: center; font-size: 26rpx; }
.retry { background: transparent; }
.retry::after { border: 0; }
</style>

