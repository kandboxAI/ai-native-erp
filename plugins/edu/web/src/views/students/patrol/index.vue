<script setup lang="ts">
import PatrolRecords from "@plugins/edu/web/src/views/logistics/patrol/records.vue";

defineOptions({ name: "StuStudentPatrol" });
</script>

<template>
  <PatrolRecords student />
</template>

<style scoped>
.student-patrol-tabs {
  padding: 0 16px;
}
</style>
