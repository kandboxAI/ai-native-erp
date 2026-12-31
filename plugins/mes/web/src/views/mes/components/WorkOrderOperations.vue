<script setup lang="ts">
import draggable from "vuedraggable/src/vuedraggable";
import RemoteSelect from "./RemoteSelect.vue";
import ArchiveOperationPicker from "./ArchiveOperationPicker.vue";
import CuttingMaterial from "./CuttingMaterial.vue";
import CuttingReferences from "./CuttingReferences.vue";
import type { MesCuttingMaterial } from "@plugins/mes/web/src/api/mes";
import type { OperationDraft } from "../work-orders/operationDefinitions";
import type { useWorkOrderOperations } from "../work-orders/useWorkOrderOperations";
const props = withDefaults(defineProps<{
  editor: ReturnType<typeof useWorkOrderOperations>;
  materials?: MesCuttingMaterial[];
  units?: { item_code: string; item_name: string }[];
}>(), { materials: () => [], units: () => [] });
const {
  form,
  configurationLocked,
  saving,
  manage,
  canSaveRoutes,
  unit,
  source,
  templateChoices,
  templateId,
  templateLoading,
  templateError,
  templatesLoaded,
  routeVisible,
  routeSaving,
  routeForm,
  activeOperationKey,
  operationList,
  searchTemplates,
  applyTemplate,
  openSaveRoute,
  saveCurrentRoute,
  move,
  orderChanged,
  removeOperation,
  addOperation,
} = props.editor;

function addMaterial(row: OperationDraft, ref?: MesCuttingMaterial) {
  row.purchase_lines.push({
    source_key: ref?.source_key ?? null,
    material: ref?.material || null,
    specification: ref?.specification || null,
    usage: Number(ref?.usage || 1),
    unit_code: ref ? ref.unit_code : props.units.find(u => u.item_code === unit.value)?.item_code || null,
    is_quality_required: row.purchase_kind_key === "semi",
  });
}

function expandLegacy(row: OperationDraft) {
  const key = row.purchase_source_key || "main";
  for (const ref of props.materials) {
    addMaterial(row, ref);
    if (ref.source_key === key) {
      const line = row.purchase_lines[row.purchase_lines.length - 1];
      line.material = row.purchase_material || line.material;
      line.specification = row.purchase_specification || line.specification;
      line.usage = row.purchase_usage || line.usage;
      line.unit_code = row.purchase_unit_code || line.unit_code;
    }
  }
  row.purchase_source_key = row.purchase_material = row.purchase_specification = row.purchase_unit_code = null;
  row.purchase_usage = null;
}

function changePurchase(row: OperationDraft) {
  row.is_quality_required = row.purchase_kind_key === "semi";
  if (!row.purchase_kind_key) {
    row.purchase_lines = [];
    row.purchase_source_key = row.purchase_material = row.purchase_specification = row.purchase_unit_code = null;
    row.purchase_usage = null;
    return;
  }
  if (row.purchase_lines.length) {
    row.purchase_lines.forEach(m => { m.is_quality_required = row.is_quality_required; });
  } else if (!row.purchase_material && !row.purchase_source_key) {
    props.materials.forEach(m => addMaterial(row, m));
    if (!props.materials.length && props.units.length) {
      addMaterial(row);
      row.purchase_lines[0].material = form.material_name_snapshot || null;
    }
  }
}

