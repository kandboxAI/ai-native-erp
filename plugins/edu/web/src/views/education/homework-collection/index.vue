<script setup lang="ts">
import { getHttpErrorMessage } from "@/utils/http/index";
import { onMounted, reactive, ref, watch } from "vue";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import {
  getHomeworkLessons,
  type HomeworkLesson,
  createHomeworkTask,
  closeHomeworkTask,
  enableHomeworkCorrections,
  returnHomework,
  getHomeworkHistory,
  retryHomeworkNotice,
  getHomeworkStatistics,
  type HomeworkHistory,
  type HomeworkStatistic,
  downloadHomeworkAttachment,
  getHomeworkOptions,
  getHomeworkTask,
  listHomeworkRecipients,
  listHomeworkTasks,
  reviewHomework,
  setHomeworkSampled,
  type HomeworkOptions,
  type HomeworkRecipient,
  type HomeworkTask,
} from "@plugins/edu/web/src/api/eduHomeworkCollection";

defineOptions({ name: "EduHomeworkCollection" });

const options = ref<HomeworkOptions>({
  offerings: [],
  canManage: false,
  canSubmit: false,
  canReview: false,
});
const loading = ref(false);
const tasks = ref<HomeworkTask[]>([]);
const taskTotal = ref(0);
const taskPage = ref(1);
const taskPageSize = ref(20);
const taskKeyword = ref("");
const taskStatus = ref("");
const detailVisible = ref(false);
const activeTask = ref<HomeworkTask>();
const recipients = ref<HomeworkRecipient[]>([]);
const recipientTotal = ref(0);
const recipientPage = ref(1);
const recipientPageSize = ref(10);
const recipientKeyword = ref("");
const recipientStatus = ref("");
const sampledOnly = ref(false);
const createVisible = ref(false);
const creating = ref(false);
const lessonOptions = ref<HomeworkLesson[]>([]),
  lessonsLoading = ref(false),
  lessonsError = ref("");
let lessonRequest = 0;
const todayLessonDate = () =>
  new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
