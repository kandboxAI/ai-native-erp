import type { EduSchema } from "./schemas";
export const financeDemoSchemas = {
  costCenter: {
    title: "成本中心",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 140,
        hideInForm: false,
        required: false,
      },
      {
        prop: "cost_center_name",
        label: "名称",
        required: true,
        search: true,
        minWidth: 160,
      },
      {
        prop: "parent_id",
        label: "上级",
        type: "select",
        optionsKey: "costCenter",
      },
      {
        prop: "is_group",
        label: "分组",
        type: "select",
        options: [
          {
            label: "是",
            value: true,
          },
          {
            label: "否",
            value: false,
          },
        ],
      },
      {
        prop: "company_name",
        label: "公司",
      },
      {
        prop: "is_active",
        label: "启用",
        type: "select",
        options: [
          {
            label: "启用",
            value: true,
          },
          {
            label: "停用",
            value: false,
          },
        ],
      },
    ],
  },
  budget: {
    title: "预算",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 140,
        hideInForm: false,
        required: false,
      },
      {
        prop: "budget_target_code",
        label: "预算对象",
        type: "select",
        search: true,
        options: [
          {
            label: "成本中心",
            value: "cost_center",
          },
          {
            label: "项目",
            value: "project",
          },
        ],
      },
      {
        prop: "cost_center_id",
        label: "成本中心",
        type: "select",
        optionsKey: "costCenter",
        search: true,
        minWidth: 140,
      },
      {
        prop: "fiscal_year",
        label: "会计年度",
        search: true,
      },
      {
        prop: "account_name",
        label: "科目",
        minWidth: 160,
      },
      {
        prop: "budget_amount",
        label: "预算金额",
        type: "number",
      },
      {
        prop: "actual_amount",
        label: "已发生",
        type: "number",
        hideInForm: true,
        readonly: true,
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "已提交",
            value: "submitted",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
        ],
      },
    ],
  },
  journalEntry: {
    title: "日记账",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "凭证号",
        minWidth: 140,
        hideInForm: false,
        required: false,
      },
      {
        prop: "voucher_type_code",
        label: "类型",
        type: "select",
        search: true,
        options: [
          {
            label: "日记账分录",
            value: "journal",
          },
          {
            label: "银行分录",
            value: "bank",
          },
          {
            label: "现金分录",
            value: "cash",
          },
        ],
      },
      {
        prop: "posting_date",
        label: "过账日",
        type: "date",
      },
      {
        prop: "user_remark",
        label: "摘要",
        search: true,
        minWidth: 180,
      },
      {
        prop: "total_debit",
        label: "借方合计",
        type: "number",
      },
      {
        prop: "total_credit",
        label: "贷方合计",
        type: "number",
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            label: "已提交",
            value: "submitted",
          },
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
        ],
      },
    ],
  },
  paymentEntry: {
    title: "收付款",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "单号",
        minWidth: 140,
        hideInForm: false,
        required: false,
      },
      {
        prop: "payment_type_code",
        label: "收付类型",
        type: "select",
        search: true,
        options: [
          {
            label: "收款",
            value: "receive",
          },
          {
            label: "付款",
            value: "pay",
          },
          {
            label: "内部转账",
            value: "internal_transfer",
          },
        ],
      },
      {
        prop: "party_name",
        label: "往来单位",
        search: true,
        minWidth: 140,
      },
      {
        prop: "posting_date",
        label: "过账日",
        type: "date",
      },
      {
        prop: "paid_amount",
        label: "金额",
        type: "number",
      },
      {
        prop: "payment_method",
        label: "支付方式",
      },
      {
        prop: "reference_no",
        label: "流水号",
        hideInTable: true,
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "已提交",
            value: "submitted",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
        ],
      },
    ],
  },
  glEntry: {
    title: "总账分录",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "分录号",
        minWidth: 140,
        hideInForm: false,
        required: false,
      },
      {
        prop: "posting_date",
        label: "过账日",
        type: "date",
      },
      {
        prop: "account_name",
        label: "科目",
        search: true,
        minWidth: 160,
      },
      {
        prop: "cost_center_id",
        label: "成本中心",
        search: true,
        type: "select",
        optionsKey: "costCenter",
      },
      {
        prop: "debit",
        label: "借方",
        type: "number",
      },
      {
        prop: "credit",
        label: "贷方",
        type: "number",
      },
      {
        prop: "voucher_type_name",
        label: "来源单据",
      },
      {
        prop: "voucher_no",
        label: "来源单号",
        minWidth: 140,
      },
      {
        prop: "remarks",
        label: "备注",
        hideInTable: true,
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            value: "draft",
            label: "草稿",
          },
          {
            value: "submitted",
            label: "已提交",
          },
          {
            value: "cancelled",
            label: "已取消",
          },
        ],
      },
    ],
  },
  expenseClaimType: {
    title: "费用类型",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        hideInForm: false,
      },
      {
        prop: "type_name",
        label: "类型名称",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "expense_account",
        label: "费用科目",
        minWidth: 160,
      },
      {
        prop: "description",
        label: "说明",
        type: "textarea",
        hideInTable: true,
      },
      {
        prop: "is_active",
        label: "启用",
        type: "select",
        options: [
          {
            label: "启用",
            value: true,
          },
          {
            label: "停用",
            value: false,
          },
        ],
      },
    ],
  },
  expenseClaim: {
    title: "费用报销",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 140,
        hideInForm: false,
        required: false,
      },
      {
        prop: "employee_name",
        label: "员工",
        required: true,
        search: true,
      },
      {
        prop: "cost_center_id",
        label: "成本中心",
        type: "select",
        optionsKey: "costCenter",
        search: true,
      },
      {
        prop: "expense_type_id",
        label: "费用类型",
        type: "select",
        optionsKey: "expenseClaimType",
        search: true,
      },
      {
        prop: "department_name",
        label: "部门",
      },
      {
        prop: "total_claimed_amount",
        label: "申报金额",
        type: "number",
      },
      {
        prop: "total_sanctioned_amount",
        label: "核准金额",
        type: "number",
      },
      {
        prop: "posting_date",
        label: "申请日",
        type: "date",
      },
      {
        prop: "remark",
        label: "事由",
        type: "textarea",
        hideInTable: true,
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "待审批",
            value: "pending",
          },
          {
            label: "已批准",
            value: "approved",
          },
          {
            label: "已拒绝",
            value: "rejected",
          },
          {
            label: "已付款",
            value: "paid",
          },
        ],
      },
    ],
  },
  employeeAdvance: {
    title: "员工预支",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 140,
        hideInForm: false,
        required: false,
      },
      {
        prop: "employee_name",
        label: "员工",
        required: true,
        search: true,
      },
      {
        prop: "purpose",
        label: "用途",
        search: true,
        minWidth: 160,
      },
      {
        prop: "advance_amount",
        label: "预支金额",
        type: "number",
      },
      {
        prop: "paid_amount",
        label: "已付金额",
        type: "number",
      },
      {
        prop: "claimed_amount",
        label: "已冲销",
        type: "number",
      },
      {
        prop: "posting_date",
        label: "申请日",
        type: "date",
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "未付",
            value: "unpaid",
          },
          {
            label: "部分付清",
            value: "partly_paid",
          },
          {
            label: "已付清",
            value: "paid",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
        ],
      },
    ],
  },
  supplier: {
    title: "供应商",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 140,
        hideInForm: false,
        required: false,
      },
      {
        prop: "supplier_name",
        label: "供应商名称",
        required: true,
        search: true,
        minWidth: 180,
      },
      {
        prop: "supplier_group_name",
        label: "供应商分组",
        search: true,
      },
      {
        prop: "supplier_type_code",
        label: "供应商类型",
        type: "select",
        options: [
          {
            label: "公司",
            value: "company",
          },
          {
            label: "个人",
            value: "individual",
          },
          {
            label: "合伙",
            value: "partnership",
          },
        ],
        required: true,
      },
      {
        prop: "country_name",
        label: "国家",
        hideInTable: true,
      },
      {
        prop: "currency_code",
        label: "结算币种",
        type: "select",
        options: [
          {
            label: "CNY",
            value: "CNY",
          },
          {
            label: "USD",
            value: "USD",
          },
        ],
      },
      {
        prop: "is_active",
        label: "停用",
        type: "select",
        options: [
          {
            label: "启用",
            value: true,
          },
          {
            label: "停用",
            value: false,
          },
        ],
      },
    ],
  },
  materialRequest: {
    title: "物料申请",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 160,
        hideInForm: false,
        required: false,
      },
      {
        prop: "title",
        label: "标题",
        search: true,
        minWidth: 160,
      },
      {
        prop: "request_type_code",
        label: "用途",
        type: "select",
        search: true,
        required: true,
        options: [
          {
            label: "采购",
            value: "purchase",
          },
          {
            label: "物料调拨",
            value: "material_transfer",
          },
          {
            label: "物料领用",
            value: "material_issue",
          },
          {
            label: "生产",
            value: "manufacture",
          },
          {
            label: "外协",
            value: "subcontracting",
          },
          {
            label: "客户提供",
            value: "customer_provided",
          },
        ],
      },
      {
        prop: "company_name",
        label: "公司",
        required: true,
      },
      {
        prop: "transaction_date",
        label: "业务日期",
        type: "date",
        required: true,
      },
      {
        prop: "schedule_date",
        label: "需求日期",
        type: "date",
      },
      {
        prop: "warehouse_name",
        label: "目标仓库",
        hideInTable: true,
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "已提交",
            value: "submitted",
          },
          {
            label: "已停止",
            value: "stopped",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
          {
            label: "待处理",
            value: "pending",
          },
          {
            label: "部分订购",
            value: "partially_ordered",
          },
          {
            label: "部分收货",
            value: "partially_received",
          },
          {
            label: "已订购",
            value: "ordered",
          },
          {
            label: "已领用",
            value: "issued",
          },
          {
            label: "已调拨",
            value: "transferred",
          },
          {
            label: "已收货",
            value: "received",
          },
        ],
      },
    ],
    children: [
      {
        prop: "items",
        title: "明细",
        fields: [
          {
            prop: "item_no",
            label: "物料编码",
            type: "input",
            required: true,
            minWidth: 140,
          },
          {
            prop: "item_name",
            label: "物料名称",
            minWidth: 140,
          },
          {
            prop: "qty",
            label: "数量",
            type: "number",
            required: true,
            minWidth: 90,
          },
          {
            prop: "uom",
            label: "单位",
            required: true,
            minWidth: 80,
          },
          {
            prop: "warehouse_name",
            label: "目标仓库",
            minWidth: 120,
          },
          {
            prop: "schedule_date",
            label: "需求日期",
            type: "date",
            required: true,
            minWidth: 120,
          },
          {
            prop: "rate",
            label: "单价",
            type: "number",
            minWidth: 100,
          },
          {
            prop: "amount",
            label: "金额",
            type: "number",
            minWidth: 110,
            hideInForm: true,
          },
        ],
      },
    ],
  },
  purchaseOrder: {
    title: "采购订单",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 160,
        hideInForm: false,
        required: false,
      },
      {
        prop: "supplier_id",
        label: "供应商",
        type: "select",
        optionsKey: "supplier",
        required: true,
        hideInTable: true,
      },
      {
        prop: "supplier_name_snapshot",
        label: "供应商名称",
        search: true,
        minWidth: 160,
        hideInForm: true,
        required: false,
      },
      {
        prop: "company_name",
        label: "公司",
        required: true,
        hideInTable: true,
      },
      {
        prop: "transaction_date",
        label: "日期",
        type: "date",
        required: true,
      },
      {
        prop: "schedule_date",
        label: "需求日期",
        type: "date",
      },
      {
        prop: "currency_code",
        label: "币种",
        type: "select",
        options: [
          {
            label: "CNY",
            value: "CNY",
          },
          {
            label: "USD",
            value: "USD",
          },
        ],
        required: true,
        hideInTable: true,
      },
      {
        prop: "conversion_rate",
        label: "汇率",
        type: "number",
        hideInTable: true,
      },
      {
        prop: "total_qty",
        label: "总数量",
        type: "number",
        readonly: true,
      },
      {
        prop: "grand_total",
        label: "合计",
        type: "number",
        readonly: true,
      },
      {
        prop: "per_received",
        label: "收货进度%",
        type: "number",
      },
      {
        prop: "per_billed",
        label: "开票进度%",
        type: "number",
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        required: true,
        options: [
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "挂起",
            value: "on_hold",
          },
          {
            label: "待收货并开票",
            value: "to_receive_and_bill",
          },
          {
            label: "待开票",
            value: "to_bill",
          },
          {
            label: "待收货",
            value: "to_receive",
          },
          {
            label: "已完成",
            value: "completed",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
          {
            label: "已关闭",
            value: "closed",
          },
          {
            label: "已交付",
            value: "delivered",
          },
        ],
      },
    ],
    children: [
      {
        prop: "items",
        title: "明细",
        fields: [
          {
            prop: "item_no",
            label: "物料编码",
            type: "input",
            required: true,
            minWidth: 140,
          },
          {
            prop: "item_name",
            label: "物料名称",
            minWidth: 140,
          },
          {
            prop: "qty",
            label: "数量",
            type: "number",
            required: true,
            minWidth: 90,
          },
          {
            prop: "uom",
            label: "单位",
            minWidth: 80,
          },
          {
            prop: "rate",
            label: "单价",
            type: "number",
            minWidth: 100,
          },
          {
            prop: "amount",
            label: "金额",
            type: "number",
            minWidth: 110,
            hideInForm: true,
          },
          {
            prop: "warehouse_name",
            label: "仓库",
            minWidth: 120,
          },
          {
            prop: "schedule_date",
            label: "需求日期",
            type: "date",
            minWidth: 120,
          },
          {
            prop: "material_request_id",
            label: "物料申请",
            minWidth: 140,
            hideInTable: true,
            type: "select",
            optionsKey: "materialRequest",
          },
        ],
      },
    ],
  },
  purchaseReceipt: {
    title: "采购入库",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 160,
        hideInForm: false,
        required: false,
      },
      {
        prop: "supplier_id",
        label: "供应商",
        type: "select",
        optionsKey: "supplier",
        required: true,
        hideInTable: true,
      },
      {
        prop: "supplier_name_snapshot",
        label: "供应商名称",
        search: true,
        minWidth: 160,
        hideInForm: true,
        required: false,
      },
      {
        prop: "company_name",
        label: "公司",
        required: true,
        hideInTable: true,
      },
      {
        prop: "posting_date",
        label: "日期",
        type: "date",
        required: true,
      },
      {
        prop: "posting_time",
        label: "过账时间",
        type: "time",
        hideInTable: true,
      },
      {
        prop: "warehouse_name",
        label: "验收仓库",
        hideInTable: true,
      },
      {
        prop: "currency_code",
        label: "币种",
        type: "select",
        options: [
          {
            label: "CNY",
            value: "CNY",
          },
          {
            label: "USD",
            value: "USD",
          },
        ],
        hideInTable: true,
      },
      {
        prop: "total_qty",
        label: "总数量",
        type: "number",
        readonly: true,
      },
      {
        prop: "grand_total",
        label: "合计",
        type: "number",
        readonly: true,
      },
      {
        prop: "per_billed",
        label: "开票进度%",
        type: "number",
      },
      {
        prop: "is_return",
        label: "是否退货",
        type: "select",
        options: [
          {
            label: "是",
            value: true,
          },
          {
            label: "否",
            value: false,
          },
        ],
        hideInTable: true,
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        required: true,
        options: [
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "部分开票",
            value: "partly_billed",
          },
          {
            label: "待开票",
            value: "to_bill",
          },
          {
            label: "已完成",
            value: "completed",
          },
          {
            label: "退货",
            value: "return",
          },
          {
            label: "已开退货单",
            value: "return_issued",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
          {
            label: "已关闭",
            value: "closed",
          },
        ],
      },
    ],
    children: [
      {
        prop: "items",
        title: "明细",
        fields: [
          {
            prop: "item_no",
            label: "物料编码",
            type: "input",
            required: true,
            minWidth: 140,
          },
          {
            prop: "item_name",
            label: "物料名称",
            minWidth: 140,
          },
          {
            prop: "qty",
            label: "数量",
            type: "number",
            required: true,
            minWidth: 90,
          },
          {
            prop: "uom",
            label: "单位",
            minWidth: 80,
          },
          {
            prop: "rate",
            label: "单价",
            type: "number",
            minWidth: 100,
          },
          {
            prop: "amount",
            label: "金额",
            type: "number",
            minWidth: 110,
            hideInForm: true,
          },
          {
            prop: "warehouse_name",
            label: "仓库",
            minWidth: 120,
          },
          {
            prop: "schedule_date",
            label: "需求日期",
            type: "date",
            minWidth: 120,
          },
          {
            prop: "material_request_id",
            label: "物料申请",
            minWidth: 140,
            hideInTable: true,
            type: "select",
            optionsKey: "materialRequest",
          },
          {
            prop: "purchase_order_id",
            label: "采购订单",
            minWidth: 140,
            hideInTable: true,
            type: "select",
            optionsKey: "purchaseOrder",
          },
          {
            prop: "received_qty",
            label: "实收数量",
            type: "number",
            minWidth: 100,
          },
          {
            prop: "rejected_qty",
            label: "拒收数量",
            type: "number",
            minWidth: 100,
          },
        ],
      },
    ],
  },
  purchaseInvoice: {
    title: "采购发票",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 160,
        hideInForm: false,
        required: false,
      },
      {
        prop: "supplier_id",
        label: "供应商",
        type: "select",
        optionsKey: "supplier",
        required: true,
        hideInTable: true,
      },
      {
        prop: "cost_center_id",
        label: "成本中心",
        type: "select",
        optionsKey: "costCenter",
        search: true,
      },
      {
        prop: "supplier_name_snapshot",
        label: "供应商名称",
        search: true,
        minWidth: 160,
        hideInForm: true,
        required: false,
      },
      {
        prop: "company_name",
        label: "公司",
        hideInTable: true,
      },
      {
        prop: "posting_date",
        label: "过账日期",
        type: "date",
        required: true,
      },
      {
        prop: "due_date",
        label: "到期日",
        type: "date",
      },
      {
        prop: "bill_no",
        label: "供应商发票号",
        search: true,
      },
      {
        prop: "credit_to",
        label: "贷方科目",
        hideInTable: true,
        required: true,
      },
      {
        prop: "currency_code",
        label: "币种",
        type: "select",
        options: [
          {
            label: "CNY",
            value: "CNY",
          },
          {
            label: "USD",
            value: "USD",
          },
        ],
        hideInTable: true,
      },
      {
        prop: "total_qty",
        label: "总数量",
        type: "number",
        readonly: true,
      },
      {
        prop: "grand_total",
        label: "合计",
        type: "number",
        readonly: true,
      },
      {
        prop: "outstanding_amount",
        label: "未付金额",
        type: "number",
      },
      {
        prop: "is_return",
        label: "是否退货",
        type: "select",
        options: [
          {
            label: "是",
            value: true,
          },
          {
            label: "否",
            value: false,
          },
        ],
        hideInTable: true,
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "退货",
            value: "return",
          },
          {
            label: "已开借记单",
            value: "debit_note_issued",
          },
          {
            label: "已提交",
            value: "submitted",
          },
          {
            label: "已付款",
            value: "paid",
          },
          {
            label: "部分付款",
            value: "partly_paid",
          },
          {
            label: "未付款",
            value: "unpaid",
          },
          {
            label: "逾期",
            value: "overdue",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
          {
            label: "内部转账",
            value: "internal_transfer",
          },
        ],
      },
    ],
    children: [
      {
        prop: "items",
        title: "明细",
        fields: [
          {
            prop: "item_no",
            label: "物料编码",
            type: "input",
            required: true,
            minWidth: 140,
          },
          {
            prop: "item_name",
            label: "物料名称",
            minWidth: 140,
          },
          {
            prop: "qty",
            label: "数量",
            type: "number",
            required: true,
            minWidth: 90,
          },
          {
            prop: "uom",
            label: "单位",
            minWidth: 80,
          },
          {
            prop: "rate",
            label: "单价",
            type: "number",
            minWidth: 100,
          },
          {
            prop: "amount",
            label: "金额",
            type: "number",
            minWidth: 110,
            hideInForm: true,
          },
          {
            prop: "warehouse_name",
            label: "仓库",
            minWidth: 120,
          },
          {
            prop: "material_request_id",
            label: "物料申请",
            minWidth: 140,
            hideInTable: true,
            type: "select",
            optionsKey: "materialRequest",
          },
          {
            prop: "purchase_order_id",
            label: "采购订单",
            minWidth: 140,
            hideInTable: true,
            type: "select",
            optionsKey: "purchaseOrder",
          },
          {
            prop: "purchase_receipt_id",
            label: "采购入库",
            minWidth: 140,
            hideInTable: true,
            type: "select",
            optionsKey: "purchaseReceipt",
          },
        ],
      },
    ],
  },
  assetCategory: {
    title: "资产类别",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        hideInForm: false,
      },
      {
        prop: "asset_category_name",
        label: "资产类别名称",
        required: true,
        search: true,
        minWidth: 160,
      },
      {
        prop: "is_cwip_accounting",
        label: "启用在建工程核算",
        type: "select",
        options: [
          {
            label: "是",
            value: true,
          },
          {
            label: "否",
            value: false,
          },
        ],
        hideInTable: true,
      },
      {
        prop: "is_non_depreciable",
        label: "不计提折旧",
        type: "select",
        options: [
          {
            label: "是",
            value: true,
          },
          {
            label: "否",
            value: false,
          },
        ],
        hideInTable: true,
      },
      {
        prop: "is_active",
        label: "启用",
        type: "select",
        options: [
          {
            label: "启用",
            value: true,
          },
          {
            label: "停用",
            value: false,
          },
        ],
      },
    ],
    children: [
      {
        prop: "accounts",
        title: "科目",
        fields: [
          {
            prop: "company_name",
            label: "公司",
            required: true,
            minWidth: 140,
          },
          {
            prop: "fixed_asset_account",
            label: "固定资产科目",
            required: true,
            minWidth: 160,
          },
          {
            prop: "accumulated_depreciation_account",
            label: "累计折旧科目",
            minWidth: 160,
          },
          {
            prop: "depreciation_expense_account",
            label: "折旧费用科目",
            minWidth: 160,
          },
        ],
      },
      {
        prop: "finance_books",
        title: "账簿",
        fields: [
          {
            prop: "finance_book_name",
            label: "账簿",
            minWidth: 120,
          },
          {
            prop: "depreciation_method_code",
            label: "折旧方法",
            type: "select",
            options: [
              {
                label: "直线法",
                value: "straight_line",
              },
              {
                label: "双倍余额递减法",
                value: "double_declining_balance",
              },
              {
                label: "余额递减法",
                value: "written_down_value",
              },
              {
                label: "手工",
                value: "manual",
              },
            ],
            required: true,
            minWidth: 140,
          },
          {
            prop: "total_number_of_depreciations",
            label: "折旧期数",
            type: "number",
            required: true,
            minWidth: 100,
          },
          {
            prop: "frequency_of_depreciation",
            label: "折旧频率(月)",
            type: "number",
            required: true,
            minWidth: 110,
          },
          {
            prop: "depreciation_start_date",
            label: "折旧过账日",
            type: "date",
            minWidth: 120,
          },
        ],
      },
    ],
  },
  location: {
    title: "地点",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        hideInForm: false,
      },
      {
        prop: "location_name",
        label: "地点名称",
        required: true,
        search: true,
        minWidth: 160,
      },
      {
        prop: "parent_id",
        label: "上级地点",
        type: "select",
        optionsKey: "location",
      },
      {
        prop: "is_group",
        label: "是否分组",
        type: "select",
        options: [
          {
            label: "是",
            value: true,
          },
          {
            label: "否",
            value: false,
          },
        ],
      },
      {
        prop: "is_container",
        label: "是否容器",
        type: "select",
        options: [
          {
            label: "是",
            value: true,
          },
          {
            label: "否",
            value: false,
          },
        ],
        hideInTable: true,
      },
      {
        prop: "is_active",
        label: "启用",
        type: "select",
        options: [
          {
            label: "启用",
            value: true,
          },
          {
            label: "停用",
            value: false,
          },
        ],
      },
    ],
  },
  asset: {
    title: "资产",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 160,
        hideInForm: false,
        required: false,
      },
      {
        prop: "asset_name",
        label: "资产名称",
        required: true,
        search: true,
        minWidth: 160,
      },
      {
        prop: "item_no",
        label: "物料编码",
        type: "input",
        required: true,
        hideInTable: true,
      },
      {
        prop: "asset_category_id",
        label: "资产类别",
        type: "select",
        optionsKey: "assetCategory",
        search: true,
      },
      {
        prop: "company_name",
        label: "公司",
        required: true,
        hideInTable: true,
      },
      {
        prop: "location_id",
        label: "地点",
        type: "select",
        optionsKey: "location",
        required: true,
      },
      {
        prop: "custodian_name",
        label: "保管人",
      },
      {
        prop: "cost_center_id",
        label: "成本中心",
        type: "select",
        optionsKey: "costCenter",
        hideInTable: true,
      },
      {
        prop: "department_name",
        label: "部门",
        hideInTable: true,
      },
      {
        prop: "purchase_date",
        label: "购置日期",
        type: "date",
        required: true,
      },
      {
        prop: "available_for_use_date",
        label: "启用日期",
        type: "date",
        hideInTable: true,
      },
      {
        prop: "net_purchase_amount",
        label: "购置净值",
        type: "number",
      },
      {
        prop: "value_after_depreciation",
        label: "折旧后价值",
        type: "number",
      },
      {
        prop: "can_depreciate",
        label: "计算折旧",
        type: "select",
        options: [
          {
            label: "是",
            value: true,
          },
          {
            label: "否",
            value: false,
          },
        ],
        hideInTable: true,
      },
      {
        prop: "opening_accumulated_depreciation",
        label: "期初累计折旧",
        type: "number",
        hideInTable: true,
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "已提交",
            value: "submitted",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
          {
            label: "部分折旧",
            value: "partially_depreciated",
          },
          {
            label: "已提足折旧",
            value: "fully_depreciated",
          },
          {
            label: "已出售",
            value: "sold",
          },
          {
            label: "已报废",
            value: "scrapped",
          },
          {
            label: "维修中",
            value: "in_maintenance",
          },
          {
            label: "故障",
            value: "out_of_order",
          },
          {
            label: "领用",
            value: "issue",
          },
          {
            label: "收回",
            value: "receipt",
          },
          {
            label: "已资本化",
            value: "capitalized",
          },
          {
            label: "在建工程",
            value: "work_in_progress",
          },
        ],
      },
    ],
    children: [
      {
        prop: "finance_books",
        title: "账簿",
        fields: [
          {
            prop: "finance_book_name",
            label: "账簿",
            minWidth: 120,
          },
          {
            prop: "depreciation_method_code",
            label: "折旧方法",
            type: "select",
            options: [
              {
                label: "直线法",
                value: "straight_line",
              },
              {
                label: "双倍余额递减法",
                value: "double_declining_balance",
              },
              {
                label: "余额递减法",
                value: "written_down_value",
              },
              {
                label: "手工",
                value: "manual",
              },
            ],
            required: true,
            minWidth: 140,
          },
          {
            prop: "total_number_of_depreciations",
            label: "折旧期数",
            type: "number",
            required: true,
            minWidth: 100,
          },
          {
            prop: "frequency_of_depreciation",
            label: "折旧频率(月)",
            type: "number",
            required: true,
            minWidth: 110,
          },
          {
            prop: "depreciation_start_date",
            label: "折旧过账日",
            type: "date",
            minWidth: 120,
          },
          {
            prop: "value_after_depreciation",
            label: "折旧后价值",
            type: "number",
            minWidth: 120,
          },
        ],
      },
    ],
  },
  assetMovement: {
    title: "资产变动",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 180,
        hideInForm: false,
        required: false,
      },
      {
        prop: "company_name",
        label: "公司",
        required: true,
      },
      {
        prop: "purpose_code",
        label: "用途",
        type: "select",
        search: true,
        required: true,
        options: [
          {
            label: "领用",
            value: "issue",
          },
          {
            label: "收回",
            value: "receipt",
          },
          {
            label: "转移",
            value: "transfer",
          },
          {
            label: "转移并领用",
            value: "transfer_and_issue",
          },
        ],
      },
      {
        prop: "transaction_date",
        label: "业务日期",
        type: "date",
        required: true,
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            value: "draft",
            label: "草稿",
          },
          {
            value: "submitted",
            label: "已提交",
          },
          {
            value: "cancelled",
            label: "已取消",
          },
        ],
      },
    ],
    children: [
      {
        prop: "assets",
        title: "资产明细",
        fields: [
          {
            prop: "asset_id",
            label: "资产",
            type: "select",
            optionsKey: "asset",
            required: true,
            minWidth: 160,
          },
          {
            prop: "asset_name_snapshot",
            label: "资产名称",
            minWidth: 140,
            hideInForm: true,
            required: false,
          },
          {
            prop: "source_location_id",
            label: "原地点",
            type: "select",
            optionsKey: "location",
            minWidth: 120,
          },
          {
            prop: "target_location_id",
            label: "目标地点",
            type: "select",
            optionsKey: "location",
            minWidth: 120,
          },
          {
            prop: "from_employee_name",
            label: "原员工",
            minWidth: 100,
          },
          {
            prop: "to_employee_name",
            label: "目标员工",
            minWidth: 100,
          },
        ],
      },
    ],
  },
  assetDepreciationSchedule: {
    title: "固定资产折旧计划",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 160,
        hideInForm: false,
        required: false,
      },
      {
        prop: "asset_id",
        label: "资产",
        type: "select",
        optionsKey: "asset",
        required: true,
        search: true,
        minWidth: 160,
      },
      {
        prop: "company_name",
        label: "公司",
        hideInTable: true,
      },
      {
        prop: "finance_book_name",
        label: "账簿",
      },
      {
        prop: "depreciation_method_code",
        label: "折旧方法",
        type: "select",
        options: [
          {
            label: "直线法",
            value: "straight_line",
          },
          {
            label: "双倍余额递减法",
            value: "double_declining_balance",
          },
          {
            label: "余额递减法",
            value: "written_down_value",
          },
          {
            label: "手工",
            value: "manual",
          },
        ],
      },
      {
        prop: "total_number_of_depreciations",
        label: "折旧期数",
        type: "number",
      },
      {
        prop: "frequency_of_depreciation",
        label: "折旧频率(月)",
        type: "number",
        hideInTable: true,
      },
      {
        prop: "opening_accumulated_depreciation",
        label: "期初累计折旧",
        type: "number",
        hideInTable: true,
      },
      {
        prop: "value_after_depreciation",
        label: "折旧后价值",
        type: "number",
      },
      {
        prop: "status_code",
        label: "状态",
        type: "select",
        search: true,
        options: [
          {
            label: "草稿",
            value: "draft",
          },
          {
            label: "生效",
            value: "active",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
        ],
      },
    ],
    children: [
      {
        prop: "depreciation_schedule",
        title: "折旧计划",
        fields: [
          {
            prop: "schedule_date",
            label: "计划日期",
            type: "date",
            required: true,
            minWidth: 120,
          },
          {
            prop: "depreciation_amount",
            label: "折旧金额",
            type: "number",
            required: true,
            minWidth: 110,
          },
          {
            prop: "accumulated_depreciation_amount",
            label: "累计折旧",
            type: "number",
            minWidth: 110,
          },
          {
            prop: "journal_entry_id",
            label: "日记账",
            minWidth: 140,
            type: "select",
            optionsKey: "journalEntry",
          },
        ],
      },
    ],
  },
  assetRepair: {
    title: "资产维修",
    fields: [
      {
        prop: "org_id",
        label: "所属组织",
        type: "select",
        optionsKey: "org",
        required: true,
        search: true,
        minWidth: 140,
      },
      {
        prop: "document_no",
        label: "编号",
        minWidth: 160,
        hideInForm: false,
        required: false,
      },
      {
        prop: "asset_id",
        label: "资产",
        type: "select",
        optionsKey: "asset",
        required: true,
        search: true,
        minWidth: 160,
      },
      {
        prop: "asset_name_snapshot",
        label: "资产名称",
        minWidth: 140,
        hideInForm: true,
        required: false,
      },
      {
        prop: "company_name",
        label: "公司",
        hideInTable: true,
      },
      {
        prop: "failure_date",
        label: "故障日期",
        type: "date",
        required: true,
      },
      {
        prop: "completion_date",
        label: "完成日期",
        type: "date",
      },
      {
        prop: "downtime",
        label: "停机时长",
      },
      {
        prop: "cost_center_id",
        label: "成本中心",
        type: "select",
        optionsKey: "costCenter",
        hideInTable: true,
      },
      {
        prop: "status_code",
        label: "维修状态",
        type: "select",
        search: true,
        options: [
          {
            label: "待处理",
            value: "pending",
          },
          {
            label: "已完成",
            value: "completed",
          },
          {
            label: "已取消",
            value: "cancelled",
          },
        ],
      },
    ],
  },
} satisfies Record<string, EduSchema>;
