/**
 * 教师画像 / 成长任务模板的**演示与降级数据**（localStorage 持久化）。
 *
 * 需求 2 / 批次 P2-2 起：画像维度、指标、快照与成长任务都以真实后端为准
 * （`/api/education/portrait/*`，封装见 `@/api/educationPortrait` 与
 * `views/education/teacher-portrait/store.ts`）。
 * 本文件只在**接口不可用**（未登录 / 无权限 / 后端未起）时兜底，
 * 不再作为画像口径的来源——请勿在这里新增业务计算。
 */

import { reactive, ref, watch, type Ref } from "vue";

export type ConfigStatus = "启用" | "停用";

export type AbilityDimension = {
  /** 本地演示态用数字（`Date.now()`）；接入后端画像维度后用 UUID 字符串。 */
  id: number | string;
  name: string;
  code: string;
  weight: number;
  target: number;
  source: string;
  benchmark: number;
  description: string;
  color: string;
  status: ConfigStatus;
};

export type TaskTemplate = {
  id: number;
  name: string;
  category: "能力提升" | "教研实践" | "培训进修";
  target: string;
  period: string;
  evidence: string;
  status: ConfigStatus;
};

export type EvaluationScoreItem = {
  key: string;
  label: string;
  weight: number;
};

export type ResearchPointStandard = {
  level: string;
  points: number;
};

export type ResearchRoleRatio = {
  role: string;
  ratio: number;
};

export type TeacherRule = {
  id: number;
  name: string;
  category: string;
  scope: string;
  cycle: string;
  standard: string;
  evidence: string;
  status: ConfigStatus;
  scoreItems?: EvaluationScoreItem[];
  pointStandards?: ResearchPointStandard[];
  roleRatios?: ResearchRoleRatio[];
  trainingUnit?: "学时" | "天";
  hoursPerUnit?: number;
  annualTarget?: number;
  annualCap?: number;
};

export type TeacherRuleKey =
  "lesson" | "evaluation" | "guidance" | "research" | "training";

export type TeacherBusinessKey =
  | "archive"
  | "lesson"
  | "evaluation"
  | "guidance"
  | "research"
  | "training"
  | "growth";

export type TeacherBusinessRecord = {
  id: number;
  primary: string;
  teacher: string;
  department: string;
  category: string;
  date: string;
  deadline: string;
  metric: string;
  summary: string;
  status: string;
  templateName?: string;
  education?: string;
  phone?: string;
  certificates?: string;
  achievements?: string;
  gender?: string;
  classTeacher?: string;
  certificatesList?: {
    name: string;
    issuer: string;
    date: string;
    expiry?: string;
  }[];
  achievementsList?: {
    name: string;
    type: string;
    level: string;
    date: string;
  }[];
  attachments?: string[];
  evaluationScores?: Record<string, number | null>;
  researchLevel?: string;
  researchRole?: string;
  researchPoints?: number;
  trainingQuantity?: number;
  trainingUnit?: "学时" | "天";
  trainingHours?: number;
  sourceDimension?: string;
};

export type TeacherPeriodKey =
  "all" | "week" | "month" | "term" | "academicYear";

export const teacherPeriodContext = {
  term: {
    label: "2026-2027 学年 · 第一学期",
    start: "2026-09-01",
    end: "2027-01-31"
  },
  academicYear: {
    label: "2026-2027 学年",
    start: "2026-09-01",
    end: "2027-08-31"
  }
};

