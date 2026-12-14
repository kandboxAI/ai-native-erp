import { isFinanceDemoEntity, financeDemoList, financeDemoSave, financeDemoDelete, financeDemoOptions } from "./eduFinanceDemo";
import {
  foundationRow,
  foundationPayload,
  foundationOptions,
  studentFoundationEntities,
} from "./eduStudentFoundation";
import {
  createFeeItem,
  createFeeStandard,
  getFeeBills,
  getFeeItems,
  getFeeOptions,
  getFeePayments,
  getFeeStandards,
  getFeeTermPlans,
  getRefunds,
  registerFeePayment,
  updateFeeItem,
  updateFeeStandard,
} from "./educationFee";
import { http } from "@/utils/http";
import { applyLocalListQuery } from "@/utils/listState";
import type { FileItem } from "@/api/systemFile";

/**
 * multipart 上传配置：请求头里不能带 `Content-Type: application/json`。
 *
 * `utils/http` 的默认头是 `application/json`，而 axios 在 `transformRequest` 里对
 * FormData 的处理是「若 Content-Type 含 application/json，就把 FormData 序列化成 JSON」
 * （axios 1.x `defaults/index.js`）⇒ 文件传不上去，后端只会报「请填写必填字段：entity、file」。
 * 删掉该头，交给浏览器自己带上带 boundary 的 `multipart/form-data`。
 */
const multipartConfig = {
  timeout: 0,
  transformRequest: [
    (data: unknown, headers: Record<string, unknown>) => {
      if (typeof FormData !== "undefined" && data instanceof FormData) {
        delete headers["Content-Type"];
      }
      return data;
    },
  ],
};

export type PageResult<T = any> = {
  success?: boolean;
  code?: number;
  data: {
    list: T[];
    total: number;
    page: number;
    page_size?: number;
    pageSize?: number;
  };
};

export type DataResult<T = any> = {
  success?: boolean;
  code?: number;
  data: T;
};

export type AdmissionFeePackageItem = {
  fee_item_id: string;
  fee_item_no: string;
  fee_item_name: string;
  item_type_code: string;
  fee_standard_id: string;
  standard_name: string;
  standard_unit_price: string;
  unit_price: string;
  reduction_applied: string;
  selected_by_default: boolean;
};

export type AdmissionFeePackage = {
  items: AdmissionFeePackageItem[];
  total_amount: string;
  valid_on: string;
};

/** 招生申请：按专业/届匹配默认入学缴费包，供新建时勾选。 */
export const getAdmissionFeePackage = (params: {
  org_id?: string | null;
  major_id: string;
  cohort: number | string;
  residence_type_code?: string | null;
  applied_at?: string | null;
  requested_tuition_reduction?: number | string | null;
}) =>
  http.request<DataResult<AdmissionFeePackage>>(
    "get",
    "/api/admission_application/fee-package",
    { params }
  );

export type EducationImportResult = {
  entity: string;
  rows: number;
  created: number;
  updated: number;
  failed: number;
  skipped?: number;
  accounts_created?: number;
  accounts_linked?: number;
  accounts_existing?: number;
  account_results?: { row: number; teacher_no: string; full_name: string; status: string; login_mobile?: string; initial_password?: string }[];
  errors: { row: number; field?: string; message: string }[];
};

/** 已接入后端 /api/education 的基础数据实体（其余实体仍走 web/mock） */
export const realEducationEntities = new Set([
  "studentApplicant",
  "studentAdmission",
  "admissionsTeacher",
  "student",
  "guardian",
  "studentGuardian",
  "physicalExam",
  "studentInsurance",
  "studentCertificate",
  "studentHonor",
  "studentPost",
  "studentSkill",
  "studentEmployment",
  "studentEmploymentFollowup",
  "studentFollowup",
  "academicYear",
  "studentMajor",
  "term",
  "timeSlot",
  "major",
  "teacher",
  "course",
  "teacherCourse",
  "room",
  "class",
  "classMajor",
  "classHeadTeacher",
  "teacherScheduleProfile",
  "courseOffering",
  "offeringTeacher",
  "teacherUnavailable",
  "schedulingRule",
  // 教师坐班（需求 10 / P1-3）：坐班规则与门禁点位走通用 CRUD，打卡/汇总/预警走 /api/education/duty/*
  "dutyRule",
  "accessPoint",
]);

export type EducationPageCapabilities = {
  entities: Record<
    string,
    {
      status_code: "ready" | "unbound";
      permission_prefix?: string;
      actions: string[];
      can_import: boolean;
      message?: string;
    }
  >;
  aliases: Record<string, string>;
};

export const isRealEducationEntity = (entity: string) =>
  realEducationEntities.has(entity) || studentFoundationEntities.has(entity) || isFinanceDemoEntity(entity);

/** 能力由当前后端注册表和登录身份决定，不在浏览器持久化。 */
export const exportEducationBaseData = (data: Record<string, unknown>) => {
  const entity = String(data.entity);
  if (isFinanceDemoEntity(entity)) return financeDemoList(data, true);
  const payload = studentFoundationEntities.has(entity)
    ? foundationPayload(data, "list")
    : data;
  return http.request<
    DataResult<{
      list: Record<string, unknown>[];
      total: number;
      format?: string;
      headers?: string[];
    }>
  >("post", "/api/education/export", { data: payload });
};

export const getEducationCapabilities = () =>
  http.request<DataResult<EducationPageCapabilities>>(
    "get",
    "/api/education/capabilities",
  );

/**
 * 已接入真实后端的财务实体（复用通用列表页 `views/education/list/index.vue`）。
 *
 * - `fees` → `/api/education/fee/bills`（学费单，需求 85）
 * - `paymentRecord` → `/api/education/fee/payments`（收款记录，需求 87）
 * - `feeCategory` → `/api/ar/fee-items`（收费项目，L2 引擎 + 教育行业字典取值）
 * - `feeStructure` → `/api/education/fee/standards`（收费标准 + 教育适用范围）
 */
export const feeBackedEntities = new Set([
  "fees",
  "paymentRecord",
  "feeCategory",
  "feeStructure",
  "feeSchedule",
  // 需求 86：退费记录 → `/api/ar/refunds`
  "refundRecord",
]);

export const isFeeBackedEntity = (entity: string) =>
  feeBackedEntities.has(entity);

/** 账单状态中文标签 → 字典 `ar_bill_status` 取值（学费单筛选用）。 */
const BILL_STATUS_CODES: Record<string, string> = {
  未缴: "unpaid",
  未缴纳: "unpaid",
  部分缴纳: "partially_paid",
  已缴: "paid",
  已缴清: "paid",
  已免除: "waived",
  已退费: "refunded",
  已作废: "voided",
};

/** 退费状态中文标签 → 字典 `ar_refund_status` 取值（退费记录筛选用）。 */
const REFUND_STATUS_CODES: Record<string, string> = {
  待审批: "pending_approval",
  已批准: "approved",
  已退款: "refunded",
  已驳回: "rejected",
  已作废: "rejected",
};

/** 字典 `ar_refund_status` → 中文（列表展示用，后端只回 code）。 */
const REFUND_STATUS_LABELS: Record<string, string> = {
  pending_approval: "待退款",
  approved: "已批准",
  refunded: "已退款",
  rejected: "已作废",
};

/** 字典 `ar_pay_method` → 中文（收款/退款方式共用）。 */
const PAY_METHOD_LABELS: Record<string, string> = {
  wechat: "微信",
  alipay: "支付宝",
  bank_transfer: "银行转账",
  cash: "现金",
  pos: "刷卡",
};

