<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import dayjs from "dayjs";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import {
  ledgerSaveReceipt,
  ledgerDeleteReceipt,
  ledgerGet,
  ledgerSave,
  ledgerDelete,
  ledgerWithdraw,
  ledgerUpload,
  ledgerTemplate,
  money,
  type LedgerRow,
} from "../../../api/eduFeeLedger";
const route = useRoute(),
  mode = computed(() => String(route.meta.ledgerMode || "bills")),
  title = computed(
    () =>
      ({
        bills: "学期学费账单",
        receipts: "学费收款导入",
        students: "学费台账总览",
      })[mode.value],
  ),
  canEdit = computed(() => hasPerms("education:fee-ledger:manage"));
const classes = ref<{ id: string; name: string }[]>([]),
  majors = ref<{ id: string; name: string }[]>([]);
const terms = ref<{ id: string; name: string }[]>([]),
  rows = ref<LedgerRow[]>([]),
  totals = ref<LedgerRow>({}),
  total = ref(0),
  page = ref(1),
  size = ref(20),
  loading = ref(false),
  busy = ref(false);
const query = reactive({
  term_id: "",
  keyword: "",
  class_id: "",
  major_id: "",
  status: "",
  amount_filter: ["paid", "arrears", "work_study"].includes(
    String(route.query.amount_filter || ""),
  )
    ? String(route.query.amount_filter)
    : "",
});
async function run(fn: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  try {
    await fn();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(getHttpErrorMessage(e));
  } finally {
    busy.value = false;
  }
}
async function load() {
  loading.value = true;
  try {
    const r = await ledgerGet("/list", {
      mode: mode.value,
      ...query,
      term_id: query.term_id || undefined,
      class_id: query.class_id || undefined,
      major_id: query.major_id || undefined,
      page: page.value,
      page_size: size.value,
    });
    rows.value = r.data.rows;
    totals.value = r.data.totals;
    total.value = r.data.total;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    loading.value = false;
  }
}
function search() {
  page.value = 1;
  load();
}
watch([mode, () => route.query.amount_filter], () => {
  Object.assign(query, {
    term_id: "",
    keyword: "",
    class_id: "",
    major_id: "",
    status: "",
    amount_filter: ["paid", "arrears", "work_study"].includes(
      String(route.query.amount_filter || ""),
    )
      ? String(route.query.amount_filter)
      : "",
  });
  search();
});
onMounted(async () => {
  try {
    const options = (await ledgerGet("/options")).data;
    terms.value = options.terms;
    classes.value = options.classes;
    majors.value = options.majors;
    await load();
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  }
});
const errorPage = ref(1);
const errorGroups = computed(() => {
  const counts = new Map<string, number>();
  for (const e of preview.value?.errors || [])
    counts.set(e.message, (counts.get(e.message) || 0) + 1);
  return Array.from(counts, ([message, count]) => ({ message, count }));
});
const statisticsHint = "表中“合计缴费金额”统计到这一天，不是缴费截止日。";
const futureDate = (value: Date) =>
  value.getTime() > dayjs().endOf("day").valueOf();
const importOpen = ref(false),
  fileInput = ref<HTMLInputElement>(),
  file = ref<File>(),
  preview = ref<LedgerRow>(),
  previewPage = ref(1),
  kind = ref("bill"),
  importTerm = ref(""),
  cutoff = ref(dayjs().format("YYYY-MM-DD"));
function startImport() {
  kind.value = mode.value === "receipts" ? "cash" : "bill";
  importTerm.value = query.term_id;
  cutoff.value = dayjs().format("YYYY-MM-DD");
  file.value = undefined;
  preview.value = undefined;

  importOpen.value = true;
}
function invalidate() {
  preview.value = undefined;
}
function pickFile(e: Event) {
  const el = e.target as HTMLInputElement;
  file.value = el.files?.[0];
  el.value = "";
  invalidate();
  checkFile();
}
async function checkFile() {
  await run(async () => {
    if (!file.value) return;
    if (kind.value === "bill" && (!importTerm.value || !cutoff.value))
      throw new Error("请先选择学期及已缴金额统计日期");
    preview.value = (
      await ledgerUpload(
        file.value,
        true,
        kind.value,
        importTerm.value,
        cutoff.value,
      )
    ).data;
    previewPage.value = 1;
    errorPage.value = 1;
  });
}
async function commitImport() {
  await run(async () => {
    if (!file.value || !preview.value) return;
    await ElMessageBox.confirm(
      `确认导入 ${preview.value.rows.length} 条${kind.value === "bill" ? "学期账单并自动使用已有未分配余额" : "新增收款并自动冲抵历史欠费"}？`,
      "确认导入",
      { type: "warning" },
    );
    const r = await ledgerUpload(
      file.value,
      false,
      kind.value,
      importTerm.value,
      cutoff.value,
    );
    ElMessage.success(
      `已导入 ${r.data.count} 条${Number(r.data.balance_applied) > 0 ? `，自动抵扣余额 ${money(r.data.balance_applied)} 元` : ""}`,
    );
    importOpen.value = false;
    await load();
  });
}
const batchOpen = ref(false),
  batchRows = ref<LedgerRow[]>([]),
  batchPage = ref(1);
async function showBatches() {
  await run(async () => {
    batchRows.value = (await ledgerGet("/batches")).data;
    batchPage.value = 1;
    batchOpen.value = true;
  });
}
async function withdraw(row: LedgerRow) {
  await run(async () => {
    await ElMessageBox.confirm(
      `撤回“${row.file_name}”共${row.count}条记录？收款撤回后，对应学期欠费将恢复；原始记录保留。`,
      "撤回导入批次",
      { type: "warning" },
    );
    await ledgerWithdraw(row.id);
    batchRows.value = (await ledgerGet("/batches")).data;
    await load();
    ElMessage.success("已撤回");
  });
}
const form = ref<LedgerRow>(),
  formRef = ref();
