<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import DormitoryPage from "@plugins/edu/web/src/views/students/dormitory/DormitoryPage.vue";
import type { DormView } from "@plugins/edu/web/src/api/eduStudentDormitory";
defineOptions({ name: "StuDormitoryAllocation" });
const route = useRoute();
const view = computed(
  () => String(route.meta.dormitoryView || "overview") as DormView
);
</script>
<template>
  <ReListPresentation><DormitoryPage :view="view" />
  </ReListPresentation>
</template>
