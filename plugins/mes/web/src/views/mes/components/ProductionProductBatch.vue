<script setup lang="ts">
import { computed, ref, watch } from "vue";
import ActionButton from "@/components/ActionButton/index.vue";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getMesProductOptions,
  mesProductionProductTemplate,
  previewMesProductionProducts,
  type MesOption,
  type MesOrderDefinition,
  type MesProductionProductImport,
} from "@plugins/mes/web/src/api/mes";
import { download } from "../quotations/api";
import { mesProcessingTypeLabel } from "../shared";

const visible = defineModel<boolean>({ default: false });
const emit = defineEmits<{ add: [products: MesOrderDefinition[]] }>();

const tab = ref("catalog");
const options = ref<MesOption[]>([]);
const selected = ref<string[]>([]);
const quantity = ref<number | undefined>(1);
const loading = ref(false);
const keyword = ref("");
const catalogError = ref("");
let searchRequest = 0;

const fileInput = ref<HTMLInputElement>();
const importing = ref(false);
const downloading = ref(false);
const excelError = ref("");
const preview =
  ref<Awaited<ReturnType<typeof previewMesProductionProducts>>["data"]>();
const incompleteRows = computed(() => (preview.value?.items || []).filter(row =>
  !row.product_item_id?.trim() && (!row.item_no?.trim() || !row.item_name?.trim() || !row.unit_code?.trim())
));

async function search(value = "") {
  const request = ++searchRequest;
  keyword.value = value;
  loading.value = true;
  catalogError.value = "";
  try {
    const result = await getMesProductOptions(value);
    if (request !== searchRequest || !visible.value) return;
    const retained = options.value.filter(
      (item) =>
        selected.value.includes(item.value) &&
        !result.some((entry) => entry.value === item.value),
    );
    options.value = [...retained, ...result];
  } catch (error) {
    if (request === searchRequest)
      catalogError.value = getHttpErrorMessage(error, "货品加载失败");
  } finally {
    if (request === searchRequest) loading.value = false;
  }
}

watch(visible, (open) => {
  if (!open) {
    searchRequest++;
    return;
  }
  tab.value = "catalog";
  options.value = [];
  selected.value = [];
  quantity.value = 1;
  preview.value = undefined;
  excelError.value = "";
  void search();
});

function draft(option: MesOption, plannedQuantity: number): MesOrderDefinition {
  return {
    work_order_no: "",
    product_item_id: option.value,
    product_label: option.label,
    unit_name: option.unit,
    planned_quantity: plannedQuantity,
    priority_code: "normal",
    operations: [],
  };
}

function addCatalog() {
  const planned = quantity.value;
  if (!planned || planned < 0.001) return;
  const entries = selected.value.flatMap((id) => {
    const option = options.value.find((item) => item.value === id);
    return option ? [draft(option, planned)] : [];
  });
  if (entries.length && entries.length === selected.value.length)
    finish(entries);
}

async function downloadTemplate() {
  downloading.value = true;
  excelError.value = "";
  try {
    await download(mesProductionProductTemplate, "生产工单货品导入模板.xlsx");
  } catch (error) {
    excelError.value = getHttpErrorMessage(error, "模板下载失败");
  } finally {
    downloading.value = false;
  }
}

async function loadExcel(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  preview.value = undefined;
  excelError.value = "";
  if (
    !/\.xlsx$/i.test(file.name) ||
    file.size === 0 ||
    file.size > 5 * 1024 * 1024
  ) {
    excelError.value = "请选择非空且不超过 5 MB 的 .xlsx 文件";
    return;
  }
  importing.value = true;
  try {
    const response = await previewMesProductionProducts(file);
    if (visible.value) preview.value = response.data;
  } catch (error) {
    if (visible.value)
      excelError.value = getHttpErrorMessage(error, "Excel 预检失败");
  } finally {
    importing.value = false;
  }
}

const priorityLabels: Record<string, string> = {
  normal: "普通", high: "高", urgent: "紧急", low: "低",
};

function changeDueDate(row: Pick<MesProductionProductImport, "due_at">, event: Event) {
  const input = event.target as HTMLInputElement;
  if (!input.reportValidity()) {
    input.value = row.due_at?.slice(0, 10) || "";
    return;
  }
  row.due_at = input.value ? `${input.value}T23:59:00+08:00` : null;
}

function addExcel() {
  if (!preview.value?.items.length || preview.value.errors.length || incompleteRows.value.length) return;
  const entries = preview.value.items.map((row) => ({
    ...draft(
      {
        value: row.product_item_id?.trim() || "",
        label: `${row.item_no} · ${row.item_name}${row.specification ? ` / ${row.specification}` : ""}`,
        unit: row.unit_code,
      },
      Number(row.planned_quantity),
    ),
    // 预览可能未返回 is_new。没有档案 ID 时，完整资料应作为待建档货品提交。
    processing_type_code: row.processing_type_code ?? "in_house" as const,
    drawing_match: { item_no: row.item_no, item_name: row.item_name },
    priority_code: row.priority_code || "normal",
    due_at: row.due_at || null,
    new_product: !row.product_item_id?.trim() ? {
      item_no: row.item_no,
      item_name: row.item_name,
      unit_code: row.unit_code,
      specification: row.specification,
    } : null,
    material_name_snapshot: row.material_name_snapshot || null,
    heat_treatment_snapshot: row.heat_treatment_snapshot || null,
    surface_treatment_snapshot: row.surface_treatment_snapshot || null,
    product_note: row.product_note || null,
  }));
  finish(entries);
}

