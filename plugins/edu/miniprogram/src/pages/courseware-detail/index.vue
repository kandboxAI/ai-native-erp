<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { appStore, bootstrapStore } from "@/store/app";
import { coursewareDetail, coursewareDownload, getCoursewareShareOptions, shareCourseware, type ShareClass } from "@plugins/edu/miniprogram/src/api/eduCourseware";
import { fileUrl } from "@/api/systemFile";
import type { CoursewareItem } from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";

bootstrapStore();

const coursewareId = ref("");
const item = ref<CoursewareItem | null>(null);
const loading = ref(false);
const errorMsg = ref("");
const downloading = ref(false);
const previewUrl = ref("");
const previewLoading = ref(false);
const previewError = ref("");
const showShare = ref(false), shareLoading = ref(false), shareSaving = ref(false), shareError = ref("");
const shareClasses = ref<ShareClass[]>([]), selectedClassIds = ref<string[]>([]);
let shareOnOpen = false;

async function openShare() {
  showShare.value = true;
  shareLoading.value = true;
  shareError.value = "";
  try {
    const data = await getCoursewareShareOptions(coursewareId.value);
    shareClasses.value = data.classes;
    selectedClassIds.value = data.classes.filter((row) => data.sharedIds.includes(row.value)).map((row) => row.value);
  } catch (error) {
    shareError.value = error instanceof Error ? error.message : "读取可分享班级失败";
  } finally {
    shareLoading.value = false;
  }
}

async function saveShare() {
  if (shareLoading.value || shareSaving.value || !shareClasses.value.length) return;
  shareSaving.value = true;
  shareError.value = "";
  try {
    await shareCourseware(coursewareId.value, selectedClassIds.value);
    showShare.value = false;
    uni.showToast({ title: "分享范围已保存", icon: "success" });
    void load();
  } catch (error) {
    shareError.value = error instanceof Error ? error.message : "保存分享范围失败";
  } finally {
    shareSaving.value = false;
  }
}

/** 后端按个人与班级分享范围校验详情访问。 */
const hasAccess = computed(() => !!item.value);
const myClassLabel = computed(() => item.value?.classNames.join("、") || "");
const formatLabel = computed(() => {
  const labels: Record<string, string> = {
    ppt: "演示文稿",
    pdf: "PDF",
    word: "Word 文档",
    image: "图片",
    video: "视频",
  };
  return labels[item.value?.fileType || ""] || "文件";
});

const isWeb = typeof window !== "undefined" && typeof document !== "undefined";

/** `uni.openDocument` 只认这几种小写后缀；拿不到就让它自己识别（不传 fileType）。 */
function openFileType(extension: string) {
  const value = String(extension || "").toLowerCase();
  const known = ["doc", "docx", "xls", "xlsx", "ppt", "pptx", "pdf"];
  return known.includes(value) ? value : undefined;
}

/** 图片/视频用临时签名地址做真实内容预览；文档由系统查看器打开原文件。 */
async function loadPreviewUrl() {
  if (!item.value) return;
  previewLoading.value = true;
  previewError.value = "";
  try {
    const file = await coursewareDownload(coursewareId.value);
    previewUrl.value = fileUrl(file.url || "");
  } catch (error) {
    previewUrl.value = "";
    previewError.value =
      error instanceof Error ? error.message : "预览地址获取失败";
  } finally {
    previewLoading.value = false;
  }
}

async function openOriginalFile() {
  const current = item.value;
  if (!current || downloading.value) return;
  downloading.value = true;
  try {
    const file = await coursewareDownload(coursewareId.value);
    const url = fileUrl(file.url || "");
    if (current.fileType === "image") {
      if (isWeb) window.open(url, "_blank");
      else uni.previewImage({ urls: [url], current: url });
      return;
    }
    if (current.fileType === "video") {
      if (isWeb) window.open(url, "_blank");
      else uni.showToast({ title: "请在上方直接播放视频", icon: "none" });
      return;
    }
    if (isWeb) {
      window.open(url, "_blank");
      return;
    }
    uni.showLoading({ title: "正在打开" });
    try {
      const saved = await uni.downloadFile({ url });
      if (!saved.tempFilePath) throw new Error("文件下载失败，请重试");
      await uni.openDocument({
        filePath: saved.tempFilePath,
        fileType: openFileType(current.extension),
        showMenu: true,
      });
    } finally {
      uni.hideLoading();
    }
  } catch (error) {
    uni.showToast({
      title: error instanceof Error ? error.message : "打开失败",
      icon: "none",
    });
  } finally {
    downloading.value = false;
  }
}

