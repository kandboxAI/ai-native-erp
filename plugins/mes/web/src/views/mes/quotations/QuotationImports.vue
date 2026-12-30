<script setup lang="ts">
import { drawingAccept, drawingLimitLabel, type DrawingLimits } from "../drawingFormats";
import { actionMessage } from "@/utils/message";
import ActionButton from "@/components/ActionButton/index.vue";
import { computed, nextTick, onBeforeUnmount, ref, shallowRef } from "vue";
import { ElMessage } from "element-plus";
import { download, request, type QuoteLine, type QuoteFile } from "./api";
import {
  planExcel,
  previewExcel,
  setExcelMode,
  type ExcelRow,
  planDrawings,
  bindDrawing,
  type ExcelPreview,
  type DrawingImport,
  type DrawingImportMode,
} from "./imports";

const props = defineProps<{ lines: QuoteLine[] }>();
const emit = defineEmits<{
  apply: [lines: QuoteLine[]];
  busy: [value: boolean];
}>();
const excelInput = ref<HTMLInputElement>(),
  drawingInput = ref<HTMLInputElement>();
const excelRows = ref<ExcelRow[]>([]);
const excel = shallowRef<ExcelPreview>(),
  drawings = ref<DrawingImport[]>([]);
const sourceFiles = shallowRef<File[]>([]),
  drawingMode = ref<DrawingImportMode>("existing");
const excelVisible = ref(false),
  drawingVisible = ref(false),
  loading = ref(false);
let alive = true,
  base: QuoteLine[] | undefined,
  targetIndex = -1;
