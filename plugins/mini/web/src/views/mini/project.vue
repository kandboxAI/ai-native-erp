<script setup lang="ts">
import BusinessContext from "./components/BusinessContext.vue";
import PageContent from "./content/project.vue";
import ProjectDrafts from "./components/ProjectDrafts.vue";
import { useRoute } from "vue-router";
const route = useRoute();
</script>

<template>
  <BusinessContext>
    <ProjectDrafts v-if="route.query.drafts === '1' || route.query.draft_id"
      :key="route.fullPath" :draft-id="String(route.query.draft_id || '')" />
    <PageContent v-else />
  </BusinessContext>
</template>
