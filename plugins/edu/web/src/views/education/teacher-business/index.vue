<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessageBox, type UploadUserFile } from "element-plus";
import { CircleCheck, EditPen, Plus, Search } from "@element-plus/icons-vue";
import { getEduList } from "@plugins/edu/web/src/api/education";
import { message } from "@/utils/message";
import {
  calculateEvaluationScore,
  calculateGuidanceScore,
  calculateResearchPoints,
  calculateTrainingHours,
  isDateInTeacherPeriod,
  requiredEvidenceItemsForRecord,
  teacherBusinessRecords,
  teacherPeriodRange,
  teacherRules,
  teacherRuleForRecord,
  teacherTaskTemplates,
  type TeacherBusinessKey,
  type TeacherBusinessRecord,
  type TeacherPeriodKey
} from "@plugins/edu/web/src/views/education/teacher-config/mock";

defineOptions({ name: "EduTeacherBusiness" });

type PageConfig = {
  key: TeacherBusinessKey;
  title: string;
  description: string;
  action: string;
  primaryLabel: string;
  teacherLabel: string;
  categoryLabel: string;
  dateLabel: string;
  deadlineLabel: string;
  deadlineIsDate: boolean;
  metricLabel: string;
  summaryLabel: string;
  statuses: string[];
  completedStatuses: string[];
};

type TeacherMaster = {
  name: string;
  instructor_name: string;
  department: string;
  status: string;
  employee?: string;
};

type StudentGroupMaster = {
  name: string;
  student_group_name: string;
};

const route = useRoute();
const pageMap: Record<string, PageConfig> = {
  EduTeacherArchive: {
    key: "archive",
    title: "教师档案",
    description: "基于教师名册补充职称层级、资格证书与专业履历。",
    action: "新增扩展档案",
    primaryLabel: "教师姓名",
    teacherLabel: "档案编号",
    categoryLabel: "职称与层级",
    dateLabel: "入职日期",
    deadlineLabel: "任教学科",
    deadlineIsDate: false,
    metricLabel: "档案完整度",
    summaryLabel: "资格与履历摘要",
    statuses: ["试用", "在职", "离职"],
    completedStatuses: ["在职"]
  },
  EduTeacherLessonPlan: {
    key: "lesson",
    title: "备课管理",
    description: "围绕备课任务、材料提交、审核退回和完成率形成闭环。",
    action: "创建备课任务",
    primaryLabel: "备课主题",
    teacherLabel: "主备教师",
    categoryLabel: "备课类型",
    dateLabel: "创建日期",
    deadlineLabel: "提交期限",
    deadlineIsDate: true,
    metricLabel: "材料进度",
    summaryLabel: "备课说明与材料",
    statuses: ["草稿", "待审核", "已退回", "已通过"],
    completedStatuses: ["已通过"]
  },
  EduTeacherEvaluation: {
    key: "evaluation",
    title: "听评课管理",
    description: "管理听课安排、现场评分、改进反馈和评价结果归档。",
    action: "安排听评课",
    primaryLabel: "课程与课题",
    teacherLabel: "授课教师",
    categoryLabel: "评价类型",
    dateLabel: "听课日期",
    deadlineLabel: "评价人",
    deadlineIsDate: false,
    metricLabel: "评价结果",
    summaryLabel: "评价重点与改进意见",
    statuses: ["待安排", "待评价", "待整改", "已完成"],
    completedStatuses: ["已完成"]
  },
  EduTeacherGuidance: {
    key: "guidance",
    title: "学生指导反馈",
    description: "汇总学生学习体验、教师指导记录和改进反馈。",
    action: "新增指导反馈",
    primaryLabel: "反馈主题",
    teacherLabel: "指导教师",
    categoryLabel: "反馈类型",
    dateLabel: "反馈日期",
    deadlineLabel: "班级",
    deadlineIsDate: false,
    metricLabel: "指导评价",
    summaryLabel: "反馈摘要与改进建议",
    statuses: ["待反馈", "待确认", "已完成"],
    completedStatuses: ["已完成"]
  },
  EduTeacherResearch: {
    key: "research",
    title: "教研管理",
    description: "管理教研活动、课题、公开课和成果申报认定。",
    action: "新增教研项目",
    primaryLabel: "项目或成果名称",
    teacherLabel: "负责人",
    categoryLabel: "教研类型",
    dateLabel: "开始日期",
    deadlineLabel: "结项期限",
    deadlineIsDate: true,
    metricLabel: "认定积分",
    summaryLabel: "项目进展与成果摘要",
    statuses: ["草稿", "待审核", "已退回", "已认定"],
    completedStatuses: ["已认定"]
  },
  EduTeacherTraining: {
    key: "training",
    title: "培训进修",
    description: "管理培训计划、报名、学习记录、证书和学时认定。",
    action: "新增培训记录",
    primaryLabel: "培训项目",
    teacherLabel: "参训教师",
    categoryLabel: "培训类型",
    dateLabel: "开始日期",
    deadlineLabel: "结束日期",
    deadlineIsDate: true,
    metricLabel: "培训学时",
    summaryLabel: "培训内容与证明材料",
    statuses: ["计划中", "进行中", "待认定", "已完成"],
    completedStatuses: ["已完成"]
  },
  EduTeacherGrowthTask: {
    key: "growth",
    title: "成长任务",
    description: "按教师跟踪成长任务的下达、执行、凭证提交、验收和逾期状态。",
    action: "下达成长任务",
    primaryLabel: "任务名称",
    teacherLabel: "执行教师",
    categoryLabel: "任务类型",
    dateLabel: "下达日期",
    deadlineLabel: "截止日期",
    deadlineIsDate: true,
    metricLabel: "当前进度",
    summaryLabel: "完成要求与凭证",
    statuses: ["待开始", "进行中", "待验收", "已退回", "已逾期", "已完成"],
    completedStatuses: ["已完成"]
  }
};

