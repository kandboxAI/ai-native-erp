<script setup lang="ts">
import { getHttpErrorMessage } from "@/utils/http/index";
import { computed, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { message } from "@/utils/message";
import { useUserStoreHook } from "@/store/modules/user";
import {
  difficultyOptions,
  questionTypeOptions
} from "@plugins/edu/web/src/views/education/exam-security/mock";
import { createPaperConfig } from "@plugins/edu/web/src/views/education/exam-security/store";
import {
  generateExamPaper,
  getCourseChapters,
  getQuestionBankOptions,
  listQuestionBank,
  type QuestionBankRow
} from "@plugins/edu/web/src/api/education";
import type {
  OperatorInfo,
  PaperGenerateConfig,
  PaperTask,
  QuestionDifficulty,
  QuestionType
} from "@plugins/edu/web/src/views/education/exam-security/types";

defineOptions({ name: "EduAiPaperGenerate" });

const router = useRouter();
const userStore = useUserStoreHook();
const operator = computed<OperatorInfo>(() => ({
  id: userStore.username || "academic_office",
  name: userStore.nickname || userStore.username || "教务组卷员",
  roleName: userStore.roles.includes("admin") ? "管理员" : "教务科"
}));

const config = reactive<PaperGenerateConfig>(createPaperConfig());
const generating = ref(false);
const approvedQuestions = ref<(QuestionBankRow & { recentExamRound?: number })[]>([]);
const poolLoading = ref(false);
const poolError = ref("");
let poolSequence = 0;
const progress = ref(0);
const progressText = ref("等待开始");
const errors = ref<string[]>([]);
const resultTask = ref<PaperTask | null>(null);
const courseConfigs = ref<
  {
    name: string;
    value: string;
    major: string;
    classes: string[];
    chapters: { name: string; value: string }[];
  }[]
>([]);

const courseConfig = computed(
  () =>
    courseConfigs.value.find(item => item.value === config.course) || {
      name: "",
      value: "",
      major: "",
      classes: [],
      chapters: []
    }
);
const blueprintTotal = computed(() =>
  config.blueprint.reduce((sum, item) => sum + item.count * item.score, 0)
);
const questionTotal = computed(() =>
  config.blueprint.reduce((sum, item) => sum + item.count, 0)
);
const difficultyTotal = computed(() =>
  Object.values(config.difficultyRatio).reduce((sum, item) => sum + item, 0)
);

const approvedPool = computed(() =>
  approvedQuestions.value.filter(
    item =>
      item.status === "approved" &&
      item.course_id === config.course
  )
);
const eligiblePool = computed(() =>
  approvedPool.value.filter(item => {
    const recent =
      config.excludeRecentCount > 0 &&
      (item.recentExamRound || 0) > 0 &&
      item.recentExamRound <= config.excludeRecentCount;
    return (
      (!config.chapters.length || config.chapters.includes(item.chapter_id)) &&
      (item.similarityRisk || 0) <= config.similarityThreshold &&
      !recent
    );
  })
);
const availabilityRows = computed(() =>
  config.blueprint.map(rule => {
    const base = approvedPool.value.filter(item => item.type === rule.type);
    const eligible = eligiblePool.value.filter(item => item.type === rule.type);
    const required = rule.count * config.paperCount;
    return {
      type: rule.type,
      label: typeLabel(rule.type),
      required,
      available: eligible.length,
      total: base.length,
      enough: eligible.length >= required
    };
  })
);
const poolReady = computed(() =>
  !!config.course && !poolLoading.value && !poolError.value &&
  availabilityRows.value.every(item => item.enough)
);
const eligibleAuthors = computed(
  () =>
    new Set(
      eligiblePool.value
        .filter(item => config.blueprint.some(rule => rule.type === item.type && rule.count > 0))
        .map(item => item.authorId)
    ).size
);
const activeStep = computed(() =>
  resultTask.value ? 2 : generating.value ? 1 : 0
);

function typeLabel(type: QuestionType) {
  return questionTypeOptions.find(item => item.value === type)?.label || type;
}

function difficultyLabel(type: QuestionDifficulty) {
  return difficultyOptions.find(item => item.value === type)?.label || type;
}

async function loadApprovedPool(courseId: string) {
  const request = ++poolSequence;
  approvedQuestions.value = [];
  poolError.value = "";
  poolLoading.value = false;
  if (!courseId) return;
  poolLoading.value = true;
  try {
    const firstPage = await listQuestionBank({
      page: 1,
      page_size: 100,
      course_id: courseId,
      status_code: "approved"
    });
    const total = firstPage.data?.total || 0;
    const remainingPages = Math.max(0, Math.ceil(total / 100) - 1);
    const remainingResults = remainingPages
      ? await Promise.all(
          Array.from({ length: remainingPages }, (_, index) =>
            listQuestionBank({
              page: index + 2,
              page_size: 100,
              course_id: courseId,
              status_code: "approved"
            })
          )
        )
      : [];
    const rows = [
      ...(firstPage.data?.list || []),
      ...remainingResults.flatMap(result => result.data?.list || [])
    ];
    if (request === poolSequence && courseId === config.course) {
      approvedQuestions.value = rows;
    }
  } catch (error) {
    if (request === poolSequence) {
      poolError.value = getHttpErrorMessage(error, "题库加载失败，请重新选择课程后重试");
    }
  } finally {
    if (request === poolSequence) poolLoading.value = false;
  }
}

async function onCourseChange() {
  const current = courseConfig.value;
  config.targetMajor = current.major;
  config.targetClasses = [...current.classes];
  config.chapters = [];
  config.name = `2026 年秋季 ${current.name}期中考试`;
  errors.value = [];
  resultTask.value = null;
  await loadApprovedPool(config.course);
}

async function resetConfig() {
  const courseId = courseConfig.value.value || courseConfigs.value[0]?.value || "";
  Object.assign(config, createPaperConfig());
  config.course = courseId;
  await onCourseChange();
  errors.value = [];
  resultTask.value = null;
  progress.value = 0;
  progressText.value = "等待开始";
}

function updateDifficulty(key: QuestionDifficulty, value: number | undefined) {
  config.difficultyRatio[key] = Number(value || 0);
}

async function wait(ms: number) {
  await new Promise(resolve => window.setTimeout(resolve, ms));
}

async function startGenerate() {
  if (generating.value) return;
  errors.value = [];
  resultTask.value = null;
  if (!config.name.trim() || !config.course) {
    message("请填写试卷名称并选择课程", { type: "warning" });
    return;
  }
  if (poolLoading.value || poolError.value || !poolReady.value) {
    message(poolError.value || (poolLoading.value ? "正在加载题库，请稍后再试" : "当前题量不足，请调整章节范围、生成份数或补充审核入库试题"), { type: "warning" });
    return;
  }
  generating.value = true;
  const phases = [
    { value: 14, text: "读取审核通过的题库数据" },
    { value: 32, text: "校验题型、总分与章节覆盖规则" },
    { value: 55, text: "按难度和出题教师分散度随机抽题" },
    { value: 76, text: `生成 ${config.paperCount} 套独立试卷版本` },
    { value: 91, text: "执行相似度与多卷差异安全检查" }
  ];
  for (const phase of phases) {
    progress.value = phase.value;
    progressText.value = phase.text;
    await wait(260);
  }
  try {
    const response = await generateExamPaper({
      name: config.name,
      course_id: config.course,
      exam_type: config.examType,
      target_major: config.targetMajor,
      target_classes: config.targetClasses,
      duration: config.duration,
      total_score: config.totalScore,
      paper_count: config.paperCount,
      chapter_ids: config.chapters,
      difficulty_ratio: config.difficultyRatio,
      exclude_recent_count: config.excludeRecentCount,
      min_author_count: config.minAuthorCount,
      similarity_threshold: config.similarityThreshold,
      blueprint: config.blueprint
    });
    const result = { task: response.data as PaperTask, errors: [] as string[] };
    progress.value = 100;
    progressText.value = "组卷完成，完整数据已写入密卷任务";
    resultTask.value = result.task || null;
    generating.value = false;
    message(`已生成 ${result.task?.papers.length || 0} 套试卷`, {
      type: "success"
    });
  } catch (error: any) {
    errors.value = [getHttpErrorMessage(error, "组卷失败，请检查题库数量与组卷规则")];
    progress.value = 100;
    progressText.value = "规则校验未通过，请调整配置";
    generating.value = false;
    message("组卷规则存在冲突，已返回缺题明细", { type: "warning" });
  }
}

function goToPapers() {
  router.push("/education/exam-security/papers");
}

onMounted(async () => {
  const options = await getQuestionBankOptions();
  courseConfigs.value = await Promise.all(
    (options.data?.courses || []).map(async item => {
      const chapters = await getCourseChapters(item.value);
      return {
        name: item.label,
        value: item.value,
        major: "",
        classes: [],
        chapters: (chapters.data || [])
          .filter(row => row.is_active)
          .map(row => ({
            name: row.chapter_name,
            value: row.id
          }))
      };
    })
  );
  if (courseConfigs.value.length) {
    config.course = courseConfigs.value[0].value;
    await onCourseChange();
  }
});
</script>

<template>
  <ReListPresentation>
  <div class="exam-page list-presentation-container">
    <ReListHeading title="AI 智能组卷">
      <template #actions><el-tag>全题库随机 · 全程留痕</el-tag></template>
    </ReListHeading>

    <el-card shadow="never" class="steps-card">
      <el-steps :active="activeStep" align-center finish-status="success">
        <el-step title="配置组卷规则" description="考试范围、题型、难度" />
        <el-step title="AI 随机组卷" description="抽题、校验、多卷生成" />
        <el-step title="安全确认" description="查看摘要并进入密卷管理" />
      </el-steps>
    </el-card>

    <div class="workspace-grid">
      <div class="config-column">
        <el-card shadow="never" class="panel-card">
          <template #header
            ><div class="panel-title">
              <b>1. 考试信息</b><span>定义试卷使用场景</span>
            </div></template
          >
          <el-form :model="config" label-width="92px">
            <el-form-item label="试卷名称" required>
              <el-input v-model="config.name" maxlength="60" show-word-limit />
            </el-form-item>
            <el-row :gutter="16">
              <el-col :span="12">
                <el-form-item label="课程" required>
                  <el-select
                    v-model="config.course" filterable
                    class="w-full"
                    @change="onCourseChange"
                  >
                    <el-option
                      v-for="item in courseConfigs"
                      :key="item.value"
                      :label="item.name"
                      :value="item.value"
                    />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="考试类型">
                  <el-select v-model="config.examType" class="w-full">
                    <el-option label="单元测验" value="单元测验" />
                    <el-option label="期中考试" value="期中考试" />
                    <el-option label="期末考试" value="期末考试" />
                    <el-option label="补考" value="补考" />
                  </el-select>
                </el-form-item>
              </el-col>
            </el-row>
            <el-row :gutter="16">
              <el-col :span="8"
                ><el-form-item label="考试时长"
                  ><el-input-number
                    v-model="config.duration"
                    :min="30"
                    :max="240"
                    class="w-full"
                  /><small class="input-suffix">分钟</small></el-form-item
                ></el-col
              >
              <el-col :span="8"
                ><el-form-item label="试卷总分"
                  ><el-input-number
                    v-model="config.totalScore"
                    :min="20"
                    :max="200"
                    class="w-full"
                  /><small class="input-suffix">分</small></el-form-item
                ></el-col
              >
              <el-col :span="8"
                ><el-form-item label="生成份数"
                  ><el-segmented
                    v-model="config.paperCount"
                    :options="[1, 2, 3]" /></el-form-item
              ></el-col>
            </el-row>
          </el-form>
        </el-card>

        <el-card shadow="never" class="panel-card list-section">
          <template #header
            ><div class="panel-title">
              <b>2. 题型蓝图</b
              ><span>题数 × 单题分值 = {{ blueprintTotal }} 分</span>
            </div></template
          >
          <ReListTable
            list-key="paper-generate-0"
            :list-controls="false"
            :data="config.blueprint"
            border
            size="small"
          >
            <el-table-column prop="type" label="题型" min-width="130">
              <template #default="{ row }"
                ><b>{{ typeLabel(row.type) }}</b></template
              >
            </el-table-column>
            <el-table-column label="题数" min-width="145">
              <template #default="{ row }"
                ><el-input-number
                  v-model="row.count"
                  :min="0"
                  :max="20"
                  size="small"
              /></template>
            </el-table-column>
            <el-table-column label="单题分值" min-width="145">
              <template #default="{ row }"
                ><el-input-number
                  v-model="row.score"
                  :min="1"
                  :max="50"
                  size="small"
              /></template>
            </el-table-column>
            <el-table-column prop="count" label="小计" width="90">
              <template #default="{ row }"
                ><strong>{{ row.count * row.score }} 分</strong></template
              >
            </el-table-column>
            <el-table-column prop="type" label="可用 / 需要" width="120">
              <template #default="{ row }">
                <span
                  :class="
                    availabilityRows.find((item) => item.type === row.type)
                      ?.enough
                      ? 'ok'
                      : 'danger-text'
                  "
                >
                  {{
                    availabilityRows.find((item) => item.type === row.type)
                      ?.available || 0
                  }}
                  / {{ row.count * config.paperCount }}
                </span>
              </template>
            </el-table-column>
          </ReListTable>
          <el-alert
            v-if="blueprintTotal !== config.totalScore"
            class="mt-3"
            type="error"
            :closable="false"
            show-icon
            :title="`题型蓝图合计 ${blueprintTotal} 分，与试卷总分 ${config.totalScore} 分不一致`"
          />
        </el-card>

        <el-card shadow="never" class="panel-card">
          <template #header
            ><div class="panel-title">
              <b>3. 范围与安全规则</b
              ><span>降低重复、集中出题与相似题风险</span>
            </div></template
          >
          <el-form :model="config" label-width="118px">
            <el-form-item label="章节范围">
              <small class="input-suffix">不勾选时使用全部章节，包含未分章节的试题。</small>
              <el-checkbox-group
                v-model="config.chapters"
                class="chapter-group"
              >
                <el-checkbox
                  v-for="item in courseConfig.chapters"
                  :key="item.value"
                  :value="item.value"
                  >{{ item.name }}</el-checkbox
                >
              </el-checkbox-group>
            </el-form-item>
            <el-form-item label="难度比例">
              <div class="difficulty-grid">
                <label v-for="item in difficultyOptions" :key="item.value">
                  <span>{{ item.label }}</span>
                  <el-input-number
                    :model-value="config.difficultyRatio[item.value]"
                    :min="0"
                    :max="100"
                    size="small"
                    @update:model-value="updateDifficulty(item.value, $event)"
                  />
                  <small>%</small>
                </label>
                <el-tag :type="difficultyTotal === 100 ? 'success' : 'danger'"
                  >合计 {{ difficultyTotal }}%</el-tag
                >
              </div>
            </el-form-item>
            <el-row :gutter="16">
              <el-col :span="8"
                ><el-form-item label="排除最近使用"
                  ><el-input-number
                    v-model="config.excludeRecentCount"
                    :min="0"
                    :max="5"
                  /><small class="input-suffix">次考试</small></el-form-item
                ></el-col
              >
              <el-col :span="8"
                ><el-form-item label="最低出题教师"
                  ><el-input-number
                    v-model="config.minAuthorCount"
                    :min="1"
                    :max="12"
                  /><small class="input-suffix">人</small></el-form-item
                ></el-col
              >
              <el-col :span="8"
                ><el-form-item label="相似度上限"
                  ><el-input-number
                    v-model="config.similarityThreshold"
                    :min="50"
                    :max="100"
                  /><small class="input-suffix">%</small></el-form-item
                ></el-col
              >
            </el-row>
          </el-form>
        </el-card>
      </div>

      <aside class="summary-column">
        <el-card v-loading="poolLoading" shadow="never" class="pool-card">
          <template #header
            ><div class="panel-title">
              <b>组卷池实时检查</b><span>{{ courseConfig.name }}</span>
            </div></template
          >
          <div class="pool-overview">
            <div>
              <strong>{{ approvedPool.length }}</strong
              ><span>审核入库</span>
            </div>
            <div>
              <strong>{{ questionTotal }}</strong
              ><span>本卷题数</span>
            </div>
            <div>
              <strong>{{ eligibleAuthors }}</strong
              ><span>可用教师</span>
            </div>
          </div>
          <div class="availability-list">
            <small>可用题数 / {{ config.paperCount }} 套不重复试卷共需题数</small>
            <div v-for="row in availabilityRows" :key="row.type">
              <span>{{ row.label }}</span>
              <b :class="row.enough ? 'ok' : 'danger-text'"
                >{{ row.available }} / {{ row.required }}</b
              >
            </div>
          </div>
          <el-alert
            :type="poolLoading ? 'info' : poolReady ? 'success' : 'error'"
            :title="
              poolLoading
                ? '正在读取已审核题库'
                : poolError || (poolReady
                ? '当前题库满足题量要求'
                : '当前范围下题量不足，请调整章节、份数或补充试题')
            "
            :closable="false"
            show-icon
          />
        </el-card>

        <el-card shadow="never" class="security-card">
          <template #header><b>防泄题策略</b></template>
          <ul>
            <li>
              <span>01</span>
              <div><b>随机种子隔离</b><small>每套试卷独立抽题</small></div>
            </li>
            <li>
              <span>02</span>
              <div><b>出题人分散</b><small>避免单一教师掌握整卷</small></div>
            </li>
            <li>
              <span>03</span>
              <div>
                <b>敏感操作留痕</b><small>预览、答案、下载均审计</small>
              </div>
            </li>
            <li>
              <span>04</span>
              <div><b>试卷指纹</b><small>每个版本生成唯一标识</small></div>
            </li>
          </ul>
        </el-card>

        <el-card
          v-if="generating || progress > 0"
          shadow="never"
          class="progress-card"
        >
          <div class="progress-head">
            <b>AI 组卷进度</b><span>{{ progress }}%</span>
          </div>
          <el-progress
            :percentage="progress"
            :status="progress === 100 && !errors.length ? 'success' : undefined"
          />
          <p>{{ progressText }}</p>
        </el-card>

        <div class="generate-actions">
          <el-button data-action="warning" @click="resetConfig">恢复推荐配置</el-button>
          <el-button
            data-action="primary"
            type="primary"
            size="large"
            :loading="generating"
            @click="startGenerate"
          >
            {{
              generating ? "正在智能组卷" : `生成 ${config.paperCount} 套试卷`
            }}
          </el-button>
        </div>
      </aside>
    </div>

    <el-card
      v-if="errors.length"
      shadow="never"
      class="result-card conflict-card"
    >
      <div class="result-title">
        <div>
          <span class="result-icon error">!</span>
          <div>
            <h2>组卷规则冲突</h2>
            <p>系统未生成试卷，请按以下提示调整后重试。</p>
          </div>
        </div>
      </div>
      <ul class="error-list">
        <li v-for="item in errors" :key="item">{{ item }}</li>
      </ul>
    </el-card>

    <el-card v-if="resultTask" shadow="never" class="result-card">
      <div class="result-title">
        <div>
          <span class="result-icon">✓</span>
          <div>
            <h2>组卷完成，等待安全确认</h2>
            <p>{{ resultTask.code }} · 已返回完整试题、答案与解析数据</p>
          </div>
        </div>
        <el-button data-action="view" type="primary" @click="goToPapers">进入试卷管理</el-button>
      </div>
      <div class="paper-result-grid">
        <div
          v-for="paper in resultTask.papers"
          :key="paper.id"
          class="paper-result"
        >
          <div class="paper-version">{{ paper.version }}</div>
          <div>
            <b>{{ paper.title }}</b
            ><span
              >{{ paper.questions.length }} 题 · {{ paper.totalScore }} 分</span
            ><small>{{ paper.fingerprint }}</small>
          </div>
        </div>
      </div>
      <div class="check-grid">
        <div
          v-for="check in resultTask.securityChecks"
          :key="check.key"
          :class="{ failed: !check.passed }"
        >
          <span>{{ check.passed ? "✓" : "!" }}</span>
          <div>
            <b>{{ check.name }}</b
            ><small>{{ check.value }}</small>
          </div>
        </div>
      </div>
    </el-card>
  </div>

  </ReListPresentation>
</template>

<style scoped>
.exam-page {
  padding: 20px;
}

.generate-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 24px 28px;
  margin-bottom: 16px;
  color: #fff;
  background: linear-gradient(120deg, #0f2942 0%, #124e66 58%, #2e7285 100%);
  border-radius: 14px;
  box-shadow: 0 14px 35px rgb(15 41 66 / 19%);
}

.generate-hero h1 {
  margin: 4px 0 6px;
  font-size: 26px;
}

.generate-hero p {
  margin: 0;
  color: rgb(255 255 255 / 75%);
}

.eyebrow {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 2px;
  opacity: 0.68;
}

.shield-copy {
  padding: 12px 18px;
  background: rgb(255 255 255 / 10%);
  border: 1px solid rgb(255 255 255 / 22%);
  border-radius: 10px;
}

.shield-copy span,
.shield-copy strong {
  display: block;
}

.shield-copy span {
  font-size: 11px;
  color: rgb(255 255 255 / 65%);
}

.shield-copy strong {
  margin-top: 3px;
}

.steps-card {
  margin-bottom: 16px;
  border-radius: 12px;
}

.workspace-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  gap: 16px;
  align-items: start;
}

