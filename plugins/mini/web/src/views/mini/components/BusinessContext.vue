<script setup lang="ts">
import { onMounted, provide, ref } from "vue";
import { ElMessage } from "element-plus";
import { createSampleApi, getMiniViewer } from "@plugins/mini/web/src/api/mini";
import {
  businessContextKey,
  createBusinessContext,
} from "@plugins/mini/web/src/api/miniContext";
const context = createBusinessContext();
const ready = ref(false);
provide(businessContextKey, context);
onMounted(async () => {
  let loaded = false;
  try {
    const viewer = await getMiniViewer();
    if (viewer.code !== 0) throw new Error(viewer.message);
    context.viewer.value = viewer.data;
    loaded = true;
    if (viewer.data.mode === "self") {
      if (viewer.data.org_id) {
        context.organizations.value = [
          { id: viewer.data.org_id, org_name: viewer.data.org_name || "" },
        ];
        context.operationOrg.value = viewer.data.org_id;
      }
      return;
    }
    try {
      const response = await createSampleApi().listOrganizations();
      if (response.code !== 0) throw new Error(response.message);
      context.organizations.value = response.data;
      if (response.data.length === 1)
        context.operationOrg.value = response.data[0].id;
    } catch (error) {
      ElMessage.error(
        error instanceof Error ? error.message : "组织选项加载失败，请检查权限后刷新页面",
      );
    }
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "页面身份加载失败，请刷新重试",
    );
  } finally {
    ready.value = loaded;
  }
});
</script>
<template>
  <section
    v-if="ready"
    class="sample-business-page list-page list-presentation-container"
  >
    <slot />
  </section>
</template>
<style>
.sample-business-page {
  margin: 16px;
  min-width: 0;
}
.sample-business-page .sample-page {
  min-width: 0;
}
.sample-business-page .sample-page > .el-tabs {
  padding: 0 20px 20px;
  background: var(--el-bg-color);
}
.sample-business-page .sample-page > p {
  padding: 0 4px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.8;
}
.sample-business-page .parameter-card {
  margin-bottom: 20px;
  border: none;
  border-radius: 0;
}
.sample-business-page .cash-summary {
  margin-bottom: 20px;
  row-gap: 12px;
}
.sample-business-page .cash-summary .el-card {
  background: var(--el-fill-color-lighter);
  border: none;
}
.sample-business-page .business-entry-form {
  padding: 0 20px;
  margin: 0 0 20px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
}
.sample-business-page .business-entry-form .el-form {
  padding-top: 12px;
}
.sample-business-page .business-entry-form .el-form-item {
  margin-bottom: 18px;
}
.sample-business-page .el-dialog .el-select,
.sample-business-page .el-dialog .el-date-editor,
.sample-business-page .el-dialog .el-input-number {
  width: 100%;
}
.sample-business-page .el-dialog {
  max-width: calc(100vw - 32px);
}
.sample-business-page label.cursor-pointer {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 32px;
  padding: 8px 15px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  color: var(--el-text-color-regular);
  background: var(--el-bg-color);
  line-height: 1;
}
.sample-business-page label.cursor-pointer:hover {
  color: var(--el-color-primary);
  border-color: var(--el-color-primary-light-7);
  background: var(--el-color-primary-light-9);
}
@media (max-width: 640px) {
  .sample-business-page {
    margin: 10px;
  }
  .sample-business-page .business-context {
    padding: 16px;
  }
}
</style>
