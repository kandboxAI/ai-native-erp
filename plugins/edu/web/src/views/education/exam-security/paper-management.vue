<script setup lang="ts">
import { useMenuView } from "@/utils/menuView";
import { useRoute } from "vue-router";
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import { useUserStoreHook } from "@/store/modules/user";
import PaperPreviewDialog from "@plugins/edu/web/src/views/education/exam-security/components/PaperPreviewDialog.vue";
import {
  downloadPaperDocument,
  printPaperDocument
} from "@plugins/edu/web/src/views/education/exam-security/document";
import type { PrintLayout } from "@plugins/edu/web/src/views/education/exam-security/document";
import { questionTypeOptions } from "@plugins/edu/web/src/views/education/exam-security/mock";
import { examSecurityState } from "@plugins/edu/web/src/views/education/exam-security/store";
import {
  changeExamPaperStatus,
  generateExamPaper,
  listExamPaperLogs,
  listExamPapers,
  recordExamPaperLog
} from "@plugins/edu/web/src/api/education";
import type {
  OperatorInfo,
  PaperTask,
  PaperTaskStatus,
  PaperVersion,
  SecurityAction
} from "@plugins/edu/web/src/views/education/exam-security/types";

defineOptions({ name: "EduExamPaperManagement" });

const userStore = useUserStoreHook();
const canAccessSensitive = computed(() =>
  userStore.roles.some(role => ["admin", "academic_office"].includes(role))
);
const operator = computed<OperatorInfo>(() => ({
  id: userStore.username || "academic_office",
  name: userStore.nickname || userStore.username || "教务密卷管理员",
  roleName: userStore.roles.includes("admin") ? "管理员" : "教务科"
}));

const activeTab = useMenuView("tasks", ["tasks","logs"]);
const isMenuPage = useRoute().meta.menuView != null;
const query = reactive({
  keyword: "",
  course: "",
  status: "" as PaperTaskStatus | ""
});
const detailVisible = ref(false);
const activeTask = ref<PaperTask | null>(null);
const previewVisible = ref(false);
const previewTask = ref<PaperTask | null>(null);
const previewPaper = ref<PaperVersion | null>(null);
const previewWithAnswer = ref(false);
const logKeyword = ref("");
const logAction = ref("");
const loading = ref(false);

async function loadData() {
  loading.value = true;
  try {
    const [tasks, logs] = await Promise.all([
      !isMenuPage || activeTab.value === "tasks" ? listExamPapers() : Promise.resolve({ data: [] }),
      !isMenuPage || activeTab.value === "logs" ? listExamPaperLogs() : Promise.resolve({ data: [] })
    ]);
    examSecurityState.tasks.splice(
      0,
      examSecurityState.tasks.length,
      ...(tasks.data || [])
    );
    examSecurityState.logs.splice(
      0,
      examSecurityState.logs.length,
      ...(logs.data || [])
    );
  } finally {
    loading.value = false;
  }
}

const statusMeta: Record<
  PaperTaskStatus,
  {
    label: string;
    type: "primary" | "success" | "warning" | "info" | "danger";
  }
> = {
  configuring: { label: "配置中", type: "info" },
  generating: { label: "生成中", type: "warning" },
  pending_confirm: { label: "待确认", type: "warning" },
  sealed: { label: "已密封", type: "success" },
  delivered: { label: "已交付", type: "success" },
  voided: { label: "已作废", type: "danger" }
};

const actionMeta: Record<
  SecurityAction,
  {
    label: string;
    tone: "primary" | "success" | "warning" | "info" | "danger";
  }
> = {
  generate: { label: "AI 组卷", tone: "primary" },
  regenerate: { label: "重新组卷", tone: "warning" },
  preview_paper: { label: "预览试卷", tone: "primary" },
  preview_answer: { label: "查看答案", tone: "danger" },
  download_paper: { label: "下载试卷", tone: "primary" },
  download_answer: { label: "下载答案", tone: "danger" },
  print_paper: { label: "打印试卷", tone: "primary" },
  print_answer: { label: "打印答案", tone: "danger" },
  seal: { label: "密封确认", tone: "success" },
  deliver: { label: "交付试卷", tone: "success" },
  void: { label: "作废任务", tone: "danger" }
};

