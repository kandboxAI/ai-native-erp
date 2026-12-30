<script setup lang="ts">
import RecordTimeColumns from "../components/RecordTimeColumns.vue";
import { actionMessage } from "@/utils/message";
import QuotationImports from "./QuotationImports.vue";
import DrawingReview from "./DrawingReview.vue";
import { canSupplement } from "./api";
import { reviewStatus, sourceOf, submissionReminder, type ReviewKey, type ReviewValues } from "./drawingReview";
import CncAdoptionPanel from "./CncAdoptionPanel.vue";
import QuantityTiers from "./QuantityTiers.vue";
import QuoteRules from "../quoting/components/QuoteRules.vue";
import BatchManualCost from "./BatchManualCost.vue";
import EngineeringFees from "./EngineeringFees.vue";
import ManualCostDialog from "./ManualCostDialog.vue";
import HistoricalPrices from "./HistoricalPrices.vue";
import QuotationAdjustments from "./QuotationAdjustments.vue";
import {
  applyCustomerPrices,
  approvalBody,
  finalReviewSubmission,

  engineeringPrice,
  finalApprovalBody,
  hasApprovalPriceChanges,
  originalLine,
} from "./approval";
import { matchesDrawing, pageItems, fillHistoricalPrices, fillHistoricalRoutes, canReuseHistoricalRoute, selectHistoricalRoute } from "./lines";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import {
  computed,
  nextTick,
  ref,
  watch,
  onActivated,
  onDeactivated,
  onMounted,
  onBeforeUnmount,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import QuotationFiles from "./QuotationFiles.vue";
import { mergeGoods, mergeRows, setRowMode, type MergeRow } from "./imports";
import { ElMessage, ElMessageBox, type TableInstance } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { useUserStoreHook } from "@/store/modules/user";
import { notifyTodosChanged } from "@/utils/todoRefresh";
import { createCncProgressPoller, hasPendingCnc, pendingRecognition } from "./progress";
import {
  validateRequirements,
  validateEngineering,
  validateApproval,
  validateFinalApproval,
  lineEditable,
  engineeringSubmitCounts,
} from "./validation";
import {
  request,
  download,
  normalize,
  requirements,
  engineering,
  newLine,
  type AdditionalItemOption,
  type Quote,
  type QuoteLine,
  type CncProgress,
  type QuotationExportContact,
} from "./api";

const route = useRoute(),
  router = useRouter();
const principal = useUserStoreHook();
const importer = ref<InstanceType<typeof QuotationImports>>(),
  importBusy = ref(false),
  adoptionBusy = ref(false);
let active = true;
const rows = ref<Quote[]>([]),
  draft = ref<Quote>();
const reviewOriginal = ref<Quote>();
// 仅比较工程可写字段，保留进工作台前在明细页录入的修改。
let priceBaseline = new Map<string | undefined, string>();
function rememberPrices(quote: Quote) {
  priceBaseline = new Map(engineering(quote).lines.map(line => [line.id, JSON.stringify(line)]));
}
const priceAdjustmentReason = ref("");
const applyRate = ref<number | null>(null);
const reviewPriceChanged = computed(() => {
  if (!draft.value) return false;
  if (review.value)
    return hasApprovalPriceChanges(draft.value, reviewOriginal.value, "review");
  if (finalReview.value)
    return hasApprovalPriceChanges(
      draft.value,
      reviewOriginal.value,
      "final_review",
    );
  return false;
});
const customers = ref<{ id: string; name: string }[]>([]);
const keyword = ref(""),
  status = ref(""),
  error = ref(""),
  busy = ref(false);
const page = ref(1),
  pageSize = ref(20),
  total = ref(0),
  selected = ref<QuoteLine[]>([]);
const batchAdditionalItem = ref<{
  visible: boolean;
  scope: "all" | "filtered";
  itemCode: string;
  amount: number | null;
}>({ visible: false, scope: "all", itemCode: "", amount: null });
const mode = ref("view");
const noticeHint = ref("");
const exportForm = ref<{ quoteId: string; filename: string; zip: boolean; contact: QuotationExportContact }>();
const canExport = computed(() => !!draft.value?.id && draft.value.can_export !== false && hasPerms("mes:quotation:export"));
const progressMessage = ref("");
const detailTable = ref<TableInstance>();
const history = ref<InstanceType<typeof HistoricalPrices>>();
function createCustomerOrder(row: Quote) {
  router.push({
    path: "/mes/sales-orders",
    query: { new: "1", quote_id: row.id },
  });
}
const lineKeyword = ref(""),
  linePage = ref(1),
  linePageSize = ref(20);
const onlyDrawingIssues = ref(false);
const reviewRow = ref<QuoteLine>();
const savedLines = computed(() => new Map(reviewOriginal.value?.lines.map(line => [line.id, line])));
const showDrawingReview = computed(() => !!draft.value && hasPerms("mes:quotation:manage") &&
  draft.value.status_code === "draft" && draft.value.can_manage !== false && ["sales", "view"].includes(mode.value));
const drawingStates = computed(() => new Map((draft.value?.lines ?? []).map(line =>
  [line, reviewStatus(line, savedLines.value.get(line.id))])));
function drawingStatus(line: QuoteLine) {
  return drawingStates.value.get(line) ?? reviewStatus(line, savedLines.value.get(line.id));
}
function mismatch(line: QuoteLine, field: ReviewKey) {
  if (!showDrawingReview.value) return false;
  const state = drawingStatus(line);
  return !state.confirmed && state.mismatches.includes(field);
}
const issueCount = computed(() => draft.value?.lines.filter(line => drawingStatus(line).needsReview).length ?? 0);
const reviewProgress = computed(() => {
  if (!showDrawingReview.value || !draft.value) return;
  const stats = { total: 0, completed: 0, running: 0, queued: 0, failed: 0, waiting: 0, check: 0 };
  for (const line of draft.value.lines) {
    if (!line.files.some(file => file.role_key !== "extra")) continue;
    stats.total++;
    const state = drawingStatus(line);
    const status = line.recognition?.status_code;
    if (state.stale || !status) stats.waiting++;
    else if (status === "queued") stats.queued++;
    else if (status === "running") stats.running++;
    else if (state.data) {
      stats.completed++;
      if (state.needsReview) stats.check++;
    } else stats.failed++;
  }
  if (!stats.total) return;
  // 只计算有主文件的货品，按真实识别结果计数，不估算单张图纸的进度。
  return { ...stats, percent: Math.floor(stats.completed * 100 / stats.total) };
});
const filteredLines = computed(() =>
  (draft.value?.lines || []).filter((line) =>
    matchesDrawing(line, lineKeyword.value) && (!onlyDrawingIssues.value || !showDrawingReview.value || drawingStatus(line).needsReview),
  ),
);
const visibleLines = computed(() =>
  pageItems(filteredLines.value, linePage.value, linePageSize.value),
);
const temporaryKeys = new WeakMap<QuoteLine, string>();
let nextLineKey = 0;
function detailRowKey(line: QuoteLine) {
  if (line.id) return line.id;
  if (!temporaryKeys.has(line)) temporaryKeys.set(line, `new-${++nextLineKey}`);
  return temporaryKeys.get(line)!;
}
async function addGoods() {
  if (!draft.value) return;
  onlyDrawingIssues.value = false;
  lineKeyword.value = "";
  draft.value.lines.push(newLine());
  await nextTick();
  linePage.value = Math.ceil(draft.value.lines.length / linePageSize.value);
}
function selectAllDetail() {
  detailTable.value?.clearSelection();
  for (const line of filteredLines.value)
    detailTable.value?.toggleRowSelection(line, true);
}
function removeGoods(line: QuoteLine) {
  const index = draft.value?.lines.indexOf(line) ?? -1;
  if (index >= 0) draft.value!.lines.splice(index, 1);
}
watch([lineKeyword, linePageSize], () => {
  linePage.value = 1;
});
watch(
  () => filteredLines.value.length,
  (count) => {
    linePage.value = Math.min(
      linePage.value,
      Math.max(1, Math.ceil(count / linePageSize.value)),
    );
  },
);
watch(
  () => draft.value?.id,
  () => {
    lineKeyword.value = "";
    linePage.value = 1;
  },
);
const labels: Record<string, string> = {
  draft: "业务录入",
  pending: "待工程报价",
  pricing: "工程报价中",
  review: "待初审",
  sales_adjustment: "待业务补充报价",
  final_review: "待复审",
  quoted: "审核通过",
  voided: "已作废",
};
const statusTypes: Record<string, "info" | "warning" | "primary" | "success"> =
  {
    draft: "info",
    pending: "warning",
    pricing: "primary",
    review: "info",
    sales_adjustment: "warning",
    final_review: "warning",
    quoted: "success",
  };
const actionLabels: Record<string, string> = {
  reuse_route: "沿用历史工艺",
  save: "保存需求",
  engineering: "工程报价",
  submit: "提交工程",
  finish: "提交初审",
  return: "退回业务",
  reject: "退回工程",
  approve: "初审通过",
  approval_price: "初审改价",
  submit_final_review: "业务补充并提交复审",
  final_approve: "复审通过",
  final_reject: "复审退回初审",
  final_return_to_sales: "复审退回业务补充",
  delete: "删除询价草稿",
  void: "作废询价",
  revise: "新建修订",
  adopt: "采用核价",
};
const business = computed(
  () =>
    mode.value === "sales" &&
    draft.value?.status_code === "draft" &&
    draft.value.can_manage !== false &&
    hasPerms("mes:quotation:manage"),
);
const lineLabels: Record<string, string> = {
  pending: "待报价",
  review: "待初审",
  sales_adjustment: "待业务补充报价",
  final_review: "待复审",
  quoted: "已通过",
  returned: "已退回",
};
function pendingLineCount(row?: Quote) {
  const progress = row?.line_progress;
  if (!progress) return ["pending", "pricing"].includes(row?.status_code || "") ? 1 : 0;
  return (progress.pending || 0) + (progress.returned || 0);
}
function reviewLineCount(row?: Quote) {
  return row?.line_progress?.review ?? (row?.status_code === "review" ? 1 : 0);
}
function finalReviewLineCount(row?: Quote) {
  return row?.line_progress?.final_review ?? (row?.status_code === "final_review" ? 1 : 0);
}
function progressText(row?: Quote) {
  const progress = row?.line_progress;
  if (!progress?.total || ["draft", "quoted", "voided"].includes(row?.status_code || "")) return "";
  const parts = [
    progress.quoted ? `已通过 ${progress.quoted}/${progress.total}` : "",
    progress.review ? `待初审 ${progress.review}` : "",
    progress.sales_adjustment ? `待业务补充 ${progress.sales_adjustment}` : "",
    progress.final_review ? `待复审 ${progress.final_review}` : "",
    pendingLineCount(row) && progress.quoted + progress.review + progress.final_review + (progress.sales_adjustment || 0)
      ? `待报价 ${pendingLineCount(row)}`
      : "",
  ].filter(Boolean);
  return parts.join(" · ");
}
const price = computed(
  () =>
    mode.value === "engineering" &&
    draft.value?.can_price !== false &&
    pendingLineCount(draft.value) > 0 &&
    !["draft", "quoted", "voided"].includes(draft.value?.status_code || "") &&
    hasPerms("mes:quotation:price"),
);
const review = computed(
  () =>
    mode.value === "review" &&
    reviewLineCount(draft.value) > 0 &&
    draft.value?.can_approve && hasPerms("mes:quotation:approve"),
);
const finalReview = computed(
  () =>
    mode.value === "final_review" &&
    finalReviewLineCount(draft.value) > 0 &&
    (draft.value?.can_final_approve ?? true) && hasPerms("mes:quotation:final_approve"),
);
const salesAdjustment = computed(
  () =>
    mode.value === "sales_adjustment" &&
    draft.value?.status_code === "sales_adjustment" &&
    draft.value?.can_submit_final_review && hasPerms("mes:quotation:manage"),
);
const feeChoices = ref<AdditionalItemOption[]>([]);
const additionalItemOptions = computed(() => draft.value?.additional_item_options || feeChoices.value);
const mergeOpen = ref(false);
const mergePlan = ref<MergeRow[]>([]);
function openMerge() {
  mergePlan.value = mergeRows(selected.value, additionalItemOptions.value);
  mergeOpen.value = true;
}
function setMergeMode(row: MergeRow, mode: MergeRow["mode"]) {
  setRowMode(mergePlan.value, row, mode, additionalItemOptions.value);
}
const mergePreview = computed(() => {
  if (!draft.value || !mergeOpen.value) return {};
  try {
    return { result: mergeGoods(draft.value.lines, mergePlan.value, additionalItemOptions.value) };
  } catch (error) {
    return { error: (error as Error).message };
  }
});
function confirmMerge() {
  const result = mergePreview.value.result;
  if (!draft.value || !result) return;
  detailTable.value?.clearSelection();
  draft.value.lines = result.lines;
  lineKeyword.value = "";
  linePage.value = Math.floor(result.lines.indexOf(result.merged) / linePageSize.value) + 1;
  mergeOpen.value = false;
  ElMessage.success("已合并到当前草稿，请核对后保存");
}
function addFee(line: QuoteLine, code: string) {
  const fees = line.additional_items ??= [];
  if (fees.some(i => i.item_code === code)) return;
  fees.push({ item_code: code, amount: null, is_requested: business.value,
    item_name_snapshot: additionalItemOptions.value.find(o => o.item_code === code)?.item_name });
}
function feeName(code: string) {
  return additionalItemOptions.value.find(o => o.item_code === code)?.item_name || code;
}
const legacyAdditionalItems = computed(() =>
  (draft.value?.adjustments?.additional_items || []).filter((item) => !item.line_id),
);
const batchAdditionalItemLines = computed(() =>
  (batchAdditionalItem.value.scope === "filtered" ? filteredLines.value : draft.value?.lines || [])
    .filter(line => line.status_code === "sales_adjustment" &&
      !(line.tooling_in_unit_price && batchAdditionalItem.value.itemCode === "tooling")),
);
const canApplyBatchAdditionalItem = computed(() => {
  const { itemCode, amount } = batchAdditionalItem.value;
  return !!salesAdjustment.value && !!batchAdditionalItemLines.value.length && !busy.value &&
    additionalItemOptions.value.some((option) => option.item_code === itemCode) &&
    amount != null && Number.isFinite(amount) && amount >= 0;
});
function openBatchAdditionalItem() {
  batchAdditionalItem.value = {
    visible: true,
    scope: lineKeyword.value.trim() ? "filtered" : "all",
    itemCode: "",
    amount: null,
  };
}
function applyBatchAdditionalItem() {
  if (!canApplyBatchAdditionalItem.value) return;
  const { itemCode, amount } = batchAdditionalItem.value;
  const lines = batchAdditionalItemLines.value;
  for (const line of lines) {
    addFee(line, itemCode);
    const item = line.additional_items!.find(i => i.item_code === itemCode)!;
    item.amount = amount;
    if (item.is_requested) item.is_fixed_price = true;
  }
  batchAdditionalItem.value.visible = false;
  ElMessage.success(`已为 ${lines.length} 项货品赋值`);
}
function canPriceLine(line: QuoteLine) {
  return price.value && lineEditable(line);
}
function mainLead(line: QuoteLine) {
  return line.lead_estimates?.find(e => Number(e.quantity) === Number(line.quantity));
}
function canReviewLine(line: QuoteLine) {
  return review.value && line.status_code === "review";
}
function canFinalReviewLine(line: QuoteLine) {
  return finalReview.value && line.status_code === "final_review";
}
function refreshCustomerPrices(line: QuoteLine, useFinal: boolean) {
  applyCustomerPrices(line, { useFinal });
}
function applyRateToLines() {
  if (!draft.value) return;
  if (applyRate.value == null || !(applyRate.value > 0) || applyRate.value > 100)
    throw Error("请填写有效的价格系数");
  const stage = review.value ? "review" : "final_review";
  for (const line of draft.value.lines) {
    if (line.status_code !== stage) continue;
    if (stage === "review") line.first_review_rate = applyRate.value;
    else line.final_review_rate = applyRate.value;
    refreshCustomerPrices(line, stage === "final_review");
  }
}
const ruleEditor = ref<InstanceType<typeof QuoteRules>>();
const workstation = ref<InstanceType<typeof BatchManualCost>>();
const costViewer = ref<InstanceType<typeof ManualCostDialog>>();
const savedCostLines = computed(() => (draft.value?.lines ?? []).filter(line =>
  line.manual_cost && !canPriceLine(line)
));
const manualLines = computed(() => {
  const ids = new Set(selected.value.map(line => line.id));
  return (draft.value?.lines || []).filter(line => ids.has(line.id) && canPriceLine(line));
});
const workstationLines = computed(() =>
  selected.value.length ? manualLines.value : filteredLines.value.filter(canPriceLine),
);
function openManualLine(line: QuoteLine) {
  if (!canPriceLine(line)) return;
  const lines = manualLines.value.includes(line) ? manualLines.value : filteredLines.value.filter(canPriceLine);
  workstation.value?.open(lines.includes(line) ? lines : [line], line.id);
}
const canCnc = computed(
  () =>
    price.value &&
    ["mes:quote:list", "mes:quote:manage", "mes:quote:analyze"].every((key) =>
      hasPerms(key),
    ),
);
let generation = 0;
const savingReview = ref(false);
let reviewWrite: Promise<void> | undefined;
let reviewTimer: ReturnType<typeof setTimeout> | undefined;
let attemptedSource = "";
const changedDrawings = computed(() => {
  if (!business.value || !draft.value || !showDrawingReview.value) return "";
  const changed = draft.value.lines.filter(line => {
    if (!line.files.some(file => file.role_key !== "extra")) return false;
    const saved = savedLines.value.get(line.id);
    return !saved || sourceOf(saved) !== sourceOf(line);
  });
  return changed.length ? JSON.stringify(changed.map(sourceOf)) : "";
});
const readyForReview = computed(() => {
  if (!changedDrawings.value || !draft.value) return "";
  try {
    validateRequirements(draft.value);
    return changedDrawings.value;
  } catch {
    return "";
  }
});
watch([readyForReview, busy, importBusy, savingReview, mergeOpen, reviewRow], () => {
  clearTimeout(reviewTimer);
  const source = readyForReview.value;
  if (!source) attemptedSource = "";
  if (!source || attemptedSource === source || busy.value || importBusy.value ||
      savingReview.value || mergeOpen.value || reviewRow.value) return;
  const token = generation;
  reviewTimer = setTimeout(() => {
    if (!active || token !== generation || busy.value || importBusy.value || readyForReview.value !== source) return;
    attemptedSource = source;
    savingReview.value = true;
    reviewWrite = save(undefined, true).catch(() => {
      if (active && token === generation) ElMessage.warning("自动保存未成功，可手动保存或直接提交工程报价");
    }).finally(() => {
      savingReview.value = false;
      reviewWrite = undefined;
    });
  }, 650);
});
async function run(action: () => Promise<void>) {
  if (busy.value || importBusy.value || adoptionBusy.value) return;
  const token = generation;
  busy.value = true;
  try {
    // 仅串行化同一草稿的版本写入，不轮询或等待识别任务。
    if (reviewWrite) await reviewWrite;
    if (!active || token !== generation) return;
    await action();
  } catch (cause) {
    if (cause !== "cancel" && cause !== "close") {
      actionMessage((cause as Error)?.message || "操作失败，请检查网络或权限");
    }
  } finally {
    busy.value = false;
  }
}
async function listing() {
  const token = generation;
  const data = await request<{ items: Quote[]; total: number }>(
    `?page=${page.value}&page_size=${pageSize.value}&keyword=${encodeURIComponent(keyword.value)}&status=${encodeURIComponent(status.value)}`,
  );
  if (!active || token !== generation) return;
  rows.value = data.items;
  total.value = data.total;
}
async function loadCustomers(orgId?: string) {
  const token = generation;
  const data = await request<{
    org_id: string;
    additional_item_options: AdditionalItemOption[];
    customers: typeof customers.value;
  }>(`/customers${orgId ? `?org_id=${orgId}` : ""}`);
  if (active && token === generation) {
    customers.value = data.customers;
    feeChoices.value = data.additional_item_options;
  }
  return data.org_id;
}
async function search() {
  page.value = 1;
  await listing();
}
async function resetFilters() {
  keyword.value = "";
  status.value = "";
  await search();
}
function noticeMode(row: Quote, requested: string) {
  if (row.status_code === "quoted") {
    if (!canExport.value)
      noticeHint.value = "报价已通过复审。当前账号没有这张报价单的导出权限，请联系管理员核对导出权限和数据范围。";
    return "view";
  }
  const actions: string[] = [];
  if (row.status_code !== "voided") {
    if (row.status_code === "draft" && row.can_manage !== false && hasPerms("mes:quotation:manage"))
      actions.push("sales");
    if (row.status_code === "sales_adjustment" && row.can_submit_final_review && hasPerms("mes:quotation:manage"))
      actions.push("sales_adjustment");
    if (finalReviewLineCount(row) && row.can_final_approve && hasPerms("mes:quotation:final_approve"))
      actions.push("final_review");
    if (reviewLineCount(row) && row.can_approve && hasPerms("mes:quotation:approve"))
      actions.push("review");
    if (row.status_code !== "draft" && pendingLineCount(row) && row.can_price !== false && hasPerms("mes:quotation:price"))
      actions.push("engineering");
  }
  if (actions.includes(requested)) return requested;
  noticeHint.value = actions.length
    ? "原提醒对应的环节已变更，已打开当前可办理的环节。"
    : "该提醒已处理或当前账号没有办理权限，以下为最新报价。";
  return actions[0] || "view";
}

async function loadPage() {
  if (!active || route.path !== "/mes/quotations") return;
  const token = ++generation;
  error.value = "";
  noticeHint.value = "";
  exportForm.value = undefined;
  draft.value = undefined;
  reviewOriginal.value = undefined;
  reviewRow.value = undefined;
  onlyDrawingIssues.value = false;
  priceAdjustmentReason.value = "";
  applyRate.value = null;
  selected.value = [];
  batchAdditionalItem.value.visible = false;
  try {
    if (route.query.new === "1") {
      if (!hasPerms("mes:quotation:manage")) throw Error("缺少业务录入权限");
      const orgId = await loadCustomers();
      if (token !== generation) return;
      draft.value = {
        quote_no: "保存后自动编号",
        revision: 1,
        version_no: 1,
        title: "",
        org_id: orgId,
        customer_id: "",
        currency: "EUR",
        deadline: null,
        status_code: "draft",
        note: "",
        lines: [newLine()],
      };
      mode.value = "sales";
    } else if (typeof route.query.quote_id === "string") {
      const result = normalize(
        await request<Quote>(`/${route.query.quote_id}`),
      );
      if (token !== generation) return;
      draft.value = result;
      reviewOriginal.value = JSON.parse(JSON.stringify(result));
      const requested = String(route.query.mode || "view");
      mode.value = route.query.notice_open ? noticeMode(result, requested) : requested;
      for (const line of result.lines) {
        // 兼容升级前已提交初审、尚未保存交期的历史货品。
        const estimate = mainLead(line);
        const days = estimate?.suggested_days ?? estimate?.days;
        if (canReviewLine(line) && line.lead_days == null && days && days <= 3650) line.lead_days = days;
      }
      if (mode.value === "engineering" && hasPerms("mes:quotation:price")) {
        rememberPrices(result);
        fillHistoricalPrices(result);
        fillHistoricalRoutes(result);
      }
      if (mode.value === "sales" && hasPerms("mes:quotation:manage"))
        await loadCustomers(result.org_id);
    } else {
      mode.value = "view";
      await listing();
    }
  } catch (cause) {
    if (token === generation)
      error.value = (cause as Error).message || "加载询价失败";
  }
}
watch(() => route.fullPath, () => {
  if (savingReview.value && route.path === "/mes/quotations" && route.query.mode === "sales" &&
      draft.value?.id && route.query.quote_id === draft.value.id) return;
  return loadPage();
}, { immediate: true });
onActivated(() => {
  active = true;
  void loadPage();
});
onDeactivated(() => {
  active = false;
  generation++;
  rows.value = [];
  draft.value = undefined;
  customers.value = [];
  progress.sync();
});
watch(
  () => principal.username,
  () => {
    generation++;
    rows.value = [];
    draft.value = undefined;
    customers.value = [];
    if (principal.username && active) void loadPage();
  },
);
const progress = createCncProgressPoller({
  target: () =>
    active &&
    document.visibilityState !== "hidden" &&
    route.path === "/mes/quotations" &&
    draft.value?.id &&
    hasPerms("mes:quotation:list") && (showDrawingReview.value ||
      (mode.value === "engineering" && draft.value.can_price !== false && hasPerms("mes:quotation:price")))
      ? { key: `${generation}:${draft.value.id}`, quote: draft.value }
      : undefined,
  paused: () => busy.value || importBusy.value || adoptionBusy.value,
  async fetch(id) {
    const quote = draft.value!;
    const calls: Promise<CncProgress>[] = [];
    if (pendingRecognition(quote))
      calls.push(request<CncProgress>(`/${id}/${showDrawingReview.value ? "drawing-review" : "recognition"}`).then(result => {
        // 换图或退回重提后，不把新原件的结果套在仍打开的旧表单上。
        const tasks = new Map(result.lines.map(item => [item.id, item.recognition]));
        return { lines: quote.lines.flatMap(line => {
          if (!line.id || !line.recognition) return [];
          const task = tasks.get(line.id);
          const recognition = task?.id === line.recognition.id ? task : {
            ...line.recognition, status_code: "cancelled", quick_data: null,
            stage: "识别依据或任务已变化，请保存后刷新",
          };
          return [{ id: line.id, recognition }];
        }) };
      }));
    if (hasPerms("mes:quote:list") && quote.lines.some(line =>
      line.cnc_records?.some(r => ["queued", "running"].includes(r.status_code))))
      calls.push(request<CncProgress>(`/${id}/cnc-records`));
    const results = await Promise.all(calls);
    return { lines: results.flatMap(r => r.lines) };
  },
  notify: (message) => {
    progressMessage.value = message;
  },
});
watch(
  () => [
    draft.value,
    busy.value,
    importBusy.value,
    adoptionBusy.value,
    principal.permissions.join("|"),
    draft.value && hasPendingCnc(draft.value),
  ],
  () => progress.sync(),
);
watch(draft, () => {
  progressMessage.value = "";
});
const syncProgress = () => progress.sync();
onMounted(() => document.addEventListener("visibilitychange", syncProgress));
onBeforeUnmount(() => {
  clearTimeout(reviewTimer);
  active = false;
  generation++;
  progress.dispose();
  document.removeEventListener("visibilitychange", syncProgress);
});
async function openCnc(partId: string) {
  if (price.value) await savePrice(false);
  await router.push({ path: "/mes/quoting", query: { part_id: partId } });
}
const show = (row: Quote, actor = "view") =>
  router.push({
    path: "/mes/quotations",
    query: { quote_id: row.id, mode: actor },
  });
async function back() {
  if (business.value || price.value)
    await ElMessageBox.confirm(
      "离开页面前请确认已保存，需要返回列表吗？",
      "返回列表",
      { type: "warning" },
    );
  await router.push("/mes/quotations");
}
function canDelete(row: Quote) {
  return !!row.id && row.status_code === "draft" && hasPerms("mes:quotation:manage");
}
async function deleteQuote(row: Quote) {
  if (!canDelete(row)) return;
  await ElMessageBox.confirm(
    `确认删除询价草稿 ${row.quote_no} · R${row.revision}？`,
    "删除询价",
    { type: "warning", confirmButtonText: "删除" },
  );
  await request(`/${row.id}?version_no=${row.version_no}`, "delete");
  notifyTodosChanged();
  actionMessage("询价草稿已删除", "success");
  if (draft.value?.id === row.id) {
    await router.replace("/mes/quotations");
  } else {
    if (rows.value.length === 1 && page.value > 1) page.value--;
    await listing();
  }
}
function canVoid(row: Quote) {
  return (
    !!row.id &&
    hasPerms("mes:quotation:manage") &&
    ["pending", "pricing", "review", "sales_adjustment", "final_review", "quoted"].includes(row.status_code) &&
    (row.customer_order_count ?? 0) === 0
  );
}
async function voidQuote(row: Quote) {
  if (!canVoid(row)) return;
  const { value } = await ElMessageBox.prompt(
    `作废后会保留询价记录，本版报价不可用于生成客户订单。请填写 ${row.quote_no} · R${row.revision} 的作废原因。`,
    "作废询价",
    {
      type: "warning",
      confirmButtonText: "作废",
      inputValidator: (reason) => {
        const length = reason?.trim().length ?? 0;
        if (!length || length > 1000) return "请填写作废原因（1–1000 字）";
        return true;
      },
    },
  );
  const result = await request<Quote>(`/${row.id}/actions/void`, "post", {
    version_no: row.version_no,
    note: value.trim(),
  });
  notifyTodosChanged();
  actionMessage("询价已作废", "success");
  if (draft.value?.id === row.id) {
    draft.value = normalize(result);
    mode.value = "view";
  } else {
    if (status.value && rows.value.length === 1 && page.value > 1) page.value--;
    await listing();
  }
}
async function save(confirmation?: { line: QuoteLine; values: ReviewValues }, automatic = false) {
  if (!draft.value) return;
  const old = draft.value;
  const token = generation;
  const pending = confirmation ? { ...old, lines: old.lines.map(line =>
    line === confirmation.line ? { ...line, ...confirmation.values } : line) } : old;
  validateRequirements(pending);
  const payload = requirements(pending);
  const result = normalize(
    await request<Quote>(
      old.id ? `/${old.id}` : "",
      old.id ? "put" : "post",
      { ...payload, review_drawings: !!changedDrawings.value,
        lines: payload.lines.map(item => confirmation && item.id === confirmation.line.id
          ? { ...item, confirm_recognition_id: confirmation.line.recognition?.id } : item) },
    ),
  );
  if (generation !== token || draft.value !== old) return;
  reviewRow.value = undefined;
  reviewOriginal.value = JSON.parse(JSON.stringify(result));
  const created = !old.id;
  if (automatic) {
    // 保留输入焦点及保存期间继续编辑的客户要求。服务端按提交顺序返回货品。
    Object.assign(old, { id: result.id, quote_no: result.quote_no, version_no: result.version_no });
    result.lines.forEach((item, index) => {
      Object.assign(old.lines[index], { id: item.id, recognition: item.recognition });
    });
    progress.sync();
  } else draft.value = result;
  if (created)
    await router.replace({
      path: "/mes/quotations",
      query: { quote_id: result.id, mode: "sales" },
    });
  if (result.review_message) ElMessage.warning(result.review_message);
  else if (!automatic) ElMessage.success(confirmation ? "客户要求已保存并确认" : "保存成功");
}
async function confirmDrawing(values: ReviewValues) {
  const line = reviewRow.value;
  const quote = draft.value;
  if (!quote?.id || !line?.recognition || !quote.lines.includes(line) || !drawingStatus(line).data) return;
  if (business.value) return save({ line, values });
}
function canRetryDrawing(line: QuoteLine) {
  return business.value && !!line.id && !!line.recognition &&
    ["failed", "cancelled"].includes(line.recognition.status_code) && !drawingStatus(line).stale;
}
async function retryDrawing(line: QuoteLine, supplement = false) {
  const quote = draft.value;
  if (!quote?.id || !line.recognition || !quote.lines.includes(line) || !business.value) return;
  if (supplement ? !canSupplement(line) || drawingStatus(line).stale : !canRetryDrawing(line)) return;
  if (supplement) await confirmPaddle();
  if (draft.value !== quote) return;
  const result = await request<CncProgress>(`/${quote.id}/drawing-review/retry`, "post", {
    ...(supplement ? { supplement_paddle: true } : {}),
    version_no: quote.version_no, line_id: line.id, recognition_id: line.recognition.id,
  });
  if (draft.value !== quote) return;
  const task = result.lines.find(row => row.id === line.id)?.recognition;
  if (task) {
    line.recognition = task;
    ElMessage.success("该货品已重新排队识别");
  }
}
async function savePrice(notify = true, changes?: QuoteLine[], rate?: number) {
  const token = generation,
    old = draft.value!;
  const updates = new Map(changes?.map(line => [line.id, line]));
  const lines = old.lines.map(line => updates.get(line.id) ?? line);
  const payload = engineering({ ...old, lines });
  if (changes) {
    payload.lines = payload.lines.filter(line => updates.has(line.id) ||
      priceBaseline.get(line.id) !== JSON.stringify(line));
  }
  const result = normalize(
    await request<Quote>(`/${old.id}/engineering`, "put", {
      ...payload,
      ...(changes && { is_workstation_save: true }),
      ...(rate != null ? { manual_exchange_rate: rate } : {}),
    }),
  );
  if (!active || generation !== token || draft.value?.id !== old.id)
    throw Error("页面已变化，请返回询价后核对保存结果");
  if (changes) {
    const saved = new Map(result.lines.map(line => [line.id, line]));
    result.lines = old.lines.map(line => saved.get(line.id) ?? line);
  }
  const recognition = new Map(old.lines.map(line => [line.id, line.recognition]));
  for (const line of result.lines) line.recognition = recognition.get(line.id);
  rememberPrices(result);
  draft.value = result;
  if (notify) ElMessage.success("保存成功");
}
async function saveWorkstation(changes: QuoteLine[], rate?: number) {
  if (busy.value || adoptionBusy.value || importBusy.value)
    throw Error("正在处理报价，请稍后重试");
  busy.value = true;
  try {
    await savePrice(false, changes, rate);
    return draft.value!.lines;
  } finally {
    busy.value = false;
  }
}
async function persistForAdoption(): Promise<Quote> {
  await savePrice(false);
  return draft.value!;
}
// 办理结束后同步切回详情地址，下一次同一工序的通知才能触发重新加载。
async function showActionResult(result: Quote) {
  draft.value = normalize(result);
  mode.value = "view";
  const query = { ...route.query };
  delete query.new;
  delete query.notice_open;
  await router.replace({
    path: "/mes/quotations",
    query: { ...query, quote_id: result.id, mode: "view" },
  });
}
async function action(key: string) {
  const token = generation;
  if (
    (key === "approve" || key === "final_approve") &&
    reviewPriceChanged.value &&
    !priceAdjustmentReason.value.trim()
  )
    throw Error("调整报价时请填写改价说明");
  if (key === "submit") {
    validateRequirements(draft.value!, true);
    const reminder = submissionReminder(draft.value!.lines, savedLines.value);
    if (reminder) await ElMessageBox.confirm(
      reminder + "。可按当前录入的客户要求继续提交，AI 不会自动修改内容。",
      "图纸审核提醒", { type: "warning", confirmButtonText: "继续提交", cancelButtonText: "返回核对" });
  }
  if (key === "finish") validateEngineering(draft.value!);
  if (key === "approve") validateApproval(draft.value!);
  if (key === "final_approve") validateFinalApproval(draft.value!);
  let note = "";
  const returnTitle = {
    return: "退回业务",
    reject: "退回工程",
    final_reject: "退回初审",
    final_return_to_sales: "退回业务补充",
  }[key];
  if (returnTitle) {
    const prompt = key === "final_return_to_sales"
      ? "请说明需要调整的增加项目或折扣"
      : "请填写具体退回原因";
    const result = await ElMessageBox.prompt(prompt, returnTitle, {
      inputValidator: (value) => {
        const length = value?.trim().length ?? 0;
        return (length >= 1 && length <= 1000) || "请填写退回原因（1–1000 字）";
      },
    });
    note = result.value.trim();
  } else {
    const { readyCount, remainCount } = engineeringSubmitCounts(draft.value!);
    const confirmation = {
      finish: remainCount
        ? `提交 ${readyCount} 项已完成货品进入初审？其余 ${remainCount} 项可继续报价。`
        : "提交本版报价，进入初审？",
      approve: draft.value!.lines.some(line => canReviewLine(line) && mainLead(line)?.missing?.length)
        ? "部分货品的预计交期未包含全部加工时间。请确认最终交期已考虑缺失工时，再交回业务补充报价。"
        : "确认本次待初审货品的材料、价格及交期无误，交回业务补充报价？",
      final_approve: "确认本次待复审货品通过？全部货品通过后，本版报价可用于生成客户订单。",
    }[key];
    if (confirmation)
      await ElMessageBox.confirm(confirmation, "确认报价", { type: "warning" });
  }
  if (!active || token !== generation || !draft.value) return;
  const old = draft.value;
  const path =
    key === "submit"
      ? `${old.id ? `/${old.id}` : ""}/submit`
      : key === "finish"
        ? `/${old.id}/engineering/submit`
        : key === "approve"
          ? `/${old.id}/approve`
          : key === "final_approve"
            ? `/${old.id}/final-approve`
            : `/${old.id}/actions/${key}`;
  const body =
    key === "submit"
      ? requirements(old)
      : key === "finish"
        ? engineering(old)
        : key === "approve"
          ? approvalBody(old, priceAdjustmentReason.value, note)
          : key === "final_approve"
            ? finalApprovalBody(old, priceAdjustmentReason.value, note)
            : { version_no: old.version_no, note };
  const result = await request<Quote>(path, "post", body);
  notifyTodosChanged();
  if (!active || token !== generation || draft.value !== old) return;
  await showActionResult(result);
  ElMessage.success(
    {
      submit: "已提交工程报价",
      finish: "已提交报价初审",
      approve: "初审通过，待业务补充报价",
      final_approve: "复审通过",
      final_reject: "已退回初审",
      final_return_to_sales: "已退回业务补充",
      return: "已退回业务补充",
      reject: "已退回工程",
    }[key] || "操作成功",
  );
}
async function submitFinalReview() {
  const quote = draft.value;
  if (!quote?.id || !salesAdjustment.value) return;
  const token = generation;
  const body = finalReviewSubmission(quote);
  const confirmation = body.additional_items.length || legacyAdditionalItems.value.length || body.discount
    ? "确认增加项目和折扣无误，提交复审？"
    : "本单没有增加项目或折扣，仍要提交复审吗？";
  await ElMessageBox.confirm(confirmation, "提交复审", { type: "warning" });
  if (!active || token !== generation || draft.value?.id !== quote.id) return;
  const result = await request<Quote>(`/${quote.id}/submit-final-review`, "post", body);
  notifyTodosChanged();
  if (!active || token !== generation || draft.value?.id !== quote.id) return;
  await showActionResult(result);
  ElMessage.success("已提交报价复审");
}
async function revise() {
  await ElMessageBox.confirm("保留原版，创建新的业务录入修订？", "新建修订");
  const result = await request<Quote>(`/${draft.value!.id}/revisions`, "post", {
    version_no: draft.value!.version_no,
  });
  await show(result, "sales");
}
const recognizing = ref(false);
function confirmPaddle() {
  return ElMessageBox.confirm("仅将该货品的二维主图发送至 PaddleOCR 和配套 AI 服务，可能产生费用。只补充缺失的建议，保留已有值。确认有权发送并继续吗？",
    "PaddleOCR 补充识别", { type: "warning", confirmButtonText: "补充识别", cancelButtonText: "取消" });
}
async function analyze(lines = manualLines.value, supplement = false) {
  const quote = draft.value;
  if (!quote?.id || !canCnc.value || recognizing.value || !lines.length) return;
  const token = generation;
  recognizing.value = true;
  try {
    if (supplement) {
      if (lines.length !== 1 || !canSupplement(lines[0])) return;
      await confirmPaddle();
    } else await ElMessageBox.confirm(
      `对选中的 ${lines.length} 项进行快速识别。二维主图将发送至配置的云识别服务，启用备用方案时也可能发送至 PaddleOCR 和备用 AI 服务。三维模型在本地解析，已填写的报价不会被覆盖。继续吗？`,
      "AI 快速识别", { type: "warning" },
    );
    if (!active || token !== generation || draft.value !== quote) return;
    const result = await request<CncProgress>(`/${quote.id}/recognition`, "post", {
      version_no: quote.version_no,
      cloud_allowed: true,
      ...(supplement ? { paddle_recognition_id: lines[0].recognition?.id } : {}),
      line_ids: lines.map(line => line.id),
    });
    if (!active || token !== generation || draft.value?.id !== quote.id) return;
    const tasks = new Map(result.lines.map(item => [item.id, item.recognition]));
    for (const line of draft.value.lines)
      if (line.id && tasks.has(line.id)) line.recognition = tasks.get(line.id);
    progress.sync();
    if (tasks.size) ElMessage.success(`已提交 ${tasks.size} 项识别，可继续人工报价`);
    else ElMessage.warning("选中货品缺少主图纸或主模型，可直接人工报价");
  } catch (cause) {
    if (cause !== "cancel" && cause !== "close")
      ElMessage.warning((cause as Error)?.message || "识别暂不可用，可继续人工报价");
  } finally {
    recognizing.value = false;
  }
}
async function prepareExport(zip = false) {
  const quote = draft.value;
  if (!quote?.id || !canExport.value) return;
  const token = generation;
  const contact = await request<QuotationExportContact>(`/${quote.id}/export-contact`);
  if (!active || token !== generation || draft.value?.id !== quote.id) return;
  exportForm.value = {
    quoteId: quote.id,
    filename: `${quote.quote_no}_R${quote.revision}.${zip ? "zip" : "xlsx"}`,
    zip,
    contact,
  };
}
async function exportQuote() {
  const form = exportForm.value;
  if (!form || draft.value?.id !== form.quoteId) return;
  await download(
    `/api/mes/quotations/${form.quoteId}/export?with_drawings=${form.zip}`,
    form.filename,
    form.contact,
  );
  exportForm.value = undefined;
}
</script>

<template>
  <main v-loading="busy || importBusy" class="quotation-page">
    <header class="quotation-toolbar">
      <div class="quotation-heading">
        <h2>
          {{ draft ? `${draft.quote_no} · R${draft.revision}` : "询价报价" }}
        </h2>
        <p class="quotation-muted">
          业务整理客户需求，工程核价，初审及复审通过后输出报价。
        </p>
      </div>
      <div class="quotation-page-actions">
        <ActionButton
          v-if="draft?.status_code === 'quoted' && canExport"
          intent="download"
          :disabled="busy"
          @click="run(() => prepareExport())"
          >导出报价单</ActionButton
        >
        <el-button
          v-if="!draft && hasPerms('mes:sales_order:list')"
          @click="router.push('/mes/sales-orders')"
          >客户订单</el-button
        >
        <el-button
          v-if="
            draft?.status_code === 'quoted' &&
            hasPerms('mes:sales_order:list') &&
            hasPerms('mes:sales_order:manage')
          "
          type="primary"
          @click="createCustomerOrder(draft)"
          >生成客户订单</el-button
        >
        <el-button v-if="draft" @click="run(back)">返回列表</el-button>
        <ActionButton
          v-else-if="hasPerms('mes:quotation:manage')"
          intent="create"
          @click="router.push({ path: '/mes/quotations', query: { new: '1' } })"
          >新建询价</ActionButton
        >
        <el-button
          v-if="
            reviewLineCount(draft) > 0 &&
            !review && draft.can_approve &&
            hasPerms('mes:quotation:approve')
          "
          type="primary"
          @click="draft && show(draft, 'review')"
          >初审报价</el-button
        >
        <el-button
          v-if="draft?.status_code === 'sales_adjustment' && draft.can_submit_final_review && !salesAdjustment && hasPerms('mes:quotation:manage')"
          type="primary"
          @click="draft && show(draft, 'sales_adjustment')"
          >补充报价</el-button
        >
        <el-button
          v-if="finalReviewLineCount(draft) > 0 && !finalReview && draft.can_final_approve && hasPerms('mes:quotation:final_approve')"
          type="primary"
          @click="draft && show(draft, 'final_review')"
          >复审报价</el-button
        >
        <el-button
          v-if="draft && canDelete(draft)"
          type="danger"
          @click="run(() => deleteQuote(draft!))"
          >删除</el-button
        >
        <el-button
          v-if="draft && canVoid(draft)"
          type="danger"
          @click="run(() => voidQuote(draft!))"
          >作废</el-button
        >
      </div>
    </header>
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      :closable="false"
      show-icon
    />
    <el-alert v-if="noticeHint" :title="noticeHint" type="info" show-icon :closable="false" />
    <template v-if="!draft && route.query.new !== '1' && !route.query.quote_id">
      <el-form inline class="quotation-panel" @submit.prevent="run(search)"
        ><el-form-item label="搜索"
          ><el-input
            v-model="keyword"
            placeholder="单号、客户或询价名称"
            clearable /></el-form-item
        ><el-form-item label="状态"
          ><el-select
            v-model="status"
            placeholder="全部状态"
            clearable
            style="width: 180px"
            ><el-option
              v-for="(label, key) in labels"
              :key="key"
              :label="label"
              :value="key" /></el-select></el-form-item
        ><el-form-item class="quotation-filter-actions"
          ><el-button type="primary" native-type="submit">查询</el-button
          ><el-button @click="run(resetFilters)">重置</el-button
          ><el-button @click="run(listing)">刷新</el-button></el-form-item
        ></el-form
      >
      <section class="erp-list-panel" aria-label="询价报价列表">
        <el-table :data="rows" border
          ><el-table-column label="报价单 / 修订" min-width="220"
            ><template #default="{ row }"
              ><el-button link type="primary" @click="show(row as Quote)"
                >{{ row.quote_no }} · R{{ row.revision }}</el-button
              ></template
            ></el-table-column
          ><el-table-column
            prop="title"
            label="询价名称"
            min-width="180"
          /><el-table-column
            prop="customer_name_snapshot"
            label="客户"
            min-width="160"
          /><el-table-column label="状态" min-width="180"
            ><template #default="{ row }"
              ><el-tag
                :type="statusTypes[row.status_code] || 'info'"
                :class="{ 'quotation-review': row.status_code === 'review' }"
                >{{ labels[row.status_code] }}</el-tag
              >
              <div v-if="progressText(row as Quote)" class="quotation-muted">
                {{ progressText(row as Quote) }}
              </div></template
            ></el-table-column
          ><el-table-column
            v-if="hasPerms('mes:sales_order:list')"
            label="成交记录"
            width="130"
            ><template #default="{ row }"
              ><el-button
                link
                type="primary"
                @click="
                  router.push({
                    path: '/mes/sales-orders',
                    query: { quotation_id: row.id },
                  })
                "
                >{{ row.customer_order_count || 0 }} 张订单</el-button
              ></template
            ></el-table-column
          ><RecordTimeColumns />
          <el-table-column label="操作" min-width="260"
            ><template #default="{ row }"
              ><el-button link @click="show(row as Quote)">查看</el-button
              ><el-button
                v-if="
                  row.status_code === 'draft' &&
                  hasPerms('mes:quotation:manage')
                "
                link
                type="primary"
                @click="show(row as Quote, 'sales')"
                >编辑需求</el-button
              ><el-button
                v-if="
                  pendingLineCount(row as Quote) > 0 &&
                  !['draft', 'quoted', 'voided'].includes(row.status_code) &&
                  hasPerms('mes:quotation:price')
                "
                link
                type="primary"
                @click="show(row as Quote, 'engineering')"
                >工程报价</el-button
              ><el-button
                v-if="
                  reviewLineCount(row as Quote) > 0 && row.can_approve &&
                  hasPerms('mes:quotation:approve')
                "
                link
                type="primary"
                @click="show(row as Quote, 'review')"
                >初审报价</el-button
              ><el-button
                v-if="row.status_code === 'sales_adjustment' && row.can_submit_final_review && hasPerms('mes:quotation:manage')"
                link
                type="primary"
                @click="show(row as Quote, 'sales_adjustment')"
                >补充报价</el-button
              ><el-button
                v-if="finalReviewLineCount(row as Quote) > 0 && row.can_final_approve && hasPerms('mes:quotation:final_approve')"
                link
                type="primary"
                @click="show(row as Quote, 'final_review')"
                >复审报价</el-button
              ><el-button
                v-if="
                  row.status_code === 'quoted' &&
                  hasPerms('mes:sales_order:list') &&
                  hasPerms('mes:sales_order:manage')
                "
                link
                type="primary"
                @click="createCustomerOrder(row as Quote)"
                >生成客户订单</el-button
              ><el-button
                v-if="canDelete(row as Quote)"
                link
                type="danger"
                @click="run(() => deleteQuote(row as Quote))"
                >删除</el-button
              ><el-button
                v-if="canVoid(row as Quote)"
                link
                type="danger"
                @click="run(() => voidQuote(row as Quote))"
                >作废</el-button
              ></template
            ></el-table-column
          ></el-table
        >
        <ListPagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :disabled="busy"
          @current-change="run(listing)"
          @size-change="run(search)"
        />
      </section>
    </template>
    <template v-if="draft">
      <div class="quotation-toolbar quotation-status">
        <el-tag
          :type="statusTypes[draft.status_code] || 'info'"
          :class="{ 'quotation-review': draft.status_code === 'review' }"
          >{{ labels[draft.status_code] }}</el-tag
        ><span v-if="progressText(draft)" class="quotation-muted">
          {{ progressText(draft) }}
        </span>
        <span v-if="draft.return_reason"
          >退回原因：{{ draft.return_reason }}</span
        >
      </div>
      <el-form
        label-position="top"
        class="quotation-panel"
        :disabled="!business"
        ><div class="quotation-fields">
          <el-form-item label="询价名称" required
            ><el-input v-model="draft.title" maxlength="128" /></el-form-item
          ><el-form-item label="客户" required
            ><el-select v-if="business" v-model="draft.customer_id"
              ><el-option
                v-for="customer in customers"
                :key="customer.id"
                :value="customer.id"
                :label="customer.name" /></el-select
            ><el-input
              v-else
              :model-value="draft.customer_name_snapshot" /></el-form-item
          ><el-form-item label="币种"
            ><el-select v-model="draft.currency"
              ><el-option
                v-for="currency in ['EUR', 'CNY', 'USD']"
                :key="currency"
                :value="currency"
                :label="currency" /></el-select></el-form-item
          ><el-form-item label="报价截止日期"
            ><el-date-picker
              v-model="draft.deadline"
              type="date"
              value-format="YYYY-MM-DD"
          /></el-form-item>
        </div>
        <el-form-item label="询价说明"
          ><el-input v-model="draft.note" maxlength="1000" /></el-form-item
      ></el-form>
      <section class="quotation-panel erp-list-panel" :inert="savingReview || undefined">
        <div class="quotation-toolbar">
          <h3>
            {{
              review
                ? "报价初审明细"
                : finalReview
                  ? "报价复审明细"
                : price
                  ? "工程报价明细"
                  : "货品与客户要求"
            }}
          </h3>
          <el-dialog v-model="mergeOpen" title="合并货品" width="min(900px, 94vw)" append-to-body destroy-on-close>
            <p>请选择每行的用途。所有附件都会保留，只有主货品和数量档参与数量报价。</p>
            <el-table :data="mergePlan" border max-height="360">
              <el-table-column label="图号 / 附件" min-width="185">
                <template #default="{ row }">
                  <strong>{{ row.line.drawing_no }}</strong>
                  <div v-for="file in row.line.files" :key="file.attachment_id" class="merge-file">{{ file.name }}</div>
                </template>
              </el-table-column>
              <el-table-column label="数量" width="106">
                <template #default="{ row }">{{ row.line.quantity }} {{ row.line.unit_name }}</template>
              </el-table-column>
              <el-table-column label="客户备注" min-width="128" prop="line.note" />
              <el-table-column label="合并方式" width="156">
                <template #default="{ row }">
                  <el-select :model-value="row.mode" @change="setMergeMode(row as MergeRow, $event)">
                    <el-option label="主货品" value="primary" />
                    <el-option label="数量档" value="tier" />
                    <el-option label="附加项目" value="fee" />
                    <el-option label="仅合并附件" value="files" />
                  </el-select>
                </template>
              </el-table-column>
              <el-table-column label="附加项目" min-width="155">
                <template #default="{ row }">
                  <el-select v-if="row.mode === 'fee'" v-model="row.code" placeholder="请选择项目">
                    <el-option v-for="opt in additionalItemOptions" :key="opt.item_code" :value="opt.item_code" :label="opt.item_name" />
                  </el-select>
                  <span v-else>—</span>
                </template>
              </el-table-column>
            </el-table>
            <el-alert v-if="mergePreview.error" :title="mergePreview.error" type="warning" :closable="false" />
            <div v-if="mergePreview.result" class="merge-preview">
              <strong>合并预览 · {{ mergePreview.result.merged.drawing_no }}</strong>
              <div>数量档　{{ mergePreview.result.quantities.join(" / ") }} {{ mergePreview.result.merged.unit_name }}</div>
              <div>附加项目　{{ mergePreview.result.merged.additional_items.map(i => i.item_name_snapshot || feeName(i.item_code)).join("、") || "无" }}</div>
              <div>客户备注　{{ mergePreview.result.merged.note || "无" }}　·　附件 {{ mergePreview.result.merged.files.length }} 份</div>
            </div>
            <template #footer><div class="erp-form-actions">
              <el-button @click="mergeOpen = false">取消</el-button>
              <el-button type="primary" :disabled="!mergePreview.result" @click="confirmMerge">确认合并</el-button>
            </div></template>
          </el-dialog>
          <QuotationImports
            v-if="business"
            ref="importer"
            :lines="draft.lines"
            @apply="(value) => { detailTable?.clearSelection(); if (draft) draft.lines = value; }"
            @busy="(value) => (importBusy = value)"
          >
            <ActionButton intent="create" :disabled="busy || importBusy || selected.length < 2"
              :title="selected.length < 2 ? '请至少勾选两项货品' : '合并选中的货品'"
              @click="openMerge">合并货品（{{ selected.length }}）</ActionButton>
            <ActionButton intent="create" @click="addGoods"
              >添加货品</ActionButton
            >
          </QuotationImports>
          <ManualCostDialog v-if="draft.id && !business && savedCostLines.length" ref="costViewer"
            :key="draft.id" :quote-id="draft.id" :lines="savedCostLines" :currency="draft.currency" :disabled="busy" />
          <div v-if="price" class="quotation-page-actions">
            <template v-if="hasPerms('mes:quote:list') && hasPerms('mes:quote:rules')">
              <el-button :disabled="busy" @click="ruleEditor?.show('manual')">核价字段配置</el-button>
              <QuoteRules ref="ruleEditor" :org-id="draft.org_id" />
            </template>
            <BatchManualCost v-if="draft.id" ref="workstation" :key="draft.id" :quote-id="draft.id" :currency="draft.currency"
              :org-id="draft.org_id" :version-no="draft.version_no"
              :lines="workstationLines" :source-lines="draft.lines" :disabled="busy" :persist="saveWorkstation"
              :saved-rate="draft.manual_exchange_rate" :recognizing="recognizing"
              :can-retry="canCnc" :recognition-message="progressMessage" @retry="analyze"
              @supplement="line => analyze([line], true)" />
            <el-button
              v-if="canCnc"
              type="primary"
              :disabled="!manualLines.length || recognizing"
              @click="analyze()"
              >AI 快速识别（{{ manualLines.length }}）</el-button
            >
          </div>
          <el-button
            v-if="salesAdjustment"
            type="primary"
            :disabled="busy || !draft.lines.length || !additionalItemOptions.length"
            @click="openBatchAdditionalItem"
          >批量增加项目</el-button>
        </div>
        <p v-if="business" class="quotation-muted">
          同一图号可点击「增加 / 编辑数量档」填写最多五档，模具费等在「附加项目」选择。已有重复行可勾选后合并。按同名图号配对，每项最多 20 份附件，AI 报价只使用主图纸和主模型。自动报价支持 PDF、图片、DXF、STEP / IGES（分离多实体按整体汇总） 和封闭网格。DWG、SLDPRT、PRT、X_T、X_B 单独解析需相应转换器。
        </p>
        <p v-if="price" class="quotation-muted">
          单件净重和开模费可留空。完成报价并保存后自动生成最终交期，已完成的货品可先提交初审。
        </p>
        <p v-if="review" class="quotation-muted">
          最终交期已按主数量档带入，可直接调整。标记“暂估”的交期未计入全部加工时间，请核对。系数同时适用于各数量档和工程核价的附加项目。改价须填写说明，初审通过后由业务发起人补充报价。
        </p>
        <p v-if="finalReview" class="quotation-muted">
          复审可填写价格系数。留空则沿用初审系数；填写后按工程原价重新计算对客单价，不必退回初审。
          固定金额不随系数变化。增加项目或折扣需要调整时退回业务补充。
        </p>
        <DrawingReview v-if="showDrawingReview && reviewRow && draft.id" :line="reviewRow" :quote-id="draft.id"
          :editable="business" :busy="busy" :confirmed="drawingStatus(reviewRow).confirmed"
          :confirmable="business && reviewRow.recognition?.status_code === 'completed' && !!Object.keys(reviewRow.recognition.quick_data ?? {}).length"
          @close="reviewRow = undefined" @confirm="values => run(() => confirmDrawing(values))" />
        <p v-if="business" class="quotation-muted">
          {{ savingReview ? "正在保存草稿…" : "主图纸或主模型匹配且必填信息齐全后，自动保存草稿并在后台审核。" }}
          启用云识别时，二维主图会发送至配置的识别服务，可能产生费用。可随时提交工程报价，无需等待审核。
        </p>
        <div v-if="reviewProgress" class="drawing-progress" role="status" aria-live="polite">
          <strong>AI 图纸审核</strong>
          <el-progress :percentage="reviewProgress.percent" :show-text="false" :stroke-width="8"
            :status="reviewProgress.failed || reviewProgress.check ? 'warning' :
              reviewProgress.percent === 100 ? 'success' : undefined" />
          <strong>已识别 {{ reviewProgress.completed }} / {{ reviewProgress.total }} 项</strong>
          <span v-if="reviewProgress.running">识别中 {{ reviewProgress.running }}</span>
          <span v-if="reviewProgress.queued">排队中 {{ reviewProgress.queued }}</span>
          <span v-if="reviewProgress.waiting">未开始 {{ reviewProgress.waiting }}</span>
          <span v-if="reviewProgress.failed" class="drawing-failure">失败或中断 {{ reviewProgress.failed }}</span>
          <span v-if="reviewProgress.check" class="drawing-check">待核对 {{ reviewProgress.check }}</span>
          <span v-if="reviewProgress.percent === 100 && !reviewProgress.check" class="drawing-done">审核完成</span>
        </div>
        <p v-if="showDrawingReview && progressMessage" class="quotation-muted">{{ progressMessage }}</p>
        <div class="quotation-line-toolbar">
          <el-form
            v-if="review || finalReview"
            inline
            class="erp-query-form"
            @submit.prevent="run(async () => applyRateToLines())"
          >
            <el-form-item :label="review ? '初审系数' : '复审系数'">
              <el-input-number
                v-model="applyRate"
                class="quotation-rate-input"
                :min="0.0001"
                :max="100"
                :precision="4"
                :step="0.1"
                controls-position="right"
              />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="run(async () => applyRateToLines())"
                >应用到全部待审货品</el-button
              >
            </el-form-item>
          </el-form>
          <el-form
            inline
            class="quotation-line-search erp-query-form"
            @submit.prevent="linePage = 1"
          >
            <el-form-item label="图号"
              ><el-input
                v-model="lineKeyword"
                aria-label="工程明细图号"
                placeholder="按图号搜索"
                clearable
            /></el-form-item>
            <el-form-item
              ><el-button type="primary" native-type="submit">查询</el-button
              ><el-button
                @click="
                  lineKeyword = '';
                  onlyDrawingIssues = false;
                  linePage = 1;
                "
                >重置</el-button
              ></el-form-item
            >
            <el-form-item v-if="showDrawingReview">
              <el-checkbox v-model="onlyDrawingIssues" @change="linePage = 1">只看待核对（{{ issueCount }}）</el-checkbox>
            </el-form-item>
            <el-form-item
              ><span class="quotation-muted"
                >共 {{ draft.lines.length }} 项，匹配
                {{ filteredLines.length }} 项<span
                  v-if="price && selected.length"
                  >；已选 {{ selected.length }} 项（跨页保留）</span
                ></span
              ></el-form-item
            >
          </el-form>
        </div>
        <div v-if="price" class="quotation-detail-selection erp-query-form">
          <el-button link type="primary" @click="selectAllDetail"
            >选择全部匹配项（{{ filteredLines.length }}）</el-button
          >
          <el-button
            link
            :disabled="!selected.length"
            @click="detailTable?.clearSelection()"
            >清空选择</el-button
          >
          <EngineeringFees :lines="manualLines" :currency="draft.currency" :busy="busy" />
        </div>
        <el-table
          ref="detailTable"
          :data="visibleLines"
          :row-key="detailRowKey"
          max-height="580"
          border
          @selection-change="(value) => (selected = value)"
        >
          <el-table-column
            v-if="price || business"
            type="selection"
            width="48"
            reserve-selection
          />
          <el-table-column
            v-if="draft.status_code !== 'draft'"
            label="货品进度"
            width="100"
            ><template #default="{ row }">{{
              lineLabels[row.status_code || "pending"] || "待报价"
            }}</template></el-table-column
          >
          <el-table-column label="图号 / 版本" min-width="210" fixed
            ><template #default="{ row }"
              ><el-input
                v-model="row.drawing_no"
                :disabled="!business"
                placeholder="图号"
                maxlength="64"
              /><el-input
                v-model="row.drawing_revision"
                :disabled="!business"
                placeholder="版本"
                maxlength="32"
              /><el-button
                v-if="price"
                link
                type="primary"
                @click="history?.open(row as QuoteLine)"
                >历史报价</el-button
              ><el-button v-if="canCnc && canPriceLine(row as QuoteLine) && canSupplement(row as QuoteLine)" link type="primary"
                :disabled="recognizing || busy" @click="analyze([row as QuoteLine], true)">PaddleOCR 补识别</el-button></template
            ></el-table-column
          >
          <el-table-column v-if="showDrawingReview" label="AI 图纸审核" width="156">
            <template #default="{ row }">
              <el-button v-if="drawingStatus(row as QuoteLine).data" link
                :type="drawingStatus(row as QuoteLine).tone"
                :disabled="busy || importBusy" @click="reviewRow = row as QuoteLine">
                {{ drawingStatus(row as QuoteLine).label }} ›
              </el-button>
              <template v-else-if="canRetryDrawing(row as QuoteLine)">
                <span :title="row.recognition?.stage">未完成</span>
                <el-button link type="primary" :disabled="busy || importBusy || savingReview"
                  @click="run(() => retryDrawing(row as QuoteLine))">重新识别</el-button>
              </template>
              <span v-else :title="row.recognition?.stage">{{ drawingStatus(row as QuoteLine).label }}</span>
              <div v-if="business && canSupplement(row as QuoteLine) && !drawingStatus(row as QuoteLine).stale">
                <el-button link type="primary" :disabled="busy || importBusy || savingReview"
                  @click="run(() => retryDrawing(row as QuoteLine, true))">PaddleOCR 补识别</el-button>
              </div>
            </template>
          </el-table-column>
          <el-table-column :label="'附加项目（' + draft.currency + '，每项一次）'" min-width="260">
            <template #default="{ row }">
              <div v-for="(item, index) in row.additional_items" :key="item.item_code" class="quotation-fee-row">
                <span>{{ item.item_name_snapshot || feeName(item.item_code) }}</span>
                <el-button v-if="business || (salesAdjustment && row.status_code === 'sales_adjustment' && !item.is_requested)" link type="danger"
                  :disabled="busy" @click="row.additional_items.splice(index, 1)">移除</el-button>
                <span v-if="!business && row.tooling_in_unit_price && item.item_code === 'tooling'">已分摊至单价</span>
                <el-input-number v-else-if="canPriceLine(row as QuoteLine) && item.is_requested"
                  v-model="item.engineering_amount" :precision="2" :min="0" :max="100000000" :disabled="busy" placeholder="工程金额" />
                <template v-else-if="salesAdjustment && row.status_code === 'sales_adjustment'">
                  <el-checkbox v-if="item.is_requested" v-model="item.is_fixed_price"
                    @change="applyCustomerPrices(row as QuoteLine, {useFinal:false})">固定金额</el-checkbox>
                  <el-input-number v-model="item.amount" :min="0" :precision="2"
                    :disabled="busy || (item.is_requested && !item.is_fixed_price)" placeholder="项目金额" />
                </template>
                <span v-else-if="!business"> · {{ item.amount?.toFixed(2) ?? "待核价" }}{{ item.is_fixed_price ? "（固定）" : "" }}</span>
              </div>
              <el-dropdown v-if="business || (salesAdjustment && row.status_code === 'sales_adjustment')" trigger="click" @command="addFee(row as QuoteLine, $event)">
                <el-button type="primary" link :disabled="busy">+ 添加附加项目</el-button>
                <template #dropdown><el-dropdown-menu>
                  <el-dropdown-item v-for="opt in additionalItemOptions" :key="opt.item_code" :command="opt.item_code"
                    :disabled="(row.tooling_in_unit_price && opt.item_code === 'tooling') || row.additional_items?.some((i: {item_code:string}) => i.item_code === opt.item_code)">
                    {{ opt.item_name }}
                  </el-dropdown-item>
                </el-dropdown-menu></template>
              </el-dropdown>
              <span v-else-if="!row.additional_items?.length">—</span>
            </template>
          </el-table-column>
          <el-table-column
            v-if="!business && hasPerms('mes:quotation:price')"
            label="历史报价参考"
            min-width="225"
          >
            <template #default="{ row }">
              <template v-if="row.historical_reference">
                <div>
                  {{ row.historical_reference.unit_price }}
                  {{ row.historical_reference.currency }} /
                  {{ row.historical_reference.quantity }}
                  {{ row.historical_reference.unit_name }}
                </div>
                <div class="quotation-muted">
                  {{ row.historical_reference.quote_no }} · R{{
                    row.historical_reference.revision
                  }}
                </div>
                <el-tag
                  size="small"
                  :type="
                    row.historical_reference.is_compatible ? 'info' : 'warning'
                  "
                  >{{
                    row.historical_reference.is_compatible
                      ? "相同条件报价"
                      : "条件有差异，请核对"
                  }}</el-tag
                >
              </template>
              <span v-else>暂无历史报价</span>
            </template>
          </el-table-column>
          <el-table-column label="数量档报价" min-width="150"
            ><template #default="{ row }"
              ><QuantityTiers
                :line="row as QuoteLine"
                :business="business"
                :price="canPriceLine(row as QuoteLine)"
                :review="canReviewLine(row as QuoteLine) || canFinalReviewLine(row as QuoteLine)"
                :original="originalLine(reviewOriginal, row as QuoteLine)"
                :currency="draft.currency"
                @primary="(value) => Object.assign(row, value)"
                @update="(value) => (row.quantity_tiers = value)" /></template
          ></el-table-column>
          <el-table-column label="客户要求材料" min-width="160"
            ><template #default="{ row }"
              ><el-input
                v-model="row.customer_material"
                :class="{ 'drawing-mismatch': mismatch(row as QuoteLine, 'customer_material') }"
                :disabled="!business"
                maxlength="128" />
              <!-- Reserve the manual pricing action height to align both material inputs. -->
              <el-button v-if="!business && (canPriceLine(row as QuoteLine) || row.manual_cost)" link type="primary" aria-hidden="true" tabindex="-1" style="visibility: hidden">人工核价</el-button>
            </template
          ></el-table-column>
          <el-table-column label="成品尺寸 (mm)" min-width="158">
            <template #default="{ row }">
              <el-input v-model="row.customer_dimensions" maxlength="128" :disabled="!business"
                :class="{ 'drawing-mismatch': mismatch(row as QuoteLine, 'customer_dimensions') }"
                placeholder="长 × 宽 × 高 或 Φ外径" />
            </template>
          </el-table-column>
          <el-table-column v-if="!business" label="报价采用材料" min-width="175"
            ><template #default="{ row }"
              ><el-input
                v-model="row.quoted_material"
                :disabled="!canPriceLine(row as QuoteLine) || !!row.manual_cost"
                @change="!canReuseHistoricalRoute(row as QuoteLine) && selectHistoricalRoute(row as QuoteLine, false)"
                maxlength="128" />
              <el-button v-if="canPriceLine(row as QuoteLine)" link type="primary" :disabled="busy"
                @click="openManualLine(row as QuoteLine)">{{ row.manual_cost ? "编辑人工核价" : "人工核价" }}</el-button>
              <el-button v-else-if="row.manual_cost" link type="primary" :disabled="busy"
                @click="costViewer?.open(row.id)">查看人工核价</el-button></template
          ></el-table-column>
          <el-table-column v-if="!business" label="工艺路线" min-width="205">
            <template #default="{ row }">
              <span v-if="row.manual_cost">生产工单中配置</span>
              <el-tag v-else-if="row.adopted_cnc_quote_id" size="small" type="success">已采用工艺路线</el-tag>
              <template v-else-if="canPriceLine(row as QuoteLine) && row.historical_route">
                <el-checkbox
                  :model-value="!!row.historical_route_line_id"
                  :disabled="!canReuseHistoricalRoute(row as QuoteLine)"
                  @change="selectHistoricalRoute(row as QuoteLine, !!$event)"
                >沿用历史工艺</el-checkbox>
                <div class="quotation-muted">
                  {{ row.historical_route.quote_no }} · R{{ row.historical_route.revision }}
                </div>
                <el-tooltip :content="row.historical_route.operation_names.join(' → ')" placement="top">
                  <span>{{ row.historical_route.operation_names.length }} 道工序</span>
                </el-tooltip>
                <div v-if="!canReuseHistoricalRoute(row as QuoteLine)" class="quotation-muted">采用材料有差异</div>
              </template>
              <span v-else>待配置</span>
            </template>
          </el-table-column>
          <el-table-column
            v-if="!business"
            :label="`工程原价（${draft.currency}，未税）`"
            min-width="175"
            ><template #default="{ row }"
              ><el-input-number
                v-if="canPriceLine(row as QuoteLine)"
                v-model="row.unit_price"
                :disabled="!!row.manual_cost"
                @update:model-value="(value) => (row.engineering_unit_price = value)"
                :min="0"
                :max="100000000"
                :precision="2"
                controls-position="right"
              />
              <span v-else>{{
                engineeringPrice(row as QuoteLine) ?? "未报价"
              }}</span></template
            ></el-table-column
          >
          <el-table-column
            v-if="draft.status_code !== 'draft'"
            label="单件净重（kg）"
            min-width="160"
            ><template #default="{ row }"
              ><el-input-number
                v-model="row.weight_kg"
                :disabled="!canPriceLine(row as QuoteLine)"
                :min="0"
                :max="1000000"
                :placeholder="canPriceLine(row as QuoteLine) ? '可留空' : '—'"
                :precision="6"
                controls-position="right" /></template
          ></el-table-column>
          <el-table-column
            v-if="!business && !price"
            label="初审系数"
            min-width="180"
            class-name="quotation-rate-cell"
            ><template #default="{ row }"
              ><el-input-number
                v-if="canReviewLine(row as QuoteLine)"
                v-model="row.first_review_rate"
                class="quotation-rate-input"
                :min="0.0001"
                :max="100"
                :precision="4"
                :step="0.1"
                controls-position="right"
                @change="refreshCustomerPrices(row as QuoteLine, false)"
              />
              <span v-else>{{
                row.first_review_rate == null ? "—" : row.first_review_rate
              }}</span></template
            ></el-table-column
          >
          <el-table-column
            v-if="!business && !price"
            label="复审系数"
            min-width="180"
            class-name="quotation-rate-cell"
            ><template #default="{ row }"
              ><el-input-number
                v-if="canFinalReviewLine(row as QuoteLine)"
                v-model="row.final_review_rate"
                class="quotation-rate-input"
                :min="0.0001"
                :max="100"
                :precision="4"
                :step="0.1"
                controls-position="right"
                @change="refreshCustomerPrices(row as QuoteLine, true)"
              />
              <span v-else>{{
                row.final_review_rate == null ? "—" : row.final_review_rate
              }}</span></template
            ></el-table-column
          >
          <el-table-column
            v-if="!business && !price"
            :label="`对客单价（${draft.currency}，未税）`"
            min-width="150"
            ><template #default="{ row }">{{
              row.unit_price ?? "未报价"
            }}</template></el-table-column
          >
          <el-table-column
            v-if="!business"
            label="预计交期（自然日）" min-width="185">
            <template #default="{ row }">
              <div v-for="e in row.lead_estimates" :key="e.quantity">
                {{ Number(e.quantity) }} {{ row.unit_name }} · {{ e.suggested_days ?? e.days ?? '—' }} 天
                <div v-if="e.missing?.length" class="lead-warning">
                  暂估 · {{ e.missing.includes('加工工时') ? '仅含固定工期' : '未计入部分工时，缺少费率或汇率（' + e.missing.join('、') + '）' }}
                </div>
              </div>
              <span v-if="!row.lead_estimates?.length">—</span>
            </template>
          </el-table-column>
          <el-table-column v-if="!business"
            label="最终交期（自然日）"
            min-width="150"
            ><template #default="{ row }"
              ><el-input-number
                v-if="canReviewLine(row as QuoteLine)"
                v-model="row.lead_days"
                :min="1"
                :max="3650"
                :precision="0"
                controls-position="right"
              />
              <span v-else>{{
                row.lead_days == null ? "待确认" : `${row.lead_days} 天`
              }}</span></template
            ></el-table-column
          >
          <el-table-column label="图纸 / 模型" min-width="300">
            <template #default="{ row }">
              <QuotationFiles :line="row as QuoteLine" :quote-id="draft.id" :editable="business"
                :busy="busy || importBusy" @pick="importer?.pick(row as QuoteLine)" />
            </template>
          </el-table-column>
          <el-table-column label="描述" min-width="180"
            ><template #default="{ row }"
              ><el-input
                v-model="row.description"
                :disabled="!business"
                maxlength="128" /></template
          ></el-table-column>
          <el-table-column label="数量 / 单位" min-width="170"
            ><template #default="{ row }"
              ><el-input-number
                v-model="row.quantity"
                :disabled="!business"
                :min="0.001"
                :max="1000000"
                :precision="3"
                controls-position="right" /><el-input
                v-model="row.unit_name"
                :disabled="!business"
                maxlength="16" /></template
          ></el-table-column>
          <el-table-column label="热处理 / 表面处理 / 客户备注" min-width="245"
            ><template #default="{ row }"
              ><el-input
                v-model="row.heat_treatment"
                :class="{ 'drawing-mismatch': mismatch(row as QuoteLine, 'heat_treatment') }"
                :disabled="!business"
                placeholder="热处理"
                maxlength="256" /><el-input
                v-model="row.surface_treatment"
                :class="{ 'drawing-mismatch': mismatch(row as QuoteLine, 'surface_treatment') }"
                :disabled="!business"
                placeholder="表面处理"
                maxlength="500" /><el-input
                v-model="row.note"
                :disabled="!business"
                placeholder="客户备注"
                maxlength="1000" /></template
          ></el-table-column>
          <el-table-column
            v-if="!business && hasPerms('mes:quotation:price')"
            label="工程内部说明（不导出）"
            min-width="220"
            ><template #default="{ row }"
              ><el-input
                v-model="row.engineering_note"
                :disabled="!canPriceLine(row as QuoteLine)"
                maxlength="1000" /></template
          ></el-table-column>
          <el-table-column v-if="business" label="操作" width="80"
            ><template #default="{ row }"
              ><el-button
                link
                type="danger"
                @click="removeGoods(row as QuoteLine)"
                >移除</el-button
              ></template
            ></el-table-column
          >
        </el-table>
        <ListPagination
          v-model:current-page="linePage"
          v-model:page-size="linePageSize"
          :total="filteredLines.length"
          :disabled="busy || importBusy || adoptionBusy"
          @size-change="linePage = 1"
        />
        <p v-if="legacyAdditionalItems.length" class="quotation-muted">
          历史整单项目
          <template v-for="item in legacyAdditionalItems" :key="item.item_code">
            · {{ item.item_name_snapshot || item.item_code }} {{ item.amount?.toFixed(2) }} {{ draft.currency }}
          </template>
        </p>
        <el-dialog
          v-if="salesAdjustment"
          v-model="batchAdditionalItem.visible"
          title="批量增加项目"
          width="min(460px, 92vw)"
        >
          <el-form label-position="top" @submit.prevent="applyBatchAdditionalItem">
            <el-form-item v-if="lineKeyword.trim()" label="应用范围">
              <el-radio-group v-model="batchAdditionalItem.scope">
                <el-radio value="filtered">查询匹配（{{ filteredLines.length }} 项）</el-radio>
                <el-radio value="all">全部货品（{{ draft.lines.length }} 项）</el-radio>
              </el-radio-group>
            </el-form-item>
            <p class="quotation-muted">跨页添加或更新同名项目，保留其他费用。已核价的同名项目将改为固定金额。</p>
            <el-form-item label="项目类型" required>
              <el-select v-model="batchAdditionalItem.itemCode" placeholder="选择项目类型" filterable>
                <el-option
                  v-for="option in additionalItemOptions"
                  :key="option.item_code"
                  :label="option.item_name"
                  :value="option.item_code"
                />
              </el-select>
            </el-form-item>
            <el-form-item :label="`项目金额（${draft.currency}）`" required>
              <el-input-number
                v-model="batchAdditionalItem.amount"
                :min="0"
                :max="100000000"
                :precision="2"
                :controls="false"
              />
            </el-form-item>
            <div class="erp-form-actions">
              <div class="erp-form-actions__primary">
                <el-button @click="batchAdditionalItem.visible = false">取消</el-button>
                <el-button type="primary" native-type="submit" :disabled="!canApplyBatchAdditionalItem">
                  应用到 {{ batchAdditionalItemLines.length }} 项货品
                </el-button>
              </div>
            </div>
          </el-form>
        </el-dialog>
      </section>
      <HistoricalPrices
        v-if="draft && price"
        ref="history"
        :currency="draft.currency"
        :customer-id="draft.customer_id"
        :editable="price"
      />
      <CncAdoptionPanel
        v-if="hasPerms('mes:quotation:price')"
        :quote="draft"
        :editable="price"
        :disabled="busy || importBusy"
        :progress-message="progressMessage"
        :persist="persistForAdoption"
        @busy="(value) => (adoptionBusy = value)"
        @update="(value) => (draft = value)"
        @open="(partId) => run(() => openCnc(partId))"
        @manual="openManualLine"
      />
      <section v-if="review || finalReview" class="quotation-panel">
        <el-form label-position="top">
          <el-form-item label="改价说明" :required="reviewPriceChanged">
            <el-input
              v-model="priceAdjustmentReason"
              type="textarea"
              :rows="2"
              maxlength="1000"
              show-word-limit
              placeholder="调整任意对客单价时必填，说明将随审核记录保存"
            />
          </el-form-item>
        </el-form>
      </section>
      <QuotationAdjustments
        v-if="draft.adjustments"
        v-model="draft.adjustments"
        :currency="draft.currency"
        :editable="!!salesAdjustment"
        :busy="busy"
      />
      <section v-if="draft.events?.length" class="quotation-panel">
        <h3>操作记录</h3>
        <el-table :data="draft.events" size="small" max-height="360"
          ><el-table-column
            prop="created_at"
            label="时间"
            min-width="200" /><el-table-column
            prop="action_key"
            label="动作"
            width="140"
            ><template #default="{ row }">{{
              actionLabels[row.action_key] || row.action_key
            }}</template></el-table-column
          ><el-table-column prop="note" label="说明" show-overflow-tooltip
        /></el-table>
      </section>
      <footer class="erp-form-actions quotation-panel">
        <div
          v-if="canExport"
          class="erp-form-actions__secondary"
        >
          <ActionButton intent="download" @click="run(() => prepareExport())">
            导出 Excel
          </ActionButton>
          <ActionButton intent="download" @click="run(() => prepareExport(true))">
            打包图纸与报价
          </ActionButton>
        </div>
        <div class="erp-form-actions__primary">
          <el-button v-if="business" @click="run(save)">保存录入</el-button
          ><el-button
            v-if="business"
            type="primary"
            @click="run(() => action('submit'))"
            >提交工程报价</el-button
          ><el-button v-if="price" type="success" @click="run(savePrice)"
            >保存报价进度</el-button
          ><el-button
            v-if="price && !(draft.line_progress && (draft.line_progress.review || draft.line_progress.final_review || draft.line_progress.quoted))"
            type="warning"
            @click="run(() => action('return'))"
            >退回业务补充</el-button
          ><el-button
            v-if="price"
            type="primary"
            @click="run(() => action('finish'))"
            >提交报价初审</el-button
          ><template v-if="review"
            ><el-button type="warning" @click="run(() => action('reject'))"
              >退回工程</el-button
            ><el-button type="success" @click="run(() => action('approve'))"
              >初审通过</el-button
            ></template
          ><el-button
            v-if="salesAdjustment"
            type="primary"
            :loading="busy"
            @click="run(submitFinalReview)"
            >提交复审</el-button
          ><template v-if="finalReview">
            <el-button type="warning" @click="run(() => action('final_reject'))">退回初审</el-button>
            <el-button type="warning" @click="run(() => action('final_return_to_sales'))">退回业务补充</el-button>
            <el-button type="success" @click="run(() => action('final_approve'))">复审通过</el-button>
          </template
          ><el-button
            v-if="
              draft.status_code === 'quoted' && hasPerms('mes:quotation:manage')
            "
            @click="run(revise)"
            >新建修订</el-button
          >
        </div>
      </footer>
      <el-dialog
        :model-value="!!exportForm"
        :title="exportForm?.zip ? '打包图纸与报价' : '导出报价单'"
        width="min(440px, 92vw)"
        :close-on-click-modal="false"
        @close="exportForm = undefined"
      >
        <el-form v-if="exportForm" label-position="top" :disabled="busy" @submit.prevent="run(exportQuote)">
          <el-form-item label="业务员姓名">
            <el-input v-model="exportForm.contact.contact_name" maxlength="128" />
          </el-form-item>
          <el-form-item label="业务员电话">
            <el-input v-model="exportForm.contact.contact_phone" type="tel" maxlength="64" />
          </el-form-item>
          <div class="erp-form-actions">
            <div class="erp-form-actions__primary">
              <el-button @click="exportForm = undefined">取消</el-button>
              <el-button type="primary" native-type="submit" :loading="busy">下载</el-button>
            </div>
          </div>
        </el-form>
      </el-dialog>
    </template>
  </main>