onBeforeUnmount(() => {
  alive = false;
  emit("busy", false);
});
const merge = computed(() => {
  try {
    return excel.value
      ? { ...previewExcel(props.lines, excelRows.value, excel.value.additional_item_options), error: "" }
      : undefined;
  } catch (cause) {
    return { lines: [], imported: [], added: 0, updated: 0, error: (cause as Error).message };
  }
});
function quantities(line: QuoteLine) {
  return [line.quantity, ...(line.quantity_tiers || []).map(t => t.quantity)].join(" / ");
}
function feeNames(line: QuoteLine) {
  return (line.additional_items || []).map(i => i.item_name_snapshot ||
    excel.value?.additional_item_options.find(o => o.item_code === i.item_code)?.item_name ||
    i.item_code).join("、") || "—";
}
const invalid = computed(() =>
  drawings.value.some((row) => !row.is_skipped && !!row.error),
);
const hasUploaded = computed(() =>
  drawings.value.some((row) => row.status === "已上传"),
);
const skipped = computed(
  () => drawings.value.filter((row) => row.is_skipped).length,
);
const included = computed(() =>
  drawings.value.filter((row) => !row.is_skipped),
);
const addedGoods = computed(
  () =>
    new Set(
      included.value
        .filter((row) => row.action === "新增货品")
        .map((row) => row.drawing_no.toLowerCase()),
    ).size,
);
const remaining = computed(
  () => included.value.filter((row) => row.status !== "已上传").length,
);
async function task(action: () => Promise<void>) {
  if (loading.value) return;
  loading.value = true;
  emit("busy", true);
  try {
    await action();
  } catch (cause) {
    if (alive) {
      actionMessage((cause as Error).message || "导入失败，请重试");
    }
  } finally {
    if (alive) {
      loading.value = false;
      emit("busy", false);
    }
  }
}
const limits = ref<DrawingLimits>();
const assignments = new Map<File, number>();
const editing = shallowRef<File>();
const options = computed(() => props.lines.flatMap((line, index) =>
  line.drawing_no.trim() ? [{
    value: index,
    label: `第${index + 1}行 · ${line.drawing_no} · ${line.drawing_revision || ""} · ${line.description || ""}`,
  }] : [],
));
const pending = computed(() => drawings.value.filter(row => row.is_skipped || row.error));
const onlyPending = ref(false);
function assign(file: File, index: number) {
  if (loading.value || hasUploaded.value) return;
  assignments.set(file, index);
  replanDrawings();
}
function removeFiles(rows: DrawingImport[]) {
  if (loading.value || hasUploaded.value) return;
  const removed = new Set(rows.map(row => row.file));
  removed.forEach(file => assignments.delete(file));
  sourceFiles.value = sourceFiles.value.filter(file => !removed.has(file));
  replanDrawings();
}
async function pick(line?: QuoteLine) {
  if (loading.value) return;
  limits.value = undefined;
  await task(async () => {
    limits.value = await request<DrawingLimits>("/drawing-limits");
  });
  if (!alive || !limits.value) return;
  assignments.clear();
  onlyPending.value = false;
  targetIndex = line ? props.lines.indexOf(line) : -1;
  sourceFiles.value = [];
  drawings.value = [];
  base = props.lines;
  drawingMode.value = props.lines.some((row) => !!row.drawing_no.trim())
    ? "existing"
    : "add";
  drawingVisible.value = true;
}
defineExpose({ pick });
async function readExcel(event: Event) {
  const input = event.target as HTMLInputElement,
    file = input.files?.[0];
  input.value = "";
  if (!file) return;
  excel.value = undefined;
  excelVisible.value = true;
  base = props.lines;
  await task(async () => {
    if (
      !/\.xlsx$/i.test(file.name) ||
      !file.size ||
      file.size > 5 * 1024 * 1024
    )
      throw Error("请选择非空且不超过 5MB 的 .xlsx 模板文件");
    const form = new FormData();
    form.append("file", file);
    const result = await request<ExcelPreview>("/import-preview", "post", form);
    if (alive && base === props.lines) {
      excelRows.value = planExcel(result.items, result.additional_item_options);
      excel.value = result;
    }
  });
}
function applyExcel() {
  if (
    !excel.value ||
    excel.value.errors.length ||
    !merge.value ||
    merge.value.error
  )
    return;
  if (base !== props.lines) {
    actionMessage("当前货品已变化，请重新选择 Excel", "warning");
    return;
  }
  emit("apply", merge.value.lines);
  excelVisible.value = false;
  ElMessage.success(
    `已导入 ${merge.value.imported.length} 项货品，请保存录入或提交工程报价`,
  );
  excel.value = undefined;
}
function readDrawings(event: Event) {
  const input = event.target as HTMLInputElement,
    files = [...(input.files || [])];
  input.value = "";
  if (!files.length) return;
  assignments.clear();
  onlyPending.value = false;
  sourceFiles.value = files;
  base = props.lines;
  replanDrawings();
}
function replanDrawings() {
  editing.value = undefined;
  if (!limits.value) return;
  drawings.value = [];
  try {
    drawings.value = planDrawings(
      props.lines,
      sourceFiles.value,
      targetIndex >= 0 ? props.lines[targetIndex] : undefined,
      drawingMode.value,
      limits.value,
      assignments,
    );
    if (!pending.value.length) onlyPending.value = false;
  } catch (cause) {
    actionMessage((cause as Error).message);
  }
}
async function uploadDrawings() {
  if (invalid.value || !drawings.value.length || !remaining.value) return;
  editing.value = undefined;
  onlyPending.value = false;
  await task(async () => {
    if (base !== props.lines) throw Error("当前货品已变化，请重新选择文件");
    const working = props.lines.map((line) => ({
      ...line,
      files: [...line.files],
    }));
    let count = 0;
    for (const row of included.value.filter(
      (value) => value.status !== "已上传",
    )) {
      if (!alive) return;
      row.status = "上传中";
      row.message = "";
      try {
        const form = new FormData();
        form.append("file", row.file);
        const file = await request<QuoteFile>("/files", "post", form);
        if (!alive) return;
        bindDrawing(
          working,
          row,
          file,
          targetIndex >= 0 ? working[targetIndex] : undefined,
        );
        row.status = "已上传";
        count++;
      } catch (cause) {
        row.status = "上传失败";
        row.message = (cause as Error).message;
      }
    }
    if (count && alive) {
      emit("apply", working);
      await nextTick();
      base = props.lines;
      const failed = included.value.filter(
        (row) => row.status === "上传失败",
      ).length;
      if (!failed) {
        drawingVisible.value = false;
        ElMessage.success(`已上传 ${included.value.length} 份，请保存询价`);
      } else {
        ElMessage.warning(`已上传 ${count} 份，${failed} 份失败，可重试`);
      }
    }
  });
}
</script>

