<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  useSampleApi,
  type ReimbursementRow,
  type ClaimMatch,
  type ClaimEntry,
} from "@plugins/mini/web/src/api/mini";
const emit = defineEmits<{ matched: [] }>();
const { claimMatch } = useSampleApi();
const visible = ref(false);
const busy = ref(false);
const row = ref<ReimbursementRow>();
const info = ref<ClaimMatch>();
const others = ref<string[]>([]);
const selected = ref("");
const group = computed(() =>
  (info.value?.claims || []).filter(
    (c) => c.id === row.value?.id || others.value.includes(c.id),
  ),
);
const extra = computed(
  () => info.value?.claims?.filter((c) => c.id !== row.value?.id) || [],
);
const cents = (v: string) => Math.round(Number(v) * 100);
const amount = computed(() =>
  group.value.reduce((n, c) => n + cents(c.amount), 0),
);
function score(e: ClaimEntry) {
  const tail = info.value?.account?.match(/\d{4}$/)?.[0];
  return (
    (cents(e.amount) === amount.value ? 16 : 0) +
    (tail && e.counterparty?.endsWith(tail) ? 8 : 0) +
    (group.value.some((c) => c.paid_on === e.date) ? 4 : 0) +
    (group.value.some((c) => c.account_id === e.account_id) ? 2 : 0) +
    Number(e.hint === "报销")
  );
}
const candidates = computed(() =>
  [...(info.value?.entries || [])].sort((a, b) => score(b) - score(a)),
);
const entry = computed(() =>
  candidates.value.find((e) => e.id === selected.value),
);
const mismatch = computed(() =>
  group.value.some(
    (c) => c.account_id && c.account_id !== entry.value?.account_id,
  ),
);
const dateDiff = computed(() =>
  group.value.some((c) => c.paid_on && c.paid_on !== entry.value?.date),
);
const describe = (e: ClaimEntry) =>
  [
    e.date,
    e.account_name,
    e.hint,
    e.counterparty,
    e.amount + " 元",
    "#" + e.id.slice(-6),
  ]
    .filter(Boolean)
    .join(" · ");
async function open(r: ReimbursementRow) {
  if (busy.value) return;
  row.value = r;
  others.value = [];
  selected.value = "";
  info.value = undefined;
  busy.value = true;
  visible.value = true;
  try {
    const res = await claimMatch.read(r.id);
    if (res.code) {
      visible.value = false;
      return ElMessage.error(res.message);
    }
    info.value = res.data;
  } finally {
    busy.value = false;
  }
}
defineExpose({ open });
async function submit() {
  if (
    !entry.value ||
    !row.value ||
    busy.value ||
    mismatch.value ||
    cents(entry.value.amount) !== amount.value
  )
    return;
  const id = row.value.id,
    bank = entry.value,
    ids = [...others.value];
  busy.value = true;
  try {
    const ok = await ElMessageBox.confirm(
      `核对 ${ids.length + 1} 张报销单，合计 ${bank.amount} 元。待付款单将同步为已付款。请确认收款人及用途。\n${describe(bank)}`,
      "确认关联银行支出",
    ).catch(() => false);
    if (!ok || !visible.value) return;
    const res = await claimMatch.confirm(id, bank.id, ids);
    if (res.code) return ElMessage.error(res.message);
    visible.value = false;
    ElMessage.success("报销已核对，未新增流水");
    emit("matched");
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <el-dialog
    v-model="visible"
    title="报销与银行支出"
    width="min(730px,96vw)"
    append-to-body
  >
    <div v-loading="busy">
      <h3>{{ row?.org_name }} · {{ row?.full_name }} · {{ row?.amount }} 元</h3>
      <p class="my-3">
        {{ row?.subject }} · {{ row?.paid_on || "待付款" }}
        {{ row?.payment_note }}
      </p>
      <el-descriptions v-if="info?.linked" :column="1" border>
        <el-descriptions-item label="付款账户">{{
          info.linked.account_name
        }}</el-descriptions-item>
        <el-descriptions-item label="支出日期">{{
          info.linked.date
        }}</el-descriptions-item>
        <el-descriptions-item label="整笔支出"
          >{{ info.linked.amount }} 元</el-descriptions-item
        >
        <el-descriptions-item label="流水标识">{{
          info.linked.id
        }}</el-descriptions-item>
      </el-descriptions>
      <template v-else-if="info">
        <el-alert
          v-if="!candidates.length"
          title="暂无可核对的银行支出。可先确认付款，导入流水后再来核对。"
          :closable="false"
        />
        <el-form v-else label-position="top" :disabled="busy">
          <el-form-item
            v-if="extra.length"
            label="合并同一员工的其他报销单（选填）"
          >
            <el-select
              v-model="others"
              multiple
              filterable
              :multiple-limit="99"
              @change="selected = ''"
            >
              <el-option
                v-for="c in extra"
                :key="c.id"
                :value="c.id"
                :label="
                  [
                    c.occurred_on,
                    c.subject,
                    c.amount + ' 元',
                    c.paid_on || '待付款',
                  ].join(' · ')
                "
              />
            </el-select>
          </el-form-item>
          <el-form-item
            :label="'银行支出 · 报销合计 ' + (amount / 100).toFixed(2) + ' 元'"
          >
            <el-select
              v-model="selected"
              filterable
              placeholder="按金额、收款尾号、日期、账户及用途推荐，可搜索"
            >
              <el-option
                v-for="e in candidates"
                :key="e.id"
                :value="e.id"
                :label="describe(e)"
              />
            </el-select>
          </el-form-item>
          <el-alert
            v-if="entry && mismatch"
            type="error"
            title="已登记的付款账户与流水不符，请核实。"
            :closable="false"
          />
          <el-alert
            v-else-if="entry && cents(entry.amount) !== amount"
            type="warning"
            title="金额不一致，请检查是否合并付款或选错流水。"
            :closable="false"
          />
          <el-alert
            v-else-if="entry && dateDiff"
            type="warning"
            title="登记日期与银行日期不同，确认后保留原付款日期。"
            :closable="false"
          />
          <div class="erp-form-actions">
            <el-button @click="visible = false">取消</el-button>
            <el-button
              type="primary"
              :disabled="!entry || mismatch || cents(entry.amount) !== amount"
              @click="submit"
              >确认对账</el-button
            >
          </div>
        </el-form>
      </template>
    </div>
  </el-dialog>
</template>
