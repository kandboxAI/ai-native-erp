<script setup lang="ts">
import { uploadFile } from "@plugins/edu/web/src/api/eduFile";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import type { UploadFile } from "element-plus";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { hasPerms } from "@/utils/auth";
import { formatTime } from "@/utils/datetime";
import {
  deleteEduRow,
  getEduOptions,
  getStudentProfile,
  insuranceTypeLabels,
  type StudentInsurancePolicy,
  type StudentInsuranceWaiver,
  applyStudentExit,
  remindStudentArchiveFees,
  saveEduRow
} from "@plugins/edu/web/src/api/education";
import { editableEnrollmentStatusOptions } from "@plugins/edu/web/src/views/admissions/shared/utils/enrollmentStatus";
import ArrowLeft from "~icons/ep/arrow-left";
import AddFill from "~icons/ri/add-circle-line";
import EditPen from "~icons/ep/edit-pen";
import Delete from "~icons/ep/delete";
import Link from "~icons/ep/link";
import StudentExitApproval from "./StudentExitApproval.vue";
import MasterDataChanges from "../list/MasterDataChanges.vue";
import WorkflowStarterSelector from "@/components/WorkflowStarterSelector/index.vue";

import {
  missingRequiredFields,
  exitRequiredFields,
  archiveRequiredFields
} from "@plugins/edu/web/src/views/education/student/validation";

defineOptions({ name: "EduStudentProfile" });

type DrawerKind =
  | "insurance"
  | "certificate"
  | "honor"
  | "post"
  | "skill"
  | "employment"
  | "employmentFollowup"
  | "guardian"
  | "followup"
  | "physicalExam";

const route = useRoute();
const router = useRouter();
const insurancePolicies = (row: { policies?: StudentInsurancePolicy[] }) => row.policies || [];
const exitStarter = ref<InstanceType<typeof WorkflowStarterSelector>>();
const loading = ref(false);
const loadError = ref("");
let loadRequest = 0;
const data = ref<any>({});
const selectedWaiver = ref<StudentInsuranceWaiver>();
const rosterChangesVisible = ref(false);
const waiverDialogVisible = ref(false);

function openWaiver(waiver: StudentInsuranceWaiver) {
  selectedWaiver.value = waiver;
  waiverDialogVisible.value = true;
}

function hasPolicyForWaiver(waiver: StudentInsuranceWaiver) {
  const records: { insurance_year: number; policies?: StudentInsurancePolicy[] }[] = data.value.insuranceRecords || [];
  return records.some(row => Number(row.insurance_year) === waiver.insurance_year &&
    insurancePolicies(row).some(policy => policy.insurance_type_code === waiver.insurance_type_code));
}
const studentForm = reactive<Record<string, any>>({});
const drawerVisible = ref(false);
const saving = ref(false);
const drawerKind = ref<DrawerKind>("certificate");
const drawerForm = reactive<Record<string, any>>({});
const guardianMode = ref<"existing" | "new">("existing");
type EduOption = {
  label: string;
  value: string;
  majors?: { label: string; value: string }[];
};
const optionsMap = ref<Record<string, EduOption[]>>({});
const pendingExamFiles = ref<File[]>([]);
const remindVisible = ref(false);
const reminding = ref(false);
const remindTableRef = ref();
const remindSelection = ref<Record<string, any>[]>([]);

const studentId = computed(() => String(route.params.id || ""));
const student = computed(() => data.value.student || {});
const hasLeft = computed(() => Boolean(student.value.date_of_leaving));
const canViewFees = computed(() => Boolean(data.value.capabilities?.fees));
const activeTab = computed({
  get: () => {
    const tab = String(route.query.tab || "enrollment");
    return [
      "enrollment",
      "guardians",
      "physicalExam",
      "insurance",
      "academics",
      "behavior",
      "certificates",
      "conduct",
      "fees",
      "employment",
      "exit"
    ].includes(tab)
      ? tab
      : "enrollment";
  },
  set: (tab: string) =>
    router.replace({
      params: { id: studentId.value },
      query: { ...route.query, tab }
    })
});

const unpaidFees = computed(() =>
  (data.value.fees || []).filter((row: { status?: string }) => !feePaid(row))
);
function feePaid(row: { status?: string }) {
  return Number((row as any).outstanding_amount || 0) <= 0;
}

function feeAmount(row: { outstanding_amount?: number; grand_total?: number }) {
  const outstanding = Number(row.outstanding_amount || 0);
  if (outstanding > 0) return outstanding;
  return Number(row.grand_total || 0);
}

function formatMoney(value: number) {
  return Number(value || 0).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
}

function openRemind() {
  remindVisible.value = true;
}

function selectAllRemind() {
  remindTableRef.value?.clearSelection?.();
  remindTableRef.value?.toggleAllSelection?.();
}

async function submitRemind(mode: "self" | "all") {
  if (!remindSelection.value.length) {
    message("请勾选欠费项目", { type: "warning" });
    return;
  }
  reminding.value = true;
  try {
    const res = await remindStudentArchiveFees({
      student_id: studentId.value,
      line_ids: remindSelection.value.map(row => row.id),
      mode
    });
    const result = res.data;
    const pending = [...result.unmatched_names, ...result.failed_names].filter(
      Boolean
    );
    if (pending.length) {
      message(
        `已提醒 ${result.delivered_count} 人。${pending.join("、")}未送达`,
        { type: "warning" }
      );
    } else {
      message(`已提醒 ${result.delivered_count} 人`, {
        type: "success"
      });
    }
    remindVisible.value = false;
  } catch (error: any) {
    message(error?.response?.data?.message || "提醒失败", { type: "error" });
  } finally {
    reminding.value = false;
  }
}

const linkedGuardianIds = computed(() =>
  (data.value.guardians || []).map((g: any) => g.guardian)
);
const guardianOptions = computed(() => {
  const current = drawerForm.guardian;
  return (optionsMap.value.guardian || []).filter(
    opt => !linkedGuardianIds.value.includes(opt.value) || opt.value === current
  );
});

const drawerTitle = computed(() => {
  const editing = Boolean(drawerForm.name);
  const map: Record<DrawerKind, string> = {
    insurance: editing ? "编辑年度保险" : "新增年度保险",
    certificate: editing ? "编辑证书" : "新增证书",
    honor: editing ? "编辑荣誉" : "新增荣誉",
    post: editing ? "编辑职位" : "新增职位",
    skill: editing ? "编辑技能评定" : "新增技能评定",
    employmentFollowup: editing ? "编辑就业回访" : "新增就业回访",
    employment: editing ? "编辑就业" : "新增就业",
    guardian: editing ? "编辑监护人" : "关联监护人",
    followup: editing ? "编辑回访" : "新增回访",
    physicalExam: editing ? "编辑体检" : "新增体检"
  };
  return map[drawerKind.value];
});

function postStatus(row: Record<string, any>) {
  const today = new Date().toISOString().slice(0, 10);
  const end = row.valid_to || "";
  return !end || end > today ? "在任" : "已卸任";
}

function tagType(value: string) {
  if (
    [
      "出勤",
      "已缴",
      "已缴清",
      "已批准",
      "有效",
      "在岗",
      "已就业",
      "是",
      "在任",
      "在籍",
      "已回访",
      "在寝",
      "已是团员"
    ].includes(value)
  )
    return "success";
  if (
    [
      "请假",
      "部分缴纳",
      "待审批",
      "培训中",
      "实习中",
      "跟踪中",
      "休学",
      "待回访",
      "晚归",
      "请假不在",
      "已交申请书",
      "待写志愿书"
    ].includes(value)
  )
    return "warning";
  if (
    [
      "缺勤",
      "未缴",
      "未缴纳",
      "过期",
      "未就业",
      "否",
      "高",
      "待研判",
      "退学",
      "转学",
      "未归"
    ].includes(value)
  )
    return "danger";
  if (["中", "跟进中"].includes(value)) return "warning";
  return "info";
}

function initials(name: string) {
  return (name || "?").slice(0, 1);
}

function classMajorOptions(classId: unknown) {
  const id = classId == null ? "" : String(classId);
  if (!id) return [] as EduOption[];
  return (
    (optionsMap.value.studentGroup || []).find(item => item.value === id)
      ?.majors || []
  );
}

const studentMajorOptions = computed(() => {
  if (!studentForm.student_group) return [];
  const majors = classMajorOptions(studentForm.student_group);
  if (majors.length) return majors;
  return optionsMap.value.major || [];
});

const studentMajorPlaceholder = computed(() => {
  if (!studentForm.student_group) return "请先选择班级";
  const majors = classMajorOptions(studentForm.student_group);
  if (majors.length > 1) return "该班有多个专业，请选择学生本人的专业";
  if (!majors.length) return "该班未关联专业，可从全部专业中选择";
  return "专业";
});

function onStudentClassChange(classId: string) {
  const majors = classMajorOptions(classId);
  if (!classId) {
    studentForm.major_id = null;
    return;
  }
  if (majors.length === 1) {
    studentForm.major_id = majors[0].value;
    return;
  }
  if (
    majors.length > 1 &&
    !majors.some(item => item.value === studentForm.major_id)
  )
    studentForm.major_id = null;
}

