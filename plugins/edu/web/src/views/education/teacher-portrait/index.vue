<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { getEduList, getEduOptions } from "@plugins/edu/web/src/api/education";
import {
  createPortraitGrowth,
  getPortraitOverview,
  getPortraitOverviewTeachers,
  type PortraitGrowth,
  type PortraitOverview
} from "@plugins/edu/web/src/api/educationPortrait";
import { useUserStoreHook } from "@/store/modules/user";
import { hasPerms } from "@/utils/auth";
import {
  Calendar,
  CircleCheck,
  Clock,
  Document,
  MagicStick,
  Medal,
  Plus,
  Reading
} from "@element-plus/icons-vue";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import {
  abilityModelMeta,
  calculateEvaluationScore,
  calculateGuidanceScore,
  calculateResearchPoints,
  calculateTrainingHoursForRecords,
  isDateInTeacherPeriod,
  teacherAbilityDimensions,
  teacherBusinessRecords,
  teacherPeriodContext,
  teacherPeriodRange,
  teacherRules
} from "../teacher-config/mock";
import type { TeacherBusinessRecord } from "../teacher-config/mock";
import {
  fetchPortraitGrowths,
  hydratePortrait,
  hydratePersonalPortrait,
  portraitNotice,
  portraitLoading,
  portraitReady,
  portraitState,
  radarOfSnapshot
} from "./store";
import AiGrowthCompanion from "./AiGrowthCompanion.vue";
import TeachingAssessmentDialog from "./TeachingAssessmentDialog.vue";
import AiScoreAttributionDrawer from "./AiScoreAttributionDrawer.vue";
import AbilityRadar from "./AbilityRadar.vue";

const assistantName = __PRODUCT_BRANDING__.assistant_name;

defineOptions({ name: "EduTeacherPortrait" });

type TaskStatus =
  "待开始" | "进行中" | "待验收" | "已退回" | "已逾期" | "已完成" | "已关闭";

type GrowthTask = {
  id: string | number;
  title: string;
  period: string;
  status: TaskStatus;
  kind: string;
  evidence?: string;
  progress?: number;
  dueDate?: string | null;
};

type TeacherProfile = {
  id: string;
  name: string;
  gender: string;
  department: string;
  subject: string;
  title: string;
  classTeacher: string;
  phone: string;
  entryDate: string;
  teachingAge: string;
  status: string;
  level: string;
  score: number;
  workload: number;
  evaluation: number;
  preparation: number;
  trainingHours: number;
  ability: { label: string; value: number; color: string }[];
  courses: { time: string; course: string; className: string; room: string }[];
  evaluations: {
    date: string;
    title: string;
    observer: string;
    score: number;
    summary: string;
  }[];
  records: { date: string; title: string; type: string; detail: string }[];
  certificates: { name: string; issuer: string; date: string; color: string }[];
  tasks: GrowthTask[];
};

type InstructorMaster = {
  name: string;
  instructor_name: string;
  department: string;
  status: string;
  employee?: string;
};

const employmentStatusLabels: Record<string, string> = {
  probation: "试用",
  active: "在职",
  resigned: "离职"
};

function displayText(value: unknown, fallback: string) {
  if (value === null || value === undefined) return fallback;
  const text = String(value).trim();
  return text && text !== "undefined" && text !== "null" ? text : fallback;
}

const teachers = ref<TeacherProfile[]>([
  {
    id: "INS-001",
    name: "招生教师演示",
    gender: "男",
    department: "信息工程系",
    subject: "软件技术专业课",
    title: "讲师",
    classTeacher: "2024级软件技术1班",
    phone: "138****7621",
    entryDate: "2018-08-20",
    teachingAge: "7年",
    status: "在职",
    level: "骨干教师",
    score: 89,
    workload: 14,
    evaluation: 96,
    preparation: 98,
    trainingHours: 42,
    ability: [
      { label: "课程设计", value: 92, color: "#2468a8" },
      { label: "课堂组织", value: 88, color: "#4d8fd3" },
      { label: "学生指导", value: 91, color: "#36a985" },
      { label: "教研创新", value: 82, color: "#8a6adf" },
      { label: "数字素养", value: 94, color: "#e89a31" }
    ],
    courses: [
      {
        time: "08:10 - 09:50",
        course: "Python程序设计",
        className: "软件技术1班",
        room: "机房 B-105"
      },
      {
        time: "10:10 - 11:50",
        course: "数据库原理",
        className: "软件技术2班",
        room: "A-301"
      },
      {
        time: "14:30 - 16:10",
        course: "Python程序设计",
        className: "软件技术1班",
        room: "机房 B-105"
      }
    ],
    evaluations: [
      {
        date: "2026-09-04",
        title: "Python函数与模块",
        observer: "刘敏 · 教研组长",
        score: 95,
        summary: "项目任务驱动清晰，学生参与度高。"
      },
      {
        date: "2026-06-18",
        title: "数据库查询优化",
        observer: "张立 · 教学督导",
        score: 93,
        summary: "案例贴近岗位，建议增加分层练习。"
      }
    ],
    records: [
      {
        date: "09-06",
        title: "完成《Python程序设计》单元备课",
        type: "备课",
        detail: "上传教案、任务单及课堂练习"
      },
      {
        date: "09-03",
        title: "参与专业群在线精品课研讨",
        type: "教研",
        detail: "承担项目化教学案例分享"
      },
      {
        date: "08-29",
        title: "完成在线精品课程资源培训",
        type: "进修",
        detail: "获得 8 学时记录"
      }
    ],
    certificates: [
      {
        name: "软件设计师",
        issuer: "人力资源和社会保障部",
        date: "2025-11",
        color: "blue"
      },
      {
        name: "1+X Web前端开发高级讲师",
        issuer: "工业和信息化部教育与考试中心",
        date: "2025-06",
        color: "green"
      }
    ],
    tasks: [
      {
        id: 1,
        title: "完成在线精品课第一章资源包",
        period: "截止 09-20",
        status: "进行中",
        kind: "能力提升"
      },
      {
        id: 2,
        title: "提交项目化教学案例",
        period: "截止 09-30",
        status: "待开始",
        kind: "教研实践"
      },
      {
        id: 3,
        title: "参加人工智能赋能教学培训",
        period: "10 月",
        status: "待开始",
        kind: "培训进修"
      }
    ]
  },
  {
    id: "INS-002",
    name: "班主任演示",
    gender: "女",
    department: "信息工程系",
    subject: "数字媒体技术专业课",
    title: "高级讲师",
    classTeacher: "2024级数字媒体2班",
    phone: "139****3286",
    entryDate: "2015-08-16",
    teachingAge: "10年",
    status: "在职",
    level: "学科带头人",
    score: 93,
    workload: 12,
    evaluation: 98,
    preparation: 100,
    trainingHours: 56,
    ability: [
      { label: "课程设计", value: 96, color: "#2468a8" },
      { label: "课堂组织", value: 93, color: "#4d8fd3" },
      { label: "学生指导", value: 94, color: "#36a985" },
      { label: "教研创新", value: 95, color: "#8a6adf" },
      { label: "数字素养", value: 89, color: "#e89a31" }
    ],
    courses: [
      {
        time: "08:10 - 09:50",
        course: "UI设计基础",
        className: "数字媒体2班",
        room: "A-208"
      },
      {
        time: "10:10 - 11:50",
        course: "短视频制作",
        className: "数字媒体1班",
        room: "A-208"
      }
    ],
    evaluations: [
      {
        date: "2026-09-02",
        title: "版式设计的视觉层级",
        observer: "刘敏 · 教研组长",
        score: 98,
        summary: "课堂节奏自然，作品点评专业细致。"
      }
    ],
    records: [
      {
        date: "09-05",
        title: "完成校级公开课磨课",
        type: "教研",
        detail: "《短视频分镜设计》公开课"
      },
      {
        date: "08-26",
        title: "更新UI设计课程资源",
        type: "备课",
        detail: "新增 4 个企业真实案例"
      }
    ],
    certificates: [
      {
        name: "平面设计师（高级）",
        issuer: "中国轻工业联合会",
        date: "2024-12",
        color: "purple"
      }
    ],
    tasks: [
      {
        id: 4,
        title: "完成校级公开课成果归档",
        period: "截止 09-15",
        status: "进行中",
        kind: "教研实践"
      },
      {
        id: 5,
        title: "指导学生参加省技能竞赛",
        period: "10 月",
        status: "待开始",
        kind: "能力提升"
      }
    ]
  },
  {
    id: "INS-003",
    name: "演示人员49",
    gender: "男",
    department: "智能制造系",
    subject: "机械加工技术专业课",
    title: "高级技师",
    classTeacher: "2023级数控技术1班",
    phone: "137****6498",
    entryDate: "2012-09-01",
    teachingAge: "13年",
    status: "在职",
    level: "双师型教师",
    score: 86,
    workload: 16,
    evaluation: 92,
    preparation: 94,
    trainingHours: 36,
    ability: [
      { label: "课程设计", value: 84, color: "#2468a8" },
      { label: "课堂组织", value: 90, color: "#4d8fd3" },
      { label: "学生指导", value: 93, color: "#36a985" },
      { label: "教研创新", value: 79, color: "#8a6adf" },
      { label: "数字素养", value: 82, color: "#e89a31" }
    ],
    courses: [
      {
        time: "08:10 - 11:50",
        course: "数控编程与加工",
        className: "数控技术1班",
        room: "实训中心 C-04"
      },
      {
        time: "14:30 - 16:10",
        course: "机械制图",
        className: "智能制造2班",
        room: "A-108"
      }
    ],
    evaluations: [
      {
        date: "2026-08-28",
        title: "轴类零件数控车削",
        observer: "陈伟 · 实训督导",
        score: 92,
        summary: "实操示范规范，安全提醒到位。"
      }
    ],
    records: [
      {
        date: "09-01",
        title: "完成实训耗材与设备点检",
        type: "教学",
        detail: "开学第一周实训准备"
      }
    ],
    certificates: [
      {
        name: "数控车工高级技师",
        issuer: "人力资源和社会保障部",
        date: "2023-05",
        color: "orange"
      }
    ],
    tasks: [
      {
        id: 6,
        title: "参加智能制造产教融合研修",
        period: "截止 10-18",
        status: "待开始",
        kind: "培训进修"
      }
    ]
  }
]);

const router = useRouter();
const route = useRoute();
const userStore = useUserStoreHook();
const canViewAssessment = computed(() =>
  hasPerms("education:portrait:summary")
);
const canScoreTeaching = computed(() => hasPerms([
  "education:portrait:view",
  "education:portrait:summary",
  "education:portrait:teaching-assessment"
]));
const teachingAssessmentOpen = ref(false);
const isTeacherSelfView = computed(() => !canViewAssessment.value);

/**
 * 教师本人身份（需求 2 / P2-2）：
 * 由后端 `/portrait/me` 反查（`md_person.user_id → edu_teacher.party_id`），
 * **不再用账号名硬编码映射**（旧 `accountTeacherMap` 与真实工号对不上，
 * 教师登录后会看到别人的画像）。
 */
const myTeacherNo = ref("");
// 注意：selfTeacherId / activeTeacherId 初始化时会立即求值并读取 instructorMasters，
// 因此这三个列表 ref 必须声明在它们之前（曾因 TDZ 导致整个应用白屏，2026-10-13）。
const instructorMasters = ref<InstructorMaster[]>([]);
const departmentNames = ref<Record<string, string>>({});
const selfTeacherId = computed(() => {
  if (isTeacherSelfView.value) return portraitState.myPortrait?.teacher?.id || "";
  const byServer = instructorMasters.value.find(
    item => item.employee && item.employee === myTeacherNo.value
  );
  if (byServer) return byServer.name;
  const byNickname = instructorMasters.value.find(
    item => item.instructor_name === userStore.nickname
  );
  if (byNickname) return byNickname.name;
  return instructorMasters.value[0]?.name || "";
});
const activeTeacherId = ref(
  canViewAssessment.value && typeof route.params.id === "string"
    ? route.params.id
    : selfTeacherId.value
);

// 事实卡片独立取数，避免把联系方式或新的事实数据并入原有 AI 输入对象。
const overview = ref<PortraitOverview | null>(null);
const overviewLoading = ref(false);
const overviewError = ref("");
const overviewTeachers = ref<
  { id: string; teacher_no: string; full_name: string }[]
