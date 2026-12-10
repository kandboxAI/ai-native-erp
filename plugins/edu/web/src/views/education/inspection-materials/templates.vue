<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  departmentOptions,
  inspectionTypeOptions
} from "@plugins/edu/web/src/views/education/inspection-materials/mock";
import {
  createBlankTemplate,
  duplicateTemplate,
  inspectionMaterialState,
  loadInspectionData,
  saveTemplate
} from "@plugins/edu/web/src/views/education/inspection-materials/store";
import type {
  InspectionCategory,
  InspectionIndicator,
  InspectionTemplate
} from "@plugins/edu/web/src/views/education/inspection-materials/types";

defineOptions({ name: "EduInspectionMaterialsTemplates" });

const router = useRouter();
const editing = ref<InspectionTemplate | null>(null);
const selectedId = ref("");
const colorPalette = [
  "#2563eb",
  "#7c3aed",
  "#db2777",
  "#0891b2",
  "#dc2626",
  "#ea580c",
  "#be123c",
  "#059669",
  "#475569"
];

const templates = computed(() => inspectionMaterialState.templates);
const indicatorTotal = computed(() =>
  editing.value?.categories.reduce(
    (sum, category) => sum + category.indicators.length,
    0
  )
);

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value));
}

function selectTemplate(template: InspectionTemplate) {
  selectedId.value = template.id;
  editing.value = clone(template);
}

function newTemplate() {
  const template = createBlankTemplate();
  selectedId.value = template.id;
  editing.value = template;
}

async function copyTemplate() {
  if (!selectedId.value) return;
  const copy = await duplicateTemplate(selectedId.value);
  if (!copy) {
    ElMessage.error("模板复制失败，请稍后重试");
    return;
  }
  selectTemplate(copy);
  ElMessage.success("模板副本已创建，可继续修改");
}

function addCategory() {
  if (!editing.value) return;
  const sequence = editing.value.categories.length + 1;
  const code = String.fromCharCode(64 + Math.min(sequence, 26));
  const category: InspectionCategory = {
    id: `CAT-CUSTOM-${Date.now()}`,
    code,
    name: "新建一级指标",
    description: "请输入指标说明",
    color: colorPalette[(sequence - 1) % colorPalette.length],
    enabled: true,
    indicators: []
  };
  editing.value.categories.push(category);
}

function addIndicator(category: InspectionCategory) {
  const sequence = category.indicators.length + 1;
  const indicator: InspectionIndicator = {
    id: `IND-CUSTOM-${Date.now()}-${sequence}`,
    code: `${category.code}-${String(sequence).padStart(2, "0")}`,
    name: "新建二级指标",
    requirement: "请输入检查要点和材料要求",
    responsibleDepartment: "教务科",
    responsiblePerson: "待指定",
    enabled: true,
    materials: []
  };
  category.indicators.push(indicator);
}

async function removeCategory(index: number) {
  if (!editing.value) return;
  const category = editing.value.categories[index];
  await ElMessageBox.confirm(
    `确定删除一级指标“${category.name}”及其全部二级指标吗？`,
    "删除一级指标",
    {
      confirmButtonClass: "app-button-danger",
      type: "warning"
    }
  );
  editing.value.categories.splice(index, 1);
}

async function removeIndicator(category: InspectionCategory, index: number) {
  const indicator = category.indicators[index];
  await ElMessageBox.confirm(
    `确定删除二级指标“${indicator.name}”吗？`,
    "删除二级指标",
    {
      confirmButtonClass: "app-button-danger",
      type: "warning"
    }
  );
  category.indicators.splice(index, 1);
}

function moveItem<T>(list: T[], index: number, offset: number) {
  const target = index + offset;
  if (target < 0 || target >= list.length) return;
  const [item] = list.splice(index, 1);
  list.splice(target, 0, item);
}

async function save() {
  if (!editing.value) return;
  if (!editing.value.name.trim()) {
    ElMessage.warning("模板名称不能为空");
    return;
  }
  if (!editing.value.categories.length) {
    ElMessage.warning("请至少配置一个一级指标");
    return;
  }
  if (editing.value.categories.some(item => !item.indicators.length)) {
    ElMessage.warning("每个一级指标至少需要一个二级指标");
    return;
  }
  try {
    const saved = await saveTemplate(editing.value);
    selectTemplate(saved);
    ElMessage.success("指标模板已保存");
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "模板保存失败，请稍后重试"
    );
  }
}

onMounted(async () => {
  if (!inspectionMaterialState.ready) await loadInspectionData();
  if (templates.value[0]) selectTemplate(templates.value[0]);
});
</script>

