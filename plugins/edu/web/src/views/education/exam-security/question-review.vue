<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { ElMessageBox, type TableInstance } from "element-plus";
import { message } from "@/utils/message";
import QuestionDetailDrawer from "@plugins/edu/web/src/views/education/exam-security/components/QuestionDetailDrawer.vue";
import {
  difficultyOptions,
  questionStatusOptions,
  questionTypeOptions
} from "@plugins/edu/web/src/views/education/exam-security/mock";
import {
  getQuestionBankOptions,
  listQuestionBank,
  reviewQuestionBankItem
} from "@plugins/edu/web/src/api/education";
import type {
  ExamQuestion,
  QuestionType
} from "@plugins/edu/web/src/views/education/exam-security/types";

defineOptions({ name: "EduExamQuestionReview" });

const activeTab = ref("pending");
const query = reactive({
  keyword: "",
  course: "",
  type: "" as QuestionType | ""
});
const selectedRows = ref<ExamQuestion[]>([]);
const reviewTable = ref<TableInstance>();
const detailVisible = ref(false);
const activeQuestion = ref<ExamQuestion | null>(null);
const rejectVisible = ref(false);
const rejectComment = ref("");
const rejectTarget = ref<ExamQuestion | null>(null);
const pendingRows = ref<ExamQuestion[]>([]);
const reviewedRows = ref<ExamQuestion[]>([]);
const pendingTotal = ref(0);
const reviewedTotal = ref(0);
const courseConfigs = ref<{ value: string; name: string }[]>([]);
const loading = ref(false);
const pendingPagination = reactive({ page: 1, pageSize: 20 });
const historyPagination = reactive({ page: 1, pageSize: 20, total: 0 });
const currentPagination = computed(() =>
  activeTab.value === "history" ? historyPagination : pendingPagination
);
let filterTimer: number | undefined;
let loadSequence = 0;

const filteredRows = computed(() =>
  activeTab.value === "history" ? reviewedRows.value : pendingRows.value
);

const avgRisk = computed(() => {
  if (!pendingRows.value.length) return 0;
  return Math.round(
    pendingRows.value.reduce((sum, item) => sum + item.similarityRisk, 0) /
      pendingRows.value.length
  );
});

async function loadRows() {
  const request = ++loadSequence;
  reviewTable.value?.clearSelection();
  selectedRows.value = [];
  loading.value = true;
  try {
    const [pendingResult, historyResult, reviewedCountResult] =
      await Promise.all([
        listQuestionBank({
          page: pendingPagination.page,
          page_size: pendingPagination.pageSize,
          status_code: "pending",
          keyword: query.keyword.trim() || undefined,
          course_id: query.course || undefined,
          question_type_code: query.type || undefined
        }),
        listQuestionBank({
          page: historyPagination.page,
          page_size: historyPagination.pageSize,
          reviewed: true,
          keyword: query.keyword.trim() || undefined,
          course_id: query.course || undefined,
          question_type_code: query.type || undefined
        }),
        listQuestionBank({ page: 1, page_size: 1, reviewed: true })
      ]);
    if (request !== loadSequence) return;
    pendingRows.value = (pendingResult.data?.list ||
      []) as unknown as ExamQuestion[];
    pendingTotal.value = pendingResult.data?.total || 0;
    reviewedRows.value = (historyResult.data?.list ||
      []) as unknown as ExamQuestion[];
    historyPagination.total = historyResult.data?.total || 0;
    reviewedTotal.value = reviewedCountResult.data?.total || 0;
    const total = activeTab.value === "history"
      ? historyPagination.total
      : pendingTotal.value;
    const lastPage = Math.max(1, Math.ceil(total / currentPagination.value.pageSize));
    if (currentPagination.value.page > lastPage) {
      currentPagination.value.page = lastPage;
      await loadRows();
    }
  } finally {
    if (request === loadSequence) loading.value = false;
  }
}

