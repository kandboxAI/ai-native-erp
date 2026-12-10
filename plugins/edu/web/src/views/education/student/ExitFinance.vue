<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getStudentExitFinance,
  createStudentExitRefund,
  processStudentExit,
  type ExitFinance
} from "@plugins/edu/web/src/api/education";

const props = defineProps<{ exitId: string; pending: boolean }>();
const emit = defineEmits<{ (e: "changed"): void }>();
const router = useRouter();
const loading = ref(false),
  saving = ref(false),
  error = ref("");
const data = ref<ExitFinance>();
const sourceIndex = ref<number>();
const source = computed(() =>
  sourceIndex.value == null ? undefined : data.value?.sources[sourceIndex.value]
);
const form = reactive({ amount: 0, reason: "", refund_method_code: "" });
const required = ref<boolean>();
const note = ref("");
let requestKey = crypto.randomUUID();
const labels: Record<string, string> = {
  pending_approval: "待财务处理",
  approved: "已批准，待退款",
  refunded: "已退款",
  rejected: "已驳回或作废"
};
const money = (value: unknown) => Number(value || 0).toFixed(2);
const emptyReason = computed(() => {
  const summary = data.value?.source_summary;
  if (!summary)
    return "没有符合条件的退费来源，请核对收款、核销项目与已有退费记录。";
  if (!summary.has_account)
    return "该学生尚未关联收费账户，因此没有可查询的原收款。";
  if (!summary.successful_payment_count)
    return "收费账户下暂无成功收款。只有账单、未支付或已作废的收款不会列入。";
  if (!summary.refundable_allocation_count)
    return "已有成功收款，但无可用预收余额，也未找到核销到允许退费项目的有效款项。请核对核销记录及收费项目的‘是否可退’设置。";
  return "已找到允许退费项目的收款，但扣除已退款和在途退费后，可退余额为零。请核对已有退费记录。";
});

async function load() {
  const id = props.exitId;
  loading.value = true;
  error.value = "";
  data.value = undefined;
  sourceIndex.value = undefined;
  required.value = undefined;
  try {
    const result = await getStudentExitFinance(id);
    if (props.exitId === id) data.value = result.data;
  } catch (e) {
    error.value = getHttpErrorMessage(e, "财务核查加载失败");
  } finally {
    loading.value = false;
  }
}
watch(() => props.exitId, load, { immediate: true });
watch(source, () => {
  form.amount = 0;
});
watch(
  () => [sourceIndex.value, form.amount, form.reason, form.refund_method_code],
  () => {
    requestKey = crypto.randomUUID();
  }
);

