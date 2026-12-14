<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox, type UploadFile } from "element-plus";
import MaterialPreviewDrawer from "@plugins/edu/web/src/views/education/inspection-materials/components/MaterialPreviewDrawer.vue";
import ExportDialog from "@plugins/edu/web/src/views/education/inspection-materials/components/ExportDialog.vue";
import { inspectionTypeOptions } from "@plugins/edu/web/src/views/education/inspection-materials/mock";
import {
  addUploadedMaterial,
  archiveTask,
  confirmMaterial,
  getTask,
  inspectionMaterialState,
  loadInspectionData,
  setTaskStatus,
  taskIndicatorCount,
  taskMaterialStats
} from "@plugins/edu/web/src/views/education/inspection-materials/store";
import type {
  InspectionCategory,
  InspectionIndicator,
  InspectionMaterial,
  InspectionTaskStatus
} from "@plugins/edu/web/src/views/education/inspection-materials/types";

defineOptions({ name: "EduInspectionMaterialsWorkspace" });

const route = useRoute();
const router = useRouter();
const taskId = computed(() => String(route.params.id || ""));
const task = computed(() => getTask(taskId.value));
const activeCategoryId = ref("");
const activeIndicatorId = ref("");
const activeMaterialId = ref("");
const previewVisible = ref(false);
const exportVisible = ref(false);

onMounted(async () => {
  if (!inspectionMaterialState.ready) await loadInspectionData();
});

const stats = computed(() =>
  task.value ? taskMaterialStats(task.value) : null
);
const activeCategory = computed(() =>
  task.value?.categories.find(item => item.id === activeCategoryId.value)
);
const activeIndicator = computed(() =>
  activeCategory.value?.indicators.find(
    item => item.id === activeIndicatorId.value
  )
);

watch(
  task,
  value => {
    if (!value?.categories.length) return;
    const currentCategory = value.categories.find(
      item => item.id === activeCategoryId.value
    );
    const category = currentCategory || value.categories[0];
    activeCategoryId.value = category.id;
    if (
      !category.indicators.some(item => item.id === activeIndicatorId.value)
    ) {
      activeIndicatorId.value = category.indicators[0]?.id || "";
    }
  },
  { immediate: true }
);

function typeLabel(value?: string) {
  return inspectionTypeOptions.find(item => item.value === value)?.label || "-";
}

function statusLabel(status?: InspectionTaskStatus) {
  return {
    pending_generate: "待生成",
    generating: "生成中",
    pending_confirm: "待确认",
    confirmed: "已确认",
    archived: "已归档"
  }[status || ""];
}

function statusType(status?: InspectionTaskStatus) {
  return {
    pending_generate: "info",
    generating: "warning",
    pending_confirm: "warning",
    confirmed: "success",
    archived: "success"
  }[status || ""] as "info" | "warning" | "success";
}

function materialStatusLabel(status: InspectionMaterial["status"]) {
  return {
    existing: "现有材料",
    generated: "AI已生成",
    missing: "缺失",
    confirmed: "已确认"
  }[status];
}

function materialStatusType(status: InspectionMaterial["status"]) {
  return {
    existing: "primary",
    generated: "warning",
    missing: "danger",
    confirmed: "success"
  }[status] as "primary" | "warning" | "danger" | "success";
}

function categoryStats(category: InspectionCategory) {
  const materials = category.indicators.flatMap(item => item.materials);
  return {
    total: materials.length,
    confirmed: materials.filter(item => item.status === "confirmed").length,
    missing: materials.filter(item => item.status === "missing").length
  };
}

function indicatorStats(indicator: InspectionIndicator) {
  return {
    total: indicator.materials.length,
    confirmed: indicator.materials.filter(item => item.status === "confirmed")
      .length,
    missing: indicator.materials.filter(item => item.status === "missing")
      .length
  };
}

function selectCategory(category: InspectionCategory) {
  activeCategoryId.value = category.id;
  activeIndicatorId.value = category.indicators[0]?.id || "";
}

function openPreview(material: InspectionMaterial) {
  activeMaterialId.value = material.id;
  previewVisible.value = true;
}

