<script setup lang="ts">
import { ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import { showApiError } from "@/utils/permissions";
import { listInsuranceRecords, type StudentInsuranceRecord } from "@plugins/edu/miniprogram/src/api/insuranceRecord";

const rows = ref<StudentInsuranceRecord[]>([]);
const yearText = ref("");
const keyword = ref("");
const canSearch = ref(false);
const page = ref(1);
const total = ref(0);
const loading = ref(false);
const failedPage = ref(0);
let filters: { year?: number; keyword?: string } = {};

async function load(nextPage = 1) {
  if (loading.value) return;
  const yearInput = yearText.value.trim();
  const year = Number(yearInput);
  if (nextPage === 1 && yearInput && (!/^\d{4}$/.test(yearInput) || year < 2000 || year > 2200)) {
    uni.showToast({ title: "请输入 2000 至 2200 之间的保险年度", icon: "none" });
    return;
  }
  const query = nextPage === 1
    ? { ...(yearInput ? { year } : {}), keyword: keyword.value.trim() }
    : filters;
  loading.value = true;
  failedPage.value = 0;
  try {
    const result = await listInsuranceRecords({ ...query, page: nextPage });
    filters = { ...query, year: result.year };
    if (nextPage === 1) yearText.value = String(result.year);
    canSearch.value = result.can_search;
    page.value = nextPage;
    total.value = result.total;
    rows.value = nextPage === 1 ? result.items : [...rows.value, ...result.items];
  } catch (error) {
    if (nextPage === 1) rows.value = [];
    failedPage.value = nextPage;
    showApiError(error);
  } finally {
    loading.value = false;
  }
}

onShow(() => void load());
</script>

<template>
  <view class="insurance-page">
    <view class="filter">
      <label class="field">
        <text>保险年度</text>
        <input v-model="yearText" type="number" maxlength="4" placeholder="输入年度" confirm-type="search" @confirm="load()" />
      </label>
      <label v-if="canSearch" class="field">
        <text>学生</text>
        <input v-model="keyword" maxlength="80" placeholder="姓名或学号" confirm-type="search" @confirm="load()" />
      </label>
      <button class="query" :loading="loading" :disabled="loading" @tap="load()">查询</button>
    </view>

    <view v-for="student in rows" :key="student.student_id" class="card">
      <view class="student">
        <text class="name">{{ student.student_name }}</text>
        <text class="muted">{{ student.student_no }}</text>
      </view>
      <view v-for="item in student.insurance" :key="item.type_code" class="insurance">
        <view class="insurance-heading">
          <text>{{ item.type_name }}</text>
          <text v-if="item.has_waiver" class="waiver-status">
            {{ item.policies.length ? "已确认不购买 · 有保单，需核对" : "已确认不购买" }}
          </text>
          <text v-else-if="item.policies.length" class="with-policy">有保单</text>
          <text v-else class="muted">{{ item.is_registered ? "已登记，暂无保单" : "未登记" }}</text>
        </view>
        <view v-for="policy in item.policies" :key="policy.id" class="policy">
          <text>{{ policy.insurer_name }}</text>
          <text>保单号 {{ policy.policy_no }}</text>
          <text class="muted">{{ policy.effective_at.slice(0, 16) }} 至 {{ policy.expiry_at.slice(0, 16) }}</text>
        </view>
      </view>
    </view>

    <button v-if="failedPage" class="state-button" @tap="load(failedPage)">加载失败，点击重试</button>
    <view v-else-if="loading && !rows.length" class="state">正在加载…</view>
    <view v-else-if="!rows.length" class="state">{{ canSearch && keyword.trim() ? "未找到匹配的学生" : "暂无可查看的学生" }}</view>
    <button v-else-if="rows.length < total" class="state-button" :loading="loading" :disabled="loading"
      @tap="load(page + 1)">加载更多</button>
  </view>
</template>

<style scoped>
.insurance-page {
  box-sizing: border-box;
  min-height: 100vh;
  padding: 28rpx;
  background: #f5f7fa;
  color: #172b45;
}
.filter, .card {
  margin-bottom: 22rpx;
  padding: 22rpx 26rpx;
  border-radius: 20rpx;
  background: #fff;
}
.filter, .field, .student, .insurance-heading {
  display: flex;
  align-items: center;
  gap: 16rpx;
}
.filter { flex-wrap: wrap; }
.field { flex: 1 1 230rpx; font-size: 26rpx; }
.field text { flex-shrink: 0; }
.field input { flex: 1; min-width: 0; }
.query {
  margin: 0 0 0 auto;
  padding: 0 22rpx;
  background: #215b9a;
  color: #fff;
  font-size: 26rpx;
  line-height: 58rpx;
}
.student { justify-content: space-between; padding-bottom: 12rpx; }
.name { font-size: 30rpx; font-weight: 600; }
.insurance { border-top: 1px solid #ebeff4; padding: 13rpx 0; }
.insurance-heading { justify-content: space-between; font-size: 27rpx; }
.muted { color: #5f7084; font-size: 24rpx; }
.with-policy { color: #17644a; font-size: 24rpx; }
.waiver-status { color: #86571a; font-size: 24rpx; }
.policy {
  display: flex;
  flex-direction: column;
  gap: 6rpx;
  margin-top: 12rpx;
  padding: 14rpx 18rpx;
  border-radius: 12rpx;
  background: #f5f8fc;
  font-size: 25rpx;
  overflow-wrap: anywhere;
}
.state, .state-button { padding: 20rpx; color: #526982; text-align: center; font-size: 26rpx; }
.state-button { background: transparent; }
.state-button::after { border: 0; }
</style>

