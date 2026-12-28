<script setup lang="ts">
import { onBeforeUnmount, onDeactivated, ref, shallowRef, watch, watchEffect } from "vue";
import { ElMessage } from "element-plus";
import type { QuoteLine } from "./api";
import CostDrawingPreview from "./CostDrawingPreview.vue";

const props = defineProps<{ line?: QuoteLine; quoteId: string }>();
const root = shallowRef<HTMLElement>();
const fullscreen = ref(false);
const hint = ref("");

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
      <CostDrawingPreview v-if="line" :key="line.id" :line="line" :quote-id="quoteId" detached>
        <template #actions>
          <span v-if="hint">{{ hint }}</span>
          <el-button type="primary" plain size="small" @click="toggleFullscreen">{{
            fullscreen ? "退出全屏" : "全屏预览"
          }}</el-button>
        </template>
      </CostDrawingPreview>
      <p v-else>当前没有匹配的货品</p>
    </div>
  </Teleport>
</template>

<style scoped>
.drawing-window {
  padding: 12px;
  box-sizing: border-box;
  height: 100vh;
  overflow: auto;
  color: var(--el-text-color-primary);
  background: var(--el-bg-color);
  font-size: 14px;
}
</style>
