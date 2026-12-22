<script setup lang="ts">
import { computed, ref } from "vue";
import ActionButton from "@/components/ActionButton/index.vue";
import DrawingDownload from "./DrawingDownload.vue";
import type { Demand, Line, Batch } from "@plugins/pur/web/src/api/pur";
const props = defineProps<{
  id: string;
  demands: Demand[];
  canBuy: boolean;
  canInspect: boolean;
  status: (d: Demand, line: Line) => string;
  dispositions: Record<string, string>;
}>();
defineEmits<{
  close: [];
  arrival: [d: Demand, line: Line];
  inspect: [d: Demand, batch: Batch];
  drawing: [d: Demand];
}>();
const rows = computed(() =>
  props.demands.flatMap((d) =>
    d.lines.filter((l) => l.order_id === props.id).map((l) => ({ d, l })),
  ),
);
const receipts = computed(() =>
  rows.value
    .flatMap(({ d, l }) => l.receipts.map((batch) => ({ d, l, batch })))
    .sort(
      (a, b) =>
        Number(a.batch.accepted != null) - Number(b.batch.accepted != null),
    ),
);
const head = computed(() => rows.value[0]?.l);
const columns = [
  "来源工单",
  "图号 / 版本",
  "采购物料",
  "材质",
  "下料规格",
  "数量",
  "单位",
  "单价（元）",
  "金额（元）",
];
const details = computed(() =>
  rows.value.map(({ d, l }) => [
    d.number,
    d.drawing,
    l.item,
    d.material,
    d.specification || l.specification,
    Number(l.quantity),
    d.unit,
    Number(l.unit_price),
    Number(l.amount),
  ]),
);
const total = computed(() =>
  (
    rows.value.reduce(
      (s, row) => s + Math.round(Number(row.l.amount) * 100),
      0,
    ) / 100
  ).toFixed(2),
);
const printing = ref<HTMLElement>();
function print() {
  const frame = document.createElement("iframe");
  frame.style.display = "none";
  document.body.appendChild(frame);
  const doc = frame.contentDocument!;
  const style = doc.createElement("style");
  style.textContent =
    "body{font:14px sans-serif}h2{text-align:center}table{width:100%;border-collapse:collapse}td,th{padding:6px;border:1px solid #555;overflow-wrap:anywhere}tr{break-inside:avoid}";
  doc.head.appendChild(style);
  doc.body.appendChild(printing.value!.cloneNode(true));
  frame.contentWindow!.onafterprint = () => frame.remove();
  frame.contentWindow!.print();
}
async function excel() {
  const XLSX = await import("xlsx");
  const book = XLSX.utils.book_new();
  const h = head.value;
  const sheet = XLSX.utils.aoa_to_sheet([
    ["采购订单", h.order_no],
    ["供应商", h.supplier, "预计到货", h.expected_on],
    columns,
    ...details.value,
    ["合计（元）", +total.value],
    ["备注", h.note],
  ]);
  sheet["!cols"] = columns.map((_, i) => ({ wch: i < 5 ? 24 : 14 }));
  XLSX.utils.book_append_sheet(book, sheet, "采购单");
  XLSX.writeFile(book, h.order_no + ".xlsx");
}
</script>
<template>
  <el-dialog
    model-value
    title="采购单详情"
    width="min(1240px,96vw)"
    top="5vh"
    @close="$emit('close')"
  >
    <el-empty v-if="!head" description="未找到采购明细" />
    <template v-else>
      <div class="summary">
        <strong>{{ head.order_no }}</strong
        ><span>{{ head.supplier }}</span>
        <span
          >下单日期　{{ new Date(head.created_at).toLocaleDateString() }}</span
        >
        <span>预计到货　{{ head.expected_on }}</span>
        <strong>合计 ¥{{ total }}</strong>
      </div>
      <p v-if="head.note">备注　{{ head.note }}</p>
      <h3>采购明细（{{ rows.length }}）</h3>
      <el-table :data="rows" row-key="l.id" max-height="340">
        <el-table-column label="工单 / 产品" min-width="150">
          <template #default="{ row }"
            >{{ row.d.number }}<br />{{ row.d.product }}</template
          >
        </el-table-column>
        <el-table-column label="图号 / 版本" min-width="125">
          <template #default="{ row }"
            ><el-link type="primary" @click="$emit('drawing', row.d)">{{
              row.d.drawing || "查看图纸"
            }}</el-link></template
          >
        </el-table-column>
        <el-table-column label="物料 / 材质 / 规格" min-width="165">
          <template #default="{ row }"
            >{{ row.l.item }}<br />{{
              [row.d.material, row.d.specification || row.l.specification]
                .filter(Boolean)
                .join(" · ")
            }}</template
          >
        </el-table-column>
        <el-table-column
          label="单价 / 金额（元）"
          min-width="138"
          align="right"
        >
          <template #default="{ row }"
            >{{ Number(row.l.unit_price).toFixed(2) }} /
            {{ Number(row.l.amount).toFixed(2) }}</template
          >
        </el-table-column>
        <el-table-column label="订购数量" min-width="110">
          <template #default="{ row }"
            >{{ row.l.quantity }} {{ row.d.unit }}</template
          >
        </el-table-column>
        <el-table-column label="待收 / 待检 / 已入库" min-width="155">
          <template #default="{ row }"
            >{{ row.l.remaining }} / {{ row.l.pending }} /
            {{ row.l.accepted }}</template
          >
        </el-table-column>
        <el-table-column label="状态" min-width="120">
          <template #default="{ row }">{{ status(row.d, row.l) }}</template>
        </el-table-column>
        <el-table-column v-if="canBuy" label="操作" fixed="right" width="105">
          <template #default="{ row }">
            <el-button
              v-if="
                !row.d.paused && !row.l.closed && Number(row.l.remaining) > 0
              "
              type="primary"
              link
              @click="$emit('arrival', row.d, row.l)"
              >到货登记</el-button
            >
            <span v-else>—</span>
          </template>
        </el-table-column>
      </el-table>
      <h3>到货与质检（{{ receipts.length }}）</h3>
      <el-table
        :data="receipts"
        row-key="batch.id"
        max-height="280"
        empty-text="暂无到货记录"
      >
        <el-table-column label="工单 / 物料" min-width="160">
          <template #default="{ row }"
            >{{ row.d.number }}<br />{{ row.l.item }}</template
          >
        </el-table-column>
        <el-table-column
          prop="batch.delivery_no"
          label="送货批号"
          min-width="140"
        />
        <el-table-column label="到货日期" width="120">
          <template #default="{ row }">{{
            new Date(row.batch.received_at).toLocaleDateString()
          }}</template>
        </el-table-column>
        <el-table-column label="到货 / 合格" min-width="128">
          <template #default="{ row }"
            >{{ row.batch.quantity }} / {{ row.batch.accepted ?? "—" }}
            {{ row.d.unit }}</template
          >
        </el-table-column>
        <el-table-column label="处置 / 说明" min-width="150">
          <template #default="{ row }"
            >{{ dispositions[row.batch.disposition] || "待质检" }}
            {{ row.batch.note }}</template
          >
        </el-table-column>
        <el-table-column prop="batch.stock_no" label="入库单" min-width="150" />
        <el-table-column
          v-if="canInspect"
          label="操作"
          fixed="right"
          width="105"
        >
          <template #default="{ row }">
            <el-button
              v-if="
                row.batch.accepted == null && !row.d.paused && !row.l.closed
              "
              type="primary"
              link
              @click="$emit('inspect', row.d, row.batch)"
              >来料检验</el-button
            >
            <span v-else>—</span>
          </template>
        </el-table-column>
      </el-table>
      <div hidden>
        <article ref="printing">
          <h2>采购订单</h2>
          <p>
            采购单号　{{ head.order_no }}　　 下单日期　{{
              new Date(head.created_at).toLocaleDateString()
            }}
          </p>
          <p>
            供应商　{{ head.supplier }}　　 预计到货　{{ head.expected_on }}
          </p>
          <table>
            <thead>
              <tr>
                <th v-for="col in columns" :key="col">{{ col }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, i) in details" :key="i">
                <td v-for="(value, j) in row" :key="j">{{ value }}</td>
              </tr>
            </tbody>
          </table>
          <p>合计金额　{{ total }} 元</p>
          <p v-if="head.note">备注　{{ head.note }}</p>
        </article>
      </div>
      <div class="erp-form-actions">
        <DrawingDownload
          v-if="head"
          :order="true"
          :id="id"
          :number="head.order_no"
        >
          下载全部图纸
        </DrawingDownload>
        <ActionButton intent="download" @click="excel">导出 Excel</ActionButton>
        <el-button type="primary" @click="print">打印 / 存为 PDF</el-button>
      </div>
    </template>
  </el-dialog>
</template>
<style scoped>
.summary {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px 24px;
  padding: 16px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
}
.summary strong:last-child {
  margin-left: auto;
  color: var(--el-color-primary);
}
h3 {
  margin: 20px 0 10px;
  font-size: 15px;
}
p {
  margin: 16px 0;
}
</style>
