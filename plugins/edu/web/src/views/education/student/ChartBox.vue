<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue";
import type { ECharts } from "echarts/core";
import echarts from "@/plugins/echarts";

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: "260px" }
});

const el = ref<HTMLDivElement>();
let chart: ECharts | null = null;

function render() {
  if (!el.value) return;
  if (!chart) chart = echarts.init(el.value);
  chart.setOption(props.option, true);
}

function onResize() {
  chart?.resize();
}

onMounted(() => {
  render();
  window.addEventListener("resize", onResize);
});

watch(
  () => props.option,
  () => render(),
  { deep: true }
);

onUnmounted(() => {
  window.removeEventListener("resize", onResize);
  chart?.dispose();
  chart = null;
});
</script>

<template>
  <div ref="el" class="w-full" :style="{ height }" />
</template>