/** AI 生成本期不实现（校方确认 #6），仅提示人工上传。 */
function openAiNotice() {
  ElMessage.info("AI 生成材料本期未开放，请使用「上传现有材料」人工上传佐证。");
}

async function uploadChanged(file: UploadFile) {
  if (!task.value || !activeIndicator.value) return;
  if (task.value.status === "archived") {
    ElMessage.warning("已归档任务不可上传材料");
    return;
  }
  const raw = file.raw;
  if (!raw) return;
  const material = await addUploadedMaterial(
    task.value.id,
    activeIndicator.value.id,
    raw
  );
  if (material) ElMessage.success("文件已上传并归入当前二级指标");
  else ElMessage.error("材料上传失败，请稍后重试");
}

async function confirmOne(material: InspectionMaterial) {
  if (!task.value) return;
  if (material.status === "missing") {
    ElMessage.warning("缺失材料需先上传");
    return;
  }
  const ok = await confirmMaterial(task.value.id, material.id);
  if (!ok) {
    ElMessage.warning("材料确认失败，请稍后重试");
    return;
  }
  ElMessage.success("材料已人工确认");
}

async function confirmCurrentIndicator() {
  if (!task.value || !activeIndicator.value) return;
  const targets = activeIndicator.value.materials.filter(
    material => material.status !== "missing" && material.status !== "confirmed"
  );
  let count = 0;
  for (const material of targets) {
    if (await confirmMaterial(task.value.id, material.id)) count += 1;
  }
  ElMessage.success(count ? `已确认 ${count} 份材料` : "当前没有待确认材料");
}

async function archive() {
  if (!task.value) return;
  if (stats.value?.missing) {
    ElMessage.warning(`仍有 ${stats.value.missing} 份缺失材料，不能归档`);
    return;
  }
  if ((stats.value?.confirmed || 0) < (stats.value?.total || 0)) {
    ElMessage.warning("请先完成人工确认，再归档任务");
    return;
  }
  await ElMessageBox.confirm(
    "归档后任务将只读，仍可查看和导出装订包。是否继续？",
    "归档巡检任务",
    {
      confirmButtonClass: "app-button-success",
      type: "warning"
    }
  );
  if (task.value.status !== "confirmed") {
    const confirmed = await setTaskStatus(task.value.id, "confirmed");
    if (!confirmed) {
      ElMessage.error("任务确认失败，无法归档");
      return;
    }
  }
  const ok = await archiveTask(task.value.id);
  if (!ok) {
    ElMessage.error("任务归档失败，请稍后重试");
    return;
  }
  ElMessage.success("巡检任务已归档");
}
</script>

