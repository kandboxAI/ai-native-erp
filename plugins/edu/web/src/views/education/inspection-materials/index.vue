<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import TaskFormDialog from "@plugins/edu/web/src/views/education/inspection-materials/components/TaskFormDialog.vue";
import ExportDialog from "@plugins/edu/web/src/views/education/inspection-materials/components/ExportDialog.vue";
import { inspectionTypeOptions } from "@plugins/edu/web/src/views/education/inspection-materials/mock";
import {
  inspectionMaterialState,
  loadInspectionData,
  taskIndicatorCount,
  taskMaterialStats,
  taskSummary
} from "@plugins/edu/web/src/views/education/inspection-materials/store";
import type {
  InspectionTask,
  InspectionTaskStatus
} from "@plugins/edu/web/src/views/education/inspection-materials/types";

defineOptions({ name: "EduInspectionMaterials" });

const router = useRouter();
const createVisible = ref(false);
const exportVisible = ref(false);
const exportTaskId = ref("");
const query = reactive({ keyword: "", type: "", status: "" });

onMounted(loadInspectionData);

const summary = computed(() => taskSummary());
const rows = computed(() => {
  const keyword = query.keyword.trim().toLowerCase();
  return inspectionMaterialState.tasks.filter(task => {
    const matchesKeyword =
      !keyword ||
      [task.name, task.taskNo, task.issuer, task.owner]
        .join(" ")
        .toLowerCase()
        .includes(keyword);
    return (
      matchesKeyword &&
      (!query.type || task.inspectionType === query.type) &&
      (!query.status || task.status === query.status)
    );
  });
});

const statusOptions: Array<{
  label: string;
  value: InspectionTaskStatus;
}> = [
  { label: "待生成", value: "pending_generate" },
  { label: "生成中", value: "generating" },
  { label: "待确认", value: "pending_confirm" },
  { label: "已确认", value: "confirmed" },
  { label: "已归档", value: "archived" }
];

function statusLabel(status: InspectionTaskStatus) {
  return statusOptions.find(item => item.value === status)?.label || status;
}

function statusType(status: InspectionTaskStatus) {
  return {
    pending_generate: "info",
    generating: "warning",
    pending_confirm: "warning",
    confirmed: "success",
    archived: "success"
  }[status] as "info" | "warning" | "success";
}

function typeLabel(value: string) {
  return (
    inspectionTypeOptions.find(item => item.value === value)?.label || value
  );
}

function resetQuery() {
  Object.assign(query, { keyword: "", type: "", status: "" });
}

function asTask(row: unknown) {
  return row as InspectionTask;
}

function rowIndicatorCount(row: unknown) {
  return taskIndicatorCount(asTask(row));
}

function rowMaterialStats(row: unknown) {
  return taskMaterialStats(asTask(row));
}

function openWorkspace(row: unknown) {
  const task = asTask(row);
  router.push(`/education/inspection-materials/workspace/${task.id}`);
}

function openExport(row: unknown) {
  const task = asTask(row);
  exportTaskId.value = task.id;
  exportVisible.value = true;
}

function onCreated(task: InspectionTask) {
  openWorkspace(task);
}
function searchList() {
  return loadInspectionData();
}