const createForm = reactive({
  teacherId: "",
  lessonDate: todayLessonDate(),
  lessonKey: "",
  offeringId: "",
  title: "",
  description: "",
  deadlineAt: "",
  correctionEnabled: true,
  correctionHours: 48,
});
const reviewVisible = ref(false);
const reviewing = ref(false);
const reviewRecipient = ref<HomeworkRecipient>();
const reviewForm = reactive({
  comment: "",
  scoreLevelCode: "",
  action: "review",
  deadlineAt: "",
});
const historyVisible = ref(false);
const historyData = ref<HomeworkHistory>({
  list: [],
  corrections: [],
  total: 0,
});
const historyRecipient = ref<HomeworkRecipient>();
const historyPage = ref(1);
const statisticsVisible = ref(false);
const statisticsGroup = ref<"task" | "class" | "course">("task");
const statisticsPage = ref(1);
const statisticsTotal = ref(0);
const statisticsRows = ref<HomeworkStatistic[]>([]);
const historyLoading = ref(false);
const historyError = ref("");
const statisticsLoading = ref(false);
const statisticsError = ref("");
let historyRequest = 0;
let statisticsRequest = 0;
async function loadStatistics() {
  const request = ++statisticsRequest;
  statisticsLoading.value = true;
  statisticsError.value = "";
  statisticsRows.value = [];
  statisticsTotal.value = 0;
  try {
    const result = await getHomeworkStatistics(
      statisticsGroup.value,
      statisticsPage.value,
    );
    if (request !== statisticsRequest) return;
    statisticsRows.value = result.data.list;
    statisticsTotal.value = result.data.total;
  } catch (error) {
    if (request === statisticsRequest)
      statisticsError.value = getHttpErrorMessage(
        error,
        "统计暂时未能加载，请重试",
      );
  } finally {
    if (request === statisticsRequest) statisticsLoading.value = false;
  }
}
async function openStatistics() {
  statisticsVisible.value = true;
  await loadStatistics();
}
async function loadHistory() {
  if (!historyRecipient.value) return;
  const request = ++historyRequest;
  historyLoading.value = true;
  historyError.value = "";
  historyData.value = { list: [], corrections: [], total: 0 };
  try {
    const result = await getHomeworkHistory(
      historyRecipient.value.id,
      historyPage.value,
    );
    if (request === historyRequest) historyData.value = result.data;
  } catch (error) {
    if (request === historyRequest)
      historyError.value = getHttpErrorMessage(
        error,
        "提交记录暂时未能加载，请重试",
      );
  } finally {
    if (request === historyRequest) historyLoading.value = false;
  }
}
async function openHistory(source: unknown) {
  const row = source as HomeworkRecipient;
  historyRecipient.value = row;
  historyPage.value = 1;
  historyVisible.value = true;
  await loadHistory();
}
const closingTask = ref(false);
async function closeCollection() {
  if (!activeTask.value || closingTask.value) return;
  const taskId = activeTask.value.id;
  try {
    await ElMessageBox.confirm(
      "关闭后将停止接收首次提交和订正重交，也不能再退回；已有附件、版本和批阅记录会保留。请先确认学生已完成提交。",
      "关闭作业收集",
      {
        confirmButtonClass: "app-button-warning",
        confirmButtonText: "确认关闭",
        cancelButtonText: "继续收集",
        type: "warning"
      },
    );
  } catch {
    return;
  }
  closingTask.value = true;
  try {
    await closeHomeworkTask(taskId);
    message("作业收集已关闭，历史记录已保留", { type: "success" });
    await refreshActiveTask();
    await loadTasks();
  } catch (error) {
    message(getHttpErrorMessage(error, "未能关闭作业收集，请稍后重试"), {
      type: "error",
    });
  } finally {
    closingTask.value = false;
  }
}
async function enableCorrections() {
  if (!activeTask.value) return;
  try {
    await ElMessageBox.confirm(
      "启用后允许首次迟交，并可逐次退回订正；原提交与批阅记录保留。",
      "启用订正流程",
      {
        confirmButtonClass: "app-button-success",
        confirmButtonText: "启用",
        cancelButtonText: "暂不启用"
      },
    );
  } catch {
    return;
  }
  try {
    await enableHomeworkCorrections(activeTask.value.id);
    message("订正流程已启用，可对最新提交退回订正", { type: "success" });
    await refreshActiveTask();
    await loadTasks();
  } catch (error) {
    message(getHttpErrorMessage(error, "未能启用订正流程，请重试"), {
      type: "error",
    });
  }
}
async function retryNotice(source: unknown) {
  const row = source as HomeworkRecipient;
  if (!row.correction) return;
  try {
    const result = await retryHomeworkNotice(row.correction.id);
    message(
      result.data.notice_pending
        ? "通知仍待登记，请检查账号及通知场景配置"
        : "通知已登记，投递状态请查看消息中心",
      { type: result.data.notice_pending ? "warning" : "success" },
    );
    await loadRecipients();
  } catch (error) {
    message(
      getHttpErrorMessage(error, "通知暂未登记，订正要求仍保留，可稍后重试"),
      { type: "error" },
    );
  }
}
watch(historyPage, () => {
  if (historyVisible.value) void loadHistory();
});
watch(historyVisible, (visible) => {
  if (!visible) {
    ++historyRequest;
    historyData.value = { list: [], corrections: [], total: 0 };
  }
});
watch(statisticsVisible, (visible) => {
  if (!visible) {
    ++statisticsRequest;
    statisticsRows.value = [];
  }
});
watch(statisticsPage, () => {
  if (statisticsVisible.value) void loadStatistics();
});
watch(statisticsGroup, () => {
  if (statisticsPage.value !== 1) statisticsPage.value = 1;
  else if (statisticsVisible.value) void loadStatistics();
});