<template>
  <div v-if="task" class="workspace-page">
    <el-alert
      v-if="inspectionMaterialState.error"
      :title="inspectionMaterialState.error"
      type="error"
      :closable="false"
      show-icon
    />
    <el-card shadow="never" class="workspace-header-card">
      <header class="workspace-header">
        <div>
          <button
            class="back-link"
            @click="router.push('/education/inspection-materials/tasks')"
          >
            ← 返回巡检任务
          </button>
          <div class="title-line">
            <h1>{{ task.name }}</h1>
            <el-tag :type="statusType(task.status)">{{
              statusLabel(task.status)
            }}</el-tag>
          </div>
          <p>
            {{ task.taskNo }} · {{ typeLabel(task.inspectionType) }} ·
            {{ task.academicTerm }} ·
            {{ task.issuer }}
          </p>
        </div>
        <div class="header-actions">
          <el-button
            data-action="neutral"
            @click="router.push('/education/inspection-materials/templates')"
          >
            指标模板
          </el-button>
          <el-button data-list-action="export" type="primary" plain @click="exportVisible = true">
            导出装订包
          </el-button>
          <el-button
            data-action="success"
            type="success"
            :disabled="task.status === 'archived'"
            @click="archive"
          >
            归档任务
          </el-button>
        </div>
      </header>
    </el-card>

    <section class="overview-strip">
      <div class="overview-main">
        <div class="progress-head">
          <div>
            <span>资料准备进度</span>
            <b>{{ task.progress }}%</b>
          </div>
          <span>检查日期 {{ task.inspectionDate }}</span>
        </div>
        <el-progress
          :percentage="task.progress"
          :stroke-width="12"
          :show-text="false"
          :status="task.progress === 100 ? 'success' : undefined"
        />
        <p>{{ task.remark }}</p>
      </div>
      <div class="overview-metric">
        <span>一级指标</span><b>{{ task.categories.length }}</b>
      </div>
      <div class="overview-metric">
        <span>二级指标</span><b>{{ taskIndicatorCount(task) }}</b>
      </div>
      <div class="overview-metric">
        <span>已确认</span><b class="success">{{ stats?.confirmed }}</b>
      </div>
      <div class="overview-metric">
        <span>缺失材料</span><b class="danger">{{ stats?.missing }}</b>
      </div>
    </section>

    <div class="workspace-grid">
      <aside class="category-panel">
        <div class="panel-heading">
          <div><strong>指标目录</strong><span>9类指标可灵活配置</span></div>
          <el-button
            data-action="primary"
            size="small"
            :disabled="task.status === 'archived'"
            @click="openAiNotice"
          >
            AI 整包生成
          </el-button>
        </div>
        <el-scrollbar height="calc(100vh - 355px)">
          <button
            v-for="category in task.categories"
            :key="category.id"
            class="category-item"
            :class="{ active: activeCategoryId === category.id }"
            @click="selectCategory(category)"
          >
            <span
              class="category-code"
              :style="{ backgroundColor: category.color }"
              >{{ category.code }}</span
            >
            <span class="category-copy">
              <strong>{{ category.name }}</strong>
              <small>
                {{ category.indicators.length }}项 · 已确认
                {{ categoryStats(category).confirmed }}/{{
                  categoryStats(category).total
                }}
              </small>
            </span>
            <el-badge
              v-if="categoryStats(category).missing"
              :value="categoryStats(category).missing"
              type="danger"
            />
          </button>
        </el-scrollbar>
      </aside>

      <aside class="indicator-panel">
        <div class="panel-heading">
          <div>
            <strong>{{ activeCategory?.name }}</strong>
            <span>{{ activeCategory?.description }}</span>
          </div>
        </div>
        <div class="indicator-list">
          <button
            v-for="indicator in activeCategory?.indicators"
            :key="indicator.id"
            class="indicator-item"
            :class="{ active: activeIndicatorId === indicator.id }"
            @click="activeIndicatorId = indicator.id"
          >
            <div class="indicator-title">
              <span>{{ indicator.code }}</span
              ><strong>{{ indicator.name }}</strong>
            </div>
            <p>{{ indicator.requirement }}</p>
            <div class="indicator-meta">
              <span>{{ indicator.responsibleDepartment }}</span>
              <span
                v-if="indicatorStats(indicator).missing"
                class="missing-copy"
              >
                缺{{ indicatorStats(indicator).missing }}份
              </span>
              <span v-else>
                已确认{{ indicatorStats(indicator).confirmed }}/{{
                  indicatorStats(indicator).total
                }}
              </span>
            </div>
          </button>
        </div>
      </aside>

      <main class="materials-panel">
        <div class="materials-header">
          <div>
            <div class="indicator-kicker">
              {{ activeIndicator?.code }} ·
              {{ activeIndicator?.responsibleDepartment }} ·
              {{ activeIndicator?.responsiblePerson }}
            </div>
            <h2>{{ activeIndicator?.name }}</h2>
            <p>{{ activeIndicator?.requirement }}</p>
          </div>
          <div class="material-actions">
            <el-upload
              action="#"
              :auto-upload="false"
              :show-file-list="false"
              accept=".doc,.docx,.pdf,.xls,.xlsx,.png,.jpg,.jpeg"
              :on-change="uploadChanged"
            >
              <el-button data-action="import" :disabled="task.status === 'archived'"
                >上传现有材料</el-button
              >
            </el-upload>
            <el-button
              data-action="primary"
              plain
              :disabled="task.status === 'archived'"
              @click="openAiNotice"
            >
              AI 生成本项
            </el-button>
            <el-button
              data-action="success"
              type="success"
              plain
              :disabled="task.status === 'archived'"
              @click="confirmCurrentIndicator"
            >
              批量确认
            </el-button>
          </div>
        </div>

        <el-alert
          v-if="
            activeIndicator?.materials.some(item => item.status === 'missing')
          "
          title="本指标仍有缺失材料。请使用「上传现有材料」人工上传佐证文件（AI 生成本期未开放）。"
          type="warning"
          :closable="false"
          show-icon
          class="missing-alert"
        />

        <div class="materials-list">
          <article
            v-for="material in activeIndicator?.materials"
            :key="material.id"
            class="material-card"
            :class="{ missing: material.status === 'missing' }"
          >
            <div class="file-badge" :class="material.fileType.toLowerCase()">
              {{ material.fileType }}
            </div>
            <div class="material-copy">
              <div class="material-title-line">
                <button @click="openPreview(material)">
                  {{ material.title }}
                </button>
                <el-tag
                  :type="materialStatusType(material.status)"
                  size="small"
                  effect="light"
                >
                  {{ materialStatusLabel(material.status) }}
                </el-tag>
                <el-tag
                  v-if="material.required"
                  size="small"
                  type="info"
                  effect="plain"
                >
                  必备
                </el-tag>
              </div>
              <p>{{ material.summary }}</p>
              <div class="material-meta">
                <span>{{
                  material.source === "ai"
                    ? "AI生成"
                    : material.source === "uploaded"
                      ? "现有材料"
                      : "系统占位"
                }}</span>
                <span>{{ material.size }}</span>
                <span>{{ material.updatedAt }}</span>
              </div>
            </div>
            <div class="material-operations">
              <el-button data-action="view" link type="primary" @click="openPreview(material)">
                预览编辑
              </el-button>
              <el-button
                data-action="success"
                v-if="
                  material.status !== 'missing' &&
                  material.status !== 'confirmed'
                "
                link
                type="success"
                :disabled="task.status === 'archived'"
                @click="confirmOne(material)"
              >
                确认
              </el-button>
            </div>
          </article>
        </div>
      </main>
    </div>

    <MaterialPreviewDrawer
      v-model="previewVisible"
      :task-id="task.id"
      :material-id="activeMaterialId"
    />
    <ExportDialog v-model="exportVisible" :task-id="task.id" />
  </div>

  <div v-else class="not-found">
    <el-empty description="未找到巡检任务">
      <el-button
        data-action="neutral"
        type="primary"
        @click="router.push('/education/inspection-materials/tasks')"
      >
        返回任务列表
      </el-button>
    </el-empty>
  </div>