function resetList() {
  resetQuery();
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <div class="inspection-page list-page list-presentation-container">
    <el-alert
      v-if="inspectionMaterialState.error"
      :title="inspectionMaterialState.error"
      type="error"
      :closable="false"
      show-icon
    />

    <ReListHeading data-list-key="index-0">
      <template #title>巡检任务</template>
    </ReListHeading>
<section class="summary-grid list-page-summary">
      <div class="summary-card">
        <span>巡检任务</span><strong>{{ summary.total }}</strong>
        <small>覆盖开学检查、年度考核与专项督导</small>
      </div>
      <div class="summary-card">
        <span>进行中</span><strong>{{ summary.active }}</strong>
        <small>正在生成或等待材料确认</small>
      </div>
      <div class="summary-card">
        <span>待确认</span><strong>{{ summary.pendingConfirm }}</strong>
        <small>AI初稿需要人工复核</small>
      </div>
      <div class="summary-card">
        <span>缺失材料</span><strong>{{ summary.missingMaterials }}</strong>
        <small>可上传现有资料或AI生成</small>
      </div>
      <div class="summary-card">
        <span>已归档</span><strong>{{ summary.archived }}</strong>
        <small>已形成完整装订材料包</small>
      </div>
    </section>

    <section class="list-section">

      <section class="list-query-panel">
        <el-form :inline="true" class="filter-form list-filters" @submit.prevent>
          <el-form-item label="任务">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入名称、编号或负责人"
              class="keyword-input"
            />
          </el-form-item>
          <el-form-item label="巡检类型">
            <el-select v-model="query.type" clearable placeholder="请选择类型">
              <el-option
                v-for="item in inspectionTypeOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="任务状态">
            <el-select v-model="query.status" clearable placeholder="请选择状态">
              <el-option
                v-for="item in statusOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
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
          list-key="index-0"
          list-local
          :list-refresh="loadInspectionData"
          :data="rows"
          row-key="id"
          class="task-table"
        >
          <el-table-column prop="name" label="任务信息" min-width="285">
            <template #default="{ row }">
              <button class="task-link" @click="openWorkspace(row)">
                {{ row.name }}
              </button>
              <div class="task-meta">
                {{ row.taskNo }} · {{ typeLabel(row.inspectionType) }} ·
                {{ row.academicTerm }}
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="categories" label="指标范围" min-width="155">
            <template #default="{ row }">
              <strong>{{ row.categories.length }}</strong> 个一级指标
              <div class="task-meta">{{ rowIndicatorCount(row) }} 个二级指标</div>
            </template>
          </el-table-column>
          <el-table-column prop="progress" label="资料进度" min-width="205">
            <template #default="{ row }">
              <div class="progress-line">
                <el-progress
                  :percentage="row.progress"
                  :stroke-width="8"
                  :show-text="false"
                />
                <b>{{ row.progress }}%</b>
              </div>
              <div class="task-meta">
                已确认 {{ rowMaterialStats(row).confirmed }} · 缺失
                {{ rowMaterialStats(row).missing }}
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="owner" label="负责人" width="100" />
          <el-table-column prop="inspectionDate" label="检查日期" width="120">
            <template #default="{ row }">{{ row.inspectionDate }}</template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="statusType(row.status)" effect="light">
                {{ statusLabel(row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button data-action="view" link type="primary" @click="openWorkspace(row)">
                进入工作台
              </el-button>
              <el-button
                data-list-action="export"
                link
                type="primary"
                @click="openExport(row)"
              >
                导出装订包
              </el-button>
            </template>
          </el-table-column>
          <template #empty>
            <el-empty description="没有符合条件的巡检任务" />
          </template>

          <template #list-actions
            ><el-button
              data-list-action="create"
              type="primary"
              @click="createVisible = true"
              >新建任务</el-button
            ><el-button
              data-action="neutral"
              @click="router.push('/education/inspection-materials/templates')"
            >
              指标模板管理
            </el-button></template
          >
        </ReListTable>
      </section>
    </section>

    <TaskFormDialog v-model="createVisible" @created="onCreated" />
    <ExportDialog v-model="exportVisible" :task-id="exportTaskId" />
  </div>

  </ReListPresentation>
</template>

<style scoped lang="scss">
.inspection-page {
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
}

.title {
  font-size: 18px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.hint {
  margin-top: 6px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.header-actions {
  display: flex;
  gap: 8px;
}

.mock-alert {
  margin-top: 14px;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 14px;
  margin: 14px 0;
}

.summary-card {
  padding: 18px 20px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;

  span,
  small {
    display: block;
    color: var(--el-text-color-secondary);
  }

  strong {
    display: block;
    margin: 7px 0 4px;
    font-size: 26px;
    color: var(--el-text-color-primary);
  }

  small {
    font-size: 12px;
    line-height: 1.5;
  }
}

.task-card {
  border-radius: 8px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;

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
    font-size: 13px;
    color: var(--el-text-color-secondary);
  }
}

.filter-form {
  margin-bottom: 2px;

  .keyword-input {
    width: 260px;
  }

  :deep(.el-select) {
    width: 160px;
  }
}

.task-link {
  padding: 0;
  font-weight: 700;
  color: var(--el-color-primary);
  text-align: left;
  cursor: pointer;
  background: none;
  border: 0;
}

.task-meta {
  margin-top: 5px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.progress-line {
  display: grid;
  grid-template-columns: 1fr 40px;
  gap: 8px;
  align-items: center;

  b {
    font-size: 12px;
    color: var(--el-text-color-regular);
  }
}

@media (width <= 1200px) {
  .summary-grid {
    grid-template-columns: repeat(3, 1fr);
  }
}

@media (width <= 800px) {
  .inspection-page {
    padding: 10px;
  }

  .summary-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .page-header {
    flex-direction: column;
    gap: 14px;
    align-items: flex-start;
  }
}
</style>
