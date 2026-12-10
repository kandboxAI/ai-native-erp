<script setup lang="ts">
import DormitoryPage from "@plugins/edu/web/src/views/students/dormitory/DormitoryPage.vue";
defineOptions({ name: "StuDormitoryAbsences" });
</script>
<template>
  <ReListPresentation><DormitoryPage view="absences" />
  </ReListPresentation>
</template>
