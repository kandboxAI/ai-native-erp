<script setup lang="ts">
import ActionButton from "@/components/ActionButton/index.vue";
import RoomTypeDialog from "./RoomTypeDialog.vue";
import { getDictionaryOptions } from "@/api/systemDictionary";
const roomTypesOpen = ref(false);
import CourseRoomDialog from "../offering-matrix/CourseRoomDialog.vue";
import BatchEnrollmentDialog from "./BatchEnrollmentDialog.vue";
import { studentQuestions } from "./assistant";
import { isFinanceDemoEntity, financeDemoEntities, financeDemoDefaults } from "@plugins/edu/web/src/api/eduFinanceDemo";
import { computed, defineAsyncComponent, onActivated, onMounted, reactive, ref, watch, type Component } from "vue";
import MasterDataChanges from "./MasterDataChanges.vue";
import LabDetailsFields, { type LabDetailsForm } from "../../training-room/components/LabDetailsFields.vue";
import FeeWorkspace from "../finance/FeeWorkspace.vue";
import FeeYearWorkspace from "../finance/FeeYearWorkspace.vue";
import FeeTreatmentGroups from "../finance/FeeTreatmentGroups.vue";
const feeTreatmentsVisible = ref(false);
import { feeOptions as getFeeManagementOptions } from "@plugins/edu/web/src/api/educationFeeManagement";
import { masterDataEntities } from "@plugins/edu/web/src/api/masterDataChanges";
import { useRoute, useRouter } from "vue-router";
import { transformI18n } from "@/plugins/i18n";
import { ElMessageBox, type UploadFile, type UploadInstance } from "element-plus";
import dayjs from "dayjs";
import { PureTableBar } from "@/components/RePureTableBar";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http/index";
import { hasPerms } from "@/utils/auth";
import {
  deleteEduRow,
  downloadEducationImportTemplate,
  downloadFeeExport,
  exportEducationBaseData,
  getEduList,
  getEducationKnowledgeConfiguration,
  getEducationRoomDetail,
  getEduOptions,
  getEducationCapabilities,
  importEducationData,
  insuranceTypeLabels,
  type InsuranceTypeCode,
  isFeeBackedEntity,
  isRealEducationEntity,

  type FeeExportKind,
  type EducationPageCapabilities,

  type OfferingCandidateCourse,
  type OfferingCandidateTeacher,
  getOfferingCandidates,
  saveEduRow
} from "@plugins/edu/web/src/api/education";
import { eduSchemas, type EduField } from "../schemas";
import { useStudentNavigation } from "../student/openProfile";
import AllocationDialog from "./AllocationDialog.vue";
import FeePaymentDialog from "./FeePaymentDialog.vue";
import RefundDialog from "./RefundDialog.vue";
import FeeRecordDialog from "./FeeRecordDialog.vue";
const feeRecordDialog = ref<InstanceType<typeof FeeRecordDialog>>();
import TermBillDialog from "./TermBillDialog.vue";
import {
  ENROLLED_STATUS,
  editableEnrollmentStatusOptions
} from "@plugins/edu/web/src/views/admissions/shared/utils/enrollmentStatus";
import AddFill from "~icons/ri/add-circle-line";
import EditPen from "~icons/ep/edit-pen";
import Delete from "~icons/ep/delete";
import Refresh from "~icons/ep/refresh";
import Profile from "~icons/ri/contacts-book-2-line";
import Download from "~icons/ep/download";
import UploadFilled from "~icons/ep/upload-filled";

import TeacherActivities from "@plugins/edu/web/src/views/admissions/TeacherActivities.vue";
import TeacherAccountDialog from "@plugins/edu/web/src/views/admissions/TeacherAccountDialog.vue";
import { resolveEducationPage } from "./pageContract";
import { relatedConfigurations, type RelatedConfiguration } from "./relatedConfigurations";

defineOptions({ name: "EduList" });
const props = defineProps<{
  entityKey?: string;
  parentFilter?: Record<string, string>;
}>();
const EmbeddedList: Component = defineAsyncComponent(() => import("./index.vue"));
const RegistrationComparisonDialog = defineAsyncComponent(() => import("./RegistrationComparisonDialog.vue"));
const registrationComparisonVisible = ref(false);
const relatedVisible = ref(false);
const relatedSelection = ref<{ entity: string; title: string; filter: Record<string, string> }>();

const courseRoomId=ref<string>();
const route = useRoute();
const router = useRouter();
const capabilities = ref<EducationPageCapabilities>();
const capabilityLoading = ref(true);
const capabilityError = ref("");
let initializationVersion = 0;
const pageRouteName = route.name;
const sourceEntity = ref(props.entityKey || String(route.meta.entity || ""));
const pageState = computed(() =>
  resolveEducationPage(sourceEntity.value, capabilities.value)
);
const entity = computed(() => pageState.value.entity);
const isFeeWorkspace = computed(() => ["fees", "feeSchedule", "feeStructure"].includes(entity.value));
const { openStudentProfile, openStudentPortrait } = useStudentNavigation();
/** 只能查看、不能维护学生（如班主任按关系数据范围查看本班学生）时为只读模式；按权限判断，不按角色 */
const homeroomMode = computed(
  () => hasPerms("student:list") && !hasPerms("student:create")
);
const schema = computed(() => eduSchemas[entity.value]);
const portraitSourceEntity = computed(() => ["studentCertificate", "studentHonor", "studentPost", "studentSkill", "studentEmployment", "studentGuardian", "physicalExam"].includes(entity.value));
const loading = ref(false);

/**
 * 开课计划的级联候选。
 *
 * 之前 11 个字段全是并列的独立下拉（课程 22 门、教师 16 位全给），
 * 用户得自己判断哪些组合合法 —— 这就是「界面很乱」的真正来源。
 * 现在：选班级后课程只留该班专业的，选主讲后协助里自动剔除同一人。
 */
const offeringCandidates = ref<{
  courses: OfferingCandidateCourse[];
  teachers: OfferingCandidateTeacher[];
}>({ courses: [], teachers: [] });
const candidatesLoading = ref(false);
let offeringCandidateRequest = 0;

/** 拉候选并顺手「智能预填」：课程定了之后，机房/连排节数不该再让用户手填。 */
async function loadOfferingCandidates() {
  if (entity.value !== "courseOffering") return;
  const request = ++offeringCandidateRequest;
  if (!form.org_id) {
    offeringCandidates.value = { courses: [], teachers: [] };
    candidatesLoading.value = false;
    return;
  }
  candidatesLoading.value = true;
  try {
    const { data } = await getOfferingCandidates({
      org_id: form.org_id,
      class_id: form.class_id || undefined,
      term_id: form.term_id || undefined,
      course_id: form.course_id || undefined
    });
    if (request !== offeringCandidateRequest) return;
    offeringCandidates.value = {
      courses: data?.courses || [],
      teachers: data?.teachers || []
    };
    // 之前选过、现在被过滤掉的课程要清空，否则会提交一个非法组合
    if (
      form.course_id &&
      !(offeringCandidates.value.courses || []).some(
        c => c.value === form.course_id
      )
    ) {
      form.course_id = undefined;
      applyCourseDefaults(undefined);
    }
    // 课程给了默认节数时自动带出
    applyCourseDefaults(form.course_id);
  } catch (error) {
    if (request !== offeringCandidateRequest) return;
    message(getHttpErrorMessage(error, "读取开课候选失败"), { type: "error" });
    // 候选取不到时退回全量（optionsKey），别让用户什么都选不到
    offeringCandidates.value = { courses: [], teachers: [] };
  } finally {
    if (request === offeringCandidateRequest) candidatesLoading.value = false;
  }
}

/** 课程 → 机房需求 / 连排节数 的默认值预填（用户仍可改）。 */
function applyCourseDefaults(courseId?: string) {
  if (!courseId) return;
  const course = (offeringCandidates.value.courses || []).find(
    c => c.value === courseId
  );
  if (!course) return;
  if (course.default_consecutive_periods)
    form.consecutive_periods = course.default_consecutive_periods;
  if (course.is_lab_required != null)
    form.is_lab_required = course.is_lab_required;
}
const loadError = ref("");
const dataList = ref<any[]>([]);
const optionsMap = ref<
  Record<
    string,
    {
      label: string;
      value: string | number | boolean;
      org_id?: string;
      is_head_teacher?: boolean;
      school_org_ids?: string[];
      quotas?: { major_id: string; quota: number; remaining_count: number }[];
      item_type_code?: string;
      is_refundable?: boolean;
    }[]
  >
>({});
const drawerVisible = ref(false);
const savingCourse = ref(false);
const allocationDialog = ref<InstanceType<typeof AllocationDialog>>();
const feePaymentDialog = ref<InstanceType<typeof FeePaymentDialog>>();
const refundDialog = ref<InstanceType<typeof RefundDialog>>();
const termBillDialog = ref<InstanceType<typeof TermBillDialog>>();
const viewOnly = ref(false);
const importInput = ref<HTMLInputElement>();
const insuranceUpload = ref<UploadInstance>();
const maxInsuranceImportMb = 20;
const importing = ref(false);
const importTarget = ref("");
const ownershipEntities = new Set(["teacher", "course", "teacherCourse", "courseOffering"]);
const importOrganizationVisible = ref(false);
const importOrganization = ref("");
const archiveImportVisible = ref(false);
const archiveImportEntity = ref("");
const archiveAllowUpdate = ref(false);
const archiveInsuranceTypes = ref<InsuranceTypeCode[]>([]);
const archiveKinds = [
  {
    entity: "student",
    title: "基本信息",
    hint: "每一行是一名学生。按当前学校/校区的学号匹配已有学生。允许更新时，选填单元格留空会保留旧值，清空资料请在页面编辑。"
  },
  {
    entity: "studentInsurance",
    title: "保险",
    hint: ""
  },
  {
    entity: "physicalExam",
    title: "体检",
    hint: "每一行是一名已有学生的一次体检。姓名列便于核对，系统按学号匹配。填写报告编号时按学号和报告编号更新；未填时按学号和体检日期更新最早一条。附件请在学生档案中上传。"
  },
  {
    entity: "studentEmployment",
    title: "就业",
    hint: "每一行是一名已有学生的一条实习、就业、升学或意向记录。姓名列便于核对，系统按学号、类型、单位和开始日期匹配。不包含就业回访。"
  }
] as const;

const exporting = ref(false);
type TeacherCredential = { teacher_no: string; full_name: string; login_mobile?: string; initial_password?: string };
const teacherAccountCredentials = ref<TeacherCredential[]>([]);
function rememberTeacherCredentials(rows: TeacherCredential[]) {
  for (const row of rows.filter(item => item.initial_password)) {
    teacherAccountCredentials.value = teacherAccountCredentials.value.filter(item => item.login_mobile !== row.login_mobile);
    teacherAccountCredentials.value.push({ ...row });
  }
}
async function downloadTeacherCredentials() {
  if (!hasPerms("education:teacher-account:manage") || !teacherAccountCredentials.value.length) return;
  try {
    const XLSX = await import("xlsx");
    const sheet = XLSX.utils.aoa_to_sheet([["教师工号", "姓名", "登录手机号", "初始密码"], ...teacherAccountCredentials.value.map(item => [item.teacher_no, item.full_name, item.login_mobile, item.initial_password])]);
    const workbook = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(workbook, sheet, "教师登录账号");
    XLSX.writeFile(workbook, `教师新账号-${dayjs().format("YYYY-MM-DD-HHmmss")}.xlsx`);
  } catch (error) {
    message(getHttpErrorMessage(error, "账号信息下载失败，可点击“下载本次新账号”重试"), { type: "error" });
  }
}



const form = reactive<Record<string, any>>({});
const roomLabNumberLocked = ref(false);
const isLabRoom = computed(() => entity.value === "room" && ["training_room", "computer_lab"].includes(form.room_type_code));

function initializeRoomDetails() {
  if (!isLabRoom.value) return;
  form.lab_details = {
    lab_no: "", building_name: "", manager_name: "", planned_machine_count: 0,
    open_status_code: form.is_active === false ? "closed" : "open", remark: "",
    ...form.lab_details
  };
  if (form.is_active === false && form.lab_details.open_status_code === "open")
    form.lab_details.open_status_code = "closed";
}

function onRoomLabDetailsChange(value: LabDetailsForm) {
  form.lab_details = value;
  form.is_active = value.open_status_code === "open";
}

function formFieldVisible(field: EduField) {
  if (entity.value === "class" && field.prop === "head_teacher_category_code") return Boolean(form.head_teacher_id);
  if (entity.value === "studentApplicant" && field.prop === "enrollment_progress_code") return Boolean(form.id);
  if (field.hideInForm || (field.prop === "name" && !form.name)) return false;
  if (field.prop === "identity_no") return !viewOnly.value && (entity.value === "studentApplicant" || hasPerms("student:identity:manage"));
  if (entity.value === "feeStructure" && !feeScopeFieldVisible(field)) return false;
  if (entity.value === "teacher") {
    if (field.prop === "user_id") return form.account_link_mode === "existing" && hasPerms("education:teacher-account:manage");
    const bound = form.id && form.user_id && form.account_status !== "unlinked";
    if (field.prop === "account_link_mode") return !bound && hasPerms("education:teacher-account:manage");
    if (field.prop === "login_mobile") return !bound && form.account_link_mode !== "existing";
  }
  return !(isLabRoom.value && field.prop === "is_active" && hasPerms("education:lab:manage"));
}

