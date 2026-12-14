<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import type {
  UploadRawFile,
  UploadRequestOptions,
  UploadUserFile
} from "element-plus";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import { formatDateTime } from "@/utils/datetime";
import { getToken, hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import {
  acceptRepairOrder,
  addRepairProgress,
  getRepairOptions,
  getRepairOrder,
  getRepairSummary,
  listRepairOrders,
  outsourceRepairOrder,
  rejectRepairOrder,
  submitRepairAcceptance,
  acceptRepairResult,
  rejectRepairResult,
  type RepairOptions,
  type RepairOrder,
  type RepairSummary
} from "@plugins/edu/web/src/api/eduRepairOrder";
import { convertRepairToDisposal } from "@plugins/edu/web/src/api/eduAssetDisposal";
import DisposalAssigneeSelect from "./DisposalAssigneeSelect.vue";
import {
  discardFile,
  uploadFile,
  type FileItem
} from "@plugins/edu/web/src/api/eduFile";

defineOptions({ name: "RepairOrderManagement" });
const route = useRoute();

const loading = ref(false);
const summaryReady = ref(false);
const rows = ref<RepairOrder[]>([]);
const total = ref(0);
const detailVisible = ref(false);
const actionVisible = ref(false);
const actionSubmitting = ref(false);
const current = ref<RepairOrder | null>(null);
const actionFiles = ref<UploadUserFile[]>([]);
const actionType = ref<
  "accept" | "progress" | "outsource" | "complete" | "reject" | "scrap"
>("accept");
const options = ref<RepairOptions>({
  categories: [],
  urgencies: [],
  statuses: []
});
const summary = ref<RepairSummary>({
  total: 0,
  pending: 0,
  processing: 0,
  pending_acceptance: 0,
  overdue: 0,
  completed: 0
});
const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  source_key:
    typeof route.query.source_key === "string" ? route.query.source_key : "",
  status_code: "",
  category_code: "",
  urgency_code: "",
  overdue: undefined as boolean | undefined
});
const form = reactive({
  handler_name: "",
  expected_completed_at: "",
  note: "",
  outsource_unit: "",
  outsource_person: "",
  outsource_phone: "",
  outsource_reason: "",
  outsource_cost: undefined as number | undefined,
  completion_note: "",
  reason: "",
  brand_model: "",
  disposal_reason: "",
  receiver_user_id: "",
  assessment_note: "",
  disposal_remark: ""
});

const canHandle = computed(() => hasPerms("repair_order:handle"));
const acceptanceBusy = ref(false);
const canAcceptResult = computed(() =>
  current.value?.status_code === "pending_acceptance" &&
  current.value.reporter_user_id === getToken()?.userId && hasPerms("repair_order:accept")
);
const canConvertToDisposal = computed(
  () => canHandle.value && hasPerms("asset_disposal:create")
);
const canExport = computed(() => hasPerms("repair_order:export"));
const isRequiredActionImageUploading = computed(
  () =>
    ["progress", "complete", "scrap"].includes(actionType.value) &&
    actionFiles.value.some(file =>
      ["ready", "uploading"].includes(file.status || "")
    )
);
const actionTitles = {
  accept: "受理工单",
  progress: "记录维修进度",
  outsource: "登记外派维修",
  complete: "提交上报人验收",
  reject: "驳回报修工单",
  scrap: "转为报废处置"
};
const statusMap = computed(() =>
  Object.fromEntries(
    options.value.statuses.map(item => [item.value, item.label])
  )
);
const categoryMap = computed(() =>
  Object.fromEntries(
    options.value.categories.map(item => [item.value, item.label])
  )
);
const urgencyMap = computed(() =>
  Object.fromEntries(
    options.value.urgencies.map(item => [item.value, item.label])
  )
);

function statusType(status: string) {
  if (status === "completed") return "success";
  if (["rejected", "cancelled"].includes(status)) return "info";
  if (["processing", "outsourced", "pending_acceptance"].includes(status))
    return "warning";
  return "primary";
}

function locationText(row: Record<string, any>) {
  return [
    row.campus_name,
    row.building_name,
    row.room_name,
    row.location_detail
  ]
    .filter(Boolean)
    .join(" · ");
}

function formatMoney(value: number | null) {
  return value == null ? "未填写" : `¥${Number(value).toFixed(2)}`;
}

function repairOrderFilters() {
  return {
    keyword: query.keyword || undefined,
    source_key: query.source_key || undefined,
    status_code: query.status_code || undefined,
    category_code: query.category_code || undefined,
    urgency_code: query.urgency_code || undefined,
    overdue: query.overdue
  };
}

