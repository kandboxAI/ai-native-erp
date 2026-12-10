<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { ElMessageBox } from "element-plus";
import type {
  UploadRawFile,
  UploadRequestOptions,
  UploadUserFile,
} from "element-plus";
import { PHOTO_MAX_BYTES } from "@/api/systemFile";
import { message } from "@/utils/message";
import { formatDateTime } from "@/utils/datetime";
import { getHttpErrorMessage } from "@/utils/http";
import { hasPerms } from "@/utils/auth";
import DisposalAssigneeSelect from "./DisposalAssigneeSelect.vue";
import {
  listAssetRegisters,
  type AssetRegister,
} from "@plugins/inv/web/src/api/invAssetManagement";
import {
  completeEquipmentDisposal,
  createEquipmentDisposal,
  deletePendingRepairImage,
  getEquipmentDisposal,
  getEquipmentDisposalSummary,
  getRepairImageBlob,
  listEquipmentDisposals,
  updateEquipmentDisposal,
  uploadDisposalImage,
  voidEquipmentDisposal,
  type DisposalSummary,
  type EquipmentDisposal,
  type RepairImage,
  type AssetDisposalOptions,
} from "@plugins/edu/web/src/api/eduAssetDisposal";

const props = defineProps<{
  options: AssetDisposalOptions;
  canHandle: boolean;
  canExport: boolean;
}>();
const emit = defineEmits<{ changed: [] }>();

const loading = ref(false);
const summaryReady = ref(false);
const rows = ref<EquipmentDisposal[]>([]);
const total = ref(0);
const summary = ref<DisposalSummary>({
  total: 0,
  pending_disposal: 0,
  disposed: 0,
  voided: 0,
});
const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  status_code: "",
  category_code: "",
  created_dates: [] as string[],
});

const formVisible = ref(false);
const formSubmitting = ref(false);
const editing = ref<EquipmentDisposal | null>(null);
const formFiles = ref<UploadUserFile[]>([]);
const assetRegisters = ref<AssetRegister[]>([]);
const assetLoading = ref(false);
const form = reactive({
  asset_id: "",
  receiver_user_id: "",
  device_name: "",
  category_code: "",
  asset_no: "",
  brand_model: "",
  department_name: "",
  location_detail: "",
  disposal_reason: "",
  assessment_note: "",
  remark: "",
});

const completeVisible = ref(false);
const completeSubmitting = ref(false);
const completing = ref<EquipmentDisposal | null>(null);
const completeFiles = ref<UploadUserFile[]>([]);
const completeForm = reactive({
  disposal_method_code: "",
  disposal_date: "",
  handler_user_id: "",
  receiver_user_id: "",
  disposal_note: "",
});

const detailVisible = ref(false);
const current = ref<EquipmentDisposal | null>(null);
const imageUrls = ref<Record<string, string>>({});
const isDeviceImageUploading = computed(() =>
  formFiles.value.some((file) =>
    ["ready", "uploading"].includes(file.status || ""),
  ),
);

const categoryMap = computed(() =>
  Object.fromEntries(
    props.options.categories.map((item) => [item.value, item.label]),
  ),
);
const statusMap = computed(() =>
  Object.fromEntries(
    props.options.disposal_statuses.map((item) => [item.value, item.label]),
  ),
);
const methodMap = computed(() =>
  Object.fromEntries(
    props.options.disposal_methods.map((item) => [item.value, item.label]),
  ),
);

function statusType(status: string) {
  if (status === "disposed") return "success";
  if (status === "voided") return "info";
  return "warning";
}