async function load() {
  if (!coursewareId.value || loading.value) return;
  loading.value = true;
  errorMsg.value = "";
  previewUrl.value = "";
  previewError.value = "";
  try {
    item.value = await coursewareDetail(coursewareId.value);
    if (shareOnOpen && item.value.canShare) {
      shareOnOpen = false;
      void openShare();
    }
    if (item.value.fileType === "image" || item.value.fileType === "video") {
      await loadPreviewUrl();
    }
  } catch (error) {
    item.value = null;
    errorMsg.value = error instanceof Error ? error.message : "课件加载失败";
  } finally {
    loading.value = false;
  }
}

function goBack() {
  uni.navigateBack();
}

onLoad((query) => {
  coursewareId.value = String(query?.id || "");
  shareOnOpen = query?.share === "1";
});

onShow(() => {
  bootstrapStore();
  if (!appStore.state.loggedIn) {
    uni.reLaunch({ url: "/pages/login/index" });
    return;
  }
  void load();
});
</script>

<template>
  <view v-if="item && hasAccess" class="detail-page">
    <view class="info-card">
      <view class="info-top">
        <view class="type-badge" :class="'type-badge--' + item.fileType">{{
          item.extension
        }}</view>
        <view class="info-copy">
          <text class="detail-title">{{ item.title }}</text>
          <text class="file-name">{{ item.fileName }}</text>
        </view>
      </view>
      <view class="meta-row">
        <view
          ><text>课程</text><strong>{{ item.courseName }}</strong></view
        >
        <view
          ><text>教师</text><strong>{{ item.teacherName }}</strong></view
        >
        <view
          ><text>文件</text><strong>{{ item.sizeLabel }}</strong></view
        >
      </view>
    </view>

    <view v-if="item.canShare" class="card share-card">
      <view class="share-heading"><text class="section-title">班级分享</text><button v-if="!showShare" size="mini" type="primary" @tap="openShare">分享给班级</button></view>
      <text class="description-copy">{{ myClassLabel ? `已分享给 ${myClassLabel}` : "当前可见班级暂无分享" }}</text>
      <template v-if="showShare">
        <text v-if="shareLoading" class="description-copy">正在读取可分享班级…</text>
        <checkbox-group v-else-if="shareClasses.length" class="share-options" @change="selectedClassIds = $event.detail.value">
          <label v-for="row in shareClasses" :key="row.value" class="share-option">
            <checkbox :value="row.value" :checked="selectedClassIds.includes(row.value)" :disabled="shareSaving" color="#1769e0" />
            <text>{{ row.label }} · {{ row.grade }}</text>
          </label>
        </checkbox-group>
        <text v-else-if="!shareError" class="description-copy">暂无可分享班级，请核对任课安排或班主任关系。</text>
        <text v-if="shareError" class="description-copy">{{ shareError }}</text>
        <view class="share-actions">
          <button size="mini" :disabled="shareSaving || shareLoading" @tap="showShare = false">关闭</button>
          <button v-if="shareClasses.length" type="primary" size="mini" :loading="shareSaving" :disabled="shareLoading || shareSaving" @tap="saveShare">保存分享</button>
          <button v-else-if="shareError" size="mini" @tap="openShare">重试</button>
        </view>
      </template>
    </view>

    <view class="preview-heading">
      <view><text>课件内容</text><small>真实文件预览</small></view>
      <text>{{ formatLabel }}</text>
    </view>

    <template v-if="item.fileType === 'image'">
      <view v-if="previewLoading" class="preview-state card"
        >正在加载真实图片…</view
      >
      <view v-else-if="previewUrl" class="media-shell">
        <image
          class="preview-image"
          :src="previewUrl"
          mode="widthFix"
          @tap="openOriginalFile"
        />
      </view>
      <view v-else class="preview-state card">
        <text>{{ previewError || "图片预览加载失败" }}</text>
        <button class="control-button primary" @tap="loadPreviewUrl"
          >重新加载</button
        >
      </view>
      <text v-if="previewUrl" class="preview-hint"
        >点击图片可全屏查看原图</text
      >
    </template>

    <template v-else-if="item.fileType === 'video'">
      <view v-if="previewLoading" class="preview-state card"
        >正在加载真实视频…</view
      >
      <view v-else-if="previewUrl" class="media-shell">
        <video
          class="preview-video"
          :src="previewUrl"
          controls
          object-fit="contain"
        ></video>
      </view>
      <view v-else class="preview-state card">
        <text>{{ previewError || "视频预览加载失败" }}</text>
        <button class="control-button primary" @tap="loadPreviewUrl"
          >重新加载</button
        >
      </view>
    </template>

    <view v-else class="document-preview card">
      <text class="document-badge">{{ item.extension }}</text>
      <text class="document-title">{{ item.fileName }}</text>
      <text class="document-copy">
        {{ formatLabel }} 将由系统文档查看器打开原文件，可查看真实内容。
      </text>
      <button
        class="control-button primary preview-open"
        :disabled="downloading"
        @tap="openOriginalFile"
      >
        {{ downloading ? "正在打开…" : "打开真实文件预览" }}
      </button>
    </view>

    <view class="description-card card">
      <text class="section-title">课件说明</text>
      <text class="description-copy">{{
        item.description || "教师未填写说明"
      }}</text>
      <view class="description-meta"
        ><text>发布于 {{ item.publishedAt }}</text
        ><text>{{ item.extension }} 文件</text></view
      >
    </view>

    <view class="download-card card">
      <text class="section-title">原始文件</text>
      <text class="description-copy"
        >{{ item.fileName }}（{{ item.sizeLabel }}）</text
      >
      <button
        class="control-button primary download-button"
        :disabled="downloading"
        @tap="openOriginalFile"
      >
        {{ downloading ? "正在获取…" : "打开 / 下载原文件" }}
      </button>
      <text class="download-tip"
        >下载链接为临时签名地址，有效期约 10 分钟，过期请回到本页重新获取。</text
      >
    </view>

    <view v-if="!item.canShare" class="permission-note">
      <text>🔒</text
      ><view
        ><strong>仅限班级成员查看</strong
        ><small>{{ myClassLabel || "所在班级" }}</small></view
      >
    </view>
  </view>

  <view v-else class="no-access page-shell">
    <text class="no-access-icon">{{ loading ? "⏳" : "🔒" }}</text>
    <text class="no-access-title">{{
      loading ? "正在加载课件…" : "无法查看该课件"
    }}</text>
    <text class="no-access-copy">{{
      errorMsg || "课件不存在或你没有查看权限。"
    }}</text>
    <button class="btn-primary" @tap="goBack">返回课堂课件</button>
  </view>