async function create() {
  if (
    !source.value ||
    form.amount <= 0 ||
    form.amount > Number(source.value.refundable_amount) ||
    !form.reason.trim()
  ) {
    message("请选择原收款及项目，填写核定退费金额和原因", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    await createStudentExitRefund(props.exitId, {
      request_key: requestKey,
      payment_id: source.value.payment_id,
      bill_line_id: source.value.bill_line_id,
      amount: form.amount,
      reason: form.reason.trim(),
      refund_method_code: form.refund_method_code || null
    });
    message("退费单已生成，实际退款请在退费记录中继续办理", {
      type: "success"
    });
    form.reason = "";
    await load();
    emit("changed");
  } catch (e) {
    message(getHttpErrorMessage(e, "生成退费单失败"), { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function confirm() {
  if (required.value === undefined || !note.value.trim()) {
    message("请选择是否需要退费并填写核定意见", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    await processStudentExit(props.exitId, "confirm", {
      department: "finance",
      approved: true,
      is_refund_required: required.value,
      note: note.value.trim()
    });
    message("财务已确认，待退款项继续独立跟进", { type: "success" });
    note.value = "";
    emit("changed");
  } catch (e) {
    message(getHttpErrorMessage(e, "财务确认失败"), { type: "error" });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <section v-loading="loading" class="exit-finance">
    <header class="finance-heading">
      <div>
        <span class="section-eyebrow">离校联办 · 财务</span>
        <h3>费用核查与退费</h3>
        <p>先核查欠费，再核定退费；实际退款独立跟进。</p>
      </div>
      <el-button data-action="primary" :disabled="saving || loading" @click="load"
        >刷新核查</el-button
      >
    </header>
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      :closable="false"
      show-icon
    />
    <template v-else-if="data">
      <div class="finance-overview">
        <div
          class="overview-item"
          :class="{ 'has-debt': Number(data.outstanding_amount) > 0 }"
        >
          <span>当前欠费</span
          ><strong
            >{{ money(data.outstanding_amount) }}<small>元</small></strong
          >
          <p>
            {{
              Number(data.outstanding_amount) > 0
                ? "请先处理欠费，再确认通过"
                : "当前无欠费，可继续核定"
            }}
          </p>
        </div>
        <div class="overview-item">
          <span>可选退费来源</span
          ><strong>{{ data.sources.length }}<small>项</small></strong>
          <p>成功收款中仍有可退余额的款项</p>
        </div>
        <div class="overview-item">
          <span>本次离校退费单</span
          ><strong>{{ data.refunds.length }}<small>笔</small></strong>
          <p>生成单据后，退款进度独立跟进</p>
        </div>
      </div>
      <div class="finance-workspace">
        <section class="finance-panel">
          <div class="panel-heading">
            <span class="step-number">1</span>
            <div>
              <h4>核定退费</h4>
              <p>资金可退上限不等于应退金额，请按实际情况核定。</p>
            </div>
          </div>
          <template v-if="pending && hasPerms('ar_refund:manage')">
            <div v-if="!data.sources.length" class="source-empty" role="status">
              <strong>暂无可选退费来源</strong>
              <p>{{ emptyReason }}</p>
              <el-button
                data-action="view"
                v-if="hasPerms('ar_payment:list')"
                text
                type="primary"
                @click="router.push('/education/payment-record')"
                >查看缴费记录</el-button
              >
            </div>
            <el-form
              v-else
              label-position="top"
              :disabled="saving"
              class="refund-form"
            >
              <el-form-item label="原收款／收费项目" required>
                <el-select
                  v-model="sourceIndex"
                  filterable
                  clearable
                  placeholder="请选择需要核定退费的收款和项目"
                  class="full-width"
                >
                  <el-option
                    v-for="(item, index) in data.sources"
                    :key="`${item.payment_id}:${item.bill_line_id}`"
                    :value="index"
                    :label="`${item.item_name} · ${item.payment_no} · 上限 ${money(item.refundable_amount)} 元`"
                  />
                </el-select>
              </el-form-item>
              <div v-if="source" class="source-detail">
                <span>{{
                  source.bill_no ? `账单 ${source.bill_no}` : "未核销预收款"
                }}</span
                ><strong
                  >可退上限 ¥{{ money(source.refundable_amount) }}</strong
                >
              </div>
              <div class="form-pair">
                <el-form-item label="核定退费金额（元）" required
                  ><el-input-number
                    v-model="form.amount"
                    :min="0"
                    :precision="2"
                    :max="Number(source?.refundable_amount || 0)"
                    :disabled="!source"
                    controls-position="right"
                    class="full-width"
                /></el-form-item>
                <el-form-item label="退款方式"
                  ><el-select
                    v-model="form.refund_method_code"
                    clearable
                    placeholder="原路退回"
                    class="full-width"
                    ><el-option label="微信" value="wechat" /><el-option
                      label="支付宝"
                      value="alipay" /><el-option
                      label="银行转账"
                      value="bank_transfer" /><el-option
                      label="现金"
                      value="cash" /><el-option
                      label="刷卡"
                      value="pos" /></el-select
                ></el-form-item>
              </div>
              <el-form-item label="退费原因" required
                ><el-input
                  v-model="form.reason"
                  type="textarea"
                  :rows="3"
                  maxlength="1000"
                  show-word-limit
                  placeholder="说明退费项目、核定依据及金额"
              /></el-form-item>
              <el-button
                data-action="primary"
                type="primary"
                :loading="saving"
                :disabled="!source || form.amount <= 0 || !form.reason.trim()"
                @click="create"
                >生成退费单</el-button
              >
            </el-form>
          </template>
          <div class="refund-list-heading">
            <h4>已关联退费单</h4>
            <el-button
              data-action="view"
              v-if="hasPerms('ar_refund:list')"
              link
              type="primary"
              @click="router.push('/education/refund-record')"
              >查看退费记录 →</el-button
            >
          </div>
          <el-table
            :data="data.refunds"
            empty-text="本次离校尚未生成退费单"
            size="default"
          >
            <el-table-column
              prop="refund_no"
              label="退费单号"
              min-width="170"
              show-overflow-tooltip
            />
            <el-table-column
              label="核定金额（元）"
              min-width="130"
              align="right"
              ><template #default="{ row }">{{
                money(row.amount)
              }}</template></el-table-column
            >
            <el-table-column label="退费进度" min-width="150"
              ><template #default="{ row }"
                ><el-tag
                  :type="
                    row.status_code === 'refunded'
                      ? 'success'
                      : row.status_code === 'rejected'
                        ? 'danger'
                        : 'warning'
                  "
                  effect="light"
                  >{{ labels[row.status_code] || row.status_code }}</el-tag
                ></template
              ></el-table-column
            >
          </el-table>
        </section>
        <section class="finance-panel confirmation-panel">
          <div class="panel-heading">
            <span class="step-number">2</span>
            <div>
              <h4>财务确认</h4>
              <p>核定结论后，提交本次财务核查结果。</p>
            </div>
          </div>
          <el-alert
            v-if="Number(data.outstanding_amount) > 0"
            title="当前仍有欠费，暂不能确认通过"
            type="warning"
            :closable="false"
            show-icon
            class="confirmation-alert"
          />
          <el-form v-if="pending" label-position="top" :disabled="saving">
            <el-form-item label="是否需要退费" required
              ><el-select
                v-model="required"
                placeholder="请选择财务核定结果"
                class="full-width"
                ><el-option label="无需退费" :value="false" /><el-option
                  label="需要退费，已生成退费单"
                  :value="true" /></el-select
            ></el-form-item>
            <el-form-item label="核定意见" required
              ><el-input
                v-model="note"
                type="textarea"
                :rows="4"
                maxlength="1000"
                show-word-limit
                placeholder="填写欠费核查结果及退费核定意见"
            /></el-form-item>
            <p class="confirmation-hint">
              需要退费时，生成有效退费单即可确认；无需等待实际退款完成。
            </p>
            <el-button
              data-action="success"
              type="primary"
              :loading="saving"
              :disabled="
                Number(data.outstanding_amount) > 0 ||
                required === undefined ||
                !note.trim()
              "
              @click="confirm"
              >财务确认通过</el-button
            >
          </el-form>
          <el-empty
            v-else
            description="离校申请已结束，财务核查只读"
            :image-size="64"
          />
        </section>
      </div>
    </template>
  </section>
</template>

<style scoped>
.exit-finance {
  margin-bottom: 24px;
  color: var(--el-text-color-primary);
}
.finance-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}
.section-eyebrow {
  font-size: 12px;
  color: var(--el-color-primary);
  font-weight: 600;
}
h3 {
  margin: 6px 0;
  font-size: 20px;
  font-weight: 600;
}
h4 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}
p {
  margin: 6px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.65;
}
.finance-overview {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-fill-color-light);
  margin-bottom: 20px;
  overflow: hidden;
}
.overview-item {
  padding: 20px 24px;
}
.overview-item + .overview-item {
  border-left: 1px solid var(--el-border-color-lighter);
}
.overview-item > span {
  font-size: 13px;
  color: var(--el-text-color-regular);
}
.overview-item > strong {
  display: block;
  margin-top: 10px;
  font-size: 28px;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
  font-weight: 600;
}
.overview-item small {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  font-weight: 400;
}
.has-debt > strong {
  color: var(--el-color-danger);
}
.finance-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1.6fr) minmax(310px, 1fr);
  gap: 20px;
  align-items: start;
}
.finance-panel {
  min-width: 0;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  padding: 24px;
  background: var(--el-bg-color);
}
.panel-heading {
  display: flex;
  gap: 12px;
  margin-bottom: 22px;
  align-items: flex-start;
}
.step-number {
  display: flex;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  font-weight: 600;
}
.full-width {
  width: 100%;
}
.form-pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
.source-detail {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
  margin: -6px 0 20px;
  padding: 12px;
  border-radius: 6px;
  background: var(--el-fill-color-light);
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.source-detail strong {
  color: var(--el-color-primary);
}
.source-empty {
  padding: 20px;
  border: 1px dashed var(--el-border-color);
  border-radius: 8px;
  background: var(--el-fill-color-light);
}
.source-empty strong {
  font-size: 14px;
}
.source-empty .el-button {
  padding-left: 0;
  margin-top: 8px;
}
.refund-list-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 28px 0 12px;
}
.confirmation-hint {
  margin-bottom: 20px;
}
.confirmation-alert {
  margin-bottom: 20px;
}
@media (max-width: 1100px) {
  .finance-workspace {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 640px) {
  .finance-overview,
  .form-pair {
    grid-template-columns: 1fr;
  }
  .overview-item + .overview-item {
    border-left: 0;
    border-top: 1px solid var(--el-border-color-lighter);
  }
  .finance-panel {
    padding: 16px;
  }
  .finance-heading {
    align-items: flex-start;
  }
}
</style>
