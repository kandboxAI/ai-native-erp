<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { bootstrapStore } from "@/store/app";
import {
  hasPermission,
  confirmAction,
  showApiError,
} from "@/utils/permissions";
import {
  scanPhone,
  listMyPhoneRecords,
  sessionLabel,
  type MyPhoneRecord,
} from "@plugins/edu/miniprogram/src/api/eduStudentPhone";

bootstrapStore();
const canSubmit = computed(() => hasPermission("phone:submit"));
const busy = ref(false);
const loading = ref(false);
const records = ref<MyPhoneRecord[]>([]);
const total = ref(0);
const page = ref(0);
const loadError = ref("");
const receipt = ref("");
const scanError = ref("");
let entryToken = "";

onLoad((options) => {
  const raw = String(options?.token || options?.code || "");
  try {
    entryToken = decodeURIComponent(raw);
  } catch {
    entryToken = raw;
  }
});
onShow(async () => {
  if (!canSubmit.value) return;
  const token = entryToken;
  entryToken = "";
  await loadRecords(true);
  if (token) await confirmScan(token);
});

async function loadRecords(reset = false) {
  if (!canSubmit.value || loading.value) return;
  loading.value = true;
  loadError.value = "";
  try {
    const next = reset ? 1 : page.value + 1;
    const result = await listMyPhoneRecords(next);
    records.value = reset ? result.items : [...records.value, ...result.items];
    total.value = result.total;
    page.value = next;
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : "记录加载失败";
  } finally {
    loading.value = false;
  }
}

function scan() {
  if (!canSubmit.value || busy.value) return;
  uni.scanCode({
    scanType: ["qrCode"],
    success: (result) => confirmScan(String(result.result || "")),
    fail: (error) => {
      if (!String(error.errMsg || "").includes("cancel"))
        uni.showToast({ title: "请重新扫描老师出示的班级二维码", icon: "none" });
    },
  });
}

async function confirmScan(raw: string) {
  if (!canSubmit.value || busy.value) return;
  const token = raw.trim();
  if (!/^HQPHONECLASS:[0-9a-f-]{36}:[0-9a-f]{64}$/.test(token)) {
    uni.showToast({ title: "请扫描班级固定上交码", icon: "none" });
    return;
  }
  busy.value = true;
  receipt.value = "";
  scanError.value = "";
  try {
    if (
      !(await confirmAction(
        "确认上交手机",
        "请确认本人已将手机交给老师，确认后将记录上交时间。",
      ))
    )
      return;
    const result = await scanPhone(token);
    receipt.value = result.duplicated
      ? "该批次已确认上交，无需重复提交"
      : "手机已上交";
    uni.showToast({
      title: result.duplicated ? "已确认上交" : "上交成功",
      icon: "success",
    });
    await loadRecords(true);
  } catch (error) {
    scanError.value = error instanceof Error ? error.message : "上交确认失败，请重试";
    showApiError(error, "上交确认失败，请重试");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <view class="page-shell phone-submit-page">
    <view class="hero">
      <text class="title">手机上交</text>
      <text class="description">扫描老师出示的收机码，确认本人已上交手机</text>
    </view>
    <view v-if="!canSubmit" class="card empty-state">
      当前账号没有手机上交权限，请联系管理员。
    </view>
    <template v-else>
      <view class="card">
        <button
          class="btn-primary"
          :disabled="busy"
          :loading="busy"
          @tap="scan"
        >
          扫码上交
        </button>
        <text v-if="receipt" class="receipt">{{ receipt }}</text>
        <text v-if="scanError" class="hint error-state">{{ scanError }}</text>
        <text class="hint"
          >系统按登录账号和当前收机时段记录上交。</text
        >
      </view>
      <view class="section-heading">
        <text class="strong">我的记录</text>
        <text class="refresh" @tap="loadRecords(true)">{{
          loading ? "加载中…" : "刷新"
        }}</text>
      </view>
      <view v-if="loadError" class="card error-state" @tap="loadRecords(true)"
        >{{ loadError }}，点击重试</view
      >
      <view v-for="item in records" :key="item.id" class="card record">
        <view class="section-heading">
          <text class="strong"
            >{{ item.date }} · {{ sessionLabel(item.session) }}</text
          >
          <text class="badge">已上交</text>
        </view>
        <text class="hint">{{ item.class_name }} · {{ item.batch_no }}</text>
        <text class="record-time">上交时间：{{ item.collected_at }}</text>
        <text class="record-time"
          >领回时间：{{ item.returned_at || "尚未发还" }}</text
        >
      </view>
      <view
        v-if="!loading && !loadError && !records.length"
        class="card empty-state"
        >暂无上交记录</view
      >
      <button
        v-if="records.length < total"
        class="btn-ghost"
        :disabled="loading"
        @tap="loadRecords(false)"
      >
        {{ loading ? "加载中…" : "加载更多" }}
      </button>
    </template>
  </view>
</template>

<style scoped lang="scss">
.phone-submit-page {
  padding: 28rpx;
}
.hero {
  padding: 16rpx 4rpx 28rpx;
}
.title,
.description,
.hint,
.record-time,
.receipt {
  display: block;
}
.title {
  color: #1e293b;
  font-size: 38rpx;
  font-weight: 700;
}
.description {
  margin-top: 12rpx;
  color: #718096;
  font-size: 25rpx;
  line-height: 1.6;
}
.card {
  margin-bottom: 22rpx;
  padding: 28rpx;
  background: #fff;
  border: 1rpx solid #e5ebf3;
  border-radius: 22rpx;
}
.btn-primary,
.btn-ghost {
  font-size: 28rpx;
  border-radius: 16rpx;
}
.btn-primary {
  color: #fff;
  background: #2468a8;
}
.btn-ghost {
  color: #2468a8;
  background: #edf4fc;
}
.hint {
  margin-top: 16rpx;
  color: #8b95a4;
  font-size: 23rpx;
  line-height: 1.6;
}
.receipt {
  margin-top: 20rpx;
  color: #168563;
  font-size: 26rpx;
}
.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18rpx;
  gap: 16rpx;
}
.strong {
  color: #27364b;
  font-size: 28rpx;
  font-weight: 650;
}
.refresh {
  color: #2468a8;
  font-size: 24rpx;
}
.record .section-heading {
  margin-bottom: 0;
}
.record-time {
  margin-top: 12rpx;
  color: #657187;
  font-size: 24rpx;
}
.badge {
  padding: 6rpx 14rpx;
  color: #b7791f;
  background: #fff5df;
  border-radius: 99rpx;
  font-size: 22rpx;
  white-space: nowrap;
}
.badge.returned {
  color: #168563;
  background: #e8f8f1;
}
.empty-state,
.error-state {
  color: #8b95a4;
  text-align: center;
  font-size: 25rpx;
}
.error-state {
  color: #b45309;
}
</style>
