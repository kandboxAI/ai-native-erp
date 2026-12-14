<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  attendanceOptions,
  attendanceDetail,
  attendanceRoster,
  saveAttendance,
  type AttendanceMark,
  type AttendanceOptions,
  type AttendanceCode,
} from "@plugins/edu/miniprogram/src/api/eduStudentAttendance";
import { dateKey, timeText } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";
import { hasPermission, showApiError } from "@/utils/permissions";
const editingId = ref(""),
  sessionId = ref("");
const version = ref<string | null>(null);
const status = ref("draft"),
  loaded = ref(false),
  loading = ref(false),
  saving = ref(false);
const options = ref<AttendanceOptions>({
  classes: [],
  session_types: [],
  attendance_statuses: [],
});
const classIndex = ref(0),
  sessionIndex = ref(0);
const pickerOpen = ref(false),
  pickerKeyword = ref("");
const form = reactive({ date: dateKey(), time: timeText() });
const records = ref<AttendanceMark[]>([]);
const timeSlot = ref<string | null>(null),
  scheduleEntry = ref<string | null>(null);
type AbsenceItem = {
  student_id: string;
  student_no: string;
  student_name: string;
  kind: AttendanceCode;
  note: string;
  can_use_in_portrait: boolean;
  leave_request_id?: string | null;
};
const absences = ref<AbsenceItem[]>([]);
const attendanceClassNames = computed(() =>
  options.value.classes.map((c) => c.class_name),
);
const className = computed(
  () => attendanceClassNames.value[classIndex.value] || "暂无可登记班级",
);
const sessionTypeOptions = computed(() => options.value.session_types);
const sessionType = computed(
  () => sessionTypeOptions.value[sessionIndex.value]?.label || "请选择场次",
);
const checkedAt = computed(() => `${form.date} ${form.time}:00`);
const classSize = computed(() => records.value.length);
const absentCount = computed(() => absences.value.length);
const presentCount = computed(() => classSize.value - absentCount.value);
const absenceKindOptions = computed(() =>
  options.value.attendance_statuses.filter((item) => item.value !== "present"),
);
const kindLabels = computed(() =>
  absenceKindOptions.value.map((item) => item.label),
);
const absenceKindLabel = (code: string) =>
  absenceKindOptions.value.find((item) => item.value === code)?.label || code;