async function load() {
  loading.value = true;
  summaryReady.value = false;
  try {
    const [listResult, summaryResult] = await Promise.all([
      listRepairOrders({
        ...repairOrderFilters(),
        page: query.page,
        page_size: query.page_size
      }),
      getRepairSummary()
    ]);
    rows.value = listResult.data.items;
    total.value = listResult.data.total;
    summary.value = summaryResult.data;
    summaryReady.value = true;
  } finally {
    loading.value = false;
  }
}

async function openDetail(row: Record<string, any>) {
  const sequence = ++detailSequence;
  const result = await getRepairOrder(String(row.id));
  if (sequence !== detailSequence) return;
  current.value = result.data;
  detailVisible.value = true;
}

let detailSequence = 0;
async function openNotificationDetail(id: unknown) {
  const sequence = ++detailSequence;
  detailVisible.value = false;
  current.value = null;
  if (typeof id !== "string" || !id || !hasPerms("repair_order:detail")) return;
  try {
    const result = await getRepairOrder(id);
    if (sequence !== detailSequence) return;
    current.value = result.data;
    detailVisible.value = true;
  } catch (error) {
    if (sequence === detailSequence) {
      message(getHttpErrorMessage(error, "工单详情加载失败"), {
        type: "error"
      });
    }
  }
}

async function decideAcceptance(approved: boolean) {
  if (!current.value || !canAcceptResult.value || acceptanceBusy.value) return;
  const row = current.value;
  acceptanceBusy.value = true;
  try {
    let note = "上报人验收通过";
    if (approved) {
      await ElMessageBox.confirm("确认设备已恢复正常，维修结果符合要求？", "验收通过");
    } else {
      const result = await ElMessageBox.prompt("请填写验收不通过的原因", "退回维修", {
        inputValidator: value => Boolean(value?.trim()) && value.trim().length <= 500 || "请填写500字以内的原因",
      });
      note = result.value.trim();
    }
    await (approved ? acceptRepairResult : rejectRepairResult)(row.id, { version_no: row.version_no, note });
    message("验收结果已保存", { type: "success" });
    await openDetail({ id: row.id });
    await load();
  } catch (error) {
    if (error !== "cancel" && error !== "close") message(getHttpErrorMessage(error, "验收失败，请刷新后重试"), { type: "error" });
  } finally { acceptanceBusy.value = false; }
}

watch(
  () => (route.name === "RepairOrderManagement" ? route.query.id : undefined),
  openNotificationDetail,
  { immediate: true }
);

function imagePreviewList(images: FileItem[]) {
  return images.map(item => item.url).filter(Boolean);
}

function resetForm() {
  Object.assign(form, {
    handler_name: "",
    expected_completed_at: "",
    note: "",
    outsource_unit: "",
    outsource_person: "",
    outsource_phone: "",
    outsource_reason: "",
    outsource_cost: undefined,
    completion_note: "",
    reason: "",
    brand_model: "",
    disposal_reason: "",
    receiver_user_id: "",
    assessment_note: "",
    disposal_remark: ""
  });
}

function openAction(type: typeof actionType.value) {
  if (!current.value) return;
  resetForm();
  actionType.value = type;
  form.handler_name = current.value.handler_name || "";
  form.expected_completed_at =
    current.value.expected_completed_at?.replace(" ", "T") || "";
  actionFiles.value = [];
  actionVisible.value = true;
}

function beforeActionImageUpload(file: UploadRawFile) {
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
    message("仅支持 JPG、PNG 或 WebP 图片", { type: "warning" });
    return false;
  }
  const maxSizeMB = actionType.value === "complete" ? 10 : 2;
  if (file.size > maxSizeMB * 1024 * 1024) {
    message(`单张图片不能超过${maxSizeMB}MB`, { type: "warning" });
    return false;
  }
  return true;
}

function uploadActionImage(options: UploadRequestOptions) {
  const scene =
    actionType.value === "scrap"
      ? "asset_disposal_device"
      : actionType.value === "complete"
        ? "repair_completion"
        : "repair_progress";
  // Element Plus 会根据返回的 Promise 自动触发一次 onSuccess/onError。
  // 不在此处手动回调，避免第二次成功回调用 undefined 覆盖附件响应。
  return uploadFile(options.file, scene);
}

async function removeActionImage(file: UploadUserFile) {
  const image = file.response as FileItem | undefined;
  if (!image?.id) return;
  try {
    await discardFile(image.id);
  } catch {
    message("临时图片清理失败，将自动过期", { type: "warning" });
  }
}

