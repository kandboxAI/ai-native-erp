<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { useDark, useECharts } from "@pureadmin/utils";
import {
  createFinanceDashboardState,
  getFinanceDashboardSummary,
  applyFinanceTuitionSummary,
  getFinanceDemoSummary,
  applyFinanceDemoSummary,
  financeMetricDestination,
} from "@plugins/edu/web/src/api/eduFinance";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import AiEntry from "@/components/AiEntry/index.vue";
import { useAiPageContext } from "@/composables/useAiPageContext";
import { tuitionQuestions } from "./assistant";

defineOptions({ name: "FinanceDashboard" });

const router = useRouter();
const loading = ref(false);
const data = ref(createFinanceDashboardState());
const loadError = ref("");
const tuitionReady = ref(false);
const tuitionSnapshot = ref<string>();
const demoSnapshot = ref<string>();
const demoYear = ref<number>();

function canOpenMetric(key: string) {
  if (
    key === "deferred" &&
    data.value.metrics.find((item) => item.key === key)?.value === "—"
  )
    return false;
  if (["tuition", "ar", "deferred"].includes(key))
    return tuitionReady.value && hasPerms("education:fee-ledger:view");
  return Boolean(demoYear.value) && hasPerms("finance_demo:list");
}
function openMetric(key: string, expenseEntity?: string) {
  if (!canOpenMetric(key)) return;
  const target = financeMetricDestination(key, demoYear.value, expenseEntity);
  if (target) void router.push(target);
}
const getTuitionSnapshot = () => ({
  receipts: tuitionSnapshot.value ? [tuitionSnapshot.value] : [],
  metric_keys: { tuition: ["paid_amount"] },
});
const getSnapshot = () => ({
  receipts: [tuitionSnapshot.value, demoSnapshot.value].filter(
    (value): value is string => Boolean(value),
  ),
});

useAiPageContext({
  pageKey: "finance.dashboard",
  title: "经营看板",
  getSnapshot,
  getContext: () => ({
    filters: {
      period_label: String(data.value.period ?? ""),
    },
    data_source: tuitionReady.value ? "live" : "unknown",
  }),
});

const icons: Record<string, string> = {
  tuition: "ri:money-cny-circle-line",
  expense: "ri:secure-payment-line",
  budget: "ri:pie-chart-2-line",
  ar: "ri:error-warning-line",
  deferred: "ri:time-line",
};

const { isDark } = useDark();
const theme = computed(() => (isDark.value ? "dark" : "light"));
const chartRef = ref();
const { setOptions } = useECharts(chartRef, {
  theme,
  renderer: "svg",
});

function alertType(level: string) {
  if (level === "高") return "danger";
  if (level === "中") return "warning";
  return "info";
}

function statusType(status: string) {
  if (["已提交", "已付款", "已完成"].includes(status)) return "success";
  if (["待审批", "草稿", "待收货"].includes(status)) return "warning";
  return "info";
}

function renderExpenseTrend() {
  const trend = data.value.expenseTrend;
  setOptions({
    tooltip: { trigger: "axis" },
    legend: { data: ["费用支出"], top: 0 },
    grid: { left: 40, right: 16, top: 36, bottom: 28 },
    xAxis: {
      type: "category",
      data: trend.months,
      axisTick: { show: false },
    },
    yAxis: {
      type: "value",
      name: "万元",
      splitLine: { lineStyle: { type: "dashed" } },
    },
    series: [
      {
        name: "费用支出",
        type: "bar",
        barMaxWidth: 36,
        itemStyle: { color: "#2f7dd1", borderRadius: [4, 4, 0, 0] },
        data: trend.amounts,
      },
    ],
  });
}

