import { reactive } from "vue";
import {
  courseConfigs,
  createDefaultConfig,
  createSeedLogs,
  createSeedQuestions,
  createSeedTasks,
  questionTypeOptions
} from "@plugins/edu/web/src/views/education/exam-security/mock";
import type {
  ExamQuestion,
  ExamSecurityState,
  GenerateResult,
  OperatorInfo,
  PaperGenerateConfig,
  PaperQuestion,
  PaperTask,
  PaperTaskStatus,
  PaperVersion,
  QuestionDifficulty,
  SecurityAction,
  SecurityCheck
} from "@plugins/edu/web/src/views/education/exam-security/types";

const STORAGE_KEY = "edu-exam-security-demo-v1";
const DATA_VERSION = 1;

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value));
}

function nowText() {
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false
  })
    .format(new Date())
    .replaceAll("/", "-");
}

function createInitialState(): ExamSecurityState {
  const questions = createSeedQuestions();
  return {
    version: DATA_VERSION,
    questions,
    tasks: createSeedTasks(
      questions.filter(item => item.status === "approved")
    ),
    logs: createSeedLogs()
  };
}

function loadState(): ExamSecurityState {
  if (typeof window === "undefined") return createInitialState();
  try {
    const cached = window.localStorage.getItem(STORAGE_KEY);
    if (!cached) return createInitialState();
    const parsed = JSON.parse(cached) as ExamSecurityState;
    if (
      parsed.version !== DATA_VERSION ||
      !Array.isArray(parsed.questions) ||
      !Array.isArray(parsed.tasks) ||
      !Array.isArray(parsed.logs)
    ) {
      return createInitialState();
    }
    return parsed;
  } catch {
    return createInitialState();
  }
}

export const examSecurityState = reactive<ExamSecurityState>(loadState());

export function persistExamSecurityState() {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(examSecurityState));
}

export function resetExamSecurityState() {
  const initial = createInitialState();
  examSecurityState.version = initial.version;
  examSecurityState.questions.splice(
    0,
    examSecurityState.questions.length,
    ...initial.questions
  );
  examSecurityState.tasks.splice(
    0,
    examSecurityState.tasks.length,
    ...initial.tasks
  );
  examSecurityState.logs.splice(
    0,
    examSecurityState.logs.length,
    ...initial.logs
  );
  persistExamSecurityState();
}

function nextSequence(prefix: string, values: string[]) {
  const max = values.reduce((result, value) => {
    const matched = value.match(/(\d+)(?!.*\d)/);
    return Math.max(result, matched ? Number(matched[1]) : 0);
  }, 0);
  return `${prefix}${String(max + 1).padStart(4, "0")}`;
}

export type QuestionInput = Omit<
  ExamQuestion,
  | "id"
  | "code"
  | "authorId"
  | "authorName"
  | "status"
  | "reviewComment"
  | "reviewerName"
  | "reviewedAt"
  | "usedCount"
  | "lastUsedAt"
  | "recentExamRound"
  | "similarityRisk"
  | "createdAt"
  | "updatedAt"
> & {
  id?: string;
};

export function saveQuestion(input: QuestionInput, operator: OperatorInfo) {
  const time = nowText();
  const existing = input.id
    ? examSecurityState.questions.find(item => item.id === input.id)
    : undefined;
  if (existing) {
    Object.assign(existing, {
      ...clone(input),
      status: existing.status === "rejected" ? "draft" : existing.status,
      reviewComment:
        existing.status === "rejected" ? "" : existing.reviewComment,
      updatedAt: time
    });
    persistExamSecurityState();
    return existing;
  }
  const id = nextSequence(
    "Q-",
    examSecurityState.questions.map(item => item.id)
  );
  const question: ExamQuestion = {
    ...clone(input),
    id,
    code: `ST-${new Date().getFullYear()}-${id.replace("Q-", "")}`,
    authorId: operator.id,
    authorName: operator.name,
    status: "draft",
    reviewComment: "",
    reviewerName: "",
    reviewedAt: "",
    usedCount: 0,
    lastUsedAt: "",
    recentExamRound: 0,
    similarityRisk: 58 + (examSecurityState.questions.length % 19),
    createdAt: time,
    updatedAt: time
  };
  examSecurityState.questions.unshift(question);
  persistExamSecurityState();
  return question;
}

