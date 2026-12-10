<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import {
  allocateFeePayment,
  getPaymentAllocationPlan,
  reverseFeeAllocation,
  type FeeAllocationPlan,
  type FeeAllocatableLine,
} from "@plugins/edu/web/src/api/educationFee";

/** 已登记收款的费用分配与分配更正。 */
defineOptions({ name: "AllocationDialog" });

const emit = defineEmits<{ (e: "done"): void }>();

const visible = ref(false);
const loading = ref(false);
const submittingId = ref("");
const row = ref<Record<string, any>>({});
const plan = ref<FeeAllocationPlan | null>(null);
let requestVersion = 0;
/** 明细行 → 本次核销金额（key 为 `bill_line_id`） */
const amounts = reactive<Record<string, number>>({});

const unallocated = computed(() =>
  Math.max(0, Number(plan.value?.unallocated_amount ?? 0)),
);
const lines = computed<FeeAllocatableLine[]>(
  () => plan.value?.allocatable_lines || [],
);
const allocations = computed(() => plan.value?.allocations || []);
const activeAllocations = computed(() =>
  allocations.value.filter((item) => !item.reversed_at),
);

/** 合计已勾选的核销金额 */
const pickedTotal = computed(
  () =>
    Math.round(
      lines.value.reduce(
        (sum, line) => sum + (Number(amounts[line.bill_line_id]) || 0),
        0,
      ) * 100,
    ) / 100,
);
const overLimit = computed(() => pickedTotal.value > unallocated.value + 1e-6);
const canSubmit = computed(
  () =>
    !loading.value &&
    !submittingId.value &&
    pickedTotal.value > 0 &&
    !overLimit.value,
);

/** 表格插槽的 `row` 是 Element Plus 的 `DefaultRow`，这里收窄回明细类型。 */
const asLine = (row: unknown) => row as FeeAllocatableLine;

/** 单行上限：不能超过「该明细未结金额」，也不能让累计超过收款未核销余额 */
function lineMax(line: FeeAllocatableLine) {
  const outstanding = Number(line.outstanding_amount ?? 0);
  const rest = Math.max(
    0,
    Math.round(
      (unallocated.value -
        (pickedTotal.value - (Number(amounts[line.bill_line_id]) || 0))) *
        100,
    ) / 100,
  );
  return Math.max(0, Math.min(outstanding, rest));
}

async function loadPlan(paymentId: string) {
  const version = ++requestVersion;
  loading.value = true;
  try {
    const { data } = await getPaymentAllocationPlan(paymentId);
    if (version !== requestVersion) return;
    plan.value = data;
    Object.keys(amounts).forEach((key) => delete amounts[key]);
    // 默认把余额摊到最靠前的未结明细上（按应缴日期排序，与自动核销口径一致）
    let rest = Number(data.unallocated_amount ?? 0);
    for (const line of data.allocatable_lines || []) {
      const take = Math.min(Number(line.outstanding_amount ?? 0), rest);
      if (take > 0) amounts[line.bill_line_id] = Math.round(take * 100) / 100;
      rest = Math.round((rest - take) * 100) / 100;
      if (rest <= 0) break;
    }
  } catch (error) {
    if (version !== requestVersion) return;
    plan.value = null;
    message(getHttpErrorMessage(error, "分配信息加载失败"), { type: "error" });
  } finally {
    if (version === requestVersion) loading.value = false;
  }
}

async function open(paymentRow: Record<string, any>) {
  row.value = { ...paymentRow };
  plan.value = null;
  visible.value = true;
  await loadPlan(String(paymentRow.id));
}

async function submit() {
  if (!canSubmit.value) return;
  const items = lines.value
    .map((line) => ({
      bill_line_id: line.bill_line_id,
      amount: Number(amounts[line.bill_line_id]) || 0,
    }))
    .filter((item) => item.amount > 0);
  if (!items.length) {
    message("请至少填写一项分配金额", { type: "warning" });
    return;
  }
  submittingId.value = "submit";
  try {
    const { data } = await allocateFeePayment(String(row.value.id), items);
    plan.value = data;
    Object.keys(amounts).forEach((key) => delete amounts[key]);
    message(
      `分配成功，剩余未分配余额 ${Number(data.unallocated_amount ?? 0).toFixed(2)} 元`,
      { type: "success" },
    );
    emit("done");
  } catch (error) {
    message(getHttpErrorMessage(error, "分配失败"), { type: "error" });
  } finally {
    submittingId.value = "";
  }
}

async function reverse(allocationId: string) {
  if (submittingId.value) return;
  try {
    await ElMessageBox.confirm(
      "撤销这条分配后，金额将回到本笔收款的未分配余额，对应费用恢复未收。",
      "撤销缴费分配",
      {
        confirmButtonText: "确认撤销",
        confirmButtonClass: "app-button-warning",
        type: "warning",
      },
    );
  } catch {
    return;
  }
  submittingId.value = allocationId;
  try {
    const { data } = await reverseFeeAllocation(allocationId);
    plan.value = data;
    Object.keys(amounts).forEach((key) => delete amounts[key]);
    message("已撤销分配，金额回到未分配余额", { type: "success" });
    emit("done");
  } catch (error) {
    message(getHttpErrorMessage(error, "撤销分配失败"), { type: "error" });
  } finally {
    submittingId.value = "";
  }
}

defineExpose({ open });
</script>