</template>

<style scoped lang="scss">
.workspace-page {
  min-height: 100%;
  padding: 18px;
}

.workspace-header-card {
  margin-bottom: 14px;
  border-radius: 8px;
}

.workspace-header {
  display: flex;
  align-items: center;
  justify-content: space-between;

  h1 {
    margin: 7px 0 5px;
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

.title-line {
  display: flex;
  gap: 10px;
  align-items: center;
}

.header-actions {
  display: flex;
  gap: 8px;
}

.overview-strip {
  display: grid;
  grid-template-columns: minmax(360px, 2.5fr) repeat(4, minmax(100px, 0.65fr));
  gap: 1px;
  overflow: hidden;
  background: var(--el-border-color-lighter);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
}

.overview-main,
.overview-metric {
  padding: 18px 20px;
  background: var(--el-bg-color);
}

.progress-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  margin-bottom: 10px;

  span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  b {
    margin-left: 8px;
    font-size: 22px;
    color: var(--el-color-primary);
  }
}

.overview-main p {
  margin: 10px 0 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.overview-metric {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;

  span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  b {
    margin-top: 7px;
    font-size: 24px;
    color: var(--el-text-color-primary);
  }

  .success {
    color: var(--el-color-success);
  }

  .danger {
    color: var(--el-color-danger);
  }
}

.generation-panel {
  margin-top: 12px;
  border-color: var(--el-color-primary-light-7);
  border-radius: 8px;
}

.generation-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 9px;

  strong,
  span {
    display: block;
  }

  span {
    margin-top: 3px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  b {
    color: var(--el-color-primary);
  }
}

.workspace-grid {
  display: grid;
  grid-template-columns: 250px 320px minmax(460px, 1fr);
  gap: 12px;
  margin-top: 12px;
}

.category-panel,
.indicator-panel,
.materials-panel {
  min-width: 0;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
}

.panel-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  min-height: 68px;
  padding: 15px;
  border-bottom: 1px solid var(--el-border-color-lighter);

  strong,
  span {
    display: block;
  }

  strong {
    color: var(--el-text-color-primary);
  }

  span {
    margin-top: 4px;
    font-size: 12px;
    line-height: 1.5;
    color: var(--el-text-color-secondary);
  }
}

.category-item {
  display: grid;
  grid-template-columns: 34px 1fr auto;
  gap: 10px;
  align-items: center;
  width: calc(100% - 16px);
  padding: 11px 10px;
  margin: 8px;
  text-align: left;
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid transparent;
  border-radius: 6px;

  &:hover,
  &.active {
    background: var(--el-color-primary-light-9);
    border-color: var(--el-color-primary-light-7);
  }
}

.category-code {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  font-weight: 700;
  color: #fff;
  border-radius: 8px;
}

.category-copy {
  min-width: 0;

  strong,
  small {
    display: block;
  }

  strong {
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--el-text-color-primary);
    white-space: nowrap;
  }

  small {
    margin-top: 4px;
    color: var(--el-text-color-secondary);
  }
}

