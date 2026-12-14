<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  createStudentLeave,
  listLeaveStudents,
  leaveTypeOptions,
  type LeaveStudent,
} from "@plugins/edu/miniprogram/src/api/eduStudentLeave";
import { bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { dateKey, dayCount } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";
import { hasPermission, showApiError } from "@/utils/permissions";
bootstrapStore();
const kind = ref("leave");
const blockedReason = ref("");
const showForm = ref(false);
const canViewRecords = computed(() => hasPermission("student_leave:list"));
const submitting = ref(false),
  loading = ref(false);
const leaveTypes = leaveTypeOptions.map((item) => item.label);
const leaveScopes = ["校内请假", "外出请假"];
const leaveScopeIndex = ref(1);
const leaveTypeIndex = ref(1),
  studentIndex = ref(0);
const students = ref<LeaveStudent[]>([]),
  keyword = ref("");
const canSearch = ref(false);
const loaded = ref(false);
const loadFailed = ref(false);
const student = computed(() => students.value[studentIndex.value]);
const studentMeta = computed(() => [student.value?.class_name, student.value?.student_no].filter(Boolean).join(" · "));
const studentNames = computed(() =>
  students.value.map(
    (item) => `${item.student_name} · ${item.student_no} · ${item.class_name}`,
  ),
);
const canUseInPortrait = ref(true);
const form = reactive({
  startDate: dateKey(),
  endDate: dateKey(),
  startTime: "08:00",
  endTime: "17:00",
  reason: "",
});
const days = computed(() => dayCount(form.startDate, form.endDate));
const flowText = "提交后按学校配置的审批流程办理，可在请假详情查看进度";
onLoad((options) => {
  if (!options?.kind) {
    uni.redirectTo({
      url: "/pages/apply/index",
      fail: () => { blockedReason.value = "请从请假记录进入"; },
    });
    return;
  }

  if (options?.kind === "makeup" || !hasPermission("student_leave:create")) {
    blockedReason.value = options?.kind === "makeup"
      ? "学生考勤由教师登记，无需补卡"
      : "当前账号没有请假申请权限";
    return;
  }
  uni.setNavigationBarTitle({ title: "发起学生请假" });
  showForm.value = true;
  searchStudents();
});
async function searchStudents() {
  if (loading.value) return;
  loading.value = true;
  loadFailed.value = false;
  try {
    students.value = await listLeaveStudents(keyword.value);
    if (!loaded.value) canSearch.value = students.value.some(item => item.is_homeroom);
    loaded.value = true;
    studentIndex.value = 0;
  } catch (error) {
    loadFailed.value = true;
    showApiError(error);
  } finally {
    loading.value = false;
  }
}
async function submit() {
  if (submitting.value || loading.value || loadFailed.value || blockedReason.value || !hasPermission("student_leave:create")) return;
  if (!student.value || !form.reason.trim()) {
    uni.showToast({ title: student.value ? "请填写请假事由" : "请选择学生", icon: "none" });
    return;
  }
  const from_at = `${form.startDate}T${form.startTime}:00`;
  const to_at = `${form.endDate}T${form.endTime}:00`;
  if (from_at >= to_at) {
    uni.showToast({ title: "结束时间必须晚于开始时间", icon: "none" });
    return;
  }
  submitting.value = true;
  try {
    const row = await createStudentLeave({
      student_id: student.value.id,
      leave_type_code: leaveTypeOptions[leaveTypeIndex.value]!.value,
      leave_scope_code: leaveScopeIndex.value === 0 ? "on_campus" : "off_campus",
      from_at,
      to_at,
      reason: form.reason.trim(),
      ...(student.value?.is_homeroom ? { can_use_in_portrait: canUseInPortrait.value } : {}),
    });
    uni.showToast({ title: "请假已提交审批", icon: "success" });
    uni.redirectTo({ url: `/pages/leave-detail/index?id=${row.id}` });
  } catch (error) {
    showApiError(error);
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <view v-if="blockedReason" class="page-shell form-page">
    <view class="student-card card">
      <text>{{ blockedReason }}</text>
      <navigator v-if="canViewRecords" url="/pages/apply/index" open-type="redirect">
        查看请假记录
      </navigator>
    </view>
  </view>
  <view v-else-if="showForm" class="page-shell form-page">
    <view class="student-card card">
      <view class="grow">
        <text class="field-label">请假学生</text>
        <input v-if="canSearch" v-model="keyword" class="input student-search" placeholder="搜索姓名 / 学号"
          confirm-type="search" @confirm="searchStudents" />
        <text v-if="loading" class="student-meta">正在加载…</text>
        <text v-else-if="loadFailed" class="student-meta" @tap="searchStudents">学生加载失败，点击重试</text>
        <picker v-else-if="student && (canSearch || students.length > 1)" :range="studentNames" :value="studentIndex"
          @change="studentIndex = Number($event.detail.value)">
          <view class="picker-field between">
            <view><text class="student-name">{{ student.student_name }}</text><text class="student-meta">{{ studentMeta }}</text></view>
            <text class="chevron">›</text>
          </view>
        </picker>
        <view v-else-if="student" class="student-fixed">
          <text class="student-name">{{ student.student_name }}</text><text class="student-meta">{{ studentMeta }}</text>
        </view>
        <text v-else class="student-meta">{{ canSearch && keyword.trim() ? '未找到匹配的学生' : '暂无可申请请假的学生' }}</text>
      </view>
    </view>
    <view class="form-card card">
      <template v-if="kind === 'leave'">
        <view class="field">
          <text class="field-label field-required">请假范围</text>
          <picker :range="leaveScopes" :value="leaveScopeIndex" @change="leaveScopeIndex = Number($event.detail.value)">
            <view class="picker-field between"><text>{{ leaveScopes[leaveScopeIndex] }}</text><text class="chevron">›</text></view>
          </picker>
        </view>
        <view class="field">
          <text class="field-label field-required">请假类型</text>
          <picker
            :range="leaveTypes"
            :value="leaveTypeIndex"
            @change="leaveTypeIndex = Number($event.detail.value)"
            ><view class="picker-field between"
              ><text>{{ leaveTypes[leaveTypeIndex] }}</text
              ><text class="chevron">›</text></view
            ></picker
          >
        </view>
        <view class="date-grid">
          <view class="field"
            ><text class="field-label field-required">开始日期</text
            ><picker
              mode="date"
              :value="form.startDate"
              @change="form.startDate = $event.detail.value"
              ><view class="picker-field"
                ><text>{{ form.startDate }}</text></view
              ></picker
            ></view
          >
          <view class="field"
            ><text class="field-label field-required">结束日期</text
            ><picker
              mode="date"
              :value="form.endDate"
              @change="form.endDate = $event.detail.value"
              ><view class="picker-field"
                ><text>{{ form.endDate }}</text></view
              ></picker
            ></view
          >
        </view>
        <view class="date-grid">
          <view class="field"
            ><text class="field-label field-required">开始时间</text
            ><picker
              mode="time"
              :value="form.startTime"
              @change="form.startTime = $event.detail.value"
              ><view class="picker-field"
                ><text>{{ form.startTime }}</text></view
              ></picker
            ></view
          >
          <view class="field"
            ><text class="field-label field-required">结束时间</text
            ><picker
              mode="time"
              :value="form.endTime"
              @change="form.endTime = $event.detail.value"
              ><view class="picker-field"
                ><text>{{ form.endTime }}</text></view
              ></picker
            ></view
          >
        </view>
        <view class="duration-card"
          ><view class="duration-number"
            >{{ days }}<text class="duration-unit">天</text></view
          ><view
            ><text>审批流程</text
            ><text class="flow-value">{{ flowText }}</text></view
          ></view
        >
      </template>

      <view class="field">
        <text class="field-label field-required">{{
          kind === "leave" ? "请假事由" : "补卡原因"
        }}</text>
        <textarea
          v-model="form.reason"
          class="textarea"
          maxlength="200"
          :placeholder="
            kind === 'leave'
              ? '请详细说明请假原因和返校安排'
              : '请说明未能正常打卡的原因'
          "
        />
        <text class="char-count">{{ form.reason.length }}/200</text>
      </view>
    </view>

    <view class="notice-strip"
      ><text
        >申请人身份由后端根据学生关系自动识别，请假获批后会关联对应考勤。</text
      ></view
    >
    <checkbox-group v-if="student?.is_homeroom" @change="canUseInPortrait = $event.detail.value.includes('yes')"><label><checkbox value="yes" :checked="canUseInPortrait" />纳入学生画像</label></checkbox-group>
    <button
      class="btn-primary submit pressable"
      :loading="submitting"
      :disabled="loading || loadFailed || !student || submitting"
      @click="submit"
    >
      提交{{ kind === "leave" ? "请假" : "补卡" }}申请
    </button>
  </view>
</template>

<style scoped lang="scss">
.form-page {
  padding-bottom: 55rpx;
}
.student-card {
  display: flex;
  align-items: center;
  gap: 18rpx;
}
.student-avatar,
.student-photo {
  width: 66rpx;
  height: 66rpx;
  border-radius: 20rpx;
}
.student-avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: linear-gradient(145deg, #267bea, #0f56bd);
  font-size: 27rpx;
  font-weight: 700;
}
.student-picker {
  padding: 0;
  background: transparent;
}
.student-name {
  display: block;
  font-size: 27rpx;
  font-weight: 650;
}
.student-search { margin-bottom: 12rpx; }
.student-fixed { padding: 8rpx 0; }
.student-meta {
  display: block;
  margin-top: 6rpx;
  color: #8d97a6;
  font-size: 19rpx;
}
.linked {
  padding: 7rpx 13rpx;
  color: #138b59;
  background: #e7f8ef;
  border-radius: 99rpx;
  font-size: 18rpx;
  white-space: nowrap;
}
.form-card {
  margin-top: 20rpx;
}
.date-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16rpx;
}
.duration-card {
  display: flex;
  align-items: center;
  gap: 22rpx;
  margin: -4rpx 0 28rpx;
  padding: 20rpx 23rpx;
  color: #557093;
  background: #eaf2ff;
  border-radius: 18rpx;
}
.duration-number {
  min-width: 80rpx;
  color: #1769e0;
  font-size: 39rpx;
  font-weight: 750;
}
.duration-number .duration-unit {
  margin-left: 4rpx;
  font-size: 20rpx;
}
.duration-card > view:last-child {
  display: flex;
  flex-direction: column;
  font-size: 19rpx;
}
.duration-card .flow-value {
  margin-top: 5rpx;
  color: #315578;
  font-size: 22rpx;
  font-weight: 700;
}
.flow-note {
  display: flex;
  gap: 13rpx;
  margin-bottom: 28rpx;
  padding: 19rpx 21rpx;
  color: #5b6f89;
  background: #eef5ff;
  border-radius: 17rpx;
  font-size: 20rpx;
  line-height: 1.5;
}
.flow-note > text {
  display: flex;
  width: 29rpx;
  height: 29rpx;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: #1769e0;
  border-radius: 50%;
  font-size: 17rpx;
}
.char-count {
  display: block;
  margin-top: 8rpx;
  color: #a1a9b4;
  font-size: 18rpx;
  text-align: right;
}
.upload-card {
  display: flex;
  height: 176rpx;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: #718095;
  background: #f8fafc;
  border: 2rpx dashed #cfd8e4;
  border-radius: 20rpx;
  font-size: 22rpx;
}
.upload-card .upload-hint {
  margin-top: 7rpx;
  color: #a1a9b5;
  font-size: 17rpx;
}
.upload-plus {
  margin-bottom: 6rpx;
  color: #1769e0;
  font-size: 39rpx;
}
.attachment-row {
  display: flex;
  align-items: center;
  gap: 15rpx;
  padding: 17rpx;
  background: #f6f8fb;
  border-radius: 18rpx;
  font-size: 22rpx;
}
.file-preview {
  display: flex;
  width: 62rpx;
  height: 62rpx;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: #5d86bd;
  border-radius: 13rpx;
  font-size: 17rpx;
  font-weight: 700;
}
.attachment-row .file-meta {
  display: block;
  margin-top: 5rpx;
  color: #98a1ae;
  font-size: 17rpx;
}
.remove {
  color: #dd4654;
  font-size: 20rpx;
}
.notice-strip {
  margin: 20rpx 5rpx;
  color: #929baa;
  font-size: 19rpx;
  line-height: 1.5;
}
.submit {
  margin-top: 22rpx;
}
</style>