export function submitQuestion(questionId: string) {
  const question = examSecurityState.questions.find(
    item => item.id === questionId
  );
  if (!question || !["draft", "rejected"].includes(question.status))
    return false;
  question.status = "pending";
  question.reviewComment = "";
  question.reviewerName = "";
  question.reviewedAt = "";
  question.updatedAt = nowText();
  persistExamSecurityState();
  return true;
}

export function reviewQuestion(
  questionId: string,
  approved: boolean,
  comment: string,
  operator: OperatorInfo
) {
  const question = examSecurityState.questions.find(
    item => item.id === questionId
  );
  if (!question || question.status !== "pending") return false;
  question.status = approved ? "approved" : "rejected";
  question.reviewComment =
    comment.trim() ||
    (approved
      ? "内容准确，知识点与难度标注合理，同意入库。"
      : "请根据审核意见完善后重新提交。 ");
  question.reviewerName = operator.name;
  question.reviewedAt = nowText();
  question.updatedAt = question.reviewedAt;
  persistExamSecurityState();
  return true;
}

export function batchApproveQuestions(ids: string[], operator: OperatorInfo) {
  let count = 0;
  ids.forEach(id => {
    if (reviewQuestion(id, true, "批量审核通过，准予入库。", operator))
      count += 1;
  });
  return count;
}

export function toggleQuestionDisabled(questionId: string) {
  const question = examSecurityState.questions.find(
    item => item.id === questionId
  );
  if (!question || !["approved", "disabled"].includes(question.status))
    return false;
  question.status = question.status === "approved" ? "disabled" : "approved";
  question.updatedAt = nowText();
  persistExamSecurityState();
  return true;
}

export function deleteQuestion(questionId: string) {
  const index = examSecurityState.questions.findIndex(
    item => item.id === questionId
  );
  if (index < 0 || examSecurityState.questions[index].status !== "draft")
    return false;
  examSecurityState.questions.splice(index, 1);
  persistExamSecurityState();
  return true;
}

export function ensureTeacherQuestions(operator: OperatorInfo) {
  if (examSecurityState.questions.some(item => item.authorId === operator.id))
    return;
  const source = examSecurityState.questions
    .filter(item => item.status === "approved")
    .slice(0, 8);
  const time = nowText();
  source.forEach((item, index) => {
    const id = nextSequence(
      "Q-",
      examSecurityState.questions.map(question => question.id)
    );
    examSecurityState.questions.unshift({
      ...clone(item),
      id,
      code: `ST-MY-${id.replace("Q-", "")}`,
      stem: `${item.stem}${index >= 5 ? "（个人草稿）" : ""}`,
      authorId: operator.id,
      authorName: operator.name,
      status: index < 5 ? "approved" : index < 7 ? "draft" : "rejected",
      reviewComment: index === 7 ? "题干表述不够明确，请补充适用情境。" : "",
      reviewerName: index === 7 ? "教务科·刘老师" : "",
      reviewedAt: index === 7 ? time : "",
      createdAt: time,
      updatedAt: time
    });
  });
  persistExamSecurityState();
}

