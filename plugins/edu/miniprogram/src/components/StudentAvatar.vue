<script setup lang="ts">
import { ref, watch } from "vue";

const props = withDefaults(defineProps<{
  url?: string | null;
  name?: string;
  size?: number;
}>(), { size: 52 });

const failed = ref(false);
watch(() => props.url, () => { failed.value = false; });
</script>

<template>
  <view class="student-avatar" :style="{ width: size + 'rpx', height: size + 'rpx' }">
    <image v-if="url && !failed" :src="url" mode="aspectFill" @error="failed = true" />
    <text v-else>{{ name?.slice(0, 1) || "学" }}</text>
  </view>
</template>

<style scoped>
.student-avatar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border-radius: 50%;
  color: #1769e0;
  background: #eaf2ff;
  font-size: 26rpx;
  font-weight: 700;
}
.student-avatar image {
  width: 100%;
  height: 100%;
}
</style>
