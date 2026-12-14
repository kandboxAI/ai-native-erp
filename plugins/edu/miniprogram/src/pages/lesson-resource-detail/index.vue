<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { hasPermission, showApiError } from "@/utils/permissions";
import { formatLocalDateTime } from "@/utils/dateTime";
import RepairImagePicker from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/RepairImagePicker.vue";
import type { RepairUploadItem } from "@plugins/edu/miniprogram/src/api/eduRepairOrder";
import {
  resourceContext,
  resourceWorkspace,
  resourceLessonOptions,
  confirmLessonResources,
  confirmationItems,
  reportLessonFault,
  progressUrl,
  checkLabels,
  faultLabels,
  resourceSessionKey,
  type ResourceLesson,
  type ResourceOptions,
  type LessonRef,
  type CourseFault,
} from "@plugins/edu/miniprogram/src/api/eduLessonResources";
const lesson = ref<ResourceLesson | null>(null),
  options = ref<ResourceOptions | null>(null);
const loading = ref(false),
  saving = ref(false),
  error = ref("");
const counts = ref<Record<string, string>>({}),
  note = ref("");
const detailsExpanded = ref(true),
  showProgress = ref(false);
const showFault = ref(false),
  photos = ref<RepairUploadItem[]>([]);
const fault = reactive({
  device_id: "",
  fault_type_code: "",
  description: "",
  contact_name: "",
  contact_phone: "",
});
let day = "",
  key = "",
  entryId = "",
  classId = "",
  org = "",
  sequence = 0,
  refreshOnReturn = false;