const routePage = computed(
  () => pageMap[String(route.name)] || pageMap.EduTeacherArchive
);
function defaultPeriod(key: TeacherBusinessKey): TeacherPeriodKey {
  if (key === "archive") return "all";
  if (["lesson", "evaluation", "guidance", "growth"].includes(key)) {
    return "term";
  }
  return "academicYear";
}

const period = ref<TeacherPeriodKey>(defaultPeriod(routePage.value.key));
const periodOptions: { label: string; value: TeacherPeriodKey }[] = [
  { label: "全部周期", value: "all" },
  { label: "本周", value: "week" },
  { label: "本学期", value: "term" },
  { label: "本学年", value: "academicYear" }
];
const periodMeta = computed(() => teacherPeriodRange(period.value));
const records = computed(
  () => teacherBusinessRecords.value[routePage.value.key]
);
const teacherMasters = ref<TeacherMaster[]>([]);
const studentGroups = ref<StudentGroupMaster[]>([]);
const teacherMasterOptions = computed(() =>
  teacherMasters.value.length
    ? teacherMasters.value
    : teacherBusinessRecords.value.archive.map(item => ({
        name: item.teacher,
        instructor_name: item.primary,
        department: item.department,
        status: item.status
      }))
);
const masterById = computed(
  () => new Map(teacherMasterOptions.value.map(item => [item.name, item]))
);
const keyword = ref("");
const status = ref("");
const department = ref("");
const drawerVisible = ref(false);
const uploadFiles = ref<UploadUserFile[]>([]);
const form = reactive<TeacherBusinessRecord>({
  id: 0,
  primary: "",
  teacher: "",
  department: "信息工程系",
  category: "",
  date: "",
  deadline: "",
  metric: "",
  summary: "",
  status: "",
  education: "",
  phone: "",
  certificates: "",
  achievements: "",
  gender: "",
  classTeacher: "",
  certificatesList: [],
  achievementsList: [],
  templateName: "",
  evaluationScores: {},
  researchLevel: "",
  researchRole: "",
  researchPoints: 0,
  trainingQuantity: 0,
  trainingUnit: "学时",
  trainingHours: 0
});

const availableTeachers = computed(() =>
  teacherMasterOptions.value.map(item => ({
    label: item.instructor_name,
    value: item.name,
    department: item.department,
    status: item.status
  }))
);
const archiveTeacherOptions = computed(() => {
  const archivedIds = new Set(
    teacherBusinessRecords.value.archive
      .filter(item => item.id !== form.id)
      .map(item => item.teacher)
  );
  return availableTeachers.value.filter(
    item => item.value === form.teacher || !archivedIds.has(item.value)
  );
});
const displayRecords = computed(() =>
  records.value.map(item => {
    const master = masterById.value.get(item.teacher);
    const overdue =
      routePage.value.key === "growth" &&
      !["已完成", "待验收"].includes(item.status) &&
      Boolean(item.deadline) &&
      item.deadline < new Date().toISOString().slice(0, 10);
    return {
      ...item,
      primary:
        routePage.value.key === "archive"
          ? master?.instructor_name || item.primary
          : item.primary,
      department: master?.department || item.department,
      status:
        routePage.value.key === "archive"
          ? master?.status || item.status
          : overdue
            ? "已逾期"
            : item.status
    };
  })
);
const scopedRecords = computed(() =>
  displayRecords.value.filter(item =>
    isDateInTeacherPeriod(item.date, period.value)
  )
);

function teacherName(id: string) {
  return masterById.value.get(id)?.instructor_name || id;
}