const filteredTasks = computed(() => {
  const keyword = query.keyword.trim().toLowerCase();
  return examSecurityState.tasks.filter(item => {
    const matchesKeyword =
      !keyword ||
      [item.code, item.name, item.config.course, item.creatorName]
        .join(" ")
        .toLowerCase()
        .includes(keyword);
    return (
      matchesKeyword &&
      (!query.course || item.config.course === query.course) &&
      (!query.status || item.status === query.status)
    );
  });
});

const courseOptions = computed(() =>
  Array.from(new Set(examSecurityState.tasks.map(item => item.config.course)))
);

const filteredLogs = computed(() => {
  const keyword = logKeyword.value.trim().toLowerCase();
  return examSecurityState.logs.filter(item => {
    const matchesKeyword =
      !keyword ||
      [item.taskCode, item.operatorName, item.detail, item.ip]
        .join(" ")
        .toLowerCase()
        .includes(keyword);
    return (
      matchesKeyword && (!logAction.value || item.action === logAction.value)
    );
  });
});

const overview = computed(() => ({
  total: examSecurityState.tasks.length,
  pending: examSecurityState.tasks.filter(
    item => item.status === "pending_confirm"
  ).length,
  sealed: examSecurityState.tasks.filter(item => item.status === "sealed")
    .length,
  sensitive: examSecurityState.logs.filter(item =>
    [
      "preview_paper",
      "preview_answer",
      "download_paper",
      "download_answer",
      "print_paper",
      "print_answer"
    ].includes(item.action)
  ).length
}));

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

function statusLabel(status: PaperTaskStatus) {
  return statusMeta[status]?.label || status;
}

function typeLabel(type: string) {
  return questionTypeOptions.find(item => item.value === type)?.label || type;
}

function openDetail(task: any) {
  activeTask.value = task as PaperTask;
  detailVisible.value = true;
}

async function authorize(
  task: PaperTask,
  paper: PaperVersion,
  action: "preview" | "download",
  withAnswer: boolean
) {
  if (!canAccessSensitive.value) {
    message("当前角色无权访问完整试卷", { type: "error" });
    return false;
  }
  const target = withAnswer ? "答案与解析" : "完整试卷";
  const verb = action === "preview" ? "查看" : "下载";
  await ElMessageBox.confirm(
    `${verb}${paper.version}卷${target}属于敏感操作。继续操作将添加“${operator.value.name}”追踪水印并写入安全日志。`,
    "密卷访问二次确认",
    {
      type: withAnswer ? "error" : "warning",
      confirmButtonText: `确认${verb}`,
      cancelButtonText: "取消",
      distinguishCancelAndClose: true
    }
  );
  return true;
}

async function openPreview(
  task: PaperTask,
  paper: PaperVersion,
  withAnswer: boolean
) {
  if (!(await authorize(task, paper, "preview", withAnswer))) return;
  await recordExamPaperLog(task.id, {
    action: withAnswer ? "preview_answer" : "preview_paper",
    paper_version: paper.version
  });
  await loadData();
  previewTask.value = task;
  previewPaper.value = paper;
  previewWithAnswer.value = withAnswer;
  previewVisible.value = true;
}

async function downloadPaper(
  task: PaperTask,
  paper: PaperVersion,
  withAnswer: boolean
) {
  if (!(await authorize(task, paper, "download", withAnswer))) return;
  downloadPaperDocument(task, paper, withAnswer, operator.value);
  await recordExamPaperLog(task.id, {
    action: withAnswer ? "download_answer" : "download_paper",
    paper_version: paper.version
  });
  await loadData();
  message(`${paper.version}卷${withAnswer ? "答案与解析" : "试卷"}已下载`, {
    type: "success"
  });
}

function downloadFromPreview() {
  if (!previewTask.value || !previewPaper.value) return;
  downloadPaper(previewTask.value, previewPaper.value, previewWithAnswer.value);
}

