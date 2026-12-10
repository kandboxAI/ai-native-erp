<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar/index";
import { getHttpErrorMessage } from "@/utils/http";
import {
  collectionApi as api,
  type CollectionBatch,
  type CollectionOptions,
} from "@plugins/edu/web/src/api/eduFeeCollection";
import type { CollectionLine } from "@plugins/edu/web/src/api/eduFeeCollectionTypes";
import {
  rosterLines,
  updateSelection,
} from "@plugins/edu/web/src/api/eduFeeCollectionForm";

defineOptions({ name: "EduFeeCollections" });
const route = useRoute();
const issueKey = ref("");
const rows = ref<CollectionBatch[]>([]),
  options = ref<CollectionOptions>(),
  detail = ref<CollectionBatch>();
const opened = ref(false),
  busy = ref(false),
  loading = ref(false),
  headerLocked = ref(false);
const status = ref(
    ["submitted", "returned", "posted"].includes(
      String(route.query.status_code),
    )
      ? String(route.query.status_code)
      : "",
  ),
  page = ref(1),
  pageSize = ref(20),
  total = ref(0),
  payMethod = ref("");
const statuses = {
  submitted: "待财务核对",
  returned: "已退回",
  posted: "已入账",
};
const editable = computed(() => !!detail.value?.can_edit);
const selected = computed(() =>
  (detail.value?.lines ?? []).filter((l) => l.selected),
);
const reminderTargets = computed(() =>
  (detail.value?.lines ?? []).filter(
    (line) =>
      !line.selected && !line.pending_review && Number(line.balance_amount) > 0,
  ),
);
const sum = computed(
  () =>
    selected.value.reduce(
      (s, l) => s + Math.round(Number(l.amount || 0) * 100),
      0,
    ) / 100,
);
const columns: TableColumnList = [
  { type: "index", label: "序号", width: 65 },
  { prop: "class_name", label: "班级", minWidth: 180 },
  { prop: "item_name", label: "收费项目", minWidth: 140 },
  { prop: "period_label", label: "收费期间", minWidth: 160 },
  { label: "状态", slot: "status", width: 130 },
  { prop: "remark", label: "交款说明", minWidth: 160 },
  { label: "操作", slot: "operation", width: 140, fixed: "right" },
];
const pagination = computed(() => ({
  total: total.value,
  currentPage: page.value,
  pageSize: pageSize.value,
}));
const tableHeaderStyle = {
  background: "var(--el-fill-color-light)",
  color: "var(--el-text-color-primary)",
};
const cash = (v: unknown) => Number(v || 0).toFixed(2);
function today() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
let loadTicket = 0;
async function load() {
  const ticket = ++loadTicket;
  loading.value = true;
  try {
    const r = await api.list({
      page: page.value,
      page_size: pageSize.value,
      status_code: status.value || undefined,
    });
    if (ticket === loadTicket) {
      rows.value = r.data.items;
      total.value = r.data.total;
    }
  } finally {
    if (ticket === loadTicket) loading.value = false;
  }
}
function search() {
  page.value = 1;
  void load();
}
function reset() {
  status.value = "";
  search();
}
function changePage(v: number) {
  page.value = v;
  void load();
}
function changeSize(v: number) {
  pageSize.value = v;
  search();
}
async function refreshRoster() {
  if (!detail.value || busy.value) return;
  busy.value = true;
  try {
    const d = detail.value;
    const o = (
      await api.options({
        class_id: d.class_id,
        fee_item_id: d.fee_item_id || undefined,
        period_key: d.period_key || undefined,
        issue_key: issueKey.value || undefined,
        write: true,
      })
    ).data;
    options.value = o;
    d.fee_item_id = o.fee_item_id || "";
    d.period_key = o.period_key;
    d.period_label = o.periods.find((p) => p.key === o.period_key)?.label;
    d.lines = rosterLines(o, today());
  } finally {
    busy.value = false;
  }
}
async function create(fromIssue = "") {
  busy.value = true;
  try {
    const o = (
      await api.options({ write: true, issue_key: fromIssue || undefined })
    ).data;
    options.value = o;
    if (!o.class_id)
      return void ElMessage.warning(
        "没有可登记的班级，请检查班级状态及授权范围",
      );
    detail.value = {
      id: "",
      class_id: o.class_id,
      fee_item_id: o.fee_item_id || "",
      period_key: o.period_key,
      period_label: o.periods.find((p) => p.key === o.period_key)?.label,
      status_code: "",
      status_name: "未提交",
      revision: 1,
      remark: "",
      can_edit: true,
      lines: rosterLines(o, today()),
    };
    headerLocked.value = false;
    issueKey.value = fromIssue;
    opened.value = true;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "无法打开收款登记"));
  } finally {
    busy.value = false;
  }
}
async function open(id: string) {
  busy.value = true;
  try {
    const d = (await api.detail(id)).data;
    const o = (
      await api.options({
        class_id: d.class_id,
        fee_item_id: d.fee_item_id,
        period_key: d.period_key || undefined,
      })
    ).data;
    options.value = o;
    d.lines = d.can_edit
      ? rosterLines(o, today(), d.lines)
      : d.lines.map((l) => ({ ...l, selected: true }));
    detail.value = d;
    issueKey.value = "";
    headerLocked.value = !!d.period_key;
    payMethod.value =
      o.pay_methods.find((m) => m.id === "cash")?.id ||
      o.pay_methods[0]?.id ||
      "";
    opened.value = true;
  } finally {
    busy.value = false;
  }
}
async function remindUncollected() {
  const d = detail.value;
  const targets = reminderTargets.value;
  if (busy.value || !d || d.id || !d.period_key || !targets.length) return;
  try {
    await ElMessageBox.confirm(
      `向未勾选「是否收款」的 ${targets.length} 名学生发送缴费待办？`,
      "一键催缴",
    );
  } catch {
    return;
  }
  busy.value = true;
  try {
    const { data } = await api.remind({
      class_id: d.class_id,
      fee_item_id: d.fee_item_id,
      period_key: d.period_key,
      student_ids: targets.map((line) => line.student_id),
    });
    ElMessage.info(
      `今日已安排 ${data.reminded_count} 人，账号不可用 ${data.missing_account_count} 人，已无需提醒 ${data.ineligible_count} 人`,
    );
  } finally {
    busy.value = false;
  }
}
async function submit() {
  if (busy.value) return;
  const d = detail.value!;
  if (!d.class_id || !d.fee_item_id || !d.period_key)
    return void ElMessage.warning("请选择班级、财务收费项目和已有账单期间");
  if (!selected.value.length)
    return void ElMessage.warning("请勾选本次实际交钱的学生");
  for (const l of selected.value) {
    const name = `${l.student_name}（${l.student_no}）`;
    if (l.pending_review)
      return void ElMessage.warning(
        `${name}：已有同项目、同期间的收款登记等待财务核对`,
      );
    if (!l.has_bill)
      return void ElMessage.warning(`${name}：没有对应账单，请联系财务出账`);
    if (
      !Number.isFinite(Number(l.amount)) ||
      Number(l.amount) <= 0 ||
      Number(l.amount) > Number(l.balance_amount)
    )
      return void ElMessage.warning(`${name}：实收须大于0，且不能超过未缴金额`);
    if (!l.collected_on || l.collected_on > today())
      return void ElMessage.warning(`${name}：请填写不晚于今天的收款日期`);
  }
  busy.value = true;
  try {
    try {
      await ElMessageBox.confirm(
        "提交实际收款登记给财务核对，提交后名单锁定。",
        "提交财务",
        { type: "warning" },
      );
    } catch {
      return;
    }
    await api.submit(d.id, {
      class_id: d.class_id,
      fee_item_id: d.fee_item_id,
      period_key: d.period_key,
      revision: d.revision,
      remark: d.remark,
      lines: selected.value.map((l) => ({
        student_id: l.student_id,
        amount: Number(l.amount).toFixed(2),
        collected_on: l.collected_on,
        remark: l.remark,
      })),
    });
    ElMessage.success("已提交财务核对");
    opened.value = false;
    await load();
  } finally {
    busy.value = false;
  }
}
async function act(action: "return" | "post") {
  const d = detail.value!;
  const payload: Record<string, unknown> = { revision: d.revision };
  if (action === "return") {
    try {
      const r = await ElMessageBox.prompt("填写退回原因", "退回登记", {
        inputValidator: (v) => !!v?.trim() || "请填写退回原因",
      });
      payload.reason = r.value;
    } catch {
      return;
    }
  } else {
    if (!payMethod.value) return void ElMessage.warning("请选择收款方式");
    payload.pay_method_code = payMethod.value;
    try {
      await ElMessageBox.confirm(
        `确认收到班主任交款 ¥${sum.value.toFixed(2)}，并登记到学生原账单？`,
        "确认交款入账",
        { type: "warning" },
      );
    } catch {
      return;
    }
  }
  busy.value = true;
  try {
    await api.action(d.id, action, payload);
    ElMessage.success("操作成功");
    opened.value = false;
    await load();
  } finally {
    busy.value = false;
  }
}
function openIssue(key: unknown) {
  if (route.name === "EduFeeCollections" && typeof key === "string" && key)
    void create(key);
}
watch(() => route.query.issue_key, openIssue);
watch(
  () => route.query.batch_id,
  (id) => {
    if (typeof id === "string" && id) void open(id);
  },
);
watch(
  () => route.query.status_code,
  (value) => {
    if (["submitted", "returned", "posted"].includes(String(value))) {
      status.value = String(value);
      search();
    }
  },
);
onMounted(async () => {
  options.value = (await api.options()).data;
  void load();
  if (typeof route.query.batch_id === "string" && route.query.batch_id)
    await open(route.query.batch_id);
  else openIssue(route.query.issue_key);
});
</script>
<template>
  <ReListPresentation
    ><div class="collection-page list-page list-presentation-container">
      <PureTableBar
        title="班级收款登记"
        :columns="columns"
        table-key="student-fee-collections"
        @refresh="load"
      >
        <template #buttons
          ><el-button
            v-if="options?.can_manage"
            type="primary"
            data-list-action="create"
            @click="create()"
            >登记收款</el-button
          ></template
        >
        <template v-slot="{ size, dynamicColumns }"
          ><el-form inline class="search-form list-filters"
            ><el-form-item label="状态"
              ><el-select
                v-model="status"
                clearable
                placeholder="请选择状态"
                class="w-45!"
                ><el-option
                  v-for="(v, k) in statuses"
                  :key="k"
                  :label="v"
                  :value="k" /></el-select></el-form-item
            ><el-form-item
              ><el-button
                type="primary"
                data-list-query="search"
                @click="search"
                >查询</el-button
              ><el-button data-list-query="reset" @click="reset"
                >重置</el-button
              ></el-form-item
            ></el-form
          >
          <ReListTable
            list-key="fee-collections"
            engine="pure"
            :list-refresh="search"
            stripe
            adaptive
            align-whole="center"
            row-key="id"
            showOverflowTooltip
            :size="size"
            :data="rows"
            :loading="loading"
            :columns="dynamicColumns"
            :pagination="pagination"
            :paginationSmall="size === 'small'"
            :header-cell-style="tableHeaderStyle"
            @page-size-change="changeSize"
            @page-current-change="changePage"
            ><template #status="{ row }"
              ><el-tag
                :type="
                  row.status_code === 'posted'
                    ? 'success'
                    : row.status_code === 'returned'
                      ? 'warning'
                      : 'info'
                "
                effect="plain"
                size="small"
                >{{ row.status_name }}</el-tag
              ></template
            ><template #operation="{ row }"
              ><el-button
                link
                type="primary"
                data-action="view"
                @click="open(row.id)"
                >{{
                  options?.can_review && row.status_code === "submitted"
                    ? "核对交款"
                    : "详情"
                }}</el-button
              ></template
            ></ReListTable
          >
        </template>
      </PureTableBar>
      <el-dialog
        v-model="opened"
        :show-close="!busy"
        :close-on-press-escape="!busy"
        :title="
          detail?.can_review
            ? '核对班主任交款'
            : detail?.id
              ? '收款登记详情'
              : '班级收款登记'
        "
        width="min(1220px,96vw)"
        top="4vh"
        class="collection-dialog"
        :close-on-click-modal="false"
      >
        <template v-if="detail">
          <el-alert
            v-if="detail.return_reason"
            :title="`退回原因：${detail.return_reason}`"
            type="warning"
            :closable="false"
            class="notice"
          />
          <el-alert
            v-if="detail.has_bill_changes"
            title="原账单金额或关联已变化。班主任请刷新后重新提交；财务请退回重新核对，不能直接确认。"
            type="warning"
            :closable="false"
            class="notice"
          />
          <div class="collection-overview">
            <div>
              <span>本次交款金额</span><strong>¥{{ cash(sum) }}</strong>
            </div>
            <div>
              <span>收款学生</span><strong>{{ selected.length }} 人</strong>
            </div>
            <div>
              <span>状态</span
              ><strong>{{
                detail.status_name ||
                (detail.id ? statuses[detail.status_code] : "待提交")
              }}</strong>
            </div>
          </div>
          <el-form label-width="96px" class="collection-form" :disabled="busy">
            <el-form-item label="班级" required
              ><el-select
                v-model="detail.class_id"
                :disabled="!!detail.id || !!issueKey || !editable"
                @change="
                  detail.fee_item_id = '';
                  detail.period_key = null;
                  refreshRoster();
                "
                ><el-option
                  v-for="c in options?.classes"
                  :key="c.id"
                  :value="c.id"
                  :label="c.name" /></el-select
            ></el-form-item>
            <el-form-item label="收费项目" required
              ><el-select
                v-model="detail.fee_item_id"
                :disabled="headerLocked || !editable"
                placeholder="选择已出账项目"
                @change="
                  detail.period_key = null;
                  refreshRoster();
                "
                ><el-option
                  v-for="i in options?.fee_items"
                  :key="i.id"
                  :value="i.id"
                  :label="i.name" /><el-option
                  v-if="
                    detail.id &&
                    !options?.fee_items.some(
                      (i) => i.id === detail?.fee_item_id,
                    )
                  "
                  :value="detail.fee_item_id"
                  :label="detail.item_name || '原收费项目'" /></el-select
            ></el-form-item>
            <el-form-item label="账单期间" required
              ><el-select
                v-model="detail.period_key"
                :disabled="headerLocked || !editable"
                placeholder="选择财务已有账单期间"
                @change="refreshRoster"
                ><el-option
                  v-for="p in options?.periods"
                  :key="p.key"
                  :value="p.key"
                  :label="p.label" /><el-option
                  v-if="
                    detail.id &&
                    detail.period_key &&
                    !options?.periods.some((p) => p.key === detail?.period_key)
                  "
                  :value="detail.period_key"
                  :label="detail.period_label || '原账单期间'" /></el-select
            ></el-form-item>
            <el-form-item label="交款说明"
              ><el-input
                v-model="detail.remark"
                :disabled="!editable"
                maxlength="500"
            /></el-form-item>
          </el-form>
          <el-table
            :data="detail.lines"
            stripe
            :max-height="430"
            row-key="student_id"
            :empty-text="
              editable
                ? '当前收费项目和期间没有可登记收款的学生'
                : '暂无收款明细'
            "
            :header-cell-style="tableHeaderStyle"
          >
            <el-table-column v-if="options?.can_review" type="expand" width="45"
              ><template #default="{ row }"
                ><div class="bill-details">
                  <strong>已关联的原账单</strong>
                  <div
                    v-for="b in row.bill_details || []"
                    :key="b.bill_line_id"
                  >
                    {{ b.bill_no }} · 本次缴纳 ¥{{ cash(b.allocation_amount) }}
                  </div>
                  <span v-if="!row.bill_details?.length" class="muted">
                    {{
                      row.id
                        ? row.bill_details
                          ? row.problem || "未找到这笔登记已关联的原账单明细"
                          : "当前账号未取得这笔登记的原账单明细"
                        : row.has_bill
                          ? `已查到 ${row.bill_line_count} 条原账单明细，勾选学生并提交后建立关联。`
                          : "当前收费项目和期间下未查到原账单"
                    }}
                  </span>
                </div></template
              ></el-table-column
            >
            <el-table-column v-if="editable" label="是否收款" width="92"
              ><template #default="{ row }"
                ><el-checkbox
                  :model-value="row.selected"
                  :disabled="
                    busy ||
                    (!row.selected &&
                      (!row.has_bill ||
                        Number(row.balance_amount) <= 0 ||
                        row.pending_review))
                  "
                  @change="
                    updateSelection(row as CollectionLine, $event === true)
                  " /></template
            ></el-table-column>
            <el-table-column label="学生" min-width="140"
              ><template #default="{ row }"
                >{{ row.student_name }}
                <div class="muted">{{ row.student_no }}</div>
                <div v-if="row.problem" class="problem">
                  {{ row.problem }}
                </div></template
              ></el-table-column
            >
            <el-table-column
              :label="editable ? '本期应收' : '登记时应收'"
              width="110"
              ><template #default="{ row }">{{
                cash(row.receivable_amount)
              }}</template></el-table-column
            >
            <el-table-column label="本次实收（元）" width="150"
              ><template #default="{ row }"
                ><el-input-number
                  v-if="editable"
                  v-model="row.amount"
                  :disabled="busy || !row.selected"
                  :min="0"
                  :precision="2"
                  :controls="false"
                  style="width: 125px"
                /><span v-else>{{ cash(row.amount) }}</span></template
              ></el-table-column
            >
            <el-table-column label="收款日期" width="155"
              ><template #default="{ row }"
                ><el-date-picker
                  v-if="editable"
                  v-model="row.collected_on"
                  :disabled="busy || !row.selected"
                  type="date"
                  value-format="YYYY-MM-DD"
                  style="width: 135px"
                /><span v-else>{{ row.collected_on }}</span></template
              ></el-table-column
            >
            <el-table-column label="备注" min-width="130"
              ><template #default="{ row }"
                ><el-input
                  v-if="editable"
                  v-model="row.remark"
                  :disabled="busy || !row.selected"
                  maxlength="255"
                /><span v-else>{{ row.remark || "—" }}</span></template
              ></el-table-column
            >
          </el-table>
          <div class="total">
            本次收款 {{ selected.length }} 人，合计
            <strong>¥{{ cash(sum) }}</strong>
          </div>
          <el-form v-if="detail.can_review" inline
            ><el-form-item label="班主任交款方式"
              ><el-select v-model="payMethod" style="width: 180px"
                ><el-option
                  v-for="m in options?.pay_methods"
                  :key="m.id"
                  :value="m.id"
                  :label="m.name" /></el-select></el-form-item
          ></el-form>
        </template>
        <template #footer
          ><div v-if="detail" class="actions">
            <el-button :disabled="busy" @click="opened = false">关闭</el-button
            ><el-button
              v-if="editable && !detail.id"
              :disabled="busy || !detail.period_key || !reminderTargets.length"
              @click="remindUncollected"
              >一键催缴</el-button
            ><el-button
              v-if="editable"
              type="primary"
              :loading="busy"
              @click="submit"
              >提交财务</el-button
            ><el-button
              v-if="detail.can_review"
              type="warning"
              :disabled="busy"
              @click="act('return')"
              >退回重核</el-button
            ><el-button
              v-if="detail.can_review"
              type="primary"
              :disabled="busy || !detail.can_post"
              :loading="busy"
              @click="act('post')"
              >确认交款并入账</el-button
            >
          </div></template
        >
      </el-dialog>
    </div></ReListPresentation
  >
</template>
<style scoped>
.collection-page {
  padding: 18px;
}
.search-form {
  margin-bottom: 4px;
}
.notice {
  margin-bottom: 16px;
}
.collection-form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 24px;
}
.collection-form :deep(.el-select) {
  width: 100%;
}
.muted {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.problem {
  color: var(--el-color-warning);
  font-size: 12px;
}
.selection-hint {
  margin: 0 0 14px;
}
.actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  flex-wrap: wrap;
}
.total {
  margin: 20px 0;
  text-align: right;
}
.bill-details {
  padding: 12px 30px;
  line-height: 2;
}
:global(.collection-dialog .el-dialog__body) {
  max-height: 72vh;
  overflow-y: auto;
}
@media (max-width: 700px) {
  .collection-form {
    grid-template-columns: 1fr;
  }
}
.collection-overview {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin: 0 0 20px;
}
.collection-overview > div {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px;
  border-radius: 8px;
  background: var(--el-fill-color-light);
}
.collection-overview span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.collection-overview strong {
  font-size: 21px;
}
.collection-form :deep(.el-form-item) {
  margin-bottom: 16px;
}
</style>