.config-column,
.summary-column {
  display: grid;
  gap: 16px;
}

.summary-column {
  position: sticky;
  top: 82px;
}

.panel-card,
.pool-card,
.security-card,
.progress-card,
.result-card {
  border-radius: 12px;
}

.panel-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.panel-title span {
  font-size: 12px;
  color: #94a3b8;
}

.input-suffix {
  margin-left: 6px;
  color: #94a3b8;
  white-space: nowrap;
}

.chapter-group {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  width: 100%;
}

.difficulty-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
}

.difficulty-grid label {
  display: flex;
  gap: 7px;
  align-items: center;
}

.difficulty-grid :deep(.el-input-number) {
  width: 100px;
}

.difficulty-grid small {
  color: #94a3b8;
}

.ok {
  color: #059669;
}

.danger-text {
  color: #dc2626;
}

.pool-overview {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin-bottom: 16px;
}

.pool-overview div {
  padding: 12px 6px;
  text-align: center;
  background: #f8fafc;
  border-radius: 8px;
}

.pool-overview strong,
.pool-overview span {
  display: block;
}

.pool-overview strong {
  font-size: 24px;
  color: #0f172a;
}

.pool-overview span {
  font-size: 11px;
  color: #64748b;
}

.availability-list {
  margin-bottom: 16px;
}