export function mockImportQuestions(
  fileName: string,
  course: string,
  count: number,
  operator: OperatorInfo
) {
  const templates = examSecurityState.questions.filter(
    item => item.course === course && item.status === "approved"
  );
  const time = nowText();
  const created: ExamQuestion[] = [];
  for (let index = 0; index < count; index += 1) {
    const template = templates[index % templates.length];
    if (!template) break;
    const id = nextSequence(
      "Q-",
      examSecurityState.questions
        .map(item => item.id)
        .concat(created.map(item => item.id))
    );
    created.push({
      ...clone(template),
      id,
      code: `DR-${new Date().getFullYear()}-${id.replace("Q-", "")}`,
      stem: `${template.stem}（导入批次 ${index + 1}）`,
      authorId: operator.id,
      authorName: operator.name,
      source: `Excel 导入：${fileName}`,
      status: "draft",
      reviewComment: "",
      reviewerName: "",
      reviewedAt: "",
      usedCount: 0,
      lastUsedAt: "",
      recentExamRound: 0,
      similarityRisk: 54 + (index % 21),
      createdAt: time,
      updatedAt: time
    });
  }
  examSecurityState.questions.unshift(...created);
  persistExamSecurityState();
  return {
    total: count + 2,
    created: created.length,
    duplicated: 1,
    failed: 1,
    rows: created
  };
}

function seededRandom(seed: number) {
  let value = seed >>> 0;
  return () => {
    value += 0x6d2b79f5;
    let result = value;
    result = Math.imul(result ^ (result >>> 15), result | 1);
    result ^= result + Math.imul(result ^ (result >>> 7), result | 61);
    return ((result ^ (result >>> 14)) >>> 0) / 4294967296;
  };
}

function stringHash(value: string) {
  let hash = 0;
  for (let index = 0; index < value.length; index += 1) {
    hash = Math.imul(31, hash) + value.charCodeAt(index);
    hash |= 0;
  }
  return Math.abs(hash);
}

function fingerprint(value: string) {
  return `SHA-${stringHash(value).toString(16).toUpperCase().padStart(8, "0")}`;
}

function versionName(index: number) {
  return String.fromCharCode(65 + index);
}

function selectedCandidates(config: PaperGenerateConfig, type: string) {
  return examSecurityState.questions.filter(item => {
    const isRecentlyUsed =
      config.excludeRecentCount > 0 &&
      item.recentExamRound > 0 &&
      item.recentExamRound <= config.excludeRecentCount;
    return (
      item.status === "approved" &&
      item.course === config.course &&
      item.type === type &&
      config.chapters.includes(item.chapter) &&
      item.similarityRisk <= config.similarityThreshold &&
      !isRecentlyUsed
    );
  });
}

function targetDifficultyCounts(config: PaperGenerateConfig) {
  const total = config.blueprint.reduce((sum, item) => sum + item.count, 0);
  const targets: Record<QuestionDifficulty, number> = {
    easy: Math.round((total * config.difficultyRatio.easy) / 100),
    medium: Math.round((total * config.difficultyRatio.medium) / 100),
    hard: 0
  };
  targets.hard = Math.max(0, total - targets.easy - targets.medium);
  return targets;
}

function buildPaperVersions(
  config: PaperGenerateConfig,
  taskCode: string,
  round: number
): PaperVersion[] {
  const targetCounts = targetDifficultyCounts(config);
  const usedAcrossVersions = new Set<string>();
  const generatedAt = nowText();
  return Array.from({ length: config.paperCount }, (_, versionIndex) => {
    const random = seededRandom(
      stringHash(`${taskCode}-${round}-${versionIndex}-${Date.now()}`)
    );
    const difficultyCounts: Record<QuestionDifficulty, number> = {
      easy: 0,
      medium: 0,
      hard: 0
    };
    const questions: PaperQuestion[] = [];
    let order = 1;
    config.blueprint.forEach((rule, sectionOrder) => {
      const pool = selectedCandidates(config, rule.type);
      const available = [...pool];
      for (let position = 0; position < rule.count; position += 1) {
        available.sort((a, b) => {
          const deficitA =
            targetCounts[a.difficulty] - difficultyCounts[a.difficulty];
          const deficitB =
            targetCounts[b.difficulty] - difficultyCounts[b.difficulty];
          const reuseA = usedAcrossVersions.has(a.id) ? 2.2 : 0;
          const reuseB = usedAcrossVersions.has(b.id) ? 2.2 : 0;
          const scoreA = reuseA - deficitA * 3 + random();
          const scoreB = reuseB - deficitB * 3 + random();
          return scoreA - scoreB;
        });
        const selected = available.shift();
        if (!selected) break;
        questions.push({
          ...clone(selected),
          order,
          assignedScore: rule.score,
          sectionOrder
        });
        difficultyCounts[selected.difficulty] += 1;
        order += 1;
      }
    });
    questions.forEach(item => usedAcrossVersions.add(item.id));
    const version = versionName(versionIndex);
    return {
      id: `${taskCode}-${version}-R${round}`,
      version,
      code: `${taskCode.replace("ZJ", "SJ")}-${version}`,
      title: `${config.name}（${version}卷）`,
      questions,
      totalScore: questions.reduce((sum, item) => sum + item.assignedScore, 0),
      fingerprint: fingerprint(questions.map(item => item.id).join("|")),
      generatedAt
    };
  });
}