async function printFromPreview(printLayout: PrintLayout) {
  if (!previewTask.value || !previewPaper.value) return;
  const opened = printPaperDocument(
    previewTask.value,
    previewPaper.value,
    previewWithAnswer.value,
    operator.value,
    printLayout
  );
  if (!opened) {
    message("打印窗口被浏览器拦截，请允许弹出窗口后重试", { type: "warning" });
    return;
  }
  await recordExamPaperLog(previewTask.value.id, {
    action: previewWithAnswer.value ? "print_answer" : "print_paper",
    paper_version: previewPaper.value.version
  });
  await loadData();
}

async function sealTask(task: any) {
  const failed = task.securityChecks.filter(item => !item.passed);
  if (failed.length) {
    message(`仍有 ${failed.length} 项安全检查未通过，不能密封`, {
      type: "error"
    });
    return;
  }
  await ElMessageBox.confirm(
    "密封后试卷将进入受控交付状态，重新组卷会作废当前全部版本。确认密封？",
    "密封确认",
    {
      confirmButtonClass: "app-button-success",
      type: "warning",
      confirmButtonText: "确认密封",
      cancelButtonText: "取消"
    }
  );
  await changeExamPaperStatus(task.id, "sealed");
  await loadData();
  message("试卷已密封", { type: "success" });
}

async function deliverTask(task: any) {
  await ElMessageBox.confirm(
    "确认已按考试保密流程完成线下或受控渠道交付？",
    "确认交付",
    {
      confirmButtonClass: "app-button-success",
      type: "warning",
      confirmButtonText: "确认交付",
      cancelButtonText: "取消"
    }
  );
  await changeExamPaperStatus(task.id, "delivered");
  await loadData();
  message("交付状态已记录", { type: "success" });
}

async function regenerate(task: any) {
  await ElMessageBox.confirm(
    "重新组卷会立即作废当前版本指纹并生成新的完整试卷，操作不可撤销。确认继续？",
    "重新组卷",
    {
      confirmButtonClass: "app-button-warning",
      type: "warning",
      confirmButtonText: "重新生成",
      cancelButtonText: "取消"
    }
  );
  const config = task.config;
  await generateExamPaper({
    name: `${task.name}（重新组卷）`,
    course_id: config.course_id,
    exam_type: config.examType,
    target_major: config.targetMajor || "",
    target_classes: config.targetClasses || [],
    duration: config.duration,
    total_score: config.totalScore,
    paper_count: config.paperCount,
    chapter_ids: config.chapters || [],
    difficulty_ratio: config.difficultyRatio || {},
    exclude_recent_count: config.excludeRecentCount || 0,
    min_author_count: config.minAuthorCount || 1,
    similarity_threshold: config.similarityThreshold || 90,
    blueprint: config.blueprint || []
  });
  await changeExamPaperStatus(task.id, "voided");
  await loadData();
  message("已生成新任务，原任务已作废", { type: "success" });
}

async function voidTask(task: any) {
  await ElMessageBox.confirm(
    "作废后任务不能恢复，已下载文件仍会保留在安全日志中。确认作废？",
    "作废任务",
    {
      confirmButtonClass: "app-button-danger",
      type: "error",
      confirmButtonText: "确认作废",
      cancelButtonText: "取消"
    }
  );
  await changeExamPaperStatus(task.id, "voided");
  await loadData();
  message("试卷任务已作废", { type: "success" });
}

onMounted(loadData);
function searchList() {
  return loadData();
}

function resetList() {
  Object.assign(query, { keyword: "", course: "", status: "" });
  return searchList();
}

function searchList1() {
  return loadData();
}

function resetList1() {
  logKeyword.value = "";
  logAction.value = "";
  return searchList1();
}
</script>

