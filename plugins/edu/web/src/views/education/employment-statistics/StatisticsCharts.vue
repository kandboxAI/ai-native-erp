<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useDark, useECharts } from "@pureadmin/utils";
import type { EmploymentStudent } from "@plugins/edu/web/src/views/education/employment-statistics/types";
import { isEmployedDestination } from "./types";

const props = defineProps<{ records: EmploymentStudent[] }>();

const destinationLabels = {
  further_study: "已升学",
  unemployed: "待就业",
  not_seeking: "暂不就业"
} as const;

const { isDark } = useDark();
const theme = computed(() => (isDark.value ? "dark" : "light"));
const destinationRef = ref();
const majorRef = ref();
const salaryRef = ref();
const industryRef = ref();
const regionRef = ref();
const organizationRef = ref();

const destinationChart = useECharts(destinationRef, { theme, renderer: "svg" });
const majorChart = useECharts(majorRef, { theme, renderer: "svg" });
const salaryChart = useECharts(salaryRef, { theme, renderer: "svg" });
const industryChart = useECharts(industryRef, { theme, renderer: "svg" });
const regionChart = useECharts(regionRef, { theme, renderer: "svg" });
const organizationChart = useECharts(organizationRef, {
  theme,
  renderer: "svg"
});

function groupCount(field: keyof EmploymentStudent, records = props.records) {
  const map = new Map<string, number>();
  records.forEach(item => {
    const value = String(item[field] || "未填报");
    map.set(value, (map.get(value) || 0) + 1);
  });
  return Array.from(map, ([name, value]) => ({ name, value })).sort(
    (a, b) => b.value - a.value
  );
}

