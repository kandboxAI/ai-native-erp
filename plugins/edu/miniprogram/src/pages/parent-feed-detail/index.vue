<script setup lang="ts">
import { ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { getLog, parentFacingText, type ClassLog } from "@plugins/edu/miniprogram/src/api/eduClassLog";
import { showApiError } from "@/utils/permissions";
const id = ref(""),
  row = ref<ClassLog | null>(null);
onLoad((options) => {
  id.value = String(options?.id || "");
});
onShow(async () => {
  row.value = null;
  try {
    row.value = await getLog(id.value, true);
  } catch (error) {
    showApiError(error);
  }
});
function preview(src: string) {
  if (row.value?.photos.length)
    uni.previewImage({ current: src, urls: row.value.photos });
}
</script>

<template>
  <view v-if="row" class="page-shell">
    <view class="card">
      <text class="type">{{ row.log_type }}</text>
      <text class="title-md">{{ row.title }}</text>
      <text class="hint"
        >{{ row.class_name }} · {{ row.teacher }} ·
        {{ row.published_at || row.date }}</text
      >
      <text class="body">{{ parentFacingText(row) }}</text>
    </view>
    <view v-if="row.photos.length" class="card">
      <text class="title-md">现场照片</text>
      <view class="photo-grid">
        <image
          v-for="src in row.photos"
          :key="src"
          :src="src"
          class="photo"
          mode="aspectFill"
          @tap="preview(src)"
        />
      </view>
    </view>
  </view>
  <view v-else class="page-shell">
    <view class="empty">未找到已发布内容</view>
  </view>
</template>

<style scoped lang="scss">
.page-shell {
  padding: 16px;
}
.card {
  background: #fff;
  border-radius: 16px;
  padding: 16px;
  margin-bottom: 12px;
}
.type {
  color: #1769e0;
  font-size: 12px;
}
.title-md {
  display: block;
  margin-top: 6px;
  font-size: 17px;
  font-weight: 700;
}
.hint {
  display: block;
  margin-top: 8px;
  color: #8792a3;
  font-size: 12px;
}
.body {
  display: block;
  margin-top: 14px;
  line-height: 1.6;
  color: #374151;
  font-size: 14px;
}
.photo-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}
.photo {
  width: 96px;
  height: 96px;
  border-radius: 10px;
}
.empty {
  margin-top: 48px;
  text-align: center;
  color: #8792a3;
}
</style>
