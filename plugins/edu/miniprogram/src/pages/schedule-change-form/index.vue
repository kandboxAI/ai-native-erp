<script setup lang="ts">
import { computed, ref, watch } from "vue";
import SubstituteTeacherPicker from "@plugins/edu/miniprogram/src/components/SubstituteTeacherPicker.vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  getMobileScheduleChangeOptions,
  submitMobileScheduleChange,
  getMobileSubstitutes,
} from "@plugins/edu/miniprogram/src/api/eduMobile";
import {
  appStore,
  bootstrapStore,
  refreshEducationContext,
} from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import type {
  ScheduleChangeOptions,
  ScheduleChangeType,
} from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";

bootstrapStore();
const options = ref<ScheduleChangeOptions>();
const targetOptions = ref<ScheduleChangeOptions>();
const targetLoading = ref(false);
const targetError = ref("");
const selectedTargetDate = ref("");
const loading = ref(true);
const submitting = ref(false);
const minimumDate = ref(formatLocal(new Date()));
const selectedDate = ref(minimumDate.value);
const contextReady = ref(false);
const loadError = ref("");
const changeType = ref<ScheduleChangeType>("substitute");
const originalIndex = ref(-1);
const originalDateIndex = ref(-1);
const targetIndex = ref(-1);
const targetDateIndex = ref(-1);
const teacherIndex = ref(0);
const reason = ref("");
const typeOptions: {
  value: ScheduleChangeType;
  label: string;
  desc: string;
}[] = [
  { value: "swap", label: "调课", desc: "与同班另一门课程互换" },
  { value: "substitute", label: "代课", desc: "由其他教师代为授课" },
  { value: "self_study", label: "改自习", desc: "无法代课时申请自习" },
];
const teacherCode = computed(
  () => appStore.currentProfile.value.teacherCode || "",
);
const applicantEntries = computed(() => (options.value?.applicantEntries || []).map(row => ({
  ...row, pickerLabel: `${row.className} · ${row.courseName} · ${row.slotName}`
})));
const originalEntry = computed(
  () => applicantEntries.value[originalIndex.value],
);
const targetEntries = computed(() => {
  const original = originalEntry.value;
  if (!original) return [];
  return (targetOptions.value?.entries || []).filter(
    (row) =>
      row.id !== original.id &&
      row.classId === original.classId &&
      row.deliveryMode !== "online_joint" &&
      row.consecutivePeriods === original.consecutivePeriods &&
      row.leadInstructorId !== options.value?.currentTeacherId,
  ).map(row => ({ ...row, pickerLabel: `${row.className} · ${row.courseName} · ${row.slotName}` }));
});
const candidates = ref<import("@plugins/edu/miniprogram/src/api/teacherLeave").SubstituteRecommendation["candidates"]>([]);
const substitutesLoading = ref(false), substitutesError = ref("");
const substituteTeachers = computed(() => [{ value: "", label: "听从安排（由教务处指定）" },
  ...candidates.value.map(row => ({ value: row.teacher_id, label: `${row.teacher_name} · ${row.tags.join(' / ')}` }))]);
const selectedSubstitute = computed({
  get: () => substituteTeachers.value[teacherIndex.value]?.value || "",
  set: (id: string) => { teacherIndex.value = substituteTeachers.value.findIndex(row => row.value === id); }
});
let substituteRequest = 0;
watch(() => [originalEntry.value?.id, selectedDate.value], async () => {
  const request = ++substituteRequest;
  candidates.value = []; teacherIndex.value = 0; substitutesError.value = "";
  if (!originalEntry.value) { substitutesLoading.value = false; return; }
  substitutesLoading.value = true;
  try {
    const data = await getMobileSubstitutes({ entry_id: originalEntry.value.id, on_date: selectedDate.value });
    if (request === substituteRequest) candidates.value = data.candidates;
  } catch (error) {
    if (request === substituteRequest) substitutesError.value = error instanceof Error ? error.message : "读取空闲教师失败";
  } finally { if (request === substituteRequest) substitutesLoading.value = false; }
});
const targetEntry = computed(() => targetEntries.value[targetIndex.value]);
const targetDates = computed(() =>
  selectedTargetDate.value ? [selectedTargetDate.value] : [],
);

