<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import { useRouter } from "vue-router";
import {
  executePurchaseAction,
  getTrainingRoomSnapshot,
  savePurchaseOrder,
  type PurchaseOrder,
  type TrainingRoomSnapshot
} from "@plugins/edu/web/src/api/eduTrainingRoom";

defineOptions({ name: "TrainingRoomLogistics" });
const router = useRouter();

const emptySnapshot = (): TrainingRoomSnapshot => ({
  labs: [],
  machines: [],
  schedules: [],
  faults: [],
  purchases: [],
  summary: {
    labCount: 0,
    machineCount: 0,
    availableCount: 0,
    unavailableCount: 0,
    openFaultCount: 0,
    todayUsageCount: 0,
    purchaseCount: 0,
    pendingInboundCount: 0,
    unallocatedCount: 0,
    averageRepairHours: 0
  }
});

const loading = ref(false);
const snapshot = ref<TrainingRoomSnapshot>(emptySnapshot());
const activeTab = ref("devices");
const purchaseKeyword = ref("");
const purchaseStatus = ref("");
const deviceKeyword = ref("");
const allocationStatus = ref("");

const purchaseDialogVisible = ref(false);
const inboundDialogVisible = ref(false);
const allocateDialogVisible = ref(false);
const currentPurchase = ref<PurchaseOrder | null>(null);
const purchaseForm = reactive<Record<string, any>>({});
const inboundForm = reactive<Record<string, any>>({});
const allocateForm = reactive<Record<string, any>>({});

const purchasePage = ref(1);
const devicePage = ref(1);
const pageSize = 7;

const labMap = computed(() =>
  Object.fromEntries(snapshot.value.labs.map(row => [row.id, row]))
);
const filteredPurchases = computed(() =>
  snapshot.value.purchases.filter(
    row =>
      (!purchaseKeyword.value ||
        JSON.stringify(row).includes(purchaseKeyword.value)) &&
      (!purchaseStatus.value || row.status === purchaseStatus.value)
  )
);
const pagedPurchases = computed(() =>
  filteredPurchases.value.slice(
    (purchasePage.value - 1) * pageSize,
    purchasePage.value * pageSize
  )
);

const filteredDevices = computed(() =>
  snapshot.value.machines.filter(
    row =>
      (!deviceKeyword.value ||
        JSON.stringify(row).includes(deviceKeyword.value)) &&
      (!allocationStatus.value ||
        row.allocationStatus === allocationStatus.value)
  )
);
const pagedDevices = computed(() =>
  filteredDevices.value.slice(
    (devicePage.value - 1) * pageSize,
    devicePage.value * pageSize
  )
);

const allocatablePurchases = computed(() =>
  snapshot.value.purchases.filter(
    row => row.receivedQuantity > row.allocatedQuantity
  )
);

const summaryCards = computed(() => [
  {
    label: "采购单",
    value: snapshot.value.summary.purchaseCount,
    suffix: "单",
    icon: "ri:file-list-3-line",
    tone: "blue"
  },
  {
    label: "待入库批次",
    value: snapshot.value.summary.pendingInboundCount,
    suffix: "批",
    icon: "ri:inbox-archive-line",
    tone: "orange"
  },
  {
    label: "待分配设备",
    value: snapshot.value.summary.unallocatedCount,
    suffix: "台",
    icon: "ri:git-branch-line",
    tone: "cyan"
  },
  {
    label: "设备总数",
    value: snapshot.value.summary.machineCount,
    suffix: "台",
    icon: "ri:computer-line",
    tone: "green"
  }
]);