function sourceName(key?: string | null) {
  const m = props.materials.find(m => m.source_key === key);
  if (!m) return "手工材料";
  if (key === "main") return "主材料";
  return [key?.startsWith("component:") ? "组件" : "附加材料", m.name, m.drawing_no].filter(Boolean).join(" · ");
}
</script>
<template>
  <section class="work-order-operations" aria-label="工序配置表单">
    <CuttingReferences :materials="materials" :quantity="form.planned_quantity" />
    <div class="section-heading">
      <div>
        <h3>
          生产工序
          <span class="operation-count">{{ form.operations.length }} 道</span>
        </h3>
        <p>
          拖动左侧手柄调整执行顺序，点击工序展开编辑。数量留空时沿用工单计划数量。
        </p>
      </div>
      <el-button
        :disabled="configurationLocked || form.operations.length >= 100"
        @click="addOperation"
        >＋ 添加工序</el-button
      >
    </div>
    <el-form-item label="工艺路线" class="route-field">
      <div class="template-toolbar">
        <el-select
          v-model="templateId"
          filterable
          remote
          clearable
          :remote-method="searchTemplates"
          :loading="templateLoading"
          :disabled="configurationLocked || saving || !form.org_id"
          placeholder="选择已有工艺路线"
          style="width: min(460px, 100%)"
          @visible-change="(value) => value && searchTemplates()"
        >
          <el-option
            v-if="
              form.process_template_id &&
              !templateChoices.some(
                (item) => item.id === form.process_template_id,
              )
            "
            :value="form.process_template_id"
            :label="`已应用路线 · v${form.process_template_version_snapshot}`"
            disabled
          />
          <el-option
            v-for="item in templateChoices"
            :key="item.id"
            :value="item.id"
            :disabled="item.is_product_active === false"
            :label="`${item.template_no} · ${item.template_name} · ${item.product_option?.label || (item.product_item_id ? '产品专用' : '组织通用')} · v${item.version_no}`"
          />
        </el-select>
        <el-button
          :disabled="
            configurationLocked ||
            saving ||
            templateLoading ||
            !templateId ||
            !templateChoices.some((item) => item.id === templateId)
          "
          @click="applyTemplate"
          >应用路线并生成工序</el-button
        >
        <el-button
          v-if="canSaveRoutes"
          :disabled="
            configurationLocked ||
            saving ||
            routeSaving ||
            !form.org_id ||
            !form.operations.length
          "
          @click="openSaveRoute"
          >当前工序另存为路线</el-button
        >
        <small v-if="form.process_template_id"
          >已应用路线修订
          {{
            form.process_template_version_snapshot
          }}；可按本单调整，路线更新不影响本单。</small
        >
      </div>
      <el-alert
        v-if="templateError"
        :title="templateError"
        type="error"
        :closable="false"
      />
      <small v-else-if="templatesLoaded && !templateChoices.length"
        >未找到适用的启用路线，可更换关键词，或把当前工序另存为路线。</small
      >
      <small v-else-if="!configurationLocked"
        >可选用当前货品专用或同组织通用路线，也可手工添加工序。</small
      >
    </el-form-item>
    <div
      ref="operationList"
      class="operation-list"
      role="region"
      aria-label="生产工序列表"
    >
      <draggable
        v-model="form.operations"
        item-key="key"
        handle=".operation-drag-handle"
        :animation="180"
        :disabled="saving || configurationLocked"
        ghost-class="operation-sort-ghost"
        drag-class="operation-sort-drag"
        @change="orderChanged"
      >
        <template #item="{ element: row, index }">
          <div
            class="operation-card"
            :class="{ expanded: activeOperationKey === row.key }"
            :data-operation-key="row.key"
          >
            <div class="operation-heading">
              <button
                type="button"
                class="operation-drag-handle"
                :disabled="saving || configurationLocked"
                :aria-label="`拖动第${index + 1}道工序调整顺序`"
                title="拖动调整顺序"
              >
                ⠿
              </button>
              <button
                type="button"
                class="operation-toggle"
                :aria-expanded="activeOperationKey === row.key"
                :aria-controls="`operation-editor-${row.key}`"
                @click="
                  activeOperationKey =
                    activeOperationKey === row.key ? undefined : row.key
                "
              >
                <span class="sequence">{{ index + 1 }}</span>
                <span class="operation-summary"
                  ><strong>{{ row.operation_name || "新工序" }}</strong>
                  <el-tag
                    v-if="
                      !row.process_id &&
                      row.operation_description?.includes('工艺档案待匹配：')
                    "
                    type="warning"
                    size="small"
                    >待匹配工艺</el-tag
                  >
                  ><small
                    >工序号 {{ row.operation_no || "未填写" }} · 计划
                    {{ row.planned_quantity ?? form.planned_quantity }}
                    {{ unit
                    }}{{
                      row.work_center_name ? ` · ${row.work_center_name}` : ""
                    }}</small
                  ></span
                >
                <span class="expand-label">{{
                  activeOperationKey === row.key ? "收起 ▴" : "编辑 ▾"
                }}</span>
              </button>
              <div class="operation-actions">
                <el-button
                  text
                  :disabled="saving || configurationLocked || index === 0"
                  :aria-label="`上移第${index + 1}道工序`"
                  @click="move(index, -1)"
                  >上移</el-button
                ><el-button
                  text
                  :disabled="
                    saving ||
                    configurationLocked ||
                    index === form.operations.length - 1
                  "
                  :aria-label="`下移第${index + 1}道工序`"
                  @click="move(index, 1)"
                  >下移</el-button
                ><el-button
                  text
                  type="danger"
                  :disabled="saving || configurationLocked"
                  @click="removeOperation(index)"
                  >删除</el-button
                >
              </div>
            </div>
            <div
              v-show="activeOperationKey === row.key"
              :id="`operation-editor-${row.key}`"
              class="operation-editor"
            >
              <fieldset
                :disabled="configurationLocked"
                class="operation-fields"
              >
                <ArchiveOperationPicker
                  :org-id="form.org_id"
                  :model-value="row"
                  :load-options="source.loadArchives"
                  :disabled="configurationLocked"
                  @update:model-value="(value) => Object.assign(row, value)"
                />
                <div class="operation-grid">
                  <el-form-item
                    label="工序号"
                    :prop="`operations.${index}.operation_no`"
                    :rules="[
                      {
                        required: true,
                        whitespace: true,
                        message: '请填写工序号',
                        trigger: 'blur',
                      },
                    ]"
                    ><el-input v-model="row.operation_no" maxlength="64"
                  /></el-form-item>
                  <el-form-item
                    label="工序名称"
                    :prop="`operations.${index}.operation_name`"
                    :rules="[
                      {
                        required: true,
                        whitespace: true,
                        message: '请填写工序名称',
                        trigger: 'blur',
                      },
                    ]"
                    ><el-input
                      v-model="row.operation_name"
                      :disabled="!!row.process_id"
                      maxlength="128"
                      placeholder="如：下料 / CNC / 装配"
                  /></el-form-item>
                  <el-form-item label="按图采购下料">
                    <el-select
                      v-model="row.purchase_kind_key"
                      :disabled="!row.purchase_kind_key && form.operations.some(op => !!op.purchase_kind_key)"
                      clearable
                      placeholder="普通工序（无需采购）"
                      @change="changePurchase(row)"
                    >
                      <el-option
                        label="外采原料（半成品，需质检）"
                        value="semi"
                      />
                      <el-option label="毛坯料（免检）" value="blank" />
                    </el-select>
                  </el-form-item>
                  <div v-if="row.purchase_kind_key && row.purchase_lines?.length" class="cutting-list">
                    <div class="section-heading">
                      <strong>下料清单（{{ row.purchase_lines.length }} 项）</strong>
                      <el-button link type="primary" :disabled="configurationLocked || row.purchase_lines.length >= 300" @click="addMaterial(row)">＋ 添加材料</el-button>
                    </div>
                    <el-table :data="row.purchase_lines" border size="small" max-height="360">
                      <el-table-column label="来源" min-width="128">
                        <template #default="{ row: m }">{{ sourceName(m.source_key) }}</template>
                      </el-table-column>
                      <el-table-column label="下料材料" min-width="150">
                        <template #default="{ row: m }">
                          <CuttingMaterial v-model="m.material" :product-id="form.product_item_id" :disabled="configurationLocked" />
                        </template>
                      </el-table-column>
                      <el-table-column label="下料规格" min-width="160">
                        <template #default="{ row: m }">
                          <el-input v-model="m.specification" maxlength="128" placeholder="尺寸及加工余量" />
                        </template>
                      </el-table-column>
                      <el-table-column label="单件用量" width="102">
                        <template #default="{ row: m }">
                          <el-input-number v-model="m.usage" :min="0.001" :precision="3" :controls="false" />
                        </template>
                      </el-table-column>
                      <el-table-column label="单位" width="104">
                        <template #default="{ row: m }">
                          <el-select v-model="m.unit_code" filterable placeholder="请选择">
                            <el-option v-for="u in units" :key="u.item_code" :label="u.item_name" :value="u.item_code" />
                          </el-select>
                        </template>
                      </el-table-column>
                      <el-table-column label="下料总量" width="95">
                        <template #default="{ row: m }">
                          {{ m.usage ? Number(((row.planned_quantity || form.planned_quantity) * m.usage).toFixed(6)) : "—" }}
                        </template>
                      </el-table-column>
                      <el-table-column label="来料质检" width="81" align="center">
                        <template #default="{ row: m }"><el-checkbox v-model="m.is_quality_required" /></template>
                      </el-table-column>
                      <el-table-column label="操作" width="65">
                        <template #default="{ row: m, $index: i }">
                          <el-button v-if="!m.source_key && row.purchase_lines.length > 1" link type="danger" @click="row.purchase_lines.splice(i, 1)">移除</el-button>
                        </template>
                      </el-table-column>
                    </el-table>
                    <small>开始下料后，全部材料一起进入待采购。可分开或合并采购，全部合格入库后完成下料。</small>
                  </div>
                  <template v-else-if="row.purchase_kind_key">
                  <div v-if="materials.length > 1 && !configurationLocked" class="cutting-list">
                    当前为旧版单项下料。
                    <el-button link type="primary" @click="expandLegacy(row)">补齐全部报价材料</el-button>
                  </div>
                  <el-form-item v-if="row.purchase_kind_key" label="下料材料">
                    <CuttingMaterial
                      v-model="row.purchase_material"
                      :default-material="row.purchase_source_key && row.purchase_source_key !== 'main' ? null : form.material_name_snapshot"
                      :product-id="form.product_item_id"
                      :disabled="configurationLocked"
                    />
                  </el-form-item>
                  <el-form-item v-if="row.purchase_kind_key" label="下料规格">
                    <el-input
                      v-model="row.purchase_specification"
                      maxlength="128"
                      placeholder="尺寸及加工余量"
                    />
                  </el-form-item>
                  <el-form-item v-if="row.purchase_kind_key" label="单件用量">
                    <el-input-number v-model="row.purchase_usage" :min="0.001" :precision="3" :controls="false" placeholder="1" />
                  </el-form-item>
                  <el-form-item v-if="row.purchase_kind_key && units.length" label="下料单位">
                    <el-select v-model="row.purchase_unit_code" filterable :clearable="!row.purchase_source_key"
                      :placeholder="row.purchase_source_key ? '请选择单位' : unit || '沿用工单单位'">
                      <el-option v-for="u in units" :key="u.item_code" :label="u.item_name" :value="u.item_code" />
                    </el-select>
                  </el-form-item>
                  <el-form-item v-if="row.purchase_kind_key" label="下料总量">
                    {{ Number(((row.planned_quantity || form.planned_quantity) * (row.purchase_usage || 1)).toFixed(6)) }}
                    {{ units.find(u => u.item_code === row.purchase_unit_code)?.item_name || (row.purchase_source_key ? '待选单位' : unit) }}
                  </el-form-item>
                  </template>
                  <el-form-item label="计划数量（可选）"
                    ><el-input-number
                      v-model="row.planned_quantity"
                      :min="0.001"
                      :precision="3"
                      :controls="false"
                      :placeholder="String(form.planned_quantity)"
                  /></el-form-item>
                  <el-form-item label="单件预计工时（小时）"
                    ><el-input-number
                      :model-value="
                        row.standard_minutes_per_unit == null
                          ? undefined
                          : row.standard_minutes_per_unit / 60
                      "
                      :min="0.001"
                      :max="87600"
                      :precision="3"
                      :controls="false"
                      placeholder="填写每件耗时"
                      @update:model-value="
                        (value) =>
                          (row.standard_minutes_per_unit =
                            value == null
                              ? undefined
                              : Number((value * 60).toFixed(3)))
                      "
                    />
                    <small v-if="row.standard_minutes_per_unit != null"
                      >按
                      {{ row.planned_quantity ?? form.planned_quantity }}
                      {{ unit || "件" }}，预计共
                      {{
                        Number(
                          (
                            (row.standard_minutes_per_unit *
                              (row.planned_quantity ?? form.planned_quantity)) /
                            60
                          ).toFixed(3),
                        )
                      }}
                      小时</small
                    >
                  </el-form-item>
                  <el-form-item label="工作中心"
                    ><el-input
                      v-model="row.work_center_name"
                      maxlength="128"
                      placeholder="如：机加工车间"
                  /></el-form-item>
                  <el-form-item label="工作站"
                    ><el-input
                      v-model="row.workstation_name"
                      maxlength="128"
                      placeholder="如：CNC-01"
                  /></el-form-item>
                  <el-form-item label="报工账号（可选）"
                    ><RemoteSelect
                      v-model="row.assigned_user_id"
                      :disabled="configurationLocked || !form.org_id"
                      :initial-option="
                        row.assigned_user_id && row.assigned_user_name
                          ? {
                              value: row.assigned_user_id,
                              label: row.assigned_user_name,
                            }
                          : undefined
                      "
                      :context-key="form.org_id"
                      :load-options="
                        (keyword) =>
                          source.loadAssignees(keyword, form.org_id, manage)
                      "
                      placeholder="选择组织后按姓名查找"
                      @select="
                        (option) =>
                          (row.assigned_user_name = option?.label || '')
                      "
                  /></el-form-item>
                </div>
                <el-form-item label="工艺说明"
                  ><el-input
                    v-model="row.operation_description"
                    type="textarea"
                    :rows="2"
                    maxlength="4000"
                    placeholder="填写本工序的操作要求"
                /></el-form-item>
              </fieldset>
            </div>
          </div>
        </template>
      </draggable>
    </div>
    <el-dialog
      v-model="routeVisible"
      title="当前工序另存为工艺路线"
      width="min(560px, 94vw)"
      append-to-body
      :close-on-click-modal="!routeSaving"
      :close-on-press-escape="!routeSaving"
      :show-close="!routeSaving"
    >
      <el-form label-position="top" @submit.prevent="saveCurrentRoute">
        <el-form-item label="路线编号" required
          ><el-input
            v-model="routeForm.template_no"
            maxlength="64"
            :disabled="routeSaving"
            placeholder="同组织内唯一"
        /></el-form-item>
        <el-form-item label="路线名称" required
          ><el-input
            v-model="routeForm.template_name"
            maxlength="128"
            :disabled="routeSaving"
        /></el-form-item>
        <el-form-item label="适用范围"
          ><el-radio-group v-model="routeForm.scope" :disabled="routeSaving"
            ><el-radio value="product" :disabled="!form.product_item_id"
              >当前产品专用</el-radio
            ><el-radio value="general">组织通用</el-radio></el-radio-group
          ></el-form-item
        >
        <p>
          保存当前
          {{ form.operations.length }}
          道工序的顺序、工艺、设备、要求及单件工时，不包含本单计划数量和派工人员。新路线立即启用。
        </p>
      </el-form>
      <template #footer
        ><el-button :disabled="routeSaving" @click="routeVisible = false"
          >取消</el-button
        ><el-button
          type="primary"
          :loading="routeSaving"
          @click="saveCurrentRoute"
          >保存工艺路线</el-button
        ></template
      >
    </el-dialog>
  </section>