/** `fees` / `paymentRecord` 列表：走真实接口并统一成通用列表页的数据形状。 */
const feeBackedList = async (data: Record<string, any>) => {
  const entity = String(data.entity);
  const pageSize = data.pageSize || data.page_size || 10;
  const filters = Object.fromEntries(
    Object.entries(data).filter(
      ([key, value]) =>
        !["entity", "page", "pageSize", "page_size"].includes(key) &&
        value !== "" &&
        value !== undefined &&
        value !== null,
    ),
  );
  /** 关键字框独立成参：学生 / 项目 / 班级不再与它抢同一个后端字段。 */
  const keyword = String(filters.keyword ?? "").trim() || undefined;
  if (entity === "fees") {
    // 班级 / 学期 / 专业只认 id：传班级名会被后端忽略（表现为「筛选无效」）。
    const res = await getFeeBills({
      page: data.page || 1,
      page_size: pageSize,
      keyword,
      status_code: !Array.isArray(filters.status) && filters.status
        ? BILL_STATUS_CODES[String(filters.status)] || String(filters.status)
        : undefined,
      status_codes: Array.isArray(filters.status) && filters.status.length
        ? filters.status.map(value => BILL_STATUS_CODES[String(value)] || String(value)).join(",")
        : undefined,
      is_dashboard_scope: filters.is_dashboard_scope || undefined,
      only_deferred: filters.only_deferred === true || filters.only_deferred === "true" || undefined,
      term_id: filters.term_id,
      class_id: filters.class_id,
      major_id: filters.major_id,
      only_arrears:
        filters.only_arrears === true || filters.only_arrears === "true"
          ? true
          : undefined,
    });
    return {
      ...res,
      data: {
        ...res.data,
        list: (res.data.items || []).map((row) => ({
          ...row,
          // 通用列表页按 `program` 显示专业、按 `student` 跳转学生档案
          program: row.major_name || null,
          student: row.student_id || null,
        })),
        total: res.data.total,
      },
    };
  }
  if (entity === "paymentRecord") {
    const res = await getFeePayments({
      page: data.page || 1,
      page_size: pageSize,
      keyword,
      pay_method_code: filters.mode || undefined,
      // 截止日按当天 23:59:59 收口，否则当天到账的记录查不出来
      paid_at_start: filters.paid_at_start || undefined,
      paid_at_end: filters.paid_at_end
        ? `${filters.paid_at_end} 23:59:59`
        : undefined,
    });
    return {
      ...res,
      data: { ...res.data, list: res.data.items, total: res.data.total },
    };
  }
  if (entity === "feeCategory") {
    const active = filters.is_active;
    const res = await getFeeItems({
      page: data.page || 1,
      page_size: pageSize,
      keyword,
      item_type_code: filters.item_type_code || undefined,
      is_active:
        active === undefined || active === ""
          ? undefined
          : active === true || active === "true",
    });
    return {
      ...res,
      data: { ...res.data, list: res.data.items, total: res.data.total },
    };
  }
  // 需求 86：退费记录 → `/api/ar/refunds`
  if (entity === "refundRecord") {
    const res = await getRefunds({
      page: data.page || 1,
      page_size: pageSize,
      keyword,
      status_code: filters.status
        ? REFUND_STATUS_CODES[String(filters.status)] || String(filters.status)
        : undefined,
      account_id: filters.account_id,
      payment_id: filters.payment_id,
      refunded_at_start: filters.refunded_at_start,
      refunded_at_end: filters.refunded_at_end ? `${filters.refunded_at_end} 23:59:59.999999` : undefined,
    });
    return {
      ...res,
      data: {
        ...res.data,
        list: (res.data.items || []).map((row) => ({
          ...row,
          // 通用列表页拿 `name` 当标题；状态/方式后端只给 code，这里转中文
          name: row.refund_no,
          status: REFUND_STATUS_LABELS[row.status_code] || row.status_code,
          refund_method_label:
            PAY_METHOD_LABELS[row.refund_method_code] ||
            row.refund_method_code ||
            "原路退回",
        })),
        total: res.data.total,
      },
    };
  }
  // feeSchedule → 收费计划：`/fee/term-plans` 不接受查询参数且一次返回全部学期，
  // 学期 / 状态 / 关键字只能在前端本地过滤后再自行切片分页。
  if (entity === "feeSchedule") {
    const res = await getFeeTermPlans();
    const word = String(filters.keyword ?? "").trim();
    const rows = (res.data.items || []).filter((row) => {
      if (word && !String(row.term_name ?? "").includes(word)) return false;
      if (
        filters.term_name &&
        !String(row.term_name ?? "").includes(String(filters.term_name))
      )
        return false;
      if (filters.status && row.status !== filters.status) return false;
      return true;
    });
    const page = data.page || 1;
    return {
      ...res,
      data: {
        ...res.data,
        list: applyLocalListQuery({ method: "get", url: "/api/education/fee/term-plans", data: { entity } }, rows, ["term_name", "status", "due_date"]).slice((page - 1) * pageSize, page * pageSize),
        total: rows.length,
      },
    };
  }
  const res = await getFeeStandards({
    page: data.page || 1,
    page_size: pageSize,
    keyword,
    fee_item_id: filters.fee_item_id,
    item_type_code: filters.item_type_code,
    billing_cycle_code: filters.billing_cycle_code,
    scope_type_key: filters.scope_type_key,
  });
  return {
    ...res,
    data: { ...res.data, list: res.data.items, total: res.data.total },
  };
};

/** 学费单 / 收款记录的筛选选项：通用选项 + 学费引擎的学期、专业、收费项目。 */
const feeBackedOptions = async () => {
  const merged: Record<string, any[]> = {};
  try {
    const { data } = await http.request<DataResult<Record<string, any[]>>>(
      "get",
      "/api/education/options",
    );
    if (data?.student) merged.student = data.student;
  } catch {
    /* 财务角色可能没有 student:list，忽略 */
  }
  try {
    const { data } = await getFeeOptions();
    merged.program = (data.majors || []).map((item) => ({
      label: item.label,
      value: item.label,
    }));
    // `major` 走专业 id：学费单筛选要的是 `major_id`，不能传专业名
    merged.major = (data.majors || []).map((item) => ({
      label: item.label,
      value: item.value,
    }));
    merged.term = (data.terms || []).map((item) => ({
      label: item.is_current ? `${item.label}（当前）` : item.label,
      value: item.value,
    }));
    merged.feeItem = (data.fee_items || []).map((item) => ({
      label: item.label,
      value: item.value,
    }));
    merged.class = (data.classes || []).map((item) => ({
      label: item.label,
      value: item.value,
    }));
  } catch {
    /* 无 education:fee:view 时忽略 */
  }
  return merged;
};

const educationUrl = (entity: string, action: string) =>
  `/api/education/${action}`;

export const getEduList = async (data: Record<string, any>) => {
  const entity = String(data.entity);
  if (isFinanceDemoEntity(entity)) return financeDemoList(data);
  if (isFeeBackedEntity(entity)) {
    return feeBackedList(data);
  }
  if (entity === "studentApplicant" || entity === "studentAdmission") {
    const { entity: _entity, pageSize, ...params } = data;
    const prefix =
      entity === "studentApplicant"
        ? "admission_application"
        : "admission_campaign";
    const res = await http.request<
      DataResult<{ items: any[]; total: number; page: number }>
    >("get", `/api/${prefix}/list`, {
      params: { ...params, page_size: pageSize || data.page_size || 10 },
    });
    return { ...res, data: { ...res.data, list: res.data.items } };
  }
  if (entity === "admissionsTeacher") {
    const { entity: _entity, pageSize, ...params } = data;
    const res = await http.request<
      DataResult<{
        items: any[];
        total: number;
        page: number;
        page_size: number;
      }>
    >("get", "/api/admission_teacher/list", {
      params: { ...params, page_size: pageSize || data.page_size || 10 },
    });
    return { ...res, data: { ...res.data, list: res.data.items } };
  }
  const res = await http.request<PageResult>(
    "post",
    educationUrl(entity, "list"),
    {
      data: studentFoundationEntities.has(entity)
        ? foundationPayload(data, "list")
        : data,
    },
  );
  if (studentFoundationEntities.has(entity))
    res.data.list = res.data.list.map((row) => foundationRow(entity, row));
  return res;
};

