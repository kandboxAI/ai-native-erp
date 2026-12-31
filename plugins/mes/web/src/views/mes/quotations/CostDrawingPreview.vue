<script setup lang="ts">
import { onBeforeUnmount, ref, shallowRef, type ObjectDirective } from "vue";
import { http, getHttpErrorMessage } from "@/utils/http";
import type { MesDrawingPreviewPage } from "../../../api/mes";
import DrawingView from "../quoting/components/DrawingView.vue";
import { request, type QuoteFile } from "./api";

const props = defineProps<{ file: QuoteFile; index: number; lineId: string; quoteId: string }>();
type Page = Pick<MesDrawingPreviewPage, "number"> & Partial<MesDrawingPreviewPage>;
const pages = shallowRef<Page[]>([{ number: 1 }]);
const path = "/" + props.quoteId + "/lines/" + props.lineId + "/files/" + props.file.attachment_id + "/preview";
const direct = props.file.kind !== "pdf";
const image = ref("");
const ready = ref(false);
const loading = ref(false);
const error = ref("");
const nearby = ref(new Set<number>());
let disposed = false;
let observer: IntersectionObserver | undefined;

async function load() {
  if (loading.value || disposed) return;
  error.value = "";
  loading.value = true;
  try {
    if (direct) {
      const result = await http.request<{ data: { url: string } }>("get", "/api/files/" + props.file.attachment_id + "/url");
      if (!result.data.url) throw Error("图片地址不可用");
      if (!disposed) image.value = result.data.url;
    } else {
      const result = await request<{ pages: MesDrawingPreviewPage[] }>(path);
      if (!result.pages.length) throw Error("没有可预览的页面");
      if (!disposed) pages.value = result.pages;
    }
    if (!disposed) ready.value = true;
  } catch (e) {
    if (!disposed) error.value = getHttpErrorMessage(e, "图纸读取失败");
  } finally {
    loading.value = false;
  }
}

// 每份文件先占一页，靠近视口才读附件。远处的高清页卸载后由 DrawingView 释放 Blob。
function visibility(index: number, visible: boolean) {
  if (disposed) return;
  if (!visible) {
    nearby.value.delete(index);
    return;
  }
  nearby.value.add(index);
  if (!ready.value && !error.value) void load();
}

const vNearby: ObjectDirective<HTMLElement, number> = {
  mounted(el, { value }) {
    const Observer = el.ownerDocument.defaultView?.IntersectionObserver;
    if (!Observer) return visibility(value, true);
    observer ??= new Observer(entries => {
      for (const entry of entries)
        visibility(Number(entry.target.getAttribute("data-page-index")), entry.isIntersecting);
    }, { root: el.closest("main"), rootMargin: "120% 0px" });
    observer.observe(el);
  },
  beforeUnmount(el) { observer?.unobserve(el); },
};
onBeforeUnmount(() => {
  disposed = true;
  observer?.disconnect();
});
</script>

<template>
  <section :aria-label="file.name">
    <article v-for="(page, i) in pages" :key="i" v-nearby="i" :data-page-index="i">
      <div class="file-label">
        <strong>{{ index + 1 }} · {{ file.name }}</strong>
        <span v-if="pages.length > 1">第 {{ page.number }} 页 / 共 {{ pages.length }} 页</span>
      </div>
      <div v-if="error" class="message" role="alert">
        {{ error }} <el-button link type="primary" @click="load">重试</el-button>
      </div>
      <DrawingView
        v-else-if="ready && nearby.has(i)"
        :page="page"
        :image-url="direct ? image : '/api/mes/quotations' + path + '/' + page.number"
        :direct-image="direct"
        continuous
      />
      <div v-else class="message">{{ loading ? "正在加载图纸…" : "" }}</div>
    </article>
  </section>
</template>

<style scoped>
article {
  display: flex;
  flex-direction: column;
  height: max(300px, 100cqh);
}
article:not(:last-child), section:not(:last-child) { margin-bottom: 12px; }
.file-label {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 12px;
  padding: 8px 10px;
  overflow-wrap: anywhere;
  background: var(--el-fill-color-light);
}
.file-label span { font-size: 12px; color: var(--el-text-color-secondary); }
.message, article :deep(.drawing-view) {
  flex: 1;
  display: flex;
  min-height: 0;
  flex-direction: column;
}
.message { justify-content: center; align-items: center; gap: 8px; }
article :deep(.drawing-scroll) { flex: 1; height: auto; }
</style>
