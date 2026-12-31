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
  width?: number;
  height?: number;
  ocr_tokens?: DrawingMark[];
  tokens?: DrawingMark[];
  ocr_blocks?: DrawingMark[];
  [key: string]: unknown;
};

const props = defineProps<{
  imageUrl: string;
  directImage?: boolean;
  continuous?: boolean;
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
const viewport = ref<HTMLElement>();
const frame = ref({ width: 0, height: 0 });
const aspect = ref(1);
const offset = ref({ x: 0, y: 0 });
const dragging = ref(false);
let drag: { id: number; x: number; y: number } | undefined;
let suppressClick = false;

// 100% 表示整页适应预览区。图像与标注共用同一个定位容器。
const paperWidth = computed(() => {
  const { width, height } = frame.value;
  return (
    (Math.max(1, Math.min(width - 32, (height - 32) * aspect.value)) *
      zoom.value) /
    100
  );
});
function moveTo(x: number, y: number) {
  // 允许把边缘移到视野中间，同时始终留出可拖回的区域。
  const limit = (distance: number, size: number, paper: number) => {
    const bound = Math.max(0, (size + paper) / 2 - Math.min(40, paper / 2));
    return Math.max(-bound, Math.min(bound, distance));
  };
  offset.value = {
    x: limit(x, frame.value.width, paperWidth.value),
    y: limit(y, frame.value.height, paperWidth.value / aspect.value),
  };
}
watch(viewport, (el, _, cleanup) => {
  if (!el) return;
  const measure = () => {
    if (!el.clientWidth || !el.clientHeight) return;
    const previous = paperWidth.value;
    frame.value = { width: el.clientWidth, height: el.clientHeight };
    const ratio = paperWidth.value / previous;
    moveTo(offset.value.x * ratio, offset.value.y * ratio);
  };
  measure();
  const observer = new ResizeObserver(measure);
  observer.observe(el);
  cleanup(() => observer.disconnect());
});
function fit() {
  zoom.value = 100;
  offset.value = { x: 0, y: 0 };
  drag = undefined;
  dragging.value = false;
}
function imageReady(event: Event) {
  const img = event.target as HTMLImageElement;
  aspect.value = img.naturalWidth / img.naturalHeight;
  loading.value = false;
}
function changeZoom(step: number, x = 0, y = 0) {
  const next = Math.min(800, Math.max(20, zoom.value + step));
  if (next === zoom.value) return;
  const ratio = next / zoom.value;
  zoom.value = next;
  moveTo(x + (offset.value.x - x) * ratio, y + (offset.value.y - y) * ratio);
}
function wheel(event: WheelEvent) {
  if (props.continuous && !event.ctrlKey && !event.metaKey) return;
  if (!event.deltaY || !viewport.value || loading.value || error.value) return;
  event.preventDefault();
  const rect = viewport.value.getBoundingClientRect();
  changeZoom(
    event.deltaY < 0 ? 20 : -20,
    event.clientX - rect.left - rect.width / 2,
    event.clientY - rect.top - rect.height / 2,
  );
}
function startDrag(event: PointerEvent) {
  if (event.button !== 0 || !event.isPrimary || loading.value || error.value)
    return;
  suppressClick = false;
  drag = { id: event.pointerId, x: event.clientX, y: event.clientY };
  // 捕获到实际命中的元素，单击标注仍能触发原有选择操作。
  (event.target as Element).setPointerCapture(event.pointerId);
}
function pan(event: PointerEvent) {
  if (!drag || drag.id !== event.pointerId) return;
  const dx = event.clientX - drag.x;
  const dy = event.clientY - drag.y;
  if (!dragging.value && Math.hypot(dx, dy) < 4) return;
  suppressClick = dragging.value = true;
  moveTo(offset.value.x + dx, offset.value.y + dy);
  drag.x = event.clientX;
  drag.y = event.clientY;
}
function stopDrag(event: PointerEvent) {
  if (drag?.id !== event.pointerId) return;
  dragging.value = false;
  drag = undefined;
}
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
    fit();
    aspect.value =
      props.page.width && props.page.height
        ? props.page.width / props.page.height
        : 1;
    loading.value = true;
    error.value = "";
    imageSource.value = "";
    // 图片附件使用文件服务签发的地址，直接加载以兼容跨域存储。
    if (props.directImage) {
      imageSource.value = url;
      return;
    }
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
  error.value = "当前页预览读取失败，请刷新后重试，也可下载原件查看。";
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
          aria-label="缩小图纸"
          :disabled="zoom <= 20"
          @click="changeZoom(-20)"
          >−</el-button
        ><span>{{ zoom }}%</span
        ><el-button
          size="small"
          aria-label="放大图纸"
          :disabled="zoom >= 800"
          @click="changeZoom(20)"
          >＋</el-button
        >
        <el-button size="small" @click="fit">适应窗口</el-button>
      </div>
    </div>
    <div
      ref="viewport"
      class="drawing-scroll"
      v-loading="loading"
      :class="{ dragging }"
      :aria-label="continuous ? '滚轮翻看，Ctrl 加滚轮缩放，左键拖动平移，双击适应窗口' : '滚轮缩放，左键拖动平移，双击适应窗口'"
      @wheel="wheel"
      @pointerdown="startDrag"
      @pointermove="pan"
      @pointerup="stopDrag"
      @pointercancel="stopDrag"
      @lostpointercapture="stopDrag"
      @click.capture="suppressClick && $event.stopPropagation()"
      @dblclick.prevent="!suppressClick && fit()"
    >
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <div
        v-if="!error"
        class="drawing-paper"
        :style="{
          width: paperWidth + 'px',
          transform:
            'translate(-50%, -50%) translate(' +
            offset.x +
            'px,' +
            offset.y +
            'px)',
        }"
      >
        <img
          v-if="imageSource"
          :src="imageSource"
          :width="page.width"
          :height="page.height"
          :alt="`第 ${page.number} 页图纸预览`"
          draggable="false"
          @load="imageReady"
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
  flex-wrap: wrap;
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
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.inline-actions :deep(.el-switch__label) {
  font-size: 11px;
}
.drawing-scroll {
  position: relative;
  overflow: hidden;
  user-select: none;
  touch-action: none;
  cursor: grab;
  border: 1px solid #dce2e7;
  background: #e8edf1;
  height: clamp(400px, 62vh, 850px);
}
.drawing-scroll.dragging,
.drawing-scroll.dragging * {
  cursor: grabbing;
}
.drawing-paper {
  position: absolute;
  top: 50%;
  left: 50%;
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
