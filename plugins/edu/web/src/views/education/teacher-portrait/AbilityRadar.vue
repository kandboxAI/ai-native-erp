<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useDark, useECharts } from "@pureadmin/utils";

type RadarItem = {
  label: string;
  value: number;
  target?: number;
};

const props = withDefaults(
  defineProps<{
    data: RadarItem[];
    forecast?: RadarItem[];
    target?: number;
  }>(),
  {
    target: 90
  }
);

const chartRef = ref();
const { isDark } = useDark();
const theme = computed(() => (isDark.value ? "dark" : "light"));
const { setOptions } = useECharts(chartRef, {
  theme,
  renderer: "svg"
});

watch(
  [() => props.data, () => props.forecast, () => props.target, isDark],
  async () => {
    await nextTick();
    const labelColor = isDark.value ? "#c7d2e0" : "#60758f";
    const splitColor = isDark.value ? "#35445a" : "#e5edf6";

    setOptions({
      container: ".ability-radar",
      animationDuration: 500,
      tooltip: {
        trigger: "item"
      },
      legend: {
        bottom: 0,
        itemWidth: 10,
        itemHeight: 10,
        textStyle: {
          color: labelColor,
          fontSize: 11
        },
        data: [
          "当前能力",
          ...(props.forecast?.length ? ["AI 预测结果"] : []),
          "岗位目标"
        ]
      },
      radar: {
        center: ["50%", "43%"],
        radius: "65%",
        startAngle: 90,
        splitNumber: 4,
        shape: "polygon",
        indicator: props.data.map(item => ({
          name: item.label,
          max: 100
        })),
        axisName: {
          color: labelColor,
          fontSize: 11
        },
        axisLine: {
          lineStyle: {
            color: splitColor
          }
        },
        splitLine: {
          lineStyle: {
            color: splitColor
          }
        },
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
              name: "岗位目标",
              value: props.data.map(item => item.target ?? props.target),
              symbol: "none",
              lineStyle: {
                width: 1.5,
                type: "dashed",
                color: "#9aaabd"
              },
              areaStyle: {
                color: "transparent"
              }
            },
            ...(props.forecast?.length
              ? [
                  {
                    name: "AI 预测结果",
                    value: props.forecast.map(item => item.value),
                    symbolSize: 4,
                    itemStyle: {
                      color: "#2d9d7a"
                    },
                    lineStyle: {
                      width: 2,
                      color: "#2d9d7a"
                    },
                    areaStyle: {
                      color: "rgb(45 157 122 / 12%)"
                    }
                  }
                ]
              : []),
            {
              name: "当前能力",
              value: props.data.map(item => item.value),
              itemStyle: {
                color: "#2468a8"
              },
              lineStyle: {
                width: 2,
                color: "#2468a8"
              },
              areaStyle: {
                color: "rgb(36 104 168 / 20%)"
              }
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
  <div ref="chartRef" class="ability-radar" />
</template>

<style scoped>
.ability-radar {
  width: 100%;
  height: 250px;
}
</style>
