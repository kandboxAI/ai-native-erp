<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from "vue";
import { useDark, useECharts } from "@pureadmin/utils";

const props = withDefaults(
  defineProps<{
    percentage?: number;
    label?: string;
    color?: string;
    height?: number;
  }>(),
  {
    percentage: 100,
    label: "完成率",
    color: "#3178d4",
    height: 142
  }
);

const { isDark } = useDark();
const theme = computed(() => (isDark.value ? "dark" : "light"));
const chartRef = ref();
const chartClass = `education-round-${useId().replaceAll(":", "")}`;
const { setOptions } = useECharts(chartRef, { theme, renderer: "svg" });

watch(
  [() => props, isDark],
  async () => {
    await nextTick();
    setOptions({
      container: `.${chartClass}`,
      title: {
        text: `${props.percentage}%`,
        subtext: props.label,
        left: "center",
        top: "34%",
        textStyle: {
          color: isDark.value ? "#e5edf7" : "#214363",
          fontSize: 22,
          fontWeight: 700
        },
        subtextStyle: {
          color: isDark.value ? "#9baabd" : "#8798ac",
          fontSize: 11,
          lineHeight: 22
        }
      },
      polar: {
        radius: ["78%", "96%"],
        center: ["50%", "50%"]
      },
      angleAxis: {
        max: 100,
        show: false,
        startAngle: 90
      },
      radiusAxis: {
        type: "category",
        show: false
      },
      series: [
        {
          type: "bar",
          roundCap: true,
          barWidth: 14,
          showBackground: true,
          backgroundStyle: {
            color: isDark.value ? "#334155" : "#e9eff5"
          },
          coordinateSystem: "polar",
          data: [props.percentage],
          itemStyle: { color: props.color }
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
    :class="['education-round-chart', chartClass]"
    :style="{ height: `${height}px` }"
  />
</template>

<style scoped>
.education-round-chart {
  width: 100%;
}
</style>