function onPageChange(page: number) {
  if (currentPagination.value.page === page) return;
  currentPagination.value.page = page;
  void loadRows();
}

function onPageSizeChange(pageSize: number) {
  currentPagination.value.page = 1;
  currentPagination.value.pageSize = pageSize;
  void loadRows();
}

function labelOf<T extends string>(
  options: { label: string; value: T }[],
  value: T
) {
  return options.find(item => item.value === value)?.label || value;
}

function formatDateTime(value?: string) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false
  })
    .format(date)
    .replaceAll("/", "-");
}

function openDetail(row: any) {
  activeQuestion.value = row as ExamQuestion;
  detailVisible.value = true;
}

function onSelectionChange(rows: ExamQuestion[]) {
  selectedRows.value = rows;
}

async function approve(row: any) {
  await ElMessageBox.confirm(
    `确认试题 ${row.code} 内容准确、标注合理并准予入库？`,
    "审核通过",
    {
      confirmButtonClass: "app-button-success",
      type: "success",
      confirmButtonText: "通过并入库",
      cancelButtonText: "取消"
    }
  );
  await reviewQuestionBankItem(
    row.id,
    true,
    "内容准确，知识点与难度标注合理，同意入库。"
  );
  await loadRows();
  message("试题已审核入库", { type: "success" });
}

function openReject(row: any) {
  rejectTarget.value = row as ExamQuestion;
  rejectComment.value = "";
  rejectVisible.value = true;
}

async function confirmReject() {
  if (!rejectTarget.value || !rejectComment.value.trim()) {
    message("请填写明确的驳回意见", { type: "warning" });
    return;
  }
  await reviewQuestionBankItem(
    rejectTarget.value.id,
    false,
    rejectComment.value.trim()
  );
  rejectVisible.value = false;
  await loadRows();
  message("试题已驳回并退回出题教师", { type: "success" });
}

async function batchApprove() {
  if (!selectedRows.value.length) return;
  const targets = [...selectedRows.value];
  await ElMessageBox.confirm(
    `已选择 ${targets.length} 道试题。批量通过前请确认已逐题核验内容与答案。`,
    "批量审核",
    {
      confirmButtonClass: "app-button-success",
      type: "warning",
      confirmButtonText: "确认通过",
      cancelButtonText: "取消"
    }
  );
  await Promise.all(
    targets.map(item =>
      reviewQuestionBankItem(item.id, true, "批量审核通过，准予入库。")
    )
  );
  const count = targets.length;
  selectedRows.value = [];
  await loadRows();
  message(`已审核入库 ${count} 道试题`, { type: "success" });
}

watch(activeTab, () => {
  window.clearTimeout(filterTimer);
  selectedRows.value = [];
  currentPagination.value.page = 1;
  void loadRows();
});
watch(
  query,
  () => {
    window.clearTimeout(filterTimer);
    filterTimer = window.setTimeout(() => {
      void searchList();
    }, 250);
  },
  { deep: true }
);
onBeforeUnmount(() => {
  window.clearTimeout(filterTimer);
  loadSequence++;
});
onMounted(async () => {
  const res = await getQuestionBankOptions();
  courseConfigs.value = (res.data?.courses || []).map(item => ({
    value: item.value,
    name: item.label
  }));
  await loadRows();
});
function searchList() {
  window.clearTimeout(filterTimer);
  pendingPagination.page = 1;
  historyPagination.page = 1;
  return loadRows();
}

