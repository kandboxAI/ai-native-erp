<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import dayjs from "dayjs";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { useUserStoreHook } from "@/store/modules/user";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getPlateCountReport, exportPlateCountReport,
  type PlateCountDailyRow, type PlateCountFilter,
} from "@plugins/edu/web/src/api/eduCanteenPlateCount";

defineOptions({ name: "CanteenPlateCountReport" });
const userStore = useUserStoreHook();
const canExport = computed(() => userStore.permissions.includes("canteen_plate_count:export"));
const defaultRange = (): [string, string] => {
  const today = dayjs(new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10));
  return [today.startOf("month").format("YYYY-MM-DD"), today.format("YYYY-MM-DD")];
};
const query = reactive({ date_range: defaultRange() as [string, string] | null, page: 1, page_size: 20 });
const rangeFilter = (): PlateCountFilter => ({
  date_from: query.date_range?.[0], date_to: query.date_range?.[1],
});
// 导出沿用已执行的查询条件，输入未提交时不改变导出范围。
const appliedFilters = ref<PlateCountFilter>(rangeFilter());
const rows = ref<PlateCountDailyRow[]>([]);
const total = ref(0);
const loading = ref(false);
const exporting = ref(false);
const hasResult = ref(false);

async function load() {
  if (loading.value) return;
  loading.value = true;
  hasResult.value = false;
  try {
    const { data } = await getPlateCountReport({ ...appliedFilters.value, page: query.page, page_size: query.page_size });
    rows.value = data.items;
    total.value = data.total;
    hasResult.value = true;
  } catch (error) {
    rows.value = [];
    total.value = 0;
    ElMessage.error(getHttpErrorMessage(error));
  } finally {
    loading.value = false;
  }
}
function search() {
  if (loading.value) return;
  if (!query.date_range?.length) {
    ElMessage.warning("请选择供餐日期范围");
    return;
  }
  query.page = 1;
  appliedFilters.value = rangeFilter();
  return load();
}
function reset() {
  if (loading.value) return;
  query.date_range = defaultRange();
  return search();
}
function resizePage() {
  query.page = 1;
  return load();
}
async function exportRecords() {
  if (exporting.value || loading.value || !hasResult.value || !canExport.value) return;
  exporting.value = true;
  try {
    const blob = await exportPlateCountReport({ ...appliedFilters.value });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `食堂点盘_${appliedFilters.value.date_from}_${appliedFilters.value.date_to}.xlsx`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    let message = getHttpErrorMessage(error);
    const data = (error as { response?: { data?: unknown } })?.response?.data;
    if (data instanceof Blob) {
      try { message = JSON.parse(await data.text()).message || message; } catch { /* 使用统一错误提示 */ }
    }
    ElMessage.error(message);
  } finally {
    exporting.value = false;
  }
}
onMounted(load);
</script>

<template>
  <ReListPresentation>
    <div class="list-page list-presentation-container">
      <section class="list-section">
        <ReListHeading data-list-key="canteen-plate-count" />
        <p class="report-note">按组织、日期汇总已填报盘数，一盘折算一就餐人次；历史记录归档只读，未填报与 0 盘分别显示。</p>
        <section class="list-query-panel">
          <el-form inline class="erp-query-form list-filters" @submit.prevent="search">
            <el-form-item label="供餐日期">
              <el-date-picker v-model="query.date_range" type="daterange" value-format="YYYY-MM-DD"
                start-placeholder="开始日期" end-placeholder="结束日期" :disabled="loading" />
            </el-form-item>
            <el-form-item class="list-query-actions">
              <el-button type="primary" native-type="submit" :loading="loading">查询</el-button>
              <el-button :disabled="loading" @click="reset">重置</el-button>
            </el-form-item>
          </el-form>
          <div class="erp-list-panel">
            <ReListTable v-loading="loading" :list-heading="false" list-key="canteen-plate-count"
              :list-refresh="load" :data="rows" row-key="id" stripe>
              <el-table-column prop="service_date" label="供餐日期" min-width="130" />
              <el-table-column prop="org_name" label="所属组织" min-width="180" show-overflow-tooltip />
              <el-table-column prop="breakfast_count" label="早餐（盘）" min-width="125" align="right">
                <template #default="{ row }"><span :class="{ unreported: row.breakfast_count === null }">{{ row.breakfast_count ?? '未填报' }}</span></template>
              </el-table-column>
              <el-table-column prop="lunch_count" label="午餐（盘）" min-width="125" align="right">
                <template #default="{ row }"><span :class="{ unreported: row.lunch_count === null }">{{ row.lunch_count ?? '未填报' }}</span></template>
              </el-table-column>
              <el-table-column prop="dinner_count" label="晚餐（盘）" min-width="125" align="right">
                <template #default="{ row }"><span :class="{ unreported: row.dinner_count === null }">{{ row.dinner_count ?? '未填报' }}</span></template>
              </el-table-column>
              <el-table-column prop="total_count" label="合计（盘）" min-width="130" align="right" />
              <el-table-column prop="reported_meals" label="填报进度" min-width="120" align="center">
                <template #default="{ row }">{{ row.reported_meals }}/3 餐</template>
              </el-table-column>
              <el-table-column prop="is_archived" label="记录状态" min-width="130">
                <template #default="{ row }"><el-tag :type="row.is_archived ? 'info' : 'success'" effect="plain">{{ row.is_archived ? '已归档' : '当日记录' }}</el-tag></template>
              </el-table-column>
              <template #list-actions>
                <ActionButton v-if="canExport" intent="download" :loading="exporting" :disabled="loading || !hasResult" @click="exportRecords">导出 Excel</ActionButton>
              </template>
              <template #list-pagination>
                <ListPagination v-model:current-page="query.page" v-model:page-size="query.page_size"
                  :total="total" :disabled="loading" @current-change="load" @size-change="resizePage" />
              </template>
            </ReListTable>
          </div>
        </section>
      </section>
    </div>
  </ReListPresentation>
</template>

<style scoped>
.report-note { margin: 0 0 16px; color: var(--el-text-color-secondary); font-size: 14px; line-height: 1.6; }
.unreported { color: var(--el-text-color-placeholder); }
</style>