async function load() {
  if (!studentId.value) return;
  const request = ++loadRequest;
  loading.value = true;
  loadError.value = "";
  data.value = {};
  try {
    const [profileResult, optionsResult] = await Promise.allSettled([
      getStudentProfile(studentId.value),
      getEduOptions("student")
    ]);
    if (request !== loadRequest) return;
    if (profileResult.status === "rejected") throw profileResult.reason;
    const payload = profileResult.value.data;
    const options =
      optionsResult.status === "fulfilled" ? optionsResult.value.data : {};
    data.value = payload || {};
    optionsMap.value = options || {};
    if (optionsResult.status === "rejected")
      message("下拉选项加载失败，档案仍可查看；如需编辑请稍后重试", {
        type: "warning"
      });
    Object.keys(studentForm).forEach(k => delete studentForm[k]);
    Object.assign(studentForm, { ...(payload?.student || {}) });
    if (!studentForm.enrollment_status) {
      studentForm.enrollment_status = "在籍";
    }
    if (
      studentForm.student_group &&
      !studentForm.major_id &&
      classMajorOptions(studentForm.student_group).length === 1
    )
      studentForm.major_id = classMajorOptions(
        studentForm.student_group
      )[0].value;
    if (!studentForm.league_stage) {
      studentForm.league_stage =
        studentForm.political_status === "共青团员" ||
        studentForm.political_status === "中共党员"
          ? "已是团员"
          : "未申请";
    }
    if (payload?.exit?.status === "pending") {
      for (const key of [
        "date_of_leaving",
        "leaving_type",
        "destination",
        "leaving_certificate_number",
        "reason_for_leaving"
      ])
        studentForm[key] = payload.exit[key];
    }
  } catch (error) {
    if (request === loadRequest)
      loadError.value = getHttpErrorMessage(error, "学生档案加载失败，请重试");
  } finally {
    if (request === loadRequest) loading.value = false;
  }
}

function goBack() {
  const back = String(route.meta.activePath || "") || "/students/list";
  router.push(back);
}

function goList(path: string) {
  router.push(path);
}

function requireFields(
  values: Record<string, any>,
  fields: Record<string, string>
) {
  const missing = missingRequiredFields(values, fields);
  if (!missing.length) return true;
  message(`请填写必填字段：${missing.join("、")}`, { type: "warning" });
  return false;
}

async function performSaveStudent() {
  if (!requireFields(studentForm, { student_name: "姓名", student_mobile_number: "手机号" })) return;
  if (
    classMajorOptions(studentForm.student_group).length > 1 &&
    !studentForm.major_id
  ) {
    message("该班有多个专业，请选择学生本人的专业", { type: "warning" });
    return;
  }
  const payload = { ...studentForm };
  for (const key of Object.keys(payload))
    if (key.startsWith("insurance_")) delete payload[key];
  await saveEduRow({ entity: "student", ...payload });
  delete studentForm.identity_no;
  message("学籍已保存", { type: "success" });
  load();
}

async function saveStudent() {
  if (saving.value) return;
  saving.value = true;
  try {
    await performSaveStudent();
  } catch (error: any) {
    message(error?.response?.data?.message || "学籍保存失败", {
      type: "error"
    });
  } finally {
    saving.value = false;
  }
}

async function performSaveExit() {
  if (!requireFields(studentForm, exitRequiredFields)) return;
  const choices = await exitStarter.value?.collect(student.value.org_id);
  if (choices == null) return;
  await applyStudentExit({
    starter_choices: choices,
    student_id: studentId.value,
    date_of_leaving: studentForm.date_of_leaving,
    leaving_type: studentForm.leaving_type,
    destination: studentForm.destination || null,
    leaving_certificate_number: studentForm.leaving_certificate_number || null,
    reason_for_leaving: studentForm.reason_for_leaving
  });
  message("离校申请已提交，审批任务已进入统一待办", { type: "success" });
  await load();
}

async function saveExit() {
  if (saving.value) return;
  saving.value = true;
  try {
    await performSaveExit();
  } catch (error: any) {
    message(
      error?.response?.data?.message || "提交失败，请填写离校日期、类型和原因",
      { type: "error" }
    );
  } finally {
    saving.value = false;
  }
}

function openDrawer(kind: DrawerKind, row?: Record<string, any>) {
  drawerKind.value = kind;
  guardianMode.value = "existing";
  pendingExamFiles.value = [];
  Object.keys(drawerForm).forEach(k => delete drawerForm[k]);
  Object.assign(
    drawerForm,
    row
      ? { ...row }
      : { student: studentId.value, org_id: student.value.org_id }
  );
  if (["certificate", "honor", "post", "skill", "employment", "guardian", "physicalExam"].includes(kind))
    drawerForm.can_use_in_portrait = row?.can_use_in_portrait ?? true;
  if (["followup", "employmentFollowup"].includes(kind) && !row) {
    drawerForm.follow_date = new Date().toISOString().slice(0, 10);
    drawerForm.method = "电话";
  }
  if (kind === "insurance" && !row) {
    let year = new Date().getFullYear();
    const used = new Set(
      (data.value.insuranceRecords || []).map(item => item.insurance_year)
    );
    while (used.has(year) && year < 2200) year++;
    Object.assign(drawerForm, {
      insurance_year: year,
      insurance_student: false,
      insurance_family: false,
      insurance_campus: false,
      insurance_remark: ""
    });
  }
  if (kind === "followup") drawerForm.exit_id = data.value.exit?.id;
  if (kind === "physicalExam") {
    if (!row) {
      drawerForm.exam_date = new Date().toISOString().slice(0, 10);
      drawerForm.attachments = [];
      drawerForm.conclusion = "合格";
      drawerForm.color_vision = "正常";
      drawerForm.hearing_left = "正常";
      drawerForm.hearing_right = "正常";
    } else {
      drawerForm.attachments = Array.isArray(row.attachments)
        ? [...row.attachments]
        : [];
    }
  }
  drawerVisible.value = true;
}

function examNumber(value: unknown) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function refreshExamBmi() {
  const height = examNumber(drawerForm.height_cm) || 0;
  const weight = examNumber(drawerForm.weight_kg) || 0;
  if (height > 0 && weight > 0) {
    const meters = height / 100;
    drawerForm.bmi = Number((weight / (meters * meters)).toFixed(2));
  } else {
    drawerForm.bmi = null;
  }
}

function onPickExamFile(file: UploadFile) {
  if (file.raw) pendingExamFiles.value.push(file.raw);
}

function removePendingExamFile(index: number) {
  pendingExamFiles.value.splice(index, 1);
}

function removeExamAttachment(index: number) {
  if (!Array.isArray(drawerForm.attachments)) return;
  drawerForm.attachments.splice(index, 1);
}

async function saveGuardian() {
  let guardianId = drawerForm.guardian;
  let guardianName = drawerForm.guardian_name;
  let accountNotice = "";
  if (!drawerForm.name && guardianMode.value === "new") {
    if (!hasPerms("guardian:create")) {
      message("缺少新增监护人权限，请选择已有监护人", { type: "warning" });
      return "";
    }
    const { data: created } = await saveEduRow({
      entity: "guardian",
      org_id: student.value.org_id,
      guardian_name: drawerForm.guardian_name,
      mobile: drawerForm.mobile,
      occupation: drawerForm.occupation,
      relation: drawerForm.relation
    });
    guardianId = created.name;
    guardianName = created.guardian_name;
    accountNotice = created.account_notice || "";
  } else if (guardianId && !guardianName) {
    guardianName =
      guardianOptions.value.find(o => o.value === guardianId)?.label || "";
  }
  if (drawerForm.guardian && drawerForm.name && hasPerms("guardian:update")) {
    const { data: updated } = await saveEduRow({
      entity: "guardian",
      name: drawerForm.guardian,
      guardian_name: drawerForm.guardian_name,
      mobile: drawerForm.mobile,
      occupation: drawerForm.occupation,
      relation: drawerForm.relation
    });
    accountNotice = updated.account_notice || accountNotice;
  }
  await saveEduRow({
    entity: "studentGuardian",
    name: drawerForm.name,
    org_id: student.value.org_id,
    student: studentId.value,
    guardian: guardianId,
    guardian_name: guardianName,
    can_use_in_portrait: drawerForm.can_use_in_portrait,
    relation: drawerForm.relation
  });
  return accountNotice;
}