function formatDateTime(value?: string | null) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(value));
}
function formatSize(bytes: number) {
  return bytes < 1024 * 1024
    ? `${(bytes / 1024).toFixed(1)} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
function statusType(status?: string | null) {
  if (status === "reviewed") return "success";
  if (status === "submitted") return "primary";
  if (status === "closed") return "info";
  return "warning";
}

async function loadTasks() {
  loading.value = true;
  try {
    const result = await listHomeworkTasks({
      page: taskPage.value,
      page_size: taskPageSize.value,
      keyword: taskKeyword.value || undefined,
      status_code: taskStatus.value || undefined,
    });
    tasks.value = result.data.list;
    taskTotal.value = result.data.total;
  } finally {
    loading.value = false;
  }
}
async function loadRecipients() {
  if (!activeTask.value) return;
  const result = await listHomeworkRecipients(activeTask.value.id, {
    page: recipientPage.value,
    page_size: recipientPageSize.value,
    keyword: recipientKeyword.value || undefined,
    status_code: recipientStatus.value || undefined,
    is_sampled: sampledOnly.value ? true : undefined,
  });
  recipients.value = result.data.list;
  recipientTotal.value = result.data.total;
}
async function refreshActiveTask() {
  if (!activeTask.value) return;
  activeTask.value = (await getHomeworkTask(activeTask.value.id)).data;
  await loadRecipients();
}
async function openTask(source: unknown) {
  const row = source as HomeworkTask;
  activeTask.value = (await getHomeworkTask(row.id)).data;
  recipientPage.value = 1;
  recipientKeyword.value = "";
  recipientStatus.value = "";
  sampledOnly.value = false;
  detailVisible.value = true;
  await loadRecipients();
}
function openCreate() {
  const deadline = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000);
  const pad = (part: number) => String(part).padStart(2, "0");
  Object.assign(createForm, {
    teacherId: "",
    offeringId: "",
    lessonDate: todayLessonDate(),
    lessonKey: "",
    title: "",
    description: "",
    correctionEnabled: true,
    correctionHours: 48,
    deadlineAt: `${deadline.getFullYear()}-${pad(deadline.getMonth() + 1)}-${pad(deadline.getDate())} 23:59:00`,
  });
  createVisible.value = true;
  void loadLessons();
}
async function loadLessons() {
  const request = ++lessonRequest;
  lessonOptions.value = [];
  createForm.lessonKey = "";
  createForm.offeringId = "";
  lessonsError.value = "";
  if (!createForm.lessonDate || (options.value.canSelectTeacher && !createForm.teacherId)) {
    lessonsLoading.value = false;
    return;
  }
  lessonsLoading.value = true;
  try {
    const { data } = await getHomeworkLessons(createForm.lessonDate, createForm.teacherId || undefined);
    if (request === lessonRequest) lessonOptions.value = data.list;
  } catch (e) {
    if (request === lessonRequest)
      lessonsError.value = getHttpErrorMessage(e, "课次加载失败，请重试");
  } finally {
    if (request === lessonRequest) lessonsLoading.value = false;
  }
}
function selectLesson(key: string) {
  createForm.offeringId =
    lessonOptions.value.find((row) => row.lessonKey === key)?.offeringId || "";
}
async function createTask() {
  if (creating.value) return;
  if (options.value.canSelectTeacher && !createForm.teacherId) {
    message("请选择教师", { type: "warning" });
    return;
  }
  if (
    !createForm.lessonKey ||
    !createForm.offeringId ||
    !createForm.title.trim() ||
    !createForm.description.trim() ||
    !createForm.deadlineAt
  ) {
    message("请选择已结束的课次，并填写标题、作业说明和截止时间", {
      type: "warning",
    });
    return;
  }
  creating.value = true;
  try {
    const result = await createHomeworkTask({
      ...(options.value.canSelectTeacher ? { teacher_id: createForm.teacherId } : {}),
      offering_id: createForm.offeringId,
      lesson_date: createForm.lessonDate,
      lesson_key: createForm.lessonKey,
      title: createForm.title.trim(),
      description: createForm.description.trim(),
      correction_enabled: createForm.correctionEnabled,
      correction_hours: createForm.correctionHours,
      deadline_at: new Date(createForm.deadlineAt).toISOString(),
    });
    createVisible.value = false;
    await loadTasks();
    await openTask(result.data);
    message("作业收集任务已发布", { type: "success" });
  } finally {
    creating.value = false;
  }
}
function openReview(source: unknown) {
  const row = source as HomeworkRecipient;
  reviewRecipient.value = row;
  Object.assign(reviewForm, {
    comment: row.submission?.comment || "",
    scoreLevelCode: row.submission?.scoreLevelCode || "",
    action: "review",
    deadlineAt: "",
  });
  reviewVisible.value = true;
}
async function confirmReview() {
  if (reviewing.value) return;
  if (!reviewRecipient.value?.submission || !reviewForm.comment.trim()) {
    message(
      reviewForm.action === "return"
        ? "请写明需要订正的内容，方便学生修改"
        : "请填写批语",
      { type: "warning" },
    );
    return;
  }
  reviewing.value = true;
  try {
    if (reviewForm.action === "return") {
      const result = await returnHomework(reviewRecipient.value.submission.id, {
        reason: reviewForm.comment.trim(),
        deadline_at: reviewForm.deadlineAt
          ? new Date(reviewForm.deadlineAt).toISOString()
          : undefined,
      });
      if (result.data.noticePending)
        message("已退回，通知待登记；可在订正信息处重试", { type: "warning" });
    } else {
      await reviewHomework(reviewRecipient.value.submission.id, {
        comment: reviewForm.comment.trim(),
        score_level_code: reviewForm.scoreLevelCode || undefined,
      });
    }
    reviewVisible.value = false;
    await loadTasks();
    await refreshActiveTask();
    message(reviewForm.action === "return" ? "已退回订正" : "批阅结果已保存", {
      type: "success",
    });
  } catch (error) {
    message(getHttpErrorMessage(error, "本次批阅未能完成，请核对提示后重试"), {
      type: "error",
    });
  } finally {
    reviewing.value = false;
  }
}
async function toggleSample(source: unknown) {
  const row = source as HomeworkRecipient;
  await setHomeworkSampled(row.id, !row.isSampled);
  await loadRecipients();
  message(row.isSampled ? "已取消抽查标记" : "已标记为抽查作业", {
    type: "success",
  });
}
async function openAttachment(item: {
  id: string;
  name: string;
  contentType: string;
}) {
  const blob = await downloadHomeworkAttachment(item.id);
  const url = URL.createObjectURL(blob);
  if (
    item.contentType.startsWith("image/") ||
    item.contentType === "application/pdf"
  ) {
    window.open(url, "_blank");
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } else {
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = item.name;
    anchor.click();
    URL.revokeObjectURL(url);
  }
}

watch([taskPage, taskPageSize, taskStatus], loadTasks);
watch(taskKeyword, () => {
  taskPage.value = 1;
});
watch(
  [recipientPage, recipientPageSize, recipientStatus, sampledOnly],
  loadRecipients,
);
onMounted(async () => {
  options.value = (await getHomeworkOptions()).data;
  await loadTasks();
});
function searchList() {
  taskPage.value = 1;
  return loadTasks();
}

function resetList() {
  taskKeyword.value = "";
  taskStatus.value = "";
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <div class="homework-page list-page list-presentation-container">
    <section class="list-section">
      <ReListHeading data-list-key="index-0">
        <template #title>作业收集与抽查</template>
      </ReListHeading>
      <section class="list-query-panel">
        <div class="toolbar list-filters">
          <el-input
            v-model="taskKeyword"
            clearable
            placeholder="请输入作业、课程或班级"
            style="width: 260px"
            @keyup.enter="searchList"
            @clear="loadTasks"
          />
          <el-select
            v-model="taskStatus"
            clearable
            placeholder="请选择状态"
            style="width: 140px"
          >
            <el-option label="收集中" value="published" />
            <el-option label="已截止" value="closed" />
          </el-select>
          <div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchList"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetList">重置</el-button>
          </div>
        </div>
        <ReListTable
          :list-heading="false"
          list-key="index-0"
          :list-refresh="loadTasks"
          v-loading="loading"
          :data="tasks"
          stripe
        >
          <el-table-column prop="title" label="作业任务" min-width="230">
            <template #default="{ row }">
              <strong>{{ row.title }}</strong>
              <small class="subtext"
                >{{ row.courseName }} · {{ row.className }}</small
              >
              <small v-if="row.lessonDate" class="subtext"
                >课次：{{ row.lessonDate }}
                {{ formatDateTime(row.lessonStartsAt) }}–{{
                  formatDateTime(row.lessonEndsAt)
                }}</small
              >
            </template>
          </el-table-column>
          <el-table-column prop="teacherName" label="教师" width="110" />
          <el-table-column prop="deadlineAt" label="截止时间" width="175">
            <template #default="{ row }">{{
              formatDateTime(row.deadlineAt)
            }}</template>
          </el-table-column>
          <el-table-column prop="statusLabel" label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="statusType(row.statusCode)">{{
                row.statusLabel
              }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="submittedCount" label="提交进度" width="190">
            <template #default="{ row }">
              <el-progress
                :percentage="
                  row.studentCount
                    ? Math.round((row.submittedCount / row.studentCount) * 100)
                    : 0
                "
              />
              <small
                >{{ row.submittedCount }}/{{ row.studentCount }}，已批阅
                {{ row.reviewedCount }}</small
              >
            </template>
          </el-table-column>
          <el-table-column label="操作" width="120" fixed="right">
            <template #default="{ row }">
              <el-button data-action="view" link type="primary" @click="openTask(row)">
                查看提交
              </el-button>
            </template>
          </el-table-column>

          <template #list-actions
            ><el-button
              data-action="neutral"
              v-if="options.canManage || options.canReview"
              @click="openStatistics"
              >作业统计</el-button
            >
            <el-button
              data-action="primary"
              v-if="options.canManage"
              type="primary"
              size="large"
              @click="openCreate"
            >
              发起作业收集
            </el-button></template
          >

          <template #list-pagination
            ><div class="pagination">
              <ReListPagination
                v-model:current-page="taskPage"
                v-model:page-size="taskPageSize"
                :total="taskTotal"
              /></div
          ></template>
        </ReListTable>
      </section>
    </section>

    <el-drawer
      v-model="detailVisible"
      :title="activeTask?.title || '作业任务'"
      size="78%"
      destroy-on-close
    >
      <template v-if="activeTask">
        <div class="task-summary">
          <div>
            <span>课程班级</span
            ><strong
              >{{ activeTask.courseName }} · {{ activeTask.className }}</strong
            >
          </div>
          <div>
            <span>任课教师</span><strong>{{ activeTask.teacherName }}</strong>
          </div>
          <div v-if="activeTask.lessonDate">
            <span>关联课次</span
            ><strong
              >{{ formatDateTime(activeTask.lessonStartsAt) }} 至
              {{ formatDateTime(activeTask.lessonEndsAt) }}</strong
            >
          </div>
          <div>
            <span>截止时间</span
            ><strong>{{ formatDateTime(activeTask.deadlineAt) }}</strong>
          </div>
          <div>
            <span>任务状态</span><strong>{{ activeTask.statusLabel }}</strong>
          </div>
        </div>
        <el-alert
          :title="activeTask.description || '暂无作业说明'"
          type="info"
          :closable="false"
          class="description-alert"
        />

        <el-alert
          v-if="activeTask.correctionEnabled"
          type="success"
          :closable="false"
          :title="`订正流程已启用：首次迟交 ${activeTask.lateFirstCount ?? 0}，待订正 ${activeTask.correctionPendingCount ?? 0}，订正完成 ${activeTask.correctionCompletedCount ?? 0}，逾期重交轮次 ${activeTask.overdueCorrectionRoundCount ?? 0}`"
        />
        <el-button
          data-action="success"
          v-else-if="options.canManage && !activeTask.isClosed"
          @click="enableCorrections"
          >为此任务启用订正流程</el-button
        >
        <el-button
          data-action="warning"
          v-if="options.canManage && !activeTask.isClosed"
          type="warning"
          plain
          :loading="closingTask"
          @click="closeCollection"
          >关闭作业收集</el-button
        >
        <el-alert
          v-if="activeTask.isClosed"
          type="info"
          :closable="false"
          title="作业收集已关闭：停止提交和退回，已有记录仍可查看。"
        />
        <div class="recipient-toolbar">
          <el-input
            v-model="recipientKeyword"
            clearable
            placeholder="查询姓名或学号"
            style="width: 220px"
            @keyup.enter="loadRecipients"
            @clear="loadRecipients"
          />
          <el-select
            v-model="recipientStatus"
            clearable
            placeholder="全部状态"
            style="width: 130px"
          >
            <el-option label="未提交" value="pending" />
            <el-option label="已提交" value="submitted" />
            <el-option label="已批阅" value="reviewed" />
          </el-select>
          <el-checkbox v-model="sampledOnly">只看抽查</el-checkbox>
          <el-button data-action="primary" @click="loadRecipients">查询</el-button>
        </div>
        <ReListTable
          list-key="index-1"
          :list-controls="false"
          :list-refresh="loadRecipients"
          :data="recipients"
          stripe
        >
          <el-table-column prop="studentName" label="学生" min-width="150">
            <template #default="{ row }">
              <strong>{{ row.studentName }}</strong>
              <small class="subtext">{{ row.studentNo }}</small>
            </template>
          </el-table-column>
          <el-table-column prop="statusLabel" label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="statusType(row.statusCode)">{{
                row.statusLabel
              }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="版本" width="100">
            <template #default="{ row }"
              ><el-button data-action="view" v-if="row.submission" link @click="openHistory(row)"
                >版本对照</el-button
              ></template
            >
          </el-table-column>
          <el-table-column prop="submission" label="提交时间" width="175">
            <template #default="{ row }">{{
              formatDateTime(row.submission?.submittedAt)
            }}</template>
          </el-table-column>
          <el-table-column label="作业附件" min-width="220">
            <template #default="{ row }">
              <div v-if="row.submission?.attachments.length" class="files">
                <el-button
                  data-action="view"
                  v-for="file in row.submission.attachments"
                  :key="file.id"
                  link
                  type="primary"
                  @click="openAttachment(file)"
                  >{{ file.name }}（{{ formatSize(file.fileSize) }}）</el-button
                >
              </div>
              <span v-else>—</span>
            </template>
          </el-table-column>
          <el-table-column prop="correction" label="订正" min-width="200">
            <template #default="{ row }">
              <el-tag v-if="row.isLateFirst" type="warning">首次迟交</el-tag>
              <template v-if="row.correction">
                <strong>第 {{ row.correction.roundNo }} 轮</strong>
                <div>{{ row.correction.reason }}</div>
                <small
                  >期限：{{ formatDateTime(row.correction.deadlineAt) }}</small
                >
                <el-tag v-if="row.correction.isOverdue" type="danger"
                  >订正逾期</el-tag
                >
                <el-button
                  data-action="primary"
                  v-if="options.canReview && row.correction.noticePending"
                  link
                  @click="retryNotice(row)"
                  >重试通知</el-button
                >
              </template>
            </template>
          </el-table-column>
          <el-table-column prop="submission" label="批阅结果" min-width="180">
            <template #default="{ row }">
              <template v-if="row.submission?.comment">
                <el-tag v-if="row.submission.scoreLevelCode" size="small">{{
                  row.submission.scoreLevelCode
                }}</el-tag>
                <p class="comment-text">{{ row.submission.comment }}</p>
              </template>
              <span v-else>—</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button
                data-action="edit"
                v-if="row.submission && options.canReview"
                link
                type="primary"
                @click="openReview(row)"
                >批阅</el-button
              >
              <el-button
                data-action="neutral"
                v-if="row.submission && options.canReview"
                link
                :type="row.isSampled ? 'warning' : 'info'"
                @click="toggleSample(row)"
                >{{ row.isSampled ? "取消抽查" : "标记抽查" }}</el-button
              >
            </template>
          </el-table-column>
        </ReListTable>
        <div class="pagination">
          <ReListPagination
            v-model:current-page="recipientPage"
            v-model:page-size="recipientPageSize"
            :total="recipientTotal"
          />
        </div>
      </template>
    </el-drawer>

    <el-dialog v-model="createVisible" title="发起作业收集" width="620px">
      <el-form label-position="top">
        <el-form-item v-if="options.canSelectTeacher" label="教师" required>
          <el-select v-model="createForm.teacherId" filterable clearable style="width: 100%"
            placeholder="请选择需要代发起的教师" @change="loadLessons">
            <el-option v-for="teacher in options.teachers" :key="teacher.value"
              :label="teacher.label" :value="teacher.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="上课日期" required
          ><el-date-picker
            v-model="createForm.lessonDate"
            value-format="YYYY-MM-DD"
            :disabled-date="
              (day) => day.toLocaleDateString('sv-SE') > todayLessonDate()
            "
            @change="loadLessons"
        /></el-form-item>
        <el-alert
          v-if="lessonsError"
          :title="lessonsError"
          type="error"
          :closable="false"
          ><el-button data-action="primary" link @click="loadLessons"
            >重新加载课次</el-button
          ></el-alert
        >
        <el-form-item label="已结束课次" required>
          <el-select
            v-model="createForm.lessonKey"
            :loading="lessonsLoading"
            :disabled="lessonsLoading || (options.canSelectTeacher && !createForm.teacherId)"
            placeholder="请选择已结束的具体课次"
            no-data-text="这一天没有已结束的课次，可选择其他日期"
            style="width: 100%"
            @change="selectLesson"
          >
            <el-option
              v-for="item in lessonOptions"
              :key="item.lessonKey"
              :label="item.label"
              :value="item.lessonKey"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="作业标题" required>
          <el-input
            v-model="createForm.title"
            maxlength="160"
            show-word-limit
          />
        </el-form-item>
        <el-form-item label="作业说明" required>
          <el-input
            v-model="createForm.description"
            type="textarea"
            :rows="5"
            maxlength="5000"
            show-word-limit
            placeholder="填写题目范围、完成要求、文件格式等"
          />
        </el-form-item>
        <el-form-item label="订正流程">
          <el-switch v-model="createForm.correctionEnabled" />
          <span>启用后允许首次迟交，教师可退回并设置独立订正期限</span>
        </el-form-item>
        <el-form-item v-if="createForm.correctionEnabled" label="默认订正小时">
          <el-input-number
            v-model="createForm.correctionHours"
            :min="1"
            :max="720"
          />
        </el-form-item>
        <el-form-item label="截止时间" required>
          <el-date-picker
            v-model="createForm.deadlineAt"
            type="datetime"
            value-format="YYYY-MM-DD HH:mm:ss"
            style="width: 100%"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="createVisible = false">取消</el-button>
        <el-button data-action="success" type="primary" :loading="creating" @click="createTask"
          >立即发布</el-button
        >
      </template>
    </el-dialog>

    <el-dialog v-model="reviewVisible" title="批阅学生作业" width="540px">
      <el-form label-position="top">
        <el-form-item label="评价等级">
          <el-select
            v-model="reviewForm.scoreLevelCode"
            clearable
            style="width: 100%"
          >
            <el-option label="优秀" value="优秀" />
            <el-option label="良好" value="良好" />
            <el-option label="合格" value="合格" />
            <el-option label="需改进" value="需改进" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="activeTask?.correctionEnabled" label="处理方式">
          <el-radio-group v-model="reviewForm.action"
            ><el-radio value="review">完成批阅</el-radio
            ><el-radio value="return" :disabled="!!activeTask?.isClosed"
              >退回订正</el-radio
            ></el-radio-group
          >
        </el-form-item>
        <el-form-item
          v-if="reviewForm.action === 'return'"
          label="订正截止时间"
        >
          <el-date-picker
            v-model="reviewForm.deadlineAt"
            type="datetime"
            value-format="YYYY-MM-DD HH:mm:ss"
            :placeholder="`留空按默认 ${activeTask?.correctionHours || 48} 小时`"
          />
        </el-form-item>
        <el-form-item label="教师批语" required>
          <el-input
            v-model="reviewForm.comment"
            type="textarea"
            :rows="5"
            maxlength="2000"
            show-word-limit
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="reviewVisible = false">取消</el-button>
        <el-button :data-action="reviewForm.action === 'return' ? 'warning' : 'primary'" type="primary" :loading="reviewing" @click="confirmReview">{{
          reviewForm.action === "return" ? "退回订正" : "保存批语"
        }}</el-button>
      </template>
    </el-dialog>
    <el-dialog
      v-model="historyVisible"
      title="提交版本与订正对照"
      width="min(850px, 94vw)"
    >
      <el-alert
        v-if="historyError"
        :title="historyError"
        type="error"
        :closable="false"
        show-icon
        ><el-button data-action="primary" link type="primary" @click="loadHistory"
          >重新加载</el-button
        ></el-alert
      >
      <el-empty
        v-else-if="!historyLoading && !historyData.list.length"
        description="这位学生还没有提交记录"
      />
      <div v-loading="historyLoading" class="version-grid">
        <el-card
          v-for="version in historyData.list"
          :key="version.id"
          shadow="never"
        >
          <strong
            >第 {{ version.versionNo }} 版 ·
            {{ formatDateTime(version.submittedAt) }}</strong
          >
          <p>{{ version.note || "无提交说明" }}</p>
          <p>
            批阅：{{ version.comment || "未批阅" }} {{ version.scoreLevelCode }}
          </p>
          <el-button
            data-action="view"
            v-for="file in version.attachments"
            :key="file.id"
            link
            @click="openAttachment(file)"
            >{{ file.name }}</el-button
          >
          <div
            v-for="correction in historyData.corrections.filter(
              (c) => c.submissionId === version.id,
            )"
            :key="correction.id"
          >
            <p>第 {{ correction.roundNo }} 轮退回：{{ correction.reason }}</p>
            <small>期限 {{ formatDateTime(correction.deadlineAt) }}</small>
          </div>
        </el-card>
      </div>
      <ReListPagination
        v-model:current-page="historyPage"
        :page-size="10"
        :total="historyData.total"
      />
    </el-dialog>
    <el-dialog v-model="statisticsVisible" title="作业完成情况" width="90%">
      <el-select v-model="statisticsGroup" style="width: 160px"
        ><el-option label="按任务" value="task" /><el-option
          label="按班级"
          value="class" /><el-option label="按课程" value="course"
      /></el-select>
      <p>
        应交人数以发布作业时的学生名单为准；同一位学生多次提交，已交人数只计一次。
      </p>
      <el-alert
        v-if="statisticsError"
        :title="statisticsError"
        type="error"
        :closable="false"
        show-icon
        ><el-button data-action="primary" link type="primary" @click="loadStatistics"
          >重新加载</el-button
        ></el-alert
      >
      <ReListTable
        list-key="index-2"
        :list-controls="false"
        :list-refresh="loadStatistics"
        v-loading="statisticsLoading"
        :data="statisticsRows"
        :empty-text="
          statisticsError ? '请先重新加载统计' : '当前范围暂无作业统计'
        "
      >
        <el-table-column prop="label" label="分组" min-width="160" />
        <el-table-column prop="expectedCount" label="应交" /><el-table-column
          prop="submittedCount"
          label="已交"
        />
        <el-table-column prop="pendingCount" label="未交" /><el-table-column
          prop="lateFirstCount"
          label="首次迟交"
        />
        <el-table-column
          prop="correctionPendingCount"
          label="待订正"
        /><el-table-column prop="correctionCompletedCount" label="订正完成" />
        <el-table-column
          prop="lateCorrectionCount"
          label="本轮订正逾期"
        /><el-table-column prop="sampledCount" label="已抽检" />
        <el-table-column prop="sampledReviewedCount" label="抽检已批阅" />
      </ReListTable>
      <ReListPagination
        v-model:current-page="statisticsPage"
        :page-size="20"
        :total="statisticsTotal"
      />
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<style scoped lang="scss">
.homework-page {
  min-height: 100%;
  padding-bottom: 24px;
  color: #172033;
}

.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 28px 36px;
  color: #fff;
  background: linear-gradient(120deg, #31553f, #31845b 58%, #69b985);
  border-radius: 18px;
  box-shadow: 0 16px 40px rgb(30 112 72 / 18%);
}

.hero span {
  font-size: 11px;
  letter-spacing: 2px;
  opacity: 0.72;
}

.hero h1 {
  margin: 8px 0;
  font-size: 30px;
}

.hero p {
  margin: 0;
  opacity: 0.82;
}

.content-card {
  margin-top: 16px;
}

.toolbar,
.recipient-toolbar {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 16px;
}

.subtext {
  display: block;
  margin-top: 5px;
  color: #8792a4;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.task-summary {
  display: grid;
  grid-template-columns: 2fr 1fr 1.4fr 1fr;
  gap: 10px;
  margin-bottom: 14px;
}

.task-summary > div {
  display: flex;
  flex-direction: column;
  padding: 13px 15px;
  background: #f5f8f6;
  border-radius: 10px;
}

.task-summary span {
  margin-bottom: 5px;
  font-size: 12px;
  color: #7b897f;
}

.description-alert {
  margin-bottom: 18px;
}

.files {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.comment-text {
  margin: 6px 0 0;
  line-height: 1.5;
}

@media (width <= 900px) {
  .task-summary {
    grid-template-columns: 1fr 1fr;
  }

  .toolbar,
  .recipient-toolbar {
    flex-wrap: wrap;
  }
}
</style>

<style scoped>
.version-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 16px;
  min-height: 100px;
}
</style>
