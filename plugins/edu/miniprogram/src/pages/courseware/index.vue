<script setup lang="ts">
import { ref, computed } from "vue";
import { onShow } from "@dcloudio/uni-app";
import { appStore, bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { COURSEWARE_PAGE_MAX, createCourseware, getCoursewareUploadOptions, listMyCourseware, type CoursewareFolder } from "@plugins/edu/miniprogram/src/api/eduCourseware";
import { discardFile, uploadAnyFile } from "@/api/systemFile";
import { hasPermission } from "@/utils/permissions";
import type { CoursewareFileType, CoursewareItem } from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";

bootstrapStore();

const keyword = ref("");
const activeCourse = ref("全部");
const items = ref<CoursewareItem[]>([]);
const folders = ref<CoursewareFolder[]>([]);
const activeFolder = ref<CoursewareFolder | null>(null);
const foldersById = computed(() => new Map(folders.value.map(folder => [folder.id, folder])));
const activePath = computed(() => activeFolder.value ? folderPath(activeFolder.value) : []);
const visibleFolders = computed(() =>
  folders.value.filter(folder =>
    (folder.parent_folder_id ?? null) === (activeFolder.value?.id ?? null) &&
    (activeCourse.value === "全部" || folder.course_name === activeCourse.value)
  )
);

function folderPath(folder: CoursewareFolder) {
  const path = [folder];
  let parentId = folder.parent_folder_id;
  while (parentId) {
    const parent = foldersById.value.get(parentId);
    if (!parent) break;
    path.push(parent);
    parentId = parent.parent_folder_id;
  }
  return path.reverse();
}

/** 计数一律取接口 total，不能数当前页数组（拉满上限也只代表一页）。 */
const total = ref(0);
const loading = ref(false);
const errorMsg = ref("");
const canUpload = computed(() => ["courseware:create", "courseware:list", "courseware:detail"].every(hasPermission));
const showUpload = ref(false), loadingCourses = ref(false), uploading = ref(false), uploadError = ref("");
const courses = ref<{ value: string; label: string }[]>([]);
const courseIndex = ref(-1), uploadName = ref(""), description = ref("");
const folderIndex = ref(0);
const uploadFolders = computed(() => [
  { id: "", label: "根目录" },
  ...folders.value
    .filter(folder => folder.can_manage && folder.course_id === courses.value[courseIndex.value]?.value)
    .map(folder => ({ id: folder.id, label: folderPath(folder).map(parent => parent.folder_name).join(" / ") })),
]);
type SelectedFile = { path: string; name: string; size?: number; mime: string };
const uploadFile = ref<SelectedFile>();
const maxBytes = 100 * 1024 * 1024;
const mimeByExtension: Record<string, string> = {
  ppt: "application/vnd.ms-powerpoint",
  pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  pdf: "application/pdf",
  doc: "application/msword",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp",
  mp4: "video/mp4", webm: "video/webm",
};

async function openUpload() {
  if (!canUpload.value || uploading.value) return;
  showUpload.value = true;
  uploadError.value = "";
  loadingCourses.value = true;
  try {
    const data = await getCoursewareUploadOptions();
    courses.value = data.courses;
    const current = data.courses.findIndex(course => course.value === activeFolder.value?.course_id);
    courseIndex.value = current >= 0 ? current : data.courses.length === 1 ? 0 : -1;
    folderIndex.value = Math.max(0, uploadFolders.value.findIndex(folder => folder.id === activeFolder.value?.id));
    if (!data.courses.length) uploadError.value = "当前账号没有可上传课件的课程，请核对任课安排。";
  } catch (error) {
    uploadError.value = error instanceof Error ? error.message : "读取任课课程失败";
  } finally {
    loadingCourses.value = false;
  }
}

function closeUpload() {
  if (uploading.value) return;
  showUpload.value = false;
  uploadName.value = "";
  description.value = "";
  uploadFile.value = undefined;
}

function chooseCourseware() {
  const picker = uni as typeof uni & {
    chooseMessageFile?: (options: unknown) => void;
    chooseFile?: (options: unknown) => void;
  };
  const select = picker.chooseMessageFile || picker.chooseFile;
  if (!select) {
    uploadError.value = "当前客户端无法选取文件，请在微信小程序中选择课件文件。";
    return;
  }
  uploadError.value = "";
  select({
    count: 1,
    type: "all",
    extension: Object.keys(mimeByExtension),
    success: (result: { tempFiles: { path?: string; tempFilePath?: string; name: string; size?: number }[] }) => {
      const file = result.tempFiles[0];
      const path = file?.path || file?.tempFilePath;
      const mime = mimeByExtension[file?.name?.split(".").pop()?.toLowerCase() || ""];
      if (!path || !mime) {
        uploadError.value = "请选择 PPT、PDF、Word、图片或视频文件。";
        return;
      }
      if (file.size && file.size > maxBytes) {
        uploadError.value = "文件不能超过 100 MB。";
        return;
      }
      uploadFile.value = { path, name: file.name, size: file.size, mime };
      if (!uploadName.value.trim()) uploadName.value = file.name.replace(/\.[^.]+$/, "").slice(0, 128);
    },
    fail: (error: { errMsg?: string }) => {
      if (!error.errMsg?.includes("cancel")) uploadError.value = "文件选择失败，请重试。";
    },
  });
}

async function submitUpload() {
  if (!canUpload.value || uploading.value) return;
  const file = uploadFile.value;
  const course = courses.value[courseIndex.value];
  const name = uploadName.value.trim();
  if (!file || !course || !name) {
    uploadError.value = "请选择课程和文件，并填写课件名称。";
    return;
  }
  const folderId = uploadFolders.value[folderIndex.value]?.id || null;
  uploading.value = true;
  uploadError.value = "";
  let fileId = "";
  let coursewareId = "";
  let knowledgeSyncFailed = false;
  try {
    fileId = await uploadAnyFile(file.path, "courseware", file.mime, maxBytes, file.name);
    const created = await createCourseware({
      name, course_id: course.value, description: description.value.trim(), file_id: fileId,
      folder_id: folderId,
    });
    coursewareId = created.id;
    knowledgeSyncFailed = Boolean(created.knowledge_sync?.failed);
  } catch (error) {
    if (fileId) await discardFile(fileId).catch(() => undefined);
    uploadError.value = error instanceof Error ? error.message : "上传课件失败";
    return;
  } finally {
    uploading.value = false;
  }
  const destination = folders.value.find(folder => folder.id === folderId);
  activeFolder.value = destination || null;
  closeUpload();
  activeCourse.value = "全部";
  keyword.value = "";
  uni.showToast({ title: knowledgeSyncFailed ? "课件已上传，知识库同步失败" : "课件已上传",
    icon: knowledgeSyncFailed ? "none" : "success" });
  uni.navigateTo({ url: `/pages/courseware-detail/index?id=${encodeURIComponent(coursewareId)}&share=1`, fail: () => void load() });
}

const student = appStore.currentStudent;

/**
 * 当前账号可见班级：优先用后端回传的班级（`myClassNames`），
 * 学生档案的班级只在列表还没加载完（或一条课件都没有）时兜底。
 */
const myClassName = computed(() => {
  const first = items.value.find((item) => item.classNames.length);
  if (first) return first.classNames.join("、");
  return student?.value?.className || "所在班级";
});

/** 顶部概览里班级那格空间小，只显示「去掉届别」的短名。 */
const heroClassLabel = computed(() => {
  const first = myClassName.value.split("、")[0] || "";
  return first.replace(/.*级/, "") || first || "班级";
});

const courseTabs = computed(() => [
  "全部",
  ...Array.from(new Set([
    ...items.value.map(item => item.courseName),
    ...folders.value.map(folder => folder.course_name),
  ])),
]);

const visibleItems = computed(() => {
  const normalizedKeyword = keyword.value.trim().toLowerCase();
  return items.value.filter((item) => {
    const matchesCourse =
      activeCourse.value === "全部" || item.courseName === activeCourse.value;
    const matchesKeyword =
      !normalizedKeyword ||
      [item.title, item.fileName, item.courseName, item.teacherName]
        .join(" ")
        .toLowerCase()
        .includes(normalizedKeyword);
    return matchesCourse && matchesKeyword;
  });
});

let listRequest = 0;
async function load() {
  const request = ++listRequest;
  const search = keyword.value.trim();
  loading.value = true;
  errorMsg.value = "";
  try {
    const data = await listMyCourseware({
      page: 1, keyword: search || undefined,
      folder_id: activeFolder.value?.id ?? (search ? undefined : "root"),
    });
    if (request !== listRequest) return;
    items.value = data.list;
    folders.value = data.folders;
    total.value = data.total;
    if (data.total > COURSEWARE_PAGE_MAX) {
      errorMsg.value = `共 ${data.total} 份，已显示前 ${data.list.length} 份，可搜索更多课件`;
    }
  } catch (error) {
    if (request !== listRequest) return;
    items.value = [];
    total.value = 0;
    errorMsg.value = error instanceof Error ? error.message : "课件加载失败";
  } finally {
    if (request === listRequest) loading.value = false;
  }
}

function openFolder(folder: CoursewareFolder | null) {
  if (uploading.value) return;
  closeUpload();
  activeFolder.value = folder;
  activeCourse.value = "全部";
  keyword.value = "";
  items.value = [];
  total.value = 0;
  void load();
}

const fileMeta: Record<
  CoursewareFileType,
  { label: string; icon: string; tone: string }
> = {
  ppt: { label: "演示文稿", icon: "P", tone: "orange" },
  pdf: { label: "PDF", icon: "P", tone: "red" },
  word: { label: "文档", icon: "W", tone: "blue" },
  image: { label: "图片", icon: "图", tone: "green" },
  video: { label: "视频", icon: "播", tone: "purple" },
};

function openCourseware(id: string, share = false) {
  uni.navigateTo({ url: `/pages/courseware-detail/index?id=${encodeURIComponent(id)}${share ? "&share=1" : ""}` });
}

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
  <view class="courseware-page">
    <view class="courseware-hero">
      <view class="hero-orbit hero-orbit--one" />
      <view class="hero-orbit hero-orbit--two" />
      <view class="hero-topline">
        <view class="hero-icon">课</view>
        <view class="hero-copy">
          <text class="hero-title">{{ canUpload ? "课件云盘" : "课堂课件" }}</text>
          <text class="hero-subtitle">{{ canUpload ? "查看和上传教学课件" : "查看分享给你或相关班级的课堂课件" }}</text>
        </view>
      </view>
      <view class="hero-stat-row">
        <view
          ><text>{{ total }}</text
          ><small>可查看课件</small></view
        >
        <view class="hero-divider" />
        <view
          ><text>{{ courseTabs.length - 1 }}</text
          ><small>覆盖课程</small></view
        >
        <view class="hero-divider" />
        <view
          ><text>{{ heroClassLabel }}</text
          ><small>当前班级</small></view
        >
      </view>
    </view>
    <view v-if="canUpload && (!activeFolder || activeFolder.can_manage)" class="upload-panel">
      <button v-if="!showUpload" type="primary" @tap="openUpload">上传课件</button>
      <template v-else>
        <view class="upload-heading"><text>上传课件</text><button size="mini" :disabled="uploading" @tap="closeUpload">取消</button></view>
        <text class="upload-label">所属课程</text>
        <picker :range="courses" range-key="label" :value="courseIndex < 0 ? 0 : courseIndex" :disabled="loadingCourses || uploading || !courses.length" @change="courseIndex = Number($event.detail.value); folderIndex = 0">
          <view class="upload-field">{{ loadingCourses ? "正在加载课程…" : courses[courseIndex]?.label || "请选择课程" }} ▾</view>
        </picker>
        <template v-if="uploadFolders.length > 1">
          <text class="upload-label">保存位置</text>
          <picker :range="uploadFolders" range-key="label" :value="folderIndex" :disabled="uploading" @change="folderIndex = Number($event.detail.value)">
            <view class="upload-field">{{ uploadFolders[folderIndex]?.label || "根目录" }} ▾</view>
          </picker>
        </template>
        <text class="upload-label">课件名称</text>
        <input v-model="uploadName" class="upload-field" :maxlength="128" :disabled="uploading" placeholder="请输入课件名称" />
        <text class="upload-label">课件说明（选填）</text>
        <textarea v-model="description" class="upload-field upload-description" :maxlength="500" :disabled="uploading" placeholder="填写课件内容或使用说明" />
        <button :disabled="uploading" @tap="chooseCourseware">{{ uploadFile ? "更换文件" : "选择文件" }}</button>
        <text class="upload-file">{{ uploadFile?.name || "支持 PPT、PDF、Word、图片、视频，单个文件最大 100 MB" }}</text>
        <text v-if="uploadError" class="upload-error">{{ uploadError }}</text>
        <button type="primary" :loading="uploading" :disabled="uploading || loadingCourses || !courses.length" @tap="submitUpload">确认上传</button>
      </template>
    </view>

    <view class="page-content">
      <view class="search-box">
        <text class="search-icon">⌕</text>
        <input
          v-model="keyword"
          placeholder="搜索课件、课程或教师"
          placeholder-class="search-placeholder"
          confirm-type="search"
          @confirm="load"
        />
        <text v-if="keyword" class="clear-icon" @tap="keyword = ''; load()">×</text>
      </view>

      <view v-if="activeFolder" class="folder-location">
        <button size="mini" @tap="openFolder(null)">根目录</button>
        <view v-for="(folder, index) in activePath" :key="folder.id" class="folder-path-segment">
          <text>/</text>
          <text v-if="index === activePath.length - 1">{{ folder.folder_name }}</text>
          <button v-else size="mini" @tap="openFolder(folder)">{{ folder.folder_name }}</button>
        </view>
      </view>
      <scroll-view v-else scroll-x class="course-tabs" :show-scrollbar="false">
        <view class="tab-row">
          <view
            v-for="course in courseTabs"
            :key="course"
            class="course-tab pressable"
            :class="{ active: activeCourse === course }"
            @tap="activeCourse = course"
            >{{ course }}</view
          >
        </view>
      </scroll-view>

      <view v-if="visibleFolders.length" class="courseware-list">
        <view v-for="folder in visibleFolders" :key="folder.id" class="courseware-card pressable" @tap="openFolder(folder)">
          <view class="file-cover file-cover--orange"><text class="file-letter">📁</text></view>
          <view class="file-info">
            <view class="file-title-row">
              <text class="file-title">{{ folder.folder_name }}</text>
              <text class="chevron">›</text>
            </view>
            <view class="course-line"><text class="course-badge">{{ folder.course_name }}</text></view>
          </view>
        </view>
      </view>

      <view class="list-heading">
        <view
          ><text>{{ activeFolder || canUpload ? "课件" : "已分享给我的课件" }}</text
          ><small>{{
            errorMsg || "展示本人和相关班级可查看的内容"
          }}</small></view
        >
        <text class="result-count">{{ visibleItems.length }} 份</text>
      </view>

      <view v-if="visibleItems.length" class="courseware-list">
        <view
          v-for="item in visibleItems"
          :key="item.id"
          class="courseware-card pressable"
          @tap="openCourseware(item.id)"
        >
          <view
            class="file-cover"
            :class="'file-cover--' + fileMeta[item.fileType].tone"
          >
            <text class="file-letter">{{ fileMeta[item.fileType].icon }}</text>
            <text class="file-extension">{{ item.extension }}</text>
          </view>
          <view class="file-info">
            <view class="file-title-row">
              <text class="file-title">{{ item.title }}</text
              ><text class="chevron">›</text>
            </view>
            <view class="course-line">
              <text class="course-badge">{{ item.courseName }}</text>
              <text>{{ item.teacherName }}老师</text>
            </view>
            <view class="file-meta">
              <text>{{ item.publishedAt.slice(5, 16) }}</text
              ><text>·</text><text>{{ item.extension }}</text
              ><text>·</text><text>{{ item.sizeLabel }}</text>
            </view>
            <button v-if="item.canShare" size="mini" class="share-shortcut" @tap.stop="openCourseware(item.id, true)">分享给班级</button>
          </view>
        </view>
      </view>

      <view v-else-if="loading" class="empty-state card">
        <text class="empty-icon">⏳</text>
        <text class="empty-title">正在加载课件…</text>
      </view>
      <view v-else-if="errorMsg" class="empty-state card">
        <text class="empty-icon">⚠️</text>
        <text class="empty-title">课件加载失败</text>
        <text class="empty-copy">{{ errorMsg }}</text>
      </view>
      <view v-else class="empty-state card">
        <text class="empty-icon">📚</text>
        <text class="empty-title">没有找到相关课件</text>
        <text class="empty-copy">{{ activeFolder ? "当前文件夹没有符合条件的课件" : "可打开文件夹，或换个课程和关键词试试" }}</text>
      </view>

      <view class="access-note">
        <text class="access-icon">✓</text>
        <view
          ><text>课件访问权限已验证</text
          ><small>可查看分享给你或相关班级的课件</small></view
        >
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.folder-location {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12rpx;
  margin: 20rpx 0;
}

.folder-path-segment {
  display: flex;
  gap: 12rpx;
  align-items: center;
  min-width: 0;
  overflow-wrap: anywhere;
}

.folder-location button {
  min-width: 0;
  margin: 0;
}

.share-shortcut { margin: 12rpx 0 0; color: #1769e0; background: #edf4ff; }
.upload-panel { margin: 24rpx; padding: 22rpx; display: flex; flex-direction: column; gap: 14rpx; background: #fff; border-radius: 20rpx; }
.upload-panel button { margin: 0; }
.upload-heading { display: flex; justify-content: space-between; align-items: center; font-size: 32rpx; font-weight: 650; }
.upload-label { font-size: 26rpx; color: #34546c; }
.upload-field { box-sizing: border-box; width: 100%; min-height: 82rpx; padding: 18rpx; background: #f3f7fc; border-radius: 12rpx; font-size: 28rpx; }
.upload-description { height: 150rpx; }
.upload-file,.upload-error { display: block; font-size: 24rpx; line-height: 1.5; overflow-wrap: anywhere; }
.upload-file { color: #65768a; }
.upload-error { color: #b23224; }
.courseware-page {
  min-height: 100vh;
  padding-bottom: calc(40rpx + env(safe-area-inset-bottom));
  background: #f4f7fb;
}
.courseware-hero {
  position: relative;
  height: 390rpx;
  padding: 46rpx 34rpx 0;
  overflow: hidden;
  color: #fff;
  background: linear-gradient(145deg, #0750aa, #176fe0 62%, #3395ed);
  border-radius: 0 0 52rpx 52rpx;
}
.hero-orbit {
  position: absolute;
  border: 2rpx solid rgba(255, 255, 255, 0.13);
  border-radius: 50%;
}
.hero-orbit--one {
  top: -190rpx;
  right: -50rpx;
  width: 470rpx;
  height: 470rpx;
}
.hero-orbit--two {
  right: 220rpx;
  bottom: -300rpx;
  width: 420rpx;
  height: 420rpx;
}
.hero-topline {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 24rpx;
}
.hero-icon {
  display: flex;
  width: 92rpx;
  height: 92rpx;
  align-items: center;
  justify-content: center;
  color: #1769e0;
  background: #fff;
  border: 6rpx solid rgba(255, 255, 255, 0.25);
  border-radius: 28rpx;
  font-size: 38rpx;
  font-weight: 800;
  box-shadow: 0 14rpx 35rpx rgba(0, 36, 92, 0.22);
}
.hero-copy {
  display: flex;
  flex-direction: column;
}
.hero-title {
  font-size: 42rpx;
  font-weight: 750;
}
.hero-subtitle {
  margin-top: 10rpx;
  color: rgba(255, 255, 255, 0.75);
  font-size: 23rpx;
}
.hero-stat-row {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  margin-top: 55rpx;
}
.hero-stat-row > view:not(.hero-divider) {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
}
.hero-stat-row text {
  max-width: 190rpx;
  overflow: hidden;
  font-size: 31rpx;
  font-weight: 750;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.hero-stat-row small {
  margin-top: 8rpx;
  color: rgba(255, 255, 255, 0.68);
  font-size: 20rpx;
}
.hero-divider {
  width: 2rpx;
  height: 52rpx;
  background: rgba(255, 255, 255, 0.18);
}
.page-content {
  position: relative;
  z-index: 2;
  margin-top: -38rpx;
  padding: 0 28rpx;
}
.search-box {
  display: flex;
  height: 82rpx;
  align-items: center;
  padding: 0 25rpx;
  background: #fff;
  border: 1rpx solid rgba(24, 50, 86, 0.06);
  border-radius: 24rpx;
  box-shadow: 0 14rpx 38rpx rgba(21, 65, 118, 0.11);
}
.search-box input {
  height: 100%;
  flex: 1;
  font-size: 26rpx;
}
.search-icon {
  margin-right: 16rpx;
  color: #8090a5;
  font-size: 34rpx;
}
.clear-icon {
  padding: 10rpx;
  color: #9aa5b4;
  font-size: 34rpx;
}
.search-placeholder {
  color: #a1aab7;
}
.course-tabs {
  width: 100%;
  margin-top: 26rpx;
  white-space: nowrap;
}
.tab-row {
  display: inline-flex;
  gap: 14rpx;
  padding-right: 28rpx;
}
.course-tab {
  display: inline-flex;
  height: 62rpx;
  align-items: center;
  padding: 0 27rpx;
  color: #657289;
  background: #fff;
  border: 1rpx solid #e7ecf3;
  border-radius: 999rpx;
  font-size: 24rpx;
}
.course-tab.active {
  color: #fff;
  background: #1769e0;
  border-color: #1769e0;
  box-shadow: 0 9rpx 21rpx rgba(23, 105, 224, 0.2);
}
.list-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  margin: 34rpx 4rpx 19rpx;
}
.list-heading > view {
  display: flex;
  flex-direction: column;
}
.list-heading > view > text {
  font-size: 31rpx;
  font-weight: 700;
}
.list-heading small {
  margin-top: 7rpx;
  color: #919cab;
  font-size: 20rpx;
}
.result-count {
  color: #7f8b9e;
  font-size: 23rpx;
}
.courseware-list {
  display: flex;
  flex-direction: column;
  gap: 18rpx;
}
.courseware-card {
  display: flex;
  min-height: 176rpx;
  align-items: center;
  padding: 22rpx;
  background: #fff;
  border: 1rpx solid rgba(24, 50, 86, 0.05);
  border-radius: 28rpx;
  box-shadow: 0 10rpx 30rpx rgba(22, 58, 105, 0.055);
}
.file-cover {
  display: flex;
  width: 112rpx;
  height: 132rpx;
  flex: 0 0 112rpx;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border-radius: 22rpx;
}
.file-letter {
  font-size: 44rpx;
  font-weight: 850;
  line-height: 1;
}
.file-extension {
  margin-top: 13rpx;
  font-size: 18rpx;
  font-weight: 700;
  letter-spacing: 1rpx;
}
.file-cover--orange {
  color: #cc6619;
  background: #fff0df;
}
.file-cover--red {
  color: #d84250;
  background: #ffebed;
}
.file-cover--blue {
  color: #1769df;
  background: #eaf2ff;
}
.file-cover--green {
  color: #148861;
  background: #e7f7f0;
}
.file-cover--purple {
  color: #7550c6;
  background: #f0ebff;
}
.file-info {
  min-width: 0;
  flex: 1;
  margin-left: 22rpx;
}
.file-title-row {
  display: flex;
  align-items: flex-start;
}
.file-title {
  display: -webkit-box;
  flex: 1;
  overflow: hidden;
  font-size: 28rpx;
  font-weight: 700;
  line-height: 1.45;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.course-line {
  display: flex;
  align-items: center;
  gap: 13rpx;
  margin-top: 13rpx;
  color: #69778b;
  font-size: 21rpx;
}
.course-badge {
  padding: 5rpx 12rpx;
  color: #1769df;
  background: #edf4ff;
  border-radius: 9rpx;
}
.file-meta {
  display: flex;
  gap: 9rpx;
  margin-top: 13rpx;
  color: #98a2b0;
  font-size: 20rpx;
}
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
}
.empty-title {
  color: #445269;
  font-weight: 650;
}
.empty-copy {
  margin-top: 8rpx;
  font-size: 22rpx;
}
.access-note {
  display: flex;
  align-items: center;
  gap: 17rpx;
  padding: 22rpx 25rpx;
  margin-top: 25rpx;
  color: #1769df;
  background: #eaf2ff;
  border-radius: 22rpx;
}
.access-icon {
  display: flex;
  width: 42rpx;
  height: 42rpx;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: #1769df;
  border-radius: 50%;
  font-size: 22rpx;
  font-weight: 800;
}
.access-note > view {
  display: flex;
  flex-direction: column;
}
.access-note > view > text {
  font-size: 24rpx;
  font-weight: 650;
}
.access-note small {
  margin-top: 4rpx;
  color: #6c87aa;
  font-size: 20rpx;
}
</style>
