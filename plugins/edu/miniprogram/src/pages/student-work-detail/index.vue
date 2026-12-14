<script setup lang="ts">
import { ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  getWork,
  workMedia,
  workOptions,
  scoreWork,
  publishWork,
  downloadWorkFile,
  type StudentWork,
  type WorkOptions,
  type WorkMedia,
} from "@plugins/edu/miniprogram/src/api/eduStudentWorks";
import { fileUrl } from "@/api/systemFile";
const work = ref<StudentWork>(),
  options = ref<WorkOptions>(),
  media = ref<WorkMedia>();
const score = ref(""),
  comment = ref(""),
  saving = ref(false),
  error = ref(""),
  cover = ref("");
const tip = (err: unknown) =>
  uni.showToast({
    title: err instanceof Error ? err.message : "操作失败",
    icon: "none",
  });
async function load(id: string) {
  error.value = "";
  try {
    const [record, permissions, files] = await Promise.all([
      getWork(id),
      workOptions(),
      workMedia(id),
    ]);
    work.value = record;
    options.value = permissions;
    media.value = files;
    score.value = record.score === null ? "" : String(record.score);
    comment.value = record.comment;
    cover.value = files.cover_url.startsWith("/api/")
      ? await downloadWorkFile(files.cover_url)
      : fileUrl(files.cover_url);
  } catch (err) {
    work.value = undefined;
    media.value = undefined;
    error.value = err instanceof Error ? err.message : "作品读取失败";
    tip(err);
  }
}
function normalizeScore() {
  if (!score.value.trim()) return;
  const value = Number(score.value);
  score.value = Number.isFinite(value) ? String(Math.min(100, Math.max(0, value))) : "";
}
async function saveScore() {
  if (!work.value || !options.value?.canManage || saving.value) return;
  const value = Number(score.value);
  if (
    !score.value.trim() ||
    !Number.isFinite(value) ||
    value < 0 ||
    value > 100 ||
    !comment.value.trim()
  ) {
    tip(new Error("请填写0至100分的评分及评语"));
    return;
  }
  saving.value = true;
  try {
    await scoreWork(work.value.id, value, comment.value.trim());
    await load(work.value.id);
    uni.showToast({ title: "已保存，发布后家长可见", icon: "none" });
  } catch (err) {
    tip(err);
  } finally {
    saving.value = false;
  }
}
async function publish() {
  if (!work.value || !options.value?.canPublish || saving.value) return;
  const confirmation = await new Promise<boolean>((resolve) =>
    uni.showModal({
      title: "发布作品",
      content: "发布后，学生及其已绑定家长可查看作品、评分和评语。",
      success: (r) => resolve(r.confirm),
      fail: () => resolve(false),
    }),
  );
  if (!confirmation) return;
  saving.value = true;
  try {
    await publishWork(work.value.id);
    await load(work.value.id);
    uni.showToast({ title: "已发布" });
  } catch (err) {
    tip(err);
  } finally {
    saving.value = false;
  }
}
async function openFile(item: WorkMedia["materials"][number]) {
  try {
    const path = await downloadWorkFile(item.url);
    if (item.type_code === "image") uni.previewImage({ urls: [path] });
    else
      uni.openDocument({
        filePath: path,
        showMenu: true,
        fail: () => tip(new Error("当前设备无法打开此文件")),
      });
  } catch (err) {
    tip(err);
  }
}
function previewCover() {
  uni.previewImage({ urls: [cover.value] });
}
onLoad((query) => load(String(query?.id || "")));
</script>

<template>
  <view class="detail-page">
    <view v-if="error" class="panel error">{{ error }}</view>
    <template v-if="work">
      <image
        v-if="cover"
        class="cover"
        :src="cover"
        mode="widthFix"
        @tap="previewCover"
      />
      <view class="panel"
        ><text class="title">{{ work.title }}</text
        ><text>{{ work.studentName }} · {{ work.className }}</text
        ><text>{{ work.statusLabel }} · 指导教师：{{ work.instructor }}</text
        ><text>{{ work.description }}</text></view
      >
      <view class="panel"
        ><text class="title">教师评价</text
        ><text>{{ work.score === null ? "待评分" : `${work.score}分` }}</text
        ><text>{{ work.comment || "暂无评语" }}</text></view
      >
      <view v-if="options?.canManage" class="panel">
        <text class="title">评分与评语</text>
        <text>评分（0—100分）</text>
        <input v-model="score" class="score-input" type="digit" maxlength="6" @blur="normalizeScore" placeholder="填写评分" />
        <textarea v-model="comment" maxlength="2000" placeholder="作品评语" />
        <button
          class="primary"
          :loading="saving"
          :disabled="saving"
          @tap="saveScore"
        >
          保存评分与评语
        </button>
        <text>保存新的评分后需再次发布，家长才能查看。</text>
      </view>
      <button
        v-if="options?.canPublish && work.status === 'scored'"
        class="primary"
        :loading="saving"
        :disabled="saving"
        @tap="publish"
      >
        发布给学生及绑定家长
      </button>
      <view v-if="media?.materials.length" class="panel"
        ><text class="title">作品资料</text
        ><view
          v-for="item in media.materials"
          :key="item.id"
          class="file"
          @tap="openFile(item)"
          >{{ item.name }} ›</view
        ></view
      >

    </template>
  </view>
</template>

<style scoped lang="scss">
.detail-page {
  min-height: 100vh;
  background: #f4f7fb;
  padding: 28rpx;
  box-sizing: border-box;
}
.panel {
  display: flex;
  flex-direction: column;
  gap: 22rpx;
  padding: 28rpx;
  border-radius: 20rpx;
  background: #fff;
  margin-bottom: 24rpx;
}
.title {
  font-size: 34rpx;
  font-weight: 600;
}
.cover {
  width: 100%;
  border-radius: 20rpx;
  margin-bottom: 24rpx;
}
input,
textarea {
  background: #f3f4f6;
  padding: 20rpx;
  border-radius: 12rpx;
  width: 100%;
  box-sizing: border-box;
}
.score-input { height: 96rpx; min-height: 96rpx; font-size: 36rpx; line-height: 56rpx; }
.file {
  padding: 24rpx 0;
  border-bottom: 1px solid #eee;
}
.error {
  color: #b91c1c;
}
.primary {
  background: #2563eb;
  color: #fff;
}
</style>
