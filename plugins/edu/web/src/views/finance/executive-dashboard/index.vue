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
import { tuitionQuestions } from "../dashboard/assistant";

defineOptions({ name: "FinanceExecutiveDashboard" });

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
  pageKey: "finance.executive-dashboard",
  title: "校长经营驾驶舱",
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
  if (level === "数据不足") return "danger";
  if (level === "样本不足") return "warning";
  if (level === "高") return "danger";
  if (level === "中") return "warning";
  return "info";
}

function statusType(status: string) {
  if (["已提交", "已付款", "已完成"].includes(status)) return "success";
  if (["待审批", "草稿", "待收货"].includes(status)) return "warning";
  return "info";
}

function progressWidth(value: number) {
  return { width: `${Math.min(Math.max(value, 0), 100)}%` };
}

function enrollmentBarHeight(value: number) {
  return { height: `${Math.max((value / 2600) * 100, 8)}%` };
}

function metricStatusType(status: string) {
  if (status === "on-track") return "success";
  if (status === "risk") return "danger";
  return "warning";
}

function metricStatusLabel(status: string) {
  if (status === "on-track") return "达标";
  if (status === "risk") return "风险";
  return "关注";
}

function supportTagType(status: string) {
  if (status === "supported") return "success";
  if (status === "unsupported") return "danger";
  return "warning";
}

function supportLabel(status: string) {
  if (status === "supported") return "有数据";
  if (status === "unsupported") return "无设计能力";
  return "无数据";
}

function supportIcon(status: string) {
  if (status === "supported") return "ri:checkbox-circle-line";
  if (status === "unsupported") return "ri:error-warning-line";
  return "ri:information-line";
}

function supportStatusClass(status: string) {
  return "support-" + status;
}