function actionImageIds(
  required = false,
  requiredMessage = "请至少上传一张完工照片"
): string[] | null {
  if (
    actionFiles.value.some(file =>
      ["ready", "uploading"].includes(file.status || "")
    )
  ) {
    message("图片仍在上传，请稍候", { type: "warning" });
    return null;
  }
  if (actionFiles.value.some(file => file.status === "fail")) {
    message("存在上传失败的图片，请删除后重试", { type: "warning" });
    return null;
  }
  const ids = actionFiles.value
    .map(file => (file.response as FileItem | undefined)?.id)
    .filter((id): id is string => Boolean(id));
  if (required && !ids.length) {
    message(requiredMessage, { type: "warning" });
    return null;
  }
  return ids;
}

async function cleanupActionImages() {
  const files = actionFiles.value;
  actionFiles.value = [];
  await Promise.allSettled(
    files.map(file => {
      const id = (file.response as FileItem | undefined)?.id;
      return id ? discardFile(id) : Promise.resolve();
    })
  );
}

async function submitAction() {
  if (!current.value) return;
  const id = current.value.id;
  const version_no = current.value.version_no;
  let request: Promise<any>;
  if (actionType.value === "accept") {
    if (!form.handler_name.trim())
      return message("请填写维修负责人", { type: "warning" });
    request = acceptRepairOrder(id, {
      version_no,
      handler_name: form.handler_name,
      expected_completed_at: form.expected_completed_at || null,
      note: form.note || null
    });
  } else if (actionType.value === "progress") {
    if (!form.note.trim())
      return message("请填写进度说明", { type: "warning" });
    const image_ids = actionImageIds(true, "请至少上传一张进度照片");
    if (image_ids === null) return;
    request = addRepairProgress(id, {
      version_no,
      note: form.note,
      expected_completed_at: form.expected_completed_at || null,
      image_ids
    });
  } else if (actionType.value === "outsource") {
    if (
      !form.outsource_unit.trim() ||
      !form.outsource_person.trim() ||
      !form.outsource_phone.trim() ||
      !form.outsource_reason.trim()
    )
      return message("请完整填写外派信息", { type: "warning" });
    request = outsourceRepairOrder(id, {
      version_no,
      outsource_unit: form.outsource_unit,
      outsource_person: form.outsource_person,
      outsource_phone: form.outsource_phone,
      outsource_reason: form.outsource_reason,
      outsource_cost: form.outsource_cost ?? null,
      expected_completed_at: form.expected_completed_at || null
    });
  } else if (actionType.value === "complete") {
    if (!form.completion_note.trim())
      return message("请填写维修完成说明", { type: "warning" });
    const completion_image_ids = actionImageIds(true);
    if (completion_image_ids === null) return;
    request = submitRepairAcceptance(id, {
      version_no,
      completion_note: form.completion_note,
      completion_image_ids
    });
  } else if (actionType.value === "reject") {
    if (!form.reason.trim())
      return message("请填写驳回原因", { type: "warning" });
    request = rejectRepairOrder(id, { version_no, reason: form.reason });
  } else {
    if (!form.disposal_reason.trim())
      return message("请填写报废原因", { type: "warning" });
    if (!form.receiver_user_id)
      return message("请选择后勤接收账号", { type: "warning" });
    const image_ids = actionImageIds(true, "请至少上传一张设备照片");
    if (image_ids === null) return;
    request = convertRepairToDisposal(id, {
      version_no,
      receiver_user_id: form.receiver_user_id,
      brand_model: form.brand_model || null,
      disposal_reason: form.disposal_reason,
      assessment_note: form.assessment_note || null,
      remark: form.disposal_remark || null,
      image_ids
    });
  }
  actionSubmitting.value = true;
  try {
    const result = await request;
    if (actionType.value === "scrap") {
      detailVisible.value = false;
      current.value = null;
    } else {
      current.value = result.data;
    }
    actionFiles.value = [];
    actionVisible.value = false;
    message("操作成功", { type: "success" });
    await load();
  } catch (error) {
    message(getHttpErrorMessage(error, "操作失败，请稍后重试"), {
      type: "error"
    });
  } finally {
    actionSubmitting.value = false;
  }
}

function resetQuery() {
  Object.assign(query, {
    page: 1,
    keyword: "",
    source_key: "",
    status_code: "",
    category_code: "",
    urgency_code: "",
    overdue: undefined
  });
  load();
}