</template>

<style scoped>
.drawing-mismatch :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--el-color-danger) inset;
  background: var(--el-color-danger-light-9);
}
.quotation-page {
  padding: 20px;
}

.quotation-toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin: 12px 0;
}

.quotation-heading {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}

.quotation-page-actions {
  display: flex;
  flex-shrink: 0;
  gap: 12px;
  align-items: center;
  justify-content: flex-end;
  margin-left: auto;
}

.quotation-page-actions > .el-button + .el-button {
  margin-left: 0;
}

.quotation-status {
  justify-content: flex-start;
}

.quotation-review.el-tag {
  --el-tag-text-color: #6750a4;
  --el-tag-bg-color: color-mix(in srgb, #6750a4 10%, var(--el-bg-color));
  --el-tag-border-color: color-mix(in srgb, #6750a4 25%, var(--el-bg-color));
}

:global(html.dark .quotation-review.el-tag) {
  --el-tag-text-color: #c4b5ed;
}

.quotation-panel,
:deep(.quotation-adjustment-panel) {
  padding: 20px;
  margin: 16px 0;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
}

.quotation-line-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 20px;
  align-items: flex-start;
  margin: 16px 0 20px;
}

.quotation-line-toolbar .erp-query-form {
  margin-bottom: 0;
}

.quotation-line-search {
  margin-top: 0;
}

.quotation-rate-input {
  width: 160px;
}

:deep(.quotation-rate-cell .el-input-number) {
  width: 100%;
}

.quotation-fee-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
}
.quotation-fee-row + .quotation-fee-row {
  margin-top: 8px;
}
.quotation-fee-row :deep(.el-input-number) {
  width: 156px;
}
.quotation-detail-selection {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}

.quotation-line-search .el-input {
  width: 250px;
}

.quotation-fields {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}

.drawing-progress {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
  margin: 12px 0;
  padding: 10px 14px;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-light);
  border-radius: 6px;
}

.drawing-progress .el-progress { flex: 0 1 240px; min-width: 100px; }
.drawing-failure { color: var(--el-color-danger); }
.drawing-check { color: var(--el-color-warning-dark-2); }
.drawing-done { color: var(--el-color-success-dark-2); }

.quotation-muted {
  font-size: 13px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}

small {
  display: block;
  color: var(--el-color-success);
}

@media (width <= 900px) {
  .quotation-fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .quotation-toolbar {
    flex-wrap: wrap;
  }
}
.lead-warning { color: var(--el-color-warning-dark-2); font-size: 12px; }
</style>

<style scoped>
.merge-file { overflow-wrap: anywhere; color: var(--el-text-color-secondary); font-size: 12px; }
.merge-preview { margin-top: 16px; padding: 12px 16px; background: var(--el-fill-color-light); line-height: 1.8; }
.lead-warning { color: var(--el-color-warning-dark-2); font-size: 12px; }
</style>
