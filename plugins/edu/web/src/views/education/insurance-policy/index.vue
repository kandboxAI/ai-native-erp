<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { genFileId, type UploadUserFile } from "element-plus";
import AddFill from "~icons/ri/add-circle-line";
import Refresh from "~icons/ep/refresh";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import InsurancePurchaseNotice from "./InsurancePurchaseNotice.vue";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { PureTableBar } from "@/components/RePureTableBar";
import { getFileUrl, uploadSelectedFiles, type FileItem } from "@/api/systemFile";
import { hasPerms } from "@/utils/auth";
import { DISPLAY_DATETIME_MINUTE_FMT, PICKER_DATETIME_FORMAT, formatTime, toPickerDateTime } from "@/utils/datetime";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
import {
  downloadInsuranceRosterTemplate, getInsurancePolicy, importInsuranceRoster,
  insurancePolicyOptions, insuranceTypeLabels, listInsurancePolicies, listInsurancePolicyStudents,
  parseInsurancePolicyAttachment, parseInsurancePolicyUpload, saveInsurancePolicy,
  type InsurancePolicy, type InsurancePolicyDetail, type InsurancePolicyInput, type InsurancePolicyStudent,
  type InsuranceRosterResult, type InsuranceTypeCode
} from "@plugins/edu/web/src/api/education";
import { downloadBlob } from "@plugins/edu/web/src/api/eduCanteenProcurement";

defineOptions({ name: "StuInsurancePolicies" });

const route = useRoute();
const router = useRouter();
const canOpenStudent = computed(() => hasPerms("student:list"));
const canManage = computed(() => hasPerms("student_insurance_policy:manage"));
const canPublishNotice = computed(() => hasPerms("student_insurance_notice:manage"));
const canImport = computed(() => hasPerms("student_insurance_policy:import"));
const report = (error: unknown, fallback: string) =>
  message(getHttpErrorMessage(error, fallback), { type: "error" });
const filters = reactive({ keyword: "", type_code: "" });
const effectiveDates = ref<[string, string] | null>(null);
const pagination = reactive({ currentPage: 1, pageSize: 20, total: 0 });
const rows = ref<InsurancePolicy[]>([]);
const loading = ref(false);
const columns: TableColumnList = [
  { type: "index", label: "序号", width: 70 },
  { prop: "org_name", label: "所属组织", minWidth: 130 },
  { prop: "insurer_name", label: "保险公司", minWidth: 160 },
  { prop: "policy_no", label: "保单号", minWidth: 150 },
  { prop: "type_codes", label: "保险类型", minWidth: 180, slot: "types" },
  { prop: "effective_at", label: "生效时间", width: 166, slot: "effective" },
  { prop: "expiry_at", label: "保障截止时间", width: 170, slot: "expiry" },
  { prop: "attachment_count", label: "附件", width: 100, slot: "attachments" },
  { prop: "student_count", label: "已关联人数", width: 110, slot: "linkedStudents" },
  { label: "操作", width: 175, fixed: "right", slot: "operation" }
];
async function load() {
  loading.value = true;
  try {
    const { data } = await listInsurancePolicies({
      page: pagination.currentPage, page_size: pagination.pageSize, keyword: filters.keyword,
      type_code: filters.type_code || undefined, effective_from: effectiveDates.value?.[0],
      effective_to: effectiveDates.value?.[1]
    });
    rows.value = data.list;
    pagination.total = data.total;
  } catch (error) {
    report(error, "保单查询失败");
  } finally {
    loading.value = false;
  }
}
function search() {
  pagination.currentPage = 1;
  void load();
}
function resetSearch() {
  Object.assign(filters, { keyword: "", type_code: "" });
  effectiveDates.value = null;
  search();
}

const detail = ref<InsurancePolicyDetail>();
const detailVisible = ref(false);
async function openDetail(id: string) {
  try {
    detail.value = (await getInsurancePolicy(id)).data;
    detailVisible.value = true;
  } catch (error) {
    report(error, "保单详情加载失败");
  }
}

const linkedVisible = ref(false);
const linkedPolicy = ref<Pick<InsurancePolicy, "id" | "policy_no">>();
const linkedRows = ref<InsurancePolicyStudent[]>([]);
const linkedKeyword = ref("");
const linkedPage = ref(1);
const linkedTotal = ref(0);
const linkedLoading = ref(false);
const linkedPageSize = 20;

