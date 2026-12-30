<script setup lang="ts">
import {
  computed,
  onActivated,
  onDeactivated,
  onMounted,
  ref,
  watch,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import { hasPerms } from "@/utils/auth";
import ListPagination from "@/components/ListPagination/index.vue";
import {
  getDemands,
  getDemandItems,
  getOptions,
  perform,
  type Demand,
  type Line,
  type Batch,
  type Options,
} from "@plugins/pur/web/src/api/pur";
import DrawingDialog from "./DrawingDialog.vue";
import OrderSheet from "./OrderSheet.vue";

defineOptions({ name: "PurCutting" });
const props = defineProps<{ orders?: boolean }>();
const router = useRouter();
const busy = ref(false),
  submitting = ref(false),
  page = ref(1),
  size = ref(20);
const data = ref<Demand[]>([]),
  keyword = ref(String(useRoute().query.number || "")),
  supplierFilter = ref(""),
  arrivalRange = ref<[string, string] | null>(null),
  state = ref(""),
  kind = ref("");
const applied = ref({
  keyword: keyword.value,
  supplier: "",
  arrivalFrom: "",
  arrivalTo: "",
  state: "",
  kind: "",
});
const selected = ref<Demand[]>([]);
const canBuy = hasPerms("pur:order:manage"),
  canInspect = hasPerms("pur:order:inspect");
const dispositions: Record<string, string> = {
  exempt: "免检",
  accept: "合格",
  repurchase: "退货重购",
  replace: "退回补料",
  rework: "返工复检",
};
const label = (d: Demand) => (d.inspect ? "外采原料（半成品）" : "毛坯料");
const last = (d: Demand) => d.lines.at(-1);
const accepted = (d: Demand) =>
  +d.lines.reduce((n, l) => n + Number(l.accepted), 0).toFixed(3);
function status(d: Demand, line = last(d)) {
  if (line?.closed) return props.orders ? "已退货" : "待重购";
  if (line && Number(line.pending) > 0) return "待质检";
  if (line && Number(line.remaining) === 0) return "已入库";
  if (d.paused) return "已暂停";
  if (!line) return d.status === "in_progress" ? "待采购" : "待下料";
  if (line.receipts.some((r) => Number(r.accepted) < Number(r.quantity)))
    return "待补料或返工";
  return line.receipts.length ? "部分到货" : "待到货";
}
function purchasable(d: Demand) {
  return (
    canBuy &&
    !d.paused &&
    d.status === "in_progress" &&
    (!d.lines.length || !!last(d)?.closed)
  );
}
type Entry = { d: Demand; line?: Line };
type Display = Entry & {
  key: string;
  stage: string;
  entries: Entry[];
  amount?: string;
  received?: number;
  stored?: number;
  overdue?: boolean;
};
function overdue(line?: Line) {
  return (
    !!line &&
    !line.closed &&
    Number(line.remaining) > 0 &&
    new Date(line.expected_on + "T23:59:59+08:00").getTime() < Date.now()
  );
}
function summarize(entries: { d: Demand; line: Line }[]): Display {
  const { d, line } = entries[0];
  const states = entries.map((e) => status(e.d, e.line));
  const stored = states.filter((s) => s === "已入库").length;
  const returned = states.filter((s) => s === "已退货").length;
  const stage = states.every((s) => s === states[0])
    ? states[0]
    : states.includes("待质检")
      ? "待质检"
      : states.includes("待补料或返工")
        ? "待补料或返工"
        : returned
          ? "部分退货"
          : stored || states.includes("部分到货")
            ? "部分到货"
            : "部分暂停";
  const cents = entries.reduce(
    (sum, e) => sum + Math.round(Number(e.line.amount) * 100),
    0,
  );
  return {
    key: line.order_id,
    d,
    line,
    stage,
    entries,
    amount: (cents / 100).toFixed(2),
    stored,
    received: entries.filter(
      (e) => !e.line.closed && Number(e.line.remaining) === 0,
    ).length,
    overdue: entries.some((e) => overdue(e.line)),
  };
}
const rows = computed<Display[]>(() => {
  if (!props.orders) {
    const demands = new Map<string, Display>();
    for (const d of data.value) {
      const stage = status(d);
      const key = stage === "待下料" && d.cutting_operation_id ? d.cutting_operation_id : d.id;
      const line = last(d);
      const row = demands.get(key);
      if (row) row.entries.push({ d, line });
      else demands.set(key, { key, d, line, stage, entries: [{ d, line }] });
    }
    return [...demands.values()];
  }
  const groups = new Map<string, { d: Demand; line: Line }[]>();
  for (const d of data.value) {
    for (const line of d.lines) {
      const group = groups.get(line.order_id) ?? [];
      group.push({ d, line });
      groups.set(line.order_id, group);
    }
  }
  return Array.from(groups.values(), summarize);
});
const stages = computed(() =>
  Array.from(new Set(rows.value.map((r) => r.stage))),
);
const supplierNames = computed(() => {
  const names = new Set<string>();
  for (const { line } of rows.value) {
    if (line?.supplier) names.add(line.supplier);
  }
  return [...names].sort((a, b) => a.localeCompare(b, "zh-CN"));
});
const filtered = computed(() =>
  rows.value.filter(
    ({ entries, line, stage }) =>
      (!applied.value.state || stage === applied.value.state) &&
      (!applied.value.supplier || line?.supplier === applied.value.supplier) &&
      (!applied.value.arrivalFrom ||
        (line?.expected_on &&
          line.expected_on >= applied.value.arrivalFrom &&
          line.expected_on <= applied.value.arrivalTo)) &&
      entries.some(
        ({ d, line }) =>
          (!applied.value.kind || applied.value.kind === label(d)) &&
          [
            d.number,
            d.product,
            d.drawing,
            d.material,
            d.material_source,
            d.specification,
            line?.order_no,
            line?.item,
          ]
            .join(" ")
            .toLowerCase()
            .includes(applied.value.keyword.trim().toLowerCase()),
      ),
  ),
);
const visible = computed(() =>
  filtered.value.slice((page.value - 1) * size.value, page.value * size.value),
);
watch(size, () => (page.value = 1));
async function search() {
  if (busy.value) return;
  applied.value = {
    keyword: keyword.value,
    supplier: supplierFilter.value,
    arrivalFrom: arrivalRange.value?.[0] ?? "",
    arrivalTo: arrivalRange.value?.[1] ?? "",
    state: state.value,
    kind: kind.value,
  };
  page.value = 1;
  await refresh();
}
function resetFilters() {
  keyword.value = "";
  supplierFilter.value = "";
  arrivalRange.value = null;
  kind.value = "";
  state.value = "";
  return search();
}
const options = ref<Options>({ items: [], suppliers: [], warehouses: [] });
const current = ref<Demand>(),
  target = ref<Line>(),
  batch = ref<Batch>();
const dialog = ref(""),
  drawingDemand = ref<Demand>(),
  sheet = ref("");
const supplier = ref(""),
  expected = ref(""),
  note = ref(""),
  warehouse = ref(""),
  delivery = ref(""),
  quantity = ref(0),
  disposition = ref("accept");
const availableWarehouses = computed(() =>
  options.value.warehouses.filter((w) => w.org_id === current.value?.org_id),
);
const draft = ref<
  Array<{
    d: Demand;
    item_id: string;
    create: boolean;
    item_no: string;
    item_name: string;
    specification: string;
    price: number | undefined;
    items: Options["items"];
    qty: number;
  }>
>([]);
const canCreateItem = hasPerms("inventory_product:create");
const money = (n: number) => n.toFixed(2);
const creatingItems = computed(() => draft.value.some((v) => v.create));
function warn(error: unknown) {
  ElMessage.error(getHttpErrorMessage(error, "操作失败，请刷新后重试"));
}
async function refresh() {
  busy.value = true;
  try {
    data.value = (await getDemands()).data;
    selected.value = [];
    if (!visible.value.length) page.value = 1;
  } catch (e) {
    warn(e);
  } finally {
    busy.value = false;
  }
}
// 用路由历史状态传递单号，避免每张采购单创建一个新的缓存页签。
function openOrder(id: string) {
  if (props.orders) {
    sheet.value = id;
    return;
  }
  dialog.value = "";
  return router.push({ path: "/pur/orders", state: { purchaseOrderId: id } });
}
let active = false;
async function activate() {
  if (active) return;
  active = true;
  const id = props.orders && router.options.history.state.purchaseOrderId;
  await refresh();
  if (active && typeof id === "string") {
    if (rows.value.some((r) => r.key === id)) sheet.value = id;
    else ElMessage.warning("未找到采购单，请刷新或核对查看权限");
  }
}
onMounted(activate);
onActivated(activate);
onDeactivated(() => {
  active = false;
  sheet.value = dialog.value = "";
  drawingDemand.value = undefined;
});
async function run(path: string, body?: unknown) {
  if (submitting.value) return;
  submitting.value = true;
  try {
    const result = await perform(path, body);
    ElMessage.success(result.data ? "采购单已确认 " + result.data : "操作成功");
    dialog.value = "";
    await refresh();
    if (path === "orders" && result.data) {
      const sourceId = draft.value[0]?.d.id;
      const demand = data.value.find((d) => d.id === sourceId);
      const order = demand?.lines.find((line) => line.order_no === result.data);
      if (order) await openOrder(order.order_id);
      else
        ElMessage.warning("采购已成功，详情暂未加载，请在采购订单中刷新查看");
    }
  } catch (e) {
    warn(e);
  } finally {
    submitting.value = false;
  }
}
async function start(d: Demand) {
  try {
    await ElMessageBox.confirm(
      `开始后将冻结工单图纸与工序配置，确认开始 ${d.number} 的全部 ${d.material_count || 1} 项材料下料？`,
      "开始下料",
    );
  } catch {
    return;
  }
  await run("demands/" + d.id + "/start");
}
async function searchSupplier(q: string) {
  options.value.suppliers = (await getOptions(q)).data.suppliers;
}
async function searchItems(i: number, q?: string) {
  const entry = draft.value[i];
  const result = (await getDemandItems(entry.d.id, q)).data;
  entry.items = result.items;
  if (q === undefined) entry.item_id = result.matched_id ?? "";
}
async function create(ds: Demand[]) {
  if (!ds.length || ds.some((d) => d.org_id !== ds[0].org_id))
    return ElMessage.warning("请选择同一组织的下料需求");
  supplier.value = expected.value = note.value = "";
  draft.value = ds.map((d) => ({
    d,
    item_id: "",
    create: false,
    item_no: "",
    item_name: d.material || "",
    specification: d.specification || "",
    price: undefined,
    items: [],
    qty: +(Number(d.quantity) - accepted(d)).toFixed(3),
  }));
  try {
    options.value = (await getOptions()).data;
    for (const i of draft.value.keys()) await searchItems(i);
    dialog.value = "生成采购单";
  } catch (e) {
    warn(e);
  }
}
// 保留到货原始输入，避免数字组件在失焦时自动按上限截断。
const arrivalInput = ref("");
const arrivalError = computed(() => {
  const raw = arrivalInput.value.trim();
  if (!raw) return "请输入本次到货数量";
  if (!/^\d+(?:\.\d{0,3})?$/.test(raw) || Number(raw) < 0.001)
    return "请输入大于 0 的数量，最多保留 3 位小数";
  if (target.value && Number(raw) > Number(target.value.remaining))
    return `本次到货数量不能超过待收数量 ${target.value.remaining} ${current.value?.unit ?? ""}`;
  return "";
});
function adjustArrival(step: number) {
  const max = Number(target.value?.remaining);
  const next = Number(arrivalInput.value) + step;
  arrivalInput.value = Math.min(max, Math.max(0.001, next)).toFixed(3);
}
async function arrival(d: Demand, l: Line) {
  if (
    !props.orders ||
    !canBuy ||
    d.paused ||
    l.closed ||
    !(Number(l.remaining) > 0)
  )
    return;
  current.value = d;
  target.value = l;
  warehouse.value = delivery.value = "";
  arrivalInput.value = Number(l.remaining).toFixed(3);
  try {
    options.value = (await getOptions()).data;
    if (availableWarehouses.value.length === 1)
      warehouse.value = availableWarehouses.value[0].id;
    dialog.value = "到货登记";
  } catch (e) {
    warn(e);
  }
}
function inspect(d: Demand, r: Batch) {
  if (!props.orders || !canInspect || d.paused || r.accepted != null) return;
  current.value = d;
  batch.value = r;
  quantity.value = Number(r.quantity);
  disposition.value = "accept";
  note.value = "";
  dialog.value = "来料检验";
}
function submit() {
  if (dialog.value === "生成采购单") {
    if (draft.value.some((v) => v.create && v.item_name.trim().length > 128))
      return ElMessage.warning(
        "新建物料的名称不能超过 128 个字符，请核对材料名称",
      );
    if (
      !supplier.value ||
      !expected.value ||
      draft.value.some(
        (v) =>
          v.price == null ||
          (v.create ? !v.item_no.trim() || !v.item_name.trim() : !v.item_id),
      )
    )
      return ElMessage.warning("请补全供应商、日期、物料及单价");
    return run("orders", {
      supplier_id: supplier.value,
      expected_on: expected.value,
      note: note.value,
      lines: draft.value.map((v) => ({
        source_id: v.d.id,
        quantity: v.qty,
        unit_price: v.price,
        ...(v.create
          ? {
              new_item: {
                item_no: v.item_no,
                item_name: v.item_name,
                specification: v.specification || null,
              },
            }
          : { item_id: v.item_id }),
      })),
    });
  }
  if (!props.orders) return;
  const path = "demands/" + current.value?.id;
  if (dialog.value === "到货登记") {
    if (arrivalError.value) return ElMessage.warning(arrivalError.value);
    if (!warehouse.value || !delivery.value.trim())
      return ElMessage.warning("请填写仓库及送货批号");
    return run(path + "/receipts", {
      line_id: target.value?.id,
      warehouse_id: warehouse.value,
      delivery_no: delivery.value,
      quantity: Number(arrivalInput.value),
    });
  }
  return run(path + "/inspections", {
    receipt_id: batch.value?.id,
    accepted_quantity: quantity.value,
    disposition_key: disposition.value,
    note: note.value,
  });
}
</script>
<template>
  <div class="pur-purchase-desk">
    <el-card shadow="never">
      <template #header
        ><strong>{{ orders ? "采购订单" : "材料下料" }}</strong></template
      >
      <el-form inline class="erp-query-form" @submit.prevent="search">
        <el-form-item
          ><el-input
            v-model="keyword"
            clearable
            placeholder="工单、产品、图号、材料或采购单"
            style="width: 260px"
        /></el-form-item>
        <el-form-item>
          <el-select
            v-model="supplierFilter"
            clearable
            filterable
            placeholder="全部供应商"
            style="width: 200px"
          >
            <el-option
              v-for="name in supplierNames"
              :key="name"
              :label="name"
              :value="name"
            />
          </el-select>
        </el-form-item>
        <el-form-item
          ><el-select
            v-model="kind"
            clearable
            placeholder="下料类型"
            style="width: 180px"
            ><el-option
              v-for="k in ['外采原料（半成品）', '毛坯料']"
              :key="k"
              :value="k" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-select
            v-model="state"
            clearable
            placeholder="全部状态"
            style="width: 160px"
            ><el-option v-for="s in stages" :key="s" :value="s" /></el-select
        ></el-form-item>
        <el-form-item label="预计到货日期">
          <el-date-picker
            v-model="arrivalRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            range-separator="至"
            clearable
            style="width: 260px"
          />
        </el-form-item>
        <el-form-item
          ><el-button
            type="primary"
            data-list-query="search"
            native-type="submit"
            >查询</el-button
          >
          <el-button
            data-list-query="reset"
            native-type="button"
            :disabled="busy"
            @click="resetFilters"
          >
            重置
          </el-button>
          <el-button
            v-if="!orders && canBuy"
            type="success"
            data-action="success"
            :disabled="!selected.length"
            @click="create(selected)"
            >合并采购（{{ selected.length }}）</el-button
          ></el-form-item
        >
      </el-form>
      <el-table v-if="orders" v-loading="busy" :data="visible" row-key="key">
        <el-table-column label="采购单号" min-width="185">
          <template #default="{ row }"
            ><el-link type="primary" @click="openOrder(row.key)">{{
              row.line.order_no
            }}</el-link></template
          >
        </el-table-column>
        <el-table-column prop="line.supplier" label="供应商" min-width="155" />
        <el-table-column label="下单日期" width="120"
          ><template #default="{ row }">{{
            new Date(row.line.created_at).toLocaleDateString()
          }}</template></el-table-column
        >
        <el-table-column label="预计到货" min-width="150">
          <template #default="{ row }"
            ><span :class="{ late: row.overdue }"
              >{{ row.line.expected_on
              }}{{ row.overdue ? " · 逾期" : "" }}</span
            ></template
          >
        </el-table-column>
        <el-table-column
          label="订单金额（元）"
          prop="amount"
          align="right"
          min-width="135"
        />
        <el-table-column label="明细数" width="90" align="center"
          ><template #default="{ row }">{{
            row.entries.length
          }}</template></el-table-column
        >
        <el-table-column label="收齐 / 入库（条）" min-width="150">
          <template #default="{ row }"
            >收齐 {{ row.received }} · 入库 {{ row.stored }}</template
          >
        </el-table-column>
        <el-table-column label="状态" width="130"
          ><template #default="{ row }">
            <el-tag
              :type="
                row.stage === '已入库'
                  ? 'success'
                  : row.stage === '待质检'
                    ? 'warning'
                    : 'primary'
              "
              >{{ row.stage }}</el-tag
            >
          </template></el-table-column
        >
        <el-table-column label="操作" fixed="right" width="90" align="center">
          <template #default="{ row }">
            <el-button type="primary" link @click="openOrder(row.key)"
              >详情</el-button
            >
          </template>
        </el-table-column>
      </el-table>
      <el-table
        v-else
        v-loading="busy"
        :data="visible"
        row-key="key"
        @selection-change="selected = $event.map((v: Display) => v.d)"
      >
        <el-table-column
          v-if="canBuy"
          type="selection"
          :selectable="(r: Display) => purchasable(r.d)"
          width="42"
        />
        <el-table-column label="工单 / 产品" min-width="170"
          ><template #default="{ row }"
            >{{ row.d.number }}<br />{{ row.d.product }}
            <div v-if="row.d.material_count > 1"><small>已齐套 {{ row.d.completed_count }} / {{ row.d.material_count }} 项</small></div></template
          ></el-table-column
        >
        <el-table-column label="图号 / 版本" min-width="130"
          ><template #default="{ row }"
            ><el-link type="primary" @click="drawingDemand = row.d">{{
              row.d.drawing
            }}</el-link></template
          ></el-table-column
        >
        <el-table-column label="下料类型" min-width="160"
          ><template #default="{ row }"
            ><template v-if="row.entries.length > 1">{{ row.entries.length }} 项材料<br />按明细质检</template>
            <template v-else>{{ label(row.d) }}<br /><small>{{
              row.d.inspect ? "按批质检" : "免检"
            }}</small></template></template
          ></el-table-column
        >
        <el-table-column label="材料 / 规格" min-width="160"
          ><template #default="{ row }"
            ><div v-if="row.entries.length > 1" style="max-height: 150px; overflow: auto">
              <div v-for="{ d } in row.entries" :key="d.id">
                <small>{{ d.material_source }} · {{ d.inspect ? '需检' : '免检' }}</small>
                {{ d.material }} {{ d.specification }} × {{ Number(d.quantity) }} {{ d.unit }}
              </div>
            </div>
            <template v-else><div v-if="row.d.material_source"><small>{{ row.d.material_source }}</small></div>
            {{ row.line?.item || row.d.material || "—" }}<br />{{
              row.line?.specification || row.d.specification
            }}</template></template
          ></el-table-column
        >
        <el-table-column label="采购单号" min-width="182">
          <template #default="{ row }">
            <el-link
              v-if="row.line"
              type="primary"
              @click="openOrder(row.line.order_id)"
              >{{ row.line.order_no }}</el-link
            >
            <span v-else>—</span>
          </template>
        </el-table-column>
        <el-table-column prop="line.supplier" label="供应商" min-width="130" />
        <el-table-column label="已入库 / 数量" min-width="130"
          ><template #default="{ row }"
            ><span v-if="row.entries.length > 1">0 / {{ row.entries.length }} 项</span>
            <template v-else>{{ accepted(row.d) }} / {{ row.d.quantity }} {{ row.d.unit }}</template></template
          ></el-table-column
        >
        <el-table-column label="预计到货" min-width="120"
          ><template #default="{ row }"
            ><span :class="{ late: overdue(row.line) }">{{
              row.line?.expected_on || "—"
            }}</span></template
          ></el-table-column
        >
        <el-table-column label="状态" width="130" fixed="right"
          ><template #default="{ row }"
            ><el-tag
              :type="
                row.stage === '已入库'
                  ? 'success'
                  : row.stage === '待质检'
                    ? 'warning'
                    : 'primary'
              "
              >{{ row.stage }}</el-tag
            ></template
          ></el-table-column
        >
        <el-table-column label="操作" width="245" fixed="right"
          ><template #default="{ row }">
            <template v-if="!row.d.paused && canBuy">
              <el-button
                v-if="row.stage === '待下料'"
                link
                type="primary"
                @click="start(row.d)"
                >{{ row.d.material_count > 1 ? "整单下料" : "开始下料" }}</el-button
              >
              <el-button
                v-if="purchasable(row.d)"
                link
                type="primary"
                @click="create([row.d])"
                >生成采购单</el-button
              >
            </template>
            <el-button
              link
              type="primary"
              @click="
                current = row.d;
                dialog = '采购进度';
              "
              >采购进度</el-button
            >
            <el-button
              link
              type="primary"
              class="drawing-preview"
              @click="drawingDemand = row.d"
            >
              图纸
            </el-button>
          </template></el-table-column
        >
      </el-table>
      <ListPagination
        v-model:current-page="page"
        v-model:page-size="size"
        :total="filtered.length"
      />
    </el-card>
    <DrawingDialog
      v-if="drawingDemand"
      :key="drawingDemand.id"
      :demand="drawingDemand"
      @closed="drawingDemand = undefined"
    />
    <el-dialog
      :model-value="!!dialog"
      :title="dialog"
      width="min(850px,94vw)"
      destroy-on-close
      @close="dialog = ''"
    >
      <template v-if="dialog === '采购进度' && current">
        <p>
          {{ current.number }} · {{ current.product }} · <span v-if="current.material_source">{{ current.material_source }} · </span>{{ current.material }}
          {{ current.specification }} · 已入库 {{ accepted(current) }} /
          {{ current.quantity }}
        </p>
        <el-empty v-if="!current.lines.length" description="尚未生成采购单" />
        <section v-for="l in current.lines" :key="l.id">
          <el-divider /><el-link
            type="primary"
            @click="openOrder(l.order_id)"
            >{{ l.order_no }}</el-link
          >
          · {{ l.supplier }} · {{ l.item }} · 订购 {{ l.quantity }}
          <el-table :data="l.receipts" empty-text="尚未到货">
            <el-table-column prop="delivery_no" label="送货批号" />
            <el-table-column label="到货日期"
              ><template #default="{ row }">{{
                new Date(row.received_at).toLocaleDateString()
              }}</template></el-table-column
            >
            <el-table-column
              prop="quantity"
              label="到货"
              width="80"
            /><el-table-column prop="accepted" label="合格" width="80" />
            <el-table-column label="处置 / 说明"
              ><template #default="{ row }"
                >{{ dispositions[row.disposition] || "待检" }}
                {{ row.note }}</template
              ></el-table-column
            >
            <el-table-column prop="stock_no" label="入库单" min-width="140" />
          </el-table>
        </section>
      </template>
      <el-form v-if="dialog === '生成采购单'" label-width="100px">
        <el-form-item label="供应商" required
          ><el-select
            v-model="supplier"
            filterable
            remote
            :remote-method="searchSupplier"
            ><el-option
              v-for="s in options.suppliers"
              :key="s.id"
              :value="s.id"
              :label="s.supplier_name + ' · ' + s.supplier_no" /></el-select
        ></el-form-item>
        <el-form-item label="预计到货" required
          ><el-date-picker v-model="expected" value-format="YYYY-MM-DD"
        /></el-form-item>
        <section v-for="(v, i) in draft" :key="v.d.id">
          <el-divider />
          <p>
            {{ v.d.number }} · {{ v.d.product }} · {{ label(v.d) }} ·
            <span v-if="v.d.material_source">{{ v.d.material_source }} · </span>{{ v.d.material }} {{ v.d.specification }} · {{ v.qty }}
            {{ v.d.unit }}
          </p>
          <el-form-item label="采购物料" required>
            <el-select
              v-if="!v.create"
              v-model="v.item_id"
              filterable
              remote
              :remote-method="(q: string) => searchItems(i, q)"
              placeholder="输入名称或编号匹配同单位物料"
            >
              <el-option
                v-for="it in v.items"
                :key="it.id"
                :value="it.id"
                :label="
                  [it.item_no, it.item_name, it.specification]
                    .filter(Boolean)
                    .join(' · ')
                "
            /></el-select>
            <el-checkbox v-if="canCreateItem" v-model="v.create"
              >确认采购时新建物料档案</el-checkbox
            >
            <small v-if="!v.item_id && !v.create">
              {{
                canCreateItem
                  ? "未自动选中物料，请搜索已有档案或勾选新建。"
                  : "请选择已有物料，如需新建请联系有建档权限的人员。"
              }}
            </small>
          </el-form-item>
          <template v-if="v.create">
            <el-form-item label="物料编号"
              ><el-input v-model="v.item_no" maxlength="64"
            /></el-form-item>
            <el-form-item label="物料名称"
              ><el-input v-model="v.item_name" maxlength="128"
            /></el-form-item>
            <el-form-item label="规格型号"
              ><el-input v-model="v.specification" maxlength="128"
            /></el-form-item>
          </template>
          <el-form-item label="采购单价" required
            ><el-input-number
              v-model="v.price"
              :min="0"
              :precision="2"
              :controls="false"
            />　金额 {{ money(v.qty * (v.price || 0)) }} 元</el-form-item
          >
        </section>
        <el-form-item label="采购备注"
          ><el-input v-model="note" maxlength="500"
        /></el-form-item>
      </el-form>
      <el-form
        v-if="dialog === '到货登记' && current && target"
        label-width="110px"
      >
        <p>
          {{ current.number }} · {{ target.item }} · 待收 {{ target.remaining }}
          {{ current.unit }} ·
          {{
            current.inspect
              ? "到货后等待质检，合格部分自动入库"
              : "免检，确认后直接入库"
          }}
        </p>
        <el-form-item label="入库仓库"
          ><el-select
            v-model="warehouse"
            no-data-text="请核对原料仓配置及库存权限"
            ><el-option
              v-for="s in availableWarehouses"
              :key="s.id"
              :label="s.label"
              :value="s.id" /></el-select
        ></el-form-item>
        <el-form-item label="送货批号"
          ><el-input v-model="delivery" maxlength="128"
        /></el-form-item>
        <el-form-item label="本次到货数量" :error="arrivalError">
          <el-input
            v-model="arrivalInput"
            inputmode="decimal"
            class="arrival-input"
            :aria-invalid="!!arrivalError"
          >
            <template #prepend>
              <el-button
                aria-label="减少到货数量"
                :disabled="!!arrivalError || Number(arrivalInput) <= 0.001"
                @click="adjustArrival(-1)"
                >−</el-button
              >
            </template>
            <template #append>
              <el-button
                aria-label="增加到货数量"
                :disabled="
                  !!arrivalError ||
                  Number(arrivalInput) >= Number(target.remaining)
                "
                @click="adjustArrival(1)"
                >+</el-button
              >
            </template>
          </el-input>
          <span class="arrival-limit"
            >最多可收 {{ target.remaining }} {{ current.unit }}</span
          >
        </el-form-item>
      </el-form>
      <el-form v-if="dialog === '来料检验' && batch" label-width="100px">
        <p>
          {{ current?.number }} · {{ current?.product }} · 送货批号
          {{ batch.delivery_no }} · 本批 {{ batch.quantity }}
        </p>
        <el-form-item label="验收处置"
          ><el-radio-group
            v-model="disposition"
            @change="
              quantity = disposition === 'accept' ? Number(batch?.quantity) : 0
            "
            ><el-radio-button
              v-for="k in ['accept', 'repurchase', 'replace', 'rework']"
              :key="k"
              :value="k"
              >{{ dispositions[k] }}</el-radio-button
            ></el-radio-group
          ></el-form-item
        >
        <el-form-item label="合格入库"
          ><el-input-number
            v-model="quantity"
            :min="0"
            :max="+batch.quantity"
            :precision="3"
            :disabled="['accept', 'repurchase'].includes(disposition)"
          />　退回
          {{ +(Number(batch.quantity) - quantity).toFixed(3) }}</el-form-item
        >
        <el-form-item label="检验说明"
          ><el-input
            v-model="note"
            type="textarea"
            maxlength="500"
            placeholder="不合格时必填"
        /></el-form-item>
      </el-form>
      <div
        v-if="['生成采购单', '到货登记', '来料检验'].includes(dialog)"
        class="erp-form-actions"
      >
        <el-button @click="dialog = ''">取消</el-button
        ><el-button
          type="primary"
          :loading="submitting"
          :disabled="dialog === '到货登记' && !!arrivalError"
          @click="submit"
          >{{
            dialog === "生成采购单"
              ? creatingItems
                ? "确认采购并建档"
                : "确认采购"
              : dialog === "来料检验"
                ? "确认检验并入库"
                : "确认到货"
          }}</el-button
        >
      </div>
    </el-dialog>
    <OrderSheet
      v-if="orders && sheet"
      :id="sheet"
      :demands="data"
      :status="status"
      :dispositions="dispositions"
      :can-buy="canBuy"
      :can-inspect="canInspect"
      @arrival="arrival"
      @inspect="inspect"
      @drawing="drawingDemand = $event"
      @close="sheet = ''"
    />
  </div>
</template>
<style scoped>
.arrival-input {
  width: 190px;
}
.arrival-input :deep(.el-input__inner) {
  text-align: center;
}
.arrival-limit {
  margin-left: 12px;
  color: var(--el-text-color-secondary);
}
.el-button.drawing-preview.is-link {
  --action-ink: #7042b6;
  --action-soft: color-mix(in srgb, var(--action-ink) 9%, var(--el-bg-color));
  --action-hover-soft: color-mix(
    in srgb,
    var(--action-ink) 16%,
    var(--el-bg-color)
  );
  --action-border: color-mix(
    in srgb,
    var(--action-ink) 38%,
    var(--el-bg-color)
  );
}
.dark .el-button.drawing-preview.is-link {
  --action-ink: #c9aaff;
}
.late {
  color: var(--el-color-danger);
}
small {
  color: var(--el-text-color-secondary);
}
p {
  margin: 0 0 16px;
}
</style>
