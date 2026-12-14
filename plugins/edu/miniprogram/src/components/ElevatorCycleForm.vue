<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import ElevatorHazardEntry from "@plugins/edu/miniprogram/src/components/ElevatorHazardEntry.vue";
import { hazardFields } from "@plugins/edu/miniprogram/src/utils/elevatorHazard";
import {
  createElevatorCycle,
  type CycleAnswer,
  type CycleChecklist,
} from "@plugins/edu/miniprogram/src/api/eduPatrol";

const props = defineProps<{
  elevatorId: string;
  inspectionType: string;
  checklist: CycleChecklist;
  businessDate: string;
  canBackfill: boolean;
}>();
const emit = defineEmits<{
  (event: "submitted", id: string): void;
  (event: "busy", value: boolean): void;
}>();
const inspectionDate = ref(props.businessDate),
  reason = ref("");
const answers = ref<Record<string, CycleAnswer>>({});
const busy = ref(false),
  loading = ref(false),
  loadError = ref(""),
  saved = ref(false);
let sequence = 0;
const cycleLabel = computed(() =>
  props.inspectionType === "monthly" ? "月调度" : "周排查",
);
const checklistFingerprint = computed(() =>
  JSON.stringify(
    props.checklist.items.map((item) => [
      item.item_key,
      item.category,
      item.item_name,
      item.content,
    ]),
  ),
);
const count = computed(
  () => Object.values(answers.value).filter((item) => item.result_code).length,
);
function emptyAnswers() {
  answers.value = Object.fromEntries(
    props.checklist.items.map((item) => [
      item.item_key,
      {
        item_key: item.item_key,
        result_code: null,
        issue_description: "",
        action_taken: "",
        remark: "",
        hazard: null,
      },
    ]),
  );
}
function initialize() {
  sequence++;
  saved.value = false;
  inspectionDate.value = props.businessDate;
  reason.value = "";
  const keys = props.checklist.items.map((item) => item.item_key);
  const matched =
    ["weekly", "monthly"].includes(props.inspectionType) &&
    keys.length > 0 &&
    new Set(keys).size === keys.length &&
    keys.every((key) => key.startsWith(`${props.inspectionType}_`));
  loadError.value = matched
    ? ""
    : `${cycleLabel.value}检查清单不匹配，请刷新后重试`;
  if (matched) emptyAnswers();
  else answers.value = {};
}
function setResult(key: string, code: string) {
  if (busy.value || saved.value) return;
  const item = answers.value[key];
  if (!item) return;
  item.result_code = code;
  if (code !== "unqualified") item.hazard = null;
  else if (!item.hazard) item.hazard = { risk_level_code: "unassessed" };
}
async function submit(evidence: {
  latitude: number;
  longitude: number;
  outside_reason?: string;
  photo_ids: string[];
}) {
  if (saved.value) throw new Error("本次巡查已保存，请在我的记录查看");
  if (loadError.value) throw new Error(loadError.value);
  if (busy.value) return;
  if (count.value !== props.checklist.items.length)
    throw new Error("请完成全部检查项");
  if (inspectionDate.value < props.businessDate && !reason.value.trim())
    throw new Error("请填写补录原因");
  const items = Object.values(answers.value).map((item) => {
    if (item.result_code === "unqualified" && !item.issue_description?.trim())
      throw new Error("不合格项目须填写问题描述");
    const hazard =
      item.result_code === "unqualified" ? hazardFields(item.hazard) : null;
    return {
      item_key: item.item_key,
      result_code: item.result_code,
      issue_description: item.issue_description,
      action_taken: item.action_taken,
      remark: item.remark,
      hazard,
    };
  });
  busy.value = true;
  emit("busy", true);
  const request = ++sequence;
  try {
    const row = await createElevatorCycle({
      ...evidence,
      elevator_id: props.elevatorId,
      inspection_type_code: props.inspectionType,
      inspection_date: inspectionDate.value,
      backfill_reason: reason.value.trim() || undefined,
      items,
    });
    if (request !== sequence) return;
    saved.value = true;
    emit("submitted", row.id);
  } finally {
    busy.value = false;
    emit("busy", false);
  }
}
watch(
  () => [props.elevatorId, props.inspectionType, checklistFingerprint.value],
  initialize,
  { immediate: true, flush: "sync" },
);
onBeforeUnmount(() => {
  sequence++;
});
defineExpose({ submit });
</script>