export const getEducationRoomDetail = (id: string) =>
  http.request<DataResult>("get", "/api/education/detail", {
    params: { entity: "room", id }
  });

type KnowledgeConfiguration = {
  enabled: boolean;
  knowledge_base_id: string | null;
  bases: { id: string; name: string; is_review_exempt: boolean }[];
};
export const getEducationKnowledgeConfiguration = (entity: "class" | "course", id: string) =>
  http.request<DataResult<KnowledgeConfiguration>>(
    "get", `/api/education/${entity === "class" ? "classes" : "courses"}/${id}/knowledge`
  );

export const saveEduRow = async (data: Record<string, any>) => {
  const entity = String(data.entity);
  if (isFinanceDemoEntity(entity)) return financeDemoSave(data);
  if (entity === "paymentRecord") {
    // 需求 87：登记缴费走后端学费引擎（仅 ar_payment:manage 可调用）。
    return registerFeePayment({
      student_id: String(data.student_id || data.student || ""),
      amount: Number(data.amount),
      pay_method_code: String(data.mode || "cash"),
      paid_at: data.payment_date || null,
      payer_name: data.payer_name || null,
      channel_trade_no: data.reference || null,
      auto_allocate: true,
    });
  }
  if (entity === "feeCategory") {
    const payload = {
      item_no: data.item_no || undefined,
      item_name: data.item_name,
      item_type_code: data.item_type_code || "other",
      is_refundable: Boolean(data.is_refundable),
      is_deposit: Boolean(data.is_deposit),
      is_active: data.is_active ?? true,
    };
    return data.id ? updateFeeItem(data.id, payload) : createFeeItem(payload);
  }
  if (entity === "feeStructure") {
    const payload = {
      org_id: data.org_id || undefined,
      fee_item_id: data.fee_item_id || undefined,
      grade_level: data.grade_level || null,
      cohort: data.cohort || null,
      class_ids: Array.isArray(data.class_ids) ? data.class_ids : [],
      student_ids: data.scope_type_key === "student" && data.student_id ? [data.student_id] : [],
      scope_type_key: data.scope_type_key || "all",
      treatment_group_id: data.treatment_group_id || null,
      priority: Number(data.priority || 0),
      item_type_code: data.item_type_code,
      is_refundable: data.is_refundable ?? undefined,
      standard_name: data.standard_name,
      price_model_code: data.price_model_code || "flat",
      unit_price: Number(data.unit_price || 0),
      currency_code: data.currency_code || "CNY",
      billing_cycle_code: data.billing_cycle_code || "term",
      valid_from: data.valid_from,
      valid_to: data.valid_to || null,
      major_ids: Array.isArray(data.major_ids)
        ? data.major_ids.filter(Boolean)
        : []
    };
    return data.id
      ? updateFeeStandard(data.id, payload)
      : createFeeStandard(payload);
  }
  if (entity === "studentApplicant" || entity === "studentAdmission") {
    const application = entity === "studentApplicant";
    const keys = application
      ? [
          "org_id",
          "full_name",
          "identity_no",
          "guardian_name",
          "guardian_mobile",
          "recruitment_source",
          ...(data.id && data.can_edit_progress !== false && ["interested", "awaiting_payment"].includes(data.enrollment_progress_code) ? ["enrollment_progress_code"] : []),
          "gender_code",
          "mobile",
          "email",
          "major_id",
          "campaign_id",
          "teacher_id",
          "term_id",
          "cohort",
          "applied_at",
          "residence_type_code",
          "category_code",
          "requested_tuition_reduction"
        ]
      : [
          "org_id",
          "academic_year_id",
          "campaign_name",
          "start_date",
          "end_date",
          "status_code",
          "introduction",
          "quotas",
        ];
    const payload = Object.fromEntries(
      keys
        .filter((key) => data[key] !== undefined)
        .map((key) => [key, data[key] === "" ? null : data[key]]),
    );
    if (data.id) {
      payload.expected_updated_at = data.updated_at;
    }
    if (!application)
      payload.quotas = (data.quotas || []).map((q: any) => ({
        major_id: q.major_id,
        quota: q.quota,
      }));
    const prefix = application ? "admission_application" : "admission_campaign";
    return http.request<DataResult>(
      data.id ? "put" : "post",
      `/api/${prefix}/${data.id ? `update/${data.id}` : "create"}`,
      { data: payload },
    );
  }
  if (entity === "admissionsTeacher") {
    const payload = Object.fromEntries(
      [
        "org_id",
        "teacher_no",
        "full_name",
        "employment_type_code",
        "responsible_area",
        "mobile",
        "is_active",
      ]
        .filter((key) => data[key] !== undefined && data[key] !== "")
        .map((key) => [key, data[key]]),
    );
    // 空手机号必须发送 null，允许主动清空。
    if (data.mobile === "") payload.mobile = null;
    if (data.responsible_area === "") payload.responsible_area = null;
    return http.request<DataResult>(
      data.id ? "put" : "post",
      data.id
        ? `/api/admission_teacher/update/${data.id}`
        : "/api/admission_teacher/create",
      { data: payload },
    );
  }
  let payload = studentFoundationEntities.has(entity)
    ? foundationPayload(data, "save")
    : data;
  if (data.can_use_in_portrait !== undefined) payload = { ...payload, can_use_in_portrait: data.can_use_in_portrait };
  if (
    entity === "studentGuardian" &&
    data.student &&
    !payload.student_party_id
  ) {
    const profile = await getStudentProfile(data.student);
    payload = { ...payload, student_party_id: profile.data.student.party_id };
  }
  const knowledgeTimeout = ["class", "course"].includes(entity) && data.create_knowledge_base
    ? { timeout: entity === "course" && data.id ? 0 : 120000 }
    : {};
  const res = await http.request<DataResult>(
    "post",
    educationUrl(entity, "save"),
    { data: payload, ...knowledgeTimeout },
  );
  if (studentFoundationEntities.has(entity))
    res.data = foundationRow(entity, res.data);
  return res;
};

export const deleteEduRow = (data: Record<string, any>) => {
  const entity = String(data.entity);
  if (entity === "feeStructure") return http.request<DataResult>("delete", `/api/education/fee/standards/${data.id}`);
  if (isFinanceDemoEntity(entity)) return financeDemoDelete(data);
  if (entity === "studentApplicant" || entity === "studentAdmission") {
    const prefix =
      entity === "studentApplicant"
        ? "admission_application"
        : "admission_campaign";
    return http.request<DataResult>(
      "delete",
      `/api/${prefix}/delete/${data.id}`,
      { params: { expected_updated_at: data.updated_at } },
    );
  }
  if (entity === "admissionsTeacher")
    return http.request<DataResult>(
      "delete",
      `/api/admission_teacher/delete/${data.id}`,
    );
  return http.request<DataResult>("post", educationUrl(entity, "delete"), {
    data: studentFoundationEntities.has(entity)
      ? foundationPayload(data, "delete")
      : data,
  });
};

