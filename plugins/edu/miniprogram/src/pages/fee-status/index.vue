<script setup lang="ts">
import { computed, ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import { hasPermission } from "@/utils/permissions";
import {
  getClassFeeStatus,
  type ClassFeeStatus,
  type ClassFeeStatusItem,
  type FeeStatus,
} from "@plugins/edu/miniprogram/src/api/classFeeStatus";

/**
 * 需求 88：班主任查看本班学生缴费 / 欠费情况。
 * 只展示状态与人数，**不展示任何金额**（后端也不下发金额）。
 */
const data = ref<ClassFeeStatus | null>(null);
const loading = ref(false);
const error = ref("");
const filter = ref<FeeStatus | "all">("all");

const FILTERS: { label: string; value: FeeStatus | "all" }[] = [
  { label: "全部", value: "all" },
  { label: "未缴纳", value: "unpaid" },
  { label: "部分缴纳", value: "partial" },
  { label: "已缴清", value: "paid" },
  { label: "未出账", value: "no_bill" },
];

/** 后端权限串不直接暴露给教师，统一转成业务口径的提示 */
const friendlyError = computed(() => {
  if (!error.value) return "";
  if (/permission|权限|403/i.test(error.value))
    return "当前账号没有查看班级缴费情况的权限，仅班主任可查看本班数据。";
  return error.value;
});

const summary = computed(
  () =>
    data.value?.summary || {
      student_count: 0,
      paid_count: 0,
      partial_count: 0,
      unpaid_count: 0,
      no_bill_count: 0,
    },
);

const visible = computed(() => {
  const items = data.value?.items || [];
  if (filter.value === "all") return items;
  return items.filter((item) => item.status === filter.value);
});

const collectedRate = computed(() => {
  const paid = summary.value.paid_count;
  const total = summary.value.student_count;
  return total ? Math.round((paid / total) * 100) : 0;
});

function statusClass(status: FeeStatus) {
  if (status === "paid") return "ok";
  if (status === "partial") return "warn";
  if (status === "unpaid") return "danger";
  return "muted";
}

function classNames() {
  return (data.value?.classes || []).map((item) => item.name);
}

function classChange(e: { detail: { value: string | number } }) {
  const index = Number(e.detail.value);
  const target = (data.value?.classes || [])[index];
  if (target) void load(target.id);
}

function setFilter(value: FeeStatus | "all") {
  filter.value = value;
}

async function load(classId?: string) {
  const ticket = ++serialTicket;
  loading.value = true;
  error.value = "";
  try {
    const result = await getClassFeeStatus(classId);
    if (ticket !== serialTicket) return;
    data.value = result;
  } catch (e) {
    if (ticket === serialTicket) error.value = (e as Error).message;
  } finally {
    if (ticket === serialTicket) loading.value = false;
  }
}

let serialTicket = 0;

onShow(() => {
  void load();
});

function rowLabel(item: ClassFeeStatusItem) {
  return `${item.student_name || "未命名"}${item.student_no ? ` · ${item.student_no}` : ""}`;
}
function openCollection() { uni.navigateTo({ url: "/pages/fee-collection/index" }); }
</script>

<template>
  <view class="page-shell">
    <view v-if="hasPermission('education:collection:view')" class="card">
      <button @tap="openCollection">班级收款登记</button>
    </view>
    <view v-if="error" class="card">
      <text class="danger">{{ friendlyError }}</text>
      <button size="mini" @tap="load()">重新加载</button>
    </view>

    <view v-if="loading" class="card">加载中…</view>

    <template v-else-if="data && !error">
      <view v-if="!data.is_head_teacher" class="card">
        <text class="muted"
          >当前账号不是班主任，无法查看班级缴费情况。如需查看请联系财务室。</text
        >
      </view>

      <template v-else>
        <view class="card">
          <picker
            v-if="data.classes.length > 1"
            :range="classNames()"
            :value="data.classes.findIndex((c) => c.id === data?.class_id)"
            @change="classChange"
          >
            <view class="heading">{{ data.class_name }} ▾</view>
          </picker>
          <view v-else class="heading">{{ data.class_name }}</view>
          <view class="muted"
            >共 {{ summary.student_count }} 人 · 缴清率
            {{ collectedRate }}%</view
          >
          <view class="muted">本页面只显示缴费状态，不显示金额</view>
        </view>

        <view class="card">
          <view class="stats">
            <view class="stat"
              ><text class="stat-value">{{ summary.paid_count }}</text
              ><text class="muted">已缴清</text></view
            >
            <view class="stat"
              ><text class="stat-value danger">{{
                summary.partial_count
              }}</text
              ><text class="muted">部分缴纳</text></view
            >
            <view class="stat"
              ><text class="stat-value danger">{{
                summary.unpaid_count
              }}</text
              ><text class="muted">未缴纳</text></view
            >
            <view class="stat"
              ><text class="stat-value muted">{{
                summary.no_bill_count
              }}</text
              ><text class="muted">未出账</text></view
            >
          </view>
        </view>

        <view class="card">
          <view class="filters">
            <text
              v-for="item in FILTERS"
              :key="item.value"
              :class="filter === item.value ? 'chip on' : 'chip'"
              @tap="setFilter(item.value)"
              >{{ item.label }}</text
            >
          </view>
          <view
            v-for="row in visible"
            :key="row.student_id"
            class="row"
          >
            <view>
              <text class="heading">{{ rowLabel(row) }}</text>
              <view class="muted">{{ row.class_name }}</view>
            </view>
            <text :class="statusClass(row.status)">{{ row.status_label }}</text>
          </view>
          <view v-if="!visible.length" class="muted">暂无符合条件的学生</view>
        </view>
      </template>
    </template>
  </view>
</template>

<style scoped>
.stats {
  display: flex;
  justify-content: space-between;
}
.stat {
  display: flex;
  flex-direction: column;
  align-items: center;
}
.stat-value {
  font-size: 36rpx;
  font-weight: 600;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
  margin-bottom: 16rpx;
}
.chip {
  padding: 8rpx 20rpx;
  border-radius: 999rpx;
  background: #f2f3f5;
  color: #606266;
  font-size: 24rpx;
}
.chip.on {
  background: #2f7dd1;
  color: #fff;
}
.row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 20rpx 0;
  border-top: 1rpx solid #f0f0f0;
}
.ok {
  color: #67c23a;
}
.warn {
  color: #e6a23c;
}
</style>
