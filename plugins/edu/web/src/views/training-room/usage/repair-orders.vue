<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { message } from "@/utils/message";
import type { TagProps } from "element-plus";
import {
  getTrainingRoomSnapshot,
  LAB_REPAIR_STATUS_LABELS,
  type FaultOrder,
  type LabMachine,
  type TrainingLab
} from "@plugins/edu/web/src/api/eduTrainingRoom";
import RepairProgressDrawer from "./repair-progress.vue";

defineOptions({ name: "EduLabRepairOrders" });

const router = useRouter();
const route = useRoute();
const returnRoute = computed(() =>
  [
    "EduTrainingLabs",
    "EduTrainingRoom",
    "EduTrainingFaults",
    "EduTrainingSchedules"
  ].find(name => router.hasRoute(name))
);
const loading = ref(false);
const error = ref("");
const faults = ref<FaultOrder[]>([]);
const labs = ref<TrainingLab[]>([]);
const machines = ref<LabMachine[]>([]);
const keyword = ref("");
const labId = ref("");
const statusCode = ref("");
const page = ref(1);
const pageSize = 10;
const detailVisible = ref(false);
const currentFault = ref<FaultOrder | null>(null);
let sequence = 0;

const labMap = computed(() => new Map(labs.value.map(row => [row.id, row])));
const machineMap = computed(
  () => new Map(machines.value.map(row => [row.id, row]))
);
const orders = computed(() => {
  const linked = new Map<string, FaultOrder>();
  for (const fault of faults.value) {
    if (
      fault.repairOrderId &&
      fault.repairOrderNo &&
      !linked.has(fault.repairOrderId)
    )
      linked.set(fault.repairOrderId, fault);
  }
  return [...linked.values()];
});
const filteredOrders = computed(() => {
  const text = keyword.value.trim().toLocaleLowerCase();
  return orders.value.filter(
    row =>
      (!labId.value || row.labId === labId.value) &&
      (!statusCode.value || row.repairStatusCode === statusCode.value) &&
      (!text ||
        [
          row.repairOrderNo,
          row.ticketNo,
          row.deviceName,
          row.reporter,
          row.handler,
          row.description,
          labMap.value.get(row.labId)?.name,
          machineMap.value.get(row.deviceId)?.assetNo
        ].some(value =>
          String(value || "")
            .toLocaleLowerCase()
            .includes(text)
        ))
  );
});
const pagedOrders = computed(() =>
  filteredOrders.value.slice((page.value - 1) * pageSize, page.value * pageSize)
);
const summary = computed(() => [
  { label: "全部工单", value: orders.value.length },
  {
    label: "进行中",
    value: orders.value.filter(row =>
      ["pending", "processing", "outsourced"].includes(
        row.repairStatusCode || ""
      )
    ).length
  },
  {
    label: "待验收",
    value: orders.value.filter(
      row => row.repairStatusCode === "pending_acceptance"
    ).length
  },
  {
    label: "已完成",
    value: orders.value.filter(row => row.repairStatusCode === "completed")
      .length
  }
]);

function statusType(code?: string): TagProps["type"] {
  if (code === "completed") return "success";
  if (["cancelled", "rejected", "scrapped"].includes(code || "")) return "info";
  return code === "pending_acceptance" ? "warning" : "primary";
}

async function load() {
  const request = ++sequence;
  loading.value = true;
  error.value = "";
  try {
    const result = await getTrainingRoomSnapshot();
    if (request !== sequence) return;
    if (!result.success || !result.data)
      throw new Error(result.message || "维修工单加载失败");
    faults.value = result.data.faults;
    labs.value = result.data.labs;
    machines.value = result.data.machines;
    page.value = 1;
    openTodoOrder();
  } catch (reason) {
    if (request === sequence)
      error.value =
        reason instanceof Error ? reason.message : "维修工单加载失败，请重试";
  } finally {
    if (request === sequence) loading.value = false;
  }
}

function resetFilters() {
  keyword.value = "";
  labId.value = "";
  statusCode.value = "";
}

function openDetail(id: string) {
  currentFault.value = orders.value.find(row => row.id === id) || null;
  detailVisible.value = Boolean(currentFault.value);
}

function openTodoOrder() {
  if (route.name !== "EduLabRepairOrders") return;
  const id = route.query.order_id;
  if (typeof id !== "string" || !id) return;
  currentFault.value = orders.value.find(row => row.repairOrderId === id) || null;
  detailVisible.value = Boolean(currentFault.value);
  if (!currentFault.value) message("工单不存在或当前账号无权查看", { type: "warning" });
}
watch(() => route.query.order_id, () => { if (!loading.value) openTodoOrder(); });

async function onUpdated() {
  await load();
}

watch([keyword, labId, statusCode], () => {
  page.value = 1;
});
onMounted(load);
</script>