function finish(entries: MesOrderDefinition[]) {
  emit("add", entries);
  visible.value = false;
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="批量添加货品"
    width="min(1040px, 94vw)"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!importing && !downloading"
    :show-close="!importing && !downloading"
  >
    <el-tabs v-model="tab">
      <el-tab-pane label="从货品档案选择" name="catalog">
        <el-form label-position="top">
          <el-form-item label="货品">
            <el-select
              v-model="selected"
              filterable
              remote
              multiple
              collapse-tags
              collapse-tags-tooltip
              :max-collapse-tags="4"
              :remote-method="search"
              :loading="loading"
              placeholder="按编码或名称搜索，可连续选择多件"
              style="width: 100%"
            >
              <el-option
                v-for="item in options"
                :key="item.value"
                :value="item.value"
                :label="item.label"
              />
            </el-select>
            <span v-if="catalogError" class="batch-error" role="alert">
              {{ catalogError }}
              <el-button link type="primary" @click="search(keyword)"
                >重试</el-button
              >
            </span>
          </el-form-item>
          <el-form-item label="每项计划数量（加入后可单独修改）">
            <el-input-number
              v-model="quantity"
              :min="0.001"
              :max="1000000"
              :precision="3"
            />
          </el-form-item>
        </el-form>
      </el-tab-pane>
      <el-tab-pane label="导入 Excel" name="excel">
        <div class="batch-actions">
          <ActionButton
            intent="download"
            :loading="downloading"
            :disabled="importing"
            @click="downloadTemplate"
            >下载模板</ActionButton
          >
          <ActionButton
            intent="import"
            :loading="importing"
            :disabled="downloading"
            @click="fileInput?.click()"
            >选择 Excel</ActionButton
          >
          <input
            ref="fileInput"
            type="file"
            accept=".xlsx"
            hidden
            @change="loadExcel"
          />
        </div>
        <p>
          已有货品填写编码和数量即可。新货品请填写名称，并在模板的计量单位编码列选择单位。单位清单来自下载时启用的字典。
        </p>
        <p v-if="excelError" class="batch-error" role="alert">
          {{ excelError }}
        </p>
        <template v-if="preview">
          <ul
            v-if="preview.errors.length"
            class="batch-errors batch-error"
            role="alert"
          >
            <li v-for="error in preview.errors" :key="error.row_no">
              第 {{ error.row_no }} 行 · {{ error.message }}
            </li>
          </ul>
          <p v-if="incompleteRows.length" class="batch-error" role="alert">
            第 {{ incompleteRows.map(row => row.row_no).join('、') }} 行缺少货品档案或新货品资料，请检查编码、名称和计量单位后重新导入。
          </p>
          <el-table
            v-if="preview.items.length"
            :data="preview.items"
            max-height="300"
          >
            <el-table-column prop="row_no" label="行号" width="65" />
            <el-table-column prop="item_no" label="货品编码" min-width="140" />
            <el-table-column
              prop="item_name"
              label="货品名称"
              min-width="160"
            />
            <el-table-column
              prop="planned_quantity"
              label="计划数量"
              width="120"
            />
            <el-table-column label="货品类型" width="95">
              <template #default="{ row }">{{ mesProcessingTypeLabel(row.processing_type_code ?? "in_house") }}</template>
            </el-table-column>
            <el-table-column label="交付时间" width="175">
              <template #default="{ row }">
                <input
                  type="date"
                  class="batch-date"
                  min="1900-01-01"
                  max="9999-12-31"
                  :aria-label="`第${row.row_no}行交付时间`"
                  :value="row.due_at?.slice(0, 10) || ''"
                  @change="changeDueDate(row, $event)"
                />
              </template>
            </el-table-column>
            <el-table-column label="优先级" width="85">
              <template #default="{ row }">{{ priorityLabels[row.priority_code || "normal"] }}</template>
            </el-table-column>
            <el-table-column label="档案处理" width="115">
              <template #default="{ row }">{{ row.product_item_id ? "关联已有" : "保存时建档" }}</template>
            </el-table-column>
          </el-table>
        </template>
      </el-tab-pane>
    </el-tabs>
    <template #footer>
      <el-button :disabled="importing || downloading" @click="visible = false"
        >取消</el-button
      >
      <el-button
        v-if="tab === 'catalog'"
        type="primary"
        :disabled="importing || downloading || !selected.length || !quantity"
        @click="addCatalog"
        >添加 {{ selected.length }} 项</el-button
      >
      <el-button
        v-else
        type="primary"
        :disabled="
          importing ||
          downloading ||
          !preview?.items.length ||
          !!incompleteRows.length ||
          !!preview.errors.length
        "
        @click="addExcel"
        >添加 {{ preview?.items.length || 0 }} 项</el-button
      >
    </template>
  </el-dialog>
</template>

<style scoped>
.batch-date {
  box-sizing: border-box;
  width: 100%;
  padding: 4px 6px;
  font: inherit;
  color: inherit;
  background: var(--el-fill-color-blank);
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
}

.batch-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.batch-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.batch-error {
  color: var(--el-color-danger);
}

.batch-errors {
  max-height: 160px;
  overflow: auto;
}
</style>