export async function getEduOptions(entity = "") {
  if (isFinanceDemoEntity(entity)) return financeDemoOptions(entity);
  if (isFeeBackedEntity(entity)) {
    return {
      code: 200,
      message: "ok",
      data: await feeBackedOptions(),
    } as DataResult<Record<string, any[]>>;
  }
  if (entity === "studentApplicant" || entity === "studentAdmission") {
    const prefix =
      entity === "studentApplicant"
        ? "admission_application"
        : "admission_campaign";
    return http.request<DataResult<Record<string, any[]>>>(
      "get",
      `/api/${prefix}/options`,
    );
  }
  if (entity === "admissionsTeacher")
    return http.request<DataResult<Record<string, any[]>>>(
      "get",
      "/api/admission_teacher/options",
    );
  const res = await http.request<DataResult<Record<string, any[]>>>(
    "get",
    "/api/education/options",
  );
  if (studentFoundationEntities.has(entity))
    res.data = foundationOptions(res.data);
  return res;
}

export const downloadEducationImportTemplate = (entity: string) =>
  http.request<Blob>("get", "/api/education/import/template", {
    params: { entity },
    responseType: "blob",
  });

export type LeagueFeeReminderResult = {
  member_count: number;
  recipient_count: number;
  unmatched_names: string[];
};

export type LeagueProgressCode = "rejected" | "interview_pending" | "interview_completed" | "application_submitted" | "volunteer_pending" | "volunteer_submitted" | "volunteer_received" | "joined";

const leagueDraftPath = (studentId: string, kind: "application" | "volunteer") =>
  `/api/education/league/drafts/${encodeURIComponent(studentId)}/${kind}`;

export const getLeagueDraft = (studentId: string, kind: "application" | "volunteer") =>
  http.request<DataResult<{ content: string | null }>>("get", leagueDraftPath(studentId, kind));

export const saveLeagueDraft = (studentId: string, kind: "application" | "volunteer", content: string) =>
  http.request<DataResult<{ content: string }>>("put", leagueDraftPath(studentId, kind), { data: { content } });

export const generateLeagueDraft = (studentId: string, kind: "application" | "volunteer") =>
  http.request<DataResult<{ content: string; portrait_version: number }>>("post", `${leagueDraftPath(studentId, kind)}/generate`, { timeout: 150000 });

export const getLeagueProgress = () =>
  http.request<DataResult<Record<string, LeagueProgressCode | "application_approving">>>("get", "/api/education/league/progress");

export const getLeagueMaterials = (studentId: string) =>
  http.request<DataResult<{ application_text: string | null; has_volunteer_registration: boolean;
    interview_log_id: string | null; attachments: { id: string; file_name: string; url: string }[] }>>(
    "get", `/api/education/league/materials/${encodeURIComponent(studentId)}`,
  );

export const advanceLeagueProgress = (student_ids: string[], status_code: LeagueProgressCode, join_date?: string) =>
  http.request<DataResult<{ updated_count: number }>>("post", "/api/education/league/progress", {
    data: { student_ids, status_code, join_date }
  });

export type LeagueFeeSetting = { month: number; day: number; monthly_fee: number | string; notice_title?: string; notice_content?: string };
export const getLeagueFeeSettings = () =>
  http.request<DataResult<LeagueFeeSetting>>("get", "/api/education/league/fee-settings");
export const saveLeagueFeeSettings = (data: LeagueFeeSetting) =>
  http.request<DataResult<LeagueFeeSetting>>("put", "/api/education/league/fee-settings", { data });

export const remindLeagueFees = (data: { title: string; content: string; stages: string[] }) =>
  http.request<DataResult<LeagueFeeReminderResult>>(
    "post",
    "/api/education/league/notice",
    { data },
  );

export const importEducationData = (
  entity: string,
  file: File,
  allowUpdateExisting: boolean,
  orgId?: string,
  insuranceTypeCodes: InsuranceTypeCode[] = [],
) => {
  const data = new FormData();
  data.append("entity", entity);
  data.append("allow_update_existing", String(allowUpdateExisting));
  data.append("file", file);
  if (orgId) data.append("org_id", orgId);
  insuranceTypeCodes.forEach(code => data.append("insurance_type_codes", code));
  return http.request<DataResult<EducationImportResult>>(
    "post",
    "/api/education/import",
    { data, ...multipartConfig },
  );
};

export const insuranceTypeLabels = {
  student: "学平险",
  family: "家责险",
  campus: "校责险"
} as const;
export type InsuranceTypeCode = keyof typeof insuranceTypeLabels;
export type InsurancePolicyInput = {
  org_id: string;
  insurer_name: string;
  policy_no: string;
  type_codes: InsuranceTypeCode[];
  effective_at: string;
  expiry_at: string;
  remark: string | null;
  attachment_ids: string[];
};
export type InsurancePolicy = Omit<InsurancePolicyInput, "attachment_ids"> & {
  id: string;
  org_name: string;
  attachment_count: number;
  student_count: number;
};
export type StudentInsurancePolicy = Pick<
  InsurancePolicy, "id" | "insurer_name" | "policy_no" | "effective_at" | "expiry_at"
> & { insurance_type_code: InsuranceTypeCode };
export type StudentInsuranceWaiver = {
  id: string;
  insurance_year: number;
  insurance_type_code: InsuranceTypeCode;
  guardian_name: string;
  confirmed_at: string;
  statement: string;
};
export type InsurancePolicyDetail = Omit<InsurancePolicy, "org_name" | "attachment_count" | "student_count"> & {
  attachments: FileItem[];
};
export type InsurancePolicyStudent = {
  student_id: string;
  student_no: string;
  student_name: string | null;
  class_name: string | null;
  coverage: { insurance_year: number; type_codes: InsuranceTypeCode[] }[];
};
export type InsuranceRosterResult = {
  rows: number;
  matched: number;
  changed: number;
  skipped: number;
  matched_students: (Pick<InsurancePolicyStudent, "student_no" | "student_name" | "class_name"> & { row: number })[];
  errors: { row: number; message: string }[];
};
const policiesPath = "/api/education/insurance-policies";
export type InsurancePurchaseNotice = {
  id: string;
  insurance_year: number;
  insurance_type_name: string;
  class_name: string;
  closes_at: string;
  purchase_instructions: string;
  is_open: boolean;
};
export type InsurancePurchaseWaiver = {
  student_id: string;
  student_no: string;
  student_name: string | null;
  guardian_name: string;
  confirmed_at: string;
  statement: string;
};
const purchaseNoticesPath = `${policiesPath}/purchase-notices`;
type NoticePage = { page: number; page_size: number };
export const listInsurancePurchaseNotices = (params: NoticePage) =>
  http.request<DataResult<{ list: InsurancePurchaseNotice[]; total: number }>>("get", purchaseNoticesPath, { params });
export const insurancePurchaseNoticeOptions = () =>
  http.request<DataResult<{ id: string; class_name: string; org_name: string }[]>>("get", `${purchaseNoticesPath}/options`);
export const publishInsurancePurchaseNotice = (data: {
  class_ids: string[]; insurance_year: number; insurance_type_code: InsuranceTypeCode; closes_at: string;
  purchase_instructions: string;
}) => http.request<DataResult<{
  notice_ids: string[];
  published_class_count: number;
  student_count: number;
  notification_count: number;
  already_published_class_count: number;
  empty_class_count: number;
}>>("post", purchaseNoticesPath, { data });
export const listInsurancePurchaseWaivers = (id: string, params: NoticePage) =>
  http.request<DataResult<{ list: InsurancePurchaseWaiver[]; total: number }>>(
    "get", `${purchaseNoticesPath}/${id}/waivers`, { params }
  );

export const listInsurancePolicies = (params: {
  page: number;
  page_size: number;
  keyword?: string;
  type_code?: string;
  effective_from?: string;
  effective_to?: string;
}) => http.request<DataResult<{ list: InsurancePolicy[]; total: number }>>("get", policiesPath, { params });
export const insurancePolicyOptions = () =>
  http.request<DataResult<{ organizations: { id: string; name: string }[]; default_org_id: string | null }>>(
    "get", `${policiesPath}/options`
  );