watch(() => [entity.value, form.room_type_code], initializeRoomDetails);
watch(() => form.account_link_mode, (value, oldValue) => {
  if (entity.value === "teacher" && value === "auto" && oldValue === "existing" && !(form.id && form.account_status !== "unlinked")) form.user_id = null;
}, { flush: "sync" });
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});
const query = reactive<Record<string, any>>({ keyword: "" });
function openOfferingMatrix(mode='import') {
  router.push({name:'EduOfferingMatrixImport',query:{...(query.term_id?{term_id:String(query.term_id)}:{}),mode}});
}
watch(()=>route.query.matrix_updated,()=>{if(route.name==='EduCourseOfferings'&&pageReady.value)void onSearch();});
onActivated(() => {
  if (entity.value === "courseOffering" && pageReady.value) void onSearch();
});

const teacherActivities = ref<InstanceType<typeof TeacherActivities>>();
const teacherAccountDialog = ref<InstanceType<typeof TeacherAccountDialog>>();
const admissionOrganizations = computed(() => (optionsMap.value.organization || []) as { value: string; label: string }[]);

const dashboardFilters = ref<Record<string, any>>({});
const dashboardFilterHint = computed(() => {
  const filters = dashboardFilters.value;
  if (!filters.dashboard_metric_key) return "";
  const criteria = filters.dashboard_metric_key === "expense"
    ? entity.value === "expenseClaim"
      ? "已付款报销"
      : "人民币、非退货、有效且已有付款的采购发票"
    : filters.dashboard_metric_key === "budget"
      ? "已提交预算"
      : "已提交、部分折旧、全部折旧、维护中或已资本化的资产";
  return `经营看板：${filters.dashboard_year ? `${filters.dashboard_year} 年，` : ""}${criteria}。重置可清除看板条件。`;
});
function syncSourceQuery() {
  dashboardFilters.value = {};
  query.keyword = props.entityKey ? "" : String(route.query.source || "");
  if (props.entityKey) return;
  if (entity.value === "fees") {
    const labels = { unpaid: "未缴", partially_paid: "部分缴纳", paid: "已缴清", waived: "已免除", refunded: "已退费", voided: "已作废" };
    if (route.query.status_codes) query.status = String(route.query.status_codes).split(",").map(code => labels[code] || code);
    if (route.query.is_dashboard_scope === "true") dashboardFilters.value = { is_dashboard_scope: true };
  } else if (isFinanceDemoEntity(entity.value) && route.query.dashboard_metric_key) {
    dashboardFilters.value = {
      dashboard_metric_key: String(route.query.dashboard_metric_key),
      ...(route.query.dashboard_year ? { dashboard_year: Number(route.query.dashboard_year) } : {})
    };
  }
}

const tableFields = computed(
  () => schema.value?.fields.filter(f => !f.hideInTable) || []
);
const searchFields = computed(
  () => schema.value?.fields.filter(f => f.search && !(f.prop in (props.parentFilter || {}))) || []
);
const relatedActions = computed(() =>
  (relatedConfigurations[entity.value] || []).filter(item =>
    hasPerms(item.permission) && resolveEducationPage(item.entity, capabilities.value).can_list)
);
function openRelated(item: RelatedConfiguration, row: Record<string, any>) {
  if (!relatedActions.value.includes(item) || !row[item.rowField]) return;
  const label = row.academic_year_no || row.full_name || row.class_name ||
    row.teacher_name || displayValue("teacher_id", row.teacher_id);
  relatedSelection.value = { entity: item.entity, title: `${label || ""} · ${item.label}`,
    filter: { [item.parentField]: String(row[item.rowField]) } };
  relatedVisible.value = true;
}
async function refreshRelated() {
  if (relatedVisible.value) return;
  relatedSelection.value = undefined;
  await Promise.all([loadOptions(), onSearch()]);
}
/** 开关类筛选字段统一用布尔值，且初值必须是 `false`。
 *
 * 踩过的坑：`el-switch` 的 `active-value` / `inactive-value` prop 类型是
 * `[Boolean, String, Number]`，Vue 对含 `Boolean` 的 prop 有「布尔转换」规则——
 * 传空串 `''` 会被强制转成 `true`。于是 `active-value === inactive-value === true`，
 * `checked` 恒为 `true`，点一下 emit 回来的还是 `true`，开关**永远切不动**
 * （表现为学费单「只看欠费」卡在「是」，且每次查询都偷偷带上 `only_arrears=true`）。
 * 因此这里只用 `true` / `false`，绝不用空串当关闭值。 */
watch(
  () => [entity.value, searchFields.value],
  () => {
    searchFields.value.forEach(field => {
      if (field.type === "switch" && typeof query[field.prop] !== "boolean") {
        query[field.prop] = false;
      }
    });
  },
  { immediate: true, deep: false }
);
const childTables = computed(() => schema.value?.children || []);
const drawerSize = computed(() => {
  if (entity.value === "room") return "min(560px, 100vw)";
  if (childTables.value.length) return "720px";
  if (entity.value === "studentApplicant" && !form.id) return "640px";
  return "480px";
});

const pageTitle = computed(
  () =>
    (!props.entityKey && transformI18n(String(route.meta.title || ""))) ||
    (entity.value === "academicYear" ? "学年与学期" : schema.value?.title) ||
    "业务功能"
);
const pageReady = computed(() => pageState.value.can_list && !!schema.value);
const pagePreview = computed(
  () => pageState.value.is_preview && !!schema.value
);
const pageVisible = computed(() => pageReady.value || pagePreview.value);
const pageNotice = computed(() => {
  if (pageState.value.status_code === "ready")
    return pageState.value.can_list
      ? "该页面尚未完成界面配置，请联系管理员。"
      : "当前账号没有该页面的查询权限，请联系管理员授权。";
  return pageState.value.message;
});
const supportsImport = computed(
  () =>
    !["admissionsTeacher", "studentApplicant", "studentAdmission"].includes(
      entity.value
    ) && (isRealEducationEntity(entity.value) || entity.value === "feeStructure")
);
/** 与后端实体规格的 permission_prefix 一致。学生档案不走 education:*。 */
const ENTITY_PERMISSION_PREFIX: Record<string, string> = {
  student: "student",
  studentMajor: "student",
  guardian: "guardian",
  studentGuardian: "student_guardian",
  physicalExam: "student",
  studentInsurance: "student",
  studentCertificate: "student",
  studentHonor: "student",
  studentPost: "student",
  studentSkill: "student",
  studentEmployment: "student",
  studentEmploymentFollowup: "student",
  studentFollowup: "student",
  dutyRule: "education:duty",
  accessPoint: "education:duty"
};
const permissionPrefix = computed(
  () =>
    ENTITY_PERMISSION_PREFIX[entity.value] ||
    pageState.value?.permission_prefix || String(route.meta.permissionPrefix || "education")
);
/** 学费单/收款记录由 `/api/education/fee/*` 提供：写入走财务专用流程，不开放通用增删改 */
const feeBacked = computed(() => isFeeBackedEntity(entity.value));
/** 收费项目/收费标准这类 L2 主数据可在此页维护（权限键不同） */
const feeManagePermission = computed(() => {
  if (entity.value === "feeCategory") return "ar_fee_item:manage";
  if (entity.value === "feeStructure") return "ar_fee_standard:manage";
  return "";
});
const canRegisterPayment = computed(
  () => entity.value === "fees" && hasPerms("ar_payment:manage")
);
const canIssueTermBills = computed(
  () => entity.value === "feeSchedule" && hasPerms("education:fee:plan")
);
/** 需求 86：收款记录行上的「退费」入口（仅 `ar_refund:manage`，即财务） */
const canRefund = computed(
  () => entity.value === "paymentRecord" && hasPerms("ar_refund:manage")
);
/** 需求 87 收尾：登记时关掉自动核销的收款，靠这里补手工核销（仅 `ar_payment:manage`） */
const canAllocate = computed(
  () => entity.value === "paymentRecord" && hasPerms("ar_payment:manage")
);
/** 需求 86：退费记录行的「完成 / 作废」（仅 `ar_refund:manage`） */
const canManageRefund = computed(
  () => entity.value === "refundRecord" && hasPerms("ar_refund:manage")
);
/**
 * 需求 85 / 87 · 缺口 B-6：收费类页面的「导出 Excel」。
 *
 * 权限 = 列表读权限 `education:fee:view` + `ar_report:export`
 * （与后端 `fee_api.py::export_fee_list` 的双闸门一致）。
 * 实体 → 导出类型的映射必须与后端 `fee_export.EXPORT_TYPES` 对齐。
 */
const feeExportKind = computed<string>(() => {
  if (entity.value === "fees") return "bills";
  if (entity.value === "paymentRecord") return "payments";
  if (entity.value === "feeSchedule") return "term-plans";
  return "";
});
const baseExportEntities = new Set([
  ...financeDemoEntities,
  "academicYear",
  "term",
  "timeSlot",
  "major",
  "teacher",
  "course",
  "teacherCourse",
  "room",
  "class",
  "classMajor",
  "studentMajor",
  "student"
]);
const canExport = computed(
  () =>
    pageReady.value &&
    (baseExportEntities.has(entity.value)
      ? hasPerms(`${permissionPrefix.value}:list`) &&
        hasPerms(`${permissionPrefix.value}:export`)
      : !!feeExportKind.value &&
        hasPerms("education:fee:view") &&
        hasPerms("ar_report:export"))
);
const canManageOwnScheduling = computed(() =>
  ["teacherScheduleProfile", "teacherUnavailable"].includes(entity.value) &&
  hasPerms("education:teacher-scheduling:manage")
);
const canCreate = computed(() => {
  if (!pageReady.value || !pageState.value.actions.includes("create"))
    return false;
  if (feeManagePermission.value) return hasPerms(feeManagePermission.value);
  // 学费单/收款记录：新增入口是「学期出账」与「登记缴费」，不用通用表单
  if (feeBacked.value) return false;
  if (entity.value === "admissionsTeacher" && !hasPerms("admission_teacher:manage_accounts")) return false;
  return (
    (!isRealEducationEntity(entity.value) && entity.value !== "guardian") ||
    hasPerms(`${permissionPrefix.value}:create`) || canManageOwnScheduling.value
  );
});
const canUpdate = computed(() => {
  if (!pageReady.value || !pageState.value.actions.includes("update"))
    return false;
  if (feeManagePermission.value) return hasPerms(feeManagePermission.value);
  if (entity.value === "admissionsTeacher" && !hasPerms("admission_teacher:manage_accounts")) return false;
  if (entity.value === "studentMajor")
    return (
      hasPerms("education:student-major:update") || hasPerms("student:update")
    );
  return (
    !feeBacked.value &&
    ((!isRealEducationEntity(entity.value) && entity.value !== "guardian") ||
      hasPerms(`${permissionPrefix.value}:update`) || canManageOwnScheduling.value)
  );
});
const canDelete = computed(
  () => entity.value === "feeStructure" ? pageReady.value && hasPerms("ar_fee_standard:manage") :
    pageReady.value &&
    pageState.value.actions.includes("delete") &&
    !feeBacked.value &&
    (entity.value !== "admissionsTeacher" || hasPerms("admission_teacher:manage_accounts")) &&
    ((!isRealEducationEntity(entity.value) && entity.value !== "guardian") ||
      hasPerms(`${permissionPrefix.value}:delete`) ||
      (entity.value === "teacherUnavailable" && canManageOwnScheduling.value))
);
const canImport = computed(() => {
  if (props.entityKey) return false;
  if (!pageReady.value || !pageState.value.can_import) return false;
  if (!supportsImport.value) return false;
  if (entity.value === "feeStructure") return hasPerms("ar_fee_standard:manage");
  if (entity.value === "studentMajor")
    return (
      hasPerms("education:student-major:import") || hasPerms("student:import")
    );
  if (entity.value === "guardian")
    return hasPerms("guardian:import") || hasPerms("guardian:create");
  return hasPerms(`${permissionPrefix.value}:import`);
});
const canImportArchive = computed(
  () =>
    pageReady.value &&
    pageState.value.can_import &&
    entity.value === "student" &&
    (hasPerms("student:import") || hasPerms("student:create"))
);
const archiveImportMeta = computed(
  () =>
    archiveKinds.find(item => item.entity === archiveImportEntity.value) ||
    archiveKinds[0]
);
const canViewTeacherPortrait = computed(() => hasPerms("education:detail"));

const tagType = (value: string | number) => {
  const v = String(value ?? "");
  if (
    [
      "出勤",
      "已缴清",
      "已入学",
      "已批准",
      "全职",
      "在职",
      "是",
      "已付款",
      "已提交",
      "已完成",
      "启用",
      "在籍",
      "在用",
      "已订购",
      "已付清",
      "已计提",
      // ERPNext
      "Submitted",
      "Completed",
      "Paid",
      "Ordered",
      "Received",
      "Issued",
      "Partially Depreciated",
      "Fully Depreciated",
      "Capitalized",
      "Active",
      "Completed"
    ].includes(v)
  )
    return "success";
  if (
    [
      "请假",
      "部分缴纳",
      "休学",
      "已申请",
      "兼职",
      "待审批",
      "部分付款",
      "草稿",
      "待收货",
      "部分收货",
      "待开票",
      "待采购",
      "部分订购",
      "未付",
      "部分付清",
      "计划中",
      "已调拨",
      // ERPNext
      "Draft",
      "Pending",
      "Partially Ordered",
      "Partially Received",
      "To Receive and Bill",
      "To Bill",
      "To Receive",
      "Partly Billed",
      "Partly Paid",
      "Unpaid",
      "Overdue",
      "On Hold",
      "Stopped",
      "In Maintenance",
      "Out of Order",
      "Work In Progress",
      "Issue",
      "Receipt"
    ].includes(v)
  )
    return "warning";
  if (
    [
      "缺勤",
      "未缴纳",
      "已拒绝",
      "退学",
      "转学",
      "离职",
      "未付款",
      "已取消",
      "已报废",
      "Cancelled",
      "Closed",
      "Return",
      "Return Issued",
      "Scrapped",
      "Sold"
    ].includes(v)
  )
    return "danger";
  return "info";
};