.indicator-list {
  padding: 8px;
}

.indicator-item {
  width: 100%;
  padding: 13px;
  margin-bottom: 8px;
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
}

.indicator-title {
  display: flex;
  gap: 8px;
  align-items: center;

  span {
    font-size: 11px;
    color: var(--el-color-primary);
  }

  strong {
    color: var(--el-text-color-primary);
  }
}

.indicator-meta {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--el-text-color-secondary);
}

.missing-copy {
  color: var(--el-color-danger);
}

.materials-panel {
  padding: 20px;
}

.materials-header {
  display: flex;
  gap: 20px;
  align-items: flex-start;
  justify-content: space-between;

  h2 {
    margin: 5px 0 6px;
    font-size: 21px;
    color: var(--el-text-color-primary);
  }

  p {
    max-width: 700px;
    margin: 0;
    font-size: 13px;
    line-height: 1.6;
    color: var(--el-text-color-secondary);
  }
}

.indicator-kicker {
  font-size: 12px;
  color: var(--el-color-primary);
}

.material-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

.missing-alert {
  margin: 17px 0;
}

.materials-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 18px;
}

.material-card {
  display: grid;
  grid-template-columns: 58px 1fr auto;
  gap: 14px;
  align-items: center;
  padding: 15px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;

  &:hover {
    border-color: var(--el-color-primary-light-5);
  }

  &.missing {
    background: #fffaf8;
    border-color: #fed7aa;
  }
}

.file-badge {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 54px;
  height: 54px;
  font-size: 11px;
  font-weight: 800;
  color: #2563eb;
  background: #dbeafe;
  border-radius: 10px;

  &.pdf {
    color: #dc2626;
    background: #fee2e2;
  }

  &.xlsx {
    color: #047857;
    background: #d1fae5;
  }

  &.img {
    color: #7c3aed;
    background: #ede9fe;
  }
}

.material-title-line {
  display: flex;
  gap: 8px;
  align-items: center;

  button {
    padding: 0;
    font-weight: 700;
    color: var(--el-text-color-primary);
    cursor: pointer;
    background: none;
    border: 0;
  }
}

.material-copy {
  min-width: 0;

  p {
    margin: 6px 0;
    overflow: hidden;
    text-overflow: ellipsis;
    font-size: 12px;
    color: var(--el-text-color-secondary);
    white-space: nowrap;
  }
}

.material-meta {
  display: flex;
  gap: 14px;
  font-size: 11px;
  color: var(--el-text-color-placeholder);
}

.material-operations {
  display: flex;
  white-space: nowrap;
}

.not-found {
  display: grid;
  place-items: center;
  min-height: 70vh;
}

@media (width <= 1450px) {
  .workspace-grid {
    grid-template-columns: 220px 280px minmax(430px, 1fr);
  }

  .material-actions {
    flex-wrap: wrap;
    justify-content: flex-end;
  }
}

@media (width <= 1100px) {
  .workspace-grid {
    grid-template-columns: 230px 1fr;
  }

  .materials-panel {
    grid-column: 1 / -1;
  }
}
</style>