.availability-list > div {
  display: flex;
  justify-content: space-between;
  padding: 8px 2px;
  color: #475569;
  border-bottom: 1px dashed #e2e8f0;
}

.security-card ul {
  padding: 0;
  margin: 0;
  list-style: none;
}

.security-card li {
  display: flex;
  gap: 11px;
  align-items: center;
  padding: 9px 0;
}

.security-card li > span {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  font-size: 11px;
  color: #0f7490;
  background: #ecfeff;
  border-radius: 50%;
}

.security-card li div b,
.security-card li div small {
  display: block;
}

.security-card li div b {
  font-size: 13px;
  color: #334155;
}

.security-card li div small {
  color: #94a3b8;
}

.progress-head {
  display: flex;
  justify-content: space-between;
  margin-bottom: 10px;
}

.progress-card p {
  margin: 8px 0 0;
  font-size: 12px;
  color: #64748b;
}

.generate-actions {
  display: flex;
  gap: 10px;
}

.generate-actions :deep(.el-button--primary) {
  flex: 1;
}

.result-card {
  margin-top: 16px;
}

.result-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18px;
}

.result-title > div {
  display: flex;
  gap: 12px;
  align-items: center;
}

.result-title h2,
.result-title p {
  margin: 0;
}

.result-title h2 {
  font-size: 20px;
  color: #0f172a;
}

