<script setup lang="ts">
import WarningRules from "../../risk-warning/rules.vue";

defineOptions({ name: "EduWarningRules" });
</script>

<template>
  <!-- 兼容旧菜单组件映射，规则维护统一使用当前接口与权限。 -->
  <WarningRules />
</template>