>([]);
const assessmentTeacher = computed(() => overviewTeachers.value.find(item => item.id === activeTeacherId.value));
const overviewTeachersError = ref("");
let overviewRequest = 0;
function overviewErrorText(error: unknown) {
  return (
    (error as { response?: { data?: { message?: string } } })?.response?.data
      ?.message ||
    (error as Error)?.message ||
    "教师资料加载失败"
  );
}
async function loadOverview() {
  const request = ++overviewRequest;
  overview.value = null;
  overviewError.value = "";
  overviewLoading.value = false;
  if (canViewAssessment.value && !activeTeacherId.value) return;
  overviewLoading.value = true;
  try {
    const response = await getPortraitOverview(
      canViewAssessment.value ? activeTeacherId.value : undefined
    );
    if (request === overviewRequest) overview.value = response.data;
  } catch (error) {
    if (request === overviewRequest)
      overviewError.value = overviewErrorText(error);
  } finally {
    if (request === overviewRequest) overviewLoading.value = false;
  }
}
async function loadOverviewTeachers() {
  overviewTeachersError.value = "";
  try {
    const response = await getPortraitOverviewTeachers();
    overviewTeachers.value = response.data.items;
    if (!activeTeacherId.value && overviewTeachers.value.length)
      activeTeacherId.value = overviewTeachers.value[0].id;
    if (!overviewTeachers.value.length)
      overviewTeachersError.value = "当前范围内暂无可查看教师";
  } catch (error) {
    overviewTeachers.value = [];
    overviewTeachersError.value = overviewErrorText(error);
  }
}
const factProfile = computed(() => overview.value?.profile);
const factName = computed(
  () =>
    factProfile.value?.full_name ||
    (overviewLoading.value ? "正在加载" : "资料未加载")
);
const factStatus = computed(
  () =>
    factProfile.value?.employment_status_name ||
    (factProfile.value
      ? factProfile.value.is_active
        ? "在任"
        : "不在任"
      : "—")
);
const factTitle = computed(() =>
  factProfile.value ? factProfile.value.title_name || "职称未填写" : "—"
);
const factCourses = computed(() =>
  factProfile.value
    ? factProfile.value.courses.join("、") ||
      (overview.value?.period ? "暂无本学期任课" : "未设置当前学期")
    : "—"
);
const factFields = computed(() => {
  const profile = factProfile.value;
  if (!profile) return [];
  return [
    { label: "所属部门", value: profile.department_name || "未分配部门" },
    {
      label: "班主任",
      value: profile.head_teacher_classes.join("、") || "未担任班主任"
    },
    { label: "入职时间", value: profile.hire_date || "未填写" },
    {
      label: "本校工龄",
      value:
        profile.service_years === null
          ? "待补充入职日期"
          : `${profile.service_years}年`
    },
    {
      label: "联系方式",
      value:
        profile.contact_status === "restricted"
          ? "无查看权限"
          : profile.mobile_masked || "未填写"
    },
    { label: "教师编号", value: profile.teacher_no },
    { label: "最高学历", value: profile.education_name || "未填写" },
    { label: "所学专业", value: "暂未接入" },
    { label: "教研成果", value: "暂未接入" }
  ];
});
const factEmptyText = computed(() =>
  overviewLoading.value
    ? "加载中"
    : overviewError.value
      ? "加载失败"
      : "暂无数据"
);
const factPeriodLabel = computed(() =>
  overview.value
    ? overview.value.period
      ? `${overview.value.period.academic_year_no} 学年 · ${overview.value.period.term_name}`
      : "未设置当前学期"
    : overviewLoading.value
      ? "学期加载中"
      : overviewError.value
        ? "学期加载失败"
        : "学期待加载"
);
const factWorkloadNote = computed(() => {
  const workload = overview.value?.workload;
  if (!workload) return factEmptyText.value;
  if (workload.status !== "ready") return workload.message;
  return workload.delta === null
    ? "上周课表不完整，暂不比较"
    : `较上周 ${workload.delta > 0 ? "+" : ""}${workload.delta} 节`;
});
const factEvaluationNote = computed(() => {
  const value = overview.value?.classroom;
  if (!value) return factEmptyText.value;
  if (value.status === "no_period") return "未设置当前学期";
  if (value.status === "empty") return "暂无已审核评价";
  if (value.status === "hidden") return "考核评价仅向教务授权人员开放";
  return `已审核 ${value.record_count} 条评价记录`;
});
const factPreparationNote = computed(() => {
  const value = overview.value?.preparation;
  if (!value) return factEmptyText.value;
  if (value.status === "no_period") return "未设置当前学期";
  if (value.status === "empty") return "暂无应交任务";
  return `已提交 ${value.submitted_count} / 应提交 ${value.expected_count} 份`;
});
watch(activeTeacherId, () => {
  if (canViewAssessment.value) void loadOverview();
});
onMounted(async () => {
  if (canViewAssessment.value) {
    const selectedTeacherId = activeTeacherId.value;
    await loadOverviewTeachers();
    // 首次选择教师由 watch 加载；已有路由教师时在此加载，避免重复发起聚合查询。
    if (selectedTeacherId && selectedTeacherId === activeTeacherId.value) {
      await loadOverview();
    }
  } else {
    await loadOverview();
  }
});
// 本人身份是异步拿到的，数据回来后把选中教师切到本人。
watch(selfTeacherId, value => {
  if (!canViewAssessment.value && value) activeTeacherId.value = value;
});
const activeTab = ref("overview");
const taskDialogVisible = ref(false);
const scoreDrawerVisible = ref(false);
const taskDetailVisible = ref(false);
const selectedTask = ref<GrowthTask | null>(null);
const taskListHeading = ref<HTMLElement | null>(null);
const abilityViewMode = ref<"current" | "forecast">("current");
const taskForm = reactive({ title: "", dueDate: "", content: "" });
const savingTask = ref(false);
const adminGrowths = ref<PortraitGrowth[]>([]);
const adminGrowthLoading = ref(false);
const growthError = ref("");
let growthRequest = 0;

const canManageGrowth = computed(() => canViewAssessment.value && (
  hasPerms("education:portrait:manage") || hasPerms("education:portrait:aggregate")
));

async function loadGrowthTasks() {
  const teacherId = activeTeacherId.value;
  const request = ++growthRequest;
  adminGrowths.value = [];
  growthError.value = "";
  adminGrowthLoading.value = false;
  if (!canViewAssessment.value || !teacherId) return;
  adminGrowthLoading.value = true;
  try {
    const { rows } = await fetchPortraitGrowths({ teacher_id: teacherId });
    if (request === growthRequest) adminGrowths.value = rows;
  } catch (error) {
    if (request === growthRequest) growthError.value = getHttpErrorMessage(error, "读取成长任务失败");
  } finally {
    if (request === growthRequest) adminGrowthLoading.value = false;
  }
}

watch(activeTeacherId, () => {
  taskDetailVisible.value = false;
  taskDialogVisible.value = false;
  void loadGrowthTasks();
}, { immediate: true });

const growthLoading = computed(() =>
  isTeacherSelfView.value ? portraitLoading.value : adminGrowthLoading.value
);

async function showAllGrowthTasks() {
  activeTab.value = "growth";
  await nextTick();
  taskListHeading.value?.scrollIntoView({ block: "start" });
}

const teacherArchive = computed(() =>
  teacherBusinessRecords.value.archive.find(
    item => item.teacher === activeTeacherId.value
  )
);
function normalizeInstructorMaster(item: Record<string, any>) {
  const id = displayText(item.name ?? item.id, "");
  const departmentId = displayText(item.department_id, "");
  const employmentStatus = displayText(
    item.employment_status_code ?? item.employment_status,
    "active"
  );
  return {
    name: id,
    instructor_name: displayText(
      item.full_name ?? item.instructor_name,
      "未命名教师"
    ),
    department: displayText(
      item.department ??
        item.department_name ??
        departmentNames.value[departmentId],
      "未分配部门"
    ),
    status:
      employmentStatusLabels[employmentStatus] ||
      displayText(item.status, "在职"),
    employee: displayText(item.employee ?? item.teacher_no, "") || undefined
  } satisfies InstructorMaster;
}

const lessonType: Record<string, string> = {
  moved_in: "调入", extra: "补课", substituted: "代课"
};
const teacherCourses = computed(() => (overview.value?.week_lessons ?? []).map(lesson => ({
  key: lesson.occurrence_key,
  date: lesson.date,
  time: [lesson.date.slice(5), [lesson.start_time, lesson.end_time].filter(Boolean).join("–")].filter(Boolean).join(" "),
  course: lesson.course_name || "未命名课程",
  className: lesson.class_name || "—",
  room: lesson.room_name || "—",
  status: lessonType[lesson.occurrence_code] || ""
})));
const selectedScheduleDate = ref("");
const scheduleDays = computed(() => {
  const start = overview.value?.week?.start_date;
  if (!start) return [];
  const labels = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
  return labels.map((label, index) => {
    const day = new Date(`${start}T00:00:00Z`);
    day.setUTCDate(day.getUTCDate() + index);
    const date = day.toISOString().slice(0, 10);
    return { date, label, count: teacherCourses.value.filter(row => row.date === date).length };
  });
});
watch(scheduleDays, days => {
  const today = new Date();
  const todayDate = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
  selectedScheduleDate.value = days.find(day => day.date === todayDate)?.date
    ?? days.find(day => day.count > 0)?.date ?? days[0]?.date ?? "";
}, { immediate: true });
const visibleTeacherCourses = computed(() =>
  teacherCourses.value.filter(row => row.date === selectedScheduleDate.value)
);
const fullScheduleRoute = computed(() => canViewAssessment.value ? "EduTimetableQuery" : "EduMySchedule");
const canOpenFullSchedule = computed(() =>
  hasPerms("education:schedule:view") && router.hasRoute(fullScheduleRoute.value)
);
function openFullSchedule() {
  void router.push({
    name: fullScheduleRoute.value,
    query: canViewAssessment.value ? { teacher_id: activeTeacherId.value } : {}
  });
}
function teachingAgeFrom(dateValue: string) {
  if (!dateValue || !/^\d{4}-\d{2}-\d{2}$/.test(dateValue)) return "待计算";
  const entry = new Date(`${dateValue}T00:00:00`);
  const today = new Date();
  let years = today.getFullYear() - entry.getFullYear();
  if (
    today.getMonth() < entry.getMonth() ||
    (today.getMonth() === entry.getMonth() && today.getDate() < entry.getDate())
  ) {
    years -= 1;
  }
  return `${Math.max(0, years)}年`;
}
const teacher = computed<TeacherProfile>(() => {
  const archive = teacherArchive.value;
  const master = instructorMasters.value.find(
    item => item.name === activeTeacherId.value
  );
  const base =
    teachers.value.find(item => item.id === activeTeacherId.value) ||
    ({
      id: activeTeacherId.value,
      name: archive?.primary || "未命名教师",
      gender: "",
      department: archive?.department || "未分配",
      subject: archive?.deadline || "未设置",
      title: "教师",
      classTeacher: "未担任班主任",
      phone: archive?.phone || "未填写",
      entryDate: archive?.date || "未填写",
      teachingAge: "待计算",
      status: archive?.status || "在职",
      level: "普通教师",
      score: 0,
      workload: 0,
      evaluation: 0,
      preparation: 0,
      trainingHours: 0,
      ability: [],
      courses: [],
      evaluations: [],
      records: [],
      certificates: [],
      tasks: []
    } satisfies TeacherProfile);
  if (!archive) {
    return {
      ...base,
      id: master?.name || base.id,
      name: master?.instructor_name || base.name,
      department: master?.department || base.department,
      status: master?.status || base.status,
      courses: teacherCourses.value,
      workload: teacherCourses.value.length
    };
  }
  const [title, level] = archive.category.split("·").map(item => item.trim());
  return {
    ...base,
    id: master?.name || archive.teacher,
    name: master?.instructor_name || archive.primary,
    department: master?.department || archive.department,
    subject: archive.deadline || base.subject,
    title: title || base.title,
    level: level || base.level,
    phone: archive.phone || base.phone,
    entryDate: archive.date || base.entryDate,
    gender: archive.gender || base.gender,
    classTeacher: archive.classTeacher || "未担任班主任",
    teachingAge: teachingAgeFrom(archive.date),
    status: master?.status || archive.status,
    courses: teacherCourses.value,
    workload: teacherCourses.value.length
  };
});
const enabledRuleCounts = computed(() => ({
  lesson: teacherRules.lesson.filter(item => item.status === "启用").length,
  evaluation: teacherRules.evaluation.filter(item => item.status === "启用")
    .length,
  guidance: teacherRules.guidance.filter(item => item.status === "启用").length,
  research: teacherRules.research.filter(item => item.status === "启用").length,
  training: teacherRules.training.filter(item => item.status === "启用").length
}));
const lessonRecords = computed(() =>
  teacherBusinessRecords.value.lesson.filter(
    item =>
      item.teacher === teacher.value.id &&
      isDateInTeacherPeriod(item.date, "term")
  )
);
const evaluationRecords = computed(() =>
  teacherBusinessRecords.value.evaluation.filter(
    item =>
      item.teacher === teacher.value.id &&
      isDateInTeacherPeriod(item.date, "term")
  )
);
const guidanceRecords = computed(() =>
  teacherBusinessRecords.value.guidance.filter(
    item =>
      item.teacher === teacher.value.id &&
      isDateInTeacherPeriod(item.date, "term")
  )
);
const researchRecords = computed(() =>
  teacherBusinessRecords.value.research.filter(
    item =>
      item.teacher === teacher.value.id &&
      isDateInTeacherPeriod(item.date, "academicYear")
  )
);
const trainingRecords = computed(() =>
  teacherBusinessRecords.value.training.filter(
    item =>
      item.teacher === teacher.value.id &&
      isDateInTeacherPeriod(item.date, "academicYear")
  )
);
const preparationRate = computed(() =>
  lessonRecords.value.length
    ? Math.round(
        (lessonRecords.value.filter(item => item.status === "已通过").length /
          lessonRecords.value.length) *
          100
      )
    : 0
);
const portraitEvaluations = computed(() =>
  evaluationRecords.value
    .filter(item => item.status === "已完成")
    .map(item => ({
      date: item.date,
      title: item.primary,
      observer: item.deadline,
      score: calculateEvaluationScore(item) ?? 0,
      summary: item.summary
    }))
);
const evaluationAverage = computed(() =>
  portraitEvaluations.value.length
    ? Math.round(
        portraitEvaluations.value.reduce((sum, item) => sum + item.score, 0) /
          portraitEvaluations.value.length
      )
    : 0
);
const guidanceAverage = computed(() => {
  const scores = guidanceRecords.value
    .filter(item => item.status === "已完成")
    .map(item => calculateGuidanceScore(item))
    .filter((score): score is number => score !== null);
  return scores.length
    ? Math.round(scores.reduce((sum, score) => sum + score, 0) / scores.length)
    : 0;
});
const annualTrainingTarget = computed(() => {
  const rule = teacherRules.training.find(
    item => item.status === "启用" && item.category === "年度达标"
  );
  return rule?.annualTarget || Number(rule?.standard.match(/\d+/)?.[0] || 48);
});
const trainingHours = computed(() =>
  calculateTrainingHoursForRecords(
    trainingRecords.value.filter(item => item.status === "已完成")
  )
);
const researchPoints = computed(() =>
  researchRecords.value
    .filter(item => item.status === "已认定")
    .reduce(
      (sum, item) =>
        sum +
        (item.researchPoints ??
          calculateResearchPoints(item) ??
          Number(item.metric.match(/\d+/)?.[0] || 0)),
      0
    )
);
type AiActivitySignal = "持续改善" | "需要关注" | "可能延期" | "已纳入评估";
type AiActivityTone = "success" | "warning" | "danger" | "info";

