import { http } from "@/utils/http";

export type FinanceTuitionSummary = {
  ai_snapshot?: string;
  bill_count: number;
  paid_amount: number | string;
  balance_amount: number | string;
  deferred_amount?: number | string;
  currency_code: string;
  period_label: string;
  updated_at: string;
};

export const getFinanceDashboardSummary = () =>
  http.request<{ data: FinanceTuitionSummary }>(
    "get",
    "/api/education/fee-ledger/dashboard-summary",
  );

export type ExecutiveDataSupport =
  | "supported"
  | "no_data"
  | "unsupported";

/** 学费来自收费模块，其余指标来自独立演示台账。未加载时保持空值。 */
export function createFinanceDashboardState() {
  return {
    school: "学校经营概览",
    period: "全部学期",
    updatedAt: "—",
    executive: {
      healthScore: null,
      healthScoreSupported: false,
      healthStatus: "no_data" as ExecutiveDataSupport,
      healthLabel: "无数据",
      healthSummary:
        "当前没有足够的招生、留存、就业和教师结构事实数据，综合评分暂不计算。",
      healthDataNote:
        "健康度不是单一数据库字段；需要招生、在校、出勤、就业、教师与产业数据同时形成可审计口径。",
      healthFormula:
        "总分 = 招生达成率 × 25% + 出勤率 × 20% + 在校生留存率 × 20% + 毕业去向落实率 × 25% + 双师型教师占比 × 10%；任一分项缺少数据时不计算总分。",
      healthFormulaItems: [
        {
          label: "招生达成率",
          weight: "25%",
          expression: "实际报到人数 ÷ 招生计划 × 100",
          source: "edu_registration + edu_adm_campaign_quota",
        },
        {
          label: "出勤率",
          weight: "20%",
          expression: "(出勤 + 迟到) ÷ (应到 − 请假) × 100",
          source: "edu_att_session + edu_att_record",
        },
        {
          label: "在校生留存率",
          weight: "20%",
          expression: "期末仍在读人数 ÷ 入学初始人数 × 100",
          source: "edu_registration + edu_registration_change",
        },
        {
          label: "毕业去向落实率",
          weight: "25%",
          expression: "已审核就业/升学人数 ÷ 应届毕业生人数 × 100",
          source: "edu_grad_employment",
        },
        {
          label: "双师型教师占比",
          weight: "10%",
          expression: "双师型教师人数 ÷ 在职教师人数 × 100",
          source: "当前缺少双师型认定字段",
        },
      ],
      dataStatus: "部分数据已接入 · 综合评分不可用",
      dataSupport: [
        {
          label: "在校学生规模",
          status: "supported" as ExecutiveDataSupport,
          source: "edu_student + edu_registration",
          note: "当前有 52 名学生、52 条在读注册记录",
        },
        {
          label: "专业分布",
          status: "supported" as ExecutiveDataSupport,
          source: "edu_registration + edu_major",
          note: "当前有 52 条注册记录，2 个专业有在读学生",
        },
        {
          label: "学生出勤率",
          status: "supported" as ExecutiveDataSupport,
          source: "edu_att_session + edu_att_record",
          note: "仅 1 次考勤、12 条明细，不足以代表学期或年度",
        },
        {
          label: "在校生留存率",
          status: "no_data" as ExecutiveDataSupport,
          source: "edu_registration + edu_registration_change",
          note: "表已设计，但当前注册变更记录为 0 条，缺少历史基线",
        },
        {
          label: "招生数量 / 转化漏斗",
          status: "no_data" as ExecutiveDataSupport,
          source: "edu_adm_lead / application / offer",
          note: "当前相关表均无记录",
        },
        {
          label: "毕业去向落实率",
          status: "no_data" as ExecutiveDataSupport,
          source: "edu_grad_employment",
          note: "当前无毕业去向记录",
        },
        {
          label: "双师型教师占比",
          status: "unsupported" as ExecutiveDataSupport,
          source: "edu_teacher",
          note: "仅有全职/兼职类型，未提供双师型认定字段",
        },
        {
          label: "合作企业 / 实习岗位",
          status: "unsupported" as ExecutiveDataSupport,
          source: "当前 EDU schema",
          note: "暂无可用于统计的合作企业与岗位事实数据",
        },
      ],
      kpis: [
        {
          key: "enrollment",
          label: "本学年招生",
          value: "—",
          unit: "人",
          delta: "—",
          deltaLabel: "数据不足",
          note: "招生事实表暂无记录",
          icon: "ri:user-add-line",
          tone: "blue",
          progress: 0,
          supportStatus: "no_data" as ExecutiveDataSupport,
          supportNote: "招生 lead / application / offer 当前均为 0 条",
        },
        {
          key: "students",
          label: "在校学生",
          value: "52",
          unit: "人",
          delta: "—",
          deltaLabel: "当前库",
          note: "52 条在读注册记录",
          icon: "ri:group-line",
          tone: "violet",
          progress: 100,
          supportStatus: "supported" as ExecutiveDataSupport,
          supportNote: "edu_student / edu_registration 有真实记录",
        },
        {
          key: "attendance",
          label: "学生出勤率",
          value: "—",
          unit: "%",
          delta: "样本",
          deltaLabel: "口径不完整",
          note: "仅 1 次考勤 / 12 条明细",
          icon: "ri:calendar-check-line",
          tone: "teal",
          progress: 0,
          supportStatus: "supported" as ExecutiveDataSupport,
          supportNote: "有数据，但不足以计算学期/年度出勤率",
        },
        {
          key: "employment",
          label: "毕业去向落实率",
          value: "—",
          unit: "%",
          delta: "—",
          deltaLabel: "数据不足",
          note: "暂无毕业去向记录",
          icon: "ri:briefcase-4-line",
          tone: "orange",
          progress: 0,
          supportStatus: "no_data" as ExecutiveDataSupport,
          supportNote: "edu_grad_employment 当前为 0 条",
        },
        {
          key: "enterprise",
          label: "合作企业",
          value: "—",
          unit: "家",
          delta: "—",
          deltaLabel: "数据不足",
          note: "暂无合作企业 / 实习岗位事实数据",
          icon: "ri:building-4-line",
          tone: "rose",
          progress: 0,
          supportStatus: "unsupported" as ExecutiveDataSupport,
          supportNote: "当前 schema 没有可用的合作企业事实数据",
        },
      ],
      enrollmentDataSupport: "no_data" as ExecutiveDataSupport,
      enrollmentDataNote: "edu_adm_lead / application / offer 当前均无记录",
      funnelDataSupport: "no_data" as ExecutiveDataSupport,
      funnelDataNote: "当前没有招生线索、申请或录取事实数据",
      employmentDataSupport: "no_data" as ExecutiveDataSupport,
      employmentDataNote: "edu_grad_employment 当前无记录",
      enrollmentTrend: [
        { year: "2024", actual: 1986, target: 2100, growth: "—" },
        { year: "2025", actual: 2277, target: 2280, growth: "+14.6%" },
        { year: "2026", actual: 2386, target: 2500, growth: "+4.8%" },
      ],
      admissionFunnel: [
        { label: "有效线索", value: "8,620", progress: 100, tone: "blue" },
        { label: "报名申请", value: "5,420", progress: 63, tone: "violet" },
        { label: "录取确认", value: "3,008", progress: 35, tone: "teal" },
        { label: "实际报到", value: "2,386", progress: 28, tone: "orange" },
      ],
      majors: [
        {
          name: "跨境电子商务",
          share: 61.5,
          students: "32",
          employment: "—",
          status: "无就业数据",
          tone: "success",
        },
        {
          name: "电子商务",
          share: 38.5,
          students: "20",
          employment: "—",
          status: "无就业数据",
          tone: "success",
        },
      ],
      ceoMetrics: [
        {
          label: "学生出勤率",
          value: "—",
          target: "需完整学期数据",
          delta: "样本不足",
          status: "attention",
          icon: "ri:calendar-check-line",
          supportStatus: "supported" as ExecutiveDataSupport,
          supportNote: "仅 1 次考勤、12 条明细",
        },
        {
          label: "在校生留存率",
          value: "—",
          target: "需注册变更/流失口径",
          delta: "无数据",
          status: "attention",
          icon: "ri:shield-user-line",
          supportStatus: "no_data" as ExecutiveDataSupport,
          supportNote: "当前没有可直接计算留存率的完整历史口径",
        },
        {
          label: "毕业去向落实率",
          value: "—",
          target: "≥ 95%",
          delta: "无数据",
          status: "on-track",
          icon: "ri:briefcase-4-line",
          supportStatus: "no_data" as ExecutiveDataSupport,
          supportNote: "edu_grad_employment 当前为 0 条",
        },
        {
          label: "双师型教师占比",
          value: "—",
          target: "需双师认定字段",
          delta: "无数据",
          status: "on-track",
          icon: "ri:teacher-line",
          supportStatus: "unsupported" as ExecutiveDataSupport,
          supportNote: "edu_teacher 未提供双师型认定字段",
        },
        {
          label: "专业红 / 黄牌",
          value: "—",
          target: "需专业预警规则",
          delta: "无数据",
          status: "risk",
          icon: "ri:flag-2-line",
          supportStatus: "unsupported" as ExecutiveDataSupport,
          supportNote: "当前没有专业红黄牌规则或结果表",
        },
      ],
      risks: [
        {
          level: "数据不足",
          title: "招生趋势暂不可判断",
          detail: "招生线索、申请、录取表当前无记录，暂不能判断招生计划达成情况",
          action: "去招生管理",
          path: "/education/list?entity=studentApplicant",
          supportStatus: "no_data" as ExecutiveDataSupport,
        },
        {
          level: "样本不足",
          title: "出勤风险暂不可判断",
          detail: "当前仅 1 次考勤、12 条明细，不能代表学期或年度出勤水平",
          action: "查看日常管理",
          path: "/daily/dashboard",
          supportStatus: "supported" as ExecutiveDataSupport,
        },
        {
          level: "数据不足",
          title: "毕业去向风险暂不可判断",
          detail: "毕业去向记录当前为 0 条，暂不能计算落实率或岗位缺口",
          action: "去就业统计",
          path: "/education/employment-statistics",
          supportStatus: "no_data" as ExecutiveDataSupport,
        },
      ],
    },
    metrics: [
      { key: "tuition", label: "学费实收", value: "—", hint: "", tone: "blue" },
      { key: "ar", label: "学费应收未收", value: "—", hint: "", tone: "rose" },
      {
        key: "deferred",
        label: "其中勤工俭学欠费",
        value: "—",
        hint: "",
        tone: "teal",
      },
      {
        key: "expense",
        label: "费用支出",
        value: "—",
        hint: "",
        tone: "orange",
      },
      {
        key: "budget",
        label: "预算执行率",
        value: "—",
        hint: "",
        tone: "violet",
      },
    ],
    expenseTrend: {
      months: [] as string[],
      amounts: [] as number[],
    },
    budgetBars: [] as {
      name: string;
      budget: number;
      actual: number;
      rate: number;
      path: string;
    }[],
    moduleStats: [] as {
      label: string;
      value: string;
      icon: string;
      path: string;
    }[],
    alerts: [] as {
      level: string;
      title: string;
      detail: string;
      path: string;
    }[],
    recentDocs: [] as {
      doctype: string;
      name: string;
      title: string;
      date: string;
      status: string;
      path: string;
    }[],
  };
}
export type FinanceDemoSummary = {
  ai_snapshot?: string;
  fiscal_year: number;
  expense_amount: string;
  budget_rate: string;
  asset_amount: string;
  expense_trend: { months: string[]; amounts: string[] };
  budget_bars: {
    name: string;
    budget: string;
    actual: string;
    rate: string;
    path: string;
  }[];
  module_stats: ReturnType<typeof createFinanceDashboardState>["moduleStats"];
  alerts: ReturnType<typeof createFinanceDashboardState>["alerts"];
  recent_docs: ReturnType<typeof createFinanceDashboardState>["recentDocs"];
  updated_at: string;
};

