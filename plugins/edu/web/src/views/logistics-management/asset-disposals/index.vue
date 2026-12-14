<script setup lang="ts">
import { onMounted, ref } from "vue";
import { hasPerms } from "@/utils/auth";
import {
  getEquipmentDisposalOptions,
  type AssetDisposalOptions
} from "@plugins/edu/web/src/api/eduAssetDisposal";
import DisposalPanel from "@plugins/edu/web/src/views/logistics-management/repair-orders/disposal-panel.vue";

defineOptions({ name: "AssetDisposalManagement" });
const options = ref<AssetDisposalOptions>({
  categories: [],
  disposal_statuses: [],
  disposal_methods: []
});
const canHandle = ["create", "update", "complete", "void"].some(action =>
  hasPerms(`asset_disposal:${action}`)
);
onMounted(async () => {
  options.value = (await getEquipmentDisposalOptions()).data;
});
</script>

<template>
  <ReListPresentation>
  <DisposalPanel
    :options="options"
    :can-handle="canHandle"
    :can-export="false"
  />
  </ReListPresentation>
</template>
