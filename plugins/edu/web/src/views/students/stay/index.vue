<script setup lang="ts">
import DormitoryPage from "@plugins/edu/web/src/views/students/dormitory/DormitoryPage.vue";
defineOptions({ name: "StuStayRegister" });
</script>
<template>
  <ReListPresentation><DormitoryPage view="stays" />
  </ReListPresentation>
</template>