export function financeMetricDestination(
  key: string,
  year?: number,
  expenseEntity = "expenseClaim",
) {
  if (["tuition", "ar", "deferred"].includes(key))
    return {
      path: "/finance/tuition-ledger/bills",
      query: {
        amount_filter:
          key === "tuition" ? "paid" : key === "ar" ? "arrears" : "work_study",
      },
    };
  if (key === "asset")
    return { path: "/finance/asset", query: { dashboard_metric_key: "asset" } };
  if (!Number.isInteger(year) || !year || year < 1900 || year > 2200)
    return undefined;
  if (key === "budget")
    return {
      path: "/finance/budget",
      query: { dashboard_metric_key: "budget", dashboard_year: String(year) },
    };
  if (
    key === "expense" &&
    ["expenseClaim", "purchaseInvoice"].includes(expenseEntity)
  )
    return {
      path:
        expenseEntity === "expenseClaim"
          ? "/finance/expense-claim"
          : "/finance/purchase-invoice",
      query:
        expenseEntity === "expenseClaim"
          ? { payment_status: "has_payment", year: String(year) }
          : { dashboard_metric_key: "expense", dashboard_year: String(year) },
    };
}
export const getFinanceDemoSummary = () =>
  http.request<{ data: FinanceDemoSummary }>(
    "get",
    "/api/finance_demo/dashboard",
  );