<template>
  <ReListPresentation>
  <div class="exam-page list-page list-presentation-container">
    <section class="list-section">
      <ReMenuViews v-model="activeTab" class="paper-tabs list-tabs">
        <el-tab-pane label="试卷任务" name="tasks" />
        <el-tab-pane
          :label="`安全操作日志（${examSecurityState.logs.length}）`"
          name="logs"
        />
      </ReMenuViews>

      <template v-if="activeTab === 'tasks'">
        <ReListHeading data-list-key="paper-management-0">
          <template #title>试卷任务</template>
          <template #default>
            <section>
              <div class="list-heading-metrics">
                <div>
                  <strong>{{ overview.total }}</strong>
                  <span>组卷任务</span>
                </div>
                <div>
                  <strong>{{ overview.pending }}</strong>
                  <span>待确认</span>
                </div>
                <div>
                  <strong>{{ overview.sealed }}</strong>
                  <span>已密封</span>
                </div>
                <div>
                  <strong>{{ overview.sensitive }}</strong>
                  <span>敏感访问</span>
                </div>
              </div>
            </section>
          </template>
        </ReListHeading>
        <section class="list-query-panel">
          <div class="toolbar list-filters">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入任务编号、名称、课程或创建人"
            />
            <el-select v-model="query.course" filterable clearable placeholder="请选择课程">
              <el-option
                v-for="item in courseOptions"
                :key="item"
                :label="item"
                :value="item"
              />
            </el-select>
            <el-select v-model="query.status" clearable placeholder="请选择状态">
              <el-option
                v-for="(meta, key) in statusMeta"
                :key="key"
                :label="meta.label"
                :value="key"
              />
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
            list-key="paper-management-0"
            list-local
            :list-refresh="loadData"
            v-loading="loading"
            :data="filteredTasks"
            stripe
            row-key="id"
          >
            <el-table-column prop="code" label="任务编号" width="155" />
            <el-table-column prop="name" label="试卷任务" min-width="290">
              <template #default="{ row }">
                <button class="task-link" @click="openDetail(row)">
                  {{ row.name }}
                </button>
                <small>{{ row.config.course }} · {{ row.config.examType }}</small>
              </template>
            </el-table-column>
            <el-table-column label="版本" width="110">
              <template #default="{ row }">
                <el-tag
                  v-for="paper in row.papers"
                  :key="paper.id"
                  size="small"
                  effect="plain"
                  class="version-tag"
                  >{{ paper.version }}卷</el-tag
                >
              </template>
            </el-table-column>
            <el-table-column prop="papers" label="题量 / 总分" width="120">
              <template #default="{ row }"
                >{{ row.papers[0]?.questions.length || 0 }} 题 /
                {{ row.config.totalScore }} 分</template
              >
            </el-table-column>
            <el-table-column prop="securityChecks" label="安全检查" width="125">
              <template #default="{ row }">
                <span
                  :class="
                    row.securityChecks.every((item) => item.passed)
                      ? 'safe'
                      : 'risk'
                  "
                >
                  {{ row.securityChecks.filter((item) => item.passed).length }}/{{
                    row.securityChecks.length
                  }}
                  通过
                </span>
              </template>
            </el-table-column>
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="statusMeta[row.status].type">{{
                  statusLabel(row.status)
                }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="creatorName" label="创建人" width="105" />
            <el-table-column prop="generatedAt" label="生成时间" width="175">
              <template #default="{ row }">{{
                formatDateTime(row.generatedAt)
              }}</template>
            </el-table-column>
            <el-table-column label="操作" width="245" fixed="right">
              <template #default="{ row }">
                <el-button data-action="view" link type="primary" @click="openDetail(row)"
                  >任务详情</el-button
                >
                <el-button
                  data-action="success"
                  v-if="row.status === 'pending_confirm'"
                  link
                  type="success"
                  @click="sealTask(row)"
                  >密封</el-button
                >
                <el-button
                  data-action="success"
                  v-if="row.status === 'sealed'"
                  link
                  type="success"
                  @click="deliverTask(row)"
                  >交付</el-button
                >
                <el-button
                  data-action="warning"
                  v-if="!['voided', 'delivered'].includes(row.status)"
                  link
                  type="warning"
                  @click="regenerate(row)"
                  >重新组卷</el-button
                >
                <el-button
                  data-action="danger"
                  v-if="row.status !== 'voided'"
                  link
                  type="danger"
                  @click="voidTask(row)"
                  >作废</el-button
                >
              </template>
            </el-table-column>

          </ReListTable>
        </section>
        <el-empty
          v-if="!filteredTasks.length"
          description="暂无符合条件的试卷任务"
        />
      </template>

      <template v-else>
        <ReListHeading data-list-key="paper-management-1">
          <template #title>安全操作日志</template>
          <template #default>
            <section>
              <div class="list-heading-metrics">
                <div>
                  <strong>{{ overview.total }}</strong>
                  <span>组卷任务</span>
                </div>
                <div>
                  <strong>{{ overview.pending }}</strong>
                  <span>待确认</span>
                </div>
                <div>
                  <strong>{{ overview.sealed }}</strong>
                  <span>已密封</span>
                </div>
                <div>
                  <strong>{{ overview.sensitive }}</strong>
                  <span>敏感访问</span>
                </div>
              </div>
            </section>
          </template>
        </ReListHeading>
        <section class="list-query-panel">
          <div class="toolbar list-filters">
            <el-input
              v-model="logKeyword"
              clearable
              placeholder="请输入任务编号、操作人、IP 或详情"
            />
            <el-select v-model="logAction" clearable placeholder="请选择操作">
              <el-option
                v-for="(meta, key) in actionMeta"
                :key="key"
                :label="meta.label"
                :value="key"
              />
            </el-select>
            <div class="log-hint">日志仅追加，不支持修改或删除</div>
          <div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchList1"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetList1">重置</el-button>
          </div>
