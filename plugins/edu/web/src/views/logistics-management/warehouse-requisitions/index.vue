<script setup lang="ts">
import { formatQuantity } from "@/utils/quantity";
import { formatDateTime } from "@/utils/datetime";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import ActionButton from "@/components/ActionButton/index.vue";
import {
  exportMaterialRequisitions,
  getMaterialRequisition,
  getMaterialRequisitionOptions,
  listMaterialRequisitions,
  requisitionStatusLabels,
  requisitionStatusText,
  requisitionReviewProgress,
  type MaterialRequisition,
  type RequisitionWarehouseOption,
} from "@plugins/inv/web/src/api/inventoryRequisition";

import RequisitionDetail from "@plugins/inv/web/src/views/inventory/components/RequisitionDetail.vue";

defineOptions({ name: "LogisticsWarehouseRequisitions" });
const route = useRoute();

const loading = ref(false);
const exporting = ref(false);
const rows = ref<MaterialRequisition[]>([]);
const total = ref(0);
const detailVisible = ref(false);
const current = ref<MaterialRequisition | null>(null);
const warehouses = ref<RequisitionWarehouseOption[]>([]);
const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  status_code: "",
  warehouse_id: "",
  handling_type_key: "",
});

const canExport = computed(() => hasPerms("inventory_requisition:export"));
const statusLabels = requisitionStatusLabels;

function statusType(status: string) {
  if (status === "received") return "success";
  if (["approved", "pending_receipt", "receipt_exception"].includes(status))
    return "warning";
  if (["rejected", "withdrawn"].includes(status)) return "info";
  return "primary";
}

function materialSummary(row: any) {
  const names = row.lines.slice(0, 2).map((item) => item.item_name_snapshot);
  return `${names.join("、")}${row.lines.length > 2 ? ` 等${row.lines.length}种` : ""}`;
}

let listSequence = 0;
async function load() {
  const sequence = ++listSequence;
  loading.value = true;
  try {
    const result = await listMaterialRequisitions({
      ...query,
      keyword: query.keyword || undefined,
      status_code: query.status_code || undefined,
      warehouse_id: query.warehouse_id || undefined,
      handling_type_key: query.handling_type_key || undefined,
      include_review: true,
    });
    if (sequence !== listSequence) return;
    rows.value = result.data.items;
    total.value = result.data.total;
  } catch (error) {
    if (sequence === listSequence)
      ElMessage.error(getHttpErrorMessage(error, "物资领用记录加载失败"));
  } finally {
    if (sequence === listSequence) loading.value = false;
  }
}

async function openDetail(row: any) {
  current.value = (await getMaterialRequisition(row.id)).data;
  detailVisible.value = true;
}

let detailSequence = 0;
async function openRouteDetail(id: unknown) {
  const sequence = ++detailSequence;
  detailVisible.value = false;
  current.value = null;
  if (typeof id !== "string" || !id) return;
  try {
    const result = await getMaterialRequisition(id);
    if (sequence !== detailSequence) return;
    current.value = result.data;
    detailVisible.value = true;
  } catch (error) {
    if (sequence === detailSequence)
      ElMessage.error(getHttpErrorMessage(error, "申请不存在或无权查看"));
  }
}
watch(
  () =>
    ["LogisticsWarehouseRequisitions", "AssetConsumableRequisitions"].includes(
      String(route.name),
    )
      ? route.query.id
      : undefined,
  openRouteDetail,
  { immediate: true },
);

async function refreshDetail(id: string) {
  current.value = (await getMaterialRequisition(id)).data;
  await load();
}

async function exportLedger() {
  exporting.value = true;
  try {
    const blob = await exportMaterialRequisitions({
      keyword: query.keyword || undefined,
      status_code: query.status_code || undefined,
      warehouse_id: query.warehouse_id || undefined,
      handling_type_key: query.handling_type_key || undefined,
      include_review: true,
    });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `物资领用台账_${new Date().toISOString().slice(0, 10)}.xlsx`;
    anchor.click();
    URL.revokeObjectURL(url);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "导出失败"));
  } finally {
    exporting.value = false;
  }
}

function resetQuery() {
  Object.assign(query, {
    page: 1,
    keyword: "",
    status_code: "",
    warehouse_id: "",
    handling_type_key: "",
  });
  load();
}

function search() {
  query.page = 1;
  load();
}

onMounted(async () => {
  try {
    const result = await getMaterialRequisitionOptions({
      mine: false,
      include_review: true,
    });
    warehouses.value = result.data.warehouses;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "申请仓库选项加载失败"));
  }
  await load();
});
</script>

