<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import dayjs from "dayjs";
import * as echarts from "echarts";
import { ElMessage } from "element-plus";
import {
  exportCanteenAnalytics,
  getCanteenAnalytics,
  type CanteenAnalytics,
  type CanteenAnalyticsQuery
} from "@plugins/edu/web/src/api/eduCanteen";
import { getHttpErrorMessage } from "@/utils/http/index";
import { hasPerms } from "@/utils/auth";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";

defineOptions({ name: "LogisticsCanteenAnalytics" });
const router = useRouter();
const canListSurveys = hasPerms("canteen:survey:list");
const canExport = hasPerms("canteen:analytics:export");
const query = reactive({ month: dayjs().format("YYYY-MM"), meal_type_code: "" });
const loadedQuery = ref<CanteenAnalyticsQuery>({ ...query });
const loading = ref(false);
const exporting = ref(false);
const loadError = ref("");
const data = ref<CanteenAnalytics>({
  period: { month: null, date_from: null, date_to: null },
  summary: {}, meals: [], dishes: [], trend: [], keywords: [], comments: [], groups: []
});
const mealTypes = [
  { value: "breakfast", label: "早餐", color: "#b7791f" },
  { value: "lunch", label: "午餐", color: "#2563a6" },
  { value: "dinner", label: "晚餐", color: "#168477" }
];
const monthLabel = computed(() => dayjs(`${loadedQuery.value.month}-01`).format("YYYY年M月"));
const mealRows = computed(() => data.value.meals.filter(
  item => !loadedQuery.value.meal_type_code || item.meal_type_code === loadedQuery.value.meal_type_code
));
const hasTrend = computed(() => data.value.trend.some(item => item.average_rating != null));
const dishKeyword = ref("");
const dishPage = ref(1);
const dishPageSize = ref(20);
const filteredDishes = computed(() => {
  const keyword = dishKeyword.value.trim().toLowerCase();
  return data.value.dishes.filter(item => !keyword || item.dish_name.toLowerCase().includes(keyword))
    .slice().sort((a, b) => (b.overall_rating ?? -1) - (a.overall_rating ?? -1) || b.response_count - a.response_count);
});
const dishRows = computed(() => filteredDishes.value.slice(
  (dishPage.value - 1) * dishPageSize.value, dishPage.value * dishPageSize.value
));
const trendRef = ref<HTMLElement>();
let trendChart: echarts.ECharts | undefined;
let observer: ResizeObserver | undefined;
let requestSequence = 0;