function localDate(date: Date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function teacherPeriodRange(period: TeacherPeriodKey) {
  if (period === "term") return teacherPeriodContext.term;
  if (period === "academicYear") return teacherPeriodContext.academicYear;
  if (period === "month") {
    const today = new Date();
    const start = new Date(today.getFullYear(), today.getMonth(), 1);
    const end = new Date(today.getFullYear(), today.getMonth() + 1, 0);
    return {
      label: `${today.getFullYear()} 年 ${today.getMonth() + 1} 月`,
      start: localDate(start),
      end: localDate(end)
    };
  }
  if (period === "week") {
    const today = new Date();
    const weekday = today.getDay() || 7;
    const monday = new Date(today);
    monday.setDate(today.getDate() - weekday + 1);
    const sunday = new Date(monday);
    sunday.setDate(monday.getDate() + 6);
    return {
      label: `${localDate(monday).slice(5)}—${localDate(sunday).slice(5)}`,
      start: localDate(monday),
      end: localDate(sunday)
    };
  }
  return { label: "全部周期", start: "", end: "" };
}

export function isDateInTeacherPeriod(date: string, period: TeacherPeriodKey) {
  if (period === "all") return true;
  const range = teacherPeriodRange(period);
  return Boolean(date && date >= range.start && date <= range.end);
}

function persistedRef<T>(key: string, initialValue: T): Ref<T> {
  let value = initialValue;
  if (typeof window !== "undefined") {
    try {
      const cached = window.localStorage.getItem(key);
      if (cached) value = JSON.parse(cached) as T;
    } catch {
      value = initialValue;
    }
  }
  const state = ref(value) as Ref<T>;
  watch(
    state,
    current => {
      if (typeof window !== "undefined") {
        window.localStorage.setItem(key, JSON.stringify(current));
      }
    },
    { deep: true }
  );
  return state;
}

function persistedReactive<T extends object>(key: string, initialValue: T): T {
  let value = initialValue;
  if (typeof window !== "undefined") {
    try {
      const cached = window.localStorage.getItem(key);
      if (cached) value = JSON.parse(cached) as T;
    } catch {
      value = initialValue;
    }
  }
  const state = reactive(value) as T;
  watch(
    state,
    current => {
      if (typeof window !== "undefined") {
        window.localStorage.setItem(key, JSON.stringify(current));
      }
    },
    { deep: true }
  );
  return state;
}

export const defaultAbilityDimensions: AbilityDimension[] = [
  {
    id: 1,
    name: "课程设计",
    code: "COURSE_DESIGN",
    weight: 25,
    target: 90,
    source: "备课检查",
    benchmark: 100,
    description: "课程目标设计、项目任务设计及教学资源建设能力",
    color: "#2468a8",
    status: "启用"
  },
  {
    id: 2,
    name: "课堂组织",
    code: "CLASSROOM_ORGANIZATION",
    weight: 20,
    target: 90,
    source: "听评课结果",
    benchmark: 100,
    description: "课堂实施、组织调控及教学互动能力",
    color: "#4d8fd3",
    status: "启用"
  },
  {
    id: 3,
    name: "学生指导",
    code: "STUDENT_GUIDANCE",
    weight: 20,
    target: 88,
    source: "学生反馈",
    benchmark: 100,
    description: "学生学业、技能成长和班级事务指导能力",
    color: "#36a985",
    status: "启用"
  },
  {
    id: 4,
    name: "教研创新",
    code: "RESEARCH_INNOVATION",
    weight: 20,
    target: 85,
    source: "教研成果积分",
    benchmark: 40,
    description: "参与教研、课题研究、公开课及成果转化能力",
    color: "#8a6adf",
    status: "启用"
  },
  {
    id: 5,
    name: "数字素养",
    code: "DIGITAL_LITERACY",
    weight: 15,
    target: 90,
    source: "培训学时记录",
    benchmark: 48,
    description: "数字教学工具与智能技术融合应用能力",
    color: "#e89a31",
    status: "启用"
  }
];

export const teacherAbilityDimensions = persistedRef<AbilityDimension[]>(
  "edu.teacher.ability-dimensions",
  defaultAbilityDimensions.map(item => ({ ...item }))
);

teacherAbilityDimensions.value.forEach(item => {
  if (typeof item.target !== "number") {
    item.target =
      defaultAbilityDimensions.find(dimension => dimension.code === item.code)
        ?.target ?? 90;
  }
  if (typeof item.benchmark !== "number") {
    item.benchmark =
      defaultAbilityDimensions.find(dimension => dimension.code === item.code)
        ?.benchmark ?? 100;
  }
});

export const abilityModelMeta = persistedReactive(
  "edu.teacher.ability-model-meta",
  {
    version: "2026 秋季版",
    scope: "全体专任教师",
    period: "按学期评价"
  }
);

export const teacherTaskTemplates = persistedRef<TaskTemplate[]>(
  "edu.teacher.task-templates",
  [
    {
      id: 1,
      name: "在线精品课资源包建设",
      category: "能力提升",
      target: "专业课教师",
      period: "30 天",
      evidence: "资源包链接、课程章节截图",
      status: "启用"
    },
    {
      id: 2,
      name: "项目化教学案例沉淀",
      category: "教研实践",
      target: "全体专任教师",
      period: "本学期",
      evidence: "教学案例、学生作品或课堂照片",
      status: "启用"
    },
    {
      id: 3,
      name: "人工智能赋能教学培训",
      category: "培训进修",
      target: "青年教师",
      period: "14 天",
      evidence: "结业证书、培训心得",
      status: "启用"
    },
    {
      id: 4,
      name: "校级公开课磨课",
      category: "教研实践",
      target: "骨干教师",
      period: "45 天",
      evidence: "教案、评课记录、视频链接",
      status: "停用"
    }
  ]
);

export const teacherRules = persistedReactive<
  Record<TeacherRuleKey, TeacherRule[]>
>("edu.teacher.rules", {
  lesson: [
    {
      id: 101,
      name: "项目化课程单元教案",
      category: "教案模板",
      scope: "专业课教师",
      cycle: "每教学单元",
      standard: "目标、任务情境、实施过程、评价设计、教学反思",
      evidence: "教案、任务单、课件和课堂练习",
      status: "启用"
    },
    {
      id: 102,
      name: "公共基础课集体备课",
      category: "集体备课",
      scope: "公共基础课教师",
      cycle: "每两周",
      standard: "主备人提交初稿，教研组研讨，组长审核定稿",
      evidence: "教案、研讨纪要、修订记录",
      status: "启用"
    }
  ],
  evaluation: [
    {
      id: 201,
      name: "教学督导听课评价",
      category: "督导评价",
      scope: "全体专任教师",
      cycle: "每学期至少 1 次",
      standard: "教学设计20%、课堂实施35%、学习效果30%、教学规范15%",
      evidence: "听课记录、评分表、改进建议",
      scoreItems: [
        { key: "design", label: "教学设计", weight: 20 },
        { key: "delivery", label: "课堂实施", weight: 35 },
        { key: "outcome", label: "学习效果", weight: 30 },
        { key: "standard", label: "教学规范", weight: 15 }
      ],
      status: "启用"
    },
    {
      id: 202,
      name: "教研组同行互评",
      category: "同行评价",
      scope: "教研组成员",
      cycle: "每学期至少 2 次",
      standard: "课堂组织30%、专业准确性30%、学生参与25%、资源应用15%",
      evidence: "互评表、课堂照片",
      scoreItems: [
        { key: "organization", label: "课堂组织", weight: 30 },
        { key: "accuracy", label: "专业准确性", weight: 30 },
        { key: "engagement", label: "学生参与", weight: 25 },
        { key: "resource", label: "资源应用", weight: 15 }
      ],
      status: "启用"
    }
  ],
  guidance: [
    {
      id: 251,
      name: "学生学习体验反馈",
      category: "学生反馈",
      scope: "全体专任教师",
      cycle: "每学期至少 1 次",
      standard: "学习指导30%、答疑反馈25%、课堂关怀25%、成长支持20%",
      evidence: "匿名反馈汇总、班级指导记录和改进说明",
      scoreItems: [
        { key: "learning", label: "学习指导", weight: 30 },
        { key: "feedback", label: "答疑反馈", weight: 25 },
        { key: "care", label: "课堂关怀", weight: 25 },
        { key: "growth", label: "成长支持", weight: 20 }
      ],
      status: "启用"
    }
  ],
  research: [
    {
      id: 301,
      name: "校级公开课",
      category: "公开课",
      scope: "全体专任教师",
      cycle: "成果认定后计入当学年",
      standard: "校级 10 分、县市级 20 分、省级 40 分、国家级 60 分",
      evidence: "活动通知、教案、视频及获奖证明",
      pointStandards: [
        { level: "校级", points: 10 },
        { level: "县市级", points: 20 },
        { level: "省级", points: 40 },
        { level: "国家级", points: 60 }
      ],
      roleRatios: [
        { role: "负责人", ratio: 100 },
        { role: "核心成员", ratio: 60 },
        { role: "参与成员", ratio: 30 }
      ],
      status: "启用"
    },
    {
      id: 302,
      name: "教育教学课题",
      category: "课题研究",
      scope: "课题负责人及成员",
      cycle: "立项与结题分别认定",
      standard: "主持人按级别计分，核心成员按主持人分值的 60% 计入",
      evidence: "立项文件、结题证书、成果材料",
      pointStandards: [
        { level: "校级", points: 20 },
        { level: "县市级", points: 40 },
        { level: "省级", points: 80 },
        { level: "国家级", points: 120 }
      ],
      roleRatios: [
        { role: "主持人", ratio: 100 },
        { role: "核心成员", ratio: 60 },
        { role: "参与成员", ratio: 30 }
      ],
      status: "启用"
    }
  ],
  training: [
    {
      id: 401,
      name: "专任教师年度培训要求",
      category: "年度达标",
      scope: "全体专任教师",
      cycle: "每学年",
      standard: "年度不少于 48 学时，其中校外培训不少于 16 学时",
      evidence: "签到记录、结业证书或平台学时证明",
      trainingUnit: "学时",
      hoursPerUnit: 1,
      annualTarget: 48,
      annualCap: 0,
      status: "启用"
    },
    {
      id: 402,
      name: "企业实践学时换算",
      category: "学时换算",
      scope: "专业课教师",
      cycle: "按实践项目",
      standard: "企业实践每 1 天计 6 学时，年度最多计入 60 学时",
      evidence: "企业证明、实践日志、考核意见",
      trainingUnit: "天",
      hoursPerUnit: 6,
      annualTarget: 48,
      annualCap: 60,
      status: "启用"
    }
  ]
});

teacherRules.guidance ||= [
  {
    id: 251,
    name: "学生学习体验反馈",
    category: "学生反馈",
    scope: "全体专任教师",
    cycle: "每学期至少 1 次",
    standard: "学习指导30%、答疑反馈25%、课堂关怀25%、成长支持20%",
    evidence: "匿名反馈汇总、班级指导记录和改进说明",
    scoreItems: [
      { key: "learning", label: "学习指导", weight: 30 },
      { key: "feedback", label: "答疑反馈", weight: 25 },
      { key: "care", label: "课堂关怀", weight: 25 },
      { key: "growth", label: "成长支持", weight: 20 }
    ],
    status: "启用"
  }
];

const structuredRuleFallbacks: Record<string, Partial<TeacherRule>> = {
  教学督导听课评价: {
    scoreItems: [
      { key: "design", label: "教学设计", weight: 20 },
      { key: "delivery", label: "课堂实施", weight: 35 },
      { key: "outcome", label: "学习效果", weight: 30 },
      { key: "standard", label: "教学规范", weight: 15 }
    ]
  },
  教研组同行互评: {
    scoreItems: [
      { key: "organization", label: "课堂组织", weight: 30 },
      { key: "accuracy", label: "专业准确性", weight: 30 },
      { key: "engagement", label: "学生参与", weight: 25 },
      { key: "resource", label: "资源应用", weight: 15 }
    ]
  },
  学生学习体验反馈: {
    scoreItems: [
      { key: "learning", label: "学习指导", weight: 30 },
      { key: "feedback", label: "答疑反馈", weight: 25 },
      { key: "care", label: "课堂关怀", weight: 25 },
      { key: "growth", label: "成长支持", weight: 20 }
    ]
  },
  校级公开课: {
    pointStandards: [
      { level: "校级", points: 10 },
      { level: "县市级", points: 20 },
      { level: "省级", points: 40 },
      { level: "国家级", points: 60 }
    ],
    roleRatios: [
      { role: "负责人", ratio: 100 },
      { role: "核心成员", ratio: 60 },
      { role: "参与成员", ratio: 30 }
    ]
  },
  教育教学课题: {
    pointStandards: [
      { level: "校级", points: 20 },
      { level: "县市级", points: 40 },
      { level: "省级", points: 80 },
      { level: "国家级", points: 120 }
    ],
    roleRatios: [
      { role: "主持人", ratio: 100 },
      { role: "核心成员", ratio: 60 },
      { role: "参与成员", ratio: 30 }
    ]
  },
  专任教师年度培训要求: {
    trainingUnit: "学时",
    hoursPerUnit: 1,
    annualTarget: 48,
    annualCap: 0
  },
  企业实践学时换算: {
    trainingUnit: "天",
    hoursPerUnit: 6,
    annualTarget: 48,
    annualCap: 60
  }
};

Object.values(teacherRules).forEach(rules => {
  rules.forEach(rule => {
    const fallback = structuredRuleFallbacks[rule.name];
    if (!fallback) return;
    if (!rule.scoreItems && fallback.scoreItems) {
      rule.scoreItems = fallback.scoreItems.map(item => ({ ...item }));
    }
    if (!rule.pointStandards && fallback.pointStandards) {
      rule.pointStandards = fallback.pointStandards.map(item => ({ ...item }));
    }
    if (!rule.roleRatios && fallback.roleRatios) {
      rule.roleRatios = fallback.roleRatios.map(item => ({ ...item }));
    }
    rule.trainingUnit ??= fallback.trainingUnit;
    rule.hoursPerUnit ??= fallback.hoursPerUnit;
    rule.annualTarget ??= fallback.annualTarget;
    rule.annualCap ??= fallback.annualCap;
  });
});

export const teacherBusinessRecords = persistedRef<
  Record<TeacherBusinessKey, TeacherBusinessRecord[]>
>("edu.teacher.business-records.v2", {
  archive: [
    {
      id: 1001,
      primary: "招生教师演示",
      teacher: "INS-001",
      department: "信息工程系",
      category: "讲师 · 骨干教师",
      date: "2018-08-20",
      deadline: "软件技术专业课",
      metric: "92%",
      summary: "本科，软件设计师，持有 1+X Web 前端开发高级讲师证书。",
      status: "在职",
      education: "本科 · 软件工程",
      phone: "138****7621",
      certificates: "软件设计师；1+X Web前端开发高级讲师",
      achievements: "在线精品课程资源建设研究（校级课题）",
      gender: "男",
      classTeacher: "计应2501",
      certificatesList: [
        {
          name: "软件设计师",
          issuer: "人力资源和社会保障部",
          date: "2025-11"
        },
        {
          name: "1+X Web前端开发高级讲师",
          issuer: "工业和信息化部教育与考试中心",
          date: "2025-06"
        }
      ],
      achievementsList: [
        {
          name: "在线精品课程资源建设研究",
          type: "校级课题",
          level: "校级",
          date: "2026-03"
        }
      ]
    },
    {
      id: 1002,
      primary: "演示人员22",
      teacher: "INS-002",
      department: "信息工程系",
      category: "高级讲师 · 学科带头人",
      date: "2015-08-16",
      deadline: "数字媒体技术专业课",
      metric: "100%",
      summary: "硕士，平面设计师（高级），数字媒体专业群负责人。",
      status: "在职",
      education: "硕士 · 数字媒体艺术",
      phone: "139****3286",
      certificates: "平面设计师（高级）",
      achievements: "省级精品课程 1 项；校级公开课 3 次",
      gender: "女",
      classTeacher: "",
      certificatesList: [
        {
          name: "平面设计师（高级）",
          issuer: "中国轻工业联合会",
          date: "2024-12"
        }
      ],
      achievementsList: [
        {
          name: "省级精品课程",
          type: "精品课程",
          level: "省级",
          date: "2025-12"
        }
      ]
    },
    {
      id: 1003,
      primary: "演示人员49",
      teacher: "INS-003",
      department: "智能制造系",
      category: "高级技师 · 双师型教师",
      date: "2012-09-01",
      deadline: "机械加工技术专业课",
      metric: "88%",
      summary: "数控车工高级技师，具有 6 年企业实践经历。",
      status: "在职",
      education: "本科 · 机械设计制造及其自动化",
      phone: "137****6498",
      certificates: "数控车工高级技师；双师型教师",
      achievements: "产教融合实训教学案例 2 项",
      gender: "男",
      classTeacher: "机电2501",
      certificatesList: [
        {
          name: "数控车工高级技师",
          issuer: "人力资源和社会保障部",
          date: "2023-05"
        },
        {
          name: "双师型教师",
          issuer: "学校教师发展中心",
          date: "2024-06"
        }
      ],
      achievementsList: [
        {
          name: "产教融合实训教学案例",
          type: "教学成果",
          level: "校级",
          date: "2026-08"
        }
      ]
    }
  ],
  lesson: [
    {
      id: 2001,
      primary: "Python 函数与模块单元备课",
      teacher: "招生教师演示",
      department: "信息工程系",
      category: "个人备课",
      date: "2026-09-03",
      deadline: "2026-09-10",
      metric: "材料 4/4",
      summary: "已提交教案、任务单、课件和分层练习。",
      templateName: "项目化课程单元教案",
      status: "已通过"
    },
    {
      id: 2002,
      primary: "短视频分镜设计集体备课",
      teacher: "演示人员22",
      department: "信息工程系",
      category: "集体备课",
      date: "2026-09-06",
      deadline: "2026-09-13",
      metric: "材料 3/4",
      summary: "主备稿已提交，等待教研组成员补充企业案例。",
      templateName: "公共基础课集体备课",
      status: "待审核"
    },
    {
      id: 2003,
      primary: "数控编程实训安全规范备课",
      teacher: "演示人员49",
      department: "智能制造系",
      category: "实训备课",
      date: "2026-09-05",
      deadline: "2026-09-09",
      metric: "材料 2/4",
      summary: "缺少设备点检表和学生分组任务单。",
      templateName: "项目化课程单元教案",
      status: "已退回"
    }
  ],
  evaluation: [
    {
      id: 3001,
      primary: "Python程序设计 · 函数与模块",
      teacher: "招生教师演示",
      department: "信息工程系",
      category: "督导评价",
      date: "2026-09-04",
      deadline: "张立 · 教学督导",
      metric: "95 分",
      summary: "项目任务驱动清晰，学生参与度高。",
      templateName: "教学督导听课评价",
      evaluationScores: {
        design: 96,
        delivery: 95,
        outcome: 95,
        standard: 94
      },
      status: "已完成"
    },
    {
      id: 3002,
      primary: "短视频制作 · 分镜设计",
      teacher: "演示人员22",
      department: "信息工程系",
      category: "同行互评",
      date: "2026-09-12",
      deadline: "刘敏 · 教研组长",
      metric: "待评分",
      summary: "重点观察项目任务组织与作品讲评环节。",
      templateName: "教研组同行互评",
      evaluationScores: {
        organization: null,
        accuracy: null,
        engagement: null,
        resource: null
      },
      status: "待评价"
    },
    {
      id: 3003,
      primary: "数控编程与加工 · 对刀操作",
      teacher: "演示人员49",
      department: "智能制造系",
      category: "实训督导",
      date: "2026-09-18",
      deadline: "陈伟 · 实训督导",
      metric: "待听课",
      summary: "关注实训安全、操作规范和学生分组指导。",
      templateName: "教学督导听课评价",
      evaluationScores: {
        design: null,
        delivery: null,
        outcome: null,
        standard: null
      },
      status: "待安排"
    }
  ],
  guidance: [
    {
      id: 3501,
      primary: "计应2501 学习体验反馈",
      teacher: "招生教师演示",
      department: "信息工程系",
      category: "学生反馈",
      date: "2026-09-08",
      deadline: "计应2501",
      metric: "92 分",
      summary: "学生认可项目指导与课后答疑，建议增加分层学习资源。",
      templateName: "学生学习体验反馈",
      evaluationScores: {
        learning: 94,
        feedback: 92,
        care: 90,
        growth: 91
      },
      status: "已完成"
    },
    {
      id: 3502,
      primary: "数字媒体专业课程学习反馈",
      teacher: "演示人员22",
      department: "信息工程系",
      category: "学生反馈",
      date: "2026-09-09",
      deadline: "数字媒体专业群",
      metric: "96 分",
      summary: "作品点评及时，个别学生希望增加课后在线答疑时段。",
      templateName: "学生学习体验反馈",
      evaluationScores: {
        learning: 97,
        feedback: 95,
        care: 96,
        growth: 95
      },
      status: "已完成"
    },
    {
      id: 3503,
      primary: "机电2501 实训指导反馈",
      teacher: "演示人员49",
      department: "智能制造系",
      category: "学生反馈",
      date: "2026-09-09",
      deadline: "机电2501",
      metric: "待确认",
      summary: "已完成匿名反馈收集，等待教研组确认汇总结果。",
      templateName: "学生学习体验反馈",
      evaluationScores: {
        learning: 90,
        feedback: 88,
        care: 92,
        growth: 89
      },
      status: "待确认"
    }
  ],
  research: [
    {
      id: 4001,
      primary: "在线精品课程资源建设研究",
      teacher: "招生教师演示",
      department: "信息工程系",
      category: "校级课题",
      date: "2026-03-01",
      deadline: "2026-12-20",
      metric: "20 分",
      summary: "已完成中期检查，形成项目化教学案例 3 个。",
      templateName: "教育教学课题",
      researchLevel: "校级",
      researchRole: "主持人",
      researchPoints: 20,
      status: "已认定"
    },
    {
      id: 4002,
      primary: "短视频分镜设计公开课",
      teacher: "演示人员22",
      department: "信息工程系",
      category: "校级公开课",
      date: "2026-09-05",
      deadline: "2026-09-20",
      metric: "10 分",
      summary: "公开课材料已归档，等待教研处审核认定。",
      templateName: "校级公开课",
      researchLevel: "校级",
      researchRole: "负责人",
      researchPoints: 10,
      status: "待审核"
    },
    {
      id: 4003,
      primary: "产教融合实训教学案例",
      teacher: "演示人员49",
      department: "智能制造系",
      category: "教学成果",
      date: "2026-08-25",
      deadline: "2026-10-15",
      metric: "申报中",
      summary: "联合企业工程师完成案例初稿。",
      templateName: "教育教学课题",
      researchLevel: "校级",
      researchRole: "核心成员",
      researchPoints: 12,
      status: "草稿"
    }
  ],
  training: [
    {
      id: 5001,
      primary: "人工智能赋能职业教育教学",
      teacher: "招生教师演示",
      department: "信息工程系",
      category: "校外专题培训",
      date: "2026-08-20",
      deadline: "2026-08-22",
      metric: "16 学时",
      summary: "证书和培训心得已提交，等待学时认定。",
      templateName: "专任教师年度培训要求",
      trainingQuantity: 16,
      trainingUnit: "学时",
      trainingHours: 16,
      status: "待认定"
    },
    {
      id: 5002,
      primary: "数字媒体课程资源开发研修",
      teacher: "演示人员22",
      department: "信息工程系",
      category: "省级网络研修",
      date: "2026-07-01",
      deadline: "2026-07-15",
      metric: "24 学时",
      summary: "完成全部课程与在线考核。",
      templateName: "专任教师年度培训要求",
      trainingQuantity: 24,
      trainingUnit: "学时",
      trainingHours: 24,
      status: "已完成"
    },
    {
      id: 5003,
      primary: "智能制造企业实践",
      teacher: "演示人员49",
      department: "智能制造系",
      category: "企业实践",
      date: "2026-10-08",
      deadline: "2026-10-19",
      metric: "计划 60 学时",
      summary: "拟进入合作企业参与数控加工生产项目。",
      templateName: "企业实践学时换算",
      trainingQuantity: 10,
      trainingUnit: "天",
      trainingHours: 60,
      status: "计划中"
    },
    {
      id: 5004,
      primary: "在线精品课程资源建设研修",
      teacher: "招生教师演示",
      department: "信息工程系",
      category: "校本研修",
      date: "2026-04-10",
      deadline: "2026-04-14",
      metric: "32 学时",
      summary: "培训证书和课程资源作品已完成认定。",
      templateName: "专任教师年度培训要求",
      trainingQuantity: 32,
      trainingUnit: "学时",
      trainingHours: 32,
      status: "已完成"
    },
    {
      id: 5005,
      primary: "职业教育数字化能力提升",
      teacher: "演示人员22",
      department: "信息工程系",
      category: "省级网络研修",
      date: "2026-03-01",
      deadline: "2026-03-20",
      metric: "32 学时",
      summary: "完成在线课程、作业和结业考核。",
      templateName: "专任教师年度培训要求",
      trainingQuantity: 32,
      trainingUnit: "学时",
      trainingHours: 32,
      status: "已完成"
    },
    {
      id: 5006,
      primary: "数控设备维护与安全操作",
      teacher: "演示人员49",
      department: "智能制造系",
      category: "企业实践",
      date: "2026-05-08",
      deadline: "2026-05-13",
      metric: "36 学时",
      summary: "企业实践日志和考核意见已完成认定。",
      templateName: "企业实践学时换算",
      trainingQuantity: 6,
      trainingUnit: "天",
      trainingHours: 36,
      status: "已完成"
    }
  ],
  growth: [
    {
      id: 6001,
      primary: "完成在线精品课第一章资源包",
      teacher: "招生教师演示",
      department: "信息工程系",
      category: "能力提升",
      date: "2026-09-01",
      deadline: "2026-09-20",
      metric: "完成 70%",
      summary: "需提交资源包链接和课程章节截图。",
      templateName: "在线精品课资源包建设",
      status: "进行中"
    },
    {
      id: 6002,
      primary: "提交项目化教学案例",
      teacher: "招生教师演示",
      department: "信息工程系",
      category: "教研实践",
      date: "2026-09-05",
      deadline: "2026-09-30",
      metric: "待提交",
      summary: "完成教学案例、学生作品和课堂照片归档。",
      templateName: "项目化教学案例沉淀",
      status: "待开始"
    },
    {
      id: 6003,
      primary: "完成校级公开课成果归档",
      teacher: "演示人员22",
      department: "信息工程系",
      category: "教研实践",
      date: "2026-09-02",
      deadline: "2026-09-15",
      metric: "待验收",
      summary: "教案、视频及评课记录已经提交。",
      templateName: "项目化教学案例沉淀",
      attachments: ["公开课教案.pdf", "课堂录像.mp4", "评课记录.pdf"],
      status: "待验收"
    },
    {
      id: 6004,
      primary: "参加智能制造产教融合研修",
      teacher: "演示人员49",
      department: "智能制造系",
      category: "培训进修",
      date: "2026-09-08",
      deadline: "2026-10-18",
      metric: "未开始",
      summary: "完成研修并提交企业实践报告。",
      templateName: "人工智能赋能教学培训",
      status: "待开始"
    }
  ]
});

teacherBusinessRecords.value.guidance ||= [
  {
    id: 3501,
    primary: "计应2501 学习体验反馈",
    teacher: "招生教师演示",
    department: "信息工程系",
    category: "学生反馈",
    date: "2026-09-08",
    deadline: "计应2501",
    metric: "92 分",
    summary: "学生认可项目指导与课后答疑，建议增加分层学习资源。",
    templateName: "学生学习体验反馈",
    evaluationScores: {
      learning: 94,
      feedback: 92,
      care: 90,
      growth: 91
    },
    status: "已完成"
  },
  {
    id: 3502,
    primary: "数字媒体专业课程学习反馈",
    teacher: "演示人员22",
    department: "信息工程系",
    category: "学生反馈",
    date: "2026-09-09",
    deadline: "数字媒体专业群",
    metric: "96 分",
    summary: "作品点评及时，个别学生希望增加课后在线答疑时段。",
    templateName: "学生学习体验反馈",
    evaluationScores: {
      learning: 97,
      feedback: 95,
      care: 96,
      growth: 95
    },
    status: "已完成"
  },
  {
    id: 3503,
    primary: "机电2501 实训指导反馈",
    teacher: "演示人员49",
    department: "智能制造系",
    category: "学生反馈",
    date: "2026-09-09",
    deadline: "机电2501",
    metric: "待确认",
    summary: "已完成匿名反馈收集，等待教研组确认汇总结果。",
    templateName: "学生学习体验反馈",
    evaluationScores: {
      learning: 90,
      feedback: 88,
      care: 92,
      growth: 89
    },
    status: "待确认"
  }
];

const teacherIdByName: Record<string, string> = Object.fromEntries(
  teacherBusinessRecords.value.archive.map(item => [item.primary, item.teacher])
);

(
  [
    "lesson",
    "evaluation",
    "guidance",
    "research",
    "training",
    "growth"
  ] as const
).forEach(key => {
  teacherBusinessRecords.value[key].forEach(item => {
    item.teacher = teacherIdByName[item.teacher] || item.teacher;
  });
});

const defaultClassTeacher: Record<string, string> = {
  "INS-001": "计应2501",
  "INS-002": "",
  "INS-003": "机电2501"
};

teacherBusinessRecords.value.archive.forEach(record => {
  record.classTeacher ??= defaultClassTeacher[record.teacher] || "";
  record.certificatesList ||= (record.certificates || "")
    .split(/[；;]/)
    .map(name => name.trim())
    .filter(Boolean)
    .map(name => ({ name, issuer: "待补充", date: "" }));
  record.achievementsList ||= (record.achievements || "")
    .split(/[；;]/)
    .map(name => name.trim())
    .filter(Boolean)
    .map(name => ({ name, type: "教研成果", level: "待认定", date: "" }));
});

Object.values(teacherBusinessRecords.value).forEach(records => {
  records.forEach(record => {
    if (!record.attachments) {
      const submitted = Number(record.metric.match(/材料\s*(\d+)/)?.[1] || 0);
      record.attachments = Array.from(
        { length: submitted },
        (_, index) => `已归档材料${index + 1}`
      );
    }
  });
});

function inferRuleName(key: TeacherRuleKey, record: TeacherBusinessRecord) {
  const rules = teacherRules[key];
  const matched = rules.find(
    item =>
      item.name === record.templateName ||
      item.category === record.category ||
      record.category.includes(item.category) ||
      item.category.includes(record.category)
  );
  if (matched) return matched.name;
  if (key === "research" && /课题/.test(record.category)) {
    return rules.find(item => /课题/.test(item.category))?.name || "";
  }
  if (key === "training" && /企业实践/.test(record.category)) {
    return rules.find(item => item.trainingUnit === "天")?.name || "";
  }
  return rules[0]?.name || "";
}

export function teacherRuleForRecord(
  key: TeacherRuleKey,
  record: TeacherBusinessRecord
) {
  const name = record.templateName || inferRuleName(key, record);
  return teacherRules[key].find(item => item.name === name);
}

export function calculateEvaluationScore(
  record: TeacherBusinessRecord,
  rule = teacherRuleForRecord("evaluation", record)
) {
  const items = rule?.scoreItems || [];
  if (!items.length) return null;
  const scores = record.evaluationScores || {};
  if (
    items.some(
      item =>
        typeof scores[item.key] !== "number" ||
        Number(scores[item.key]) < 0 ||
        Number(scores[item.key]) > 100
    )
  ) {
    return null;
  }
  const totalWeight = items.reduce((sum, item) => sum + item.weight, 0);
  if (!totalWeight) return null;
  return Math.round(
    items.reduce(
      (sum, item) => sum + Number(scores[item.key]) * item.weight,
      0
    ) / totalWeight
  );
}

export function calculateGuidanceScore(record: TeacherBusinessRecord) {
  return calculateEvaluationScore(
    record,
    teacherRuleForRecord("guidance", record)
  );
}

export function calculateResearchPoints(
  record: TeacherBusinessRecord,
  rule = teacherRuleForRecord("research", record)
) {
  const standard = rule?.pointStandards?.find(
    item => item.level === record.researchLevel
  );
  const role = rule?.roleRatios?.find(
    item => item.role === record.researchRole
  );
  if (!standard || !role) return null;
  return Math.round((standard.points * role.ratio) / 100);
}

export function calculateTrainingHours(
  record: TeacherBusinessRecord,
  rule = teacherRuleForRecord("training", record)
) {
  const quantity = Number(record.trainingQuantity || 0);
  if (!rule || quantity <= 0) return null;
  const hours = quantity * Number(rule.hoursPerUnit || 1);
  return rule.annualCap ? Math.min(rule.annualCap, hours) : hours;
}

/**
 * 按规则汇总培训学时。年度上限属于规则周期级约束，不能在每一条培训记录
 * 上分别截断，否则多条企业实践记录会突破年度上限。
 */
export function calculateTrainingHoursForRecords(
  records: TeacherBusinessRecord[]
) {
  const usedByRule = new Map<string, number>();
  return records.reduce((total, record) => {
    const rule = teacherRuleForRecord("training", record);
    const quantity = Number(record.trainingQuantity || 0);
    if (!rule || quantity <= 0) return total;
    const rawHours = quantity * Number(rule.hoursPerUnit || 1);
    const ruleKey = rule.name;
    const used = usedByRule.get(ruleKey) || 0;
    const annualCap = Number(rule.annualCap || 0);
    const countedHours = annualCap
      ? Math.min(rawHours, Math.max(annualCap - used, 0))
      : rawHours;
    usedByRule.set(ruleKey, used + countedHours);
    return total + countedHours;
  }, 0);
}

export function requiredEvidenceItemsForRecord(
  key: TeacherBusinessKey,
  record: TeacherBusinessRecord
) {
  let evidence = "";
  if (key === "growth") {
    evidence =
      teacherTaskTemplates.value.find(item => item.name === record.templateName)
        ?.evidence || record.summary;
  } else if (
    ["lesson", "evaluation", "guidance", "research", "training"].includes(key)
  ) {
    evidence =
      teacherRuleForRecord(key as TeacherRuleKey, record)?.evidence || "";
  }
  return evidence
    .replace(/以及|和|或/g, "、")
    .split(/[、，,；;]/)
    .map(item => item.trim())
    .filter(Boolean);
}

(["lesson", "evaluation", "guidance", "research", "training"] as const).forEach(
  key => {
    teacherBusinessRecords.value[key].forEach(record => {
      if (!record.templateName)
        record.templateName = inferRuleName(key, record);
      if (
        ["evaluation", "guidance"].includes(key) &&
        !record.evaluationScores
      ) {
        const score = Number(record.metric.match(/\d+/)?.[0] || 0);
        const rule = teacherRuleForRecord(key, record);
        record.evaluationScores = Object.fromEntries(
          (rule?.scoreItems || []).map(item => [
            item.key,
            score > 0 ? score : null
          ])
        );
      }
      if (key === "research") {
        record.researchLevel ||=
          record.category.match(/国家级|省级|县市级|校级/)?.[0] || "校级";
        const rule = teacherRuleForRecord("research", record);
        record.researchRole ||= rule?.roleRatios?.[0]?.role || "负责人";
        record.researchPoints =
          calculateResearchPoints(record, rule) ??
          Number(record.metric.match(/\d+/)?.[0] || 0);
      }
      if (key === "training") {
        const rule = teacherRuleForRecord("training", record);
        record.trainingUnit ||= rule?.trainingUnit || "学时";
        if (!record.trainingQuantity) {
          const hours = Number(record.metric.match(/\d+/)?.[0] || 0);
          record.trainingQuantity =
            rule?.trainingUnit === "天" && rule.hoursPerUnit
              ? Math.ceil(hours / rule.hoursPerUnit)
              : hours;
        }
        record.trainingHours =
          calculateTrainingHours(record, rule) ?? record.trainingHours ?? 0;
      }
    });
  }
);

(
  [
    "lesson",
    "evaluation",
    "guidance",
    "research",
    "training",
    "growth"
  ] as const
).forEach(key => {
  teacherBusinessRecords.value[key].forEach(record => {
    const isClosed = ["已通过", "已完成", "已认定", "待验收"].includes(
      record.status
    );
    if (!isClosed || record.attachments?.length) return;
    record.attachments = requiredEvidenceItemsForRecord(key, record).map(
      item => `${item}（已归档）`
    );
  });
});

export function restoreAbilityDimensions() {
  teacherAbilityDimensions.value = defaultAbilityDimensions.map(item => ({
    ...item
  }));
}
