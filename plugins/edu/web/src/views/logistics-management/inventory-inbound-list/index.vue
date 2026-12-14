<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import InventoryForm from "@plugins/inv/web/src/views/inventory/inbound-list/form.vue";
import OrderListPage from "@plugins/inv/web/src/views/inventory/components/OrderListPage.vue";

const route = useRoute();
const isForm = computed(() => route.path.endsWith("/form"));
const listPath = "/logistics-management/warehouse/inbound";
</script>

<template>
  <ReListPresentation>
    <InventoryForm v-if="isForm" :return-path="listPath" />
    <OrderListPage
      v-else
      form="inbound"
      title="入库管理"
      :form-route="`${listPath}/form`"
    />
  </ReListPresentation>
</template>
