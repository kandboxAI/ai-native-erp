<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { http } from "@/utils/http";

type DrawingMark = {
  id?: string;
  text?: string;
  label?: string;
  bbox?: number[];
  dimension_candidate?: boolean;
  [key: string]: unknown;
};
type DrawingPage = {
  number: number;
  width: number;
  height: number;
  ocr_tokens?: DrawingMark[];
  tokens?: DrawingMark[];
  ocr_blocks?: DrawingMark[];
  [key: string]: unknown;
};

const props = defineProps<{
  imageUrl: string;
  page: DrawingPage;
  selected?: DrawingMark | null;
  loadImage?: (url: string) => Promise<Blob>;
}>();
const emit = defineEmits<{ select: [value: DrawingMark] }>();
const imageSource = ref("");
const error = ref("");
const loading = ref(false);
const showLabels = ref(true);
const zoom = ref(100);
const tokens = computed(() =>
  (props.page.ocr_tokens ?? props.page.tokens ?? [])
    .filter(
      (token): token is DrawingMark & { bbox: number[] } =>
        !!token.dimension_candidate && !!token.bbox,
    )
    .slice(0, 160),
);
const layoutBlocks = computed(() =>
  (props.page.ocr_blocks ?? []).filter(
    (block): block is DrawingMark & { bbox: number[] } => !!block.bbox,
  ),
);
const hasLabels = computed(
  () => layoutBlocks.value.length > 0 || tokens.value.length > 0,
);
const box = (bbox: number[]) => ({
  x: bbox[0] * 1000,
  y: bbox[1] * 1000,
  width: (bbox[2] - bbox[0]) * 1000,
  height: (bbox[3] - bbox[1]) * 1000,
});

async function defaultLoadImage(url: string) {
  return http.request<Blob>("get", url, {
    responseType: "blob",
    timeout: 120000,
  });
}

watch(
  () => props.imageUrl,
  async (url, _, onCleanup) => {
    let disposed = false;
    let objectUrl = "";
    onCleanup(() => {
      disposed = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    });
    loading.value = true;
    error.value = "";
    imageSource.value = "";
    try {
      // 直接复用服务端生成的当前页预览，避免浏览器重复下载和解析整份 PDF。
      const blob = await (props.loadImage ?? defaultLoadImage)(url);
      if (disposed) return;
      objectUrl = URL.createObjectURL(blob);
      imageSource.value = objectUrl;
    } catch (reason) {
      if (!disposed) {
        console.error("图纸预览失败", reason);
        imageFailed();
      }
    }
  },
  { immediate: true },
);

function imageFailed() {
  loading.value = false;
  error.value = "当前页预览读取失败，请刷新后重试，也可下载 PDF 原件查看。";
}
</script>

<template>
  <div class="drawing-view">
    <div class="viewer-toolbar">
      <span
        >第 {{ page.number }} 页<span v-if="hasLabels">
          ·
          {{
            page.ocr_blocks
              ? "图纸识别标注"
              : page.ocr_tokens
                ? "图纸识别标注"
                : "图纸文字标注"
          }}</span
        ></span
      >
      <div class="inline-actions">
        <el-switch
          v-if="hasLabels"
          v-model="showLabels"
          active-text="标注候选"
        /><el-button
          size="small"
          @click="zoom = Math.max(60, zoom - 20)"
          >−</el-button
        ><span>{{ zoom }}%</span
        ><el-button size="small" @click="zoom = Math.min(240, zoom + 20)"
          >＋</el-button
        >
      </div>
    </div>
    <div class="drawing-scroll" v-loading="loading">
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <div class="drawing-paper" :style="{ width: zoom + '%' }">
        <img
          v-if="imageSource"
          :src="imageSource"
          :width="page.width"
          :height="page.height"
          :alt="`第 ${page.number} 页图纸预览`"
          @load="loading = false"
          @error="imageFailed"
        />
        <svg
          v-if="hasLabels"
          viewBox="0 0 1000 1000"
          preserveAspectRatio="none"
          aria-label="图纸证据覆盖层"
        >
          <g
            v-if="showLabels"
            v-for="block in layoutBlocks"
            :key="block.id"
            class="layout-region"
            @click="emit('select', block)"
          >
            <title>{{ block.label }}：{{ block.text }}</title>
            <rect v-bind="box(block.bbox)" />
          </g>
          <g
            v-if="showLabels"
            v-for="(token, index) in tokens"
            :key="token.id"
            class="dimension-mark"
            @click="emit('select', token)"
          >
            <title>{{ token.text }}（标注候选，需复核）</title>
            <rect v-bind="box(token.bbox || [])" />
            <circle
              :cx="(token.bbox?.[0] || 0) * 1000"
              :cy="Math.max(8, (token.bbox?.[1] || 0) * 1000 - 5)"
              r="6"
            />
            <text
              :x="(token.bbox?.[0] || 0) * 1000"
              :y="Math.max(8, (token.bbox?.[1] || 0) * 1000 - 5) + 2"
            >
              {{ Number(index) + 1 }}
            </text>
          </g>
          <rect
            v-if="selected?.bbox"
            v-bind="box(selected.bbox)"
            class="selected-evidence"
          />
        </svg>
      </div>
    </div>
  </div>
</template>

<style scoped>
.viewer-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 11px;
  background: #fafbfc;
  padding: 8px 10px;
  border: 1px solid #dce2e7;
  border-bottom: 0;
}
.inline-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}
.inline-actions :deep(.el-switch__label) {
  font-size: 11px;
}
.drawing-scroll {
  overflow: auto;
  border: 1px solid #dce2e7;
  background: #e8edf1;
  height: clamp(400px, 62vh, 850px);
  padding: 16px;
}
.drawing-paper {
  position: relative;
  min-width: 320px;
  background: #fff;
  line-height: 0;
  box-shadow: 0 1px 4px #0002;
}
.drawing-paper img {
  display: block;
  width: 100%;
  height: auto;
}
.drawing-paper svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
.layout-region {
  pointer-events: all;
  cursor: pointer;
}
.layout-region rect {
  fill: #46957b0a;
  stroke: #43836e;
  stroke-width: 0.8;
  stroke-dasharray: 3 2;
}
.dimension-mark {
  pointer-events: all;
  cursor: pointer;
}
.dimension-mark rect {
  fill: #2475cb12;
  stroke: #337abd;
  stroke-width: 0.55;
}
.dimension-mark circle {
  fill: #2366ad;
}
.dimension-mark text {
  fill: #fff;
  font-size: 5px;
  text-anchor: middle;
  font-family: sans-serif;
}
.dimension-mark:hover rect {
  fill: #e8a22a55;
}
.selected-evidence {
  fill: #eeab2730;
  stroke: #bd7c17;
  stroke-width: 2;
}
</style>
