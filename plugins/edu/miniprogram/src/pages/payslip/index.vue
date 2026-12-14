<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onPullDownRefresh } from "@dcloudio/uni-app";
import { bootstrapStore } from "@/store/app";
import {
  listPayslips,
  getPayslip,
  money,
  type Payslip,
} from "@plugins/edu/miniprogram/src/api/eduPayslip";
bootstrapStore();
const month = ref(""),
  batchId = ref(""),
  rows = ref<Payslip[]>([]),
  total = ref(0),
  page = ref(1),
  loading = ref(false),
  error = ref(""),
  detail = ref<Payslip>();
const groups = computed(() => {
 const result: Record<string, NonNullable<Payslip['fields']>> = {};
 for (const f of detail.value?.fields || []) {
  if (f.value == null || !String(f.value).trim() || Number(String(f.value).replace(/,/g, '')) === 0) continue;
  (result[f.group || '其他信息'] ||= []).push(f);
 }
 return Object.entries(result).map(([name, fields]) => ({name, fields}));
});
async function load(reset = true) {
  if (loading.value) return;
  loading.value = true;
  error.value = "";
  const next = reset ? 1 : page.value + 1;
  try {
    const r = await listPayslips({
      month: month.value || undefined,
      batch_id: batchId.value || undefined,
      page: next,
      page_size: 10,
    });
    rows.value = reset ? r.rows : [...rows.value, ...r.rows];
    total.value = r.total;
    page.value = next;
  } catch (e) {
    error.value = (e as Error).message || "工资条读取失败，请重试";
  } finally {
    loading.value = false;
    uni.stopPullDownRefresh();
  }
}
function pick(e: { detail: { value: string } }) {
  month.value = e.detail.value;
  batchId.value = "";
  load();
}
function reset() {
  month.value = "";
  batchId.value = "";
  load();
}
async function view(id: string) {
  try {
    detail.value = await getPayslip(id);
  } catch (e) {
    uni.showToast({
      title: (e as Error).message || "工资条已撤回或无法查看",
      icon: "none",
    });
  }
}
onLoad((q) => {
  batchId.value = q?.batch_id || "";
  load();
});
onPullDownRefresh(() => load());
</script>
<template>
  <view class="page"
    ><view class="hero"
      ><text class="hero-title">我的工资条</text
      ><text class="hero-sub">按月查看工资明细</text></view
    ><view class="filters"
      ><picker mode="date" fields="month" :value="month" @change="pick"
        ><view class="month"
          >{{ month || "全部月份" }}<text>⌄</text></view
        ></picker
      ><text v-if="month || batchId" class="reset" @tap="reset">查看全部</text
      ><text v-else class="count">{{ total }} 条</text></view
    ><view v-if="error" class="empty"
      ><text>{{ error }}</text
      ><button size="mini" @tap="load()">重新加载</button></view
    ><view v-for="r in rows" :key="r.id" class="card" @tap="view(r.id)"
      ><view class="card-top"
        ><text class="month-title">{{ r.month.replace("-", "年") }}月</text
        ><text class="badge">{{ r.type_name }}</text></view
      ><text v-if="Number(r.net)!==0" class="muted">实发工资（元）</text
      ><view class="card-bottom"
        ><text v-if="Number(r.net)!==0" class="amount">{{ money(r.net) }}</text
        ><text class="link">查看明细 ›</text></view
      ></view
    ><view v-if="!rows.length && !loading && !error" class="empty"
      ><text class="empty-title">暂无工资条</text
      ><text>工资条发布后将在这里显示</text></view
    ><view class="more"
      ><text v-if="loading">正在读取…</text
      ><button v-else-if="rows.length < total" @tap="load(false)">
        加载更多
      </button></view
    ><view v-if="detail" class="overlay" @tap="detail = undefined"
      ><view class="sheet" @tap.stop
        ><view class="sheet-title"
          ><text>工资条详情</text
          ><text class="close" @tap="detail = undefined">关闭</text></view
        ><scroll-view scroll-y class="sheet-content"
          ><view class="detail-hero"
            ><text>{{ detail.month }} · {{ detail.name }}</text
            ><text class="detail-type">{{ detail.type_name }}</text
            ><text v-if="Number(detail.net)!==0" class="muted">实发工资（元）</text
            ><text v-if="Number(detail.net)!==0" class="amount">{{ money(detail.net) }}</text></view
          ><view v-for="g in groups" :key="g.name" class="slip-group"><view class="group-title">{{g.name}}</view><view class="field" v-for="(f, i) in g.fields" :key="i"
            ><text class="field-label">{{ f.label }}</text
            ><text class="field-value">{{
              f.value === null || f.value === "" ? "—" : f.value
            }}</text></view></view
          ></scroll-view
        ></view
      ></view
    ></view
  >
