<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import type { UploadFile } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import { emitter } from "@/utils/mitt";
import { uploadFile, type FileItem } from "@/api/systemFile";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import WorkflowApprovalProgress from "@/components/workflow/WorkflowApprovalProgress.vue";
import {
  listClaims,
  exportClaims,
  getClaim,
  saveClaim,
  claimAction,
  type Reimbursement,
} from "@plugins/edu/web/src/api/eduReimbursement";

defineOptions({ name: "FinanceReimbursement" });
const route = useRoute();
const statuses: Record<string, string> = {
  draft: "草稿",
  pending: "审批中",
  approved: "已通过",
  rejected: "已驳回",
  cancelled: "已撤回",
};
const paymentStatuses: Record<string, string> = {
  unpaid: "未付款",
  partial: "部分付款",
  paid: "已付款",
  has_payment: "已有付款",
};
const query = reactive({
  keyword: "",
  status_code: "",
  payment_status: String(route.query.payment_status || ""),
  page: 1,
  page_size: 20,
  year: route.query.year
    ? Number(route.query.year)
    : (undefined as number | undefined),
});
const rows = ref<Reimbursement[]>([]),
  total = ref(0),
  loading = ref(false),
  busy = ref(false),
  uploading = ref(false);
const editor = ref(false),
  detailOpen = ref(false),
  paymentOpen = ref(false);
const selected = ref<Reimbursement>(),
  editingId = ref("");
const form = reactive({
  title: "",
  description: "",
  expense_date: "",
  amount: 0,
});
const attachments = ref<FileItem[]>([]);
const payment = reactive({
  request_no: "",
  paid_date: "",
  amount: 0,
  remark: "",
});
const comment = ref("");
const money = (value: unknown) =>
  Number(value || 0).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const canPay = computed(
  () =>
    selected.value?.status_code === "approved" &&
    Number(selected.value.unpaid_amount) > 0 &&
    hasPerms("finance_reimbursement:pay"),
);
async function attempt(action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  try {
    await action();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(getHttpErrorMessage(e, "操作失败，请重试"));
  } finally {
    busy.value = false;
  }
}
const exporting = ref(false);
async function downloadRows() {
  if (exporting.value) return;
  exporting.value = true;
  try {
    const { page, page_size, ...filters } = query;
    const blob = await exportClaims(filters);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url; link.download = "费用报销.xlsx"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (e) { ElMessage.error(getHttpErrorMessage(e, "导出失败，请重试")); }
  finally { exporting.value = false; }
}
async function load() {
  loading.value = true;
  try {
    const res = await listClaims(query);
    rows.value = res.data.list;
    total.value = res.data.total;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "报销记录加载失败"));
  } finally {
    loading.value = false;
  }
}
function search() {
  query.page = 1;
  void load();
}
function reset() {
  Object.assign(query, {
    keyword: "",
    status_code: "",
    payment_status: "",
    year: undefined,
    page: 1,
  });
  void load();
}
let detailRequest = 0;
async function openDetail(id: string) {
  const request = ++detailRequest;
  const result = await getClaim(id);
  if (request !== detailRequest) return;
  selected.value = result.data;
  comment.value = "";
  detailOpen.value = true;
}
function edit(row?: Reimbursement) {
  editingId.value = row?.id || "";
  Object.assign(form, {
    title: row?.title || "",
    description: row?.description || "",
    expense_date: row?.expense_date || today(),
    amount: Number(row?.amount || 0),
  });
  attachments.value = [...(row?.files || [])];
  editor.value = true;
}
async function upload(file: UploadFile) {
  if (!file.raw || uploading.value) return;
  if (attachments.value.length >= 10) {
    ElMessage.warning("最多上传10张单据或附件");
    return;
  }
  uploading.value = true;
  try {
    attachments.value.push(
      await uploadFile(file.raw, "finance_reimbursement_receipt"),
    );
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "单据上传失败"));
  } finally {
    uploading.value = false;
  }
}
async function persist(submit: boolean) {
  if (!form.title.trim() || !form.expense_date || form.amount <= 0) {
    ElMessage.warning("请填写报销事项、发生日期和大于0的金额");
    return;
  }
  if (submit && !attachments.value.length) {
    ElMessage.warning("请先上传纸质单据图片或附件");
    return;
  }
  await attempt(async () => {
    const res = await saveClaim(editingId.value, {
      ...form,
      file_ids: attachments.value.map((f) => f.id),
    });
    editingId.value = res.data.id;
    if (submit) await claimAction(res.data.id, "submit");
    editor.value = false;
    detailOpen.value = false;
    ElMessage.success(submit ? "已提交审批" : "草稿已保存");
    await load();
  });
}
async function review(taskId: string, approve: boolean) {
  if (!approve && !comment.value.trim()) {
    ElMessage.warning("请填写驳回原因");
    return;
  }
  await attempt(async () => {
    const id = selected.value!.id;
    await claimAction(id, `review/${taskId}`, {
      approve,
      comment: comment.value,
    });
    emitter.emit("workflowBusinessChanged", {
      business_type: "finance_reimbursement",
      business_id: id,
    });
    ElMessage.success(approve ? "审批已通过" : "已驳回修改");
    await openDetail(id);
    await load();
  });
}
async function withdraw() {
  await attempt(async () => {
    await ElMessageBox.confirm(
      "撤回后可修改并重新提交，是否撤回？",
      "撤回申请",
    );
    await claimAction(selected.value!.id, "withdraw");
    await openDetail(selected.value!.id);
    await load();
  });
}
function startPayment() {
  Object.assign(payment, {
    request_no: crypto.randomUUID(),
    paid_date: today(),
    amount: Number(selected.value!.unpaid_amount),
    remark: "",
  });
  paymentOpen.value = true;
}
async function pay() {
  await attempt(async () => {
    await claimAction(selected.value!.id, "payments", payment);
    paymentOpen.value = false;
    ElMessage.success("付款已登记");
    await openDetail(selected.value!.id);
    await load();
  });
}
onMounted(load);
watch(
  () => (route.path === "/finance/expense-claim" ? route.query.id : null),
  (id) => {
    if (typeof id !== "string") {
      ++detailRequest;
      return;
    }
    void openDetail(id).catch((error) =>
      ElMessage.error(getHttpErrorMessage(error, "报销详情加载失败")),
    );
  },
  { immediate: true },
);
</script>