export function applyFinanceDemoSummary(
  state: ReturnType<typeof createFinanceDashboardState>,
  summary: FinanceDemoSummary,
) {
  const trend = summary.expense_trend;
  if (!trend) {
    throw new Error("支出趋势数据缺失，请确认前后端版本一致后重试");
  }
  if (
    !Array.isArray(trend.months) ||
    !Array.isArray(trend.amounts) ||
    trend.months.length !== trend.amounts.length ||
    trend.months.some((month) => typeof month !== "string" || !month.trim()) ||
    trend.amounts.some(
      (amount) =>
        !["string", "number"].includes(typeof amount) ||
        String(amount).trim() === "" ||
        !Number.isFinite(Number(amount)),
    )
  ) {
    throw new Error("支出趋势数据格式不正确，请刷新重试");
  }
  const expenseTrend = {
    months: [...trend.months],
    amounts: trend.amounts.map(Number),
  };
  const money = (value: string) => {
    const n = Number(value);
    if (!Number.isFinite(n)) throw new Error("财务台账汇总金额格式不正确");
    return (
      (n > 10000 ? n / 10000 : n).toLocaleString("zh-CN", {
        maximumFractionDigits: 2,
      }) + (n > 10000 ? " 万元" : " 元")
    );
  };
  state.metrics = state.metrics.map((item) => ({
    ...item,
    value:
      item.key === "expense"
        ? money(summary.expense_amount)
        : item.key === "budget"
          ? `${summary.budget_rate}%`
          : item.value,
  }));
  state.expenseTrend = expenseTrend;
  state.budgetBars = summary.budget_bars.map((row) => ({
    ...row,
    budget: Number(row.budget),
    actual: Number(row.actual),
    rate: Number(row.rate),
  }));
  state.moduleStats = summary.module_stats;
  state.alerts = summary.alerts;
  state.recentDocs = summary.recent_docs;
  state.updatedAt = new Date(summary.updated_at).toLocaleString("zh-CN", {
    hour12: false,
  });
}

export function applyFinanceTuitionSummary(
  state: ReturnType<typeof createFinanceDashboardState>,
  summary: FinanceTuitionSummary,
) {
  const formatMoney = (value: number | string) => {
    const amount = Number(value);
    if (!Number.isFinite(amount)) throw new Error("学费汇总金额格式不正确");
    const inWan = summary.currency_code === "CNY" && amount > 10000;
    return (
      (inWan ? amount / 10000 : amount).toLocaleString("zh-CN", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }) +
      (inWan
        ? " 万元"
        : summary.currency_code === "CNY"
          ? " 元"
          : ` ${summary.currency_code}`)
    );
  };
  const paid = formatMoney(summary.paid_amount);
  const balance = formatMoney(summary.balance_amount);
  state.metrics = state.metrics.map((item) => ({
    ...item,
    value:
      item.key === "tuition"
        ? paid
        : item.key === "ar"
          ? balance
          : item.key === "deferred"
            ? summary.deferred_amount == null
              ? "—"
              : formatMoney(summary.deferred_amount)
            : item.value,
  }));
  state.period = summary.period_label;
  state.updatedAt = new Date(summary.updated_at).toLocaleString("zh-CN", {
    hour12: false,
  });
}