function formatLocal(value: Date) {
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`;
}

function entryLabel(index: number, target = false) {
  const item = target
    ? targetEntries.value[index]
    : applicantEntries.value[index];
  if (!item) return "请选择课程";
  return `${item.className} · ${item.courseName} · 周${"一二三四五六日"[item.weekday - 1]}${item.slotName}`;
}

function chooseType(value: ScheduleChangeType) {
  ++targetSequence;
  targetOptions.value = undefined;
  selectedTargetDate.value = "";
  changeType.value = value;
  targetIndex.value = -1;
  targetDateIndex.value = -1;
  teacherIndex.value = -1;
  targetLoading.value = false;
  targetError.value = "";
  if (value === "swap" && originalEntry.value) void loadTargetDateOptions(selectedDate.value);
}

function originalChanged(event: any) {
  teacherIndex.value = -1;
  ++targetSequence;
  targetOptions.value = undefined;
  selectedTargetDate.value = "";
  originalIndex.value = Number(event.detail.value);
  originalDateIndex.value = 0;
  targetIndex.value = -1;
  targetDateIndex.value = -1;
  if (changeType.value === "swap") void loadTargetDateOptions(selectedDate.value);
}

function targetChanged(event: any) {
  targetIndex.value = Number(event.detail.value);
  targetDateIndex.value = selectedTargetDate.value ? 0 : -1;
}

let targetSequence = 0;
async function selectTargetDate(event: any) {
  const day = String(event.detail.value);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return;
  await loadTargetDateOptions(day);
}
async function loadTargetDateOptions(day: string) {
  const request = ++targetSequence;
  selectedTargetDate.value = day;
  targetIndex.value = -1;
  targetDateIndex.value = -1;
  targetOptions.value = undefined;
  targetLoading.value = true;
  targetError.value = "";
  try {
    const data = await getMobileScheduleChangeOptions(
      teacherCode.value,
      selectedTargetDate.value,
    );
    if (request !== targetSequence) return;
    if (data.plan.id !== options.value?.plan.id)
      throw Error("两个日期使用不同课表版本，不能直接互换，请分别申请调整");
    targetOptions.value = data;
  } catch (error: any) {
    if (request === targetSequence) {
      targetError.value = error?.message || "读取目标日期课次失败";
      uni.showToast({
        title: error?.message || "读取目标日期课次失败",
        icon: "none",
      });
    }
  } finally {
    if (request === targetSequence) targetLoading.value = false;
  }
}

async function submit() {
  if (!teacherCode.value) {
    uni.showToast({
      title: "当前账号未绑定教师档案，请联系管理员",
      icon: "none",
    });
    return;
  }
  if (!originalEntry.value || originalDateIndex.value < 0) {
    uni.showToast({ title: "请选择调课课程和日期", icon: "none" });
    return;
  }
  if (
    changeType.value === "swap" &&
    (!targetEntry.value || targetDateIndex.value < 0)
  ) {
    uni.showToast({ title: "请选择被调课程和日期", icon: "none" });
    return;
  }
  if (reason.value.trim().length < 2) {
    uni.showToast({ title: "请填写申请原因", icon: "none" });
    return;
  }
  submitting.value = true;
  try {
    await submitMobileScheduleChange(teacherCode.value, {
      change_type_code: changeType.value,
      original_entry_id: originalEntry.value.id,
      original_date: selectedDate.value,
      target_entry_id:
        changeType.value === "swap" ? targetEntry.value?.id : undefined,
      target_date:
        changeType.value === "swap"
          ? targetDates.value[targetDateIndex.value]
          : undefined,
      counterpart_teacher_id:
        changeType.value === "substitute"
          ? substituteTeachers.value[teacherIndex.value]?.value || undefined
          : undefined,
      reason: reason.value.trim(),
    });
    uni.showToast({ title: "申请已提交", icon: "success" });
    setTimeout(() => uni.navigateBack(), 600);
  } catch (error: any) {
    uni.showToast({
      title: error?.message || "提交失败",
      icon: "none",
      duration: 2600,
    });
  } finally {
    submitting.value = false;
  }
}

onLoad(async () => {
  try {
    await refreshEducationContext();
    contextReady.value = true;
  } catch (error: any) {
    loadError.value = error?.message || "读取教师身份失败";
    loading.value = false;
    return;
  }
  if (appStore.state.currentRole !== "teacher") {
    loading.value = false;
    return;
  }
  if (!teacherCode.value) {
    loading.value = false;
    uni.showToast({
      title: "当前账号未绑定教师档案，请联系管理员",
      icon: "none",
    });
    return;
  }
  await loadDateOptions(selectedDate.value);
});
let dateSequence = 0;
async function selectDate(event: any) {
  const day = String(event.detail.value);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return;
  await loadDateOptions(day);
}
async function loadDateOptions(day: string) {
  teacherIndex.value = -1;
  ++targetSequence;
  targetOptions.value = undefined;
  targetLoading.value = false;
  targetError.value = "";
  selectedTargetDate.value = "";
  selectedDate.value = day;
  originalIndex.value = -1;
  originalDateIndex.value = -1;
  targetIndex.value = -1;
  targetDateIndex.value = -1;
  const request = ++dateSequence;
  options.value = undefined;
  loadError.value = "";
  loading.value = true;
  try {
    const data = await getMobileScheduleChangeOptions(
      teacherCode.value,
      selectedDate.value,
    );
    if (request === dateSequence) options.value = data;
  } catch (error: any) {
    if (request === dateSequence) {
      loadError.value = error?.message || "所选日期课表读取失败";
      uni.showToast({
        title: error?.message || "所选日期课表读取失败",
        icon: "none",
      });
    }
  } finally {
    if (request === dateSequence) loading.value = false;
  }
}
</script>

<template>
  <view class="page-shell">
    <view class="content">
      <view v-if="options" class="scope-card">
        <text>当前学期</text><strong>{{ options.term.name }}</strong>
        <small>申请只影响指定日期，不修改固定周课表</small>
      </view>

      <view class="section-title"
        ><text>1</text
        ><view
          ><strong>选择申请类型</strong><small>按实际调整方式选择</small></view
        ></view
      >
      <view class="type-grid">
        <view
          v-for="item in typeOptions"
          :key="item.value"
          class="type-card"
          :class="{ active: changeType === item.value }"
          @tap="chooseType(item.value)"
        >
          <text>{{ item.label }}</text
          ><small>{{ item.desc }}</small>
        </view>
      </view>

      <view class="section-title"
        ><text>2</text
        ><view
          ><strong>填写课程安排</strong
          ><small>自动读取所选日期的正式课表</small></view
        ></view
      >
      <view class="form-card card">
        <view class="field">
          <text class="label">调整日期</text>
          <picker
            mode="date"
            :value="selectedDate"
            :start="minimumDate"
            :disabled="!contextReady || submitting"
            @change="selectDate"
          >
            <view class="picker-value date-value">{{ selectedDate }}<text>›</text></view>
          </picker>
          <text v-if="loading" class="hint">正在读取已发布课表…</text>
          <text v-else-if="!options" class="hint">{{ loadError || '当前无法发起申请，请选择其他日期' }}</text>
        </view>
        <view class="field">
          <text class="label">调课课程</text>
          <picker
            :range="applicantEntries"
            range-key="pickerLabel"
            :disabled="!applicantEntries.length"
            @change="originalChanged"
          >
            <view
              class="picker-value"
              :class="{ placeholder: originalIndex < 0 }"
              >{{ entryLabel(originalIndex) }}<text>›</text></view
            >
          </picker>
          <text v-if="options && !loading && !applicantEntries.length" class="hint">所选日期没有本人可调整的课程，请选择其他日期。</text>
        </view>
        <template v-if="changeType === 'swap'">
          <view class="field">
            <text class="label">被调日期</text>
            <picker
              mode="date"
              :value="selectedTargetDate || selectedDate"
              :start="minimumDate"
              :disabled="!originalEntry || submitting"
              @change="selectTargetDate"
            >
              <view class="picker-value">{{
                selectedTargetDate || "先选择日期，再选当天实际课程"
              }}</view>
            </picker>
          </view>
          <view class="field">
            <text class="label">被调课程</text>
            <picker
              :disabled="!originalEntry || !targetOptions || !targetEntries.length || targetLoading"
              :range="targetEntries"
              range-key="pickerLabel"
              @change="targetChanged"
            >
              <view
                class="picker-value"
                :class="{ placeholder: targetIndex < 0 }"
                >{{ entryLabel(targetIndex, true) }}<text>›</text></view
              >
            </picker>
          </view>
          <text v-if="targetLoading" class="hint">正在读取被调日期的课程…</text>
          <text v-else-if="targetError" class="hint">{{ targetError }}</text>
          <text v-else-if="targetOptions && !targetEntries.length" class="hint">所选日期没有同班其他教师可互换的课程。</text>
        </template>
        <view v-if="changeType === 'substitute'" class="field">
          <text class="label">代课教师</text>
          <SubstituteTeacherPicker v-model="selectedSubstitute" :candidates="candidates" allow-unassigned
            :disabled="!originalEntry" :loading="substitutesLoading" :context-key="`${originalEntry?.id || ''}:${selectedDate}`" />
          <text v-if="substitutesError" class="hint">{{ substitutesError }}</text>
          <text v-else-if="substitutesLoading" class="hint">正在读取该时段空闲教师…</text>
          <text v-else class="hint">同班同课程、同班、同年级同课程、其他同课程、同年级、其他空闲教师依次推荐；不选教师由教务处安排。</text>
        </view>
        <view v-if="changeType === 'self_study'" class="self-study-note"
          >自习默认安排在班级固定教室，提交后直接进入教务科审批。</view
        >
        <view class="field no-border">
          <text class="label">申请原因</text>
          <textarea
            v-model="reason"
            maxlength="500"
            placeholder="请说明调（代）课原因"
          />
          <text class="count">{{ reason.length }}/500</text>
        </view>
      </view>

      <view class="flow-note">
        <strong>流程说明</strong>
        <text v-if="changeType === 'self_study'"
          >教师申请 → 教务科审批 → 通知班级</text
        >
        <text v-else>教师申请 → 相关教师确认 → 教务科审批 → 通知班级</text>
      </view>
      <button class="submit-button" :loading="submitting" :disabled="loading || !options" @tap="submit">
        提交申请
      </button>
    </view>
  </view>
</template>

<style scoped lang="scss">
.page-shell {
  min-height: 100vh;
  color: #19344d;
  background: #f3f6fa;
}
.content {
  padding: 24rpx;
}
.card {
  border: 1rpx solid #e5ebf2;
  border-radius: 22rpx;
  background: #fff;
  box-shadow: 0 8rpx 28rpx rgba(28, 68, 105, 0.05);
}
.date-value {
  color: #1769d2;
}
.scope-card {
  padding: 27rpx;
  color: #fff;
  border-radius: 24rpx;
  background: linear-gradient(135deg, #125dbd, #2b8ae1);
}
.scope-card text,
.scope-card strong,
.scope-card small {
  display: block;
}
.scope-card text {
  font-size: 20rpx;
  opacity: 0.7;
}
.scope-card strong {
  margin-top: 6rpx;
  font-size: 31rpx;
}
.scope-card small {
  margin-top: 10rpx;
  font-size: 20rpx;
  opacity: 0.78;
}
.section-title {
  display: flex;
  align-items: center;
  gap: 14rpx;
  margin: 31rpx 5rpx 17rpx;
}
.section-title > text {
  display: flex;
  width: 42rpx;
  height: 42rpx;
  align-items: center;
  justify-content: center;
  color: #1769d2;
  border-radius: 13rpx;
  background: #e7f1ff;
  font-size: 20rpx;
  font-weight: 700;
}
.section-title strong,
.section-title small {
  display: block;
}
.section-title strong {
  font-size: 27rpx;
}
.section-title small {
  margin-top: 3rpx;
  color: #919daa;
  font-size: 18rpx;
}
.type-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12rpx;
}
.type-card {
  padding: 22rpx 12rpx;
  text-align: center;
  border: 2rpx solid #e4eaf1;
  border-radius: 19rpx;
  background: #fff;
}
.type-card text,
.type-card small {
  display: block;
}
.type-card text {
  font-size: 25rpx;
  font-weight: 650;
}
.type-card small {
  margin-top: 7rpx;
  color: #8b97a5;
  font-size: 17rpx;
  line-height: 1.45;
}
.type-card.active {
  color: #1769d2;
  border-color: #4b91e3;
  background: #edf6ff;
}
.form-card {
  padding: 0 24rpx;
}
.field {
  position: relative;
  padding: 23rpx 0;
  border-bottom: 1rpx solid #edf0f4;
}
.field.no-border {
  border-bottom: 0;
}
.label {
  display: block;
  margin-bottom: 13rpx;
  color: #52677c;
  font-size: 21rpx;
  font-weight: 600;
}
.picker-value {
  display: flex;
  min-height: 55rpx;
  align-items: center;
  justify-content: space-between;
  font-size: 23rpx;
}
.picker-value > text {
  color: #a5afba;
  font-size: 31rpx;
}
.picker-value.placeholder {
  color: #9ba6b2;
}
.hint {
  display: block;
  margin-top: 8rpx;
  color: #8d99a7;
  font-size: 18rpx;
}
.self-study-note {
  margin: 22rpx 0 2rpx;
  padding: 18rpx;
  color: #8a651e;
  border-radius: 14rpx;
  background: #fff5dd;
  font-size: 20rpx;
  line-height: 1.55;
}
textarea {
  width: 100%;
  height: 180rpx;
  padding: 18rpx;
  box-sizing: border-box;
  border-radius: 14rpx;
  background: #f6f8fb;
  font-size: 22rpx;
  line-height: 1.6;
}
.count {
  position: absolute;
  right: 13rpx;
  bottom: 34rpx;
  color: #a0a9b4;
  font-size: 17rpx;
}
.flow-note {
  display: flex;
  gap: 9rpx;
  margin-top: 20rpx;
  padding: 20rpx 22rpx;
  color: #64768a;
  border-radius: 17rpx;
  background: #eaf3ff;
  flex-direction: column;
  font-size: 20rpx;
}
.flow-note strong {
  color: #276caf;
}
.submit-button {
  height: 88rpx;
  margin: 25rpx 0 35rpx;
  color: #fff;
  border: 0;
  border-radius: 22rpx;
  background: linear-gradient(135deg, #1769d2, #2c88e3);
  font-size: 27rpx;
  line-height: 88rpx;
}
</style>
