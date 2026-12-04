<script setup lang="ts">
import { formatTime } from "@/utils/datetime";

defineProps<{ hideCreated?: boolean; hideUpdated?: boolean }>();
</script>

<template>
  <el-table-column v-if="!hideCreated" prop="created_at" label="创建时间" width="160">
    <template #default="{ row }">{{ formatTime(row.created_at, "—") }}</template>
  </el-table-column>
  <el-table-column v-if="!hideUpdated" prop="updated_at" label="更新时间" width="160">
    <template #default="{ row }">{{ formatTime(row.updated_at, "—") }}</template>
  </el-table-column>
</template>