async function loadLinkedStudents() {
  const policy = linkedPolicy.value;
  if (!policy) return;
  linkedLoading.value = true;
  try {
    const { data } = await listInsurancePolicyStudents(policy.id, {
      page: linkedPage.value, page_size: linkedPageSize, keyword: linkedKeyword.value.trim()
    });
    if (linkedPolicy.value !== policy) return;
    linkedRows.value = data.list;
    linkedTotal.value = data.total;
  } catch (error) {
    if (linkedPolicy.value !== policy) return;
    linkedRows.value = [];
    linkedTotal.value = 0;
    report(error, "关联学生加载失败");
  } finally {
    if (linkedPolicy.value === policy) linkedLoading.value = false;
  }
}

function searchLinkedStudents() {
  linkedPage.value = 1;
  void loadLinkedStudents();
}

function resetLinkedStudents() {
  linkedKeyword.value = "";
  searchLinkedStudents();
}

function openLinkedStudents(policy: Pick<InsurancePolicy, "id" | "policy_no">) {
  linkedPolicy.value = { id: policy.id, policy_no: policy.policy_no };
  linkedRows.value = [];
  linkedTotal.value = 0;
  linkedVisible.value = true;
  resetLinkedStudents();
}

function openStudentProfile(studentId: string) {
  linkedVisible.value = false;
  detailVisible.value = false;
  void router.push(`/students/list/profile/${studentId}`);
}

