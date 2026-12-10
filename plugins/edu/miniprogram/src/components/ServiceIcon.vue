<script setup lang="ts">
withDefaults(defineProps<{ src?: string }>(), {
  src: "/static/service-icons/apps.png",
});
</script>

<template>
  <image class="service-glyph" :src="src" mode="aspectFit" />
</template>

<style scoped>
.service-glyph {
  display: block;
  width: 40rpx;
  height: 40rpx;
  flex: 0 0 40rpx;
}
</style>
