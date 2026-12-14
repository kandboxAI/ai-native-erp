<script setup lang="ts">
import { computed } from "vue";
const props = defineProps<{ photos: readonly { url?: string | null }[] }>();
const urls = computed(() =>
  props.photos.map((photo) => photo.url).filter((url): url is string => !!url),
);
</script>

<template>
  <div v-if="urls.length" class="patrol-photo-gallery">
    <el-image
      v-for="(url, index) in urls"
      :key="`${index}-${url}`"
      :src="url"
      :preview-src-list="urls"
      :initial-index="index"
      :alt="`现场照片 ${index + 1}`"
      fit="cover"
      preview-teleported
      class="patrol-evidence-photo"
    >
      <template #error><span class="photo-error">照片加载失败</span></template>
    </el-image>
  </div>
  <p v-else class="patrol-empty">暂无可查看的现场照片</p>
</template>

<style scoped>
.patrol-photo-gallery {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}
.patrol-evidence-photo {
  width: 112px;
  height: 88px;
  cursor: zoom-in;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}
.photo-error {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
}
</style>