</template>
<style scoped>
.template-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  width: 100%;
  margin: 12px 0;
}

.route-field :deep(.el-form-item__content) {
  display: block;
  min-width: 0;
}

.operation-fields {
  min-width: 0;
  padding: 0;
  margin: 0;
  border: 0;
}

.cutting-list {
  grid-column: 1 / -1;
  min-width: 0;
  margin-bottom: 20px;
}

.operation-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0 20px;
}

.el-input-number {
  width: 100%;
}

.section-heading,
.operation-heading {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
}

.section-heading {
  margin: 12px 0 16px;
}

h3 {
  margin: 0 0 6px;
  font-size: 16px;
}

p {
  margin: 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.operation-card {
  margin-bottom: 10px;
  background: var(--el-fill-color-blank);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
}

.operation-card.expanded {
  border-color: var(--el-color-primary-light-5);
}

.operation-list {
  max-height: min(460px, 45dvh);
  padding: 2px 8px 2px 2px;
  overflow-y: auto;
  scrollbar-gutter: stable;
  overscroll-behavior: contain;
}

.operation-heading {
  gap: 8px;
  padding: 10px 12px;
}

.operation-toggle {
  display: flex;
  flex: 1;
  align-items: center;
  min-width: 0;
  padding: 0;
  color: inherit;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
}

.operation-toggle:focus-visible,
.operation-drag-handle:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 3px;
  border-radius: 4px;
}