</template>
<style scoped>
.slip-group{margin-top:28rpx}.group-title{font-size:28rpx;font-weight:600;padding:16rpx 0;color:#234b70}
.page {
  min-height: 100vh;
  background: #f3f6fb;
  padding: 28rpx 28rpx 60rpx;
  box-sizing: border-box;
}
.hero {
  padding: 22rpx 4rpx 32rpx;
}
.hero-title {
  display: block;
  font-size: 42rpx;
  font-weight: 700;
  color: #17334f;
}
.hero-sub {
  display: block;
  margin-top: 12rpx;
  font-size: 25rpx;
  color: #7a8797;
}
.filters {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 24rpx;
}
.month {
  background: #fff;
  border-radius: 16rpx;
  padding: 22rpx 26rpx;
  min-width: 240rpx;
  display: flex;
  justify-content: space-between;
  gap: 30rpx;
  color: #293f57;
}
.reset,
.link {
  color: #2469ae;
  font-size: 26rpx;
}
.count,
.muted {
  color: #8592a4;
  font-size: 25rpx;
}
.card {
  background: #fff;
  border: 1rpx solid #e8edf4;
  border-radius: 24rpx;
  padding: 30rpx;
  margin-bottom: 24rpx;
  box-shadow: 0 6rpx 20rpx #1c395207;
}
.card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 30rpx;
}
.month-title {
  font-size: 31rpx;
  font-weight: 600;
  color: #243a50;
}
.badge {
  color: #3b70a1;
  background: #eff6fd;
  border-radius: 10rpx;
  padding: 8rpx 16rpx;
  font-size: 23rpx;
}
.card-bottom {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-top: 12rpx;
}
.amount {
  font-size: 48rpx;
  font-weight: 700;
  letter-spacing: 1rpx;
  color: #175f9e;
  font-variant-numeric: tabular-nums;
}
.empty {
  background: #fff;
  border-radius: 24rpx;
  text-align: center;
  padding: 80rpx 30rpx;
  color: #8492a2;
  display: flex;
  flex-direction: column;
  gap: 20rpx;
  font-size: 26rpx;
}
.empty-title {
  font-size: 32rpx;
  color: #445b73;
}
.more {
  text-align: center;
  padding: 24rpx;
  color: #8997a5;
}
.more button {
  font-size: 26rpx;
  background: white;
  color: #2c6aa4;
  border-radius: 16rpx;
}
.overlay {
  position: fixed;
  inset: 0;
  background: #0007;
  z-index: 50;
  display: flex;
  align-items: flex-end;
}
.sheet {
  width: 100%;
  background: #fff;
  border-radius: 30rpx 30rpx 0 0;
  padding-bottom: env(safe-area-inset-bottom);
}
.sheet-title {
  display: flex;
  justify-content: space-between;
  padding: 30rpx;
  font-size: 32rpx;
  font-weight: 600;
  border-bottom: 1rpx solid #edf1f5;
}
.close {
  font-size: 28rpx;
  font-weight: 400;
  color: #316d9e;
}
.sheet-content {
  height: 72vh;
}
.detail-hero {
  margin: 28rpx;
  padding: 30rpx;
  background: #f1f7fd;
  border-radius: 20rpx;
  display: flex;
  flex-direction: column;
  gap: 16rpx;
}
.detail-type {
  font-size: 24rpx;
  color: #8490a2;
  margin-bottom: 14rpx;
}
.field {
  display: flex;
  gap: 28rpx;
  justify-content: space-between;
  padding: 25rpx 30rpx;
  border-bottom: 1rpx solid #f1f3f6;
  font-size: 27rpx;
}
.field-label {
  color: #7d8998;
  flex: 1;
  overflow-wrap: anywhere;
}
.field-value {
  color: #263e57;
  flex: 1;
  text-align: right;
  overflow-wrap: anywhere;
}
</style>