</div>
          <ReListTable
            :list-heading="false"
            list-key="paper-management-1"
            list-local
            :list-refresh="loadData"
            :data="filteredLogs"
            stripe
            row-key="id"
          >
            <el-table-column label="操作时间" width="175">
              <template #default="{ row }">{{
                formatDateTime(row.operatedAt)
              }}</template>
            </el-table-column>
            <el-table-column prop="taskCode" label="任务编号" width="155" />
            <el-table-column label="敏感操作" width="115">
              <template #default="{ row }"
                ><el-tag :type="actionMeta[row.action].tone" effect="plain">{{
                  actionMeta[row.action].label
                }}</el-tag></template
              >
            </el-table-column>
            <el-table-column prop="paperVersion" label="试卷版本" width="90">
              <template #default="{ row }">{{
                row.paperVersion || "全部"
              }}</template>
            </el-table-column>
            <el-table-column label="操作人员" width="145">
              <template #default="{ row }"
                ><div>{{ row.operatorName }}</div>
                <small>{{ row.roleName }}</small></template
              >
            </el-table-column>
            <el-table-column prop="ip" label="来源 IP" width="120" />
            <el-table-column
              prop="detail"
              label="操作详情"
              min-width="320"
              show-overflow-tooltip
            />
            <el-table-column prop="result" label="结果" width="85">
              <template #default="{ row }"
                ><el-tag
                  :type="row.result === 'success' ? 'success' : 'warning'"
                  >{{ row.result === "success" ? "成功" : "警告" }}</el-tag
                ></template
              >
            </el-table-column>

          </ReListTable>
        </section>
      </template>
    </section>

    <el-drawer
      v-model="detailVisible"
      title="试卷任务详情"
      size="760px"
      destroy-on-close
    >
      <template v-if="activeTask">
        <div class="task-title">
          <div>
            <span>{{ activeTask.code }}</span>
            <h2>{{ activeTask.name }}</h2>
          </div>
          <el-tag :type="statusMeta[activeTask.status].type" size="large">{{
            statusLabel(activeTask.status)
          }}</el-tag>
        </div>

        <el-descriptions :column="3" border class="mb-4">
          <el-descriptions-item label="课程">{{
            activeTask.config.course
          }}</el-descriptions-item>
          <el-descriptions-item label="考试类型">{{
            activeTask.config.examType
          }}</el-descriptions-item>
          <el-descriptions-item label="时长"
            >{{ activeTask.config.duration }} 分钟</el-descriptions-item
          >
          <el-descriptions-item label="总分"
            >{{ activeTask.config.totalScore }} 分</el-descriptions-item
          >
          <el-descriptions-item label="生成轮次"
            >第 {{ activeTask.generationRound }} 次</el-descriptions-item
          >
          <el-descriptions-item label="创建人">{{
            activeTask.creatorName
          }}</el-descriptions-item>
        </el-descriptions>

        <section class="drawer-section">
          <div class="section-title">
            <b>试卷版本</b><span>完整预览、答案和下载均单独留痕</span>
          </div>
          <div class="paper-list">
            <article v-for="paper in activeTask.papers" :key="paper.id">
              <div class="version-cover">{{ paper.version }}</div>
              <div class="paper-info">
                <b>{{ paper.title }}</b
                ><span
                  >{{ paper.questions.length }} 题 ·
                  {{ paper.totalScore }} 分</span
                ><small>{{ paper.fingerprint }}</small>
              </div>
              <div class="paper-actions">
                <el-button
                  data-action="view"
                  size="small"
                  type="primary"
                  plain
                  @click="openPreview(activeTask, paper, false)"
                  >预览试卷</el-button
                >
                <el-button
                  data-action="view"
                  size="small"
                  type="danger"
                  plain
                  @click="openPreview(activeTask, paper, true)"
                  >答案解析</el-button
                >
                <el-dropdown trigger="click">
                  <el-button data-action="export" size="small"
                    >下载<small class="arrow">⌄</small></el-button
                  >
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item
                        data-action="export"
                        @click="downloadPaper(activeTask, paper, false)"
                        >下载试卷 .doc</el-dropdown-item
                      >
                      <el-dropdown-item
                        data-action="export"
                        divided
                        @click="downloadPaper(activeTask, paper, true)"
                        >下载答案 .doc</el-dropdown-item
                      >
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </div>
            </article>
          </div>
        </section>

        <section class="drawer-section">
          <div class="section-title">
            <b>题型蓝图</b><span>各版本保持相同结构</span>
          </div>
          <div class="blueprint-grid">
            <div v-for="item in activeTask.config.blueprint" :key="item.type">
              <span>{{ typeLabel(item.type) }}</span
              ><b>{{ item.count }} 题 × {{ item.score }} 分</b>
            </div>
          </div>
        </section>

        <section class="drawer-section">
          <div class="section-title">
            <b>安全检测</b><span>生成后自动执行</span>
          </div>
          <div class="security-checks">
            <div
              v-for="check in activeTask.securityChecks"
              :key="check.key"
              :class="{ failed: !check.passed }"
            >
              <span class="check-icon">{{ check.passed ? "✓" : "!" }}</span>
              <div>
                <b>{{ check.name }}</b
                ><small>{{ check.value }}</small>
                <p>{{ check.detail }}</p>
              </div>
            </div>
          </div>
        </section>
      </template>
    </el-drawer>

    <PaperPreviewDialog
      v-model="previewVisible"
      :task="previewTask"
      :paper="previewPaper"
      :with-answer="previewWithAnswer"
      :operator="operator"
      @download="downloadFromPreview"
      @print="printFromPreview"
    />
  </div>

  </ReListPresentation>
