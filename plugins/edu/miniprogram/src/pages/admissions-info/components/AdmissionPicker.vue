<script setup lang="ts">
import { computed } from "vue";
import type { Option } from "@plugins/edu/miniprogram/src/api/eduAdmission";
const props = defineProps<{ modelValue: string | null; options: Option[]; label: string; emptyLabel?: string; required?: boolean; disabled?: boolean; compact?: boolean }>();
const emit = defineEmits<{ (e: "update:modelValue", value: string): void }>();
const choices = computed(() => [{ label: props.emptyLabel || "请选择", value: "" }, ...props.options]);
const index = computed(() => Math.max(0, choices.value.findIndex(o => o.value === props.modelValue)));
function change(event: { detail: { value: string | number } }) {
  emit("update:modelValue", choices.value[Number(event.detail.value)]?.value || "");
}
</script>
<template>
  <view class="field" :class="{ compact }">
    <text class="label"><text v-if="required" class="required">* </text>{{ label }}</text>
    <picker :range="choices" range-key="label" :value="index" :disabled="disabled" @change="change">
      <view class="value"><text class="choice">{{ choices[index]?.label || '请选择' }}</text><text>⌄</text></view>
    </picker>
  </view>
</template>
<style scoped>
.field { margin: 24rpx 0; }
.label { display: block; font-size: 26rpx; font-weight: 600; margin-bottom: 12rpx; }
.required { color: var(--hq-danger); }
.value { background: var(--hq-bg); padding: 18rpx 22rpx; border-radius: 16rpx; display: flex; justify-content: space-between; gap: 12rpx; }
.compact { min-width: 0; margin: 0; }
.compact .label { font-size: 23rpx; margin-bottom: 8rpx; }
.compact .value { align-items: center; padding: 12rpx 16rpx; font-size: 25rpx; min-height: 64rpx; }
.compact .choice { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
