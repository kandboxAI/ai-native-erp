<script setup lang="ts">
import { computed, onUnmounted, reactive, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { confirmMaterial, findMaterial, getTask, saveMaterial } from "../store";
import {
  downloadInspectionMaterial,
  previewInspectionMaterial
} from "@plugins/edu/web/src/api/eduInspectionMaterials";
import { getHttpErrorMessage } from "@/utils/http/index";

const props = defineProps<{
  modelValue: boolean;
  taskId: string;
  materialId: string;
}>();
const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "changed"): void;
}>();

const drawerVisible = computed({
  get: () => props.modelValue,
  set: value => emit("update:modelValue", value)
});
const editing = ref(false);
const form = reactive({ title: "", summary: "", content: "" });

const found = computed(() => {
  const task = getTask(props.taskId);
  return task ? findMaterial(task, props.materialId) : undefined;
});
const material = computed(() => found.value?.material);
const previewText = ref("");
const previewNotice = ref("");
const previewUrl = ref("");
const previewLoading = ref(false);
const previewType = computed(() => {
  const extension = material.value?.fileName?.split(".").pop()?.toLowerCase();
  return extension === "pdf"
    ? "pdf"
    : ["jpg", "jpeg", "png", "gif", "webp"].includes(extension || "")
      ? "image"
      : "text";
});
function clearPreviewUrl() {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value);
  previewUrl.value = "";
}
let previewRequest = 0;
watch(
  () => [props.modelValue, props.taskId, props.materialId],
  async () => {
    const request = ++previewRequest;
    clearPreviewUrl();
    previewText.value = "";
    previewNotice.value = "";
    if (!props.modelValue || !material.value?.fileName) return;
    previewLoading.value = true;
    try {
      const response = await previewInspectionMaterial(
        props.taskId,
        props.materialId
      );
      if (request !== previewRequest) return;
      previewText.value = response.data.text;
      previewNotice.value = response.data.notice;
      if (!form.content) form.content = response.data.text;
      if (previewType.value !== "text") {
        const blob = await downloadInspectionMaterial(
          props.taskId,
          props.materialId
        );
        if (request !== previewRequest) return;
        previewUrl.value = URL.createObjectURL(blob);
      }
    } catch (error) {
      if (request === previewRequest) {
        previewNotice.value = getHttpErrorMessage(
          error,
          "材料预览失败，可下载原文件查看"
        );
        ElMessage.error(previewNotice.value);
      }
    } finally {
      if (request === previewRequest) previewLoading.value = false;
    }
  }
);
onUnmounted(() => {
  previewRequest++;
  clearPreviewUrl();
});
async function downloadOriginal() {
  try {
    const blob = await downloadInspectionMaterial(
      props.taskId,
      props.materialId
    );
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = material.value?.fileName || "材料";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "下载材料失败"));
  }
}

watch(
  () => [props.modelValue, props.materialId],
  () => {
    if (!props.modelValue || !material.value) return;
    Object.assign(form, {
      title: material.value.title,
      summary: material.value.summary,
      content: material.value.content
    });
    editing.value = false;
  },
  { immediate: true }
);

function statusLabel(status?: string) {
  return {
    existing: "现有材料",
    generated: "AI已生成",
    missing: "缺失",
    confirmed: "已确认"
  }[status || ""];
}

function statusType(status?: string) {
  return {
    existing: "primary",
    generated: "warning",
    missing: "danger",
    confirmed: "success"
  }[status || ""] as "primary" | "warning" | "danger" | "success";
}

async function save() {
  if (!form.title.trim()) {
    ElMessage.warning("材料标题不能为空");
    return;
  }
  const ok = await saveMaterial(props.taskId, props.materialId, form);
  if (!ok) {
    ElMessage.error("材料保存失败，请稍后重试");
    return;
  }
  editing.value = false;
  ElMessage.success("材料内容已保存，状态更新为待确认");
  emit("changed");
}

/** AI 生成本期不实现（校方确认 #6）。 */
function generate() {
  ElMessage.info("AI 生成材料本期未开放，请人工维护标题、摘要与正文。");
}

async function confirm() {
  if (material.value?.status === "missing") {
    ElMessage.warning("缺失材料需先上传后才能确认");
    return;
  }
  const ok = await confirmMaterial(props.taskId, props.materialId);
  if (!ok) {
    ElMessage.warning("材料确认失败，请稍后重试");
    return;
  }
  ElMessage.success("材料已人工确认");
  emit("changed");
}
</script>