const filteredRecords = computed(() => {
  const query = keyword.value.trim().toLowerCase();
  return scopedRecords.value.filter(item => {
    const matchesKeyword =
      !query ||
      [
        item.primary,
        teacherName(item.teacher),
        item.category,
        item.summary
      ].some(value => value.toLowerCase().includes(query));
    return (
      matchesKeyword &&
      (!status.value || item.status === status.value) &&
      (!department.value || item.department === department.value)
    );
  });
});
const completedCount = computed(
  () =>
    scopedRecords.value.filter(item =>
      routePage.value.completedStatuses.includes(item.status)
    ).length
);
const pendingCount = computed(
  () => scopedRecords.value.length - completedCount.value
);
const completionRate = computed(() =>
  scopedRecords.value.length
    ? Math.round((completedCount.value / scopedRecords.value.length) * 100)
    : 0
);
const templateOptions = computed(() => {
  if (routePage.value.key === "growth") {
    return teacherTaskTemplates.value
      .filter(item => item.status === "启用")
      .map(item => ({
        label: item.name,
        value: item.name,
        category: item.category,
        evidence: item.evidence,
        period: item.period
      }));
  }
  if (
    ["lesson", "evaluation", "guidance", "research", "training"].includes(
      routePage.value.key
    )
  ) {
    const rules =
      teacherRules[
        routePage.value.key as
          "lesson" | "evaluation" | "guidance" | "research" | "training"
      ];
    return rules
      .filter(item => item.status === "启用")
      .map(item => ({
        label: item.name,
        value: item.name,
        category: item.category,
        evidence: item.evidence || item.standard,
        period: item.cycle
      }));
  }
  return [];
});
const selectedRule = computed(() => {
  if (
    !["evaluation", "guidance", "research", "training"].includes(
      routePage.value.key
    )
  ) {
    return undefined;
  }
  return teacherRules[
    routePage.value.key as "evaluation" | "guidance" | "research" | "training"
  ].find(item => item.name === form.templateName);
});
const structuredMetric = computed(() => {
  if (routePage.value.key === "evaluation") {
    const score = calculateEvaluationScore(form, selectedRule.value);
    return score === null ? "评分未完成" : `${score} 分`;
  }
  if (routePage.value.key === "guidance") {
    const score = calculateGuidanceScore(form);
    return score === null ? "反馈评分未完成" : `${score} 分`;
  }
  if (routePage.value.key === "research") {
    const points = calculateResearchPoints(form, selectedRule.value);
    return points === null ? "待选择级别和角色" : `${points} 分`;
  }
  if (routePage.value.key === "training") {
    const hours = calculateTrainingHours(form, selectedRule.value);
    return hours === null ? "待填写培训数量" : `${hours} 学时`;
  }
  return form.metric;
});

async function loadTeacherMasters() {
  try {
    const [teacherResult, groupResult] = await Promise.all([
      getEduList({ entity: "instructor", page: 1, pageSize: 100 }),
      getEduList({ entity: "studentGroup", page: 1, pageSize: 100 })
    ]);
    teacherMasters.value = teacherResult.data.list as TeacherMaster[];
    studentGroups.value = groupResult.data.list as StudentGroupMaster[];
  } catch {
    teacherMasters.value = [];
    studentGroups.value = [];
  }
}

function syncTeacherMaster(id: string) {
  const master = masterById.value.get(id);
  if (!master) return;
  form.teacher = master.name;
  form.department = master.department;
  if (routePage.value.key === "archive") {
    form.primary = master.instructor_name;
    form.status = master.status;
  }
}

watch(
  () => [route.name, route.query.recordId],
  () => {
    keyword.value = "";
    status.value = "";
    department.value = "";
    period.value = defaultPeriod(routePage.value.key);
    drawerVisible.value = false;
    openLinkedRecord();
  }
);

onMounted(async () => {
  await loadTeacherMasters();
  openLinkedRecord();
});

function resetForm() {
  uploadFiles.value = [];
  Object.assign(form, {
    id: 0,
    primary: "",
    teacher: "",
    department: "信息工程系",
    category: "",
    date: new Date().toISOString().slice(0, 10),
    deadline: "",
    metric: "",
    summary: "",
    status: routePage.value.statuses[0],
    education: "",
    phone: "",
    certificates: "",
    achievements: "",
    gender: "",
    classTeacher: "",
    certificatesList: [],
    achievementsList: [],
    templateName: "",
    evaluationScores: {},
    researchLevel: "",
    researchRole: "",
    researchPoints: 0,
    trainingQuantity: 0,
    trainingUnit: "学时",
    trainingHours: 0
  });
}

function applyTemplate(templateName: string) {
  const template = templateOptions.value.find(
    item => item.value === templateName
  );
  if (!template) return;
  form.category = template.category;
  form.summary = template.evidence;
  if (routePage.value.key === "growth" && !form.primary) {
    form.primary = template.label;
  }
  if (!form.deadline && /^\d+\s*天$/.test(template.period)) {
    const date = new Date();
    date.setDate(date.getDate() + Number(template.period.match(/\d+/)?.[0]));
    form.deadline = date.toISOString().slice(0, 10);
  }
  const rule = selectedRule.value;
  if (["evaluation", "guidance"].includes(routePage.value.key)) {
    form.evaluationScores = Object.fromEntries(
      (rule?.scoreItems || []).map(item => [item.key, null])
    );
  }
  if (routePage.value.key === "research") {
    form.researchLevel = rule?.pointStandards?.[0]?.level || "";
    form.researchRole = rule?.roleRatios?.[0]?.role || "";
  }
  if (routePage.value.key === "training") {
    form.trainingUnit = rule?.trainingUnit || "学时";
    form.trainingQuantity = 0;
  }
}