function resetList() {
  Object.assign(query, { keyword: "", course: "", type: "" });
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <div class="exam-page list-page list-presentation-container">
    <section class="metrics">
      <div>
        <span>本期待审核</span><strong>{{ pendingTotal }}</strong
        ><small>等待质量核验</small>
      </div>
      <div>
        <span>本期已审核</span><strong>{{ reviewedTotal }}</strong
        ><small>含通过与驳回</small>
      </div>
      <div>
        <span>本页待审平均相似度</span><strong>{{ avgRisk }}%</strong
        ><small>阈值建议不高于 90%</small>
      </div>
      <div>
        <span>本页待审覆盖课程</span
        ><strong>{{
          new Set(pendingRows.map((item) => item.course)).size
        }}</strong
        ><small>门课程</small>
      </div>
    </section>

    <section class="list-section">
      <el-tabs v-model="activeTab" class="review-tabs list-tabs">
        <el-tab-pane :label="`待审核（${pendingTotal}）`" name="pending" />
        <el-tab-pane label="审核记录" name="history" />
      </el-tabs>

      <ReListHeading data-list-key="question-review-0">
        <template #title>
          {{ activeTab === "history" ? "审核记录" : "待审核" }}
        </template>
        <template #default>
          <section>
            <div>
              <span>待审核</span>
              <strong>{{ pendingTotal }}</strong>
              <small>道</small>
            </div>
          </section>
        </template>
      </ReListHeading>
      <section class="list-query-panel">
        <div class="toolbar list-filters">
          <div class="filters">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入编号、题干、教师或知识点"
            />
            <el-select v-model="query.course" filterable clearable placeholder="请选择课程">
              <el-option
                v-for="item in courseConfigs"
                :key="item.value"
                :label="item.name"
                :value="item.value"
              />
            </el-select>
            <el-select v-model="query.type" clearable placeholder="请选择题型">
              <el-option
                v-for="item in questionTypeOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </div>
        <div class="list-query-actions">
          <el-button data-list-query="search" type="primary" @click="searchList"
            >查询</el-button
          >
          <el-button data-list-query="reset" @click="resetList">重置</el-button>
        </div>
</div>

        <ReListTable
          ref="reviewTable"
          :list-heading="false"
          list-key="question-review-0"
          :list-refresh="loadRows"
          v-loading="loading"
          :data="filteredRows"
          stripe
          row-key="id"
          @selection-change="onSelectionChange"
        >
          <el-table-column
            v-if="activeTab === 'pending'"
            type="selection"
            width="48"
          />
          <el-table-column prop="code" label="试题编号" width="140" />
          <el-table-column
            prop="stem"
            label="题干"
            min-width="330"
            show-overflow-tooltip
          >
            <template #default="{ row }">
              <button class="stem-link" @click="openDetail(row)">
                {{ row.stem }}
              </button>
            </template>
          </el-table-column>
          <el-table-column prop="course" label="课程" width="150" />
          <el-table-column prop="type" label="题型 / 难度" width="140">
            <template #default="{ row }">
              <div>{{ labelOf(questionTypeOptions, row.type) }}</div>
              <small class="muted"
                >{{ labelOf(difficultyOptions, row.difficulty) }} ·
                {{ row.score }} 分</small
              >
            </template>
          </el-table-column>
          <el-table-column
            prop="knowledgePoint"
            label="知识点"
            width="140"
            show-overflow-tooltip
          />
          <el-table-column prop="authorName" label="出题教师" width="100" />
          <el-table-column label="相似度" width="100">
            <template #default="{ row }">
              <el-progress
                :percentage="row.similarityRisk"
                :stroke-width="6"
                :color="row.similarityRisk > 85 ? '#ef4444' : '#10b981'"
              />
            </template>
          </el-table-column>
          <el-table-column
            prop="status"
            v-if="activeTab === 'history'"
            label="审核结果"
            width="100"
          >
            <template #default="{ row }">
              <el-tag :type="row.status === 'approved' ? 'success' : 'danger'">
                {{ labelOf(questionStatusOptions, row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column
            v-if="activeTab === 'history'"
            prop="reviewerName"
            label="审核人"
            width="110"
          />
          <el-table-column
            prop="reviewedAt"
            v-if="activeTab === 'history'"
            label="审核时间"
            width="175"
          >
            <template #default="{ row }">{{
              formatDateTime(row.reviewedAt)
            }}</template>
          </el-table-column>
          <el-table-column label="操作" width="190" fixed="right">
            <template #default="{ row }">
              <el-button data-action="view" link type="primary" @click="openDetail(row)"
                >查看详情</el-button
              >
              <template v-if="activeTab === 'pending'">
                <el-button data-action="success" link type="success" @click="approve(row)"
                  >通过</el-button
                >
                <el-button data-action="warning" link type="danger" @click="openReject(row)"
                  >驳回</el-button
                >
              </template>
            </template>
          </el-table-column>

          <template #list-actions
            ><el-button
              data-action="success"
              v-if="activeTab === 'pending'"
              type="primary"
              :disabled="!selectedRows.length"
              @click="batchApprove"
              >批量通过（{{ selectedRows.length }}）</el-button
            ></template
          >

          <template #list-pagination
            ><ReListPagination
              class="history-pagination"
              :current-page="currentPagination.page"
              :page-size="currentPagination.pageSize"
              :total="activeTab === 'history' ? historyPagination.total : pendingTotal"
              @current-change="onPageChange"
              @size-change="onPageSizeChange"
          /></template>
        </ReListTable>
      </section>

      <el-empty
        v-if="!filteredRows.length"
        description="当前筛选条件下暂无试题"
      />
    </section>

    <QuestionDetailDrawer
      v-model="detailVisible"
      :question="activeQuestion"
      title="审核试题详情"
    />

    <el-dialog
      v-model="rejectVisible"
      title="填写驳回意见"
      width="520px"
      destroy-on-close
    >
      <el-alert
        type="warning"
        :closable="false"
        title="驳回后试题将退回出题教师修改，修改后可再次提交。"
        class="mb-4"
      />
      <el-input
        v-model="rejectComment"
        type="textarea"
        :rows="5"
        maxlength="300"
        show-word-limit
        placeholder="请说明题干、答案、难度或知识点标注中存在的问题"
      />
      <template #footer>
        <el-button data-action="neutral" @click="rejectVisible = false">取消</el-button>
        <el-button data-action="warning" type="danger" @click="confirmReject">确认驳回</el-button>
      </template>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<style scoped>
.exam-page {
  padding: 20px;
}

.review-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 23px 28px;
  margin-bottom: 16px;
  color: #172554;
  background: linear-gradient(120deg, #eff6ff, #eef2ff 58%, #f5f3ff);
  border: 1px solid #dbeafe;
  border-radius: 14px;
}

.review-header h1 {
  margin: 4px 0 6px;
  font-size: 26px;
}

.review-header p {
  margin: 0;
  color: #64748b;
}

.eyebrow {
  font-size: 11px;
  font-weight: 700;
  color: #4f46e5;
  letter-spacing: 2px;
}

.review-badge {
  min-width: 132px;
  padding: 14px 20px;
  text-align: center;
  background: rgb(255 255 255 / 72%);
  border: 1px solid #c7d2fe;
  border-radius: 12px;
}

.review-badge span,
.review-badge small {
  color: #64748b;
}

.review-badge strong {
  margin: 0 6px;
  font-size: 31px;
  color: #4338ca;
}

.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}

.metrics > div {
  padding: 16px 18px;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
}

.metrics span,
.metrics small {
  display: block;
  font-size: 12px;
  color: #64748b;
}

.metrics strong {
  display: block;
  margin: 5px 0;
  font-size: 25px;
  color: #0f172a;
}

.content-card {
  border-radius: 12px;
}

.review-tabs {
  margin-top: -8px;
}

.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 15px;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.filters :deep(.el-input) {
  width: 250px;
}

.filters :deep(.el-select) {
  width: 155px;
}

.stem-link {
  max-width: 100%;
  padding: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  color: #1e3a5f;
  text-align: left;
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: 0;
}

.stem-link:hover {
  color: var(--el-color-primary);
}

.muted {
  color: #94a3b8;
}

.history-pagination {
  justify-content: flex-end;
  margin-top: 18px;
}

@media (width <= 1000px) {
  .metrics {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