const isFeeRecord = computed(() => ["paymentRecord", "refundRecord"].includes(entity.value));
const columns = computed<TableColumnList>(() => [
  { type: "index", label: "序号", width: 70 },
  ...tableFields.value.map(field => ({
    label: field.label,
    prop: field.prop,
    minWidth: field.minWidth || 120,
    showOverflowTooltip: isFeeRecord.value && field.prop === "reason",
    align: isFeeRecord.value && ["amount", "unallocated_amount"].includes(field.prop) ? "right" as const : undefined,
    formatter: (row: Record<string, any>) =>
      displayValue(field.prop, row[field.prop]),
    slot: isFeeRecord.value && ["name", "amount", "unallocated_amount", "is_receivable_reduced"].includes(field.prop) ? `finance_${field.prop}` : [
      "status",
      "repair_status",
      "application_status",
      "enabled",
      "paid",
      "student_name",
      "enrollment_status",
      "insurance_student",
      "insurance_family",
      "insurance_campus",
      "fee_status",
      "employment_type"
    ].includes(field.prop)
      ? field.prop
      : undefined
  })),
  {
    label: "操作",
    fixed: "right",
    width: (
      entity.value === "course"
        ? 280
        : entity.value === "admissionsTeacher"
          ? 340
          : entity.value === "student"
            ? 240
            : entity.value === "guardian"
              ? 300
              : entity.value === "teacher" && canViewTeacherPortrait.value
                ? 260
                : 210) + (masterDataEntities.has(entity.value) ? 90 : 0) + relatedActions.value.length * 112,
    slot: "operation"
  }
]);
const visibleColumns = computed(() =>
  pagePreview.value
    ? columns.value.filter(column => column.slot !== "operation")
    : columns.value
);

function fieldOptions(field: EduField) {
  if (entity.value === "studentMajor" && field.prop === "major_id") {
    const links = optionsMap.value.classMajor || [];
    return [
      ...new Map(
        links.map((link: any) => [
          link.major_id,
          { value: link.major_id, label: link.major_label }
        ])
      ).values()
    ];
  }
  if (field.options) return field.options;
  if (field.optionsKey) return optionsMap.value[field.optionsKey] || [];
  return [];
}

function studentClassMajors(classId: unknown) {
  const id = classId == null ? "" : String(classId);
  if (!id) return [] as { label: string; value: string }[];
  const options = optionsMap.value.studentGroup || optionsMap.value.class || [];
  const found = options.find(item => String(item.value) === id);
  const majors = (found as { majors?: { label: string; value: string }[] })
    ?.majors;
  return Array.isArray(majors) ? majors : [];
}

function applyStudentMajor(classId: unknown) {
  if (!classId) {
    form.major_id = null;
    return;
  }
  const majors = studentClassMajors(classId);
  if (majors.length === 1) {
    form.major_id = majors[0].value;
    return;
  }
  if (
    majors.length > 1 &&
    !majors.some(item => String(item.value) === String(form.major_id ?? ""))
  )
    form.major_id = null;
}

const showAllHeadTeachers = ref(false);
function isHeadTeacherField(field: EduField) {
  return (entity.value === "class" && field.prop === "head_teacher_id") ||
    (entity.value === "classHeadTeacher" && field.prop === "teacher_id");
}

function formFieldOptions(field: EduField) {
  if (entity.value === "studentApplicant" && field.prop === "enrollment_progress_code") {
    return fieldOptions(field).filter(option => {
      if (form.can_edit_progress === false) return option.value === form.enrollment_progress_code;
      const allowed = form.fee_registered ? ["awaiting_payment"] : ["interested", "awaiting_payment"];
      return allowed.includes(String(option.value));
    });
  }
  if (isHeadTeacherField(field)) {
    const orgId = entity.value === "class" ? form.org_id :
      (optionsMap.value.class || []).find(item => String(item.value) === String(form.class_id))?.org_id;
    return (optionsMap.value.teacher || []).filter(item => Boolean(orgId) &&
      (item.school_org_ids || [item.org_id]).includes(String(orgId)) &&
      (showAllHeadTeachers.value || item.is_head_teacher || String(item.value) === String(form[field.prop] ?? "")));
  }
  if (isFinanceDemoEntity(entity.value)) return fieldOptions(field).filter((o: any) => !o.org_id || (form.org_id && o.org_id === form.org_id));
  if (entity.value === "studentMajor" && field.prop === "major_id") {
    return (optionsMap.value.classMajor || [])
      .filter((link: any) => link.class_id === form.class_id)
      .map((link: any) => ({ value: link.major_id, label: link.major_label }));
  }
  if (entity.value === "student" && field.prop === "enrollment_status")
    return editableEnrollmentStatusOptions(form.enrollment_status);
  if (entity.value === "student" && field.prop === "major_id") {
    if (!form.student_group) return [];
    const majors = studentClassMajors(form.student_group);
    if (majors.length) return majors;
    return optionsMap.value.major || [];
  }

  // ── 开课计划：级联候选（让表单自己做减法，而不是让用户在全量里挑）──
  // ① 课程：按已选班级的专业收窄；② 主讲/协助：取带「已排 N 节」的教师，且互斥。
  if (entity.value === "courseOffering") {
    if (["term_id", "class_id", "fixed_room_id"].includes(field.prop))
      return fieldOptions(field).filter((row: any) => Boolean(form.org_id) && row.org_id === form.org_id);
    if (field.prop === "class_major_id")
      return fieldOptions(field).filter((row: any) => Boolean(form.class_id) && row.class_id === form.class_id);
    if (field.prop === "course_id") return offeringCandidates.value.courses;
    if (field.prop === "lead_teacher_id")
      return offeringCandidates.value.teachers;
    if (field.prop === "assistant_teacher_id")
      return offeringCandidates.value.teachers.filter(
        t => t.value !== form.lead_teacher_id
      );
  }

  const all = fieldOptions(field);
  if (!["studentApplicant", "studentAdmission"].includes(entity.value))
    return all;
  let available = all.filter(
    (o: any) => !o.org_id || !form.org_id || o.org_id === form.org_id
  );
  if (
    entity.value === "studentApplicant" &&
    field.prop === "major_id" &&
    form.campaign_id
  ) {
    const plan = (optionsMap.value.campaign || []).find(
      (o: any) => o.value === form.campaign_id
    );
    const quotas = plan?.quotas || [];
    available = available.filter((o: any) =>
      quotas.some(q => q.major_id === o.value)
    );
    return available.map((o: any) => {
      const q = quotas.find(q => q.major_id === o.value)!;
      return {
        ...o,
        label: `${o.label}（剩余 ${q.remaining_count} / ${q.quota}）`
      };
    });
  }
  return available;
}

function fieldLocked(field: EduField) {
  if (entity.value === "studentApplicant" && field.prop === "enrollment_progress_code") return form.can_edit_progress === false;
  if (entity.value === "room" && field.prop === "room_no" && form.id) return true;
  if (entity.value === "room" && field.prop === "org_id" && form.id && !hasPerms("education:room:transfer")) return true;
  return (isFinanceDemoEntity(entity.value) && field.prop === "org_id" && Boolean(form.id)) || viewOnly.value || Boolean(field.readonly) || field.prop in (props.parentFilter || {});
}

function selectPlaceholder(field: EduField) {
  if (entity.value === "studentApplicant" && field.prop === "recruitment_source") return "自由填写，如毕业学校、老生推荐、到校咨询";
  if (entity.value === "courseOffering" && field.prop === "fixed_room_id" && !form.org_id)
    return "请先选择归属机构";
  if (entity.value === "room" && field.prop === "room_no")
    return "留空自动生成，如 CD0001";
  if (entity.value === "student" && field.readonly) {
    if (field.prop === "residence_type") return "由入住记录汇总";
    if (field.prop === "fee_status") return "未登记";
    if (field.prop === "latest_exam_date") return "暂无体检";
  }
  if (entity.value === "student" && field.prop === "major_id") {
    if (!form.student_group) return "请先选择班级";
    const majors = studentClassMajors(form.student_group);
    if (majors.length > 1) return "该班有多个专业，请选择学生本人的专业";
    if (!majors.length) return "该班未关联专业，可从全部专业中选择";
  }
  if (
    entity.value === "courseOffering" &&
    field.prop === "course_id" &&
    !form.class_id
  )
    return "请先选择班级（课程按该班专业收窄）";
  if (
    entity.value === "courseOffering" &&
    ["lead_teacher_id", "assistant_teacher_id"].includes(field.prop) &&
    !form.course_id
  )
    return "请先选择课程";
  return undefined;
}

/** ISO 8601 日期时间判定（`2026-10-13T09:12:33+08:00` / `2026-10-13 09:12:33`）。 */
const ISO_DATETIME_RE = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/;

function findOption(options: any[], value: unknown): any | undefined {
  for (const option of options || []) {
    if (String(option.value) === String(value)) return option;
    const nested = option.children?.length
      ? findOption(option.children, value)
      : undefined;
    if (nested) return nested;
  }
  return undefined;
}

function displayValue(fieldProp: string, value: unknown) {
  if (fieldProp === "applied_at" && value)
    return dayjs(String(value)).format("YYYY-MM-DD");
  if (fieldProp === "associated_student_names")
    return Array.isArray(value) && value.length
      ? value.join("、")
      : "未关联学生";
  if (value === undefined || value === null || value === "") return "-";
  // ISO 日期时间（如收款记录的到账时间 payment_date）统一格式化，避免直接展示
  // `2026-10-13T09:12:33+08:00` 这类原始时间戳。
  if (typeof value === "string" && ISO_DATETIME_RE.test(value))
    return dayjs(value).format("YYYY-MM-DD HH:mm");
  const field = schema.value?.fields.find(f => f.prop === fieldProp);
  if (field) {
    const opt = findOption(fieldOptions(field), value);
    if (opt) return opt.label;
  }
  return String(value);
}

function openTeacherPortrait(row: Record<string, any>) {
  if (!canViewTeacherPortrait.value) return;
  void router.push(`/education/teacher-portrait/${row.id ?? row.name}`);
}

function openWorkLogs(row: Record<string, any>) {
  void teacherActivities.value?.openWorkLogs(row);
}


async function loadOptions() {
  if (!pageReady.value) return;
  const version = initializationVersion;
  try {
    const { data } = await getEduOptions(entity.value);
    if (version !== initializationVersion) return;
    if (["room", "course"].includes(entity.value)) {
      const types = await getDictionaryOptions(["edu_room_type"], true);
      if (version !== initializationVersion) return;
      data.roomType = (types.data.edu_room_type || []).map(r => ({value: r.item_code, label: r.item_name, disabled: !r.is_active}));
    }
    optionsMap.value = data;
    if (entity.value === "feeStructure" && hasPerms("ar_fee_standard:manage")) await loadFeeStandardOptions();
  } catch (error) {
    if (version !== initializationVersion) return;
    optionsMap.value = {};
    message(getHttpErrorMessage(error, "筛选选项加载失败"), { type: "error" });
  }
}

let feeOptionVersion = 0;
async function loadFeeStandardOptions(keyword = "") {
  const version = ++feeOptionVersion;
  try {
    const { data } = await getFeeManagementOptions({ purpose: "standard", org_id: form.org_id || undefined, keyword });
    if (version !== feeOptionVersion) return;
    optionsMap.value = { ...optionsMap.value, org: data.orgs, class: data.classes, major: data.majors,
      student: [...new Map([...(data.students || []), ...(form.student_options || []), ...(optionsMap.value.student || []).filter(o => String(o.value) === String(form.student_id))].map(o => [o.value, o])).values()], treatmentGroup: data.treatment_groups || [], feeItem: data.fee_items || [] };
  } catch (error) { message(getHttpErrorMessage(error, "收费适用对象加载失败"), { type: "error" }); }
}
watch(() => form.org_id, () => { if (entity.value === "feeStructure" && hasPerms("ar_fee_standard:manage")) void loadFeeStandardOptions(); });

function feeScopeFieldVisible(field: EduField) {
  return entity.value !== "feeStructure" || !field.scopeTypes || field.scopeTypes.includes(form.scope_type_key);
}
function changeFeeScope(next: string) {
  for (const field of schema.value.fields) {
    if (field.scopeTypes && !field.scopeTypes.includes(next)) form[field.prop] = field.multiple ? [] : null;
  }
  if (!["grade", "major", "grade_major"].includes(next)) form.cohort = null;
  form.student_ids = [];
}

function activeSearchFilters() {
  return { ...Object.fromEntries(
    searchFields.value
      .filter(
        field =>
          query[field.prop] !== "" &&
          query[field.prop] !== undefined &&
          query[field.prop] !== null &&
          !(Array.isArray(query[field.prop]) && !query[field.prop].length) &&
          !(field.type === "switch" && !query[field.prop])
      )
      .map(field => [field.prop, query[field.prop]])
  ), ...props.parentFilter, ...dashboardFilters.value };
}

const enrollmentFilters = ref<Record<string, unknown>>();
function openBatchEnrollment() {
  enrollmentFilters.value = { keyword: query.keyword, ...activeSearchFilters() };
}

async function onSearch() {
  if (!pageReady.value) return;
  const version = initializationVersion;
  loading.value = true;
  loadError.value = "";
  try {
    const filters = activeSearchFilters();
    const { data } = await getEduList({
      entity: entity.value,
      page: pagination.currentPage,
      pageSize: pagination.pageSize,
      keyword: query.keyword,
      ...filters,
      ...props.parentFilter
    });
    if (version !== initializationVersion) return;
    dataList.value = data.list;
    pagination.total = data.total;
  } catch (error) {
    if (version !== initializationVersion) return;
    dataList.value = [];
    pagination.total = 0;
    loadError.value = getHttpErrorMessage(error, "列表加载失败，请重试");
  } finally {
    if (version === initializationVersion) loading.value = false;
  }
}