function openForm(row?: any) {
  resetForm();
  if (row) {
    // 表格中的成长任务可能展示“已逾期”派生状态，编辑时回到原始记录，
    // 避免把展示状态误写成业务状态。
    const sourceRow =
      row.id && records.value.find(item => item.id === row.id)
        ? records.value.find(item => item.id === row.id)
        : row;
    Object.assign(form, sourceRow, {
      evaluationScores: { ...(sourceRow.evaluationScores || {}) },
      certificatesList: (sourceRow.certificatesList || []).map((item: any) => ({
        ...item
      })),
      achievementsList: (sourceRow.achievementsList || []).map((item: any) => ({
        ...item
      }))
    });
    if (!form.templateName && templateOptions.value.length) {
      form.templateName =
        templateOptions.value.find(item => item.category === form.category)
          ?.value || "";
    }
    syncTeacherMaster(form.teacher);
    uploadFiles.value = (sourceRow.attachments || []).map(
      (name: string, index: number) => ({
        name,
        uid: Number(`${sourceRow.id}${index + 1}`),
        status: "success"
      })
    );
  }
  drawerVisible.value = true;
}

function openLinkedRecord() {
  const recordId = Number(route.query.recordId || 0);
  if (!recordId) return;
  const record = records.value.find(item => item.id === recordId);
  if (record) openForm(record);
}

function setEvaluationScore(key: string, value?: number) {
  form.evaluationScores ||= {};
  form.evaluationScores[key] = typeof value === "number" ? value : null;
}

function addCertificate() {
  form.certificatesList ||= [];
  form.certificatesList.push({ name: "", issuer: "", date: "" });
}

function addAchievement() {
  form.achievementsList ||= [];
  form.achievementsList.push({ name: "", type: "", level: "", date: "" });
}

function syncStructuredMetric(record: TeacherBusinessRecord) {
  if (routePage.value.key === "evaluation") {
    const score = calculateEvaluationScore(
      record,
      teacherRuleForRecord("evaluation", record)
    );
    record.metric = score === null ? "待评分" : `${score} 分`;
  }
  if (routePage.value.key === "guidance") {
    const score = calculateGuidanceScore(record);
    record.metric = score === null ? "待评分" : `${score} 分`;
  }
  if (routePage.value.key === "research") {
    const points = calculateResearchPoints(
      record,
      teacherRuleForRecord("research", record)
    );
    record.researchPoints = points ?? 0;
    record.metric = points === null ? "待认定" : `${points} 分`;
  }
  if (routePage.value.key === "training") {
    const hours = calculateTrainingHours(
      record,
      teacherRuleForRecord("training", record)
    );
    record.trainingHours = hours ?? 0;
    record.metric = hours === null ? "待核算" : `${hours} 学时`;
  }
}

function canCompleteStructuredRecord(
  record: TeacherBusinessRecord,
  nextStatus: string
) {
  if (
    routePage.value.key === "evaluation" &&
    nextStatus === "已完成" &&
    calculateEvaluationScore(record) === null
  ) {
    message("请完成所有评分指标后再归档评价", { type: "warning" });
    return false;
  }
  if (
    routePage.value.key === "guidance" &&
    nextStatus === "已完成" &&
    calculateGuidanceScore(record) === null
  ) {
    message("请完成所有学生反馈指标后再确认结果", { type: "warning" });
    return false;
  }
  if (
    routePage.value.key === "research" &&
    nextStatus === "已认定" &&
    calculateResearchPoints(record) === null
  ) {
    message("请选择成果级别和参与角色后再认定", { type: "warning" });
    return false;
  }
  if (
    routePage.value.key === "training" &&
    nextStatus === "已完成" &&
    calculateTrainingHours(record) === null
  ) {
    message("请填写培训数量并完成学时核算后再认定", { type: "warning" });
    return false;
  }
  const evidenceRequired =
    (routePage.value.key === "lesson" && nextStatus === "已通过") ||
    (["evaluation", "guidance", "training"].includes(routePage.value.key) &&
      nextStatus === "已完成") ||
    (routePage.value.key === "research" && nextStatus === "已认定") ||
    (routePage.value.key === "growth" &&
      ["待验收", "已完成"].includes(nextStatus));
  if (evidenceRequired) {
    const requiredItems = requiredEvidenceItemsForRecord(
      routePage.value.key,
      record
    );
    if (
      requiredItems.length &&
      (record.attachments?.length || 0) < requiredItems.length
    ) {
      message(
        `还需提交 ${requiredItems.length - (record.attachments?.length || 0)} 项凭证材料`,
        { type: "warning" }
      );
      return false;
    }
  }
  return true;
}