<template>
  <el-drawer
    v-model="drawerVisible"
    size="760px"
    :with-header="false"
    destroy-on-close
    >
    <div v-if="material && found" class="drawer-shell">
      <header class="drawer-header">
        <div>
          <div class="drawer-tags">
            <el-tag size="small" effect="plain">{{
              found.category.name
            }}</el-tag>
            <el-tag size="small" type="info" effect="plain">
              {{ found.indicator.code }} {{ found.indicator.name }}
            </el-tag>
          </div>
          <h2>{{ material.title }}</h2>
          <p>材料预览与人工复核</p>
        </div>
        <el-button data-action="neutral" circle plain @click="drawerVisible = false">×</el-button>
      </header>

      <div class="material-meta">
        <div>
          <span>当前状态</span>
          <el-tag :type="statusType(material.status)">
            {{ statusLabel(material.status) }}
          </el-tag>
        </div>
        <div>
          <span>文件格式</span><strong>{{ material.fileType }}</strong>
        </div>
        <div>
          <span>文件大小</span><strong>{{ material.size }}</strong>
        </div>
        <div>
          <span>更新时间</span><strong>{{ material.updatedAt }}</strong>
        </div>
      </div>

      <el-alert
        v-if="material.status === 'missing'"
        title="尚未发现可直接使用的支撑材料，可上传现有文件或让AI生成初稿。"
        type="warning"
        :closable="false"
        show-icon
      />

      <div v-if="editing" class="edit-form">
        <el-alert
          v-if="material.fileName"
          title="这里保存材料正文与摘要，原上传文件保持原样。需要替换文件请重新上传。"
          type="info"
          :closable="false"
        />
        <el-form label-position="top">
          <el-form-item label="材料标题">
            <el-input v-model="form.title" maxlength="60" show-word-limit />
          </el-form-item>
          <el-form-item label="材料摘要">
            <el-input v-model="form.summary" type="textarea" :rows="3" />
          </el-form-item>
          <el-form-item label="正文内容">
            <el-input v-model="form.content" type="textarea" :rows="18" />
          </el-form-item>
        </el-form>
      </div>

      <div v-else v-loading="previewLoading" class="document-preview">
        <div class="document-title">{{ material.title }}</div>
        <div class="document-summary">{{ material.summary }}</div>
        <iframe
          v-if="previewUrl && previewType === 'pdf'"
          :src="previewUrl"
          title="材料原文件预览"
          style="width: 100%; height: 560px; border: 0"
        />
        <img
          v-else-if="previewUrl && previewType === 'image'"
          :src="previewUrl"
          alt="材料原图"
          style="max-width: 100%"
        />
        <div v-if="material.content || previewText" class="document-content">
          {{ material.content || previewText }}
        </div>
        <el-alert
          v-else-if="previewNotice"
          :title="previewNotice"
          type="info"
          :closable="false"
        />
        <el-empty
          v-else-if="!previewLoading && !previewUrl"
          description="暂无正文，请上传材料或编辑补充正文"
          :image-size="90"
        />
      </div>

      <footer class="drawer-footer">
        <el-button data-action="export" v-if="material.fileName" @click="downloadOriginal"
          >下载原文件</el-button
        >
        <el-button data-list-action="edit" v-if="!editing" @click="editing = true">编辑内容</el-button>
        <el-button data-action="neutral" v-else @click="editing = false">取消编辑</el-button>
        <el-button data-action="primary" v-if="editing" type="primary" @click="save"
          >保存修改</el-button
        >
        <el-button data-action="primary" v-if="!editing" type="primary" plain @click="generate">
          {{ material.status === "missing" ? "AI生成" : "重新生成" }}
        </el-button>
        <el-button
          data-action="success"
          v-if="!editing && material.status !== 'confirmed'"
          type="success"
          @click="confirm"
        >
          人工确认
        </el-button>
      </footer>
    </div>
  </el-drawer>
</template>

<style scoped lang="scss">
.drawer-shell {
  display: flex;
  flex-direction: column;
  min-height: 100%;
}

.drawer-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--el-border-color-lighter);

  h2 {
    margin: 10px 0 4px;
    font-size: 22px;
    color: var(--el-text-color-primary);
  }

  p {
    margin: 0;
    color: var(--el-text-color-secondary);
  }
}

.drawer-tags {
  display: flex;
  gap: 8px;
}

.material-meta {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
  padding: 16px 0;

  > div {
    display: flex;
    flex-direction: column;
    gap: 7px;
    padding: 12px;
    background: var(--el-fill-color-lighter);
    border-radius: 8px;
  }

  span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  strong {
    font-size: 13px;
    color: var(--el-text-color-regular);
  }
}

.document-preview {
  min-height: 510px;
  padding: 42px 54px;
  margin-top: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
}

.document-title {
  margin-bottom: 24px;
  font-family: SimSun, serif;
  font-size: 24px;
  font-weight: 700;
  line-height: 1.5;
  text-align: center;
}

.document-summary {
  padding: 12px 14px;
  margin-bottom: 24px;
  font-size: 13px;
  line-height: 1.7;
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-lighter);
}

.document-content {
  font-family: SimSun, serif;
  font-size: 16px;
  line-height: 2;
  color: var(--el-text-color-primary);
  white-space: pre-wrap;
}

.edit-form {
  padding-top: 18px;
}

.drawer-footer {
  position: sticky;
  bottom: -20px;
  display: flex;
  justify-content: flex-end;
  padding: 16px 0 4px;
  margin-top: auto;
  background: var(--el-bg-color);
  border-top: 1px solid var(--el-border-color-lighter);
}

@media (width <= 900px) {
  .material-meta {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