async function exportLedger() {
  const filters = repairOrderFilters();
  const exportRows: RepairOrder[] = [];
  let page = 1;
  let exportTotal = 0;
  do {
    const result = await listRepairOrders({ ...filters, page, page_size: 100 });
    exportRows.push(...result.data.items);
    exportTotal = result.data.total;
    page += 1;
  } while (exportRows.length < exportTotal);
  const XLSX = await import("xlsx");
  const data = exportRows.map(row => ({
    工单号: row.order_no,
    设备名称: row.device_name,
    设备类别: categoryMap.value[row.category_code] || row.category_code,
    上报人: row.reporter_name_snapshot,
    上报部门: row.reporter_department_name_snapshot,
    故障地点: locationText(row),
    紧急程度: urgencyMap.value[row.urgency_code] || row.urgency_code,
    状态: statusMap.value[row.status_code] || row.status_code,
    处理方式: row.processing_mode_code === "external" ? "外派维修" : "内部维修",
    维修负责人: row.handler_name,
    外派单位: row.outsource_unit,
    ...('outsource_person' in row ? { 外派人员: row.outsource_person } : {}),
    ...('outsource_phone' in row ? { 外派联系电话: row.outsource_phone } : {}),
    外派原因: row.outsource_reason,
    维修费用: row.outsource_cost,
    预计完成: row.expected_completed_at,
    是否逾期: row.overdue ? "是" : "否",
    撤销原因: row.cancel_reason,
    驳回原因: row.reject_reason,
    上报时间: row.created_at,
    完成时间: row.completed_at
  }));
  const book = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(
    book,
    XLSX.utils.json_to_sheet(data),
    "维修工单台账"
  );
  XLSX.writeFile(
    book,
    `维修工单台账_${new Date().toISOString().slice(0, 10)}.xlsx`
  );
}

onMounted(async () => {
  options.value = (await getRepairOptions()).data;
  await load();
});
</script>