export const getInsurancePolicy = (id: string) =>
  http.request<DataResult<InsurancePolicyDetail>>("get", `${policiesPath}/${id}`);
export const listInsurancePolicyStudents = (id: string, params: { page: number; page_size: number; keyword: string }) =>
  http.request<DataResult<{ list: InsurancePolicyStudent[]; total: number }>>(
    "get", `${policiesPath}/${id}/students`, { params }
  );
export const saveInsurancePolicy = (data: InsurancePolicyInput, id?: string) =>
  http.request<DataResult<{ id: string }>>(
    id ? "put" : "post", id ? `${policiesPath}/${id}` : policiesPath, { data }
  );
type InsurancePolicyParseResult = {
  insurer_name: string | null;
  policy_no: string | null;
  effective_at: string | null;
  expiry_at: string | null;
};
export const parseInsurancePolicyUpload = (file: File) => {
  const data = new FormData();
  data.append("file", file);
  return http.request<DataResult<InsurancePolicyParseResult>>(
    "post", `${policiesPath}/parse`, { data, ...multipartConfig, timeout: 60_000 }
  );
};
export const parseInsurancePolicyAttachment = (policyId: string, fileId: string) =>
  http.request<DataResult<InsurancePolicyParseResult>>(
    "post", `${policiesPath}/${policyId}/attachments/${fileId}/parse`, { timeout: 60_000 }
  );
export const downloadInsuranceRosterTemplate = () =>
  http.request<Blob>("get", `${policiesPath}/roster-template`, { responseType: "blob" });
export const importInsuranceRoster = (
  id: string, file: File, year: number, typeCodes: InsuranceTypeCode[], preview: boolean
) => {
  const data = new FormData();
  data.append("file", file);
  data.append("insurance_year", String(year));
  data.append("preview", String(preview));
  typeCodes.forEach(code => data.append("type_codes", code));
  return http.request<DataResult<InsuranceRosterResult>>(
    "post", `${policiesPath}/${id}/roster`, { data, ...multipartConfig }
  );
};

export type SchedulePrecheckResult = {
  valid: boolean;
  term_id: string;
  term_name: string;
  summary: { offerings: number; hard: number; soft: number };
  issues: {
    severity: "hard" | "soft";
    code: string;
    message: string;
    offering_nos: string[];
  }[];
};

export const precheckEducationSchedule = (termId?: string) =>
  http.request<DataResult<SchedulePrecheckResult>>(
    "post",
    "/api/education/schedule/precheck",
    { data: termId ? { term_id: termId } : {} },
  );

export type TimetablePlan = {
  publication_status?: string;
  can_cancel_publication?: boolean;
  release_id?: string;
  effective_from?: string;
  effective_to?: string | null;
  id: string;
  org_id?: string;
  updated_at?: string;
  term_id: string;
  term_name?: string;
  plan_no: string;
  plan_name: string;
  version_no: number;
  status_code: "draft" | "published" | "archived";
  is_current: boolean;
  description?: string;
  published_at?: string;
};

export type TimetableIssue = {
  severity: "hard" | "soft";
  code: string;
  message: string;
  entry_ids: string[];
  offering_nos: string[];
};

export type TimetableSlot = {
  id: string;
  slot_name: string;
  sort_no: number;
  start_time?: string;
  end_time?: string;
  /** 字典 edu_slot_type：class / self_study / break / activity */
  slot_type_code: string;
  is_shown_in_timetable: boolean;
  is_schedulable: boolean;
  is_teaching: boolean;
  full_width: boolean;
  fixed_activity: boolean;
  fixed_activity_weekdays?: number[];
  fixed_activity_name?: string;
  fixed_activity_names?: Partial<Record<number, string>>;
};

export type TimetableEntry = {
  id: string;
  offering_id: string | null;
  offering_no: string;
  class_id: string;
  class_major_id?: string;
  class_name: string;
  course_id: string | null;
  course_name: string;
  weekday: number;
  start_slot_id: string;
  occupied_slot_ids: string[];
  consecutive_periods: number;
  teaching_periods: number;
  room_id?: string;
  room_name: string;
  lead_teacher_id?: string;
  lead_teacher_name: string;
  assistant_teacher_id?: string;
  assistant_teacher_name: string;
  delivery_mode_code: string;
  joint_group_no?: string;
  source_code: string;
  remark?: string;
  is_fixed_duty?: boolean;
};

export type TimetableOffering = {
  id: string;
  offering_no: string;
  class_id: string;
  class_name: string;
  course_name: string;
  lead_teacher_id?: string;
  lead_teacher_name?: string;
  assistant_teacher_id?: string;
  delivery_mode_code: string;
  joint_group_no?: string;
  planned_periods: number;
  arranged_periods: number;
  remaining_periods: number;
  default_consecutive_periods: number;
  fixed_room_id?: string;
  ready: boolean;
};

export type TimetableWorkspace = {
  plan: TimetablePlan;
  time_slots: TimetableSlot[];
  entries: TimetableEntry[];
  offerings: TimetableOffering[];
  self_study_issues?: { code: string; message: string }[];
  classes: {
    label: string;
    value: string;
    code?: string;
    head_teacher_id?: string;
  }[];
  teachers: { label: string; value: string; code?: string }[];
  rooms: {
    label: string;
    value: string;
    code: string;
    room_type_code?: string;
    capacity?: number | null;
    is_active?: boolean;
  }[];
};

export type PublishedTimetableWorkspace = Omit<
  TimetableWorkspace,
  "plan" | "offerings"
> & {
  available: boolean;
  plan: TimetablePlan | null;
  offerings?: TimetableOffering[];
};

export const getTimetablePlans = (termId?: string) =>
  http.request<DataResult<{ list: TimetablePlan[] }>>(
    "get",
    "/api/education/timetable/plans",
    { params: termId ? { term_id: termId } : {} },
  );

export const saveTimetablePlan = (data: Record<string, any>) =>
  http.request<DataResult<TimetablePlan>>(
    "post",
    "/api/education/timetable/plans",
    { data },
  );

export const deleteTimetablePlan = (planId: string) =>
  http.request<DataResult>(
    "delete",
    `/api/education/timetable/plans/${planId}`,
  );

export const copyTimetablePlan = (planId: string) =>
  http.request<DataResult<TimetablePlan>>(
    "post",
    `/api/education/timetable/plans/${planId}/copy`,
  );

export const validateTimetablePlan = (planId: string) =>
  http.request<
    DataResult<{
      valid: boolean;
      summary: {
        offerings: number;
        entries: number;
        hard: number;
        soft: number;
      };
      issues: TimetableIssue[];
    }>
  >("post", `/api/education/timetable/plans/${planId}/validate`);

export const publishTimetablePlan = (planId: string, confirmSoft = false) =>
  http.request<DataResult<TimetablePlan>>(
    "post",
    `/api/education/timetable/plans/${planId}/publish`,
    { data: { confirm_soft: confirmSoft } },
  );

export const withdrawTimetablePlan = (planId: string) =>
  http.request<DataResult<TimetablePlan>>(
    "post",
    `/api/education/timetable/plans/${planId}/withdraw`,
  );

export const getTimetableWorkspace = (planId: string) =>
  http.request<DataResult<TimetableWorkspace>>(
    "get",
    "/api/education/timetable/workspace",
    { params: { plan_id: planId } },
  );

export type OfferingCandidateCourse = {
  value: string;
  label: string;
  major_id: string;
  is_lab_required?: boolean | null;
  default_consecutive_periods?: number | null;
};

