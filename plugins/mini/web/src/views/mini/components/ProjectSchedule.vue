<script setup lang="ts">
import { computed } from "vue";
import {
  projectPriorities,
  type ProjectPlan,
} from "@plugins/mini/web/src/api/mini";

const props = defineProps<{
  project: ProjectPlan & { status_code: string; project_no: string };
  manager?: string;
  total: number;
  done: number;
  expanded?: boolean;
}>();
const priority = computed(
  () =>
    projectPriorities.find((item) => item.value === props.project.priority_code)
      ?.label,
);
const schedule = computed(() => {
  const plan = props.project;
  const today = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
  }).format(new Date());
  const end = plan.planned_end_date;
  const start = plan.planned_start_date;
  const reference =
    plan.actual_end_date || (plan.status_code === "active" ? today : null);
  const late =
    end && reference && reference > end
      ? (Date.parse(reference) - Date.parse(end)) / 86400000
      : 0;
  let elapsed: number | null = null;
  if (start && end && reference) {
    const days = (Date.parse(end) - Date.parse(start)) / 86400000 + 1;
    const used = (Date.parse(reference) - Date.parse(start)) / 86400000 + 1;
    elapsed = Math.min(100, Math.max(0, Math.round((used * 100) / days)));
  }
  return { late, elapsed };
});
</script>

<template>
  <div class="schedule">
    <div class="line">
      <span>{{ project.project_no }}</span>
      <el-tag
        size="small"
        :type="
          ['high', 'urgent'].includes(project.priority_code)
            ? 'warning'
            : 'info'
        "
      >
        {{ priority }}优先级
      </el-tag>
    </div>
    <div class="line">
      <span>负责人 · {{ manager || "未指定" }}</span>
      <span>{{ project.phase_name || "未设置阶段" }}</span>
    </div>
    <div v-if="!expanded" class="line">
      <span>任务 {{ done }} / {{ total }}</span>
      <strong>{{
        total ? Math.round((done * 100) / total) + "%" : "暂无任务"
      }}</strong>
    </div>
    <el-progress
      v-if="!expanded"
      :show-text="false"
      :percentage="total ? Math.round((done * 100) / total) : 0"
    />
    <div class="line">
      <span
        >计划 {{ project.planned_start_date || "待定" }} 至
        {{ project.planned_end_date || "待定" }}</span
      >
      <strong v-if="schedule.late" class="late"
        >延期 {{ schedule.late }} 天</strong
      >
    </div>
    <div v-if="schedule.elapsed !== null" class="elapsed">
      <span>工期已用 {{ schedule.elapsed }}%</span>
      <el-progress
        :percentage="schedule.elapsed"
        :show-text="false"
        color="var(--el-color-info)"
      />
    </div>
    <div v-if="expanded">
      实际 {{ project.actual_start_date || "未登记" }} 至
      {{ project.actual_end_date || "未登记" }}
    </div>
  </div>
</template>

<style scoped>
.schedule {
  display: grid;
  gap: 10px;
  margin-top: 16px;
  color: var(--el-text-color-regular);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.line,
.elapsed {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px;
}
.elapsed .el-progress {
  flex: 1;
}
.late {
  color: var(--el-color-danger);
}
</style>