function getActivityAiSignal(
  item: TeacherBusinessRecord & { recordType: string; deadline?: string }
): { label: AiActivitySignal; tone: AiActivityTone } | undefined {
  if (["已退回", "待审核", "待确认"].includes(item.status)) {
    return { label: "需要关注" as AiActivitySignal, tone: "warning" };
  }
  if (item.status === "进行中" && item.deadline) {
    const daysLeft = Math.ceil(
      (new Date(`${item.deadline}T00:00:00`).getTime() - Date.now()) / 86400000
    );
    if (daysLeft <= 7) {
      return { label: "可能延期" as AiActivitySignal, tone: "danger" };
    }
  }
  if (item.status === "已完成") {
    return { label: "持续改善" as AiActivitySignal, tone: "success" };
  }
  if (item.recordType === "成长任务") {
    return { label: "已纳入评估" as AiActivitySignal, tone: "info" };
  }
  return undefined;
}

const portraitRecords = computed(() =>
  [
    ...lessonRecords.value.map(item => ({
      ...item,
      recordType: "备课",
      path: "/education/teacher-lesson-plan",
      period: "本学期"
    })),
    ...(canViewAssessment.value
      ? evaluationRecords.value.map(item => ({
          ...item,
          recordType: "听评课",
          path: "/education/teacher-evaluation",
          period: "本学期"
        }))
      : []),
    ...guidanceRecords.value.map(item => ({
      ...item,
      recordType: "学生指导",
      path: "/education/teacher-guidance",
      period: "本学期"
    })),
    ...researchRecords.value.map(item => ({
      ...item,
      recordType: "教研",
      path: "/education/teacher-research",
      period: "本学年"
    })),
    ...trainingRecords.value.map(item => ({
      ...item,
      recordType: "进修",
      path: "/education/teacher-training",
      period: "本学年"
    })),
  ]
    .sort((a, b) => b.date.localeCompare(a.date))
    .slice(0, 5)
    .map(item => {
      const aiSignal = getActivityAiSignal(item);
      return {
        id: item.id,
        date: item.date.slice(5),
        title: item.primary,
        type: item.recordType,
        detail: `${item.status} · ${item.summary}`,
        path: item.path,
        period: item.period,
        aiSignal: aiSignal?.label,
        aiSignalTone: aiSignal?.tone
      };
    })
);
const certificateItems = computed(() => {
  if (!teacherArchive.value) return teacher.value.certificates;
  if (teacherArchive.value.certificatesList?.length) {
    const colors = ["blue", "green", "purple", "orange"];
    return teacherArchive.value.certificatesList.map((item, index) => ({
      name: item.name,
      issuer: item.issuer || "待补充发证机构",
      date: item.date || "待补充时间",
      color: colors[index % colors.length]
    }));
  }
  const certificates = teacherArchive.value.certificates || "";
  const colors = ["blue", "green", "purple", "orange"];
  return certificates
    .split(/[；;]/)
    .map(item => item.trim())
    .filter(Boolean)
    .map((name, index) => ({
      name,
      issuer: "教师档案",
      date: "已归档",
      color: colors[index % colors.length]
    }));
});
const abilityPeriod = computed(() => {
  if (abilityModelMeta.period === "按学年评价") return "academicYear" as const;
  if (abilityModelMeta.period === "按月滚动评价") return "month" as const;
  return "term" as const;
});
const abilityPeriodLabel = computed(
  () => teacherPeriodRange(abilityPeriod.value).label
);
const abilityScopeMatched = computed(() => {
  if (abilityModelMeta.scope === "全体专任教师") return true;
  const isPublicCourse = teacher.value.subject.includes("公共基础");
  if (abilityModelMeta.scope === "公共基础课教师") return isPublicCourse;
  if (abilityModelMeta.scope === "专业课教师") return !isPublicCourse;
  return true;
});
const abilityLessonRecords = computed(() =>
  teacherBusinessRecords.value.lesson.filter(
    item =>
      item.teacher === teacher.value.id &&
      isDateInTeacherPeriod(item.date, abilityPeriod.value)
  )
);
const abilityEvaluationRecords = computed(() =>
  teacherBusinessRecords.value.evaluation.filter(
    item =>
      item.teacher === teacher.value.id &&
      item.status === "已完成" &&
      isDateInTeacherPeriod(item.date, abilityPeriod.value)
  )
);
const abilityGuidanceRecords = computed(() =>
  teacherBusinessRecords.value.guidance.filter(
    item =>
      item.teacher === teacher.value.id &&
      item.status === "已完成" &&
      isDateInTeacherPeriod(item.date, abilityPeriod.value)
  )
);
const abilityResearchRecords = computed(() =>
  teacherBusinessRecords.value.research.filter(
    item =>
      item.teacher === teacher.value.id &&
      item.status === "已认定" &&
      isDateInTeacherPeriod(item.date, abilityPeriod.value)
  )
);
const abilityTrainingRecords = computed(() =>
  teacherBusinessRecords.value.training.filter(
    item =>
      item.teacher === teacher.value.id &&
      item.status === "已完成" &&
      isDateInTeacherPeriod(item.date, abilityPeriod.value)
  )
);

function growthRecordMatchesDimension(
  record: (typeof teacherBusinessRecords.value.growth)[number],
  label: string
) {
  if (record.sourceDimension === label) return true;
  const text = record.primary + record.category + (record.templateName || "");
  if (label === "数字素养") {
    return /AI|数字|智能|在线|培训|素养/.test(text);
  }
  if (label === "教研创新") {
    return /教研|课题|案例|成果|公开课/.test(text);
  }
  if (label === "课程设计") {
    return /课程|课件|资源|教案|备课/.test(text);
  }
  if (label === "课堂组织") {
    return /课堂|公开课|教学案例/.test(text);
  }
  if (label === "学生指导") {
    return /学生|指导|班主任|帮扶/.test(text);
  }
  return false;
}

const completedGrowthAbilityCredits = computed<Record<string, number>>(() => {
  const credits: Record<string, number> = {};
  const completedRecords = teacherBusinessRecords.value.growth.filter(
    item =>
      item.teacher === teacher.value.id &&
      item.status === "已完成" &&
      isDateInTeacherPeriod(item.date, abilityPeriod.value)
  );

  completedRecords.forEach(record => {
    teacherAbilityDimensions.value.forEach(dimension => {
      if (!growthRecordMatchesDimension(record, dimension.name)) return;
      const credit =
        dimension.name === "数字素养"
          ? 16
          : dimension.name === "教研创新"
            ? 10
            : 6;
      credits[dimension.name] = (credits[dimension.name] || 0) + credit;
    });
  });
  return credits;
});

const abilitySourceValues = computed<Record<string, number>>(() => {
  const approvedLessons = abilityLessonRecords.value.filter(
    item => item.status === "已通过"
  ).length;
  const evaluationScores = abilityEvaluationRecords.value
    .map(item => calculateEvaluationScore(item))
    .filter((score): score is number => score !== null);
  const guidanceScores = abilityGuidanceRecords.value
    .map(item => calculateGuidanceScore(item))
    .filter((score): score is number => score !== null);
  return {
    备课检查: abilityLessonRecords.value.length
      ? Math.min(
          100,
          Math.round(
            (approvedLessons / abilityLessonRecords.value.length) * 100
          ) + (completedGrowthAbilityCredits.value["课程设计"] || 0)
        )
      : completedGrowthAbilityCredits.value["课程设计"] || 0,
    听评课结果: evaluationScores.length
      ? Math.round(
          evaluationScores.reduce((sum, score) => sum + score, 0) /
            evaluationScores.length
        )
      : 0,
    学生反馈: guidanceScores.length
      ? Math.round(
          guidanceScores.reduce((sum, score) => sum + score, 0) /
            guidanceScores.length
        )
      : 0,
    教研成果积分:
      abilityResearchRecords.value.reduce(
        (sum, item) => sum + (calculateResearchPoints(item) ?? 0),
        0
      ) + (completedGrowthAbilityCredits.value["教研创新"] || 0),
    培训学时记录:
      calculateTrainingHoursForRecords(abilityTrainingRecords.value) +
      (completedGrowthAbilityCredits.value["数字素养"] || 0)
  };
});
/**
 * 后端画像快照（需求 2 / P2-2）：按**工号**与当前选中教师匹配。
 * 未聚合时返回 undefined，页面回落到本地业务记录推算的演示口径。
 */
