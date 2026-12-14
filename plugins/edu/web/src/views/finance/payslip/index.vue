<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { ElMessage } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import ListPagination from "@/components/ListPagination/index.vue";
import {
  payrollRequest,
  money,
  type PayrollRow,
} from "../../../api/eduPayslip";
import SlipDetail from "./SlipDetail.vue";
const route = useRoute(),
  month = ref(""),
  batchId = ref(route.query.batch_id),
  page = ref(1),
  size = ref(10),
  total = ref(0),
  rows = ref<PayrollRow[]>([]),
  detail = ref<PayrollRow>(),
  loading = ref(false);
async function load() {
  loading.value = true;
  try {
    const r = await payrollRequest<{ rows: PayrollRow[]; total: number }>(
      "/my-slips",
      {
        month: month.value || undefined,
        batch_id: batchId.value || undefined,
        page: page.value,
        page_size: size.value,
      },
    );
    rows.value = r.data.rows;
    total.value = r.data.total;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    loading.value = false;
  }
}
async function view(id: string) {
  try {
    detail.value = (await payrollRequest<PayrollRow>(`/my-slips/${id}`)).data;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  }
}
function search() {
  batchId.value = undefined;
  page.value = 1;
  load();
}
onMounted(load);
</script>
<template>
  <div class="payroll-page">
    <h2>我的工资条</h2>
    <el-card shadow="never"
      ><el-form inline class="erp-query-form" @submit.prevent="search"
        ><el-form-item label="工资月份"
          ><el-date-picker
            v-model="month"
            type="month"
            value-format="YYYY-MM"
            clearable /></el-form-item
        ><el-form-item
          ><el-button type="primary" native-type="submit"
            >查询</el-button
          ></el-form-item
        ></el-form
      >
      <div class="erp-list-panel">
        <el-table v-loading="loading" :data="rows"
          ><el-table-column
            prop="month"
            label="工资月份"
            width="140"
          /><el-table-column
            prop="type_name"
            label="人员类型"
          /><el-table-column label="实发工资（元）"
            ><template #default="{ row }"
              ><strong class="payroll-money">{{
                money(row.net)
              }}</strong></template
            ></el-table-column
          ><el-table-column label="操作" width="120"
            ><template #default="{ row }"
              ><el-button link type="primary" @click="view(row.id)"
                >查看工资条</el-button
              ></template
            ></el-table-column
          ><template #empty>暂无已发布的工资条</template></el-table
        ><ListPagination
          v-model:current-page="page"
          v-model:page-size="size"
          :total="total"
          @current-change="load"
          @size-change="search"
        /></div></el-card
    ><el-dialog
      :model-value="!!detail"
      title="工资条详情"
      width="min(900px,94vw)"
      destroy-on-close
      @close="detail = undefined"
      ><SlipDetail v-if="detail" :row="detail" /><template #footer
        ><el-button @click="detail = undefined">关闭</el-button></template
      ></el-dialog
    >
  </div>
</template>
<style scoped>
.payroll-page {
  padding: 20px;
}
.payroll-page h2 {
  margin: 0 0 24px;
}
.payroll-money {
  font-size: 18px;
  color: var(--el-color-primary);
  font-variant-numeric: tabular-nums;
}
</style>
