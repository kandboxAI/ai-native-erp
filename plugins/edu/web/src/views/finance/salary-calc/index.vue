<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import SlipDetail from "../payslip/SlipDetail.vue";
import {
  payrollRequest,
  payrollAction,
  uploadPayroll,
  bindPayroll,
  money,
  matchName,
  type Batch,
  type Detail,
  type Preview,
  type PayrollRow,
} from "../../../api/eduPayslip";
const month = ref(""),
  batches = ref<Batch[]>([]),
  loading = ref(false),
  busy = ref(false),
  importOpen = ref(false),
  preview = ref<Preview>(),
  file = ref<File>(),
  importMonth = ref(""),
  fileInput = ref<HTMLInputElement>(),
  previewPage = ref(1),
  detail = ref<Detail>(),
  slip = ref<PayrollRow>(),
  page = ref(1),
  size = ref(20),
  keyword = ref(""),
  kind = ref(""),
  match = ref(""),
  batchPage = ref(1),
  batchSize = ref(20);
const canImport = computed(() => hasPerms("education:payroll:calculate")),
  canSend = computed(() => hasPerms("education:payroll:review"));
const totals = computed(() =>
  batches.value.reduce(
    (a, b) => ({
      count: a.count + b.slip_count,
      net: a.net + Number(b.net_total),
      sent: a.sent + b.sent_count,
    }),
    { count: 0, net: 0, sent: 0 },
  ),
);
const previewRows = computed(
  () =>
    preview.value?.rows.slice(
      (previewPage.value - 1) * 10,
      previewPage.value * 10,
    ) || [],
);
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
    batches.value = (
      await payrollRequest<Batch[]>("/imports", {
        month: month.value || undefined,
      })
    ).data;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    loading.value = false;
  }
}
function startImport() {
  file.value = undefined;
  preview.value = undefined;
  importMonth.value = month.value;
  importOpen.value = true;
}
async function checkFile() {
  await run(async () => {
    if (!file.value) return;
    preview.value = (
      await uploadPayroll(file.value, true, importMonth.value)
    ).data;
    importMonth.value = preview.value.month;
    previewPage.value = 1;
  });
}
function pickFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0];
  (event.target as HTMLInputElement).value = "";
  preview.value = undefined;
  checkFile();
}
async function confirmImport() {
  await run(async () => {
    if (!file.value || !preview.value) return;
    const replacing = !!preview.value.existing_id;
    if (replacing)
      await ElMessageBox.confirm(
        "替换本月尚未发布的工资表？原表将保留为历史版本。",
        "确认替换",
        { type: "warning" },
      );
    const r = await uploadPayroll(
      file.value,
      false,
      importMonth.value,
      replacing,
    );
    importOpen.value = false;
    ElMessage.success("工资表已导入");
    await load();
    await openBatch(r.data.id);
  });
}
async function openBatch(id: string) {
  page.value = 1;
  keyword.value = "";
  kind.value = "";
  match.value = "";
  await loadDetail(id);
}
async function loadDetail(id = detail.value?.id) {
  if (!id) return;
  detail.value = (
    await payrollRequest<Detail>(`/imports/${id}`, {
      page: page.value,
      page_size: size.value,
      keyword: keyword.value,
      personnel_type: kind.value,
      match_status: match.value,
    })
  ).data;
}
function searchDetail() {
  page.value = 1;
  run(() => loadDetail());
}
async function action(name: string) {
  await run(async () => {
    const d = detail.value;
    if (!d) return;
    const text =
      name === "publish"
        ? "向已核对账号的人员发放工资条及消息？未匹配、同名待核对和已发记录将跳过。"
        : name === "withdraw"
          ? "撤回后，接收人将无法继续查看本批工资条。确认撤回？"
          : "";
    if (text)
      await ElMessageBox.confirm(
        text,
        name === "publish" ? "发放工资条" : "撤回工资条",
        { type: "warning" },
      );
    const r = await payrollAction(d.id, name, d.version_no);
    ElMessage.success(
      name === "publish"
        ? `已发放 ${r.data.sent} 条工资条`
        : name === "withdraw"
          ? "已撤回"
          : "已重新匹配",
    );
    await loadDetail();
    await load();
  });
}
async function bind(row: PayrollRow, id: string) {
  await run(async () => {
    await bindPayroll(
      detail.value!.id,
      row.id,
      detail.value!.version_no,
      id || null,
    );
    await loadDetail();
    await load();
  });
}
function view(row: PayrollRow) {
  slip.value = {
    ...row,
    month: detail.value?.month,
    fields: detail.value?.columns
      .filter((c) => Object.prototype.hasOwnProperty.call(row.values, c.id))
      .map((c) => ({ label: c.label, value: row.values![c.id], group: c.group })),
  };
}
async function downloadTemplate() {
 await run(async () => {
  const {http}=await import('@/utils/http');
  const d=new Date();const period=month.value || `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`;
  const blob=await http.request<Blob>('get','/api/education/payroll/template',{params:{month:period},responseType:'blob'});
  const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=`工资明细模板_${period}.xlsx`;a.click();URL.revokeObjectURL(url);
 });
}
onMounted(load);
</script>
<template>
  <div class="payroll-page">
    <header class="page-title">
      <h2>工资核算</h2>
      <div class="page-actions"><ActionButton v-if="canImport" intent="download" @click="downloadTemplate">下载工资模板</ActionButton>
      <ActionButton v-if="canImport" intent="import" @click="startImport"
        >导入月度工资表</ActionButton
      ></div>
    </header>
    <el-card shadow="never"
      ><el-form
        inline
        class="erp-query-form"
        @submit.prevent="
          batchPage = 1;
          load();
        "
        ><el-form-item label="工资月份"
          ><el-date-picker
            v-model="month"
            type="month"
            value-format="YYYY-MM"
            clearable /></el-form-item
        ><el-form-item
          ><el-button type="primary" native-type="submit"
            >查询</el-button
          ></el-form-item
        ></el-form
      >
      <div class="overview">
        <div>
          <small>工资记录</small><strong>{{ totals.count }}<em>条</em></strong>
        </div>
        <div>
          <small>实发工资合计（元）</small
          ><strong>{{ money(totals.net) }}</strong>
        </div>
        <div>
          <small>已发放工资条</small
          ><strong>{{ totals.sent }}<em>条</em></strong>
        </div>
      </div>
      <div class="erp-list-panel">
        <el-table
          v-loading="loading"
          :data="
            batches.slice((batchPage - 1) * batchSize, batchPage * batchSize)
          "
          ><el-table-column
            prop="month"
            label="工资月份"
            width="130"
          /><el-table-column
            prop="file_name"
            label="导入文件"
            min-width="200"
            show-overflow-tooltip
          /><el-table-column
            prop="slip_count"
            label="工资记录"
            width="100"
          /><el-table-column label="实发合计（元）" min-width="145"
            ><template #default="{ row }">{{
              money(row.net_total)
            }}</template></el-table-column
          ><el-table-column label="账号匹配" width="120"
            ><template #default="{ row }"
              >{{ row.matched_count }} / {{ row.slip_count }}</template
            ></el-table-column
          ><el-table-column label="工资条发放" width="120"
            ><template #default="{ row }"
              >{{ row.sent_count }} / {{ row.slip_count }}</template
            ></el-table-column
          ><el-table-column label="状态" width="100"
            ><template #default="{ row }"
              ><el-tag
                :type="row.status === 'published' ? 'success' : 'info'"
                >{{ row.status === "published" ? "已发布" : "待发布" }}</el-tag
              ></template
            ></el-table-column
          ><el-table-column label="操作" width="140" fixed="right"
            ><template #default="{ row }"
              ><el-button
                link
                type="primary"
                @click="run(() => openBatch(row.id))"
                >查看与发放</el-button
              ></template
            ></el-table-column
          ><template #empty>暂无工资表</template></el-table
        ><ListPagination
          v-model:current-page="batchPage"
          v-model:page-size="batchSize"
          :total="batches.length"
          @size-change="batchPage = 1"
        /></div
    ></el-card>
    <el-dialog
      v-model="importOpen"
      title="导入月度工资表"
      width="min(1100px,96vw)"
      :close-on-click-modal="false"
      destroy-on-close
      ><div class="import-top">
        <div>
          <label>工资月份</label
          ><el-date-picker
            v-model="importMonth"
            type="month"
            value-format="YYYY-MM"
            :disabled="!!preview"
            placeholder="自动识别原表月份"
          />
        </div>
        <div>
          <label>工资文件</label>
          <div class="file-picker">
            <input
              ref="fileInput"
              type="file"
              accept=".xls,.xlsx"
              hidden
              :disabled="busy"
              @change="pickFile"
            />
            <ActionButton
              intent="upload"
              :loading="busy"
              @click="fileInput?.click()"
              >{{ file ? "重新选择文件" : "选择工资文件" }}</ActionButton
            >
            <span class="file-name" :title="file?.name">{{
              file?.name || "支持 .xls / .xlsx"
            }}</span>
          </div>
        </div>
      </div>
      <div v-if="preview">
        <div class="overview compact">
          <div>
            <small>待导入</small><strong>{{ preview.total }}<em>条</em></strong>
          </div>
          <div>
            <small>唯一匹配账号</small
            ><strong>{{ preview.matched }}<em>条</em></strong>
          </div>
          <div>
            <small>实发合计（元）</small
            ><strong>{{ money(preview.net_total) }}</strong>
          </div>
        </div>
        <el-alert
          v-if="preview.existing_status === 'published'"
          title="本月工资条已发布，请先撤回再导入"
          type="error"
          :closable="false"
        /><el-alert
          v-for="w in preview.warnings"
          :key="w"
          :title="w"
          type="warning"
          :closable="false"
        /><el-collapse v-if="preview.errors.length"
          ><el-collapse-item
            :title="`${preview.errors.length} 行实发金额需修正`"
            ><div v-for="(e, i) in preview.errors" :key="i">
              {{ e.message }}
            </div></el-collapse-item
          ></el-collapse
        ><el-table :data="previewRows" max-height="340"
          ><el-table-column prop="name" label="姓名" /><el-table-column
            prop="sheet"
            label="来源工作表"
          /><el-table-column
            prop="row"
            label="原表行号"
            width="95"
          /><el-table-column label="实发金额（元）"
            ><template #default="{ row }">{{
              row.net === null ? "待填写" : money(row.net)
            }}</template></el-table-column
          ><el-table-column label="接收账号"
            ><template #default="{ row }"
              ><el-tag
                :type="row.match_status === 'matched' ? 'success' : 'warning'"
                >{{ matchName(row.match_status) }}</el-tag
              ></template
            ></el-table-column
          ></el-table
        ><ListPagination
          v-model:current-page="previewPage"
          :page-size="10"
          layout="total, prev, pager, next"
          :total="preview.total"
        />
      </div>
      <el-empty
        v-else-if="!busy"
        description="选择 .xls / .xlsx 工资文件进行预览"
      /><template #footer
        ><div class="erp-form-actions">
          <el-button :disabled="busy" @click="importOpen = false"
            >取消</el-button
          ><el-button
            type="primary"
            :loading="busy"
            :disabled="
              !preview ||
              !!preview.errors.length ||
              preview.existing_status === 'published'
            "
            @click="confirmImport"
            >确认导入</el-button
          >
        </div></template
      ></el-dialog
    >
    <el-dialog
      :model-value="!!detail"
      :title="`${detail?.month || ''} 工资明细`"
      width="min(1250px,97vw)"
      destroy-on-close
      @close="detail = undefined"
      ><template v-if="detail"
        ><div class="overview four">
          <div v-for="o in detail.overview" :key="o.type">
            <small>{{ o.name }} · {{ o.count }}条</small
            ><strong>{{ money(o.net) }}<em>元</em></strong>
          </div>
        </div>
        <el-form inline class="erp-query-form" @submit.prevent="searchDetail"
          ><el-form-item label="姓名"
            ><el-input
              v-model="keyword"
              clearable
              style="width: 140px" /></el-form-item
          ><el-form-item label="人员类型"
            ><el-select v-model="kind" clearable style="width: 130px"
              ><el-option
                v-for="item in detail.overview"
                :key="item.type"
                :value="item.type"
                :label="item.name" /></el-select></el-form-item
          ><el-form-item label="状态"
            ><el-select v-model="match" clearable style="width: 140px"
              ><el-option
                v-for="(name, key) in {
                  matched: '已匹配',
                  unmatched: '未匹配',
                  ambiguous: '同名待核对',
                  sent: '已发放',
                  unsent: '未发放',
                }"
                :key="key"
                :value="key"
                :label="name" /></el-select></el-form-item
          ><el-form-item
            ><el-button type="primary" native-type="submit">查询</el-button
            ><el-button
              v-if="canImport"
              :loading="busy"
              @click="action('refresh')"
              >重新匹配账号</el-button
            ></el-form-item
          ></el-form
        >
        <div class="erp-list-panel">
          <el-table :data="detail.rows"
            ><el-table-column
              prop="name"
              label="姓名"
              width="110"
            /><el-table-column
              prop="type_name"
              label="人员类型"
              width="100"
            /><el-table-column label="实发工资（元）" width="145"
              ><template #default="{ row }"
                ><strong>{{ money(row.net) }}</strong></template
              ></el-table-column
            ><el-table-column label="接收账号" min-width="270"
              ><template #default="{ row }"
                ><el-select
                  v-if="canImport && !row.sent_at && row.candidates.length"
                  :model-value="row.user_id"
                  clearable
                  placeholder="选择同名账号"
                  @change="(id) => bind(row as PayrollRow, id)"
                  ><el-option
                    v-for="c in row.candidates"
                    :key="c.id"
                    :value="c.id"
                    :label="c.label" /></el-select
                ><span v-else>{{
                  row.user_id
                    ? row.candidates.find((c) => c.id === row.user_id)?.label ||
                      "原接收账号"
                    : matchName(row.match_status)
                }}</span></template
              ></el-table-column
            ><el-table-column label="发放状态" width="110"
              ><template #default="{ row }"
                ><el-tag :type="row.sent_at ? 'success' : 'info'">{{
                  row.sent_at ? "已发放" : "未发放"
                }}</el-tag></template
              ></el-table-column
            ><el-table-column label="操作" width="100"
              ><template #default="{ row }"
                ><el-button link type="primary" @click="view(row as PayrollRow)"
                  >工资明细</el-button
                ></template
              ></el-table-column
            ></el-table
          ><ListPagination
            v-model:current-page="page"
            v-model:page-size="size"
            :total="detail.total"
            @current-change="run(() => loadDetail())"
            @size-change="searchDetail"
          />
        </div>
        <el-collapse v-if="detail.summaries.length" class="summary"
          ><el-collapse-item title="原表汇总（核对参考）"
            ><el-table :data="detail.summaries"
              ><el-table-column prop="label" label="项目" /><el-table-column
                prop="people_count"
                label="人数" /><el-table-column label="金额（元）"
                ><template #default="{ row }">{{
                  row.amount === null ? "—" : money(row.amount)
                }}</template></el-table-column
              ><el-table-column
                prop="remark"
                label="说明" /></el-table></el-collapse-item></el-collapse></template
      ><template #footer
        ><div class="erp-form-actions">
          <el-button @click="detail = undefined">关闭</el-button
          ><el-button
            v-if="canSend && detail?.status === 'published'"
            :disabled="busy"
            @click="action('withdraw')"
            >撤回工资条</el-button
          ><el-button
            v-if="canSend"
            type="primary"
            :loading="busy"
            @click="action('publish')"
            >{{
              detail?.status === "published" ? "补发未发工资条" : "发放工资条"
            }}</el-button
          >
        </div></template
      ></el-dialog
    ><el-dialog
      :model-value="!!slip"
      title="工资明细"
      width="min(900px,94vw)"
      append-to-body
      @close="slip = undefined"
      ><SlipDetail v-if="slip" :row="slip" /><template #footer
        ><el-button @click="slip = undefined">关闭</el-button></template
      ></el-dialog
    >
  </div>
</template>
<style scoped>
.page-actions{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.payroll-page {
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
.overview {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 20px;
  padding: 22px;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  margin-bottom: 20px;
}
.overview small {
  color: var(--el-text-color-secondary);
}
.overview strong {
  display: block;
  font-size: 25px;
  margin-top: 10px;
  font-variant-numeric: tabular-nums;
}
.overview em {
  font-size: 13px;
  font-style: normal;
  color: var(--el-text-color-secondary);
  margin-left: 8px;
}
.four {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.four strong {
  font-size: 22px;
}
.compact {
  margin-top: 20px;
}
.import-top {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
}
.import-top > div {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 200px;
}

.summary {
  margin-top: 20px;
}
@media (max-width: 700px) {
  .overview {
    grid-template-columns: 1fr 1fr;
  }
  .overview strong {
    font-size: 20px;
  }
  .page-title {
    gap: 15px;
    flex-wrap: wrap;
  }
}
.file-picker {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 32px;
}
.file-name {
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
  max-width: 480px;
}
</style>