const portraitSnapshot = computed(() => {
  if (!portraitReady.value) return undefined;
  if (isTeacherSelfView.value) return portraitState.myPortrait?.snapshot || undefined;
  const master = instructorMasters.value.find(
    item => item.name === activeTeacherId.value
  );
  const teacherNo = master?.employee;
  if (!teacherNo) return undefined;
  const label = portraitState.period.period_label;
  return portraitState.snapshots.find(
    item =>
      item.teacher_no === teacherNo && (!label || item.period_label === label)
  );
});

/**
 * 能力雷达数据：**优先取后端画像快照的维度分**（`edu_eval_portrait_*` 口径），
 * 后端无数据时才回落到本地业务记录推算（保持演示可用）。
 */
const portraitAbility = computed(() => {
  const snapshot = portraitSnapshot.value;
  if (snapshot) {
    const radar = radarOfSnapshot(snapshot);
    if (radar.some(item => item.value !== null)) {
      return radar.map(item => ({
        label: item.label,
        value: Math.round(Number(item.value ?? 0)),
        color: item.color || "#2468a8",
        weight: Number(item.weight ?? 0),
        target: 90,
        rawValue: Number(item.value ?? 0),
        benchmark: 100
      }));
    }
  }
  return teacherAbilityDimensions.value
    .filter(item => item.status === "启用" && abilityScopeMatched.value)
    .map(dimension => {
      const rawValue = abilitySourceValues.value[dimension.source] || 0;
      const benchmark = Number(dimension.benchmark || 100);
      const value = benchmark
        ? Math.min(100, Math.round((rawValue / benchmark) * 100))
        : 0;
      return {
        label: dimension.name,
        value,
        color: dimension.color,
        weight: dimension.weight,
        target: dimension.target ?? 90,
        rawValue,
        benchmark
      };
    });
});

/** 教师端：后端已按 `visibility_code` 抹掉考核打分（需求 2）。 */
const portraitScoreHidden = computed(() =>
  isTeacherSelfView.value || Boolean(portraitSnapshot.value?.score_hidden)
);

const portraitScore = computed(() => {
  const snapshot = portraitSnapshot.value;
  if (snapshot && !snapshot.score_hidden && snapshot.total_score !== null) {
    return Math.round(Number(snapshot.total_score));
  }
  const totalWeight = portraitAbility.value.reduce(
    (sum, item) => sum + item.weight,
    0
  );
  if (!totalWeight) return 0;
  return Math.round(
    portraitAbility.value.reduce(
      (sum, item) => sum + item.value * item.weight,
      0
    ) / totalWeight
  );
});
const peerTeachers = computed(() => {
  const sameDepartment = teachers.value.filter(
    item =>
      item.department === teacher.value.department &&
      item.id !== teacher.value.id
  );
  return sameDepartment.length
    ? sameDepartment
    : teachers.value.filter(item => item.id !== teacher.value.id);
});
const peerAverage = computed(() => {
  const peers = peerTeachers.value;
  return peers.length
    ? Math.round(
        peers.reduce((sum, item) => sum + item.score, 0) / peers.length
      )
    : portraitScore.value;
});
const peerGroupLabel = computed(() =>
  peerTeachers.value.some(item => item.department === teacher.value.department)
    ? "同部门教师"
    : "全体教师"
);
const abilityInsight = computed(() => {
  const sorted = [...portraitAbility.value].sort((a, b) => b.value - a.value);
  if (!sorted.length) return "尚未启用能力评价维度。";
  const strengths = sorted
    .slice(0, 2)
    .map(item => item.label)
    .join("、");
  return `优势项：${strengths}；建议优先提升${sorted[sorted.length - 1].label}。`;
});
const abilityGapLabel = (value: number, target: number) => {
  if (value > target) return `超出 ${value - target} 分`;
  if (value === target) return "已达标";
  return `差 ${target - value} 分`;
};
const largestAbilityGap = computed(
  () =>
    [...portraitAbility.value]
      .filter(item => item.value < item.target)
      .sort((a, b) => b.target - b.value - (a.target - a.value))[0]
);
const growthStatus: Record<string, TaskStatus> = {
  pending: "待开始", doing: "进行中", done: "已完成", closed: "已关闭"
};
const growthSource: Record<string, string> = {
  auto: "系统生成", manual: "教务安排", teacher: "教师自建"
};
const teacherTasks = computed<GrowthTask[]>(() => {
  const rows = isTeacherSelfView.value ? portraitState.myPortrait?.growths ?? [] : adminGrowths.value;
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
  return rows.filter(item => item.teacher_id === activeTeacherId.value).map(item => ({
    id: item.id,
    title: item.title,
    period: item.due_date ? `截止 ${item.due_date}` : "未设截止日期",
    status: ["pending", "doing"].includes(item.status_code) && item.due_date && item.due_date < today
      ? "已逾期" : growthStatus[item.status_code] || "待开始",
    kind: growthSource[item.source_code] || "成长任务",
    evidence: item.content || undefined,
    progress: item.progress,
    dueDate: item.due_date
  }));
});
const completedTasks = computed(
  () => teacherTasks.value.filter(item => item.status === "已完成").length
);
const progress = computed(() =>
  teacherTasks.value.length
    ? Math.round((completedTasks.value / teacherTasks.value.length) * 100)
    : 0
);

const activeTeacherTasks = computed(() =>
  teacherTasks.value.filter(item => !["已完成", "已关闭"].includes(item.status))
);

const aiPriorityAbilityLabels = computed(() =>
  [...portraitAbility.value]
    .filter(item => item.value < item.target)
    .sort((a, b) => b.target - b.value - (a.target - a.value))
    .slice(0, 2)
    .map(item => item.label)
);

function taskMatchesAbility(task: GrowthTask, abilityLabel: string) {
  const text = `${task.title}${task.kind}`;
  if (abilityLabel === "课程设计") return /课程|课件|资源|教案|备课/.test(text);
  if (abilityLabel === "课堂组织") return /课堂|公开课|教学案例/.test(text);
  if (abilityLabel === "学生指导") return /学生|指导|班主任|帮扶/.test(text);
  if (abilityLabel === "教研创新") return /教研|课题|案例|成果/.test(text);
  if (abilityLabel === "数字素养") return /AI|数字|智能|在线|培训/.test(text);
  return false;
}

const projectedAbility = computed(() =>
  portraitAbility.value.map(item => {
    const relatedTasks = activeTeacherTasks.value.filter(task =>
      taskMatchesAbility(task, item.label)
    );
    const taskLift = relatedTasks.reduce(
      (total, task) =>
        total +
        (task.status === "待验收" ? 12 : task.status === "进行中" ? 10 : 8),
      0
    );
    const gap = Math.max(0, item.target - item.value);
    const aiPlanLift = aiPriorityAbilityLabels.value.includes(item.label)
      ? Math.min(30, Math.max(12, Math.round(gap * 0.4)))
      : 0;
    const forecastGain = Math.min(gap, taskLift + aiPlanLift);
    return {
      ...item,
      value: Math.min(100, item.value + forecastGain),
      forecastGain,
      taskLift,
      aiPlanLift,
      relatedTaskCount: relatedTasks.length
    };
  })
);

const abilityDisplayData = computed(() =>
  abilityViewMode.value === "forecast"
    ? projectedAbility.value
    : portraitAbility.value
);

const forecastAbilityInsight = computed(() => {
  const improved = projectedAbility.value.filter(
    (item, index) => item.value > portraitAbility.value[index].value
  );
  if (!improved.length) return "当前能力均已达到岗位目标，无需生成提升预测。";
  const summary = improved
    .map(
      item =>
        `${item.label}预计 +${item.value - (portraitAbility.value.find(current => current.label === item.label)?.value || 0)} 分`
    )
    .join("、");
  return (
    "完成现有 " +
    activeTeacherTasks.value.length +
    " 项任务及 " +
    aiPriorityAbilityLabels.value.length +
    " 项 AI 推荐方案后，" +
    summary +
    "。"
  );
});

type PrioritizedGrowthTask = GrowthTask & {
  aiPriority: "紧急" | "优先" | "常规" | "已完成" | "已关闭";
  scheduleHint: string;
  etaLabel: string;
  riskLabel: string;
  riskTone: "danger" | "warning" | "success" | "info";
  priorityScore: number;
};

const prioritizedTeacherTasks = computed<PrioritizedGrowthTask[]>(() =>
  teacherTasks.value
    .map(task => {
      const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
      const daysLeft = task.dueDate ? (Date.parse(task.dueDate) - Date.parse(today)) / 86400000 : null;

      if (task.status === "已完成" || task.status === "已关闭") {
        return {
          ...task,
          aiPriority: task.status,
          scheduleHint: "无需安排",
          etaLabel: task.status,
          riskLabel: "",
          riskTone: "success" as const,
          priorityScore: 0
        };
      }
      if (task.status === "已逾期" || (daysLeft !== null && daysLeft < 0)) {
        return {
          ...task,
          aiPriority: "紧急" as const,
          scheduleHint: "建议今日处理",
          etaLabel: "已超出计划周期",
          riskLabel: "延期风险高",
          riskTone: "danger" as const,
          priorityScore: 100
        };
      }
      if (task.status === "待验收" || (daysLeft !== null && daysLeft <= 3)) {
        return {
          ...task,
          aiPriority: "紧急" as const,
          scheduleHint:
            task.status === "待验收" ? "本周跟进验收" : "3 天内完成",
          etaLabel:
            task.status === "待验收"
              ? "AI 建议本周完成验收"
              : "AI 建议 3 天内完成",
          riskLabel: "延期风险中",
          riskTone: "warning" as const,
          priorityScore: 90
        };
      }
      if (task.status === "进行中") {
        return {
          ...task,
          aiPriority: "优先" as const,
          scheduleHint: "建议本周推进",
          etaLabel:
            daysLeft === null
              ? "AI 建议 2 周内完成"
              : `AI 建议 ${Math.max(1, Math.ceil(daysLeft / 7))} 周内完成`,
          riskLabel: "延期风险低",
          riskTone: "success" as const,
          priorityScore: 70
        };
      }
      return {
        ...task,
        aiPriority: "常规" as const,
        scheduleHint: daysLeft === null ? "待安排" : `剩余 ${daysLeft} 天`,
        etaLabel:
          daysLeft === null
            ? "AI 建议纳入下个周期"
            : `AI 建议 ${Math.max(1, Math.ceil(daysLeft / 7))} 周内完成`,
        riskLabel: "延期风险低",
        riskTone: "success" as const,
        priorityScore: 40
      };
    })
    .sort((a, b) => b.priorityScore - a.priorityScore ||
      (a.dueDate || "9999").localeCompare(b.dueDate || "9999") ||
      String(a.id).localeCompare(String(b.id)))
);
const assistantTasks = computed(() => prioritizedTeacherTasks.value
  .filter(item => item.priorityScore > 0)
  .map(({ title, period, status }) => ({ title, period, status }))
);

const abilityEtaLabel = computed(() => {
  const gap = largestAbilityGap.value;
  if (!gap) return "AI 判断：主要能力目标已达标";
  const relatedTaskCount = activeTeacherTasks.value.filter(task =>
    taskMatchesAbility(task, gap.label)
  ).length;
  const weeklyGain = relatedTaskCount ? 12 : 8;
  const weeks = Math.max(1, Math.ceil((gap.target - gap.value) / weeklyGain));
  return `AI 预计 ${weeks} 周内达到${gap.label}岗位目标`;
});

const completedGuidanceCount = computed(
  () => guidanceRecords.value.filter(item => item.status === "已完成").length
);

const qualityAiSummary = computed(() => {
  const difference = evaluationAverage.value - guidanceAverage.value;
  const differenceText = completedGuidanceCount.value
    ? Math.abs(difference) <= 3
      ? "督导、同行与学生反馈基本一致"
      : difference > 0
        ? `学生体验评分低于听评课 ${difference} 分`
        : `学生体验评分高于听评课 ${Math.abs(difference)} 分`
    : "学生反馈尚无已完成记录";

  return [
    {
      label: "共识优势",
      value:
        evaluationAverage.value >= 90
          ? "课堂组织清晰，项目任务驱动效果稳定"
          : "教学流程完整，课堂实施保持稳定",
      tone: "blue"
    },
    {
      label: "评价差异",
      value: differenceText,
      tone: Math.abs(difference) > 3 ? "orange" : "green"
    },
    {
      label: "改进建议",
      value:
        difference > 3
          ? "增加分层练习和课后反馈回收，重点观察学生获得感"
          : "将当前课堂案例沉淀为示范资源，并持续跟踪学生反馈",
      tone: "purple"
    }
  ];
});

