<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage, type UploadFile } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import { downloadBlob } from "@plugins/edu/web/src/api/eduCanteenProcurement";
import {
  archiveDownload,
  archiveUpload,
  type ArchiveKind,
  type ArchivePreview
} from "@plugins/edu/web/src/api/eduCanteenArchive";

const props = defineProps<{
  kind: ArchiveKind;
  filters: Record<string, unknown>;
}>();
const emit = defineEmits<{ imported: [] }>();
const canImport = computed(() =>
  ["list", "create", "update"].every(action =>
    hasPerms(`canteen_${props.kind}:${action}`)
  )
);
const canExport = computed(() =>
  ["list", "export"].every(action =>
    hasPerms(`canteen_${props.kind}:${action}`)
  )
);
const name = computed(() =>
  props.kind === "recipe" ? "菜谱与配方" : "食材营养档案"
);
const transferNoun = computed(() => props.kind === "recipe" ? "菜谱" : "食材");
const busy = ref(false);
const visible = ref(false);
const source = ref<File>();
const preview = ref<ArchivePreview>();
const uploading = ref(false);

async function download(template: boolean) {
  busy.value = true;
  try {
    const filters = Object.fromEntries(
      Object.entries(props.filters).filter(
        ([key, value]) =>
          !["page", "page_size"].includes(key) &&
          value !== "" &&
          value !== undefined &&
          value !== null
      )
    );
    downloadBlob(
      await archiveDownload(
        props.kind,
        template ? "template" : "export",
        filters
      ),
      `${name.value}${template ? "导入模板" : ""}.xlsx`
    );
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "下载失败"));
  } finally {
    busy.value = false;
  }
}

async function upload(file: UploadFile) {
  if (uploading.value || !file.raw) return;
  if (
    !file.name.toLowerCase().endsWith(".xlsx") ||
    file.raw.size > 5 * 1024 * 1024
  ) {
    ElMessage.warning("请选择不超过5MB的.xlsx文件");
    return;
  }
  preview.value = undefined;
  source.value = undefined;
  uploading.value = true;
  try {
    const response = await archiveUpload(props.kind, "preview", file.raw);
    preview.value = response.data;
    source.value = file.raw;
    visible.value = true;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "导入预览失败"));
  } finally {
    uploading.value = false;
  }
}

async function confirm() {
  if (
    uploading.value ||
    !source.value ||
    !preview.value?.token ||
    preview.value.errors.length
  )
    return;
  uploading.value = true;
  try {
    const response = await archiveUpload(
      props.kind,
      "confirm",
      source.value,
      preview.value.token
    );
    ElMessage.success(
      `导入成功：新增 ${response.data.created} 条，更新 ${response.data.updated} 条`
    );
    visible.value = false;
    preview.value = undefined;
    source.value = undefined;
    emit("imported");
  } catch (error) {
    ElMessage.error(
      getHttpErrorMessage(error, "导入失败，本批次未写入，请重新预览")
    );
    if (preview.value) preview.value.token = "";
  } finally {
    uploading.value = false;
  }
}
</script>

<template>
  <div class="archive-actions">
    <el-button data-list-action="export" v-if="canImport" :loading="busy" @click="download(true)"
      >下载模板</el-button
    >
    <el-upload
      v-if="canImport"
      accept=".xlsx"
      :auto-upload="false"
      :show-file-list="false"
      :disabled="uploading"
      :on-change="upload"
    >
      <el-button data-list-action="import" :loading="uploading">导入{{ transferNoun }}</el-button>
    </el-upload>
    <el-button data-list-action="export" v-if="canExport" :loading="busy" @click="download(false)"
      >导出{{ transferNoun }}</el-button
    >
  </div>
  <el-dialog
    v-model="visible"
    :title="`${name}导入预览`"
    width="min(960px, 94vw)"
    :close-on-click-modal="false"
    :close-on-press-escape="!uploading"
    :show-close="!uploading"
    destroy-on-close
  >
    <template v-if="preview">
      <el-alert
        :type="preview.errors.length ? 'error' : 'info'"
        :closable="false"
        show-icon
        :title="`预计新增 ${preview.created} 条、更新 ${preview.updated} 条；错误 ${preview.errors.length} 项。${preview.errors.length ? '请修正文件后重新导入，当前批次不会写入。' : '确认后整批写入。'}`"
      />
      <p class="import-note">
        可选项留空将清空原值。<template v-if="kind === 'recipe'">
          导入菜谱适用全部人群。填写明细会完整替换对应菜谱的配方，只填基本信息时保留原配方。新增或配方变化后需校准确认。
        </template>
      </p>
      <ReListTable list-key="ArchiveTransfer-0" :list-controls="false"
        v-if="preview.errors.length"
        :data="preview.errors"
        max-height="240"
        stripe
      >
        <el-table-column prop="sheet" label="工作表" width="140" />
        <el-table-column prop="row" label="行号" width="70" />
        <el-table-column prop="message" label="错误原因" />
      </ReListTable>
      <ReListTable list-key="ArchiveTransfer-1" :list-controls="false" :data="preview.changes" max-height="360" stripe>
        <el-table-column prop="row" label="行号" width="70" />
        <el-table-column
          prop="name"
          :label="kind === 'recipe' ? '菜谱名称' : '物料编号'"
          min-width="180"
        />
        <el-table-column prop="action" label="操作" width="100" />
        <el-table-column v-if="kind === 'recipe'" label="配方操作" width="145">
          <template #default="{ row }">
            <template v-if="row.formula_line_count === null">保留现有配方</template>
            <template v-else-if="row.formula_line_count === 0">无配方</template>
            <template v-else-if="row.formula_line_count">写入 {{ row.formula_line_count }} 项食材</template>
          </template>
        </el-table-column>
        <el-table-column
          v-if="kind === 'recipe'"
          prop="formula_status"
          label="导入后配方状态"
          width="150"
        />
      </ReListTable>
    </template>
    <template #footer>
      <el-button data-action="neutral" :disabled="uploading" @click="visible = false">取消</el-button>
      <el-button
        data-action="import"
        type="primary"
        :loading="uploading"
        :disabled="!preview?.token || !!preview?.errors.length"
        @click="confirm"
        >确认导入</el-button
      >
    </template>
  </el-dialog>
</template>

<style scoped>
.archive-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.archive-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.import-note {
  margin: 12px 0;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}
</style>
