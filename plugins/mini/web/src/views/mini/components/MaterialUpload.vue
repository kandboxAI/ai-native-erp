<script setup lang="ts">
import { ref } from "vue";
import { ElMessage } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import { uploadFile, discardFile } from "@/api/systemFile";
import { getHttpErrorMessage } from "@/utils/http";
import { useSampleApi, type ProjectMaterial, type Specification } from "@plugins/mini/web/src/api/mini";

const props = defineProps<{ projectId: string; kinds: Specification["kinds"]; material?: ProjectMaterial }>();
const emit = defineEmits<{ close: []; saved: [] }>();
const api = useSampleApi().projectSpec(props.projectId);
const mime: Record<string, string> = {
  pdf: "application/pdf", txt: "text/plain", md: "text/markdown",
  doc: "application/msword", docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xls: "application/vnd.ms-excel", xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  ppt: "application/vnd.ms-powerpoint", pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp",
};
const picker = ref<HTMLInputElement>();
const files = ref<{ file: File; mime: string; title: string; kind_code: string; is_shared: boolean }[]>([]);
const note = ref("");
const busy = ref(false);
const progress = ref("");
function selectFiles() {
  const added = Array.from(picker.value.files ?? []);
  picker.value.value = "";
  if (added.length + files.value.length > (props.material ? 1 : 10))
    return ElMessage.warning(props.material ? "新版本仅支持一个文件" : "一次最多上传 10 个文件");
  for (const file of added) {
    const type = mime[file.name.split(".").pop()?.toLowerCase()];
    if (typeof type !== "string" || !file.size || file.size > 20 * 1024 * 1024) {
      ElMessage.warning(file.name + " 格式不支持、内容为空或超过 20 MB");
      continue;
    }
    files.value.push({ file, mime: type, title: file.name, kind_code: "", is_shared: false });
  }
}
async function save() {
  if (busy.value || !files.value.length) return;
  if (props.material && !note.value.trim()) return ElMessage.warning("请填写版本变更说明");
  if (!props.material && files.value.some(f => !f.title.trim() || !f.kind_code))
    return ElMessage.warning("请填写每份资料的标题和分类");
  busy.value = true;
  const ids: string[] = [];
  try {
    for (const item of files.value) {
      progress.value = `上传中 ${ids.length + 1}/${files.value.length}`;
      ids.push((await uploadFile(item.file, "mini_project_material", item.mime)).id);
    }
    progress.value = "保存中";
    const result = props.material ? await api.version(props.material, ids[0], note.value.trim()) :
      await api.upload(files.value.map((item, i) => ({
        file_id: ids[i], title: item.title.trim(), kind_code: item.kind_code, is_shared: item.is_shared,
      })));
    if (result.code !== 0) throw new Error(result.message);
    ElMessage.success("项目资料已保存");
    emit("saved");
  } catch (error) {
    await Promise.allSettled(ids.map(id => discardFile(id)));
    ElMessage.error(getHttpErrorMessage(error, "上传失败，请刷新核对"));
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <el-dialog :model-value="true" :title="material ? '上传新版本 · ' + material.title : '上传项目资料'"
    width="min(760px, 96vw)" :close-on-click-modal="false" :show-close="!busy" :close-on-press-escape="!busy"
    @close="emit('close')">
    <input ref="picker" type="file" hidden :multiple="!material"
      :accept="Object.keys(mime).map(k => '.' + k).join(',')" @change="selectFiles" />
    <ActionButton intent="upload" :disabled="busy || files.length >= (material ? 1 : 10)" @click="picker.click()">选择文件</ActionButton>
    <p>支持 PDF、Word、Excel、PowerPoint、TXT、Markdown、JPG、PNG、WebP，每份不超过 20 MB。</p>
    <p v-if="material">当前 V{{ material.versions[0].version_no }}，新版本沿用原资料可见范围。已引用的旧版本保持不变。</p>
    <p v-else>默认仅管理人员可见。合同须选合同分类，仅具备项目费用权限的管理人员可读。分类中没有合同时，请联系有权限的管理人员上传。成员共享适用于全部版本。</p>
    <article v-for="(item, index) in files" :key="index">
      <div>{{ item.file.name }} <el-button link type="danger" :disabled="busy" @click="files.splice(index, 1)">移除</el-button></div>
      <el-input v-if="material" v-model="note" placeholder="本次变更说明（必填）" :disabled="busy" maxlength="500" />
      <div v-else class="fields">
        <el-input v-model="item.title" :disabled="busy" maxlength="255" placeholder="资料标题" />
        <el-select v-model="item.kind_code" :disabled="busy" placeholder="选择分类" @change="item.is_shared = false">
          <el-option v-for="k in kinds" :key="k.value" v-bind="k" />
        </el-select>
        <el-checkbox v-model="item.is_shared" :disabled="busy || !item.kind_code || item.kind_code === 'contract'">成员可见</el-checkbox>
      </div>
    </article>
    <div class="erp-form-actions">
      <el-button :disabled="busy" @click="emit('close')">取消</el-button>
      <ActionButton intent="upload" :disabled="!files.length" :loading="busy" @click="save">{{ busy ? progress : '确认上传' }}</ActionButton>
    </div>
  </el-dialog>
</template>
<style scoped>
p { color: var(--el-text-color-secondary); font-size: 13px; margin: 8px 0; }
article { padding: 10px 0; border-top: 1px solid var(--el-border-color-light); overflow-wrap: anywhere; }
article > div:first-child { margin-bottom: 8px; }
.fields { display: grid; grid-template-columns: 1fr 155px auto; gap: 10px; }
@media (max-width: 600px) { .fields { grid-template-columns: 1fr; } }
</style>