async function loadData() {
  loading.value = true;
  loadError.value = "";
  tuitionReady.value = false;
  tuitionSnapshot.value = undefined;
  demoSnapshot.value = undefined;
  demoYear.value = undefined;
  data.value = createFinanceDashboardState();
  const errors: string[] = [];
  const loadTuition = async () => {
    if (hasPerms("education:fee-ledger:view")) {
      const result = await getFinanceDashboardSummary();
      applyFinanceTuitionSummary(data.value, result.data);
      tuitionReady.value = true;
      tuitionSnapshot.value = result.data.ai_snapshot;
    } else
      data.value.metrics
        .filter((item) => ["tuition", "ar", "deferred"].includes(item.key))
        .forEach((item) => (item.hint = "暂无查看权限"));
  };
  const loadDemo = async () => {
    if (hasPerms("finance_demo:list")) {
      const result = await getFinanceDemoSummary();
      applyFinanceDemoSummary(data.value, result.data);
      demoSnapshot.value = result.data.ai_snapshot;
      demoYear.value = result.data.fiscal_year;
    } else
      data.value.metrics
        .filter((item) => ["expense", "budget"].includes(item.key))
        .forEach((item) => (item.hint = "暂无查看权限"));
  };
  const results = await Promise.allSettled([loadTuition(), loadDemo()]);
  results.forEach((result, index) => {
    if (result.status === "rejected")
      errors.push(
        getHttpErrorMessage(
          result.reason,
          index === 0
            ? "学费汇总读取失败，请重试"
            : "财务台账汇总读取失败，请重试",
        ),
      );
  });
  loadError.value = errors.join("；");
  loading.value = false;
  await nextTick();
  renderExpenseTrend();
}

onMounted(loadData);
</script>

