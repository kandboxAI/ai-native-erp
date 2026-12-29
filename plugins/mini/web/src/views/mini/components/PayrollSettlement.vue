<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  useSampleApi,
  type PayrollBatch,
  type Settlement,
  type PayTarget,
  type PayEntry,
} from "@plugins/mini/web/src/api/mini";

const props = defineProps<{ batches: PayrollBatch[]; month: string }>();
const { settlement } = useSampleApi();
const visible = ref(false);
const busy = ref(false);
const data = ref<Settlement>();
const batch = ref("");
const current = computed(() => props.batches.find((b) => b.id === batch.value));
const target = ref<PayTarget>();
const selected = ref("");
const amount = ref(0);
const entry = computed(() =>
  data.value?.entries.find((e) => e.cash_entry_id === selected.value),
);
const whole = computed(
  () => target.value?.kind_key === "salary" && !target.value.payslip_id,
);
const limit = computed(() =>
  Math.min(
    Number(entry.value?.available || 0),
    Number(target.value?.remaining || 0),
  ),
);
const money = (v: number) => Number(v).toFixed(2);

async function load() {
  target.value = undefined;
  data.value = undefined;
  busy.value = true;
  try {
    const res = await settlement.read(batch.value);
    if (res.code) return ElMessage.error(res.message);
    data.value = res.data;
  } finally {
    busy.value = false;
  }
}
function open() {
  visible.value = true;
  batch.value = props.batches[0].id;
  void load();
}
function choose(row: PayTarget) {
  selected.value = "";
  amount.value = 0;
  target.value = row;
}
function score(e: PayEntry) {
  const t = target.value!;
  const tail = t.account?.match(/\d{4}$/)?.[0];
  const keyword = {
    salary: "工资",
    social: "社保",
    housing: "公积金",
    tax: "个税",
  }[t.kind_key];
  return (
    (Number(e.available) === Number(t.remaining) ? 8 : 0) +
    (tail && e.counterparty.endsWith(tail) ? 4 : 0) +
    (e.hint.includes(keyword) || (keyword === "个税" && e.hint === "个人所得税")
      ? 2
      : 0) +
    Number(e.date.startsWith(props.month))
  );
}
const options = computed(() =>
  target.value && data.value
    ? [...data.value.entries].sort((a, b) => score(b) - score(a))
    : [],
);
function describe(e: PayEntry) {
  return [
    e.date,
    e.account_name,
    e.hint,
    e.counterparty,
    "支出 " + money(e.amount),
    "可用 " + money(e.available),
    "#" + e.cash_entry_id.slice(-6),
  ].join(" · ");
}
async function submit(undo?: string) {
  if (busy.value) return;
  const t = target.value,
    e = entry.value,
    id = batch.value,
    value = amount.value;
  if (!undo && (!t || !e || !value || value > limit.value)) return;
  busy.value = true;
  try {
    const message = undo
      ? "撤销本条分配并释放对应金额？银行流水将保留。"
      : `${current.value?.org_name} · ${props.month} · ${t!.label} · ${money(value)} 元。确认使用 ${describe(e!)} 核对？`;
    const ok = await ElMessageBox.confirm(message, "确认对账").catch(
      () => false,
    );
    if (!ok || !visible.value || id !== batch.value || !current.value) return;
    const res = undo
      ? await settlement.undo(id, undo)
      : await settlement.allocate(id, t!, e!, value);
    if (res.code) ElMessage.error(res.message);
    else ElMessage.success(undo ? "已撤销分配" : "已核对，未新增流水");
    await load();
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <el-button type="primary" plain @click="open">薪酬对账</el-button>
  <el-dialog
    v-model="visible"
    append-to-body
    width="min(1000px, 96vw)"
    :title="month + ' · 薪酬对账'"
    destroy-on-close
  >
    <div v-loading="busy">
      <el-select
        v-model="batch"
        :disabled="busy"
        style="width: 240px"
        @change="load"
      >
        <el-option
          v-for="b in batches"
          :key="b.id"
          :value="b.id"
          :label="b.org_name"
        />
      </el-select>
      <template v-if="data">
        <span class="ml-3"
          >应发 {{ money(data.gross) }} 元 · 企业成本
          {{ money(data.cost) }} 元</span
        >
        <p class="my-3">
          {{
            data.status === "closed"
              ? "按工资所属月核对，银行支出可以跨月分配。缴费和个税仅核对公司合计。"
              : "草稿仅预览应付金额，封账后可核对银行支出。"
          }}
        </p>
        <template v-if="target">
          <el-button link type="primary" @click="target = undefined"
            >← 返回汇总</el-button
          >
          <h3 class="my-4">
            {{ target.label }} {{ target.account }} · 待核对
            {{ money(target.remaining) }} 元
          </h3>
          <el-alert
            v-if="!options.length"
            title="暂无可分配支出，请先在收支流水导入银行明细。"
            :closable="false"
          />
          <template v-else>
            <el-select
              v-model="selected"
              filterable
              placeholder="按金额、尾号、用途和月份排序，可搜索日期或金额"
              @change="amount = whole ? Number(target.remaining) : limit"
            >
              <el-option
                v-for="e in options"
                :key="e.cash_entry_id"
                :value="e.cash_entry_id"
                :label="describe(e)"
              />
            </el-select>
            <div class="my-4">
              本次分配（元）
              <el-input-number
                v-model="amount"
                :precision="2"
                :min="0"
                :disabled="whole || !entry"
              />
              <span v-if="whole">
                整批核对全部未付工资，部分发放请在员工明细核对。</span
              >
            </div>
            <el-alert
              v-if="entry && amount > limit"
              title="金额超过可分配余额"
              type="warning"
              :closable="false"
            />
            <div class="erp-form-actions">
              <el-button @click="target = undefined">取消</el-button>
              <el-button
                type="primary"
                :disabled="busy || !amount || amount > limit"
                @click="submit()"
                >确认分配</el-button
              >
            </div>
          </template>
        </template>
        <template v-else>
          <el-table :data="data.rows">
            <el-table-column prop="label" label="核对项" />
            <el-table-column label="个人承担"
              ><template #default="{ row }">{{
                row.kind_key === "salary" ? "—" : money(row.employee)
              }}</template></el-table-column
            >
            <el-table-column label="单位承担"
              ><template #default="{ row }">{{
                ["salary", "tax"].includes(row.kind_key)
                  ? "—"
                  : money(row.employer)
              }}</template></el-table-column
            >
            <el-table-column prop="expected" label="应付" />
            <el-table-column prop="actual" label="已核对" />
            <el-table-column prop="remaining" label="差额" />
            <el-table-column label="操作"
              ><template #default="{ row }">
                <span v-if="row.legacy">历史付款</span>
                <el-button
                  v-else-if="row.remaining > 0 && data.status === 'closed'"
                  link
                  type="primary"
                  @click="choose(row as PayTarget)"
                  >{{
                    row.kind_key === "salary" ? "整批核对" : "核对"
                  }}</el-button
                >
              </template></el-table-column
            >
          </el-table>
          <el-tabs>
            <el-tab-pane label="员工实发工资">
              <el-table :data="data.people" max-height="300">
                <el-table-column prop="label" label="员工" />
                <el-table-column prop="account" label="工资卡" />
                <el-table-column prop="expected" label="实发" />
                <el-table-column prop="actual" label="已核对" />
                <el-table-column prop="remaining" label="差额" />
                <el-table-column label="操作"
                  ><template #default="{ row }">
                    <el-button
                      v-if="
                        !row.legacy &&
                        row.remaining > 0 &&
                        data.status === 'closed'
                      "
                      link
                      type="primary"
                      @click="choose(row as PayTarget)"
                      >核对</el-button
                    >
                  </template></el-table-column
                >
              </el-table>
            </el-tab-pane>
            <el-tab-pane label="分配记录">
              <el-table :data="data.history" max-height="300">
                <el-table-column prop="label" label="核对项" />
                <el-table-column label="银行支出" min-width="340"
                  ><template #default="{ row }">{{
                    row.entry && describe(row.entry)
                  }}</template></el-table-column
                >
                <el-table-column prop="amount" label="本次分配" />
                <el-table-column label="操作"
                  ><template #default="{ row }"
                    ><el-button type="danger" link @click="submit(row.id)"
                      >撤销</el-button
                    ></template
                  ></el-table-column
                >
              </el-table>
            </el-tab-pane>
          </el-tabs>
        </template>
      </template>
    </div>
    <div class="mt-3">
      <router-link to="/mini/cash">收支流水</router-link> ·
      <router-link to="/mini/funds/social">历史缴费单</router-link>
    </div>
  </el-dialog>
</template>
