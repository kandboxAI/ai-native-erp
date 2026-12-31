<script setup lang="ts">
import { computed, onBeforeUnmount, onDeactivated, ref, shallowRef, watch, watchEffect } from "vue";
import { ElMessage } from "element-plus";
import { canPreviewDrawing, type QuoteLine } from "./api";
import CostDrawingPreview from "./CostDrawingPreview.vue";

const props = defineProps<{ line?: QuoteLine; quoteId: string }>();
const root = shallowRef<HTMLElement>();
const fullscreen = ref(false);
const hint = ref("");
const drawings = computed(() => (props.line?.files || [])
  .filter(canPreviewDrawing)
  .sort((a, b) => Number(b.role_key === "drawing") - Number(a.role_key === "drawing")));

function close() {
  const popup = root.value?.ownerDocument.defaultView;
  if (!popup) return;
  root.value = undefined;
  window.removeEventListener("pagehide", close);
  if (!popup.closed) popup.close();
}

// 必须在用户点击事件中同步打开。预览组件仍使用主窗口的登录会话和鉴权请求。
function open(focus = true) {
  const active = root.value?.ownerDocument.defaultView;
  if (active && !active.closed) {
    if (focus) active.focus();
    return;
  }
  const popup = window.open("", "_blank", "popup=yes,width=1200,height=850,resizable=yes,scrollbars=yes");
  if (!popup) {
    ElMessage.warning("图纸窗口被拦截，请允许本站弹出窗口后重试");
    return;
  }
  popup.opener = null;
  const doc = popup.document;
  doc.documentElement.lang = "zh-CN";
  doc.documentElement.className = document.documentElement.className;
  document
    .querySelectorAll('style, link[rel="stylesheet"]')
    .forEach((style) => doc.head.appendChild(style.cloneNode(true)));
  doc.body.style.margin = "0";
  root.value = doc.body.appendChild(doc.createElement("div"));
  fullscreen.value = false;
  hint.value = "";
  doc.addEventListener("fullscreenchange", () => {
    if (root.value?.ownerDocument === doc) fullscreen.value = !!doc.fullscreenElement;
  });
  popup.addEventListener(
    "pagehide",
    () => {
      if (root.value?.ownerDocument === doc) {
        root.value = undefined;
        window.removeEventListener("pagehide", close);
      }
    },
    { once: true },
  );
  window.addEventListener("pagehide", close);
}

async function toggleFullscreen() {
  const doc = root.value?.ownerDocument;
  if (!doc) return;
  try {
    hint.value = "";
    if (doc.fullscreenElement) await doc.exitFullscreen();
    else await doc.documentElement.requestFullscreen();
  } catch {
    hint.value = "请使用浏览器全屏快捷键（F11）";
  }
}

watchEffect(() => {
  if (root.value)
    root.value.ownerDocument.title = props.line ? props.line.drawing_no + " · 图纸预览" : "图纸预览";
});
watch(() => props.quoteId, close);
onDeactivated(close);
onBeforeUnmount(close);
defineExpose({ open, close });
</script>

<template>
  <Teleport v-if="root" :to="root">
    <div class="drawing-window">
      <template v-if="line">
        <header>
          <strong>图纸预览 · {{ line.drawing_no }}</strong>
          <span>共 {{ drawings.length }} 份 · 滚轮上下翻看 · Ctrl + 滚轮缩放</span>
          <span v-if="hint">{{ hint }}</span>
          <el-button type="primary" plain size="small" @click="toggleFullscreen">{{
            fullscreen ? "退出全屏" : "全屏预览"
          }}</el-button>
        </header>
        <p v-if="!drawings.length">暂无可预览的 PDF 或图片图纸</p>
        <p v-else-if="!quoteId || !line.id">请先保存报价后预览图纸</p>
        <main v-else :key="line.id" aria-label="连续图纸预览" tabindex="0">
          <CostDrawingPreview
            v-for="(file, index) in drawings" :key="file.attachment_id"
            :file="file" :index="index" :line-id="line.id" :quote-id="quoteId"
          />
        </main>
      </template>
      <p v-else>当前没有匹配的货品</p>
    </div>
  </Teleport>
</template>

<style scoped>
.drawing-window {
  padding: 12px;
  box-sizing: border-box;
  height: 100vh;
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow: hidden;
  color: var(--el-text-color-primary);
  background: var(--el-bg-color);
  font-size: 14px;
}
header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 16px;
  overflow-wrap: anywhere;
}
header span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
header :deep(.el-button) { margin-left: auto; }
main {
  flex: 1;
  min-height: 0;
  overflow: auto;
  container-type: size;
}
</style>
