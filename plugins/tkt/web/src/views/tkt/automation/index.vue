<script setup lang="ts">
const notes = ["每个工单待办在创建时生成检查配置。", "AI 只能读取受控工单状态和事件证据。", "证据不足时保持待办 pending，不会自动关闭工单。"];
</script>
<template><div class="page-content"><el-card shadow="never"><h2 class="m-0 text-xl font-semibold">自动检查</h2><p class="mt-2 text-sm text-[var(--el-text-color-secondary)]">Core 待办自动检查能力已接入 tkt。检查记录保存在 Core 的 sys_todo_automation_* 表中。</p><el-alert class="mt-5" title="自动完成仍经过工单待办处理器和来源锁，不直接写状态。" type="info" show-icon /><el-timeline class="mt-6"><el-timeline-item v-for="note in notes" :key="note">{{ note }}</el-timeline-item></el-timeline></el-card></div></template>