function isUnavailable(status: string) {
  return status === "no_data" || status === "unsupported";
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

      <ReListHeading title="校长经营驾驶舱">
        <p>
          {{ data.school }} · 2026 学年
          <span class="heading-source">{{ data.executive.dataStatus }}</span>
        </p>
        <template #actions>
          <el-button data-action="primary" plain @click="loadData"
            >刷新</el-button
          >
          <el-button
            data-action="view"
            type="primary"
            @click="router.push('/finance/budget')"
          >
            进入财务总览
          </el-button>
        </template>
      </ReListHeading>

      <section class="executive-hero">
        <div class="hero-copy">
          <span class="hero-kicker">PRESIDENT / CEO VIEW</span>
          <h1>让每一次招生，都通向更好的就业</h1>
          <p>
            用招生、在校质量、专业结构、就业和现金流，回答学校经营最重要的问题：规模是否健康，专业是否有竞争力，学生是否真正走向岗位。
          </p>
          <div class="hero-meta">
            <span
              ><IconifyIconOnline icon="ri:database-2-line" />{{
                data.executive.dataStatus
              }}</span
            >
            <span>最后更新 {{ data.updatedAt }}</span>
          </div>
        </div>
        <div
          :class="[
            'health-panel',
            `support-${data.executive.healthStatus}`,
          ]"
        >
          <div class="health-header">
            <span>经营健康度</span>
            <el-tag
              :type="supportTagType(data.executive.healthStatus)"
              effect="plain"
              size="small"
            >
              <IconifyIconOnline
                :icon="supportIcon(data.executive.healthStatus)"
              />
              {{ data.executive.healthLabel }}
            </el-tag>
          </div>
          <div
            v-if="data.executive.healthScoreSupported"
            class="health-score"
          >
            <strong>{{ data.executive.healthScore }}</strong>
            <span>/ 100</span>
          </div>
          <div
            v-else
            :class="[
              'health-score',
              'health-score--no_data',
            ]"
          >
            <strong>—</strong>
            <span>/ 100</span>
            <IconifyIconOnline
              :icon="supportIcon(data.executive.healthStatus)"
            />
          </div>
          <el-progress
            v-if="data.executive.healthScoreSupported"
            :percentage="data.executive.healthScore"
            :show-text="false"
            :stroke-width="8"
            color="#65c7b3"
          />
          <small>{{ data.executive.healthSummary }}</small>
          <div class="health-data-note">
            <IconifyIconOnline icon="ri:information-line" />
            <span>{{ data.executive.healthDataNote }}</span>
          </div>
        </div>
      </section>

      <section class="section-heading">
        <div>
          <span class="section-kicker">01 / 教育经营</span>
          <h2>先看规模，再看质量</h2>
        </div>
        <small>把招生 → 在校 → 就业串成一条经营链路</small>
      </section>

      <section class="executive-kpi-grid">
        <article
          v-for="item in data.executive.kpis"
          :key="item.key"
          :class="['executive-kpi', `tone-${item.tone}`]"
        >
          <div class="kpi-topline">
            <span class="kpi-icon"
              ><IconifyIconOnline :icon="item.icon"
            /></span>
            <span class="kpi-label">{{ item.label }}</span>
            <IconifyIconOnline
              v-if="item.supportStatus !== 'supported'"
              :class="['kpi-warning-icon', supportStatusClass(item.supportStatus)]"
              :icon="supportIcon(item.supportStatus)"
              :title="item.supportNote"
            />
            <span class="kpi-delta">{{ item.delta }}</span>
          </div>
          <div class="kpi-value">
            <strong>{{ item.value }}</strong
            ><small>{{ item.unit }}</small>
          </div>
          <div class="kpi-note">{{ item.note }}</div>
          <div
            :class="['kpi-support', `support-${item.supportStatus}`]"
            :title="item.supportNote"
          >
            <IconifyIconOnline :icon="supportIcon(item.supportStatus)" />
            {{ supportLabel(item.supportStatus) }}
          </div>
          <div class="kpi-progress">
            <span :style="progressWidth(item.progress)" />
          </div>
          <div class="kpi-footer">
            <span>{{ item.deltaLabel }}</span
            ><span>{{ item.progress }}%</span>
          </div>
        </article>
      </section>

      <section class="executive-grid executive-grid--primary">
        <el-card shadow="never" class="executive-card enrollment-card">
          <template #header>
            <div class="card-header">
              <div>
                <b>近三年招生趋势</b>
                <small>实际招生 vs 招生计划 · 人</small>
              </div>
              <span
                v-if="isUnavailable(data.executive.enrollmentDataSupport)"
                :class="[
                  'card-badge',
                  'card-badge--no_data',
                ]"
              >
                <IconifyIconOnline icon="ri:error-warning-line" />
                数据不足
              </span>
              <span v-else class="card-badge"
                >2026 较 2024 <b>+20.1%</b></span
              >
            </div>
          </template>
          <div
            v-if="!isUnavailable(data.executive.enrollmentDataSupport)"
            class="enrollment-chart"
          >
            <div
              v-for="item in data.executive.enrollmentTrend"
              :key="item.year"
              class="trend-group"
            >
              <div class="trend-bars">
                <div
                  class="trend-bar trend-bar--actual"
                  :style="enrollmentBarHeight(item.actual)"
                >
                  <span>{{ item.actual }}</span>
                </div>
                <div
                  class="trend-bar trend-bar--target"
                  :style="enrollmentBarHeight(item.target)"
                >
                  <span>{{ item.target }}</span>
                </div>
              </div>
              <strong>{{ item.year }}</strong>
              <small>{{ item.growth }}</small>
            </div>
          </div>
          <div
            v-if="!isUnavailable(data.executive.enrollmentDataSupport)"
            class="chart-legend"
          >
            <span><i class="legend-dot legend-dot--actual" />实际招生</span>
            <span><i class="legend-dot legend-dot--target" />招生计划</span>
            <b>目标达成率 95.4%</b>
          </div>
          <div v-else class="data-unavailable data-unavailable--card">
            <IconifyIconOnline icon="ri:error-warning-line" />
            <b>暂无招生事实数据</b>
            <small>{{ data.executive.enrollmentDataNote }}</small>
          </div>
        </el-card>

        <el-card shadow="never" class="executive-card funnel-card">
          <template #header>
            <div class="card-header">
              <div>
                <b>招生转化漏斗</b>
                <small>从有效线索到实际报到</small>
              </div>
              <el-button
                link
                type="primary"
                @click="router.push('/education/list?entity=studentApplicant')"
              >
                查看招生
              </el-button>
            </div>
          </template>
          <div
            v-if="!isUnavailable(data.executive.funnelDataSupport)"
            class="funnel-list"
          >
            <div
              v-for="item in data.executive.admissionFunnel"
              :key="item.label"
              class="funnel-item"
            >
              <div class="funnel-label">
                <span>{{ item.label }}</span
                ><b>{{ item.value }}</b>
              </div>
              <div class="funnel-track">
                <span
                  :class="`tone-${item.tone}`"
                  :style="progressWidth(item.progress)"
                />
              </div>
            </div>
          </div>
          <div
            v-if="!isUnavailable(data.executive.funnelDataSupport)"
            class="funnel-summary"
          >
            <span>报名 → 报到转化率</span><strong>44.0%</strong>
            <small>较去年 <em>+2.6pp</em></small>
          </div>
          <div v-else class="data-unavailable data-unavailable--card">
            <IconifyIconOnline icon="ri:error-warning-line" />
            <b>暂无招生漏斗数据</b>
            <small>{{ data.executive.funnelDataNote }}</small>
          </div>
        </el-card>
      </section>

      <section class="executive-grid executive-grid--secondary">
        <el-card shadow="never" class="executive-card major-card">
          <template #header>
            <div class="card-header">
              <div>
                <b>专业结构与产业匹配</b>
                <small>在校生规模已接入；毕业去向落实率暂无数据</small>
              </div>
              <el-button
                link
                type="primary"
                @click="router.push('/education/employment-statistics')"
              >
                查看专业分析
              </el-button>
            </div>
          </template>
          <div class="major-table-head">
            <span>专业方向</span><span>在校生</span><span>占比</span
            ><span>去向落实</span>
          </div>
          <div
            v-for="item in data.executive.majors"
            :key="item.name"
            class="major-row"
          >
            <div class="major-name">
              <span class="major-dot" :class="`major-dot--${item.tone}`" />{{
                item.name
              }}
            </div>
            <strong>{{ item.students }}</strong>
            <div class="major-share">
              <span><i :style="progressWidth(item.share * 1.6)" /></span
              >{{ item.share }}%
            </div>
            <div class="major-employment">
              <template
                v-if="isUnavailable(data.executive.employmentDataSupport)"
              >
                <strong class="unsupported-value">—</strong>
                <IconifyIconOnline
                  class="major-warning-icon"
                  :icon="supportIcon(data.executive.employmentDataSupport)"
                  :title="data.executive.employmentDataNote"
                />
                <el-tag type="danger" effect="plain" size="small"
                  >无数据</el-tag
                >
              </template>
              <template v-else>
                <strong>{{ item.employment }}</strong
                ><el-tag
                  :type="
                    metricStatusType(
                      item.tone === 'success'
                        ? 'on-track'
                        : item.tone === 'danger'
                          ? 'risk'
                          : 'attention',
                    )
                  "
                  effect="plain"
                  size="small"
                  >{{ item.status }}</el-tag
                >
              </template>
            </div>
          </div>
        </el-card>

        <el-card shadow="never" class="executive-card metrics-card">
          <template #header>
            <div class="card-header">
              <div>
                <b>CEO 关注指标</b>
                <small>目标、差距与动作优先级</small>
              </div>
            </div>
          </template>
          <div class="ceo-metric-list">
            <div
              v-for="item in data.executive.ceoMetrics"
              :key="item.label"
              class="ceo-metric-row"
            >
              <span class="ceo-metric-icon"
                ><IconifyIconOnline :icon="item.icon"
              /></span>
              <div class="ceo-metric-copy">
                <b
                  >{{ item.label }}
                  <IconifyIconOnline
                    v-if="item.supportStatus !== 'supported'"
                    class="ceo-metric-warning"
                    :icon="supportIcon(item.supportStatus)"
                    :title="item.supportNote"
                  /> </b
                ><small>目标 {{ item.target }}</small>
              </div>
              <div class="ceo-metric-value">
                <strong>{{ item.value }}</strong
                ><el-tag
                  :type="
                    item.supportStatus === 'unsupported'
                      ? 'danger'
                      : item.supportStatus === 'no_data'
                        ? 'warning'
                        : metricStatusType(item.status)
                  "
                  effect="plain"
                  size="small"
                  >{{
                    item.supportStatus === 'supported'
                      ? metricStatusLabel(item.status)
                      : supportLabel(item.supportStatus)
                  }}</el-tag
                >
              </div>
              <span :class="['ceo-metric-delta', `is-${item.status}`]">{{
                item.delta
              }}</span>
            </div>
          </div>
        </el-card>
      </section>

      <el-card shadow="never" class="executive-card risk-panel">
        <template #header>
          <div class="card-header">
            <div>
              <b>建议动作：</b>
              <small>AI智能体把看板上的异常，转成下周的会议议题：</small>
            </div>
            <el-tag type="warning" effect="plain"
              >{{ data.executive.risks.length }} 项待跟进</el-tag
            >
          </div>
        </template>
        <div class="ceo-risk-list">
          <button
            v-for="item in data.executive.risks"
            :key="item.title"
            type="button"
            class="ceo-risk-item"
            @click="router.push(item.path)"
          >
            <el-tag :type="alertType(item.level)" effect="dark" size="small">{{
              item.level
            }}</el-tag>
            <IconifyIconOnline
              v-if="item.supportStatus !== 'supported'"
              class="risk-warning-icon"
              :icon="supportIcon(item.supportStatus)"
              title="当前数据不足，不能形成风险结论"
            />
            <div>
              <b>{{ item.title }}</b
              ><small>{{ item.detail }}</small>
            </div>
            <span
              >{{ item.action }}
              <IconifyIconOnline icon="ri:arrow-right-s-line"
            /></span>
          </button>
        </div>
      </el-card>

      <section class="section-heading section-heading--finance">
        <div>
          <span class="section-kicker">02 / 财务与资源</span>
          <h2>现金流和成本要守住</h2>
        </div>
        <small>金额指标按现有财务接口加载，支持继续下钻</small>
      </section>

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

      <section class="data-support-card">
        <div class="data-support-heading">
          <div>
            <span class="section-kicker">DATA COVERAGE</span>
            <h2>经营指标数据支撑</h2>
          </div>
          <div class="data-support-legend">
            <span class="support-legend-item support-legend-item--supported"
              ><IconifyIconOnline icon="ri:checkbox-circle-line" />有数据</span
            >
            <span class="support-legend-item support-legend-item--no-data"
              ><IconifyIconOnline icon="ri:information-line" />无数据</span
            >
            <span class="support-legend-item support-legend-item--no-design"
              ><IconifyIconOnline icon="ri:error-warning-line" />无设计能力</span
            >
          </div>
        </div>
        <div class="health-formula">
          <div class="health-formula__title">
            <IconifyIconOnline icon="ri:formula" />
            <b>经营健康度计算公式</b>
          </div>
          <p>{{ data.executive.healthFormula }}</p>
          <div class="health-formula-grid">
            <div
              v-for="item in data.executive.healthFormulaItems"
              :key="item.label"
              class="health-formula-item"
            >
              <b>{{ item.label }} <em>{{ item.weight }}</em></b>
              <small>{{ item.expression }}</small>
              <span>{{ item.source }}</span>
            </div>
          </div>
        </div>
        <div class="data-support-grid">
          <div
            v-for="item in data.executive.dataSupport"
            :key="item.label"
            :class="['data-support-item', `support-${item.status}`]"
          >
            <div class="data-support-item__topline">
              <span class="data-support-status">
                <IconifyIconOnline :icon="supportIcon(item.status)" />
                {{ supportLabel(item.status) }}
              </span>
              <b>{{ item.label }}</b>
            </div>
            <small>{{ item.source }}</small>
            <p>{{ item.note }}</p>
          </div>
        </div>
      </section>

    </main>
  </ReListPresentation>