<template>
  <ReListPresentation>
  <div class="repair-page list-page list-presentation-container">
    <ReListHeading data-list-key="index-0" />
    <section class="summary-grid list-page-summary">
      <div
        v-for="item in [
          ['全部工单', summary.total],
          ['待受理', summary.pending],
          ['处理中', summary.processing],
          ['待验收', summary.pending_acceptance],
          ['已逾期', summary.overdue],
          ['已完成', summary.completed],
        ]"
        :key="String(item[0])"
        class="summary-card"
      >
        <span>{{ item[0] }}</span
        ><strong>{{ summaryReady ? item[1] : "—" }}</strong>
      </div>
    </section>

    <section class="panel list-section">

      <section class="list-query-panel">
        <div class="filters list-filters" role="search" aria-label="维修工单筛选">
          <div class="filter-fields">
            <el-input
              v-model="query.keyword"
              class="filter-keyword"
              clearable
              aria-label="工单号、设备、地点或上报人"
              placeholder="请输入工单号、设备、地点、上报人"
              @keyup.enter="
                query.page = 1;
                load();
              "
            />
            <el-select
              v-model="query.source_key"
              clearable
              placeholder="请选择工单来源"
              aria-label="工单来源"
            >
              <el-option
                v-for="item in options.sources || []"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <el-select
              v-model="query.status_code"
              clearable
              placeholder="请选择工单状态"
              aria-label="工单状态"
            >
              <el-option
                v-for="item in options.statuses"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <el-select
              v-model="query.category_code"
              clearable
              placeholder="请选择设备类别"
              aria-label="设备类别"
            >
              <el-option
                v-for="item in options.categories"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <el-select
              v-model="query.urgency_code"
              clearable
              placeholder="请选择紧急程度"
              aria-label="紧急程度"
            >
              <el-option
                v-for="item in options.urgencies"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <el-select
              v-model="query.overdue"
              clearable
              placeholder="请选择时效状态"
              aria-label="时效状态"
            >
              <el-option label="已逾期" :value="true" /><el-option
                label="未逾期"
                :value="false"
              />
            </el-select>
          </div>
          <div class="filter-actions">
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

        <ReListTable
          :list-heading="false"
          list-key="index-0"
          :list-refresh="load"
          v-loading="loading"
          :data="rows"
          stripe
        >
          <el-table-column
            prop="order_no"
            label="工单号"
            fixed="left"
            width="180"
            show-overflow-tooltip
          />
          <el-table-column prop="device_name" label="设备/地点" min-width="240">
            <template #default="{ row }"
              ><strong>{{ row.device_name }}</strong
              ><small>{{ locationText(row) }}</small></template
            >
          </el-table-column>
          <el-table-column
            prop="reporter_name_snapshot"
            label="上报人"
            min-width="130"
          >
            <template #default="{ row }"
              >{{ row.reporter_name_snapshot
              }}<small>{{
                row.reporter_department_name_snapshot || "—"
              }}</small></template
            >
          </el-table-column>
          <el-table-column prop="category_code" label="类别" width="110"
            ><template #default="{ row }">{{
              categoryMap[row.category_code] || row.category_code
            }}</template></el-table-column
          >
          <el-table-column prop="urgency_code" label="紧急程度" width="100"
            ><template #default="{ row }"
              ><el-tag
                :type="
                  row.urgency_code === 'emergency'
                    ? 'danger'
                    : row.urgency_code === 'urgent'
                      ? 'warning'
                      : 'info'
                "
                >{{ urgencyMap[row.urgency_code] || row.urgency_code }}</el-tag
              ></template
            ></el-table-column
          >
          <el-table-column
            prop="handler_name"
            label="维修负责人"
            min-width="120"
          />
          <el-table-column prop="status_code" label="状态" width="125"
            ><template #default="{ row }"
              ><el-tag :type="statusType(row.status_code)">{{
                statusMap[row.status_code] || row.status_code
              }}</el-tag
              ><el-tag v-if="row.overdue" type="danger" size="small"
                >逾期</el-tag
              ></template
            ></el-table-column
          >
          <el-table-column prop="created_at" label="上报时间" width="165">
            <template #default="{ row }">{{ formatDateTime(row.created_at, "—") }}</template>
          </el-table-column>
          <el-table-column label="操作" fixed="right" width="100"
            ><template #default="{ row }"
              ><el-button data-action="view" link type="primary" @click="openDetail(row)"
                >查看处理</el-button
              ></template
            ></el-table-column
          >

          <template #list-actions
            ><el-button
              data-list-action="export"
              v-if="canExport"
              @click="exportLedger"
              >导出维修工单</el-button
            ></template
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

    <el-drawer
      v-model="detailVisible"
      title="维修工单详情"
      size="800px"
      class="repair-detail-drawer"
      :style="{ maxWidth: '100vw' }"
    >
      <template v-if="current">
        <div class="repair-detail">
          <div class="detail-head">
            <div class="detail-identity">
              <h2>{{ current.device_name }}</h2>
              <span class="detail-order-no">{{ current.order_no }}</span>
            </div>
            <div class="detail-status">
              <el-tag :type="statusType(current.status_code)">{{
                statusMap[current.status_code] || current.status_code
              }}</el-tag
              ><el-tag v-if="current.overdue" type="danger">逾期</el-tag>
            </div>
          </div>
          <section class="detail-section">
            <h3>设备与故障</h3>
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
                <dt>紧急程度</dt>
                <dd>
                  {{ urgencyMap[current.urgency_code] || current.urgency_code }}
                </dd>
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
                <dt>故障地点</dt>
                <dd>{{ locationText(current) }}</dd>
              </div>
              <div class="detail-field detail-wide">
                <dt>故障描述</dt>
                <dd class="detail-prose">{{ current.fault_description }}</dd>
              </div>
            </dl>
          </section>
          <section class="detail-section">
            <h3>上报与联系</h3>
            <dl class="detail-grid">
              <div class="detail-field">
                <dt>上报人</dt>
                <dd>{{ current.reporter_name_snapshot }}</dd>
              </div>
              <div class="detail-field">
                <dt>联系人</dt>
                <dd>
                  {{ current.contact_name || current.reporter_name_snapshot }}
                </dd>
              </div>
              <div class="detail-field">
                <dt>联系电话</dt>
                <dd>{{ current.contact_phone }}</dd>
              </div>
              <div class="detail-field">
                <dt>上报时间</dt>
                <dd>{{ formatDateTime(current.created_at, "—") }}</dd>
              </div>
            </dl>
          </section>
          <section class="detail-section">
            <h3>维修处理</h3>
            <dl class="detail-grid">
              <div class="detail-field">
                <dt>维修负责人</dt>
                <dd>{{ current.handler_name || "待受理" }}</dd>
              </div>
              <div class="detail-field">
                <dt>预计完成</dt>
                <dd>
                  {{ formatDateTime(current.expected_completed_at, "未设置") }}
                </dd>
              </div>
              <template v-if="current.processing_mode_code === 'external'">
                <div class="detail-field">
                  <dt>外派单位</dt>
                  <dd>{{ current.outsource_unit || "未填写" }}</dd>
                </div>
                <div v-if="'outsource_person' in current" class="detail-field">
                  <dt>外派人员</dt>
                  <dd>{{ current.outsource_person || "未填写" }}</dd>
                </div>
                <div v-if="'outsource_phone' in current" class="detail-field">
                  <dt>外派电话</dt>
                  <dd>{{ current.outsource_phone || "未填写" }}</dd>
                </div>
                <div class="detail-field">
                  <dt>维修费用</dt>
                  <dd>{{ formatMoney(current.outsource_cost) }}</dd>
                </div>
              </template>
              <div
                v-if="current.completion_note"
                class="detail-field detail-wide"
              >
                <dt>完工说明</dt>
                <dd class="detail-prose">{{ current.completion_note }}</dd>
              </div>
            </dl>
          </section>

          <div
            v-if="
              current.report_images.length || current.completion_images.length
            "
            class="detail-galleries"
            :class="{
              'single-gallery':
                !current.report_images.length ||
                !current.completion_images.length,
            }"
          >
            <section
              v-if="current.report_images.length"
              class="photo-section detail-section"
            >
              <h3>报修现场照片</h3>
              <div class="image-grid">
                <el-image
                  v-for="image in current.report_images"
                  :key="image.id"
                  :src="image.url"
                  :preview-src-list="imagePreviewList(current.report_images)"
                  fit="cover"
                  preview-teleported
                />
              </div>
            </section>
            <section
              v-if="current.completion_images.length"
              class="photo-section detail-section"
            >
              <h3>完工照片</h3>
              <div class="image-grid">
                <el-image
                  v-for="image in current.completion_images"
                  :key="image.id"
                  :src="image.url"
                  :preview-src-list="imagePreviewList(current.completion_images)"
                  fit="cover"
                  preview-teleported
                />
              </div>
            </section>
          </div>

          <section class="detail-section detail-timeline">
            <h3>工单时间线</h3>
            <el-timeline>
              <el-timeline-item
                v-for="item in current.progress"
                :key="item.id"
                :timestamp="item.created_at"
                placement="top"
              >
                <strong>{{ item.operator_name_snapshot }}</strong>
                <p>{{ item.note }}</p>
                <div v-if="item.images.length" class="image-grid timeline-images">
                  <el-image
                    v-for="image in item.images"
                    :key="image.id"
                    :src="image.url"
                    :preview-src-list="imagePreviewList(item.images)"
                    fit="cover"
                    preview-teleported
                  />
                </div>
              </el-timeline-item>
            </el-timeline>
          </section>

          <div
            v-if="
              canAcceptResult ||
              (canHandle &&
                ['pending', 'processing', 'outsourced'].includes(
                  current.status_code,
                ))
            "
            class="erp-form-actions repair-detail-actions"
          >
            <div class="erp-form-actions__primary">
              <template v-if="canAcceptResult">
                <el-button
                  type="danger"
                  plain
                  :disabled="acceptanceBusy"
                  @click="decideAcceptance(false)"
                  >退回维修</el-button
                >
                <el-button
                  type="success"
                  :disabled="acceptanceBusy"
                  @click="decideAcceptance(true)"
                  >验收通过</el-button
                >
              </template>
              <template v-if="canHandle">
                <el-button
                  data-action="warning"
                  v-if="current.status_code === 'pending'"
                  type="danger"
                  plain
                  @click="openAction('reject')"
                  >驳回</el-button
                >
                <el-button
                  data-action="success"
                  v-if="current.status_code === 'pending'"
                  type="primary"
                  @click="openAction('accept')"
                  >受理</el-button
                >
                <el-button
                  data-action="edit"
                  v-if="
                    ['processing', 'outsourced'].includes(current.status_code)
                  "
                  type="primary"
                  @click="openAction('progress')"
                  >记录进度</el-button
                >
                <el-button
                  data-action="primary"
                  v-if="current.status_code === 'processing'"
                  type="warning"
                  @click="openAction('outsource')"
                  >转外派</el-button
                >
                <el-button
                  data-action="danger"
                  v-if="
                    canConvertToDisposal &&
                    ['pending', 'processing', 'outsourced'].includes(
                      current.status_code,
                    )
                  "
                  type="danger"
                  plain
                  @click="openAction('scrap')"
                  >转报废</el-button
                >
                <el-button
                  data-action="primary"
                  v-if="
                    ['processing', 'outsourced'].includes(current.status_code)
                  "
                  type="success"
                  @click="openAction('complete')"
                  >提交验收</el-button
                >
              </template>
            </div>
          </div>
        </div>
      </template>
    </el-drawer>

    <el-dialog
      v-model="actionVisible"
      :title="actionTitles[actionType]"
      width="560px"
      :style="{ maxWidth: 'calc(100vw - 32px)' }"
      @closed="cleanupActionImages"
    >
      <el-form label-width="110px">
        <template v-if="actionType === 'accept'">
          <el-form-item label="维修负责人" required
            ><el-input v-model="form.handler_name" maxlength="128"
          /></el-form-item>
          <el-form-item label="预计完成"
            ><el-date-picker
              v-model="form.expected_completed_at"
              type="datetime"
              value-format="YYYY-MM-DDTHH:mm:ss"
          /></el-form-item>
          <el-form-item label="受理说明"
            ><el-input
              v-model="form.note"
              type="textarea"
              maxlength="500"
              show-word-limit
          /></el-form-item>
        </template>
        <template v-else-if="actionType === 'progress'">
          <el-form-item label="进度说明" required
            ><el-input
              v-model="form.note"
              type="textarea"
              :rows="4"
              maxlength="2000"
              show-word-limit
          /></el-form-item>
          <el-form-item label="预计完成"
            ><el-date-picker
              v-model="form.expected_completed_at"
              type="datetime"
              value-format="YYYY-MM-DDTHH:mm:ss"
          /></el-form-item>
          <el-form-item label="进度照片" required>
            <el-upload
              v-model:file-list="actionFiles"
              list-type="picture-card"
              accept="image/jpeg,image/png,image/webp"
              :limit="6"
              :http-request="uploadActionImage"
              :before-upload="beforeActionImageUpload"
              :on-remove="removeActionImage"
            >
              <span class="upload-plus">＋</span>
            </el-upload>
          </el-form-item>
        </template>
        <template v-else-if="actionType === 'outsource'">
          <el-form-item label="外派单位" required
            ><el-input v-model="form.outsource_unit"
          /></el-form-item>
          <el-form-item label="外派人员" required
            ><el-input v-model="form.outsource_person"
          /></el-form-item>
          <el-form-item label="联系电话" required
            ><el-input v-model="form.outsource_phone"
          /></el-form-item>
          <el-form-item label="外派原因" required
            ><el-input v-model="form.outsource_reason" type="textarea"
          /></el-form-item>
          <el-form-item label="预计完成"
            ><el-date-picker
              v-model="form.expected_completed_at"
              type="datetime"
              value-format="YYYY-MM-DDTHH:mm:ss"
          /></el-form-item>
          <el-form-item label="维修费用"
            ><el-input-number
              v-model="form.outsource_cost"
              :min="0"
              :precision="2"
          /></el-form-item>
        </template>
        <template v-else-if="actionType === 'complete'">
          <el-form-item label="完工说明" required
            ><el-input
              v-model="form.completion_note"
              type="textarea"
              :rows="4"
              maxlength="2000"
              show-word-limit
          /></el-form-item>
          <el-form-item label="完工照片" required>
            <el-upload
              v-model:file-list="actionFiles"
              list-type="picture-card"
              accept="image/jpeg,image/png,image/webp"
              :limit="6"
              :http-request="uploadActionImage"
              :before-upload="beforeActionImageUpload"
              :on-remove="removeActionImage"
            >
              <span class="upload-plus">＋</span>
              <template #tip>
                <div class="el-upload__tip">
                  支持 JPG、PNG、WebP，最多 6 张，单张不超过 10MB。
                </div>
              </template>
            </el-upload>
          </el-form-item>
        </template>
        <template v-else-if="actionType === 'reject'">
          <el-alert
            title="驳回后工单将结束，上报人会收到驳回原因。"
            type="warning"
            :closable="false"
          />
          <el-form-item label="驳回原因" required
            ><el-input
              v-model="form.reason"
              type="textarea"
              maxlength="500"
              show-word-limit
          /></el-form-item>
        </template>
        <template v-else>
          <el-alert
            title="转报废同时完成后勤接收：责任转至所选账号及其部门，设备改为个人保管并停止正常流转。"
            type="warning"
            :closable="false"
          />
          <el-form-item label="后勤接收人" required>
            <DisposalAssigneeSelect v-if="actionVisible && actionType === 'scrap'" v-model="form.receiver_user_id" :org-id="current?.org_id" />
          </el-form-item>
          <el-form-item label="品牌型号"
            ><el-input v-model="form.brand_model" maxlength="128"
          /></el-form-item>
          <el-form-item label="报废原因" required
            ><el-input
              v-model="form.disposal_reason"
              type="textarea"
              :rows="4"
              maxlength="2000"
              show-word-limit
          /></el-form-item>
          <el-form-item label="技术判断"
            ><el-input
              v-model="form.assessment_note"
              type="textarea"
              maxlength="2000"
              show-word-limit
          /></el-form-item>
          <el-form-item label="设备照片" required>
            <el-upload
              v-model:file-list="actionFiles"
              list-type="picture-card"
              accept="image/jpeg,image/png,image/webp"
              :limit="6"
              :http-request="uploadActionImage"
              :before-upload="beforeActionImageUpload"
              :on-remove="removeActionImage"
            >
              <span class="upload-plus">＋</span>
            </el-upload>
          </el-form-item>
          <el-form-item label="备注"
            ><el-input
              v-model="form.disposal_remark"
              type="textarea"
              maxlength="2000"
              show-word-limit
          /></el-form-item>
        </template>
      </el-form>
      <template #footer>
        <div class="erp-form-actions">
          <div class="erp-form-actions__primary">
            <el-button data-action="neutral" @click="actionVisible = false">
              取消
            </el-button>
            <el-button
              data-action="primary"
              type="primary"
              :loading="actionSubmitting"
              :disabled="isRequiredActionImageUploading"
              @click="submitAction"
            >
              确认提交
            </el-button>
          </div>
        </div>
      </template>
    </el-dialog>
  </div>
  </ReListPresentation>
