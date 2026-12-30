<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage } from "element-plus";
import { getFileUrl } from "@/api/systemFile";
import { getHttpErrorMessage } from "@/utils/http";
import {
  selfEmployeeApi,
  type SelfExpenseRecord,
  type SelfSoftwareClaim
} from "@plugins/mini/web/src/api/mini";

const route = useRoute();
const loading = ref(false);
const saving = ref(false);
const checked = ref(false);
const errorText = ref("");
const expense = ref<SelfExpenseRecord | null>(null);
const software = ref<SelfSoftwareClaim | null>(null);
const doneText = ref("");

const requestId = computed(() => String(route.query.request_id || ""));
const claimId = computed(() => String(route.query.software_claim_id || ""));

const expenseStatus: Record<string, string> = {
  awaiting_confirmation: "待确认",
  approved: "待提交",
  preparing: "准备中",
  submitted: "已提交",
  pending_payment: "待付款",
  paid: "已付款",
  rejected: "已驳回",
  expired: "已过期",
  superseded: "已失效"
};
const softwareStatus: Record<string, string> = {
  ready: "待核对",
  approved: "已确认",
  applied: "已写入工资",
  preparing: "准备中",
  superseded: "已失效"
};
const sourceLabels: Record<string, string> = {
  wechat: "微信",
  alipay: "支付宝",
  bank_card: "信用卡",
  invoice: "Invoice"
};

const expenseReady = computed(() => {
  const row = expense.value;
  if (!row || row.reimbursement_id) return false;
  return row.status === "awaiting_confirmation" || row.status === "approved";
});
const softwareReady = computed(() => software.value?.status === "ready");

function dropDuplicateSearch() {
  const hash = window.location.hash;
  if (!hash.includes("?")) return;
  const url = new URL(window.location.href);
  if (!url.searchParams.has("request_id") && !url.searchParams.has("software_claim_id"))
    return;
  url.searchParams.delete("request_id");
  url.searchParams.delete("software_claim_id");
  const next = `${url.pathname}${url.search}${url.hash}`;
  window.history.replaceState(window.history.state, "", next);
}

let loadVersion = 0;
async function load() {
  const version = ++loadVersion;
  const request = requestId.value;
  const claim = claimId.value;
  loading.value = true;
  errorText.value = "";
  doneText.value = "";
  checked.value = false;
  expense.value = null;
  software.value = null;
  try {
    if (Boolean(request) === Boolean(claim)) {
      errorText.value = "请一次打开一份有效的报销申请。";
      return;
    }
    if (request) {
      const row = await selfEmployeeApi.getRequest(request);
      if (version === loadVersion) expense.value = row;
    } else {
      const row = await selfEmployeeApi.getSoftwareClaim(claim);
      if (version === loadVersion) software.value = row;
    }
  } catch (error) {
    if (version === loadVersion) errorText.value = getHttpErrorMessage(error, "确认内容加载失败");
  } finally {
    if (version === loadVersion) loading.value = false;
  }
}

async function openFile(id: string) {
  try {
    const result = await getFileUrl(id);
    if (result.code === 0 && result.data?.url) {
      window.open(result.data.url, "_blank", "noopener,noreferrer");
      return;
    }
    ElMessage.error(result.message || "暂时无法打开原件");
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "暂时无法打开原件"));
  }
}

async function confirmExpense() {
  const id = expense.value?.request_id;
  if (!checked.value || !id || id !== requestId.value || saving.value) return;
  saving.value = true;
  try {
    await selfEmployeeApi.approve(id);
    await selfEmployeeApi.submit(id);
    doneText.value = "已确认并提交报销，请等待管理员处理。";
    ElMessage.success(doneText.value);
    await load();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "确认失败"));
  } finally {
    saving.value = false;
  }
}

async function confirmSoftware() {
  if (!checked.value || !claimId.value || software.value?.claim_id !== claimId.value || saving.value) return;
  saving.value = true;
  try {
    await selfEmployeeApi.approveSoftwareClaim(claimId.value);
    doneText.value = "已确认。若当月工资尚未核算，核算时会自动带入。";
    ElMessage.success("已确认，待工资核算写入");
    await load();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "确认失败"));
  } finally {
    saving.value = false;
  }
}

onMounted(() => {
  dropDuplicateSearch();
  void load();
});
watch([requestId, claimId], () => void load());
</script>