function params(): CanteenAnalyticsQuery {
  return { month: query.month, ...(query.meal_type_code ? { meal_type_code: query.meal_type_code } : {}) };
}
function score(value: number | null | undefined) {
  return value == null ? "—" : value.toFixed(2);
}
function percent(value: number | null | undefined, count?: number) {
  return value == null || count === 0 ? "—" : `${value.toFixed(1)}%`;
}
function resetDishPage() {
  dishPage.value = 1;
}
async function load() {
  if (!query.month) return;
  const request = ++requestSequence;
  const filters = params();
  loading.value = true;
  loadError.value = "";
  try {
    const response = await getCanteenAnalytics(filters);
    if (request !== requestSequence) return;
    data.value = response.data;
    loadedQuery.value = filters;
    resetDishPage();
    await nextTick();
    renderChart();
  } catch (error) {
    if (request === requestSequence) loadError.value = getHttpErrorMessage(error);
  } finally {
    if (request === requestSequence) loading.value = false;
  }
}
function monthChanged(value: string | null) {
  query.month = value || dayjs().format("YYYY-MM");
  return load();
}
function searchList() {
  return load();
}
function resetList() {
  Object.assign(query, { month: dayjs().format("YYYY-MM"), meal_type_code: "" });
  dishKeyword.value = "";
  return load();
}
async function exportReport() {
  if (exporting.value) return;
  exporting.value = true;
  try {
    const blob = await exportCanteenAnalytics({ ...loadedQuery.value });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${loadedQuery.value.month}-口味调研月度汇总.xlsx`;
    link.click();
    URL.revokeObjectURL(url);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  } finally {
    exporting.value = false;
  }
}
function renderChart() {
  if (!trendRef.value || !hasTrend.value) return;
  trendChart ||= echarts.init(trendRef.value);
  const firstDay = dayjs(`${loadedQuery.value.month}-01`);
  const dates = Array.from({ length: firstDay.daysInMonth() }, (_, index) => firstDay.add(index, "day").format("YYYY-MM-DD"));
  const meals = mealTypes.filter(item => !loadedQuery.value.meal_type_code || item.value === loadedQuery.value.meal_type_code);
  const values = new Map(data.value.trend.map(item => [`${item.date}:${item.meal_type_code}`, item.average_rating]));
  trendChart.setOption({
    tooltip: { trigger: "axis", valueFormatter: (value: unknown) => value == null ? "无评分" : `${Number(value).toFixed(2)} 分` },
    legend: { top: 0, right: 0, data: meals.map(item => item.label) },
    grid: { left: 35, right: 18, top: 42, bottom: 26, containLabel: true },
    xAxis: { type: "category", boundaryGap: false, data: dates.map(item => `${Number(item.slice(-2))}日`), axisTick: { show: false }, axisLine: { lineStyle: { color: "#d7dee7" } }, axisLabel: { color: "#667085" } },
    yAxis: { type: "value", min: 0, max: 5, interval: 1, name: "分", splitLine: { lineStyle: { color: "#edf0f4" } } },
    series: meals.map(item => ({
      name: item.label, type: "line", connectNulls: false, symbolSize: 7,
      itemStyle: { color: item.color }, lineStyle: { width: 2 },
      data: dates.map(day => values.get(`${day}:${item.value}`) ?? null)
    }))
  }, true);
  trendChart.resize();
}
onMounted(async () => {
  await load();
  observer = new ResizeObserver(() => trendChart?.resize());
  if (trendRef.value) observer.observe(trendRef.value);
});
onBeforeUnmount(() => {
  requestSequence++;
  observer?.disconnect();
  trendChart?.dispose();
});
</script>

<template>
  <ReListPresentation title="月度口味调研汇总" :filters="loadedQuery">
    <div class="monthly-page">
      <ReListHeading>
        <template #title>月度口味调研汇总</template>
        <template #actions>
          <el-button v-if="canListSurveys" @click="router.push('/logistics/canteen/surveys')">返回口味调研</el-button>
          <ActionButton v-if="canExport" intent="download" :loading="exporting" :disabled="loading || !!loadError" @click="exportReport">导出月报</ActionButton>
        </template>
      </ReListHeading>

      <section class="report-filter">
        <el-form inline class="erp-query-form" @submit.prevent="searchList">
          <el-form-item label="统计月份">
            <el-date-picker v-model="query.month" type="month" value-format="YYYY-MM" format="YYYY年MM月" :clearable="false" style="width: 170px" @change="monthChanged" />
          </el-form-item>
          <el-form-item label="餐次">
            <el-select v-model="query.meal_type_code" placeholder="全部餐次" clearable style="width: 140px" @change="searchList">
              <el-option v-for="item in mealTypes" :key="item.value" :value="item.value" :label="item.label" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" native-type="submit" :loading="loading">查询</el-button>
            <el-button :disabled="loading" @click="resetList">重置</el-button>
          </el-form-item>
        </el-form>
      </section>
      <el-alert v-if="loadError" :title="loadError" type="error" show-icon :closable="false" />

      <div v-loading="loading" class="report-content">
        <section class="overview" aria-label="月度概览">
          <article class="overview-item"><span>调研场次</span><div><strong>{{ data.summary.survey_count || 0 }}</strong><small>场</small></div></article>
          <article class="overview-item"><span>收回答卷</span><div><strong>{{ data.summary.response_count || 0 }}</strong><small>份</small></div></article>
          <article class="overview-item"><span>整体满意度</span><div><strong>{{ score(data.summary.overall_rating) }}</strong><small>/ 5 分</small></div></article>
          <article class="overview-item"><span>供餐菜品</span><div><strong>{{ data.summary.dish_count || 0 }}</strong><small>道</small></div></article>
        </section>

        <section class="report-panel meal-panel">
          <div class="panel-heading"><h3>三餐评价对比</h3><span>{{ monthLabel }}</span></div>
          <el-table :data="mealRows" class="report-table">
            <el-table-column prop="meal_type_label" label="餐次" min-width="100" />
            <el-table-column prop="survey_count" label="调研场次" min-width="110" align="right" />
            <el-table-column prop="response_count" label="答卷数" min-width="110" align="right" />
            <el-table-column prop="rated_response_count" label="整体评分数" min-width="120" align="right" />
            <el-table-column label="平均满意度" min-width="130" align="right"><template #default="{ row }">{{ score(row.overall_rating) }}</template></el-table-column>
            <el-table-column label="整体好评率" min-width="130" align="right"><template #default="{ row }">{{ percent(row.positive_rate) }}</template></el-table-column>
          </el-table>
        </section>

        <section class="report-panel trend-panel">
          <div class="panel-heading"><h3>每日满意度趋势</h3><span>按餐次查看 · 满分 5 分</span></div>
          <div v-show="hasTrend" ref="trendRef" class="trend-chart" />
          <el-empty v-if="!hasTrend" description="本月暂无整体满意度评分" :image-size="64" />
        </section>

        <section class="report-panel dish-panel erp-list-panel">
          <div class="panel-heading">
            <div class="dish-title"><h3>菜品评价汇总</h3><span>{{ filteredDishes.length }} 道菜品</span></div>
            <el-input v-model="dishKeyword" placeholder="搜索菜品名称" clearable class="dish-search" @input="resetDishPage" @clear="resetDishPage" />
          </div>
          <el-table :data="dishRows" class="report-table" empty-text="本月暂无菜品评价">
            <el-table-column prop="dish_name" label="菜品名称" min-width="190" show-overflow-tooltip />
            <el-table-column prop="response_count" label="评价数" min-width="100" align="right" />
            <el-table-column label="平均口味评分" min-width="130" align="right"><template #default="{ row }">{{ score(row.overall_rating) }}</template></el-table-column>
            <el-table-column label="好评率" min-width="110" align="right"><template #default="{ row }">{{ percent(row.positive_rate, row.response_count) }}</template></el-table-column>
            <el-table-column label="希望再次供应" min-width="140" align="right"><template #default="{ row }">{{ percent(row.wish_repeat_rate) }}</template></el-table-column>
          </el-table>
          <ListPagination v-if="filteredDishes.length" v-model:current-page="dishPage" v-model:page-size="dishPageSize" :total="filteredDishes.length" @size-change="resetDishPage" />
        </section>
        <p class="report-note">统计已发布及已结束的调研。好评指 4–5 分；未填写的评分不计入平均分及好评率，同一道菜跨场次合并统计。</p>
      </div>
    </div>
  </ReListPresentation>
</template>

<style scoped>
.monthly-page { padding: 4px; }
.monthly-page :deep(.list-heading-actions > .el-button + .el-button) { margin-left: 0; }
.report-filter { padding: 20px; background: var(--el-bg-color); border: 1px solid var(--el-border-color-lighter); border-radius: 8px; }
.report-filter .erp-query-form { margin-bottom: 0; }
.report-content { display: grid; gap: 20px; margin-top: 20px; }
.overview { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); padding: 24px 8px; background: var(--el-bg-color); border: 1px solid var(--el-border-color-lighter); border-radius: 8px; }
.overview-item { padding: 0 24px; border-right: 1px solid var(--el-border-color-lighter); }
.overview-item:last-child { border-right: 0; }
.overview-item > span { font-size: 14px; color: var(--el-text-color-secondary); }
.overview-item > div { display: flex; align-items: baseline; gap: 8px; margin-top: 12px; }
.overview-item strong { font-size: 28px; font-weight: 600; line-height: 1.2; font-variant-numeric: tabular-nums; color: var(--el-text-color-primary); }
.overview-item small { font-size: 14px; color: var(--el-text-color-secondary); }
.report-panel { min-width: 0; padding: 20px; background: var(--el-bg-color); border: 1px solid var(--el-border-color-lighter); border-radius: 8px; }
.panel-heading { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; margin-bottom: 20px; }
.panel-heading h3 { margin: 0; font-size: 16px; font-weight: 600; }
.panel-heading span { font-size: 14px; color: var(--el-text-color-secondary); }
.report-table { --el-table-header-bg-color: var(--el-fill-color-light); }
.report-table :deep(.cell) { font-variant-numeric: tabular-nums; }
.trend-chart { width: 100%; height: 260px; }
.dish-title { display: flex; align-items: center; gap: 12px; }
.dish-search { width: 220px; }
.report-note { margin: 0 0 12px; font-size: 14px; line-height: 1.7; color: var(--el-text-color-secondary); }
@media (width <= 767px) {
  .monthly-page :deep(.list-heading-main) { flex-basis: 100%; }
  .monthly-page :deep(.list-heading-actions) { width: 100%; }
  .overview { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 24px 0; }
  .overview-item { padding: 0 16px; }
  .overview-item:nth-child(2) { border-right: 0; }
  .overview-item strong { font-size: 24px; }
  .report-panel { padding: 16px; }
  .dish-search { width: 100%; }
  .trend-chart { height: 230px; }
}
</style>
