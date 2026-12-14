<template>
  <ReListPresentation>
  <div class="daily-page list-page list-presentation-container">
    <PureTableBar
      title="匿名上报"
      :columns="columns"
      table-key="student-anonymous-report-v2"
      @refresh="refresh"
    >
      <template v-slot="{ size, dynamicColumns }">
        <p class="page-note">
          上报内容对外匿名；仅具有身份查看权限且在授权数据范围内的管理人员可查看上报人。
        </p>
        <el-form :inline="true" :model="query" class="search-form list-filters">
          <el-form-item label="关键字">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入地点 / 说明 / 区域"
              class="w-50!"
              @keyup.enter="onSearch"
            />
          </el-form-item>
          <el-form-item label="类型">
            <el-select
              v-model="query.category"
              clearable
              placeholder="请选择类型"
              class="w-32!"
            >
              <el-option
                v-for="item in categoryOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="状态">
            <el-select
              v-model="query.status"
              clearable
              placeholder="请选择状态"
              class="w-32!"
            >
              <el-option
                v-for="item in statusOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button data-list-query="search" type="primary" @click="onSearch"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetQuery"
              >重置</el-button
            >
          </el-form-item>
        </el-form>
        <ReListTable
          list-key="index-0"
          engine="pure"
          :list-refresh="refresh"
          stripe
          adaptive
          align-whole="center"
          row-key="id"
          showOverflowTooltip
          :size="size"
          :data="rows"
          :loading="loading"
          :columns="dynamicColumns"
          :pagination="pagination"
          :paginationSmall="size === 'small'"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)',
          }"
          @page-size-change="onPageSizeChange"
          @page-current-change="onPageCurrentChange"
        >
          <template #status="{ row }">
            <el-tag :type="statusTag(row.status)" effect="plain">{{
              row.status
            }}</el-tag>
          </template>
          <template #operation="{ row }">
            <el-button
              data-action="view"
              v-if="can('detail')"
              link
              type="primary"
              @click="openDetail(row)"
              >详情</el-button
            >
            <el-button
              data-action="primary"
              v-if="can('process') && row.status !== '已办结'"
              link
              type="success"
              @click="openProcess(row)"
              >处理</el-button
            >
          </template>
        </ReListTable>
      </template>
    </PureTableBar>

    <el-drawer v-model="detailVisible" title="上报详情" size="480px">
      <template v-if="current">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="编号">{{
            current.id
          }}</el-descriptions-item>
          <el-descriptions-item label="时间">{{
            current.reported_at
          }}</el-descriptions-item>
          <el-descriptions-item label="类型">{{
            current.category
          }}</el-descriptions-item>
          <el-descriptions-item label="区域">{{
            current.area
          }}</el-descriptions-item>
          <el-descriptions-item label="地点">{{
            current.location || "—"
          }}</el-descriptions-item>
          <el-descriptions-item
            v-if="current.reporter_name !== undefined"
            label="上报人"
          >
            {{ current.reporter_name || "—" }}
          </el-descriptions-item>
          <el-descriptions-item
            v-if="current.reporter_student !== undefined"
            label="学号"
            >{{ current.reporter_student || "—" }}</el-descriptions-item
          >
          <el-descriptions-item
            v-if="current.reporter_class !== undefined"
            label="班级"
            >{{ current.reporter_class || "—" }}</el-descriptions-item
          >
          <el-descriptions-item label="状态">
            <el-tag :type="statusTag(current.status)" effect="plain">{{
              current.status
            }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="情况说明">{{
            current.description
          }}</el-descriptions-item>
          <el-descriptions-item label="处理说明"
            >{{ current.process_note || "尚未填写" }}
          </el-descriptions-item>
        </el-descriptions>
        <div class="photo-list">
          <el-image
            v-for="photo in current.photos"
            :key="photo.name"
            :src="photo.url"
            :preview-src-list="(current.photos || []).map((p) => p.url)"
            fit="cover"
            style="width: 100px; height: 100px; margin: 8px"
          />
        </div>
        <el-timeline>
          <el-timeline-item
            v-for="(action, i) in current.actions"
            :key="i"
            :timestamp="action.created_at"
          >
            {{ action.to_status }} · {{ action.actor_name }}：{{ action.note }}
          </el-timeline-item>
        </el-timeline>
      </template>
    </el-drawer>

    <el-dialog v-model="processVisible" title="处理匿名上报" width="520px">
      <el-form v-if="current" label-width="88px">
        <el-form-item label="状态" required>
          <el-select v-model="processForm.status" class="w-full">
            <el-option
              v-for="item in statusOptions.filter((s) => s.value !== '待处理')"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="处理说明" required>
          <el-input
            v-model="processForm.process_note"
            type="textarea"
            :rows="4"
            :maxlength="5000"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="processVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" @click="submitProcess"
          >保存</el-button
        >
      </template>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { PureTableBar } from "@/components/RePureTableBar/index";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import {
  categoryOptions,
  statusOptions,
  statusTag,
  listAnonymousReports,
  getAnonymousReport,
  processAnonymousReport,
  type AnonymousReport,
  type AnonymousCategory,
  type AnonymousStatus
} from "@plugins/edu/web/src/api/eduAnonymousReport";
defineOptions({ name: "StuAnonymousReport" });
const can = (action: string) => hasPerms(`anonymous_report:${action}`);
const rows = ref<AnonymousReport[]>([]);
const loading = ref(false);
const saving = ref(false);
const query = reactive({
  keyword: "",
  category: "" as "" | AnonymousCategory,
  status: "" as "" | AnonymousStatus
});
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});
const detailVisible = ref(false);
const processVisible = ref(false);
const current = ref<AnonymousReport | null>(null);
const processForm = reactive({
  status: "处理中" as AnonymousStatus,
  process_note: ""
});
const columns: TableColumnList = [
  { prop: "id", label: "编号", minWidth: 140 },
  { prop: "reported_at", label: "上报时间", minWidth: 150 },
  ...(can("identity")
    ? [
        { prop: "reporter_name", label: "上报人", minWidth: 90 },
        { prop: "reporter_student", label: "学号", minWidth: 130 },
        { prop: "reporter_class", label: "班级", minWidth: 120 }
      ]
    : []),
  { prop: "category", label: "类型", minWidth: 110 },
  { prop: "area", label: "区域", minWidth: 90 },
  { prop: "location", label: "地点", minWidth: 160 },
  { prop: "description", label: "情况说明", minWidth: 220 },
  { prop: "status", label: "状态", minWidth: 100, slot: "status" },
  { label: "操作", width: 140, fixed: "right", slot: "operation" }
];
let requestNo = 0;
async function refresh() {
  const no = ++requestNo;
  loading.value = true;
  try {
    const res = await listAnonymousReports({
      ...query,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    if (no === requestNo) {
      rows.value = res.data.items;
      pagination.total = res.data.total;
    }
  } catch (e) {
    message(e instanceof Error ? e.message : "加载失败", { type: "error" });
  } finally {
    if (no === requestNo) loading.value = false;
  }
}
function onSearch() {
  pagination.currentPage = 1;
  void refresh();
}
function resetQuery() {
  Object.assign(query, { keyword: "", category: "", status: "" });
  onSearch();
}
function onPageSizeChange(value: number) {
  pagination.pageSize = value;
  onSearch();
}
function onPageCurrentChange(value: number) {
  pagination.currentPage = value;
  void refresh();
}
async function openDetail(row: AnonymousReport) {
  try {
    current.value = (await getAnonymousReport(row.id)).data;
    detailVisible.value = true;
  } catch (e) {
    message(e instanceof Error ? e.message : "详情加载失败", { type: "error" });
  }
}
function openProcess(row: AnonymousReport) {
  current.value = row;
  processForm.status = "处理中";
  processForm.process_note = row.process_note;
  processVisible.value = true;
}
async function submitProcess() {
  if (!current.value || saving.value) return;
  if (!processForm.process_note.trim()) {
    message("请填写处理说明", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    await processAnonymousReport(current.value.id, {
      ...processForm,
      process_note: processForm.process_note.trim(),
      expected_version: current.value.version
    });
    processVisible.value = false;
    detailVisible.value = false;
    message("已更新处理结果", { type: "success" });
    await refresh();
  } catch (e) {
    message(e instanceof Error ? e.message : "处理失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}
onMounted(() => {
  void refresh();
});
</script>

<style scoped>
.daily-page {
  padding: 18px;
}

.search-form {
  margin-bottom: 12px;
}

.page-note {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
</style>
