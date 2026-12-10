<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useDark, useECharts } from "@pureadmin/utils";

interface TrendItem {
  date: string;
  normal: number;
  abnormal: number;
}

interface CountItem {
  name: string;
  value: number;
}

const props = defineProps<{
  trend: TrendItem[];
  warningData: CountItem[];
  attendanceData: CountItem[];
}>();

const { isDark } = useDark();
const theme = computed(() => (isDark.value ? "dark" : "light"));
const trendRef = ref();
const warningRef = ref();
const attendanceRef = ref();

const trendChart = useECharts(trendRef, { theme, renderer: "svg" });
const warningChart = useECharts(warningRef, { theme, renderer: "svg" });
const attendanceChart = useECharts(attendanceRef, { theme, renderer: "svg" });

function renderCharts() {
  trendChart.setOptions({
    color: ["#35a273", "#e95d5d"],
    tooltip: { trigger: "axis" },
    legend: { top: 0, data: ["正常/例外", "异常"] },
    grid: { left: 42, right: 18, top: 42, bottom: 28 },
    xAxis: {
      type: "category",
      boundaryGap: false,
      data: props.trend.map(item => item.date.slice(5)),
      axisTick: { show: false }
    },
    yAxis: {
      type: "value",
      minInterval: 1,
      splitLine: { lineStyle: { type: "dashed" } }
    },
    series: [
      {
        name: "正常/例外",
        type: "line",
        smooth: true,
        symbolSize: 6,
        areaStyle: { opacity: 0.08 },
        data: props.trend.map(item => item.normal)
      },
      {
        name: "异常",
        type: "line",
        smooth: true,
        symbolSize: 6,
        data: props.trend.map(item => item.abnormal)
      }
    ]
  });

  warningChart.setOptions({
    color: ["#e7a03c", "#df5968", "#7359c8", "#4f78c8"],
    tooltip: { trigger: "item", formatter: "{b}<br/>{c} 次（{d}%）" },
    legend: { bottom: 0, itemWidth: 10, itemHeight: 10 },
    series: [
      {
        type: "pie",
        radius: ["45%", "68%"],
        center: ["50%", "43%"],
        label: { formatter: "{b}\n{c}次" },
        itemStyle: {
          borderColor: isDark.value ? "#141414" : "#fff",
          borderWidth: 2
        },
        data: props.warningData
      }
    ]
  });

  attendanceChart.setOptions({
    tooltip: { trigger: "axis", valueFormatter: value => `${value} 人` },
    grid: { left: 126, right: 38, top: 18, bottom: 26 },
    xAxis: {
      type: "value",
      min: 0,
      minInterval: 1,
      axisLabel: { formatter: "{value} 人" },
      splitLine: { lineStyle: { type: "dashed" } }
    },
    yAxis: {
      type: "category",
      data: props.attendanceData.map(item => item.name).reverse(),
      axisTick: { show: false }
    },
    series: [
      {
        type: "bar",
        barMaxWidth: 20,
        label: { show: true, position: "right", formatter: "{c} 人" },
        itemStyle: { color: "#337ecc", borderRadius: [0, 5, 5, 0] },
        data: props.attendanceData.map(item => item.value).reverse()
      }
    ]
  });
}

watch(
  () => [props.trend, props.warningData, props.attendanceData, isDark.value],
  () => nextTick(renderCharts),
  { deep: true, immediate: true }
);
</script>

<template>
  <div class="chart-grid">
    <section class="chart-card chart-card--wide">
      <header>
        <strong>每日在岗趋势</strong>
        <span>正常与异常人数变化</span>
      </header>
      <div ref="trendRef" class="chart-canvas" />
    </section>
    <section class="chart-card">
      <header>
        <strong>异常类型分布</strong>
        <span>本月累计触发次数</span>
      </header>
      <div ref="warningRef" class="chart-canvas" />
    </section>
    <section class="chart-card">
      <header>
        <strong>教师在岗率分布</strong>
        <span>按教师人数统计，未登记单列</span>
      </header>
      <div ref="attendanceRef" class="chart-canvas" />
    </section>
  </div>
</template>

<style scoped lang="scss">
.chart-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 16px;
}

.chart-card {
  min-width: 0;
  padding: 18px 18px 10px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.chart-card--wide {
  grid-column: 1 / -1;
}

.chart-card header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.chart-card strong {
  font-size: 15px;
  color: var(--el-text-color-primary);
}

.chart-card span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.chart-canvas {
  height: 250px;
}

.chart-card--wide .chart-canvas {
  height: 280px;
}

@media (width <= 1100px) {
  .chart-grid {
    grid-template-columns: 1fr;
  }

  .chart-card--wide {
    grid-column: auto;
  }
}
</style>