.result-title p {
  margin-top: 3px;
  color: #64748b;
}

.result-icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  font-size: 22px;
  color: #fff;
  background: #10b981;
  border-radius: 50%;
}

.result-icon.error {
  background: #ef4444;
}

.paper-result-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.paper-result {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 14px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
}

.paper-version {
  display: grid;
  flex: 0 0 38px;
  place-items: center;
  width: 38px;
  height: 46px;
  font-size: 20px;
  font-weight: 700;
  color: #fff;
  background: #2563eb;
  border-radius: 6px;
}

.paper-result b,
.paper-result span,
.paper-result small {
  display: block;
}

.paper-result b {
  color: #1e293b;
}

.paper-result span,
.paper-result small {
  font-size: 12px;
  color: #64748b;
}

.paper-result small {
  margin-top: 3px;
  font-family: monospace;
}

.check-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-top: 15px;
}

.check-grid > div {
  display: flex;
  gap: 9px;
  align-items: center;
  padding: 10px 12px;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  border-radius: 8px;
}

.check-grid > div.failed {
  background: #fff7ed;
  border-color: #fed7aa;
}

.check-grid > div > span {
  font-weight: 700;
  color: #059669;
}

.check-grid .failed > span {
  color: #ea580c;
}

.check-grid b,
.check-grid small {
  display: block;
}

.check-grid small {
  color: #64748b;
}

.conflict-card {
  border-color: #fecaca;
}

.error-list {
  padding: 14px 20px 14px 38px;
  margin: 0;
  color: #991b1b;
  background: #fef2f2;
  border-radius: 8px;
}

@media (width <= 1180px) {
  .workspace-grid {
    grid-template-columns: 1fr;
  }

  .summary-column {
    position: static;
    grid-template-columns: repeat(2, 1fr);
  }

  .generate-actions {
    grid-column: 1 / -1;
  }
}
</style>
