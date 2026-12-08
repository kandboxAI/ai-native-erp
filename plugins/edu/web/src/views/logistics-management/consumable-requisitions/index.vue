<script setup lang="ts">
import { onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import RequisitionManagement from "../warehouse-requisitions/index.vue";

defineOptions({ name: "AssetConsumableRequisitions" });

const route = useRoute();
const router = useRouter();
const destination = "/logistics-management/warehouse/requisitions";
const hasDestination = router
  .resolve(destination)
  .matched.some((record) => record.path === destination);

onMounted(() => {
  // 主入口已按角色授权注册时跳转；仅获旧入口授权时仍使用同一页面。
  if (hasDestination) {
    router.replace({ path: destination, query: route.query, hash: route.hash });
  }
});
</script>

<template>
  <ReListPresentation>
    <RequisitionManagement v-if="!hasDestination" />
  </ReListPresentation>
</template>
