<script setup lang="ts">
import { formatQuantity as formatQuantityDisplay } from "@/utils/quantity";
import { nextTick, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import dayjs from "dayjs";
import * as echarts from "echarts";
import {
  ElMessageBox,
  type UploadFile,
  type UploadUserFile
} from "element-plus";
import {
  exportLedger,
  getLedgerOptions,
  getLedgerOverview,
  listLedgerRecords,
  saveLedgerDocuments,
  type LedgerIngredient,
  type LedgerOptions,
  type LedgerOverview,
  type LedgerRecord,
  type LedgerSupplier
} from "@plugins/edu/web/src/api/eduCanteenLedger";
import {
  confirmStockOrder,
  createStockOrder,
  deleteStockOrder,
  reverseStockOrder,
  toNumber
} from "@plugins/inv/web/src/api/inventoryManagement";
import { toUploadFiles, uploadSelectedFiles } from "@plugins/edu/web/src/api/eduFile";
import {
  createSupplier,
  deleteSupplier,
  listSupplierCategories,
  listSupplierOptions,
  listSuppliers,
  updateSupplier
} from "@plugins/inv/web/src/api/invGoodsManagement";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
import { useInventoryMeta } from "@plugins/inv/web/src/views/inventory/components/common";
import SimpleCrudTab, {
  type CrudApi,
  type CrudColumn,
  type CrudField
} from "@plugins/inv/web/src/views/inventory/goods-management/SimpleCrudTab.vue";

defineOptions({ name: "CanteenElectronicLedger" });

type EntryLine = {
  key: number;
  item_id: string;
  quantity: number;
  unit_price: number;
  lot_no: string;
  production_date: string;
  expiry_date: string;
};
type DocumentKey = "invoice" | "quality_certificate" | "quarantine_certificate";

const loading = ref(false);
const saving = ref(false);
const exporting = ref(false);
const rows = ref<LedgerRecord[]>([]);
const total = ref(0);
const options = ref<LedgerOptions>({
  warehouses: [],
  ingredients: [],
  suppliers: [],
  document_scenes: {}
});
const suppliers = ref<LedgerSupplier[]>([]);
const supplierMaintenanceVisible = ref(false);
const supplierMaintenanceLoading = ref(false);
const supplierCategoryOptions = ref<{ label: string; value: string }[]>([]);
const { meta: inventoryMeta, loadMeta: loadInventoryMeta } = useInventoryMeta();
const inventoryDictOptions = (code: string) =>
  (inventoryMeta.value[code] ?? []).map(item => ({
    label: item.label,
    value: item.value
  }));
const supplierApi = {
  list: listSuppliers,
  create: createSupplier,
  update: updateSupplier,
  remove: deleteSupplier
} as CrudApi;
const supplierColumns: CrudColumn[] = [
  { prop: "supplier_no", label: "编号", width: 120 },
  { prop: "supplier_name", label: "供应商名称", width: 170 },
  { prop: "category_name", label: "分类", width: 110 },
  { prop: "contact_name", label: "联系人", width: 90 },
  { prop: "contact_phone", label: "联系电话", width: 120 },
  {
    prop: "is_active",
    label: "状态",
    type: "bool",
    trueText: "启用",
    falseText: "停用",
    width: 80
  }
];
const supplierFields: CrudField[] = [
  {
    prop: "supplier_no",
    label: "供应商编号",
    placeholder: "不填自动生成",
    readonlyOnEdit: true
  },
  { prop: "supplier_name", label: "供应商名称", required: true },
  {
    prop: "category_id",
    label: "分类",
    type: "select",
    options: () => supplierCategoryOptions.value
  },
  {
    prop: "party_type_code",
    label: "主体类型",
    type: "select",
    required: true,
    default: "organization",
    options: () => inventoryDictOptions("md_party_type")
  },
  { prop: "contact_name", label: "联系人" },
  { prop: "contact_phone", label: "联系电话" },
  {
    prop: "settlement_method_code",
    label: "结算方式",
    type: "select",
    options: () => inventoryDictOptions("md_settlement_method")
  },
  {
    prop: "settlement_cycle_code",
    label: "结算周期",
    type: "select",
    options: () => inventoryDictOptions("md_settlement_cycle")
  },
  {
    prop: "is_active",
    label: "启用",
    type: "switch",
    default: true
  }
];
const overview = ref<LedgerOverview>({
  warehouse_id: "",
  month: dayjs().format("YYYY-MM"),
  summary: {
    current_stock_kg: 0,
    available_stock_kg: 0,
    month_inbound_kg: 0,
    month_usage_kg: 0,
    month_purchase_amount: 0,
    pending_document_count: 0,
    expiring_lot_count: 0,
    usage_anomaly_count: 0
  },
  daily: []
});
const query = reactive({
  month: dayjs().format("YYYY-MM"),
  warehouse_id: "",
  keyword: "",
  document_status: "",
  page: 1,
  page_size: 20
});

const chartRef = ref<HTMLDivElement>();
let chart: echarts.ECharts | undefined;
let resizeObserver: ResizeObserver | undefined;

function formatQuantity(value: unknown) {
  return formatQuantityDisplay(value as string | number | null | undefined);
}

function formatMoney(value: unknown) {
  return toNumber(value as string | number).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
}

function statusLabel(status: string) {
  return (
    {
      draft: "草稿",
      submitted: "待审批",
      approved: "待确认",
      confirmed: "已确认",
      voided: "已作废"
    }[status] || status
  );
}

function statusType(status: string) {
  if (status === "confirmed") return "success";
  if (status === "voided") return "info";
  if (status === "draft") return "warning";
  return "primary";
}

function requestParams() {
  return {
    month: query.month,
    warehouse_id: query.warehouse_id || undefined,
    keyword: query.keyword || undefined,
    document_status: query.document_status || undefined,
    page: query.page,
    page_size: query.page_size
  };
}

async function loadData() {
  if (!query.warehouse_id || !query.month) return;
  loading.value = true;
  try {
    const [recordsResult, overviewResult] = await Promise.all([
      listLedgerRecords(requestParams()),
      getLedgerOverview({
        month: query.month,
        warehouse_id: query.warehouse_id,
        fluctuation_threshold: 0.3
      })
    ]);
    rows.value = recordsResult.data.items;
    total.value = recordsResult.data.total;
    overview.value = overviewResult.data;
    await nextTick();
    renderChart();
  } catch (error) {
    message(getHttpErrorMessage(error, "加载电子台账失败"), { type: "error" });
  } finally {
    loading.value = false;
  }
}

function search() {
  query.page = 1;
  loadData();
}

function renderChart() {
  if (!chartRef.value) return;
  chart ||= echarts.init(chartRef.value);
  const daily = overview.value.daily;
  chart.setOption({
    tooltip: { trigger: "axis" },
    legend: { data: ["进货量", "实际消耗", "近7个有效日均值"] },
    grid: { left: 58, right: 24, top: 48, bottom: 38 },
    xAxis: {
      type: "category",
      data: daily.map(item => item.date.slice(5)),
      boundaryGap: false
    },
    yAxis: { type: "value", name: "kg" },
    series: [
      {
        name: "进货量",
        type: "bar",
        data: daily.map(item => toNumber(item.inbound_quantity_kg)),
        itemStyle: { color: "#60a5fa" },
        barMaxWidth: 18
      },
      {
        name: "实际消耗",
        type: "line",
        smooth: true,
        data: daily.map(item => ({
          value: toNumber(item.usage_quantity_kg),
          itemStyle: item.is_usage_anomaly ? { color: "#ef4444" } : undefined,
          symbolSize: item.is_usage_anomaly ? 9 : 4
        })),
        lineStyle: { color: "#10b981", width: 2 },
        itemStyle: { color: "#10b981" }
      },
      {
        name: "近7个有效日均值",
        type: "line",
        smooth: true,
        symbol: "none",
        data: daily.map(item => toNumber(item.usage_average_kg)),
        lineStyle: { color: "#f59e0b", type: "dashed" }
      }
    ]
  });
}

let lineKey = 0;
function newEntryLine(): EntryLine {
  lineKey += 1;
  return {
    key: lineKey,
    item_id: "",
    quantity: 1,
    unit_price: 0,
    lot_no: "",
    production_date: "",
    expiry_date: ""
  };
}

function ingredient(itemId: string): LedgerIngredient | undefined {
  return options.value.ingredients.find(item => item.item_id === itemId);
}

function onReceiptItemChange(line: EntryLine) {
  const item = ingredient(line.item_id);
  line.unit_price = toNumber(item?.unit_price || 0);
}

const receiptVisible = ref(false);
const receiptForm = reactive({
  business_date: dayjs().format("YYYY-MM-DD"),
  supplier_id: "",
  remark: "",
  lines: [newEntryLine()] as EntryLine[]
});

function openReceipt() {
  Object.assign(receiptForm, {
    business_date: dayjs().format("YYYY-MM-DD"),
    supplier_id: "",
    remark: "",
    lines: [newEntryLine()]
  });
  receiptVisible.value = true;
}

async function loadSupplierCategories() {
  const result = await listSupplierCategories({ page: 1, page_size: 100 });
  if (result.code !== 0) throw new Error(result.message);
  supplierCategoryOptions.value = result.data.items.map(item => ({
    label: item.category_name,
    value: item.id
  }));
}

async function openSupplierMaintenance() {
  supplierMaintenanceVisible.value = true;
  supplierMaintenanceLoading.value = true;
  try {
    await Promise.all([
      loadInventoryMeta(),
      hasPerms("supplier_category:list")
        ? loadSupplierCategories()
        : Promise.resolve()
    ]);
  } catch (error) {
    message(getHttpErrorMessage(error, "加载供应商维护数据失败"), {
      type: "error"
    });
  } finally {
    supplierMaintenanceLoading.value = false;
  }
}

async function refreshSupplierOptions() {
  try {
    const result = await listSupplierOptions({ active_only: true });
    if (result.code !== 0) throw new Error(result.message);
    suppliers.value = result.data.items;
    options.value.suppliers = result.data.items;
    if (
      receiptForm.supplier_id &&
      !suppliers.value.some(item => item.id === receiptForm.supplier_id)
    ) {
      receiptForm.supplier_id = "";
    }
  } catch (error) {
    message(getHttpErrorMessage(error, "刷新供应商数据失败"), {
      type: "error"
    });
  }
}

function validLines(lines: EntryLine[]) {
  return (
    lines.length > 0 && lines.every(line => line.item_id && line.quantity > 0)
  );
}

async function saveReceipt() {
  if (!options.value.purchase_in_type_id) {
    return message("未配置采购入库单据类型，请先同步租户基础配置", {
      type: "warning"
    });
  }
  if (!query.warehouse_id || !receiptForm.supplier_id) {
    return message("请选择食堂仓库和供应商", { type: "warning" });
  }
  if (!validLines(receiptForm.lines)) {
    return message("请完整填写进货食材和数量", { type: "warning" });
  }
  if (receiptForm.lines.some(line => !line.lot_no || !line.expiry_date)) {
    return message("进货食材必须填写批次号和有效期", { type: "warning" });
  }
  saving.value = true;
  try {
    const result = await createStockOrder({
      order_type_id: options.value.purchase_in_type_id,
      business_date: receiptForm.business_date,
      to_warehouse_id: query.warehouse_id,
      supplier_id: receiptForm.supplier_id,
      currency_code: "CNY",
      remark: receiptForm.remark || null,
      lines: receiptForm.lines.map(line => ({
        item_id: line.item_id,
        quantity: line.quantity,
        unit_code: ingredient(line.item_id)?.unit_code,
        unit_price: line.unit_price,
        lot_no: line.lot_no,
        production_date: line.production_date || null,
        expiry_date: line.expiry_date || null
      })),
      submit: false,
      confirm: false
    });
    receiptVisible.value = false;
    message("进货草稿已保存，请上传票证后确认入库", { type: "success" });
    await loadData();
    const created = rows.value.find(row => row.id === result.data.id);
    if (created) openDocuments(created);
  } catch (error) {
    message(getHttpErrorMessage(error, "保存进货台账失败"), { type: "error" });
  } finally {
    saving.value = false;
  }
}

const usageVisible = ref(false);
const usageForm = reactive({
  business_date: dayjs().format("YYYY-MM-DD"),
  remark: "",
  lines: [newEntryLine()] as EntryLine[]
});

function openUsage() {
  Object.assign(usageForm, {
    business_date: dayjs().format("YYYY-MM-DD"),
    remark: "",
    lines: [newEntryLine()]
  });
  usageVisible.value = true;
}

async function saveUsage() {
  if (!options.value.consume_out_type_id) {
    return message("未配置食堂消耗出库类型，请先同步租户基础配置", {
      type: "warning"
    });
  }
  if (!query.warehouse_id || !validLines(usageForm.lines)) {
    return message("请选择食堂仓库并完整填写食材用量", { type: "warning" });
  }
  saving.value = true;
  try {
    await createStockOrder({
      order_type_id: options.value.consume_out_type_id,
      business_date: usageForm.business_date,
      from_warehouse_id: query.warehouse_id,
      purpose: "食堂日常消耗",
      remark: usageForm.remark || null,
      lines: usageForm.lines.map(line => ({
        item_id: line.item_id,
        quantity: line.quantity,
        unit_code: ingredient(line.item_id)?.unit_code
      })),
      submit: false,
      confirm: true
    });
    usageVisible.value = false;
    message("食材消耗已确认，库存已同步扣减", { type: "success" });
    await loadData();
  } catch (error) {
    message(getHttpErrorMessage(error, "登记食材消耗失败"), { type: "error" });
  } finally {
    saving.value = false;
  }
}

const documentVisible = ref(false);
const activeRecord = ref<LedgerRecord>();
const documentFiles = reactive<Record<DocumentKey, UploadUserFile[]>>({
  invoice: [],
  quality_certificate: [],
  quarantine_certificate: []
});

function openDocuments(row: LedgerRecord) {
  activeRecord.value = row;
  documentFiles.invoice = toUploadFiles(
    row.documents.invoice
  ) as UploadUserFile[];
  documentFiles.quality_certificate = toUploadFiles(
    row.documents.quality_certificate
  ) as UploadUserFile[];
  documentFiles.quarantine_certificate = toUploadFiles(
    row.documents.quarantine_certificate
  ) as UploadUserFile[];
  documentVisible.value = true;
}

function previewDocument(file: UploadFile) {
  if (file.url) window.open(file.url, "_blank", "noopener");
}

async function saveDocuments() {
  if (!activeRecord.value) return;
  saving.value = true;
  try {
    const documentTypes = [
      "image/jpeg",
      "image/png",
      "image/webp",
      "application/pdf"
    ];
    const [invoiceIds, qualityIds, quarantineIds] = await Promise.all([
      uploadSelectedFiles(
        documentFiles.invoice,
        options.value.document_scenes.invoice.scene,
        { maxBytes: 20 * 1024 * 1024, types: documentTypes }
      ),
      uploadSelectedFiles(
        documentFiles.quality_certificate,
        options.value.document_scenes.quality_certificate.scene,
        { maxBytes: 20 * 1024 * 1024, types: documentTypes }
      ),
      uploadSelectedFiles(
        documentFiles.quarantine_certificate,
        options.value.document_scenes.quarantine_certificate.scene,
        { maxBytes: 20 * 1024 * 1024, types: documentTypes }
      )
    ]);
    await saveLedgerDocuments(activeRecord.value.id, {
      invoice_file_ids: invoiceIds,
      quality_certificate_file_ids: qualityIds,
      quarantine_certificate_file_ids: quarantineIds
    });
    documentVisible.value = false;
    message("票证资料已保存", { type: "success" });
    await loadData();
  } catch (error) {
    message(getHttpErrorMessage(error, "保存票证资料失败"), { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function confirmReceipt(row: LedgerRecord) {
  if (row.has_meat && !row.documents.quarantine_certificate.length) {
    return message("肉类进货必须先上传肉类检疫证", { type: "warning" });
  }
  try {
    await ElMessageBox.confirm(
      `确认入库单 ${row.order_no}？确认后将增加库存，单据不能直接修改。`,
      "确认入库",
      {
        confirmButtonClass: "app-button-success",
        type: "warning"
      }
    );
    await confirmStockOrder(row.id);
    message("入库已确认，库存已更新", { type: "success" });
    await loadData();
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    message(getHttpErrorMessage(error, "确认入库失败"), { type: "error" });
  }
}

async function correctRecord(row: LedgerRecord) {
  try {
    if (row.status_code === "draft") {
      await ElMessageBox.confirm(`确认删除草稿 ${row.order_no}？`, "删除草稿", {
        confirmButtonClass: "app-button-danger",
        type: "warning"
      });
      await deleteStockOrder(row.id);
      message("草稿已删除", { type: "success" });
    } else if (row.status_code === "confirmed") {
      await ElMessageBox.confirm(
        `确认冲销 ${row.order_no}？系统将生成反向流水恢复库存。`,
        "冲销入库",
        {
          confirmButtonClass: "app-button-warning",
          type: "warning"
        }
      );
      await reverseStockOrder(row.id, "电子台账纠错冲销");
      message("入库单已冲销", { type: "success" });
    }
    await loadData();
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    message(getHttpErrorMessage(error, "纠错失败"), { type: "error" });
  }
}

async function downloadExport() {
  exporting.value = true;
  try {
    const blob = await exportLedger({
      month: query.month,
      warehouse_id: query.warehouse_id,
      fluctuation_threshold: 0.3
    });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `食堂电子台账_${query.month}.xlsx`;
    anchor.click();
    URL.revokeObjectURL(url);
  } catch (error) {
    message(getHttpErrorMessage(error, "导出台账失败"), { type: "error" });
  } finally {
    exporting.value = false;
  }
}

async function loadLedgerOptions(initializeWarehouse = false) {
  const optionResult = await getLedgerOptions();
  options.value = optionResult.data;
  suppliers.value = optionResult.data.suppliers;
  if (
    receiptForm.supplier_id &&
    !suppliers.value.some(item => item.id === receiptForm.supplier_id)
  ) {
    receiptForm.supplier_id = "";
  }
  if (
    initializeWarehouse ||
    !options.value.warehouses.some(item => item.id === query.warehouse_id)
  ) {
    query.warehouse_id = options.value.warehouses[0]?.id || "";
  }
}

onMounted(async () => {
  loading.value = true;
  try {
    await loadLedgerOptions(true);
  } catch (error) {
    message(getHttpErrorMessage(error, "加载电子台账选项失败"), {
      type: "error"
    });
  } finally {
    loading.value = false;
  }
  await loadData();
  resizeObserver = new ResizeObserver(() => chart?.resize());
  if (chartRef.value) resizeObserver.observe(chartRef.value);
});

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  chart?.dispose();
});
function searchList() {
  return search();
}

function resetList() {
  Object.assign(query, {
    month: dayjs().format("YYYY-MM"),
    warehouse_id: "",
    document_status: "",
    keyword: ""
  });
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <div v-loading="loading" class="ledger-page list-page list-presentation-container">
    <ReListHeading data-list-key="index-0">
      <template #title>食堂电子台账</template>
    </ReListHeading>
    <div class="metrics list-page-summary">
      <el-card shadow="never"
        ><span>当前库存</span
        ><strong
          >{{ formatQuantity(overview.summary.current_stock_kg)
          }}<small> kg</small></strong
        ><em
          >可用 {{ formatQuantity(overview.summary.available_stock_kg) }} kg</em
        ></el-card
      >
      <el-card shadow="never"
        ><span>本月进货</span
        ><strong
          >{{ formatQuantity(overview.summary.month_inbound_kg)
          }}<small> kg</small></strong
        ><em
          >金额 ¥{{ formatMoney(overview.summary.month_purchase_amount) }}</em
        ></el-card
      >
      <el-card shadow="never"
        ><span>本月消耗</span
        ><strong
          >{{ formatQuantity(overview.summary.month_usage_kg)
          }}<small> kg</small></strong
        ><em>{{ overview.summary.usage_anomaly_count }} 个波动日</em></el-card
      >
      <el-card shadow="never"
        ><span>资料与效期</span
        ><strong
          >{{ overview.summary.pending_document_count
          }}<small> 笔待补</small></strong
        ><em
          >{{ overview.summary.expiring_lot_count }} 个批次七日内到期</em
        ></el-card
      >
    </div>

    <el-card shadow="never" class="chart-card">
      <template #header>
        <div class="section-title">
          <b>每日进货与实际消耗</b
          ><span>红点表示较近 7 个有效消耗日均值偏差超过 30%</span>
        </div>
      </template>
      <div ref="chartRef" class="chart" />
    </el-card>

    <section class="list-section">

      <section class="list-query-panel">
        <el-form :inline="true" class="list-filters" @submit.prevent>
          <el-form-item label="月份">
            <el-date-picker
              v-model="query.month"
              type="month"
              value-format="YYYY-MM"
              :clearable="false"
              style="width: 150px"
            />
          </el-form-item>
          <el-form-item label="仓库">
            <el-select v-model="query.warehouse_id" placeholder="请选择仓库">
              <el-option
                v-for="item in options.warehouses"
                :key="item.id"
                :label="item.warehouse_name"
                :value="item.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="票证状态">
            <el-select
              v-model="query.document_status"
              clearable
              placeholder="请选择状态"
            >
              <el-option label="资料完整" value="complete" />
              <el-option label="待补资料" value="pending" />
            </el-select>
          </el-form-item>
          <el-form-item label="关键词">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入单号、供应商、食材"
              @keyup.enter="searchList"
            />
          </el-form-item>
          <el-form-item>
            <div class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="searchList"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetList">重置</el-button>
            </div>
          </el-form-item>
        </el-form>
        <ReListTable
          :list-heading="false"
          list-key="index-0"
          :list-refresh="loadData"
          :data="rows"
          stripe
          row-key="id"
        >
          <el-table-column type="expand">
            <template #default="{ row }">
              <ReListTable
                list-title="明细"
                list-key="index-1"
                list-local
                :list-refresh="search"
                :data="row.lines"
                size="small"
                border
                class="line-table"
              >
                <el-table-column prop="item_name" label="食材" min-width="130" />
                <el-table-column prop="food_category" label="分类" width="90" />
                <el-table-column prop="lot_no" label="批次" min-width="120" />
                <el-table-column
                  prop="quantity_kg"
                  label="数量"
                  width="120"
                  align="right"
                >
                  <template #default="scope"
                    >{{ formatQuantity(scope.row.quantity_kg) }} kg</template
                  >
                </el-table-column>
                <el-table-column
                  prop="production_date"
                  label="生产日期"
                  width="115"
                />
                <el-table-column
                  prop="expiry_date"
                  label="有效期至"
                  width="115"
                />
                <el-table-column
                  prop="amount"
                  label="金额"
                  width="110"
                  align="right"
                >
                  <template #default="scope">{{
                    scope.row.amount == null
                      ? "—"
                      : `¥${formatMoney(scope.row.amount)}`
                  }}</template>
                </el-table-column>
              </ReListTable>
            </template>
          </el-table-column>
          <el-table-column prop="business_date" label="日期" width="110" />
          <el-table-column prop="order_no" label="入库单号" min-width="165" />
          <el-table-column
            prop="supplier_name"
            label="供应商"
            min-width="150"
            show-overflow-tooltip
          />
          <el-table-column
            prop="item_names"
            label="食材"
            min-width="180"
            show-overflow-tooltip
          />
          <el-table-column
            prop="total_quantity_kg"
            label="进货量"
            width="110"
            align="right"
          >
            <template #default="{ row }"
              >{{ formatQuantity(row.total_quantity_kg) }} kg</template
            >
          </el-table-column>
          <el-table-column
            prop="total_amount"
            label="金额"
            width="110"
            align="right"
          >
            <template #default="{ row }">{{
              row.total_amount == null ? "—" : `¥${formatMoney(row.total_amount)}`
            }}</template>
          </el-table-column>
          <el-table-column prop="status_code" label="单据状态" width="95">
            <template #default="{ row }"
              ><el-tag :type="statusType(row.status_code)" effect="plain">{{
                statusLabel(row.status_code)
              }}</el-tag></template
            >
          </el-table-column>
          <el-table-column
            prop="document_status"
            label="票证状态"
            min-width="150"
          >
            <template #default="{ row }">
              <el-tag
                :type="row.document_status === 'complete' ? 'success' : 'danger'"
                effect="plain"
                >{{
                  row.document_status === "complete" ? "资料完整" : "待补资料"
                }}</el-tag
              >
              <div v-if="row.missing_document_labels.length" class="missing">
                缺：{{ row.missing_document_labels.join("、") }}
              </div>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="205" fixed="right">
            <template #default="{ row }">
              <el-button
                data-action="view"
                v-if="hasPerms('canteen_ledger:update')"
                link
                type="primary"
                @click="openDocuments(row as LedgerRecord)"
                >票证</el-button
              >
              <el-button
                data-action="success"
                v-if="
                  row.status_code === 'draft' &&
                  hasPerms('inventory_inbound:confirm')
                "
                link
                type="success"
                @click="confirmReceipt(row as LedgerRecord)"
                >确认入库</el-button
              >
              <el-button
                data-action="danger"
                v-if="
                  (row.status_code === 'draft' &&
                    hasPerms('inventory_inbound:delete')) ||
                  (row.status_code === 'confirmed' &&
                    hasPerms('inventory_inbound:confirm'))
                "
                link
                type="danger"
                @click="correctRecord(row as LedgerRecord)"
                >{{ row.status_code === "draft" ? "删除" : "冲销" }}</el-button
              >
            </template>
          </el-table-column>

          <template #list-actions
            ><el-button
              data-list-action="export"
              v-if="hasPerms('canteen_ledger:export')"
              :loading="exporting"
              @click="downloadExport"
              >导出月度台账</el-button
            ><el-button
              data-action="primary"
              v-if="hasPerms('inventory_outbound:create')"
              type="success"
              plain
              @click="openUsage"
              >登记每日消耗</el-button
            >
            <div
              v-if="hasPerms('inventory_inbound:create')"
              class="list-action-group"
            >
              <el-button data-action="primary" type="primary" disabled>登记进货</el-button>
            </div>
          </template>

          <template #list-pagination
            ><ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              :total="total"
              class="pagination"
              @current-change="loadData"
              @size-change="search"
          /></template>
        </ReListTable>
      </section>
    </section>

    <el-dialog
      v-model="receiptVisible"
      title="登记每日进货"
      width="min(1180px, calc(100vw - 32px))"
      top="4vh"
      class="receipt-dialog"
      destroy-on-close
    >
      <el-form label-position="top" class="receipt-form">
        <section class="receipt-section">
          <div class="receipt-section-heading">
            <div>
              <b>基本信息</b>
              <span>选择本次进货对应的日期、仓库及供应商</span>
            </div>
          </div>
          <div class="receipt-meta-grid">
            <el-form-item label="进货日期" required>
              <el-date-picker
                v-model="receiptForm.business_date"
                type="date"
                value-format="YYYY-MM-DD"
                placeholder="请选择进货日期"
              />
            </el-form-item>
            <el-form-item label="供应商" required>
              <div class="supplier-control-row">
                <el-select
                  v-model="receiptForm.supplier_id"
                  filterable
                  placeholder="请选择供应商"
                >
                  <el-option
                    v-for="item in suppliers"
                    :key="item.id"
                    :label="item.supplier_name"
                    :value="item.id"
                  />
                </el-select>
                <el-button
                  data-action="edit"
                  v-if="hasPerms('supplier:list')"
                  plain
                  type="primary"
                  @click="openSupplierMaintenance"
                >
                  维护
                </el-button>
              </div>
            </el-form-item>
          </div>
        </section>

        <section class="receipt-section receipt-lines-section">
          <div class="receipt-section-heading">
            <div>
              <b>进货明细</b>
              <span
                >共
                {{ receiptForm.lines.length }} 项，肉类请填写批次与有效期</span
              >
            </div>
            <el-button
              data-list-action="create"
              type="primary"
              plain
              @click="receiptForm.lines.push(newEntryLine())"
            >
              添加食材
            </el-button>
          </div>
          <div class="receipt-table-wrap">
            <ReListTable
              list-key="index-2"
              :list-controls="false"
              :data="receiptForm.lines"
              border
              stripe
              size="small"
              class="receipt-lines-table"
            >
              <el-table-column
                type="index"
                label="序号"
                width="52"
                align="center"
              />
              <el-table-column label="食材" min-width="180">
                <template #default="{ row }">
                  <el-select
                    v-model="row.item_id"
                    filterable
                    placeholder="请选择食材"
                    @change="onReceiptItemChange(row as EntryLine)"
                  >
                    <el-option
                      v-for="item in options.ingredients"
                      :key="item.item_id"
                      :label="`${item.item_name}（${item.food_category}）`"
                      :value="item.item_id"
                    />
                  </el-select>
                </template>
              </el-table-column>
              <el-table-column label="数量" width="120">
                <template #default="{ row }">
                  <el-input-number
                    v-model="row.quantity"
                    :min="0.001"
                    :precision="3"
                    controls-position="right"
                  />
                </template>
              </el-table-column>
              <el-table-column label="单价（元）" width="120">
                <template #default="{ row }">
                  <el-input-number
                    v-model="row.unit_price"
                    :min="0"
                    :precision="2"
                    controls-position="right"
                  />
                </template>
              </el-table-column>
              <el-table-column label="批次号" min-width="125">
                <template #default="{ row }">
                  <el-input v-model="row.lot_no" placeholder="选填" />
                </template>
              </el-table-column>
              <el-table-column label="生产日期" width="140">
                <template #default="{ row }">
                  <el-date-picker
                    v-model="row.production_date"
                    type="date"
                    value-format="YYYY-MM-DD"
                    placeholder="选填"
                  />
                </template>
              </el-table-column>
              <el-table-column label="有效期至" width="140">
                <template #default="{ row }">
                  <el-date-picker
                    v-model="row.expiry_date"
                    type="date"
                    value-format="YYYY-MM-DD"
                    placeholder="选填"
                  />
                </template>
              </el-table-column>
              <el-table-column label="操作" width="64" align="center">
                <template #default="{ $index }">
                  <el-button
                    data-list-action="delete"
                    link
                    type="danger"
                    @click="receiptForm.lines.splice($index, 1)"
                  >
                    删除
                  </el-button>
                </template>
              </el-table-column>
            </ReListTable>
          </div>
        </section>

        <section class="receipt-section receipt-remark-section">
          <el-form-item label="备注">
            <el-input
              v-model="receiptForm.remark"
              type="textarea"
              :rows="2"
              placeholder="可填写送货情况、验收说明等补充信息"
            />
          </el-form-item>
        </section>
      </el-form>
      <el-alert
        class="receipt-alert"
        title="进货先保存为草稿；上传票证后再确认入库。肉类缺少检疫证时后端将拒绝记账。"
        type="info"
        :closable="false"
        show-icon
      />
      <template #footer>
        <div class="receipt-dialog-footer">
          <span>保存后进入票证上传步骤</span>
          <div>
            <el-button data-action="neutral" @click="receiptVisible = false">取消</el-button>
            <el-button data-action="import" type="primary" :loading="saving" @click="saveReceipt">
              保存并上传票证
            </el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <el-drawer
      v-model="supplierMaintenanceVisible"
      title="供应商维护"
      size="min(920px, calc(100vw - 32px))"
      append-to-body
      destroy-on-close
      @closed="refreshSupplierOptions"
    >
      <div v-loading="supplierMaintenanceLoading" class="supplier-manager">
        <el-alert
          title="此处维护的数据会直接用于当前进货单；停用的供应商不会出现在下拉列表中。"
          type="info"
          :closable="false"
          show-icon
        />
        <SimpleCrudTab
          noun="供应商"
          permission="supplier"
          :api="supplierApi"
          :columns="supplierColumns"
          :fields="supplierFields"
          :action-width="130"
          :dialog-append-to-body="true"
          search-placeholder="供应商编号或名称"
          @changed="refreshSupplierOptions"
        />
      </div>
    </el-drawer>

    <el-dialog
      v-model="usageVisible"
      title="登记每日食材消耗"
      width="760px"
      destroy-on-close
    >
      <el-form label-width="88px">
        <div class="form-grid two">
          <el-form-item label="消耗日期" required
            ><el-date-picker
              v-model="usageForm.business_date"
              type="date"
              value-format="YYYY-MM-DD"
          /></el-form-item>
        </div>
        <div class="line-actions">
          <b>实际消耗</b
          ><el-button
            data-list-action="create"
            type="primary"
            link
            @click="usageForm.lines.push(newEntryLine())"
            >添加食材</el-button
          >
        </div>
        <ReListTable
          list-key="index-3"
          :list-controls="false"
          :data="usageForm.lines"
          border
          size="small"
        >
          <el-table-column label="食材" min-width="260"
            ><template #default="{ row }"
              ><el-select v-model="row.item_id" filterable
                ><el-option
                  v-for="item in options.ingredients"
                  :key="item.item_id"
                  :label="`${item.item_name}（${item.food_category}）`"
                  :value="item.item_id" /></el-select></template
          ></el-table-column>
          <el-table-column prop="item_id" label="实际用量" width="180"
            ><template #default="{ row }"
              ><div class="quantity-input">
                <el-input-number
                  v-model="row.quantity"
                  :min="0.001"
                  :precision="3"
                  controls-position="right"
                /><span>{{ ingredient(row.item_id)?.unit_code || "" }}</span>
              </div></template
            ></el-table-column
          >
          <el-table-column width="65"
            ><template #default="{ $index }"
              ><el-button
                data-list-action="delete"
                link
                type="danger"
                @click="usageForm.lines.splice($index, 1)"
                >删除</el-button
              ></template
            ></el-table-column
          >
        </ReListTable>
        <el-form-item label="备注" class="remark"
          ><el-input v-model="usageForm.remark" type="textarea" :rows="2"
        /></el-form-item>
      </el-form>
      <el-alert
        title="提交后立即确认出库并扣减库存；无指定批次时系统按有效期优先分配。"
        type="warning"
        :closable="false"
        show-icon
      />
      <template #footer
        ><el-button data-action="neutral" @click="usageVisible = false">取消</el-button
        ><el-button data-action="success" type="primary" :loading="saving" @click="saveUsage"
          >确认消耗并扣减库存</el-button
        ></template
      >
    </el-dialog>

    <el-dialog
      v-model="documentVisible"
      :title="`票证资料 · ${activeRecord?.order_no || ''}`"
      width="720px"
      destroy-on-close
    >
      <el-alert
        v-if="activeRecord?.has_meat"
        title="本单包含肉类，确认入库前必须上传肉类检疫证。"
        type="warning"
        :closable="false"
        show-icon
      />
      <div class="document-groups">
        <div
          v-for="key in [
            'invoice',
            'quality_certificate',
            'quarantine_certificate',
          ] as DocumentKey[]"
          :key="key"
          class="document-group"
        >
          <div class="document-label">
            <b>{{ options.document_scenes[key]?.label }}</b
            ><el-tag
              v-if="key === 'quarantine_certificate' && !activeRecord?.has_meat"
              type="info"
              effect="plain"
              >非肉类可不传</el-tag
            >
          </div>
          <el-upload
            v-model:file-list="documentFiles[key]"
            :auto-upload="false"
            :limit="6"
            multiple
            accept=".jpg,.jpeg,.png,.webp,.pdf"
            :on-preview="previewDocument"
          >
            <el-button data-action="neutral">选择图片或 PDF</el-button>
            <template #tip
              ><div class="el-upload__tip">
                单个文件不超过 20MB，最多 6 个
              </div></template
            >
          </el-upload>
        </div>
      </div>
      <template #footer
        ><el-button data-action="neutral" @click="documentVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="saveDocuments"
          >保存票证</el-button
        ></template
      >
    </el-dialog>
  </div>
  </ReListPresentation>