function buildSecurityChecks(
  config: PaperGenerateConfig,
  papers: PaperVersion[]
): SecurityCheck[] {
  const allQuestions = papers.flatMap(item => item.questions);
  const scorePassed = papers.every(
    item => item.totalScore === config.totalScore
  );
  const authorCounts = papers.map(
    paper => new Set(paper.questions.map(item => item.authorId)).size
  );
  const minAuthors = Math.min(...authorCounts);
  const maxSimilarity = Math.max(
    ...allQuestions.map(item => item.similarityRisk)
  );
  const coveredChapters = new Set(allQuestions.map(item => item.chapter));
  const totalCount = config.blueprint.reduce(
    (sum, item) => sum + item.count,
    0
  );
  const firstPaper = papers[0];
  const actualDifficulty: Record<QuestionDifficulty, number> = {
    easy: firstPaper.questions.filter(item => item.difficulty === "easy")
      .length,
    medium: firstPaper.questions.filter(item => item.difficulty === "medium")
      .length,
    hard: firstPaper.questions.filter(item => item.difficulty === "hard").length
  };
  const actualRatios = Object.fromEntries(
    Object.entries(actualDifficulty).map(([key, value]) => [
      key,
      Math.round((value * 100) / Math.max(totalCount, 1))
    ])
  ) as Record<QuestionDifficulty, number>;
  const maxRatioDelta = Math.max(
    ...(["easy", "medium", "hard"] as QuestionDifficulty[]).map(key =>
      Math.abs(actualRatios[key] - config.difficultyRatio[key])
    )
  );
  let changedCount = 0;
  if (papers.length > 1) {
    const firstIds = new Set(papers[0].questions.map(item => item.id));
    changedCount = Math.min(
      ...papers
        .slice(1)
        .map(
          paper => paper.questions.filter(item => !firstIds.has(item.id)).length
        )
    );
  }
  return [
    {
      key: "score",
      name: "分值校验",
      passed: scorePassed,
      value: `${papers[0]?.totalScore || 0} / ${config.totalScore} 分`,
      detail: scorePassed
        ? "所有版本总分均与组卷规则一致。"
        : "存在版本总分不一致。"
    },
    {
      key: "difficulty",
      name: "难度结构",
      passed: maxRatioDelta <= 15,
      value: `易 ${actualRatios.easy}% · 中 ${actualRatios.medium}% · 难 ${actualRatios.hard}%`,
      detail: `目标比例为 ${config.difficultyRatio.easy}% / ${config.difficultyRatio.medium}% / ${config.difficultyRatio.hard}%。`
    },
    {
      key: "author",
      name: "出题人分散度",
      passed: minAuthors >= config.minAuthorCount,
      value: `最少 ${minAuthors} 位教师`,
      detail: `安全规则要求每套试卷至少包含 ${config.minAuthorCount} 位出题教师。`
    },
    {
      key: "similarity",
      name: "相似题风险",
      passed: maxSimilarity <= config.similarityThreshold,
      value: `最高 ${maxSimilarity}%`,
      detail: `当前风险阈值为 ${config.similarityThreshold}%。`
    },
    {
      key: "coverage",
      name: "章节覆盖",
      passed: config.chapters.every(item => coveredChapters.has(item)),
      value: `${coveredChapters.size} / ${config.chapters.length} 章节`,
      detail: "检查试卷是否覆盖组卷规则中选择的全部章节。"
    },
    {
      key: "version",
      name: "多卷差异度",
      passed: papers.length === 1 || changedCount >= Math.min(4, totalCount),
      value: papers.length === 1 ? "单套试卷" : `至少替换 ${changedCount} 道`,
      detail:
        papers.length === 1
          ? "未启用多版本组卷。"
          : "多套试卷使用相同蓝图与不同随机种子。"
    }
  ];
}