<template>
  <div class="quotation-imports">
    <ActionButton
      intent="download"
      :disabled="loading"
      @click="
        task(() =>
          download(
            '/api/mes/quotations/import-template',
            '询价货品导入模板.xlsx',
          ),
        )
      "
      >下载 Excel 模板</ActionButton
    >
    <ActionButton
      intent="import"
      :disabled="loading"
      @click="excelInput?.click()"
      >导入 Excel</ActionButton
    >
    <ActionButton intent="upload" :disabled="loading" @click="pick()"
      >批量导入图纸 / 模型</ActionButton
    >
    <slot />
    <input
      ref="excelInput"
      hidden
      type="file"
      accept=".xlsx"
      @change="readExcel"
    />
    <input
      ref="drawingInput"
      hidden
      multiple
      type="file"
      :accept="drawingAccept + ',.docx,.xlsx'"
      @change="readDrawings"
    />
  </div>
  <el-dialog
    v-model="excelVisible"
    title="导入询价货品"
    width="min(1260px, 94vw)"
    :close-on-click-modal="false"
    :close-on-press-escape="!loading"
    :show-close="!loading"
    destroy-on-close
  >
    <p>
      同图号保留一个主货品。客户备注与项目名称或别名完整匹配时，建议作为附加项目，可在下方调整。附加项目按货品计一次，不计入数量档，原备注追加到货品备注后。跳过的行不会导入。更新已有货品时保留版本、附件及已有附加档。
    </p>
    <el-alert
      v-if="merge?.error && excel?.items.length"
      :title="merge.error"
      type="error"
      :closable="false"
    />
    <template v-if="excel">
      <el-alert
        :title="`读取 ${excel.total_rows} 行，${excel.errors.length} 行格式有误，预计新增 ${merge?.added || 0} 项、更新 ${merge?.updated || 0} 项`"
        :type="excel.errors.length || merge?.error ? 'error' : 'info'"
        :closable="false"
      />
      <el-table
        v-if="excel.errors.length"
        :data="excel.errors"
        max-height="180"
        border
        ><el-table-column
          prop="row_no"
          label="Excel 行号"
          width="110" /><el-table-column
          prop="message"
          label="请修改后重新导入（未写入当前询价）"
      /></el-table>
      <el-table v-if="excelRows.length" :data="excelRows" max-height="320" border row-key="source.row_no">
        <el-table-column prop="source.row_no" label="行号" width="65" />
        <el-table-column label="图号 / 描述" min-width="166">
          <template #default="{ row }">
            <strong>{{ row.line.drawing_no }}</strong>
            <div>{{ row.line.description }}</div>
          </template>
        </el-table-column>
        <el-table-column label="原数量" min-width="108">
          <template #default="{ row }">{{ [row.source.quantity, ...(row.source.quantity_tiers || [])].join(" / ") }}</template>
        </el-table-column>
        <el-table-column label="客户备注" prop="source.note" min-width="122" show-overflow-tooltip />
        <el-table-column label="合并方式" width="148">
          <template #default="{ row }">
            <el-select :model-value="row.mode"
              @change="setExcelMode(excelRows, row as ExcelRow, $event, excel!.additional_item_options)">
              <el-option label="主货品" value="primary" />
              <el-option label="数量档" value="tier" />
              <el-option label="附加项目" value="fee" />
              <el-option label="跳过此行" value="skip" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column label="附加项目" width="160">
          <template #default="{ row }">
            <el-select v-if="row.mode === 'fee'" v-model="row.code" placeholder="请选择项目">
              <el-option v-for="opt in excel!.additional_item_options" :key="opt.item_code"
                :label="opt.item_name" :value="opt.item_code" />
            </el-select>
            <div v-if="row.mode !== 'skip'">{{ row.source.requested_item_names?.join("、") }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="source.customer_material" label="客户材料" min-width="158" show-overflow-tooltip />
        <el-table-column prop="source.customer_dimensions" label="成品尺寸 (mm)" min-width="128" show-overflow-tooltip />
        <el-table-column prop="source.surface_treatment" label="表面处理" min-width="143" show-overflow-tooltip />
        <el-table-column prop="source.heat_treatment" label="热处理" min-width="100" show-overflow-tooltip />
      </el-table>
      <template v-if="merge && !merge.error && !excel.errors.length">
        <h4>合并预览 · {{ merge.imported.length }} 项货品</h4>
        <el-table :data="merge.imported" max-height="210" border>
          <el-table-column label="图号" prop="drawing_no" min-width="170" />
          <el-table-column label="数量档（首档为主数量）" min-width="210">
            <template #default="{ row }">{{ quantities(row as QuoteLine) }}</template>
          </el-table-column>
          <el-table-column label="附加项目" min-width="180">
            <template #default="{ row }">{{ feeNames(row as QuoteLine) }}</template>
          </el-table-column>
          <el-table-column label="合并后客户备注" prop="note" min-width="170" show-overflow-tooltip />
        </el-table>
      </template>
    </template>
    <template #footer
      ><el-button :disabled="loading" @click="excelVisible = false"
        >取消</el-button
      ><el-button
        type="primary"
        :loading="loading"
        :disabled="!excel || !!excel.errors.length || !!merge?.error"
        @click="applyExcel"
        >确认导入当前询价</el-button
      ></template
    >
  </el-dialog>
  <el-dialog
    v-model="drawingVisible"
    title="批量导入图纸与模型"
    width="min(1180px, 94vw)"
    :close-on-click-modal="false"
    :close-on-press-escape="!loading"
    :show-close="!loading"
    destroy-on-close
  >
    <div class="drawing-import-controls">
      <el-radio-group
        v-if="targetIndex < 0"
        v-model="drawingMode"
        :disabled="loading || hasUploaded"
        @change="replanDrawings"
      >
        <el-radio-button value="existing">仅匹配现有货品</el-radio-button>
        <el-radio-button value="add">新增货品并匹配</el-radio-button>
      </el-radio-group>
      <span v-else
        >上传到当前货品：{{
          props.lines[targetIndex]?.drawing_no || "未填写图号"
        }}</span
      >
      <ActionButton
        intent="upload"
        :disabled="loading"
        @click="drawingInput?.click()"
        >{{ sourceFiles.length ? "重新选择文件" : "选择文件" }}</ActionButton
      >
    </div>
    <p v-if="targetIndex < 0" class="drawing-import-help">
      {{
        drawingMode === "existing"
          ? "优先匹配图号或货品名称，再从名称中查找完整图号。未匹配可手动指定，否则跳过。"
          : "未匹配图号会新增货品，稍后补齐资料。"
      }}
    </p>
    <p class="drawing-import-help">
      每项最多 20 份，支持多份图纸、模型及 Word、Excel 参考资料。上传后可在货品行指定主文件 · {{ limits && drawingLimitLabel(limits) }}
    </p>
    <el-alert
      v-if="drawings.length"
      :title="`上传 ${included.length} 份 · 新增 ${addedGoods} 项 · 跳过 ${skipped} 份`"
      type="info"
      :closable="false"
    />
    <el-alert
      v-if="invalid"
      title="请处理标红的文件后再上传。"
      type="error"
      :closable="false"
    />
    <div v-if="pending.length && !hasUploaded" class="drawing-import-controls">
      <el-checkbox v-model="onlyPending" :disabled="loading">只看待处理（{{ pending.length }}）</el-checkbox>
      <el-popconfirm :title="`移除全部 ${pending.length} 份待处理文件？`" @confirm="removeFiles(pending)">
        <template #reference>
          <el-button type="danger" link :disabled="loading">移除全部待处理</el-button>
        </template>
      </el-popconfirm>
    </div>
    <el-table v-if="drawings.length" :data="onlyPending ? pending : drawings" max-height="420" border>
      <el-table-column label="文件" min-width="220"
        ><template #default="{ row }">{{
          row.file.name
        }}</template></el-table-column
      ><el-table-column
        label="匹配货品" min-width="240">
        <template #default="{ row }">
          <el-select-v2 v-if="editing === row.file" filterable automatic-dropdown
            :options="options" :model-value="row.targetIndex" placeholder="搜索图号或名称"
            :disabled="loading" @change="assign(row.file, $event)" @blur="editing = undefined" />
          <template v-else>
            <div v-if="row.targetIndex != null">
              {{ row.drawing_no }} · {{ props.lines[row.targetIndex]?.drawing_revision }}
              {{ props.lines[row.targetIndex]?.description }}
            </div>
            <span v-else-if="row.action === '新增货品'">{{ row.drawing_no }}</span>
            <span v-if="row.method">{{ row.method }} </span>
            <el-button v-if="targetIndex < 0 && options.length && !hasUploaded" link type="primary"
              :disabled="loading" @click="editing = row.file">{{ row.targetIndex == null ? '指定货品' : '更改' }}</el-button>
          </template>
        </template>
      </el-table-column><el-table-column
        prop="action"
        label="处理方式"
        width="135"
      /><el-table-column
        prop="status"
        label="状态"
        width="100"
      /><el-table-column label="提示" min-width="220"
        ><template #default="{ row }"
          ><span :class="{ 'import-error': row.error || row.message }">{{
            row.error ||
            row.message ||
            (row.is_skipped
              ? "未匹配，已跳过"
              : row.action === "新增货品"
                ? "稍后补齐资料"
                : "")
          }}</span></template
        ></el-table-column
      >
      <el-table-column v-if="!hasUploaded" label="操作" width="74">
        <template #default="{ row }">
          <el-button type="danger" link :disabled="loading" @click="removeFiles([row as DrawingImport])">移除</el-button>
        </template>
      </el-table-column>
    </el-table>
    <template #footer
      ><el-button :disabled="loading" @click="drawingVisible = false">{{
        hasUploaded ? "关闭" : "取消"
      }}</el-button
      ><el-button
        type="primary"
        :loading="loading"
        :disabled="invalid || !remaining"
        @click="uploadDrawings"
        >{{
          drawings.some((row) => row.status === "上传失败")
            ? "重试失败项"
            : "开始上传"
        }}</el-button
      ></template
    >
  </el-dialog>
</template>

<style scoped>
.quotation-imports {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.quotation-imports > :deep(.el-button) {
  margin-left: 0;
}

.import-error {
  color: var(--el-color-danger);
}

.drawing-import-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}

.drawing-import-help {
  color: var(--el-text-color-secondary);
}
</style>