const statusType = (status: TaskStatus) => {
  if (status === "已完成") return "success";
  if (status === "待验收") return "primary";
  if (status === "进行中") return "warning";
  if (["已退回", "已逾期"].includes(status)) return "danger";
  return "info";
};

function openBusiness(path: string) {
  void router.push(path);
}

function switchTeacher(id: string) {
  if (!canViewAssessment.value) return;
  void router.replace(`/education/teacher-portrait/${id}`);
}

watch(
  () => route.params.id,
  id => {
    if (canViewAssessment.value && typeof id === "string") {
      activeTeacherId.value = id;
      activeTab.value = "overview";
    } else if (!canViewAssessment.value) {
      activeTeacherId.value = selfTeacherId.value;
    }
  }
);

function openBusinessRecord(path: string, recordId: number) {
  void router.push({ path, query: { recordId: String(recordId) } });
}

function openTaskDetail(task: GrowthTask) {
  selectedTask.value = task;
  taskDetailVisible.value = true;
}

function discussTask() {
  const task = selectedTask.value;
  if (!task) return;
  const question = `请为一项教师成长任务提供执行步骤和成果自查清单。当前状态是${task.status}，进度为 ${task.progress ?? 0}%，${task.period}。`;
  if (!window.AgentRuntimeWidget?.ask(question)) {
    message(`${assistantName}正在初始化，请稍后再试`, { type: "warning" });
  }
}

function openTaskForm(title = "") {
  if (!canManageGrowth.value || !activeTeacherId.value) return;
  Object.assign(taskForm, { title, dueDate: "", content: "" });
  taskDialogVisible.value = true;
}

function createGrowthTaskFromGap() {
  const gap = largestAbilityGap.value;
  if (gap) openTaskForm(`${gap.label}能力提升任务`);
}

/**
 * 一次把通用实体的列表拉全：后端 `page_size` 上限 100（写 200 会 422），
 * 而全校任课教师、一学期的课表条数都远超 100，所以要按页翻到取完为止。
 * 这里最多翻 `ENTITY_MAX_PAGES` 页，够覆盖当前演示数据规模。
 */
const ENTITY_PAGE_SIZE = 100;
const ENTITY_MAX_PAGES = 5;

async function fetchEntityRows(
  entity: string,
  filters: Record<string, any> = {}
) {
  const rows: any[] = [];
  for (let page = 1; page <= ENTITY_MAX_PAGES; page += 1) {
    const response = await getEduList({
      entity,
      page,
      page_size: ENTITY_PAGE_SIZE,
      ...filters
    });
    const list = response.data?.list ?? [];
    const total = Number(response.data?.total ?? list.length) || 0;
    rows.push(...list);
    if (rows.length >= total || list.length < ENTITY_PAGE_SIZE) break;
  }
  return rows;
}

async function loadTeachingData() {
  if (isTeacherSelfView.value) {
    await hydratePersonalPortrait();
    const view = portraitState.myPortrait;
    myTeacherNo.value = view?.teacher?.teacher_no || "";
    instructorMasters.value = view?.teacher
      ? [normalizeInstructorMaster({ ...view.teacher, department_name: view.snapshot?.department_name })]
      : [];
    activeTeacherId.value = view?.teacher?.id || "";
    return;
  }
  const [instructorResult, optionsResult] =
    await Promise.allSettled([
      fetchEntityRows("teacher"),
      getEduOptions("teacher")
    ]);

  if (optionsResult.status === "fulfilled") {
    departmentNames.value = Object.fromEntries(
      (optionsResult.value.data.department || []).map(item => [
        String(item.value),
        displayText(item.label, "未分配部门")
      ])
    );
  } else {
    departmentNames.value = {};
  }

  instructorMasters.value =
    instructorResult.status === "fulfilled"
      ? instructorResult.value
          .map(item => normalizeInstructorMaster(item))
          .filter(item => item.name)
      : [];

  // 教师画像（需求 2 / P2-2）：拉后端维度、指标、快照与汇总；
  // 失败时静默降级到本地业务记录口径，不打断页面。
  await hydratePortrait();
}

onMounted(loadTeachingData);

async function addTask() {
  const teacherId = activeTeacherId.value;
  const title = taskForm.title.trim();
  if (!title || !teacherId || !canManageGrowth.value || savingTask.value) return;
  savingTask.value = true;
  try {
    await createPortraitGrowth({
      teacher_id: teacherId, title, content: taskForm.content.trim() || null,
      due_date: taskForm.dueDate || null
    });
    if (teacherId === activeTeacherId.value) {
      taskDialogVisible.value = false;
      await loadGrowthTasks();
    }
    message("已添加成长任务", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "添加成长任务失败"), { type: "error" });
  } finally {
    savingTask.value = false;
  }
}
</script>