const canConfirm = computed(
  () =>
    Boolean(lesson.value?.can_confirm) &&
    hasPermission("education:lab:confirm"),
);
const canReport = computed(
  () =>
    Boolean(lesson.value?.can_report_fault) &&
    hasPermission("education:lab:fault"),
);
const selectedDevice = computed(() =>
  options.value?.devices.find((row) => row.id === fault.device_id),
);
const selectedFaultType = computed(() =>
  options.value?.fault_types.find((row) => row.value === fault.fault_type_code),
);
const uploadsBusy = computed(() =>
  photos.value.some(
    (row) => row.status === "pending" || row.status === "uploading",
  ),
);
const completedCount = computed(
  () =>
    lesson.value?.assessment.quantities.filter((item) =>
      Boolean(counts.value[item.requirement_id]?.trim()),
    ).length || 0,
);
function lessonRef(): LessonRef {
  return { org_id: org, day, occurrence_key: lesson.value!.occurrence_key };
}
function deviceName(id?: string) {
  const row = options.value?.devices.find((item) => item.id === id);
  return row?.label || row?.machine_no || row?.asset_no || "原指定机器";
}
function typeName(code: string) {
  return (
    options.value?.device_types.find((row) => row.value === code)?.label || code
  );
}
async function load() {
  const request = ++sequence,
    actor = resourceSessionKey();
  lesson.value = null;
  options.value = null;
  error.value = "";
  loading.value = true;
  counts.value = {};
  note.value = "";
  showFault.value = false;
  showProgress.value = false;
  photos.value = [];
  try {
    if (!hasPermission("education:lab:confirm"))
      throw new Error("暂无课程资源确认权限");
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || (!key && !entryId))
      throw new Error("课次信息不完整，请从课表或课程资源保障重新进入");
    const context = await resourceContext();
    const workspace = await resourceWorkspace(context.org_id, day);
    const matches = workspace.lessons.filter((row) =>
      key
        ? row.occurrence_key === key
        : row.entry_id === entryId && (!classId || row.class_id === classId),
    );
    if (matches.length !== 1)
      throw new Error(
        "本课次未配置实训资源、已调整或不属于本人，请返回刷新课表",
      );
    const current = matches[0]!;
    const result = await resourceLessonOptions({
      org_id: context.org_id,
      day,
      occurrence_key: current.occurrence_key,
    });
    if (request !== sequence || actor !== resourceSessionKey()) return;
    org = context.org_id;
    lesson.value = current;
    options.value = result;
    Object.assign(fault, {
      device_id: "",
      fault_type_code: result.fault_types[0]?.value || "",
      description: "",
      ...result.contact,
    });
  } catch (reason) {
    if (request === sequence)
      error.value = reason instanceof Error ? reason.message : "课程加载失败";
  } finally {
    if (request === sequence) loading.value = false;
  }
}
async function submitCheck() {
  const row = lesson.value;
  const actor = resourceSessionKey();
  if (!row || !canConfirm.value || saving.value) return;
  try {
    const quantities = confirmationItems(row, counts.value, note.value);
    if (!row.booking_id)
      throw new Error("课程设备需求尚未明确，请联系教务配置");
    saving.value = true;
    await confirmLessonResources({
      ...lessonRef(),
      booking_id: row.booking_id,
      expected_version_no: row.version_no,
      expected_lesson_token: row.lesson_token,
      quantities,
      note: note.value.trim(),
    });
    if (actor !== resourceSessionKey()) return;
    await load();
    uni.showToast({ title: "课前确认已记录", icon: "success" });
  } catch (reason) {
    showApiError(reason, "确认失败，请刷新核对后重试");
  } finally {
    saving.value = false;
  }
}
async function submitFault() {
  const actor = resourceSessionKey();
  if (!lesson.value || !canReport.value || saving.value) return;
  try {
    if (
      !selectedDevice.value ||
      !fault.fault_type_code ||
      !fault.description.trim() ||
      !fault.contact_name.trim() ||
      !fault.contact_phone.trim()
    )
      throw new Error("请填写故障设备、故障描述和联系方式");
    if (
      !photos.value.length ||
      photos.value.some((row) => row.status !== "ready" || !row.attachment?.id)
    )
      throw new Error("请上传 1～6 张现场照片，并等待上传完成");
    saving.value = true;
    const result = await reportLessonFault({
      ...fault,
      description: fault.description.trim(),
      contact_name: fault.contact_name.trim(),
      contact_phone: fault.contact_phone.trim(),
      lab_id: lesson.value.lab_id,
      image_file_ids: photos.value.map((row) => row.attachment!.id),
      lesson_ref: lessonRef(),
    });
    if (actor !== resourceSessionKey()) return;
    photos.value = [];
    await load();
    uni.showModal({
      title: "报障成功",
      content: `后勤工单：${result.repair_order_no}。可在本课程或“我的课程报障”查看进度。`,
      showCancel: false,
    });
  } catch (reason) {
    showApiError(reason, "报障失败");
  } finally {
    saving.value = false;
  }
}
watch(resourceSessionKey, () => {
  ++sequence;
  lesson.value = null;
  options.value = null;
  photos.value = [];
  counts.value = {};
  note.value = "";
  loading.value = false;
  showFault.value = false;
  showProgress.value = false;
  detailsExpanded.value = true;
});
function toggleSupport(module: "fault" | "progress") {
  if (saving.value || uploadsBusy.value) return;
  if (module === "fault") {
    if (!canReport.value) return;
    showFault.value = !showFault.value;
    showProgress.value = false;
  } else {
    showProgress.value = !showProgress.value;
    showFault.value = false;
  }
}
function openProgress(row: CourseFault) {
  if (row.can_view_progress) {
    refreshOnReturn = true;
    uni.navigateTo({
      url: progressUrl({
        id: row.id,
        lesson_ref: row.lesson_ref || lessonRef(),
      }),
    });
  }
}
function chooseDevice(event: any) {
  fault.device_id =
    options.value?.devices[Number(event.detail.value)]?.id || "";
}
function chooseType(event: any) {
  fault.fault_type_code =
    options.value?.fault_types[Number(event.detail.value)]?.value || "";
}
onLoad((query) => {
  day = String(query?.day || "");
  key = String(query?.occurrence_key || "");
  entryId = String(query?.entry_id || "");
  classId = String(query?.class_id || "");
});
onShow(() => {
  if (!lesson.value || refreshOnReturn) {
    refreshOnReturn = false;
    void load();
  }
});
</script>
<template>
  <view class="page resource-detail-page">
    <view v-if="loading" class="state">加载课程资源中…</view>
    <view v-else-if="error" class="state error" @tap="load">
      {{ error }}，点击重试
    </view>
    <template v-else-if="lesson && options">
      <view class="card summary">
        <view class="summary-heading">
          <text class="title">{{ lesson.course_name }}</text>
          <text class="status" :class="lesson.check_status">
            {{ checkLabels[lesson.check_status] || lesson.check_status }}
          </text>
        </view>
        <text class="course-brief"
          >{{ lesson.class_name }} · {{ lesson.room_name }}</text
        >
        <button
          class="details-toggle"
          :aria-expanded="detailsExpanded"
          @tap="detailsExpanded = !detailsExpanded"
        >
          <text>课程与设备资料</text>
          <text class="section-caption"
            >{{ lesson.assessment.quantities.length }} 项设备需求</text
          >
          <view
            class="chevron"
            :class="{ expanded: detailsExpanded }"
            aria-hidden="true"
          />
        </button>
        <view v-show="detailsExpanded" class="details-body">
          <view class="schedule-row">
            <view>
              <text class="schedule-label">上课日期</text>
              <text class="schedule-value">{{
                formatLocalDateTime(lesson.starts_at).slice(0, 10)
              }}</text>
            </view>
            <view>
              <text class="schedule-label">上课时间</text>
              <text class="schedule-value"
                >{{ formatLocalDateTime(lesson.starts_at).slice(11) }}–{{
                  formatLocalDateTime(lesson.ends_at).slice(11)
                }}</text
              >
            </view>
          </view>
          <view
            v-for="item in lesson.assessment.quantities"
            :key="item.requirement_id"
            class="resource-info"
          >
            <view class="between">
              <text class="name">{{ typeName(item.device_type_code) }}</text>
              <text class="tag" :class="{ named: item.device_id }">{{
                item.device_id ? "指定机器预留" : "按类型和数量预留"
              }}</text>
            </view>
            <text v-if="item.device_id" class="device-name">{{
              deviceName(item.device_id)
            }}</text>
            <view class="resource-stats">
              <view class="resource-stat"
                ><text class="stat-label">课程需要</text
                ><text class="stat-value"
                  >{{ item.required_quantity }}
                  <text class="stat-unit">台</text></text
                ></view
              >
              <view class="resource-stat"
                ><text class="stat-label">系统参考</text
                ><text class="stat-value reference"
                  >{{ item.available_quantity }}
                  <text class="stat-unit">台</text></text
                ></view
              >
            </view>
            <text class="source"
              >来源：{{ lesson.room_name }}的{{
                typeName(item.device_type_code)
              }}台账{{ item.device_id ? "" : " · 不固定机器编号" }}</text
            >
          </view>
          <text v-if="!lesson.assessment.quantities.length" class="hint"
            >本课次尚无设备需求；是否已明确无需设备以教务配置为准。</text
          >
        </view>
      </view>

      <view class="card confirmation-card">
        <view class="confirmation-header">
          <view class="section-heading">
            <text class="section">现场确认表</text>
            <text v-if="canConfirm" class="completion-count"
              >已填 {{ completedCount }} /
              {{ lesson.assessment.quantities.length }} 项</text
            >
          </view>
          <text class="hint"
            >请现场核实后填写，系统数量仅供参考。按类型数量不含指定机器，两种需求需合计。</text
          >
        </view>
        <view class="confirmation-body">
          <view v-if="lesson.assessment.issues.length" class="issues">
            <text
              v-for="issue in lesson.assessment.issues"
              :key="issue"
              class="issue"
              >{{ issue }}</text
            >
          </view>
          <template v-if="canConfirm">
            <view
              v-for="item in lesson.assessment.quantities"
              :key="item.requirement_id"
              class="confirmation-field"
            >
              <view class="field-heading">
                <text class="input-name"
                  >{{ typeName(item.device_type_code) }} ·
                  {{ item.device_id ? "指定机器" : "按类型预留" }}</text
                >
                <text class="required-label">必填</text>
              </view>
              <template v-if="item.device_id">
                <text class="field-device">{{
                  deviceName(item.device_id)
                }}</text>
                <view
                  class="availability"
                  role="group"
                  :aria-label="deviceName(item.device_id) + '现场可用情况'"
                >
                  <button
                    class="availability-choice"
                    :class="{ selected: counts[item.requirement_id] === '1' }"
                    :aria-pressed="counts[item.requirement_id] === '1'"
                    :disabled="saving"
                    @tap="counts[item.requirement_id] = '1'"
                  >
                    可用 · 1 台
                  </button>
                  <button
                    class="availability-choice"
                    :class="{ selected: counts[item.requirement_id] === '0' }"
                    :aria-pressed="counts[item.requirement_id] === '0'"
                    :disabled="saving"
                    @tap="counts[item.requirement_id] = '0'"
                  >
                    不可用 · 0 台
                  </button>
                </view>
              </template>
              <template v-else>
                <text class="field-hint">现场实际可用数量</text>
                <view class="quantity">
                  <input
                    v-model="counts[item.requirement_id]"
                    type="number"
                    :maxlength="5"
                    placeholder="填写实际可用台数"
                    placeholder-style="color:#98a6b8;font-size:14px;font-weight:400"
                    :aria-label="
                      typeName(item.device_type_code) + '按类型预留现场可用台数'
                    "
                    :disabled="saving"
                  />
                  <text class="quantity-unit">台</text>
                </view>
              </template>
            </view>
            <view class="confirmation-field site-field">
              <view class="field-heading"
                ><text class="field-label">现场情况</text
                ><text class="field-hint">资源异常时必填</text></view
              >
              <textarea
                class="site-note"
                v-model="note"
                :maxlength="2000"
                placeholder="如无法开机、数量不足，请说明现场情况"
                :disabled="saving"
              />
              <text class="text-counter">{{ note.length }}/2000</text>
            </view>
            <button
              class="primary confirm-button"
              :loading="saving"
              :disabled="saving || uploadsBusy"
              @tap="submitCheck"
            >
              提交课前确认
            </button>
          </template>
          <text v-else class="hint"
            >当前课次不能再次确认，请检查上课时间或联系教务明确设备需求。</text
          >
        </view>
      </view>

      <view class="card support-card">
        <text class="section">故障与维修</text>
        <text class="hint"
          >异常确认不会自动创建维修工单。发现具体机器故障，请另行拍照上报。</text
        >
        <view class="support-actions">
          <button
            class="support-action report-toggle"
            :class="{ active: showFault }"
            :aria-expanded="showFault"
            :disabled="!canReport || saving || uploadsBusy"
            @tap="toggleSupport('fault')"
          >
            <text class="entry-name">上报故障</text
            ><text class="entry-note">选择机器 · 拍照报修</text>
          </button>
          <button
            class="support-action progress-toggle"
            :class="{ active: showProgress }"
            :aria-expanded="showProgress"
            :disabled="saving || uploadsBusy"
            @tap="toggleSupport('progress')"
          >
            <text class="entry-name">查看维修进度</text
            ><text class="entry-note">{{
              lesson.faults.length
                ? lesson.faults.length + " 单关联维修记录"
                : "暂无关联维修记录"
            }}</text>
          </button>
        </view>
        <text v-if="!canReport" class="hint"
          >当前无故障上报权限，请联系管理员核对“上报与处置实训室故障”授权。</text
        >
      </view>

      <view v-show="showProgress" class="card progress-card">
        <view class="section-heading"
          ><text class="section">关联维修进度</text
          ><button
            class="text-action"
            :disabled="saving || uploadsBusy"
            @tap="showProgress = false"
          >
            收起
          </button></view
        >
        <view
          v-for="row in lesson.faults"
          :key="row.id"
          class="fault-link"
          @tap="openProgress(row)"
        >
          <view class="fault-info"
            ><text class="fault-number">{{ row.fault_no }}</text
            ><text class="fault-status">{{
              faultLabels[row.status_code] || row.status_code
            }}</text></view
          >
          <text class="link">{{
            row.can_view_progress ? "查看维修进度 →" : "已报障，仅显示影响摘要"
          }}</text>
        </view>
        <text v-if="!lesson.faults.length" class="hint"
          >本课程暂无关联维修记录。</text
        >
      </view>

      <!-- 切换模块保留图片组件，避免释放尚未提交的临时附件。 -->
      <view v-if="canReport" v-show="showFault" class="card report-card">
        <view class="section-heading"
          ><text class="section">现场故障上报</text
          ><button
            class="text-action"
            :disabled="saving || uploadsBusy"
            @tap="showFault = false"
          >
            收起
          </button></view
        >
        <view class="report-form">
          <view class="form-field"
            ><text class="field-label required">故障设备</text>
            <picker
              :range="options.devices"
              range-key="label"
              :disabled="saving"
              @change="chooseDevice"
              ><view class="picker"
                ><text :class="{ placeholder: !selectedDevice }">{{
                  selectedDevice?.label || "选择本场地的故障机器"
                }}</text
                ><view class="chevron" aria-hidden="true" /></view
            ></picker>
          </view>
          <view class="form-field"
            ><text class="field-label required">故障类型</text>
            <picker
              :range="options.fault_types"
              range-key="label"
              :disabled="saving"
              @change="chooseType"
              ><view class="picker"
                ><text :class="{ placeholder: !selectedFaultType }">{{
                  selectedFaultType?.label || "选择故障类型"
                }}</text
                ><view class="chevron" aria-hidden="true" /></view
            ></picker>
          </view>
          <view class="form-field"
            ><text class="field-label required">故障描述</text
            ><textarea
              v-model="fault.description"
              :maxlength="2000"
              :disabled="saving"
              placeholder="描述故障现象，如无法开机或黑屏"
            /><text class="text-counter"
              >{{ fault.description.length }}/2000</text
            ></view
          >
          <view class="form-field"
            ><text class="field-label required">联系人</text
            ><input
              v-model="fault.contact_name"
              :maxlength="128"
              :disabled="saving"
              placeholder="填写现场联系人"
          /></view>
          <view class="form-field"
            ><text class="field-label required">联系电话</text
            ><input
              v-model="fault.contact_phone"
              :maxlength="64"
              :disabled="saving"
              placeholder="填写联系电话"
          /></view>
          <view class="photo-field"
            ><RepairImagePicker
              v-model="photos"
              scene="repair_report"
              title="现场照片（1～6 张）"
              required
              :max="6"
              :disabled="saving"
          /></view>
          <button
            class="primary"
            :loading="saving"
            :disabled="saving || uploadsBusy"
            @tap="submitFault"
          >
            提交报修
          </button>
        </view>
      </view>
    </template>
  </view>