export type OfferingCandidateTeacher = {
  value: string;
  label: string;
  teacher_no: string;
  teacher_name: string;
  /** 本学期已排节数，用于避开超负荷 */
  assigned_periods: number;
};

export type OfferingCandidates = {
  term?: {
    id: string;
    label: string;
    start_date: string;
    end_date: string;
  } | null;
  class_major_ids: string[];
  courses: OfferingCandidateCourse[];
  teachers: OfferingCandidateTeacher[];
};

/**
 * 开课计划的**级联候选**。
 *
 * 开课计划有 11 个字段（学期/班级/授课对象/课程/主讲/协助/场地/授课方式…），
 * 全给全量下拉会逼用户自己在 22 门课、16 位教师里判断哪些组合合法 ——
 * 这正是「界面看起来很乱」的根源。按已选班级收窄课程，按已选主讲剔除协助候选。
 */
export const getOfferingCandidates = (params: {
  org_id?: string;
  class_id?: string;
  term_id?: string;
  course_id?: string;
  exclude_teacher_id?: string;
}) =>
  http.request<DataResult<OfferingCandidates>>(
    "get",
    "/api/education/timetable/offering/candidates",
    { params },
  );

export const getPublishedTimetable = (on_date?: string) =>
  http.request<DataResult<PublishedTimetableWorkspace>>(
    "get",
    "/api/education/timetable/published",
    { params: { on_date } },
  );

/**
 * 当天的课次在常态课表里的实际形态。
 * - `regular` 常态课次；
 * - `moved_out` 被调走到别的日期（`change.target_date`）；
 * - `moved_in` 从别的日期调入当天；
 * - `substituted` 由他人代课（`change.counterpart_teacher_name`）；
 * - `self_study` 改自习。
 */
export type DailyOccurrenceCode =
  | "regular"
  | "moved_out"
  | "moved_in"
  | "substituted"
  | "self_study"
  | "cancelled"
  | "extra";

export type DailyScheduleChange = {
  id: string;
  change_no: string;
  change_type_code: string;
  change_type_label: string;
  original_date: string;
  target_date?: string | null;
  applicant_teacher_name?: string | null;
  counterpart_teacher_name?: string | null;
  reason?: string | null;
  status_label?: string;
};

export type DailyLesson = {
  is_fixed_duty?: boolean;
  id: string;
  occurrence_key?: string;
  source_request_id?: string;
  execution_date?: string;
  offering_id?: string | null;
  room_id?: string | null;
  assistant_teacher_id?: string | null;
  actual_kind?: string;
  starts_at?: string;
  ends_at?: string;
  start_time?: string | null;
  end_time?: string | null;
  teaching_periods?: number;
  class_id?: string | null;
  class_name: string;
  course_id?: string | null;
  course_name: string;
  start_slot_id?: string | null;
  slot_name?: string | null;
  occupied_slot_ids?: string[];
  consecutive_periods?: number;
  room_name: string;
  lead_teacher_id?: string | null;
  lead_teacher_name?: string | null;
  assistant_teacher_name?: string | null;
  occurrence_code: DailyOccurrenceCode;
  change?: DailyScheduleChange | null;
};

export type DailyTimetable = {
  calendar_note?: string | null;
  available: boolean;
  plan: TimetablePlan | null;
  date: string;
  weekday: number;
  weekday_label: string;
  is_weekend: boolean;
  view: "class" | "teacher" | "room";
  resource: { label: string; value: string; code?: string };
  time_slots: TimetableSlot[];
  lessons: DailyLesson[];
  change_count: number;
};

export const getCalendarTimetable = (params: {
  org_id: string;
  date_from: string;
  date_to: string;
  view: "class" | "teacher" | "room";
  resource_id: string;
}) =>
  http.request<DataResult<{ days: DailyTimetable[] }>>(
    "get",
    "/api/education/timetable/published/calendar",
    { params, timeout: 120000 },
  );

/** 周课表格子里的变更标注（``weekday`` → ``entry_id`` → 标注）。 */
export type WeeklyChangeBrief = {
  id: string;
  change_no: string;
  change_type_code: string;
  change_type_label: string;
  original_date: string;
  target_date?: string | null;
  applicant_teacher_name?: string | null;
  counterpart_teacher_name?: string | null;
  reason?: string | null;
};

export type WeeklyChangeMark = {
  occurrence_code: DailyOccurrenceCode;
  change: WeeklyChangeBrief;
  date: string;
};

export type WeeklyChanges = {
  available: boolean;
  week_start: string;
  week_end: string;
  term_start: string;
  term_end: string;
  /** key 是 weekday（1~7） */
  by_weekday: Record<string, Record<string, WeeklyChangeMark>>;
  /** 从别的周调进来、常态课表里没有的课次 */
  extra_lessons: (DailyLesson & { date: string })[];
  change_count: number;
};

/** 取本周的调课/代课/改自习标注，用于在周课表格子里叠加提示。 */
export const getWeeklyTimetableChanges = (data: {
  weekStart: string;
  view: "class" | "teacher";
  resourceId: string;
}) =>
  http.request<DataResult<WeeklyChanges>>(
    "get",
    "/api/education/timetable/published/weekly-changes",
    {
      params: {
        week_start: data.weekStart,
        view: data.view,
        resource_id: data.resourceId,
      },
    },
  );

export const saveTimetableEntry = (data: Record<string, any>) =>
  http.request<
    DataResult<{
      saved: number;
      entry_ids: string[];
      warnings: TimetableIssue[];
    }>
  >("post", "/api/education/timetable/entries", { data });

export const deleteTimetableEntry = (entryId: string) =>
  http.request<DataResult>(
    "delete",
    `/api/education/timetable/entries/${entryId}`,
  );

export const downloadTimetableImportTemplate = () =>
  http.request<Blob>("get", "/api/education/timetable/import/template", {
    responseType: "blob",
  });

export const importTimetable = (file: File) => {
  const data = new FormData();
  data.append("file", file);
  return http.request<
    DataResult<{
      rows: number;
      created: number;
      updated: number;
      failed: number;
      errors: { row: number; field?: string; message: string }[];
    }>
  >("post", "/api/education/timetable/import", {
    data,
    ...multipartConfig,
  });
};

export const exportTimetable = (
  planId: string,
  view: "class" | "teacher" | "room",
  resourceId: string,
) =>
  http.request<Blob>("get", "/api/education/timetable/export", {
    params: { plan_id: planId, view, resource_id: resourceId },
    responseType: "blob",
  });

export type ScheduleChangeType = "swap" | "substitute" | "self_study";
export type ScheduleChangeStatus =
  | "draft"
  | "pending_counterpart"
  | "pending_approval"
  | "approved"
  | "rejected"
  | "withdrawn";

export type ScheduleChangeEntry = {
  id: string;
  class_id: string;
  class_no?: string;
  class_name: string;
  course_id: string;
  course_name: string;
  weekday: number;
  slot_id: string;
  slot_name: string;
  consecutive_periods: number;
  room_name: string;
  lead_teacher_id?: string;
  lead_teacher_name: string;
  assistant_teacher_id?: string;
  assistant_teacher_name?: string;
  delivery_mode_code: string;
  joint_group_no?: string;
};

