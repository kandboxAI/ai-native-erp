<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from "vue";
import { useDark, useECharts } from "@pureadmin/utils";

type RadarItem = {
  label: string;
  value: number;
  target: number;
};

const props = withDefaults(
  defineProps<{
    data?: RadarItem[];
    height?: number;
  }>(),
  {
    data: () => [],
    height: 252
  }
);

const { isDark } = useDark();
const theme = computed(() => (isDark.value ? "dark" : "light"));
const chartRef = ref();
const chartClass = `education-radar-${useId().replaceAll(":", "")}`;
const { setOptions } = useECharts(chartRef, { theme, renderer: "svg" });

watch(
  [() => props.data, isDark],
  async () => {
    await nextTick();
    const labelColor = isDark.value ? "#c7d2e0" : "#60758f";
    const splitColor = isDark.value ? "#35445a" : "#e5edf6";

    setOptions({
      container: `.${chartClass}`,
      animationDuration: 500,
      tooltip: { trigger: "item" },
      legend: {
        bottom: 0,
        itemWidth: 10,
        itemHeight: 10,
        data: ["当前状态", "管理目标"],
        textStyle: { color: labelColor, fontSize: 11 }
      },
      radar: {
        center: ["50%", "44%"],
        radius: "63%",
        splitNumber: 4,
        shape: "polygon",
        indicator: props.data.map(item => ({ name: item.label, max: 100 })),
        axisName: { color: labelColor, fontSize: 11 },
        axisLine: { lineStyle: { color: splitColor } },
        splitLine: { lineStyle: { color: splitColor } },
        splitArea: {
          areaStyle: {
            color: isDark.value
              ? ["rgb(255 255 255 / 1%)", "rgb(255 255 255 / 3%)"]
              : ["#fbfdff", "#f5f9fd"]
          }
        }
      },
      series: [
        {
          type: "radar",
          symbolSize: 5,
          data: [
            {
              name: "管理目标",
              value: props.data.map(item => item.target),
              symbol: "none",
              lineStyle: {
                width: 1.5,
                type: "dashed",
                color: "#9aaabd"
              },
              areaStyle: { color: "transparent" }
            },
            {
              name: "当前状态",
              value: props.data.map(item => item.value),
              itemStyle: { color: "#3178d4" },
              lineStyle: { width: 2, color: "#3178d4" },
              areaStyle: { color: "rgb(49 120 212 / 20%)" }
            }
          ]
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
    :class="['education-radar-chart', chartClass]"
    :style="{ height: `${height}px` }"
  />
</template>

<style scoped>
.education-radar-chart {
  width: 100%;
}
</style>