function validateConfig(config: PaperGenerateConfig) {
  const errors: string[] = [];
  const blueprintScore = config.blueprint.reduce(
    (sum, item) => sum + item.count * item.score,
    0
  );
  const difficultyTotal = Object.values(config.difficultyRatio).reduce(
    (sum, item) => sum + item,
    0
  );
  if (!config.name.trim()) errors.push("请填写试卷名称。 ");
  if (!config.course) errors.push("请选择课程。 ");
  if (!config.chapters.length) errors.push("请至少选择一个章节。 ");
  if (blueprintScore !== config.totalScore) {
    errors.push(
      `题型蓝图合计 ${blueprintScore} 分，与试卷总分 ${config.totalScore} 分不一致。`
    );
  }
  if (difficultyTotal !== 100) {
    errors.push(`难度比例合计为 ${difficultyTotal}%，必须等于 100%。`);
  }
  const totalQuestionCount = config.blueprint.reduce(
    (sum, item) => sum + item.count,
    0
  );
  if (config.minAuthorCount > totalQuestionCount) {
    errors.push("最低出题教师数量不能大于试卷题目总数。 ");
  }
  config.blueprint.forEach(rule => {
    const count = selectedCandidates(config, rule.type).length;
    if (count < rule.count) {
      const label = questionTypeOptions.find(
        item => item.value === rule.type
      )?.label;
      errors.push(
        `${label}需要 ${rule.count} 道，当前规则下仅有 ${count} 道可用。`
      );
    }
  });
  return errors;
}

function addLog(
  task: PaperTask,
  action: SecurityAction,
  operator: OperatorInfo,
  detail: string,
  paperVersion = "",
  result: "success" | "warning" = "success"
) {
  examSecurityState.logs.unshift({
    id: `LOG-${Date.now()}-${Math.floor(Math.random() * 1000)}`,
    taskId: task.id,
    taskCode: task.code,
    paperVersion,
    action,
    operatorId: operator.id,
    operatorName: operator.name,
    roleName: operator.roleName,
    operatedAt: nowText(),
    ip: `10.20.8.${16 + (examSecurityState.logs.length % 40)}`,
    result,
    detail
  });
}

export function generatePaperTask(
  sourceConfig: PaperGenerateConfig,
  operator: OperatorInfo
): GenerateResult {
  const config = clone(sourceConfig);
  const errors = validateConfig(config);
  if (errors.length) return { errors };
  const sequence = examSecurityState.tasks.length + 1;
  const datePart = new Date().toISOString().slice(0, 10).replaceAll("-", "");
  const code = `ZJ-${datePart}-${String(sequence).padStart(3, "0")}`;
  const papers = buildPaperVersions(config, code, 1);
  const securityChecks = buildSecurityChecks(config, papers);
  const failedCount = securityChecks.filter(item => !item.passed).length;
  const time = nowText();
  const task: PaperTask = {
    id: `TASK-${Date.now()}`,
    code,
    name: config.name,
    config,
    status: "pending_confirm",
    papers,
    securityChecks,
    riskLevel: failedCount === 0 ? "low" : failedCount <= 2 ? "medium" : "high",
    creatorId: operator.id,
    creatorName: operator.name,
    generationRound: 1,
    createdAt: time,
    generatedAt: time,
    sealedAt: "",
    deliveredAt: ""
  };
  examSecurityState.tasks.unshift(task);
  addLog(
    task,
    "generate",
    operator,
    `AI 随机生成 ${papers.length} 套试卷，返回完整题目与答案数据。`,
    papers.map(item => item.version).join("/")
  );
  persistExamSecurityState();
  return { task, errors: [] };
}