function saveRecord() {
  if (!form.primary.trim() || !form.teacher.trim() || !form.category.trim()) {
    message("请填写名称、教师和类型", { type: "warning" });
    return;
  }
  if (routePage.value.key === "archive") {
    const master = masterById.value.get(form.teacher);
    if (!master) {
      message("请选择教师名册中的已有教师", { type: "warning" });
      return;
    }
    const duplicate = records.value.some(
      item => item.teacher === form.teacher && item.id !== form.id
    );
    if (duplicate) {
      message("该教师已有扩展档案，不能重复创建", { type: "warning" });
      return;
    }
    syncTeacherMaster(form.teacher);
    form.certificatesList = (form.certificatesList || []).filter(item =>
      item.name.trim()
    );
    form.achievementsList = (form.achievementsList || []).filter(item =>
      item.name.trim()
    );
    form.certificates = form.certificatesList.map(item => item.name).join("；");
    form.achievements = form.achievementsList.map(item => item.name).join("；");
  } else if (!masterById.value.has(form.teacher)) {
    message("请选择教师名册中的教师", { type: "warning" });
    return;
  } else {
    syncTeacherMaster(form.teacher);
  }
  if (routePage.value.key !== "archive" && !form.templateName) {
    message("请选择配置管理中已启用的模板或方案", { type: "warning" });
    return;
  }
  form.attachments = uploadFiles.value.map(item => item.name);
  syncStructuredMetric(form);
  if (!canCompleteStructuredRecord(form, form.status)) return;
  if (form.id) {
    const index = records.value.findIndex(item => item.id === form.id);
    if (index >= 0) {
      records.value.splice(index, 1, { ...form });
    }
  } else {
    records.value.unshift({ ...form, id: Date.now() });
  }
  drawerVisible.value = false;
  message(`${routePage.value.title}记录已保存`, { type: "success" });
}

function nextStatus(current: string) {
  const flow: Partial<Record<TeacherBusinessKey, Record<string, string>>> = {
    lesson: { 草稿: "待审核", 已退回: "待审核", 待审核: "已通过" },
    evaluation: {
      待安排: "待评价",
      待评价: "已完成",
      待整改: "已完成"
    },
    guidance: { 待反馈: "待确认", 待确认: "已完成" },
    research: { 草稿: "待审核", 已退回: "待审核", 待审核: "已认定" },
    training: { 计划中: "进行中", 进行中: "待认定", 待认定: "已完成" },
    growth: {
      待开始: "进行中",
      进行中: "待验收",
      已逾期: "待验收",
      已退回: "待验收",
      待验收: "已完成"
    }
  };
  return flow[routePage.value.key]?.[current];
}

function advanceRecord(row: any) {
  const next = nextStatus(row.status);
  if (!next) return;
  const record = records.value.find(item => item.id === row.id);
  if (!record || !canCompleteStructuredRecord(record, next)) return;
  syncStructuredMetric(record);
  record.status = next;
  message(`状态已更新为“${next}”`, { type: "success" });
}

function rejectionStatus(current: string) {
  if (routePage.value.key === "evaluation" && current === "待评价") {
    return "待整改";
  }
  if (
    ["lesson", "research"].includes(routePage.value.key) &&
    current === "待审核"
  ) {
    return "已退回";
  }
  if (routePage.value.key === "growth" && current === "待验收") {
    return "已退回";
  }
  return "";
}

function rejectRecord(row: any) {
  const next = rejectionStatus(row.status);
  if (!next) return;
  const record = records.value.find(item => item.id === row.id);
  if (!record) return;
  record.status = next;
  message(`记录已退回，状态更新为“${next}”`, { type: "warning" });
}

function removeRecord(row: any) {
  if (routePage.value.key === "archive") {
    const relatedCount = (
      [
        "lesson",
        "evaluation",
        "guidance",
        "research",
        "training",
        "growth"
      ] as const
    ).reduce(
      (sum, key) =>
        sum +
        teacherBusinessRecords.value[key].filter(
          item => item.teacher === row.teacher
        ).length,
      0
    );
    if (relatedCount) {
      message(`该教师关联 ${relatedCount} 条业务记录，不能直接删除档案`, {
        type: "warning"
      });
      return;
    }
  }
  ElMessageBox.confirm(`确认删除“${row.primary}”？`, "提示", {
    confirmButtonClass: "app-button-danger",
    type: "warning"
  }).then(() => {
    const index = records.value.findIndex(item => item.id === row.id);
    if (index >= 0) records.value.splice(index, 1);
    message("记录已删除", { type: "success" });
  });
}

function statusType(value: string) {
  if (["已完成", "已通过", "已认定", "在职"].includes(value)) {
    return "success";
  }
  if (["已退回", "离职", "待整改", "已逾期"].includes(value)) {
    return "danger";
  }
  if (["待审核", "待评价", "待认定", "待验收"].includes(value)) {
    return "warning";
  }
  return "info";
}
</script>