function edit(row?: LedgerRow) {
  form.value = row
    ? {
        id: row.id,
        version_no: row.version_no,
        name: row.name,
        term_id: row.term_id,
        cutoff_date: row.cutoff_date,
        identity_no: "",
        class_name: row.class_name_snapshot ?? row.class_name ?? "",
        major: row.source?.["专业"] || "",
        remark: row.source?.["备注1"] || "",
        due: Number(row.initial_due),
        paid: Number(row.initial_paid),
        arrears: Number(row.initial_arrears),
        work_study: Number(row.initial_work_study),
        display_paid: row.source?.["已交学费金额"] ?? "",
        display_waiver: row.source?.["减免金额"] ?? "",
      }
    : {
        term_id: query.term_id,
        cutoff_date: dayjs().format("YYYY-MM-DD"),
        name: "",
        identity_no: "",
        class_name: "",
        major: "",
        remark: "",
        due: 0,
        paid: 0,
        arrears: 0,
        work_study: 0,
        display_paid: "",
        display_waiver: "",
      };
}
async function save() {
  await run(async () => {
    await formRef.value?.validate();
    const result = await ledgerSave(form.value!);
    form.value = undefined;
    await load();
    ElMessage.success(
      `账单已保存${Number(result.data.balance_applied) > 0 ? `，自动抵扣余额 ${money(result.data.balance_applied)} 元` : ""}`,
    );
  });
}
async function remove(row: LedgerRow) {
  await run(async () => {
    await ElMessageBox.confirm(
      `删除${row.name}的${row.term_name}账单？自动使用的余额将退回；已关联新增收款的账单须先撤回收款。`,
      "删除账单",
      { type: "warning" },
    );
    await ledgerDelete(row);
    await load();
  });
}
const detailOpen = ref(false),
  person = ref<LedgerRow>(),
  detailBills = ref<LedgerRow[]>([]),
  detailReceipts = ref<LedgerRow[]>([]),
  detailTotal = ref(0),
  detailReceiptTotal = ref(0),
  detailPage = ref(1),
  detailReceiptPage = ref(1),
  detailTotals = ref<LedgerRow>({}),
  receipt = ref<LedgerRow>();
async function loadDetail() {
  const r = await ledgerGet("/list", {
    mode: "bills",
    student_id: person.value?.student_id,
    page: detailPage.value,
    page_size: 10,
  });
  detailBills.value = r.data.rows;
  detailTotal.value = r.data.total;
  detailTotals.value = r.data.totals;
}
async function loadDetailReceipts() {
  const r = await ledgerGet("/list", {
    mode: "receipts",
    student_id: person.value?.student_id,
    page: detailReceiptPage.value,
    page_size: 10,
  });
  detailReceipts.value = r.data.rows;
  detailReceiptTotal.value = r.data.total;
}
async function view(row: LedgerRow) {
  await run(async () => {
    person.value = row;
    detailPage.value = 1;
    detailReceiptPage.value = 1;
    await loadDetail();
    await loadDetailReceipts();
    detailOpen.value = true;
  });
}
const receiptForm = ref<LedgerRow>();
const studentOptions = ref<LedgerRow[]>([]),
  studentKeyword = ref(""),
  studentPage = ref(1),
  studentCount = ref(0),
  studentLoading = ref(false);
let studentRequest = 0;
async function findStudents(keyword?: string) {
  if (keyword !== undefined) {
    studentKeyword.value = keyword;
    studentPage.value = 1;
  }
  const request = ++studentRequest;
  studentLoading.value = true;
  try {
    const r = await ledgerGet("/list", {
      mode: "students",
      keyword: studentKeyword.value,
      page: studentPage.value,
      page_size: 20,
    });
    if (request === studentRequest) {
      studentOptions.value = r.data.rows;
      studentCount.value = r.data.total;
    }
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    if (request === studentRequest) studentLoading.value = false;
  }
}
function editReceipt(row?: LedgerRow) {
  receiptForm.value = row
    ? {
        id: row.id,
        version_no: row.version_no,
        student_id: row.student_id,
        received_date: row.received_date,
        amount: Number(row.amount),
        source_no: row.source_no || "",
        pay_method: row.pay_method || "",
        bank_name: row.bank_name || "",
        remark: row.remark || "",
        name: row.name,
      }
    : {
        student_id: "",
        received_date: dayjs().format("YYYY-MM-DD"),
        amount: 0,
        source_no: "",
        pay_method: "",
        bank_name: "",
        remark: "",
      };
  studentKeyword.value = "";
  studentPage.value = 1;
  if (!row) findStudents("");
}
async function refreshLedger() {
  await load();
  if (detailOpen.value) {
    await loadDetail();
    await loadDetailReceipts();
  }
  receipt.value = undefined;
}
async function saveReceipt() {
  await run(async () => {
    const f = receiptForm.value;
    if (
      !f?.student_id ||
      !f.received_date ||
      !f.pay_method?.trim() ||
      !(f.amount > 0)
    )
      throw new Error("请填写学生、收款日期、正数金额及收款方式");
    await ledgerSaveReceipt(f);
    receiptForm.value = undefined;
    await refreshLedger();
    ElMessage.success("已保存并更新冲抵金额");
  });
}
async function removeReceipt(row: LedgerRow) {
  await run(async () => {
    await ElMessageBox.confirm(
      `删除${row.name}的这笔 ${money(row.amount)} 元收款？该笔冲抵将冲回，学生欠费会重新计算，原记录和操作日志保留。`,
      "删除收款",
      { type: "warning" },
    );
    await ledgerDeleteReceipt(row);
    await refreshLedger();
    ElMessage.success("已删除并重新计算欠费");
  });
}
const logsOpen = ref(false),
  logStudent = ref(""),
  logActor = ref(""),
  logPage = ref(1),
  logTotal = ref(0),
  logRows = ref<LedgerRow[]>([]),
  logsLoading = ref(false);