function today() {
  const date = new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function resetObject(target: Record<string, any>, values: Record<string, any>) {
  Object.keys(target).forEach(key => delete target[key]);
  Object.assign(target, values);
}

async function loadData() {
  loading.value = true;
  try {
    const result = await getTrainingRoomSnapshot();
    snapshot.value = result.data;
  } finally {
    loading.value = false;
  }
}

function openPurchaseForm(row?: any) {
  resetObject(purchaseForm, {
    id: row?.id || "",
    orderNo: row?.orderNo || "",
    equipmentName: row?.equipmentName || "教学电脑主机",
    brandModel: row?.brandModel || "",
    configuration: row?.configuration || "",
    quantity: row?.quantity || 1,
    unitPrice: row?.unitPrice || 0,
    supplier: row?.supplier || "",
    purchaseDate: row?.purchaseDate || today(),
    expectedDate: row?.expectedDate || "",
    buyer: row?.buyer || "当前后勤人员",
    status: row?.status || "待到货",
    receivedQuantity: row?.receivedQuantity || 0,
    allocatedQuantity: row?.allocatedQuantity || 0,
    remark: row?.remark || ""
  });
  purchaseDialogVisible.value = true;
}

async function submitPurchase() {
  if (
    !purchaseForm.equipmentName ||
    !purchaseForm.brandModel ||
    !purchaseForm.quantity ||
    !purchaseForm.supplier ||
    !purchaseForm.purchaseDate
  ) {
    message("请填写完整的采购信息", { type: "warning" });
    return;
  }
  const result = await savePurchaseOrder(purchaseForm);
  if (!result.success) {
    message(result.message || "采购单保存失败", { type: "warning" });
    return;
  }
  message(purchaseForm.id ? "采购单已更新" : "采购单已登记", {
    type: "success"
  });
  purchaseDialogVisible.value = false;
  await loadData();
}

async function confirmArrival(row: any) {
  await ElMessageBox.confirm(
    `确认采购单 ${row.orderNo} 的 ${row.quantity} 台设备已全部到货？`,
    "确认到货",
    {
      confirmButtonClass: "app-button-success",
      type: "info"
    }
  );
  const result = await executePurchaseAction({ id: row.id, action: "arrival" });
  if (!result.success) {
    message(result.message || "操作失败", { type: "warning" });
    return;
  }
  message("已确认到货，可进行批量入库", { type: "success" });
  await loadData();
}

function openInbound(row: any) {
  currentPurchase.value = row;
  resetObject(inboundForm, {
    id: row.id,
    quantity: row.quantity,
    inboundDate: today(),
    assetPrefix: `ZC-${today().slice(0, 4)}-${row.orderNo.slice(-3)}`
  });
  inboundDialogVisible.value = true;
}

async function submitInbound() {
  const result = await executePurchaseAction({
    ...inboundForm,
    action: "inbound"
  });
  if (!result.success) {
    message(result.message || "设备入库失败", { type: "warning" });
    return;
  }
  message(`已生成 ${inboundForm.quantity} 条机器档案，等待分配实训室`, {
    type: "success"
  });
  inboundDialogVisible.value = false;
  await loadData();
}

function openAllocate(row?: any) {
  const target = row || allocatablePurchases.value[0];
  if (!target) {
    message("当前没有待分配设备", { type: "info" });
    return;
  }
  currentPurchase.value = target;
  resetObject(allocateForm, {
    id: target.id,
    labId: "",
    quantity: target.receivedQuantity - target.allocatedQuantity
  });
  allocateDialogVisible.value = true;
}

function onAllocatePurchaseChange(id: string) {
  const row = snapshot.value.purchases.find(item => item.id === id);
  currentPurchase.value = row || null;
  allocateForm.quantity = row
    ? row.receivedQuantity - row.allocatedQuantity
    : 0;
}

async function submitAllocate() {
  if (!allocateForm.labId || !allocateForm.quantity) {
    message("请选择目标实训室并填写分配数量", { type: "warning" });
    return;
  }
  const result = await executePurchaseAction({
    ...allocateForm,
    action: "allocate"
  });
  if (!result.success) {
    message(result.message || "设备分配失败", { type: "warning" });
    return;
  }
  message(`已向实训室分配 ${allocateForm.quantity} 台机器`, {
    type: "success"
  });
  allocateDialogVisible.value = false;
  await loadData();
}

function labName(id: string) {
  return labMap.value[id]?.name || "待分配";
}

function purchaseName(id: string) {
  return snapshot.value.purchases.find(row => row.id === id)?.orderNo || id;
}

function currency(value: number) {
  return Number(value || 0).toLocaleString("zh-CN", {
    style: "currency",
    currency: "CNY",
    maximumFractionDigits: 0
  });
}

function statusType(value: string) {
  if (["已入库", "已分配", "已修复", "可用"].includes(value)) return "success";
  if (
    [
      "待到货",
      "已到货",
      "待分配",
      "已受理",
      "维修中",
      "待配件",
      "待受理"
    ].includes(value)
  )
    return "warning";
  if (["无法修复", "停用", "紧急"].includes(value)) return "danger";
  return "info";
}

onMounted(loadData);
</script>

<template>
  <main v-loading="loading" class="training-page">
    <section class="page-hero">
      <div class="hero-copy">
        <span class="hero-icon"
          ><IconifyIconOnline icon="ri:archive-stack-line"
        /></span>
        <div>
          <div class="hero-title-row">
            <h1>采购入库与设备台账</h1>
            <el-tag type="warning" effect="plain">后勤端</el-tag>
          </div>
          <p>
            完成设备采购、整批入库、实训室分配与设备台账管理；维修工单统一在“报修处理/工单台账”办理。
          </p>
        </div>
      </div>
      <el-button
        data-action="neutral"
        v-if="hasPerms('repair_order:list')"
        @click="
          router.push({
            name: 'RepairOrderManagement',
            query: { source_key: 'education_lab' }
          })
        "
        >实训室维修工单</el-button
      >
      <el-button data-action="primary" type="primary" @click="openPurchaseForm()"
        ><IconifyIconOnline
          icon="ri:add-line"
          class="mr-1"
        />登记采购</el-button
      >
    </section>

    <section class="summary-grid">
      <el-card
        v-for="item in summaryCards"
        :key="item.label"
        shadow="never"
        class="summary-card"
        :class="`is-${item.tone}`"
      >
        <span class="summary-icon"
          ><IconifyIconOnline :icon="item.icon"
        /></span>
        <div>
          <span>{{ item.label }}</span
          ><strong
            >{{ item.value }}<small>{{ item.suffix }}</small></strong
          >
        </div>
      </el-card>
    </section>

    <el-card shadow="never" class="content-card">
      <el-tabs v-model="activeTab">
        <el-tab-pane name="purchases">
          <template #label
            ><span class="tab-label"
              ><IconifyIconOnline icon="ri:shopping-cart-2-line" />采购单</span
            ></template
          >
          <el-alert
            style="margin-bottom: 12px"
            type="info"
            :closable="false"
            title="实训室设备采购单由后勤物资采购模块维护"
            description="教务端的实训室管理只负责「实训室档案 + 设备台账 + 班级占用 + 故障报修」，设备采购与入库不在此登记。设备入账后请在「设备台账」页签按实训室分配机位。"
          />
          <div class="toolbar">
            <el-input
              v-model="purchaseKeyword"
              clearable
              placeholder="搜索采购单、设备或供应商"
              class="filter-input"
              @input="purchasePage = 1"
            />
            <el-select
              v-model="purchaseStatus"
              clearable
              placeholder="采购状态"
              class="filter-select"
              @change="purchasePage = 1"
              ><el-option
                v-for="item in ['待到货', '已到货', '已入库']"
                :key="item"
                :label="item"
                :value="item"
            /></el-select>
            <div class="spacer" />
            <el-button data-action="primary" type="primary" @click="openPurchaseForm()"
              >登记采购</el-button
            >
          </div>
          <el-table :data="pagedPurchases" stripe class="data-table">
            <el-table-column prop="orderNo" label="采购单号" min-width="145" />
            <el-table-column
              prop="equipmentName"
              label="设备名称"
              min-width="130"
            />
            <el-table-column
              prop="brandModel"
              label="品牌型号"
              min-width="160"
              show-overflow-tooltip
            />
            <el-table-column prop="quantity" label="数量" width="70" />
            <el-table-column label="采购金额" width="115"
              ><template #default="{ row }">{{
                currency(row.totalAmount)
              }}</template></el-table-column
            >
            <el-table-column
              prop="supplier"
              label="供应商"
              min-width="180"
              show-overflow-tooltip
            />
            <el-table-column prop="expectedDate" label="预计到货" width="110" />
            <el-table-column label="入库/分配" width="110"
              ><template #default="{ row }"
                >{{ row.receivedQuantity }}/{{
                  row.allocatedQuantity
                }}
                台</template
              ></el-table-column
            >
            <el-table-column label="状态" width="95"
              ><template #default="{ row }"
                ><el-tag :type="statusType(row.status)" effect="plain">{{
                  row.status
                }}</el-tag></template
              ></el-table-column
            >
            <el-table-column label="操作" fixed="right" width="215">
              <template #default="{ row }">
                <el-button
                  data-action="success"
                  v-if="row.status === '待到货'"
                  link
                  type="primary"
                  @click="confirmArrival(row)"
                  >确认到货</el-button
                >
                <el-button
                  data-action="success"
                  v-if="row.status === '已到货'"
                  link
                  type="primary"
                  @click="openInbound(row)"
                  >批量入库</el-button
                >
                <el-button
                  data-action="edit"
                  v-if="row.receivedQuantity > row.allocatedQuantity"
                  link
                  type="success"
                  @click="openAllocate(row)"
                  >分配实训室</el-button
                >
                <el-button data-action="view" link @click="openPurchaseForm(row)"
                  >查看/编辑</el-button
                >
              </template>
            </el-table-column>
          </el-table>
          <ReListPagination

            v-model:current-page="purchasePage"
            :page-size="pageSize"
            :total="filteredPurchases.length"
            class="pagination"
          />
        </el-tab-pane>

        <el-tab-pane name="devices">
          <template #label
            ><span class="tab-label"
              ><IconifyIconOnline icon="ri:inbox-archive-line" />入库设备</span
            ></template
          >
          <div class="toolbar">
            <el-input
              v-model="deviceKeyword"
              clearable
              placeholder="搜索资产编号、机器编号或型号"
              class="filter-input"
              @input="devicePage = 1"
            />
            <el-select
              v-model="allocationStatus"
              clearable
              placeholder="分配状态"
              class="filter-select"
              @change="devicePage = 1"
              ><el-option label="待分配" value="待分配" /><el-option
                label="已分配"
                value="已分配"
            /></el-select>
            <div class="spacer" />
            <el-button
              data-action="primary"
              :disabled="!allocatablePurchases.length"
              type="primary"
              @click="openAllocate()"
              >批量分配</el-button
            >
          </div>
          <el-alert
            title="实际机器总数由已入库并分配到实训室的设备自动统计，教务端不可手工修改。"
            type="info"
            :closable="false"
            show-icon
            class="notice"
          />
          <el-table :data="pagedDevices" stripe class="data-table">
            <el-table-column prop="assetNo" label="资产编号" min-width="170" />
            <el-table-column
              prop="machineNo"
              label="机器编号"
              min-width="120"
            />
            <el-table-column label="所属实训室" min-width="170"
              ><template #default="{ row }">{{
                labName(row.labId)
              }}</template></el-table-column
            >
            <el-table-column prop="position" label="机位" width="90"
              ><template #default="{ row }">{{
                row.position || "—"
              }}</template></el-table-column
            >
            <el-table-column
              prop="brandModel"
              label="品牌型号"
              min-width="155"
              show-overflow-tooltip
            />
            <el-table-column prop="inboundDate" label="入库日期" width="110" />
            <el-table-column label="来源采购单" min-width="145"
              ><template #default="{ row }">{{
                purchaseName(row.sourceOrderId)
              }}</template></el-table-column
            >
            <el-table-column label="分配状态" width="95"
              ><template #default="{ row }"
                ><el-tag
                  :type="statusType(row.allocationStatus)"
                  effect="plain"
                  >{{ row.allocationStatus }}</el-tag
                ></template
              ></el-table-column
            >
            <el-table-column label="设备状态" width="105"
              ><template #default="{ row }"
                ><el-tag :type="statusType(row.status)" effect="plain">{{
                  row.status
                }}</el-tag></template
              ></el-table-column
            >
          </el-table>
          <ReListPagination

            v-model:current-page="devicePage"
            :page-size="pageSize"
            :total="filteredDevices.length"
            class="pagination"
          />
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog
      v-model="purchaseDialogVisible"
      :title="purchaseForm.id ? '采购单详情/编辑' : '登记采购单'"
      width="760px"
    >
      <el-form label-width="100px" class="form-grid">
        <el-form-item label="采购单号"
          ><el-input
            v-model="purchaseForm.orderNo"
            placeholder="留空自动生成"
            :disabled="Boolean(purchaseForm.id)"
        /></el-form-item>
        <el-form-item label="设备名称" required
          ><el-input v-model="purchaseForm.equipmentName"
        /></el-form-item>
        <el-form-item label="品牌型号" required
          ><el-input v-model="purchaseForm.brandModel"
        /></el-form-item>
        <el-form-item label="设备配置"
          ><el-input v-model="purchaseForm.configuration"
        /></el-form-item>
        <el-form-item label="采购数量" required
          ><el-input-number
            v-model="purchaseForm.quantity"
            :min="1"
            :disabled="purchaseForm.receivedQuantity > 0"
            class="w-full!"
        /></el-form-item>
        <el-form-item label="采购单价"
          ><el-input-number
            v-model="purchaseForm.unitPrice"
            :min="0"
            :precision="2"
            class="w-full!"
        /></el-form-item>
        <el-form-item label="采购总额"
          ><el-input
            :model-value="
              currency(purchaseForm.quantity * purchaseForm.unitPrice)
            "
            disabled
        /></el-form-item>
        <el-form-item label="供应商" required
          ><el-input v-model="purchaseForm.supplier"
        /></el-form-item>
        <el-form-item label="采购日期" required
          ><el-date-picker
            v-model="purchaseForm.purchaseDate"
            value-format="YYYY-MM-DD"
            class="w-full!"
        /></el-form-item>
        <el-form-item label="预计到货"
          ><el-date-picker
            v-model="purchaseForm.expectedDate"
            value-format="YYYY-MM-DD"
            class="w-full!"
        /></el-form-item>
        <el-form-item label="经办人"
          ><el-input v-model="purchaseForm.buyer"
        /></el-form-item>
        <el-form-item label="采购状态"
          ><el-select
            v-model="purchaseForm.status"
            :disabled="Boolean(purchaseForm.id)"
            class="w-full"
            ><el-option label="待到货" value="待到货" /><el-option
              label="已到货"
              value="已到货" /><el-option
              label="已入库"
              value="已入库" /></el-select
        ></el-form-item>
        <el-form-item label="备注" class="span-2"
          ><el-input v-model="purchaseForm.remark" type="textarea" :rows="3"
        /></el-form-item>
      </el-form>
      <template #footer
        ><el-button data-action="neutral" @click="purchaseDialogVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" @click="submitPurchase"
          >保存采购单</el-button
        ></template
      >
    </el-dialog>

    <el-dialog v-model="inboundDialogVisible" title="批量入库" width="560px">
      <el-alert
        title="本阶段不处理分批到货，入库数量需与采购数量一致。"
        type="info"
        :closable="false"
        show-icon
        class="dialog-alert"
      />
      <el-form label-width="105px">
        <el-form-item label="采购单"
          ><el-input :model-value="currentPurchase?.orderNo" disabled
        /></el-form-item>
        <el-form-item label="设备"
          ><el-input
            :model-value="`${currentPurchase?.equipmentName || ''} · ${currentPurchase?.brandModel || ''}`"
            disabled
        /></el-form-item>
        <el-form-item label="入库数量" required
          ><el-input-number
            v-model="inboundForm.quantity"
            :min="1"
            :max="currentPurchase?.quantity || 1"
            class="w-full!"
        /></el-form-item>
        <el-form-item label="入库日期" required
          ><el-date-picker
            v-model="inboundForm.inboundDate"
            value-format="YYYY-MM-DD"
            class="w-full!"
        /></el-form-item>
        <el-form-item label="资产号前缀" required
          ><el-input
            v-model="inboundForm.assetPrefix"
            placeholder="如 ZC-2026-021"
        /></el-form-item>
      </el-form>
      <template #footer
        ><el-button data-action="neutral" @click="inboundDialogVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" @click="submitInbound"
          >生成机器档案</el-button
        ></template
      >
    </el-dialog>

    <el-dialog
      v-model="allocateDialogVisible"
      title="分配至实训室"
      width="560px"
    >
      <el-form label-width="105px">
        <el-form-item label="采购批次" required
          ><el-select
            v-model="allocateForm.id"
            class="w-full"
            @change="onAllocatePurchaseChange"
            ><el-option
              v-for="item in allocatablePurchases"
              :key="item.id"
              :label="`${item.orderNo} · 待分配 ${item.receivedQuantity - item.allocatedQuantity} 台`"
              :value="item.id" /></el-select
        ></el-form-item>
        <el-form-item label="目标实训室" required
          ><el-select v-model="allocateForm.labId" filterable class="w-full"
            ><el-option
              v-for="item in snapshot.labs"
              :key="item.id"
              :label="`${item.name}（当前 ${item.totalMachines}/${item.plannedMachines} 台）`"
              :value="item.id" /></el-select
        ></el-form-item>
        <el-form-item label="分配数量" required
          ><el-input-number
            v-model="allocateForm.quantity"
            :min="1"
            :max="
              currentPurchase
                ? currentPurchase.receivedQuantity -
                  currentPurchase.allocatedQuantity
                : 1
            "
            class="w-full!"
        /></el-form-item>
      </el-form>
      <template #footer
        ><el-button data-action="neutral" @click="allocateDialogVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" @click="submitAllocate"
          >确认分配</el-button
        ></template
      >
    </el-dialog>
  </main>