const pickerStudents = computed(() =>
  records.value
    .filter(
      (row) =>
        !absences.value.some((a) => a.student_id === row.student_id) &&
        `${row.full_name}${row.student_no}`.includes(
          pickerKeyword.value.trim(),
        ),
    )
    .map((row) => ({ ...row, student_name: row.full_name })),
);
onLoad(async (params) => {
  editingId.value = String(params?.id || "");
  try {
    options.value = await attendanceOptions();
    if (editingId.value) {
      const { session } = await attendanceDetail(editingId.value);
      if (!hasPermission("attendance:update"))
        throw new Error("当前账号没有考勤修改权限");
      if (!options.value.classes.some((c) => c.id === session.class_id))
        options.value.classes.push({
          id: session.class_id,
          class_name: session.class_name,
          class_no: "",
        });
      classIndex.value = options.value.classes.findIndex(
        (c) => c.id === session.class_id,
      );
      sessionIndex.value = Math.max(
        0,
        options.value.session_types.findIndex(
          (t) => t.value === session.session_type_code,
        ),
      );
      const [date, time] = session.checked_at.split(" ");
      form.date = date!;
      form.time = time!.slice(0, 5);
      timeSlot.value = session.time_slot_id;
      scheduleEntry.value = session.schedule_entry_id;
    } else {
      if (!hasPermission("attendance:create"))
        throw new Error("当前账号没有考勤登记权限");
      if (params?.class_id) {
        const index = options.value.classes.findIndex(c => c.id === params.class_id);
        if (index < 0) throw new Error("待办班级不在当前可登记范围内");
        classIndex.value = index;
      }
      if (params?.date) form.date = String(params.date);
    }
    await loadRoster();
  } catch (error) {
    showApiError(error);
  }
});
let requestId = 0;
async function loadRoster() {
  const current = ++requestId;
  loaded.value = false;
  loading.value = false;
  records.value = [];
  absences.value = [];
  const class_id = options.value.classes[classIndex.value]?.id;
  const session_type_code =
    options.value.session_types[sessionIndex.value]?.value;
  if (!class_id || !session_type_code) return;
  loading.value = true;
  try {
    const data = await attendanceRoster({
      class_id,
      checked_at: checkedAt.value,
      session_type_code,
      time_slot_id: timeSlot.value,
      schedule_entry_id: scheduleEntry.value,
    });
    if (current !== requestId) return;
    records.value = data.list;
    sessionId.value = data.session_id || "";
    version.value = data.updated_at;
    status.value = data.status;
    absences.value = data.list
      .filter((r) => r.attendance_status_code !== "present")
      .map((r) => ({
        student_id: r.student_id,
        student_no: r.student_no,
        student_name: r.full_name,
        kind: r.attendance_status_code,
        note: r.remark || "",
        can_use_in_portrait: r.can_use_in_portrait !== false,
        leave_request_id: r.leave_request_id,
      }));
    loaded.value = true;
  } catch (error) {
    showApiError(error);
  } finally {
    if (current === requestId) loading.value = false;
  }
}
function onClassChange(event: { detail: { value: string } }) {
  classIndex.value = Number(event.detail.value);
  loadRoster();
}
function onDateChange(event: { detail: { value: string } }) {
  form.date = event.detail.value;
  loadRoster();
}
function onTimeChange(event: { detail: { value: string } }) {
  form.time = event.detail.value;
  loadRoster();
}
function onSessionChange(event: { detail: { value: string } }) {
  sessionIndex.value = Number(event.detail.value);
  loadRoster();
}
function togglePicker() {
  pickerOpen.value = !pickerOpen.value;
}
function closePicker() {
  pickerOpen.value = false;
}
function addAbsence(student: AttendanceMark) {
  if (absences.value.some((row) => row.student_id === student.student_id))
    return;
  absences.value.push({
    student_id: student.student_id,
    student_no: student.student_no,
    student_name: student.full_name,
    kind: "absent",
    note: "",
    can_use_in_portrait: student.can_use_in_portrait !== false,
  });
  pickerKeyword.value = "";
  pickerOpen.value = false;
}
function removeAbsence(index: number) {
  if (!absences.value[index]?.leave_request_id) absences.value.splice(index, 1);
}
function onKindChange(index: number, event: { detail: { value: string } }) {
  const row = absences.value[index];
  const kind = absenceKindOptions.value[Number(event.detail.value)]?.value;
  if (!row || !kind || row.leave_request_id) return;
  if (kind === "on_leave") {
    uni.showToast({ title: "请假状态由获批请假单自动关联", icon: "none" });
    return;
  }
  row.kind = kind;
}
function kindIndex(kind: string) {
  return Math.max(
    0,
    absenceKindOptions.value.findIndex((item) => item.value === kind),
  );
}
async function persist(nextStatus: "draft" | "confirmed") {
  if (saving.value || loading.value || !loaded.value) return;
  if (!records.value.length) {
    uni.showToast({ title: "该日期班级没有可登记学生", icon: "none" });
    return;
  }
  if (
    !hasPermission(sessionId.value ? "attendance:update" : "attendance:create")
  ) {
    uni.showToast({ title: "当前账号无此考勤的保存权限", icon: "none" });
    return;
  }
  saving.value = true;
  try {
    await saveAttendance({
      session_id: sessionId.value || null,
      class_id: options.value.classes[classIndex.value]!.id,
      checked_at: checkedAt.value,
      session_type_code: options.value.session_types[sessionIndex.value]!.value,
      time_slot_id: timeSlot.value,
      schedule_entry_id: scheduleEntry.value,
      expected_updated_at: version.value,
      status: nextStatus,
      records: records.value.map((row) => {
        const abnormal = absences.value.find(
          (a) => a.student_id === row.student_id,
        );
        return {
          student_id: row.student_id,
          attendance_status_code: abnormal?.kind || "present",
          remark: abnormal?.note || row.remark,
          can_use_in_portrait: abnormal ? abnormal.can_use_in_portrait : true,
        };
      }),
    });
    uni.showToast({
      title: nextStatus === "draft" ? "草稿已保存" : "考勤已确认",
      icon: "success",
    });
    uni.navigateBack();
  } catch (error) {
    showApiError(error);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <view class="page-shell form-page">
    <view v-if="pickerOpen" class="select-mask" @tap="closePicker" />
    <view class="card">
      <view class="field">
        <text class="field-label field-required">班级</text>
        <picker
          :disabled="!!editingId"
          :range="attendanceClassNames"
          :value="classIndex"
          @change="onClassChange"
        >
          <view class="picker-field between"
            ><text>{{ className }}（{{ classSize }}人）</text
            ><text class="chevron">›</text></view
          >
        </picker>
      </view>
      <view class="date-grid">
        <view class="field">
          <text class="field-label field-required">登记日期</text>
          <picker
            :disabled="!!editingId"
            mode="date"
            :value="form.date"
            @change="onDateChange"
          >
            <view class="picker-field"
              ><text>{{ form.date }}</text></view
            >
          </picker>
        </view>
        <view class="field">
          <text class="field-label field-required">登记时间</text>
          <picker
            :disabled="!!editingId"
            mode="time"
            :value="form.time"
            @change="onTimeChange"
          >
            <view class="picker-field"
              ><text>{{ form.time }}</text></view
            >
          </picker>
        </view>
      </view>
      <view class="field">
        <text class="field-label field-required">场次</text>
        <picker
          :disabled="!!editingId"
          :range="sessionTypeOptions.map((item) => item.label)"
          :value="sessionIndex"
          @change="onSessionChange"
        >
          <view class="picker-field between"
            ><text>{{ sessionType }}</text
            ><text class="chevron">›</text></view
          >
        </picker>
      </view>
    </view>

    <view class="stats">
      <view class="stat">
        <text>班级人数</text>
        <text class="stat-num">{{ classSize }}</text>
      </view>
      <view class="stat">
        <text>出勤人数</text>
        <text class="stat-num green">{{ presentCount }}</text>
      </view>
      <view class="stat">
        <text>异常 / 请假</text>
        <text class="stat-num red">{{ absentCount }}</text>
      </view>
    </view>

    <view class="card">
      <text class="title-md">异常及请假名单</text>
      <text class="hint"
        >未列出即视为出勤，获批请假自动关联并锁定；草稿不计入正式统计。</text
      >
      <view class="select-wrap">
        <view class="picker-field between select-field">
          <input
            v-model="pickerKeyword"
            class="select-input"
            placeholder="搜索姓名 / 学号"
            confirm-type="search"
            @focus="pickerOpen = true"
            @input="pickerOpen = true"
          />
          <text class="chevron" @tap.stop="togglePicker">{{
            pickerOpen ? "▴" : "▾"
          }}</text>
        </view>
        <view v-if="pickerOpen" class="select-dropdown" @tap.stop>
          <view
            v-for="student in pickerStudents"
            :key="student.student_no"
            class="select-option pressable"
            @tap="addAbsence(student)"
          >
            {{ student.student_name }}（{{ student.student_no }}）
          </view>
          <view v-if="!pickerStudents.length" class="select-empty"
            >没有可选学生</view
          >
        </view>
      </view>

      <view v-if="absences.length" class="absence-list">
        <view
          v-for="(item, index) in absences"
          :key="item.student_no"
          class="absence"
        >
          <view class="row between">
            <view>
              <text class="s-name">{{ item.student_name }}</text>
              <text class="s-meta">{{ item.student_no }}</text>
            </view>
            <text
              v-if="!item.leave_request_id"
              class="remove"
              @tap="removeAbsence(index)"
              >移除</text
            >
          </view>
          <picker
            :disabled="!!item.leave_request_id"
            :range="kindLabels"
            :value="kindIndex(item.kind)"
            @change="onKindChange(index, $event)"
          >
            <view class="picker-field between kind-field">
              <text>{{ absenceKindLabel(item.kind) }}</text>
              <text class="chevron">›</text>
            </view>
          </picker>
          <input
            v-model="item.note"
            class="input note-input"
            placeholder="备注（可选）"
          />
          <checkbox-group
            class="portrait-option"
            @change="item.can_use_in_portrait = $event.detail.value.includes('yes')"
          >
            <label class="portrait-label">
              <checkbox value="yes" :checked="item.can_use_in_portrait" color="#1769e0" />
              <text>纳入学生画像</text>
            </label>
          </checkbox-group>
        </view>
      </view>
      <view v-else class="empty-state compact">
        <text>本场次暂无异常，保存后将记录全员出勤</text>
      </view>
    </view>

    <view class="actions">
      <button
        v-if="status !== 'confirmed'"
        class="btn-ghost"
        :disabled="saving || loading || !loaded"
        @tap="persist('draft')"
      >
        保存草稿
      </button>
      <button
        class="btn-primary"
        :disabled="loading || !loaded"
        :loading="saving"
        @tap="persist('confirmed')"
      >
        保存并确认
      </button>
    </view>
  </view>
</template>

<style scoped lang="scss">
.form-page {
  padding-bottom: 48rpx;
}
.portrait-option {
  margin-top: 18rpx;
}
.portrait-label {
  display: flex;
  align-items: center;
  gap: 8rpx;
  min-height: 56rpx;
  font-size: 26rpx;
  color: #52657e;
}
.date-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16rpx;
}
.stats {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12rpx;
  margin: 18rpx 0;
}
.stat {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 22rpx 8rpx;
  background: #fff;
  border-radius: 20rpx;
  color: #7a8698;
  font-size: 20rpx;
}
.stat-num {
  margin-top: 8rpx;
  color: #1769e0;
  font-size: 36rpx;
  font-weight: 750;
}
.stat-num.green {
  color: #14935d;
}
.stat-num.red {
  color: #c83241;
}
.hint {
  display: block;
  margin-top: 6rpx;
  color: #7a8698;
  font-size: 20rpx;
  line-height: 1.4;
}
.select-mask {
  position: fixed;
  inset: 0;
  z-index: 20;
}
.select-wrap {
  position: relative;
  z-index: 21;
  margin-top: 18rpx;
}
.select-field {
  background: #f6f8fb;
}
.select-input {
  flex: 1;
  width: 0;
  height: 84rpx;
  font-size: 28rpx;
  background: transparent;
  border: none;
}
.select-dropdown {
  position: absolute;
  top: calc(100% + 8rpx);
  right: 0;
  left: 0;
  z-index: 22;
  max-height: 360rpx;
  overflow: auto;
  padding: 8rpx 0;
  background: #fff;
  border-radius: 18rpx;
  box-shadow: 0 12rpx 40rpx rgba(22, 58, 105, 0.16);
}
.select-option {
  padding: 20rpx 24rpx;
  color: #24344c;
  font-size: 28rpx;
  text-align: center;
}
.select-option:first-child {
  color: #1769e0;
}
.select-option:active {
  color: #1769e0;
  background: #f3f8ff;
}
.select-empty {
  padding: 28rpx 24rpx;
  color: #8b96a5;
  font-size: 24rpx;
  text-align: center;
}
.absence-list {
  margin-top: 18rpx;
}
.absence {
  padding: 18rpx 0;
  border-top: 1rpx solid #eef1f5;
}
.s-name {
  display: block;
  font-size: 27rpx;
  font-weight: 650;
}
.s-meta {
  display: block;
  margin-top: 4rpx;
  color: #8b96a5;
  font-size: 20rpx;
}
.remove {
  color: #c83241;
  font-size: 22rpx;
}
.kind-field {
  margin-top: 12rpx;
  height: 72rpx;
}
.note-input {
  margin-top: 12rpx;
}
.compact {
  padding: 36rpx 8rpx;
  font-size: 22rpx;
}
.actions {
  display: grid;
  grid-template-columns: 1fr 1.3fr;
  gap: 16rpx;
  margin-top: 28rpx;
}
</style>
