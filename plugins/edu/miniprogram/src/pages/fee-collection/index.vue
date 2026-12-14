<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import {
  collections as api,
  type CollectionBatch,
  type CollectionOptions,
} from "@plugins/edu/miniprogram/src/api/eduFeeCollection";
import { rosterLines, updateSelection } from "@plugins/edu/web/src/api/eduFeeCollectionForm";
const options = ref<CollectionOptions>(),
  rows = ref<CollectionBatch[]>([]),
  detail = ref<CollectionBatch>();
const busy = ref(false),
  error = ref(""),
  headerLocked = ref(false),
  payMethod = ref(""),
  returnReason = ref(""),
  expanded = ref("");
const page = ref(1),
  total = ref(0),
  status = ref("");
const statuses = [
  { key: "", name: "全部" },
  { key: "submitted", name: "待财务核对" },
  { key: "returned", name: "已退回" },
  { key: "posted", name: "已入账" },
];
const editable = computed(() => !!detail.value?.can_edit);
const issueKey = ref("");
let incomingIssue = "";
const selected = computed(() =>
  (detail.value?.lines ?? []).filter((l) => l.selected),
);
const reminderTargets = computed(() =>
  (detail.value?.lines ?? []).filter(
    line => !line.selected && !line.pending_review && Number(line.balance_amount) > 0,
  ),
);
const sum = computed(
  () =>
    selected.value.reduce(
      (v, l) => v + Math.round(Number(l.amount || 0) * 100),
      0,
    ) / 100,
);
const cash = (v: unknown) => Number(v || 0).toFixed(2);
function today() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
async function run(job: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await job();
  } catch (e) {
    error.value = e instanceof Error ? e.message : "操作失败，请重试";
  } finally {
    busy.value = false;
  }
}
async function list() {
  options.value = await api.options();
  const r = await api.list(page.value, status.value || undefined);
  rows.value = r.items;
  total.value = r.total;
}
async function create(fromIssue = "") {
  await run(async () => {
    const o = await api.options({ write: true, issue_key: fromIssue || undefined });
    options.value = o;
    if (!o.class_id) throw new Error("没有可登记的班级，请检查班级状态及授权范围");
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
  });
}
async function open(id: string) {
  await run(async () => {
    const d = await api.detail(id);
    const o = await api.options({
      class_id: d.class_id,
      fee_item_id: d.fee_item_id,
      period_key: d.period_key || undefined,
    });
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
    returnReason.value = "";
    expanded.value = "";
  });
}
async function refreshRoster() {
  const d = detail.value!;
  const o = await api.options({
    class_id: d.class_id,
    fee_item_id: d.fee_item_id || undefined,
    period_key: d.period_key || undefined,
    issue_key: issueKey.value || undefined,
    write: true,
  });
  options.value = o;
  d.fee_item_id = o.fee_item_id || "";
  d.period_key = o.period_key;
  d.period_label = o.periods.find((p) => p.key === o.period_key)?.label;
  d.lines = rosterLines(o, today());
}
async function choose(
  kind: "class" | "item" | "period",
  event: { detail: { value: string | number } },
) {
  await run(async () => {
    const d = detail.value!,
      o = options.value!,
      index = Number(event.detail.value);
    if (kind === "class") {
      const c = o.classes[index];
      if (!c) return;
      d.class_id = c.id;
      d.fee_item_id = "";
      d.period_key = null;
    } else if (kind === "item") {
      const i = o.fee_items[index];
      if (!i) return;
      d.fee_item_id = i.id;
      d.period_key = null;
    } else {
      const p = o.periods[index];
      if (!p) return;
      d.period_key = p.key;
    }
    await refreshRoster();
  });
}
async function remindUncollected() {
  const d = detail.value;
  const targets = reminderTargets.value;
  if (busy.value || !d || d.id || !d.period_key || !targets.length) return;
  const periodKey = d.period_key;
  const { confirm } = await uni.showModal({
    title: "一键催缴",
    content: `向未勾选「是否收款」的 ${targets.length} 名学生发送缴费待办？`,
  });
  if (!confirm) return;
  await run(async () => {
    const result = await api.remind({
      class_id: d.class_id,
      fee_item_id: d.fee_item_id,
      period_key: periodKey,
      student_ids: targets.map(line => line.student_id),
    });
    await uni.showModal({
      title: "催缴结果",
      content: `今日已安排 ${result.reminded_count} 人，账号不可用 ${result.missing_account_count} 人，已无需提醒 ${result.ineligible_count} 人`,
      showCancel: false,
    });
  });
}
async function submit() {
  await run(async () => {
    const d = detail.value!;
    if (!d.class_id || !d.fee_item_id || !d.period_key)
      throw new Error("请选择班级、财务已有收费项目和账单期间");
    if (!selected.value.length) throw new Error("请勾选本次实际交钱的学生");
    for (const l of selected.value) {
      const name = `${l.student_name}（${l.student_no}）`;
      if (l.pending_review) throw new Error(`${name}：已有同项目、同期间的登记待财务核对`);
      if (!l.has_bill) throw new Error(`${name}：没有对应账单，请联系财务出账`);
      if (
        !Number.isFinite(Number(l.amount)) ||
        Number(l.amount) <= 0 ||
        Number(l.amount) > Number(l.balance_amount)
      )
        throw new Error(`${name}：实收须大于0且不能超过未缴金额`);
      if (!l.collected_on || l.collected_on > today())
        throw new Error(`${name}：请填写不晚于今天的收款日期`);
    }
    const confirmation = await uni.showModal({
      title: "提交财务",
      content: "提交实际收款登记给财务核对，提交后名单锁定。",
    });
    if (!confirmation.confirm) return;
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
    detail.value = undefined;
    uni.showToast({ title: "已提交财务核对", icon: "success" });
    await list();
  });
}
async function action(action: "return" | "post") {
  if (busy.value) return;
  const d = detail.value!;
  const payload: Record<string, unknown> = { revision: d.revision };
  if (action === "return") {
    if (!returnReason.value.trim()) {
      error.value = "请填写退回原因";
      return;
    }
    payload.reason = returnReason.value.trim();
  } else {
    if (!payMethod.value) {
      error.value = "请选择收款方式";
      return;
    }
    payload.pay_method_code = payMethod.value;
  }
  const result = await uni.showModal({
    title: "确认操作",
    content:
      action === "post"
        ? `确认收到交款 ¥${cash(sum.value)} 并核销关联的原账单？`
        : "退回班主任重新核对？",
  });
  if (!result.confirm) return;
  await run(async () => {
    await api.action(d.id, action, payload);
    detail.value = undefined;
    await list();
  });
}
function back() {
  detail.value = undefined;
  void run(list);
}
function filter(key: string) {
  status.value = key;
  page.value = 1;
  void run(list);
}
onLoad(query => {
  incomingIssue = typeof query?.issue_key === "string" ? query.issue_key : "";
});
onShow(() => {
  if (incomingIssue) {
    const key = incomingIssue;
    incomingIssue = "";
    void create(key);
  } else if (!detail.value) {
    void run(list);
  }
});
</script>
<template>
  <view class="page-shell collection-mobile">
    <view v-if="error" class="card problem"
      >{{ error }}<button size="mini" @tap="error = ''">关闭提示</button></view
    >
    <template v-if="!detail">
      <view class="card hero"
        ><text class="kicker">班级收款登记</text
        ><text class="title">按财务账单登记实际收款</text
        ><text class="muted"
          >提交后等待财务核对，财务确认后更新缴费状态。</text
        ></view
      >
      <scroll-view scroll-x class="chips"
        ><text
          v-for="s in statuses"
          :key="s.key"
          class="chip"
          :class="{ active: status === s.key }"
          @tap="filter(s.key)"
          >{{ s.name }}</text
        ></scroll-view
      >
      <view
        v-for="b in rows"
        :key="b.id"
        class="card pressable"
        @tap="open(b.id)"
        ><view class="between"
          ><text class="heading">{{ b.item_name }}</text
          ><text class="tag">{{ b.status_name }}</text></view
        ><view class="meta">{{ b.class_name }} · {{ b.period_label }}</view
        ><view v-if="b.remark" class="muted">{{ b.remark }}</view></view
      >
      <view v-if="!rows.length && !busy" class="empty muted">暂无收款登记</view
      ><view v-if="busy" class="empty muted">加载中…</view>
      <view v-if="total > 20" class="between pager"
        ><button
          size="mini"
          :disabled="page === 1 || busy"
          @tap="
            page--;
            run(list);
          "
        >
          上一页</button
        ><text>{{ page }}</text
        ><button
          size="mini"
          :disabled="page * 20 >= total || busy"
          @tap="
            page++;
            run(list);
          "
        >
          下一页
        </button></view
      >
      <view v-if="options?.can_manage" class="bottom"
        ><button class="btn-primary" :disabled="busy" @tap="create()">
          登记收款
        </button></view
      >
    </template>
    <template v-else>
      <view class="card"
        ><view class="between"
          ><text class="heading">{{ detail.status_name }}</text
          ><button size="mini" :disabled="busy" @tap="back">
            返回名单
          </button></view
        ><view v-if="detail.return_reason" class="problem"
          >退回原因：{{ detail.return_reason }}</view
        ><view v-if="detail.has_bill_changes" class="problem"
          >原账单已变化，请重新核对后提交；财务需退回重新核对。</view
        ><text class="label required">班级</text
        ><picker
          :disabled="!!detail.id || !!issueKey || !editable || busy"
          :range="options?.classes"
          range-key="name"
          @change="choose('class', $event)"
          ><view class="field">{{
            options?.classes.find((c) => c.id === detail?.class_id)?.name ||
            "请选择班级"
          }}</view></picker
        ><text class="label required">收费项目</text
        ><picker
          :disabled="headerLocked || !editable || busy"
          :range="options?.fee_items"
          range-key="name"
          @change="choose('item', $event)"
          ><view class="field">{{
            options?.fee_items.find((i) => i.id === detail?.fee_item_id)
              ?.name ||
            detail.item_name ||
            "选择财务已出账项目"
          }}</view></picker
        ><text class="label required">账单期间</text
        ><picker
          :disabled="headerLocked || !editable || busy"
          :range="options?.periods"
          range-key="label"
          @change="choose('period', $event)"
          ><view class="field">{{
            detail.period_label || "选择财务已有账单期间"
          }}</view></picker
        ><text class="label">交款说明</text
        ><input
          v-model="detail.remark"
          class="field"
          :disabled="!editable || busy"
          maxlength="500"
          placeholder="填写交款说明"

      /></view>
      <view class="card"
        ><text class="heading">本班学生账单</text>
        <view v-if="editable" class="muted"
          >未实际收款学生请先取消勾选，再提交财务。提交后登记锁定，财务退回后可修改。</view
        ><view v-if="!detail.lines.length" class="empty muted"
          >{{ editable ? "当前收费项目和期间没有可登记收款的学生" : "暂无收款明细" }}</view
        >
        <view v-for="l in detail.lines" :key="l.student_id" class="student"
          ><view class="between"
            ><view
              ><text class="heading">{{ l.student_name }}</text
              ><view class="muted">{{ l.student_no }}</view></view
            ><checkbox-group
              v-if="editable"
              @change="updateSelection(l, $event.detail.value.length > 0)"
              ><label
                ><checkbox
                  :value="l.student_id"
                  :checked="l.selected"
                  :disabled="
                    busy ||
                    (!l.selected &&
                      (!l.has_bill || Number(l.balance_amount) <= 0 || l.pending_review))
                  "
                />是否收款</label
              ></checkbox-group
            ><text v-else class="tag">{{
              l.payment_id ? "已入账" : "已登记"
            }}</text></view
          >
          <view class="amounts">
            <text class="muted">{{ editable ? "本期应收" : "登记时应收" }}</text>
            <text>¥{{ cash(l.receivable_amount) }}</text>
          </view>
          <view v-if="l.problem" class="problem">{{ l.problem }}</view>
          <text class="label">本次实收（元）</text>
          <input
            v-model="l.amount"
            type="digit"
            class="field"
            :disabled="!editable || busy || !l.selected"
          />
          <text class="label">收款日期</text>
          <picker
            mode="date"
            :value="l.collected_on"
            :end="today()"
            :disabled="!editable || busy || !l.selected"
            @change="l.collected_on = $event.detail.value"
          >
            <view class="field">{{ l.collected_on }}</view>
          </picker>
          <input
            v-model="l.remark"
            class="field"
            :disabled="!editable || busy || !l.selected"
            maxlength="255"
            placeholder="备注（选填）"
          />
          <template v-if="options?.can_review && l.bill_details?.length"
            ><button
              size="mini"
              class="source-button"
              @tap="expanded = expanded === l.student_id ? '' : l.student_id"
            >
              {{ expanded === l.student_id ? "收起" : "查看" }}关联账单（{{
                l.bill_details.length
              }}条）</button
            ><view v-if="expanded === l.student_id" class="source"
              ><view v-for="b in l.bill_details" :key="b.bill_line_id"
                >{{ b.bill_no
                }}<view class="muted"
                  >本次核销 ¥{{
                    cash(b.allocation_amount)
                  }}</view
                ></view
              ></view
            ></template>
          <view v-else-if="options?.can_review" class="muted">
            {{
              l.id
                ? l.bill_details
                  ? l.problem || "未找到这笔登记已关联的原账单明细"
                  : "当前账号未取得这笔登记的原账单明细"
                : l.has_bill
                  ? `已查到 ${l.bill_line_count} 条原账单明细，勾选学生并提交后建立关联。`
                  : "当前收费项目和期间下未查到原账单"
            }}
          </view>
        </view
        ><view class="total"
          >本次 {{ selected.length }} 人，实收合计 ¥{{ cash(sum) }}</view
        >
      </view>
      <view v-if="detail.can_review" class="card"
        ><text class="label required">财务收款方式</text
        ><picker
          :range="options?.pay_methods"
          range-key="name"
          @change="
            payMethod = options!.pay_methods[Number($event.detail.value)]!.id
          "
          ><view class="field">{{
            options?.pay_methods.find((m) => m.id === payMethod)?.name ||
            "请选择收款方式"
          }}</view></picker
        ><text class="label">退回原因</text
        ><textarea
          v-model="returnReason"
          class="field"
          maxlength="500"
          placeholder="退回重新核对时必填"
        />
      </view>
      <view v-if="editable || detail.can_review" class="bottom"
        ><template v-if="editable"
          ><button
            v-if="!detail.id"
            class="btn-ghost"
            :disabled="busy || !detail.period_key || !reminderTargets.length"
            @tap="remindUncollected"
          >
            一键催缴
          </button
          ><button
            class="btn-primary"
            :disabled="busy"
            @tap="submit"
          >
            提交财务
          </button></template
        ><template v-if="detail.can_review"
          ><button class="btn-ghost" :disabled="busy" @tap="action('return')">
            退回重核</button
          ><button
            class="btn-primary"
            :disabled="busy || !detail.can_post"
            @tap="action('post')"
          >
            确认收款
          </button></template
        ></view
      >
    </template>
  </view>