</template>

<style scoped>
.training-page {
  display: grid;
  gap: 14px;
  padding: 18px;
}

.page-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 22px 26px;
  background: linear-gradient(120deg, #fff8ee 0%, #fffcf7 58%, #fff 100%);
  border: 1px solid #f1e3ce;
  border-radius: 14px;
}

.hero-copy,
.hero-title-row,
.toolbar,
.tab-label,
.fault-heading {
  display: flex;
  align-items: center;
}

.hero-copy {
  gap: 15px;
}

.hero-icon {
  display: grid;
  place-items: center;
  width: 52px;
  height: 52px;
  font-size: 27px;
  color: #b86a1f;
  background: #ffead2;
  border-radius: 14px;
}

.hero-title-row {
  gap: 10px;
}

.hero-title-row h1 {
  margin: 0;
  font-size: 21px;
}

.hero-copy p {
  margin: 6px 0 0;
  color: var(--el-text-color-secondary);
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 12px;
}

.summary-card :deep(.el-card__body) {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 18px;
}

.summary-icon {
  display: grid;
  flex: 0 0 42px;
  place-items: center;
  width: 42px;
  height: 42px;
  font-size: 21px;
  color: #3478c7;
  background: #eaf3ff;
  border-radius: 11px;
}

.summary-card.is-orange .summary-icon {
  color: #d77a24;
  background: #fff0de;
}

