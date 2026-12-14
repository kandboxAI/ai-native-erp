<script setup lang="ts">
import { computed } from "vue";
import type { HazardDraft } from "@plugins/edu/miniprogram/src/api/eduPatrol";
const props = defineProps<{
  modelValue?: HazardDraft | null;
  disabled?: boolean;
  details?: boolean;
}>();
const emit = defineEmits<{
  (event: "update:modelValue", value: HazardDraft | null): void;
}>();
const risks = ["待核定", "一般", "较大", "重大"];
const riskCodes = ["unassessed", "general", "larger", "major"] as const;
const riskIndex = computed(() =>
  riskCodes.findIndex(
    (code) => code === (props.modelValue?.risk_level_code || "unassessed"),
  ),
);
function patch(value: Partial<HazardDraft>) {
  if (!props.disabled)
    emit("update:modelValue", { ...props.modelValue, ...value });
}
</script>
<template>
  <view class="hazard-entry">
    <text class="hazard-title">此异常将自动生成隐患记录</text>
    <view class="hazard-fields">
      <text class="hazard-hint"
        >保存巡查时自动关联；整改及复查导出后在线下填写。</text
      >
      <template v-if="details">
        <text class="hazard-label">隐患描述（选填）</text>
        <textarea
          :value="modelValue?.description || ''"
          :disabled="disabled"
          class="hazard-textarea"
          placeholder="留空则复用本次巡查异常说明"
          maxlength="2000"
          @input="patch({ description: $event.detail.value })"
        />
      </template>
      <text class="hazard-label">风险等级</text>
      <picker
        :range="risks"
        :value="Math.max(0, riskIndex)"
        :disabled="disabled"
        @change="
          patch({ risk_level_code: riskCodes[Number($event.detail.value)] })
        "
      >
        <view class="hazard-picker"
          ><text>{{
            riskIndex >= 0 ? risks[riskIndex] : "请选择风险等级"
          }}</text
          ><text>›</text></view
        >
      </picker>
    </view>
  </view>
</template>
<style scoped>
.hazard-entry {
  margin-top: 20rpx;
  padding: 20rpx;
  background: #fff7ed;
  border: 1rpx solid #fed7aa;
  border-radius: 16rpx;
  box-sizing: border-box;
  min-width: 0;
}
.hazard-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
}
.hazard-title {
  font-size: 26rpx;
  font-weight: 600;
  color: #9a3412;
}
.hazard-fields {
  display: flex;
  flex-direction: column;
  gap: 12rpx;
  padding-top: 12rpx;
}
.hazard-label {
  display: block;
  margin-top: 12rpx;
  font-size: 25rpx;
  color: #334155;
}
.hazard-hint {
  display: block;
  font-size: 22rpx;
  line-height: 1.6;
  color: #64748b;
  overflow-wrap: anywhere;
}
.hazard-picker {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
  min-height: 76rpx;
  padding: 12rpx 16rpx;
  box-sizing: border-box;
  background: #fff;
  border-radius: 10rpx;
  font-size: 26rpx;
  color: #334155;
}
.hazard-picker > text:first-child {
  min-width: 0;
  overflow-wrap: anywhere;
}
.hazard-textarea {
  display: block;
  width: 100%;
  height: 144rpx;
  min-height: 144rpx;
  box-sizing: border-box;
  padding: 16rpx;
  background: #fff;
  border-radius: 10rpx;
  font-size: 25rpx;
  line-height: 1.6;
}
</style>
