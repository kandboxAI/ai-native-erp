<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { useDark, useECharts } from "@pureadmin/utils";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { hasPerms } from "@/utils/auth";
import { downloadFeeExport, getFeeProgress } from "@plugins/edu/web/src/api/education";
import { getFeeOptions } from "@plugins/edu/web/src/api/educationFee";

/** 需求 85：收费进度统计（真实接口 `GET /api/education/fee/progress`）。 */

defineOptions({ name: "FinanceFeeProgress" });

type ProgressRow = {
  class_id: string;
  class_name: string;
  cohort: string | null;
  grade_level: string | null;
  student_count: number;
  bill_count: number;
  total_amount: number | string;
  adjusted_amount: number | string;
  paid_amount: number | string;
  balance_amount: number | string;
  collect_rate: number;
};

// 后端只按班级返回；「学校 / 届 / 年级」由前端在班级行上聚合得到
const DIMENSIONS = [
  { label: "按班级", value: "class" },
  { label: "按届", value: "cohort" },
  { label: "按年级", value: "grade" },
  { label: "按学校", value: "school" }
] as const;

type Dimension = (typeof DIMENSIONS)[number]["value"];

const loading = ref(false);
const exporting = ref(false);
const errorText = ref("");
const rows = ref<ProgressRow[]>([]);
const summary = ref<Record<string, any>>({});
const terms = ref<Array<{ label: string; value: string }>>([]);
const termId = ref("");
const dimension = ref<Dimension>("class");
const keyword = ref("");

/** 导出需在「查看应收统计报表」之上再叠加「导出应收统计报表」；
 *  与 `web/src/views/education/reports/index.vue` 的守卫同一口径。 */
const canExport = computed(() => !errorText.value && hasPerms("ar_report:export"));

const { isDark } = useDark();
const theme = computed(() => (isDark.value ? "dark" : "light"));
const chartRef = ref();
const { setOptions } = useECharts(chartRef, { theme, renderer: "svg" });

const num = (value: unknown) => Number(value ?? 0);
const money = (value: unknown) =>
  num(value).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
const rateText = (value: unknown) => `${(num(value) * 100).toFixed(1)}%`;

const filtered = computed(() => {
  const word = keyword.value.trim();
  if (!word) return rows.value;
  return rows.value.filter(row => (row.class_name || "").includes(word));
});

/** 维度聚合：班级行 → 学校 / 届 / 年级 */
const grouped = computed(() => {
  const source = filtered.value;
  if (dimension.value === "class") {
    return source.map(row => ({
      key: row.class_id,
      label: row.class_name || "-",
      student_count: row.student_count,
      bill_count: row.bill_count,
      total_amount: num(row.total_amount),
      paid_amount: num(row.paid_amount),
      balance_amount: num(row.balance_amount),
      collect_rate: num(row.total_amount)
        ? num(row.paid_amount) / num(row.total_amount)
        : 0
    }));
  }
  if (dimension.value === "school") {
    return [
      {
        key: "school",
        label: "全校合计",
        student_count: source.reduce((sum, r) => sum + r.student_count, 0),
        bill_count: source.reduce((sum, r) => sum + r.bill_count, 0),
        total_amount: source.reduce((sum, r) => sum + num(r.total_amount), 0),
        paid_amount: source.reduce((sum, r) => sum + num(r.paid_amount), 0),
        balance_amount: source.reduce(
          (sum, r) => sum + num(r.balance_amount),
          0
        ),
        collect_rate: 0
      }
    ].map(item => ({
      ...item,
      collect_rate: item.total_amount
        ? item.paid_amount / item.total_amount
        : 0
    }));
  }
  const field = dimension.value === "cohort" ? "cohort" : "grade_level";
  const buckets = new Map<string, ProgressRow[]>();
  for (const row of source) {
    const key = String(row[field] ?? "").trim() || "未登记";
    const list = buckets.get(key) || [];
    list.push(row);
    buckets.set(key, list);
  }
  return [...buckets.entries()]
    .map(([key, list]) => {
      const total = list.reduce((sum, r) => sum + num(r.total_amount), 0);
      const paid = list.reduce((sum, r) => sum + num(r.paid_amount), 0);
      return {
        key,
        label: dimension.value === "cohort" ? `${key} 届` : `${key} 年级`,
        student_count: list.reduce((sum, r) => sum + r.student_count, 0),
        bill_count: list.reduce((sum, r) => sum + r.bill_count, 0),
        total_amount: total,
        paid_amount: paid,
        balance_amount: list.reduce((sum, r) => sum + num(r.balance_amount), 0),
        collect_rate: total ? paid / total : 0
      };
    })
    .sort((a, b) => b.collect_rate - a.collect_rate);
});