<template>
  <ReListPresentation>
  <div class="template-page list-presentation-container">
    <el-alert
      v-if="inspectionMaterialState.error"
      :title="inspectionMaterialState.error"
      type="error"
      :closable="false"
      show-icon
    />
    <ReListHeading title="指标模板管理">
        <template #actions>
          <el-button data-list-action="create" @click="newTemplate">新建模板</el-button>
          <el-button data-action="neutral" :disabled="!selectedId" @click="copyTemplate"
            >复制模板</el-button
          >
          <el-button data-action="primary" type="primary" :disabled="!editing" @click="save"
            >保存模板</el-button
          >
        </template>
    </ReListHeading>


    <div class="template-layout">
      <aside class="template-list-panel">
        <div class="list-heading">
          <strong>模板列表</strong><span>{{ templates.length }}个</span>
        </div>
        <button
          v-for="template in templates"
          :key="template.id"
          class="template-item"
          :class="{ active: selectedId === template.id }"
          @click="selectTemplate(template)"
        >
          <div>
            <strong>{{ template.name }}</strong>
            <el-tag
              :type="template.enabled ? 'success' : 'info'"
              size="small"
              effect="plain"
            >
              {{ template.enabled ? "启用" : "停用" }}
            </el-tag>
          </div>
          <p>{{ template.description }}</p>
          <span>
            {{ template.categories.length }}类 ·
            {{
              template.categories.reduce(
                (sum, item) => sum + item.indicators.length,
                0
              )
            }}项 ·
            {{ template.version }}
          </span>
        </button>
        <el-button data-action="primary" class="new-template-button" plain @click="newTemplate">
          + 新建空白模板
        </el-button>
      </aside>

      <main v-if="editing" class="editor-panel">
        <section class="basic-section">
          <div class="section-title">
            <div>
              <strong>模板基本信息</strong><span>设置适用巡检类型和版本</span>
            </div>
            <el-switch
              v-model="editing.enabled"
              active-text="启用"
              inactive-text="停用"
            />
          </div>
          <el-form label-width="82px">
            <el-row :gutter="16">
              <el-col :span="12">
                <el-form-item label="模板名称">
                  <el-input v-model="editing.name" maxlength="40" />
                </el-form-item>
              </el-col>
              <el-col :span="7">
                <el-form-item label="巡检类型">
                  <el-select v-model="editing.inspectionType" class="w-full">
                    <el-option
                      v-for="item in inspectionTypeOptions"
                      :key="item.value"
                      :label="item.label"
                      :value="item.value"
                    />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="5">
                <el-form-item label="版本">
                  <el-input v-model="editing.version" />
                </el-form-item>
              </el-col>
            </el-row>
            <el-form-item label="模板说明">
              <el-input
                v-model="editing.description"
                type="textarea"
                :rows="2"
              />
            </el-form-item>
          </el-form>
        </section>

        <section class="indicator-section">
          <div class="section-title indicator-heading">
            <div>
              <strong>指标结构</strong>
              <span
                >{{ editing.categories.length }}个一级指标 ·
                {{ indicatorTotal }}个二级指标</span
              >
            </div>
            <el-button data-list-action="create" type="primary" plain @click="addCategory"
              >新增一级指标</el-button
            >
          </div>

          <div class="category-editor-list">
            <article
              v-for="(category, categoryIndex) in editing.categories"
              :key="category.id"
              class="category-editor"
            >
              <header class="category-editor-header">
                <el-color-picker v-model="category.color" size="small" />
                <el-input v-model="category.code" class="code-input" />
                <el-input v-model="category.name" class="name-input" />
                <el-input
                  v-model="category.description"
                  class="description-input"
                  placeholder="一级指标说明"
                />
                <el-switch v-model="category.enabled" size="small" />
                <el-button-group>
                  <el-button
                    data-action="neutral"
                    size="small"
                    :disabled="categoryIndex === 0"
                    @click="moveItem(editing.categories, categoryIndex, -1)"
                    >上移</el-button
                  >
                  <el-button
                    data-action="neutral"
                    size="small"
                    :disabled="categoryIndex === editing.categories.length - 1"
                    @click="moveItem(editing.categories, categoryIndex, 1)"
                    >下移</el-button
                  >
                  <el-button data-list-action="delete"
                    size="small"
                    type="danger"
                    @click="removeCategory(categoryIndex)"
                  >
                    删除
                  </el-button>
                </el-button-group>
              </header>

              <ReListTable list-key="templates-0" :list-controls="false" :data="category.indicators" size="small" row-key="id">
                <el-table-column label="排序" width="110">
                  <template #default="{ $index }">
                    <el-button-group>
                      <el-button
                        data-action="neutral"
                        size="small"
                        :disabled="$index === 0"
                        @click="moveItem(category.indicators, $index, -1)"
                        >↑</el-button
                      >
                      <el-button
                        data-action="neutral"
                        size="small"
                        :disabled="$index === category.indicators.length - 1"
                        @click="moveItem(category.indicators, $index, 1)"
                        >↓</el-button
                      >
                    </el-button-group>
                  </template>
                </el-table-column>
                <el-table-column label="编码" width="105">
                  <template #default="{ row }"
                    ><el-input v-model="row.code"
                  /></template>
                </el-table-column>
                <el-table-column label="二级指标" min-width="155">
                  <template #default="{ row }"
                    ><el-input v-model="row.name"
                  /></template>
                </el-table-column>
                <el-table-column label="检查要点/材料要求" min-width="260">
                  <template #default="{ row }">
                    <el-input
                      v-model="row.requirement"
                      type="textarea"
                      :rows="2"
                    />
                  </template>
                </el-table-column>
                <el-table-column label="责任部门" width="150">
                  <template #default="{ row }">
                    <el-select
                      v-model="row.responsibleDepartment"
                      class="w-full"
                    >
                      <el-option
                        v-for="item in departmentOptions"
                        :key="item"
                        :label="item"
                        :value="item"
                      />
                    </el-select>
                  </template>
                </el-table-column>
                <el-table-column label="负责人" width="115">
                  <template #default="{ row }">
                    <el-input v-model="row.responsiblePerson" />
                  </template>
                </el-table-column>
                <el-table-column label="启用" width="70" align="center">
                  <template #default="{ row }"
                    ><el-switch v-model="row.enabled"
                  /></template>
                </el-table-column>
                <el-table-column label="操作" width="70" align="center">
                  <template #default="{ $index }">
                    <el-button data-list-action="delete"
                      link
                      type="danger"
                      @click="removeIndicator(category, $index)"
                    >
                      删除
                    </el-button>
                  </template>
                </el-table-column>
              </ReListTable>
              <el-button
                data-action="primary"
                class="add-indicator"
                plain
                @click="addIndicator(category)"
              >
                + 新增二级指标
              </el-button>
            </article>
          </div>
        </section>
      </main>

      <main v-else class="empty-editor">
        <el-empty description="请选择或新建一个指标模板" />
      </main>
    </div>
  </div>

  </ReListPresentation>
