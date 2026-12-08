import { financeDemoSchemas } from "./financeDemoSchemas";
export type FieldType =
  "input" | "textarea" | "select" | "switch" | "date" | "number" | "time";

export type EduField = {
  prop: string;
  label: string;
  type?: FieldType;
  options?: { label: string; value: string | number | boolean }[];
  optionsKey?: string;
  required?: boolean;
  search?: boolean;
  minWidth?: number;
  hideInTable?: boolean;
  /** 只读展示，不出现在新增/编辑表单 */
  hideInForm?: boolean;
  /** 出现在编辑表单中，但不可改。用于和表格表头对齐的汇总字段 */
  readonly?: boolean;
  /** select 多选（如收费标准适用专业） */
  multiple?: boolean;
  /** 收费标准表单仅在这些适用范围下显示。 */
  scopeTypes?: string[];
  hint?: string;
};

/** 子表（对齐 ERPNext Table 字段，如 items） */
export type EduChildTable = {
  prop: string;
  title: string;
  fields: EduField[];
};

export type EduSchema = {
  title: string;
  /** 对应 ERPNext DocType 名，便于对照 */
  doctype?: string;
  /** 关键字输入框的占位提示（如「账单号 / 学号 / 姓名」），说明后端真正模糊匹配的字段 */
  searchPlaceholder?: string;
  fields: EduField[];
  children?: EduChildTable[];
};

const yn = [
  { label: "是", value: "是" },
  { label: "否", value: "否" }
];

/** ERPNext Check：存 0/1 */
const ynCheck = [
  { label: "否", value: 0 },
  { label: "是", value: 1 }
];

const mrTypeOpts = [
  { label: "采购", value: "Purchase" },
  { label: "物料调拨", value: "Material Transfer" },
  { label: "物料领用", value: "Material Issue" },
  { label: "生产", value: "Manufacture" },
  { label: "外协", value: "Subcontracting" },
  { label: "客户提供", value: "Customer Provided" }
];

const mrStatusOpts = [
  { label: "草稿", value: "Draft" },
  { label: "已提交", value: "Submitted" },
  { label: "已停止", value: "Stopped" },
  { label: "已取消", value: "Cancelled" },
  { label: "待处理", value: "Pending" },
  { label: "部分订购", value: "Partially Ordered" },
  { label: "部分收货", value: "Partially Received" },
  { label: "已订购", value: "Ordered" },
  { label: "已领用", value: "Issued" },
  { label: "已调拨", value: "Transferred" },
  { label: "已收货", value: "Received" }
];

const poStatusOpts = [
  { label: "草稿", value: "Draft" },
  { label: "挂起", value: "On Hold" },
  { label: "待收货并开票", value: "To Receive and Bill" },
  { label: "待开票", value: "To Bill" },
  { label: "待收货", value: "To Receive" },
  { label: "已完成", value: "Completed" },
  { label: "已取消", value: "Cancelled" },
  { label: "已关闭", value: "Closed" },
  { label: "已交付", value: "Delivered" }
];

const prStatusOpts = [
  { label: "草稿", value: "Draft" },
  { label: "部分开票", value: "Partly Billed" },
  { label: "待开票", value: "To Bill" },
  { label: "已完成", value: "Completed" },
  { label: "退货", value: "Return" },
  { label: "已开退货单", value: "Return Issued" },
  { label: "已取消", value: "Cancelled" },
  { label: "已关闭", value: "Closed" }
];

const pinvStatusOpts = [
  { label: "草稿", value: "Draft" },
  { label: "退货", value: "Return" },
  { label: "已开借记单", value: "Debit Note Issued" },
  { label: "已提交", value: "Submitted" },
  { label: "已付款", value: "Paid" },
  { label: "部分付款", value: "Partly Paid" },
  { label: "未付款", value: "Unpaid" },
  { label: "逾期", value: "Overdue" },
  { label: "已取消", value: "Cancelled" },
  { label: "内部转账", value: "Internal Transfer" }
];

const supplierTypeOpts = [
  { label: "公司", value: "Company" },
  { label: "个人", value: "Individual" },
  { label: "合伙", value: "Partnership" }
];

const depreciationMethodOpts = [
  { label: "直线法", value: "Straight Line" },
  { label: "双倍余额递减法", value: "Double Declining Balance" },
  { label: "余额递减法", value: "Written Down Value" },
  { label: "手工", value: "Manual" }
];

const assetStatusOpts = [
  { label: "草稿", value: "Draft" },
  { label: "已提交", value: "Submitted" },
  { label: "已取消", value: "Cancelled" },
  { label: "部分折旧", value: "Partially Depreciated" },
  { label: "已提足折旧", value: "Fully Depreciated" },
  { label: "已出售", value: "Sold" },
  { label: "已报废", value: "Scrapped" },
  { label: "维修中", value: "In Maintenance" },
  { label: "故障", value: "Out of Order" },
  { label: "领用", value: "Issue" },
  { label: "收回", value: "Receipt" },
  { label: "已资本化", value: "Capitalized" },
  { label: "在建工程", value: "Work In Progress" }
];

const assetMovementPurposeOpts = [
  { label: "领用", value: "Issue" },
  { label: "收回", value: "Receipt" },
  { label: "转移", value: "Transfer" },
  { label: "转移并领用", value: "Transfer and Issue" }
];

const assetDepScheduleStatusOpts = [
  { label: "草稿", value: "Draft" },
  { label: "生效", value: "Active" },
  { label: "已取消", value: "Cancelled" }
];

const assetRepairStatusOpts = [
  { label: "待处理", value: "Pending" },
  { label: "已完成", value: "Completed" },
  { label: "已取消", value: "Cancelled" }
];

/** Purchase Order / Receipt / Invoice 共用 items 子表关键列 */
const buyingItemFields: EduField[] = [
  {
    prop: "item_code",
    label: "物料编码",
    type: "select",
    optionsKey: "item",
    required: true,
    minWidth: 140
  },
  { prop: "item_name", label: "物料名称", minWidth: 140 },
  { prop: "qty", label: "数量", type: "number", required: true, minWidth: 90 },
  { prop: "uom", label: "单位", minWidth: 80 },
  { prop: "rate", label: "单价", type: "number", minWidth: 100 },
  { prop: "amount", label: "金额", type: "number", minWidth: 110 },
  { prop: "warehouse", label: "仓库", minWidth: 120 },
  { prop: "schedule_date", label: "需求日期", type: "date", minWidth: 120 },
  {
    prop: "material_request",
    label: "物料申请",
    minWidth: 140,
    hideInTable: true
  },
  {
    prop: "purchase_order",
    label: "采购订单",
    minWidth: 140,
    hideInTable: true
  },
  {
    prop: "purchase_receipt",
    label: "采购入库",
    minWidth: 140,
    hideInTable: true
  }
];

const mrItemFields: EduField[] = [
  {
    prop: "item_code",
    label: "物料编码",
    type: "select",
    optionsKey: "item",
    required: true,
    minWidth: 140
  },
  { prop: "item_name", label: "物料名称", minWidth: 140 },
  { prop: "qty", label: "数量", type: "number", required: true, minWidth: 90 },
  { prop: "uom", label: "单位", required: true, minWidth: 80 },
  { prop: "warehouse", label: "目标仓库", minWidth: 120 },
  {
    prop: "schedule_date",
    label: "需求日期",
    type: "date",
    required: true,
    minWidth: 120
  },
  { prop: "rate", label: "单价", type: "number", minWidth: 100 },
  { prop: "amount", label: "金额", type: "number", minWidth: 110 }
];