</template>

<style scoped lang="scss">
.ledger-page {
  min-height: 100%;
  padding: 16px;
  background: #f4f7fb;
}

.header-card,
.chart-card,
.table-card {
  border: 0;
  border-radius: 10px;
}

.page-header,
.section-title,
.line-actions {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
}

.page-header h2 {
  margin: 0;
  font-size: 21px;
  color: #172033;
}

.page-header p {
  margin: 7px 0 0;
  color: #64748b;
}

.header-actions {
  display: flex;
  gap: 8px;
}

.filters {
  margin-top: 20px;
}

.filters :deep(.el-form-item) {
  margin-bottom: 0;
}

.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin: 14px 0;
}

.metrics :deep(.el-card__body) {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.metrics span {
  font-size: 13px;
  color: #64748b;
}

.metrics strong {
  font-size: 25px;
  color: #172033;
}

.metrics small {
  font-size: 13px;
  font-weight: 500;
  color: #64748b;
}

.metrics em {
  font-size: 12px;
  font-style: normal;
  color: #64748b;
}

.chart-card {
  margin-bottom: 14px;
}

.section-title span {
  font-size: 12px;
  color: #64748b;
}

.chart {
  height: 330px;
}

.line-table {
  width: calc(100% - 104px);
  margin: 8px 52px;
}

.missing {
  margin-top: 4px;
  font-size: 11px;
  color: #ef4444;
}

.pagination {
  justify-content: flex-end;
  margin-top: 16px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0 14px;
}

.form-grid.two {
  grid-template-columns: repeat(2, 1fr);
}

.form-grid :deep(.el-select),
.form-grid :deep(.el-date-editor) {
  width: 100%;
}

.line-actions {
  margin: 4px 0 10px;
}

.remark {
  margin-top: 16px;
}

:deep(.receipt-dialog) {
  overflow: hidden;
  border-radius: 12px;
}

:deep(.receipt-dialog .el-dialog__header) {
  padding: 18px 22px 16px;
  margin-right: 0;
  border-bottom: 1px solid #e5e7eb;
}

:deep(.receipt-dialog .el-dialog__title) {
  font-size: 18px;
  font-weight: 600;
  color: #172033;
}

:deep(.receipt-dialog .el-dialog__body) {
  max-height: calc(90vh - 138px);
  padding: 18px 20px;
  overflow: hidden auto;
  background: #f6f8fb;
}

:deep(.receipt-dialog .el-dialog__footer) {
  padding: 14px 20px;
  border-top: 1px solid #e5e7eb;
}

.receipt-form {
  display: grid;
  gap: 14px;
  min-width: 0;
}

.receipt-section {
  min-width: 0;
  padding: 16px;
  background: #fff;
  border: 1px solid #e5eaf1;
  border-radius: 9px;
  box-shadow: 0 1px 2px rgb(15 23 42 / 3%);
}

.receipt-section-heading {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
}

.receipt-section-heading > div {
  display: flex;
  gap: 10px;
  align-items: baseline;
}

.receipt-section-heading b {
  font-size: 15px;
  color: #1f2937;
}

.receipt-section-heading span,
.receipt-dialog-footer > span {
  font-size: 12px;
  color: #8492a6;
}

.receipt-meta-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.receipt-meta-grid :deep(.el-form-item),
.receipt-remark-section :deep(.el-form-item) {
  margin-bottom: 0;
}

.receipt-meta-grid :deep(.el-select),
.receipt-meta-grid :deep(.el-date-editor) {
  width: 100%;
}

.supplier-control-row {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
  min-width: 0;
}

.supplier-control-row :deep(.el-select) {
  flex: 1;
  min-width: 0;
}

.supplier-manager {
  display: grid;
  gap: 16px;
}

.receipt-table-wrap {
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  border-radius: 6px;
}

.receipt-lines-table {
  width: 100%;
  min-width: 940px;
}

.receipt-lines-table :deep(.el-select),
.receipt-lines-table :deep(.el-input-number),
.receipt-lines-table :deep(.el-date-editor) {
  width: 100%;
}

.receipt-lines-table :deep(.el-table__header th) {
  font-weight: 600;
  color: #475569;
  background: #f8fafc;
}

.receipt-alert {
  margin-top: 14px;
}

.receipt-dialog-footer {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
}

.quantity-input {
  display: flex;
  gap: 8px;
  align-items: center;
}

.document-groups {
  display: grid;
  gap: 14px;
  margin-top: 14px;
}

.document-group {
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.document-label {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 10px;
}

@media (width <= 1100px) {
  .metrics {
    grid-template-columns: repeat(2, 1fr);
  }

  .form-grid {
    grid-template-columns: 1fr;
  }
}

@media (width <= 900px) {
  .receipt-meta-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .receipt-section-heading > div {
    flex-direction: column;
    gap: 3px;
  }
}

@media (width <= 720px) {
  .page-header {
    flex-direction: column;
    align-items: flex-start;
  }

  .metrics {
    grid-template-columns: 1fr;
  }

  .receipt-meta-grid {
    grid-template-columns: 1fr;
  }

  .receipt-section-heading,
  .receipt-dialog-footer {
    flex-direction: column;
    align-items: stretch;
  }

  .receipt-dialog-footer > span {
    display: none;
  }

  .receipt-dialog-footer > div {
    display: flex;
    justify-content: flex-end;
  }
}
</style>
