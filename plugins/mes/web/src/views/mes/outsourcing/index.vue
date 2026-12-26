<script setup lang="ts">
import {
  computed,
  onActivated,
  onDeactivated,
  onMounted,
  reactive,
  ref,
} from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useRouter } from "vue-router";
import { http, getHttpErrorMessage } from "@/utils/http";
import { hasPerms } from "@/utils/auth";
import ListPagination from "@/components/ListPagination/index.vue";
import DrawingDialog from "@plugins/pur/web/src/views/pur/DrawingDialog.vue";
import type { Drawing } from "@plugins/pur/web/src/api/pur";
import DrawingDownload from "@plugins/pur/web/src/views/pur/DrawingDownload.vue";
import ReportExecution from "../components/ReportExecution.vue";
import type { ApiResponse } from "@plugins/mes/web/src/api/mes";
import {
  getStockWarehouseOptions,
  getInventoryItemOptions,
  getInventoryLotOptions,
  type WarehouseOption,
} from "@plugins/mes/web/src/api/mesInventory";
defineOptions({ name: "MesOutsource" });
const props = defineProps<{ orders?: boolean }>();
type Supplier = { id: string; supplier_name: string };
type Ticket = {
  order_no: string;
  created_at: string;
  supplier_id: string;
  supplier_name_snapshot: string;
  unit_price: string;
  supply_key: keyof typeof supplyNames;
  agency_material_name?: string;
  agency_specification?: string;
  agency_unit?: string;
  agency_unit_price?: string;
  processing_amount: string;
  material_amount: string;
  total_amount: string;
  expected_on: string;
  material_name_snapshot?: string;
  material_quantity?: string;
  note?: string;
};
type Row = {
  id: string;
  org_id: string;
  version_no: number;
  number: string;
  product: string;
  drawing: string;
  revision?: string;
  operation: string;
  quantity: string;
  unit: string;
  good: string;
  is_whole: boolean;
  source: "stock" | "cutting" | "wip";
  inspect: boolean;
  paused: boolean;
  has_returned?: boolean;
  cancelled_at?: string;
  cancelled_by_name?: string;
  cancellation_reason?: string;
  sent_at?: string;
  returned_at?: string;
  reported_at?: string;
  status: string;
  ticket?: Ticket;
};
const endpoint = "/api/mes/outsourcing",
  router = useRouter();
const page = ref(1),
  size = ref(10),
  loading = ref(false),
  saving = ref(false);
const rows = ref<Row[]>([]),
  suppliers = ref<Supplier[]>([]);
const filters = () => ({
  word: "",
  supplier: "",
  kind: "",
  supply: "",
  stage: "",
  dates: [] as string[],
});
const query = reactive(filters()),
  applied = ref(filters());
const stages: Record<string, string> = {
  new: "待下单",
  cancelled: "已撤销",
  pending: "待发出",
  dispatched: "待发出",
  in_progress: "待回厂",
  returned: "已回厂待报工",
  reported: "已报工待结束",
  waiting_quality: "待检验",
  completed: "已完成",
  paused: "已暂停",
};
const supplyNames = {
  supplier: "包工包料",
  provided: "我方供料",
  agency: "代购材料",
};
const sourceNames = {
  stock: "从库存发料，发出时自动扣减未领部分",
  cutting: "使用前序采购下料，齐套后按原批次领料",
  wip: "交接前序在制品，不再扣减原料",
};
const rowKey = (r: Row) => r.ticket ? r.org_id + "/" + r.ticket.order_no : r.id;
const kind = (r: Row) => (r.is_whole ? "全工序" : "单工序");
const stage = (r: Row) =>
  r.paused
    ? "paused"
    : !r.ticket
      ? "new"
      : r.status === "dispatched"
        ? "pending"
        : r.has_returned
          ? r.reported_at
            ? "reported"
            : "returned"
          : r.status;