<template>
  <view class="cycle-form">
    <view class="cycle-heading">
      <text class="cycle-title">{{ cycleLabel }}</text>
      <text class="cycle-progress"
        >已检查 {{ count }}/{{ checklist.items.length }} 项</text
      >
    </view>
    <view v-if="loading" class="cycle-hint">正在加载…</view>
    <view v-else-if="loadError" class="cycle-error">{{ loadError }}</view>
    <view v-else-if="saved" class="cycle-hint"
      >本次巡查已保存，可在“我的记录”查看。</view
    >
    <view v-else class="cycle-body">
      <view class="cycle-meta">
        <picker
          v-if="canBackfill"
          class="cycle-picker"
          mode="date"
          :value="inspectionDate"
          :end="businessDate"
          :disabled="busy"
          @change="inspectionDate = String($event.detail.value)"
        >
          <view class="cycle-field">
            <text class="cycle-field-label">检查日期</text>
            <text class="cycle-field-value">{{ inspectionDate }}</text>
            <text class="cycle-chevron">›</text>
          </view>
        </picker>
        <view v-else class="cycle-field">
          <text class="cycle-field-label">检查日期</text>
          <text class="cycle-field-value">{{ inspectionDate }}</text>
        </view>
        <textarea
          v-if="inspectionDate < businessDate"
          v-model="reason"
          class="cycle-textarea"
          placeholder="补录原因（必填）"
          placeholder-class="cycle-placeholder"
          maxlength="1000"
          :disabled="busy"
        />
      </view>
      <view
        v-for="(item, index) in checklist.items"
        :key="item.item_key"
        class="cycle-item"
      >
        <view class="cycle-item-heading">
          <text class="cycle-item-number">{{ index + 1 }}</text>
          <text class="cycle-item-title"
            >{{ item.category }} · {{ item.item_name }}</text
          >
        </view>
        <text class="cycle-description">{{ item.content }}</text>
        <view class="cycle-options">
          <button
            v-for="option in checklist.results"
            :key="option.result_code"
            class="cycle-option"
            :disabled="busy"
            :aria-label="`${item.item_name}：${option.label}`"
            :class="{
              'cycle-option-selected':
                answers[item.item_key]?.result_code === option.result_code,
              'cycle-option-danger':
                answers[item.item_key]?.result_code === 'unqualified' &&
                option.result_code === 'unqualified',
            }"
            @click="setResult(item.item_key, option.result_code)"
          >
            {{ option.label }}
          </button>
        </view>
        <view
          v-if="answers[item.item_key]?.result_code === 'unqualified'"
          class="cycle-issue"
        >
          <text class="cycle-input-label"
            >问题描述 <text class="cycle-required">*</text></text
          >
          <textarea
            v-model="answers[item.item_key]!.issue_description"
            class="cycle-textarea"
            placeholder="请填写发现的问题"
            placeholder-class="cycle-placeholder"
            maxlength="2000"
            :disabled="busy"
          />
          <text class="cycle-input-label">处理措施（选填）</text>
          <textarea
            v-model="answers[item.item_key]!.action_taken"
            class="cycle-textarea"
            placeholder="可留空，导出后线下填写"
            placeholder-class="cycle-placeholder"
            maxlength="2000"
            :disabled="busy"
          />
        </view>
        <ElevatorHazardEntry
          v-if="answers[item.item_key]?.result_code === 'unqualified'"
          v-model="answers[item.item_key]!.hazard"
          :disabled="busy"
        />
        <input
          v-model="answers[item.item_key]!.remark"
          class="cycle-remark"
          placeholder="备注（选填）"
          placeholder-class="cycle-placeholder"
          maxlength="1000"
          :disabled="busy"
        />
      </view>
    </view>
  </view>