</template>

<style scoped>
.finance-dashboard {
  display: grid;
  gap: 18px;
  padding: 18px;
  background: #f4f7fb;
}

.heading-source {
  display: inline-flex;
  align-items: center;
  padding: 3px 8px;
  margin-left: 8px;
  font-size: 12px;
  line-height: 1.2;
  color: #297a6e;
  background: #e4f5f1;
  border-radius: 999px;
}

.executive-hero {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(270px, 0.55fr);
  gap: 24px;
  min-height: 186px;
  padding: 28px 32px;
  overflow: hidden;
  color: #fff;
  background:
    radial-gradient(circle at 82% -30%, rgb(94 203 189 / 28%), transparent 38%),
    linear-gradient(118deg, #102f50 0%, #1c587d 58%, #227a82 100%);
  border-radius: 18px;
  box-shadow: 0 14px 32px rgb(21 64 92 / 16%);
}

.executive-hero::after {
  position: absolute;
  right: -65px;
  bottom: -105px;
  width: 260px;
  height: 260px;
  content: "";
  border: 1px solid rgb(255 255 255 / 14%);
  border-radius: 50%;
  box-shadow:
    0 0 0 24px rgb(255 255 255 / 4%),
    0 0 0 48px rgb(255 255 255 / 3%);
}

.hero-copy,
.health-panel {
  position: relative;
  z-index: 1;
}

.hero-kicker,
.section-kicker {
  display: block;
  text-transform: uppercase;
  letter-spacing: 0.14em;
}

.hero-kicker {
  margin-bottom: 8px;
  font-size: 11px;
  color: rgb(255 255 255 / 70%);
}

.hero-copy h1 {
  margin: 0 0 9px;
  font-size: 26px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.hero-copy p {
  max-width: 650px;
  margin: 0;
  font-size: 14px;
  line-height: 1.7;
  color: rgb(255 255 255 / 78%);
}

.hero-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  margin-top: 18px;
  font-size: 12px;
  color: rgb(255 255 255 / 65%);
}

.hero-meta span {
  display: inline-flex;
  gap: 5px;
  align-items: center;
}

.health-panel {
  align-self: stretch;
  padding: 16px 18px;
  background: rgb(7 29 50 / 26%);
  border: 1px solid rgb(255 255 255 / 14%);
  border-radius: 14px;
  backdrop-filter: blur(8px);
}

.health-header,
.kpi-topline,
.kpi-footer,
.funnel-label,
.chart-legend,
.major-table-head,
.major-employment,
.ceo-metric-value,
.ceo-risk-item,
.funnel-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.health-header {
  font-size: 13px;
  color: rgb(255 255 255 / 80%);
}

.health-score {
  display: flex;
  align-items: baseline;
  margin: 14px 0 8px;
}

.health-score strong {
  font-size: 44px;
  line-height: 1;
  letter-spacing: -0.05em;
}

.health-score span {
  margin-left: 6px;
  font-size: 13px;
  color: rgb(255 255 255 / 55%);
}

.health-panel :deep(.el-progress-bar__outer) {
  background: rgb(255 255 255 / 15%);
}

.health-panel small {
  display: block;
  margin-top: 10px;
  line-height: 1.5;
  color: rgb(255 255 255 / 66%);
}

.health-panel.support-unsupported {
  border-color: rgb(245 108 108 / 58%);
}

.health-panel.support-no_data {
  border-color: rgb(230 162 60 / 60%);
}

.health-score--no_data {
  color: #ffe1a8;
}

.health-score--unsupported {
  color: #ffd4d4;
}

.health-score--no_data > svg {
  margin-left: 10px;
  color: #ffc266;
}

.health-score--unsupported > svg {
  margin-left: 10px;
  color: #ff9f9f;
}

.health-data-note {
  display: flex;
  gap: 6px;
  align-items: flex-start;
  padding-top: 9px;
  margin-top: 10px;
  font-size: 11px;
  color: rgb(255 220 220 / 78%);
  border-top: 1px solid rgb(255 255 255 / 13%);
}

.health-data-note svg {
  flex: 0 0 auto;
  margin-top: 2px;
}

.data-support-card {
  padding: 18px 20px 20px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 14px;
  box-shadow: 0 5px 15px rgb(28 61 88 / 3%);
}

.data-support-heading {
  display: flex;
  gap: 16px;
  align-items: flex-end;
  justify-content: space-between;
  margin-bottom: 14px;
}

.data-support-heading h2 {
  margin: 0;
  font-size: 17px;
  color: var(--el-text-color-primary);
}

.data-support-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 11px;
}