<template>
  <ReListPresentation>
    <div class="requisition-page list-page list-presentation-container">
      <section class="panel list-section">
        <ReListHeading data-list-key="index-0">
          <template #title>物资领用管理</template>
        </ReListHeading>
        <section class="list-query-panel">
          <el-form
            class="erp-query-form list-filters"
            inline
            @submit.prevent="search"
          >
            <el-form-item
              ><el-input
                v-model="query.keyword"
                clearable
                placeholder="请输入申请单号、申请人、部门或用途"
            /></el-form-item>
            <el-form-item
              ><el-select
                v-model="query.handling_type_key"
                clearable
                placeholder="请选择办理类型"
              >
                <el-option label="前置审批" value="review" />
                <el-option
                  label="仓库审批与发放"
                  value="warehouse"
                /> </el-select
            ></el-form-item>
            <el-form-item
              ><el-select
                v-model="query.status_code"
                clearable
                placeholder="请选择申请状态"
              >
                <el-option
                  v-for="(label, value) in statusLabels"
                  :key="value"
                  :label="label"
                  :value="value"
                /> </el-select
            ></el-form-item>
            <el-form-item
              ><el-select
                v-model="query.warehouse_id"
                clearable
                placeholder="请选择申请仓库"
              >
                <el-option
                  v-for="warehouse in warehouses"
                  :key="warehouse.id"
                  :label="warehouse.warehouse_name"
                  :value="warehouse.id"
                /> </el-select
            ></el-form-item>
            <el-form-item class="list-query-actions">
              <el-button
                data-list-query="search"
                type="primary"
                native-type="submit"
                :disabled="loading"
                >查询</el-button
              >
              <el-button
                data-list-query="reset"
                :disabled="loading"
                @click="resetQuery"
                >重置</el-button
              >
            </el-form-item>
          </el-form>

          <ReListTable
            :list-heading="false"
            list-key="index-0"
            :list-refresh="load"
            v-loading="loading"
            :data="rows"
            stripe
          >
            <el-table-column
              prop="request_no"
              label="申请单号"
              min-width="190"
            />
            <el-table-column
              prop="handling_type_key"
              label="办理类型"
              min-width="180"
            >
              <template #default="{ row }">
                <el-tag
                  :type="
                    row.handling_type_key === 'review'
                      ? requisitionReviewProgress(row)
                        ? 'success'
                        : 'warning'
                      : 'info'
                  "
                >
                  {{
                    row.handling_type_key === "review"
                      ? requisitionReviewProgress(row) ||
                        row.review_label_snapshot ||
                        "前置审批"
                      : "仓库审批与发放"
                  }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column
              prop="applicant_name_snapshot"
              label="申请人"
              min-width="130"
            >
              <template #default="{ row }">
                <ReListIdentity
                  :primary="row.applicant_name_snapshot"
                  :secondary="row.department_name_snapshot || '未关联部门'"
                />
              </template>
            </el-table-column>
            <el-table-column
              prop="warehouse_name"
              label="申请仓库"
              width="120"
            />
            <el-table-column label="申请物资" min-width="220"
              ><template #default="{ row }">{{
                materialSummary(row)
              }}</template></el-table-column
            >
            <el-table-column
              prop="purpose"
              label="用途"
              min-width="220"
              show-overflow-tooltip
            />
            <el-table-column prop="status_code" label="状态" min-width="190"
              ><template #default="{ row }"
                ><el-tag :type="statusType(row.status_code)">{{
                  requisitionStatusText(row)
                }}</el-tag>
                <div
                  v-if="
                    row.handling_type_key !== 'review' &&
                    requisitionReviewProgress(row)
                  "
                  class="review-progress"
                >
                  {{ requisitionReviewProgress(row) }}
                </div></template
              ></el-table-column
            >
            <el-table-column prop="created_at" label="申请时间" width="165">
              <template #default="{ row }">{{
                formatDateTime(row.created_at, "—")
              }}</template>
            </el-table-column>
            <el-table-column label="操作" fixed="right" width="100"
              ><template #default="{ row }"
                ><el-button
                  data-action="view"
                  link
                  type="primary"
                  @click="openDetail(row)"
                  >{{
                    row.handling_type_key === "review" &&
                    row.status_code === "pending_review"
                      ? "办理审批"
                      : "查看处理"
                  }}</el-button
                ></template
              ></el-table-column
            >

            <template #list-actions
              ><ActionButton
                data-list-action="export"
                intent="download"
                v-if="canExport"
                :loading="exporting"
                @click="exportLedger"
                >导出领用台账</ActionButton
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
        title="物资领用详情"
        size="min(850px, 96vw)"
      >
        <RequisitionDetail
          v-if="current"
          :request="current"
          @changed="refreshDetail(current.id)"
        />
      </el-drawer>
    </div>
  </ReListPresentation>
</template>

<style scoped lang="scss">
.review-progress {
  margin-top: 6px;
  color: var(--el-color-success);
  font-size: 12px;
}
.requisition-page {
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
  background: linear-gradient(135deg, #155e75, #0f766e);
  border-radius: 16px;
}

.hero p,
.hero span {
  margin: 0;
  opacity: 0.88;
}

.hero h1 {
  margin: 5px 0 8px;
  font-size: 28px;
}

.panel {
  padding: 18px;
  margin-top: 16px;
  background: #fff;
  border-radius: 14px;
}

small {
  display: block;
  margin-top: 4px;
  color: #8491a3;
}

.el-pagination {
  justify-content: flex-end;
  margin-top: 16px;
}

.detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18px;
}

.detail-head h2 {
  margin: 0 0 5px;
}

.detail-head span {
  color: #718096;
}

h3 {
  margin: 24px 0 14px;
}

.el-timeline p {
  margin: 6px 0 0;
  color: #5f6b7a;
}

.actions {
  position: sticky;
  bottom: 0;
  padding: 15px 0 4px;
  background: #fff;
}
</style>