<template>
  <div class="teacher-business-page">
    <el-alert
      title="原型演示：本页包含尚未接入后端的区域，示例记录不代表真实业务数据。"
      type="warning"
      :closable="false"
      show-icon
      class="mb-4"
    />
    <section class="summary-grid">
      <article class="summary-card">
        <span>记录总数</span>
        <strong>{{ scopedRecords.length }}<small> 条</small></strong>
        <p>{{ periodMeta.label }}内的业务记录</p>
      </article>
      <article class="summary-card">
        <span>待处理</span>
        <strong class="warning">{{ pendingCount }}<small> 条</small></strong>
        <p>仍需提交、审核或认定</p>
      </article>
      <article class="summary-card">
        <span>已完成</span>
        <strong class="success">{{ completedCount }}<small> 条</small></strong>
        <p>已完成当前业务闭环</p>
      </article>
      <article class="summary-card progress-card">
        <div>
          <span>整体完成率</span>
          <b>{{ completionRate }}%</b>
        </div>
        <el-progress
          :percentage="completionRate"
          :show-text="false"
          :stroke-width="8"
          color="#36a985"
        />
      </article>
    </section>

    <section class="panel-card">
      <div class="toolbar">
        <div class="toolbar-title">
          <h2>{{ routePage.title }}</h2>
        </div>
        <el-button data-action="primary" type="primary" :icon="Plus" @click="openForm()">
          {{ routePage.action }}
        </el-button>
      </div>
      <div class="query-bar">
        <el-select
          v-if="routePage.key !== 'archive'"
          v-model="period"
          placeholder="统计周期"
          class="period-select"
        >
          <el-option
            v-for="item in periodOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-input
          v-model="keyword"
          clearable
          :prefix-icon="Search"
          placeholder="搜索名称、教师或摘要"
        />
        <el-select v-model="department" clearable placeholder="所属部门">
          <el-option label="信息工程系" value="信息工程系" />
          <el-option label="智能制造系" value="智能制造系" />
          <el-option label="公共基础部" value="公共基础部" />
        </el-select>
        <el-select v-model="status" clearable placeholder="状态">
          <el-option
            v-for="item in routePage.statuses"
            :key="item"
            :label="item"
            :value="item"
          />
        </el-select>
      </div>

      <el-table :data="filteredRecords" class="business-table">
        <el-table-column
          prop="primary"
          :label="routePage.primaryLabel"
          min-width="220"
          fixed="left"
        >
          <template #default="{ row }">
            <button class="primary-link" @click="openForm(row)">
              {{ row.primary }}
            </button>
          </template>
        </el-table-column>
        <el-table-column
          prop="teacher"
          :label="routePage.teacherLabel"
          min-width="130"
        >
          <template #default="{ row }">
            <span v-if="routePage.key === 'archive'">{{ row.teacher }}</span>
            <span v-else>{{ teacherName(row.teacher) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="department" label="所属部门" min-width="130" />
        <el-table-column
          prop="category"
          :label="routePage.categoryLabel"
          min-width="150"
        />
        <el-table-column
          v-if="routePage.key !== 'archive'"
          prop="templateName"
          label="关联模板/方案"
          min-width="190"
        >
          <template #default="{ row }">
            {{ row.templateName || row.category }}
          </template>
        </el-table-column>
        <el-table-column
          prop="date"
          :label="routePage.dateLabel"
          min-width="120"
        />
        <el-table-column
          prop="deadline"
          :label="routePage.deadlineLabel"
          min-width="140"
        />
        <el-table-column
          prop="metric"
          :label="routePage.metricLabel"
          min-width="110"
        />
        <el-table-column
          prop="summary"
          :label="routePage.summaryLabel"
          min-width="240"
          show-overflow-tooltip
        />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" effect="light">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" fixed="right" width="275">
          <template #default="{ row }">
            <el-button
              data-action="edit"
              link
              type="primary"
              :icon="EditPen"
              @click="openForm(row)"
            >
              编辑
            </el-button>
            <el-button
              data-action="primary"
              v-if="nextStatus(row.status)"
              link
              type="success"
              :icon="CircleCheck"
              @click="advanceRecord(row)"
            >
              推进至{{ nextStatus(row.status) }}
            </el-button>
            <el-button
              data-action="warning"
              v-if="rejectionStatus(row.status)"
              link
              type="warning"
              @click="rejectRecord(row)"
            >
              退回
            </el-button>
            <el-button data-action="danger" link type="danger" @click="removeRecord(row)">
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <el-drawer
      v-model="drawerVisible"
      :title="form.id ? `编辑${routePage.title}记录` : routePage.action"
      :size="routePage.key === 'archive' ? '760px' : '520px'"
    >
      <el-form label-width="110px">
        <template v-if="routePage.key === 'archive'">
          <el-form-item label="关联教师" required>
            <el-select
              v-model="form.teacher"
              filterable
              class="w-full"
              placeholder="选择教师名册中的教师"
              @change="syncTeacherMaster"
            >
              <el-option
                v-for="item in archiveTeacherOptions"
                :key="item.value"
                :label="`${item.label} · ${item.value}`"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="教师姓名">
            <el-input :model-value="form.primary" disabled />
          </el-form-item>
          <el-form-item label="档案编号">
            <el-input :model-value="form.teacher" disabled />
          </el-form-item>
          <el-form-item label="性别">
            <el-select v-model="form.gender" class="w-full" clearable>
              <el-option label="男" value="男" />
              <el-option label="女" value="女" />
            </el-select>
          </el-form-item>
          <el-form-item label="班主任班级">
            <el-select
              v-model="form.classTeacher"
              class="w-full"
              clearable
              filterable
              placeholder="未担任班主任"
            >
              <el-option
                v-for="item in studentGroups"
                :key="item.name"
                :label="item.student_group_name || item.name"
                :value="item.name"
              />
            </el-select>
          </el-form-item>
        </template>
        <template v-else>
          <el-form-item :label="routePage.primaryLabel" required>
            <el-input v-model="form.primary" placeholder="请输入名称" />
          </el-form-item>
          <el-form-item :label="routePage.teacherLabel" required>
            <el-select
              v-model="form.teacher"
              filterable
              class="w-full"
              placeholder="选择教师名册中的教师"
              @change="syncTeacherMaster"
            >
              <el-option
                v-for="item in availableTeachers"
                :key="item.value"
                :label="`${item.label} · ${item.value}`"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
        </template>
        <el-form-item label="所属部门">
          <el-input
            v-if="routePage.key === 'archive'"
            :model-value="form.department"
            disabled
          />
          <el-select v-else v-model="form.department" class="w-full">
            <el-option label="信息工程系" value="信息工程系" />
            <el-option label="智能制造系" value="智能制造系" />
            <el-option label="公共基础部" value="公共基础部" />
          </el-select>
        </el-form-item>
        <el-form-item :label="routePage.categoryLabel" required>
          <el-input v-model="form.category" placeholder="请输入类型" />
        </el-form-item>
        <el-form-item v-if="templateOptions.length" label="关联模板/方案">
          <el-select
            v-model="form.templateName"
            filterable
            class="w-full"
            placeholder="选择配置管理中启用的规则"
            @change="applyTemplate"
          >
            <el-option
              v-for="item in templateOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item :label="routePage.dateLabel">
          <el-date-picker
            v-model="form.date"
            type="date"
            value-format="YYYY-MM-DD"
            class="w-full"
          />
        </el-form-item>
        <el-form-item :label="routePage.deadlineLabel">
          <el-date-picker
            v-if="routePage.deadlineIsDate"
            v-model="form.deadline"
            type="date"
            value-format="YYYY-MM-DD"
            class="w-full"
          />
          <el-input v-else v-model="form.deadline" placeholder="请输入内容" />
        </el-form-item>
        <el-form-item
          v-if="['evaluation', 'guidance'].includes(routePage.key)"
          label="评分明细"
          required
        >
          <div class="structured-fields">
            <div
              v-for="item in selectedRule?.scoreItems || []"
              :key="item.key"
              class="score-field"
            >
              <span>{{ item.label }}（{{ item.weight }}%）</span>
              <el-input-number
                :model-value="form.evaluationScores?.[item.key] ?? undefined"
                :min="0"
                :max="100"
                controls-position="right"
                @update:model-value="
                  value => setEvaluationScore(item.key, value)
                "
              />
            </div>
          </div>
        </el-form-item>
        <template v-if="routePage.key === 'research'">
          <el-form-item label="成果级别" required>
            <el-select v-model="form.researchLevel" class="w-full">
              <el-option
                v-for="item in selectedRule?.pointStandards || []"
                :key="item.level"
                :label="`${item.level} · ${item.points} 分`"
                :value="item.level"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="参与角色" required>
            <el-select v-model="form.researchRole" class="w-full">
              <el-option
                v-for="item in selectedRule?.roleRatios || []"
                :key="item.role"
                :label="`${item.role} · ${item.ratio}%`"
                :value="item.role"
              />
            </el-select>
          </el-form-item>
        </template>
        <el-form-item
          v-if="routePage.key === 'training'"
          :label="`培训${selectedRule?.trainingUnit || '学时'}`"
          required
        >
          <el-input-number
            v-model="form.trainingQuantity"
            :min="0"
            :step="1"
            controls-position="right"
          />
          <span class="calculation-tip">
            × {{ selectedRule?.hoursPerUnit || 1 }} 学时，按规则最多计
            {{ selectedRule?.annualCap || "不限" }} 学时
          </span>
        </el-form-item>
        <el-form-item :label="routePage.metricLabel">
          <el-input
            v-if="
              ['evaluation', 'guidance', 'research', 'training'].includes(
                routePage.key
              )
            "
            :model-value="structuredMetric"
            disabled
          />
          <el-input
            v-else
            v-model="form.metric"
            placeholder="请输入完成进度或统计值"
          />
        </el-form-item>
        <template v-if="routePage.key === 'archive'">
          <el-form-item label="学历与专业">
            <el-input
              v-model="form.education"
              placeholder="例如：本科 · 软件工程"
            />
          </el-form-item>
          <el-form-item label="联系方式">
            <el-input v-model="form.phone" placeholder="请输入联系方式" />
          </el-form-item>
          <el-form-item label="资格与证书">
            <div class="archive-structured-list">
              <div
                v-for="(item, index) in form.certificatesList"
                :key="index"
                class="archive-structured-item certificate-fields"
              >
                <el-input v-model="item.name" placeholder="证书名称" />
                <el-input v-model="item.issuer" placeholder="发证机构" />
                <el-date-picker
                  v-model="item.date"
                  type="month"
                  value-format="YYYY-MM"
                  placeholder="取得时间"
                />
                <el-button
                  data-action="danger"
                  link
                  type="danger"
                  @click="form.certificatesList?.splice(index, 1)"
                  >删除</el-button
                >
              </div>
              <el-button data-action="primary" link type="primary" @click="addCertificate"
                >+ 添加证书</el-button
              >
            </div>
          </el-form-item>
          <el-form-item label="科研教研成果">
            <div class="archive-structured-list">
              <div
                v-for="(item, index) in form.achievementsList"
                :key="index"
                class="archive-structured-item achievement-fields"
              >
                <el-input v-model="item.name" placeholder="成果名称" />
                <el-input v-model="item.type" placeholder="成果类型" />
                <el-input v-model="item.level" placeholder="成果级别" />
                <el-date-picker
                  v-model="item.date"
                  type="month"
                  value-format="YYYY-MM"
                  placeholder="认定时间"
                />
                <el-button
                  data-action="danger"
                  link
                  type="danger"
                  @click="form.achievementsList?.splice(index, 1)"
                  >删除</el-button
                >
              </div>
              <el-button data-action="primary" link type="primary" @click="addAchievement"
                >+ 添加成果</el-button
              >
            </div>
          </el-form-item>
        </template>
        <el-form-item :label="routePage.summaryLabel">
          <el-input
            v-model="form.summary"
            type="textarea"
            :rows="4"
            placeholder="请输入说明、材料或改进意见"
          />
        </el-form-item>
        <el-form-item label="附件材料">
          <el-upload
            v-model:file-list="uploadFiles"
            :auto-upload="false"
            :limit="10"
            multiple
          >
            <el-button data-action="neutral">选择文件</el-button>
          </el-upload>
        </el-form-item>
        <el-form-item label="状态">
          <el-input
            v-if="routePage.key === 'archive'"
            :model-value="form.status"
            disabled
          />
          <el-select v-else v-model="form.status" class="w-full">
            <el-option
              v-for="item in routePage.statuses"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="drawerVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" @click="saveRecord">保存</el-button>
      </template>
    </el-drawer>
  </div>
</template>

<style lang="scss" scoped>
.teacher-business-page {
  box-sizing: border-box;
  min-width: 0;
  color: #1d3557;
}

.toolbar-title h2 {
  margin: 0;
  font-size: 17px;
  color: #234766;
}

.toolbar-title p,
.summary-card p {
  margin: 7px 0 0;
  font-size: 12px;
  color: #8496aa;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr) 1.5fr;
  gap: 16px;
  margin-bottom: 18px;
}

.summary-card,
.panel-card {
  background: var(--el-bg-color);
  border: 1px solid #e8eef6;
  border-radius: 14px;
  box-shadow: 0 6px 20px rgb(33 70 115 / 5%);
}

.summary-card {
  min-height: 112px;
  padding: 19px 21px;
}

.summary-card > span,
.progress-card span {
  font-size: 13px;
  color: #8092aa;
}

.summary-card strong {
  display: block;
  margin-top: 7px;
  font-size: 27px;
  color: #2468a8;
}

.summary-card strong small {
  font-size: 12px;
  font-weight: 400;
  color: #8293a8;
}

.summary-card strong.warning {
  color: #db8e28;
}

.summary-card strong.success {
  color: #2f9a79;
}

.progress-card {
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.progress-card > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
}

.progress-card b {
  font-size: 20px;
  color: #2f9a79;
}

.panel-card {
  padding: 23px 25px;
  overflow: hidden;
}

.toolbar {
  display: flex;
  gap: 20px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18px;
}

.query-bar {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
  margin-bottom: 18px;
}

.query-bar .el-input {
  width: 250px;
}

.query-bar .el-select {
  width: 135px;
}

.query-bar .period-select {
  width: 120px;
}

.business-table :deep(th.el-table__cell) {
  color: #7189a3;
  background: #f6f9fc;
}

.primary-link {
  padding: 0;
  font-size: 13px;
  font-weight: 600;
  color: #2468a8;
  cursor: pointer;
  background: none;
  border: 0;
}

.upload-tip {
  margin-top: 6px;
  font-size: 11px;
  color: #94a3b5;
}

.structured-fields {
  width: 100%;
}

.score-field {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 7px 0;
  border-bottom: 1px dashed #e7edf4;
}

.score-field > span,
.calculation-tip {
  font-size: 12px;
  color: #7088a2;
}

.score-field .el-input-number {
  width: 130px;
}

.calculation-tip {
  margin-left: 10px;
}

.archive-structured-list {
  width: 100%;
}

.archive-structured-item {
  display: grid;
  gap: 8px;
  align-items: center;
  padding: 10px;
  margin-bottom: 9px;
  background: #f7f9fc;
  border: 1px solid #e8eef5;
  border-radius: 9px;
}

.certificate-fields {
  grid-template-columns: 1fr 1fr 140px 34px;
}

.achievement-fields {
  grid-template-columns: 1.35fr 0.8fr 0.7fr 140px 34px;
}

.archive-structured-item :deep(.el-date-editor) {
  width: 100%;
}

@media (width <= 1100px) {
  .summary-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .toolbar {
    align-items: flex-start;
  }

  .query-bar {
    flex-wrap: wrap;
    justify-content: flex-end;
  }
}

@media (width <= 700px) {
  .toolbar {
    flex-direction: column;
    align-items: flex-start;
  }

  .toolbar > .el-button,
  .query-bar,
  .query-bar .el-input,
  .query-bar .el-select {
    width: 100%;
  }

  .summary-grid {
    grid-template-columns: 1fr;
  }

  .panel-card {
    padding: 17px;
    overflow-x: auto;
  }

  .business-table {
    min-width: 1200px;
  }
}
</style>