</template>

<style scoped lang="scss">
.repair-page {
  min-height: 100%;
  padding: 20px;
  background: #f5f7fb;
}

.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 26px 30px;
  color: #fff;
  background: linear-gradient(135deg, #174ea6, #1677ff);
  border-radius: 16px;
}

.hero h1 {
  margin: 4px 0 8px;
  font-size: 28px;
}

.hero p {
  margin: 0;
  opacity: 0.9;
}

.eyebrow {
  font-size: 13px;
  letter-spacing: 1px;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 12px;
  margin: 16px 0;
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

.filters {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding-bottom: 16px;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.filter-fields {
  display: grid;
  flex: 1;
  grid-template-columns: minmax(240px, 1.6fr) repeat(5, minmax(120px, 1fr));
  gap: 12px;
  min-width: 0;
}

.filter-fields > * {
  width: 100%;
  min-width: 0;
}

.filter-actions {
  display: flex;
  flex: none;
  gap: 8px;
}

.filter-actions :deep(.el-button) {
  margin: 0;
}

.el-pagination {
  justify-content: flex-end;
  margin-top: 16px;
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

:global(.repair-detail-drawer .el-drawer__header) {
  padding-bottom: 18px;
  margin-bottom: 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

:global(.repair-detail-drawer .el-drawer__body) {
  padding: 24px;
  background: var(--el-fill-color-extra-light);
}

.repair-detail {
  min-width: 0;
  color: var(--el-text-color-primary);
}

.detail-identity {
  min-width: 0;
}

.detail-order-no {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.detail-status {
  display: flex;
  flex-shrink: 0;
  flex-wrap: wrap;
  gap: 8px;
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

.repair-detail .image-grid .el-image {
  width: 96px;
  height: 96px;
}

.detail-timeline :deep(.el-timeline) {
  padding: 2px 0 0 4px;
}

.detail-timeline :deep(.el-timeline-item__timestamp) {
  color: var(--el-text-color-secondary);
  font-variant-numeric: tabular-nums;
}

.detail-timeline p {
  line-height: 1.7;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.repair-detail-actions :deep(.el-button) {
  margin: 0;
}

.photo-section {
  margin: 20px 0;
}

.photo-section h3 {
  margin: 0 0 12px;
}

.image-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.image-grid .el-image {
  width: 112px;
  height: 112px;
  background: #f1f5f9;
  border-radius: 8px;
}

.timeline-images {
  margin-top: 10px;
}

.timeline-images .el-image {
  width: 80px;
  height: 80px;
}

.upload-plus {
  font-size: 30px;
  color: #64748b;
}

h3 {
  margin: 24px 0 16px;
}

.el-timeline p {
  margin: 6px 0 0;
  color: #5f6b7a;
}

@media (width <= 1400px) {
  .filter-fields {
    grid-template-columns: minmax(0, 1.6fr) repeat(2, minmax(0, 1fr));
  }
}

@media (width <= 1100px) {
  .summary-grid {
    grid-template-columns: repeat(3, 1fr);
  }

  .filters {
    flex-direction: column;
  }

  .filter-fields {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    width: 100%;
  }

  .filter-actions {
    align-self: flex-end;
  }
}

@media (width <= 760px) {
  .filter-fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .filter-keyword {
    grid-column: 1 / -1;
  }
}

@media (width <= 600px) {
  :global(.repair-detail-drawer .el-drawer__body) {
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

@media (width <= 480px) {
  .filter-fields {
    grid-template-columns: minmax(0, 1fr);
  }

  .filter-actions {
    align-self: stretch;
  }

  .filter-actions :deep(.el-button) {
    flex: 1;
  }
}
</style>
