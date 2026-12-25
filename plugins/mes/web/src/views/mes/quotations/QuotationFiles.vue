<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import { http, getHttpErrorMessage } from "@/utils/http";
import type { MesDrawingPreviewPage } from "@plugins/mes/web/src/api/mes";
import DrawingView from "../quoting/components/DrawingView.vue";
import { assignRoles, primaryRole, download, request, type QuoteFile, type QuoteLine } from "./api";

const props = defineProps<{ line: QuoteLine; quoteId?: string; editable: boolean; busy: boolean }>();
defineEmits<{ pick: [] }>();
const pending = ref(false);
const visible = ref(false);
const image = ref("");
const title = ref("");
const path = ref("");
const pages = ref<MesDrawingPreviewPage[]>([]);
const page = ref(0);
const base = computed(() => "/" + props.quoteId + "/lines/" + props.line.id);
function label(file: QuoteFile) {
  if (file.role_key === "drawing") return "主图纸";
  if (file.role_key === "model") return "主模型";
  return { drawing: "补充图纸", model: "补充模型", extra: "参考资料" }[primaryRole(file)];
}
function promote(file: QuoteFile) {
  const role = primaryRole(file);
  for (const current of props.line.files)
    if (current.role_key === role) current.role_key = "extra";
  file.role_key = role;
}
function remove(file: QuoteFile) {
  props.line.files = assignRoles(props.line.files.filter(f => f.attachment_id !== file.attachment_id));
}
async function open(file?: QuoteFile, preview = false) {
  if (pending.value) return;
  pending.value = true;
  try {
    if (!file) {
      await download("/api/mes/quotations" + base.value + "/attachments", props.line.drawing_no + ".zip");
      return;
    }
    if (preview && file.kind === "pdf") {
      path.value = base.value + "/files/" + file.attachment_id + "/preview";
      pages.value = (await request<{ pages: MesDrawingPreviewPage[] }>(path.value)).pages;
      if (!pages.value.length) throw Error("没有可预览的页面");
      page.value = 0;
      image.value = "";
    } else {
      const result = await http.request<{ data: { url: string } }>("get", "/api/files/" + file.attachment_id + "/url");
      if (!preview) {
        const link = document.createElement("a");
        link.href = result.data.url;
        link.download = file.name;
        link.rel = "noopener noreferrer";
        link.target = "_blank";
        link.click();
        return;
      }
      image.value = result.data.url;
    }
    title.value = file.name;
    visible.value = true;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "附件读取失败"));
  } finally {
    pending.value = false;
  }
}
</script>
<template>
  <div v-for="file in line.files" :key="file.attachment_id" class="attachment">
    <div class="filename" :title="file.name">{{ file.name }}</div>
    <el-tag size="small" :type="file.role_key === 'extra' ? 'info' : 'primary'">{{ label(file) }}</el-tag>
    <el-button v-if="!editable && (file.kind === 'pdf' || /\.(png|jpe?g)$/i.test(file.name))"
      link type="primary" :disabled="pending" @click="open(file, true)">预览</el-button>
    <el-button link type="success" :disabled="pending" @click="open(file)">下载</el-button>
    <el-button v-if="editable && file.role_key === 'extra' && primaryRole(file) !== 'extra'"
      link type="primary" :disabled="busy" @click="promote(file)">设为{{ primaryRole(file) === "drawing" ? "主图纸" : "主模型" }}</el-button>
    <el-button v-if="editable" link type="danger" :disabled="busy" @click="remove(file)">移除</el-button>
  </div>
  <ActionButton v-if="editable" intent="upload" size="small" :disabled="busy || line.files.length >= 20"
    @click="$emit('pick')">添加附件（{{ line.files.length }}/20）</ActionButton>
  <ActionButton v-else-if="line.files.length && line.id" intent="download" size="small" :disabled="pending"
    @click="open()">下载附件包（{{ line.files.length }}）</ActionButton>
  <el-dialog v-if="visible" v-model="visible" append-to-body width="85%" :title="title">
    <DrawingView v-if="image" :key="image" :page="{ number: 1 }" :image-url="image" direct-image />
    <template v-else>
      <el-select v-if="pages.length > 1" v-model="page" style="width:130px">
        <el-option v-for="(p,i) in pages" :key="p.number" :value="i" :label="'第 ' + p.number + ' 页'" />
      </el-select>
      <DrawingView :key="page" :page="pages[page]" :image-url="'/api/mes/quotations' + path + '/' + pages[page].number" />
    </template>
  </el-dialog>
</template>
<style scoped>
.attachment { margin-bottom: 8px; }
.filename { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.attachment .el-button { margin-left: 6px; }
</style>