<template>
  <ReListPresentation>
  <div class="teacher-portrait-page list-page list-presentation-container">
    <el-alert
      v-if="portraitNotice"
      :title="portraitNotice"
      type="info"
      :closable="false"
      class="mb-4"
    />
    <ReListHeading title="教师个人画像">
      <template #actions>
        <el-button
          v-if="canScoreTeaching"
          type="primary"
          :disabled="!assessmentTeacher"
          :icon="Document"
          @click="teachingAssessmentOpen = true"
        >
          教学常规考核
        </el-button>
        <el-tag v-if="!canViewAssessment" type="success" effect="light">本人画像 · 只读</el-tag>
        <el-tag effect="plain">
          {{ factPeriodLabel }}
        </el-tag>
      </template>
    </ReListHeading>
    <TeachingAssessmentDialog
      v-if="canScoreTeaching && assessmentTeacher"
      v-model="teachingAssessmentOpen"
      :teacher-id="assessmentTeacher.id"
      :teacher-name="assessmentTeacher.full_name"
    />
      <div v-if="canViewAssessment" class="list-context-selector">
        <el-select
          v-model="activeTeacherId"
          class="teacher-switcher"
          size="large"
          @change="switchTeacher"
        >
          <el-option
            v-for="item in overviewTeachers"
            :key="item.id"
            :label="`${item.full_name} · ${item.teacher_no}`"
            :value="item.id"
          />
        </el-select>
      </div>

    <el-alert
      v-if="overviewTeachersError"
      :title="overviewTeachersError"
      type="info"
      :closable="false"
      class="mb-4"
    >
      <el-button data-action="primary" link type="primary" @click="loadOverviewTeachers"
        >重新加载教师列表</el-button
      >
    </el-alert>
    <el-alert
      v-if="overviewError"
      :title="overviewError"
      type="error"
      :closable="false"
      class="mb-4"
    >
      <el-button data-action="primary" link type="primary" @click="loadOverview"
        >重新加载资料与统计</el-button
      >
    </el-alert>

    <section
      class="profile-grid"
      :class="{ 'is-self-view': isTeacherSelfView }"
    >
      <article v-loading="overviewLoading" class="profile-card surface-card">
        <div class="profile-heading">
          <el-avatar :size="64" class="teacher-avatar">{{
            factProfile?.full_name.slice(-2) || "—"
          }}</el-avatar>
          <div>
            <div class="name-line">
              <h2>{{ factName }}</h2>
              <el-tag
                size="small"
                :type="factProfile?.is_active ? 'success' : 'info'"
                effect="light"
                >{{ factStatus }}</el-tag
              >
            </div>
            <el-tooltip
              :content="`${factTitle} · ${factCourses}`"
              placement="top"
              :show-after="300"
            >
              <p>{{ factTitle }} · {{ factCourses }}</p>
            </el-tooltip>
            <el-tag class="level-tag" size="small" effect="plain">{{
              factProfile
                ? factProfile.teacher_type_name || "教师类型未填写"
                : "—"
            }}</el-tag>
          </div>
          <el-button
            data-action="edit"
            v-if="
              canViewAssessment &&
              hasPerms('education:list') &&
              hasPerms('education:update')
            "
            class="profile-link"
            link
            type="primary"
            @click="
              router.push({
                path: '/education/instructors',
                query: { source: factProfile?.teacher_no },
              })
            "
          >
            维护档案
          </el-button>
        </div>
        <dl class="profile-details">
          <div v-for="item in factFields" :key="item.label">
            <dt>{{ item.label }}</dt>
            <dd>
              <el-tooltip
                :content="item.value"
                placement="top"
                :show-after="300"
              >
                <span class="profile-value">{{ item.value }}</span>
              </el-tooltip>
            </dd>
          </div>
        </dl>
        <p v-if="!factProfile">{{ factEmptyText }}</p>
      </article>

      <article
        v-if="canViewAssessment"
        class="score-card surface-card score-card-clickable"
        role="button"
        tabindex="0"
        @click="scoreDrawerVisible = true"
        @keyup.enter="scoreDrawerVisible = true"
      >
        <div class="score-card-heading">
          <div class="section-label">综合发展指数</div>
          <span class="ai-entry-hint"><MagicStick /> 查看 AI 归因</span>
        </div>
        <div class="score-main">
          <el-progress
            type="dashboard"
            :percentage="portraitScoreHidden ? 0 : portraitScore"
            :stroke-width="10"
            :width="126"
            color="#2468a8"
          >
            <template #default="{ percentage }">
              <div class="score-number">
                {{ portraitScoreHidden ? "—" : percentage }}
              </div>
              <span>发展指数</span>
            </template>
          </el-progress>
          <div class="score-copy">
            <strong>{{
              portraitScoreHidden ? "考核打分未开放" : "表现稳健"
            }}</strong>
            <p v-if="portraitScoreHidden">
              本期画像按「不含考核打分」口径开放，维度得分与成长建议仍可查看。
            </p>
            <p v-else>教学质量与课程建设保持优势，建议持续沉淀教研成果。</p>
          </div>
        </div>
        <div class="score-meta">
          <div>
            <span>模型版本</span>
            <strong>{{ abilityModelMeta.version }}</strong>
          </div>
          <div>
            <span>评价维度</span>
            <strong>{{ portraitAbility.length }} 项</strong>
          </div>
        </div>
      </article>

      <div class="metric-grid">
        <article class="metric-card surface-card">
          <div class="metric-icon blue"><Calendar /></div>
          <div>
            <span
              :title="
                overview
                  ? `${overview.week.start_date} 至 ${overview.week.end_date}`
                  : ''
              "
              >本周排课</span
            ><strong
              >{{ overview?.workload.periods ?? "—"
              }}<small v-if="overview?.workload.periods != null">
                节</small
              ></strong
            >
          </div>
          <p>
            {{ factWorkloadNote }}
          </p>
        </article>
        <article
          v-if="canViewAssessment"
          class="metric-card surface-card"
          :class="{ clickable: hasPerms('education:lesson-evaluation:view') }"
          :role="
            hasPerms('education:lesson-evaluation:view') ? 'button' : undefined
          "
          :tabindex="
            hasPerms('education:lesson-evaluation:view') ? 0 : undefined
          "
          @click="
            hasPerms('education:lesson-evaluation:view') &&
            openBusiness('/education/lesson-evaluations')
          "
          @keyup.enter="
            hasPerms('education:lesson-evaluation:view') &&
            openBusiness('/education/lesson-evaluations')
          "
        >
          <div class="metric-icon green"><Medal /></div>
          <div>
            <span>本学期课堂评价</span
            ><strong
              >{{ overview?.classroom.average_score ?? "—"
              }}<small v-if="overview?.classroom.average_score != null">
                分</small
              ></strong
            >
          </div>
          <p>
            {{ factEvaluationNote }}
          </p>
        </article>
        <article
          class="metric-card surface-card"
          :class="{ clickable: hasPerms('lesson_plan:list') }"
          :role="hasPerms('lesson_plan:list') ? 'button' : undefined"
          :tabindex="hasPerms('lesson_plan:list') ? 0 : undefined"
          @click="
            hasPerms('lesson_plan:list') &&
            openBusiness('/education/lesson-plan-check')
          "
          @keyup.enter="
            hasPerms('lesson_plan:list') &&
            openBusiness('/education/lesson-plan-check')
          "
        >
          <div class="metric-icon orange"><Document /></div>
          <div>
            <span>本学期教案提交率</span
            ><strong
              >{{ overview?.preparation.rate ?? "—"
              }}<small v-if="overview?.preparation.rate != null"
                >%</small
              ></strong
            >
          </div>
          <p>
            {{ factPreparationNote }}
          </p>
        </article>
        <article class="metric-card surface-card">
          <div class="metric-icon purple"><Reading /></div>
          <div><span>本学年培训</span><strong>—</strong></div>
          <p>培训学时台账暂未接入</p>
        </article>
      </div>
    </section>

    <AiGrowthCompanion
      v-if="overview"
      :overview="{ period: overview.period, workload: overview.workload, preparation: overview.preparation, monthly_preparation: overview.monthly_preparation }"
      :tasks="assistantTasks"
      :total-tasks="teacherTasks.length"
      :tasks-loading="growthLoading"
      :tasks-unavailable="Boolean(growthError || (isTeacherSelfView && portraitNotice))"
      :can-manage="canManageGrowth"
      @show-tasks="showAllGrowthTasks"
      @generate-task="openTaskForm"
    />

    <section
      class="content-grid"
      :class="{ 'is-self-view': isTeacherSelfView }"
    >
      <article v-if="canViewAssessment" class="surface-card ability-card">
        <div class="card-title">
          <div>
            <div class="ai-section-title">
              <h3>能力结构</h3>
              <span><MagicStick /> AI 能力预测</span>
            </div>
            <p>
              {{ abilityModelMeta.version }} · {{ abilityModelMeta.period }} ·
              AI 综合现有任务与推荐提升方案预测能力变化
            </p>
          </div>
          <div class="ability-view-actions">
            <el-radio-group v-model="abilityViewMode" size="small">
              <el-radio-button value="current">当前能力</el-radio-button>
              <el-radio-button value="forecast">AI 预测结果</el-radio-button>
            </el-radio-group>
            <el-tag effect="light" type="primary">{{
              abilityPeriodLabel
            }}</el-tag>
          </div>
        </div>
        <div class="ability-visual">
          <AbilityRadar
            :data="portraitAbility"
            :forecast="
              abilityViewMode === 'forecast' ? projectedAbility : undefined
            "
          />
          <div class="ability-score-list">
            <div
              v-for="item in abilityDisplayData"
              :key="item.label"
              class="ability-score-item"
            >
              <div class="ability-score-main">
                <i :style="{ backgroundColor: item.color }" />
                <span>{{ item.label }}</span>
                <strong>{{ item.value }}</strong>
                <b
                  v-if="
                    abilityViewMode === 'forecast' &&
                    'forecastGain' in item &&
                    item.forecastGain
                  "
                  class="forecast-gain"
                >
                  AI 预计 +{{ item.forecastGain }}
                </b>
              </div>
              <div class="ability-score-target">
                <span>岗位目标 {{ item.target }}</span>
                <em :class="{ met: item.value >= item.target }">
                  {{ abilityGapLabel(item.value, item.target) }}
                </em>
              </div>
            </div>
          </div>
        </div>
        <div class="ability-insight">
          <MagicStick />
          <strong>AI 分析</strong>
          <span>{{
            abilityViewMode === "forecast"
              ? forecastAbilityInsight
              : abilityInsight
          }}</span>
          <el-tag class="ability-eta" size="small" effect="plain">
            {{ abilityEtaLabel }}
          </el-tag>
          <el-button
            data-action="view"
            link
            type="primary"
            @click="showAllGrowthTasks"
            >查看 AI 建议任务</el-button
          >
        </div>
      </article>

      <article class="surface-card task-card">
        <div class="card-title">
          <div>
            <div class="ai-section-title">
              <h3>成长任务</h3>
              <span><MagicStick /> AI 智能编排</span>
            </div>
            <p v-if="growthLoading">正在读取成长任务</p>
            <p v-else-if="teacherTasks.length">
              完成 {{ completedTasks }}/{{ teacherTasks.length }} 项 · 按截止时间与任务状态排序
            </p>
            <p v-else-if="!growthError && !(isTeacherSelfView && portraitNotice)">暂无成长任务</p>
          </div>
          <div class="task-actions">
            <el-button
              data-action="neutral"
              link
              @click="showAllGrowthTasks"
              >查看全部</el-button
            >
            <el-button
              v-if="canManageGrowth"
              data-list-action="create"
              type="primary"
              link
              :icon="Plus"
              @click="openTaskForm()"
              >添加任务</el-button
            >
          </div>
        </div>
        <el-alert v-if="growthError" :title="growthError" type="error" :closable="false">
          <el-button link type="primary" @click="loadGrowthTasks">重试</el-button>
        </el-alert>
        <el-progress
          v-if="teacherTasks.length"
          :percentage="progress"
          :show-text="false"
          :stroke-width="7"
          color="#36a985"
          class="task-progress"
        />
        <div class="task-list">
          <div
            v-for="item in prioritizedTeacherTasks.slice(0, 3)"
            :key="item.id"
            class="task-item"
          >
            <el-icon
              class="task-check"
              :class="{ done: item.status === '已完成' }"
              ><CircleCheck
            /></el-icon>
            <div class="task-copy">
              <div class="task-title-line">
                <strong>{{ item.title }}</strong>
                <em :class="'priority-' + item.aiPriority">{{
                  item.priorityScore === 0
                    ? item.aiPriority
                    : "AI " + item.aiPriority
                }}</em>
              </div>
              <span
                >{{ item.kind }} · {{ item.period }} · {{ item.scheduleHint }} ·
                {{ item.etaLabel }}</span
              >
              <small v-if="item.riskLabel" :class="['task-risk', `risk-${item.riskTone}`]">
                {{ item.riskLabel }}
              </small>
            </div>
            <el-button data-action="view" link type="primary" @click="openTaskDetail(item)">查看任务</el-button>
          </div>
        </div>
      </article>
    </section>

    <section class="surface-card detail-card">
      <el-tabs v-model="activeTab" class="portrait-tabs">
        <el-tab-pane label="教学履职" name="overview">
          <div class="tab-grid">
            <div class="table-area">
              <div class="inner-title">
                <span><Calendar /> 本周任课课表</span>
                <div class="inner-title-actions">
                  <em v-if="overview">
                    {{ overview.week.start_date }} 至 {{ overview.week.end_date }}
                    <template v-if="overview.workload.periods !== null"> · {{ overview.workload.periods }} 节</template>
                  </em>
                  <el-button v-if="canOpenFullSchedule" data-action="view" link type="primary" @click="openFullSchedule">
                    查看完整课表
                  </el-button>
                </div>
              </div>
              <p v-if="overview && overview.workload.status !== 'ready'" class="week-schedule-note">{{ overview.workload.message }}</p>
              <el-tabs v-model="selectedScheduleDate" aria-label="按星期查看任课课表">
                <el-tab-pane v-for="day in scheduleDays" :key="day.date" :name="day.date" :label="`${day.label}（${day.count}）`" />
              </el-tabs>
              <ReListTable
                v-loading="overviewLoading"
                list-compact
                list-key="key"
                list-local
                :list-refresh="loadOverview"
                :data="visibleTeacherCourses"
                :empty-text="overviewError ? '课表读取失败' : '当日暂无可显示的任课安排'"
                class="schedule-table"
                size="large"
              >
                <el-table-column prop="time" label="时间" min-width="130" />
                <el-table-column prop="course" label="课程" min-width="160">
                  <template #default="{ row }">
                    {{ row.course }} <el-tag v-if="row.status" size="small" effect="plain">{{ row.status }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column
                  prop="className"
                  label="授课班级"
                  min-width="150"
                />
                <el-table-column prop="room" label="授课地点" min-width="140" />
              </ReListTable>
            </div>
            <div class="record-area">
              <div class="inner-title">
                <span><Clock /> 最近动态</span>
                <em>各业务当前统计周期 · 最近 5 条</em>
              </div>
              <div class="timeline">
                <div
                  v-for="item in portraitRecords"
                  :key="`${item.type}-${item.id}`"
                  class="timeline-item clickable-record"
                  role="button"
                  tabindex="0"
                  @click="openBusinessRecord(item.path, item.id)"
                  @keyup.enter="openBusinessRecord(item.path, item.id)"
                >
                  <div class="timeline-dot" />
                  <div>
                    <div class="record-head">
                      <el-tag size="small" effect="plain">{{
                        item.type
                      }}</el-tag
                      ><el-tag
                        v-if="item.aiSignal"
                        size="small"
                        effect="light"
                        :type="item.aiSignalTone"
                        >AI {{ item.aiSignal }}</el-tag
                      ><time>{{ item.period }} · {{ item.date }}</time>
                    </div>
                    <strong>{{ item.title }}</strong>
                    <p>{{ item.detail }}</p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane
          v-if="canViewAssessment"
          label="听评课与质量"
          name="evaluation"
        >
          <div class="evaluation-summary">
            <div class="quality-score">
              <span>本学期平均评分</span><strong>{{ evaluationAverage }}</strong
              ><small>满分 100</small>
            </div>
            <p>
              当前启用 {{ enabledRuleCounts.evaluation }} 套评价方案、{{
                enabledRuleCounts.guidance
              }}
              套学生反馈方案，课堂评价以督导听课、教研组互评和学生反馈为依据。
            </p>
          </div>
          <div class="quality-ai-panel">
            <div class="quality-ai-heading">
              <span class="quality-ai-icon"><MagicStick /></span>
              <div>
                <strong>{{ assistantName }} AI 综合研判</strong>
                <p>
                  已综合 {{ portraitEvaluations.length }} 条听评课与
                  {{ completedGuidanceCount }} 条学生反馈
                </p>
              </div>
              <el-tag size="small" effect="plain">AI 多源分析</el-tag>
            </div>
            <div class="quality-ai-insights">
              <article
                v-for="item in qualityAiSummary"
                :key="item.label"
                :class="item.tone"
              >
                <span>{{ item.label }}</span>
                <strong>{{ item.value }}</strong>
              </article>
            </div>
          </div>
          <div class="evaluation-list">
            <div
              v-for="item in portraitEvaluations"
              :key="item.date"
              class="evaluation-item"
            >
              <div class="evaluation-date">{{ item.date }}</div>
              <div>
                <strong>{{ item.title }}</strong>
                <p>{{ item.observer }} · {{ item.summary }}</p>
              </div>
              <el-tag type="success" effect="light">{{ item.score }} 分</el-tag>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane label="成长发展" name="growth">
          <div class="growth-grid">
            <div>
              <div class="inner-title">
                <span><Medal /> 资格与证书</span>
              </div>
              <div class="certificate-list">
                <div
                  v-for="item in certificateItems"
                  :key="item.name"
                  class="certificate-item"
                >
                  <span :class="item.color"><Medal /></span>
                  <div>
                    <strong>{{ item.name }}</strong>
                    <p>{{ item.issuer }} · {{ item.date }}</p>
                  </div>
                </div>
              </div>
            </div>
            <div>
              <div ref="taskListHeading" class="inner-title">
                <span><Reading /> 全部成长任务</span>
              </div>
              <el-empty v-if="!growthLoading && !teacherTasks.length" :image-size="48" description="暂无可显示的成长任务" />
              <div class="all-task-list" v-loading="growthLoading">
                <div
                  v-for="item in teacherTasks"
                  :key="item.id"
                  class="all-task-item"
                >
                  <div>
                    <strong>{{ item.title }}</strong>
                    <p>{{ item.kind }} · {{ item.period }}</p>
                  </div>
                  <el-tag :type="statusType(item.status)" effect="light">{{ item.status }}</el-tag>
                  <el-button link type="primary" @click="openTaskDetail(item)">详情</el-button>
                </div>
              </div>
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </section>

    <AiScoreAttributionDrawer
      v-if="canViewAssessment"
      v-model="scoreDrawerVisible"
      :teacher-name="teacher.name"
      :teacher-level="teacher.level"
      :score="portraitScore"
      :ability="portraitAbility"
      :evaluation="evaluationAverage"
      :guidance="guidanceAverage"
      :training-hours="trainingHours"
      :research-points="researchPoints"
      :preparation-rate="preparationRate"
      :peer-average="peerAverage"
      :peer-group-label="peerGroupLabel"
      @generate-task="createGrowthTaskFromGap"
    />

    <el-dialog v-if="canManageGrowth" v-model="taskDialogVisible" title="添加成长任务" width="460px">
      <el-form label-position="top" :disabled="savingTask" @submit.prevent="addTask">
        <el-form-item label="任务名称" required>
          <el-input v-model="taskForm.title" maxlength="256" placeholder="例如：完成课程标准修订" />
        </el-form-item>
        <el-form-item label="截止日期">
          <el-date-picker v-model="taskForm.dueDate" type="date" value-format="YYYY-MM-DD" />
        </el-form-item>
        <el-form-item label="任务说明">
          <el-input v-model="taskForm.content" type="textarea" :rows="3" maxlength="2000" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="savingTask" @click="taskDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingTask" :disabled="!taskForm.title.trim()" @click="addTask">添加</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="taskDetailVisible" title="成长任务详情" width="480px">
      <el-descriptions v-if="selectedTask" :column="1" border>
        <el-descriptions-item label="任务">{{ selectedTask.title }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ selectedTask.status }}</el-descriptions-item>
        <el-descriptions-item label="进度">{{ selectedTask.progress ?? 0 }}%</el-descriptions-item>
        <el-descriptions-item label="完成期限">{{ selectedTask.period }}</el-descriptions-item>
        <el-descriptions-item label="任务说明">{{ selectedTask.evidence || "暂无说明" }}</el-descriptions-item>
      </el-descriptions>
      <template #footer>
        <el-button :icon="MagicStick" @click="discussTask">与{{ assistantName }}讨论任务</el-button>
      </template>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<style lang="scss" scoped>