<template>
  <ReListPresentation :register-context="false">
    <main
      v-loading="loading"
      class="finance-dashboard list-page list-presentation-container"
    >
      <el-alert
        v-if="loadError"
        :title="loadError"
        type="error"
        :closable="false"
        show-icon
      />
      <ReListHeading title="经营看板">
        <p>{{ data.school }} · {{ data.period }}</p>
        <template #actions>
          <el-button data-action="primary" plain @click="loadData"
            >刷新</el-button
          >
          <el-button
            data-action="view"
            type="primary"
            @click="router.push('/finance/budget')"
          >
            进入预算
          </el-button>
        </template>
      </ReListHeading>

      <section class="metric-grid list-page-summary">
        <article
          v-for="item in data.metrics"
          :key="item.key"
          :class="[
            'metric-card',
            `tone-${item.tone}`,
            { 'metric-card--with-ai': item.key === 'tuition' },
          ]"
        >
          <AiEntry
            v-if="item.key === 'tuition'"
            class="metric-ai-entry"
            subject-key="tuition"
            subject-title="学费实收"
            :questions="tuitionQuestions"
            :get-snapshot="getTuitionSnapshot"
          />
          <span class="metric-icon">
            <IconifyIconOnline :icon="icons[item.key]" />
          </span>
          <div>
            <p>{{ item.label }}</p>
            <el-dropdown
              v-if="item.key === 'expense' && canOpenMetric(item.key)"
              trigger="click"
              @command="(entity: string) => openMetric(item.key, entity)"
            >
              <button
                type="button"
                class="metric-value metric-link"
                :aria-label="`查看${item.label}明细`"
              >
                {{ item.value }}
              </button>
              <template #dropdown
                ><el-dropdown-menu>
                  <el-dropdown-item command="expenseClaim"
                    >本年已付报销</el-dropdown-item
                  >
                  <el-dropdown-item command="purchaseInvoice"
                    >本年已付采购发票</el-dropdown-item
                  >
                </el-dropdown-menu></template
              >
            </el-dropdown>
            <button
              v-else-if="canOpenMetric(item.key)"
              type="button"
              class="metric-value metric-link"
              :aria-label="`查看${item.label}明细`"
              @click="openMetric(item.key)"
            >
              {{ item.value }}
            </button>
            <strong v-else>{{ item.value }}</strong>
            <small v-if="item.hint">{{ item.hint }}</small>
          </div>
        </article>
      </section>

      <section class="module-grid">
        <button
          v-for="item in data.moduleStats"
          :key="item.label"
          type="button"
          class="module-card"
          @click="router.push(item.path)"
        >
          <span><IconifyIconOnline :icon="item.icon" /></span>
          <div>
            <b>{{ item.label }}</b>
            <small>{{ item.value }}</small>
          </div>
          <IconifyIconOnline icon="ri:arrow-right-s-line" />
        </button>
      </section>

      <section class="content-grid">
        <el-card shadow="never" class="chart-card">
          <template #header>
            <div class="card-header">
              <div>
                <b>近六个月支出</b>
                <small>已付报销与采购支出（万元）</small>
              </div>
              <small class="muted">更新时间 {{ data.updatedAt }}</small>
            </div>
          </template>
          <div ref="chartRef" class="cashflow-chart" />
        </el-card>

        <el-card shadow="never">
          <template #header>
            <div class="card-header">
              <div>
                <b>预算执行</b>
                <small>成本中心实际发生 vs 预算</small>
              </div>
              <el-button
                data-action="view"
                link
                type="primary"
                @click="router.push('/finance/budget')"
              >
                预算明细
              </el-button>
            </div>
          </template>
          <div class="budget-list">
            <el-empty
              v-if="!data.budgetBars.length"
              description="暂无数据"
              :image-size="60"
            />
            <button
              v-for="item in data.budgetBars"
              :key="item.name"
              type="button"
              class="budget-item"
              @click="router.push(item.path)"
            >
              <div class="budget-top">
                <b>{{ item.name }}</b>
                <span>{{ item.rate }}%</span>
              </div>
              <el-progress
                :percentage="Math.min(item.rate, 100)"
                :stroke-width="8"
                :show-text="false"
                :color="item.rate >= 80 ? '#e5962d' : '#2f7dd1'"
              />
              <small>
                已发生 {{ (item.actual / 10000).toFixed(1) }} 万 / 预算
                {{ (item.budget / 10000).toFixed(1) }} 万
              </small>
            </button>
          </div>
        </el-card>
      </section>

      <section class="content-grid">
        <el-card shadow="never">
          <template #header>
            <div class="card-header">
              <div>
                <b>经营风险关注</b>
                <small>逾期收费、在途采购、资产维修</small>
              </div>
            </div>
          </template>
          <div class="alert-list">
            <el-empty
              v-if="!data.alerts.length"
              description="暂无数据"
              :image-size="60"
            />
            <button
              v-for="item in data.alerts"
              :key="item.title"
              type="button"
              @click="router.push(item.path)"
            >
              <el-tag :type="alertType(item.level)" effect="plain" size="small">
                {{ item.level }}
              </el-tag>
              <div>
                <b>{{ item.title }}</b>
                <small>{{ item.detail }}</small>
              </div>
              <IconifyIconOnline icon="ri:arrow-right-s-line" />
            </button>
          </div>
        </el-card>

        <el-card shadow="never">
          <template #header>
            <div class="card-header">
              <div>
                <b>近期财务单据</b>
                <small>收款、发票、报销、资产变动</small>
              </div>
              <el-button
                data-action="primary"
                link
                type="primary"
                @click="loadData"
                >刷新</el-button
              >
            </div>
          </template>
          <ReListTable
            list-compact
            list-key="index-0"
            list-local
            :list-refresh="loadData"
            :data="data.recentDocs"
            size="small"
          >
            <el-table-column prop="doctype" label="类型" width="90" />
            <el-table-column prop="name" label="单号" min-width="150" />
            <el-table-column
              prop="title"
              label="摘要"
              min-width="160"
              show-overflow-tooltip
            />
            <el-table-column prop="date" label="日期" width="110" />
            <el-table-column prop="status" label="状态" width="90">
              <template #default="{ row }">
                <el-tag :type="statusType(row.status)" effect="plain">
                  {{ row.status }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="" width="70">
              <template #default="{ row }">
                <el-button
                  data-action="view"
                  link
                  type="primary"
                  @click="router.push(row.path)"
                >
                  查看
                </el-button>
              </template>
            </el-table-column>
          </ReListTable>
        </el-card>
      </section>
    </main>
  </ReListPresentation>
</template>

<style scoped>
.finance-dashboard {
  display: grid;
  gap: 16px;
  padding: 18px;
}

.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 150px;
  padding: 28px 32px;
  color: #fff;
  background:
    radial-gradient(circle at 88% 0, rgb(79 168 255 / 28%), transparent 30%),
    linear-gradient(120deg, #163a63, #1f6aa5 55%, #2a9b8f);
  border-radius: 16px;
  box-shadow: 0 12px 28px rgb(22 58 99 / 18%);
}

.eyebrow,
.hero h1,
.hero-desc {
  margin: 0;
}

.eyebrow {
  margin-bottom: 7px;
  font-size: 12px;
  letter-spacing: 0.12em;
  opacity: 0.82;
}

.hero h1 {
  margin-bottom: 8px;
  font-size: 28px;
  font-weight: 650;
}

.hero-desc {
  max-width: 560px;
  font-size: 14px;
  line-height: 1.6;
  opacity: 0.9;
}

.hero-actions {
  display: flex;
  gap: 10px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
}

.metric-card {
  position: relative;
  display: flex;
  gap: 14px;
  align-items: center;
  padding: 18px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.metric-ai-entry {
  position: absolute;
  top: 8px;
  right: 8px;
}

.metric-card--with-ai {
  padding-right: 56px;
}

.metric-ai-entry :deep(.ai-entry) {
  width: 40px;
  height: 40px;
  padding: 4px;
  border-radius: 10px;
}

.metric-ai-entry :deep(.ai-entry svg) {
  width: 32px;
  height: 32px;
}

.metric-icon {
  display: grid;
  flex: 0 0 46px;
  place-items: center;
  height: 46px;
  font-size: 22px;
  color: #2468a8;
  background: #e9f3ff;
  border-radius: 12px;
}

.metric-card p,
.metric-card small {
  display: block;
  margin: 0;
  color: var(--el-text-color-secondary);
}

.metric-card strong,
.metric-value {
  display: block;
  margin: 4px 0;
  font-size: 24px;
}

.metric-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font-family: inherit;
  font-weight: 700;
  cursor: pointer;
}
.metric-link:hover {
  color: var(--el-color-primary);
  text-decoration: underline;
}
.metric-link:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 3px;
}

