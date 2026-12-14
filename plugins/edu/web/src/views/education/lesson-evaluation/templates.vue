<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox, type FormInstance } from "element-plus";
import {
  copyLessonEvaluationTemplate,
  createLessonEvaluationTemplate,
  deleteLessonEvaluationTemplate,
  getLessonEvaluationTemplates,
  updateLessonEvaluationTemplate,
  type LessonEvaluationDimension,
  type LessonEvaluationTemplate
} from "@plugins/edu/web/src/api/educationEvaluation";

/** el-table 插槽中的行（Record<PropertyKey, any>） */
type TableRow = Record<PropertyKey, any>;

defineOptions({ name: "EduLessonEvaluationTemplates" });

const loading = ref(false);
const saving = ref(false);
const rows = ref<LessonEvaluationTemplate[]>([]);
const visible = ref(false);
const editingId = ref("");
const activeDimensions = ref<string[]>([]);
const formRef = ref<FormInstance>();
const query = reactive({
  keyword: "",
  is_active: undefined as boolean | undefined
});
const form = reactive({
  template_name: "",
  description: "",
  is_active: true,
  dimension_config: [] as LessonEvaluationDimension[]
});

let keySequence = 0;

function internalKey(prefix: "dimension" | "item") {
  keySequence += 1;
  return `${prefix}_${Date.now().toString(36)}_${keySequence.toString(36)}`;
}

function dimensionScore(dimension: LessonEvaluationDimension) {
  const score = dimension.items.reduce(
    (sum, row) => sum + Number(row.max_score || 0),
    0
  );
  return Math.round(score * 10) / 10;
}

const totalWeight = computed(() => {
  const score = form.dimension_config.reduce(
    (sum, dimension) => sum + dimensionScore(dimension),
    0
  );
  return Math.round(score * 10) / 10;
});

function blankItem() {
  return {
    key: internalKey("item"),
    label: "",
    max_score: 0,
    description: ""
  };
}

function blankDimension(): LessonEvaluationDimension {
  return {
    key: internalKey("dimension"),
    label: "",
    weight: 0,
    items: [blankItem()]
  };
}

async function load() {
  loading.value = true;
  try {
    const { data } = await getLessonEvaluationTemplates({
      keyword: query.keyword || undefined,
      is_active: query.is_active
    });
    rows.value = data;
  } finally {
    loading.value = false;
  }
}

function openCreate() {
  editingId.value = "";
  const firstDimension = blankDimension();
  Object.assign(form, {
    template_name: "",
    description: "",
    is_active: true,
    dimension_config: [firstDimension]
  });
  activeDimensions.value = [firstDimension.key];
  visible.value = true;
}

function openEdit({ id }: TableRow) {
  const row = rows.value.find(item => item.id === id);
  if (!row) return;
  editingId.value = row.id;
  const seen = new Set<string>();
  const uniqueKey = (key: string | undefined, prefix: "dimension" | "item") => {
    const value =
      key && !seen.has(`${prefix}:${key}`) ? key : internalKey(prefix);
    seen.add(`${prefix}:${value}`);
    return value;
  };
  const dimensions: LessonEvaluationDimension[] = (
    JSON.parse(
      JSON.stringify(row.dimension_config || [])
    ) as LessonEvaluationDimension[]
  ).map(dimension => ({
    ...dimension,
    key: uniqueKey(dimension.key, "dimension"),
    items: dimension.items.map(item => ({
      ...item,
      key: uniqueKey(item.key, "item"),
      max_score: Number(item.max_score || 0),
      description: item.description || ""
    }))
  }));
  Object.assign(form, {
    template_name: row.template_name,
    description: row.description || "",
    is_active: row.is_active,
    dimension_config: dimensions
  });
  activeDimensions.value = dimensions[0]?.key ? [dimensions[0].key] : [];
  visible.value = true;
}

function addDimension() {
  const dimension = blankDimension();
  form.dimension_config.push(dimension);
  activeDimensions.value = [...activeDimensions.value, dimension.key];
}

function removeDimension(index: number, key: string) {
  form.dimension_config.splice(index, 1);
  activeDimensions.value = activeDimensions.value.filter(item => item !== key);
}

function addItem(dimension: LessonEvaluationDimension) {
  dimension.items.push(blankItem());
}

function removeItem(dimension: LessonEvaluationDimension, index: number) {
  if (dimension.items.length === 1) {
    ElMessage.warning("每个维度至少保留一个评分项");
    return;
  }
  dimension.items.splice(index, 1);
}