export function regeneratePaperTask(taskId: string, operator: OperatorInfo) {
  const task = examSecurityState.tasks.find(item => item.id === taskId);
  if (!task || task.status === "voided")
    return { errors: ["当前任务无法重新组卷。"] };
  const errors = validateConfig(task.config);
  if (errors.length) return { errors };
  const oldFingerprints = task.papers.map(item => item.fingerprint).join("、");
  task.generationRound += 1;
  task.papers = buildPaperVersions(
    task.config,
    task.code,
    task.generationRound
  );
  task.securityChecks = buildSecurityChecks(task.config, task.papers);
  const failedCount = task.securityChecks.filter(item => !item.passed).length;
  task.riskLevel =
    failedCount === 0 ? "low" : failedCount <= 2 ? "medium" : "high";
  task.status = "pending_confirm";
  task.generatedAt = nowText();
  task.sealedAt = "";
  task.deliveredAt = "";
  addLog(
    task,
    "regenerate",
    operator,
    `原版本指纹 ${oldFingerprints} 已作废，完成第 ${task.generationRound} 次随机组卷。`,
    task.papers.map(item => item.version).join("/")
  );
  persistExamSecurityState();
  return { task, errors: [] };
}

export function changeTaskStatus(
  taskId: string,
  status: Extract<PaperTaskStatus, "sealed" | "delivered" | "voided">,
  operator: OperatorInfo
) {
  const task = examSecurityState.tasks.find(item => item.id === taskId);
  if (!task) return false;
  const time = nowText();
  if (status === "sealed") {
    task.sealedAt = time;
    addLog(task, "seal", operator, "完成安全确认，试卷已密封。 ");
  } else if (status === "delivered") {
    task.deliveredAt = time;
    addLog(task, "deliver", operator, "密封试卷已交付，保留完整交付留痕。 ");
  } else {
    addLog(
      task,
      "void",
      operator,
      "当前试卷任务及所有版本已作废。 ",
      "",
      "warning"
    );
  }
  task.status = status;
  persistExamSecurityState();
  return true;
}

const actionDetail: Record<SecurityAction, string> = {
  generate: "执行智能组卷",
  regenerate: "重新组卷并作废旧版本",
  preview_paper: "完成二次确认后预览完整试卷，页面已添加动态水印",
  preview_answer: "完成二次确认后查看答案与解析，页面已添加动态水印",
  download_paper: "下载完整试卷 Word 兼容文件，文件已添加追踪水印",
  download_answer: "下载答案与解析 Word 兼容文件，文件已添加追踪水印",
  print_paper: "打开完整试卷打印页面，页面已添加追踪水印",
  print_answer: "打开答案与解析打印页面，页面已添加追踪水印",
  seal: "确认安全检查并密封试卷",
  deliver: "交付密封试卷",
  void: "作废试卷任务"
};

export function recordSensitiveAction(
  taskId: string,
  action: SecurityAction,
  operator: OperatorInfo,
  paperVersion = ""
) {
  const task = examSecurityState.tasks.find(item => item.id === taskId);
  if (!task) return;
  addLog(task, action, operator, actionDetail[action], paperVersion);
  persistExamSecurityState();
}

export function createPaperConfig() {
  return clone(createDefaultConfig());
}

export function courseConfigOf(course: string) {
  return courseConfigs.find(item => item.name === course) || courseConfigs[0];
}