<template>
  <ReListPresentation :register-context="false">
    <div class="reimbursement-page list-page list-presentation-container">
      <ReListHeading />
      <section class="erp-list-panel">
        <el-form class="erp-query-form" inline @submit.prevent="search">
          <el-form-item label="搜索"
            ><el-input
              v-model="query.keyword"
              placeholder="事项、申请人"
              clearable
          /></el-form-item>
          <el-form-item label="审批状态"
            ><el-select
              v-model="query.status_code"
              clearable
              style="width: 140px"
              ><el-option
                v-for="(label, key) in statuses"
                :key="key"
                :label="label"
                :value="key" /></el-select
          ></el-form-item>
          <el-form-item label="付款状态"
            ><el-select
              v-model="query.payment_status"
              clearable
              style="width: 140px"
              ><el-option
                v-for="(label, key) in paymentStatuses"
                :key="key"
                :label="label"
                :value="key" /></el-select
          ></el-form-item>
          <el-form-item v-if="query.year" label="付款年度"
            ><el-tag
              closable
              @close="
                query.year = undefined;
                search();
              "
              >{{ query.year }}年</el-tag
            ></el-form-item
          >
          <el-form-item
            ><div class="list-query-actions">
              <el-button type="primary" native-type="submit">查询</el-button
              ><el-button @click="reset">重置</el-button>
            </div></el-form-item
          >
        </el-form>
        <div class="list-toolbar">
          <el-button
            v-if="hasPerms('finance_reimbursement:create')"
            type="primary"
            @click="edit()"
            >申请报销</el-button
          ><ActionButton intent="download" :loading="exporting" @click="downloadRows">导出数据</ActionButton><span>金额单位：元</span>
        </div>
        <el-table v-loading="loading" :data="rows">
          <el-table-column prop="title" label="报销事项" min-width="210"
            ><template #default="{ row }"
              ><el-button
                link
                type="primary"
                @click="attempt(() => openDetail(row.id))"
                >{{ row.title }}</el-button
              >
            </template></el-table-column
          >
          <el-table-column
            prop="applicant_name_snapshot"
            label="申请人"
            min-width="110"
          />
          <el-table-column
            prop="expense_date"
            label="发生日期"
            min-width="120"
          />
          <el-table-column label="报销金额" min-width="130" align="right"
            ><template #default="{ row }">{{
              money(row.amount)
            }}</template></el-table-column
          >
          <el-table-column label="审批状态" min-width="110"
            ><template #default="{ row }"
              ><el-tag
                :type="
                  row.status_code === 'approved'
                    ? 'success'
                    : row.status_code === 'rejected'
                      ? 'danger'
                      : 'info'
                "
                >{{ statuses[row.status_code] }}</el-tag
              ></template
            ></el-table-column
          >
          <el-table-column label="付款状态" min-width="110"
            ><template #default="{ row }">{{
              row.status_code === "approved"
                ? paymentStatuses[row.payment_status]
                : "—"
            }}</template></el-table-column
          >
          <el-table-column label="已付款" min-width="120" align="right"
            ><template #default="{ row }">{{
              money(row.paid_amount)
            }}</template></el-table-column
          >
          <el-table-column label="待付款" min-width="120" align="right"
            ><template #default="{ row }">{{
              row.status_code === "approved" ? money(row.unpaid_amount) : "—"
            }}</template></el-table-column
          >
          <el-table-column label="操作" width="90" fixed="right"
            ><template #default="{ row }"
              ><el-button
                link
                type="primary"
                @click="attempt(() => openDetail(row.id))"
                >查看</el-button
              ></template
            ></el-table-column
          >
        </el-table>
        <ListPagination
          v-model:current-page="query.page"
          v-model:page-size="query.page_size"
          :total="total"
          @current-change="load"
          @size-change="search"
        />
      </section>
      <el-dialog
        v-model="editor"
        :title="editingId ? '修改报销申请' : '申请报销'"
        width="680px"
        :close-on-click-modal="false"
      >
        <el-form label-position="top">
          <el-form-item label="报销事项" required
            ><el-input
              v-model="form.title"
              maxlength="200"
              placeholder="例如：11月外出培训交通费"
          /></el-form-item>
          <div class="form-grid">
            <el-form-item label="费用发生日期" required
              ><el-date-picker
                v-model="form.expense_date"
                type="date"
                value-format="YYYY-MM-DD" /></el-form-item
            ><el-form-item label="报销金额（元）" required
              ><el-input-number
                v-model="form.amount"
                :min="0"
                :precision="2"
                :controls="false"
            /></el-form-item>
          </div>
          <el-form-item label="事项说明"
            ><el-input
              v-model="form.description"
              type="textarea"
              :rows="3"
              maxlength="2000"
          /></el-form-item>
          <el-form-item label="纸质单据图片／附件" required
            ><el-upload
              action="#"
              :auto-upload="false"
              :show-file-list="false"
              accept="image/jpeg,image/png,image/webp,application/pdf"
              :disabled="uploading"
              :on-change="upload"
              ><el-button :loading="uploading">上传单据</el-button
              ><template #tip
                ><div class="muted">
                  最多10个文件，支持图片、PDF，单个不超过20MB。
                </div></template
              ></el-upload
            ></el-form-item
          >
          <div
            v-for="(f, index) in attachments"
            :key="f.id"
            class="attachment-row"
          >
            <el-link :href="f.url" target="_blank">{{ f.file_name }}</el-link
            ><el-button link type="danger" @click="attachments.splice(index, 1)"
              >移除</el-button
            >
          </div>
        </el-form>
        <template #footer
          ><el-button @click="editor = false">取消</el-button
          ><el-button
            :loading="busy"
            :disabled="uploading"
            @click="persist(false)"
            >保存草稿</el-button
          ><el-button
            type="primary"
            :loading="busy"
            :disabled="uploading"
            @click="persist(true)"
            >提交审批</el-button
          ></template
        >
      </el-dialog>
      <el-drawer
        v-model="detailOpen"
        title="报销详情"
        size="760px"
        destroy-on-close
      >
        <template v-if="selected">
          <h2>{{ selected.title }}</h2>
          <div class="detail-summary">
            <div>
              <span>申请报销</span
              ><strong>¥{{ money(selected.amount) }}</strong>
            </div>
            <div>
              <span>已付款</span
              ><strong>¥{{ money(selected.paid_amount) }}</strong>
            </div>
            <div>
              <span>审批状态</span
              ><strong>{{ statuses[selected.status_code] }}</strong>
            </div>
          </div>
          <el-descriptions :column="2" border
            ><el-descriptions-item label="申请人">{{
              selected.applicant_name_snapshot
            }}</el-descriptions-item
            ><el-descriptions-item label="发生日期">{{
              selected.expense_date
            }}</el-descriptions-item
            ><el-descriptions-item label="付款状态">{{
              selected.status_code === "approved"
                ? paymentStatuses[selected.payment_status]
                : "待审批通过"
            }}</el-descriptions-item
            ><el-descriptions-item label="事项说明" :span="2">{{
              selected.description || "—"
            }}</el-descriptions-item></el-descriptions
          >
          <h3>报销单据</h3>
          <div class="receipt-grid">
            <div v-for="f in selected.files" :key="f.id">
              <el-image
                v-if="f.file_kind === 'image'"
                :src="f.url"
                :preview-src-list="
                  selected.files
                    .filter((x) => x.file_kind === 'image')
                    .map((x) => x.url)
                "
                fit="cover"
              /><el-link :href="f.url" target="_blank">{{
                f.file_name
              }}</el-link>
            </div>
          </div>
          <el-empty
            v-if="!selected.files.length"
            description="尚未上传单据"
            :image-size="55"
          />
          <div class="detail-actions">
            <el-button
              v-if="selected.can_edit"
              type="primary"
              @click="edit(selected)"
              >修改申请</el-button
            ><el-button
              v-if="selected.can_edit"
              :loading="busy"
              @click="
                attempt(async () => {
                  await claimAction(selected!.id, 'submit');
                  await openDetail(selected!.id);
                  await load();
                })
              "
              >提交审批</el-button
            ><el-button
              v-if="selected.can_withdraw"
              :loading="busy"
              @click="withdraw"
              >撤回申请</el-button
            ><el-button v-if="canPay" type="primary" @click="startPayment"
              >登记付款</el-button
            >
          </div>
          <div v-if="selected.tasks.length" class="review-panel">
            <h3>当前审批 · {{ selected.tasks[0].name }}</h3>
            <el-input
              v-model="comment"
              type="textarea"
              placeholder="审批意见（驳回时必填）"
              maxlength="500"
            />
            <div class="detail-actions">
              <el-button
                type="primary"
                :loading="busy"
                @click="review(selected.tasks[0].id, true)"
                >通过</el-button
              ><el-button
                type="danger"
                plain
                :loading="busy"
                @click="review(selected.tasks[0].id, false)"
                >驳回修改</el-button
              >
            </div>
          </div>
          <WorkflowApprovalProgress
            :key="
              selected.id +
              selected.status_code +
              selected.tasks.map((t) => t.id).join()
            "
            :items="selected.timeline"
          />
          <template v-if="selected.payments.length"
            ><h3>付款记录</h3>
            <el-table :data="selected.payments"
              ><el-table-column
                prop="paid_date"
                label="付款日期" /><el-table-column
                label="付款金额"
                align="right"
                ><template #default="{ row }">{{
                  money(row.amount)
                }}</template></el-table-column
              ><el-table-column prop="remark" label="备注" /></el-table
          ></template>
        </template>
      </el-drawer>
      <el-dialog
        v-model="paymentOpen"
        title="登记付款"
        width="460px"
        :close-on-click-modal="false"
        ><div class="payment-total">
          待付款 <strong>¥{{ money(selected?.unpaid_amount) }}</strong>
        </div>
        <el-form label-position="top"
          ><el-form-item label="本次付款金额（元）" required
            ><el-input-number
              v-model="payment.amount"
              :min="0"
              :max="Number(selected?.unpaid_amount || 0)"
              :precision="2"
              :controls="false" /></el-form-item
          ><el-form-item label="实际付款日期" required
            ><el-date-picker
              v-model="payment.paid_date"
              value-format="YYYY-MM-DD"
              type="date" /></el-form-item
          ><el-form-item label="付款备注／流水参考"
            ><el-input
              v-model="payment.remark"
              maxlength="500" /></el-form-item></el-form
        ><template #footer
          ><el-button @click="paymentOpen = false">取消</el-button
          ><el-button
            type="primary"
            :loading="busy"
            :disabled="!payment.amount || !payment.paid_date"
            @click="pay"
            >确认已付款</el-button
          ></template
        ></el-dialog
      >
    </div>
  </ReListPresentation>