</template>
<style scoped>
.collection-mobile {
  padding-bottom: calc(180rpx + env(safe-area-inset-bottom));
}
.hero .kicker {
  display: block;
  font-size: 22rpx;
  color: var(--hq-muted);
}
.hero .title {
  display: block;
  margin: 8rpx 0 14rpx;
  font-size: 34rpx;
  font-weight: 700;
}
.heading {
  font-size: 30rpx;
  font-weight: 650;
}
.between {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
}
.between button {
  margin: 0;
}
.meta {
  margin-top: 16rpx;
}
.muted {
  color: var(--hq-muted);
  font-size: 24rpx;
  line-height: 1.7;
}
.tag {
  color: var(--hq-primary);
  font-size: 24rpx;
}
.problem {
  color: var(--hq-danger);
  font-size: 25rpx;
  line-height: 1.7;
}
.label {
  display: block;
  font-size: 24rpx;
  color: var(--hq-body);
  margin: 22rpx 0 8rpx;
}
.required::before {
  content: "* ";
  color: var(--hq-danger);
}
.field {
  box-sizing: border-box;
  width: 100%;
  height: auto;
  min-height: 72rpx;
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 16rpx;
  font-size: 28rpx;
}
.student {
  padding: 26rpx 0;
  border-bottom: 1rpx solid var(--hq-line);
}
.amounts {
  padding: 22rpx 0;
}
.amounts text {
  display: block;
}
.total {
  text-align: right;
  font-weight: 650;
  padding-top: 24rpx;
}
.source {
  padding: 16rpx;
  background: var(--hq-bg);
  border-radius: 16rpx;
  line-height: 1.8;
}
.source-button {
  margin: 20rpx 0 0;
}
.empty {
  text-align: center;
  color: var(--hq-muted);
  padding: 32rpx 0;
}
.pager {
  margin-top: 24rpx;
}
.bottom {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  padding: 20rpx 24rpx calc(20rpx + env(safe-area-inset-bottom));
  display: flex;
  gap: 14rpx;
  background: var(--hq-card);
  box-shadow: 0 -3rpx 20rpx #213c6610;
}
.bottom button {
  flex: 1;
  margin: 0;
  padding: 0 16rpx;
  font-size: 26rpx;
}
.chips {
  white-space: nowrap;
  margin: 18rpx 0;
}
.chip {
  display: inline-block;
  margin-right: 12rpx;
  padding: 10rpx 22rpx;
  color: var(--hq-body);
  background: var(--hq-card);
  border-radius: 999rpx;
  font-size: 24rpx;
}
.chip.active {
  color: var(--hq-primary);
  background: var(--hq-primary-soft);
  font-weight: 650;
}
</style>
