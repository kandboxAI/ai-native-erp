<script setup lang="ts">
import { computed, onMounted, onActivated, reactive, ref, watch } from "vue";
import dayjs from "dayjs";
import { useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import {
  feeStudents,
  studentFeeFilterOptions,
  feeStudent,
  feePlans,
  stopFeePlan,
  deleteFeePlan,
  renameFeePlan,
  refundFeeBatch,
  finishRefundFeeBatch,
  deferFees,
  adjustFees,
} from "@plugins/edu/web/src/api/educationFeeManagement";
import {
  getFeeBills,
  completeRefund,
  voidRefund,
} from "@plugins/edu/web/src/api/educationFee";
import FeeCheckout from "./FeeCheckout.vue";
import FeePlanDialog from "./FeePlanDialog.vue";
import FeePlanDetail from "./FeePlanDetail.vue";
const planDetail = ref<InstanceType<typeof FeePlanDetail>>();
import FeeTreatmentGroups from "./FeeTreatmentGroups.vue";
const treatmentsVisible = ref(false);

const props = defineProps<{
  mode: string;
  sourceQuery?: Record<string, unknown>;
}>();
const route = useRoute();
const router = useRouter();
const canReviewCollections = computed(
  () =>
    hasPerms(["education:collection:view", "education:collection:review"]) &&
    router.hasRoute("EduFeeCollections"),
);
function reviewCollections(batchId?: string) {
  if (!canReviewCollections.value) return;
  drawer.value = false;
  void router.push({
    name: "EduFeeCollections",
    query: {
      status_code: "submitted",
      ...(batchId ? { batch_id: batchId } : {}),
    },
  });
}

const pageTitle = computed(() =>
  String(
    route.meta.title ||
      (props.mode === "feeSchedule" ? "收费计划" : "学生收费"),
  ),
);
const detailKeyword = ref(""),
  detailYear = ref(""),
  detailPage = ref(1),
  detailPageSize = ref(20);
const filteredDetailRows = computed(() => {
  const source =
    (tab.value === "forecast" ? detail.value.forecast : detail.value.lines) ||
    [];
  return source.filter(
    (row: any) =>
      (!detailKeyword.value ||
        String(row.item_name || "").includes(detailKeyword.value.trim()) ||
        String(row.bill_no || "").includes(detailKeyword.value.trim())) &&
      (!detailYear.value ||
        (row.period_start &&
          row.period_end &&
          dayjs(row.period_start).year() <= Number(detailYear.value) &&
          dayjs(row.period_end).subtract(1, "day").year() >=
            Number(detailYear.value))),
  );
});
const detailPageRows = computed(() =>
  filteredDetailRows.value.slice(
    (detailPage.value - 1) * detailPageSize.value,
    detailPage.value * detailPageSize.value,
  ),
);
const inclusiveEnd = (_row: any, _column: any, value: string) =>
  value ? dayjs(value).subtract(1, "day").format("YYYY-MM-DD") : "—";
const formatAmount = (_row: any, _column: any, value: any) => fmt(value);
const canRead = computed(() => hasPerms("education:fee:view"));
const canPay = computed(() => hasPerms("ar_payment:manage"));
const canPlan = computed(() => hasPerms("education:fee:plan"));
const canRefund = computed(() => hasPerms("ar_refund:manage"));
const loading = ref(false),
  busy = ref(false),
  error = ref("");
const rows = ref<any[]>([]),
  total = ref(0),
  amountScope = ref("");
const view = ref("students");
const billStatuses = ref<string[]>([]);
const dashboardScope = ref(false);
const onlyDeferred = ref(false);
const billStatusOptions = [
  { value: "unpaid", label: "未缴" },
  { value: "partially_paid", label: "部分缴纳" },
  { value: "paid", label: "已缴清" },
  { value: "waived", label: "已免除" },
  { value: "refunded", label: "已退费" },
  { value: "voided", label: "已作废" },
];
const query = reactive({
  keyword: "",
  grade_level: undefined as number | undefined,
  class_id: "",
  only_arrears: false,
  page: 1,
  page_size: 20,
});
const classOptions = ref<
  { value: string; label: string; grade_level: number | null }[]
>([]);
const availableClasses = computed(() =>
  classOptions.value.filter(
    (row) => query.grade_level == null || row.grade_level === query.grade_level,
  ),
);
function changeGrade() {
  if (!availableClasses.value.some((row) => row.value === query.class_id))
    query.class_id = "";
}
onMounted(async () => {
  if (props.mode === "feeSchedule" || !canRead.value) return;
  try {
    const { data } = await studentFeeFilterOptions();
    classOptions.value = data.classes;
  } catch (e) {
    message(getHttpErrorMessage(e, "班级筛选选项加载失败"), { type: "error" });
  }
});
const checkout = ref<InstanceType<typeof FeeCheckout>>(),
  planDialog = ref<InstanceType<typeof FeePlanDialog>>();
const drawer = ref(false),
  detailLoading = ref(false),
  detailError = ref("");
const detail = ref<any>({});
const tab = ref("lines");
watch([detailKeyword, detailYear, tab], () => {
  detailPage.value = 1;
});

const refundVisible = ref(false);
const billActionVisible = ref(false),
  billActionKind = ref("defer");
const billAction = reactive<any>({});
const refund = reactive({ reason: "", refund_method_code: "wechat" });
const sources = computed(() => detail.value.refundable_sources || []);
const refundRequestId = ref("");
const refundRows = ref<any[]>([]);
const refundKind = ref("fees");
const availableRefundSources = computed(() =>
  refundRows.value.filter((row) =>
    refundKind.value === "fees" ? !!row.bill_line_id : !row.bill_line_id,
  ),
);
const selectedRefundRows = computed(() =>
  availableRefundSources.value.filter((row) => row.checked),
);
const refundTotal = computed(
  () =>
    selectedRefundRows.value.reduce(
      (sum, row) => sum + Math.round(Number(row.amount || 0) * 100),
      0,
    ) / 100,
);
function selectRefundItem(row: any, checked: boolean) {
  if (busy.value) return;
  row.checked = checked;
  row.amount = checked ? row.refundable_amount : 0;
  if (!checked) row.is_receivable_reduced = false;
}
function changeRefundKind() {
  for (const row of refundRows.value) {
    row.checked = false;
    row.amount = 0;
    row.is_receivable_reduced = false;
  }
}
const refundHistory = computed(() => {
  const rows: any[] = [],
    batches = new Map<string, any>();
  for (const source of detail.value.refunds || []) {
    const line = (detail.value.lines || []).find(
      (line: any) => line.id === source.bill_line_id,
    );
    const record = {
      ...source,
      period_start: line?.period_start,
      period_end: line?.period_end,
      item_name:
        line?.item_name || (source.bill_line_id ? "历史费用" : "预收余额"),
    };
    if (!record.refund_batch_id) {
      rows.push(record);
      continue;
    }
    let batch = batches.get(record.refund_batch_id);
    if (!batch) {
      batch = {
        ...record,
        id: record.refund_batch_id,
        refund_no: "批量退费",
        amount: 0,
        records: [],
      };
      batches.set(record.refund_batch_id, batch);
      rows.push(batch);
    }
    batch.records.push(record);
  }
  for (const row of batches.values()) {
    row.refund_no = `退费申请 · ${new Set(row.records.map((r: any) => r.bill_line_id || "prepaid")).size}项`;
    row.amount =
      row.records.reduce(
        (sum: number, r: any) => sum + Math.round(Number(r.amount) * 100),
        0,
      ) / 100;
    row.item_name = [...new Set(row.records.map((r: any) => r.item_name))].join(
      "、",
    );
    row.status_code = row.records.every(
      (r: any) => r.status_code === "refunded",
    )
      ? "refunded"
      : row.records.every((r: any) => r.status_code === "rejected")
        ? "rejected"
        : row.records.some((r: any) => r.status_code === "rejected")
          ? "mixed"
          : row.records.some((r: any) => r.status_code === "refunded")
            ? "partial"
            : "pending_approval";
    row.pending_amount = row.records
      .filter((r: any) => !["refunded", "rejected"].includes(r.status_code))
      .reduce((sum: number, r: any) => sum + Number(r.amount), 0);
  }
  return rows;
});
const fmt = (v: unknown) => (v == null ? "待补齐" : Number(v || 0).toFixed(2));
let request = 0,
  detailRequest = 0;
async function load() {
  const version = ++request;
  loading.value = true;
  error.value = "";
  rows.value = [];
  try {
    const result =
      props.mode === "feeSchedule"
        ? await feePlans()
        : view.value === "bills"
          ? await getFeeBills({
              page: query.page,
              page_size: query.page_size,
              keyword: query.keyword || undefined,
              status_codes: billStatuses.value.length
                ? billStatuses.value.join(",")
                : undefined,
              is_dashboard_scope: dashboardScope.value || undefined,
              only_deferred: onlyDeferred.value || undefined,
            })
          : await feeStudents({
              ...query,
              class_id: query.class_id || undefined,
            });
    if (version !== request) return;
    rows.value = result.data.items;
    total.value = result.data.total ?? rows.value.length;
    amountScope.value = result.data.amount_scope || "";
  } catch (e) {
    if (version === request)
      error.value = getHttpErrorMessage(e, "收费数据加载失败");
  } finally {
    if (version === request) loading.value = false;
  }
}
async function search() {
  query.page = 1;
  await load();
}
function resetQuery() {
  query.keyword = "";
  query.grade_level = undefined;
  query.class_id = "";
  query.only_arrears = false;
  billStatuses.value = [];
  dashboardScope.value = false;
  onlyDeferred.value = false;
  void search();
}
async function removePlan(row: any) {
  try {
    await ElMessageBox.confirm(
      `删除“${row.plan_name}”及其未出账的个人收费安排？收费标准保留。`,
      "删除未出账计划",
      { type: "warning" },
    );
  } catch {
    return;
  }
  busy.value = true;
  try {
    await deleteFeePlan(row.id);
    message("计划已删除", { type: "success" });
    await load();
  } catch (e) {
    message(getHttpErrorMessage(e, "删除失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
async function renamePlan(row: any) {
  let name: string;
  try {
    const result = await ElMessageBox.prompt(
      "请输入收费计划名称",
      "修改计划名称",
      {
        inputValue: row.plan_name,
        inputValidator: (value) =>
          (Boolean(value?.trim()) && value.trim().length <= 128) ||
          "请输入 1 至 128 字的名称",
      },
    );
    name = result.value.trim();
  } catch {
    return;
  }
  busy.value = true;
  try {
    await renameFeePlan(row.id, name);
    await load();
  } catch (e) {
    message(getHttpErrorMessage(e, "修改失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
async function stopPlan(row: any) {
  try {
    await ElMessageBox.confirm(
      "停用后停止后续出账和预测，已经出账及资金记录保留。确认停用该计划？",
      "停用收费计划",
    );
  } catch {
    return;
  }
  busy.value = true;
  try {
    await stopFeePlan(row.id);
    await load();
  } catch (e) {
    message(getHttpErrorMessage(e, "停用失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
async function openDetail(row: any) {
  const version = ++detailRequest;
  drawer.value = true;
  detailLoading.value = true;
  detailError.value = "";
  detail.value = {};
  detailKeyword.value = "";
  detailYear.value = "";
  detailPage.value = 1;
  tab.value = "lines";
  try {
    const { data } = await feeStudent(row.student_id || row.id);
    if (version === detailRequest) detail.value = data;
  } catch (e) {
    if (version === detailRequest)
      detailError.value = getHttpErrorMessage(e, "学生费用加载失败");
  } finally {
    if (version === detailRequest) detailLoading.value = false;
  }
}
async function refresh() {
  await load();
  if (drawer.value && detail.value.student_id) await openDetail(detail.value);
}
function openBillAction(row: any, kind: string) {
  if (Number(row.outstanding_amount) <= 0) return;
  billActionKind.value = kind;
  Object.assign(billAction, {
    bill_line_id: row.id,
    item_name: row.item_name,
    max: Number(row.outstanding_amount),
    amount: kind === "defer" ? Number(row.outstanding_amount) : 0,
    due_date: row.due_date || "",
    gross_amount: Number(row.gross_amount),
    adjusted_amount: Number(row.adjusted_amount),
    paid_amount: Number(row.paid_amount),
    previous_deferred: Number(row.deferred_amount),
    deferred_until:
      row.deferred_until && row.deferred_until >= dayjs().format("YYYY-MM-DD")
        ? row.deferred_until
        : "",
    is_work_study: Boolean(detail.value.is_work_study),
    reason: "",
  });
  billActionVisible.value = true;
}
async function saveBillAction() {
  if (!billAction.reason.trim())
    return message("请填写核定原因", { type: "warning" });
  if (
    !Number.isFinite(billAction.amount) ||
    billAction.amount < 0 ||
    billAction.amount > billAction.max ||
    (billActionKind.value === "adjust" && billAction.amount <= 0)
  )
    return message("请填写未收范围内的有效金额", { type: "warning" });
  if (
    billActionKind.value === "defer" &&
    billAction.amount > 0 &&
    (!billAction.deferred_until ||
      billAction.deferred_until < dayjs().format("YYYY-MM-DD") ||
      (billAction.due_date && billAction.deferred_until < billAction.due_date))
  )
    return message("缓缴截止日须为今天或之后，且不能早于缴费截止日", {
      type: "warning",
    });
  busy.value = true;
  try {
    await (billActionKind.value === "defer" ? deferFees : adjustFees)({
      student_id: detail.value.student_id,
      bill_line_id: billAction.bill_line_id,
      amount: billAction.amount,
      reason: billAction.reason,
      deferred_until: billAction.deferred_until || null,
      is_work_study: billAction.is_work_study,
    });
    message("核定完成", { type: "success" });
    billActionVisible.value = false;
    await refresh();
  } catch (e) {
    message(getHttpErrorMessage(e, "核定失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
function openRefund() {
  const grouped = new Map<string, any>();
  for (const source of sources.value) {
    const key = source.bill_line_id || "prepaid";
    if (!grouped.has(key)) {
      const line = (detail.value.lines || []).find(
        (line: any) => line.id === source.bill_line_id,
      );
      grouped.set(key, {
        ...source,
        key,
        item_name: source.bill_line_id ? source.item_name : "预收余额",
        period_start: line?.period_start,
        period_end: line?.period_end,
        refundable_amount: 0,
        checked: false,
        amount: 0,
        is_receivable_reduced: false,
      });
    }
    const row = grouped.get(key);
    row.refundable_amount =
      (Math.round(row.refundable_amount * 100) +
        Math.round(Number(source.refundable_amount) * 100)) /
      100;
  }
  refundRows.value = [...grouped.values()];
  refundKind.value = refundRows.value.some((row) => row.bill_line_id)
    ? "fees"
    : "prepaid";
  Object.assign(refund, { reason: "", refund_method_code: "wechat" });
  refundRequestId.value = crypto.randomUUID();
  refundVisible.value = true;
}
async function submitRefund() {
  const rows = selectedRefundRows.value;
  if (!rows.length || !refund.reason.trim())
    return message("请勾选退费项目并填写原因", { type: "warning" });
  if (
    rows.some(
      (row) =>
        !Number.isFinite(row.amount) ||
        row.amount <= 0 ||
        row.amount > Number(row.refundable_amount),
    )
  )
    return message("请逐项填写可退范围内的金额", { type: "warning" });
  busy.value = true;
  try {
    await refundFeeBatch({
      ...refund,
      student_id: detail.value.student_id,
      request_id: refundRequestId.value,
      items: rows.map((row) => ({
        bill_line_id: row.bill_line_id || null,
        amount: row.amount,
        is_receivable_reduced: !!row.bill_line_id && row.is_receivable_reduced,
      })),
    });
    message("退费申请已登记，实际退回款项后确认完成", { type: "success" });
    refundVisible.value = false;
    await refresh();
    tab.value = "refunds";
  } catch (e) {
    message(getHttpErrorMessage(e, "退费申请失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
async function finishRefund(row: any, cancel = false) {
  try {
    await ElMessageBox.confirm(
      cancel
        ? "作废这笔尚未完成的退费？"
        : `已实际退回 ${fmt(row.pending_amount ?? row.amount)} 元？确认后更新账单及账户金额。`,
      "确认退费处理",
    );
  } catch {
    return;
  }
  busy.value = true;
  try {
    if (row.refund_batch_id)
      await finishRefundFeeBatch(row.refund_batch_id, cancel);
    else await (cancel ? voidRefund : completeRefund)(row.id);
    await refresh();
  } catch (e) {
    message(getHttpErrorMessage(e, "退费处理失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
function syncSourceQuery(source: Record<string, unknown> | undefined) {
  billStatuses.value = String(source?.status_codes || "")
    .split(",")
    .filter((code) =>
      billStatusOptions.some((option) => option.value === code),
    );
  dashboardScope.value = source?.is_dashboard_scope === "true";
  onlyDeferred.value = source?.only_deferred === "true";
  if (billStatuses.value.length || dashboardScope.value || onlyDeferred.value)
    view.value = "bills";
  query.page = 1;
  void load();
}
watch(() => props.sourceQuery, syncSourceQuery, {
  immediate: true,
  deep: true,
});
watch(
  () => [props.mode, view.value],
  () => {
    query.page = 1;
    drawer.value = false;
    void load();
  },
);
onActivated(() => {
  if (!loading.value) void load();
});
</script>

<template>
  <FeeTreatmentGroups v-if="treatmentsVisible" v-model="treatmentsVisible" />
  <div v-else class="fee-workspace" v-loading="loading">
    <header>
      <div>
        <h2>{{ pageTitle }}</h2>
      </div>
      <div class="header-actions">
        <el-button
          v-if="canReviewCollections && mode !== 'feeSchedule'"
          @click="reviewCollections()"
          >班主任代收核实</el-button
        >
        <el-button
          v-if="hasPerms('ar_fee_standard:manage')"
          @click="treatmentsVisible = true"
          >特殊待遇名单</el-button
        >
        <el-button
          v-if="mode === 'feeSchedule' && canPlan"
          type="primary"
          @click="planDialog?.open()"
          >建立收费计划</el-button
        >
      </div>
    </header>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <div class="fee-list-card">
      <template v-if="mode !== 'feeSchedule'">
        <el-radio-group v-model="view" class="fee-view-switch"
          ><el-radio-button value="students">学生汇总</el-radio-button
          ><el-radio-button value="bills"
            >账单明细</el-radio-button
          ></el-radio-group
        >
        <el-form label-position="top" class="filters" @submit.prevent="search">
          <el-form-item label="学生 / 账单"
            ><el-input
              v-model="query.keyword"
              clearable
              placeholder="学号 / 姓名（出账记录可查账单号）"
              style="width: 260px"
              @keyup.enter="search"
          /></el-form-item>
          <template v-if="view === 'students'"
            ><el-form-item label="年级"
              ><el-select
                v-model="query.grade_level"
                clearable
                placeholder="全部年级"
                style="width: 150px"
                @change="changeGrade"
                ><el-option
                  v-for="grade in [1, 2, 3]"
                  :key="grade"
                  :value="grade"
                  :label="`${grade}年级`" /></el-select
            ></el-form-item>
            <el-form-item label="班级"
              ><el-select
                v-model="query.class_id"
                filterable
                clearable
                placeholder="全部班级"
                style="width: 230px"
                ><el-option
                  v-for="row in availableClasses"
                  :key="row.value"
                  v-bind="row" /></el-select></el-form-item
            ><el-form-item
              ><el-checkbox v-model="query.only_arrears"
                >只看有未收</el-checkbox
              ></el-form-item
            ></template
          >
          <el-form-item v-if="view === 'bills'" label="缴费状态">
            <el-select
              v-model="billStatuses"
              multiple
              clearable
              placeholder="全部状态"
              style="width: 260px"
            >
              <el-option
                v-for="option in billStatusOptions"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item v-if="view === 'bills'"
            ><el-checkbox v-model="onlyDeferred"
              >只看缓缴未缴清</el-checkbox
            ></el-form-item
          >
          <el-form-item
            ><el-button type="primary" @click="search">查询</el-button
            ><el-button @click="resetQuery">重置</el-button></el-form-item
          >
        </el-form>
      </template>
      <div class="list-heading">
        <h3>
          {{
            mode === "feeSchedule"
              ? "收费计划"
              : view === "students"
                ? "学生收费汇总"
                : "账单明细"
          }}<span class="count"
            >{{ total }}
            {{
              view === "students" && mode !== "feeSchedule"
                ? "名学生"
                : "条记录"
            }}</span
          >
        </h3>
        <el-tag
          v-if="mode !== 'feeSchedule' && view === 'students'"
          type="info"
          effect="plain"
          >金额单位：元</el-tag
        >
      </div>
      <el-table :data="rows" row-key="id" stripe>
        <template #empty
          ><el-empty
            :description="
              mode === 'feeSchedule' ? '暂无收费计划' : '暂无符合条件的收费记录'
            "
        /></template>
        <template v-if="mode === 'feeSchedule'">
          <el-table-column
            prop="plan_name"
            label="计划名称"
            min-width="220"
          /><el-table-column prop="valid_from" label="开始日" /><el-table-column
            prop="valid_to"
            label="结束日期"
            :formatter="
              (_row: any, _column: any, value: string) =>
                dayjs(value).subtract(1, 'day').format('YYYY-MM-DD')
            "
          />
          <el-table-column label="状态"
            ><template #default="{ row }">{{
              row.is_active ? "生效中" : "已停用"
            }}</template></el-table-column
          >
          <el-table-column label="操作" width="390"
            ><template #default="{ row }"
              ><el-button
                v-if="canPlan"
                link
                type="primary"
                @click="planDetail?.open(row.id)"
                >查看计划</el-button
              ><el-button
                v-if="canPlan && row.is_active"
                link
                type="primary"
                @click="planDialog?.open(row)"
                >生成缴费账单</el-button
              ><el-button
                v-if="canPlan"
                link
                type="primary"
                :disabled="busy"
                @click="renamePlan(row)"
                >修改名称</el-button
              ><el-tooltip
                :content="
                  row.can_delete
                    ? '仅删除未出账计划，收费标准保留'
                    : '已有出账历史，不能删除；出错时请查看计划并撤回出账批次'
                "
                placement="top"
                ><span
                  ><el-button
                    v-if="canPlan"
                    link
                    type="danger"
                    :disabled="busy || !row.can_delete"
                    @click="removePlan(row)"
                    >删除</el-button
                  ></span
                ></el-tooltip
              ><el-button
                v-if="canPlan && row.is_active"
                link
                :disabled="busy"
                @click="stopPlan(row)"
                >停用计划</el-button
              ></template
            ></el-table-column
          >
        </template>
        <template v-else>
          <el-table-column
            v-if="view === 'bills'"
            prop="name"
            label="账单号"
            min-width="180"
          /><el-table-column
            v-else
            prop="student_no"
            label="学号"
            min-width="140"
          />
          <el-table-column
            prop="student_name"
            label="学生"
            min-width="120"
          /><el-table-column
            v-if="view === 'students'"
            prop="class_name"
            label="班级"
            min-width="140"
          /><el-table-column
            v-if="view === 'bills'"
            prop="term_name"
            label="学期"
          />
          <el-table-column
            v-for="column in [
              { key: 'grand_total', label: '净应收' },
              { key: 'paid_amount', label: '净已收' },
              { key: 'outstanding_amount', label: '未收' },
            ]"
            :key="column.key"
            :label="column.label"
            min-width="110"
            align="right"
            ><template #default="{ row }"
              ><span class="table-money" :class="column.key">{{
                fmt(row[column.key])
              }}</span></template
            ></el-table-column
          >
          <template v-if="view === 'students'"
            ><el-table-column label="其中缓缴" min-width="110" align="right"
              ><template #default="{ row }">{{
                fmt(row.deferred_amount)
              }}</template></el-table-column
            ><el-table-column label="勤工俭学缓缴" min-width="130" align="right"
              ><template #default="{ row }">{{
                fmt(row.work_study_amount)
              }}</template></el-table-column
            ><el-table-column label="预收余额" min-width="110" align="right"
              ><template #default="{ row }">{{
                fmt(row.prepaid_amount)
              }}</template></el-table-column
            ></template
          >
          <template v-if="view === 'bills'">
            <el-table-column
              label="其中缓缴（元）"
              min-width="140"
              align="right"
              ><template #default="{ row }">{{
                fmt(row.deferred_amount || 0)
              }}</template></el-table-column
            >
            <el-table-column label="缓缴截止" min-width="150"
              ><template #default="{ row }"
                ><template v-if="row.deferrals?.length"
                  ><div
                    v-for="date in [
                      ...new Set(
                        row.deferrals.map((item: any) => item.deferred_until),
                      ),
                    ]"
                    :key="String(date)"
                  >
                    {{ date || "—" }}
                    <el-tag
                      v-if="
                        date &&
                        dayjs(String(date)).isBefore(dayjs().startOf('day'))
                      "
                      size="small"
                      type="warning"
                      >已到期</el-tag
                    >
                  </div></template
                ><span v-else>—</span></template
              ></el-table-column
            >
            <el-table-column label="缓缴明细" min-width="130"
              ><template #default="{ row }"
                ><el-popover
                  v-if="row.deferrals?.length"
                  trigger="click"
                  placement="left"
                  :width="600"
                  ><el-table :data="row.deferrals" max-height="300"
                    ><el-table-column
                      prop="item_name"
                      label="收费项目" /><el-table-column label="未缴缓缴（元）"
                      ><template #default="{ row: item }">{{
                        fmt(item.amount)
                      }}</template></el-table-column
                    ><el-table-column
                      prop="deferred_until"
                      label="缓缴截止" /><el-table-column
                      prop="reason"
                      label="核定原因" /></el-table
                  ><template #reference
                    ><el-button link data-action="view"
                      >查看 {{ row.deferrals.length }} 项</el-button
                    ></template
                  ></el-popover
                ><span v-else>—</span></template
              ></el-table-column
            >
          </template>
          <el-table-column label="操作" fixed="right" width="260"
            ><template #default="{ row }"
              ><el-button
                v-if="row.student_id && canRead"
                link
                type="primary"
                @click="openDetail(row)"
                >费用详情</el-button
              ><el-button
                v-if="row.student_id && canPay"
                link
                type="primary"
                @click="
                  checkout?.open(
                    row,
                    false,
                    view === 'bills' ? row.id : undefined,
                  )
                "
                >登记缴费</el-button
              ><el-button
                v-if="row.student_id && canPay && view === 'students'"
                link
                @click="checkout?.open(row, true)"
                >登记预收</el-button
              ><span v-if="!row.student_id"
                >招生账单请在招生申请办理缴费</span
              ></template
            ></el-table-column
          >
        </template>
      </el-table>
      <el-pagination
        v-if="mode !== 'feeSchedule'"
        v-model:current-page="query.page"
        v-model:page-size="query.page_size"
        :total="total"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        @current-change="load"
        @size-change="search"
      />
    </div>

    <el-drawer
      v-model="drawer"
      :title="`${detail.student_name || ''} · 费用详情`"
      class="fee-detail-drawer"
      size="90%"
      destroy-on-close
    >
      <div v-loading="detailLoading">
        <el-alert
          v-if="detailError"
          :title="detailError"
          type="error"
          :closable="false"
        />
        <template v-if="detail.student_id">
          <div class="detail-identity">
            <div>
              <strong>{{ detail.student_name }}</strong
              ><span>学号 {{ detail.student_no }}</span
              ><el-tag v-if="detail.is_work_study" type="info" size="small"
                >勤工俭学</el-tag
              >
            </div>
            <span class="muted">已出账金额 · 元</span>
          </div>
          <div class="summary">
            <div
              v-for="card in [
                { key: 'grand_total', label: '已出账应收' },
                { key: 'paid_amount', label: '已收金额' },
                { key: 'outstanding_amount', label: '未收金额' },
                { key: 'prepaid_amount', label: '预收余额' },
              ]"
              :key="card.key"
              class="money-card"
              :class="card.key"
            >
              <span>{{ card.label }}</span
              ><strong>{{ fmt(detail.summary[card.key]) }}</strong>
              <div
                v-if="card.key === 'outstanding_amount'"
                class="money-subline"
              >
                其中缓缴 {{ fmt(detail.summary.deferred_amount)
                }}<br />勤工俭学缓缴 {{ fmt(detail.summary.work_study_amount) }}
              </div>
            </div>
          </div>
          <el-alert
            v-for="warning in detail.warnings"
            :key="warning"
            :title="warning"
            type="warning"
            :closable="false"
          />
          <div class="actions">
            <el-button
              v-if="canPay"
              type="primary"
              @click="checkout?.open(detail)"
              >登记缴费</el-button
            ><el-button v-if="canPay" @click="checkout?.open(detail, true)"
              >登记预收款</el-button
            ><el-button v-if="canRefund" @click="openRefund"
              >办理退费</el-button
            >
          </div>
          <el-tabs v-model="tab" class="detail-tabs">
            <el-tab-pane label="已出账费用" name="lines">
              <div class="detail-filters">
                <el-input
                  v-model="detailKeyword"
                  placeholder="收费项目 / 账单号"
                  clearable
                  style="width: 240px"
                /><el-date-picker
                  v-model="detailYear"
                  type="year"
                  value-format="YYYY"
                  placeholder="全部年份"
                  clearable
                  style="width: 150px"
                /><span class="muted"
                  >{{ filteredDetailRows.length }} 条费用</span
                >
              </div>
              <el-table :data="detailPageRows" max-height="500"
                ><el-table-column
                  prop="bill_no"
                  label="独立账单号"
                  min-width="180"
                /><el-table-column label="收费期间" min-width="205"
                  ><template #default="{ row }"
                    ><div>{{ row.period_start || "—" }}</div>
                    <div class="muted">
                      至 {{ inclusiveEnd(row, null, row.period_end) }}
                    </div></template
                  ></el-table-column
                ><el-table-column
                  prop="item_name"
                  label="收费项目"
                /><el-table-column
                  prop="gross_amount"
                  align="right"
                  :formatter="formatAmount"
                  label="原应收"
                /><el-table-column
                  prop="adjusted_amount"
                  align="right"
                  :formatter="formatAmount"
                  label="减免及调整"
                /><el-table-column
                  prop="paid_amount"
                  align="right"
                  :formatter="formatAmount"
                  label="净已收"
                /><el-table-column
                  prop="outstanding_amount"
                  align="right"
                  :formatter="formatAmount"
                  label="未收"
                /><el-table-column
                  prop="deferred_amount"
                  align="right"
                  :formatter="formatAmount"
                  label="缓缴"
                /><el-table-column
                  prop="due_date"
                  label="缴费截止日"
                  min-width="120"
                  ><template #default="{ row }">{{
                    row.due_date || "—"
                  }}</template></el-table-column
                ><el-table-column label="缓缴截止日" min-width="130"
                  ><template #default="{ row }"
                    ><div>{{ row.deferred_until || "—" }}</div>
                    <el-tag
                      v-if="
                        row.deferred_until &&
                        row.deferred_until < dayjs().format('YYYY-MM-DD')
                      "
                      type="info"
                      size="small"
                      >已到期</el-tag
                    ></template
                  ></el-table-column
                >
                <el-table-column label="操作" width="170" fixed="right"
                  ><template #default="{ row }"
                    ><el-tag
                      v-if="Number(row.outstanding_amount) <= 0"
                      size="small"
                      type="success"
                      >已结清</el-tag
                    ><el-button
                      v-if="canPlan && Number(row.outstanding_amount) > 0"
                      link
                      type="primary"
                      @click="openBillAction(row, 'defer')"
                      >缓缴核定</el-button
                    ><el-button
                      v-if="
                        hasPerms('ar_adjustment:manage') &&
                        Number(row.outstanding_amount) > 0
                      "
                      link
                      type="primary"
                      @click="openBillAction(row, 'adjust')"
                      >减免</el-button
                    ></template
                  ></el-table-column
                ></el-table
              ><el-pagination
                v-model:current-page="detailPage"
                v-model:page-size="detailPageSize"
                :total="filteredDetailRows.length"
                :page-sizes="[20, 50, 100]"
                layout="total, sizes, prev, pager, next"
                @size-change="detailPage = 1"
            /></el-tab-pane>
            <el-tab-pane label="至毕业收费预测" name="forecast">
              <h3 class="forecast-heading">全学程费用概览</h3>
              <div class="forecast-summary">
                <div
                  v-for="card in [
                    { key: 'lifetime_amount', label: '至毕业预计总费用' },
                    { key: 'future_amount', label: '尚未出账预计费用' },
                    { key: 'remaining_estimate', label: '预计还需缴纳' },
                  ]"
                  :key="card.key"
                >
                  <span>{{ card.label }}</span
                  ><strong>{{
                    detail.summary[card.key] == null
                      ? "待补齐"
                      : "¥" + fmt(detail.summary[card.key])
                  }}</strong>
                </div>
              </div>
              <div class="detail-filters">
                <el-input
                  v-model="detailKeyword"
                  placeholder="收费项目 / 账单号"
                  clearable
                  style="width: 240px"
                /><el-date-picker
                  v-model="detailYear"
                  type="year"
                  value-format="YYYY"
                  placeholder="全部年份"
                  clearable
                  style="width: 150px"
                /><span class="muted"
                  >{{ filteredDetailRows.length }} 条费用</span
                >
              </div>
              <el-table :data="detailPageRows" max-height="500"
                ><el-table-column label="收费期间" min-width="245"
                  ><template #default="{ row }"
                    ><div>{{ row.period_label }}</div>
                    <div class="muted">
                      {{ row.period_start }} 至
                      {{ inclusiveEnd(row, null, row.period_end) }}
                    </div></template
                  ></el-table-column
                ><el-table-column
                  prop="item_name"
                  label="项目" /><el-table-column
                  prop="gross_amount"
                  align="right"
                  :formatter="formatAmount"
                  label="原价" /><el-table-column
                  prop="waiver_amount"
                  align="right"
                  :formatter="formatAmount"
                  label="减免" /><el-table-column
                  prop="amount"
                  align="right"
                  :formatter="formatAmount"
                  label="预计净费用" /></el-table
              ><el-pagination
                v-model:current-page="detailPage"
                v-model:page-size="detailPageSize"
                :total="filteredDetailRows.length"
                :page-sizes="[20, 50, 100]"
                layout="total, sizes, prev, pager, next"
                @size-change="detailPage = 1"
            /></el-tab-pane>
            <el-tab-pane v-if="canRefund" label="退费记录" name="refunds"
              ><el-table :data="refundHistory"
                ><el-table-column type="expand"
                  ><template #default="{ row }"
                    ><el-table v-if="row.records" :data="row.records"
                      ><el-table-column
                        prop="item_name"
                        label="项目"
                      /><el-table-column label="收费期间" min-width="200"
                        ><template #default="{ row: record }"
                          >{{ record.period_start || "—"
                          }}<template v-if="record.period_start">
                            至
                            {{
                              inclusiveEnd(record, null, record.period_end)
                            }}</template
                          ></template
                        ></el-table-column
                      ><el-table-column
                        prop="refund_no"
                        label="退费明细单号"
                      /><el-table-column
                        prop="amount"
                        label="金额（元）"
                        :formatter="formatAmount"
                      /><el-table-column label="退费后"
                        ><template #default="{ row: record }">{{
                          !record.bill_line_id
                            ? "退还预收"
                            : record.is_receivable_reduced
                              ? "减少应收"
                              : "仍需缴纳"
                        }}</template></el-table-column
                      ></el-table
                    ></template
                  ></el-table-column
                ><el-table-column
                  prop="item_name"
                  label="退费项目"
                  min-width="160"
                /><el-table-column
                  prop="refund_no"
                  label="退费单号"
                  min-width="180"
                /><el-table-column
                  prop="amount"
                  align="right"
                  :formatter="formatAmount"
                  label="金额"
                /><el-table-column prop="reason" label="原因" /><el-table-column
                  label="处理结果"
                  ><template #default="{ row }">{{
                    row.status_code === "refunded"
                      ? "已退款"
                      : row.status_code === "rejected"
                        ? "已作废"
                        : row.status_code === "partial"
                          ? "部分已退款"
                          : row.status_code === "mixed"
                            ? "待核对"
                            : "待处理"
                  }}</template></el-table-column
                ><el-table-column label="操作"
                  ><template #default="{ row }"
                    ><template
                      v-if="
                        !['refunded', 'rejected', 'mixed'].includes(
                          row.status_code,
                        )
                      "
                      ><el-button
                        link
                        type="primary"
                        :disabled="busy"
                        @click="finishRefund(row)"
                        >确认已退款</el-button
                      ><el-button
                        link
                        :disabled="busy"
                        v-if="row.status_code !== 'partial'"
                        @click="finishRefund(row, true)"
                        >作废</el-button
                      ></template
                    ></template
                  ></el-table-column
                ></el-table
              ></el-tab-pane
            >
          </el-tabs>
        </template>
      </div>
    </el-drawer>
    <el-dialog
      v-model="refundVisible"
      title="办理退费"
      width="min(1100px, 96vw)"
      :close-on-click-modal="!busy"
      :close-on-press-escape="!busy"
      :show-close="!busy"
      append-to-body
    >
      <div class="detail-identity">
        <strong>{{ detail.student_name }}</strong
        ><span>学号 {{ detail.student_no }}</span>
      </div>
      <el-radio-group
        v-model="refundKind"
        :disabled="busy"
        @change="changeRefundKind"
        ><el-radio-button value="fees">退还已缴费用</el-radio-button
        ><el-radio-button value="prepaid"
          >退还预收余额</el-radio-button
        ></el-radio-group
      >
      <el-table
        :data="availableRefundSources"
        row-key="key"
        max-height="360"
        class="refund-sources"
      >
        <el-table-column label="选择" width="60"
          ><template #default="{ row }"
            ><el-checkbox
              :model-value="row.checked"
              :disabled="busy"
              @change="(value) => selectRefundItem(row, !!value)" /></template
        ></el-table-column>
        <el-table-column label="退费项目" min-width="180"
          ><template #default="{ row }"
            ><strong>{{ row.item_name }}</strong>
            <div v-if="row.period_start">
              {{ row.period_start }} 至
              {{ inclusiveEnd(row, null, row.period_end) }}
            </div></template
          ></el-table-column
        >
        <el-table-column label="可退金额（元）" width="140" align="right"
          ><template #default="{ row }">{{
            fmt(row.refundable_amount)
          }}</template></el-table-column
        >
        <el-table-column label="本次退费（元）" width="180"
          ><template #default="{ row }"
            ><el-input-number
              v-model="row.amount"
              :min="0"
              :max="row.refundable_amount"
              :precision="2"
              :disabled="busy || !row.checked"
              controls-position="right"
              style="width: 100%" /></template
        ></el-table-column>
        <el-table-column v-if="refundKind === 'fees'" label="退费后" width="240"
          ><template #default="{ row }"
            ><el-select
              v-model="row.is_receivable_reduced"
              :disabled="busy || !row.checked"
              ><el-option
                :value="false"
                label="仍需缴纳（转回未收）" /><el-option
                :value="true"
                label="不再缴纳（减少应收）"
                :disabled="
                  !hasPerms('ar_adjustment:manage')
                " /></el-select></template
        ></el-table-column>
        <template #empty
          ><el-empty description="暂无可退金额" :image-size="60"
        /></template>
      </el-table>
      <div class="detail-identity">
        <span>已选 {{ selectedRefundRows.length }} 项</span
        ><strong>本次退费合计：{{ fmt(refundTotal) }} 元</strong>
      </div>
      <el-form label-position="top" :disabled="busy" class="refund-form">
        <el-form-item label="退款方式"
          ><el-select v-model="refund.refund_method_code"
            ><el-option label="微信" value="wechat" /><el-option
              label="银行转账"
              value="bank_transfer" /><el-option
              label="现金"
              value="cash" /></el-select></el-form-item
        ><el-form-item label="退款原因" required
          ><el-input
            v-model="refund.reason"
            type="textarea"
            maxlength="1000" /></el-form-item
      ></el-form>
      <div class="refund-process">
        <el-tag type="info">1 登记退费申请</el-tag><span>→</span
        ><el-tag type="info">2 实际退款后确认完成</el-tag>
      </div>
      <template #footer
        ><el-button :disabled="busy" @click="refundVisible = false"
          >取消</el-button
        ><el-button
          type="primary"
          :loading="busy"
          :disabled="!selectedRefundRows.length"
          @click="submitRefund"
          >登记退费申请</el-button
        ></template
      ></el-dialog
    >
    <el-dialog
      v-model="billActionVisible"
      :title="
        billActionKind === 'defer' ? '已出账费用缓缴核定' : '已出账费用减免核定'
      "
      width="600px"
      :close-on-click-modal="!busy"
      :close-on-press-escape="!busy"
      :show-close="!busy"
      append-to-body
    >
      <el-descriptions :column="2" border class="mb-4"
        ><el-descriptions-item label="收费项目">{{
          billAction.item_name
        }}</el-descriptions-item
        ><el-descriptions-item label="缴费截止日">{{
          billAction.due_date || "未设置"
        }}</el-descriptions-item
        ><el-descriptions-item label="当前应收"
          >{{
            fmt(billAction.gross_amount - billAction.adjusted_amount)
          }}
          元</el-descriptions-item
        ><el-descriptions-item label="已收金额"
          >{{ fmt(billAction.paid_amount) }} 元</el-descriptions-item
        ><el-descriptions-item label="当前未收"
          >{{ fmt(billAction.max) }} 元</el-descriptions-item
        ><el-descriptions-item v-if="billAction.is_work_study" label="学生身份"
          >勤工俭学</el-descriptions-item
        ></el-descriptions
      >
      <el-form label-position="top" :disabled="busy">
        <el-form-item
          :label="
            billActionKind === 'defer'
              ? '本次缓缴金额（元）'
              : '本次减免金额（元）'
          "
          required
          ><div class="bill-action-amount">
            <el-input-number
              v-model="billAction.amount"
              :min="0"
              :max="billAction.max"
              :precision="2"
              :controls="false"
            /><el-button
              v-if="billActionKind === 'adjust'"
              @click="billAction.amount = billAction.max"
              >免除全部未收</el-button
            ><el-button
              v-else-if="billAction.previous_deferred > 0"
              text
              type="danger"
              @click="
                billAction.amount = 0;
                billAction.deferred_until = '';
              "
              >撤销缓缴</el-button
            >
          </div></el-form-item
        >
        <el-form-item
          v-if="billActionKind === 'defer' && billAction.amount > 0"
          label="缓缴截止日"
          required
          ><el-date-picker
            v-model="billAction.deferred_until"
            value-format="YYYY-MM-DD"
            :disabled-date="
              (date: Date) =>
                dayjs(date).format('YYYY-MM-DD') <
                  dayjs().format('YYYY-MM-DD') ||
                (!!billAction.due_date &&
                  dayjs(date).format('YYYY-MM-DD') < billAction.due_date)
            "
        /></el-form-item>
        <el-form-item label="核定原因" required
          ><el-input
            v-model="billAction.reason"
            type="textarea"
            :rows="3"
            maxlength="1000"
            show-word-limit
        /></el-form-item>
      </el-form>
      <div v-if="billActionKind === 'adjust'" class="bill-action-result">
        <div>
          <span>本次减免</span><strong>{{ fmt(billAction.amount) }} 元</strong>
        </div>
        <div>
          <span>减免后应收</span
          ><strong
            >{{
              fmt(
                Math.max(
                  0,
                  billAction.gross_amount -
                    billAction.adjusted_amount -
                    Number(billAction.amount || 0),
                ),
              )
            }}
            元</strong
          >
        </div>
        <div>
          <span>减免后未收</span
          ><strong
            >{{
              fmt(Math.max(0, billAction.max - Number(billAction.amount || 0)))
            }}
            元</strong
          >
        </div>
      </div>
      <div v-else class="bill-action-result">
        <div>
          <span>未收总额</span><strong>{{ fmt(billAction.max) }} 元</strong>
        </div>
        <div>
          <span>其中缓缴</span><strong>{{ fmt(billAction.amount) }} 元</strong>
        </div>
        <div>
          <span>正常待缴</span
          ><strong
            >{{
              fmt(Math.max(0, billAction.max - Number(billAction.amount || 0)))
            }}
            元</strong
          >
        </div>
      </div>
      <template #footer
        ><el-button :disabled="busy" @click="billActionVisible = false"
          >取消</el-button
        ><el-button type="primary" :loading="busy" @click="saveBillAction">{{
          billActionKind === "adjust"
            ? "确认减免"
            : billAction.amount === 0
              ? "确认撤销缓缴"
              : "确认缓缴"
        }}</el-button></template
      >
    </el-dialog>
    <FeePlanDetail ref="planDetail" @done="refresh" />
    <FeeCheckout
      ref="checkout"
      :can-review-collections="canReviewCollections"
      @done="refresh"
      @review-collections="reviewCollections"
    /><FeePlanDialog ref="planDialog" @done="refresh" />
  </div>
</template>
<style scoped>
.fee-workspace {
  background: transparent;
}
header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  margin-bottom: 16px;
}
h2 {
  font-size: 22px;
  line-height: 30px;
  margin: 0;
}
.header-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.header-actions .el-button + .el-button {
  margin-left: 0;
}
.fee-list-card {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  padding: 20px;
}
.fee-view-switch {
  margin-bottom: 18px;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 16px;
  padding: 0 0 18px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.filters :deep(.el-form-item) {
  margin: 0;
}
.filters :deep(.el-form-item__content) {
  min-height: 32px;
}
.filters :deep(.el-date-editor) {
  width: 190px;
}
.list-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin: 20px 0 14px;
}
h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}
.count {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  font-weight: 400;
  margin-left: 12px;
}
.table-money {
  font-variant-numeric: tabular-nums;
}
.table-money.outstanding_amount {
  color: var(--el-color-danger);
  font-weight: 600;
}
.table-money.paid_amount {
  color: var(--el-color-success);
}
.detail-identity {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin: 0 0 20px;
}
.detail-identity > div {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
}
.detail-identity strong {
  font-size: 20px;
}
.detail-identity span,
.muted {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 20px;
}
.money-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  padding: 18px;
}
.money-card > span,
.forecast-summary span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.money-card > strong {
  font-size: 26px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 1.3;
}
.money-card.outstanding_amount {
  background: var(--el-color-danger-light-9);
  border-color: var(--el-color-danger-light-8);
}
.money-card.outstanding_amount > strong {
  color: var(--el-color-danger);
}
.money-card.paid_amount > strong {
  color: var(--el-color-success);
}
.money-subline {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.8;
}
.actions,
.detail-filters {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin: 18px 0;
}
.actions .el-button + .el-button {
  margin-left: 0;
}
.forecast-heading {
  margin: 12px 0;
}
.forecast-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin: 8px 0 20px;
}
.forecast-summary > div {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  border-radius: 8px;
  background: var(--el-fill-color-light);
}
.forecast-summary strong {
  font-size: 22px;
  font-variant-numeric: tabular-nums;
}
.el-pagination {
  margin-top: 20px;
  justify-content: flex-end;
}
.el-alert {
  margin: 12px 0;
}
@media (max-width: 1000px) {
  .summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 650px) {
  .summary,
  .forecast-summary {
    grid-template-columns: 1fr;
  }
  .fee-list-card {
    padding: 14px;
  }
}
.refund-sources {
  margin: 18px 0;
}
.refund-form {
  margin-top: 20px;
}
.refund-form :deep(.el-select),
.refund-form :deep(.el-input-number) {
  width: 100%;
}
.refund-process {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin: 16px 0;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
}
.bill-action-amount {
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
}
.bill-action-result {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  padding: 16px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}
.bill-action-result > div {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.bill-action-result span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.bill-action-result strong {
  font-size: 18px;
}
</style>
