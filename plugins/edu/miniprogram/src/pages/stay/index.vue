<script setup lang="ts">
import { computed, ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import {
  cancelStay,
  currentWeekendFriday,
  dormitoryText,
  listStayStudents,
  listStays,
  saveStay,
  stayOptions,
  weekendDateOptions,
  weekendLabel,
  weekendOptions,
  type StayClassOption,
  type StayRecord,
  type StayStudent,
} from "@plugins/edu/miniprogram/src/api/eduDormStay";

type Mode = "list" | "form";

const mode = ref<Mode>("list");
const rows = ref<StayRecord[]>([]);
const classes = ref<StayClassOption[]>([]);
const students = ref<StayStudent[]>([]);
const classIndex = ref(0);
const fridayIndex = ref(0);
const editingStudent = ref<StayRecord | null>(null);
const formLoading = ref(false);
const reason = ref("");
const editingId = ref("");
const selectedIds = ref<string[]>([]);
const selectedStayDates = ref<string[]>([]);
const wholeWeekend = ref(true);
const fridays = ref(weekendOptions());
const loading = ref(false);
const saving = ref(false);
const error = ref("");

const selectedClass = computed(
  () => classes.value[classIndex.value] || classes.value[0] || null,
);
const friday = computed(
  () => fridays.value[fridayIndex.value] || currentWeekendFriday(),
);
const classStudents = computed(() => {
  const klass = selectedClass.value;
  if (!klass) return [];
  return students.value.filter(
    item => item.class_id === klass.value || item.class_name === klass.label,
  );
});
const fridayLabels = computed(() =>
  fridays.value.map(item => weekendLabel(item)),
);
const dateOptions = computed(() => weekendDateOptions(friday.value));
const fullWeekendLabel = computed(
  () => `整个周末 (${friday.value.slice(8)}~${dateOptions.value[2]?.value.slice(8)})`,
);
const registeredIds = computed(
  () =>
    new Set(
      rows.value
        .filter(
          row =>
            row.class_name === selectedClass.value?.label &&
            row.weekend_friday === friday.value,
        )
        .map(row => row.student || row.student_id || ""),
    ),
);

onShow(() => {
  void bootstrap();
});

async function bootstrap() {
  loading.value = true;
  error.value = "";
  try {
    const [optionData, studentData] = await Promise.all([
      stayOptions(),
      listStayStudents(),
    ]);
    classes.value = optionData.classes || [];
    students.value = studentData;
    if (!classes.value.length) {
      error.value = "当前账号没有可管理的班级";
    }
    await reload();
  } catch (e) {
    error.value = e instanceof Error ? e.message : "留校数据加载失败";
  } finally {
    loading.value = false;
  }
}

async function reload() {
  const data = await listStays({
    weekend_friday: mode.value === "list" ? undefined : friday.value,
    class_name: mode.value === "list" ? undefined : selectedClass.value?.label,
    page_size: 100,
  });
  rows.value = (data.items || []).map(row => ({
    ...row,
    student: row.student || row.student_id || "",
  }));
}

function resetFridayIndex(value = currentWeekendFriday()) {
  if (!fridays.value.includes(value)) fridays.value = [value, ...fridays.value];
  fridayIndex.value = Math.max(0, fridays.value.indexOf(value));
}

function stayDateLabel(row: StayRecord) {
  const selected = row.stay_dates?.length && row.stay_dates.length < 3
    ? new Set(row.stay_dates)
    : new Set(weekendDateOptions(row.weekend_friday).map(item => item.value));
  const dates = weekendDateOptions(row.weekend_friday)
    .filter(item => selected.has(item.value))
    .map(item => item.label);
  return row.stay_dates?.length && row.stay_dates.length < 3 ? dates.join("、") : "整个周末";
}

async function reloadForm() {
  formLoading.value = true;
  try {
    await reload();
  } catch (e) {
    uni.showToast({ title: e instanceof Error ? e.message : "留宿记录加载失败", icon: "none" });
  } finally {
    formLoading.value = false;
  }
}

async function openRegistration(row?: StayRecord) {
  if (saving.value || formLoading.value) return;
  editingId.value = row?.id || "";
  editingStudent.value = row || null;
  if (row) {
    classIndex.value = Math.max(0, classes.value.findIndex(item => item.label === row.class_name));
  }
  resetFridayIndex(row?.weekend_friday || currentWeekendFriday());
  const selectedDates = row?.stay_dates || [];
  wholeWeekend.value = selectedDates.length === 0 || selectedDates.length === 3;
  selectedStayDates.value = wholeWeekend.value ? [] : [...selectedDates];
  selectedIds.value = row ? [row.student || row.student_id || ""].filter(Boolean) : [];
  reason.value = row?.reason || "";
  mode.value = "form";
  await reloadForm();
}

async function backToList() {
  mode.value = "list";
  editingId.value = "";
  editingStudent.value = null;
  selectedIds.value = [];
  await reloadForm();
}

async function onClassChange(event: { detail: { value: string } }) {
  classIndex.value = Number(event.detail.value);
  selectedIds.value = [];
  await reloadForm();
}

async function onFridayChange(event: { detail: { value: string } }) {
  fridayIndex.value = Number(event.detail.value);
  selectedStayDates.value = [];
  wholeWeekend.value = true;
  selectedIds.value = [];
  await reloadForm();
}

function toggleStayDate(date: string) {
  const selected = selectedStayDates.value.includes(date)
    ? selectedStayDates.value.filter(item => item !== date)
    : [...selectedStayDates.value, date];
  if (selected.length === dateOptions.value.length) {
    chooseWholeWeekend();
    return;
  }
  wholeWeekend.value = false;
  selectedStayDates.value = selected;
}

function chooseWholeWeekend() {
  wholeWeekend.value = true;
  selectedStayDates.value = [];
}

function toggleStudent(student: StayStudent) {
  if (saving.value || formLoading.value) return;
  const id = student.student || student.student_id;
  if (selectedIds.value.includes(id)) {
    selectedIds.value = selectedIds.value.filter(item => item !== id);
    return;
  }
  selectedIds.value = [...selectedIds.value, id];
}

async function submitRegistration() {
  if (saving.value || formLoading.value) return;
  if (!selectedIds.value.length) {
    uni.showToast({ title: "请勾选留校学生", icon: "none" });
    return;
  }
  if (!wholeWeekend.value && !selectedStayDates.value.length) {
    uni.showToast({ title: "请选择至少一天留宿", icon: "none" });
    return;
  }
  saving.value = true;
  try {
    await saveStay({
      id: editingId.value || undefined,
      student_ids: [...selectedIds.value],
      weekend_friday: friday.value,
      stay_dates: wholeWeekend.value ? undefined : [...selectedStayDates.value],
      reason: reason.value.trim(),
    });
    uni.showToast({
      title: editingId.value ? "已更新" : `已登记 ${selectedIds.value.length} 人`,
      icon: "success",
    });
    await backToList();
  } catch (e) {
    uni.showToast({
      title: e instanceof Error ? e.message : "保存失败",
      icon: "none",
    });
  } finally {
    saving.value = false;
  }
}

function deleteRow(row: StayRecord) {
  uni.showModal({
    title: "删除周末留宿",
    content: `确认删除 ${row.student_name} 在 ${weekendLabel(row.weekend_friday)} 的留校记录？`,
    success: async result => {
      if (!result.confirm) return;
      try {
        await cancelStay(row.id);
        uni.showToast({ title: "已删除", icon: "success" });
        await reload();
      } catch (e) {
        uni.showToast({
          title: e instanceof Error ? e.message : "删除失败",
          icon: "none",
        });
      }
    },
  });
}
</script>

<template>
  <view class="page-shell stay-page">
    <template v-if="mode === 'list'">
      <view class="hero">
        <text class="kicker">本周末 {{ weekendLabel(currentWeekendFriday()) }}</text>
        <text class="title">周末留宿</text>
        <text class="desc">班主任登记本班周末留校学生；周末查寝只覆盖已留宿宿舍</text>
      </view>
      <view v-if="loading" class="empty-state"><text>加载中…</text></view>
      <view v-else-if="error" class="empty-state"><text>{{ error }}</text></view>
      <view v-else-if="rows.length" class="list">
        <view v-for="item in rows" :key="item.id" class="card stay-card">
          <text class="name">{{ item.student_name }}</text>
          <text class="meta"
            >{{ item.class_name }} · {{ weekendLabel(item.weekend_friday) }}({{ stayDateLabel(item) }}留宿)</text
          >
          <text class="meta"
            >{{ dormitoryText(item) }} · {{ item.operator || "—" }}</text
          >
          <text class="reason">{{ item.reason || "无备注" }}</text>
          <view class="actions">
            <button class="btn-sm edit-btn" @tap="openRegistration(item)">编辑</button>
            <button class="btn-sm danger-btn" @tap="deleteRow(item)">删除</button>
          </view>
        </view>
      </view>
      <view v-else class="empty-state">
        <view class="empty-icon">◎</view>
        <text>暂无周末留宿</text>
      </view>
      <view class="footer-actions register-action">
        <button class="btn-primary" :disabled="loading || !classes.length || !!error" @tap="openRegistration()">留宿登记</button>
      </view>
    </template>

    <template v-else>
      <view class="card">
        <view class="field">
          <text class="field-label">班级</text>
          <picker
            :range="classes.map(item => item.label)"
            :value="classIndex"
            :disabled="Boolean(editingId) || saving || formLoading"
            @change="onClassChange"
          >
            <view class="picker-field between">
              <text>{{ selectedClass?.label || "请选择班级" }}</text>
              <text class="chevron">›</text>
            </view>
          </picker>
        </view>
        <view v-if="editingStudent" class="field">
          <text class="field-label">学生</text>
          <view class="picker-field">{{ editingStudent.student_name }} · {{ dormitoryText(editingStudent) }}</view>
        </view>
        <view class="field">
          <text class="field-label">周末</text>
          <picker
            :range="fridayLabels"
            :value="fridayIndex"
            :disabled="Boolean(editingId) || saving || formLoading"
            @change="onFridayChange"
          >
            <view class="picker-field between">
              <text>{{ fridayLabels[fridayIndex] }}</text>
              <text class="chevron">›</text>
            </view>
          </picker>
        </view>
        <view class="field">
          <text class="field-label">留宿日期（可多选）</text>
          <view class="stay-date-options">
            <view
              v-for="option in dateOptions"
              :key="option.value"
              class="stay-date-chip"
              :class="{ active: selectedStayDates.includes(option.value) }"
              @tap="toggleStayDate(option.value)"
            >{{ option.label }}</view>
            <view
              class="stay-date-chip whole-weekend-chip"
              :class="{ active: wholeWeekend }"
              @tap="chooseWholeWeekend"
            >{{ fullWeekendLabel }}</view>
          </view>
        </view>
        <view v-if="!editingId" class="field">
          <text class="field-label">留宿学生（已选 {{ selectedIds.length }} 人）</text>
          <view v-if="!classStudents.length" class="meta">本班暂无在住学生</view>
          <view
            v-for="item in classStudents"
            :key="item.student || item.student_id"
            class="pick-row"
            @tap="toggleStudent(item)"
          >
            <text
              class="box"
              :class="{
                on: selectedIds.includes(item.student || item.student_id),
              }"
              >{{
                selectedIds.includes(item.student || item.student_id) ? "✓" : ""
              }}</text
            >
            <view class="grow">
              <text class="name">{{ item.student_name }}</text>
              <text class="meta"
                >{{ item.student_no }} · {{ dormitoryText(item) }}</text
              >
            </view>
            <text
              v-if="registeredIds.has(item.student || item.student_id)"
              class="registered"
              >已登记</text
            >
          </view>
        </view>
        <view class="field no-margin">
          <text class="field-label">备注</text>
          <textarea
            v-model="reason"
            class="textarea"
            :disabled="saving || formLoading"
            placeholder="选填"
          />
        </view>
      </view>

      <view class="footer-actions">
        <button class="btn-ghost" :disabled="saving || formLoading" @tap="backToList">取消</button>
        <button
          class="btn-primary"
          :disabled="saving || formLoading || !selectedIds.length"
          @tap="submitRegistration"
        >
          {{
            saving
              ? "提交中…"
              : formLoading
                ? "加载中…"
                : editingId
                  ? "保存"
                  : `登记 ${selectedIds.length} 人`
          }}
        </button>
      </view>
    </template>
  </view>