export type ScheduleChangeItem = {
  id: string;
  can_confirm?: boolean;
  change_no: string;
  change_type_code: ScheduleChangeType;
  change_type_label: string;
  status_code: ScheduleChangeStatus;
  status_label: string;
  applicant_teacher_id: string;
  applicant_teacher_name: string;
  applicant_teacher_no: string;
  applicant_role?: "lead" | "assistant" | null;
  counterpart_teacher_id?: string;
  counterpart_teacher_name?: string;
  counterpart_teacher_no?: string;
  original_date: string;
  target_date?: string;
  original_entry: ScheduleChangeEntry;
  target_entry?: ScheduleChangeEntry;
  affected_classes: { id: string; class_no?: string; class_name: string }[];
  reason: string;
  counterpart_note?: string;
  review_note?: string;
  reviewed_at?: string;
  submitted_at?: string;
  counterpart_confirmed_at?: string;
  created_at?: string;
  audits: {
    id: string;
    event: string;
    event_label: string;
    actor_user_id?: string;
    actor_teacher_id?: string;
    from_status?: string;
    to_status: string;
    to_status_label: string;
    note?: string;
    created_at?: string;
  }[];
};

export type ScheduleChangeOptions = {
  on_date?: string;
  calendar_note?: string | null;
  term: { id: string; term_name: string; start_date: string; end_date: string };
  plan: { id: string; plan_name: string };
  entries: ScheduleChangeEntry[];
  teachers: { value: string; label: string; code: string }[];
  current_teacher_id?: string | null;
  can_choose_applicant?: boolean;
  cover_teachers_by_course: Record<string, string[]>;
};

export const getScheduleChangeOptions = (on_date?: string) =>
  http.request<DataResult<ScheduleChangeOptions>>(
    "get",
    "/api/education/schedule-changes/options",
    { params: on_date ? { on_date } : {} },
  );

export const getScheduleChangeList = (data: Record<string, any>) =>
  http.request<PageResult<ScheduleChangeItem>>(
    "post",
    "/api/education/schedule-changes/list",
    { data },
  );

export const getScheduleChangeDetail = (id: string, org_id?: string) =>
  http.request<DataResult<ScheduleChangeItem>>(
    "get",
    `/api/education/schedule-changes/${id}`,
    { params: { org_id } },
  );

export const createScheduleChange = (data: Record<string, any>) =>
  http.request<DataResult<ScheduleChangeItem>>(
    "post",
    "/api/education/schedule-changes",
    { data },
  );

export const confirmScheduleChange = (id: string, approved: boolean, note?: string, org_id?: string) =>
  http.request<DataResult<ScheduleChangeItem>>(
    "post", `/api/education/schedule-changes/${id}/confirm`, { data: { approved, note }, params: { org_id } },
  );

export const reviewScheduleChange = (
  id: string,
  approved: boolean,
  note?: string,
  org_id?: string,
  counterpart_teacher_id?: string,
) =>
  http.request<DataResult<ScheduleChangeItem>>(
    "post",
    `/api/education/schedule-changes/${id}/review`,
    { data: { approved, note, counterpart_teacher_id }, params: { org_id } },
  );

export const getScheduleSubstitutes = (params: {
  entry_id: string;
  on_date: string;
  org_id?: string;
  change_id?: string;
}) =>
  http.request<
    DataResult<import("./educationTeacherLeave").SubstituteRecommendation>
  >("get", "/api/education/schedule-changes/substitutes/recommend", { params });

export const getEduWarnings = (params: Record<string, any> = {}) =>
  http.request<DataResult>("get", "/api/education/warnings", { params });

export const actionEduWarning = (data: Record<string, any>) =>
  http.request<DataResult>("post", "/api/education/warnings/action", { data });

export const getEduWarningRules = (params: Record<string, any> = {}) =>
  http.request<DataResult>("get", "/api/education/warning-rules", { params });

export const saveEduWarningRule = (data: Record<string, any>) =>
  http.request<DataResult>("post", "/api/education/warning-rules", { data });

export const getEduDashboard = () =>
  http.request<DataResult>("get", "/education/dashboard");

export const getEduReport = (type: string, params: Record<string, any> = {}) =>
  http.request<DataResult<{ columns: string[]; rows: any[][] }>>(
    "get",
    "/api/education/report",
    { params: { type, ...params } },
  );

// 财务向接口统一从 `educationFee.ts` 透出，页面只依赖 `@/api/education`
export {
  completeRefund,
  createRefund,
  downloadFeeExport,
  exportEduReport,
  exportFeeList,
  getFeeArrears,
  getFeeBillDetail,
  getFeeProgress,
  getFeeTermPlans,
  getRefunds,
  issueTermBills,
  registerFeePayment,
  voidRefund,
} from "./educationFee";
export type { FeeExportKind } from "./educationFee";

export const getAttendanceStudents = (data: Record<string, any>) =>
  http.request<DataResult>("post", "/education/tool/attendance-students", {
    data,
  });

export const markAttendance = (data: Record<string, any>) =>
  http.request<DataResult>("post", "/education/tool/mark-attendance", { data });

type EnrollmentSelection = {
  application_ids: string[];
  enrollment_date: string;
};

export interface EnrollmentPreviewRow {
  application_id: string;
  name: string;
  guardian_name?: string | null;
  guardian_mobile?: string | null;
  class_name: string | null;
  room_name: string | null;
  bed_no: string | null;
  is_boarding: boolean;
  problem: string | null;
}

export const previewEnrollment = (data: EnrollmentSelection) =>
  http.request<DataResult<{ items: EnrollmentPreviewRow[]; preview_key: string | null }>>(
    "post", "/api/admission_enrollment/preview", { data }
  );

export const enrollApplicants = (data: EnrollmentSelection & { preview_key: string }) =>
  http.request<DataResult<{ count: number }>>("post", "/api/admission_enrollment/batch", { data });

export const createStudentGroups = (data: Record<string, any>) =>
  http.request<DataResult>("post", "/education/tool/create-groups", { data });

export const generateSchedule = (data: Record<string, any>) =>
  http.request<DataResult>("post", "/education/tool/schedule", { data });

export const saveAssessmentResults = (data: Record<string, any>) =>
  http.request<DataResult>("post", "/education/tool/assessment-results", {
    data,
  });

export const getStudentProfile = async (id: string, includeInterviews = false, portraitOnly = false) => {
  const res = await http.request<DataResult>(
    "get",
    portraitOnly ? "/api/education/student-portraits/profile" : "/api/education/student-profile",
    { params: portraitOnly ? { student_id: id } : includeInterviews ? { id, include_interviews: true } : { id } },
  );
  if (!res.data?.student?.id)
    throw new Error("学生档案接口未返回有效的学生记录");
  res.data.student = foundationRow("student", res.data.student);
  res.data.guardians = (res.data.guardians || []).map((row) =>
    foundationRow("studentGuardian", row),
  );
  res.data.insuranceRecords = (res.data.insuranceRecords || []).map((row) =>
    foundationRow("studentInsurance", row),
  );
  res.data.physicalExams = (res.data.physicalExams || []).map((row) =>
    foundationRow("physicalExam", row),
  );
  return res;
};

/** 按档案导出简历 HTML（空模块已省略）；用于新窗口预览或另存。 */
export const downloadStudentResume = (id: string) =>
  http.request<Blob>("get", "/api/education/student-resume", {
    params: { id },
    responseType: "blob"
  });

export const getStudentPortrait = (name: string) =>
  http.request<DataResult>("get", "/education/student-portrait", {
    params: { name },
  });

export const getLatestStudentPortrait = (studentId: string) =>
  http.request<DataResult>("get", "/api/education/student-portraits/latest", {
    params: { student_id: studentId },
  });

export const generateStudentPortrait = (studentId: string) =>
  http.request<DataResult>(
    "post",
    "/api/education/student-portraits/generate",
    {
      data: { student_id: studentId },
      timeout: 90000,
    },
  );

export const editStudentPortrait = (
  studentId: string,
  basePortraitId: string,
  text: string,
) =>
  http.request<DataResult>("post", "/api/education/student-portraits/edit", {
    data: { student_id: studentId, base_portrait_id: basePortraitId, text },
  });