</template>

<style scoped lang="scss">
.share-card { margin-top: 22rpx; padding: 24rpx; }
.share-heading, .share-actions, .share-option { display: flex; align-items: center; gap: 12rpx; }
.share-heading { justify-content: space-between; }
.share-actions { justify-content: flex-end; margin-top: 18rpx; }
.share-heading button, .share-actions button { margin: 0; }
.share-option { min-height: 76rpx; border-bottom: 1rpx solid #edf0f5; font-size: 27rpx; }
.share-options { max-height: 400rpx; overflow: auto; }
.detail-page {
  min-height: 100vh;
  padding: 26rpx 28rpx calc(46rpx + env(safe-area-inset-bottom));
  background: #f4f7fb;
}
.info-card {
  padding: 28rpx;
  background: linear-gradient(145deg, #0c56b8, #1e78e5);
  border-radius: 30rpx;
  box-shadow: 0 16rpx 38rpx rgba(23, 105, 224, 0.2);
}
.info-top {
  display: flex;
  align-items: center;
}
.type-badge {
  display: flex;
  width: 92rpx;
  height: 106rpx;
  flex: 0 0 92rpx;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: rgba(255, 255, 255, 0.17);
  border: 2rpx solid rgba(255, 255, 255, 0.22);
  border-radius: 21rpx;
  font-size: 21rpx;
  font-weight: 800;
}
.type-badge--pdf {
  background: rgba(255, 113, 118, 0.28);
}
.type-badge--word {
  background: rgba(255, 255, 255, 0.17);
}
.info-copy {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  margin-left: 22rpx;
  color: #fff;
}
.detail-title {
  display: -webkit-box;
  overflow: hidden;
  font-size: 31rpx;
  font-weight: 730;
  line-height: 1.4;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.file-name {
  margin-top: 9rpx;
  overflow: hidden;
  color: rgba(255, 255, 255, 0.66);
  font-size: 20rpx;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.meta-row {
  display: flex;
  margin-top: 27rpx;
  padding-top: 23rpx;
  border-top: 1rpx solid rgba(255, 255, 255, 0.16);
}
.meta-row > view {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
}
.meta-row > view + view {
  padding-left: 20rpx;
  border-left: 1rpx solid rgba(255, 255, 255, 0.14);
}
.meta-row text {
  color: rgba(255, 255, 255, 0.62);
  font-size: 19rpx;
}
.meta-row strong {
  margin-top: 7rpx;
  overflow: hidden;
  color: #fff;
  font-size: 23rpx;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.preview-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  margin: 34rpx 3rpx 18rpx;
}
.preview-heading > view {
  display: flex;
  flex-direction: column;
}
.preview-heading > view > text {
  font-size: 31rpx;
  font-weight: 700;
}
.preview-heading small {
  margin-top: 5rpx;
  color: #929cab;
  font-size: 20rpx;
}
.preview-heading > text {
  color: #76849a;
  font-size: 23rpx;
}
.slide-shell {
  padding: 13rpx;
  background: #152238;
  border-radius: 25rpx;
  box-shadow: 0 16rpx 42rpx rgba(22, 43, 75, 0.18);
}
.slide-canvas {
  position: relative;
  aspect-ratio: 16 / 10;
  overflow: hidden;
  color: #17304d;
  background: linear-gradient(135deg, #fff, #edf5ff);
  border-radius: 16rpx;
}
.slide-canvas--1 {
  background: linear-gradient(135deg, #fffdfa, #fff0df);
}
.slide-canvas--2 {
  background: linear-gradient(135deg, #fbfffe, #e5f6ee);
}
.slide-brand {
  position: absolute;
  top: 24rpx;
  right: 27rpx;
  z-index: 2;
  color: #8b9ab0;
  font-size: 15rpx;
  font-weight: 700;
  letter-spacing: 3rpx;
}
.slide-content {
  position: relative;
  z-index: 2;
  display: flex;
  height: 100%;
  flex-direction: column;
  justify-content: center;
  padding: 42rpx 50rpx;
}
.slide-course {
  color: #1769e0;
  font-size: 18rpx;
  font-weight: 700;
  letter-spacing: 2rpx;
}
.slide-title {
  width: 88%;
  margin-top: 14rpx;
  font-size: 34rpx;
  font-weight: 760;
  line-height: 1.3;
}
.slide-summary {
  width: 90%;
  margin-top: 16rpx;
  color: #617187;
  font-size: 18rpx;
  line-height: 1.65;
}
.point-list {
  display: flex;
  gap: 11rpx;
  margin-top: 25rpx;
}
.point-list > view {
  display: flex;
  min-width: 0;
  flex: 1;
  align-items: center;
  gap: 7rpx;
  padding: 13rpx 10rpx;
  background: rgba(255, 255, 255, 0.73);
  border: 1rpx solid rgba(23, 105, 224, 0.13);
  border-radius: 11rpx;
}
.point-list text {
  display: flex;
  width: 26rpx;
  height: 26rpx;
  flex: 0 0 26rpx;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: #1769e0;
  border-radius: 7rpx;
  font-size: 14rpx;
}
.point-list strong {
  display: -webkit-box;
  overflow: hidden;
  font-size: 15rpx;
  line-height: 1.35;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.slide-footer {
  position: absolute;
  right: 27rpx;
  bottom: 20rpx;
  left: 50rpx;
  z-index: 2;
  display: flex;
  justify-content: space-between;
  color: #8b98aa;
  font-size: 15rpx;
}
.slide-orbit {
  position: absolute;
  top: -120rpx;
  right: -90rpx;
  width: 310rpx;
  height: 310rpx;
  background: rgba(23, 105, 224, 0.07);
  border-radius: 50%;
}
.thumbnail-scroll {
  width: 100%;
  margin-top: 18rpx;
  white-space: nowrap;
}
.thumbnail-row {
  display: inline-flex;
  gap: 13rpx;
  padding-right: 28rpx;
}
.thumbnail-card {
  display: inline-flex;
  width: 260rpx;
  height: 88rpx;
  align-items: center;
  padding: 13rpx;
  background: #fff;
  border: 2rpx solid transparent;
  border-radius: 18rpx;
}
.thumbnail-card.active {
  background: #edf4ff;
  border-color: #1769e0;
}
.thumbnail-card > text {
  display: flex;
  width: 47rpx;
  height: 47rpx;
  flex: 0 0 47rpx;
  align-items: center;
  justify-content: center;
  color: #1769e0;
  background: #e5efff;
  border-radius: 12rpx;
  font-size: 19rpx;
  font-weight: 750;
}
.thumbnail-card > view {
  display: flex;
  min-width: 0;
  flex-direction: column;
  margin-left: 12rpx;
}
.thumbnail-card strong {
  overflow: hidden;
  font-size: 20rpx;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.thumbnail-card small {
  margin-top: 5rpx;
  color: #909baa;
  font-size: 17rpx;
}
.control-bar {
  display: flex;
  align-items: center;
  gap: 15rpx;
  margin-top: 23rpx;
}
.control-button {
  display: flex;
  width: 148rpx;
  height: 66rpx;
  align-items: center;
  justify-content: center;
  padding: 0;
  color: #5d6b7f;
  background: #fff;
  border-radius: 18rpx;
  font-size: 23rpx;
  line-height: 66rpx;
}
.control-button.primary {
  color: #fff;
  background: #1769e0;
}
.control-button[disabled] {
  opacity: 0.38;
}
.progress {
  height: 5rpx;
  flex: 1;
  overflow: hidden;
  background: #dce3ec;
  border-radius: 999rpx;
}
.progress view {
  height: 100%;
  background: #1769e0;
  border-radius: inherit;
  transition: width 0.2s ease;
}
.description-card {
  margin-top: 27rpx;
}
.section-title {
  display: block;
  margin-bottom: 14rpx;
  font-size: 28rpx;
  font-weight: 700;
}
.description-copy {
  display: block;
  color: #657287;
  font-size: 24rpx;
  line-height: 1.75;
}
.description-meta {
  display: flex;
  justify-content: space-between;
  margin-top: 22rpx;
  padding-top: 18rpx;
  color: #949eac;
  border-top: 1rpx solid #edf0f4;
  font-size: 19rpx;
}
.permission-note {
  display: flex;
  align-items: center;
  gap: 16rpx;
  padding: 22rpx 25rpx;
  margin-top: 20rpx;
  color: #4d627e;
  background: #eaf2ff;
  border-radius: 21rpx;
}
.permission-note > text {
  font-size: 27rpx;
}
.permission-note > view {
  display: flex;
  flex-direction: column;
}
.permission-note strong {
  font-size: 22rpx;
}
.permission-note small {
  margin-top: 4rpx;
  color: #7186a4;
  font-size: 19rpx;
}
.no-access {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}
.no-access-icon {
  font-size: 76rpx;
}
.no-access-title {
  margin-top: 22rpx;
  font-size: 33rpx;
  font-weight: 700;
}
.no-access-copy {
  margin: 13rpx 0 33rpx;
  color: #8894a6;
  font-size: 24rpx;
}
.no-access .btn-primary {
  width: 320rpx;
}
.download-card {
  display: flex;
  flex-direction: column;
  gap: 16rpx;
}
.download-button {
  width: 100%;
  height: 84rpx;
  line-height: 84rpx;
}
.download-tip {
  color: #9aa5b4;
  font-size: 20rpx;
  line-height: 1.6;
}
.no-preview {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10rpx;
}
.no-preview .empty-icon {
  font-size: 54rpx;
}
.no-preview .empty-title {
  font-weight: 650;
}
.no-preview .empty-copy {
  color: #8f99a8;
  font-size: 22rpx;
}
.media-shell {
  overflow: hidden;
  background: #152238;
  border-radius: 25rpx;
  box-shadow: 0 16rpx 42rpx rgba(22, 43, 75, 0.18);
}
.preview-image {
  display: block;
  width: 100%;
  background: #0f1c2f;
}
.preview-video {
  display: block;
  width: 100%;
  height: 420rpx;
  background: #000;
}
.preview-hint {
  display: block;
  margin-top: 12rpx;
  color: #929cab;
  font-size: 20rpx;
  text-align: center;
}
.preview-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 18rpx;
  padding: 60rpx 30rpx;
  color: #7b8798;
  font-size: 24rpx;
  text-align: center;
}
.preview-state .control-button {
  width: 220rpx;
}
.document-preview {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16rpx;
  padding: 44rpx 30rpx;
}
.document-badge {
  display: flex;
  width: 92rpx;
  height: 106rpx;
  align-items: center;
  justify-content: center;
  color: #1769e0;
  background: #eaf2ff;
  border-radius: 21rpx;
  font-size: 24rpx;
  font-weight: 800;
}
.document-title {
  max-width: 100%;
  overflow: hidden;
  font-size: 28rpx;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.document-copy {
  color: #7b8798;
  font-size: 22rpx;
  line-height: 1.65;
  text-align: center;
}
.document-preview .control-button {
  width: 100%;
  height: 84rpx;
  line-height: 84rpx;
}
</style>