const openingPolicy = ref(false);
const editorVisible = ref(false);
const editId = ref("");
const importAfterSave = ref(false);
const saving = ref(false);
const parsing = ref(false);
const editorBusy = computed(() => saving.value || parsing.value);
const pending = ref<UploadUserFile[]>([]);
const existing = ref<InsurancePolicyDetail["attachments"][number]>();
const attachmentTypes = ["application/pdf", "image/jpeg", "image/png", "image/webp"];
const maxAttachmentBytes = 20 * 1024 * 1024;
const emptyPolicy = (): InsurancePolicyInput => ({
  org_id: "", insurer_name: "", policy_no: "", type_codes: [],
  effective_at: "", expiry_at: "", remark: null, attachment_ids: []
});
const form = reactive(emptyPolicy());
const coverageRange = computed<[string, string] | null>({
  get: (): [string, string] | null => form.effective_at && form.expiry_at
    ? [form.effective_at, form.expiry_at]
    : null,
  set: range => {
    form.effective_at = range?.[0] || "";
    form.expiry_at = range?.[1] || "";
  }
});
async function edit(policy?: InsurancePolicyDetail) {
  if (openingPolicy.value) return;
  let orgId = policy?.org_id;
  if (!policy) {
    openingPolicy.value = true;
    try {
      const { data } = await insurancePolicyOptions();
      const currentOrg = data.organizations.find(org => org.id === data.default_org_id);
      orgId = currentOrg?.id || (data.organizations.length === 1 ? data.organizations[0].id : undefined);
      if (!orgId) {
        message("无法自动确定可登记保单的学校或校区，请联系管理员", { type: "warning" });
        return;
      }
    } catch (error) {
      report(error, "保单选项加载失败");
      return;
    } finally {
      openingPolicy.value = false;
    }
  }
  editId.value = policy?.id || "";
  importAfterSave.value = false;
  Object.assign(form, policy ? {
    org_id: policy.org_id, insurer_name: policy.insurer_name, policy_no: policy.policy_no,
    type_codes: [...policy.type_codes], effective_at: toPickerDateTime(policy.effective_at) || "",
    expiry_at: toPickerDateTime(policy.expiry_at) || "", remark: policy.remark, attachment_ids: []
  } : { ...emptyPolicy(), org_id: orgId });
  existing.value = policy?.attachments[0];
  pending.value = [];
  editorVisible.value = true;
}
const attachmentLimit = () => message("请选择一份保单回执，更换前请先移除已选文件", { type: "warning" });
function pasteAttachment(event: ClipboardEvent) {
  if (editorBusy.value) return;
  const image = Array.from(event.clipboardData?.files || []).find(file => file.type.startsWith("image/"));
  if (!image) return;
  event.preventDefault();
  if (existing.value || pending.value.length) {
    attachmentLimit();
    return;
  }
  if (!attachmentTypes.includes(image.type) || image.size > maxAttachmentBytes) {
    message("请粘贴不超过 20 MB 的 JPG、PNG 或 WebP 图片", { type: "warning" });
    return;
  }
  const uid = genFileId();
  const name = `保单截图.${image.type.split("/")[1]}`;
  const raw = Object.assign(new File([image], name, { type: image.type }), { uid });
  pending.value = [{ name, uid, raw, status: "ready" }];
}
async function parseAttachment() {
  const file = pending.value[0]?.raw;
  if (editorBusy.value || (!file && !existing.value)) return;
  if (file && (!attachmentTypes.includes(file.type) || file.size > maxAttachmentBytes)) {
    message("请选择不超过 20 MB 的 PDF、JPG、PNG 或 WebP 文件", { type: "warning" });
    return;
  }
  parsing.value = true;
  try {
    const { data } = file
      ? await parseInsurancePolicyUpload(file)
      : await parseInsurancePolicyAttachment(editId.value, existing.value!.id);
    const missing: string[] = [];
    if (data.insurer_name) form.insurer_name = data.insurer_name;
    else missing.push("保险公司");
    if (data.policy_no) form.policy_no = data.policy_no;
    else missing.push("保单号");

    const start = toPickerDateTime(data.effective_at);
    const end = toPickerDateTime(data.expiry_at);
    if (start && end) coverageRange.value = [start, end];
    else missing.push(start ? "保障截止时间" : end ? "生效时间" : "保障期限");

    if (!data.insurer_name && !data.policy_no && !start && !end) {
      message("未识别到保单信息，请换用清晰附件或手动填写", { type: "warning" });
    } else if (missing.length) {
      const recognized = start && !end ? `。已识别生效时间 ${formatTime(data.effective_at)}`
        : end && !start ? `。已识别截止时间 ${formatTime(data.expiry_at)}` : "";
      message(`请补充或核对未识别字段：${missing.join("、")}${recognized}`, { type: "warning" });
    } else {
      message("已回填保单信息，请核对后保存", { type: "success" });
    }
  } catch (error) {
    report(error, "保单解析失败");
  } finally {
    parsing.value = false;
  }
}
async function save() {
  if (editorBusy.value) return;
  if (!form.org_id || !form.insurer_name.trim() || !form.policy_no.trim() || !form.type_codes.length || !coverageRange.value) {
    message("请填写保险公司、保单号、保险类型和保障期限", { type: "warning" });
    return;
  }
  if (form.expiry_at < form.effective_at) {
    message("保障截止时间不能早于生效时间", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const attachmentIds: string[] = [];
    for (const attachment of pending.value) {
      const [id] = await uploadSelectedFiles([attachment], "student_insurance_policy_attachment", {
        maxBytes: maxAttachmentBytes, types: attachmentTypes
      });
      attachment.response = { id };
      attachmentIds.push(id);
    }
    const { data } = await saveInsurancePolicy({ ...form, attachment_ids: attachmentIds }, editId.value || undefined);
    editorVisible.value = false;
    message("保单已保存", { type: "success" });
    if (!editId.value && canImport.value && importAfterSave.value) {
      startImport({ ...form, id: data.id });
    }
    if (detailVisible.value) await openDetail(data.id);
    await load();
  } catch (error) {
    report(error, "保单保存失败");
  } finally {
    saving.value = false;
  }
}

const rosterVisible = ref(false);
const rosterPolicy = ref<Pick<InsurancePolicy, "id" | "insurer_name" | "policy_no" | "type_codes" | "effective_at">>();
const rosterYear = ref<number>();
const rosterTypes = ref<InsuranceTypeCode[]>([]);
const rosterFiles = ref<UploadUserFile[]>([]);
const rosterFile = computed(() => rosterFiles.value[0]?.raw);
const rosterLimit = () => message("请先移除已选文件，再上传新的 Excel", { type: "warning" });
const result = ref<InsuranceRosterResult>();
const rosterPreviewPage = ref(1);
const rosterPreviewPageSize = 20;
const rosterPreviewRows = computed(() => {
  const offset = (rosterPreviewPage.value - 1) * rosterPreviewPageSize;
  return result.value?.matched_students.slice(offset, offset + rosterPreviewPageSize) ?? [];
});
const importing = ref(false);
const confirmed = ref(false);
function startImport(policy: NonNullable<typeof rosterPolicy.value>) {
  rosterPolicy.value = policy;
  rosterYear.value = Number(policy.effective_at.slice(0, 4));
  rosterTypes.value = [];
  rosterFiles.value = [];
  result.value = undefined;
  confirmed.value = false;
  rosterVisible.value = true;
}
watch([rosterYear, rosterTypes, rosterFile], () => {
  result.value = undefined;
  confirmed.value = false;
}, { deep: true });
async function submitRoster(preview: boolean) {
  if (!rosterPolicy.value || !rosterFile.value || !rosterYear.value || !rosterTypes.value.length) return;
  importing.value = true;
  try {
    const { data } = await importInsuranceRoster(
      rosterPolicy.value.id, rosterFile.value, rosterYear.value, rosterTypes.value, preview
    );
    rosterPreviewPage.value = 1;
    result.value = data;
    if (!preview) {
      confirmed.value = true;
      message(`匹配 ${data.matched} 名学生，实际变更 ${data.changed} 人`, { type: "success" });
      await load();
    }
  } catch (error) {
    report(error, preview ? "名单预览失败" : "名单导入失败");
  } finally {
    importing.value = false;
  }
}
const downloadingAttachment = ref(false);
async function downloadAttachment(file: FileItem) {
  if (downloadingAttachment.value) return;
  downloadingAttachment.value = true;
  try {
    const { data } = await getFileUrl(file.id);
    const response = await fetch(data.url);
    if (!response.ok) throw new Error("附件下载失败");
    downloadBlob(await response.blob(), data.file_name);
  } catch (error) {
    report(error, "附件下载失败");
  } finally {
    downloadingAttachment.value = false;
  }
}

async function downloadTemplate() {
  try {
    downloadBlob(await downloadInsuranceRosterTemplate(), "保单参保名单模板.xlsx");
  } catch (error) {
    report(error, "模板下载失败");
  }
}
onMounted(() => void load());
watch(() => route.query.policy, id => {
  if (typeof id === "string" && id) void openDetail(id);
}, { immediate: true });
</script>

<template>
  <ReListPresentation>
    <div class="list-page list-presentation-container">
      <PureTableBar title="保单台账" :columns="columns" table-key="student-insurance-policies" @refresh="load">
        <template #buttons>
          <InsurancePurchaseNotice v-if="canPublishNotice" />
          <ActionButton v-if="canManage" intent="create" data-list-action="create" :icon="useRenderIcon(AddFill)"
            :disabled="openingPolicy" @click="edit()">登记保单</ActionButton>
        </template>
        <template #default="{ size, dynamicColumns }">
          <el-form class="erp-query-form list-filters" inline :model="filters" @submit.prevent="search">
            <el-form-item label="关键词">
              <el-input v-model="filters.keyword" clearable maxlength="160" placeholder="保险公司 / 保单号" class="w-45!" />
            </el-form-item>
            <el-form-item label="保险类型">
              <el-select v-model="filters.type_code" clearable placeholder="全部类型" class="w-45!">
                <el-option v-for="(label, code) in insuranceTypeLabels" :key="code" :label="label" :value="code" />
              </el-select>
            </el-form-item>
            <el-form-item label="生效日期">
              <el-date-picker v-model="effectiveDates" type="daterange" value-format="YYYY-MM-DD"
                start-placeholder="开始日期" end-placeholder="结束日期" />
            </el-form-item>
            <el-form-item>
              <el-button data-list-query="search" type="primary" native-type="submit" :icon="useRenderIcon(Refresh)"
                :loading="loading">查询</el-button>
              <el-button data-list-query="reset" :disabled="loading" @click="resetSearch">重置</el-button>
            </el-form-item>
          </el-form>

          <ReListTable
            engine="pure"
            list-key="student-insurance-policies"
            :list-heading="false"
            :list-refresh="load"
            adaptive
            :data="rows"
            :columns="dynamicColumns"
            :size="size"
            :loading="loading"
            :pagination="pagination"
            row-key="id"
            align-whole="center"
            table-layout="auto"
            show-overflow-tooltip
            empty-text="暂无保单"
            :header-cell-style="{ background: 'var(--el-fill-color-light)', color: 'var(--el-text-color-primary)' }"
            @page-current-change="load"
            @page-size-change="search"
          >
            <template #types="{ row }">
              <el-space wrap>
                <el-tag v-for="code in (row as InsurancePolicy).type_codes" :key="code" size="small" effect="plain">
                  {{ insuranceTypeLabels[code] }}
                </el-tag>
              </el-space>
            </template>
            <template #effective="{ row }">{{ formatTime(row.effective_at) }}</template>
            <template #expiry="{ row }">{{ formatTime(row.expiry_at, "—") }}</template>
            <template #attachments="{ row }">
              <span v-if="row.attachment_count">{{ row.attachment_count }} 份</span>
              <el-tag v-else type="info" size="small" effect="plain">待上传</el-tag>
            </template>
            <template #linkedStudents="{ row }">
              <el-button v-if="row.student_count" link data-action="view" @click="openLinkedStudents(row)">
                {{ row.student_count }} 人
              </el-button>
              <span v-else>0</span>
            </template>
            <template #operation="{ row }">
              <el-button link data-action="view" @click="openDetail(row.id)">详情</el-button>
              <el-button v-if="canImport" link data-action="import" @click="startImport(row as InsurancePolicy)">
                导入参保名单
              </el-button>
            </template>
          </ReListTable>
        </template>
      </PureTableBar>

      <el-dialog v-model="detailVisible" title="保单详情" width="min(720px, 94vw)">
        <template v-if="detail">
          <el-descriptions :column="2" border>
            <el-descriptions-item label="保险公司">{{ detail.insurer_name }}</el-descriptions-item>
            <el-descriptions-item label="保单号">{{ detail.policy_no }}</el-descriptions-item>
            <el-descriptions-item label="生效时间">
              {{ formatTime(detail.effective_at) }}
            </el-descriptions-item>
            <el-descriptions-item label="保障截止时间">
              {{ formatTime(detail.expiry_at) }}
            </el-descriptions-item>
            <el-descriptions-item label="保险类型" :span="2">
              <el-space wrap>
                <el-tag v-for="code in detail.type_codes" :key="code" effect="plain">{{ insuranceTypeLabels[code] }}</el-tag>
              </el-space>
            </el-descriptions-item>
            <el-descriptions-item label="备注" :span="2">{{ detail.remark || "—" }}</el-descriptions-item>
            <el-descriptions-item label="保单附件" :span="2">
              <div v-for="file in detail.attachments" :key="file.id" class="flex flex-wrap items-center gap-3">
                <el-link :href="file.url" target="_blank" rel="noopener noreferrer">{{ file.file_name }}</el-link>
                <ActionButton intent="download" size="small" :loading="downloadingAttachment"
                  @click="downloadAttachment(file)">下载附件</ActionButton>
              </div>
              <span v-if="!detail.attachments.length">暂无附件</span>
            </el-descriptions-item>
          </el-descriptions>
          <footer class="erp-form-actions">
            <div class="erp-form-actions__primary">
              <el-button @click="detailVisible = false">关闭</el-button>
              <el-button @click="openLinkedStudents(detail)">查看关联学生</el-button>
              <el-button v-if="canManage" @click="edit(detail)">编辑保单</el-button>
              <ActionButton v-if="canImport" intent="import" @click="startImport(detail)">导入参保名单</ActionButton>
            </div>
          </footer>
        </template>
      </el-dialog>

      <el-dialog v-model="linkedVisible" title="关联学生" width="min(820px, 94vw)" append-to-body>
        <el-form class="erp-query-form list-filters" inline @submit.prevent="searchLinkedStudents">
          <el-form-item label="保单号">
            <span>{{ linkedPolicy?.policy_no }}</span>
          </el-form-item>
          <el-form-item label="学生">
            <el-input v-model="linkedKeyword" maxlength="80" clearable placeholder="姓名或学号" />
          </el-form-item>
          <el-form-item>
            <el-button data-list-query="search" type="primary" native-type="submit" :loading="linkedLoading">查询</el-button>
            <el-button data-list-query="reset" :disabled="linkedLoading" @click="resetLinkedStudents">重置</el-button>
          </el-form-item>
        </el-form>
        <div class="erp-list-panel">
          <el-table v-loading="linkedLoading" :data="linkedRows" row-key="student_id" max-height="440"
            empty-text="暂无符合条件的关联学生">
            <el-table-column prop="student_no" label="学号" min-width="110" show-overflow-tooltip />
            <el-table-column label="姓名" min-width="110" show-overflow-tooltip>
              <template #default="{ row }">
                <el-button v-if="canOpenStudent" link type="primary"
                  @click="openStudentProfile(row.student_id)">{{ row.student_name || "查看档案" }}</el-button>
                <span v-else>{{ row.student_name || "—" }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="class_name" label="当前班级" min-width="130" show-overflow-tooltip>
              <template #default="{ row }">{{ row.class_name || "—" }}</template>
            </el-table-column>
            <el-table-column label="参保年度及险种" min-width="250">
              <template #default="{ row }">
                <div v-for="item in (row as InsurancePolicyStudent).coverage" :key="item.insurance_year">
                  {{ item.insurance_year }} 年 · {{ item.type_codes.map(code => insuranceTypeLabels[code]).join("、") }}
                </div>
              </template>
            </el-table-column>
          </el-table>
          <ListPagination v-model:current-page="linkedPage" :page-size="linkedPageSize" :total="linkedTotal"
            layout="total, prev, pager, next" :disabled="linkedLoading" @current-change="loadLinkedStudents" />
        </div>
        <footer class="erp-form-actions">
          <div class="erp-form-actions__primary"><el-button @click="linkedVisible = false">关闭</el-button></div>
        </footer>
      </el-dialog>

      <el-dialog v-model="editorVisible" :title="editId ? '编辑保单' : '登记保单'" width="min(720px, 94vw)"
        :show-close="!editorBusy" :close-on-click-modal="false" :close-on-press-escape="!editorBusy" append-to-body>
        <el-form :model="form" label-position="top" :disabled="editorBusy" @paste="pasteAttachment" @submit.prevent="save">
          <el-form-item label="保单附件">
            <div class="w-full">
              <div v-if="existing" class="flex flex-wrap items-center gap-3">
                <el-link :href="existing.url" target="_blank" rel="noopener noreferrer">{{ existing.file_name }}</el-link>
                <ActionButton intent="download" size="small" :loading="downloadingAttachment"
                  @click="downloadAttachment(existing)">下载附件</ActionButton>
              </div>
              <el-upload v-else v-model:file-list="pending" drag :auto-upload="false" :limit="1"
                :disabled="editorBusy" :on-exceed="attachmentLimit" accept=".pdf,.jpg,.jpeg,.png,.webp">
                <ActionButton intent="upload" :disabled="editorBusy">选择附件</ActionButton>
                <div class="el-upload__text mt-2">也可拖拽一份文件到这里</div>
                <template #tip>
                  <div class="el-upload__tip">限一份，也可粘贴截图。支持 20 MB 以内的 PDF、JPG、PNG、WebP。</div>
                </template>
              </el-upload>
              <el-space wrap class="mt-2">
                <el-button type="primary" plain :loading="parsing" :disabled="saving || (!pending.length && !existing)"
                  @click="parseAttachment">智能解析</el-button>
              </el-space>
            </div>
          </el-form-item>
          <div class="grid grid-cols-1 gap-x-5 sm:grid-cols-2">
            <el-form-item label="保险公司" required><el-input v-model="form.insurer_name" maxlength="160" /></el-form-item>
            <el-form-item label="保单号" required><el-input v-model="form.policy_no" maxlength="100" /></el-form-item>
          </div>
          <el-form-item label="保险类型" required>
            <el-checkbox-group v-model="form.type_codes">
              <el-checkbox v-for="(label, code) in insuranceTypeLabels" :key="code" :value="code">{{ label }}</el-checkbox>
            </el-checkbox-group>
          </el-form-item>
          <el-form-item label="保障期限" required>
            <el-date-picker v-model="coverageRange" type="datetimerange"
              :format="DISPLAY_DATETIME_MINUTE_FMT" time-format="HH:mm" :value-format="PICKER_DATETIME_FORMAT"
              start-placeholder="生效时间" end-placeholder="保障截止时间" class="w-full!" />
          </el-form-item>
          <el-form-item label="备注"><el-input v-model="form.remark" type="textarea" :rows="3" maxlength="500" show-word-limit /></el-form-item>
          <el-checkbox v-if="!editId && canImport" v-model="importAfterSave">保存后导入参保名单</el-checkbox>
          <footer class="erp-form-actions">
            <div class="erp-form-actions__primary">
              <el-button :disabled="editorBusy" @click="editorVisible = false">取消</el-button>
              <el-button type="primary" native-type="submit" :loading="saving" :disabled="parsing">保存</el-button>
            </div>
          </footer>
        </el-form>
      </el-dialog>

      <el-dialog v-model="rosterVisible" title="导入参保名单" width="min(680px, 94vw)"
        :show-close="!importing" :close-on-click-modal="false" :close-on-press-escape="!importing" append-to-body>
        <el-descriptions v-if="rosterPolicy" class="mb-4" :column="2" border>
          <el-descriptions-item label="保险公司">{{ rosterPolicy.insurer_name }}</el-descriptions-item>
          <el-descriptions-item label="保单号">{{ rosterPolicy.policy_no }}</el-descriptions-item>
        </el-descriptions>
        <el-form label-position="top" :disabled="importing || confirmed" @submit.prevent>
          <div class="grid grid-cols-1 gap-x-5 sm:grid-cols-2">
            <el-form-item label="保险类型" required>
              <el-checkbox-group v-model="rosterTypes">
                <el-checkbox v-for="code in rosterPolicy?.type_codes" :key="code" :value="code">{{ insuranceTypeLabels[code] }}</el-checkbox>
              </el-checkbox-group>
            </el-form-item>
            <el-form-item label="登记年度" required>
              <el-input-number v-model="rosterYear" :min="2000" :max="2200" :precision="0" controls-position="right" />
            </el-form-item>
          </div>
          <el-form-item label="Excel 名单" required>
            <el-upload v-model:file-list="rosterFiles" class="w-full" drag :auto-upload="false"
              :disabled="importing || confirmed" :limit="1" :on-exceed="rosterLimit" accept=".xlsx">
              <div class="el-upload__text">拖入 .xlsx 文件，或<em>点击选择</em></div>
            </el-upload>
          </el-form-item>
        </el-form>
        <template v-if="result">
          <el-alert :type="result.errors.length || !result.matched ? 'warning' : 'success'" :closable="false" show-icon class="mb-4"
            :title="(confirmed ? '匹配 ' + result.matched + ' 人，实际变更 ' + result.changed : '可导入 ' + result.matched) + ' 人，未参保跳过 ' + result.skipped + ' 行，异常 ' + new Set(result.errors.map(item => item.row)).size + ' 行'" />
          <section v-if="!confirmed && result.matched_students.length" class="erp-list-panel mb-4">
            <h3 class="mb-2 text-sm font-semibold">本次将导入的学生</h3>
            <ReListTable list-key="insurance-roster-preview" :list-controls="false"
              :data="rosterPreviewRows" border max-height="280">
              <el-table-column prop="row" label="Excel 行号" width="110" />
              <el-table-column label="学生姓名" min-width="110" show-overflow-tooltip>
                <template #default="{ row }">{{ row.student_name || "—" }}</template>
              </el-table-column>
              <el-table-column prop="student_no" label="学号" min-width="120" show-overflow-tooltip />
              <el-table-column label="当前班级" min-width="120" show-overflow-tooltip>
                <template #default="{ row }">{{ row.class_name || "—" }}</template>
              </el-table-column>
            </ReListTable>
            <ListPagination v-if="result.matched_students.length > rosterPreviewPageSize"
              v-model:current-page="rosterPreviewPage" :page-size="rosterPreviewPageSize"
              :total="result.matched_students.length" layout="total, prev, pager, next" />
          </section>
          <ReListTable v-if="result.errors.length" list-key="insurance-roster-errors" :list-controls="false"
            :data="result.errors" border max-height="260">
            <el-table-column prop="row" label="Excel 行号" width="110" />
            <el-table-column prop="message" label="原因" />
          </ReListTable>
        </template>
        <footer class="erp-form-actions">
          <div v-if="!confirmed" class="erp-form-actions__secondary">
            <ActionButton intent="download" :disabled="importing" @click="downloadTemplate">下载模板</ActionButton>
          </div>
          <div class="erp-form-actions__primary">
            <el-button :disabled="importing" @click="rosterVisible = false">{{ confirmed ? "关闭" : "取消" }}</el-button>
            <el-button v-if="!confirmed" :type="result?.matched ? 'default' : 'primary'"
              :disabled="!rosterFile || !rosterTypes.length || !rosterYear" :loading="importing" @click="submitRoster(true)">
              {{ result ? "重新预览" : "预览" }}
            </el-button>
            <el-button v-if="!confirmed && result?.matched" type="primary"
              :loading="importing" @click="submitRoster(false)">确认导入</el-button>
          </div>
        </footer>
      </el-dialog>
    </div>
  </ReListPresentation>
</template>