const cards = computed(() => [
  {
    label: "应收总额",
    value: money(summary.value.total_amount),
    hint: `${summary.value.class_count ?? grouped.value.length} 个班级 · ${
      summary.value.student_count ?? 0
    } 名学生`
  },
  {
    label: "已收金额",
    value: money(summary.value.paid_amount),
    hint: `完成率 ${rateText(summary.value.collect_rate)}`
  },
  {
    label: "欠费金额",
    value: money(summary.value.balance_amount),
    hint: "未收部分（含部分缴纳）"
  },
  {
    label: "缴费完成率",
    value: rateText(summary.value.collect_rate),
    hint: "已收 ÷ 应收"
  }
]);

function renderChart() {
  const list = [...grouped.value]
    .sort((a, b) => b.collect_rate - a.collect_rate)
    .slice(0, 20);
  setOptions({
    tooltip: {
      trigger: "axis",
      formatter: (params: any) => {
        const item = list[params[0].dataIndex];
        if (!item) return "";
        return [
          `${item.label}`,
          `应收：${money(item.total_amount)}`,
          `已收：${money(item.paid_amount)}`,
          `完成率：${rateText(item.collect_rate)}`
        ].join("<br/>");
      }
    },
    grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
    xAxis: { type: "value", max: 100, name: "%" },
    yAxis: {
      type: "category",
      data: list.map(item => item.label),
      inverse: true
    },
    series: [
      {
        type: "bar",
        barWidth: 14,
        itemStyle: { color: "#2f7dd1", borderRadius: [0, 4, 4, 0] },
        data: list.map(item => Number((item.collect_rate * 100).toFixed(1)))
      }
    ]
  });
}

async function loadOptions() {
  try {
    const { data } = await getFeeOptions();
    terms.value = (data?.terms || []).map(item => ({
      label: item.is_current ? `${item.label}（当前）` : item.label,
      value: item.value
    }));
  } catch (error) {
    message(getHttpErrorMessage(error, "读取收费选项失败"), { type: "error" });
  }
}

async function loadData() {
  loading.value = true;
  errorText.value = "";
  try {
    const { data } = await getFeeProgress(termId.value ? { term_id: termId.value } : {});
    rows.value = (data?.items || []) as ProgressRow[];
    summary.value = data?.summary || {};
    await nextTick();
    renderChart();
  } catch (error) {
    rows.value = [];
    summary.value = {};
    errorText.value = getHttpErrorMessage(error, "收费进度加载失败");
  } finally {
    loading.value = false;
  }
}

/** 需求 85 / B-6：导出「本页看到的」收费进度汇总。
 *
 * 注意：原先这里导出的是 `report/export?type=student-fee`（学生收费**明细**报表），
 * 与本页的**班级进度汇总**不是一回事，财务点导出拿到的是另一张表。
 * 现改为走 `GET /api/education/fee/export/progress`：筛选条件（学期）与列表一致，
 * 且明细行后附一行「合计」，可直接对账。需 `ar_report:export`。
 */
async function onExport() {
  if (!canExport.value) {
    message("导出收费报表需要「导出应收统计报表」权限", { type: "warning" });
    return;
  }
  exporting.value = true;
  try {
    const result = await downloadFeeExport("progress", {
      term_id: termId.value || undefined
    });
    message(
      result.truncated
        ? `共 ${result.total} 行，已导出前 ${result.rows} 行（单次上限）`
        : `已导出收费进度，共 ${result.rows} 行`,
      { type: result.truncated ? "warning" : "success" }
    );
  } catch (error) {
    message(getHttpErrorMessage(error, "导出失败"), { type: "error" });
  } finally {
    exporting.value = false;
  }
}

onMounted(async () => {
  await loadOptions();
  await loadData();
});
function searchList() {
  return loadData();
}