</template>

<style scoped>
.exam-page {
  padding: 20px;
}

.paper-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 24px 28px;
  margin-bottom: 16px;
  color: #fff;
  background: linear-gradient(115deg, #172554, #1e3a8a 58%, #1d4ed8);
  border-radius: 14px;
  box-shadow: 0 14px 34px rgb(30 58 138 / 18%);
}

.paper-hero h1 {
  margin: 4px 0 6px;
  font-size: 26px;
}

.paper-hero p {
  margin: 0;
  color: rgb(255 255 255 / 73%);
}

.eyebrow {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 2px;
  opacity: 0.7;
}

.hero-stats {
  display: grid;
  grid-template-columns: repeat(4, 90px);
  border: 1px solid rgb(255 255 255 / 19%);
  border-radius: 10px;
}

.hero-stats div {
  padding: 9px 12px;
  text-align: center;
  border-right: 1px solid rgb(255 255 255 / 16%);
}

.hero-stats div:last-child {
  border-right: 0;
}

.hero-stats strong,
.hero-stats span {
  display: block;
}

.hero-stats strong {
  font-size: 23px;
}

.hero-stats span {
  font-size: 11px;
  color: rgb(255 255 255 / 64%);
}

.content-card {
  border-radius: 12px;
}

.paper-tabs {
  margin-top: -8px;
}

