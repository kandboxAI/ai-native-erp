<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";
import { ElMessageBox, type FormInstance, type InputInstance } from "element-plus";
import { Box, Plus } from "@element-plus/icons-vue";
import {
  createMesWorkOrder,
  getMesProductOptions,
  getMesOrgOptions,
  type MesOption,
  type MesNewProduct,
  type MesOrderDefinition,
  updateMesWorkOrder,
} from "@plugins/mes/web/src/api/mes";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import RemoteSelect from "./RemoteSelect.vue";
import { mesProcessingTypeLabel } from "../shared";
import { hasPerms } from "@/utils/auth";
import { getDictionaryOptions, type DictionaryOption } from "@/api/systemDictionary";
import WorkOrderOperations from "./WorkOrderOperations.vue";
import { useWorkOrderOperations } from "../work-orders/useWorkOrderOperations";
import {
  operation,
  operationPayload,
} from "../work-orders/operationDefinitions";
import { systemOperationCatalog } from "../work-orders/operationCatalog";
import ProductDrawingFiles from "./ProductDrawingFiles.vue";
import {
  uploadProductDrawings,
  releaseProductDrawings,
  markProductDrawingsBound,
  type ProductDrawing,
} from "../work-orders/productDrawings";

const props = defineProps<{
  purpose?: "create" | "edit" | "copy" | "repair" | "configure";
  initialOrder?: MesOrderDefinition;
  reworkReportId?: string;
  maxQuantity?: number;
  orgId?: string;
  step?: "product" | "operations";
}>();
const operationStep = computed(() => props.step === "operations");
const configurationLocked = computed(
  () => props.purpose === "edit" && !props.initialOrder?.can_edit_configuration,
);
const dialogTitle = computed(
  () =>
    ({
      edit: "变更生产工单",
      copy: "复制生产工单",
      repair: "生成返修工单",
      configure: "填写货品资料",
    })[props.purpose || ""] || "创建生产工单",
);
const editorTitle = computed(() =>
  operationStep.value ? "配置工序" : dialogTitle.value,
);