<template>
  <main class="education-lab-repair-orders list-page">
    <div v-loading="loading" class="repair-orders-content">
      <header class="panel-intro">
        <div>
          <h2>实训室维修工单</h2>
        </div>
        <div class="page-actions">
          <el-button
            v-if="returnRoute"
            @click="router.push({ name: returnRoute })"
            >返回实训室管理</el-button
          >
          <el-button :loading="loading" @click="load">刷新工单</el-button>
        </div>
      </header>
      <el-alert
        v-if="error"
        :title="error"
        type="warning"
        :closable="false"
        show-icon
      />
      <template v-else>
        <div class="order-summary" aria-label="维修工单统计">
          <div v-for="item in summary" :key="item.label" class="summary-item">
            <span>{{ item.label }}</span
            ><strong>{{ item.value }}</strong>
          </div>
        </div>
        <section class="orders-panel list-query-panel" aria-label="教务维修工单列表">
          <div class="order-filters list-filters">
            <el-input
              v-model="keyword"
              clearable
              placeholder="请输入工单号、设备、上报人或故障描述"
              @keyup.enter="page = 1"
            />
            <el-select
              v-model="labId"
              clearable
              filterable
              placeholder="请选择实训室/机房"
            >
              <el-option
                v-for="lab in labs"
                :key="lab.id"
                :label="`${lab.name}（${lab.roomNo}）`"
                :value="lab.id"
              />
            </el-select>
            <el-select v-model="statusCode" clearable placeholder="请选择工单状态">
              <el-option
                v-for="(label, code) in LAB_REPAIR_STATUS_LABELS"
                :key="code"
                :label="label"
                :value="code"
              />
            </el-select>
            <div class="query-actions">
              <el-button data-list-query="search" type="primary" @click="page = 1">查询</el-button>
              <el-button data-list-query="reset" @click="resetFilters">重置</el-button>
            </div>
          </div>
          <ReListTable
            list-key="education-lab-repair-orders"
            list-title="实训室维修工单"
            :list-heading="false"
            :list-local-data="filteredOrders"
            :list-page="page"
            :list-page-size="pageSize"
            :data="pagedOrders"
            stripe
            @sort-change="page = 1"
          >
            <el-table-column
              prop="repairStatusCode"
              label="状态"
              min-width="120"
            >
              <template #default="{ row }">
                <el-tag :type="statusType(row.repairStatusCode)">{{
                  LAB_REPAIR_STATUS_LABELS[row.repairStatusCode] || row.status
                }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column
              prop="repairOrderNo"
              label="维修工单号"
              min-width="175"
            />
            <el-table-column prop="ticketNo" label="故障单号" min-width="110" />
            <el-table-column prop="labId" label="实训室/设备" min-width="185">
              <template #default="{ row }">
                <strong>{{ labMap.get(row.labId)?.name || "原场地" }}</strong>
                <span class="sub-text">{{
                  row.deviceName ||
                  machineMap.get(row.deviceId)?.machineNo ||
                  row.targetType
                }}</span>
              </template>
            </el-table-column>
            <el-table-column
              prop="description"
              label="故障描述"
              min-width="200"
              show-overflow-tooltip
            />
            <el-table-column prop="reporter" label="上报人" min-width="100" />
            <el-table-column prop="handler" label="维修负责人" min-width="110">
              <template #default="{ row }">{{
                row.handler || "待分派"
              }}</template>
            </el-table-column>
            <el-table-column
              prop="expectedCompletedAt"
              label="预计完成时间"
              min-width="170"
            >
              <template #default="{ row }">{{
                row.expectedCompletedAt || "待确认"
              }}</template>
            </el-table-column>
            <el-table-column
              prop="reportedAt"
              label="上报时间"
              min-width="170"
            />
            <el-table-column label="操作" width="110" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openDetail(row.id)"
                  >查看详情</el-button
                >
              </template>
            </el-table-column>
            <template #list-pagination>
              <ReListPagination

                v-model:current-page="page"
                :page-size="pageSize"
                :total="filteredOrders.length"
              />
            </template>
          </ReListTable>
        </section>
      </template>
    </div>
    <RepairProgressDrawer
      v-model="detailVisible"
      :fault="currentFault"
      @updated="onUpdated"
    />
  </main>
</template>

<style scoped>
.education-lab-repair-orders {
  min-width: 0;
  padding: 20px;
}

.repair-orders-content {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.panel-intro h2 {
  margin: 0 0 6px;
  font-size: 20px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.page-actions {
  display: flex;
  flex-shrink: 0;
  flex-wrap: wrap;
  gap: 8px;
}

.page-actions :deep(.el-button) {
  margin: 0;
}

.panel-intro {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.panel-intro p {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}

.order-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.summary-item {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.summary-item span,
.sub-text {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.summary-item strong {
  font-size: 24px;
  color: var(--el-text-color-primary);
}

.orders-panel {
  min-width: 0;
  overflow: hidden;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.order-filters {
  display: grid;
  grid-template-columns:
    minmax(220px, 1.4fr) minmax(180px, 1fr) minmax(140px, 0.8fr)
    auto;
  gap: 12px;
  padding: 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.order-filters > * {
  min-width: 0;
}

.query-actions {
  display: flex;
  gap: 8px;
}

.query-actions :deep(.el-button) {
  margin: 0;
}

.sub-text {
  display: block;
  margin-top: 6px;
}

@media (width <= 800px) {
  .order-summary,
  .order-filters {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .query-actions {
    justify-content: flex-end;
  }
}

@media (width <= 480px) {
  .education-lab-repair-orders {
    padding: 12px;
  }

  .order-filters {
    grid-template-columns: minmax(0, 1fr);
  }

  .panel-intro {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