.toolbar {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 15px;
}

.toolbar :deep(.el-input) {
  width: 280px;
}

.toolbar :deep(.el-select) {
  width: 160px;
}

.log-hint {
  flex: 1;
  font-size: 12px;
  color: #94a3b8;
  text-align: right;
}

.task-link {
  display: block;
  max-width: 100%;
  padding: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 600;
  color: #1e3a8a;
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: 0;
}

.task-link:hover {
  color: var(--el-color-primary);
}

.task-link + small {
  display: block;
  margin-top: 3px;
  color: #94a3b8;
}

.version-tag {
  margin-right: 4px;
}

.safe {
  color: #059669;
}

.risk {
  color: #dc2626;
}

.task-title {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 16px;
}

.task-title span {
  font-family: monospace;
  color: #64748b;
}

.task-title h2 {
  margin: 4px 0 0;
  font-size: 21px;
  color: #0f172a;
}

.drawer-section {
  margin-top: 20px;
}

.section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 9px;
  margin-bottom: 10px;
  border-bottom: 1px solid #e2e8f0;
}

.section-title span {
  font-size: 12px;
  color: #94a3b8;
}

.paper-list {
  display: grid;
  gap: 10px;
}

.paper-list article {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 13px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
}

.version-cover {
  display: grid;
  flex: 0 0 38px;
  place-items: center;
  width: 38px;
  height: 48px;
  font-size: 21px;
  font-weight: 700;
  color: #fff;
  background: #1d4ed8;
  border-radius: 5px;
}

.paper-info {
  flex: 1;
  min-width: 0;
}

.paper-info b,
.paper-info span,
.paper-info small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.paper-info span,
.paper-info small {
  font-size: 12px;
  color: #64748b;
}

.paper-info small {
  margin-top: 3px;
  font-family: monospace;
}

.paper-actions {
  display: flex;
  gap: 6px;
  align-items: center;
}

.arrow {
  margin-left: 4px;
}

.blueprint-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}

.blueprint-grid > div {
  padding: 9px 11px;
  background: #f8fafc;
  border-radius: 7px;
}

.blueprint-grid span,
.blueprint-grid b {
  display: block;
}

.blueprint-grid span {
  font-size: 12px;
  color: #64748b;
}

.blueprint-grid b {
  margin-top: 2px;
  font-size: 13px;
  color: #334155;
}

.security-checks {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 9px;
}

.security-checks > div {
  display: flex;
  gap: 9px;
  padding: 11px;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  border-radius: 8px;
}

.security-checks > div.failed {
  background: #fff7ed;
  border-color: #fed7aa;
}

.check-icon {
  display: grid;
  flex: 0 0 25px;
  place-items: center;
  width: 25px;
  height: 25px;
  font-weight: 700;
  color: #fff;
  background: #10b981;
  border-radius: 50%;
}

.failed .check-icon {
  background: #f97316;
}

.security-checks b,
.security-checks small {
  display: block;
}

.security-checks small {
  color: #059669;
}

.security-checks p {
  margin: 4px 0 0;
  font-size: 11px;
  line-height: 1.5;
  color: #64748b;
}

@media (width <= 1100px) {
  .paper-hero {
    align-items: flex-start;
  }

  .hero-stats {
    grid-template-columns: repeat(2, 90px);
  }

  .hero-stats div:nth-child(2) {
    border-right: 0;
  }
}
</style>