</template>

<style scoped lang="scss">
.stay-page {
  padding-bottom: 48rpx;
}
.hero {
  padding: 32rpx;
  color: #fff;
  background: linear-gradient(135deg, #1769e0, #0d4ea8);
  border-radius: 28rpx;
}
.kicker,
.title,
.desc {
  display: block;
}
.kicker {
  font-size: 22rpx;
  opacity: 0.75;
}
.title {
  margin-top: 8rpx;
  font-size: 36rpx;
  font-weight: 700;
}
.desc {
  margin-top: 8rpx;
  font-size: 22rpx;
  opacity: 0.8;
}
.stay-card {
  margin-top: 16rpx;
}
.name {
  font-size: 28rpx;
  font-weight: 650;
}
.meta,
.reason {
  display: block;
  margin-top: 8rpx;
  color: #7b8798;
  font-size: 22rpx;
}
.reason {
  color: #3d4c63;
}
.actions,
.footer-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16rpx;
}
.actions {
  margin-top: 18rpx;
}
.footer-actions {
  margin-top: 24rpx;
}
.register-action {
  grid-template-columns: 1fr;
}
.actions .btn-sm,
.footer-actions button {
  width: 100%;
  margin: 0;
}
.edit-btn {
  color: #1769e0;
  background: #eaf2ff;
}
.danger-btn {
  color: #c83241;
  background: #fff0f1;
}
.pick-row {
  display: flex;
  align-items: center;
  gap: 16rpx;
  padding: 18rpx 0;
  border-bottom: 1rpx solid #eef1f5;
}
.pick-row:last-child {
  border-bottom: 0;
}
.box {
  display: flex;
  width: 36rpx;
  height: 36rpx;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  color: #fff;
  border: 2rpx solid #c5d0de;
  border-radius: 8rpx;
  font-size: 22rpx;
}
.box.on {
  background: #1769e0;
  border-color: #1769e0;
}
.registered {
  color: #14935d;
  font-size: 22rpx;
}
.stay-date-options {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
  margin-top: 12rpx;
}
.stay-date-chip {
  padding: 14rpx 18rpx;
  color: #526179;
  background: #f3f6fa;
  border: 1rpx solid #dce3ed;
  border-radius: 12rpx;
  font-size: 24rpx;
}
.stay-date-chip.active {
  color: #1769e0;
  background: #eaf2ff;
  border-color: #1769e0;
}
.no-margin {
  margin-bottom: 0;
}
</style>
