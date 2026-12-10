<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from "vue";
import { useDark, useECharts } from "@pureadmin/utils";

const props = withDefaults(
  defineProps<{
    categories?: string[];
    primaryData?: number[];
    secondaryData?: number[];
    primaryName?: string;
    secondaryName?: string;
    colors?: [string, string];
    unit?: string;
    height?: number;
  }>(),
  {
    categories: () => [],
    primaryData: () => [],
    secondaryData: () => [],
    primaryName: "指标一",
    secondaryName: "指标二",
    colors: () => ["#3178d4", "#36a985"],
    unit: "",
    height: 278
  }
);

const { isDark } = useDark();
const theme = computed(() => (isDark.value ? "dark" : "light"));
const chartRef = ref();
const chartClass = `education-bar-${useId().replaceAll(":", "")}`;
const { setOptions } = useECharts(chartRef, { theme, renderer: "svg" });

watch(
  [() => props, isDark],
  async () => {
    await nextTick();
    const textColor = isDark.value ? "#aebacc" : "#7e8fa4";
    const splitColor = isDark.value ? "#334155" : "#edf2f7";

    setOptions({
      container: `.${chartClass}`,
      color: props.colors,
      tooltip: {
        trigger: "axis",
        valueFormatter: (value: number) => `${value}${props.unit}`,
        axisPointer: { type: "shadow" }
      },
      grid: {
        top: 24,
        right: 12,
        bottom: 48,
        left: 44
      },
      legend: {
        bottom: 4,
        itemWidth: 10,
        itemHeight: 10,
        data: [props.primaryName, props.secondaryName],
        textStyle: { color: textColor, fontSize: 11 }
      },
      xAxis: {
        type: "category",
        data: props.categories,
        axisTick: { show: false },
        axisLine: { lineStyle: { color: splitColor } },
        axisLabel: { color: textColor, fontSize: 11 }
      },
      yAxis: {
        type: "value",
        axisLabel: { color: textColor, fontSize: 10 },
        splitLine: { lineStyle: { color: splitColor } }
      },
      series: [
        {
          name: props.primaryName,
          type: "bar",
          barMaxWidth: 18,
          itemStyle: { borderRadius: [5, 5, 0, 0] },
          data: props.primaryData
        },
        {
          name: props.secondaryName,
          type: "bar",
          barMaxWidth: 18,
          itemStyle: { borderRadius: [5, 5, 0, 0] },
          data: props.secondaryData
        }
      ]
    });
  },
  { deep: true, immediate: true }
);
</script>

<template>
  <div
    ref="chartRef"
    :class="['education-bar-chart', chartClass]"
    :style="{ height: `${height}px` }"
  />
</template>

<style scoped>
.education-bar-chart {
  width: 100%;
}
</style>
