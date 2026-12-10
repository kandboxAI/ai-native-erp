<template>
  <ReListPresentation>
  <div class="daily-page list-page list-presentation-container">
    <PureTableBar
      v-if="!reviewTaskId"
      title="一天八到"
      :columns="columns"
      table-key="student-duty-eight"
      @refresh="refresh"
    >
      <template v-slot="{ size, dynamicColumns }">
        <el-form :inline="true" :model="query" class="search-form list-filters">
          <el-form-item label="日期">
            <el-date-picker
              v-model="query.date"
              value-format="YYYY-MM-DD"
              class="w-40!"
            />
          </el-form-item>
          <el-form-item label="班级">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入班级 / 班主任"
              class="w-50!"
              @keyup.enter="onSearch"
            />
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
          max-height="clamp(140px, calc(100vh - 560px), 260px)"
          align-whole="center"
          showOverflowTooltip
          table-layout="auto"
          row-key="id"
          :size="size"
          :data="rows"
          :loading="loading"
          :columns="dynamicColumns"
          :pagination="pagination"
          :paginationSmall="size === 'small'"
          :header-cell-style="tableHeaderStyle"
          @page-size-change="onPageSizeChange"
          @page-current-change="onPageCurrentChange"
        >
          <template #progress="{ row }">
            {{ row.done }}/{{ row.total }}
          </template>
          <template #missed="{ row }">
            <span :class="{ danger: row.missed }">{{ row.missed }}</span>
          </template>
          <template #operation="{ row }">
            <el-button
              data-action="view"
              v-if="hasPerms(['duty_eight:detail'])"
              link
              type="primary"
              @click="openDetail(row)"
              >详情</el-button
            >
          </template>
        </ReListTable>
      </template>
    </PureTableBar>

    <ReviewTasks :task-id="reviewTaskId" @open-source="openReviewSource" />

    <el-dialog
      v-model="detailVisible"
      :title="
        current ? `${current.class_name} ${current.date} 八到` : '八到详情'
      "
      width="960px"
    >
      <ReListTable
        list-key="index-1"
        :list-controls="false"
        v-if="current"
        :data="current.slots"
        stripe
        row-key="key"
      >
        <el-table-column prop="seq" label="#" width="50" />
        <el-table-column prop="title" label="到岗项" min-width="140" />
        <el-table-column prop="time" label="时点" width="100" />
        <el-table-column prop="place" label="地点" width="110" />
        <el-table-column prop="evidence" label="完成方式" min-width="120" />
        <el-table-column prop="statusText" label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" effect="plain">{{
              row.statusText
            }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="punched_at" label="完成时间" min-width="150" />
        <el-table-column label="现场照片" width="100">
          <template #default="{ row }">
            <el-image
              v-if="row.photo"
              :src="row.photo.url"
              :preview-src-list="[row.photo.url]"
              preview-teleported
              style="width: 56px; height: 56px"
              fit="cover"
            />
          </template>
        </el-table-column>
      </ReListTable>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useDutyReviewSource } from "@plugins/edu/web/src/utils/dutyReviewSource";
import ReviewTasks from "./ReviewTasks.vue";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import { PureTableBar } from "@/components/RePureTableBar/index";
import {
  listDutyDays,
  getDutyDay,
  statusTagType,
  todayText,
  type DutyDayRow
} from "@plugins/edu/web/src/api/eduDutyEight";

defineOptions({ name: "StuDutyEight" });
const router = useRouter();
const route = useRoute();
const reviewTaskId = computed(() => typeof route.query.review_task_id === "string" ? route.query.review_task_id : undefined);

const rows = ref<DutyDayRow[]>([]);
const loading = ref(false);
let requestNo = 0;
const current = ref<DutyDayRow | null>(null);
const detailVisible = ref(false);
const query = reactive({ date: todayText(), keyword: "" });
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});
const tableHeaderStyle = {
  background: "var(--el-fill-color-light)",
  color: "var(--el-text-color-primary)"
};

const columns: TableColumnList = [
  { prop: "date", label: "日期", minWidth: 110 },
  { prop: "class_name", label: "班级", minWidth: 120 },
  { prop: "teacher", label: "班主任", minWidth: 90 },
  { prop: "progress", label: "已完成", minWidth: 90, slot: "progress" },
  { prop: "late", label: "迟到", minWidth: 70 },
  { prop: "missed", label: "未完成", minWidth: 80, slot: "missed" },
  { label: "操作", width: 80, fixed: "right", slot: "operation" }
];

async function refresh() {
  if (reviewTaskId.value) return;
  const no = ++requestNo;
  loading.value = true;
  try {
    const res = await listDutyDays({
      ...query,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    if (no !== requestNo) return;
    rows.value = res.data.items;
    pagination.total = res.data.total;
  } catch (e) {
    if (no === requestNo) {
      rows.value = [];
      pagination.total = 0;
      message(e instanceof Error ? e.message : "八到记录加载失败", {
        type: "error"
      });
    }
  } finally {
    if (no === requestNo) loading.value = false;
  }
}

function onSearch() {
  pagination.currentPage = 1;
  refresh();
}

function resetQuery() {
  Object.assign(query, { date: todayText(), keyword: "" });
  onSearch();
}

function onPageSizeChange(value: number) {
  pagination.pageSize = value;
  pagination.currentPage = 1;
  refresh();
}

function onPageCurrentChange(value: number) {
  pagination.currentPage = value;
  refresh();
}

async function openDetail(row: Pick<DutyDayRow, "date" | "class_id" | "teacher_id">) {
  try {
    current.value = (await getDutyDay(row)).data;
    detailVisible.value = true;
  } catch (e) {
    message(e instanceof Error ? e.message : "详情加载失败", { type: "error" });
  }
}

let sourceDetail: Pick<DutyDayRow, "date" | "class_id" | "teacher_id"> | null = null;
function applySource(params: Record<string, string>) {
  query.date = params.date || todayText();
  query.keyword = params.class_name || "";
  pagination.currentPage = 1;
  sourceDetail = params.class_id && params.teacher_id ? { date: query.date, class_id: params.class_id, teacher_id: params.teacher_id } : null;
}
async function openReviewSource(target: string) {
  const resolved = router.resolve(target);
  const params = Object.fromEntries(Object.entries(resolved.query).filter((entry): entry is [string, string] => typeof entry[1] === "string"));
  applySource(params);
  await refresh();
  if (sourceDetail) await openDetail(sourceDetail);
}
useDutyReviewSource(applySource, async () => { await refresh(); if (sourceDetail) await openDetail(sourceDetail); });
onMounted(async () => { await refresh(); if (sourceDetail) await openDetail(sourceDetail); });
watch(reviewTaskId, () => { if (!reviewTaskId.value) void refresh(); });
</script>

<style scoped>
.daily-page {
  padding: 18px;
}

.search-form {
  margin-bottom: 12px;
}

.danger {
  font-weight: 600;
  color: var(--el-color-danger);
}
</style>