/** 清空筛选条件；开关类字段回到 `false`（见上方开关初值说明）。 */
function resetQueryValues() {
  const switchProps = new Set(
    searchFields.value.filter(f => f.type === "switch").map(f => f.prop)
  );
  Object.keys(query).forEach(key => {
    query[key] = switchProps.has(key) ? false : searchFields.value.some(f => f.prop === key && f.multiple) ? [] : "";
  });
}

function resetQuery() {
  dashboardFilters.value = {};
  resetQueryValues();
  query.keyword = "";
  pagination.currentPage = 1;
  onSearch();
}

const knowledgeBases = ref<{ id: string; name: string; is_review_exempt: boolean }[]>([]);
const selectedKnowledgeBase = computed(() => knowledgeBases.value.find(base => base.id === form.knowledge_base_id));
const knowledgeBindingEnabled = ref(false);
const knowledgeLinked = ref(false);
const knowledgeReviewOverride = ref<boolean>();
const initialKnowledgeBaseId = ref<string | null>(null);
const syncCourseware = ref(false);
const supportsKnowledgeLink = computed(() => entity.value === "class" || entity.value === "course");

async function openForm(row?: Record<string, any>, readonly = false) {
  if (
    !pageReady.value ||
    (!readonly && !(row ? canUpdate.value : canCreate.value))
  )
    return;
  if (!readonly && ["class", "classHeadTeacher", "courseOffering", "room"].includes(entity.value))
    await loadOptions();
  if (entity.value === "room" && row?.id) {
    try {
      row = (await getEducationRoomDetail(String(row.id))).data;
    } catch (error) {
      message(getHttpErrorMessage(error, "场地信息加载失败"), { type: "error" });
      return;
    }
  }
  roomLabNumberLocked.value = Boolean(entity.value === "room" && row?.id && row.lab_details);
  viewOnly.value = readonly;
  showAllHeadTeachers.value = false;
  Object.keys(form).forEach(k => delete form[k]);
  if (row) {
    Object.assign(form, JSON.parse(JSON.stringify(row)));
    if (entity.value === "studentApplicant")
      form.applied_at = dayjs(row.applied_at).format("YYYY-MM-DD");
  } else {
    if (supportsKnowledgeLink.value && hasPerms("knowledge:authorization:manage")) {
      form.is_knowledge_review_exempt = true;
    }
    if (entity.value === "room") Object.assign(form, {
      room_no: "", room_name: "", room_type_code: "classroom", capacity: 50, is_active: true
    });
    if (canManageOwnScheduling.value && !hasPerms("education:create") && optionsMap.value.teacher?.length === 1)
      form.teacher_id = optionsMap.value.teacher[0].value;
    if ((ownershipEntities.has(entity.value) || ["class", "room"].includes(entity.value)) && optionsMap.value.ownershipOrganization?.length === 1)
      form.org_id = optionsMap.value.ownershipOrganization[0].value;
    if (isFinanceDemoEntity(entity.value)) {
      Object.assign(form, financeDemoDefaults[entity.value]);
      if (optionsMap.value.org?.length === 1) form.org_id = optionsMap.value.org[0].value;
    }
    if (entity.value === "studentAdmission") form.status_code = "draft";
    if (entity.value === "feeStructure") Object.assign(form, {
      major_ids: [], class_ids: [], scope_type_key: "grade", price_model_code: "flat",
      org_id: optionsMap.value.org?.length === 1 ? optionsMap.value.org[0].value : undefined
    });
    if (entity.value === "studentApplicant") {
      form.applied_at = dayjs().format("YYYY-MM-DD");
      form.cohort = dayjs().year();
      form.requested_tuition_reduction = 0;
    }
    if (entity.value === "admissionsTeacher") form.is_active = true;
    childTables.value.forEach(child => {
      form[child.prop] = [];
    });
    if (entity.value === "student") {
      form.enrollment_status = ENROLLED_STATUS;
      form.enabled = "是";
      form.insurance_student = "否";
      form.insurance_family = "否";
      form.insurance_campus = "否";
      form.insurance_remark = "";
    }
  }
  if (portraitSourceEntity.value) form.can_use_in_portrait = row?.can_use_in_portrait ?? true;
  if (entity.value === "studentApplicant" && !row) form.enrollment_progress_code = "interested";
  if (isFinanceDemoEntity(entity.value)) {
    if (!row && schema.value.fields.some(f => f.prop === "fiscal_year")) form.fiscal_year = dayjs().year();
    for (const field of schema.value.fields) {
      if (field.type === "number" && form[field.prop] != null) form[field.prop] = Number(form[field.prop]);
    }
    for (const child of childTables.value) {
      for (const line of form[child.prop] || []) {
        for (const field of child.fields) {
          if (field.type === "number" && line[field.prop] != null) line[field.prop] = Number(line[field.prop]);
        }
      }
    }
  }
  if (entity.value === "teacher") {
    form.account_link_mode = "auto";
    form.login_mobile = "";
    if (!row) {
      form.is_head_teacher = false;
      form.is_labor_dispatch = false;
      form.email = "";
    }
  }
  if (entity.value === "feeStructure") {
    form.student_id = form.student_ids?.[0] || null;
    void loadFeeStandardOptions();
  }
  Object.assign(form, props.parentFilter);
  if (
    entity.value === "student" &&
    form.student_group &&
    !form.major_id &&
    studentClassMajors(form.student_group).length === 1
  )
    form.major_id = studentClassMajors(form.student_group)[0].value;
  childTables.value.forEach(child => {
    if (!Array.isArray(form[child.prop])) form[child.prop] = [];
  });
  knowledgeBindingEnabled.value = false;
  knowledgeReviewOverride.value = undefined;
  knowledgeBases.value = [];
  knowledgeLinked.value = supportsKnowledgeLink.value && !row && hasPerms("knowledge:authorization:manage");
  initialKnowledgeBaseId.value = null;
  syncCourseware.value = false;
  if ((entity.value === "class" || entity.value === "course") && row?.id && !readonly && hasPerms("knowledge:authorization:manage")) {
    try {
      const { data } = await getEducationKnowledgeConfiguration(entity.value, String(row.id));
      knowledgeBindingEnabled.value = data.enabled;
      knowledgeBases.value = data.bases;
      if (data.enabled) {
        form.knowledge_base_id = data.knowledge_base_id;
        initialKnowledgeBaseId.value = data.knowledge_base_id;
        knowledgeLinked.value = Boolean(data.knowledge_base_id);
        if (!data.knowledge_base_id) form.is_knowledge_review_exempt = true;
      }
    } catch (error) {
      message(getHttpErrorMessage(error, "知识库绑定加载失败"), { type: "warning" });
    }
  }
  drawerVisible.value = true;
  initializeRoomDetails();
  // 开课计划：进表单就要有候选，否则课程/教师下拉是空的
  if (entity.value === "courseOffering") loadOfferingCandidates();
}

function addChildRow(prop: string) {
  if (!Array.isArray(form[prop])) form[prop] = [];
  form[prop].push({});
}

function removeChildRow(prop: string, index: number) {
  form[prop].splice(index, 1);
}

function onLinkChange(field: EduField, value: string | number | boolean) {
  if (entity.value === "class" && field.prop === "head_teacher_id") form.head_teacher_category_code = "unassigned";
  if ((entity.value === "class" && field.prop === "org_id") ||
      (entity.value === "classHeadTeacher" && field.prop === "class_id")) {
    showAllHeadTeachers.value = false;
    form[entity.value === "class" ? "head_teacher_id" : "teacher_id"] = null;
    if (entity.value === "class") form.head_teacher_category_code = "unassigned";
  }
  if (entity.value === "feeStructure" && field.prop === "scope_type_key") changeFeeScope(String(value));
  if (entity.value === "feeStructure" && field.prop === "org_id") {
    form.major_ids = []; form.class_ids = []; form.student_ids = []; form.student_id = null; form.student_options = []; form.treatment_group_id = null; form.fee_item_id = null;
    void loadFeeStandardOptions();
  }
  if (isFinanceDemoEntity(entity.value) && field.prop === "org_id") {
    schema.value.fields.filter(f => f.optionsKey && f.optionsKey !== "org").forEach(f => form[f.prop] = null);
    childTables.value.forEach(child => form[child.prop] = []);
  }
  if (entity.value === "student" && field.prop === "student_group")
    applyStudentMajor(value);
  // ── 开课计划的级联：改学期/班级/课程 ⇒ 重新收窄候选并清理失效选择 ──
  if (entity.value === "courseOffering") {
    if (field.prop === "org_id") {
      for (const key of ["term_id", "class_id", "class_major_id", "course_id", "lead_teacher_id", "assistant_teacher_id", "fixed_room_id"])
        form[key] = null;
      loadOfferingCandidates();
    } else if (field.prop === "class_id" || field.prop === "term_id") {
      // 班级变了，原先选的课程可能已不属于该班专业 ⇒ 清掉重选
      form.course_id = null;
      form.class_major_id = null;
      loadOfferingCandidates();
    } else if (field.prop === "course_id") {
      applyCourseDefaults(value as string);
      loadOfferingCandidates();
    } else if (field.prop === "target_scope_code") {
      // 选「整班」时专业方向组不适用，避免提交一组矛盾数据
      if (value === "whole_class") form.class_major_id = null;
    }
    return;
  }
  if (["studentApplicant", "studentAdmission"].includes(entity.value)) {
    if (field.prop === "org_id") {
      for (const key of [
        "campaign_id",
        "academic_year_id",
        "major_id",
        "teacher_id",
        "term_id"
      ])
        form[key] = null;
      if (entity.value === "studentAdmission") form.quotas = [];
    }
    if (field.prop === "campaign_id") {
      form.major_id = null;
      form.term_id = null;
    }
  }
  if (field.prop === "supplier") {
    const opt = fieldOptions(field).find(o => o.value === value);
    form.supplier_name = opt?.label || "";
  }
  if (field.prop === "asset") {
    const opt = fieldOptions(field).find(o => o.value === value);
    form.asset_name = opt?.label || "";
  }
}

async function downloadImportTemplate() {
  await downloadNamedTemplate(entity.value, pageTitle.value);
}

async function downloadNamedTemplate(target: string, title: string) {
  try {
    const blob = await downloadEducationImportTemplate(target);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `${title}-导入模板.xlsx`;
    link.click();
    URL.revokeObjectURL(link.href);
  } catch (error) {
    message(getHttpErrorMessage(error, "模板下载失败"), { type: "error" });
  }
}

function chooseImportFile(target?: string | Event) {
  const targetEntity = typeof target === "string" ? target : entity.value;
  if (targetEntity !== entity.value && !(targetEntity === "teacherCourse" && entity.value === "teacher" && canImport.value)) return;
  importTarget.value = targetEntity === entity.value ? "" : targetEntity;
  if (ownershipEntities.has(targetEntity)) {
    const organizations = optionsMap.value.ownershipOrganization || [];
    importOrganization.value = organizations.length === 1 ? String(organizations[0].value) : "";
    importOrganizationVisible.value = true;
    return;
  }
  importInput.value?.click();
}
function chooseOrganizationImportFile() {
  if (!importOrganization.value) return;
  importOrganizationVisible.value = false;
  importInput.value?.click();
}

function openArchiveImport(command: string | number) {
  archiveImportEntity.value = String(command);
  archiveAllowUpdate.value = command === "studentInsurance";
  archiveInsuranceTypes.value = [];
  archiveImportVisible.value = true;
}

function downloadArchiveTemplate() {
  downloadNamedTemplate(
    archiveImportEntity.value,
    archiveImportMeta.value.title
  );
}

function chooseArchiveFile() {
  importTarget.value = archiveImportEntity.value;
  importInput.value?.click();
}

function onInsuranceFile(upload: UploadFile) {
  insuranceUpload.value?.clearFiles();
  if (upload.raw) void submitImportFile(upload.raw, "studentInsurance", archiveAllowUpdate.value);
}

function onInsuranceFileExceed() {
  message("一次只能导入一个 Excel 文件", { type: "warning" });
}

/**
 * 导出当前筛选的全部授权记录；基础资料复用可见字段生成表头，收费沿用专用导出。
 */