.tone-orange .metric-icon {
  color: #b56a0a;
  background: #fff3df;
}

.tone-violet .metric-icon {
  color: #6b4fc4;
  background: #f1ecff;
}

.tone-teal .metric-icon {
  color: #1f8f78;
  background: #e6f7f2;
}

.tone-rose .metric-icon {
  color: #c2415a;
  background: #ffe8ed;
}

.module-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.module-card {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 16px 18px;
  text-align: left;
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.module-card > span:first-child {
  display: grid;
  flex: 0 0 40px;
  place-items: center;
  height: 40px;
  font-size: 20px;
  color: #1f6aa5;
  background: #edf5fc;
  border-radius: 10px;
}

.module-card b,
.module-card small {
  display: block;
}

.module-card small {
  margin-top: 2px;
  color: var(--el-text-color-secondary);
}

.content-grid {
  display: grid;
  grid-template-columns: 1.2fr 1fr;
  gap: 16px;
}

.card-header {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}

.card-header b,
.card-header small {
  display: block;
}

.card-header small,
.muted {
  color: var(--el-text-color-secondary);
}

.cashflow-chart {
  width: 100%;
  height: 280px;
}

.budget-list,
.alert-list {
  display: grid;
  gap: 12px;
}

.budget-item,
.alert-list > button {
  width: 100%;
  padding: 12px;
  text-align: left;
  cursor: pointer;
  background: var(--el-fill-color-blank);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.budget-top {
  display: flex;
  justify-content: space-between;
  margin-bottom: 8px;
}

.budget-item small,
.alert-list small {
  display: block;
  margin-top: 8px;
  color: var(--el-text-color-secondary);
}

.alert-list > button {
  display: flex;
  gap: 12px;
  align-items: center;
}

.alert-list b {
  display: block;
}

@media (width <= 1200px) {
  .metric-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .module-grid,
  .content-grid {
    grid-template-columns: 1fr;
  }
}

@media (width <= 768px) {
  .hero {
    flex-direction: column;
    gap: 16px;
    align-items: flex-start;
  }

  .metric-grid {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