</template>
<style scoped lang="scss">
.cycle-form {
  display: flex;
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  flex-direction: column;
  margin-top: 32rpx;
  line-height: 1.5;
}
.cycle-heading {
  display: flex;
  min-height: 44rpx;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin-bottom: 20rpx;
}
.cycle-title {
  color: #26364a;
  font-size: 28rpx;
  font-weight: 700;
}
.cycle-progress {
  flex-shrink: 0;
  color: #68768a;
  font-size: 23rpx;
}
.cycle-body,
.cycle-meta {
  display: flex;
  min-width: 0;
  flex-direction: column;
}
.cycle-meta {
  gap: 16rpx;
  margin-bottom: 4rpx;
}
.cycle-picker {
  display: block;
  width: 100%;
}
.cycle-field {
  display: flex;
  box-sizing: border-box;
  width: 100%;
  min-height: 84rpx;
  align-items: center;
  gap: 16rpx;
  padding: 18rpx 20rpx;
  background: #f5f8fc;
  border-radius: 14rpx;
  font-size: 25rpx;
  line-height: 40rpx;
}
.cycle-field-label {
  flex-shrink: 0;
  color: #68768a;
}
.cycle-field-value {
  flex: 1;
  min-width: 0;
  color: #26364a;
  text-align: right;
  word-break: break-all;
}
.cycle-chevron {
  flex-shrink: 0;
  color: #8491a3;
}
.cycle-item {
  display: flex;
  min-width: 0;
  flex-direction: column;
  padding: 24rpx 0;
  border-bottom: 1rpx solid #e5eaf0;
}
.cycle-item-heading {
  display: flex;
  align-items: flex-start;
  gap: 12rpx;
}
.cycle-item-number {
  display: flex;
  width: 36rpx;
  height: 36rpx;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  margin-top: 2rpx;
  color: #1769d2;
  background: #eaf2ff;
  border-radius: 8rpx;
  font-size: 22rpx;
}
.cycle-item-title {
  flex: 1;
  min-width: 0;
  color: #26364a;
  font-size: 26rpx;
  font-weight: 600;
  line-height: 40rpx;
}
.cycle-description,
.cycle-hint {
  display: block;
  color: #68768a;
  font-size: 22rpx;
  line-height: 36rpx;
  word-break: break-all;
}
.cycle-description {
  margin: 10rpx 0 16rpx;
}
.cycle-options {
  display: flex;
  width: 100%;
  gap: 12rpx;
}
.cycle-option {
  display: flex;
  box-sizing: border-box;
  flex: 1;
  min-width: 0;
  height: 76rpx;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 0 8rpx;
  color: #40526a;
  background: #edf1f6;
  border: 0;
  border-radius: 12rpx;
  font-size: 25rpx;
  line-height: 40rpx;
}
.cycle-option::after,
.cycle-save::after {
  border: 0;
}
.cycle-option-selected {
  background: #dceafb;
  color: #155ab2;
  font-weight: 600;
}
.cycle-option-danger {
  color: #bd2938;
  background: #fff0f1;
}
.cycle-issue {
  display: flex;
  flex-direction: column;
  gap: 12rpx;
  margin-top: 20rpx;
}
.cycle-input-label {
  display: block;
  color: #526075;
  font-size: 24rpx;
  line-height: 36rpx;
}
.cycle-required,
.cycle-error {
  color: #bc2838;
}
.cycle-textarea {
  display: block;
  box-sizing: border-box;
  width: 100%;
  height: 176rpx;
  padding: 16rpx 20rpx;
  color: #26364a;
  background: #f5f8fc;
  border: 0;
  border-radius: 12rpx;
  font-size: 25rpx;
  line-height: 40rpx;
}
.cycle-remark {
  display: block;
  box-sizing: border-box;
  width: 100%;
  height: 80rpx;
  min-height: 80rpx;
  margin-top: 16rpx;
  padding: 0 20rpx;
  color: #26364a;
  background: #f5f8fc;
  border: 0;
  border-radius: 12rpx;
  font-size: 25rpx;
  line-height: 40rpx;
}
.cycle-placeholder {
  color: #8491a3;
  font-size: 25rpx;
  line-height: 40rpx;
}
.cycle-error {
  margin-bottom: 16rpx;
  font-size: 24rpx;
  line-height: 36rpx;
}
</style>