async function performSaveDrawer() {
  const required: Record<string, string> = {
    ...(archiveRequiredFields[drawerKind.value] || {})
  };
  if (drawerKind.value === "guardian") {
    required.relation = "关系";
    if (!drawerForm.name && guardianMode.value === "existing")
      required.guardian = "监护人";
    else {
      required.guardian_name = "姓名";
      required.mobile = "手机";
    }
  }
  if (!requireFields(drawerForm, required)) return;
  let accountNotice = "";
  if (drawerKind.value === "guardian") {
    accountNotice = (await saveGuardian()) || "";
  } else if (drawerKind.value === "physicalExam") {
    if (!drawerForm.exam_date) {
      message("请填写体检日期", { type: "warning" });
      return;
    }
    // 附件先直传到文件中心（场景 physical_exam_attachment），体检记录只提交文件 ID
    const attachmentIds: string[] = (drawerForm.attachments || []).map(
      (item: any) => item.id
    );
    if (attachmentIds.length + pendingExamFiles.value.length > 3) {
      message("最多保存 3 个附件", { type: "warning" });
      return;
    }
    if (pendingExamFiles.value.some(file => file.size > 20 * 1024 * 1024)) {
      message("每个附件不能超过 20MB", { type: "warning" });
      return;
    }
    for (const file of pendingExamFiles.value) {
      attachmentIds.push(
        (await uploadFile(file, "physical_exam_attachment")).id
      );
    }
    const height = examNumber(drawerForm.height_cm);
    const weight = examNumber(drawerForm.weight_kg);
    const bmi =
      height && weight && height > 0 && weight > 0
        ? Number((weight / (height / 100) ** 2).toFixed(2))
        : examNumber(drawerForm.bmi);
    await saveEduRow({
      entity: "physicalExam",
      ...drawerForm,
      student: studentId.value,
      student_name: student.value.student_name,
      height_cm: height,
      weight_kg: weight,
      blood_pressure_systolic: examNumber(drawerForm.blood_pressure_systolic),
      blood_pressure_diastolic: examNumber(drawerForm.blood_pressure_diastolic),
      pulse: examNumber(drawerForm.pulse),
      bmi,
      attachments: undefined,
      attachment_ids: attachmentIds
    });
    pendingExamFiles.value = [];
  } else {
    const entityMap: Record<Exclude<DrawerKind, "physicalExam">, string> = {
      insurance: "studentInsurance",
      certificate: "studentCertificate",
      honor: "studentHonor",
      post: "studentPost",
      employment: "studentEmployment",
      guardian: "studentGuardian",
      followup: "studentFollowup",
      skill: "studentSkill",
      employmentFollowup: "studentEmploymentFollowup"
    };
    await saveEduRow({
      entity: entityMap[drawerKind.value],
      student: studentId.value,
      student_name: student.value.student_name,
      ...drawerForm
    });
  }
  message(accountNotice || "已保存", { type: "success" });
  drawerVisible.value = false;
  load();
}

async function saveDrawer() {
  if (saving.value) return;
  saving.value = true;
  try {
    await performSaveDrawer();
  } catch (error: any) {
    message(error?.response?.data?.message || "保存失败，请检查必填字段", {
      type: "error"
    });
  } finally {
    saving.value = false;
  }
}

function onDelete(entity: string, row: Record<string, any>) {
  const hint =
    (row.insurance_year ? `${row.insurance_year} 年保险` : "") ||
    row.title ||
    row.company ||
    row.guardian_name ||
    row.course ||
    (typeof row.content === "string" && row.content
      ? row.content.slice(0, 24)
      : "") ||
    row.name;
  ElMessageBox.confirm(`确认删除 ${hint}？`, "提示", {
    confirmButtonClass: "app-button-danger",
    type: "warning"
  }).then(
    async () => {
      await deleteEduRow({ entity, name: row.name });
      message("已删除", { type: "success" });
      load();
    }
  );
}

watch(studentId, load);
onMounted(load);
</script>

