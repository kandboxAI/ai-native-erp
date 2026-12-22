<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage } from "element-plus";
import { Download, Printer } from "@element-plus/icons-vue";
import { fields } from "./party";
import templateUrl from "./template.xls?url";
import { renderStatement } from "./excel";
import ActionButton from "@/components/ActionButton/index.vue";
import type { Bill } from "@plugins/pur/web/src/api/pur";
const props = defineProps<{ bill: Bill; manage: boolean; busy: boolean }>();
const canChange = computed(
  () => props.manage && props.bill.status === "待供应商确认",
);
defineEmits<{ close: []; change: [action: "confirm" | "void"] }>();
const paper = ref<HTMLElement>();
const columns = [
  "序号",
  "交货日期",
  "送货单号",
  "采购单号",
  "生产单号",
  "图号",
  "数量",
  "单位",
  "单价",
  "金额",
  "备注",
];
const rows = computed(() =>
  props.bill.lines.map((r, i) => [
    i + 1,
    r.delivery_on,
    r.delivery_no_snapshot || "",
    r.order_no_snapshot,
    r.work_order_no_snapshot,
    r.drawing_snapshot,
    r.quantity,
    r.unit_snapshot,
    r.unit_price,
    r.amount,
    r.description_snapshot,
  ]),
);
const title = computed(
  () =>
    props.bill.start_on +
    " 至 " +
    props.bill.end_on +
    " 供应商对账单" +
    (props.bill.status === "已作废" ? "（已作废）" : ""),
);
const upper = computed(() => {
  const digits = "零壹贰叁肆伍陆柒捌玖";
  const [whole, frac] = props.bill.total.split(".");
  let out = "",
    zero = false;
  for (let i = 0; i < whole.length; i++) {
    const power = whole.length - i - 1,
      n = Number(whole[i]);
    if (n) {
      if (zero && out) out += "零";
      out += digits[n] + ["", "拾", "佰", "仟"][power % 4];
      zero = false;
    } else zero = true;
    if (
      power > 0 &&
      power % 4 === 0 &&
      Number(whole.slice(Math.max(i - 3, 0), i + 1))
    )
      out += ["", "万", "亿", "兆"][power / 4];
  }
  const j = Number(frac[0]),
    f = Number(frac[1]);
  return (
    (out || "零") +
    "元" +
    (j ? digits[j] + "角" : f && out ? "零" : "") +
    (f ? digits[f] + "分" : j ? "" : "整")
  );
});
function print() {
  const frame = document.createElement("iframe");
  frame.style.display = "none";
  document.body.appendChild(frame);
  const doc = frame.contentDocument!;
  const style = doc.createElement("style");
  style.textContent =
    "@page{size:A4 landscape;margin:10mm} body{font:12px sans-serif}h2{text-align:center}table{border-collapse:collapse;width:100%;table-layout:fixed}td,th{border:1px solid #333;padding:5px;overflow-wrap:anywhere}tr{break-inside:avoid}input{border:none;width:95%}";
  doc.head.appendChild(style);
  const copy = paper.value!.cloneNode(true) as HTMLElement;
  doc.body.appendChild(copy);
  frame.contentWindow!.onafterprint = () => frame.remove();
  frame.contentWindow!.print();
}
const exporting = ref(false);
async function excel() {
  exporting.value = true;
  try {
    const response = await fetch(templateUrl);
    if (!response.ok) throw Error("无法加载对账模板");
    const bytes = await renderStatement(
      await response.arrayBuffer(),
      props.bill,
      upper.value,
    );
    const url = URL.createObjectURL(
      new Blob([bytes], { type: "application/vnd.ms-excel" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = props.bill.statement_no + ".xls";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : "对账单导出失败");
  } finally {
    exporting.value = false;
  }
}
</script>
<template>
  <el-dialog
    model-value
    width="min(1180px,96vw)"
    title="对账单详情"
    @close="$emit('close')"
  >
    <div class="scroll">
      <div ref="paper" class="sheet">
        <h2>{{ title }}</h2>
        <table>
          <tbody>
            <tr>
              <td>供货商　{{ bill.supplier }}</td>
              <td>购货商　{{ bill.buyer }}</td>
            </tr>
            <tr v-for="[key, name] in fields.slice(1)" :key="key">
              <td>{{ name }}　{{ bill.seller_profile?.[key] }}</td>
              <td>{{ name }}　{{ bill.buyer_profile?.[key] }}</td>
            </tr>
            <tr>
              <td>对账单号　{{ bill.statement_no }}</td>
              <td>对账日期　{{ bill.statement_on }}</td>
            </tr>
          </tbody>
        </table>
        <table>
          <thead>
            <tr>
              <th v-for="c in columns" :key="c">{{ c }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(line, i) in rows" :key="i">
              <td v-for="(cell, j) in line" :key="j">{{ cell }}</td>
            </tr>
            <tr>
              <td colspan="8">合计金额人民币（大写）　{{ upper }}</td>
              <td colspan="3">总计　¥{{ bill.total }}</td>
            </tr>
            <tr>
              <td colspan="3">制单人　{{ bill.maker }}</td>
              <td colspan="4">供货方确认（签章）</td>
              <td colspan="4">购货方确认（签章）</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    <p>
      状态　{{ bill.status }}　<span v-if="bill.legacy"
        >历史单据未保存抬头明细，导出仅包含双方名称。</span
      ><span v-else-if="!bill.buyer_profile">无权查看或导出本单抬头资料。</span>
    </p>
    <div class="erp-form-actions">
      <div class="erp-form-actions__primary">
        <el-button @click="$emit('close')">关闭</el-button>
        <template v-if="bill.legacy || bill.buyer_profile">
          <ActionButton
            intent="download"
            :icon="Download"
            :loading="exporting"
            @click="excel"
          >
            导出 Excel
          </ActionButton>
          <el-button type="success" plain :icon="Printer" @click="print">
            打印
          </el-button>
        </template>
        <template v-if="canChange">
          <el-button
            type="danger"
            plain
            :disabled="busy"
            @click="$emit('change', 'void')"
          >
            作废
          </el-button>
          <el-button
            type="primary"
            :disabled="busy"
            @click="$emit('change', 'confirm')"
          >
            确认对账
          </el-button>
        </template>
      </div>
    </div>
  </el-dialog>
</template>
<style scoped>
.scroll {
  overflow: auto;
}
.sheet {
  min-width: 960px;
}
.sheet h2 {
  text-align: center;
  margin: 0 0 20px;
}
.sheet table {
  border-collapse: collapse;
  width: 100%;
  table-layout: fixed;
  margin-bottom: 12px;
}
.sheet td,
.sheet th {
  padding: 7px;
  border: 1px solid var(--el-border-color);
  overflow-wrap: anywhere;
}
.sheet th {
  background: var(--el-fill-color-light);
}
.sheet th:first-child {
  width: 48px;
}
.sheet th:nth-child(4) {
  width: 145px;
}
</style>