</template>

<style scoped lang="scss">
.template-page {
  min-height: 100%;
  padding: 18px;
}

.page-header-card {
  border-radius: 8px;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;

  h1 {
    margin: 7px 0 4px;
    font-size: 20px;
    color: var(--el-text-color-primary);
  }

  p {
    margin: 0;
    font-size: 13px;
    color: var(--el-text-color-secondary);
  }
}

.back-link {
  padding: 0;
  font-size: 13px;
  color: var(--el-color-primary);
  cursor: pointer;
  background: none;
  border: 0;
}

.header-actions {
  display: flex;
  gap: 8px;
}

.demo-alert {
  margin: 14px 0;
}

.template-layout {
  display: grid;
  grid-template-columns: 285px minmax(700px, 1fr);
  gap: 12px;
  align-items: start;
}

.template-list-panel,
.editor-panel,
.empty-editor {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
}

.template-list-panel {
  position: sticky;
  top: 10px;
  padding: 10px;
}

.list-heading {
  display: flex;
  justify-content: space-between;
  padding: 8px 6px 12px;
  color: var(--el-text-color-primary);

  span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}

.template-item {
  width: 100%;
  padding: 13px;
  margin-bottom: 9px;
  text-align: left;
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;

  &:hover,
  &.active {
    background: var(--el-color-primary-light-9);
    border-color: var(--el-color-primary-light-5);
  }

  > div {
    display: flex;
    gap: 8px;
    align-items: flex-start;
    justify-content: space-between;
  }

  strong {
    color: var(--el-text-color-primary);
  }

  p {
    display: -webkit-box;
    margin: 7px 0;
    overflow: hidden;
    -webkit-line-clamp: 2;
    font-size: 12px;
    line-height: 1.55;
    color: var(--el-text-color-secondary);
    -webkit-box-orient: vertical;
  }

  > span {
    font-size: 11px;
    color: var(--el-text-color-placeholder);
  }
}

.new-template-button {
  width: 100%;
  border-style: dashed;
}

.editor-panel {
  overflow: hidden;
}

.basic-section,
.indicator-section {
  padding: 20px;
}

.indicator-section {
  border-top: 1px solid var(--el-border-color-lighter);
}

.section-title {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 18px;

  strong,
  span {
    display: block;
  }

  strong {
    font-size: 17px;
    color: var(--el-text-color-primary);
  }

  span {
    margin-top: 4px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}

.category-editor {
  margin-bottom: 15px;
  overflow: hidden;
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
}

.category-editor-header {
  display: grid;
  grid-template-columns: auto 75px 190px minmax(190px, 1fr) auto auto;
  gap: 9px;
  align-items: center;
  padding: 12px;
  background: var(--el-fill-color-lighter);
  border-bottom: 1px solid var(--el-border-color-light);
}

.add-indicator {
  width: calc(100% - 24px);
  margin: 10px 12px 12px;
  border-style: dashed;
}

.empty-editor {
  display: grid;
  place-items: center;
  min-height: 480px;
}

@media (width <= 1100px) {
  .template-layout {
    grid-template-columns: 1fr;
  }

  .template-list-panel {
    position: static;
  }
}
</style>
