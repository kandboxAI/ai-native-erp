<script setup lang="ts">
import { ref } from "vue";
import { fileUrl } from "@/api/systemFile";
import { hasPermission, showApiError } from "@/utils/permissions";
import { verifyStudentGatePass } from "@plugins/edu/miniprogram/src/api/eduStudentLeave";

const result = ref<Awaited<ReturnType<typeof verifyStudentGatePass>>>();
const busy = ref(false);
const errorText = ref("");

async function scan() {
  if (busy.value || !hasPermission("student_leave:gate_verify")) return;
  busy.value = true;
  result.value = undefined;
  errorText.value = "";
  try {
    const code = await new Promise<string>((resolve, reject) => {
      uni.scanCode({
        onlyFromCamera: true, scanType: ["qrCode"],
        success: value => resolve(value.result),
        fail: () => reject(new Error("未读取到通行码，请重新扫码")),
      });
    });
    result.value = await verifyStudentGatePass(code);
  } catch (error) {
    errorText.value = error instanceof Error ? error.message : "核验失败";
    showApiError(error, "核验失败");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <view class="page-shell">
    <view v-if="result" class="card">
      <view class="verdict" :class="{ allowed: result.can_pass }">
        {{ result.can_pass ? "可通行" : "不可通行" }}
      </view>
      <view class="identity">
        <image v-if="result.avatar_url" class="photo" :src="fileUrl(result.avatar_url)" mode="aspectFill" />
        <view>
          <text class="title-md">{{ result.student_name }}</text>
          <text class="line">{{ result.student_no }} · {{ result.class_name }}</text>
        </view>
      </view>
      <text class="line">{{ result.from_at }} 至 {{ result.to_at }}</text>
      <text v-if="result.reason" class="line">{{ result.reason }}</text>
    </view>
    <view v-else-if="errorText" class="card">
      <text class="verdict">未通过核验</text>
      <text class="line">{{ errorText }}</text>
    </view>
    <view v-else-if="hasPermission('student_leave:gate_verify')" class="card">
      <text class="title-md">学生外出通行核验</text>
      <text class="line">扫描学生出示的通行码，并核对本人和允许外出的时段。</text>
    </view>
    <button v-if="hasPermission('student_leave:gate_verify')" class="btn-primary" :loading="busy" :disabled="busy" @tap="scan">
      {{ result || errorText ? "重新扫码" : "扫描外出通行码" }}
    </button>
    <view v-else class="card">当前账号没有外出通行核验权限</view>
  </view>
</template>

<style scoped>
.verdict { display: block; padding: 18rpx; border-radius: 12rpx; background: #fff0ef; color: #aa3027; font-weight: 700; }
.allowed { background: #e5f5ec; color: #17613c; }
.identity { display: flex; align-items: center; gap: 18rpx; margin-top: 20rpx; }
.photo { width: 96rpx; height: 96rpx; border-radius: 12rpx; }
.line { display: block; margin-top: 10rpx; }
</style>