<template>
  <div v-loading="loading" class="edu-profile list-page">
    <el-result
      v-if="!loading && loadError"
      icon="error"
      title="学生档案加载失败"
      :sub-title="loadError"
    >
      <template #extra
        ><el-button data-action="neutral" @click="goBack">返回列表</el-button
        ><el-button data-action="primary" type="primary" @click="load">重试</el-button></template
      >
    </el-result>
    <el-empty v-else-if="!loading && !student.id" description="未找到该学生" />
    <template v-else>
      <div class="bg-bg_color rounded p-4 mb-4">
        <div class="student-profile-heading">
          <el-button data-action="neutral" :icon="useRenderIcon(ArrowLeft)" @click="goBack">
            返回列表
          </el-button>
          <el-avatar
            :key="student.avatar_url || student.id"
            :src="student.avatar_url || undefined"
            :size="56"
            class="student-profile-avatar"
            aria-hidden="true"
          >
            {{ initials(student.student_name) }}
          </el-avatar>
          <div class="min-w-0 flex-1">
            <div class="student-profile-name-row">
              <h2 class="text-xl font-semibold m-0">
                {{ student.student_name }}
              </h2>
              <span class="text-(--el-text-color-secondary)">{{
                student.student_no
              }}</span>
              <el-tag
                v-if="student.is_work_study === '是'"
                effect="plain"
                class="ml-0!"
                >勤工俭学</el-tag
              >
              <el-tag
                v-for="tag in data.tags || []"
                :key="tag"
                effect="plain"
                class="ml-0!"
              >
                {{ tag }}
              </el-tag>
            </div>
            <p class="mt-2 mb-0 text-(--el-text-color-secondary)">
              {{ student.major_name || "未设置专业" }} ·
              {{ student.cohort || "-" }}级 ·
              {{ student.student_group_name || "未分班" }}{{ student.gender ? ` · ${student.gender}` : "" }}
            </p>
          </div>
        </div>
      </div>

      <el-alert
        title="学业显示已发布成绩；离校须由各科室确认后完成。"
        type="info"
        :closable="false"
        class="mb-3"
      />
      <el-tabs v-model="activeTab" type="border-card">
        <el-tab-pane label="学籍" name="enrollment">
          <el-row :gutter="16">
            <el-col :span="24">
              <el-form label-width="96px" class="max-w-140">
                <el-form-item label="学号">
                  <el-input v-model="studentForm.student_no" disabled />
                </el-form-item>
                <el-form-item label="姓名" required>
                  <el-input v-model="studentForm.student_name" />
                </el-form-item>
                <el-form-item v-if="hasPerms('student:identity:manage')" label="身份证号">
                  <el-input
                    v-model="studentForm.identity_no"
                    maxlength="18"
                    autocomplete="off"
                    :placeholder="studentForm.identity_no_masked || '输入 18 位居民身份证号'"
                  />
                  <p v-if="studentForm.identity_no_masked" class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
                    更正时填写完整号码，留空保留原值。
                  </p>
                </el-form-item>
                <el-form-item label="全国学籍号">
                  <el-input v-model.trim="studentForm.registration_no" maxlength="64" />
                </el-form-item>
                <el-form-item label="性别">
                  <el-select v-model="studentForm.gender" class="w-full">
                    <el-option label="男" value="男" />
                    <el-option label="女" value="女" />
                  </el-select>
                </el-form-item>
                <el-form-item label="出生日期">
                  <el-date-picker
                    v-model="studentForm.date_of_birth"
                    value-format="YYYY-MM-DD"
                    class="w-full!"
                  />
                </el-form-item>
                <el-form-item label="民族">
                  <el-select v-model="studentForm.ethnicity_code" filterable clearable :value-on-clear="null" class="w-full">
                    <el-option
                      v-for="opt in optionsMap.ethnicity || []"
                      :key="opt.value"
                      :label="opt.label"
                      :value="opt.value"
                    />
                  </el-select>
                </el-form-item>
                <el-form-item label="籍贯">
                  <el-input v-model.trim="studentForm.native_place" maxlength="128" />
                </el-form-item>
                <el-form-item label="手机" required>
                  <el-input v-model="studentForm.student_mobile_number" />
                </el-form-item>
                <el-form-item label="班级">
                  <el-select
                    v-model="studentForm.student_group"
                    class="w-full"
                    @change="onStudentClassChange"
                  >
                    <el-option
                      v-for="opt in optionsMap.studentGroup || []"
                      :key="opt.value"
                      :label="opt.label"
                      :value="opt.value"
                    />
                  </el-select>
                </el-form-item>
                <el-form-item label="专业">
                  <el-select
                    v-model="studentForm.major_id"
                    filterable
                    clearable
                    class="w-full"
                    :placeholder="studentMajorPlaceholder"
                  >
                    <el-option
                      v-for="opt in studentMajorOptions"
                      :key="opt.value"
                      :label="opt.label"
                      :value="opt.value"
                    />
                  </el-select>
                </el-form-item>
                <el-form-item label="学籍状态">
                  <el-select
                    v-model="studentForm.enrollment_status"
                    class="w-full"
                  >
                    <el-option
                      v-for="opt in editableEnrollmentStatusOptions(
                        studentForm.enrollment_status,
                      )"
                      :key="opt.value"
                      :label="opt.label"
                      :value="opt.value"
                      :disabled="opt.disabled"
                    />
                  </el-select>
                  <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
                    仅支持在籍、毕业登记；休学、复学、转学、退学请通过学籍审批办理。在校人数只统计「在籍」。
                  </p>
                </el-form-item>
                <el-form-item label="勤工俭学">
                  <el-select v-model="studentForm.is_work_study" class="w-full">
                    <el-option label="是" value="是" />
                    <el-option label="否" value="否" />
                  </el-select>
                  <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
                    选「是」后，生成基本工资核算时同时计入本班在校人数和勤工俭学人数。
                  </p>
                </el-form-item>
                <el-form-item label="住宿类型">
                  <el-input
                    :model-value="studentForm.residence_type || '走读'"
                    disabled
                  />
                  <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
                    有在住床位为寄宿，否则为走读。调整入住请在住宿管理办理。
                  </p>
                </el-form-item>
                <el-form-item label="政治面貌">
                  <el-select
                    v-model="studentForm.political_status"
                    clearable
                    class="w-full"
                  >
                    <el-option label="群众" value="群众" />
                    <el-option label="共青团员" value="共青团员" />
                    <el-option label="中共党员" value="中共党员" />
                    <el-option label="其他" value="其他" />
                  </el-select>
                </el-form-item>
                <el-form-item label="入团时间">
                  <el-date-picker
                    v-model="studentForm.league_join_date"
                    value-format="YYYY-MM-DD"
                    class="w-full!"
                  />
                </el-form-item>
                <el-form-item label="招生老师">
                  <el-select
                    v-model="studentForm.admissions_teacher"
                    clearable
                    filterable
                    class="w-full"
                  >
                    <el-option
                      v-for="opt in optionsMap.admissionsTeacher ||
                      optionsMap.instructor ||
                      []"
                      :key="opt.value"
                      :label="opt.label"
                      :value="opt.value"
                    />
                  </el-select>
                </el-form-item>
                <el-form-item label="地址">
                  <el-input v-model="studentForm.address_line_1" />
                </el-form-item>
                <el-form-item>
                  <el-button
                    data-action="primary"
                    :disabled="!hasPerms('student:update')"
                    type="primary"
                    @click="saveStudent"
                    >保存</el-button
                  >
                </el-form-item>
              </el-form>
            </el-col>
          </el-row>
        </el-tab-pane>

        <el-tab-pane label="保险" name="insurance">
          <div class="flex-bc mb-3">
            <span class="text-sm text-(--el-text-color-secondary)"
              >按自然年度登记，保留历年记录</span
            >
            <div>
              <el-button @click="rosterChangesVisible = true">参保导入记录</el-button>
              <el-button
                data-list-action="create"
                type="primary"
                :disabled="!hasPerms('student:create')"
                @click="openDrawer('insurance')"
                >新增年度保险</el-button
              >
            </div>
          </div>
          <MasterDataChanges
            v-model="rosterChangesVisible"
            entity="studentInsuranceRoster"
            :record-id="studentId"
            title="参保导入记录"
          />
          <ReListTable
            list-compact
            list-key="index-0"
            list-local
            :list-refresh="load"
            :data="data.insuranceRecords || []"
            stripe
            row-key="id"
            empty-text="暂无保险登记"
          >
            <el-table-column prop="insurance_year" label="年度" width="100" />
            <el-table-column
              v-for="item in [
                { key: 'insurance_student', label: '学平险' },
                { key: 'insurance_family', label: '家责险' },
                { key: 'insurance_campus', label: '校责险' },
              ]"
              :key="item.key"
              :label="item.label"
              width="120"
            >
              <template #default="{ row }"
                ><el-tag
                  :type="row[item.key] ? 'success' : 'info'"
                  effect="plain"
                  >{{ row[item.key] ? "是" : "否" }}</el-tag
                ></template
              >
            </el-table-column>
            <el-table-column label="关联保单" min-width="360">
              <template #default="{ row }">
                <div v-for="policy in insurancePolicies(row)" :key="`${policy.id}-${policy.insurance_type_code}`">
                  {{ insuranceTypeLabels[policy.insurance_type_code] }} · {{ policy.insurer_name }} ·
                  <el-button v-if="hasPerms('student_insurance_policy:view')" link type="primary"
                    @click="router.push({ path: '/students/insurance-policies', query: { policy: policy.id } })">
                    {{ policy.policy_no }}
                  </el-button>
                  <span v-else>{{ policy.policy_no }}</span>
                  <div class="text-sm">
                    {{ formatTime(policy.effective_at) }} 至
                    {{ formatTime(policy.expiry_at) }}
                  </div>
                </div>
                <span v-if="!insurancePolicies(row).length">未关联</span>
              </template>
            </el-table-column>
            <el-table-column
              prop="insurance_remark"
              label="备注"
              min-width="240"
            />
            <el-table-column label="操作" width="150" fixed="right"
              ><template #default="{ row }">
                <el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  :disabled="!hasPerms('student:update')"
                  @click="openDrawer('insurance', row)"
                  >编辑</el-button
                >
                <el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  :disabled="!hasPerms('student:delete')"
                  @click="onDelete('studentInsurance', row)"
                  >删除</el-button
                >
              </template></el-table-column
            >
          </ReListTable>

          <h3 class="mt-5 mb-3 text-base font-medium">自愿放弃记录</h3>
          <div class="erp-list-panel">
            <el-table :data="data.insuranceWaivers || []" row-key="id" empty-text="暂无自愿放弃记录">
              <el-table-column prop="insurance_year" label="保险年度" width="110" />
              <el-table-column label="险种" width="120">
                <template #default="{ row }">{{ insuranceTypeLabels[(row as StudentInsuranceWaiver).insurance_type_code] }}</template>
              </el-table-column>
              <el-table-column label="状态" min-width="140">
                <template #default="{ row }">
                  <el-tag type="info" effect="plain">已确认不购买</el-tag>
                  <el-tag v-if="hasPolicyForWaiver(row as StudentInsuranceWaiver)" class="ml-2" type="warning" effect="plain">需核对</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="guardian_name" label="确认人" min-width="110" />
              <el-table-column prop="confirmed_at" label="确认时间" width="180" />
              <el-table-column label="操作" width="100">
                <template #default="{ row }">
                  <el-button link type="primary" @click="openWaiver(row as StudentInsuranceWaiver)">查看详情</el-button>
                </template>
              </el-table-column>
            </el-table>
          </div>

          <el-dialog v-model="waiverDialogVisible" title="自愿放弃保险详情" width="min(580px, 94vw)" append-to-body>
            <el-descriptions v-if="selectedWaiver" :column="2" border>
              <el-descriptions-item label="保险年度">{{ selectedWaiver.insurance_year }}</el-descriptions-item>
              <el-descriptions-item label="险种">{{ insuranceTypeLabels[selectedWaiver.insurance_type_code] }}</el-descriptions-item>
              <el-descriptions-item label="确认人">{{ selectedWaiver.guardian_name }}</el-descriptions-item>
              <el-descriptions-item label="确认身份">监护人</el-descriptions-item>
              <el-descriptions-item label="确认时间" :span="2">{{ selectedWaiver.confirmed_at }}</el-descriptions-item>
              <el-descriptions-item label="声明原文" :span="2">{{ selectedWaiver.statement }}</el-descriptions-item>
            </el-descriptions>
            <footer class="erp-form-actions">
              <div class="erp-form-actions__primary"><el-button @click="waiverDialogVisible = false">关闭</el-button></div>
            </footer>
          </el-dialog>
        </el-tab-pane>

        <el-tab-pane label="监护人" name="guardians">
          <div class="mb-3 flex items-center justify-end gap-2">
            <el-button data-action="view" @click="goList('/students/guardians')">
              监护人名册
            </el-button>
            <el-button
              data-action="edit"
              type="primary"
              :disabled="!hasPerms('student_guardian:create')"
              @click="openDrawer('guardian')"
            >
              关联监护人
            </el-button>
          </div>
          <ReListTable
            list-compact
            list-key="index-1"
            list-local
            :list-refresh="load"
            :data="data.guardians || []"
            stripe
            row-key="name"
          >
            <el-table-column
              prop="guardian_name"
              label="姓名"
              min-width="120"
            />
            <el-table-column prop="relation" label="关系" width="90" />
            <el-table-column prop="mobile" label="手机" min-width="130" />
            <el-table-column prop="occupation" label="职业" min-width="120" />
            <el-table-column label="操作" width="168" fixed="right">
              <template #default="{ row }">
                <div class="flex flex-nowrap items-center">
                  <el-button
                    data-list-action="edit"
                    link
                    type="primary"
                    :disabled="!hasPerms('student_guardian:update')"
                    @click="openDrawer('guardian', row)"
                  >
                    编辑
                  </el-button>
                  <el-button
                    data-action="danger"
                    link
                    type="danger"
                    class="ml-2!"
                    :disabled="!hasPerms('student_guardian:delete')"
                    @click="onDelete('studentGuardian', row)"
                  >
                    解除关联
                  </el-button>
                </div>
              </template>
            </el-table-column>
          </ReListTable>
        </el-tab-pane>

        <el-tab-pane label="学业" name="academics">
          <div class="flex-bc mb-3">
            <span />
            <el-button
              data-action="view"
              v-if="hasPerms('education:grade:view')"
              link
              type="primary"
              :icon="useRenderIcon(Link)"
              @click="goList('/education/exam-grades')"
            >
              查看全部成绩
            </el-button>
          </div>
          <ReListTable
            list-compact
            list-key="index-2"
            list-local
            :list-refresh="load"
            :data="data.grades || []"
            stripe
            row-key="name"
          >
            <el-table-column prop="course" label="课程" min-width="160" />
            <el-table-column
              prop="assessment_group"
              label="考试"
              min-width="160"
            />
            <el-table-column prop="total_score" label="得分" width="120">
              <template #default="{ row }">
                {{ row.total_score }}/{{ row.maximum_score }}
              </template>
            </el-table-column>
            <el-table-column prop="grade" label="等级" width="90" />
          </ReListTable>
        </el-tab-pane>

        <el-tab-pane label="考勤请假" name="behavior">
          <div class="flex-bc mb-3">
            <h3 class="text-base m-0">考勤</h3>
            <div>
              <el-button
                data-action="neutral"
                link
                type="primary"
                @click="goList('/students/attendance/sessions')"
              >
                全部考勤
              </el-button>
              <el-button
                data-action="neutral"
                link
                type="primary"
                @click="goList('/students/leave/applications')"
              >
                全部请假
              </el-button>
            </div>
          </div>
          <ReListTable
            list-compact
            list-key="index-3"
            list-local
            :list-refresh="load"
            :data="data.attendance || []"
            stripe
            row-key="name"
            class="mb-4"
          >
            <el-table-column prop="date" label="日期" width="120" />
            <el-table-column
              prop="student_group"
              label="班级"
              min-width="140"
            />
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="tagType(row.status)" effect="plain">{{
                  row.status
                }}</el-tag>
              </template>
            </el-table-column>
          </ReListTable>
          <h3 class="text-base mt-4 mb-3">请假</h3>
          <ReListTable
            list-compact
            list-key="index-4"
            list-local
            :list-refresh="load"
            :data="data.leaves || []"
            stripe
            row-key="name"
          >
            <el-table-column prop="from_date" label="开始" min-width="165" />
            <el-table-column prop="to_date" label="结束" min-width="165" />
            <el-table-column prop="reason" label="事由" min-width="200" />
            <el-table-column prop="status" label="状态" width="100" />
          </ReListTable>
        </el-tab-pane>

        <el-tab-pane label="证书技能" name="certificates">
          <div class="flex-bc mb-3">
            <span />
            <el-button
              data-list-action="create"
              type="primary"
              :icon="useRenderIcon(AddFill)"
              :disabled="!hasPerms('student:create')"
              @click="openDrawer('certificate')"
            >
              新增证书
            </el-button>
          </div>
          <ReListTable
            list-compact
            list-key="index-5"
            list-local
            :list-refresh="load"
            :data="data.certificates || []"
            stripe
            row-key="name"
          >
            <el-table-column prop="title" label="名称" min-width="180" />
            <el-table-column prop="category" label="类别" width="110" />
            <el-table-column prop="level" label="等级" width="100" />
            <el-table-column
              prop="certificate_no"
              label="证书编号"
              min-width="140"
            />
            <el-table-column prop="expiry_date" label="有效期至" width="120" />
            <el-table-column prop="issuer" label="发证机关" min-width="140" />
            <el-table-column prop="issue_date" label="获证日期" width="120" />
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="tagType(row.status)" effect="plain">{{
                  row.status
                }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="140" fixed="right">
              <template #default="{ row }">
                <el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  :icon="useRenderIcon(EditPen)"
                  :disabled="!hasPerms('student:update')"
                  @click="openDrawer('certificate', row)"
                >
                  编辑
                </el-button>
                <el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  :icon="useRenderIcon(Delete)"
                  :disabled="!hasPerms('student:delete')"
                  @click="onDelete('studentCertificate', row)"
                >
                  删除
                </el-button>
              </template>
            </el-table-column>
          </ReListTable>
          <div class="flex-bc mt-5 mb-3">
            <h3 class="text-base m-0">技能评定</h3>
            <el-button
              data-list-action="create"
              type="primary"
              :disabled="!hasPerms('student:create')"
              @click="openDrawer('skill')"
              >新增技能评定</el-button
            >
          </div>
          <ReListTable
            list-compact
            list-key="index-6"
            list-local
            :list-refresh="load"
            :data="data.skills || []"
            row-key="name"
            stripe
          >
            <el-table-column prop="title" label="技能" min-width="160" />
            <el-table-column prop="level" label="评定等级" width="120" />
            <el-table-column
              prop="assessment_date"
              label="评定日期"
              width="120"
            />
            <el-table-column prop="assessor" label="评定人" width="120" />
            <el-table-column prop="note" label="备注" min-width="180" />
            <el-table-column label="操作" width="130"
              ><template #default="{ row }"
                ><el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  :disabled="!hasPerms('student:update')"
                  @click="openDrawer('skill', row)"
                  >编辑</el-button
                ><el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  :disabled="!hasPerms('student:delete')"
                  @click="onDelete('studentSkill', row)"
                  >删除</el-button
                ></template
              ></el-table-column
            >
          </ReListTable>
        </el-tab-pane>

        <el-tab-pane label="荣誉职位" name="conduct">
          <h3 class="text-base m-0 mb-3">违纪</h3>
          <ReListTable
            list-compact
            list-key="index-7"
            list-local
            :list-refresh="load"
            :data="data.disciplines || []"
            stripe
            row-key="name"
          >
            <el-table-column prop="date" label="日期" width="120" />
            <el-table-column prop="title" label="事件" min-width="180" />
            <el-table-column prop="level" label="类别" width="120" />
            <el-table-column prop="status" label="状态" width="110">
              <template #default="{ row }">
                <el-tag :type="tagType(row.status)" effect="plain">{{
                  row.status
                }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="note" label="说明" min-width="200" />
          </ReListTable>

          <div class="flex-bc mt-5 mb-3">
            <h3 class="text-base m-0">荣誉</h3>
            <el-button
              data-list-action="create"
              type="primary"
              :disabled="!hasPerms('student:create')"
              @click="openDrawer('honor')"
              >新增荣誉</el-button
            >
          </div>
          <ReListTable
            list-compact
            list-key="index-8"
            list-local
            :list-refresh="load"
            :data="data.honors || []"
            stripe
            row-key="name"
          >
            <el-table-column prop="title" label="名称" min-width="180" />
            <el-table-column prop="honor_level" label="级别" width="120" />
            <el-table-column prop="issuer" label="颁发单位" min-width="140" />
            <el-table-column prop="awarded_date" label="颁发日期" width="120" />
            <el-table-column prop="note" label="备注" min-width="160" />
            <el-table-column label="操作" width="140" fixed="right">
              <template #default="{ row }">
                <el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  :disabled="!hasPerms('student:update')"
                  @click="openDrawer('honor', row)"
                  >编辑</el-button
                >
                <el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  :disabled="!hasPerms('student:delete')"
                  @click="onDelete('studentHonor', row)"
                  >删除</el-button
                >
              </template>
            </el-table-column>
          </ReListTable>

          <div class="flex-bc mt-5 mb-3">
            <h3 class="text-base m-0">职位</h3>
            <el-button
              data-list-action="create"
              type="primary"
              :disabled="!hasPerms('student:create')"
              @click="openDrawer('post')"
              >新增职位</el-button
            >
          </div>
          <ReListTable
            list-compact
            list-key="index-9"
            list-local
            :list-refresh="load"
            :data="data.posts || []"
            stripe
            row-key="name"
          >
            <el-table-column prop="title" label="职务" min-width="140" />
            <el-table-column prop="post_kind" label="范围" width="140">
              <template #default="{ row }">
                {{
                  row.post_kind === "department" ? "学校部门职位" : "班级职位"
                }}
              </template>
            </el-table-column>
            <el-table-column prop="org_name" label="所属" min-width="140" />
            <el-table-column prop="valid_from" label="开始" width="120" />
            <el-table-column prop="valid_to" label="结束" width="120" />
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="tagType(postStatus(row))" effect="plain">{{
                  postStatus(row)
                }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="note" label="备注" min-width="160" />
            <el-table-column label="操作" width="140" fixed="right">
              <template #default="{ row }">
                <el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  :disabled="!hasPerms('student:update')"
                  @click="openDrawer('post', row)"
                  >编辑</el-button
                >
                <el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  :disabled="!hasPerms('student:delete')"
                  @click="onDelete('studentPost', row)"
                  >删除</el-button
                >
              </template>
            </el-table-column>
          </ReListTable>
        </el-tab-pane>

        <el-tab-pane v-if="canViewFees" label="缴费欠费" name="fees">
          <div class="flex-bc mb-3">
            <span />
            <el-button
              data-action="primary"
              v-if="
                unpaidFees.length && hasPerms('notification_center:fee_remind')
              "
              type="primary"
              @click="openRemind"
            >
              提醒
            </el-button>
          </div>
          <ReListTable
            list-compact
            list-key="index-10"
            list-local
            :list-refresh="load"
            :data="data.fees || []"
            stripe
            row-key="name"
          >
            <el-table-column prop="bill_no" label="账单号" min-width="150" />
            <el-table-column prop="currency_code" label="币种" width="75" />
            <el-table-column prop="grand_total" label="应收" width="120"
              ><template #default="{ row }">{{
                formatMoney(row.grand_total)
              }}</template></el-table-column
            >
            <el-table-column prop="adjusted_amount" label="减免" width="120"
              ><template #default="{ row }">{{
                formatMoney(row.adjusted_amount)
              }}</template></el-table-column
            >
            <el-table-column prop="paid_amount" label="实收" width="120"
              ><template #default="{ row }">{{
                formatMoney(row.paid_amount)
              }}</template></el-table-column
            >
            <el-table-column prop="item_name" label="项目" min-width="140">
              <template #default="{ row }">{{
                row.item_name || "学费"
              }}</template>
            </el-table-column>
            <el-table-column prop="outstanding_amount" label="应缴" width="120">
              <template #default="{ row }">{{
                formatMoney(row.outstanding_amount)
              }}</template>
            </el-table-column>
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <el-tag
                  :type="tagType(feePaid(row) ? '已缴' : '未缴')"
                  effect="plain"
                >
                  {{ feePaid(row) ? "已缴" : "未缴" }}
                </el-tag>
              </template>
            </el-table-column>
          </ReListTable>
          <el-dialog
            v-model="remindVisible"
            title="欠费提醒"
            width="520px"
            destroy-on-close
            @opened="selectAllRemind"
          >
            <ReListTable
              list-key="index-11"
              :list-controls="false"
              :list-refresh="load"
              ref="remindTableRef"
              :data="unpaidFees"
              row-key="name"
              @selection-change="(rows) => (remindSelection = rows)"
            >
              <el-table-column type="selection" width="48" />
              <el-table-column prop="item_name" label="项目" min-width="160">
                <template #default="{ row }">{{
                  row.item_name || "学费"
                }}</template>
              </el-table-column>
              <el-table-column label="应缴" width="120">
                <template #default="{ row }">{{
                  formatMoney(feeAmount(row))
                }}</template>
              </el-table-column>
            </ReListTable>
            <template #footer>
              <el-button data-action="neutral" @click="remindVisible = false">取消</el-button>
              <el-button
                data-action="primary"
                :loading="reminding"
                :disabled="!remindSelection.length"
                @click="submitRemind('self')"
              >
                提醒本人
              </el-button>
              <el-button
                data-action="primary"
                type="primary"
                :loading="reminding"
                :disabled="!remindSelection.length"
                @click="submitRemind('all')"
              >
                提醒全部
              </el-button>
            </template>
          </el-dialog>
        </el-tab-pane>

        <el-tab-pane label="体检" name="physicalExam">
          <div class="flex-bc mb-3">
            <span />
            <el-button
              data-list-action="create"
              type="primary"
              :icon="useRenderIcon(AddFill)"
              :disabled="!hasPerms('student:create')"
              @click="openDrawer('physicalExam')"
            >
              新增体检
            </el-button>
          </div>
          <ReListTable
            list-compact
            list-key="index-12"
            list-local
            :list-refresh="load"
            :data="data.physicalExams || []"
            stripe
            row-key="name"
          >
            <el-table-column prop="exam_date" label="体检日期" width="120" />
            <el-table-column prop="exam_no" label="报告编号" min-width="120" />
            <el-table-column
              prop="hospital_name"
              label="体检机构"
              min-width="140"
            />
            <el-table-column prop="height_cm" label="身高/体重" width="120">
              <template #default="{ row }">
                {{ row.height_cm || "-" }} / {{ row.weight_kg || "-" }}
              </template>
            </el-table-column>
            <el-table-column prop="bmi" label="BMI" width="80" />
            <el-table-column prop="conclusion" label="结论" width="90">
              <template #default="{ row }">
                <el-tag
                  :type="
                    row.conclusion === '合格'
                      ? 'success'
                      : row.conclusion === '复查'
                        ? 'warning'
                        : 'danger'
                  "
                  effect="plain"
                >
                  {{ row.conclusion || "-" }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="attachments" label="附件" width="80">
              <template #default="{ row }">
                {{ (row.attachments || []).length }}
              </template>
            </el-table-column>
            <el-table-column label="操作" width="150" fixed="right">
              <template #default="{ row }">
                <el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  :icon="useRenderIcon(EditPen)"
                  :disabled="!hasPerms('student:update')"
                  @click="openDrawer('physicalExam', row)"
                >
                  编辑
                </el-button>
                <el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  :icon="useRenderIcon(Delete)"
                  :disabled="!hasPerms('student:delete')"
                  @click="onDelete('physicalExam', row)"
                >
                  删除
                </el-button>
              </template>
            </el-table-column>
          </ReListTable>
        </el-tab-pane>

        <el-tab-pane label="就业" name="employment">
          <div class="flex-bc mb-3">
            <span />
            <el-button
              data-list-action="create"
              type="primary"
              :icon="useRenderIcon(AddFill)"
              :disabled="!hasPerms('student:create')"
              @click="openDrawer('employment')"
            >
              新增登记
            </el-button>
          </div>
          <ReListTable
            list-compact
            list-key="index-13"
            list-local
            :list-refresh="load"
            :data="data.employment || []"
            stripe
            row-key="name"
          >
            <el-table-column prop="type" label="类型" width="90" />
            <el-table-column prop="company" label="单位" min-width="160" />
            <el-table-column prop="position" label="岗位" min-width="140" />
            <el-table-column prop="start_date" label="开始" width="120" />
            <el-table-column prop="end_date" label="结束" width="120" />
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="tagType(row.status)" effect="plain">{{
                  row.status
                }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="140" fixed="right">
              <template #default="{ row }">
                <el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  :icon="useRenderIcon(EditPen)"
                  :disabled="!hasPerms('student:update')"
                  @click="openDrawer('employment', row)"
                >
                  编辑
                </el-button>
                <el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  :icon="useRenderIcon(Delete)"
                  :disabled="!hasPerms('student:delete')"
                  @click="onDelete('studentEmployment', row)"
                >
                  删除
                </el-button>
              </template>
            </el-table-column>
          </ReListTable>
          <div class="flex-bc mt-5 mb-3">
            <h3 class="text-base m-0">就业回访</h3>
            <el-button
              data-list-action="create"
              type="primary"
              :disabled="
                !hasPerms('student:create') || !(data.employment || []).length
              "
              @click="openDrawer('employmentFollowup')"
              >新增就业回访</el-button
            >
          </div>
          <ReListTable
            list-compact
            list-key="index-14"
            list-local
            :list-refresh="load"
            :data="data.employmentFollowups || []"
            row-key="name"
            stripe
          >
            <el-table-column prop="follow_date" label="回访日期" width="120" />
            <el-table-column
              prop="employment_id"
              label="关联去向"
              min-width="160"
              ><template #default="{ row }">{{
                data.employment?.find((item) => item.id === row.employment_id)
                  ?.company || "-"
              }}</template></el-table-column
            >
            <el-table-column prop="method" label="方式" width="100" />
            <el-table-column prop="visitor" label="回访人" width="120" />
            <el-table-column prop="content" label="内容" min-width="240" />
            <el-table-column label="操作" width="130"
              ><template #default="{ row }"
                ><el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  :disabled="!hasPerms('student:update')"
                  @click="openDrawer('employmentFollowup', row)"
                  >编辑</el-button
                ><el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  :disabled="!hasPerms('student:delete')"
                  @click="onDelete('studentEmploymentFollowup', row)"
                  >删除</el-button
                ></template
              ></el-table-column
            >
          </ReListTable>
        </el-tab-pane>

        <el-tab-pane label="离校" name="exit" class="student-exit-page">
          <StudentExitApproval
            v-if="data.exit"
            :record="data.exit"
            :student-id="studentId"
            @changed="load"
          />
          <template v-if="!hasLeft && data.exit?.status !== 'pending'">
            <el-form label-width="108px" class="max-w-140">
              <el-form-item label="离校日期" required>
                <el-date-picker
                  v-model="studentForm.date_of_leaving"
                  value-format="YYYY-MM-DD"
                  class="w-full!"
                />
              </el-form-item>
              <el-form-item label="离校类型" required>
                <el-select v-model="studentForm.leaving_type" class="w-full">
                  <el-option label="毕业" value="毕业" />

                  <el-option label="退学" value="退学" />
                  <el-option label="转学" value="转学" />
                </el-select>
              </el-form-item>
              <el-form-item label="去向">
                <el-select v-model="studentForm.destination" class="w-full">
                  <el-option label="就业" value="就业" />
                  <el-option label="升学" value="升学" />
                  <el-option label="待业" value="待业" />
                  <el-option label="参军" value="参军" />
                  <el-option label="其他" value="其他" />
                </el-select>
              </el-form-item>
              <el-form-item label="毕业证号">
                <el-input v-model="studentForm.leaving_certificate_number" />
              </el-form-item>
              <el-form-item label="离校原因" required>
                <el-input
                  v-model="studentForm.reason_for_leaving"
                  type="textarea"
                  :rows="3"
                />
              </el-form-item>
              <el-form-item>
                <el-button
                  data-action="primary"
                  type="primary"
                  :disabled="!hasPerms('student:update')"
                  @click="saveExit"
                  >提交离校申请</el-button
                >
              </el-form-item>
            </el-form>
          </template>
          <template v-else-if="hasLeft">
            <el-descriptions :column="2" border class="mb-4">
              <el-descriptions-item label="离校日期">{{
                student.date_of_leaving
              }}</el-descriptions-item>
              <el-descriptions-item label="离校类型">{{
                student.leaving_type
              }}</el-descriptions-item>
              <el-descriptions-item label="去向">{{
                student.destination || "-"
              }}</el-descriptions-item>
              <el-descriptions-item label="毕业证号">{{
                student.leaving_certificate_number || "-"
              }}</el-descriptions-item>
              <el-descriptions-item label="离校原因" :span="2">{{
                student.reason_for_leaving
              }}</el-descriptions-item>
            </el-descriptions>
            <div class="flex-bc mb-3">
              <span />
              <el-button
                data-list-action="create"
                type="primary"
                :icon="useRenderIcon(AddFill)"
                :disabled="!hasPerms('student:create')"
                @click="openDrawer('followup')"
              >
                新增回访
              </el-button>
            </div>
            <ReListTable
              list-compact
              list-key="index-15"
              list-local
              :list-refresh="load"
              :data="data.followups || []"
              stripe
              row-key="name"
            >
              <el-table-column prop="follow_date" label="时间" width="120" />
              <el-table-column
                prop="content"
                label="内容"
                min-width="320"
                show-overflow-tooltip
              />
              <el-table-column prop="method" label="方式" width="90" />
              <el-table-column prop="visitor" label="回访人" width="100" />
              <el-table-column label="操作" width="140" fixed="right">
                <template #default="{ row }">
                  <el-button
                    data-list-action="edit"
                    link
                    type="primary"
                    :icon="useRenderIcon(EditPen)"
                    :disabled="!hasPerms('student:update')"
                    @click="openDrawer('followup', row)"
                  >
                    编辑
                  </el-button>
                  <el-button
                    data-list-action="delete"
                    link
                    type="danger"
                    :icon="useRenderIcon(Delete)"
                    :disabled="!hasPerms('student:delete')"
                    @click="onDelete('studentFollowup', row)"
                  >
                    删除
                  </el-button>
                </template>
              </el-table-column>
            </ReListTable>
          </template>
          <template v-if="data.exit?.actions?.length">
            <h3 class="text-base mt-4 mb-3">办理记录</h3>
            <ReListTable
              list-compact
              list-key="index-16"
              list-local
              :list-refresh="load"
              :data="data.exit.actions"
              row-key="id"
            >
              <el-table-column prop="created_at" label="时间" min-width="180" />
              <el-table-column prop="event" label="动作" width="120"
                ><template #default="{ row }">{{
                  {
                    apply: "提交申请",
                    confirm: "确认通过",
                    blocked: "未通过",
                    complete: "完成离校",
                    cancel: "撤销申请",
                    update: "修改申请",
                    workflow_started: "发起审批",
                    workflow_task_completed: "节点通过",
                    workflow_completed: "审批通过",
                    workflow_rejected: "审批驳回",
                    workflow_cancelled: "审批撤回",
                  }[row.event]
                }}</template></el-table-column
              >
              <el-table-column
                prop="department_name"
                label="科室"
                width="120"
              />
              <el-table-column prop="actor_name" label="办理人" width="110" />
              <el-table-column prop="note" label="意见" min-width="200" />
            </ReListTable>
          </template>
        </el-tab-pane>
      </el-tabs>
    </template>

    <WorkflowStarterSelector ref="exitStarter" business-type="student_exit" />
    <el-drawer
      v-model="drawerVisible"
      :title="drawerTitle"
      :size="
        drawerKind === 'followup' || drawerKind === 'physicalExam'
          ? '640px'
          : '480px'
      "
    >
      <el-form v-if="drawerKind === 'insurance'" label-width="96px">
        <el-form-item label="保险年度" required
          ><el-input-number
            v-model="drawerForm.insurance_year"
            :min="2000"
            :max="2200"
            :precision="0"
        /></el-form-item>
        <el-form-item label="学平险"
          ><el-switch
            v-model="drawerForm.insurance_student"
            active-text="是"
            inactive-text="否"
        /></el-form-item>
        <el-form-item label="家责险"
          ><el-switch
            v-model="drawerForm.insurance_family"
            active-text="是"
            inactive-text="否"
        /></el-form-item>
        <el-form-item label="校责险"
          ><el-switch
            v-model="drawerForm.insurance_campus"
            active-text="是"
            inactive-text="否"
        /></el-form-item>
        <el-form-item label="备注"
          ><el-input
            v-model="drawerForm.insurance_remark"
            type="textarea"
            maxlength="500"
            show-word-limit
        /></el-form-item>
      </el-form>
      <el-form v-else-if="drawerKind === 'certificate'" label-width="96px">
        <el-form-item label="名称" required>
          <el-input v-model="drawerForm.title" />
        </el-form-item>
        <el-form-item label="类别" required>
          <el-select v-model="drawerForm.category" class="w-full">
            <el-option label="技能证书" value="技能证书" />
            <el-option label="职业资格" value="职业资格" />
            <el-option label="大赛成果" value="大赛成果" />
          </el-select>
        </el-form-item>
        <el-form-item label="等级">
          <el-input v-model="drawerForm.level" />
        </el-form-item>
        <el-form-item label="发证机关">
          <el-input v-model="drawerForm.issuer" />
        </el-form-item>
        <el-form-item label="获证日期" required>
          <el-date-picker
            v-model="drawerForm.issue_date"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="状态" required>
          <el-select v-model="drawerForm.status" class="w-full">
            <el-option label="有效" value="有效" />
            <el-option label="培训中" value="培训中" />
            <el-option label="过期" value="过期" />
          </el-select>
        </el-form-item>
        <el-form-item label="证书编号"
          ><el-input v-model="drawerForm.certificate_no" maxlength="128"
        /></el-form-item>
        <el-form-item label="有效期至"
          ><el-date-picker
            v-model="drawerForm.expiry_date"
            value-format="YYYY-MM-DD"
        /></el-form-item>
      </el-form>
      <el-form v-else-if="drawerKind === 'honor'" label-width="96px">
        <el-form-item label="名称" required>
          <el-input v-model="drawerForm.title" maxlength="128" />
        </el-form-item>
        <el-form-item label="级别">
          <el-input v-model="drawerForm.honor_level" maxlength="64" />
        </el-form-item>
        <el-form-item label="颁发单位">
          <el-input v-model="drawerForm.issuer" maxlength="128" />
        </el-form-item>
        <el-form-item label="颁发日期" required>
          <el-date-picker
            v-model="drawerForm.awarded_date"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="备注">
          <el-input
            v-model="drawerForm.note"
            type="textarea"
            maxlength="1000"
          />
        </el-form-item>
      </el-form>
      <el-form v-else-if="drawerKind === 'post'" label-width="96px">
        <el-form-item label="职位范围" required>
          <el-select v-model="drawerForm.post_kind" class="w-full">
            <el-option label="班级职位" value="class" />
            <el-option label="学校部门职位" value="department" />
          </el-select>
        </el-form-item>
        <el-form-item label="职务名称" required>
          <el-input v-model="drawerForm.title" maxlength="128" />
        </el-form-item>
        <el-form-item label="所属" required>
          <el-input
            v-model="drawerForm.org_name"
            maxlength="128"
            placeholder="班级或部门名称"
          />
        </el-form-item>
        <el-form-item label="开始日期" required>
          <el-date-picker
            v-model="drawerForm.valid_from"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="结束日期">
          <el-date-picker
            v-model="drawerForm.valid_to"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="备注">
          <el-input
            v-model="drawerForm.note"
            type="textarea"
            maxlength="1000"
          />
        </el-form-item>
      </el-form>
      <el-form v-else-if="drawerKind === 'skill'" label-width="96px">
        <el-form-item label="技能名称" required
          ><el-input v-model="drawerForm.title" maxlength="128"
        /></el-form-item>
        <el-form-item label="评定等级" required
          ><el-input v-model="drawerForm.level" maxlength="64"
        /></el-form-item>
        <el-form-item label="评定日期" required
          ><el-date-picker
            v-model="drawerForm.assessment_date"
            value-format="YYYY-MM-DD"
        /></el-form-item>
        <el-form-item label="评定人"
          ><el-input v-model="drawerForm.assessor" maxlength="128"
        /></el-form-item>
        <el-form-item label="备注"
          ><el-input v-model="drawerForm.note" type="textarea" maxlength="1000"
        /></el-form-item>
      </el-form>
      <el-form v-else-if="drawerKind === 'employment'" label-width="96px">
        <el-form-item label="类型" required>
          <el-select v-model="drawerForm.type" class="w-full">
            <el-option label="实习" value="实习" />
            <el-option label="就业" value="就业" />
            <el-option label="升学" value="升学" />
            <el-option label="意向" value="意向" />
          </el-select>
        </el-form-item>
        <el-form-item label="单位" required>
          <el-input v-model="drawerForm.company" />
        </el-form-item>
        <el-form-item label="岗位">
          <el-input v-model="drawerForm.position" />
        </el-form-item>
        <el-form-item label="开始" required>
          <el-date-picker
            v-model="drawerForm.start_date"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="结束">
          <el-date-picker
            v-model="drawerForm.end_date"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="状态" required>
          <el-select v-model="drawerForm.status" class="w-full">
            <el-option label="在岗" value="在岗" />
            <el-option label="实习中" value="实习中" />
            <el-option label="跟踪中" value="跟踪中" />
            <el-option label="未就业" value="未就业" />
            <el-option label="已结束" value="已结束" />
          </el-select>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="drawerForm.note" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <el-form v-else-if="drawerKind === 'guardian'" label-width="96px">
        <el-form-item v-if="!drawerForm.name" label="方式">
          <el-radio-group v-model="guardianMode" class="guardian-mode">
            <el-radio-button label="existing">关联已有</el-radio-button>
            <el-radio-button
              :disabled="!hasPerms('guardian:create')"
              label="new"
              >新建监护人</el-radio-button
            >
          </el-radio-group>
        </el-form-item>
        <el-form-item
          v-if="!drawerForm.name && guardianMode === 'existing'"
          label="监护人"
          required
        >
          <el-select
            v-model="drawerForm.guardian"
            filterable
            clearable
            class="w-full"
            placeholder="选择监护人"
          >
            <el-option
              v-for="opt in guardianOptions"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
        </el-form-item>
        <template v-if="drawerForm.name || guardianMode === 'new'">
          <el-form-item label="姓名" required>
            <el-input
              v-model="drawerForm.guardian_name"
              :disabled="!!drawerForm.name && !hasPerms('guardian:update')"
            />
          </el-form-item>
          <el-form-item label="手机" required>
            <el-input
              v-model="drawerForm.mobile"
              placeholder="用于开通家长登录账号"
              :disabled="!!drawerForm.name && !hasPerms('guardian:update')"
            />
            <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
              保存后开通家长账号。首次登录后请修改初始密码。
            </p>
          </el-form-item>
          <el-form-item label="职业">
            <el-input
              v-model="drawerForm.occupation"
              :disabled="!!drawerForm.name && !hasPerms('guardian:update')"
            />
          </el-form-item>
        </template>
        <el-form-item label="关系" required>
          <el-select v-model="drawerForm.relation" class="w-full">
            <el-option label="父亲" value="父亲" />
            <el-option label="母亲" value="母亲" />
            <el-option label="其他" value="其他" />
          </el-select>
        </el-form-item>
      </el-form>
      <el-form
        v-else-if="
          drawerKind === 'followup' || drawerKind === 'employmentFollowup'
        "
        label-width="96px"
      >
        <el-form-item
          v-if="drawerKind === 'employmentFollowup'"
          label="关联去向"
          required
          ><el-select v-model="drawerForm.employment_id"
            ><el-option
              v-for="item in data.employment || []"
              :key="item.id"
              :value="item.id"
              :label="item.type + ' · ' + item.company" /></el-select
        ></el-form-item>
        <el-form-item label="时间" required>
          <el-date-picker
            v-model="drawerForm.follow_date"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="方式" required>
          <el-select v-model="drawerForm.method" class="w-full">
            <el-option label="电话" value="电话" />
            <el-option label="问卷" value="问卷" />
            <el-option label="微信" value="微信" />
            <el-option label="实地" value="实地" />
          </el-select>
        </el-form-item>
        <el-form-item label="回访人">
          <el-input v-model="drawerForm.visitor" />
        </el-form-item>
        <el-form-item label="内容" required>
          <el-input
            v-model="drawerForm.content"
            type="textarea"
            :rows="8"
            placeholder="由回访人自行总结。例如：该生当年毕业，电话回访。现于市第一人民医院护理岗实习，适应良好，执业资格备考中。"
          />
        </el-form-item>
      </el-form>
      <el-form v-else-if="drawerKind === 'physicalExam'" label-width="108px">
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="体检日期" required>
              <el-date-picker
                v-model="drawerForm.exam_date"
                value-format="YYYY-MM-DD"
                class="w-full!"
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="报告编号">
              <el-input v-model="drawerForm.exam_no" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="体检机构">
              <el-input v-model="drawerForm.hospital_name" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="结论" required>
              <el-select v-model="drawerForm.conclusion" class="w-full">
                <el-option label="合格" value="合格" />
                <el-option label="复查" value="复查" />
                <el-option label="不合格" value="不合格" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="身高cm">
              <el-input
                v-model="drawerForm.height_cm"
                placeholder="如 172"
                @input="refreshExamBmi"
              />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="体重kg">
              <el-input
                v-model="drawerForm.weight_kg"
                placeholder="如 62.5"
                @input="refreshExamBmi"
              />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="BMI">
              <el-input v-model="drawerForm.bmi" disabled />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="收缩压">
              <el-input
                v-model="drawerForm.blood_pressure_systolic"
                placeholder="如 118"
              />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="舒张压">
              <el-input
                v-model="drawerForm.blood_pressure_diastolic"
                placeholder="如 74"
              />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="脉搏">
              <el-input v-model="drawerForm.pulse" placeholder="如 76" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="左眼视力">
              <el-input v-model="drawerForm.left_vision" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="右眼视力">
              <el-input v-model="drawerForm.right_vision" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="左眼矫正">
              <el-input v-model="drawerForm.left_corrected_vision" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="右眼矫正">
              <el-input v-model="drawerForm.right_corrected_vision" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="色觉">
              <el-select v-model="drawerForm.color_vision" class="w-full">
                <el-option label="正常" value="正常" />
                <el-option label="色弱" value="色弱" />
                <el-option label="色盲" value="色盲" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="听力左/右">
              <div class="flex gap-2 w-full">
                <el-select v-model="drawerForm.hearing_left" class="flex-1">
                  <el-option label="正常" value="正常" />
                  <el-option label="异常" value="异常" />
                </el-select>
                <el-select v-model="drawerForm.hearing_right" class="flex-1">
                  <el-option label="正常" value="正常" />
                  <el-option label="异常" value="异常" />
                </el-select>
              </div>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="口腔">
              <el-input v-model="drawerForm.dental" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="内科">
              <el-input v-model="drawerForm.internal_medicine" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="外科">
              <el-input v-model="drawerForm.surgery" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="胸部X光">
              <el-input v-model="drawerForm.chest_xray" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="肝功能">
              <el-input v-model="drawerForm.liver_function" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="其他检查">
              <el-input
                v-model="drawerForm.other_findings"
                type="textarea"
                :rows="2"
              />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="医生建议">
              <el-input
                v-model="drawerForm.doctor_advice"
                type="textarea"
                :rows="2"
              />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="附件">
              <el-upload
                :auto-upload="false"
                :show-file-list="false"
                accept=".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx"
                :on-change="onPickExamFile"
              >
                <el-button data-action="neutral">选择文件</el-button>
              </el-upload>
              <ul class="m-0 mt-2 p-0 list-none space-y-1">
                <li
                  v-for="(file, index) in pendingExamFiles"
                  :key="`p-${index}`"
                  class="flex items-center gap-2 text-sm"
                >
                  <span>{{ file.name }}</span>
                  <el-button
                    data-list-action="delete"
                    link
                    type="danger"
                    @click="removePendingExamFile(index)"
                    >移除</el-button
                  >
                </li>
                <li
                  v-for="(item, index) in drawerForm.attachments || []"
                  :key="item.name || index"
                  class="flex items-center gap-2 text-sm"
                >
                  <a :href="item.url" target="_blank" rel="noopener">{{
                    item.file_name
                  }}</a>
                  <el-button
                    data-list-action="delete"
                    link
                    type="danger"
                    @click="removeExamAttachment(Number(index))"
                    >删除</el-button
                  >
                </li>
              </ul>
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
      <el-form v-if="['certificate', 'honor', 'post', 'skill', 'employment', 'guardian', 'physicalExam'].includes(drawerKind)" label-width="108px">
        <el-form-item label="画像"><el-checkbox v-model="drawerForm.can_use_in_portrait">纳入学生画像</el-checkbox></el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="drawerVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" @click="saveDrawer"
          >保存</el-button
        >
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.student-profile-heading {
  display: flex;
  align-items: center;
  gap: 16px;
}

.student-profile-name-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.student-profile-avatar {
  display: grid;
  flex: 0 0 56px;
  width: 56px;
  height: 56px;
  place-items: center;
  border-radius: 50%;
  background: var(--el-color-primary);
  color: #fff;
  font-size: 20px;
}

.student-exit-page {
  padding: 12px 4px;
}
.guardian-mode {
  display: flex;
  width: 100%;
}

.guardian-mode :deep(.el-radio-button) {
  flex: 1;
}

.guardian-mode :deep(.el-radio-button__inner) {
  width: 100%;
}
</style>