export const eduSchemas: Record<string, EduSchema> = {
  student: {
    title: "学生档案",
    fields: [
      { prop: "student_no", label: "学号", required: true, minWidth: 140 },
      { prop: "student_name", label: "姓名", required: true, search: true },
      { prop: "identity_no", label: "身份证号", hideInTable: true, hint: "新增或更正时填写完整号码，留空保留原值。" },
      { prop: "registration_no", label: "全国学籍号", hideInTable: true },
      { prop: "ethnicity_code", label: "民族", type: "select", optionsKey: "ethnicity", hideInTable: true },
      { prop: "native_place", label: "籍贯", hideInTable: true },
      {
        prop: "gender",
        label: "性别",
        type: "select",
        options: [
          { label: "男", value: "男" },
          { label: "女", value: "女" }
        ]
      },
      {
        prop: "student_group",
        label: "班级",
        type: "select",
        optionsKey: "studentGroup",
        search: true,
        minWidth: 120
      },
      {
        prop: "major_id",
        label: "专业",
        type: "select",
        optionsKey: "major",
        hideInTable: true,
        minWidth: 140
      },
      { prop: "major_name", label: "专业", hideInForm: true, minWidth: 140 },
      {
        prop: "residence_type",
        label: "住宿类型",
        type: "select",
        readonly: true,
        minWidth: 100,
        options: [
          { label: "寄宿", value: "寄宿" },
          { label: "走读", value: "走读" }
        ]
      },
      { prop: "student_mobile_number", label: "手机", required: true },
      { prop: "joining_date", label: "入学日期", type: "date" },
      {
        prop: "enrollment_status",
        label: "学籍状态",
        type: "select",
        search: true,
        minWidth: 110,
        options: [
          { label: "在籍", value: "在籍" },
          { label: "休学", value: "休学" },
          { label: "转学", value: "转学" },
          { label: "退学", value: "退学" },
          { label: "已毕业", value: "已毕业" }
        ]
      },
      {
        prop: "is_work_study",
        label: "勤工俭学",
        type: "select",
        search: true,
        minWidth: 100,
        options: yn
      },
      {
        prop: "political_status",
        label: "政治面貌",
        type: "select",
        search: true,
        options: [
          { label: "群众", value: "群众" },
          { label: "共青团员", value: "共青团员" },
          { label: "中共党员", value: "中共党员" },
          { label: "其他", value: "其他" }
        ]
      },
      {
        prop: "league_join_date",
        label: "入团时间",
        type: "date",
        hideInTable: true
      },
      {
        prop: "admissions_teacher",
        label: "招生老师",
        type: "select",
        optionsKey: "admissionsTeacher",
        minWidth: 110
      },
      {
        prop: "insurance_student",
        label: "学平险",
        type: "select",
        minWidth: 90,
        options: yn
      },
      {
        prop: "insurance_family",
        label: "家责险",
        type: "select",
        minWidth: 90,
        options: yn
      },
      {
        prop: "insurance_campus",
        label: "校责险",
        type: "select",
        minWidth: 90,
        options: yn
      },
      {
        prop: "insurance_remark",
        label: "保险备注",
        hideInTable: true,
        hideInForm: true,
        minWidth: 100
      },
      {
        prop: "fee_status",
        label: "缴费状态",
        readonly: true,
        minWidth: 110
      },
      {
        prop: "latest_exam_date",
        label: "最近体检",
        type: "date",
        readonly: true,
        minWidth: 120
      },
      { prop: "enabled", label: "启用", type: "select", options: yn }
    ]
  },
  guardian: {
    title: "监护人",
    fields: [
      { prop: "name", label: "编号" },
      { prop: "guardian_name", label: "姓名", required: true, search: true },
      {
        prop: "associated_student_names",
        label: "关联学生",
        minWidth: 180,
        hideInForm: true
      },
      { prop: "mobile", label: "手机", required: true },
      { prop: "occupation", label: "职业" }
    ]
  },
  studentBatch: {
    title: "学生批次",
    fields: [{ prop: "name", label: "批次", required: true, search: true }]
  },
  studentApplicant: {
    title: "招生申请",
    fields: [
      {
        prop: "application_no",
        label: "申请编号",
        hideInForm: true,
        minWidth: 180
      },
      {
        prop: "org_id",
        label: "学校",
        required: true,
        type: "select",
        optionsKey: "organization",
        search: true
      },
      {
        prop: "campaign_id",
        label: "招生简章/计划",
        required: true,
        type: "select",
        optionsKey: "campaign",
        search: true,
        minWidth: 180
      },
      { prop: "full_name", label: "姓名", required: true, search: true },
      { prop: "identity_no", label: "身份证号", hideInTable: true },
      { prop: "identity_no_masked", label: "身份证号", hideInForm: true, minWidth: 160 },
      { prop: "guardian_name", label: "家长姓名", minWidth: 110 },
      { prop: "guardian_mobile", label: "家长手机号", minWidth: 140 },
      { prop: "recruitment_source", label: "招生来源", minWidth: 160 },
      {
        prop: "gender_code",
        label: "性别",
        required: true,
        type: "select",
        optionsKey: "md_gender"
      },
      { prop: "mobile", label: "学生手机号", required: true, minWidth: 130 },
      {
        prop: "major_id",
        label: "专业",
        required: true,
        type: "select",
        optionsKey: "major",
        search: true,
        minWidth: 140
      },
      {
        prop: "teacher_id",
        label: "招生老师",
        required: true,
        type: "select",
        optionsKey: "admissionsTeacher",
        search: true,
        minWidth: 110
      },
      { prop: "applied_at", label: "申请日期", required: true, type: "date" },
      {
        prop: "term_id",
        label: "意向学期",
        type: "select",
        optionsKey: "term",
        required: true,
        minWidth: 140
      },
      {
        prop: "cohort",
        label: "届（入学年份）",
        type: "number",
        required: true,
        minWidth: 120
      },
      {
        prop: "enrollment_progress_code",
        label: "入学进度",
        required: true,
        type: "select",
        hideInForm: false,
        search: true,
        options: [
          { label: "有意向", value: "interested" },
          { label: "待缴费", value: "awaiting_payment" },
          { label: "待入学", value: "awaiting_enrollment" },
          { label: "已入学", value: "enrolled" },
          { label: "已取消", value: "cancelled" }
        ],
        minWidth: 110
      },
      {
        prop: "residence_type_code",
        label: "意向住宿",
        required: true,
        type: "select",
        optionsKey: "edu_adm_residence_type"
      },
      {
        prop: "requested_tuition_reduction",
        label: "申请减免（元）",
        type: "number",
        hint: "仅作申请登记，不改变财务导入账单金额。",
        minWidth: 130
      },
      { prop: "email", label: "邮箱", hideInTable: true, hideInForm: true },
      {
        prop: "category_code",
        label: "招生类别",
        type: "select",
        optionsKey: "edu_adm_category",
        hideInTable: true,
        hideInForm: true
      }
    ]
  },
  admissionsTeacher: {
    title: "招生老师",
    fields: [
      { prop: "teacher_no", label: "编号", hideInTable: true, hideInForm: true },
      {
        prop: "org_id",
        label: "所属学校",
        type: "select",
        optionsKey: "organization",
        required: true,
        hideInTable: true
      },
      { prop: "full_name", label: "姓名", required: true, search: true },
      {
        prop: "employment_type_code",
        label: "任职类型",
        type: "select",
        required: true,
        search: true,
        options: [
          { label: "全职", value: "regular" },
          { label: "兼职", value: "part_time" }
        ]
      },
      { prop: "mobile", label: "手机", minWidth: 130 },
      { prop: "responsible_area", label: "负责区域", minWidth: 180 },
      { prop: "has_account", label: "登录账号", type: "select", hideInForm: true,
        options: [{ label: "已关联", value: true }, { label: "待关联", value: false }] },
      {
        prop: "is_active",
        label: "状态",
        type: "select",
        search: true,
        options: [
          { label: "在职", value: true },
          { label: "离职", value: false }
        ]
      }
    ]
  },
  studentAdmission: {
    title: "招生名额",
    fields: [
      {
        prop: "org_id",
        label: "学校",
        required: true,
        type: "select",
        optionsKey: "organization",
        search: true
      },
      {
        prop: "campaign_name",
        label: "简章标题",
        required: true,
        minWidth: 200
      },
      {
        prop: "academic_year_id",
        label: "招生学年",
        required: true,
        type: "select",
        optionsKey: "academicYear",
        search: true
      },
      { prop: "start_date", label: "开始日期", required: true, type: "date" },
      { prop: "end_date", label: "结束日期", required: true, type: "date" },
      {
        prop: "status_code",
        label: "招生状态",
        type: "select",
        required: true,
        search: true,
        options: [
          { label: "草稿", value: "draft" },
          { label: "开放报名", value: "active" },
          { label: "已关闭", value: "closed" }
        ]
      },
      { prop: "total_quota", label: "总名额", hideInForm: true },
      { prop: "used_count", label: "已占用", hideInForm: true },
      { prop: "remaining_count", label: "剩余名额", hideInForm: true },
      {
        prop: "introduction",
        label: "简章简介",
        type: "textarea",
        hideInTable: true
      }
    ],
    children: [
      {
        prop: "quotas",
        title: "各专业招生名额",
        fields: [
          {
            prop: "major_id",
            label: "专业",
            required: true,
            type: "select",
            optionsKey: "major"
          },
          {
            prop: "quota",
            label: "招生上限（人）",
            required: true,
            type: "number"
          },
          { prop: "used_count", label: "已占用", hideInForm: true },
          { prop: "remaining_count", label: "剩余", hideInForm: true }
        ]
      }
    ]
  },
  programEnrollment: {
    title: "入学",
    fields: [
      { prop: "name", label: "编号", minWidth: 140 },
      {
        prop: "student",
        label: "学生",
        type: "select",
        optionsKey: "student",
        hideInTable: true,
        required: true
      },
      { prop: "student_name", label: "学生姓名", search: true },
      {
        prop: "program",
        label: "专业",
        type: "select",
        optionsKey: "program",
        search: true,
        minWidth: 140
      },
      {
        prop: "academic_year",
        label: "学年",
        type: "select",
        optionsKey: "academicYear"
      },
      {
        prop: "academic_term",
        label: "学期",
        type: "select",
        optionsKey: "academicTerm",
        minWidth: 160
      },
      {
        prop: "student_batch_name",
        label: "批次",
        type: "select",
        optionsKey: "studentBatch"
      },
      {
        prop: "residence_type",
        label: "住宿类型",
        type: "select",
        options: [
          { label: "寄宿", value: "寄宿" },
          { label: "走读", value: "走读" }
        ]
      },
      { prop: "enrollment_date", label: "入学日期", type: "date" }
    ]
  },
  courseEnrollment: {
    title: "课程注册",
    fields: [
      { prop: "name", label: "编号" },
      { prop: "student_name", label: "学生", search: true },
      {
        prop: "student",
        label: "学生编号",
        type: "select",
        optionsKey: "student",
        hideInTable: true
      },
      {
        prop: "course",
        label: "课程",
        type: "select",
        optionsKey: "course",
        search: true
      },
      { prop: "enrollment_date", label: "注册日期", type: "date" }
    ]
  },
  academicYear: {
    title: "学年",
    fields: [
      {
        prop: "academic_year_no",
        label: "学年编号",
        required: true,
        search: true
      },
      { prop: "start_date", label: "开始日期", type: "date", required: true },
      { prop: "end_date", label: "结束日期", type: "date", required: true }
    ]
  },
  term: {
    title: "学期",
    fields: [
      {
        prop: "academic_year_id",
        label: "学年",
        type: "select",
        required: true,
        optionsKey: "academicYear"
      },
      { prop: "term_name", label: "学期名称", required: true, minWidth: 180 },
      {
        prop: "term_no",
        label: "学期序号",
        type: "select",
        required: true,
        options: [
          { label: "第一学期", value: 1 },
          { label: "第二学期", value: 2 }
        ]
      },
      { prop: "start_date", label: "开始日期", type: "date", required: true },
      { prop: "end_date", label: "结束日期", type: "date", required: true },
      { prop: "teaching_weeks", label: "教学周数", type: "number" },
      {
        prop: "is_current",
        label: "当前学期",
        type: "select",
        options: [
          { label: "否", value: false },
          { label: "是", value: true }
        ]
      },
      {
        prop: "is_active",
        label: "启用",
        type: "select",
        options: [
          { label: "停用", value: false },
          { label: "启用", value: true }
        ]
      }
    ]
  },
  timeSlot: {
    title: "作息节次",
    fields: [
      { prop: "slot_name", label: "节次名称", required: true },
      { prop: "sort_no", label: "排序号", type: "number", required: true },
      { prop: "start_time", label: "开始时间", type: "time", required: true },
      { prop: "end_time", label: "结束时间", type: "time", required: true },
      {
        prop: "slot_type_code",
        search: true,
        label: "节次类型",
        type: "select",
        required: true,
        options: [
          { label: "上课", value: "class" },
          { label: "自习", value: "self_study" },
          { label: "课间/作息", value: "break" },
          { label: "活动", value: "activity" }
        ]
      },
      {
        prop: "is_shown_in_timetable",
        label: "课表展示",
        type: "select",
        options: [
          { label: "否", value: false },
          { label: "是", value: true }
        ]
      },
      {
        prop: "is_schedulable",
        label: "允许排课",
        type: "select",
        options: [
          { label: "否", value: false },
          { label: "是", value: true }
        ]
      },
      {
        prop: "is_teaching",
        label: "计入教学课时",
        type: "select",
        options: [
          { label: "否", value: false },
          { label: "是", value: true }
        ]
      },
      {
        prop: "is_active",
        search: true,
        label: "启用",
        type: "select",
        options: [
          { label: "停用", value: false },
          { label: "启用", value: true }
        ]
      }
    ]
  },
  major: {
    title: "专业",
    fields: [
      { prop: "major_no", label: "专业编号", required: true },
      { prop: "major_name", label: "专业名称", required: true, minWidth: 160 },
      {
        prop: "is_active",
        label: "启用",
        type: "select",
        options: [
          { label: "停用", value: false },
          { label: "启用", value: true }
        ]
      }
    ]
  },
  course: {
    title: "课程",
    fields: [
      { prop: "org_id", label: "归属机构", type: "select", optionsKey: "ownershipOrganization", required: true, minWidth: 160 },
      { prop: "course_no", label: "课程编号", required: true },
      { prop: "course_name", label: "课程名称", required: true },
      {
        prop: "major_id",
        label: "所属专业",
        type: "select",
        optionsKey: "major",
        search: true
      },
      {
        prop: "course_type_code",
        label: "课程类型",
        type: "select",
        required: true,
        options: [
          { label: "专业课", value: "professional" },
          { label: "公共基础课", value: "public" },
          { label: "活动课", value: "activity" },
          { label: "自习", value: "self_study" }
        ]
      },
      {prop:"required_room_type_code",label:"场地类型要求",type:"select",optionsKey:"roomType"},
      {
        prop: "is_lab_required",
        label: "需要机房／实训室",
        type: "select",
        options: [
          { label: "否", value: false },
          { label: "是", value: true }
        ]
      },
      {
        prop: "default_consecutive_periods",
        label: "默认连排节数",
        type: "number"
      },
      {
        prop: "is_active",
        label: "课程状态",
        type: "select",
        options: [
          { label: "停用", value: false },
          { label: "启用", value: true }
        ]
      }
    ]
  },
  topic: {
    title: "主题",
    fields: [
      { prop: "topic_name", label: "主题", required: true, search: true },
      { prop: "course", label: "课程", type: "select", optionsKey: "course" }
    ]
  },
  article: {
    title: "文章",
    fields: [
      { prop: "name", label: "编号" },
      { prop: "title", label: "标题", required: true, search: true },
      { prop: "author", label: "作者" },
      { prop: "published", label: "状态" }
    ]
  },
  teacher: {
    title: "教师",
    fields: [
      { prop: "org_id", label: "归属机构", type: "select", optionsKey: "ownershipOrganization", required: true, minWidth: 160 },
      { prop: "teacher_no", label: "教师工号", required: true, search: true },
      { prop: "full_name", label: "姓名", required: true },
      {
        prop: "gender_code",
        label: "性别",
        type: "select",
        options: [
          { label: "男", value: "male" },
          { label: "女", value: "female" },
          { label: "未说明", value: "unknown" }
        ]
      },
      { prop: "account_status", label: "账号状态", type: "select", hideInForm: true, options: [{ label: "未关联", value: "unlinked" }, { label: "已关联", value: "active" }, { label: "已停用", value: "disabled" }] },
      { prop: "login_mobile_masked", label: "登录手机号", hideInForm: true },
      { prop: "account_link_mode", label: "账号关联方式", type: "select", hideInTable: true, options: [{ label: "自动开通或关联", value: "auto" }, { label: "关联已有账号", value: "existing" }] },
      { prop: "login_mobile", label: "登录手机号", hideInTable: true },
      { prop: "email", label: "邮箱", minWidth: 190 },
      { prop: "is_head_teacher", label: "是否班主任", type: "select", search: true, options: [{ label: "是", value: true }, { label: "否", value: false }] },
      { prop: "is_labor_dispatch", label: "是否劳务派遣", type: "select", search: true, minWidth: 140, options: [{ label: "是", value: true }, { label: "否", value: false }] },
      {
        prop: "user_id",
        label: "关联账号",
        type: "select",
        optionsKey: "user",
        hideInTable: true
      },
      {
        prop: "teacher_type_code",
        search: true,
        label: "教师类型",
        type: "select",
        required: true,
        options: [
          { label: "专任", value: "full_time" },
          { label: "兼职", value: "part_time" },
          { label: "企业导师", value: "enterprise" },
          { label: "外聘", value: "external" }
        ]
      },
      {
        // 聘任职称等级（人事 hr_employee，字典 hr_title_level；职称系列固定为教师）
        prop: "title_level_code",
        search: true,
        label: "职称",
        type: "select",
        options: [
          { label: "无", value: "none" },
          { label: "初级", value: "assistant" },
          { label: "中级", value: "intermediate" },
          { label: "高级", value: "associate_senior" },
          { label: "正高级", value: "senior" }
        ]
      },
      {
        prop: "education_level_code",
        search: true,
        label: "学历",
        type: "select",
        options: [
          { label: "高中及以下", value: "high_school" },
          { label: "大专", value: "junior_college" },
          { label: "本科", value: "bachelor" },
          { label: "硕士", value: "master" },
          { label: "博士", value: "doctor" }
        ]
      },
      {
        prop: "birth_date",
        label: "出生日期",
        type: "date",
        hideInTable: true
      },
      { prop: "hire_date", label: "入职日期", type: "date", hideInTable: true },
      {
        // 在职状态在员工（hr_employee）；企业导师、外聘教师不是员工，不填写
        prop: "employment_status_code",
        search: true,
        label: "在职状态",
        type: "select",
        options: [
          { label: "试用", value: "probation" },
          { label: "在职", value: "active" },
          { label: "停薪留职", value: "suspended" },
          { label: "离职", value: "resigned" },
          { label: "退休", value: "retired" }
        ]
      },
      {
        prop: "is_active",
        label: "是否在任",
        type: "select",
        hideInTable: true,
        options: [
          { label: "不在任", value: false },
          { label: "在任", value: true }
        ]
      }
    ]
  },
  teacherCourse: {
    title: "教师课程能力",
    searchPlaceholder: "请输入教师姓名 / 课程名称",
    fields: [
      { prop: "org_id", label: "归属机构", type: "select", optionsKey: "ownershipOrganization", required: true, minWidth: 160 },
      {
        prop: "teacher_id",
        label: "教师",
        type: "select",
        required: true,
        optionsKey: "teacher"
      },
      {
        prop: "course_id",
        label: "课程",
        type: "select",
        required: true,
        optionsKey: "course"
      },
      {
        prop: "capability_code",
        label: "课程能力",
        type: "select",
        required: true,
        options: [
          { label: "主讲", value: "primary" },
          { label: "可讲", value: "qualified" },
          { label: "可代课", value: "substitute" }
        ]
      },
      {
        prop: "is_preferred",
        label: "首选教师",
        type: "select",
        options: [
          { label: "否", value: false },
          { label: "是", value: true }
        ]
      }
    ]
  },
  room: {
    title: "教室场地",
    fields: [
      { prop: "org_id", label: "归属机构", type: "select", optionsKey: "ownershipOrganization", required: true },
      { prop: "room_no", label: "场地编号" },
      { prop: "room_name", label: "场地名称", required: true },
      {
        prop: "room_type_code",
        search: true,
        label: "场地类型",
        type: "select",
        required: true,
        optionsKey: "roomType"
      },
      { prop: "capacity", label: "容纳人数", type: "number" },
      {
        prop: "is_active",
        label: "启用",
        type: "select",
        options: [
          { label: "停用", value: false },
          { label: "启用", value: true }
        ]
      }
    ]
  },
  class: {
    title: "班级",
    fields: [
      { prop: "class_no", label: "班级编号", required: true },
      { prop: "class_name", label: "班级名称", required: true },
      {
        prop: "org_id",
        label: "所属学校/校区",
        type: "select",
        optionsKey: "ownershipOrganization",
        required: true,
        hideInTable: true
      },
      {
        prop: "org_name",
        label: "所属学校/校区",
        minWidth: 160,
        hideInForm: true
      },
      {
        prop: "cohort",
        label: "届（入学年份）",
        type: "number",
        required: true
      },
      { prop: "major_names", label: "专业", hideInForm: true, minWidth: 220 },
      { prop: "grade_level", label: "当前年级", type: "number" },
      {
        prop: "head_teacher_id",
        label: "班主任",
        type: "select",
        optionsKey: "teacher"
      },
      {
        prop: "head_teacher_category_code",
        label: "班主任类别",
        type: "select",
        options: [
          { label: "未设置", value: "unassigned" },
          { label: "专职班主任（首班）", value: "full_time_first" },
          { label: "专职班主任（次班）", value: "full_time_second" },
          { label: "兼职班主任", value: "part_time" }
        ]
      },
      {
        prop: "student_count",
        label: "在班人数",
        type: "number",
        hideInForm: true
      },
      {
        prop: "default_room_id",
        label: "固定教室",
        type: "select",
        optionsKey: "room"
      },
      {
        prop: "is_active",
        label: "班级状态",
        type: "select",
        options: [
          { label: "停用", value: false },
          { label: "启用", value: true }
        ]
      }
    ]
  },
  classMajor: {
    title: "班级专业",
    fields: [
      {
        prop: "class_id",
        label: "班级",
        type: "select",
        required: true,
        optionsKey: "class"
      },
      {
        prop: "major_id",
        label: "专业",
        type: "select",
        required: true,
        optionsKey: "major"
      },
      {
        prop: "is_primary",
        label: "主专业",
        type: "select",
        options: [
          { label: "否", value: false },
          { label: "是", value: true }
        ]
      },

      { prop: "group_name", label: "专业方向组" },
      { prop: "group_size", label: "组人数", type: "number", hideInForm: true }
    ]
  },
  studentMajor: {
    title: "班内学生专业",
    searchPlaceholder: "请输入学号 / 学生姓名",
    fields: [
      { prop: "student_no", label: "学号", hideInForm: true },
      { prop: "full_name", label: "学生姓名", hideInForm: true },
      {
        prop: "class_id",
        label: "班级",
        type: "select",
        optionsKey: "class",
        search: true,
        hideInForm: true
      },
      { prop: "major_name", label: "专业", hideInForm: true },
      {
        prop: "major_id",
        label: "专业",
        type: "select",
        optionsKey: "major",
        required: true,
        search: true,
        hideInTable: true
      }
    ]
  },
  classHeadTeacher: {
    title: "班主任任职",
    fields: [
      {
        prop: "class_id",
        label: "班级",
        type: "select",
        required: true,
        optionsKey: "class",
        search: true
      },
      {
        prop: "teacher_id",
        label: "教师",
        type: "select",
        required: true,
        optionsKey: "teacher"
      },
      {
        prop: "category_code", label: "班主任类别", type: "select",
        options: [
          { label: "未设置", value: "unassigned" },
          { label: "专职班主任（首班）", value: "full_time_first" },
          { label: "专职班主任（次班）", value: "full_time_second" },
          { label: "兼职班主任", value: "part_time" }
        ]
      },
      { prop: "valid_from", label: "开始日期", type: "date", required: true },
      { prop: "valid_to", label: "结束日期", type: "date" }
    ]
  },
  teacherScheduleProfile: {
    title: "教师排课配置",
    searchPlaceholder: "请输入教师姓名 / 教师编号",
    fields: [
      {
        prop: "teacher_id",
        label: "教师",
        type: "select",
        required: true,
        optionsKey: "teacher",
        search: true
      },
      {
        prop: "can_teach_offline",
        label: "可线下授课",
        type: "select",
        options: [
          { label: "否", value: false },
          { label: "是", value: true }
        ]
      },
      {
        prop: "can_teach_online",
        label: "可线上授课",
        type: "select",
        options: [
          { label: "否", value: false },
          { label: "是", value: true }
        ]
      },
      { prop: "max_online_classes", label: "最多线上班级数", type: "number" },
      { prop: "max_weekly_periods", label: "每周最多课时", type: "number" },
      {
        prop: "is_active",
        label: "启用",
        type: "select",
        options: [
          { label: "停用", value: false },
          { label: "启用", value: true }
        ]
      }
    ]
  },
  courseOffering: {
    title: "开课计划",
    searchPlaceholder: "请输入开课编号 / 联班组编号 / 班级 / 课程 / 教师",
    fields: [
      { prop: "org_id", label: "归属机构", type: "select", optionsKey: "ownershipOrganization", required: true, minWidth: 160 },
      { prop: "offering_no", label: "开课编号", required: true, minWidth: 150 },
      {
        prop: "term_id",
        label: "学期",
        type: "select",
        required: true,
        optionsKey: "term",
        search: true
      },
      {
        prop: "class_id",
        label: "班级",
        type: "select",
        required: true,
        optionsKey: "class",
        search: true
      },
      {
        prop: "target_scope_code",
        label: "授课对象",
        type: "select",
        required: true,
        options: [
          { label: "整班", value: "whole_class" },
          { label: "专业方向组", value: "major_group" }
        ]
      },
      {
        prop: "class_major_id",
        label: "专业方向组",
        type: "select",
        optionsKey: "classMajor",
        hideInTable: true
      },
      {
        prop: "course_id",
        label: "课程",
        type: "select",
        required: true,
        optionsKey: "course",
        search: true
      },
      {prop:"expected_student_count",label:"计划预计人数",type:"number",hideInTable:true},
      { prop: "weekly_periods", label: "周课时", type: "number" },
      {
        prop: "total_periods",
        label: "学期总课时",
        type: "number",
        hideInTable: true
      },
      {
        prop: "lead_teacher_id",
        label: "主讲教师",
        type: "select",
        optionsKey: "teacher",
        search: true
      },
      {
        prop: "assistant_teacher_id",
        label: "协助教师",
        hideInTable: true,
        type: "select",
        optionsKey: "teacher"
      },
      {
        prop: "delivery_mode_code",
        label: "授课方式",
        hideInTable: true,
        type: "select",
        required: true,
        options: [
          { label: "线下", value: "offline" },
          { label: "线上", value: "online" },
          { label: "线上联班", value: "online_joint" }
        ]
      },
      { prop: "joint_group_no", label: "联班组编号（线下或线上）", hideInTable: true },
      {
        prop: "is_lab_required",
        label: "需要机房",
        type: "select",
        options: [
          { label: "继承课程设置", value: null as unknown as boolean },
          { label: "否", value: false },
          { label: "是", value: true }
        ],
        hideInTable: true
      },
      {
        prop: "consecutive_periods",
        label: "连排节数",
        type: "number",
        hideInTable: true
      },
      {
        prop: "fixed_room_id",
        label: "固定场地",
        type: "select",
        optionsKey: "room",
        search: true
      },
      { prop: "priority", label: "排课优先级", type: "number" },
      {
        prop: "status_code",
        label: "状态",
        search: true,
        type: "select",
        required: true,
        options: [
          { label: "草稿", value: "draft" },
          { label: "已确认", value: "ready" },
          { label: "已停用", value: "disabled" }
        ]
      }
    ]
  },
  offeringTeacher: {
    title: "任课教师",
    fields: [
      {
        prop: "offering_id",
        label: "开课计划",
        type: "select",
        required: true,
        optionsKey: "courseOffering",
        search: true
      },
      {
        prop: "teacher_id",
        label: "教师",
        type: "select",
        required: true,
        optionsKey: "teacher"
      },
      {
        prop: "teacher_role_code",
        label: "任课角色",
        type: "select",
        required: true,
        options: [
          { label: "主讲", value: "lead" },
          { label: "协助", value: "assistant" }
        ]
      },
      { prop: "valid_from", label: "开始日期", type: "date", required: true },
      { prop: "valid_to", label: "结束日期", type: "date" }
    ]
  },
  teacherUnavailable: {
    title: "教师不可排时间",
    fields: [
      {
        prop: "term_id",
        label: "学期",
        type: "select",
        required: true,
        optionsKey: "term"
      },
      {
        prop: "teacher_id",
        label: "教师",
        type: "select",
        required: true,
        optionsKey: "teacher"
      },
      {
        prop: "weekday",
        label: "星期",
        type: "select",
        required: true,
        options: [
          { label: "星期一", value: 1 },
          { label: "星期二", value: 2 },
          { label: "星期三", value: 3 },
          { label: "星期四", value: 4 },
          { label: "星期五", value: 5 },
          { label: "星期六", value: 6 },
          { label: "星期日", value: 7 }
        ]
      },
      {
        prop: "time_slot_id",
        label: "节次",
        type: "select",
        required: true,
        optionsKey: "timeSlot"
      },
      { prop: "reason", label: "原因", minWidth: 180 }
    ]
  },
  schedulingRule: {
    title: "排课规则",
    fields: [
      {
        prop: "term_id",
        label: "学期",
        type: "select",
        required: true,
        optionsKey: "term"
      },
      { prop: "rule_no", label: "规则编号", required: true },
      { prop: "rule_name", label: "规则名称", required: true, minWidth: 180 },
      {
        prop: "rule_type_code",
        label: "约束类型",
        type: "select",
        required: true,
        options: [
          { label: "硬约束", value: "hard" },
          { label: "软约束", value: "soft" }
        ]
      },
      {
        prop: "is_active",
        label: "启用",
        type: "select",
        options: [
          { label: "停用", value: false },
          { label: "启用", value: true }
        ]
      },
      { prop: "weight", label: "权重", type: "number" },
      { prop: "description", label: "说明", type: "textarea", minWidth: 220 }
    ]
  },
  courseSchedule: {
    title: "课表",
    fields: [
      { prop: "name", label: "编号", minWidth: 140 },
      { prop: "title", label: "标题", minWidth: 200, search: true },
      {
        prop: "student_group",
        label: "班级",
        type: "select",
        optionsKey: "studentGroup",
        search: true
      },
      { prop: "course", label: "课程", type: "select", optionsKey: "course" },
      { prop: "instructor_name", label: "教师" },
      {
        prop: "instructor",
        label: "教师编号",
        type: "select",
        optionsKey: "instructor",
        hideInTable: true
      },
      { prop: "room", label: "教室", type: "select", optionsKey: "room" },
      { prop: "schedule_date", label: "日期", type: "date" },
      { prop: "from_time", label: "开始", type: "time" },
      { prop: "to_time", label: "结束", type: "time" }
    ]
  },
  courseActivity: {
    title: "课程活动",
    fields: [
      { prop: "name", label: "编号" },
      { prop: "student", label: "学生", type: "select", optionsKey: "student" },
      { prop: "course", label: "课程", type: "select", optionsKey: "course" },
      { prop: "activity_type", label: "类型" },
      { prop: "status", label: "状态" }
    ]
  },
  studentAttendance: {
    title: "学生考勤",
    fields: [
      { prop: "name", label: "编号", minWidth: 140 },
      { prop: "student_name", label: "学生", search: true },
      {
        prop: "student",
        label: "学生编号",
        type: "select",
        optionsKey: "student",
        hideInTable: true
      },
      {
        prop: "student_group",
        label: "班级",
        type: "select",
        optionsKey: "studentGroup",
        search: true
      },
      { prop: "date", label: "日期", type: "date", search: true },
      {
        prop: "status",
        label: "状态",
        type: "select",
        search: true,
        options: [
          { label: "出勤", value: "出勤" },
          { label: "缺勤", value: "缺勤" },
          { label: "请假", value: "请假" }
        ]
      },
      {
        prop: "course_schedule",
        label: "课表",
        type: "select",
        optionsKey: "courseSchedule"
      }
    ]
  },
  studentLeave: {
    title: "请假申请",
    fields: [
      { prop: "name", label: "编号", minWidth: 140 },
      { prop: "student_name", label: "学生", search: true },
      {
        prop: "student",
        label: "学生编号",
        type: "select",
        optionsKey: "student",
        hideInTable: true
      },
      { prop: "from_date", label: "开始", type: "date" },
      { prop: "to_date", label: "结束", type: "date" },
      { prop: "total_leave_days", label: "天数", type: "number" },
      { prop: "reason", label: "事由", type: "textarea", minWidth: 180 },
      {
        prop: "status",
        label: "状态",
        type: "select",
        search: true,
        options: [
          { label: "待审批", value: "待审批" },
          { label: "已批准", value: "已批准" },
          { label: "已驳回", value: "已驳回" }
        ]
      }
    ]
  },
  assessmentGroup: {
    title: "考核分组",
    fields: [
      {
        prop: "assessment_group_name",
        label: "名称",
        required: true,
        search: true
      }
    ]
  },
  assessmentCriteria: {
    title: "考核标准",
    fields: [
      {
        prop: "assessment_criteria",
        label: "标准",
        required: true,
        search: true
      }
    ]
  },
  assessmentPlan: {
    title: "考核计划",
    fields: [
      { prop: "name", label: "编号", minWidth: 140 },
      {
        prop: "assessment_name",
        label: "名称",
        required: true,
        search: true,
        minWidth: 160
      },
      { prop: "course", label: "课程", type: "select", optionsKey: "course" },
      {
        prop: "student_group",
        label: "班级",
        type: "select",
        optionsKey: "studentGroup"
      },
      {
        prop: "assessment_group",
        label: "考核分组",
        type: "select",
        optionsKey: "assessmentGroup"
      },
      { prop: "schedule_date", label: "日期", type: "date" },
      { prop: "room", label: "教室", type: "select", optionsKey: "room" }
    ]
  },
  assessmentResult: {
    title: "考核成绩",
    fields: [
      { prop: "name", label: "编号", minWidth: 140 },
      { prop: "student_name", label: "学生", search: true },
      { prop: "course", label: "课程", search: true },
      { prop: "assessment_group", label: "考试" },
      { prop: "total_score", label: "得分", type: "number" },
      { prop: "maximum_score", label: "满分", type: "number" },
      { prop: "grade", label: "等级" }
    ]
  },
  gradingScale: {
    title: "评分量表",
    fields: [
      {
        prop: "grading_scale_name",
        label: "名称",
        required: true,
        search: true
      },
      { prop: "intervals", label: "区间", minWidth: 280 }
    ]
  },
  quiz: {
    title: "测验",
    fields: [
      { prop: "name", label: "编号" },
      { prop: "title", label: "标题", required: true, search: true },
      { prop: "passing_score", label: "及格分", type: "number" },
      { prop: "max_attempts", label: "次数", type: "number" }
    ]
  },
  question: {
    title: "试题",
    fields: [
      { prop: "name", label: "编号" },
      {
        prop: "question",
        label: "题目",
        required: true,
        search: true,
        minWidth: 260
      },
      { prop: "question_type", label: "题型" },
      { prop: "marks", label: "分值", type: "number" }
    ]
  },
  feeCategory: {
    title: "收费项目",
    // 后端 `/api/ar/fee-items` 的 keyword 只匹配项目编号与名称，故不再另出「项目名称」搜索框
    searchPlaceholder: "请输入项目编号 / 项目名称",
    fields: [
      { prop: "item_no", label: "项目编号", minWidth: 140 },
      { prop: "item_name", label: "项目名称", required: true },
      {
        prop: "item_type_code",
        label: "项目类型",
        type: "select",
        search: true,
        options: [
          { label: "学费", value: "tuition" },
          { label: "住宿费", value: "accommodation" },
          { label: "教材费", value: "textbook" },
          { label: "代收费", value: "agency" },
          { label: "押金", value: "deposit" },
          { label: "其他", value: "other" }
        ]
      },
      {
        prop: "is_refundable",
        label: "可退",
        type: "select",
        options: [
          { label: "否", value: false },
          { label: "是", value: true }
        ]
      },
      {
        prop: "is_active",
        label: "启用",
        type: "select",
        search: true,
        options: [
          { label: "停用", value: false },
          { label: "启用", value: true }
        ]
      }
    ]
  },
  feeStructure: {
    title: "收费标准",
    // 教育侧 `/api/education/fee/standards`：标准 + edu_fee_standard_scope
    searchPlaceholder: "请输入标准名称",
    fields: [
      { prop: "org_id", label: "归属机构", type: "select", optionsKey: "org", required: true },
      { prop: "standard_name", label: "标准名称", required: true },
      {
        prop: "item_type_code",
        label: "项目类型",
        required: true,
        type: "select",
        search: true,
        options: [
          { label: "学费", value: "tuition" }, { label: "住宿费", value: "accommodation" },
          { label: "教材费", value: "textbook" }, { label: "代收费", value: "agency" },
          { label: "餐费", value: "meal" }, { label: "生活费", value: "living" },
          { label: "押金", value: "deposit" }, { label: "其他", value: "other" }
        ]
      },
      { prop: "unit_price", label: "每期金额（元）", type: "number", required: true, hint: "填写一名学生一个收费周期的金额。例如学费每学年6000元，填6000并选择学年；生活费每月800元，填800并选择月。" },
      { prop: "is_refundable", label: "可退", type: "select", options: [
        { label: "否", value: false }, { label: "是", value: true }
      ] },
      {
        prop: "price_model_code",
        label: "计价方式",
        hint: "学校固定收费选择固定金额即可。",
        type: "select",
        options: [
          { label: "固定金额（常用）", value: "flat" },
          { label: "单价乘数量", value: "per_unit" }
        ]
      },
      {
        prop: "billing_cycle_code",
        label: "多久收一次",
        required: true,
        type: "select",
        search: true,
        options: [
          { label: "一次性", value: "once" },
          { label: "月", value: "month" },
          { label: "季", value: "quarter" },
          { label: "学期", value: "term" },
          { label: "学年", value: "academic_year" },
          { label: "每12个月", value: "year" }
        ]
      },
      { prop: "valid_from", label: "生效日期", type: "date", required: true, hint: "标准开始适用的日期，例如本校 2026 年秋季学期的开始日。" },
      { prop: "valid_to", label: "失效日期", type: "date", hint: "可选，不含此日。例如填 2027-09-01，表示有效至 2027-08-31；与入学届别分别设置。" },
      { prop: "scope_type_key", label: "适用范围", type: "select", required: true, search: true, hint: "按专业收费选按专业；同一专业不同年级金额不同，选按年级与专业。小范围标准优先，减免请在收费计划中设置。",
        options: [
          { label: "全体学生", value: "all" },
          { label: "按年级", value: "grade" },
          { label: "按专业", value: "major" },
          { label: "按年级与专业", value: "grade_major" },
          { label: "按班级", value: "class" },
          { label: "按特殊待遇名单", value: "treatment" },
          { label: "按指定学生", value: "student" }
        ] },
      { prop: "grade_level", label: "适用当前年级", type: "select", options: Array.from({ length: 3 }, (_, i) => ({ label: `${i + 1} 年级`, value: i + 1 })), required: true, scopeTypes: ["grade", "grade_major"], hideInTable: true,
        hint: "取学生当前所在班级的年级，不是入学年份；请先在班级资料维护准确。系统不会仅因日期变化自动升年级。" },
      { prop: "cohort", label: "入学年份（届别）", type: "number", scopeTypes: ["grade", "major", "grade_major"], hideInTable: true,
        hint: "可选。2026 表示 2026 级，优先按当前学籍的入学年份匹配；学籍缺失时取班级届别。例：2026 级电子商务一年级，填 2026、1 年级、电子商务。" },
      { prop: "major_ids", label: "适用专业", type: "select", optionsKey: "major", multiple: true,
        required: true, scopeTypes: ["major", "grade_major"], hideInTable: true },
      { prop: "class_ids", label: "适用班级", type: "select", optionsKey: "class", multiple: true,
        required: true, scopeTypes: ["class"], hideInTable: true },
      { prop: "treatment_group_id", label: "特殊待遇名单", type: "select", optionsKey: "treatmentGroup",
        required: true, scopeTypes: ["treatment"], hideInTable: true },
      { prop: "student_id", label: "指定学生", type: "select", optionsKey: "student",
        required: true, scopeTypes: ["student"], hideInTable: true },
      { prop: "scope_description", label: "适用对象", hideInForm: true, minWidth: 180 }
    ]
  },
  feeSchedule: {
    title: "收费计划",
    // 后端 `/fee/term-plans` 一次返回全部学期且不接受查询参数，筛选在前端本地完成
    searchPlaceholder: "请输入学期名称",
    fields: [
      { prop: "term_name", label: "学期", search: true },
      { prop: "start_date", label: "开始日期", type: "date" },
      { prop: "end_date", label: "结束日期", type: "date" },
      { prop: "student_count", label: "学生数", type: "number" },
      { prop: "bill_count", label: "账单数", type: "number" },
      { prop: "grand_total", label: "应收", type: "number" },
      { prop: "paid_amount", label: "已收", type: "number" },
      { prop: "outstanding_amount", label: "未收", type: "number" },
      {
        prop: "status",
        label: "状态",
        type: "select",
        search: true,
        options: [
          { label: "未出账", value: "未出账" },
          { label: "已出账", value: "已出账" }
        ]
      }
    ]
  },
  fees: {
    title: "学费单",
    // 后端 `/fee/bills` 的 keyword 只模糊匹配「账单号 / 学号 / 姓名」，
    // 学生、项目、班级因此不再各自出一个搜索框（会与关键字抢同一个后端参数）。
    searchPlaceholder: "请输入账单号 / 学号 / 姓名",
    fields: [
      { prop: "name", label: "编号", minWidth: 140 },
      { prop: "student_name", label: "学生" },
      { prop: "class_name", label: "班级" },
      { prop: "item_name", label: "项目" },
      {
        prop: "program",
        label: "专业",
        type: "select",
        optionsKey: "program"
      },
      { prop: "term_name", label: "学期" },
      { prop: "grand_total", label: "应收", type: "number" },
      { prop: "paid_amount", label: "已收", type: "number" },
      { prop: "outstanding_amount", label: "未收", type: "number" },
      {
        prop: "status",
        label: "状态",
        type: "select",
        search: true,
        multiple: true,
        options: [
          { label: "未缴", value: "未缴" },
          { label: "部分缴纳", value: "部分缴纳" },
          { label: "已缴清", value: "已缴清" },
          { label: "已免除", value: "已免除" },
          { label: "已退费", value: "已退费" },
          { label: "已作废", value: "已作废" }
        ]
      },
      { prop: "due_date", label: "到期日", type: "date" },
      { prop: "sales_invoice", label: "发票" },
      // ── 仅用于筛选（`/fee/bills` 的真实查询参数），不在表格里展示 ──
      {
        prop: "class_id",
        label: "班级",
        type: "select",
        optionsKey: "class",
        search: true,
        hideInTable: true
      },
      {
        prop: "term_id",
        label: "学期",
        type: "select",
        optionsKey: "term",
        search: true,
        hideInTable: true
      },
      {
        prop: "major_id",
        label: "专业",
        type: "select",
        optionsKey: "major",
        search: true,
        hideInTable: true
      },
      {
        prop: "only_arrears",
        label: "只看欠费",
        type: "switch",
        search: true,
        hideInTable: true
      }
    ]
  },
  paymentRecord: {
    title: "收款记录",
    searchPlaceholder: "收款单号、流水号、学号或姓名",
    fields: [
      { prop: "student_name", label: "学生", minWidth: 150 },
      { prop: "name", label: "收款单号", minWidth: 205 },
      { prop: "amount", label: "收款金额（元）", type: "number", minWidth: 145 },
      { prop: "unallocated_amount", label: "未分配余额（元）", type: "number", minWidth: 155 },
      { prop: "mode", label: "收款方式", type: "select", search: true, options: [
        { label: "微信", value: "wechat" }, { label: "支付宝", value: "alipay" },
        { label: "银行转账", value: "bank_transfer" }, { label: "现金", value: "cash" }, { label: "刷卡", value: "pos" }
      ] },
      { prop: "payment_date", label: "到账时间", type: "date", minWidth: 175 },
      { prop: "reference", label: "交易流水号", minWidth: 180 },
      { prop: "paid_at_start", label: "到账日期起", type: "date", search: true, hideInTable: true },
      { prop: "paid_at_end", label: "到账日期止", type: "date", search: true, hideInTable: true }
    ]
  },
  refundRecord: {
    title: "退费记录",
    searchPlaceholder: "退费单号或退费原因",
    fields: [
      { prop: "account_no", label: "收费户号", minWidth: 170 },
      { prop: "name", label: "退费单号", minWidth: 205 },
      { prop: "amount", label: "退费金额（元）", type: "number", minWidth: 145 },
      { prop: "status", label: "处理状态", type: "select", search: true, options: [
        { label: "待退款", value: "pending_approval" }, { label: "已批准", value: "approved" },
        { label: "已退款", value: "refunded" }, { label: "已作废", value: "rejected" }
      ] },
      { prop: "is_receivable_reduced", label: "退费后", minWidth: 165 },
      { prop: "refund_method_label", label: "退款方式" },
      { prop: "reason", label: "退费原因", minWidth: 180 },
      { prop: "created_at", label: "申请时间", type: "date", minWidth: 175 },
      { prop: "refunded_at", label: "退款时间", type: "date", minWidth: 175 },
      { prop: "refunded_at_start", label: "退款日期起", type: "date", search: true, hideInTable: true },
      { prop: "refunded_at_end", label: "退款日期止", type: "date", search: true, hideInTable: true }
    ]
  },
  salesInvoice: {
    title: "销售发票",
    fields: [
      { prop: "name", label: "发票号" },
      { prop: "student_name", label: "学生", search: true },
      { prop: "grand_total", label: "金额", type: "number" },
      { prop: "outstanding_amount", label: "未收", type: "number" },
      { prop: "status", label: "状态", search: true },
      { prop: "posting_date", label: "日期", type: "date" }
    ]
  },
  salesOrder: {
    title: "销售订单",
    fields: [
      { prop: "name", label: "订单号" },
      { prop: "student_name", label: "学生", search: true },
      { prop: "grand_total", label: "金额", type: "number" },
      { prop: "status", label: "状态" },
      { prop: "transaction_date", label: "日期", type: "date" }
    ]
  },
  schoolHouse: {
    title: "院舍",
    fields: [
      { prop: "house_name", label: "院舍名称", required: true, search: true }
    ]
  },
  /** —— 预算与收支留痕 —— */
  costCenter: financeDemoSchemas.costCenter,
  budget: financeDemoSchemas.budget,
  journalEntry: financeDemoSchemas.journalEntry,
  paymentEntry: financeDemoSchemas.paymentEntry,
  glEntry: financeDemoSchemas.glEntry,
  /** —— 报销 —— */
  expenseClaimType: financeDemoSchemas.expenseClaimType,
  expenseClaim: financeDemoSchemas.expenseClaim,
  employeeAdvance: financeDemoSchemas.employeeAdvance,
  /** —— 采购（字段/状态对齐 ERPNext Buying + Stock） —— */
  supplier: financeDemoSchemas.supplier,
  materialRequest: financeDemoSchemas.materialRequest,
  purchaseOrder: financeDemoSchemas.purchaseOrder,
  purchaseReceipt: financeDemoSchemas.purchaseReceipt,
  purchaseInvoice: financeDemoSchemas.purchaseInvoice,
  /** —— 固定资产（对齐 ERPNext Assets + 官方 zh.po） —— */
  assetCategory: financeDemoSchemas.assetCategory,
  location: financeDemoSchemas.location,
  asset: financeDemoSchemas.asset,
  assetMovement: financeDemoSchemas.assetMovement,
  assetDepreciationSchedule: financeDemoSchemas.assetDepreciationSchedule,
  assetRepair: financeDemoSchemas.assetRepair
};

export const reportMeta: Record<string, { title: string; desc: string }> = {
  absent: { title: "缺勤学生报表", desc: "缺勤记录" },
  "monthly-attendance": {
    title: "学生月度考勤表",
    desc: "按日期展示出勤/缺勤/请假"
  },
  "batch-attendance": { title: "批次考勤汇总", desc: "按班级汇总出勤情况" },
  "course-assessment": { title: "课程成绩报表", desc: "按课程查看考核得分" },
  "final-grades": { title: "最终成绩", desc: "学生课程总评" },
  "plan-status": { title: "考核计划状态", desc: "已录入成绩数量" },
  "student-fee": { title: "学生收费汇总", desc: "个人学费应收与未收" },
  "program-fee": { title: "专业收费汇总", desc: "按专业汇总学费" },
  contact: { title: "学生与监护人联系方式", desc: "学籍联系人明细" }
};