.teacher-portrait-page {
  box-sizing: border-box;
  min-width: 0;
  margin: 0;
  color: #1d3557;
}

.portrait-hero {
  display: flex;
  gap: 24px;
  align-items: center;
  justify-content: space-between;
  min-height: 166px;
  padding: 30px 36px;
  margin-bottom: 18px;
  overflow: hidden;
  color: #fff;
  background:
    radial-gradient(circle at 88% 22%, rgb(121 190 255 / 38%), transparent 25%),
    linear-gradient(118deg, #163f72, #2468a8 62%, #4a91d2);
  border-radius: 16px;
  box-shadow: 0 14px 28px rgb(27 78 130 / 16%);
}

.hero-eyebrow {
  margin-bottom: 6px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 1.7px;
  opacity: 0.76;
}

.portrait-hero h1 {
  margin: 0;
  font-size: 30px;
  letter-spacing: 1px;
}

.portrait-hero p {
  margin: 10px 0 0;
  font-size: 14px;
  opacity: 0.84;
}

.hero-actions {
  display: flex;
  gap: 12px;
  align-items: center;
}

.overview-back {
  --el-button-bg-color: rgb(255 255 255 / 12%);
  --el-button-border-color: rgb(255 255 255 / 36%);
  --el-button-text-color: #fff;
  --el-button-hover-bg-color: rgb(255 255 255 / 20%);
  --el-button-hover-border-color: rgb(255 255 255 / 55%);
  --el-button-hover-text-color: #fff;
}

.term-tag {
  --el-tag-bg-color: rgb(255 255 255 / 14%);
  --el-tag-border-color: rgb(255 255 255 / 30%);
  --el-tag-text-color: #fff;
}

.teacher-switcher {
  width: 245px;
}

.surface-card {
  background: var(--el-bg-color);
  border: 1px solid #e8eef6;
  border-radius: 14px;
  box-shadow: 0 6px 20px rgb(33 70 115 / 5%);
}

.profile-grid {
  display: grid;
  grid-template-columns:
    minmax(380px, 1.25fr) minmax(290px, 0.9fr)
    minmax(360px, 1.1fr);
  gap: 16px;
  margin-bottom: 18px;
}

.profile-grid.is-self-view {
  grid-template-columns: minmax(560px, 1.25fr) minmax(460px, 1fr);
}

.profile-grid.is-self-view .metric-grid {
  grid-template-columns: 1fr;
}

.profile-grid.is-self-view .metric-card {
  display: grid;
  grid-template-rows: auto auto;
  grid-template-columns: 42px minmax(0, 1fr) auto;
  gap: 2px 14px;
  align-items: center;
  padding: 16px 20px;
}

.profile-grid.is-self-view .metric-icon {
  grid-row: 1 / -1;
}

.profile-grid.is-self-view .metric-card > div:nth-child(2) {
  min-width: 0;
  margin-top: 0;
}

.profile-grid.is-self-view .metric-card strong {
  margin-top: 2px;
  font-size: 22px;
}

.profile-grid.is-self-view .metric-card p {
  grid-row: 1 / -1;
  grid-column: 3;
  padding-right: 30px;
  margin: 0;
  white-space: nowrap;
}

.profile-card,
.score-card {
  padding: 23px 25px;
}

.score-card {
  display: flex;
  flex-direction: column;
}

.score-card-clickable {
  cursor: pointer;
  transition:
    transform 160ms ease,
    box-shadow 160ms ease,
    border-color 160ms ease;
}

.score-card-clickable:hover,
.score-card-clickable:focus-visible {
  outline: none;
  border-color: #cbdff2;
  box-shadow: 0 12px 28px rgb(33 70 115 / 10%);
  transform: translateY(-2px);
}

.score-card-heading {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}

.ai-entry-hint {
  display: flex;
  gap: 5px;
  align-items: center;
  font-size: 11px;
  color: #3475b3;
}

.ai-entry-hint svg {
  width: 14px;
  height: 14px;
}

.profile-heading {
  display: flex;
  gap: 15px;
  align-items: center;
}

.profile-link {
  align-self: flex-start;
  margin-left: auto;
}

.teacher-avatar {
  flex: none;
  font-size: 20px;
  font-weight: 700;
  color: #fff;
  background: linear-gradient(135deg, #2468a8, #65a7e2);
}

.name-line {
  display: flex;
  gap: 8px;
  align-items: center;
}

.name-line h2 {
  margin: 0;
  font-size: 20px;
}

.profile-heading p {
  margin: 5px 0 7px;
  font-size: 13px;
  color: #6d7f98;
}

.level-tag {
  color: #2468a8;
  background: #eff7ff;
  border-color: #c8def2;
}

.profile-details {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px 10px;
  padding: 20px 0 0;
  margin: 19px 0 0;
  border-top: 1px solid #edf1f6;
}

.profile-details div {
  min-width: 0;
}

.profile-details dt {
  margin-bottom: 5px;
  font-size: 12px;
  color: #8a9ab0;
}

.profile-details dd {
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  color: #435875;
  white-space: nowrap;
}

.profile-value {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.section-label {
  font-size: 13px;
  color: #7588a4;
}

.score-main {
  display: flex;
  flex: 1;
  gap: 20px;
  align-items: center;
  justify-content: center;
  margin-top: 10px;
}

.score-number {
  font-size: 29px;
  font-weight: 700;
  line-height: 30px;
  color: #2468a8;
}

.score-main :deep(.el-progress__text span) {
  display: block;
  margin-top: 2px;
  font-size: 11px;
  color: #91a1b5;
}

.score-copy strong {
  font-size: 17px;
}

.score-copy p {
  max-width: 175px;
  margin: 9px 0 0;
  font-size: 13px;
  line-height: 1.7;
  color: #7c8ca3;
}

.score-meta {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
  padding-top: 15px;
  margin-top: 16px;
  border-top: 1px solid #edf1f6;
}

.score-meta div {
  min-width: 0;
}

.score-meta span,
.score-meta strong {
  display: block;
}

.score-meta span {
  margin-bottom: 5px;
  font-size: 11px;
  color: #91a1b5;
}

.score-meta strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  color: #435875;
  white-space: nowrap;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  min-height: 0;
  height: 100%;
  background: var(--el-bg-color);
  border: 1px solid #e8eef6;
  border-radius: 14px;
  box-shadow: 0 6px 20px rgb(33 70 115 / 5%);
  overflow: hidden;
}

.metric-card {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 0;
  padding: 18px;
  overflow: hidden;
  border: 0;
  border-radius: 0;
  box-shadow: none;
}

.metric-card.clickable {
  cursor: pointer;
  transition:
    transform 160ms ease,
    box-shadow 160ms ease;
}

.metric-card.clickable:hover {
  box-shadow: 0 12px 26px rgb(33 70 115 / 10%);
  transform: translateY(-2px);
}

.task-actions {
  display: flex;
  align-items: center;
}

.metric-card::after {
  position: absolute;
  right: -32px;
  bottom: -45px;
  width: 120px;
  height: 120px;
  content: "";
  background: var(--metric-tint, #edf6ff);
  border-radius: 50%;
}

.metric-grid .metric-card:nth-child(1) {
  --metric-tint: #edf6ff;
}

.metric-grid .metric-card:nth-child(2) {
  --metric-tint: #eef9f5;
}

.metric-grid .metric-card:nth-child(3) {
  --metric-tint: #fff6e9;
}

.metric-grid .metric-card:nth-child(4) {
  --metric-tint: #f4f0ff;
}

.metric-icon {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 10px;
}

.metric-icon svg,
.ability-insight svg {
  width: 17px;
  height: 17px;
}

.blue {
  color: #2468a8;
  background: #e9f3ff;
}

.green {
  color: #229d75;
  background: #e8f8f1;
}

.orange {
  color: #db8714;
  background: #fff3df;
}

.purple {
  color: #7659cc;
  background: #f0ebff;
}

.metric-card > div:nth-child(2) {
  margin-top: 8px;
}

.metric-card span {
  display: block;
  font-size: 13px;
  color: #7588a4;
}

.metric-card strong {
  display: block;
  margin-top: 4px;
  font-size: 25px;
}

.metric-card strong small {
  font-size: 12px;
  font-weight: 400;
  color: #7588a4;
}

.metric-card p {
  z-index: 1;
  margin: 5px 0 0;
  font-size: 12px;
  color: #95a4b5;
}

.metric-card b {
  color: #2468a8;
}

.content-grid {
  display: grid;
  grid-template-columns: 1.55fr 1fr;
  gap: 16px;
  margin-bottom: 18px;
}

.content-grid.is-self-view {
  grid-template-columns: 1fr;
}

.content-grid.is-self-view .task-list {
  grid-template-columns: repeat(auto-fit, minmax(420px, 1fr));
  gap: 12px;
}

.content-grid.is-self-view .task-item {
  align-items: flex-start;
  min-width: 0;
  padding: 14px;
  background: #fbfcfe;
  border: 1px solid #e7edf5;
  border-radius: 10px;
}

.content-grid.is-self-view .task-title-line strong {
  flex: 0 1 auto;
}

.ability-card,
.task-card {
  padding: 22px 24px;
}

.card-title,
.inner-title {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
}

.card-title h3,
.inner-title span {
  display: flex;
  gap: 7px;
  align-items: center;
  margin: 0;
  font-size: 16px;
  color: #234564;
}

.card-title p {
  margin: 6px 0 0;
  font-size: 12px;
  color: #8898ac;
}

.ai-section-title {
  display: flex;
  gap: 9px;
  align-items: center;
}

.ai-section-title > span {
  display: flex;
  gap: 4px;
  align-items: center;
  padding: 2px 7px;
  font-size: 10px;
  font-weight: 600;
  color: #286da9;
  background: #eaf4ff;
  border: 1px solid #d3e5f6;
  border-radius: 6px;
}

.ai-section-title svg {
  width: 12px;
  height: 12px;
}

.ability-view-actions {
  display: flex;
  flex: none;
  gap: 10px;
  align-items: center;
}

.ability-view-actions :deep(.el-radio-group) {
  flex: none;
  flex-wrap: nowrap;
  white-space: nowrap;
}

.ability-view-actions :deep(.el-radio-button) {
  flex: none;
}

.ability-view-actions :deep(.el-radio-button__inner) {
  padding: 6px 11px;
  font-size: 11px;
  white-space: nowrap;
}

.ability-visual {
  display: grid;
  grid-template-columns: minmax(260px, 1.05fr) minmax(230px, 0.95fr);
  gap: 22px;
  align-items: center;
  margin-top: 10px;
}

.ability-score-list {
  min-width: 0;
}

.ability-score-item {
  padding: 9px 0;
  border-bottom: 1px dashed #e5ebf2;
}

.ability-score-item:last-child {
  border-bottom: 0;
}

.ability-score-main,
.ability-score-target {
  display: flex;
  gap: 7px;
  align-items: center;
  justify-content: space-between;
}

.ability-score-main i {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.ability-score-main span {
  flex: 1;
  font-size: 13px;
  color: #58708d;
}

.ability-score-main strong {
  font-size: 15px;
  color: #2c5079;
}

.forecast-gain {
  padding: 1px 6px;
  font-size: 10px;
  font-weight: 600;
  color: #268a6c;
  background: #e9f7f2;
  border-radius: 6px;
}

.ability-score-target {
  padding-left: 14px;
  margin-top: 4px;
  font-size: 11px;
  color: #98a6b7;
}

.ability-score-target em {
  font-style: normal;
  color: #dc8b22;
}

.ability-score-target em.met {
  color: #2b9b78;
}

.ability-insight {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 10px 12px;
  margin-top: 19px;
  font-size: 12px;
  line-height: 1.5;
  color: #4a78a8;
  background: #f1f7fd;
  border-radius: 8px;
}

.ability-insight > strong {
  flex: none;
  font-size: 11px;
  color: #286da9;
}

.ability-insight .el-button {
  flex: none;
  margin-left: auto;
}

.ability-eta {
  flex: none;
  color: #2b8a6d;
  background: #eff9f5;
  border-color: #d6eee5;
}

.task-progress {
  margin: 15px 0 11px;
}

.task-list {
  display: grid;
  gap: 3px;
}

.task-item {
  display: flex;
  gap: 9px;
  align-items: center;
  padding: 10px 0;
  border-bottom: 1px dashed #e9eef4;
}

.task-item:last-child {
  border-bottom: 0;
}

.task-check {
  font-size: 19px;
  color: #b8c5d3;
}

.task-check.done {
  color: #32ad83;
}

.task-copy {
  flex: 1;
  min-width: 0;
}

.task-copy strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  color: #3e5976;
  white-space: nowrap;
}

.task-title-line {
  display: flex;
  gap: 7px;
  align-items: center;
}

.task-title-line strong {
  flex: 1;
  min-width: 0;
}

.task-title-line em {
  flex: none;
  padding: 1px 6px;
  font-size: 10px;
  font-style: normal;
  color: #61778f;
  background: #f0f4f8;
  border-radius: 6px;
}

.task-title-line .priority-紧急 {
  color: #d45567;
  background: #fff0f3;
}

.task-title-line .priority-优先 {
  color: #cf7d16;
  background: #fff4e3;
}

.task-title-line .priority-已完成 {
  color: #268c6c;
  background: #eaf7f2;
}

.task-copy span {
  display: block;
  margin-top: 4px;
  font-size: 11px;
  color: #98a6b7;
}

.task-risk {
  display: inline-block;
  margin-top: 4px;
  font-size: 10px;
  font-style: normal;
}

.risk-danger {
  color: #d45c6d;
}

.risk-warning {
  color: #d28a22;
}

.risk-success {
  color: #2a9977;
}

.risk-info {
  color: #557ca6;
}

.week-schedule-note {
  margin: 0 0 10px;
  color: var(--el-text-color-secondary);
}

.detail-card {
  padding: 3px 24px 24px;
}

.portrait-tabs :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
}

.portrait-tabs :deep(.el-tabs__item) {
  height: 54px;
  padding: 0 20px;
  font-weight: 500;
}

.tab-grid,
.growth-grid {
  display: grid;
  grid-template-columns: 1.2fr 0.8fr;
  gap: 30px;
  padding-top: 7px;
}

.inner-title {
  align-items: center;
  min-height: 35px;
}

.inner-title-actions {
  display: flex;
  gap: 12px;
  align-items: center;
}

.inner-title svg {
  width: 17px;
  height: 17px;
  color: #2468a8;
}

.inner-title em {
  font-size: 12px;
  font-style: normal;
  color: #94a3b7;
}

.schedule-table {
  margin-top: 7px;
}

.schedule-table :deep(th.el-table__cell) {
  color: #7890aa;
  background: #f7f9fc;
}

.timeline {
  margin-top: 16px;
}

.timeline-item {
  position: relative;
  display: grid;
  grid-template-columns: 13px 1fr;
  gap: 10px;
  padding-bottom: 15px;
}

.clickable-record {
  cursor: pointer;
  border-radius: 8px;
  transition: background-color 0.2s ease;
}

.clickable-record:hover,
.clickable-record:focus-visible {
  outline: none;
  background: #f5f9fd;
}

.timeline-item:not(:last-child)::before {
  position: absolute;
  top: 14px;
  left: 5px;
  width: 1px;
  height: calc(100% - 3px);
  content: "";
  background: #dce8f4;
}

.timeline-dot {
  z-index: 1;
  box-sizing: border-box;
  width: 11px;
  height: 11px;
  margin-top: 3px;
  background: #2468a8;
  border: 3px solid #d8ebff;
  border-radius: 50%;
}

.record-head {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 5px;
}

.record-head time {
  font-size: 11px;
  color: #97a6b7;
}

.timeline-item strong {
  font-size: 13px;
  color: #46617d;
}

.timeline-item p {
  margin: 5px 0 0;
  font-size: 12px;
  color: #92a0b0;
}

.evaluation-summary {
  display: flex;
  gap: 22px;
  align-items: center;
  padding: 19px 22px;
  margin-top: 13px;
  background: linear-gradient(90deg, #f1f7fd, #fbfdff);
  border-radius: 12px;
}

.quality-score {
  display: grid;
  grid-template-columns: auto auto;
  column-gap: 8px;
  align-items: baseline;
  min-width: 190px;
}

.quality-score span {
  grid-column: 1 / -1;
  font-size: 12px;
  color: #7890aa;
}

.quality-score strong {
  font-size: 33px;
  color: #2468a8;
}

.quality-score small {
  color: #9aa8b8;
}

.evaluation-summary > p {
  margin: 0;
  font-size: 13px;
  line-height: 1.75;
  color: #667f99;
}

.quality-ai-panel {
  padding: 17px 18px;
  margin-top: 15px;
  background: #fbfcfe;
  border: 1px solid #e6edf5;
  border-radius: 12px;
}

.quality-ai-heading {
  display: flex;
  gap: 10px;
  align-items: center;
}

.quality-ai-heading > .quality-ai-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  color: #2b71b4;
  background: #eaf4ff;
  border-radius: 10px;
}

.quality-ai-heading svg {
  width: 17px;
  height: 17px;
}

.quality-ai-heading > div {
  flex: 1;
}

.quality-ai-heading strong {
  font-size: 13px;
  color: #315473;
}

.quality-ai-heading p {
  margin: 4px 0 0;
  font-size: 11px;
  color: #91a0b1;
}

.quality-ai-heading :deep(.el-tag) {
  color: #4b78a5;
  background: #fff;
  border-color: #d5e2ef;
}

.quality-ai-insights {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-top: 13px;
}

.quality-ai-insights article {
  position: relative;
  min-width: 0;
  padding: 12px 13px 12px 16px;
  overflow: hidden;
  background: #fff;
  border: 1px solid #e8eef5;
  border-radius: 9px;
}

.quality-ai-insights article::before {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 3px;
  content: "";
  background: #3c83c7;
}

.quality-ai-insights article.green::before {
  background: #35a780;
}

.quality-ai-insights article.orange::before {
  background: #e49a36;
}

.quality-ai-insights article.purple::before {
  background: #8067d2;
}

.quality-ai-insights span {
  display: block;
  margin-bottom: 6px;
  font-size: 11px;
  color: #8c9bad;
}

.quality-ai-insights strong {
  display: block;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.6;
  color: #48627c;
}

.evaluation-list {
  display: grid;
  gap: 1px;
  margin-top: 15px;
}

.evaluation-item,
.all-task-item {
  display: flex;
  gap: 16px;
  align-items: center;
  padding: 16px 6px;
  border-bottom: 1px solid #edf1f6;
}

.evaluation-date {
  font-size: 12px;
  color: #7c92aa;
}

.evaluation-item > div:nth-child(2) {
  flex: 1;
}

.evaluation-item strong,
.certificate-item strong,
.all-task-item strong {
  font-size: 14px;
  color: #3d5774;
}

.evaluation-item p,
.certificate-item p,
.all-task-item p {
  margin: 5px 0 0;
  font-size: 12px;
  color: #92a0b0;
}

.certificate-list,
.all-task-list {
  display: grid;
  gap: 6px;
  margin-top: 14px;
}

.certificate-item {
  display: flex;
  gap: 11px;
  align-items: center;
  padding: 11px 0;
  border-bottom: 1px solid #edf1f6;
}

.certificate-item > span {
  display: grid;
  place-items: center;
  width: 35px;
  height: 35px;
  border-radius: 10px;
}

.certificate-item svg {
  width: 18px;
  height: 18px;
}

.certificate-item .blue {
  color: #2468a8;
  background: #e9f3ff;
}

.certificate-item .green {
  color: #249d78;
  background: #e8f8f1;
}

.certificate-item .purple {
  color: #7659cc;
  background: #f0ebff;
}

.certificate-item .orange {
  color: #db8714;
  background: #fff3df;
}

.all-task-item {
  justify-content: space-between;
  padding: 10px 0;
}

.all-task-item > div {
  min-width: 0;
}

@media (width <= 1440px) {
  .profile-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .metric-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
    grid-column: 1 / -1;
  }

  .metric-card {
    min-height: 138px;
  }

  .profile-details {
    grid-template-columns: repeat(3, 1fr);
  }
}

@media (width <= 900px) {
  .portrait-hero,
  .hero-actions {
    flex-direction: column;
    align-items: flex-start;
  }

  .teacher-switcher {
    width: min(100%, 320px);
  }

  .content-grid,
  .tab-grid,
  .growth-grid {
    grid-template-columns: 1fr;
  }

  .quality-ai-insights {
    grid-template-columns: 1fr;
  }

  .profile-grid,
  .profile-grid.is-self-view {
    grid-template-columns: 1fr;
  }

  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-column: auto;
  }

  .profile-grid.is-self-view .metric-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .profile-grid.is-self-view .metric-card {
    display: flex;
    min-height: 138px;
    padding: 18px;
  }

  .profile-grid.is-self-view .metric-card > div:nth-child(2) {
    margin-top: 8px;
  }

  .profile-grid.is-self-view .metric-card strong {
    margin-top: 4px;
    font-size: 25px;
  }

  .profile-grid.is-self-view .metric-card p {
    padding-right: 0;
    margin: 5px 0 0;
    white-space: normal;
  }

  .content-grid.is-self-view .task-list {
    grid-template-columns: 1fr;
  }

  .record-area {
    padding-top: 5px;
  }

  .detail-card {
    padding-right: 16px;
    padding-left: 16px;
  }
}

