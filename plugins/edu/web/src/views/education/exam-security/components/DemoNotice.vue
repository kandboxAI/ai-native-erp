<script setup lang="ts">
defineProps({
  compact: { type: Boolean, default: false }
});
</script>

<template>
  <el-alert
    class="demo-notice"
    type="warning"
    :closable="false"
    show-icon
    title="防泄题流程演示环境"
  >
    <template #default>
      <span v-if="!compact">
        当前为纯前端
        mock：随机组卷、预览、下载与审计流程可完整演示，但真实权限隔离和密卷加密需由后端实现。
      </span>
      <span v-else>纯前端 mock 数据，仅用于流程演示。</span>
    </template>
  </el-alert>
</template>

<style scoped>
.demo-notice {
  margin-bottom: 16px;
  border: 1px solid rgb(245 158 11 / 22%);
}
</style>