async function onExport() {
  if (!canExport.value) {
    message(
      baseExportEntities.has(entity.value)
        ? "导出需要当前页面的查询与导出权限"
        : "导出收费报表需要「查看学费单与欠费」与「导出应收统计报表」两项权限",
      {
        type: "warning"
      }
    );
    return;
  }
  const version = initializationVersion;
  exporting.value = true;
  try {
    if (baseExportEntities.has(entity.value)) {
      const { data } = await exportEducationBaseData({
        entity: entity.value,
        keyword: query.keyword,
        ...activeSearchFilters()
      });
      const XLSX = await import("xlsx");
      if (version !== initializationVersion) return;
      let sheet;
      if (entity.value === "student" && data.format === "student_archive") {
        const headers = (data.headers as string[]) || [
          "序号",
          "姓名",
          "性别",
          "身份证件号",
          "身份2",
          "专业",
          "班级",
          "是否跑通",
          "在校状态",
          "备注"
        ];
        sheet = XLSX.utils.aoa_to_sheet([
          headers,
          ...data.list.map(row => headers.map(header => row[header] ?? ""))
        ]);
      } else {
        const fields = tableFields.value;
        const rows = data.list.map((row, index) => [
          index + 1,
          ...fields.map(field => displayValue(field.prop, row[field.prop]))
        ]);
        sheet = XLSX.utils.aoa_to_sheet([
          ["序号", ...fields.map(field => field.label)],
          ...rows
        ]);
      }
      const workbook = XLSX.utils.book_new();
      XLSX.utils.book_append_sheet(
        workbook,
        sheet,
        entity.value === "student" ? "学生档案" : "基础资料"
      );
      XLSX.writeFile(
        workbook,
        `${pageTitle.value}-${dayjs().format("YYYY-MM-DD")}.xlsx`
      );
      message(`已导出 ${data.total} 条记录`, { type: "success" });
      return;
    }
    // 只传当前搜索表单里已填的条件；后端按类型忽略不适用的参数。
    const params = Object.fromEntries(
      Object.entries(query).filter(
        ([, value]) => value !== "" && value !== null && value !== undefined
      )
    );
    Object.assign(params, dashboardFilters.value);
    if (entity.value === "fees") {
      const codes = { 未缴: "unpaid", 部分缴纳: "partially_paid", 已缴清: "paid", 已免除: "waived", 已退费: "refunded", 已作废: "voided" };
      const statuses = Array.isArray(query.status) ? query.status : query.status ? [query.status] : [];
      delete params.status;
      if (statuses.length) params.status_codes = statuses.map(value => codes[value] || value).join(",");
    }
    const result = await downloadFeeExport(
      feeExportKind.value as FeeExportKind,
      params
    );
    message(
      result.truncated
        ? `共 ${result.total} 行，已导出前 ${result.rows} 行（超过单次上限）`
        : `已导出 ${result.rows} 行`,
      { type: result.truncated ? "warning" : "success" }
    );
  } catch (error) {
    message(getHttpErrorMessage(error, "导出失败"), { type: "error" });
  } finally {
    exporting.value = false;
  }
}

function onImportFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  const target = importTarget.value || entity.value;
  const presetUpdate = importTarget.value && target !== "teacherCourse" ? archiveAllowUpdate.value : null;
  importTarget.value = "";
  input.value = "";
  if (file) void submitImportFile(file, target, presetUpdate);
}

async function submitImportFile(file: File, target: string, presetUpdate: boolean | null) {
  const archiveAllowed =
    target === "student" ? canImport.value : canImportArchive.value;
  if (importing.value || !(presetUpdate === null ? canImport.value : archiveAllowed)) return;
  if (ownershipEntities.has(target) && !importOrganization.value) {
    message("请先选择本次导入的归属机构", { type: "warning" });
    return;
  }
  const maxMb = target === "studentInsurance" ? maxInsuranceImportMb : 5;
  if (
    !file.name.toLowerCase().endsWith(".xlsx") ||
    file.size > maxMb * 1024 * 1024
  ) {
    message(`请选择不超过 ${maxMb} MB 的 .xlsx 文件`, { type: "warning" });
    return;
  }

  let allowUpdateExisting = presetUpdate === true;
  if (presetUpdate === null) {
    try {
      await ElMessageBox.confirm(
        target === "teacherCourse"
          ? "按归属机构、教师工号和课程编号匹配授课能力。仅新增保留已有关系；允许更新时修改课程能力和首选教师设置。"
          : entity.value === "student"
          ? "按当前学校/校区的学号匹配已有学生。允许更新时，选填单元格留空会保留旧值，清空资料请在页面编辑。"
          : entity.value === "guardian"
            ? "每行绑定一名已有学生。有手机号时按手机号匹配监护人，否则按姓名匹配。仅新增不覆盖已有关联；允许更新时按学号更新关系，选填留空保留旧值。同一监护人绑定多名学生请分行填写。"
            : entity.value === "feeStructure"
              ? "按当前机构的标准名称匹配。允许更新将替换该标准的金额、类型、有效期和适用专业；同名标准不唯一时需先在页面修正。"
              : "检测到已有同编码数据时，是否用 Excel 内容更新？",
        "选择导入模式",
        {
          confirmButtonText: "允许更新",
          cancelButtonText: "仅新增",
          distinguishCancelAndClose: true,
          type: "warning"
        }
      );
      allowUpdateExisting = true;
    } catch (action) {
      if (action === "close") return;
    }
  }

  const resultTitle =
    target === "teacherCourse" ? "教师授课能力" : target === entity.value ? pageTitle.value : archiveImportMeta.value.title;
  importing.value = true;
  try {
    const { data } = await importEducationData(
      target,
      file,
      allowUpdateExisting,
      ownershipEntities.has(target) ? importOrganization.value : undefined,
      target === "studentInsurance" ? archiveInsuranceTypes.value : undefined
    );
    if (target === "teacher" && data.account_results?.some(item => item.initial_password)) {
      rememberTeacherCredentials(data.account_results);
      await ElMessageBox.confirm(`本次新建 ${data.accounts_created || 0} 个账号，关联 ${data.accounts_linked || 0} 个已有账号，保留 ${data.accounts_existing || 0} 个原账号，跳过 ${data.skipped || 0} 行。请下载新账号信息后交付本人；离开页面后将清除本次初始密码。`, "教师账号处理结果", { confirmButtonText: "下载新账号信息", cancelButtonText: "稍后下载" })
        .then(downloadTeacherCredentials).catch(() => undefined);
    }
    if (data.created || data.updated) await onSearch();
    if (data.failed) {
      const allErrors = data.errors
        .map(item => `第 ${item.row} 行：${item.message}`)
        .join("\n");
      const detail = data.errors
        .slice(0, 10)
        .map(item => `第 ${item.row} 行：${item.message}`)
        .join("\n");
      const summary = `新增 ${data.created} 条，更新 ${data.updated} 条，跳过 ${data.skipped || 0} 行，失败 ${data.failed} 行。`;
      await ElMessageBox.alert(
        `${summary}\n${detail || "导入校验未通过"}${data.errors.length > 10 ? "\n更多错误请下载完整明细。" : ""}`,
        "导入结果",
        {
          type: data.created || data.updated ? "warning" : "error",
          confirmButtonText: "下载错误明细",
          showCancelButton: true,
          cancelButtonText: "关闭"
        }
      )
        .then(() => {
          const url = URL.createObjectURL(
            new Blob(["\uFEFF", summary, "\n", allErrors], {
              type: "text/plain;charset=utf-8"
            })
          );
          const link = document.createElement("a");
          link.href = url;
          link.download = `${resultTitle}-导入错误明细.txt`;
          link.click();
          URL.revokeObjectURL(url);
        })
        .catch(() => undefined);
    } else {
      archiveImportVisible.value = false;
      const skipped = target === "teacher" || target === "studentInsurance" ? `，跳过 ${data.skipped || 0} 行` : "";
      message(`导入完成：新增 ${data.created} 条，更新 ${data.updated} 条${skipped}${target === "teacher" ? `；账号新建 ${data.accounts_created || 0} 个、关联 ${data.accounts_linked || 0} 个、保留 ${data.accounts_existing || 0} 个` : ""}`, {
        type: "success"
      });
    }
    if (data.created || data.updated) {
      await loadOptions();
      await onSearch();
    }
  } catch (error) {
    message(getHttpErrorMessage(error, "导入失败"), { type: "error" });
  } finally {
    importing.value = false;
  }
}

function onChildItemChange(row: Record<string, any>, value: string) {
  const itemOpt = (optionsMap.value.item || []).find(o => o.value === value);
  if (itemOpt) {
    row.item_code = value;
    row.item_name = itemOpt.label;
  }
  const assetOpt = (optionsMap.value.asset || []).find(o => o.value === value);
  if (assetOpt) {
    row.asset = value;
    row.asset_name = assetOpt.label;
  }
}

/**
 * 基础数据（学年/学期/课程/班级）的前端预校验。
 *
 * 与后端 `base_data_validation.py` 同口径 —— 后端是最终裁判，
 * 这里只为先拦一道，给出即时中文提示。
 */
function validateBaseEntityForm(): string | null {
  const e = entity.value;
  const get = (key: string) => (form as any)[key];

  if (e === "academicYear") {
    if (!String(get("academic_year_no") || "").trim()) return "请填写学年编号";
    const start = get("start_date");
    const end = get("end_date");
    if (start && end && new Date(start) > new Date(end))
      return "学年开始日期不能晚于结束日期";
  }
  if (e === "term") {
    const start = get("start_date");
    const end = get("end_date");
    if (start && end && new Date(start) > new Date(end))
      return "学期开始日期不能晚于结束日期";
    if (get("term_no") != null && Number(get("term_no")) <= 0)
      return "学期序号必须大于 0";
    if (get("teaching_weeks") != null && Number(get("teaching_weeks")) <= 0)
      return "教学周数必须大于 0";
  }
  if (e === "course") {
    if (!String(get("course_no") || "").trim()) return "请填写课程编号";
    if (!String(get("course_name") || "").trim()) return "请填写课程名称";
    const periods = get("default_consecutive_periods");
    if (periods != null && Number(periods) <= 0)
      return "默认连排节数必须大于 0";
  }
  if (e === "class") {
    if (!String(get("class_no") || "").trim()) return "请填写班级编号";
    if (!String(get("class_name") || "").trim()) return "请填写班级名称";
    const cohort = String(get("cohort") || "").trim();
    if (cohort && !/^\d{4}$/.test(cohort))
      return "届别必须是 4 位年份（如 2024），不能填文字";
  }
  if (e === "studentApplicant") {
    const cohort = String(get("cohort") || "").trim();
    if (!cohort) return "请填写届（入学年份）";
    if (!/^\d{4}$/.test(cohort) || Number(cohort) < 2000 || Number(cohort) > 2200)
      return "届别必须是 4 位年份（如 2026）";

  }
  return null;
}

async function onSubmit() {
  if (savingCourse.value) return;
  // 页面级权限守卫（master 侧）
  if (!(form.id || form.name ? canUpdate.value : canCreate.value)) return;
  // ── 基础数据的前端预校验（与后端 base_data_validation 同口径）──
  // 后端也会校验（最终以服务端为准），这里先拦一道，
  // 避免「填了一堆 → 提交 → 弹一句后端错误」。
  const baseError = validateBaseEntityForm();
  if (baseError) {
    message(baseError, { type: "warning" });
    return;
  }
  if (isFinanceDemoEntity(entity.value) || ["studentApplicant", "studentAdmission", "feeStructure"].includes(entity.value)) {
    if (entity.value === "studentApplicant") {
      const name = String(form.guardian_name || "").trim();
      const mobile = String(form.guardian_mobile || "").replace(/\s/g, "");
      if (Boolean(name) !== Boolean(mobile) || (mobile && !/^1\d{10}$/.test(mobile)) || (mobile && mobile === String(form.mobile || "").replace(/\s/g, ""))) {
        message("请成对填写家长姓名和有效手机号，且不能使用学生本人手机号", { type: "warning" });
        return;
      }
      form.guardian_name = name || null;
      form.guardian_mobile = mobile || null;
    }
    if (entity.value === "studentApplicant" && form.enrollment_progress_code === "awaiting_payment" && !String(form.identity_no || "").trim() && !form.identity_no_masked) {
      message("进入待缴费前请补齐身份证号", { type: "warning" });
      return;
    }
    const missing = schema.value.fields
      .filter(
        f =>
          f.required &&
          !(entity.value === "studentApplicant" && f.prop === "identity_no" && form.id && form.identity_no_masked) &&
          !f.hideInForm && feeScopeFieldVisible(f) &&
          (form[f.prop] === null ||
            form[f.prop] === undefined ||
            String(form[f.prop]).trim() === "" || (Array.isArray(form[f.prop]) && !form[f.prop].length))
      )
      .map(f => f.label);
    if (missing.length) {
      message(`请填写必填字段：${missing.join("、")}`, { type: "warning" });
      return;
    }
    if (entity.value === "studentApplicant" && form.residence_type_code === "boarding" &&
        !["male", "female"].includes(form.gender_code)) {
      message("选择寄宿时，性别请选择男或女，以便分配宿舍", { type: "warning" });
      return;
    }
    if (entity.value === "studentAdmission") {
      if (!form.quotas?.length) {
        message("请填写至少一个专业的招生名额", { type: "warning" });
        return;
      }
      const index = form.quotas.findIndex(
        (q: any) => !q.major_id || q.quota === null || q.quota === undefined
      );
      if (index >= 0) {
        message(`请填写第 ${index + 1} 行的专业和招生上限`, {
          type: "warning"
        });
        return;
      }
    }
    try {
      await saveEduRow({ entity: entity.value, ...form, ...props.parentFilter });
      message("已保存", { type: "success" });
      drawerVisible.value = false;
      await loadOptions();
      await onSearch();
    } catch (error) {
      message(getHttpErrorMessage(error, "保存失败"), { type: "error" });
    }
    return;
  }
  // 子表 amount 粗算，贴近 ERPNext amount = qty * rate
  childTables.value.forEach(child => {
    const rows = form[child.prop];
    if (!Array.isArray(rows)) return;
    rows.forEach((row: Record<string, any>) => {
      if (row.qty != null && row.rate != null) {
        row.amount = Number(row.qty) * Number(row.rate);
      }
    });
    if (child.prop === "items") {
      form.total_qty = rows.reduce(
        (s: number, r: any) => s + Number(r.qty || 0),
        0
      );
      if (form.grand_total == null || form.grand_total === "") {
        form.grand_total = rows.reduce(
          (s: number, r: any) => s + Number(r.amount || 0),
          0
        );
      }
    }
  });

  if (
    (entity.value === "class" || entity.value === "admissionsTeacher") &&
    !form.org_id
  ) {
    message("请选择所属学校", { type: "warning" });
    return;
  }
  if (entity.value === "admissionsTeacher" && !form.id && !/^1[0-9]{10}$/.test(String(form.mobile || "").trim())) {
    message("请填写有效的 11 位登录手机号", { type: "warning" });
    return;
  }
  if (
    entity.value === "student" &&
    studentClassMajors(form.student_group).length > 1 &&
    !form.major_id
  ) {
    message("该班有多个专业，请选择学生本人的专业", { type: "warning" });
    return;
  }
  savingCourse.value = entity.value === "course";
  try {
    const payload: Record<string, any> = { entity: entity.value, ...form, ...props.parentFilter };
    if (supportsKnowledgeLink.value) {
      delete payload.knowledge_base_id;
      delete payload.is_knowledge_review_exempt;
      if (!form.id && hasPerms("knowledge:authorization:manage")) {
        payload.create_knowledge_base = knowledgeLinked.value;
        if (knowledgeLinked.value) payload.is_knowledge_review_exempt = form.is_knowledge_review_exempt;
      } else if (form.id && knowledgeBindingEnabled.value) {
        // 仅在关联有变化时提交，普通编辑不触碰知识库绑定。
        const selectedBaseId = knowledgeLinked.value ? form.knowledge_base_id : null;
        if (knowledgeLinked.value && (!selectedBaseId || (entity.value === "course" && syncCourseware.value)))
          payload.create_knowledge_base = true;
        if (knowledgeLinked.value && !selectedBaseId) payload.is_knowledge_review_exempt = form.is_knowledge_review_exempt;
        if (selectedBaseId !== initialKnowledgeBaseId.value) payload.knowledge_base_id = selectedBaseId;
        if (selectedBaseId && selectedKnowledgeBase.value && knowledgeReviewOverride.value !== undefined &&
            knowledgeReviewOverride.value !== selectedKnowledgeBase.value.is_review_exempt) {
          payload.knowledge_base_id = selectedBaseId;
          payload.is_knowledge_review_exempt = knowledgeReviewOverride.value;
        }
      }
    }
    if (entity.value === "room") {
      if (!isLabRoom.value || !hasPerms("education:lab:manage")) delete payload.lab_details;
      else if (payload.lab_details?.open_status_code)
        payload.is_active = payload.lab_details.open_status_code === "open";
    }
    const { data } = await saveEduRow(payload);
    if (["student", "studentApplicant"].includes(entity.value)) delete form.identity_no;
    const createdAdmissionAccount = entity.value === "admissionsTeacher" && !form.id;
      message(data?.ownership_number_changes?.length
        ? `已保存，${data.ownership_number_changes.length} 项冲突编号已重新分配，可在变更记录中查看原编号和新编号`
        : data?.account_notice || (createdAdmissionAccount ? "账号已开通，使用登记的手机号登录，首次登录须修改密码" : "已保存"), { type: "success" });
    drawerVisible.value = false;
    const sync = entity.value === "course" ? data?.knowledge_sync : undefined;
    if (sync?.failed)
      message(`${sync.failed} 个课件同步失败，可编辑课程并重新勾选“补同步已有课件”重试`, { type: "warning" });
    if (sync?.drafts) {
      const reason = sync.draft_reasons?.join("；") || "请在知识库中查看草稿的提交条件";
      message(`${sync.drafts} 个课件已归档为草稿。${reason}`, { type: "warning" });
    }
    if (entity.value === "teacher" && data?.account_result?.initial_password) {
      rememberTeacherCredentials([{ teacher_no: data.teacher_no, full_name: data.full_name, ...data.account_result }]);
      await ElMessageBox.alert(`登录手机号：${data.account_result.login_mobile}\n初始密码：${data.account_result.initial_password}\n请妥善交付给本人，首次登录必须修改密码。此密码仅本次显示。`, "教师登录账号已创建", { confirmButtonText: "已保存账号信息" }).catch(() => undefined);
    }
    if (entity.value === "student" && data?.name) {
      openStudentProfile(data);
      return;
    }
    onSearch();
  } catch (error) {
    message(getHttpErrorMessage(error, "保存失败"), { type: "error" });
  } finally {
    savingCourse.value = false;
  }
}