@media (width <= 620px) {
  .portrait-hero {
    padding: 25px 21px;
    border-radius: 12px;
  }

  .portrait-hero h1 {
    font-size: 25px;
  }

  .profile-grid,
  .profile-grid.is-self-view {
    grid-template-columns: 1fr;
  }

  .metric-grid,
  .profile-grid.is-self-view .metric-grid {
    grid-template-columns: 1fr;
  }

  .content-grid.is-self-view .task-list {
    grid-template-columns: 1fr;
  }

  .profile-details {
    grid-template-columns: repeat(2, 1fr);
  }

  .ability-visual {
    grid-template-columns: 1fr;
    gap: 4px;
  }

  .ability-view-actions {
    flex-direction: column;
    align-items: flex-end;
  }

  .profile-card,
  .score-card,
  .ability-card,
  .task-card {
    padding: 19px;
  }

  .score-main {
    gap: 9px;
  }

  .score-copy p {
    max-width: none;
  }

  .evaluation-summary {
    flex-direction: column;
    gap: 10px;
    align-items: flex-start;
  }

  .evaluation-item {
    flex-wrap: wrap;
    gap: 9px;
    align-items: flex-start;
  }

  .evaluation-item > div:nth-child(2) {
    min-width: calc(100% - 82px);
  }

  .portrait-tabs :deep(.el-tabs__item) {
    padding: 0 11px;
    font-size: 13px;
  }

  .inner-title-actions {
    flex-wrap: wrap;
    gap: 4px 10px;
    justify-content: flex-end;
  }
}
</style>