</template>

<style scoped>
.page-heading {
  margin-bottom: 16px;
}
.page-heading h2 {
  font-size: 22px;
  margin: 0 0 8px;
}
.page-heading p,
.muted {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.erp-list-panel {
  background: var(--el-bg-color);
  border-radius: 8px;
  padding: 20px;
}
.list-toolbar,
.attachment-row,
.detail-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 16px 0;
}
.list-toolbar span {
  margin-left: auto;
  color: var(--el-text-color-secondary);
}
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}
.attachment-row {
  justify-content: space-between;
}
.detail-summary {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
  padding: 20px;
  margin: 20px 0;
}
.detail-summary span,
.detail-summary strong {
  display: block;
}
.detail-summary span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}
.detail-summary strong {
  font-size: 20px;
}
.receipt-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}
.receipt-grid .el-image {
  width: 100%;
  height: 130px;
  border-radius: 6px;
}
.receipt-grid .el-link {
  display: block;
  word-break: break-all;
}
.review-panel {
  padding: 16px;
  background: var(--el-color-primary-light-9);
  border-radius: 8px;
}
.payment-total {
  display: flex;
  justify-content: space-between;
  padding: 16px;
  background: var(--el-fill-color-light);
  margin-bottom: 20px;
}
.payment-total strong {
  font-size: 22px;
}
</style>
