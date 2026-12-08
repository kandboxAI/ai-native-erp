<script setup lang="ts">
import ScheduleLifecyclePanel from "@plugins/edu/web/src/views/education/timetable/ScheduleLifecyclePanel.vue";
import { hasPerms } from "@/utils/auth";
import InspectionRegisterExport from "./InspectionRegisterExport.vue";

defineOptions({ name: "EduTimetableQuery" });
</script>
<template>
  <ReListPresentation>
  <div class="query-page list-presentation-container">
    <ReListHeading title="课表查询" class="no-print">
      <template #actions><InspectionRegisterExport v-if="hasPerms(['education:schedule:view', 'education:teaching-check:stats'])" /></template>
    </ReListHeading>
    <ScheduleLifecyclePanel />
  </div>

  </ReListPresentation>
</template>
<style scoped>
.query-page {
  min-height: calc(100vh - 110px);
  padding: 24px;
  background: var(--el-fill-color-light);
}
.query-heading {
  margin-bottom: 20px;
}
.query-heading h1 {
  margin: 0 0 10px;
  font-size: 26px;
  color: var(--el-text-color-primary);
}
.query-heading p {
  margin: 0;
  color: var(--el-text-color-secondary);
}
@media print {
  .query-page {
    padding: 0;
  }
  .query-heading {
    display: none;
  }
}
</style>