async function save() {
  await formRef.value?.validate();
  if (!form.dimension_config.length)
    return ElMessage.warning("至少添加一个评分维度");
  if (Math.abs(totalWeight.value - 100) > 0.001)
    return ElMessage.warning("所有评分项的满分合计必须为100分");
  const itemKeys = new Set<string>();
  for (const dimension of form.dimension_config) {
    if (!dimension.label.trim()) return ElMessage.warning("请填写维度名称");
    if (!dimension.items.length)
      return ElMessage.warning(`${dimension.label}至少需要一个评分项`);
    if (dimension.items.some(item => !item.label.trim()))
      return ElMessage.warning(`${dimension.label}存在未填写名称的评分项`);
    if (dimension.items.some(item => Number(item.max_score || 0) <= 0))
      return ElMessage.warning(`${dimension.label}的评分项满分必须大于0`);
    for (const item of dimension.items) {
      if (itemKeys.has(item.key)) item.key = internalKey("item");
      itemKeys.add(item.key);
    }
  }
  const payload = {
    template_name: form.template_name,
    description: form.description || undefined,
    is_active: form.is_active,
    dimension_config: form.dimension_config.map(dimension => ({
      key: dimension.key,
      label: dimension.label,
      weight: dimensionScore(dimension),
      items: dimension.items.map(item => ({
        key: item.key,
        label: item.label,
        max_score: Number(item.max_score),
        description: item.description || undefined
      }))
    }))
  };
  saving.value = true;
  try {
    if (editingId.value)
      await updateLessonEvaluationTemplate(editingId.value, payload);
    else await createLessonEvaluationTemplate(payload);
    ElMessage.success("评分模板已保存");
    visible.value = false;
    await load();
  } finally {
    saving.value = false;
  }
}

async function copyRow(row: TableRow) {
  await copyLessonEvaluationTemplate(row.id);
  ElMessage.success("已复制为停用模板");
  await load();
}

async function removeRow(row: TableRow) {
  await ElMessageBox.confirm(`确定删除“${row.template_name}”吗？`, "删除模板", {
    confirmButtonClass: "app-button-danger",
    type: "warning"
  });
  await deleteLessonEvaluationTemplate(row.id);
  ElMessage.success("模板已删除");
  await load();
}

onMounted(load);
function searchList() {
  return load();
}