.health-formula {
  padding: 12px 14px;
  margin-bottom: 14px;
  background: #f6f9fc;
  border: 1px solid #e8eff5;
  border-radius: 9px;
}

.health-formula__title {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 12px;
  color: var(--el-text-color-primary);
}

.health-formula__title svg {
  color: #2d82a2;
}

.health-formula > p {
  margin: 6px 0 10px;
  font-size: 11px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.health-formula-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
}

.health-formula-item {
  min-width: 0;
  padding: 8px;
  background: var(--el-bg-color);
  border-radius: 7px;
}

.health-formula-item b,
.health-formula-item small,
.health-formula-item span {
  display: block;
}

.health-formula-item b {
  font-size: 11px;
  color: var(--el-text-color-primary);
}

.health-formula-item em {
  margin-left: 3px;
  font-size: 10px;
  font-style: normal;
  color: #2d82a2;
}

.health-formula-item small,
.health-formula-item span {
  margin-top: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 10px;
  line-height: 1.4;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.health-formula-item span {
  color: #8a9bab;
}

.support-legend-item,
.data-support-status,
.kpi-support {
  display: inline-flex;
  gap: 4px;
  align-items: center;
}

.support-legend-item--supported,
.support-supported {
  color: #278b78;
}

.support-legend-item--no-data,
.support-no_data {
  color: #bf7b1b;
}

.support-legend-item--no-design,
.support-unsupported {
  color: #d34f5c;
}

.data-support-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.data-support-item {
  min-width: 0;
  padding: 12px;
  background: #f7fafc;
  border: 1px solid #edf2f6;
  border-left: 3px solid #68bfa9;
  border-radius: 9px;
}

.data-support-item.support-no_data {
  background: #fffaf0;
  border-color: #f5e2bd;
  border-left-color: #e4a14b;
}

.data-support-item.support-unsupported {
  background: #fff8f8;
  border-color: #f6d9dc;
  border-left-color: #dc6673;
}

.data-support-item__topline {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
}

.data-support-item__topline b {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-text-color-primary);
  white-space: nowrap;
}

