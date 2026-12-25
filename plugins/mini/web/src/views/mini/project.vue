<script setup lang="ts">
import BusinessContext from "./components/BusinessContext.vue";
import PageContent from "./content/project.vue";
import ProjectDrafts from "./components/ProjectDrafts.vue";
import { useRoute } from "vue-router";
import MemberProjects from "./components/MemberProjects.vue";
import { useUserStoreHook } from "@/store/modules/user";
const user = useUserStoreHook();
const route = useRoute();
</script>

<template>
  <MemberProjects v-if="!user.permissions.includes('mini:access')" />
  <BusinessContext v-else>
    <ProjectDrafts v-if="route.query.drafts === '1' || route.query.draft_id"
      :key="route.fullPath" :draft-id="String(route.query.draft_id || '')" />
    <PageContent v-else />
  </BusinessContext>
</template>
