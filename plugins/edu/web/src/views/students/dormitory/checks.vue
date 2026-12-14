<script setup lang="ts">
import DormitoryPage from "@plugins/edu/web/src/views/students/dormitory/DormitoryPage.vue";
defineOptions({ name: "StuDormitoryChecks" });
</script>
<template>
  <ReListPresentation><DormitoryPage view="checks" />
  </ReListPresentation>
</template>
