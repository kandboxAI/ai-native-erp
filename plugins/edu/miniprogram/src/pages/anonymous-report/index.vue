<script setup lang="ts">
import { computed, ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import {
  areaOptions,
  categoryOptions,
  saveAnonymousReport,
  myAnonymousReports,
  type AnonymousReport,
  type AnonymousCategory,
} from "@plugins/edu/miniprogram/src/api/eduAnonymousReport";
import { uploadPhotos } from "@plugins/edu/miniprogram/src/api/eduFile";
import { appStore, bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";

bootstrapStore();

const isStudent = computed(() => appStore.state.currentRole === "student");
const categoryIndex = ref(0);
const areaIndex = ref(0);
const location = ref("");
const description = ref("");
const photos = ref<string[]>([]);
const saving = ref(false);
const reports = ref<AnonymousReport[]>([]);
const loading = ref(false);
const total = ref(0);
const page = ref(1);
const error = ref("");
const categoryChange = (e: { detail: { value: string | number } }) => {
  categoryIndex.value = Number(e.detail.value);
};
const areaChange = (e: { detail: { value: string | number } }) => {
  areaIndex.value = Number(e.detail.value);
};
async function loadReports(reset = false) {
  if (loading.value) return;
  loading.value = true;
  error.value = "";
  const nextPage = reset ? 1 : page.value + 1;
  try {
    const data = await myAnonymousReports(nextPage);
    reports.value = reset ? data.items : [...reports.value, ...data.items];
    total.value = data.total;
    page.value = nextPage;
  } catch (e) {
    error.value = e instanceof Error ? e.message : "记录加载失败";
  } finally {
    loading.value = false;
  }
}

onShow(() => {
  bootstrapStore();
  if (!isStudent.value) {
    uni.showToast({ title: "仅学生可匿名上报", icon: "none" });
    setTimeout(() => uni.navigateBack(), 600);
    return;
  }
  void loadReports(true);
});

function choosePhotos() {
  uni.chooseImage({
    count: 3 - photos.value.length,
    sizeType: ["compressed"],
    sourceType: ["camera", "album"],
    success: (result) => {
      photos.value = [...photos.value, ...result.tempFilePaths].slice(0, 3);
    },
  });
}

function removePhoto(index: number) {
  photos.value.splice(index, 1);
}

async function submit() {
  if (saving.value) return;
  if (!isStudent.value) {
    uni.showToast({ title: "请在学生端提交", icon: "none" });
    return;
  }
  if (!description.value.trim()) {
    uni.showToast({ title: "请填写情况说明", icon: "none" });
    return;
  }
  saving.value = true;
  try {
    await saveAnonymousReport({
      category: categoryOptions[categoryIndex.value] as AnonymousCategory,
      area: areaOptions[areaIndex.value] || "其他",
      location: location.value.trim(),
      description: description.value.trim(),
      photo_ids: await uploadPhotos(photos.value, "anonymous_report_photo"),
    });
    location.value = "";
    description.value = "";
    photos.value = [];
    uni.showToast({ title: "已匿名提交", icon: "success" });
    await loadReports(true);
  } catch (e) {
    uni.showToast({
      title: e instanceof Error ? e.message : "提交失败，请重试",
      icon: "none",
    });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <view class="page-shell">
    <view v-if="isStudent" class="card">
      <text class="title-md">我要上报</text>
      <text class="privacy-note"
        >上报内容不公开身份；请勿在说明和照片中填写个人信息。</text
      >
      <text class="field-label"><text class="required">*</text> 类型</text>
      <picker
        :range="categoryOptions"
        :value="categoryIndex"
        @change="categoryChange"
      >
        <view class="picker">{{ categoryOptions[categoryIndex] }} ▾</view>
      </picker>
      <text class="field-label"><text class="required">*</text> 区域</text>
      <picker :range="areaOptions" :value="areaIndex" @change="areaChange">
        <view class="picker">{{ areaOptions[areaIndex] }} ▾</view>
      </picker>
      <text class="field-label">地点（选填）</text>
      <input
        v-model="location"
        class="input"
        :maxlength="255"
        placeholder="不必写到具体宿舍号或姓名"
      />
      <text class="field-label"><text class="required">*</text> 情况说明</text>
      <textarea
        v-model="description"
        class="textarea"
        :maxlength="10000"
        placeholder="说明发生了什么。不要写自己的姓名学号。"
      />
      <view class="photo-row">
        <view
          v-for="(photo, index) in photos"
          :key="photo"
          class="photo"
          @tap="removePhoto(index)"
        >
          <image :src="photo" mode="aspectFill" />
        </view>
        <view v-if="photos.length < 3" class="photo add" @tap="choosePhotos"
          >+ 照片</view
        >
      </view>
      <button
        class="btn-primary"
        :loading="saving"
        :disabled="saving"
        @tap="submit"
      >
        匿名提交
      </button>
    </view>
    <view v-if="isStudent" class="card history">
      <text class="title-md">我的上报</text>
      <text v-if="error" @tap="loadReports(true)">{{ error }}（点击重试）</text>
      <view v-for="row in reports" :key="row.id" class="report-row">
        <text>{{ row.category }} · {{ row.status }}</text>
        <text class="privacy-note"
          >{{ row.reported_at }} · {{ row.area }} {{ row.location }}</text
        >
        <text>{{ row.description }}</text>
        <text v-if="row.process_note" class="privacy-note"
          >处理说明：{{ row.process_note }}</text
        >
      </view>
      <text v-if="loading">加载中…</text>
      <text v-else-if="!error && !reports.length">暂无上报记录</text>
      <button
        v-if="reports.length < total"
        :disabled="loading"
        @tap="loadReports(false)"
      >
        加载更多
      </button>
    </view>
  </view>
</template>

<style scoped lang="scss">
.required {
  color: #f56c6c;
}
.privacy-note {
  display: block;
  color: #7d8594;
  font-size: 24rpx;
  margin: 12rpx 0;
}
.history {
  margin-top: 24rpx;
}
.report-row {
  padding: 24rpx 0;
  border-bottom: 1px solid #eef0f4;
}
.report-row > text {
  display: block;
  white-space: pre-wrap;
}

.title-md,
.field-label {
  display: block;
}
.title-md {
  font-size: 34rpx;
  font-weight: 700;
}
.field-label {
  margin: 18rpx 0 8rpx;
  color: #3d4d63;
  font-size: 24rpx;
}
.picker,
.input,
.textarea {
  width: 100%;
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 14rpx;
  font-size: 26rpx;
}
.textarea {
  min-height: 180rpx;
}
.photo-row {
  display: flex;
  gap: 12rpx;
  margin: 18rpx 0 20rpx;
}
.photo {
  width: 140rpx;
  height: 140rpx;
  overflow: hidden;
  background: #eef3f9;
  border-radius: 16rpx;
}
.photo image {
  width: 100%;
  height: 100%;
}
.photo.add {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #607086;
  font-size: 24rpx;
}
</style>
