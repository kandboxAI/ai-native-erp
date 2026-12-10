<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import {
  createExportRecord,
  getTask,
  inspectionMaterialState,
  taskMaterialStats
} from "@plugins/edu/web/src/views/education/inspection-materials/store";
import type { ExportRecord } from "@plugins/edu/web/src/views/education/inspection-materials/types";

const props = defineProps<{ modelValue: boolean; taskId: string }>();
const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "exported"): void;
}>();

const dialogVisible = computed({
  get: () => props.modelValue,
  set: value => emit("update:modelValue", value)
});
const formats = ref<ExportRecord["formats"]>(["ZIP"]);
const exporting = ref(false);
const progress = ref(0);
const progressText = ref("等待导出");
const task = computed(() => getTask(props.taskId));
const stats = computed(() =>
  task.value ? taskMaterialStats(task.value) : null
);
const records = computed(() =>
  inspectionMaterialState.exports.filter(item => item.taskId === props.taskId)
);

const formatOptions: Array<{
  value: ExportRecord["formats"][number];
  title: string;
  description: string;
}> = [
  {
    value: "ZIP",
    title: "ZIP 资料包",
    description: "manifest.json + 已上传材料原件"
  }
];

watch(
  () => props.modelValue,
  visible => {
    if (!visible) return;
    formats.value = ["ZIP"];
    progress.value = 0;
    progressText.value = "等待导出";
  }
);

function wait(ms: number) {
  return new Promise(resolve => window.setTimeout(resolve, ms));
}

async function startExport() {
  if (!formats.value.length) {
    ElMessage.warning("请至少选择一种导出格式");
    return;
  }
  exporting.value = true;
  const phases = [
    [18, "整理一级指标和二级指标目录"],
    [42, "合并已确认材料并标记缺失项"],
    [68, "生成清单与资料包结构"],
    [100, "资料包已生成"]
  ] as const;
  for (const [value, text] of phases) {
    progress.value = value;
    progressText.value = text;
    await wait(200);
  }
  const record = await createExportRecord(props.taskId, formats.value);
  exporting.value = false;
  if (!record) {
    ElMessage.error("导出失败，请稍后重试");
    return;
  }
  ElMessage.success("导出完成，已开始下载并写入导出记录");
  emit("exported");
}
</script>

<template>
  <el-dialog v-model="dialogVisible" title="导出装订材料包" width="720px"
    >
    <el-alert
      title="导出为 ZIP 资料包（manifest.json 清单 + 已上传材料原件），后端统一生成 ZIP。"
      type="info"
      show-icon
      :closable="false"
    />

    <div class="export-summary">
      <div>
        <span>任务</span><strong>{{ task?.name }}</strong>
      </div>
      <div>
        <span>资料总数</span><strong>{{ stats?.total || 0 }}</strong>
      </div>
      <div>
        <span>已确认</span><strong>{{ stats?.confirmed || 0 }}</strong>
      </div>
      <div>
        <span>缺失</span
        ><strong class="danger">{{ stats?.missing || 0 }}</strong>
      </div>
    </div>

    <h4>选择导出格式</h4>
    <el-checkbox-group v-model="formats" class="format-grid">
      <el-checkbox
        v-for="item in formatOptions"
        :key="item.value"
        :value="item.value"
        border
        class="format-card"
      >
        <div>
          <strong>{{ item.title }}</strong>
          <span>{{ item.description }}</span>
        </div>
      </el-checkbox>
    </el-checkbox-group>

    <div v-if="exporting || progress" class="progress-panel">
      <div>
        <span>{{ progressText }}</span>
        <b>{{ progress }}%</b>
      </div>
      <el-progress :percentage="progress" :stroke-width="10" />
    </div>

    <div v-if="records.length" class="history">
      <h4>本次会话导出记录</h4>
      <div v-for="record in records" :key="record.id" class="history-row">
        <div>
          <strong>{{ record.fileName }}</strong>
          <span>{{ record.createdAt }} · {{ record.formats.join(" / ") }}</span>
        </div>
        <el-tag type="success" size="small">已完成</el-tag>
      </div>
    </div>

    <template #footer>
      <el-button data-action="neutral" :disabled="exporting" @click="dialogVisible = false"
        >关闭</el-button
      >
      <el-button data-action="export" type="primary" :loading="exporting" @click="startExport">
        开始导出
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped lang="scss">
.export-summary {
  display: grid;
  grid-template-columns: 2fr repeat(3, 1fr);
  gap: 10px;
  padding: 16px 0 8px;

  > div {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 12px;
    background: var(--el-fill-color-lighter);
    border-radius: 8px;
  }

  span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  strong {
    color: var(--el-text-color-primary);
  }

  .danger {
    color: var(--el-color-danger);
  }
}

h4 {
  margin: 18px 0 10px;
  color: var(--el-text-color-regular);
}

.format-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px;
}

.format-card {
  width: 100%;
  height: auto;
  padding: 14px;
  margin: 0 !important;

  :deep(.el-checkbox__label) {
    width: 100%;
  }

  strong,
  span {
    display: block;
  }

  span {
    margin-top: 5px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}

.progress-panel {
  padding: 14px;
  margin-top: 16px;
  background: var(--el-color-primary-light-9);
  border-radius: 8px;

  > div {
    display: flex;
    justify-content: space-between;
    margin-bottom: 8px;
    color: var(--el-color-primary);
  }
}

.history-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 0;
  border-top: 1px solid var(--el-border-color-lighter);

  strong,
  span {
    display: block;
  }

  span {
    margin-top: 3px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}
</style>