function resetList() {
  Object.assign(query, { keyword: "", is_active: undefined });
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <div class="main list-page list-presentation-container">
    <section class="list-section">
      <ReListHeading data-list-key="templates-0" />
      <section class="list-query-panel">
        <el-form class="list-filters" inline @submit.prevent>
          <el-form-item label="模板名称">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入关键词"
              @keyup.enter="searchList"
            />
          </el-form-item>
          <el-form-item label="状态">
            <el-select
              v-model="query.is_active"
              clearable
              placeholder="请选择状态"
              style="width: 120px"
            >
              <el-option label="启用" :value="true" />
              <el-option label="停用" :value="false" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <div class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="searchList"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetList">重置</el-button>
            </div>
          </el-form-item>
        </el-form>
        <ReListTable
          :list-heading="false"
          list-key="templates-0"
          list-local
          :list-refresh="load"
          v-loading="loading"
          :data="rows"
          border
        >
          <el-table-column
            prop="template_name"
            label="模板名称"
            min-width="210"
          />
          <el-table-column
            prop="description"
            label="说明"
            min-width="240"
            show-overflow-tooltip
          />
          <el-table-column prop="dimension_config" label="维度" width="90">
            <template #default="{ row }">{{
              row.dimension_config?.length || 0
            }}</template>
          </el-table-column>
          <el-table-column label="总分" width="90">
            <template #default>100</template>
          </el-table-column>
          <el-table-column prop="is_active" label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.is_active ? 'success' : 'info'">
                {{ row.is_active ? "启用" : "停用" }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="220" fixed="right">
            <template #default="{ row }">
              <el-button
                data-list-action="edit"
                link
                type="primary"
                @click="openEdit(row)"
                >编辑</el-button
              >
              <el-button data-action="neutral" link type="primary" @click="copyRow(row)"
                >复制</el-button
              >
              <el-button
                data-list-action="delete"
                link
                type="danger"
                @click="removeRow(row)"
                >删除</el-button
              >
            </template>
          </el-table-column>

          <template #list-actions
            ><el-button
              data-list-action="create"
              type="primary"
              @click="openCreate"
              >新增模板</el-button
            ></template
          >
        </ReListTable>
      </section>
    </section>

    <el-dialog
      v-model="visible"
      :title="editingId ? '编辑评分模板' : '新增评分模板'"
      class="template-editor-dialog"
      append-to-body
      width="1040px"
      top="4vh"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <el-form ref="formRef" :model="form" label-position="top">
        <div class="basic-fields">
          <el-form-item
            class="template-name-field"
            label="模板名称"
            prop="template_name"
            :rules="[{ required: true, message: '请输入模板名称' }]"
          >
            <el-input
              v-model="form.template_name"
              maxlength="128"
              placeholder="例如：课堂教学听评课表"
            />
          </el-form-item>
          <el-form-item label="模板状态" class="template-status-field">
            <div class="status-switch">
              <el-switch v-model="form.is_active" />
              <span>{{ form.is_active ? "启用" : "停用" }}</span>
            </div>
          </el-form-item>
        </div>
        <el-form-item label="模板说明">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="2"
            maxlength="500"
            show-word-limit
            placeholder="说明模板适用的课程或评价场景"
          />
        </el-form-item>

        <div class="dimension-toolbar">
          <div>
            <div class="section-title">评分内容</div>
            <div class="section-hint">
              系统自动维护内部数据标识；维度分值由评分项满分自动汇总。
            </div>
          </div>
          <div class="dimension-actions">
            <div
              class="total-score"
              :class="{ 'is-valid': totalWeight === 100 }"
            >
              总分 <strong>{{ totalWeight }}</strong> / 100
            </div>
            <el-button
              data-list-action="create"
              type="primary"
              plain
              @click="addDimension"
              >添加维度</el-button
            >
          </div>
        </div>

        <el-collapse v-model="activeDimensions" class="dimension-collapse">
          <el-collapse-item
            v-for="(dimension, dIndex) in form.dimension_config"
            :key="dimension.key"
            :name="dimension.key"
          >
            <template #title>
              <div class="dimension-title">
                <span class="dimension-index">{{ dIndex + 1 }}</span>
                <span class="dimension-name">{{
                  dimension.label || `未命名维度 ${dIndex + 1}`
                }}</span>
                <el-tag
                  :type="dimensionScore(dimension) > 0 ? 'primary' : 'info'"
                  effect="plain"
                >
                  {{ dimensionScore(dimension) }} 分
                </el-tag>
                <el-button
                  data-list-action="delete"
                  type="danger"
                  link
                  @click.stop="removeDimension(dIndex, dimension.key)"
                  >删除</el-button
                >
              </div>
            </template>

            <div class="dimension-content">
              <el-form-item label="维度名称" class="dimension-name-field">
                <el-input
                  v-model="dimension.label"
                  maxlength="128"
                  placeholder="例如：教学目标"
                />
              </el-form-item>

              <div class="score-items-title">
                <div>
                  <strong>评分项</strong>
                  <span>每项设置名称、满分和评分参考说明</span>
                </div>
                <el-button
                  data-list-action="create"
                  link
                  type="primary"
                  @click="addItem(dimension)"
                  >添加评分项</el-button
                >
              </div>

              <div class="score-item-table">
                <div class="score-item-row score-item-header">
                  <span>序号</span><span>评分项名称</span><span>满分</span
                  ><span>评分说明</span><span>操作</span>
                </div>
                <div
                  v-for="(item, itemIndex) in dimension.items"
                  :key="item.key"
                  class="score-item-row"
                >
                  <span class="item-index">{{ itemIndex + 1 }}</span>
                  <el-input
                    v-model="item.label"
                    maxlength="128"
                    placeholder="评分项名称"
                  />
                  <el-input-number
                    v-model="item.max_score"
                    :min="0.1"
                    :max="100"
                    :precision="1"
                    controls-position="right"
                  />
                  <el-input
                    v-model="item.description"
                    maxlength="500"
                    placeholder="填写评分依据，方便评课人理解"
                  />
                  <el-button
                    data-list-action="delete"
                    type="danger"
                    link
                    @click="removeItem(dimension, itemIndex)"
                    >删除</el-button
                  >
                </div>
              </div>

              <div class="dimension-summary">
                本维度共 {{ dimension.items.length }} 个评分项，满分
                <strong>{{ dimensionScore(dimension) }}</strong> 分
              </div>
            </div>
          </el-collapse-item>
        </el-collapse>

        <el-empty
          v-if="!form.dimension_config.length"
          description="还没有评分维度，请先添加维度"
          :image-size="72"
        >
          <el-button
            data-list-action="create"
            type="primary"
            plain
            @click="addDimension"
            >添加第一个维度</el-button
          >
        </el-empty>

        <el-alert
          v-if="form.dimension_config.length && totalWeight !== 100"
          class="score-alert"
          :title="`当前总分为 ${totalWeight} 分，还需调整为 100 分后才能保存。`"
          type="warning"
          :closable="false"
          show-icon
        />
      </el-form>
      <template #footer>
        <div class="dialog-footer">
          <span>保存条件：评分项满分合计为 100 分</span>
          <div>
            <el-button data-action="neutral" @click="visible = false">取消</el-button>
            <el-button
              data-action="primary"
              type="primary"
              :loading="saving"
              :disabled="totalWeight !== 100"
              @click="save"
              >保存模板</el-button
            >
          </div>
        </div>
      </template>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<style scoped>
.header-row,
.dimension-toolbar,
.dimension-actions,
.dimension-title,
.score-items-title,
.dialog-footer,
.status-switch {
  display: flex;
  align-items: center;
}

.header-row,
.dimension-toolbar,
.score-items-title,
.dialog-footer {
  justify-content: space-between;
}

.title {
  font-size: 18px;
  font-weight: 600;
}

.hint,
.section-hint {
  margin-top: 6px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.basic-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 160px;
  gap: 20px;
}

.template-name-field,
.template-status-field,
.dimension-name-field {
  margin-bottom: 16px;
}

.status-switch {
  gap: 10px;
  height: 32px;
  color: var(--el-text-color-regular);
}

.dimension-toolbar {
  margin: 22px 0 12px;
}

.section-title {
  font-size: 16px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.dimension-actions {
  gap: 14px;
}

.total-score {
  min-width: 116px;
  color: var(--el-color-warning);
  text-align: right;
}

.total-score strong {
  font-size: 20px;
}

.total-score.is-valid {
  color: var(--el-color-success);
}

.dimension-collapse {
  overflow: hidden;
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
}

.dimension-title {
  gap: 12px;
  width: calc(100% - 12px);
  min-width: 0;
}

.dimension-index {
  display: inline-flex;
  flex: 0 0 28px;
  align-items: center;
  justify-content: center;
  height: 28px;
  font-weight: 600;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 6px;
}

.dimension-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 600;
  color: var(--el-text-color-primary);
  white-space: nowrap;
}

.dimension-content {
  padding: 4px 2px 8px;
}

.score-items-title {
  margin: 4px 0 10px;
  color: var(--el-text-color-primary);
}

.score-items-title span {
  margin-left: 8px;
  font-size: 13px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.score-item-table {
  overflow: hidden;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.score-item-row {
  display: grid;
  grid-template-columns:
    48px minmax(150px, 1fr) 132px minmax(240px, 1.8fr)
    56px;
  gap: 10px;
  align-items: center;
  padding: 10px 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.score-item-row:first-child {
  border-top: 0;
}

.score-item-header {
  padding-top: 8px;
  padding-bottom: 8px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
}

.item-index {
  color: var(--el-text-color-secondary);
  text-align: center;
}

.dimension-summary {
  margin-top: 10px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  text-align: right;
}

.dimension-summary strong {
  color: var(--el-text-color-primary);
}

.score-alert {
  margin-top: 14px;
}

.dialog-footer > span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

:deep(.dimension-collapse .el-collapse-item__header) {
  height: 54px;
  padding: 0 16px;
  background: var(--el-fill-color-lighter);
}

:deep(.dimension-collapse .el-collapse-item__content) {
  padding: 14px 16px 16px;
}

:deep(
  .dimension-collapse .el-collapse-item:last-child .el-collapse-item__header
) {
  border-bottom: 0;
}

:global(.template-editor-dialog) {
  max-width: calc(100vw - 40px);
}

:global(.template-editor-dialog .el-dialog__body) {
  max-height: calc(88vh - 150px);
  padding-top: 14px;
  overflow-y: auto;
}

@media (width <= 900px) {
  .basic-fields {
    grid-template-columns: 1fr;
    gap: 0;
  }

  .dimension-toolbar,
  .dialog-footer {
    gap: 12px;
    align-items: flex-start;
  }

  .score-item-row {
    grid-template-columns:
      36px minmax(120px, 1fr) 112px minmax(180px, 1.5fr)
      48px;
    gap: 6px;
    padding-right: 8px;
    padding-left: 8px;
  }
}
</style>