function today() {
  const value = new Date();
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`;
}

async function load() {
  loading.value = true;
  summaryReady.value = false;
  try {
    const [listResult, summaryResult] = await Promise.all([
      listEquipmentDisposals({
        page: query.page,
        page_size: query.page_size,
        keyword: query.keyword || undefined,
        status_code: query.status_code || undefined,
        category_code: query.category_code || undefined,
        created_date_start: query.created_dates?.[0] || undefined,
        created_date_end: query.created_dates?.[1] || undefined,
      }),
      getEquipmentDisposalSummary(),
    ]);
    rows.value = listResult.data.items;
    total.value = listResult.data.total;
    summary.value = summaryResult.data;
    summaryReady.value = true;
  } finally {
    loading.value = false;
  }
}

function resetQuery() {
  Object.assign(query, {
    page: 1,
    keyword: "",
    status_code: "",
    category_code: "",
    created_dates: [],
  });
  load();
}

function resetForm(row?: EquipmentDisposal | Record<string, any>) {
  const disposal = (row || null) as EquipmentDisposal | null;
  editing.value = disposal;
  Object.assign(form, {
    asset_id: disposal?.asset_id || "",
    receiver_user_id: disposal?.receiver_user_id || "",
    device_name: disposal?.device_name || "",
    category_code: disposal?.category_code || "",
    asset_no: disposal?.asset_no || "",
    brand_model: disposal?.brand_model || "",
    department_name: disposal?.department_name || "",
    location_detail: disposal?.location_detail || "",
    disposal_reason: disposal?.disposal_reason || "",
    assessment_note: disposal?.assessment_note || "",
    remark: disposal?.remark || "",
  });
  formFiles.value = [];
  formVisible.value = true;
}

function onAssetChange(assetId: string) {
  const selected = assetRegisters.value.find((item) => item.id === assetId);
  if (!selected) return;
  form.device_name = selected.item_name;
  form.asset_no = selected.asset_no;
  form.location_detail = selected.location_name;
  form.department_name = selected.department_name || "";
  const mapping: Record<string, string> = {
    teaching_equipment: "teaching",
    it_equipment: "it",
    furniture: "furniture",
    dormitory_facility: "furniture",
  };
  form.category_code = mapping[selected.asset_type_code] || "other";
}

async function loadAssetRegisters(keyword = "") {
  if (!hasPerms("asset_register:list")) return;
  assetLoading.value = true;
  try {
    assetRegisters.value = (
      await listAssetRegisters({
        page: 1,
        page_size: 100,
        keyword: keyword.trim() || undefined,
      })
    ).data.items.filter(
      (item) => !["pending_disposal", "disposed"].includes(item.status_code),
    );
  } finally {
    assetLoading.value = false;
  }
}

function beforeImageUpload(file: UploadRawFile) {
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
    message("仅支持 JPG、PNG 或 WebP 图片", { type: "warning" });
    return false;
  }
  if (file.size > PHOTO_MAX_BYTES) {
    message("单张图片不能超过 10 MB", { type: "warning" });
    return false;
  }
  return true;
}

async function uploadImage(options: UploadRequestOptions) {
  return uploadDisposalImage(
    options.file,
    completeVisible.value ? "asset_disposal_result" : "asset_disposal_device",
  );
}

async function removeImage(file: UploadUserFile) {
  const image = file.response as RepairImage | undefined;
  if (image?.id) await deletePendingRepairImage(image.id);
}

function uploadedIds(
  files: UploadUserFile[],
  requiredMessage?: string,
): string[] | null {
  if (
    files.some((file) => ["ready", "uploading"].includes(file.status || ""))
  ) {
    message("图片仍在上传，请稍候", { type: "warning" });
    return null;
  }
  if (files.some((file) => file.status === "fail")) {
    message("存在上传失败的图片，请删除后重试", { type: "warning" });
    return null;
  }
  const ids = files
    .map((file) => (file.response as RepairImage | undefined)?.id)
    .filter((id): id is string => Boolean(id));
  if (requiredMessage && !ids.length) {
    message(requiredMessage, { type: "warning" });
    return null;
  }
  return ids;
}

async function cleanupPending(files: UploadUserFile[]) {
  const pending = [...files];
  files.splice(0, files.length);
  await Promise.allSettled(
    pending.map((file) => {
      const id = (file.response as RepairImage | undefined)?.id;
      return id ? deletePendingRepairImage(id) : Promise.resolve();
    }),
  );
}

async function submitForm() {
  if (!editing.value && !form.receiver_user_id) {
    return message("请选择后勤接收账号", { type: "warning" });
  }
  if (
    !form.device_name.trim() ||
    !form.category_code ||
    !form.location_detail.trim() ||
    !form.disposal_reason.trim()
  ) {
    return message("请填写设备名称、类别、地点和报废原因", {
      type: "warning",
    });
  }
  const payload = {
    asset_id: form.asset_id || null,
    device_name: form.device_name,
    category_code: form.category_code,
    asset_no: form.asset_no || null,
    brand_model: form.brand_model || null,
    department_name: form.department_name || null,
    location_detail: form.location_detail,
    disposal_reason: form.disposal_reason,
    assessment_note: form.assessment_note || null,
    remark: form.remark || null,
  };
  formSubmitting.value = true;
  try {
    if (editing.value) {
      const { asset_id: _assetId, ...updatePayload } = payload;
      await updateEquipmentDisposal(editing.value.id, {
        ...updatePayload,
        expected_version: editing.value.version_no,
      });
    } else {
      const image_ids = uploadedIds(formFiles.value, "请至少上传一张设备照片");
      if (image_ids === null) return;
      await createEquipmentDisposal({
        ...payload,
        receiver_user_id: form.receiver_user_id,
        image_ids,
      });
    }
    formFiles.value = [];
    formVisible.value = false;
    message(editing.value ? "报废记录已更新" : "报废记录已登记", {
      type: "success",
    });
    await load();
    emit("changed");
  } catch (error) {
    message(getHttpErrorMessage(error, "保存失败，请稍后重试"), {
      type: "error",
    });
  } finally {
    formSubmitting.value = false;
  }
}

function openComplete(row: EquipmentDisposal | Record<string, any>) {
  completing.value = row as EquipmentDisposal;
  Object.assign(completeForm, {
    disposal_method_code: "",
    disposal_date: today(),
    handler_user_id: "",
    receiver_user_id: "",
    disposal_note: "",
  });
  completeFiles.value = [];
  completeVisible.value = true;
}

async function submitComplete() {
  if (
    !completing.value ||
    !completeForm.disposal_method_code ||
    !completeForm.disposal_date ||
    !completeForm.handler_user_id ||
    !completeForm.disposal_note.trim()
  ) {
    return message("请完整填写处置信息", { type: "warning" });
  }
  if (
    (!completing.value.receiver_user_id ||
      (completing.value.asset_id && !completing.value.custody_event_id)) &&
    !completeForm.receiver_user_id
  ) {
    return message("请为旧记录补选后勤接收账号", { type: "warning" });
  }
  const image_ids = uploadedIds(completeFiles.value, "请至少上传一张处置凭证");
  if (image_ids === null) return;
  completeSubmitting.value = true;
  try {
    await completeEquipmentDisposal(completing.value.id, {
      expected_version: completing.value.version_no,
      ...completeForm,
      receiver_user_id: completeForm.receiver_user_id || undefined,
      image_ids,
    });
    completeFiles.value = [];
    completeVisible.value = false;
    message("设备处置已完成", { type: "success" });
    await load();
    emit("changed");
  } catch (error) {
    message(getHttpErrorMessage(error, "完成处置失败"), { type: "error" });
  } finally {
    completeSubmitting.value = false;
  }
}

async function voidRow(row: EquipmentDisposal | Record<string, any>) {
  const disposal = row as EquipmentDisposal;
  try {
    const { value } = await ElMessageBox.prompt(
      "请输入作废原因",
      `作废 ${disposal.disposal_no}`,
      {
        confirmButtonClass: "app-button-danger",
        inputValidator: (value) => Boolean(value?.trim()) || "请输入作废原因",
      },
    );
    await voidEquipmentDisposal(disposal.id, {
      expected_version: disposal.version_no,
      reason: value,
    });
    message("报废记录已作废", { type: "success" });
    await load();
    emit("changed");
  } catch (error: any) {
    if (error === "cancel" || error === "close") return;
    message(getHttpErrorMessage(error, "作废失败"), { type: "error" });
  }
}

function clearImageUrls() {
  Object.values(imageUrls.value).forEach((url) => URL.revokeObjectURL(url));
  imageUrls.value = {};
}

async function openDetail(row: EquipmentDisposal | Record<string, any>) {
  current.value = (
    await getEquipmentDisposal((row as EquipmentDisposal).id)
  ).data;
  detailVisible.value = true;
  clearImageUrls();
  const images = [
    ...current.value.device_images,
    ...current.value.disposal_images,
  ];
  await Promise.all(
    images.map(async (image) => {
      try {
        imageUrls.value[image.id] = URL.createObjectURL(
          await getRepairImageBlob(image.id),
        );
      } catch {
        imageUrls.value[image.id] = "";
      }
    }),
  );
}

function previewList(images: RepairImage[]) {
  return images.map((image) => imageUrls.value[image.id]).filter(Boolean);
}

async function exportLedger() {
  const all: EquipmentDisposal[] = [];
  let page = 1;
  let exportTotal = 0;
  do {
    const result = await listEquipmentDisposals({
      page,
      page_size: 100,
      keyword: query.keyword || undefined,
      status_code: query.status_code || undefined,
      category_code: query.category_code || undefined,
      created_date_start: query.created_dates?.[0] || undefined,
      created_date_end: query.created_dates?.[1] || undefined,
    });
    all.push(...result.data.items);
    exportTotal = result.data.total;
    page += 1;
  } while (all.length < exportTotal);
  const XLSX = await import("xlsx");
  const data = all.map((row) => ({
    报废单号: row.disposal_no,
    来源维修工单: row.source_repair_order_no,
    设备名称: row.device_name,
    资产编号: row.asset_no,
    设备类别: categoryMap.value[row.category_code] || row.category_code,
    品牌型号: row.brand_model,
    使用部门: row.department_name,
    存放地点: row.location_detail,
    报废原因: row.disposal_reason,
    技术判断: row.assessment_note,
    状态: statusMap.value[row.status_code] || row.status_code,
    处置方式: row.disposal_method_code
      ? methodMap.value[row.disposal_method_code]
      : "",
    处置日期: row.disposal_date,
    处置人: row.handler_name,
    后勤接收人: row.receiver_name,
    接收责任部门: row.receiver_department_name,
    处置说明: row.disposal_note,
    登记人: row.applicant_name_snapshot,
    登记时间: row.created_at,
    作废原因: row.void_reason,
    备注: row.remark,
  }));
  const book = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(
    book,
    XLSX.utils.json_to_sheet(data),
    "报废处置台账",
  );
  XLSX.writeFile(
    book,
    `报废处置台账_${new Date().toISOString().slice(0, 10)}.xlsx`,
  );
}

onMounted(async () => {
  await load();
  await loadAssetRegisters();
});
onBeforeUnmount(clearImageUrls);
</script>

<template>
  <ReListHeading data-list-key="disposal-panel-0" />
  <section
    class="summary-grid disposal-summary list-page-summary"
    aria-label="报废处置概览"
  >
    <div
      v-for="item in [
        ['全部报废单', summary.total],
        ['待处置', summary.pending_disposal],
        ['已处置', summary.disposed],
        ['已作废', summary.voided],
      ]"
      :key="String(item[0])"
      class="summary-card"
    >
      <span>{{ item[0] }}</span
      ><strong>{{ summaryReady ? item[1] : "—" }}</strong>
    </div>
  </section>
  <section class="panel list-section list-page">
    <section class="list-query-panel">
      <div class="toolbar list-filters">
        <div class="filters">
          <el-input
            v-model="query.keyword"
            clearable
            placeholder="请输入报废单号、设备、资产编号、部门"
            @keyup.enter="
              query.page = 1;
              load();
            "
          />
          <el-select
            v-model="query.status_code"
            clearable
            placeholder="请选择处置状态"
          >
            <el-option
              v-for="item in options.disposal_statuses"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <el-select
            v-model="query.category_code"
            clearable
            placeholder="请选择设备类别"
          >
            <el-option
              v-for="item in options.categories"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <el-date-picker
            v-model="query.created_dates"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="登记开始"
            end-placeholder="登记结束"
          />
          <div class="list-query-actions">
            <el-button
              data-list-query="search"
              type="primary"
              @click="
                query.page = 1;
                load();
              "
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetQuery"
              >重置</el-button
            >
          </div>
        </div>
      </div>

      <ReListTable
        :list-heading="false"
        list-key="disposal-panel-0"
        :list-refresh="load"
        v-loading="loading"
        :data="rows"
        stripe
      >
        <el-table-column prop="disposal_no" label="报废单号" width="180" />
        <el-table-column
          prop="device_name"
          label="设备/资产编号"
          min-width="210"
        >
          <template #default="{ row }">
            <strong>{{ row.device_name }}</strong>
            <small>{{ row.asset_no || "未填写资产编号" }}</small>
          </template>
        </el-table-column>
        <el-table-column
          prop="receiver_name"
          label="后勤接收人"
          min-width="120"
        />
        <el-table-column
          prop="department_name"
          label="原部门/地点"
          min-width="210"
        >
          <template #default="{ row }">
            {{ row.department_name || "—" }}
            <small>{{ row.location_detail }}</small>
          </template>
        </el-table-column>
        <el-table-column
          prop="source_repair_order_no"
          label="来源"
          min-width="150"
        >
          <template #default="{ row }">
            {{ row.source_repair_order_no || "直接登记" }}
          </template>
        </el-table-column>
        <el-table-column prop="category_code" label="类别" width="110">
          <template #default="{ row }">
            {{ categoryMap[row.category_code] || row.category_code }}
          </template>
        </el-table-column>
        <el-table-column prop="status_code" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status_code)">
              {{ statusMap[row.status_code] || row.status_code }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="登记时间" width="165">
          <template #default="{ row }">{{
            formatDateTime(row.created_at, "—")
          }}</template>
        </el-table-column>
        <el-table-column label="操作" fixed="right" width="220">
          <template #default="{ row }">
            <el-button
              data-action="view"
              link
              type="primary"
              @click="openDetail(row)"
              >查看</el-button
            >
            <el-button
              data-list-action="edit"
              v-if="canHandle && row.status_code === 'pending_disposal'"
              link
              type="primary"
              @click="resetForm(row)"
              >编辑</el-button
            >
            <el-button
              data-action="success"
              v-if="canHandle && row.status_code === 'pending_disposal'"
              link
              type="success"
              @click="openComplete(row)"
              >完成处置</el-button
            >
            <el-button
              data-action="danger"
              v-if="canHandle && row.status_code === 'pending_disposal'"
              link
              type="danger"
              @click="voidRow(row)"
              >作废</el-button
            >
          </template>
        </el-table-column>

        <template #list-actions
          ><div class="actions">
            <el-button
              data-list-action="export"
              v-if="canExport"
              @click="exportLedger"
              >导出报废台账</el-button
            >
            <el-button
              data-action="primary"
              v-if="canHandle"
              type="primary"
              @click="resetForm()"
            >
              登记报废
            </el-button>
          </div></template
        >

        <template #list-pagination
          ><ReListPagination
            v-model:current-page="query.page"
            v-model:page-size="query.page_size"
            :total="total"
            @current-change="load"
            @size-change="
              query.page = 1;
              load();
            "
        /></template>
      </ReListTable>
    </section>
  </section>
  <el-dialog
    v-model="formVisible"
    :title="editing ? '编辑报废记录' : '登记设备报废'"
    width="720px"
    :style="{ maxWidth: 'calc(100vw - 32px)' }"
    @closed="cleanupPending(formFiles)"
  >
    <el-form label-width="100px" class="form-grid">
      <el-form-item
        v-if="!editing && hasPerms('asset_register:list')"
        label="关联资产"
        class="span-2"
      >
        <el-select
          v-model="form.asset_id"
          class="w-full"
          clearable
          filterable
          remote
          :remote-method="loadAssetRegisters"
          :loading="assetLoading"
          placeholder="可选；选择后自动带入资产信息"
          @change="onAssetChange"
        >
          <el-option
            v-for="item in assetRegisters"
            :key="item.id"
            :label="`${item.asset_no} · ${item.item_name} · ${item.location_name}`"
            :value="item.id"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="设备名称" required
        ><el-input v-model="form.device_name"
      /></el-form-item>
      <el-form-item label="设备类别" required>
        <el-select v-model="form.category_code" class="w-full">
          <el-option
            v-for="item in options.categories"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="资产编号"
        ><el-input v-model="form.asset_no"
      /></el-form-item>
      <el-form-item v-if="!editing" label="后勤接收人" required class="span-2">
        <DisposalAssigneeSelect
          v-if="formVisible"
          v-model="form.receiver_user_id"
          :org-id="
            assetRegisters.find((item) => item.id === form.asset_id)?.org_id
          "
        />
      </el-form-item>
      <el-form-item label="品牌型号"
        ><el-input v-model="form.brand_model"
      /></el-form-item>
      <el-form-item label="使用部门"
        ><el-input v-model="form.department_name"
      /></el-form-item>
      <el-form-item label="存放地点" required
        ><el-input v-model="form.location_detail"
      /></el-form-item>
      <el-form-item label="报废原因" required class="span-2">
        <el-input
          v-model="form.disposal_reason"
          type="textarea"
          :rows="3"
          maxlength="2000"
          show-word-limit
        />
      </el-form-item>
      <el-form-item label="技术判断" class="span-2">
        <el-input
          v-model="form.assessment_note"
          type="textarea"
          :rows="3"
          maxlength="2000"
          show-word-limit
        />
      </el-form-item>
      <el-form-item v-if="!editing" label="设备照片" required class="span-2">
        <el-upload
          v-model:file-list="formFiles"
          list-type="picture-card"
          accept="image/jpeg,image/png,image/webp"
          :limit="6"
          :http-request="uploadImage"
          :before-upload="beforeImageUpload"
          :on-remove="removeImage"
        >
          <span class="upload-plus">＋</span>
        </el-upload>
      </el-form-item>
      <el-form-item label="备注" class="span-2"
        ><el-input v-model="form.remark" type="textarea"
      /></el-form-item>
    </el-form>
    <template #footer>
      <div class="erp-form-actions"><div class="erp-form-actions__primary">
      <el-button data-action="neutral" @click="formVisible = false"
        >取消</el-button
      >
      <el-button
        data-action="primary"
        type="primary"
        :loading="formSubmitting"
        :disabled="!editing && isDeviceImageUploading"
        @click="submitForm"
        >保存</el-button
      >

      </div></div>
    </template> </el-dialog
  ><el-dialog
    v-model="completeVisible"
    title="完成报废处置"
    width="620px"
    :style="{ maxWidth: 'calc(100vw - 32px)' }"
    @closed="cleanupPending(completeFiles)"
  >
    <el-form label-width="100px">
      <el-form-item label="处置方式" required>
        <el-select v-model="completeForm.disposal_method_code" class="w-full">
          <el-option
            v-for="item in options.disposal_methods"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="处置日期" required
        ><el-date-picker
          v-model="completeForm.disposal_date"
          value-format="YYYY-MM-DD"
          class="w-full"
      /></el-form-item>
      <el-form-item
        v-if="
          !completing?.receiver_user_id ||
          (completing?.asset_id && !completing?.custody_event_id)
        "
        label="补办后勤接收"
        required
      >
        <DisposalAssigneeSelect
          v-if="completeVisible"
          v-model="completeForm.receiver_user_id"
          :org-id="completing?.org_id"
          permission="asset_disposal:complete"
        />
      </el-form-item>
      <el-form-item label="处置经办人" required>
        <DisposalAssigneeSelect
          v-if="completeVisible"
          v-model="completeForm.handler_user_id"
          :org-id="completing?.org_id"
          purpose="handler"
          permission="asset_disposal:complete"
        />
      </el-form-item>
      <el-form-item label="处置说明" required
        ><el-input
          v-model="completeForm.disposal_note"
          type="textarea"
          :rows="4"
      /></el-form-item>
      <el-form-item label="处置凭证" required>
        <el-upload
          v-model:file-list="completeFiles"
          list-type="picture-card"
          accept="image/jpeg,image/png,image/webp"
          :limit="6"
          :http-request="uploadImage"
          :before-upload="beforeImageUpload"
          :on-remove="removeImage"
        >
          <span class="upload-plus">＋</span>
        </el-upload>
      </el-form-item>
    </el-form>
    <template #footer>
      <div class="erp-form-actions"><div class="erp-form-actions__primary">
      <el-button data-action="neutral" @click="completeVisible = false"
        >取消</el-button
      >
      <el-button
        data-action="success"
        type="primary"
        :loading="completeSubmitting"
        @click="submitComplete"
        >确认完成</el-button
      >

      </div></div>
    </template>
  </el-dialog>
  <el-drawer
    v-model="detailVisible"
    title="报废处置详情"
    size="800px"
    class="disposal-detail-drawer"
    :style="{ maxWidth: '100vw' }"
  >
    <template v-if="current">
      <div class="disposal-detail">
        <div class="detail-head">
          <div class="detail-identity">
            <h2>{{ current.device_name }}</h2>
            <span class="detail-order-no">{{ current.disposal_no }}</span>
          </div>
          <el-tag :type="statusType(current.status_code)">{{
            statusMap[current.status_code] || current.status_code
          }}</el-tag>
        </div>

        <section class="detail-section">
          <h3>资产信息</h3>
          <dl class="detail-grid">
            <div class="detail-field">
              <dt>设备类别</dt>
              <dd>
                {{
                  categoryMap[current.category_code] || current.category_code
                }}
              </dd>
            </div>
            <div class="detail-field">
              <dt>品牌型号</dt>
              <dd>{{ current.brand_model || "未填写" }}</dd>
            </div>
            <div class="detail-field detail-wide">
              <dt>资产编号</dt>
              <dd>
                <span class="asset-identifier">{{
                  current.asset_no || "未填写"
                }}</span>
              </dd>
            </div>
            <div class="detail-field detail-wide">
              <dt>来源维修单</dt>
              <dd>{{ current.source_repair_order_no || "直接登记" }}</dd>
            </div>
            <div class="detail-field">
              <dt>登记人</dt>
              <dd>{{ current.applicant_name_snapshot || "—" }}</dd>
            </div>
            <div class="detail-field">
              <dt>登记时间</dt>
              <dd>{{ formatDateTime(current.created_at, "—") }}</dd>
            </div>
          </dl>
        </section>

        <section class="detail-section">
          <h3>责任交接</h3>
          <dl class="detail-grid">
            <div class="detail-field">
              <dt>原使用部门</dt>
              <dd>{{ current.department_name || "未填写" }}</dd>
            </div>
            <div class="detail-field">
              <dt>后勤接收人</dt>
              <dd>{{ current.receiver_name || "旧记录未关联账号" }}</dd>
            </div>
            <div class="detail-field detail-wide">
              <dt>原存放地点</dt>
              <dd>{{ current.location_detail }}</dd>
            </div>
            <div class="detail-field detail-wide">
              <dt>接收责任部门</dt>
              <dd>{{ current.receiver_department_name || "—" }}</dd>
            </div>
            <div class="detail-field detail-wide">
              <dt>接收后保管</dt>
              <dd>
                {{
                  current.status_code === "disposed"
                    ? "已完成处置，结束有效保管责任"
                    : current.status_code === "voided"
                      ? "已作废，接收责任按历史记录回退"
                      : current.receiver_name
                        ? `个人保管 · ${current.receiver_name}`
                        : "待补办后勤接收"
                }}
              </dd>
            </div>
          </dl>
        </section>

        <section class="detail-section">
          <h3>报废说明</h3>
          <dl class="detail-grid">
            <div class="detail-field detail-wide">
              <dt>报废原因</dt>
              <dd class="detail-prose">{{ current.disposal_reason }}</dd>
            </div>
            <div class="detail-field detail-wide">
              <dt>技术判断</dt>
              <dd class="detail-prose">
                {{ current.assessment_note || "未填写" }}
              </dd>
            </div>
            <div v-if="current.remark" class="detail-field detail-wide">
              <dt>备注</dt>
              <dd class="detail-prose">{{ current.remark }}</dd>
            </div>
          </dl>
        </section>

        <section
          v-if="current.status_code === 'disposed'"
          class="detail-section disposal-result"
        >
          <h3>处置结果</h3>
          <dl class="detail-grid">
            <div class="detail-field">
              <dt>处置方式</dt>
              <dd>
                {{
                  methodMap[current.disposal_method_code || ""] ||
                  current.disposal_method_code ||
                  "未填写"
                }}
              </dd>
            </div>
            <div class="detail-field">
              <dt>处置日期</dt>
              <dd>{{ current.disposal_date || "未填写" }}</dd>
            </div>
            <div class="detail-field">
              <dt>处置经办人</dt>
              <dd>{{ current.handler_name || "未填写" }}</dd>
            </div>
            <div class="detail-field">
              <dt>完成时间</dt>
              <dd>{{ formatDateTime(current.disposed_at, "—") }}</dd>
            </div>
            <div class="detail-field detail-wide">
              <dt>处置说明</dt>
              <dd class="detail-prose">
                {{ current.disposal_note || "未填写" }}
              </dd>
            </div>
          </dl>
        </section>

        <section
          v-if="current.status_code === 'voided'"
          class="detail-section disposal-void"
        >
          <h3>作废记录</h3>
          <dl class="detail-grid">
            <div class="detail-field detail-wide">
              <dt>作废时间</dt>
              <dd>{{ formatDateTime(current.voided_at, "—") }}</dd>
            </div>
            <div class="detail-field detail-wide">
              <dt>作废原因</dt>
              <dd class="detail-prose">
                {{ current.void_reason || "未填写" }}
              </dd>
            </div>
          </dl>
        </section>

        <div
          v-if="current.device_images.length || current.disposal_images.length"
          class="detail-galleries"
          :class="{
            'single-gallery':
              !current.device_images.length || !current.disposal_images.length,
          }"
        >
          <section
            v-if="current.device_images.length"
            class="detail-section photo-section"
          >
            <h3>设备照片</h3>
            <div class="image-grid">
              <el-image
                v-for="image in current.device_images"
                :key="image.id"
                :src="imageUrls[image.id]"
                :preview-src-list="previewList(current.device_images)"
                fit="cover"
                preview-teleported
              />
            </div>
          </section>
          <section
            v-if="current.disposal_images.length"
            class="detail-section photo-section"
          >
            <h3>处置凭证</h3>
            <div class="image-grid">
              <el-image
                v-for="image in current.disposal_images"
                :key="image.id"
                :src="imageUrls[image.id]"
                :preview-src-list="previewList(current.disposal_images)"
                fit="cover"
                preview-teleported
              />
            </div>
          </section>
        </div>
      </div>
    </template>
  </el-drawer>
</template>

<style scoped lang="scss">
.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin: 0 0 16px;
}

.summary-card {
  padding: 18px;
  background: #fff;
  border-radius: 12px;
  box-shadow: 0 5px 18px rgb(31 56 88 / 6%);
}

.summary-card span,
small {
  display: block;
  font-size: 12px;
  color: #7b8798;
}

.summary-card strong {
  display: block;
  margin-top: 8px;
  font-size: 26px;
}

.panel {
  padding: 18px;
  background: #fff;
  border-radius: 14px;
}

.toolbar {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 16px;
}

.filters {
  display: grid;
  flex: 1;
  grid-template-columns: 1.4fr 1fr 1fr 1.4fr auto auto;
  gap: 10px;
}

.actions {
  display: flex;
  gap: 8px;
}

.el-pagination {
  justify-content: flex-end;
  margin-top: 16px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 18px;
}

.span-2 {
  grid-column: 1 / -1;
}

.w-full {
  width: 100%;
}

.upload-plus {
  font-size: 30px;
  color: #64748b;
}

.detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 20px;
}

.detail-head h2 {
  margin: 0 0 8px;
  font-size: 23px;
  font-weight: 600;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.detail-head :deep(.el-tag) {
  flex-shrink: 0;
}

:global(.disposal-detail-drawer .el-drawer__header) {
  padding-bottom: 18px;
  margin-bottom: 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

:global(.disposal-detail-drawer .el-drawer__body) {
  padding: 24px;
  background: var(--el-fill-color-extra-light);
}

.disposal-detail,
.detail-identity {
  min-width: 0;
  color: var(--el-text-color-primary);
}

.detail-order-no {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.detail-section {
  padding: 18px 20px;
  margin-top: 18px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.detail-section h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 16px;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.5;
}

.detail-section h3::before {
  width: 3px;
  height: 14px;
  content: "";
  background: var(--el-color-primary);
  border-radius: 2px;
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 24px;
  margin: 0;
}

.detail-field {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr);
  column-gap: 12px;
  align-items: baseline;
  min-width: 0;
  font-size: 14px;
  line-height: 1.65;
}

.detail-wide {
  grid-column: 1 / -1;
}

.detail-field dt {
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.detail-field dd {
  min-width: 0;
  margin: 0;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.detail-prose {
  white-space: pre-wrap;
}

.asset-identifier {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.detail-galleries {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
  margin-top: 18px;
}

.detail-galleries.single-gallery {
  grid-template-columns: minmax(0, 1fr);
}

.detail-galleries .photo-section {
  min-width: 0;
  margin: 0;
}

.image-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.image-grid .el-image {
  width: 96px;
  height: 96px;
  background: #f1f5f9;
  border-radius: 8px;
}

@media (width <= 1200px) {
  .toolbar {
    flex-direction: column;
  }

  .filters {
    grid-template-columns: repeat(3, 1fr);
    width: 100%;
  }
}

@media (width <= 600px) {
  :global(.disposal-detail-drawer .el-drawer__body) {
    padding: 18px 16px;
  }

  .detail-section {
    padding: 16px;
  }

  .detail-grid,
  .detail-galleries {
    grid-template-columns: minmax(0, 1fr);
  }

  .detail-field {
    grid-template-columns: 84px minmax(0, 1fr);
  }
}
</style>