export const getStudentClassSummary = (params?: Record<string, any>) =>
  http.request<DataResult>("get", "/education/student-class-summary", {
    params,
  });

export type CourseChapter = {
  id: string;
  course_id: string;
  chapter_no: string;
  chapter_name: string;
  sort_no: number;
  is_active: boolean;
};
const chapterUrl = (courseId: string) =>
  `/api/education/question-bank/courses/${courseId}/chapters`;
export const getCourseChapters = (courseId: string) =>
  http.request<DataResult<CourseChapter[]>>("get", chapterUrl(courseId));
export const createCourseChapter = (
  courseId: string,
  data: Omit<CourseChapter, "id" | "course_id">,
) =>
  http.request<DataResult<CourseChapter>>("post", chapterUrl(courseId), {
    data,
  });
export const updateCourseChapter = (
  courseId: string,
  chapterId: string,
  data: Omit<CourseChapter, "id" | "course_id">,
) =>
  http.request<DataResult<CourseChapter>>(
    "put",
    `${chapterUrl(courseId)}/${chapterId}`,
    { data },
  );
export const deleteCourseChapter = (courseId: string, chapterId: string) =>
  http.request<DataResult<{ deleted: boolean }>>(
    "delete",
    `${chapterUrl(courseId)}/${chapterId}`,
  );

export type QuestionOption = { value: string; label: string };
export type QuestionBankOptions = { courses: QuestionOption[] };
export type QuestionBankRow = {
  id: string;
  code: string;
  course_id: string;
  course: string;
  chapter_id?: string | null;
  chapter: string;
  type: string;
  stem: string;
  options: string[];
  answer: string[];
  analysis: string;
  score: number;
  difficulty: string;
  knowledgePoint: string;
  tags: string[];
  authorId: string;
  authorName: string;
  source: string;
  status: string;
  reviewComment: string;
  reviewerName?: string;
  reviewedAt?: string;
  usedCount: number;
  lastUsedAt?: string;
  similarityRisk?: number;
  createdAt: string;
  updatedAt: string;
  editable?: boolean;
};
export type QuestionWritePayload = {
  course_id: string;
  chapter_id?: string | null;
  question_type_code: string;
  stem: string;
  options: string[];
  answer: string[];
  analysis?: string;
  default_score: number;
  difficulty_code: string;
  knowledge_point?: string;
  tags: string[];
};
const questionBankUrl = "/api/education/question-bank";
export type QuestionBankStats = {
  total: number;
  approved: number;
  pending: number;
  draft: number;
  teachers: number;
};
export const getQuestionBankOptions = () =>
  http.request<DataResult<QuestionBankOptions>>(
    "get",
    `${questionBankUrl}/options`,
  );
export const listQuestionBank = (data: Record<string, any>) =>
  http.request<
    DataResult<{
      list: QuestionBankRow[];
      total: number;
      stats: QuestionBankStats;
      page: number;
      page_size: number;
    }>
  >("post", `${questionBankUrl}/questions/list`, { data });
export const createQuestionBankItem = (data: QuestionWritePayload) =>
  http.request<DataResult<QuestionBankRow>>(
    "post",
    `${questionBankUrl}/questions`,
    { data },
  );
export const updateQuestionBankItem = (
  id: string,
  data: QuestionWritePayload,
) =>
  http.request<DataResult<QuestionBankRow>>(
    "put",
    `${questionBankUrl}/questions/${id}`,
    { data },
  );
export const deleteQuestionBankItem = (id: string) =>
  http.request<DataResult<{ deleted: boolean }>>(
    "delete",
    `${questionBankUrl}/questions/${id}`,
  );
export const submitQuestionBankItem = (id: string) =>
  http.request<DataResult<QuestionBankRow>>(
    "post",
    `${questionBankUrl}/questions/${id}/submit`,
  );
export const reviewQuestionBankItem = (
  id: string,
  approved: boolean,
  comment?: string,
) =>
  http.request<DataResult<QuestionBankRow>>(
    "post",
    `${questionBankUrl}/questions/${id}/review`,
    {
      data: { approved, comment },
    },
  );
export const toggleQuestionBankItem = (id: string) =>
  http.request<DataResult<QuestionBankRow>>(
    "post",
    `${questionBankUrl}/questions/${id}/toggle`,
  );

export type PaperGeneratePayload = {
  name: string;
  course_id: string;
  exam_type: string;
  target_major: string;
  target_classes: string[];
  duration: number;
  total_score: number;
  paper_count: number;
  chapter_ids: string[];
  difficulty_ratio: Record<string, number>;
  exclude_recent_count: number;
  min_author_count: number;
  similarity_threshold: number;
  blueprint: { type: string; count: number; score: number }[];
};
const paperUrl = `${questionBankUrl}/papers`;
export const generateExamPaper = (data: PaperGeneratePayload) =>
  http.request<DataResult<any>>("post", `${paperUrl}/generate`, { data });
export const listExamPapers = (params?: Record<string, any>) =>
  http.request<DataResult<any[]>>("get", paperUrl, { params });
export const changeExamPaperStatus = (id: string, status: string) =>
  http.request<DataResult<any>>("post", `${paperUrl}/${id}/status`, {
    data: { status },
  });
export const recordExamPaperLog = (
  id: string,
  data: { action: string; paper_version?: string; detail?: string },
) => http.request<DataResult<any>>("post", `${paperUrl}/${id}/logs`, { data });
export const listExamPaperLogs = () =>
  http.request<DataResult<any[]>>("get", `${paperUrl}/logs/all`);

export const applyStudentExit = (data: Record<string, any>) =>
  http.request<DataResult>("post", "/api/education/student-exits", { data });
export const updateStudentExit = (id: string, data: Record<string, unknown>) =>
  http.request<DataResult>("put", `/api/education/student-exits/${id}`, { data });
export type ExitRefundSource = {
  payment_id: string;
  payment_no: string;
  bill_line_id: string | null;
  bill_no?: string;
  item_name: string;
  refundable_amount: string | number;
};
export type ExitFinance = {
  outstanding_amount: string | number;
  source_summary?: {
    has_account: boolean;
    successful_payment_count: number;
    refundable_allocation_count: number;
    active_refund_count: number;
  };
  sources: ExitRefundSource[];
  refunds: Array<{ id: string; refund_no: string; amount: string | number; status_code: string; refunded_at?: string | null }>;
};
export const getStudentExitFinance = (id: string) =>
  http.request<DataResult<ExitFinance>>("get", `/api/education/student-exits/${id}/finance`);
export const createStudentExitRefund = (id: string, data: Record<string, unknown>) =>
  http.request<DataResult>("post", `/api/education/student-exits/${id}/refunds`, { data });
export const processStudentExit = (
  id: string,
  event: "confirm" | "complete" | "cancel" | "prepare",
  data?: Record<string, any>
) =>
  http.request<DataResult>(
    "post",
    `/api/education/student-exits/${id}/${event}`,
    { data },
  );
export const remindStudentArchiveFees = (data: Record<string, any>) =>
  http.request<DataResult>(
    "post",
    "/api/education/student-exits/fee-reminders/send",
    { data },
  );

export const getGuardianStudentOptions = (params: Record<string, unknown>) =>
  http.request<DataResult<Record<string, any>[]>>(
    "get",
    "/api/education/guardian-student-options",
    { params },
  );

export const getGuardianStudents = (id: string) =>
  http.request<DataResult<Record<string, any>[]>>(
    "get",
    "/api/education/guardian-students",
    { params: { id } },
  );

export const saveLeagueCertificateMonth = (studentId: string, received_on: string | null) =>
  http.request<DataResult<{ received_on: string | null }>>("put",
    `/api/education/league/certificate/${encodeURIComponent(studentId)}`, { data: { received_on } });
