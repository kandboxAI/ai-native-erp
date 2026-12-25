<script setup lang="ts">
import { useUserStoreHook } from "@/store/modules/user";
import BusinessContext from "./components/BusinessContext.vue";
import PageContent from "./content/task.vue";
</script>
<template>
  <PageContent v-if="!useUserStoreHook().permissions.includes('mini:access')" />
  <BusinessContext v-else><PageContent /></BusinessContext>
</template>