.data-support-status {
  flex: 0 0 auto;
  font-size: 10px;
  font-weight: 700;
}

.data-support-item small,
.data-support-item p {
  display: block;
  margin: 6px 0 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 10px;
  line-height: 1.45;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.data-support-item p {
  margin-top: 3px;
  white-space: normal;
}

.section-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  margin: 4px 0 -2px;
}

.section-kicker {
  margin-bottom: 4px;
  font-size: 11px;
  font-weight: 700;
  color: #2d82a2;
}

.section-heading h2 {
  margin: 0;
  font-size: 21px;
  color: var(--el-text-color-primary);
  letter-spacing: -0.02em;
}

.section-heading > small {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.section-heading--finance {
  padding-top: 18px;
  margin-top: 10px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.executive-kpi-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
}

.executive-kpi {
  min-width: 0;
  padding: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 14px;
  box-shadow: 0 5px 15px rgb(28 61 88 / 3%);
}

.kpi-topline {
  gap: 8px;
}

.kpi-icon,
.ceo-metric-icon {
  display: grid;
  flex: 0 0 34px;
  place-items: center;
  height: 34px;
  font-size: 18px;
  color: #2876a8;
  background: #eaf4fc;
  border-radius: 9px;
}

.kpi-label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.kpi-delta {
  font-size: 11px;
  font-weight: 700;
  color: #278b78;
  white-space: nowrap;
}

.kpi-warning-icon {
  flex: 0 0 auto;
  color: #d34f5c;
}

.executive-kpi.support-unsupported {
  background: #fff8f8;
  border-color: #f3cdd2;
}

.executive-kpi.support-no_data {
  background: #fffaf0;
  border-color: #f5e2bd;
}

.executive-kpi.support-unsupported .kpi-value strong,
.executive-kpi.support-unsupported .kpi-delta {
  color: #d34f5c;
}

.executive-kpi.support-no_data .kpi-value strong,
.executive-kpi.support-no_data .kpi-delta {
  color: #bf7b1b;
}

.kpi-warning-icon.support-no_data {
  color: #bf7b1b;
}

.kpi-value {
  display: flex;
  align-items: baseline;
  margin-top: 14px;
}

.kpi-value strong {
  font-size: 29px;
  line-height: 1;
  color: var(--el-text-color-primary);
  letter-spacing: -0.04em;
}

.kpi-value small {
  margin-left: 5px;
  color: var(--el-text-color-secondary);
}

.kpi-note,
.kpi-footer {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}

.kpi-note {
  min-height: 17px;
  margin-top: 7px;
}

.kpi-support {
  margin-top: 5px;
  font-size: 10px;
  font-weight: 600;
}

.kpi-progress,
.funnel-track,
.major-share > span {
  overflow: hidden;
  background: #edf2f6;
  border-radius: 99px;
}

.kpi-progress {
  height: 5px;
  margin-top: 12px;
}

.kpi-progress span,
.funnel-track span,
.major-share i {
  display: block;
  height: 100%;
  border-radius: inherit;
}

.kpi-footer {
  margin-top: 6px;
}

.executive-kpi.tone-violet .kpi-icon {
  color: #6b54bf;
  background: #f0edff;
}

.executive-kpi.tone-violet .kpi-progress span,
.funnel-track .tone-violet {
  background: #8b77dd;
}

.executive-kpi.tone-teal .kpi-icon {
  color: #218e7c;
  background: #e5f7f2;
}

.executive-kpi.tone-teal .kpi-progress span,
.funnel-track .tone-teal {
  background: #55bca7;
}

.executive-kpi.tone-orange .kpi-icon {
  color: #ba7419;
  background: #fff3df;
}

.executive-kpi.tone-orange .kpi-progress span,
.funnel-track .tone-orange {
  background: #e4a14b;
}

.executive-kpi.tone-rose .kpi-icon {
  color: #bf526a;
  background: #ffebef;
}

.executive-kpi.tone-rose .kpi-progress span {
  background: #dc7186;
}

.executive-kpi.tone-blue .kpi-progress span,
.funnel-track .tone-blue {
  background: #368bd1;
}

.executive-grid,
.content-grid {
  display: grid;
  gap: 16px;
}

.executive-grid--primary {
  grid-template-columns: 1.3fr 0.9fr;
}

.executive-grid--secondary {
  grid-template-columns: 1.25fr 0.95fr;
}

.executive-card :deep(.el-card__header) {
  padding: 17px 20px 14px;
  border-bottom-color: var(--el-border-color-lighter);
}

.executive-card :deep(.el-card__body) {
  padding: 18px 20px;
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

.card-header b {
  font-size: 15px;
  color: var(--el-text-color-primary);
}

.card-header small,
.muted {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.card-badge {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 5px 9px;
  font-size: 11px;
  color: #2a7b68;
  white-space: nowrap;
  background: #e9f7f2;
  border-radius: 6px;
}

.card-badge b {
  display: inline;
}

.card-badge--no_data {
  color: #bf7b1b;
  background: #fff5df;
}

.card-badge--unsupported {
  color: #d34f5c;
  background: #fff0f1;
}

.data-unavailable {
  display: grid;
  gap: 5px;
  place-content: center;
  min-height: 120px;
  color: #d34f5c;
  text-align: center;
}

.data-unavailable > svg {
  justify-self: center;
  font-size: 25px;
}

.data-unavailable b {
  font-size: 13px;
}

.data-unavailable small {
  max-width: 340px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

.data-unavailable--card {
  min-height: 216px;
}

.enrollment-chart {
  display: flex;
  gap: 34px;
  align-items: flex-end;
  height: 216px;
  padding: 12px 28px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.trend-group {
  display: grid;
  flex: 1;
  align-items: end;
  min-width: 0;
  height: 100%;
  text-align: center;
}

.trend-bars {
  display: flex;
  gap: 7px;
  align-items: flex-end;
  justify-content: center;
  height: 168px;
}

.trend-bar {
  position: relative;
  width: 30px;
  min-height: 12px;
  border-radius: 6px 6px 0 0;
}

.trend-bar span {
  position: absolute;
  top: -20px;
  left: 50%;
  font-size: 10px;
  color: var(--el-text-color-secondary);
  transform: translateX(-50%);
}

.trend-bar--actual {
  background: linear-gradient(180deg, #398fd2, #2c6fad);
}

.trend-bar--target {
  background: #d9e6ee;
}

.trend-group > strong {
  margin-top: 10px;
  font-size: 13px;
  color: var(--el-text-color-primary);
}

.trend-group > small {
  margin-top: 3px;
  font-size: 11px;
  color: #2b8c79;
}

.chart-legend {
  gap: 16px;
  justify-content: flex-start;
  margin-top: 15px;
  font-size: 11px;
  color: var(--el-text-color-secondary);
}

.chart-legend span {
  display: inline-flex;
  gap: 5px;
  align-items: center;
}

.chart-legend b {
  margin-left: auto;
  font-weight: 600;
  color: #2c7f6d;
}

.legend-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.legend-dot--actual {
  background: #3287ca;
}

.legend-dot--target {
  background: #d9e6ee;
}

.funnel-list {
  display: grid;
  gap: 16px;
  padding: 4px 0 6px;
}

.funnel-label {
  margin-bottom: 7px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.funnel-label b {
  font-size: 14px;
  color: var(--el-text-color-primary);
}

.funnel-track {
  height: 9px;
}

.funnel-summary {
  gap: 8px;
  justify-content: flex-start;
  padding: 12px 13px;
  margin-top: 12px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  background: #f6f9fb;
  border-radius: 9px;
}

.funnel-summary strong {
  font-size: 17px;
  color: #2d6f9c;
}

.funnel-summary small {
  margin-left: auto;
}

.funnel-summary em {
  font-style: normal;
  color: #278b78;
}

.major-table-head,
.major-row {
  display: grid;
  grid-template-columns: 1.2fr 0.65fr 1.35fr 1.05fr;
  gap: 12px;
  align-items: center;
}

.major-table-head {
  padding: 0 0 10px;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.major-table-head span:nth-child(n + 2),
.major-row > strong,
.major-row > .major-share {
  text-align: right;
}

.major-row {
  min-height: 42px;
  padding: 8px 0;
  border-bottom: 1px solid #f0f3f6;
}

.major-row:last-child {
  border-bottom: 0;
}

.major-name {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 12px;
  color: var(--el-text-color-primary);
}

.major-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.major-dot--success {
  background: #48b69f;
}

.major-dot--warning {
  background: #e7a74f;
}

.major-dot--danger {
  background: #da6c7f;
}

.major-row > strong {
  font-size: 12px;
  color: var(--el-text-color-primary);
}

.major-share {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: flex-end;
  font-size: 11px;
  color: var(--el-text-color-secondary);
}

.major-share > span {
  width: 56px;
  height: 5px;
}

.major-share i {
  background: #6fa9cc;
}

.major-employment {
  gap: 7px;
  justify-content: flex-end;
}

.major-employment > strong {
  font-size: 12px;
  color: #2b7c6b;
}

.major-employment .unsupported-value {
  color: #d34f5c;
}

.major-warning-icon,
.ceo-metric-warning {
  color: #d34f5c;
}

.ceo-metric-list {
  display: grid;
}

.ceo-metric-row {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr) auto auto;
  gap: 10px;
  align-items: center;
  min-height: 48px;
  border-bottom: 1px solid #f0f3f6;
}

.ceo-metric-row:last-child {
  border-bottom: 0;
}

.ceo-metric-icon {
  flex-basis: 30px;
  width: 30px;
  height: 30px;
  font-size: 15px;
  color: #5180a1;
  background: #eef5f9;
}

.ceo-metric-copy b,
.ceo-metric-copy small {
  display: block;
}

.ceo-metric-copy b {
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.ceo-metric-warning {
  margin-left: 3px;
  vertical-align: -2px;
}

.ceo-metric-copy small {
  margin-top: 2px;
  font-size: 10px;
  color: var(--el-text-color-secondary);
}

.ceo-metric-value {
  gap: 7px;
}

.ceo-metric-value strong {
  font-size: 13px;
  color: var(--el-text-color-primary);
}

.ceo-metric-delta {
  min-width: 48px;
  font-size: 10px;
  color: #d8922b;
  text-align: right;
}

.ceo-metric-delta.is-on-track {
  color: #278b78;
}

.ceo-metric-delta.is-risk {
  color: #c64c62;
}

.risk-panel :deep(.el-card__body) {
  padding-top: 8px;
  padding-bottom: 8px;
}

.ceo-risk-list {
  display: grid;
}

.ceo-risk-item {
  gap: 14px;
  width: 100%;
  min-height: 58px;
  padding: 10px 2px;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-bottom: 1px solid #f0f3f6;
}

.ceo-risk-item:last-child {
  border-bottom: 0;
}

.ceo-risk-item > div {
  flex: 1;
  min-width: 0;
}

.ceo-risk-item b,
.ceo-risk-item small {
  display: block;
}

.ceo-risk-item b {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-text-color-primary);
  white-space: nowrap;
}

.ceo-risk-item small {
  margin-top: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.ceo-risk-item > span {
  display: inline-flex;
  gap: 3px;
  align-items: center;
  font-size: 11px;
  color: var(--el-color-primary);
  white-space: nowrap;
}

.risk-warning-icon {
  flex: 0 0 auto;
  margin-left: -7px;
  color: #ffd6d6;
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
  font-family: inherit;
  font-weight: 700;
  color: inherit;
  cursor: pointer;
  background: transparent;
  border: 0;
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
  grid-template-columns: 1.2fr 1fr;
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

@media (width <= 1280px) {
  .executive-kpi-grid,
  .metric-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .data-support-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .health-formula-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .executive-grid--primary,
  .executive-grid--secondary,
  .content-grid {
    grid-template-columns: 1fr;
  }
}

@media (width <= 768px) {
  .finance-dashboard {
    padding: 12px;
  }

  .executive-hero {
    grid-template-columns: 1fr;
    padding: 22px;
  }

  .hero-copy h1 {
    font-size: 23px;
  }

  .executive-kpi-grid,
  .metric-grid {
    grid-template-columns: 1fr 1fr;
  }

  .section-heading {
    display: block;
  }

  .data-support-heading {
    display: block;
  }

  .data-support-legend {
    margin-top: 10px;
  }

  .section-heading > small {
    display: block;
    margin-top: 7px;
  }

  .enrollment-chart {
    gap: 16px;
    padding-right: 8px;
    padding-left: 8px;
  }

  .major-table-head,
  .major-row {
    grid-template-columns: 1.2fr 0.7fr 1.1fr;
  }

  .major-table-head span:nth-child(3),
  .major-row > .major-share {
    display: none;
  }

  .ceo-risk-item > span {
    display: none;
  }
}

@media (width <= 520px) {
  .executive-kpi-grid,
  .metric-grid {
    grid-template-columns: 1fr;
  }

  .data-support-grid {
    grid-template-columns: 1fr;
  }

  .health-formula-grid {
    grid-template-columns: 1fr;
  }

  .card-header {
    align-items: flex-start;
  }

  .card-badge {
    display: none;
  }

  .major-table-head,
  .major-row {
    grid-template-columns: 1.1fr 0.7fr 1fr;
  }

  .major-table-head span:last-child,
  .major-row > .major-employment {
    display: none;
  }
}
</style>