async function loadLogs() {
  logsLoading.value = true;
  try {
    const r = await ledgerGet("/logs", {
      student_id: logStudent.value || undefined,
      actor: logActor.value,
      page: logPage.value,
      page_size: 20,
    });
    logRows.value = r.data.list;
    logTotal.value = r.data.total;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    logsLoading.value = false;
  }
}
function showLogs(studentId = "") {
  logStudent.value = studentId;
  logActor.value = "";
  logPage.value = 1;
  logsOpen.value = true;
  loadLogs();
}
const logTime = (value: string) => dayjs(value).format("YYYY-MM-DD HH:mm:ss");
const columns = [
  ["initial_due", "初始应缴"],
  ["initial_paid", "初始已缴"],
  ["initial_arrears", "初始欠费"],
  ["initial_work_study", "初始勤工俭学缓缴"],
  ["new_paid", "后续冲抵"],
  ["paid", "当前已缴"],
  ["arrears", "当前欠费"],
  ["work_study", "其中勤工俭学缓缴"],
];
</script>
<template>
  <div class="ledger-page">
    <header class="page-title">
      <h2>{{ title }}</h2>
      <span>金额单位：元</span>
    </header>
    <el-card shadow="never"
      ><el-form inline class="erp-query-form" @submit.prevent="search"
        ><el-form-item label="学期"
          ><el-select
            v-model="query.term_id"
            clearable
            placeholder="全部学期"
            style="width: 220px"
            ><el-option
              v-for="t in terms"
              :key="t.id"
              :label="t.name"
              :value="t.id" /></el-select></el-form-item
        ><el-form-item
          :label="mode === 'receipts' ? '姓名／单据' : '姓名／脱敏证件号'"
          ><el-input v-model="query.keyword" clearable style="width: 180px"
        /></el-form-item>
        <el-form-item label="专业"
          ><el-select
            v-model="query.major_id"
            clearable
            filterable
            placeholder="全部专业"
            ><el-option
              v-for="m in majors"
              :key="m.id"
              :value="m.id"
              :label="m.name" /></el-select></el-form-item
        ><el-form-item label="班级"
          ><el-select
            v-model="query.class_id"
            clearable
            filterable
            placeholder="全部班级"
            ><el-option
              v-for="c in classes"
              :key="c.id"
              :value="c.id"
              :label="c.name" /></el-select></el-form-item
        ><el-form-item v-if="mode === 'bills'" label="金额范围"
          ><el-select
            v-model="query.amount_filter"
            clearable
            placeholder="全部账单"
            style="width: 180px"
          >
            <el-option value="paid" label="有已缴金额" />
            <el-option value="arrears" label="有欠费金额" />
            <el-option
              value="work_study"
              label="有勤工俭学欠费"
            /> </el-select></el-form-item
        ><el-form-item v-if="mode !== 'receipts'" label="缴费状态"
          ><el-select v-model="query.status" clearable style="width: 140px"
            ><el-option
              v-for="s in ['未缴费', '部分缴费', '已结清']"
              :key="s"
              :value="s"
              :label="s" /></el-select></el-form-item
        ><el-form-item
          ><el-button type="primary" native-type="submit">查询</el-button
          ><el-button
            @click="
              Object.assign(query, {
                term_id: '',
                keyword: '',
                class_id: '',
                major_id: '',
                status: '',
                amount_filter: '',
              });
              search();
            "
            >重置</el-button
          ></el-form-item
        ></el-form
      >
      <div class="metrics" v-if="mode !== 'receipts'">
        <div
          v-for="[k, label] in [
            ['initial_due', '应缴学费'],
            ['paid', '当前已缴'],
            ['arrears', '当前欠费'],
            ['work_study', '其中勤工俭学缓缴'],
          ]"
          :key="k"
        >
          <small>{{ label }}</small
          ><strong>{{ money(totals[k]) }}</strong>
        </div>
      </div>
      <div v-else class="metrics three">
        <template v-if="query.term_id"
          ><div>
            <small>本学期冲抵金额</small
            ><strong>{{ money(totals.allocated) }}</strong>
          </div>
          <div>
            <small>其中普通欠费冲抵</small
            ><strong>{{ money(totals.ordinary_allocated) }}</strong>
          </div>
          <div>
            <small>其中勤工俭学欠费冲抵</small
            ><strong>{{ money(totals.work_study_allocated) }}</strong>
          </div></template
        >
        <template v-else
          ><div>
            <small>实际收款总额</small
            ><strong>{{ money(totals.amount) }}</strong>
          </div>
          <div>
            <small>已冲抵金额</small
            ><strong>{{ money(totals.allocated) }}</strong>
          </div>
          <div>
            <small>未分配余额</small
            ><strong>{{ money(totals.unallocated) }}</strong>
          </div></template
        >
      </div>
      <div v-if="mode === 'receipts'" class="receipt-scope">
        <span>{{ totals.receipt_count || 0 }}笔收款</span
        ><span v-if="totals.cross_term_count"
          >其中{{ totals.cross_term_count }}笔跨学期冲抵</span
        >
      </div>
      <div class="toolbar">
        <div>
          <ActionButton
            v-if="canEdit && mode === 'receipts'"
            intent="create"
            @click="editReceipt()"
            >登记收款</ActionButton
          >
          <ActionButton
            v-if="canEdit && mode === 'bills'"
            intent="create"
            @click="edit()"
            >新增账单</ActionButton
          ><ActionButton
            v-if="canEdit && mode !== 'students'"
            intent="import"
            @click="startImport"
            >{{
              mode === "receipts" ? "导入新增收款" : "导入学期账单"
            }}</ActionButton
          >
        </div>
        <div>
          <el-button @click="showLogs()">操作日志</el-button
          ><el-button @click="showBatches">导入记录与撤回</el-button>
        </div>
      </div>
      <div class="erp-list-panel">
        <el-table
          :data="rows"
          v-loading="loading"
          :row-key="mode === 'students' ? 'student_id' : 'id'"
          :empty-text="mode === 'receipts' ? '暂无新增收款' : '暂无学费账单'"
          ><el-table-column
            prop="name"
            label="姓名"
            width="105"
            fixed
          /><el-table-column
            prop="identity_masked"
            label="证件号码"
            width="180"
          /><el-table-column
            prop="major_name"
            label="专业"
            min-width="150"
            show-overflow-tooltip
          /><el-table-column
            v-if="mode !== 'bills'"
            prop="class_name"
            label="班级"
            min-width="150"
            show-overflow-tooltip
          /><template v-if="mode === 'receipts'"
            ><el-table-column
              prop="received_date"
              label="收款日期"
              width="120"
            /><el-table-column
              prop="source_no"
              label="单据"
              min-width="160"
              show-overflow-tooltip
            /><el-table-column label="收款方式" width="120"
              ><template #default="{ row }">{{
                row.pay_method || "—"
              }}</template></el-table-column
            ><el-table-column
              :label="query.term_id ? '原始收款金额' : '本次收款'"
              width="140"
              align="right"
              ><template #default="{ row }"
                ><strong>{{ money(row.amount) }}</strong></template
              ></el-table-column
            ><el-table-column
              v-if="query.term_id"
              label="冲抵本学期"
              width="140"
              align="right"
              ><template #default="{ row }"
                ><strong>{{ money(row.allocated_to_term) }}</strong></template
              ></el-table-column
            ><el-table-column
              v-if="query.term_id"
              label="其中勤工俭学冲抵"
              width="165"
              align="right"
              ><template #default="{ row }">{{
                money(row.work_study_to_term)
              }}</template></el-table-column
            ><el-table-column label="未分配余额" width="140" align="right"
              ><template #default="{ row }">{{
                money(row.unallocated)
              }}</template></el-table-column
            ><el-table-column
              label="操作"
              :width="canEdit ? 290 : 170"
              fixed="right"
              ><template #default="{ row }"
                ><el-button link type="primary" @click="receipt = row"
                  >冲抵明细</el-button
                ><el-button link type="primary" @click="view(row)"
                  >学生台账</el-button
                ><template v-if="canEdit"
                  ><el-button link type="primary" @click="editReceipt(row)"
                    >修改</el-button
                  ><el-button link type="danger" @click="removeReceipt(row)"
                    >删除</el-button
                  ></template
                ></template
              ></el-table-column
            ></template
          ><template v-else
            ><el-table-column
              v-if="mode === 'bills'"
              prop="term_name"
              label="学期"
              width="160"
            /><el-table-column
              v-if="mode === 'bills'"
              prop="class_name"
              label="现班级"
              width="140"
            /><el-table-column
              v-else
              prop="bill_count"
              label="学期账单数"
              width="105"
            /><el-table-column
              v-if="mode === 'bills'"
              label="已交学费金额（原表）"
              min-width="170"
              align="right"
              ><template #default="{ row }">{{
                row.source?.["已交学费金额"] || "—"
              }}</template></el-table-column
            ><el-table-column
              v-if="mode === 'bills'"
              label="减免金额（原表）"
              min-width="150"
              align="right"
              ><template #default="{ row }">{{
                row.source?.["减免金额"] || "—"
              }}</template></el-table-column
            ><el-table-column
              v-for="[key, label] in columns"
              :key="key"
              :label="label"
              min-width="145"
              align="right"
              ><template #default="{ row }"
                ><strong v-if="['arrears', 'paid'].includes(key)">{{
                  money(row[key])
                }}</strong
                ><span v-else>{{ money(row[key]) }}</span></template
              ></el-table-column
            ><el-table-column
              v-if="mode === 'bills'"
              prop="status"
              label="状态"
              width="110"
            /><el-table-column
              label="操作"
              :width="mode === 'bills' && canEdit ? 220 : 110"
              fixed="right"
              ><template #default="{ row }"
                ><el-button link type="primary" @click="view(row)"
                  >查看台账</el-button
                ><template v-if="mode === 'bills' && canEdit"
                  ><el-button link type="primary" @click="edit(row)"
                    >修改</el-button
                  ><el-button link type="danger" @click="remove(row)"
                    >删除</el-button
                  ></template
                ></template
              ></el-table-column
            ></template
          ></el-table
        ><ListPagination
          v-model:current-page="page"
          v-model:page-size="size"
          :total="total"
          @current-change="load"
          @size-change="search"
        /></div
    ></el-card>
    <el-dialog
      v-model="importOpen"
      title="导入学费数据"
      width="min(1100px,96vw)"
      :close-on-click-modal="false"
      destroy-on-close
      ><el-form label-position="top" class="import-grid"
        ><el-form-item label="导入类型"
          ><el-select v-model="kind" @change="invalidate"
            ><el-option
              v-if="mode !== 'receipts'"
              value="bill"
              label="学期账单" /><el-option
              v-if="mode === 'receipts'"
              value="cash"
              label="现金缴费记录" /><el-option
              v-if="mode === 'receipts'"
              value="finance"
              label="财务系统清单" /></el-select></el-form-item
        ><el-form-item v-if="kind === 'bill'" label="费用所属学期"
          ><el-select v-model="importTerm" @change="invalidate"
            ><el-option
              v-for="t in terms"
              :key="t.id"
              :value="t.id"
              :label="t.name" /></el-select></el-form-item
        ><el-form-item v-if="kind === 'bill'" label="已缴金额统计日期"
          ><el-date-picker
            v-model="cutoff"
            :disabled-date="futureDate"
            type="date"
            value-format="YYYY-MM-DD"
            @change="invalidate"
          />
          <div class="field-hint">{{ statisticsHint }}</div></el-form-item
        ></el-form
      >
      <p class="import-hint">
        {{
          kind === "bill"
            ? "初始金额按原表保留，已有未分配余额将在导入后自动抵扣；初始已缴不要重复包含这部分余额。"
            : "仅导入新增收款，自动抵扣最早学期欠费。财务清单中的累计已缴记录不能重复导入。"
        }}
      </p>
      <div class="toolbar">
        <div>
          <input
            ref="fileInput"
            hidden
            type="file"
            accept=".xls,.xlsx"
            @change="pickFile"
          /><ActionButton
            intent="upload"
            :disabled="busy"
            @click="fileInput?.click()"
            >{{ file ? "重新选择文件" : "选择Excel文件" }}</ActionButton
          ><span class="filename">{{ file?.name || "" }}</span
          ><el-button v-if="file && !preview" :loading="busy" @click="checkFile"
            >预览数据</el-button
          >
        </div>
        <ActionButton intent="download" @click="run(() => ledgerTemplate(kind))"
          >下载模板</ActionButton
        >
      </div>
      <template v-if="preview"
        ><div class="preview-summary">
          <strong>可读取 {{ preview.rows.length }} 条</strong
          ><span>错误 {{ preview.errors.length }} 条</span
          ><span>提示 {{ preview.warnings.length }} 条</span>
        </div>
        <section
          v-if="preview.errors.length"
          class="import-errors"
          aria-label="导入错误原因"
        >
          <h4>以下问题处理后才能导入</h4>
          <div v-for="g in errorGroups" :key="g.message" class="error-reason">
            <strong>{{ g.count }} 条</strong><span>{{ g.message }}</span>
          </div>
          <el-table
            :data="preview.errors.slice((errorPage - 1) * 20, errorPage * 20)"
            max-height="260"
            size="small"
          >
            <el-table-column prop="sheet" label="工作表" min-width="130" />
            <el-table-column prop="row" label="原表行号" width="100" />
            <el-table-column
              prop="message"
              label="无法导入的原因"
              min-width="400"
            />
          </el-table>
          <ListPagination
            v-model:current-page="errorPage"
            :page-size="20"
            layout="total, prev, pager, next"
            :total="preview.errors.length"
          />
        </section>
        <el-collapse v-if="preview.warnings.length"
          ><el-collapse-item
            :title="`其他核对事项：${preview.warnings.length} 条提示`"
            name="errors"
          >
            <div
              v-for="(w, i) in preview.warnings.slice(0, 100)"
              :key="'w' + i"
            >
              {{ w }}
            </div>
          </el-collapse-item></el-collapse
        ><el-table
          :data="preview.rows.slice((previewPage - 1) * 10, previewPage * 10)"
          max-height="360"
          ><el-table-column prop="name" label="姓名" /><el-table-column
            prop="identity_masked"
            label="证件号码"
            width="180"
          /><el-table-column prop="row" label="原表行号" width="100" /><template
            v-if="kind === 'bill'"
            ><el-table-column
              v-for="[k, label] in [
                ['due', '初始应缴'],
                ['paid', '初始已缴'],
                ['arrears', '初始欠费'],
                ['work_study', '其中勤工俭学缓缴'],
              ]"
              :key="k"
              :label="label"
              min-width="130"
              ><template #default="{ row }">{{
                money(row[k])
              }}</template></el-table-column
            >
            <el-table-column label="预计余额抵扣" min-width="140"
              ><template #default="{ row }">{{
                money(row.balance_applied)
              }}</template></el-table-column
            >
            <el-table-column label="抵扣后欠费" min-width="140"
              ><template #default="{ row }">{{
                money(row.after_balance_arrears ?? row.arrears)
              }}</template></el-table-column
            > </template
          ><template v-else
            ><el-table-column
              prop="received_date"
              label="收款日期"
            /><el-table-column label="新增收款"
              ><template #default="{ row }">{{
                money(row.amount)
              }}</template></el-table-column
            ><el-table-column label="预计冲抵" min-width="220"
              ><template #default="{ row }"
                ><div v-for="(a, i) in row.allocation_preview || []" :key="i">
                  {{ a.term_name }}：{{ money(a.amount) }}
                </div>
                <span v-if="Number(row.unallocated) > 0"
                  >未分配 {{ money(row.unallocated) }}</span
                ></template
              ></el-table-column
            ></template
          ></el-table
        ><ListPagination
          v-model:current-page="previewPage"
          :page-size="10"
          layout="total, prev, pager, next"
          :total="preview.rows.length" /></template
      ><el-empty v-else-if="!busy" description="选择文件后预览数据" /><template
        #footer
        ><div class="erp-form-actions">
          <el-button :disabled="busy" @click="importOpen = false"
            >取消</el-button
          ><el-button
            type="primary"
            :loading="busy"
            :disabled="!preview || preview.errors.length > 0"
            @click="commitImport"
            >确认导入</el-button
          >
        </div></template
      ></el-dialog
    >
    <el-dialog
      :model-value="!!form"
      :title="form?.id ? '修改学期账单' : '新增学期账单'"
      width="min(800px,95vw)"
      :close-on-click-modal="false"
      @close="form = undefined"
      ><el-form
        v-if="form"
        ref="formRef"
        :model="form"
        label-position="top"
        class="form-grid"
        ><el-form-item
          label="姓名"
          prop="name"
          :rules="[{ required: true, message: '请填写姓名' }]"
          ><el-input v-model="form.name" :disabled="!!form.id" /></el-form-item
        ><el-form-item
          v-if="!form.id"
          label="证件号码"
          prop="identity_no"
          :rules="[{ required: true, message: '请填写证件号码' }]"
          ><el-input v-model="form.identity_no" maxlength="32" /></el-form-item
        ><el-form-item
          label="学期"
          prop="term_id"
          :rules="[{ required: true, message: '请选择学期' }]"
          ><el-select v-model="form.term_id" :disabled="!!form.id"
            ><el-option
              v-for="t in terms"
              :key="t.id"
              :value="t.id"
              :label="t.name" /></el-select></el-form-item
        ><el-form-item
          label="已缴金额统计日期"
          prop="cutoff_date"
          :rules="[{ required: true, message: '请选择已缴金额统计日期' }]"
          ><el-date-picker
            v-model="form.cutoff_date"
            :disabled-date="futureDate"
            type="date"
            value-format="YYYY-MM-DD"
          />
          <div class="field-hint">{{ statisticsHint }}</div></el-form-item
        ><el-form-item
          v-for="[k, label] in [
            ['due', '初始应缴'],
            ['paid', '初始已缴'],
            ['arrears', '初始欠费'],
            ['work_study', '其中勤工俭学缓缴'],
          ]"
          :key="k"
          :label="label"
          ><el-input-number
            v-model="form[k]"
            :precision="2"
            :min="0"
            :controls="false" /></el-form-item
        ><el-form-item label="已交学费金额（仅展示）"
          ><el-input
            v-model="form.display_paid"
            maxlength="1000" /></el-form-item
        ><el-form-item label="减免金额（仅展示）"
          ><el-input
            v-model="form.display_waiver"
            maxlength="1000" /></el-form-item
        ><el-form-item label="原表班级"
          ><el-input v-model="form.class_name" maxlength="128" /></el-form-item
        ><el-form-item label="原表专业"
          ><el-input v-model="form.major" maxlength="128" /></el-form-item
        ><el-form-item label="备注" class="full"
          ><el-input
            v-model="form.remark"
            type="textarea"
            maxlength="1000" /></el-form-item></el-form
      ><template #footer
        ><div class="erp-form-actions">
          <el-button @click="form = undefined">取消</el-button
          ><el-button type="primary" :loading="busy" @click="save"
            >保存账单</el-button
          >
        </div></template
      ></el-dialog
    >
    <el-dialog
      v-model="batchOpen"
      title="导入记录与撤回"
      width="min(1100px,96vw)"
      ><div class="erp-list-panel">
        <el-table :data="batchRows.slice((batchPage - 1) * 20, batchPage * 20)"
          ><el-table-column label="类型" width="130"
            ><template #default="{ row }">{{
              {
                bill: "学期账单",
                cash: "现金收款",
                finance: "财务系统收款",
                manual_receipt: "手工收款",
              }[row.kind]
            }}</template></el-table-column
          ><el-table-column
            prop="file_name"
            label="文件"
            min-width="220"
            show-overflow-tooltip
          /><el-table-column
            prop="term_name"
            label="学期"
            width="150"
          /><el-table-column
            prop="count"
            label="记录数"
            width="90"
          /><el-table-column label="导入时间" width="170"
            ><template #default="{ row }">{{
              dayjs(row.created_at).format("YYYY-MM-DD HH:mm")
            }}</template></el-table-column
          ><el-table-column label="状态" width="100"
            ><template #default="{ row }">{{
              row.is_withdrawn ? "已撤回" : "已导入"
            }}</template></el-table-column
          ><el-table-column label="操作" width="100"
            ><template #default="{ row }"
              ><el-button
                v-if="canEdit && !row.is_withdrawn"
                link
                type="danger"
                :disabled="busy"
                @click="withdraw(row)"
                >撤回批次</el-button
              ></template
            ></el-table-column
          ></el-table
        ><ListPagination
          v-model:current-page="batchPage"
          :page-size="20"
          layout="total, prev, pager, next"
          :total="batchRows.length"
        /></div
    ></el-dialog>
    <el-dialog
      v-model="detailOpen"
      :title="`${person?.name || ''} · 学费台账`"
      width="min(1250px,97vw)"
      ><div class="metrics">
        <div
          v-for="[k, label] in [
            ['initial_due', '累计应缴'],
            ['paid', '累计已缴'],
            ['arrears', '当前欠费'],
            ['work_study', '其中勤工俭学缓缴'],
          ]"
          :key="k"
        >
          <small>{{ label }}</small
          ><strong>{{ money(detailTotals[k]) }}</strong>
        </div>
      </div>
      <div class="detail-title">
        <h3>学期账单</h3>
        <el-button @click="showLogs(person?.student_id)">操作日志</el-button>
      </div>
      <div class="erp-list-panel">
        <el-table :data="detailBills"
          ><el-table-column
            prop="term_name"
            label="学期"
            width="160"
          /><el-table-column
            v-for="[key, label] in columns"
            :key="key"
            :label="label"
            min-width="140"
            align="right"
            ><template #default="{ row }">{{
              money(row[key])
            }}</template></el-table-column
          ><el-table-column
            prop="cutoff_date"
            label="已缴统计日期"
            width="140"
          /><el-table-column label="原表信息" width="110"
            ><template #default="{ row }"
              ><el-popover trigger="click" width="350"
                ><template #reference
                  ><el-button link type="primary">查看</el-button></template
                >
                <div v-for="(v, k) in row.source" :key="k" class="source-line">
                  <span>{{ k }}</span
                  ><span>{{ v || "—" }}</span>
                </div></el-popover
              ></template
            ></el-table-column
          ></el-table
        ><ListPagination
          v-model:current-page="detailPage"
          :page-size="10"
          layout="total, prev, pager, next"
          :total="detailTotal"
          @current-change="run(loadDetail)"
        />
      </div>
      <h3>新增收款</h3>
      <div class="erp-list-panel">
        <el-table :data="detailReceipts"
          ><el-table-column
            prop="received_date"
            label="收款日期"
          /><el-table-column prop="source_no" label="单据" /><el-table-column
            label="收款金额"
            ><template #default="{ row }">{{
              money(row.amount)
            }}</template></el-table-column
          ><el-table-column label="未分配余额"
            ><template #default="{ row }">{{
              money(row.unallocated)
            }}</template></el-table-column
          ><el-table-column label="冲抵详情"
            ><template #default="{ row }"
              ><el-button link type="primary" @click="receipt = row"
                >查看分配</el-button
              ></template
            ></el-table-column
          ></el-table
        ><ListPagination
          v-model:current-page="detailReceiptPage"
          :page-size="10"
          layout="total, prev, pager, next"
          :total="detailReceiptTotal"
          @current-change="run(loadDetailReceipts)"
        /></div
    ></el-dialog>
    <el-dialog
      :model-value="!!receipt"
      title="收款与学期冲抵"
      width="min(700px,94vw)"
      append-to-body
      @close="receipt = undefined"
      ><template v-if="receipt"
        ><div class="receipt-head">
          <span>{{ receipt.name }} · {{ receipt.received_date }}</span
          ><strong>{{ money(receipt.amount) }} 元</strong>
        </div>
        <el-table :data="receipt.allocations"
          ><el-table-column prop="term_name" label="冲抵学期" /><el-table-column
            label="分配方式"
            width="130"
            ><template #default="{ row }">{{
              row.trigger_key === "balance_apply"
                ? "余额自动抵扣"
                : "收款入账冲抵"
            }}</template></el-table-column
          ><el-table-column label="普通欠费"
            ><template #default="{ row }">{{
              money(row.ordinary)
            }}</template></el-table-column
          ><el-table-column label="勤工俭学缓缴"
            ><template #default="{ row }">{{
              money(row.work_study)
            }}</template></el-table-column
          ><el-table-column label="合计"
            ><template #default="{ row }">{{
              money(row.amount)
            }}</template></el-table-column
          ></el-table
        >
        <p class="balance">未分配余额：{{ money(receipt.unallocated) }} 元</p>
        <el-descriptions :column="2" border style="margin-bottom: 20px"
          ><el-descriptions-item label="收款方式">{{
            receipt.pay_method || "—"
          }}</el-descriptions-item
          ><el-descriptions-item label="银行">{{
            receipt.bank_name || "—"
          }}</el-descriptions-item
          ><el-descriptions-item label="备注" :span="2">{{
            receipt.remark || "—"
          }}</el-descriptions-item></el-descriptions
        >
        <el-descriptions :column="1" border
          ><el-descriptions-item
            v-for="(v, k) in receipt.source"
            :key="k"
            :label="String(k)"
            >{{ v || "—" }}</el-descriptions-item
          ></el-descriptions
        ></template
      ></el-dialog
    >
    <el-dialog
      :model-value="!!receiptForm"
      :title="receiptForm?.id ? '修改收款' : '登记收款'"
      width="min(720px,95vw)"
      @close="receiptForm = undefined"
      append-to-body
    >
      <el-form v-if="receiptForm" label-position="top" class="receipt-form">
        <el-form-item label="学生" required>
          <el-input
            v-if="receiptForm.id"
            :model-value="receiptForm.name"
            disabled
          />
          <el-select
            v-else
            v-model="receiptForm.student_id"
            filterable
            remote
            :remote-method="findStudents"
            :loading="studentLoading"
            placeholder="输入姓名或脱敏证件号查找"
            style="width: 100%"
          >
            <el-option
              v-for="s in studentOptions"
              :key="s.student_id"
              :value="s.student_id"
              :label="`${s.name} · ${s.identity_masked}`"
            />
            <template #footer
              ><ListPagination
                v-model:current-page="studentPage"
                :page-size="20"
                :total="studentCount"
                layout="total, prev, pager, next"
                @current-change="findStudents()"
            /></template>
          </el-select>
        </el-form-item>
        <div class="receipt-fields">
          <el-form-item label="收款日期" required
            ><el-date-picker
              v-model="receiptForm.received_date"
              value-format="YYYY-MM-DD"
              style="width: 100%" /></el-form-item
          ><el-form-item label="本次收款金额（元）" required
            ><el-input-number
              v-model="receiptForm.amount"
              :min="0"
              :max="999999999999"
              :precision="2"
              :controls="false"
              style="width: 100%"
          /></el-form-item>
        </div>
        <div class="receipt-fields">
          <el-form-item label="单据号"
            ><el-input
              v-model="receiptForm.source_no"
              maxlength="128" /></el-form-item
          ><el-form-item label="收款方式" required
            ><el-input
              v-model="receiptForm.pay_method"
              placeholder="如：现金、微信、银行转账"
              maxlength="64"
          /></el-form-item>
        </div>
        <el-form-item label="银行"
          ><el-input
            v-model="receiptForm.bank_name"
            maxlength="128" /></el-form-item
        ><el-form-item label="备注"
          ><el-input
            v-model="receiptForm.remark"
            type="textarea"
            :rows="2"
            maxlength="1000"
        /></el-form-item>
        <div class="erp-form-actions">
          <el-button @click="receiptForm = undefined">取消</el-button
          ><el-button type="primary" :loading="busy" @click="saveReceipt"
            >保存并冲抵欠费</el-button
          >
        </div>
      </el-form>
    </el-dialog>
    <el-dialog
      v-model="logsOpen"
      title="学费台账操作日志"
      width="min(1000px,96vw)"
      append-to-body
    >
      <el-form
        inline
        class="erp-query-form"
        @submit.prevent="
          logPage = 1;
          loadLogs();
        "
        ><el-form-item label="操作人"
          ><el-input v-model="logActor" clearable /></el-form-item
        ><el-form-item
          ><el-button type="primary" native-type="submit"
            >查询</el-button
          ></el-form-item
        ></el-form
      >
      <div class="erp-list-panel">
        <el-table
          :data="logRows"
          v-loading="logsLoading"
          empty-text="暂无操作日志"
        >
          <el-table-column type="expand"
            ><template #default="{ row }"
              ><el-table :data="row.changes" class="log-changes"
                ><el-table-column
                  prop="label"
                  label="变更内容"
                  min-width="230"
                /><el-table-column label="操作前" min-width="180"
                  ><template #default="{ row: c }">{{
                    c.before ?? "—"
                  }}</template></el-table-column
                ><el-table-column label="操作后" min-width="180"
                  ><template #default="{ row: c }">{{
                    c.after ?? "—"
                  }}</template></el-table-column
                ></el-table
              ></template
            ></el-table-column
          >
          <el-table-column
            prop="target_label"
            label="学生"
            width="120"
          /><el-table-column label="操作事项" min-width="240"
            ><template #default="{ row }">{{
              row.changes.find((c) => c.field === "operation")?.after ||
              row.action
            }}</template></el-table-column
          ><el-table-column
            prop="actor_name"
            label="操作人"
            width="140"
          /><el-table-column label="操作时间" width="180"
            ><template #default="{ row }">{{
              logTime(row.changed_at)
            }}</template></el-table-column
          > </el-table
        ><ListPagination
          v-model:current-page="logPage"
          :page-size="20"
          :total="logTotal"
          layout="total, prev, pager, next"
          @current-change="loadLogs"
        />
      </div>
    </el-dialog>
  </div>