<template>
  <el-dialog
    v-model="visible"
    title="缴费分配"
    width="min(1000px, 96vw)"
    append-to-body
    destroy-on-close
    :close-on-click-modal="!submittingId"
    :close-on-press-escape="!submittingId"
    :show-close="!submittingId"
  >
    <div class="finance-dialog-identity">
      <strong>{{ row.student_name || row.account_no || "收费账户" }}</strong
      ><span>{{ row.student_no || row.account_no }}</span
      ><span>{{ row.payment_no || row.name }}</span>
    </div>
    <div v-loading="loading">
      <div class="finance-dialog-totals">
        <div>
          <span>原收款金额（元）</span
          ><strong>{{
            Number(plan?.payment?.amount ?? row.amount ?? 0).toFixed(2)
          }}</strong>
        </div>
        <div>
          <span>本次分配（元）</span
          ><strong>{{ pickedTotal.toFixed(2) }}</strong>
        </div>
        <div>
          <span>未分配余额（元）</span
          ><strong>{{ unallocated.toFixed(2) }}</strong>
        </div>
      </div>
      <div class="finance-dialog-heading">
        <h3>分配到收费项目</h3>
        <span>金额单位：元</span>
      </div>
      <ReListTable
        list-key="AllocationDialog-0"
        :list-controls="false"
        :list-refresh="() => loadPlan(String(row.id))"
        :data="lines"
        max-height="300"
      >
        <el-table-column label="收费项目" min-width="160"
          ><template #default="{ row: line }"
            ><strong>{{
              line.fee_item_name || line.description || "—"
            }}</strong>
            <div class="finance-dialog-muted">
              {{ line.period_label || "—" }}
            </div></template
          ></el-table-column
        >
        <el-table-column
          prop="bill_no"
          label="账单号"
          min-width="180"
          show-overflow-tooltip
        />
        <el-table-column label="未收金额" width="120" align="right"
          ><template #default="{ row: line }">{{
            Number(line.outstanding_amount || 0).toFixed(2)
          }}</template></el-table-column
        >
        <el-table-column label="本次分配" width="180"
          ><template #default="{ row: line }"
            ><el-input-number
              v-model="amounts[line.bill_line_id]"
              :min="0"
              :max="lineMax(asLine(line))"
              :precision="2"
              controls-position="right"
              :disabled="!!submittingId || unallocated <= 0"
              style="width: 100%" /></template
        ></el-table-column>
        <template #empty
          ><el-empty description="暂无待分配的未收费用" :image-size="60"
        /></template>
      </ReListTable>
      <div class="finance-dialog-result">
        <span
          >本次分配 <b>{{ pickedTotal.toFixed(2) }}</b> 元</span
        ><span
          >分配后余额
          <b>{{
            Math.max(
              0,
              Math.round((unallocated - pickedTotal) * 100) / 100,
            ).toFixed(2)
          }}</b>
          元</span
        >
      </div>
      <el-alert
        v-if="overLimit"
        title="分配金额超过未分配余额，请调整。"
        type="error"
        :closable="false"
        show-icon
        class="mb-4"
      />
      <div class="finance-dialog-heading">
        <h3>分配记录</h3>
        <span>{{ activeAllocations.length }} 条生效中</span>
      </div>
      <ReListTable
        list-key="AllocationDialog-1"
        :list-controls="false"
        :list-refresh="() => loadPlan(String(row.id))"
        :data="allocations"
        max-height="250"
      >
        <el-table-column label="收费项目" min-width="160"
          ><template #default="{ row: item }"
            ><strong>{{ item.fee_item_name || "—" }}</strong>
            <div class="finance-dialog-muted">
              {{ item.period_label || "—" }}
            </div></template
          ></el-table-column
        >
        <el-table-column prop="bill_no" label="账单号" min-width="180" />
        <el-table-column label="分配金额（元）" width="150" align="right"
          ><template #default="{ row: item }">{{
            Number(item.amount || 0).toFixed(2)
          }}</template></el-table-column
        >
        <el-table-column label="分配时间" min-width="170"
          ><template #default="{ row: item }">{{
            (item.created_at || "").replace("T", " ").slice(0, 19) || "—"
          }}</template></el-table-column
        >
        <el-table-column label="状态" width="110"
          ><template #default="{ row: item }"
            ><el-tag :type="item.reversed_at ? 'info' : 'success'">{{
              item.reversed_at ? "已撤销" : "生效中"
            }}</el-tag></template
          ></el-table-column
        >
        <el-table-column label="操作" width="120"
          ><template #default="{ row: item }"
            ><el-button
              v-if="!item.reversed_at"
              link
              data-action="warning"
              :disabled="!!submittingId"
              :loading="submittingId === item.id"
              @click="reverse(item.id)"
              >撤销分配</el-button
            ><span v-else>—</span></template
          ></el-table-column
        >
        <template #empty
          ><el-empty description="暂无分配记录" :image-size="60"
        /></template>
      </ReListTable>
    </div>
    <template #footer
      ><el-button :disabled="!!submittingId" @click="visible = false"
        >关闭</el-button
      ><el-button
        data-action="success"
        type="primary"
        :loading="submittingId === 'submit'"
        :disabled="!canSubmit"
        @click="submit"
        >确认分配</el-button
      ></template
    >
  </el-dialog>
</template>
<style scoped src="./feeRecordDialogs.css"></style>
