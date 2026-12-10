<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  INCIDENT_TYPES,
  HAZARD_TYPES,
  incidentOptions,
  incidentStudents,
  createIncident,
  today,
  type Option,
} from "@plugins/edu/miniprogram/src/api/eduSafetyIncident";
import { uploadPhotos } from "@plugins/edu/miniprogram/src/api/eduFile";
import { hasPermission, showApiError } from "@/utils/permissions";
const hazard = ref(false);
const categoryOptions = computed(() => hazard.value ? HAZARD_TYPES : INCIDENT_TYPES);
const typeIndex = ref(0),
  classIndex = ref(0);
const date = ref(today());
const time = ref(new Date().toTimeString().slice(0, 5));
const classOptions = ref<Option[]>([]),
  students = ref<Option[]>([]);
const canUseInPortrait = ref(true);
const title = ref(""),
  location = ref(""),
  description = ref(""),
  selected = ref<string[]>([]),
  photos = ref<string[]>([]),
  saving = ref(false);
const classId = computed(
  () => classOptions.value[classIndex.value]?.value || "",
);
const className = computed(
  () => classOptions.value[classIndex.value]?.label || "请选择班级",
);
let rosterRequest = 0;
async function loadStudents() {
  const request = ++rosterRequest;
  selected.value = [];
  students.value = [];
  if (!classId.value) return;
  try {
    const data = await incidentStudents(classId.value, date.value, hazard.value);
    if (request === rosterRequest) students.value = data;
  } catch (error) {
    showApiError(error);
  }
}
onLoad(async options => {
  hazard.value = options?.hazard === "1";
  if (hazard.value) uni.setNavigationBarTitle({ title: "登记隐患" });
  try {
    const { classes } = await incidentOptions(hazard.value);
    classOptions.value = hazard.value ? [{ value: "", label: "不关联班级" }, ...classes] : classes;
  } catch (error) {
    showApiError(error);
  }
});
watch([classId, date], loadStudents);
function onClassChange(e: { detail: { value: string } }) {
  classIndex.value = Number(e.detail.value);
}
function toggleStudent(id: string) {
  selected.value = selected.value.includes(id)
    ? selected.value.filter((s) => s !== id)
    : [...selected.value, id];
}
function choosePhotos() {
  if (photos.value.length >= 6) return;
  uni.chooseImage({
    count: 6 - photos.value.length,
    sizeType: ["compressed"],
    sourceType: ["camera", "album"],
    success: (result) => {
      photos.value = [...photos.value, ...result.tempFilePaths].slice(0, 6);
    },
  });
}
function removePhoto(index: number) {
  photos.value.splice(index, 1);
}
async function submit() {
  if (saving.value) return;
  if (!hasPermission(hazard.value ? "student_hazard:create" : "safety_incident:create")) {
    uni.showToast({ title: hazard.value ? "无权登记隐患" : "无权登记安全事件", icon: "none" });
    return;
  }
  const missing = [
    (!date.value || !time.value) && "发生时间",
    !hazard.value && !classId.value && "班级",
    !title.value.trim() && "标题",
    !location.value.trim() && "地点",
    !description.value.trim() && "经过",
    !hazard.value && !selected.value.length && "涉及学生",
  ].filter(Boolean);
  if (missing.length) {
    uni.showToast({ title: `请填写：${missing.join("、")}`, icon: "none" });
    return;
  }
  saving.value = true;
  try {
    const photo_ids = await uploadPhotos(
      photos.value,
      "safety_incident_photo",
    );
    await createIncident({
      happened_at: `${date.value} ${time.value}`,
      category: categoryOptions.value[typeIndex.value],
      title: title.value,
      class_id: classId.value || null,
      student_ids: selected.value,
      location: location.value,
      description: description.value,
      can_use_in_portrait: canUseInPortrait.value,
      photo_ids,
    }, hazard.value);
    uni.showToast({ title: hazard.value ? "隐患已上报" : "安全事件已上报", icon: "success" });
    setTimeout(() => uni.navigateBack(), 400);
  } catch (error) {
    showApiError(error);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <view class="page-shell">
    <view class="card">
      <view class="field">
        <text class="field-label required">发生时间</text>
        <picker
          mode="date"
          :value="date"
          :end="today()"
          @change="date = $event.detail.value"
        >
          <view class="picker">{{ date }}</view>
        </picker>
        <picker mode="time" :value="time" @change="time = $event.detail.value">
          <view class="picker">{{ time }}</view>
        </picker>
      </view>
      <view class="field">
        <text class="field-label required">{{ hazard ? "隐患类型" : "事件类型" }}</text>
        <picker
          :range="categoryOptions"
          :value="typeIndex"
          @change="typeIndex = Number($event.detail.value)"
        >
          <view class="picker">{{ categoryOptions[typeIndex] }}</view>
        </picker>
      </view>
      <view class="field">
        <text class="field-label" :class="{ required: !hazard }">班级</text>
        <picker
          :range="classOptions"
          range-key="label"
          :value="classIndex"
          @change="onClassChange"
        >
          <view class="picker">{{ className }}</view>
        </picker>
      </view>
      <view v-if="!hazard || classId" class="field">
        <text class="field-label" :class="{ required: !hazard }">涉及学生</text>
        <view class="chips">
          <text
            v-for="item in students"
            :key="item.value"
            class="chip"
            :class="{ active: selected.includes(item.value) }"
            @tap="toggleStudent(item.value)"
            >{{ item.label }}</text
          >
        </view>
      </view>
      <view class="field">
        <text class="field-label required">标题</text>
        <input v-model="title" class="input" :placeholder="hazard ? '如：实训楼安全通道堆放杂物' : '如：实训楼学生打架'" />
      </view>
      <view class="field">
        <text class="field-label required">地点</text>
        <input
          v-model="location"
          class="input"
          placeholder="校区 / 楼栋 / 位置"
        />
      </view>
      <view class="field">
        <text class="field-label required">{{ hazard ? "隐患描述" : "经过" }}</text>
        <textarea v-model="description" class="textarea" />
      </view>
      <view class="field no-margin">
        <text class="field-label">现场照片（可选）</text>
        <view class="photo-grid">
          <image
            v-for="(src, index) in photos"
            :key="src"
            :src="src"
            class="photo"
            mode="aspectFill"
            @tap="removePhoto(index)"
          />
          <view v-if="photos.length < 6" class="upload" @tap="choosePhotos">
            <text class="plus">＋</text>
            <text>拍照</text>
          </view>
        </view>
      </view>
    </view>
    <checkbox-group v-if="!hazard" @change="canUseInPortrait = $event.detail.value.includes('yes')"><label><checkbox value="yes" :checked="canUseInPortrait" />纳入学生画像</label></checkbox-group>
    <button
      class="btn-primary"
      :loading="saving"
      :disabled="saving"
      @tap="submit"
    >
      提交上报
    </button>
  </view>
</template>

<style scoped lang="scss">
.required::before {
  content: "* ";
  color: #ef4444;
}
.field {
  margin-bottom: 22rpx;
}
.field-label {
  display: block;
  margin-bottom: 10rpx;
  color: #6f7d91;
  font-size: 22rpx;
}
.picker,
.input,
.textarea {
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 16rpx;
}
.textarea {
  width: 100%;
  min-height: 160rpx;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
}
.chip {
  padding: 10rpx 18rpx;
  color: #66758a;
  background: #f6f8fb;
  border-radius: 999rpx;
  font-size: 24rpx;
}
.chip.active {
  color: #c45d1a;
  background: #fff1e3;
  font-weight: 650;
}
.photo-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
}
.photo,
.upload {
  width: 140rpx;
  height: 140rpx;
  border-radius: 14rpx;
}
.upload {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: #6e7d91;
  background: #f7f9fc;
  border: 2rpx dashed #ccd6e2;
  font-size: 20rpx;
}
.plus {
  color: #1769e0;
  font-size: 36rpx;
}
.btn-primary {
  margin-top: 28rpx;
}
</style>