function renderCharts() {
  const employmentRecords = props.records.filter(item =>
    isEmployedDestination(item.destinationType)
  );
  const unregistered = props.records.filter(item => !item.registered).length;
  const destinationData: { name: string; value: number }[] = Object.entries(
    destinationLabels
  ).map(([key, name]) => ({
    name,
    value: props.records.filter(item => item.destinationType === key).length
  }));
  destinationData.unshift({ name: "已就业", value: employmentRecords.length });
  // 名单里未登记去向的学生也算一类，否则饼图比例与"毕业生人数"不一致
  if (unregistered > 0)
    destinationData.push({ name: "未登记", value: unregistered });
  destinationChart.setOptions({
    tooltip: { trigger: "item", formatter: "{b}<br/>{c} 人（{d}%）" },
    legend: { bottom: 0, itemWidth: 10, itemHeight: 10 },
    color: [
      "#2f7dd1",
      "#25a36f",
      "#6a67ce",
      "#e5962d",
      "#d65b64",
      "#8b95a5",
      "#b0b8c4"
    ],
    series: [
      {
        type: "pie",
        radius: ["46%", "70%"],
        center: ["50%", "43%"],
        avoidLabelOverlap: true,
        label: { formatter: "{b}\n{d}%" },
        itemStyle: {
          borderColor: isDark.value ? "#141414" : "#fff",
          borderWidth: 2
        },
        data: destinationData
      }
    ]
  });

  const majors = Array.from(new Set(props.records.map(item => item.major)));
  const majorRates = majors.map(major => {
    const rows = props.records.filter(item => item.major === major);
    const employed = rows.filter(item =>
      isEmployedDestination(item.destinationType)
    ).length;
    const further = rows.filter(
      item => item.destinationType === "further_study"
    ).length;
    return {
      major,
      employment: rows.length
        ? Number(((employed / rows.length) * 100).toFixed(1))
        : 0,
      further: rows.length
        ? Number(((further / rows.length) * 100).toFixed(1))
        : 0
    };
  });
  majorChart.setOptions({
    tooltip: { trigger: "axis", valueFormatter: value => `${value}%` },
    legend: { top: 0, data: ["就业率", "升学率"] },
    grid: { left: 92, right: 20, top: 42, bottom: 24 },
    xAxis: {
      type: "value",
      max: 100,
      axisLabel: { formatter: "{value}%" },
      splitLine: { lineStyle: { type: "dashed" } }
    },
    yAxis: {
      type: "category",
      data: majorRates.map(item => item.major),
      axisTick: { show: false }
    },
    series: [
      {
        name: "就业率",
        type: "bar",
        barWidth: 12,
        data: majorRates.map(item => item.employment),
        itemStyle: { color: "#2f7dd1", borderRadius: [0, 4, 4, 0] }
      },
      {
        name: "升学率",
        type: "bar",
        barWidth: 12,
        data: majorRates.map(item => item.further),
        itemStyle: { color: "#25a36f", borderRadius: [0, 4, 4, 0] }
      }
    ]
  });

  const ranges = [
    { label: "3千以下", min: 0, max: 2999 },
    { label: "3千-5千", min: 3000, max: 4999 },
    { label: "5千-7千", min: 5000, max: 6999 },
    { label: "7千-9千", min: 7000, max: 8999 },
    { label: "9千以上", min: 9000, max: Infinity }
  ];
  const salaries = props.records
    .map(item => item.monthlySalary)
    .filter((item): item is number => Number(item) > 0);
  salaryChart.setOptions({
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: 44, right: 16, top: 22, bottom: 32 },
    xAxis: {
      type: "category",
      data: ranges.map(item => item.label),
      axisTick: { show: false }
    },
    yAxis: {
      type: "value",
      minInterval: 1,
      splitLine: { lineStyle: { type: "dashed" } }
    },
    series: [
      {
        type: "bar",
        barMaxWidth: 34,
        data: ranges.map(
          item =>
            salaries.filter(value => value >= item.min && value <= item.max)
              .length
        ),
        itemStyle: { color: "#e5962d", borderRadius: [4, 4, 0, 0] },
        label: { show: true, position: "top" }
      }
    ]
  });

  const simplePie = (
    data: { name: string; value: number }[],
    colors: string[]
  ): any => ({
    tooltip: { trigger: "item", formatter: "{b}<br/>{c} 人（{d}%）" },
    legend: { type: "scroll", bottom: 0, itemWidth: 10, itemHeight: 10 },
    color: colors,
    series: [
      {
        type: "pie",
        radius: "66%",
        center: ["50%", "43%"],
        label: { formatter: "{b}\n{c}人" },
        itemStyle: {
          borderColor: isDark.value ? "#141414" : "#fff",
          borderWidth: 2
        },
        data
      }
    ]
  });
  industryChart.setOptions(
    simplePie(groupCount("industry", employmentRecords), [
      "#3178c6",
      "#20a474",
      "#8a67c7",
      "#db8245",
      "#d35c75"
    ])
  );

  const regions = groupCount("region", employmentRecords).slice(0, 8);
  regionChart.setOptions({
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: 70, right: 20, top: 18, bottom: 24 },
    xAxis: {
      type: "value",
      minInterval: 1,
      splitLine: { lineStyle: { type: "dashed" } }
    },
    yAxis: {
      type: "category",
      data: regions.map(item => item.name).reverse(),
      axisTick: { show: false }
    },
    series: [
      {
        type: "bar",
        barMaxWidth: 20,
        data: regions.map(item => item.value).reverse(),
        itemStyle: { color: "#3c9ca7", borderRadius: [0, 4, 4, 0] },
        label: { show: true, position: "right" }
      }
    ]
  });
  organizationChart.setOptions(
    simplePie(groupCount("organizationType", employmentRecords), [
      "#596fc5",
      "#25a36f",
      "#d98c3f",
      "#b85d8b",
      "#6d8795"
    ])
  );
}

watch(
  () => props.records,
  () => nextTick(renderCharts),
  { deep: true, immediate: true }
);
</script>

<template>
  <div class="chart-grid">
    <article class="chart-panel">
      <header><b>毕业去向构成</b><span>按去向类型</span></header>
      <div ref="destinationRef" class="chart" />
    </article>
    <article class="chart-panel chart-panel-wide">
      <header><b>各专业就业与升学</b><span>就业率不含升学</span></header>
      <div ref="majorRef" class="chart" />
    </article>
    <article class="chart-panel">
      <header><b>月薪区间</b><span>仅统计已填薪资</span></header>
      <div ref="salaryRef" class="chart" />
    </article>
    <article class="chart-panel">
      <header><b>就业行业</b><span>去向画像</span></header>
      <div ref="industryRef" class="chart" />
    </article>
    <article class="chart-panel">
      <header><b>就业地区</b><span>按城市统计</span></header>
      <div ref="regionRef" class="chart" />
    </article>
    <article class="chart-panel">
      <header><b>单位性质</b><span>就业结构</span></header>
      <div ref="organizationRef" class="chart" />
    </article>
  </div>
</template>

<style scoped lang="scss">
.chart-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.chart-panel {
  min-width: 0;
  padding: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 6px;
}

.chart-panel-wide {
  grid-column: span 2;
}

header {
  display: flex;
  gap: 12px;
  align-items: baseline;
  justify-content: space-between;

  b {
    font-size: 15px;
    color: var(--el-text-color-primary);
  }

  span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}

.chart {
  width: 100%;
  height: 280px;
}

@media (width <= 1280px) {
  .chart-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
