<script setup lang="ts">
import { onMounted, ref } from "vue";
import { Box, Document, Download, View } from "@element-plus/icons-vue";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getDrawings,
  type Demand,
  type Drawing,
} from "@plugins/pur/web/src/api/pur";
import DrawingDownload from "./DrawingDownload.vue";

const props = defineProps<{
  demand: Pick<Demand, "id" | "number" | "product" | "drawing">;
  packageUrl?: string;
  loadFiles?: () => Promise<Drawing[]>;
}>();
defineEmits<{ closed: [] }>();
const open = ref(true);
const loading = ref(true);
const error = ref("");
const files = ref<Drawing[]>([]);
const preview = ref<Drawing>();

async function load() {
  loading.value = true;
  error.value = "";
  try {
    files.value = props.loadFiles
      ? await props.loadFiles()
      : (await getDrawings(props.demand.id)).data;
  } catch (e) {
    error.value = getHttpErrorMessage(e, "图纸加载失败，请重试");
  } finally {
    loading.value = false;
  }
}
onMounted(load);

function isPdf(file: Drawing) {
  return /\.pdf$/i.test(file.file_name);
}
function description(file: Drawing) {
  const ext = file.file_name.match(/\.([a-z0-9_]+)$/i)?.[1].toUpperCase();
  const kind = isPdf(file)
    ? "PDF 图纸"
    : /^(STEP|STP|IGS|IGES|X_T|STL)$/.test(ext || "")
      ? ext + " 三维模型"
      : (ext || "") + " 文件";
  const size = file.file_size;
  if (size == null) return kind;
  const label =
    size < 1024
      ? size + " B"
      : size < 1048576
        ? (size / 1024).toFixed(1) + " KB"
        : (size / 1048576).toFixed(1) + " MB";
  return kind + " · " + label;
}
</script>

<template>
  <el-dialog
    v-model="open"
    title="工单图纸"
    width="min(780px, 94vw)"
    top="6vh"
    @closed="$emit('closed')"
  >
    <dl class="summary">
      <div>
        <dt>工单号</dt>
        <dd>{{ demand.number }}</dd>
      </div>
      <div>
        <dt>产品名称</dt>
        <dd>{{ demand.product || "—" }}</dd>
      </div>
      <div>
        <dt>图号 / 版本</dt>
        <dd>{{ demand.drawing || "—" }}</dd>
      </div>
    </dl>
    <div v-loading="loading" class="files">
      <el-empty v-if="error" :image-size="64" :description="error">
        <el-button @click="load">重新加载</el-button>
      </el-empty>
      <el-empty
        v-else-if="!loading && !files.length"
        :image-size="76"
        description="暂无图纸，请先在生产工单上传产品图纸"
      />
      <template v-else-if="files.length">
        <h3>
          图纸文件 <span>（{{ files.length }}）</span>
        </h3>
        <ul>
          <li v-for="file in files" :key="file.id">
            <div class="row">
              <el-icon class="symbol" :class="{ pdf: isPdf(file) }" :size="22">
                <Document v-if="isPdf(file)" /><Box v-else />
              </el-icon>
              <div class="details">
                <el-link
                  :href="file.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  :title="file.file_name"
                  >{{ file.file_name }}</el-link
                >
                <small>{{ description(file) }}</small>
              </div>
              <div class="actions">
                <el-button
                  v-if="isPdf(file)"
                  link
                  type="primary"
                  :icon="View"
                  :aria-expanded="preview?.id === file.id"
                  @click="preview = preview?.id === file.id ? undefined : file"
                >
                  {{ preview?.id === file.id ? "收起" : "预览" }}
                </el-button>
                <el-link
                  type="primary"
                  :icon="Download"
                  :href="file.url"
                  :download="file.file_name"
                  target="_blank"
                  rel="noopener noreferrer"
                  >下载</el-link
                >
              </div>
            </div>
            <iframe
              v-if="preview?.id === file.id"
              :src="file.url"
              :title="file.file_name"
              referrerpolicy="no-referrer"
            />
          </li>
        </ul>
      </template>
    </div>
    <div class="erp-form-actions">
      <div class="erp-form-actions__primary">
        <DrawingDownload
          v-if="files.length"
          :order="false"
          :id="demand.id"
          :number="demand.number"
          :package-url="packageUrl"
        >
          下载本工单图纸
        </DrawingDownload>
        <el-button @click="open = false">关闭</el-button>
      </div>
    </div>
  </el-dialog>
</template>

<style scoped>
.summary {
  display: grid;
  grid-template-columns: 1fr 1.3fr 1fr;
  gap: 12px;
  padding: 14px 16px;
  margin: 0;
  background: var(--el-fill-color-light);
  border-radius: 6px;
}
dt,
small,
h3 span {
  font-size: 13px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}
dd,
h3 {
  font-weight: 600;
  color: var(--el-text-color-primary);
}
dd {
  margin: 5px 0 0;
  overflow-wrap: anywhere;
}
.files {
  min-height: 100px;
}
h3 {
  margin: 20px 0 10px;
  font-size: 14px;
}
ul {
  max-height: 54vh;
  padding: 0;
  margin: 0;
  overflow: auto;
  list-style: none;
  border: 1px solid var(--el-border-color-light);
  border-radius: 6px;
}
li + li {
  border-top: 1px solid var(--el-border-color-lighter);
}
.row,
.actions {
  display: flex;
  gap: 12px;
  align-items: center;
}
.row {
  padding: 12px 16px;
}
.row:hover {
  background: var(--el-fill-color-lighter);
}
.symbol {
  flex: none;
  width: 38px;
  height: 42px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 6px;
}
.pdf {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
}
.details {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
small {
  display: block;
  margin-top: 4px;
}
iframe {
  display: block;
  width: 100%;
  height: 42vh;
  border: none;
}
@media (width <= 560px) {
  .summary {
    grid-template-columns: 1fr;
    gap: 6px;
  }
  dt,
  dd {
    display: inline;
    margin-right: 8px;
  }
  .row {
    flex-wrap: wrap;
    padding: 10px;
  }
  .actions {
    flex-basis: 100%;
    justify-content: flex-end;
  }
}
</style>