.summary-card.is-cyan .summary-icon {
  color: #16839b;
  background: #e4f7fa;
}

.summary-card.is-red .summary-icon {
  color: #d84b4b;
  background: #fde9e9;
}

.summary-card.is-green .summary-icon {
  color: #24946b;
  background: #e5f6ee;
}

.summary-card div {
  display: grid;
  gap: 3px;
  min-width: 0;
}

.summary-card div > span {
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.summary-card strong {
  font-size: 23px;
  line-height: 1;
  white-space: nowrap;
}

.summary-card small {
  margin-left: 4px;
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.content-card :deep(.el-card__body) {
  padding-top: 8px;
}

.tab-label {
  gap: 6px;
}

.tab-badge {
  margin-left: 4px;
}

.toolbar {
  flex-wrap: wrap;
  gap: 10px;
  margin: 10px 0 14px;
}

.filter-input {
  width: 300px;
}

.filter-select {
  width: 170px;
}

.spacer {
  flex: 1;
}

.data-table {
  margin-top: 6px;
}

.notice {
  margin-bottom: 12px;
}

.sub-text {
  display: block;
  margin-top: 3px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.pagination {
  justify-content: flex-end;
  margin-top: 16px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 16px;
}

.form-grid .span-2 {
  grid-column: 1 / -1;
}

.w-full {
  width: 100%;
}

.dialog-alert {
  margin-bottom: 18px;
}

.upload-tip {
  margin-top: 5px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.image-file-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.fault-heading {
  justify-content: space-between;
  padding: 14px 16px;
  margin-bottom: 16px;
  background: var(--el-fill-color-light);
  border-radius: 10px;
}

.fault-heading div {
  display: grid;
  gap: 5px;
}

.fault-heading span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

@media (width <= 1100px) {
  .summary-grid {
    grid-template-columns: repeat(3, 1fr);
  }
}

@media (width <= 800px) {
  .summary-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .page-hero {
    align-items: flex-start;
  }
}
</style>
