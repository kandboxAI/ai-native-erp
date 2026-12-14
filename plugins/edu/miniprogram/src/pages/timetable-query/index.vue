<script setup lang="ts">
import ApprovedDateSchedule from "../timetable/ApprovedDateSchedule.vue";
import { hasPermission } from "@/utils/permissions";
import { refreshPluginAccess } from "@/store/pluginAccess";
import { onLoad } from "@dcloudio/uni-app";
import { ref } from "vue";

const ready = ref(false);
const day = ref("");
onLoad(async (options) => {
  day.value = String(options?.day || "");
  await refreshPluginAccess();
  ready.value = true;
});
</script>

<template>
  <view class="page">
    <ApprovedDateSchedule v-if="ready && hasPermission('education:schedule:view')" :initial-day="day" />
    <view v-else class="state">{{ ready ? '当前账号无课表查询权限' : '正在读取课表查询权限…' }}</view>
  </view>
</template>

<style scoped>
.page { min-height: 100vh; padding: 24rpx; box-sizing: border-box; background: #f4f7fb; }
.state { padding: 36rpx; text-align: center; color: #64748b; }
</style>
