<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import {
  getIncident,
  processIncident,
  nextStatus,
  type SafetyIncident,
} from "@plugins/edu/miniprogram/src/api/eduSafetyIncident";
import { hasPermission, showApiError } from "@/utils/permissions";
const hazard = ref(false);
const id = ref(""),
  row = ref<SafetyIncident | null>(null),
  note = ref(""),
  result = ref("");
const parentContacted = ref(false),
  saving = ref(false);
const steps = ["已上报", "处置中", "待验收", "已处置"];
const next = computed(() =>
  row.value ? nextStatus[row.value.status] : undefined,
);
const canProcess = computed(
  () =>
    Boolean(next.value) &&
    hasPermission(
      `${hazard.value ? "student_hazard" : "safety_incident"}:${next.value === "已处置" ? "accept" : "process"}`,
    ),
);
onLoad((options) => {
  id.value = String(options?.id || "");
  hazard.value = options?.hazard === "1";
  if (hazard.value) uni.setNavigationBarTitle({ title: "隐患详情" });
});
async function reload() {
  row.value = null;
  try {
    row.value = await getIncident(id.value, hazard.value);
    note.value = "";
    result.value = "";
    parentContacted.value = false;
  } catch (error) {
    showApiError(error);
  }
}
onShow(reload);
function preview(src: string) {
  if (row.value?.photos.length)
    uni.previewImage({ current: src, urls: row.value.photos });
}
async function submit() {
  if (!row.value || !next.value || saving.value) return;
  if (!note.value.trim()) {
    uni.showToast({ title: "请填写处理说明", icon: "none" });
    return;
  }
  if (next.value === "已处置" && !result.value.trim()) {
    uni.showToast({ title: "请填写处置结果", icon: "none" });
    return;
  }
  saving.value = true;
  try {
    const data = await processIncident(row.value.id, {
      to_status: next.value,
      expected_version: row.value.version,
      note: note.value,
      parent_contacted: parentContacted.value,
      ...(next.value === "已处置" ? { result: result.value } : {}),
    }, hazard.value);
    row.value = data;
    note.value = "";
    result.value = "";
    parentContacted.value = false;
    uni.showToast({
      title: data.parent_notice_sent
        ? `已进入「${data.status}」，已通知家长`
        : `已进入「${data.status}」`,
      icon: "success",
    });
  } catch (error) {
    showApiError(error);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <view v-if="row" class="page-shell">
    <view class="card">
      <view class="row between">
        <text class="type">{{ row.category }}</text>
        <text class="status">{{ row.status }}</text>
      </view>
      <text class="title-md">{{ row.title }}</text>
      <text class="hint"
        >{{ row.class_name }} · {{ row.student_names.join("、") }}</text
      >
      <text class="hint">{{ row.location }} · {{ row.happened_at }}</text>
      <text class="body">{{ row.description }}</text>
    </view>
    <view class="steps">
      <text
        v-for="item in steps"
        :key="item"
        :class="{ on: steps.indexOf(item) <= steps.indexOf(row.status) }"
        >{{ item }}</text
      >
    </view>
    <view v-if="row.photos.length" class="card">
      <text class="title-md">现场照片</text>
      <view class="photo-grid">
        <image
          v-for="src in row.photos"
          :key="src"
          :src="src"
          class="photo"
          mode="aspectFill"
          @tap="preview(src)"
        />
      </view>
    </view>
    <view class="card">
      <text class="hint">处理记录：{{ row.process_note || "—" }}</text>
      <text class="hint"
        >已通知家长：{{ row.parent_contacted ? "是" : "否" }}</text
      >
      <text class="hint">处置结果：{{ row.result || "—" }}</text>
    </view>
    <view v-if="canProcess" class="card">
      <text class="title-md">处理至{{ next }}</text>
      <text class="field-label required">处理说明</text>
      <textarea
        v-model="note"
        class="textarea"
        placeholder="约谈、告知家长、处分意见"
      />
      <view
        v-if="!hazard"
        class="row between switch-row"
        @tap="parentContacted = !parentContacted"
      >
        <text>联系家长</text>
        <text class="primary">{{ parentContacted ? "是（将发通知）" : "否" }}</text>
      </view>
      <text v-if="next === '已处置'" class="field-label required"
        >处置结果</text
      >
      <textarea
        v-if="next === '已处置'"
        v-model="result"
        class="textarea"
        placeholder="处置结果"
      />
      <button
        class="btn-primary"
        :loading="saving"
        :disabled="saving"
        @tap="submit"
      >
        确认处理
      </button>
    </view>
    <view v-if="row.actions?.length" class="card">
      <text class="title-md">办理记录</text>
      <view v-for="action in row.actions" :key="action.id">
        <text class="hint"
          >{{ action.created_at }} · {{ action.actor_name }} ·
          {{ action.to_status }}</text
        >
        <text class="body">{{ action.note }}</text>
        <text v-if="action.result" class="body"
          >处置结果：{{ action.result }}</text
        >
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.required::before {
  content: "* ";
  color: #ef4444;
}
.type {
  color: #c45d1a;
  font-size: 22rpx;
}
.status {
  color: #c7720c;
}
.body,
.hint {
  display: block;
  margin-top: 10rpx;
}
.hint {
  color: #8792a3;
  font-size: 22rpx;
}
.body {
  line-height: 1.6;
}
.steps {
  display: flex;
  justify-content: space-between;
  margin: 18rpx 0;
  gap: 8rpx;
}
.steps text {
  flex: 1;
  padding: 10rpx 0;
  color: #9aa5b4;
  background: #fff;
  border-radius: 12rpx;
  font-size: 20rpx;
  text-align: center;
}
.steps text.on {
  color: #c45d1a;
  background: #fff1e3;
  font-weight: 650;
}
.photo-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
  margin-top: 16rpx;
}
.photo {
  width: 180rpx;
  height: 180rpx;
  border-radius: 14rpx;
}
.textarea,
.input {
  width: 100%;
  margin-top: 14rpx;
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 16rpx;
}
.field {
  margin-top: 14rpx;
}
.field-label {
  display: block;
  margin-bottom: 8rpx;
  color: #6f7d91;
  font-size: 22rpx;
}
.picker {
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 16rpx;
}
.textarea {
  min-height: 140rpx;
}
.switch-row {
  margin-top: 16rpx;
}
.btn-primary {
  margin-top: 20rpx;
}
</style>