<template>
  <section class="confirm-page" v-loading="loading">
    <header class="confirm-head">
      <h1>报销确认</h1>
      <p>请核对 AI 整理的内容。确认后才会生成报销单或写入工资。</p>
    </header>
    <el-alert v-if="errorText" :title="errorText" type="error" show-icon :closable="false" />
    <el-alert v-if="doneText" :title="doneText" type="success" show-icon :closable="false" />

    <el-card v-if="expense" shadow="never">
      <template #header>费用报销</template>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="事由">{{ expense.subject }}</el-descriptions-item>
        <el-descriptions-item label="金额">{{ expense.amount }} 元</el-descriptions-item>
        <el-descriptions-item label="发生日期">{{ expense.occurred_on }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{
          expenseStatus[expense.status] || expense.status
        }}</el-descriptions-item>
        <el-descriptions-item v-if="expense.org_name" label="组织">{{
          expense.org_name
        }}</el-descriptions-item>
        <el-descriptions-item v-if="expense.employee_name" label="报销人">{{
          expense.employee_name
        }}</el-descriptions-item>
      </el-descriptions>
      <h2>发票原件</h2>
      <p v-if="!expense.attachments?.length">尚未看到已上传的发票。</p>
      <p v-for="file in expense.attachments || []" :key="file.id">
        <el-button link type="primary" @click="openFile(file.id)">{{ file.file_name }}</el-button>
      </p>
      <p v-if="expense.reimbursement_id" class="hint">这笔申请已经生成报销单，无需再次确认。</p>
      <p v-else-if="expense.status === 'preparing'" class="hint">
        发票还没上传完整。请让 AI 继续上传，然后再打开确认链接。
      </p>
      <p v-else-if="expense.status === 'expired'" class="hint">申请已过期，请让 AI 重新发起。</p>
      <div v-else-if="expenseReady" class="confirm-actions">
        <el-checkbox v-model="checked">我已核对发票、金额和事由</el-checkbox>
        <el-button type="primary" :disabled="!checked" :loading="saving" @click="confirmExpense">
          确认并提交报销
        </el-button>
      </div>
    </el-card>

    <el-card v-if="software" shadow="never">
      <template #header>软件报销</template>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="工资月">{{ software.period_month }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{
          softwareStatus[software.status] || software.status
        }}</el-descriptions-item>
        <el-descriptions-item label="申报合计">{{ software.claimed_amount }} 元</el-descriptions-item>
        <el-descriptions-item label="计入工资">{{ software.applied_amount }} 元</el-descriptions-item>
      </el-descriptions>
      <h2>消费明细</h2>
      <el-table :data="software.items || []" size="small">
        <el-table-column prop="occurred_on" label="扣款/交易日" width="120" />
        <el-table-column prop="billing_month" label="所属工资月" width="110" />
        <el-table-column prop="merchant_name" label="商户" />
        <el-table-column label="来源" width="100">
          <template #default="{ row }">{{ sourceLabels[row.source_code] || row.source_code }}</template>
        </el-table-column>
        <el-table-column prop="amount" label="金额" width="110" />
      </el-table>
      <h2>凭证原件</h2>
      <p v-if="!software.attachments?.length">尚未看到已上传的凭证。</p>
      <p v-for="file in software.attachments || []" :key="file.id">
        <el-button link type="primary" @click="openFile(file.id)">{{ file.file_name }}</el-button>
      </p>
      <p v-if="software.status === 'preparing'" class="hint">凭证还没上传完整。请让 AI 继续上传后再确认。</p>
      <p v-else-if="software.status === 'approved' || software.status === 'applied'" class="hint">
        {{ software.status === "applied" ? "已写入当月工资。" : "已确认，核算工资时会带入。" }}
      </p>
      <div v-else-if="softwareReady" class="confirm-actions">
        <el-checkbox v-model="checked">我已核对凭证、明细和金额</el-checkbox>
        <el-button type="primary" :disabled="!checked" :loading="saving" @click="confirmSoftware">
          确认
        </el-button>
      </div>
    </el-card>
  </section>
</template>

<style scoped>
.confirm-page {
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.confirm-head h1 {
  margin: 0 0 8px;
  font-size: 20px;
}
.confirm-head p,
.hint {
  margin: 0;
  color: var(--el-text-color-secondary);
}
h2 {
  margin: 16px 0 8px;
  font-size: 14px;
}
.confirm-actions {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 16px;
  margin-top: 16px;
}
</style>