const drawing = ref<Row>();
const packagePath = (id: string) => endpoint + "/" + id + "/drawings";
async function loadFiles() {
  return (
    await http.request<ApiResponse<Drawing[]>>(
      "get",
      packagePath(drawing.value!.id) + "/files",
    )
  ).data;
}
function canReport(r: Row) {
  return (
    props.orders &&
    !!r.ticket &&
    !r.paused &&
    ["pending", "in_progress", "paused", "dispatched"].includes(r.status) &&
    hasPerms("mes:production_report:external")
  );
}
function actionLabel(r: Row) {
  if (r.status === "paused") return "恢复执行";
  if (stage(r) === "pending") return "登记发出";
  if (r.has_returned) return r.reported_at ? "继续报工" : "报工";
  return "回厂报工";
}
function late(r: Row) {
  return (
    !!r.ticket &&
    r.status !== "cancelled" &&
    !r.has_returned &&
    !(r.returned_at && r.status === "paused") &&
    !["completed", "waiting_quality"].includes(r.status) &&
    new Date(r.ticket.expected_on + "T23:59:59+08:00").getTime() < Date.now()
  );
}
function momentText(value?: string) {
  return value
    ? new Date(value).toLocaleString("zh-CN", {
        timeZone: "Asia/Shanghai",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : "";
}
function milestones(r: Row) {
  if (r.status === "cancelled") return [
    { label: "已下单", time: r.ticket?.created_at, done: true },
    { label: "已撤销", time: r.cancelled_at, done: true },
  ];
  const retry = ["pending", "dispatched"].includes(r.status) && !!r.sent_at;
  const finished = ["waiting_quality", "completed"].includes(r.status);
  const returned = !!r.returned_at || !!r.has_returned || finished;
  const sent = !!r.sent_at || returned;
  return [
    { label: "已下单", time: r.ticket?.created_at, done: !!r.ticket },
    {
      label: sent ? "已发出" : "待发出",
      time: r.sent_at,
      done: sent,
    },
    {
      label: returned ? "已回厂" : "待回厂",
      time: r.returned_at,
      done: returned,
    },
    {
      label: r.reported_at || finished ? "已报工" : "待报工",
      time: r.reported_at,
      done: !!r.reported_at || finished,
    },
    {
      label: retry
        ? "待重新发出"
        : r.status === "waiting_quality"
          ? "待检验"
          : r.status === "completed"
            ? "已完成"
            : "待完成",
      time: undefined,
      done: r.status === "completed",
    },
  ];
}
function goOrder(r: Row) {
  dialog.value = false;
  return router.push({
    path: "/pur/outsourcing-orders",
    state: { outsourceTaskId: r.id },
  });
}
function goQuality(r: Row) {
  dialog.value = false;
  return router.push({ path: "/mes/quality", query: { operation: r.id } });
}
const filtered = computed(() =>
  rows.value.filter((r) => {
    const f = applied.value,
      t = r.ticket;
    return (
      (props.orders ? !!t : r.status !== "cancelled") &&
      (!f.word ||
        [r.number, r.product, r.operation, r.drawing, t?.order_no]
          .join(" ")
          .toLowerCase()
          .includes(f.word.toLowerCase().trim())) &&
      (!f.kind || kind(r) === f.kind) &&
      (!f.supplier || t?.supplier_id === f.supplier) &&
      (!f.supply || t?.supply_key === f.supply) &&
      (!f.stage || stage(r) === f.stage) &&
      (!f.dates?.length ||
        (t && t.expected_on >= f.dates[0] && t.expected_on <= f.dates[1]))
    );
  }),
);
const visibleRows = computed(() =>
  filtered.value.slice((page.value - 1) * size.value, page.value * size.value),
);
const error = (e: unknown) =>
  ElMessage.error(getHttpErrorMessage(e, "委外操作失败"));
let request = 0;
async function load() {
  const current = ++request;
  loading.value = true;
  try {
    const { data } = await http.request<
      ApiResponse<{ items: Row[]; suppliers: Supplier[] }>
    >("get", endpoint);
    if (current !== request) return;
    rows.value = data.items;
    suppliers.value = data.suppliers;
    if (dialog.value && active.value?.ticket) {
      active.value = data.items.find(
        (r) => r.id === active.value?.id && r.ticket?.order_no === active.value?.ticket?.order_no,
      );
      if (!active.value) dialog.value = false;
    }
    page.value = Math.min(
      page.value,
      Math.ceil(filtered.value.length / size.value) || 1,
    );
    return data.items;
  } catch (e) {
    if (current === request) error(e);
  } finally {
    if (current === request) loading.value = false;
  }
}
function search(reset = false) {
  if (reset) Object.assign(query, filters());
  applied.value = { ...query };
  page.value = 1;
  void load();
}
let mounted = false;
async function activate() {
  if (mounted) return;
  mounted = true;
  const id = props.orders && router.options.history.state.outsourceTaskId;
  const items = await load();
  if (items && typeof id === "string") {
    const row = items.find((r) => r.id === id && r.ticket && r.status !== "cancelled");
    if (row) await open(row);
    else ElMessage.warning("未找到委外加工单，请核对查看权限");
  }
}
onMounted(activate);
onActivated(activate);
onDeactivated(() => {
  mounted = false;
  request++;
  dialog.value = execution.value = false;
  drawing.value = undefined;
});
const active = ref<Row>(),
  dialog = ref(false),
  execution = ref(false),
  taskId = ref("");
const defaults = () => ({
  supplier_id: "",
  supply_key: "supplier" as keyof typeof supplyNames,
  agency_material_name: "",
  agency_specification: "",
  agency_unit: "",
  agency_unit_price: undefined as number | undefined,
  agency_quantity: undefined as number | undefined,
  unit_price: undefined as number | undefined,
  expected_on: "",
  note: "",
  receipt_warehouse_id: "",
  issue_warehouse_id: "",
  material_item_id: "",
  material_lot_id: "",
  material_quantity: undefined as number | undefined,
});
const form = reactive(defaults());
const incoming = ref<WarehouseOption[]>([]),
  outgoing = ref<WarehouseOption[]>([]),
  items = ref<{ id: string; item_no: string; item_name: string }[]>([]),
  lots = ref<{ id: string; label: string }[]>([]);
const direct = computed(
  () => active.value?.source === "stock" && form.supply_key === "provided",
);
const agency = computed(() => form.supply_key === "agency");
// 数量按千分位、单价按分换算，分项四舍五入后合计。
function lineCents(quantity: number | string, price: number) {
  const units = BigInt(Number(quantity).toFixed(3).replace(".", ""));
  const cents = BigInt(price.toFixed(2).replace(".", ""));
  return (units * cents + BigInt(500)) / BigInt(1000);
}
function yuan(cents: bigint) {
  return cents.toString().padStart(3, "0").replace(/(..)$/, ".$1");
}
const preview = computed(() => {
  if (
    !active.value ||
    !form.unit_price ||
    !form.agency_quantity ||
    !form.agency_unit_price
  )
    return;
  const material = lineCents(form.agency_quantity, form.agency_unit_price);
  const processing = lineCents(active.value.quantity, form.unit_price);
  return {
    material: yuan(material),
    processing: yuan(processing),
    total: yuan(material + processing),
  };
});
async function materials(word = "") {
  try {
    items.value = (await getInventoryItemOptions(word)).data;
  } catch (e) {
    error(e);
  }
}
async function materialSelected(id: string) {
  lots.value = [];
  form.material_lot_id = "";
  try {
    const result = await getInventoryLotOptions(id);
    if (form.material_item_id === id) lots.value = result.data;
  } catch (e) {
    error(e);
  }
}
async function selectSupply() {
  if (!direct.value) return;
  try {
    outgoing.value = (await getStockWarehouseOptions("out", "issue")).data;
    await materials();
  } catch (e) {
    error(e);
  }
}
function canCancel(r: Row) {
  return props.orders && !!r.ticket && stage(r) === "pending" &&
    !r.sent_at && hasPerms("pur:order:manage");
}
async function cancelOrder(r: Row) {
  if (!canCancel(r) || !r.ticket || saving.value) return;
  const orderNo = r.ticket.order_no;
  const answer = await ElMessageBox.prompt(
    "确认撤销 " + orderNo + "（" + r.ticket.supplier_name_snapshot + "）？原单将保留，工序退回待下单，可在「委外加工」重新下单。",
    "撤销委外加工单",
    {
      inputType: "textarea",
      inputPlaceholder: "请填写撤销原因（必填，最多 500 字）",
      inputValidator: value => !!value?.trim() && value.trim().length <= 500 || "请填写 1 至 500 字的撤销原因",
      confirmButtonText: "确认撤销",
      confirmButtonClass: "el-button--danger",
      cancelButtonText: "取消",
      closeOnClickModal: false,
    },
  ).catch(() => null);
  if (!answer) return;
  saving.value = true;
  try {
    await http.request("post", endpoint + "/" + r.id + "/cancel", {
      data: { version_no: r.version_no, order_no: orderNo, reason: answer.value.trim() },
    });
    dialog.value = false;
    ElMessage.success("委外单已撤销，可在「委外加工」重新下单");
  } catch (e) {
    error(e);
  } finally {
    await load();
    saving.value = false;
  }
}
async function open(r: Row) {
  active.value = r;
  dialog.value = true;
  Object.assign(form, defaults(), {
    supply_key: r.source === "stock" ? "supplier" : "provided",
  });
  if (!r.ticket && r.is_whole) {
    try {
      incoming.value = (await getStockWarehouseOptions("in", "receipt")).data;
    } catch (e) {
      error(e);
    }
  }
}
async function save() {
  const r = active.value;
  if (!r || saving.value) return;
  if (
    agency.value &&
    (!form.agency_material_name.trim() ||
      !form.agency_specification.trim() ||
      !form.agency_unit.trim() ||
      !form.agency_quantity ||
      !form.agency_unit_price)
  )
    return ElMessage.warning("请补全代购材料名称、规格、单位、数量和单价");
  if (
    !form.supplier_id ||
    !form.unit_price ||
    !form.expected_on ||
    (r.is_whole && !form.receipt_warehouse_id) ||
    (direct.value &&
      (!form.issue_warehouse_id ||
        !form.material_item_id ||
        !form.material_quantity))
  )
    return ElMessage.warning(
      "请补全供应商、单价、回厂日期和所需的仓库及供料信息",
    );
  saving.value = true;
  try {
    const result = await http.request<ApiResponse<Row>>(
      "post",
      endpoint + "/" + r.id,
      {
        data: {
          version_no: r.version_no,
          supplier_id: form.supplier_id,
          supply_key: form.supply_key,
          unit_price: form.unit_price,
          expected_on: form.expected_on,
          note: form.note,
          receipt_warehouse_id: form.receipt_warehouse_id || null,
          ...(agency.value
            ? {
                agency_material_name: form.agency_material_name,
                agency_specification: form.agency_specification,
                agency_unit: form.agency_unit,
                material_quantity: form.agency_quantity,
                agency_unit_price: form.agency_unit_price,
              }
            : {}),
          ...(direct.value
            ? {
                material_item_id: form.material_item_id,
                material_quantity: form.material_quantity,
                issue_warehouse_id: form.issue_warehouse_id,
                material_lot_id: form.material_lot_id || null,
              }
            : {}),
        },
      },
    );
    ElMessage.success("已生成委外加工单");
    if (mounted) await goOrder(result.data);
  } catch (e) {
    error(e);
  } finally {
    saving.value = false;
  }
}
function report(r: Row) {
  if (!canReport(r)) return;
  taskId.value = r.id;
  execution.value = true;
}
</script>
<template>
  <div class="outsourcing">
    <el-card shadow="never">
      <template #header
        ><strong>{{ orders ? "委外加工单" : "委外加工" }}</strong></template
      >
      <el-form inline class="erp-query-form" @submit.prevent="search()">
        <el-form-item
          ><el-input
            v-model="query.word"
            clearable
            placeholder="工单、货品、图号、工序或委外单号"
            style="width: 265px"
            @keyup.enter.prevent="search()"
        /></el-form-item>
        <el-form-item
          ><el-select
            v-model="query.supplier"
            clearable
            filterable
            placeholder="全部供应商"
            style="width: 190px"
            ><el-option
              v-for="s in suppliers"
              :key="s.id"
              :label="s.supplier_name"
              :value="s.id" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-select
            v-model="query.kind"
            clearable
            placeholder="委外范围"
            style="width: 125px"
            ><el-option
              v-for="v in ['单工序', '全工序']"
              :key="v"
              :value="v" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-select
            v-model="query.supply"
            clearable
            placeholder="供料方式"
            style="width: 130px"
            ><el-option
              v-for="(v, k) in supplyNames"
              :key="k"
              :value="k"
              :label="v" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-select
            v-model="query.stage"
            clearable
            placeholder="全部状态"
            style="width: 160px"
            ><template v-for="(v, k) in stages" :key="k"
              ><el-option
                v-if="k !== 'dispatched' && (orders ? k !== 'new' : k !== 'cancelled')"
                :value="k"
                :label="v" /></template></el-select
        ></el-form-item>
        <el-form-item label="预计回厂"
          ><el-date-picker
            v-model="query.dates"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            style="width: 245px"
        /></el-form-item>
        <el-form-item
          ><el-button type="primary" @click="search()">查询</el-button
          ><el-button @click="search(true)">重置</el-button></el-form-item
        >
      </el-form>
      <el-table
        v-loading="loading"
        :data="visibleRows"
        :row-key="rowKey"
        empty-text="暂无匹配的委外任务"
      >
        <el-table-column
          v-if="orders"
          label="委外单号 / 下单日期"
          min-width="190"
        >
          <template #default="{ row: r }">
            <el-link type="primary" @click="open(r as Row)">{{
              r.ticket.order_no
            }}</el-link>
            <div>
              {{
                new Date(r.ticket.created_at).toLocaleDateString("zh-CN", {
                  timeZone: "Asia/Shanghai",
                })
              }}
            </div>
          </template>
        </el-table-column>
        <el-table-column label="工单 / 货品" min-width="175"
          ><template #default="{ row: r }"
            >{{ r.number }}<br />{{ r.product }}</template
          ></el-table-column
        >
        <el-table-column v-if="!orders" label="图号 / 版本" min-width="130"
          ><template #default="{ row: r }"
            >{{ r.drawing }} {{ r.revision }}</template
          ></el-table-column
        >
        <el-table-column label="工序 / 范围" min-width="135"
          ><template #default="{ row: r }"
            >{{ r.operation }}<br /><el-tag
              size="small"
              :type="r.is_whole ? 'warning' : 'primary'"
              >{{ kind(r as Row) }}</el-tag
            ></template
          ></el-table-column
        >
        <el-table-column
          :label="orders ? '合格 / 委外数量' : '委外数量'"
          width="135"
          ><template #default="{ row: r }"
            ><span v-if="orders">{{ +r.good }} / </span>{{ +r.quantity }}
            {{ r.unit }}</template
          ></el-table-column
        >
        <el-table-column label="供应商 / 供料方式" min-width="165"
          ><template #default="{ row: r }"
            >{{ r.ticket?.supplier_name_snapshot || "—" }}<br />{{
              r.ticket
                ? supplyNames[r.ticket.supply_key as keyof typeof supplyNames]
                : ""
            }}</template
          ></el-table-column
        >
        <el-table-column v-if="!orders" label="委外单号" min-width="185">
          <template #default="{ row: r }">
            <el-link
              v-if="r.ticket"
              type="primary"
              @click="goOrder(r as Row)"
              >{{ r.ticket.order_no }}</el-link
            >
            <span v-else>—</span>
          </template>
        </el-table-column>
        <el-table-column
          v-if="orders"
          label="材料费 / 加工费（元）"
          min-width="175"
          align="right"
        >
          <template #default="{ row: r }">
            <span v-if="r.ticket.supply_key === 'supplier'">包工包料</span>
            <span v-else
              >{{
                r.ticket.supply_key === "agency"
                  ? r.ticket.material_amount
                  : "—"
              }}
              / {{ r.ticket.processing_amount }}</span
            >
          </template>
        </el-table-column>
        <el-table-column
          v-if="orders"
          label="合计（元）"
          prop="ticket.total_amount"
          align="right"
          min-width="115"
        />
        <el-table-column label="预计回厂" width="145">
          <template #default="{ row: r }"
            ><span :class="{ late: late(r as Row) }"
              >{{ r.ticket?.expected_on || "—"
              }}{{ late(r as Row) ? " · 逾期" : "" }}</span
            ></template
          >
        </el-table-column>
        <el-table-column :label="orders ? '执行状态' : '委外进度'" width="150">
          <template #default="{ row: r }">
            <el-tag
              :type="
                r.status === 'completed'
                  ? 'success'
                  : late(r as Row) || stage(r as Row) === 'paused'
                    ? 'warning'
                    : 'primary'
              "
              >{{ stages[stage(r as Row)] || r.status }}</el-tag
            >
          </template>
        </el-table-column>
        <el-table-column label="操作" fixed="right" :width="orders ? 205 : 170">
          <template #default="{ row: r }">
            <template v-if="orders">
              <el-button link type="primary" @click="open(r as Row)"
                >详情</el-button
              >
              <el-button
                v-if="canReport(r as Row)"
                link
                type="success"
                @click="report(r as Row)"
                >{{ actionLabel(r as Row) }}</el-button
              >
              <el-button v-if="canCancel(r as Row)" link type="danger"
                :disabled="saving" @click="cancelOrder(r as Row)">撤销</el-button>
            </template>
            <template v-else>
              <el-button
                v-if="!r.ticket && hasPerms('pur:order:manage')"
                link
                type="primary"
                :disabled="r.paused"
                @click="open(r as Row)"
                >委外下单</el-button
              >
              <el-button
                v-if="r.ticket"
                link
                type="primary"
                @click="goOrder(r as Row)"
                >查看进度</el-button
              >
              <el-button link type="success" @click="drawing = r as Row"
                >图纸</el-button
              >
            </template>
          </template>
        </el-table-column>
      </el-table>
      <ListPagination
        v-model:current-page="page"
        v-model:page-size="size"
        :total="filtered.length"
      />
    </el-card>
    <DrawingDialog
      v-if="drawing"
      :key="drawing.id"
      :demand="{
        id: drawing.id,
        number: drawing.number,
        product: drawing.product,
        drawing: [drawing.drawing, drawing.revision]
          .filter(Boolean)
          .join(' / '),
      }"
      :load-files="loadFiles"
      :package-url="packagePath(drawing.id)"
      @closed="drawing = undefined"
    />
    <el-dialog
      v-model="dialog"
      :title="active?.ticket ? '委外加工单详情' : '委外下单'"
      width="min(700px,95vw)"
      destroy-on-close
      :close-on-click-modal="false"
    >
      <template v-if="active">
        <template v-if="active.ticket">
          <div class="progress-heading">
            <strong>执行进度</strong>
            <el-tag size="small">{{
              stages[stage(active)] || active.status
            }}</el-tag>
            <span v-if="late(active)" class="late">已逾期</span>
          </div>
          <ol class="milestones">
            <li
              v-for="point in milestones(active)"
              :key="point.label"
              :class="{ done: point.done }"
            >
              {{ point.label }}<small>{{ momentText(point.time) }}</small>
            </li>
          </ol>
        </template>
        <el-descriptions :column="2" border>
          <el-descriptions-item label="工单">{{
            active.number
          }}</el-descriptions-item
          ><el-descriptions-item label="货品">{{
            active.product
          }}</el-descriptions-item>
          <el-descriptions-item label="委外工序"
            >{{ active.operation }} · {{ kind(active) }}</el-descriptions-item
          ><el-descriptions-item label="委外数量"
            >{{ +active.quantity }} {{ active.unit }}</el-descriptions-item
          >
          <el-descriptions-item label="图号"
            >{{ active.drawing }} {{ active.revision }}</el-descriptions-item
          ><el-descriptions-item label="回厂检验">{{
            active.inspect ? "需检验" : "按工序配置"
          }}</el-descriptions-item>
          <template v-if="active.ticket">
            <template v-if="active.status === 'cancelled'">
              <el-descriptions-item label="撤销人">{{ active.cancelled_by_name || "—" }}</el-descriptions-item>
              <el-descriptions-item label="撤销时间">{{ new Date(active.cancelled_at!).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" }) }}</el-descriptions-item>
              <el-descriptions-item label="撤销原因" :span="2">{{ active.cancellation_reason }}</el-descriptions-item>
            </template>
            <el-descriptions-item label="委外单号" :span="2">{{
              active.ticket.order_no
            }}</el-descriptions-item>
            <el-descriptions-item label="供应商">{{
              active.ticket.supplier_name_snapshot
            }}</el-descriptions-item
            ><el-descriptions-item label="预计回厂">{{
              active.ticket.expected_on
            }}</el-descriptions-item>
            <el-descriptions-item label="供料方式" :span="2">
              {{ supplyNames[active.ticket.supply_key] }}
              <template v-if="active.ticket.supply_key === 'provided'">
                {{ sourceNames[active.source] }}
                {{ active.ticket.material_name_snapshot }}
                {{ active.ticket.material_quantity }}
              </template>
            </el-descriptions-item>
            <template v-if="active.ticket.supply_key === 'agency'">
              <el-descriptions-item label="材料名称">{{
                active.ticket.agency_material_name
              }}</el-descriptions-item>
              <el-descriptions-item label="规格">{{
                active.ticket.agency_specification
              }}</el-descriptions-item>
              <el-descriptions-item label="代购数量"
                >{{ active.ticket.material_quantity }}
                {{ active.ticket.agency_unit }}</el-descriptions-item
              >
              <el-descriptions-item label="材料单价"
                >¥{{ active.ticket.agency_unit_price }} /
                {{ active.ticket.agency_unit }}</el-descriptions-item
              >
              <el-descriptions-item label="材料费"
                >¥{{ active.ticket.material_amount }}</el-descriptions-item
              >
              <el-descriptions-item label="加工费"
                >¥{{ active.ticket.processing_amount }}</el-descriptions-item
              >
            </template>
            <el-descriptions-item
              :label="
                active.ticket.supply_key === 'supplier'
                  ? '综合单价'
                  : '加工单价'
              "
              >¥{{ active.ticket.unit_price }}</el-descriptions-item
            >
            <el-descriptions-item label="合计"
              ><strong
                >¥{{ active.ticket.total_amount }}</strong
              ></el-descriptions-item
            >
            <el-descriptions-item label="加工要求" :span="2">{{
              active.ticket.note || "—"
            }}</el-descriptions-item>
          </template>
        </el-descriptions>
        <el-form v-if="!active.ticket" label-width="115px" class="entry">
          <el-form-item label="供应商" required
            ><el-select v-model="form.supplier_id" filterable
              ><el-option
                v-for="s in suppliers"
                :key="s.id"
                :value="s.id"
                :label="s.supplier_name" /></el-select
          ></el-form-item>
          <el-form-item label="供料方式" required
            ><el-radio-group v-model="form.supply_key" @change="selectSupply"
              ><el-radio
                value="supplier"
                :disabled="active.source === 'cutting'"
                >包工包料</el-radio
              ><el-radio value="provided">我方供料</el-radio>
              <el-radio value="agency" :disabled="active.source === 'cutting'"
                >代购材料</el-radio
              ></el-radio-group
            >
            <el-alert
              v-if="form.supply_key === 'provided'"
              :title="sourceNames[active.source]"
              :closable="false"
              type="info"
          /></el-form-item>
          <template v-if="agency">
            <el-form-item
              ><el-alert
                type="info"
                :closable="false"
                title="供应商代购并直接收料，不经过我方原料仓。材料费与加工费分开计算。"
            /></el-form-item>
            <el-form-item label="材料名称" required
              ><el-input
                v-model="form.agency_material_name"
                maxlength="128"
                placeholder="例如 6061 铝合金"
            /></el-form-item>
            <el-form-item label="材料规格" required
              ><el-input
                v-model="form.agency_specification"
                maxlength="256"
                placeholder="例如 62 × 42 × 12 mm"
            /></el-form-item>
            <el-form-item label="代购数量" required
              ><el-input-number
                v-model="form.agency_quantity"
                :precision="3"
                :min="0.001"
                :max="999999999999999" />
              <el-input
                v-model="form.agency_unit"
                maxlength="32"
                style="margin-left: 12px; width: 155px"
                placeholder="单位，如 kg、块"
            /></el-form-item>
            <el-form-item label="材料单价（元）" required
              ><el-input-number
                v-model="form.agency_unit_price"
                :precision="2"
                :min="0.01"
                :max="999999999999999"
            /></el-form-item>
          </template>
          <template v-if="direct">
            <el-form-item label="原料" required
              ><el-select
                v-model="form.material_item_id"
                remote
                filterable
                :remote-method="materials"
                @change="materialSelected"
                ><el-option
                  v-for="i in items"
                  :key="i.id"
                  :value="i.id"
                  :label="i.item_no + ' · ' + i.item_name" /></el-select
            ></el-form-item>
            <el-form-item label="原料批次"
              ><el-select
                v-model="form.material_lot_id"
                clearable
                placeholder="按库存批次要求选择"
                ><el-option
                  v-for="i in lots"
                  :key="i.id"
                  :value="i.id"
                  :label="i.label" /></el-select
            ></el-form-item>
            <el-form-item label="发料仓库" required
              ><el-select v-model="form.issue_warehouse_id"
                ><el-option
                  v-for="i in outgoing.filter(
                    (i) => i.org_id === active?.org_id,
                  )"
                  :key="i.id"
                  :value="i.id"
                  :label="i.label" /></el-select
            ></el-form-item>
            <el-form-item label="供料总量" required
              ><el-input-number
                v-model="form.material_quantity"
                :precision="3"
                :min="0.001"
            /></el-form-item>
          </template>
          <el-form-item v-if="active.is_whole" label="成品入库仓" required
            ><el-select
              v-model="form.receipt_warehouse_id"
              placeholder="回厂检验合格后自动入库"
              ><el-option
                v-for="i in incoming.filter((i) => i.org_id === active?.org_id)"
                :key="i.id"
                :value="i.id"
                :label="i.label" /></el-select
          ></el-form-item>
          <el-form-item
            :label="
              form.supply_key === 'supplier'
                ? '综合单价（元）'
                : '加工单价（元）'
            "
            required
            ><el-input-number
              v-model="form.unit_price"
              :max="999999999999999"
              :min="0.01"
              :precision="2"
          /></el-form-item>
          <el-form-item v-if="agency && preview" label="费用合计">
            材料费 ¥{{ preview.material }} ＋ 加工费 ¥{{
              preview.processing
            }}
            ＝ <strong>¥{{ preview.total }}</strong>
          </el-form-item>
          <el-form-item label="预计回厂" required
            ><el-date-picker
              v-model="form.expected_on"
              value-format="YYYY-MM-DD"
          /></el-form-item>
          <el-form-item label="加工要求"
            ><el-input v-model="form.note" type="textarea" maxlength="500"
          /></el-form-item>
        </el-form>
        <div class="erp-form-actions">
          <el-button v-if="canCancel(active)" type="danger" plain
            :loading="saving" @click="cancelOrder(active)">撤销委外单</el-button>
          <DrawingDownload
            v-if="active.status !== 'cancelled'"
            :order="false"
            :id="active.id"
            :number="active.ticket?.order_no || active.number"
            :package-url="packagePath(active.id)"
          />
          <el-button
            v-if="!active.ticket"
            type="primary"
            :loading="saving"
            @click="save"
          >
            生成委外加工单
          </el-button>
          <el-button
            v-if="canReport(active)"
            type="primary"
            @click="report(active)"
            >{{ actionLabel(active) }}</el-button
          >
          <el-button
            v-if="
              orders &&
              active.status === 'waiting_quality' &&
              !active.paused &&
              hasPerms('mes:quality:list')
            "
            type="primary"
            @click="goQuality(active)"
            >处理待检单</el-button
          >
          <el-button @click="dialog = false">
            {{ active.ticket ? "关闭" : "取消" }}
          </el-button>
        </div>
      </template>
    </el-dialog>
    <ReportExecution
      v-if="orders"
      v-model="execution"
      :task-id="taskId"
      @changed="load"
    />
  </div>
</template>
<style scoped>
.entry {
  margin-top: 20px;
}
.late {
  color: var(--el-color-danger);
}
.progress-heading {
  display: flex;
  gap: 10px;
  align-items: center;
}
.milestones {
  padding: 0;
  margin: 18px 0 22px;
  display: grid;
  grid-template-columns: repeat(5, minmax(110px, 1fr));
  overflow-x: auto;
  list-style: none;
}
.milestones li {
  position: relative;
  text-align: center;
  color: var(--el-text-color-secondary);
}
.milestones li::before {
  content: "";
  display: block;
  margin: 4px auto 10px;
  width: 10px;
  height: 10px;
  background: var(--el-border-color);
  border-radius: 50%;
}
.milestones li:not(:first-child)::after {
  content: "";
  position: absolute;
  top: 8px;
  right: calc(50% + 8px);
  width: calc(100% - 16px);
  height: 2px;
  background: var(--el-border-color-lighter);
}
.milestones .done {
  color: var(--el-color-primary);
}
.milestones .done::before,
.milestones .done:not(:first-child)::after {
  background: var(--el-color-primary);
}
.milestones small {
  display: block;
  margin-top: 4px;
  color: var(--el-text-color-regular);
}
</style>
