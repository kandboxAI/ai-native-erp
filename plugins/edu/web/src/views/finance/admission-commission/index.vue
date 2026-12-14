<script setup lang="ts">
import { onMounted, ref } from "vue";
import dayjs from "dayjs";
import { getHttpErrorMessage } from "@/utils/http";
import {
  listFinanceCommissions,
  type FinanceCommission
} from "@plugins/edu/web/src/api/eduAdmissionActivities";

const rows = ref<FinanceCommission[]>([]);
const page = ref(1);
const pageSize = 20;
const total = ref(0);
const loading = ref(false);
const error = ref("");
let request = 0;

function money(value: string) {
  return Number(value).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
}

async function load() {
  const current = ++request;
  loading.value = true;
  error.value = "";
  try {
    const { data } = await listFinanceCommissions(page.value, pageSize);
    if (current !== request) return;
    rows.value = data.items;
    total.value = data.total;
  } catch (reason) {
    if (current === request) {
      rows.value = [];
      error.value = getHttpErrorMessage(reason, "招生佣金加载失败");
    }
  } finally {
    if (current === request) loading.value = false;
  }
}

onMounted(load);
</script>

<template>
  <ReListPresentation>
    <div class="list-page list-presentation-container">
      <ReListHeading title="招生佣金" />
      <div class="list-filters">
        <el-button :loading="loading" @click="load">刷新</el-button>
      </div>
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <ReListTable
        v-loading="loading"
        list-key="finance-admission-commission"
        :list-controls="false"
        :data="rows"
        row-key="id"
        empty-text="暂无已确认的招生核算"
        stripe
      >
        <el-table-column prop="teacher_name" label="招生老师" min-width="130" />
        <el-table-column label="核算月" width="115">
          <template #default="{ row }">{{ row.period_start.slice(0, 7) }}</template>
        </el-table-column>
        <el-table-column prop="paid_count" label="缴清人数" width="100" align="right" />
        <el-table-column label="佣金（元）" width="135" align="right">
          <template #default="{ row }">{{ money(row.commission_amount) }}</template>
        </el-table-column>
        <el-table-column label="调整额（元）" width="135" align="right">
          <template #default="{ row }">{{ money(row.adjustment_amount) }}</template>
        </el-table-column>
        <el-table-column label="核算金额（元）" width="150" align="right">
          <template #default="{ row }">{{ money(row.total_amount) }}</template>
        </el-table-column>
        <el-table-column label="确认时间" width="165">
          <template #default="{ row }">{{ dayjs(row.submitted_at).format("YYYY-MM-DD HH:mm") }}</template>
        </el-table-column>
        <el-table-column prop="remark" label="核算说明" min-width="180" show-overflow-tooltip />
      </ReListTable>
      <ReListPagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        @current-change="load"
      />
    </div>
  </ReListPresentation>
</template>