function onDelete(row: Record<string, any>) {
  if (!canDelete.value) return;
  ElMessageBox.confirm(
    `确认${entity.value === "studentApplicant" ? "删除（取消申请并保留记录）" : "删除"} ${row.full_name || row.academic_year_no || row.term_name || row.major_name || row.course_name || row.room_name || row.class_name || row.slot_name || row.offering_no || row.campaign_name || row.document_no || row.name || row.student_name || "此记录"}？${masterDataEntities.has(entity.value) ? "已有业务或历史引用的资料不能删除。" : ""}`,
    "提示",
    {
      confirmButtonClass:
        entity.value === "studentApplicant"
          ? "app-button-warning"
          : "app-button-danger",
      type: "warning"
    }
  )
    .then(async () => {
      await deleteEduRow({
        entity: entity.value,
        id: row.id,
        name: row.name,
        updated_at: row.updated_at
      });
      message(
        entity.value === "studentApplicant"
          ? "申请已取消，名额已释放"
          : "已删除",
        { type: "success" }
      );
      if (["studentApplicant", "studentAdmission"].includes(entity.value))
        await loadOptions();
      onSearch();
    })
    .catch(error => {
      if (error !== "cancel" && error !== "close")
        message(getHttpErrorMessage(error, "操作失败"), { type: "error" });
    });
}

/** 需求 86：退费记录 → 完成退费（冲减账单已收金额，不可撤销） */
function onCompleteRefund(row: Record<string, any>) {
  feeRecordDialog.value?.open(row, "refundRecord", "complete");
}
function onVoidRefund(row: Record<string, any>) {
  feeRecordDialog.value?.open(row, "refundRecord", "void");
}

watch(
  () => route.fullPath,
  async () => {
    if (props.entityKey || route.name !== pageRouteName) return;
    if (["fees", "feeSchedule"].includes(String(route.meta.entity || ""))) { sourceEntity.value = String(route.meta.entity); return; }
    resetQueryValues();
    syncSourceQuery();
    pagination.currentPage = 1;
    await loadOptions();
    await onSearch();
  }
);

async function initializePage() {
  if (!props.entityKey && route.name !== pageRouteName) return;
  sourceEntity.value = props.entityKey || String(route.meta.entity || "");
  teacherAccountCredentials.value = [];
  if (isFeeWorkspace.value) { capabilityLoading.value = false; return; }
  const version = ++initializationVersion;
  capabilityLoading.value = true;
  capabilityError.value = "";
  capabilities.value = undefined;
  loadError.value = "";
  loading.value = false;
  dataList.value = [];
  optionsMap.value = {};
  pagination.total = 0;
  pagination.currentPage = 1;
  drawerVisible.value = false;

  Object.keys(query).forEach(key => (query[key] = ""));
  syncSourceQuery();
  try {
    const { data } = await getEducationCapabilities();
    if (version !== initializationVersion) return;
    capabilities.value = data;
    if (pageReady.value) await Promise.all([loadOptions(), onSearch()]);
  } catch (error) {
    if (version !== initializationVersion) return;
    capabilityError.value = getHttpErrorMessage(
      error,
      "页面能力加载失败，请重试"
    );
  } finally {
    if (version === initializationVersion) capabilityLoading.value = false;
  }
}

const changesVisible = ref(false);
const changeRecordId = ref<string>();
function openChanges(row?: Record<string, any>) {
  changeRecordId.value = row?.id;
  changesVisible.value = true;
}
watch(entity, () => { changesVisible.value = false; relatedVisible.value = false; });
onMounted(initializePage);
</script>