function resetList() {
  termId.value = "";
  dimension.value = "class";
  keyword.value = "";
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <main class="fee-progress list-page list-presentation-container" v-loading="loading">
    <el-alert
      v-if="errorText"
      type="error"
      :closable="false"
      show-icon
      :title="errorText"
      description="收费进度需要「查看学费单与欠费」与「查看应收统计报表」两项权限。"
      class="mb-4"
    />

    <template v-if="!errorText">
      <ReListHeading data-list-key="index-0" />
      <el-card shadow="never" class="mb-4">
        <el-form class="list-filters" :inline="true" @submit.prevent>
          <el-form-item label="学期">
            <el-select
              v-model="termId"
              placeholder="请选择学期"
              clearable
              style="width: 200px"
              @change="loadData"
            >
              <el-option
                v-for="item in terms"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="统计维度">
            <el-radio-group v-model="dimension" @change="renderChart">
              <el-radio-button
                v-for="item in DIMENSIONS"
                :key="item.value"
                :value="item.value"
              >
                {{ item.label }}
              </el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="班级">
            <el-input
              v-model="keyword"
              placeholder="请输入班级名称"
              clearable
              style="width: 200px"
              @change="renderChart"
            />
          </el-form-item>
          <el-form-item> </el-form-item>
        <el-form-item><div class="list-query-actions">
          <el-button data-list-query="search" type="primary" @click="searchList"
            >查询</el-button
          >
          <el-button data-list-query="reset" @click="resetList">重置</el-button>
        </div></el-form-item>
</el-form>
      </el-card>

      <el-row :gutter="12" class="mb-4">
        <el-col v-for="card in cards" :key="card.label" :span="6">
          <el-card shadow="never" class="stat-card">
            <p class="stat-label">{{ card.label }}</p>
            <p class="stat-value">{{ card.value }}</p>
            <p class="stat-hint">{{ card.hint }}</p>
          </el-card>
        </el-col>
      </el-row>

      <el-card shadow="never" class="mb-4">
        <template #header>
          <span>完成率对比（前 20）</span>
        </template>
        <div ref="chartRef" style="height: 320px" />
      </el-card>

      <section class="list-section">
        <el-empty
          v-if="!loading && grouped.length === 0"
          description="暂无收费进度数据（请先在「收费计划」执行学期出账）"
        />
        <ReListTable
          :list-heading="false"
          list-key="index-0"
          list-local
          :list-refresh="loadData"
          v-else
          :data="grouped"
          border
          stripe
          size="small"
        >
          <el-table-column
            :label="dimension === 'class' ? '班级' : '分组'"
            prop="label"
            min-width="160"
          />
          <el-table-column label="学生数" prop="student_count" width="90" />
          <el-table-column label="账单数" prop="bill_count" width="90" />
          <el-table-column
            prop="total_amount"
            label="应收"
            width="140"
            align="right"
          >
            <template #default="{ row }">{{
              money(row.total_amount)
            }}</template>
          </el-table-column>
          <el-table-column
            prop="paid_amount"
            label="已收"
            width="140"
            align="right"
          >
            <template #default="{ row }">{{ money(row.paid_amount) }}</template>
          </el-table-column>
          <el-table-column
            prop="balance_amount"
            label="欠费"
            width="140"
            align="right"
          >
            <template #default="{ row }">
              <span class="text-[var(--el-color-danger)]">
                {{ money(row.balance_amount) }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="完成率" min-width="220">
            <template #default="{ row }">
              <el-progress
                :percentage="Number((row.collect_rate * 100).toFixed(1))"
                :status="
                  row.collect_rate >= 0.9
                    ? 'success'
                    : row.collect_rate < 0.6
                      ? 'exception'
                      : undefined
                "
              />
            </template>
          </el-table-column>

          <template #list-actions>
            <el-button
              data-list-action="export"
              type="primary"
              :loading="exporting"
              :disabled="!canExport || !rows.length"
              @click="onExport"
            >
              导出进度表
            </el-button></template
          >
        </ReListTable>
      </section>
    </template>
  </main>

  </ReListPresentation>
</template>

<style scoped>
.fee-progress {
  padding: 16px;
}
.stat-card {
  text-align: center;
}
.stat-label {
  margin: 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.stat-value {
  margin: 6px 0;
  font-size: 22px;
  font-weight: 600;
}
.stat-hint {
  margin: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