const visible = defineModel<boolean>({ default: false });
const emit = defineEmits<{
  created: [workOrderId: string];
  configured: [definition: MesOrderDefinition];
}>();
const formRef = ref<FormInstance>();
const saving = ref(false);
const refreshEquipmentRequirements = ref(false);
const drawingFiles = ref<ProductDrawing[]>([]);
const drawingRevision = ref("");
function drawingRemoved(file: ProductDrawing) {
  if (props.purpose !== "configure") releaseProductDrawings([file]);
}
const unit = ref("");
const productOption = ref<MesOption>();
const productKeyword = ref("");
const newProductNameInput = ref<InputInstance>();
const units = ref<DictionaryOption[]>([]);
const unitError = ref("");
const canCreateProduct = computed(() =>
  hasPerms("inventory_product:create") && !configurationLocked.value &&
  props.purpose !== "edit" && props.purpose !== "repair"
);
async function loadUnits() {
  unitError.value = "";
  try {
    units.value = (await getDictionaryOptions(["md_unit"])).data.md_unit || [];
    if (!units.value.length) unitError.value = "暂无启用的计量单位，请先维护单位字典";
  } catch (error) {
    unitError.value = getHttpErrorMessage(error, "计量单位加载失败");
  }
}
async function startNewProduct() {
  form.product_item_id = "";
  productOption.value = undefined;
  unit.value = "";
  form.new_product = { item_no: productKeyword.value.trim().slice(0, 64), item_name: "", unit_code: "", specification: "" };
  void loadUnits();
  await nextTick();
  newProductNameInput.value?.focus();
}
async function selectExistingProduct() {
  const draft = form.new_product;
  if (draft && (draft.item_no || draft.item_name || draft.unit_code || draft.specification)) {
    try {
      await ElMessageBox.confirm("取消后将清除本次填写的新货品资料。", "取消新建货品", {
        confirmButtonText: "取消建档", cancelButtonText: "继续填写", type: "warning",
      });
    } catch { return; }
  }
  form.new_product = null;
  productKeyword.value = "";
  formRef.value?.clearValidate();
}
function initial() {
  return {
    org_id: "",
    work_order_no: "",
    product_item_id: "",
    new_product: null as MesNewProduct | null,
    planned_quantity: 1,
    processing_type_code: "in_house" as "in_house" | "outsourced" | "purchased",
    priority_code: "normal",
    due_at: "",
    note: "",
    material_name_snapshot: "",
    heat_treatment_snapshot: "",
    surface_treatment_snapshot: "",
    product_note: "",
    source_work_order_id: null as string | null,
    process_template_id: null as string | null,
    process_template_version_snapshot: null as number | null,
    operations: operationStep.value ? [operation(1)] : [],
  };
}
const form = reactive(initial());
const operationsEditor = useWorkOrderOperations(form, {
  visible: computed(() => visible.value && operationStep.value),
  configurationLocked,
  saving,
  manage: computed(() => props.purpose === "edit"),
  canSaveRoutes: computed(() => hasPerms("mes:process_template:manage")),
  unit,
  productOption,
  formRef,
  source: systemOperationCatalog,
});
const { revealOperation } = operationsEditor;
const required = (label: string) => ({
  required: true,
  message: `请填写${label}`,
  trigger: "change",
});
watch(visible, (value) => {
  refreshEquipmentRequirements.value = false;
  if (props.purpose !== "configure") releaseProductDrawings(drawingFiles.value);
  drawingFiles.value = [];
  if (value) {
    drawingFiles.value =
      props.purpose === "configure"
        ? (props.initialOrder?.drawing_files || []).map((file) => ({ ...file }))
        : [];
    drawingRevision.value =
      props.purpose === "configure"
        ? props.initialOrder?.drawing_revision_label || ""
        : "";
    Object.assign(form, initial());
    if (props.initialOrder) {
      const data = props.initialOrder;
      Object.assign(form, {
        org_id: data.org_id || props.orgId || "",
        work_order_no: data.work_order_no || "",
        product_item_id: data.product_item_id || "",
        new_product: data.new_product ? { ...data.new_product } : null,
        planned_quantity: data.planned_quantity || 1,
        processing_type_code: data.processing_type_code || "in_house",
        priority_code: data.priority_code || "normal",
        due_at: data.due_at || "",
        note: data.note || "",
        material_name_snapshot: data.material_name_snapshot ?? "",
        heat_treatment_snapshot: data.heat_treatment_snapshot ?? "",
        surface_treatment_snapshot: data.surface_treatment_snapshot ?? "",
        product_note: data.product_note ?? "",
        source_work_order_id: data.source_work_order_id || null,
        process_template_id: data.process_template_id || null,
        process_template_version_snapshot:
          data.process_template_version_snapshot || null,
        operations: (data.operations || []).map((row, index) => ({
          ...operation(index + 1),
          ...row,
          purchase_lines: (row.purchase_lines || []).map(line => ({ ...line })),
          assigned_user_id: row.assigned_user_id || "",
          work_center_name: row.work_center_name || "",
          workstation_name: row.workstation_name || "",
          operation_description: row.operation_description || "",
        })),
      });
      const suggested = data.suggested_outsource_process;
      if (operationStep.value && suggested && !form.operations.length && data.can_edit_configuration) {
        form.operations.push({
          ...operation(1),
          ...suggested,
          requirement_id: suggested.requirement_id || "",
          is_quality_required: true,
        });
      }
      if (props.purpose === "copy" || props.purpose === "repair") {
        form.work_order_no = "";
        form.operations.forEach(row => {
          row.purchase_source_key = null;
          row.purchase_lines = (row.purchase_lines || []).map(m => ({ ...m, source_key: null }));
        });
        form.process_template_id = null;
        form.process_template_version_snapshot = null;
      }
      if (props.purpose === "repair") {
        form.source_work_order_id = data.id;
        form.operations.forEach((row) => {
          row.planned_quantity = undefined;
        });
      }
      if (props.purpose === "repair" && props.maxQuantity)
        form.planned_quantity = Math.min(
          form.planned_quantity,
          props.maxQuantity,
        );
    }
    if (!form.org_id) form.org_id = props.orgId || "";
    unit.value = props.initialOrder?.unit_name || "";
    productOption.value = undefined;
    productKeyword.value = "";
    if (form.new_product || operationStep.value) void loadUnits();
    formRef.value?.clearValidate();
  }
});
function productSelected(value?: MesOption) {
  form.new_product = null;
  if (value) productKeyword.value = "";
  productOption.value = value;
  unit.value = value?.unit || "";
}
onBeforeUnmount(() => {
  if (props.purpose !== "configure") releaseProductDrawings(drawingFiles.value);
});
async function submit(publish = false) {
  if (saving.value) return;
  if (operationStep.value && configurationLocked.value) {
    message("工单已执行，不能修改工序", { type: "warning" });
    return;
  }
  // Creating product records and releasing executable work are separate steps.
  if (!operationStep.value) publish = false;
  saving.value = true;
  if (publish && !form.operations.length) {
    message("下单前请至少添加一道工序", { type: "warning" });
    saving.value = false;
    return;
  }
  const valid = await formRef.value?.validate().catch(async (fields) => {
    const path = Object.keys(fields || {}).find((key) =>
      /^operations\.\d+\./.test(key),
    );
    if (path) {
      await revealOperation(form.operations[Number(path.split(".")[1])].key);
      formRef.value?.scrollToField(path);
    }
    return false;
  });
  if (!valid) {
    saving.value = false;
    return;
  }
  const numbers = form.operations.map((row) => row.operation_no.trim());
  if (new Set(numbers).size !== numbers.length) {
    const duplicateIndex = numbers.findIndex(
      (number, index) => numbers.indexOf(number) !== index,
    );
    revealOperation(form.operations[duplicateIndex].key);
    message("工序编号不能重复", { type: "warning" });
    saving.value = false;
    return;
  }
  try {
    if (props.maxQuantity && form.planned_quantity > props.maxQuantity)
      throw new Error("返修数量超过可安排数量，请调整后重试");
    const payload: MesOrderDefinition = {
      org_id: form.org_id,
      work_order_no: form.work_order_no.trim(),
      product_item_id: form.product_item_id,
      new_product: form.new_product ? {
        ...form.new_product,
        item_no: form.new_product.item_no.trim(),
        item_name: form.new_product.item_name.trim(),
        specification: form.new_product.specification?.trim() || null,
      } : null,
      planned_quantity: form.planned_quantity,
      processing_type_code: form.processing_type_code,
      priority_code: form.priority_code,
      publish,
      source_work_order_id: form.source_work_order_id,
      rework_report_id:
        props.purpose === "repair" ? props.reworkReportId : undefined,
      process_template_id: form.process_template_id,
      process_template_version_snapshot: form.process_template_version_snapshot,
      note: form.note,
      ...(!configurationLocked.value && !operationStep.value
        ? {
            material_name_snapshot: form.material_name_snapshot.trim() || null,
            heat_treatment_snapshot: form.heat_treatment_snapshot.trim() || null,
            surface_treatment_snapshot: form.surface_treatment_snapshot.trim() || null,
            product_note: form.product_note.trim() || null,
          }
        : {}),
      due_at: form.due_at ? new Date(form.due_at).toISOString() : null,
      operations: operationPayload(form.operations),
    };
    if (props.purpose === "configure") {
      payload.drawing_files = drawingFiles.value.map((file) => ({ ...file }));
      if (drawingFiles.value.length)
        payload.drawing_revision_label = drawingRevision.value.trim();
      payload.product_label = form.new_product
        ? `${form.new_product.item_no} · ${form.new_product.item_name}（待建档）`
        :
        props.initialOrder?.product_item_id === form.product_item_id
          ? props.initialOrder.product_label
          : productOption.value?.label;
      payload.unit_name = form.new_product?.unit_code || unit.value;
      emit("configured", payload);
      visible.value = false;
      return;
    }
    if (props.purpose !== "edit" && drawingFiles.value.length) {
      payload.drawing_attachment_ids = await uploadProductDrawings(
        drawingFiles.value,
      );
      payload.drawing_revision_label = drawingRevision.value.trim();
    }
    const response =
      props.purpose === "edit"
        ? await updateMesWorkOrder(props.initialOrder.id, {
            ...payload,
            version_no: props.initialOrder.version_no,
            refresh_equipment_requirements: operationStep.value && refreshEquipmentRequirements.value,
          })
        : await createMesWorkOrder(payload);
    message(
      props.purpose === "edit"
        ? "工单变更已保存"
        : publish
          ? "工单已下单"
          : form.operations.length
            ? "工单已保存，状态为待下单"
            : "工单已保存，状态为未配置",
      { type: "success" },
    );
    markProductDrawingsBound(drawingFiles.value);
    visible.value = false;
    emit("created", response.data.work_order_id);
  } catch (error: any) {
    message(getHttpErrorMessage(error, "创建失败，请检查工单内容后重试"), {
      type: "warning",
    });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    class="mes-work-order-dialog"
    :title="editorTitle"
    top="4vh"
    width="min(1100px, 96vw)"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    destroy-on-close
    append-to-body
  >
    <el-form
      ref="formRef"
      :model="form"
      label-position="top"
      :disabled="saving"
    >
      <el-descriptions v-if="operationStep" :column="2" border>
        <el-descriptions-item label="产品工单号">{{
          form.work_order_no
        }}</el-descriptions-item>
        <el-descriptions-item label="生产产品">{{
          initialOrder?.product_label || form.product_item_id
        }}</el-descriptions-item>
        <el-descriptions-item label="计划数量"
          >{{ form.planned_quantity }} {{ unit }}</el-descriptions-item
        >
        <el-descriptions-item label="货品类型">{{
          mesProcessingTypeLabel(form.processing_type_code)
        }}</el-descriptions-item>
      </el-descriptions>
      <div v-else class="basic-grid">
        <el-form-item
          v-if="!initialOrder?.org_id"
          label="所属组织"
          prop="org_id"
          :rules="required('所属组织')"
          ><RemoteSelect
            v-model="form.org_id"
            :load-options="getMesOrgOptions"
            placeholder="选择组织"
            auto-select-single
        /></el-form-item>
        <el-form-item
          label="工单号"
          prop="work_order_no"
          :rules="[
            {
              required: true,
              whitespace: true,
              message: '请填写工单号',
              trigger: 'blur',
            },
          ]"
          ><el-input
            v-model="form.work_order_no"
            :disabled="configurationLocked"
            maxlength="64"
            placeholder="输入唯一工单号"
        /></el-form-item>
        <el-form-item
          label="生产产品"
          prop="product_item_id"
          :rules="form.new_product ? [] : required('生产产品')"
        >
          <div v-if="!form.new_product" class="product-picker">
            <RemoteSelect
              v-model="form.product_item_id"
              :disabled="configurationLocked || purpose === 'repair'"
              :initial-option="
                productOption ||
                (initialOrder?.product_item_id
                  ? {
                      value: initialOrder.product_item_id,
                      label: initialOrder.product_label || initialOrder.product_item_id,
                    }
                  : undefined)
              "
              :load-options="getMesProductOptions"
              placeholder="搜索货品编码或名称"
              @select="productSelected"
              @search="(value) => (productKeyword = value)"
            >
              <template v-if="canCreateProduct" #footer>
                <button class="picker-create" type="button" @mousedown.prevent.stop @click.stop="startNewProduct">
                  <el-icon><Plus /></el-icon>
                  <span>{{ productKeyword.trim() ? `创建货品「${productKeyword.trim()}」` : "创建新货品档案" }}</span>
                </button>
              </template>
            </RemoteSelect>
            <el-button v-if="canCreateProduct" class="picker-add" :icon="Plus" @click="startNewProduct">新建</el-button>
          </div>
          <div v-else class="pending-product">
            <el-icon><Box /></el-icon>
            <span>{{ form.new_product.item_name || form.new_product.item_no || "填写新货品资料" }}</span>
            <span class="pending-label">待建档</span>
          </div>
        </el-form-item>
        <el-form-item
          :label="`计划数量${unit ? `（${unit}）` : ''}`"
          prop="planned_quantity"
          :rules="required('计划数量')"
          ><el-input-number
            v-model="form.planned_quantity"
            :disabled="configurationLocked"
            :min="0.001"
            :max="
              purpose === 'repair'
                ? maxQuantity || initialOrder?.planned_quantity
                : undefined
            "
            :precision="3"
            :controls="false"
        /></el-form-item>
        <el-form-item
          label="货品类型"
          prop="processing_type_code"
          :rules="required('货品类型')"
        >
          <el-select
            v-model="form.processing_type_code"
            :disabled="configurationLocked"
          >
            <el-option label="自制" value="in_house" /><el-option
              label="委外"
              value="outsourced"
            />
            <el-option label="采购" value="purchased" />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级"
          ><el-select v-model="form.priority_code"
            ><el-option label="普通" value="normal" /><el-option
              label="高"
              value="high" /><el-option label="紧急" value="urgent" /><el-option
              label="低"
              value="low" /></el-select
        ></el-form-item>
        <el-form-item label="交付时间"
          ><el-date-picker
            v-model="form.due_at"
            type="datetime"
            placeholder="选择交付时间"
        /></el-form-item>
      </div>
      <template v-if="!operationStep">
        <section v-if="form.new_product" class="new-product-panel" aria-label="新货品资料">
          <div class="new-product-header">
            <div class="new-product-heading">
              <span class="new-product-icon"><el-icon><Box /></el-icon></span>
              <div>
                <div class="new-product-title">新货品资料 <span class="pending-label">待建档</span></div>
                <div class="new-product-description">保存工单时自动创建货品档案，规格可选填。</div>
              </div>
            </div>
            <el-button link type="primary" @click="selectExistingProduct">选择已有货品</el-button>
          </div>
          <div class="new-product-fields">
            <el-form-item label="货品编码" prop="new_product.item_no" :rules="required('货品编码')">
              <el-input v-model="form.new_product.item_no" maxlength="64" placeholder="输入货品编码" />
            </el-form-item>
            <el-form-item label="货品名称" prop="new_product.item_name" :rules="required('货品名称')">
              <el-input ref="newProductNameInput" v-model="form.new_product.item_name" maxlength="128" placeholder="输入货品名称" />
            </el-form-item>
            <el-form-item label="计量单位" prop="new_product.unit_code" :rules="required('计量单位')">
              <el-select v-model="form.new_product.unit_code" placeholder="选择单位" style="width: 100%">
                <el-option v-for="item in units" :key="item.item_code" :label="item.item_name" :value="item.item_code" />
              </el-select>
              <span v-if="unitError" role="alert">{{ unitError }} <el-button link @click="loadUnits">重试</el-button></span>
            </el-form-item>
            <el-form-item label="规格（选填）">
              <el-input v-model="form.new_product.specification" maxlength="128" placeholder="输入规格" />
            </el-form-item>
          </div>
          <div class="new-product-hint">如编码已存在，将核对名称、规格和单位，已有档案不会被覆盖。</div>
        </section>
        <div class="basic-grid">
          <el-form-item label="货品材料">
            <el-input v-model="form.material_name_snapshot" :disabled="configurationLocked" maxlength="256" placeholder="材料名称或牌号" />
          </el-form-item>
          <el-form-item label="热处理">
            <el-input v-model="form.heat_treatment_snapshot" :disabled="configurationLocked" maxlength="256" placeholder="填写热处理要求" />
          </el-form-item>
          <el-form-item label="表面处理">
            <el-input v-model="form.surface_treatment_snapshot" :disabled="configurationLocked" maxlength="500" placeholder="填写表面处理要求" />
          </el-form-item>
        </div>
        <el-form-item label="货品备注（打印到工单卡）">
          <el-input v-model="form.product_note" :disabled="configurationLocked" type="textarea" :rows="2" maxlength="4000" placeholder="填写本件货品的补充要求" />
        </el-form-item>
      </template>
      <el-form-item v-if="!operationStep" label="工单说明（内部，不打印）"
        ><el-input
          v-model="form.note"
          type="textarea"
          :rows="2"
          maxlength="4000"
      /></el-form-item>
      <el-alert
        v-if="configurationLocked"
        :title="
          operationStep
            ? '工单已有执行记录，工序配置不可修改。'
            : '工单已有执行记录，仅允许修改交期、优先级和说明。'
        "
        type="info"
        :closable="false"
      />
      <section v-if="purpose !== 'edit' && !operationStep">
        <h3>产品图纸与模型</h3>
        <ProductDrawingFiles
          v-model="drawingFiles"
          :disabled="saving"
          @removed="drawingRemoved"
        />
        <el-form-item v-if="drawingFiles.length" label="图纸自身版次（选填）">
          <el-input
            v-model="drawingRevision"
            maxlength="128"
            placeholder="按文件实际标注填写，如 A、B；系统修订号自动生成"
          />
        </el-form-item>
      </section>
      <p v-else>图纸与模型请在工单详情的“工单图纸”中维护。</p>
      <el-alert
        v-if="operationStep && form.processing_type_code === 'outsourced'"
        type="info" :closable="false" show-icon
        title="全工序委外请从工艺档案选择一道委外执行的加工工序，回厂后必须检验。若我方需先采购材料，请在其前面添加下料工序。工单下单后，在采购管理 → 委外加工中选择供应商和供料方式。"
      />
      <template v-if="operationStep">
        <span v-if="unitError" role="alert">{{ unitError }} <el-button link @click="loadUnits">重试</el-button></span>
        <WorkOrderOperations :editor="operationsEditor" :materials="purpose === 'edit' ? initialOrder?.cutting_materials || [] : []" :units="units" />
      </template>
      <el-checkbox v-if="operationStep && purpose === 'edit' && !configurationLocked" v-model="refreshEquipmentRequirements">
        保存时同步当前工艺档案的设备要求
      </el-checkbox>
      <p class="publish-note">
        {{
          operationStep
            ? "保存工序后变为待下单，点击列表“下单”进入生产；下单只改变状态，不记录产量或库存。"
            : "先保存工单与货品资料，未配置工序时显示“未配置”，后续由工艺人员配置并下单。"
        }}
      </p>
    </el-form>
    <template #footer
      ><el-button :disabled="saving" @click="visible = false">取消</el-button
      ><template v-if="purpose === 'edit' || purpose === 'configure'"
        ><el-button
          type="primary"
          :loading="saving"
          :disabled="operationStep && configurationLocked"
          @click="submit(false)"
          >{{
            purpose === "configure"
              ? "确认货品"
              : operationStep
                ? "保存工序"
                : "保存变更"
          }}</el-button
        ></template
      ><template v-else
        ><el-button type="primary" :loading="saving" @click="submit(false)"
          >创建工单</el-button
        ></template
      ></template
    >
  </el-dialog>
</template>

<style scoped>
:global(.mes-work-order-dialog .el-dialog__body) {
  max-height: calc(92dvh - 150px);
  overflow-y: auto;
}

.basic-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0 20px;
}