.operation-summary {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.operation-summary strong,
.operation-summary small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.operation-summary small,
.expand-label,
.operation-count {
  font-size: 12px;
  font-weight: normal;
  color: var(--el-text-color-secondary);
}

.expand-label {
  flex-shrink: 0;
  margin: 0 10px;
}

.operation-actions {
  flex-shrink: 0;
}

.operation-drag-handle {
  flex-shrink: 0;
  padding: 4px;
  font-size: 24px;
  line-height: 1;
  color: var(--el-text-color-placeholder);
  touch-action: none;
  cursor: grab;
  background: transparent;
  border: 0;
}

.operation-drag-handle:active {
  cursor: grabbing;
}

.operation-drag-handle:disabled {
  cursor: not-allowed;
}

.operation-sort-ghost {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary);
  opacity: 0.4;
}

.operation-sort-drag {
  box-shadow: var(--el-box-shadow-light);
}

.operation-editor {
  padding: 16px 20px 0;
  border-top: 1px solid var(--el-border-color-lighter);
}

.sequence {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  margin-right: 8px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 6px;
}

@media (width <= 760px) {
  .operation-grid {
    grid-template-columns: 1fr;
  }

  .section-heading {
    align-items: flex-start;
  }

  .operation-heading {
    flex-wrap: wrap;
  }

  .operation-toggle {
    flex-basis: calc(100% - 40px);
  }

  .operation-actions {
    margin-left: auto;
  }
}
</style>
