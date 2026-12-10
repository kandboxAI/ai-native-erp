<script setup lang="ts">
import { computed } from "vue";
import { repairImageUrl, type RepairImage } from "@plugins/edu/miniprogram/src/api/eduRepairOrder";

const props = defineProps<{ images: RepairImage[] }>();
const paths = computed<Record<string, string>>(() =>
  Object.fromEntries(props.images.map(image => [image.id, repairImageUrl(image)])),
);

function preview(id: string) {
  const urls = props.images
    .map(item => paths.value[item.id])
    .filter((path): path is string => Boolean(path));
  const current = paths.value[id];
  if (current) uni.previewImage({ current, urls });
}
</script>

<template>
  <view v-if="images.length" class="gallery">
    <view v-for="image in images" :key="image.id" class="cell" @tap="preview(image.id)">
      <image v-if="paths[image.id]" :src="paths[image.id]" mode="aspectFill" />
      <view v-else class="loading">加载中</view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.gallery{display:flex;flex-wrap:wrap;gap:12rpx;margin-top:14rpx}.cell,.cell image,.loading{width:150rpx;height:150rpx;border-radius:14rpx}.loading{display:flex;align-items:center;justify-content:center;color:#8b98a8;background:#f0f3f7;font-size:19rpx}
</style>