</template>
<style scoped lang="scss">
.page {
  padding: 26rpx 24rpx calc(36rpx + env(safe-area-inset-bottom));
  background: #f3f6fb;
  min-height: 100vh;
  box-sizing: border-box;
}
.card {
  margin-bottom: 24rpx;
  padding: 26rpx;
  background: #fff;
  border: 1rpx solid #e6edf6;
  border-radius: 20rpx;
}
.summary-heading,
.section-heading,
.field-heading,
.between {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12rpx;
}
.summary-heading {
  align-items: flex-start;
}
.title {
  flex: 1;
  min-width: 140px;
  color: #183456;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.course-brief {
  display: block;
  margin-top: 12rpx;
  font-size: 12px;
  line-height: 1.7;
  color: #73839a;
  overflow-wrap: anywhere;
}
.status {
  flex-shrink: 0;
  padding: 6rpx 12rpx;
  border-radius: 8rpx;
  background: #edf4ff;
  color: #1769d2;
  font-size: 11px;
  line-height: 1.6;
}
.status.ready {
  color: #238367;
  background: #edf8f3;
}
.status.shortage,
.issues {
  color: #bf5b17;
  background: #fff4e9;
}
.section {
  color: #223b59;
  font-size: 16px;
  font-weight: 600;
}
.section-caption,
.field-hint {
  color: #8795a7;
  font-size: 12px;
  line-height: 1.6;
}
.details-toggle {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12rpx;
  width: 100%;
  min-height: 44px;
  margin: 20rpx 0 0;
  padding: 12rpx 0 0;
  border-top: 1rpx solid #edf1f7;
  border-radius: 0;
  background: transparent;
  color: #43546b;
  font-size: 13px;
  line-height: 1.5;
  text-align: left;
}
.details-toggle > text:first-child {
  flex: 1;
}
.chevron {
  flex-shrink: 0;
  width: 6px;
  height: 6px;
  margin: -3px 4px 0;
  border-right: 1.5px solid #8795a7;
  border-bottom: 1.5px solid #8795a7;
  transform: rotate(45deg);
}
.chevron.expanded {
  margin-top: 3px;
  transform: rotate(225deg);
}
.schedule-row {
  display: flex;
  flex-wrap: wrap;
  gap: 16rpx;
  padding: 16rpx 0 22rpx;
}
.schedule-row > view {
  flex: 1;
  min-width: 110px;
}
.schedule-label,
.schedule-value {
  display: block;
}
.schedule-label {
  color: #8795a7;
  font-size: 12px;
}
.schedule-value {
  margin-top: 8rpx;
  color: #3d5879;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
}
.resource-info {
  padding: 22rpx 0;
  border-top: 1rpx solid #edf1f7;
}
.resource-info:last-child {
  padding-bottom: 0;
}
.name {
  color: #263c58;
  font-size: 14px;
  font-weight: 600;
}
.tag {
  max-width: 100%;
  box-sizing: border-box;
  padding: 6rpx 10rpx;
  border-radius: 7rpx;
  background: #f0f5fb;
  color: #627fa0;
  font-size: 11px;
  line-height: 1.5;
}
.tag.named {
  color: #7863ad;
  background: #f4f0fb;
}
.device-name {
  display: block;
  margin-top: 12rpx;
  color: #62758e;
  font-size: 12px;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.resource-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx 32rpx;
  margin-top: 16rpx;
}
.resource-stat {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 10rpx;
}
.stat-label {
  color: #8795a7;
  font-size: 12px;
}
.stat-value {
  color: #263c58;
  font-size: 17px;
  font-weight: 600;
}
.stat-value.reference {
  color: #73839a;
  font-size: 15px;
  font-weight: 400;
}
.stat-unit {
  font-size: 12px;
  font-weight: 400;
}
.source,
.hint {
  display: block;
  margin-top: 12rpx;
  color: #73839a;
  font-size: 12px;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.confirmation-card {
  padding: 0;
  overflow: hidden;
  border-color: #cadcf5;
}
.confirmation-header {
  padding: 26rpx;
  background: #edf4ff;
}
.confirmation-header .hint {
  color: #627fa0;
}
.completion-count {
  color: #627fa0;
  font-size: 12px;
}
.confirmation-body {
  padding: 26rpx;
}
.confirmation-field + .confirmation-field {
  margin-top: 28rpx;
  padding-top: 28rpx;
  border-top: 1rpx solid #edf1f7;
}
.field-heading {
  align-items: baseline;
  margin-bottom: 14rpx;
}
.input-name {
  flex: 1;
  min-width: 0;
  color: #263c58;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.required-label {
  flex-shrink: 0;
  color: #627fa0;
  font-size: 11px;
}
.field-device {
  display: block;
  margin-bottom: 18rpx;
  color: #73839a;
  font-size: 13px;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.quantity {
  display: flex;
  align-items: center;
  gap: 16rpx;
  width: 100%;
  min-height: 48px;
  box-sizing: border-box;
  margin-top: 16rpx;
  padding: 0 14px;
  border: 1rpx solid #a9c5eb;
  border-radius: 12rpx;
  background: #fff;
}
.quantity input {
  flex: 1;
  width: 0;
  min-width: 0;
  height: 48px;
  min-height: 48px;
  padding: 0;
  border: 0;
  background: transparent;
  color: #263c58;
  font-size: 18px;
  font-weight: 600;
  text-align: center;
}
.quantity-unit {
  flex-shrink: 0;
  color: #8795a7;
  font-size: 13px;
}
.availability {
  display: flex;
  gap: 16rpx;
}
.availability-choice {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 1;
  min-width: 0;
  min-height: 48px;
  margin: 0;
  padding: 10px 6px;
  box-sizing: border-box;
  border: 1rpx solid #dce4ef;
  border-radius: 12rpx;
  background: #fff;
  color: #62758e;
  font-size: 13px;
  line-height: 1.5;
}
.availability-choice.selected {
  border-color: #1769d2;
  color: #1769d2;
  background: #f2f7ff;
  box-shadow: inset 0 0 0 1rpx #1769d2;
}
.field-label {
  display: block;
  color: #43546b;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.6;
}
.required::after {
  color: #cf6458;
  content: " *";
}
.picker,
input,
textarea {
  box-sizing: border-box;
  padding: 12px;
  min-height: 44px;
  border: 1rpx solid #dce4ef;
  border-radius: 12rpx;
  background: #f8fafc;
  color: #263c58;
  font-size: 14px;
}
.picker,
input {
  line-height: 20px;
  height: auto;
}
.picker {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
}
.picker text {
  min-width: 0;
  overflow-wrap: anywhere;
}
.placeholder {
  color: #a1adbc;
}
textarea {
  width: 100%;
  height: 110px;
  line-height: 1.6;
}
.text-counter {
  display: block;
  margin-top: 10rpx;
  text-align: right;
  color: #8795a7;
  font-size: 11px;
}
.primary {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 48px;
  box-sizing: border-box;
  margin: 28rpx 0 0;
  padding: 8px 16px;
  border-radius: 12rpx;
  background: #1769d2;
  color: #fff;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.5;
}
button::after {
  border: 0;
}
button[disabled] {
  opacity: 0.55;
}
.support-actions {
  display: flex;
  gap: 18rpx;
  margin-top: 24rpx;
}
.support-action {
  display: flex;
  align-items: flex-start;
  justify-content: center;
  flex-direction: column;
  gap: 8rpx;
  flex: 1;
  min-width: 0;
  min-height: 76px;
  margin: 0;
  padding: 18rpx;
  box-sizing: border-box;
  border: 1rpx solid #e1e9f4;
  border-radius: 14rpx;
  background: #f5f8fc;
  text-align: left;
  line-height: 1.5;
}
.support-action.active {
  border-color: #a9c5eb;
  background: #edf4ff;
}
.entry-name {
  color: #1769d2;
  font-size: 14px;
  font-weight: 600;
}
.entry-note {
  color: #8795a7;
  font-size: 11px;
  white-space: normal;
}
.text-action {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 52px;
  min-height: 44px;
  margin: 0;
  padding: 0 8px;
  border-radius: 10rpx;
  color: #627fa0;
  background: transparent;
  font-size: 12px;
  line-height: 1.5;
}
.report-form {
  margin-top: 16rpx;
  padding-top: 2rpx;
  border-top: 1rpx solid #edf1f7;
}
.form-field,
.photo-field {
  margin-top: 24rpx;
}
.form-field .field-label {
  margin-bottom: 14rpx;
}
.fault-link {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
  margin-top: 18rpx;
  padding: 18rpx 0;
  min-height: 48px;
  box-sizing: border-box;
  border-bottom: 1rpx solid #edf1f7;
  font-size: 13px;
}
.fault-link:last-child {
  border-bottom: 0;
}
.fault-info {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12rpx;
}
.fault-number {
  color: #3d5879;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.fault-status {
  color: #8795a7;
  font-size: 12px;
}
.link {
  color: #1769d2;
  font-size: 12px;
}
.issues {
  padding: 18rpx 20rpx;
  margin-bottom: 24rpx;
  border-radius: 12rpx;
}
.issue {
  display: block;
  color: #bf5b17;
  font-size: 12px;
  line-height: 1.7;
}
.state {
  padding: 60rpx 20rpx;
  border: 1rpx solid #e6edf6;
  border-radius: 20rpx;
  color: #73839a;
  background: #fff;
  font-size: 13px;
  text-align: center;
  line-height: 1.8;
}
.error {
  color: #bf5b17;
}
</style>