</template>
<style scoped>
.receipt-scope {
  display: flex;
  gap: 18px;
  flex-wrap: wrap;
  margin: 14px 0 20px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.term-tags {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.receipt-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}
.detail-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.log-changes {
  margin: 12px 20px;
  width: calc(100% - 40px);
}
@media (max-width: 600px) {
  .receipt-fields {
    grid-template-columns: 1fr;
    gap: 0;
  }
}
.ledger-page {
  padding: 20px;
}
.page-title {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 24px;
}
.page-title h2 {
  margin: 0;
}
.page-title span,
.filename {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 20px;
  background: var(--el-fill-color-light);
  padding: 22px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  margin-bottom: 20px;
}
.metrics.three {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.metrics small {
  color: var(--el-text-color-secondary);
}
.metrics strong {
  display: block;
  margin-top: 12px;
  font-size: 26px;
  font-variant-numeric: tabular-nums;
}
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  margin-bottom: 20px;
  flex-wrap: wrap;
}
.toolbar > div {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.filename {
  overflow-wrap: anywhere;
  max-width: 350px;
}
.import-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 20px;
}
.import-hint {
  color: var(--el-text-color-secondary);
  margin: 0 0 20px;
  font-size: 13px;
}
.preview-summary {
  display: flex;
  gap: 24px;
  background: var(--el-fill-color-light);
  border-radius: 10px;
  padding: 18px;
  margin-bottom: 20px;
}
.error-row {
  color: var(--el-color-danger);
}
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 20px;
}
.form-grid .el-input-number,
.form-grid .el-select,
.form-grid .el-date-editor {
  width: 100%;
}
.full {
  grid-column: 1/-1;
}
.source-line {
  display: flex;
  justify-content: space-between;
  gap: 15px;
  padding: 8px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
  overflow-wrap: anywhere;
}
.receipt-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}
.receipt-head strong {
  font-size: 24px;
  color: var(--el-color-primary);
}
.balance {
  text-align: right;
  font-weight: 600;
  margin: 20px 0;
}
h3 {
  margin: 24px 0 16px;
}
@media (max-width: 800px) {
  .metrics,
  .import-grid {
    grid-template-columns: 1fr 1fr;
  }
  .metrics strong {
    font-size: 20px;
  }
}
.field-hint {
  width: 100%;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.6;
  margin-top: 6px;
}
.import-errors {
  padding: 16px;
  border: 1px solid var(--el-color-danger-light-7);
  border-radius: 10px;
  margin-bottom: 20px;
}
.import-errors h4 {
  margin: 0 0 12px;
  color: var(--el-color-danger);
}
.error-reason {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
  line-height: 1.6;
}
.error-reason strong {
  white-space: nowrap;
  color: var(--el-color-danger);
}
</style>