.product-picker {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  width: 100%;
}

.product-picker :deep(.remote-select) {
  flex: 1;
  min-width: 0;
}

.picker-add {
  flex: none;
  color: var(--el-color-primary);
  border-color: var(--el-color-primary-light-7);
  background: var(--el-color-primary-light-9);
}

.picker-create {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  overflow: hidden;
  color: var(--el-color-primary);
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;
}

.picker-create:hover,
.picker-create:focus-visible {
  background: var(--el-color-primary-light-9);
}

.picker-create span,
.pending-product > span:not(.pending-label) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pending-product {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-width: 0;
  height: 32px;
  padding: 0 10px;
  color: var(--el-text-color-primary);
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-light);
  border-radius: 4px;
}

.pending-product .el-icon,
.new-product-icon {
  flex: none;
  color: var(--el-color-primary);
}

.pending-label {
  display: inline-flex;
  flex: none;
  align-items: center;
  padding: 1px 7px;
  font-size: 11px;
  font-weight: 500;
  line-height: 18px;
  color: var(--el-color-warning-dark-2);
  background: var(--el-color-warning-light-9);
  border: 1px solid var(--el-color-warning-light-7);
  border-radius: 4px;
}

.new-product-panel {
  padding: 16px 18px 12px;
  margin: 0 0 20px;
  background: var(--el-color-primary-light-9);
  border: 1px solid var(--el-color-primary-light-7);
  border-radius: 8px;
}

.new-product-header,
.new-product-heading,
.new-product-title {
  display: flex;
  align-items: center;
}

.new-product-header {
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

.new-product-heading,
.new-product-title {
  gap: 10px;
  min-width: 0;
}

.new-product-icon {
  display: grid;
  width: 36px;
  height: 36px;
  font-size: 20px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-color-primary-light-7);
  border-radius: 8px;
  place-items: center;
}

.new-product-title {
  color: var(--el-text-color-primary);
  font-size: 15px;
  font-weight: 600;
  line-height: 22px;
}

.new-product-description,
.new-product-hint {
  font-size: 12px;
  line-height: 19px;
  color: var(--el-text-color-secondary);
}

.new-product-fields {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0 14px;
}

.new-product-fields :deep(.el-form-item) {
  min-width: 0;
  margin-bottom: 14px;
}

.new-product-fields :deep(.el-select) {
  width: 100%;
}

.el-input-number,
.el-date-editor {
  width: 100%;
}

.publish-note {
  margin-top: 16px;
}

p {
  margin: 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

@media (width <= 760px) {
  .basic-grid,
  .new-product-fields {
    grid-template-columns: 1fr;
  }

  .new-product-header {
    align-items: flex-start;
  }
}
</style>