<template>
  <ReListPresentation :questions="entity === 'student' ? studentQuestions : undefined">
  <FeeTreatmentGroups v-if="feeTreatmentsVisible" v-model="feeTreatmentsVisible"
    @changed="loadFeeStandardOptions()" />
  <FeeYearWorkspace v-else-if="['feeStructure','feeSchedule'].includes(entity)" :key="entity" />
  <FeeWorkspace v-else-if="isFeeWorkspace" :key="entity" :mode="entity" :source-query="route.query" />
  <div
    v-else-if="pageVisible && !capabilityLoading && !capabilityError"
    class="edu-page list-page list-presentation-container"
  >
    <RoomTypeDialog v-if="entity === 'room'" v-model="roomTypesOpen" @saved="loadOptions" />
    <el-alert
      v-if="pagePreview"
      title="界面预览：数据接口未绑定"
      :description="pageState.message + ' 本提示仅说明当前入口的接口绑定状态。'"
      type="info"
      show-icon
      :closable="false"
      class="mb-4"
    />
    <PureTableBar
      :title="pageTitle"
      :columns="visibleColumns"
      @refresh="onSearch"
    >
      <template v-if="entity === 'feeStructure'" #title>
        <h2>{{ pageTitle }}</h2>
    <el-alert v-if="entity === 'feeStructure'" title="第一步：设置收费标准" description="点击新增，设置适用学生、每期金额和收费周期。标准设置好后，到收费计划中安排学年并生成账单，最后到学生收费登记实际收到的款项。特殊待遇名单仅用于特殊学生分组，普通收费无需设置。" type="info" :closable="false" class="mt-3" />
      </template>
      <template #buttons>
        <el-button
          v-if="entity === 'student' && pageReady && !props.entityKey && hasPerms('student:registration:compare')"
          data-action="neutral"
          @click="registrationComparisonVisible = true"
        >学籍对比</el-button>
        <el-button v-if="entity === 'teacher' && teacherAccountCredentials.length && hasPerms('education:teacher-account:manage')" data-list-action="export" @click="downloadTeacherCredentials">下载本次新账号</el-button>
        <el-button v-if="entity === 'feeStructure' && hasPerms('ar_fee_standard:manage')"
          @click="feeTreatmentsVisible = true">特殊待遇名单</el-button>
        <el-button
          data-action="neutral"
          v-if="pageReady && masterDataEntities.has(entity)"
          @click="openChanges()"
          >变更记录</el-button
        >
        <el-tag v-if="pagePreview" type="info">接口未绑定</el-tag>
        <input
          v-if="canImport || canImportArchive"
          ref="importInput"
          type="file"
          accept=".xlsx"
          class="hidden"
          @change="onImportFile"
        />
        <el-button
          data-list-action="export"
          v-if="canImport && !['courseOffering', 'student'].includes(entity)"
          :icon="useRenderIcon(Download)"
          @click="downloadImportTemplate"
        >
          下载模板
        </el-button>
        <ActionButton v-if="canImport && entity === 'courseOffering'" intent="import" @click="openOfferingMatrix()">导入开课安排表</ActionButton>
        <el-button v-if="canImport && entity === 'courseOffering'" @click="openOfferingMatrix('teachers')">学期任课分工</el-button>
        <el-button v-if="canImport && entity === 'courseOffering'" @click="openOfferingMatrix('history')">导入记录</el-button>
        <el-button v-if="entity === 'room' && hasPerms('dictionary_item:list')" @click="roomTypesOpen = true">场地类型管理</el-button>
        <el-dropdown v-if="canImport && entity === 'courseOffering'" trigger="click" @command="command=>command==='template'?downloadImportTemplate():chooseImportFile()"><el-button>旧版明细导入</el-button><template #dropdown><el-dropdown-menu><el-dropdown-item command="template">下载旧版明细模板</el-dropdown-item><el-dropdown-item command="import">导入旧版明细表</el-dropdown-item></el-dropdown-menu></template></el-dropdown>
        <el-button
          data-action="import"
          v-if="canImport && !['courseOffering', 'student'].includes(entity)"
          :loading="importing"
          :icon="useRenderIcon(UploadFilled)"
          @click="chooseImportFile"
        >
          导入{{ pageTitle }}
        </el-button>
        <ActionButton
          v-if="entity === 'teacher' && canImport"
          intent="import"
          :loading="importing"
          @click="chooseImportFile('teacherCourse')"
        >导入授课能力</ActionButton>
        <el-dropdown
          v-if="entity === 'student' && (canImport || canImportArchive)"
          class="mx-3"
          trigger="click"
          @command="openArchiveImport"
        >
          <el-button
            data-list-action="import"
            :loading="importing"
            :icon="useRenderIcon(UploadFilled)"
            >导入学生档案</el-button
          >
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item
                v-if="canImport"
                data-action="neutral"
                command="student"
                >基本信息</el-dropdown-item
              >
              <el-dropdown-item
                v-if="canImportArchive"
                data-action="neutral"
                command="studentInsurance"
                >保险</el-dropdown-item
              >
              <el-dropdown-item
                v-if="canImportArchive"
                data-action="neutral"
                command="physicalExam"
                >体检</el-dropdown-item
              >
              <el-dropdown-item
                v-if="canImportArchive"
                data-action="neutral"
                command="studentEmployment"
                >就业</el-dropdown-item
              >
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <el-button
          data-list-action="export"
          v-if="canExport"
          :loading="exporting"
          :icon="useRenderIcon(Download)"
          @click="onExport"
        >
          导出{{ pageTitle }}
        </el-button>
        <el-button
          v-if="entity === 'studentApplicant' && pageReady && hasPerms('admission_enrollment:create')"
          data-action="primary"
          type="primary"
          @click="openBatchEnrollment"
        >
          批量入学
        </el-button>
        <el-button
          data-list-action="create"
          v-if="canCreate"
          type="primary"
          :icon="useRenderIcon(AddFill)"
          @click="openForm()"
        >
          {{ entity === 'admissionsTeacher' ? '新增并开通账号' : '新增' }}
        </el-button>
        <el-button v-if="entity === 'admissionsTeacher' && canCreate" @click="teacherAccountDialog?.open()">登记已有人员</el-button>
      </template>
      <template v-slot="{ size, dynamicColumns }">
        <BatchEnrollmentDialog
          v-if="enrollmentFilters"
          :filters="enrollmentFilters"
          @closed="enrollmentFilters = undefined"
          @enrolled="onSearch"
        />
        <el-form
          :inline="true"
          :model="query"
          :disabled="!pageReady"
          class="search-form w-full px-2 pb-3 overflow-auto list-filters"
        >
          <el-form-item label="关键字">
            <el-input
              v-model="query.keyword"
              :placeholder="schema?.searchPlaceholder || '请输入关键词'"
              clearable
              class="w-45!"
              @keyup.enter="onSearch"
            />
          </el-form-item>
          <el-form-item
            v-for="field in searchFields"
            :key="field.prop"
            :label="field.label"
          >
            <el-select
              v-if="field.type === 'select'"
              v-model="query[field.prop]"
              :multiple="field.multiple"
              collapse-tags
              collapse-tags-tooltip
              filterable
              clearable
              class="w-45!"
              :placeholder="`请选择${field.label}`"
            >
              <el-option
                v-for="opt in fieldOptions(field)"
                :key="String(opt.value)"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
            <el-switch
              v-else-if="field.type === 'switch'"
              v-model="query[field.prop]"
              :active-value="true"
              :inactive-value="false"
              active-text="是"
              inactive-text="否"
            />
            <el-date-picker
              v-else-if="field.type === 'date'"
              v-model="query[field.prop]"
              :placeholder="`请选择${field.label}`"
              value-format="YYYY-MM-DD"
              class="w-45!"
            />
            <el-input
              v-else
              v-model="query[field.prop]"
              :placeholder="`请输入${field.label}`"
              clearable
              class="w-45!"
            />
          </el-form-item>
          <el-form-item>
            <el-button
              data-list-query="search"
              type="primary"
              :icon="useRenderIcon(Refresh)"
              @click="onSearch"
            >
              查询
            </el-button>
            <el-button data-list-query="reset" @click="resetQuery"
              >重置</el-button
            >
          </el-form-item>
        </el-form>
        <el-alert v-if="dashboardFilterHint" :title="dashboardFilterHint" type="info" :closable="false" class="mb-3" />
        <el-alert
          v-if="loadError"
          :title="loadError"
          type="error"
          :closable="false"
          class="mb-3"
        />
        <ReListTable
          :list-key="props.entityKey ? entity + ':' + JSON.stringify(props.parentFilter) : 'index-0'"
          engine="pure"
          :list-refresh="onSearch"
          adaptive
          align-whole="center"
          :row-key="isFinanceDemoEntity(entity) ? 'id' : 'name'"
          showOverflowTooltip
          table-layout="auto"
          :loading="loading"
          :size="size"
          :data="dataList"
          :columns="dynamicColumns"
          :pagination="pageReady ? pagination : undefined"
          :empty-text="pagePreview ? '当前入口未绑定数据接口' : '暂无数据'"
          :paginationSmall="size === 'small'"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)',
          }"
          @page-size-change="
            (val: number) => {
              pagination.pageSize = val;
              onSearch();
            }
          "
          @page-current-change="
            (val: number) => {
              pagination.currentPage = val;
              onSearch();
            }
          "
        >
          <template
            v-for="slot in [
              'status',
              'repair_status',
              'application_status',
              'enabled',
              'paid',
              'enrollment_status',
              'employment_type',
            ]"
            :key="slot"
            #[slot]="{ row }"
          >
            <el-tag
              :type="entity === 'refundRecord' && slot === 'status' ? row.status_code === 'refunded' ? 'success' : row.status_code === 'rejected' ? 'info' : 'warning' : tagType(displayValue(slot, row[slot]))"
              effect="plain"
              >{{ displayValue(slot, row[slot]) }}</el-tag
            >
          </template>
          <template
            v-for="slot in [
              'insurance_student',
              'insurance_family',
              'insurance_campus',
            ]"
            :key="slot"
            #[slot]="{ row }"
          >
            <el-tag
              :type="row[slot] === '是' ? 'success' : 'info'"
              effect="plain"
              >{{ row[slot] === "是" ? "是" : "否" }}</el-tag
            >
          </template>
          <template #student_name="{ row }">
            <el-button
              data-action="view"
              v-if="entity !== 'fees' || row.student_id"
              link
              type="primary"
              @click="openStudentProfile(row)"
            >
              {{ row.student_name }}
            </el-button>
            <span v-else>{{ row.student_name || "-" }}</span>
            <div v-if="entity === 'paymentRecord'" class="fee-record-secondary">{{ row.student_no || row.account_no || '—' }}</div>
          </template>
          <template #fee_status="{ row }">
            <el-tag :type="tagType(row.fee_status)" effect="plain">{{
              row.fee_status || "未登记"
            }}</el-tag>
          </template>
          <template #finance_name="{ row }"><div class="fee-record-number">{{ row.name || row.refund_no || row.payment_no }}</div><div v-if="entity === 'refundRecord'" class="fee-record-secondary">原收款：{{ row.payment_no || '—' }}</div></template>
          <template #finance_amount="{ row }"><strong class="fee-record-money">{{ Number(row.amount || 0).toFixed(2) }}</strong></template>
          <template #finance_unallocated_amount="{ row }"><span class="fee-record-money" :class="{ 'fee-record-balance': Number(row.unallocated_amount) > 0 }">{{ Number(row.unallocated_amount || 0).toFixed(2) }}</span></template>
          <template #finance_is_receivable_reduced="{ row }">{{ !row.bill_line_id ? '退还预收余额' : row.is_receivable_reduced ? '不再缴纳' : '仍需缴纳' }}</template>
          <template #operation="{ row }">
            <el-button v-if="entity === 'course' && canUpdate" link type="primary" @click="courseRoomId=row.id">场地要求</el-button>
            <el-button v-if="isFeeRecord" link data-action="view" @click="feeRecordDialog?.open(row, entity)">详情</el-button>
            <el-button
              v-for="action in relatedActions"
              :key="action.entity"
              link
              type="primary"
              @click="openRelated(action, row)"
            >{{ action.label }}</el-button>
            <el-button
              data-action="primary"
              v-if="canRegisterPayment && Number(row.outstanding_amount) > 0"
              link
              type="primary"
              @click="feePaymentDialog?.open(row)"
              >登记缴费</el-button
            >
            <el-button
              data-action="primary"
              v-if="canIssueTermBills"
              link
              type="primary"
              @click="termBillDialog?.open()"
              >批量出账</el-button
            >
            <el-button
              data-action="success"
              v-if="canAllocate"
              link
              type="primary"
              @click="allocationDialog?.open(row)"
              >缴费分配</el-button
            >
            <el-button
              data-action="warning"
              v-if="canRefund"
              link
              type="danger"
              @click="refundDialog?.open(row)"
              >退费</el-button
            >
            <el-button
              data-action="success"
              v-if="canManageRefund && ['pending_approval', 'approved'].includes(row.status_code)"
              link
              type="primary"
              @click="onCompleteRefund(row)"
              >确认已退款</el-button
            >
            <el-button
              data-action="danger"
              v-if="
                canManageRefund &&
                ['pending_approval', 'approved'].includes(row.status_code)
              "
              link
              type="danger"
              @click="onVoidRefund(row)"
              >作废</el-button
            >
            <el-button
              data-action="neutral"
              v-if="entity === 'admissionsTeacher' && canUpdate && row.has_account === false"
              link type="primary" @click="teacherAccountDialog?.open(row)">
              关联登录账号
            </el-button>
            <el-button
              data-action="neutral"
              v-if="
                entity === 'admissionsTeacher' &&
                hasPerms('admission_work_log:list')
              "
              link
              type="primary"
              @click="openWorkLogs(row)"
            >
              工作记录
            </el-button>

            <el-button
              data-action="view"
              v-if="entity === 'teacher' && canViewTeacherPortrait"
              link
              type="primary"
              @click="openTeacherPortrait(row)"
            >
              画像
            </el-button>
            <el-button
              data-action="view"
              v-if="entity === 'student'"
              link
              type="primary"
              :icon="useRenderIcon(Profile)"
              @click="openStudentProfile(row)"
            >
              详情
            </el-button>
            <el-button
              data-action="view"
              v-if="entity === 'student' && !homeroomMode"
              link
              type="primary"
              @click="openStudentPortrait(row)"
            >
              画像
            </el-button>
            <el-dropdown
              v-if="['studentApplicant', 'admissionsTeacher'].includes(entity) && (canUpdate || canDelete || hasPerms(`${permissionPrefix}:detail`))"
              trigger="click"
              placement="bottom-end"
            >
              <el-button link type="primary" aria-label="更多操作">更多</el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item v-if="hasPerms(`${permissionPrefix}:detail`)" @click="openForm(row, true)">查看</el-dropdown-item>
                  <el-dropdown-item
                    v-if="canUpdate"
                    :disabled="entity === 'studentApplicant' && (!['interested', 'submitted'].includes(row.status_code) || row.enrollment_progress_code === 'enrolled')"
                    @click="openForm(row)"
                  >编辑</el-dropdown-item>
                  <el-dropdown-item
                    v-if="canDelete"
                    divided
                    :disabled="entity === 'studentApplicant' && (!['interested', 'submitted'].includes(row.status_code) || row.enrollment_progress_code === 'enrolled')"
                    @click="onDelete(row)"
                  ><span class="text-danger">删除</span></el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button
              data-list-action="edit"
              v-if="canUpdate && !['studentApplicant', 'admissionsTeacher'].includes(entity) && !(homeroomMode && entity === 'student')"
              :disabled="
                entity === 'studentApplicant' && (!['interested', 'submitted'].includes(row.status_code) || row.enrollment_progress_code === 'enrolled')
              "
              link
              type="primary"
              :icon="useRenderIcon(EditPen)"
              @click="openForm(row)"
            >
              编辑
            </el-button>
            <el-button
              data-action="view"
              v-if="
                !['student', 'studentApplicant', 'admissionsTeacher'].includes(entity) &&
                (entity !== 'guardian' || hasPerms('guardian:detail'))
              "
              link
              type="primary"
              @click="openForm(row, true)"
            >
              查看
            </el-button>
            <el-button
              data-action="neutral"
              v-if="masterDataEntities.has(entity)"
              link
              type="primary"
              @click="openChanges(row)"
              >变更记录</el-button
            >
            <el-button
              :data-action="entity === 'studentApplicant' ? 'warning' : 'danger'"
              v-if="canDelete && !['studentApplicant', 'admissionsTeacher'].includes(entity) && !(homeroomMode && entity === 'student')"
              :disabled="
                entity === 'studentApplicant' && (!['interested', 'submitted'].includes(row.status_code) || row.enrollment_progress_code === 'enrolled')
              "
              link
              type="danger"
              :icon="useRenderIcon(Delete)"
              @click="onDelete(row)"
            >
              {{ entity === "studentApplicant" ? "取消申请" : "删除" }}
            </el-button>
          </template>
        </ReListTable>
      </template>
    </PureTableBar>
    <RegistrationComparisonDialog
      v-if="entity === 'student' && registrationComparisonVisible"
      v-model="registrationComparisonVisible"
    />

    <el-dialog
      v-model="relatedVisible"
      :title="relatedSelection?.title"
      width="92%"
      top="5vh"
      append-to-body
      destroy-on-close
      @closed="refreshRelated"
    >
      <EmbeddedList
        v-if="relatedVisible && relatedSelection"
        :key="relatedSelection.entity + JSON.stringify(relatedSelection.filter)"
        :entity-key="relatedSelection.entity"
        :parent-filter="relatedSelection.filter"
      />
    </el-dialog>

    <el-drawer
      v-model="drawerVisible"
      :title="viewOnly ? '查看详情' : form.id || form.name ? '编辑' : '新增'"
      :size="drawerSize"
      :append-to-body="!!props.entityKey"
      :close-on-click-modal="!savingCourse"
      :close-on-press-escape="!savingCourse"
      :show-close="!savingCourse"
    >
      <el-alert v-if="entity === 'teacher'" :title="form.id && form.user_id && form.account_status !== 'unlinked' ? `已关联账号（${form.login_mobile_masked || '原登录身份'}），保存资料不会更换登录账号或密码。` : '保存时按登录手机号自动创建或关联账号；也可选择关联已有账号。'" type="info" :closable="false" class="mb-3" />
      <el-alert v-if="entity === 'teacher'" title="邮箱同步至用户邮箱。标记班主任会追加班主任角色；取消标记不会移除用户已有角色。所管理的班级请在班主任任职中维护。" type="info" :closable="false" class="mb-3" />
      <el-alert v-if="entity === 'feeStructure'" title="这里设置谁要交、每期交多少。保存标准不会出账；下一步到收费计划中选择标准并安排收费。减免在计划中设置，走读生住宿费由系统自动排除。" type="info" :closable="false" class="mb-3" />
      <el-form label-width="140px" :disabled="viewOnly || savingCourse">
        <el-form-item
          v-for="field in schema.fields.filter(formFieldVisible)"
          :key="field.prop"
          :label="field.label"
          :required="field.required || (entity === 'admissionsTeacher' && !form.id && field.prop === 'mobile') || (entity === 'studentApplicant' && field.prop === 'identity_no' && form.enrollment_progress_code === 'awaiting_payment')"
        >
          <el-checkbox v-if="isHeadTeacherField(field)" v-model="showAllHeadTeachers" class="mb-1">查看全部在任教师</el-checkbox>
          <el-select
            v-if="field.type === 'select'"
            v-model="form[field.prop]"
            filterable
            :remote="entity === 'feeStructure' && field.prop === 'student_id'"
            :remote-method="entity === 'feeStructure' && field.prop === 'student_id' ? loadFeeStandardOptions : undefined"
            :clearable="!field.readonly"
            :value-on-clear="field.prop === 'ethnicity_code' ? null : undefined"
            :multiple="Boolean(field.multiple)"
            :collapse-tags="Boolean(field.multiple)"
            :collapse-tags-tooltip="Boolean(field.multiple)"
            class="w-full"
            :loading="
              candidatesLoading &&
              entity === 'courseOffering' &&
              ['course_id', 'lead_teacher_id', 'assistant_teacher_id'].includes(
                field.prop,
              )
            "
            :placeholder="
              field.multiple && field.prop === 'major_ids'
                ? '请选择适用专业，可多选'
                : selectPlaceholder(field)
            "
            :disabled="
              fieldLocked(field) ||
              Boolean(
                form.id &&
                ['studentApplicant', 'studentAdmission'].includes(entity) &&
                (field.prop === 'org_id' ||
                  (entity === 'studentAdmission' &&
                    field.prop === 'academic_year_id')),
              )
            "
            @change="(val: string) => onLinkChange(field, val)"
          >
            <el-option
              v-for="opt in formFieldOptions(field)"
              :key="String(opt.value)"
              :label="opt.label"
              :value="opt.value"
              :disabled="Boolean((opt as any).disabled)"
            />
          </el-select>
          <el-date-picker
            v-else-if="field.type === 'date'"
            v-model="form[field.prop]"
            value-format="YYYY-MM-DD"
            :disabled="fieldLocked(field)"
            class="w-full!"
          />
          <el-time-picker
            v-else-if="field.type === 'time'"
            v-model="form[field.prop]"
            value-format="HH:mm:ss"
            :disabled="fieldLocked(field)"
            class="w-full!"
          />
          <el-input-number
            v-else-if="field.type === 'number'"
            v-model="form[field.prop]"
            :disabled="fieldLocked(field)"
            :min="
              entity === 'room' && field.prop === 'capacity' ? 1 : ['tuition_reduction', 'requested_tuition_reduction'].includes(
                field.prop,
              )
                ? 0
                : undefined
            "
            class="w-full!"
          />
          <el-input
            v-else-if="field.type === 'textarea'"
            v-model="form[field.prop]"
            type="textarea"
            :rows="3"
            :disabled="fieldLocked(field)"
          />
          <el-input
            v-else-if="field.prop === 'identity_no'"
            v-model="form[field.prop]"
            maxlength="18"
            autocomplete="off"
            :placeholder="form.identity_no_masked || (entity === 'studentApplicant' ? '请输入18位身份证号' : '输入完整18位身份证号，留空保留原值')"
            :disabled="fieldLocked(field)"
          />
          <el-input
            v-else
            v-model="form[field.prop]"
            :maxlength="entity === 'studentApplicant' && field.prop === 'recruitment_source' ? 255 : undefined"
            :disabled="field.prop === 'name' || fieldLocked(field)"
            :placeholder="selectPlaceholder(field)"
          />
          <p v-if="field.hint" class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">{{ field.hint }}</p>
          <p
            v-if="entity === 'room' && form.id && field.prop === 'org_id' && hasPerms('education:room:transfer') && !viewOnly"
            class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)"
          >
            修改归属会同步实训室档案及设备；冲突编号将自动重新分配并留痕，已有业务引用时无法直接变更。
          </p>
          <p
            v-if="entity === 'student' && field.prop === 'enrollment_status'"
            class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)"
          >
            仅支持在籍、毕业登记；休学、复学、转学、退学请通过学籍审批办理。
          </p>
          <p
            v-if="entity === 'student' && field.prop === 'residence_type'"
            class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)"
          >
            有在住床位为寄宿，否则为走读。调整入住请在住宿管理办理。
          </p>
        </el-form-item>

        <el-form-item v-if="portraitSourceEntity" label="画像"><el-checkbox v-model="form.can_use_in_portrait">纳入学生画像</el-checkbox></el-form-item>
        <el-form-item v-if="supportsKnowledgeLink && !viewOnly && (form.id ? knowledgeBindingEnabled : hasPerms('knowledge:authorization:manage'))" label="关联知识库">
          <el-switch v-model="knowledgeLinked" aria-label="关联知识库" />
          <el-select v-if="form.id && knowledgeLinked" v-model="form.knowledge_base_id"
            class="ml-3" :clearable="!initialKnowledgeBaseId" placeholder="不选则按名称查找或创建"
            @change="knowledgeReviewOverride = undefined" @clear="form.knowledge_base_id = null">
            <el-option v-for="base in knowledgeBases" :key="base.id" :label="base.name" :value="base.id" />
          </el-select>
          <el-checkbox v-if="knowledgeLinked && !form.knowledge_base_id" v-model="form.is_knowledge_review_exempt" class="ml-4">整库免审</el-checkbox>
          <el-checkbox v-else-if="knowledgeLinked && selectedKnowledgeBase" class="ml-4"
            :model-value="knowledgeReviewOverride ?? selectedKnowledgeBase.is_review_exempt"
            @update:model-value="knowledgeReviewOverride = Boolean($event)">整库免审</el-checkbox>
          <el-checkbox v-if="entity === 'course' && form.id && knowledgeLinked && form.knowledge_base_id" v-model="syncCourseware" class="ml-4">补同步已有课件</el-checkbox>
          <span v-if="form.id && initialKnowledgeBaseId && !knowledgeLinked" class="ml-2 text-sm text-[var(--el-text-color-secondary)]">保存后解除绑定</span>
          <p v-if="entity === 'course' && knowledgeLinked" class="w-full text-sm text-[var(--el-text-color-secondary)]">
            本学期已确认开课计划中的主讲和协助教师自动获得本课程库的读取、编辑权限。文档读取仍按文档授权执行。
          </p>
        </el-form-item>

        <LabDetailsFields
          v-if="isLabRoom"
          v-model="form.lab_details"
          :room-type="form.room_type_code"
          :number-locked="roomLabNumberLocked"
          :disabled="!hasPerms('education:lab:manage')"
          @update:model-value="onRoomLabDetailsChange"
        />


        <el-alert
          v-if="entity === 'studentApplicant'"
          class="mt-4"
          type="info"
          :closable="false"
          show-icon
          :title="form.id ? `缴费确认：${form.is_payment_confirmed ? '已缴清，入学进度为待入学' : form.payment_problem || '尚未缴清'}。只核验本学年学费：已收学费、奖券、学校政策减免和招生老师抵扣。招生老师费用和班主任补贴不计入学费。` : '保存申请不自动出账。身份证号可暂缺。到招生核算保存后，未缴清变为待缴费，学费缴清且证件有效则变为待入学。'"
        />

        <div
          v-for="child in childTables"
          :key="child.prop"
          class="mt-4 border-t border-(--el-border-color) pt-4"
        >
          <div class="mb-3 flex-bc">
            <div class="font-medium">{{ child.title }}</div>
            <el-button
              data-action="primary"
              type="primary"
              link
              :icon="useRenderIcon(AddFill)"
              @click="addChildRow(child.prop)"
            >
              加行
            </el-button>
          </div>
          <ReListTable
            list-key="index-2"
            :list-controls="false"
            :data="form[child.prop]"
            border
            size="small"
          >
            <el-table-column
              v-for="cfield in child.fields.filter((f) => !f.hideInTable)"
              :key="cfield.prop"
              :label="cfield.label"
              :min-width="cfield.minWidth || 110"
            >
              <template #header>
                <span v-if="cfield.required" class="text-red-500">* </span
                >{{ cfield.label }}
              </template>
              <template #default="{ row }">
                <span v-if="cfield.hideInForm">{{
                  row[cfield.prop] ?? "-"
                }}</span>
                <el-select
                  v-else-if="cfield.type === 'select'"
                  v-model="row[cfield.prop]"
                  filterable
                  clearable
                  size="small"
                  class="w-full"
                  @change="
                    (val: string) =>
                      ['item_code', 'asset'].includes(cfield.prop)
                        ? onChildItemChange(row, val)
                        : undefined
                  "
                >
                  <el-option
                    v-for="opt in formFieldOptions(cfield)"
                    :key="String(opt.value)"
                    :label="opt.label"
                    :value="opt.value"
                  />
                </el-select>
                <el-date-picker
                  v-else-if="cfield.type === 'date'"
                  v-model="row[cfield.prop]"
                  value-format="YYYY-MM-DD"
                  size="small"
                  class="w-full!"
                />
                <el-input-number
                  v-else-if="cfield.type === 'number'"
                  v-model="row[cfield.prop]"
                  :min="cfield.prop === 'quota' ? 0 : undefined"
                  :precision="cfield.prop === 'quota' ? 0 : undefined"
                  size="small"
                  controls-position="right"
                  class="w-full!"
                />
                <el-input v-else v-model="row[cfield.prop]" size="small" />
              </template>
            </el-table-column>
            <el-table-column label="" width="56" fixed="right">
              <template #default="{ $index }">
                <el-button
                  data-action="danger"
                  link
                  type="danger"
                  :icon="useRenderIcon(Delete)"
                  @click="removeChildRow(child.prop, $index)"
                />
              </template>
            </el-table-column>
          </ReListTable>
        </div>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" :disabled="savingCourse" @click="drawerVisible = false">关闭</el-button>
        <el-button data-action="primary" v-if="!viewOnly" type="primary" :loading="savingCourse" @click="onSubmit"
          >保存</el-button
        >
      </template>
    </el-drawer>

    <el-dialog v-model="importOrganizationVisible" :title="importTarget === 'teacherCourse' ? '导入教师授课能力' : '选择导入归属机构'" width="min(520px, calc(100vw - 32px))">
      <p class="mb-4">本次文件中的数据将归入所选学校或校区。请与课程、教师及开课计划的归属保持一致。</p>
      <el-select v-model="importOrganization" filterable placeholder="请选择归属机构" class="w-full">
        <el-option v-for="organization in optionsMap.ownershipOrganization || []" :key="String(organization.value)"
          :label="organization.label" :value="organization.value" />
      </el-select>
      <template #footer>
        <ActionButton v-if="importTarget === 'teacherCourse'" intent="download" @click="downloadNamedTemplate('teacherCourse', '教师授课能力')">下载模板</ActionButton>
        <el-button @click="importOrganizationVisible = false">取消</el-button>
        <el-button type="primary" :disabled="!importOrganization" @click="chooseOrganizationImportFile">选择文件</el-button>
      </template>
    </el-dialog>
    <el-dialog
      v-model="archiveImportVisible"
      :title="`导入${archiveImportMeta.title}`"
      width="520px"
    >
      <p v-if="archiveImportMeta.hint" class="mb-4 text-sm/6">{{ archiveImportMeta.hint }}</p>
      <el-radio-group v-model="archiveAllowUpdate" :disabled="importing">
        <el-radio :value="false">仅新增</el-radio>
        <el-radio :value="true">允许更新</el-radio>
      </el-radio-group>
      <el-form-item v-if="archiveImportEntity === 'studentInsurance'" class="mt-4" label="按身份证导入的险种">
        <el-checkbox-group v-model="archiveInsuranceTypes" :disabled="importing">
          <el-checkbox v-for="(label, code) in insuranceTypeLabels" :key="code" :value="code">{{ label }}</el-checkbox>
        </el-checkbox-group>
      </el-form-item>
      <p v-if="archiveImportEntity === 'studentInsurance'" class="text-sm">
        按身份证上传名单时至少选择一种险种。按学号使用年度保险模板时，按 Excel 内填写的险种导入。
      </p>
      <el-upload
        v-if="archiveImportEntity === 'studentInsurance'"
        ref="insuranceUpload"
        class="mt-4"
        drag
        accept=".xlsx"
        :limit="1"
        :auto-upload="false"
        :show-file-list="false"
        :disabled="importing"
        :on-change="onInsuranceFile"
        :on-exceed="onInsuranceFileExceed"
      >
        <div>拖入 .xlsx 保险名单，或点击选择（最多 {{ maxInsuranceImportMb }} MB）</div>
      </el-upload>
      <template #footer>
        <el-button data-list-action="export" @click="downloadArchiveTemplate"
          >下载模板</el-button
        >
        <el-button
          data-action="neutral"
          type="primary"
          :loading="importing"
          @click="chooseArchiveFile"
        >
          选择文件
        </el-button>
      </template>
    </el-dialog>



    <MasterDataChanges
      v-model="changesVisible"
      :entity="entity"
      :record-id="changeRecordId"
    />
    <TeacherActivities ref="teacherActivities" />
    <TeacherAccountDialog v-if="entity === 'admissionsTeacher'" ref="teacherAccountDialog"
      :organizations="admissionOrganizations" @saved="onSearch" />
    <FeePaymentDialog ref="feePaymentDialog" @done="onSearch" />
    <AllocationDialog ref="allocationDialog" @done="onSearch" />
    <RefundDialog ref="refundDialog" @done="onSearch" />
    <FeeRecordDialog ref="feeRecordDialog" @done="onSearch" />
    <TermBillDialog ref="termBillDialog" @done="onSearch" />
  </div>
  <div v-else v-loading="capabilityLoading" class="edu-page min-h-64 list-presentation-container">
    <ReListHeading :title="pageTitle" />
    <template v-if="capabilityError">
      <el-alert :title="capabilityError" type="error" :closable="false" />
      <el-button data-action="primary" class="mt-4" @click="initializePage">重新加载</el-button>
    </template>
    <template v-else-if="!capabilityLoading">
      <el-tag v-if="pageState.status_code === 'unbound'" type="info"
        >接口未绑定</el-tag
      >
      <el-empty :description="pageNotice" />
    </template>
  </div>

  <CourseRoomDialog :course-id="courseRoomId" @close="courseRoomId=undefined" @saved="onSearch" />
  </ReListPresentation>
</template>



<style scoped>
.fee-record-number { font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
.fee-record-secondary { margin-top:4px; font-size:12px; color:var(--el-text-color-secondary); }
.fee-record-money { font-variant-numeric:tabular-nums; }
.fee-record-balance { color:var(--el-color-primary); }
</style>
