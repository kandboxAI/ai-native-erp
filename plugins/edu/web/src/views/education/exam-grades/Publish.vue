<script setup lang="ts">
import { ref, onMounted } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { formatDateTime } from "@/utils/datetime";
import { getHttpErrorMessage } from "@/utils/http";
import ListPagination from "@/components/ListPagination/index.vue";
import ActionButton from "@/components/ActionButton/index.vue";
import { hasPerms } from "@/utils/auth";
import * as api from "@plugins/edu/web/src/api/educationExamRegister";
import ReviewClassDialog from "./ReviewClassDialog.vue";
defineOptions({ name: "EduGradePublish" });
const route = useRoute(),
  options = ref<api.Options>(),
  exams = ref<api.Exam[]>([]),
  data = ref<api.ReviewProgress>();
const termId = ref(""),
  examId = ref(""),
  gradeLevel = ref<number>(),
  status = ref(""),
  keyword = ref(""),
  page = ref(1),
  pageSize = ref(20),
  loading = ref(false),
  busy = ref(false);
const selectedClass = ref<api.ClassReview>();
let sequence = 0;
const labels: Record<string, string> = {
  draft: "待提交",
  pending_review: "已提交",
  returned: "已退回",
};
async function exportScores() {
  await run(async () => {
    const blob = await api.reviewExport(examId.value);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${data.value?.exam.exam_name || "考试"}-成绩汇总.xlsx`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
}
async function run(fn: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  try {
    await fn();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(getHttpErrorMessage(e, "操作失败"));
  } finally {
    busy.value = false;
  }
}
async function load() {
  const request = ++sequence;
  if (!examId.value) {
    data.value = undefined;
    loading.value = false;
    return;
  }
  loading.value = true;
  try {
    const result = (
      await api.reviewProgress(examId.value, {
        page: page.value,
        page_size: pageSize.value,
        grade_level: gradeLevel.value,
        status_code: status.value,
        keyword: keyword.value,
      })
    ).data;
    if (request === sequence) data.value = result;
  } catch (e) {
    if (request === sequence)
      ElMessage.error(getHttpErrorMessage(e, "读取提交进度失败"));
  } finally {
    if (request === sequence) loading.value = false;
  }
}
async function loadExams() {
  exams.value = (await api.exams(termId.value || undefined)).data;
}
async function changeTerm() {
  await run(async () => {
    await loadExams();
    examId.value =
      exams.value.find((e) => e.is_confirmed)?.id || exams.value[0]?.id || "";
    resetFilters();
    await load();
  });
}
function resetFilters() {
  gradeLevel.value = undefined;
  status.value = "";
  keyword.value = "";
  page.value = 1;
}
function changeExam() {
  resetFilters();
  void load();
}
function search() {
  page.value = 1;
  void load();
}
function openClass(input: unknown) {
  selectedClass.value = input as api.ClassReview;
}
async function returnClass(input: unknown) {
  const row = input as api.ClassReview;
  await run(async () => {
    const { value } = await ElMessageBox.prompt(
      `退回${row.class_name}后，班主任可以修改并重新提交。`,
      "退回修改",
      {
        inputPlaceholder: "请填写退回原因",
        inputValidator: (v) => !!v?.trim() || "请填写退回原因",
      },
    );
    await api.classAction(examId.value, row.id, "return", {
      version_no: row.version_no,
      reason: value,
    });
    await loadExams();
    await load();
    ElMessage.success("已退回该班成绩");
  });
}
async function publish() {
  if (!data.value?.can_publish) return;
  await run(async () => {
    await ElMessageBox.confirm(
      `全部${data.value!.summary.class_count}个班级已提交，发布后学生和家长可查看本次考试成绩。`,
      "统一发布成绩",
      { confirmButtonText: "确认发布" },
    );
    await api.examAction(examId.value, "publish", {
      version_no: data.value!.exam.version_no,
      reason: "教务统一发布",
    });
    await loadExams();
    await load();
    ElMessage.success("本次考试成绩已发布");
  });
}
async function withdraw() {
  await run(async () => {
    const { value } = await ElMessageBox.prompt(
      "撤回后学生、家长暂不可查看；需要修改的班级可再退回。",
      "撤回成绩发布",
      {
        inputPlaceholder: "请填写撤回原因",
        inputValidator: (v) => !!v?.trim() || "请填写撤回原因",
      },
    );
    await api.examAction(examId.value, "withdraw", {
      version_no: data.value!.exam.version_no,
      reason: value,
    });
    await loadExams();
    await load();
    ElMessage.success("已撤回发布");
  });
}
onMounted(async () => {
  loading.value = true;
  try {
    options.value = (await api.examOptions()).data;
    termId.value =
      options.value.terms.find((t) => t.is_current)?.id ||
      options.value.terms[0]?.id ||
      "";
    await loadExams();
    const linked =
      typeof route.query.exam_id === "string" ? route.query.exam_id : "";
    examId.value =
      exams.value.find((e) => e.id === linked)?.id ||
      exams.value.find((e) => e.is_confirmed)?.id ||
      exams.value[0]?.id ||
      "";
    await load();
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "读取考试失败"));
    loading.value = false;
  }
});
</script>
<template>
  <ReListPresentation
    ><div class="publish-page">
      <ReListHeading title="考试成绩发布" />
      <section class="publish-panel" v-loading="loading">
        <el-form
          inline
          class="erp-query-form"
          @submit.prevent="search"
          :disabled="busy"
          ><el-form-item label="学期"
            ><el-select
              v-model="termId"
              style="width: 220px"
              @change="changeTerm"
              ><el-option
                v-for="t in options?.terms"
                :key="t.id"
                :value="t.id"
                :label="t.name" /></el-select></el-form-item
          ><el-form-item label="考试"
            ><el-select
              v-model="examId"
              style="width: 260px"
              placeholder="请选择考试"
              @change="changeExam"
              ><el-option
                v-for="e in exams"
                :key="e.id"
                :value="e.id"
                :label="e.exam_name" /></el-select></el-form-item
        ></el-form>
        <template v-if="data"
          ><div class="exam-overview">
            <div>
              <h3>{{ data.exam.exam_name }}</h3>
              <el-tag
                :type="
                  data.exam.status_code === 'published'
                    ? 'success'
                    : data.exam.is_confirmed
                      ? 'primary'
                      : 'info'
                "
                >{{
                  data.exam.status_code === "published"
                    ? "已发布"
                    : data.exam.is_confirmed
                      ? "待发布"
                      : data.exam.cancellation_reason
                        ? "已取消安排"
                        : "待确认安排"
                }}</el-tag
              >
            </div>
            <div class="publish-actions">
              <ActionButton
                v-if="
                  hasPerms('education:grade:export') && data.summary.class_count
                "
                intent="download"
                :disabled="busy"
                @click="exportScores"
                >导出考试成绩</ActionButton
              >
              <el-button
                v-if="data.exam.status_code === 'published'"
                @click="withdraw"
                :loading="busy"
                >撤回发布</el-button
              ><el-button
                v-else
                type="primary"
                @click="publish"
                :disabled="!data.can_publish || loading"
                :loading="busy"
                >统一发布成绩</el-button
              >
            </div>
          </div>
          <div v-if="data.summary.class_count" class="summary-grid">
            <div>
              <span>参考班级</span
              ><strong>{{ data.summary.class_count }}<small>班</small></strong>
            </div>
            <div class="submitted">
              <span>已提交</span
              ><strong
                >{{ data.summary.submitted_count }}<small>班</small></strong
              >
            </div>
            <div class="pending">
              <span>待提交</span
              ><strong
                >{{ data.summary.pending_count }}<small>班</small></strong
              >
            </div>
            <div>
              <span>参考学生</span
              ><strong
                >{{ data.summary.student_count }}<small>人</small></strong
              >
            </div>
          </div>
          <div v-else class="arrangement-empty">
            <strong>{{
              data.exam.cancellation_reason
                ? "已取消考试安排"
                : "待确认考试安排"
            }}</strong
            ><span>确认安排后展示各班成绩提交情况</span>
          </div>
          <el-form
            v-if="data.summary.class_count"
            inline
            class="erp-query-form progress-query"
            @submit.prevent="search"
            ><el-form-item label="年级"
              ><el-select
                v-model="gradeLevel"
                clearable
                placeholder="全部年级"
                style="width: 140px"
                ><el-option
                  v-for="g in data.grade_levels"
                  :key="g"
                  :value="g"
                  :label="`${g}年级`" /></el-select></el-form-item
            ><el-form-item label="班级／班主任"
              ><el-input
                v-model="keyword"
                clearable
                placeholder="班级名称或班主任"
                style="width: 220px" /></el-form-item
            ><el-form-item label="提交状态"
              ><el-select
                v-model="status"
                clearable
                placeholder="全部状态"
                style="width: 150px"
                ><el-option label="待提交" value="not_submitted" /><el-option
                  label="已提交"
                  value="pending_review" /><el-option
                  label="已退回"
                  value="returned" /></el-select></el-form-item
            ><el-form-item
              ><el-button type="primary" native-type="submit"
                >查询</el-button
              ></el-form-item
            ></el-form
          >
          <div v-if="data.summary.class_count" class="erp-list-panel">
            <el-table :data="data.rows" empty-text="暂无符合条件的班级"
              ><el-table-column label="年级" width="85"
                ><template #default="{ row }"
                  >{{ row.grade_level }}年级</template
                ></el-table-column
              ><el-table-column
                prop="class_name"
                label="班级"
                min-width="190"
              /><el-table-column
                prop="head_teacher"
                label="班主任"
                min-width="110"
              /><el-table-column
                prop="student_count"
                label="参考人数"
                width="95"
              /><el-table-column label="录分进度" min-width="180"
                ><template #default="{ row }"
                  ><div class="completion">
                    <span
                      >{{ row.completed_count }} /
                      {{ row.expected_count }} 科次</span
                    ><el-progress
                      :percentage="
                        row.expected_count
                          ? Math.min(
                              100,
                              Math.round(
                                (row.completed_count * 100) /
                                  row.expected_count,
                              ),
                            )
                          : 0
                      "
                      :show-text="false"
                      :stroke-width="5"
                    /></div></template></el-table-column
              ><el-table-column
                prop="absent_count"
                label="缺考科次"
                width="95"
              /><el-table-column label="提交状态" width="100"
                ><template #default="{ row }"
                  ><el-tag
                    :type="
                      row.status_code === 'pending_review'
                        ? 'success'
                        : row.status_code === 'returned'
                          ? 'warning'
                          : 'info'
                    "
                    >{{ labels[row.status_code] || row.status_code }}</el-tag
                  ></template
                ></el-table-column
              ><el-table-column label="提交时间" width="175"
                ><template #default="{ row }">{{
                  formatDateTime(row.submitted_at, "—")
                }}</template></el-table-column
              ><el-table-column label="操作" min-width="180" fixed="right"
                ><template #default="{ row }"
                  ><el-button link type="primary" @click="openClass(row)"
                    >查看成绩</el-button
                  ><el-button
                    v-if="
                      data.exam.is_confirmed &&
                      data.exam.status_code !== 'published' &&
                      row.status_code === 'pending_review'
                    "
                    link
                    type="warning"
                    :disabled="busy"
                    @click="returnClass(row)"
                    >退回修改</el-button
                  ></template
                ></el-table-column
              ></el-table
            ><ListPagination
              v-model:current-page="page"
              v-model:page-size="pageSize"
              :total="data.total"
              :disabled="busy || loading"
              @current-change="load"
              @size-change="search"
            />
          </div> </template
        ><el-empty v-else description="暂无考试安排" />
      </section>
      <el-drawer
        :model-value="!!selectedClass"
        title="班级成绩抽查"
        size="min(1280px,96vw)"
        destroy-on-close
        @update:model-value="selectedClass = undefined"
        ><ReviewClassDialog
          v-if="selectedClass"
          :key="`${examId}-${selectedClass.id}`"
          :exam-id="examId"
          :class-id="selectedClass.id"
          :class-name="selectedClass.class_name"
      /></el-drawer></div
  ></ReListPresentation>
</template>
<style scoped>
.publish-page {
  display: grid;
  gap: 20px;
}
.publish-panel {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  padding: 24px;
  box-shadow: var(--el-box-shadow-lighter);
}
.exam-overview,
.exam-overview > div,
.publish-actions {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
}
.exam-overview {
  justify-content: space-between;
  margin-bottom: 20px;
}
.exam-overview h3 {
  font-size: 18px;
  margin: 0;
}
.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}
.summary-grid > div {
  padding: 20px;
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}
.summary-grid span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.summary-grid strong {
  display: block;
  font-size: 28px;
  line-height: 1.4;
  margin-top: 8px;
}
.summary-grid small {
  display: inline;
  font-size: 13px;
  font-weight: 400;
  margin-left: 8px;
  color: var(--el-text-color-secondary);
}
.submitted strong {
  color: var(--el-color-success);
}
.pending strong {
  color: var(--el-color-warning);
}
.completion {
  display: grid;
  gap: 8px;
  padding: 5px 0;
}
.arrangement-empty {
  padding: 48px 20px;
  text-align: center;
  border-radius: 10px;
  background: var(--el-fill-color-extra-light);
}
.arrangement-empty strong,
.arrangement-empty span {
  display: block;
}
.arrangement-empty span {
  margin-top: 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
@media (max-width: 800px) {
  .summary-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .publish-panel {
    padding: 16px;
  }
}
</style>
