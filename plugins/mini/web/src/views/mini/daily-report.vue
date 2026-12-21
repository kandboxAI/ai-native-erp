<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import BusinessTable from "./components/BusinessTable.vue";
import DailyReportForm from "./daily-report-form.vue";
import { reportHtml, reportText } from "./components/dailyReportContent";
import {
  dailyReportApi,
  type DailyReportOptions,
  type DailyReportRow,
  type DailyReportTaskLink,
} from "@plugins/mini/web/src/api/miniDailyReport";

const route = useRoute();
const router = useRouter();
const isEditor = computed(() =>
  ["create", "edit"].includes(String(route.query.mode)),
);
const options = ref<DailyReportOptions>();
const rows = ref<DailyReportRow[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = ref(20);
const loading = ref(false);
const failed = ref(false);
const ready = ref(false);
const mine = ref(false);
const keyword = ref("");
const dates = ref<[string, string] | null>(null);
const projectFilter = ref("");
const visible = ref(false);
const selectedRow = ref<DailyReportRow>();
const sections = [
  { key: "work_content", label: "今日工作" },
  { key: "next_plan", label: "明日计划" },
  { key: "blockers", label: "问题阻碍" },
] as const;
function taskSections(task: DailyReportTaskLink) {
  return sections.filter(s => task.sections?.includes(s.key)).map(s => s.label).join("、") || "未分类";
}
function linkNames(row: DailyReportRow, field: "project_name" | "task_name") {
  const values = (row.linked_tasks || [])
    .map((item) => item[field])
    .filter(Boolean);
  const unique = field === "project_name" ? [...new Set(values)] : values;
  if (unique.length) return unique.join("、");
  return row[field] || "—";
}
function open(row?: DailyReportRow, view = false) {
  if (view) {
    selectedRow.value = row;
    visible.value = true;
    return;
  }
  void router.push({
    path: route.path,
    query: { ...route.query, mode: row ? "edit" : "create", id: row?.id },
  });
}
const columns: TableColumnList = [
  { prop: "report_date", label: "日期", width: 120 },
  { prop: "employee_name", label: "员工", width: 110 },
  { prop: "org_name", label: "所属组织", minWidth: 130 },
  {
    prop: "project_name",
    label: "项目",
    minWidth: 140,
    formatter: (row: DailyReportRow) => linkNames(row, "project_name"),
  },
  {
    prop: "task_name",
    label: "任务",
    minWidth: 180,
    formatter: (row: DailyReportRow) => linkNames(row, "task_name"),
  },
  {
    prop: "status_code",
    label: "状态",
    width: 90,
    formatter: (row: DailyReportRow) =>
      row.status_code === "submitted" ? "已提交" : "草稿",
  },
  {
    prop: "work_content",
    label: "今日工作",
    minWidth: 260,
    slot: "work_content",
  },
  { label: "操作", width: 130, slot: "actions", fixed: "right" },
];
let generation = 0;
let active = true;
onBeforeUnmount(() => {
  active = false;
  generation++;
});
async function load() {
  if (!options.value?.can_view_all && !options.value?.can_write) return;
  const current = ++generation;
  loading.value = true;
  failed.value = false;
  try {
    const response = await dailyReportApi.list({
      page: page.value,
      page_size: pageSize.value,
      mine: mine.value,
      keyword: keyword.value || undefined,
      project_id: projectFilter.value || undefined,
      start_date: dates.value?.[0],
      end_date: dates.value?.[1],
    });
    if (!active || generation !== current) return;
    if (response.code !== 0) throw new Error(response.message);
    rows.value = response.data.items;
    total.value = response.data.total;
  } catch (error) {
    if (!active || generation !== current) return;
    rows.value = [];
    total.value = 0;
    failed.value = true;
    ElMessage.error(error instanceof Error ? error.message : "日报加载失败");
  } finally {
    if (active && generation === current) loading.value = false;
  }
}
function search(value: string) {
  keyword.value = value;
  page.value = 1;
  void load();
}
function reset() {
  dates.value = null;
  projectFilter.value = "";
  keyword.value = "";
  page.value = 1;
}
watch(
  () => route.query.project_id,
  (value) => {
    projectFilter.value = typeof value === "string" ? value : "";
    if (ready.value) {
      page.value = 1;
      void load();
    }
  },
  { immediate: true },
);
watch([page, pageSize], () => {
  if (ready.value) void load();
});
onMounted(async () => {
  if (isEditor.value) return;
  try {
    const response = await dailyReportApi.options();
    if (response.code !== 0) throw new Error(response.message);
    if (!active) return;
    options.value = response.data;
    mine.value = !response.data.can_view_all;
    ready.value = true;
    await load();
  } catch (error) {
    failed.value = true;
    ElMessage.error(
      error instanceof Error ? error.message : "日报身份加载失败，请刷新重试",
    );
  }
});
</script>

<template>
  <DailyReportForm v-if="isEditor" :key="route.fullPath" />
  <section
    v-else
    class="daily-report-page list-page list-presentation-container"
  >
    <el-alert
      v-if="failed"
      title="日报加载失败，请刷新重试"
      type="error"
      :closable="false"
      show-icon
    />
    <template v-if="ready">
      <el-alert
        v-if="!options?.can_write"
        :title="
          options?.write_unavailable_reason ||
          '本人汇报需开通日报权限并在内部员工页绑定在职员工。'
        "
        type="info"
        :closable="false"
        show-icon
      />
      <BusinessTable
        :data="rows"
        :columns="columns"
        :loading="loading"
        :organization-filter-visible="false"
        title="员工日报"
        pagination-mode="server"
        :pagination-visible="false"
        :total="total"
        v-model:page="page"
        v-model:page-size="pageSize"
        @refresh="load"
        @search="search"
        @reset="reset"
      >
        <template #buttons>
          <el-tooltip
            :disabled="options?.can_write"
            :content="
              options?.write_unavailable_reason ||
              '本人汇报需开通日报权限并绑定在职员工'
            "
          >
            <span>
              <ActionButton
                intent="create"
                :disabled="!options?.can_write"
                @click="open()"
                >新建日报</ActionButton
              >
            </span>
          </el-tooltip>
        </template>
        <template #filters>
          <el-form-item
            v-if="options?.can_view_all && options.can_write"
            label="查看范围："
          >
            <el-select
              v-model="mine"
              style="width: 140px"
              @change="search(keyword)"
              ><el-option label="授权范围" :value="false" /><el-option
                label="仅本人"
                :value="true"
            /></el-select>
          </el-form-item>
          <el-form-item label="日期："
            ><el-date-picker
              v-model="dates"
              type="daterange"
              value-format="YYYY-MM-DD"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
          /></el-form-item>
          <el-form-item label="项目："
            ><el-select
              v-model="projectFilter"
              clearable
              filterable
              placeholder="全部项目"
              style="width: 180px"
            >
              <el-option
                v-for="item in options?.filter_projects"
                :key="item.id"
                :label="item.project_name"
                :value="item.id"
              /> </el-select
          ></el-form-item>
        </template>
        <template #work_content="{ row }">
          <span class="report-preview" :title="reportText(row.work_content)">{{
            reportText(row.work_content)
          }}</span>
        </template>
        <template #actions="{ row }">
          <el-button link type="primary" @click="open(row, true)"
            >查看</el-button
          >
          <el-button v-if="row.can_edit" link type="primary" @click="open(row)"
            >修改</el-button
          >
        </template>
      </BusinessTable>
      <ListPagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :total="total"
        @size-change="page = 1"
      />
      <el-dialog v-model="visible" title="查看日报" width="800px">
        <template v-if="selectedRow">
          <el-descriptions :column="2" border>
            <el-descriptions-item label="日期">{{
              selectedRow.report_date
            }}</el-descriptions-item>
            <el-descriptions-item label="汇报人"
              >{{ selectedRow.employee_name }} ·
              {{ selectedRow.org_name }}</el-descriptions-item
            >
            <el-descriptions-item label="关联任务" :span="2">
              <div v-for="item in selectedRow.linked_tasks" :key="item.id">
                {{ item.project_name }} · {{ item.task_name }}（{{ taskSections(item) }}）
              </div>
              <template v-if="!selectedRow.linked_tasks?.length">{{ selectedRow.task_name || "无" }}</template>
            </el-descriptions-item>
            <el-descriptions-item label="其他待办任务" :span="2">{{
              selectedRow.unreported_tasks?.map((item) => item.task_name).join("、") || "无"
            }}</el-descriptions-item>
            <el-descriptions-item label="最后修改">{{
              new Date(selectedRow.updated_at).toLocaleString("zh-CN")
            }}</el-descriptions-item>
          </el-descriptions>
          <section
            v-for="section in sections"
            :key="section.key"
            class="report-section"
          >
            <h3>{{ section.label }}</h3>
            <div
              class="report-content"
              v-html="reportHtml(selectedRow[section.key])"
            />
          </section>
        </template>
        <div class="erp-form-actions">
          <div class="erp-form-actions__primary">
            <el-button @click="visible = false">关闭</el-button>
          </div>
        </div>
      </el-dialog>
    </template>
  </section>
</template>

<style scoped>
.daily-report-page {
  margin: 16px;
  min-width: 0;
}
.daily-report-page > .el-alert {
  margin-bottom: 20px;
}
.daily-report-page :deep(.el-dialog) {
  max-width: calc(100vw - 32px);
}
.report-preview {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.report-section {
  margin-top: 24px;
}
.report-section h3 {
  margin-bottom: 12px;
}
.report-content {
  overflow-wrap: anywhere;
}
.report-content :deep(p) {
  margin: 0 0 8px;
}
.report-content :deep(ul) {
  list-style: disc;
  padding-left: 24px;
}
.report-content :deep(ol) {
  list-style: decimal;
  padding-left: 24px;
}
</style>
