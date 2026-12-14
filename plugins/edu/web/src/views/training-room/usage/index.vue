<script setup lang="ts">
import { useMenuView } from "@/utils/menuView";
import { useRouter } from "vue-router";
import { computed, onMounted, reactive, ref } from "vue";
import { message } from "@/utils/message";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import {
  deleteLabDevice,
  getTrainingRoomOptions,
  getTrainingRoomSnapshot,
  reportLabFault,
  saveLabDevice,
  saveTrainingLab,
  type FaultOrder,
  type LabMachine,
  type TrainingLab,
  type TrainingRoomSnapshot
} from "@plugins/edu/web/src/api/eduTrainingRoom";
import { hasPerms } from "@/utils/auth";
import {
  ElMessageBox,
  type UploadUserFile,
  type UploadRawFile,
  type UploadRequestOptions
} from "element-plus";
import {
  uploadFile,
  discardFile,
  type FileItem
} from "@plugins/edu/web/src/api/eduFile";
import RepairProgressDrawer from "./repair-progress.vue";
import LabDetailsFields, { type LabDetailsForm } from "../components/LabDetailsFields.vue";

defineOptions({ name: "EduTrainingRoom" });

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
const educationOptions = ref<Record<string, any>>({
  classes: [],
  teachers: []
});
const activeTab = useMenuView("labs", ["labs","schedules","faults"]);
const labKeyword = ref("");
const labStatus = ref("");
const scheduleKeyword = ref("");
const scheduleLab = ref("");
const faultKeyword = ref("");
const faultStatus = ref("");

const labDialogVisible = ref(false);
const labSaving = ref(false);
const faultDialogVisible = ref(false);
const deviceDialogVisible = ref(false);
const machineDrawerVisible = ref(false);
const faultDrawerVisible = ref(false);
const router = useRouter();

function openRepairOrders() {
  if (!hasPerms("education:lab:view")) return;
  if (!router.hasRoute("EduLabRepairOrders")) {
    message("请同步菜单并授权“实训室维修工单”入口后重新登录", { type: "warning" });
    return;
  }
  void router.push({ name: "EduLabRepairOrders" });
}
/** 设备台账的增改删需 `education:lab:manage`（教务科默认有，任课教师没有）。 */
const canManageDevice = computed(() => hasPerms("education:lab:manage"));
const currentLab = ref<TrainingLab | null>(null);
const currentFault = ref<FaultOrder | null>(null);
const machineKeyword = ref("");
const machineStatus = ref("");
const machineFilters = reactive({ keyword: "", status: "" });

const schedulePage = ref(1);
const faultPage = ref(1);
const machinePage = ref(1);
const pageSize = 6;
const machinePageSize = 8;

const labForm = reactive<Record<string, any>>({});
const labTypeLabel = computed(() => labForm.roomTypeCode === "computer_lab" ? "机房" : "实训室");
const labRoomOptions = computed(() => (educationOptions.value.available_rooms || [])
  .filter(room => room.org_id === labForm.orgId));
const labDetailsForm = computed<LabDetailsForm>({
  get: (): LabDetailsForm => ({
    lab_no: labForm.code,
    building_name: labForm.building,
    manager_name: labForm.manager,
    planned_machine_count: labForm.plannedMachines ?? 0,
    open_status_code: labForm.status === "维护中" ? "maintenance" : labForm.status === "暂停使用" ? "closed" : "open",
    remark: labForm.remark
  }),
  set: value => Object.assign(labForm, {
    code: value.lab_no ?? "", building: value.building_name ?? "",
    manager: value.manager_name ?? "", plannedMachines: value.planned_machine_count ?? 0,
    status: { open: "开放使用", maintenance: "维护中", closed: "暂停使用" }[value.open_status_code || "open"],
    remark: value.remark ?? ""
  })
});
const faultForm = reactive<Record<string, any>>({});
const faultFiles = ref<UploadUserFile[]>([]);
const faultSubmitting = ref(false);
const deviceForm = reactive<Record<string, any>>({});
const deviceSaving = ref(false);
const deviceMachineSlots = computed(() => {
  const lab = snapshot.value.labs.find(row => row.id === deviceForm.labId);
  if (!lab || lab.occupiedMachines == null) return null;
  return { planned: lab.plannedMachines, occupied: lab.occupiedMachines,
    remaining: Math.max(0, lab.plannedMachines - lab.occupiedMachines) };
});
const deviceCapacityWarning = computed(() => {
  const slots = deviceMachineSlots.value;
  if (deviceForm.id || deviceForm.deviceTypeCode !== "computer" || deviceForm.allocationStatus !== "已分配"
      || deviceForm.status === "报废" || !slots) return "";
  return Number(deviceForm.quantity) > slots.remaining
    ? `规划 ${slots.planned} 台，已占用 ${slots.occupied} 台，最多还能登记 ${slots.remaining} 台计算机，请先核对或调整规划机器数。`
    : "";
});

const labMap = computed(() =>
  Object.fromEntries(snapshot.value.labs.map(row => [row.id, row]))
);
const machineMap = computed(() =>
  Object.fromEntries(snapshot.value.machines.map(row => [row.id, row]))
);

const filteredLabs = computed(() =>
  snapshot.value.labs.filter(
    row =>
      (!labKeyword.value || JSON.stringify(row).includes(labKeyword.value)) &&
      (!labStatus.value || row.status === labStatus.value)
  )
);

const filteredSchedules = computed(() =>
  snapshot.value.schedules.filter(
    row =>
      (!scheduleKeyword.value ||
        JSON.stringify(row).includes(scheduleKeyword.value)) &&
      (!scheduleLab.value || row.labId === scheduleLab.value)
  )
);
const pagedSchedules = computed(() =>
  filteredSchedules.value.slice(
    (schedulePage.value - 1) * pageSize,
    schedulePage.value * pageSize
  )
);

const filteredFaults = computed(() =>
  snapshot.value.faults.filter(
    row =>
      (!faultKeyword.value ||
        JSON.stringify(row).includes(faultKeyword.value)) &&
      (!faultStatus.value || row.status === faultStatus.value)
  )
);
const pagedFaults = computed(() =>
  filteredFaults.value.slice(
    (faultPage.value - 1) * pageSize,
    faultPage.value * pageSize
  )
);

const filteredMachines = computed(() =>
  snapshot.value.machines.filter(
    row =>
      row.labId === currentLab.value?.id &&
      (!machineFilters.keyword ||
        [row.machineNo, row.assetNo, row.position].some(value =>
          String(value ?? "").toLowerCase().includes(machineFilters.keyword)
        )) &&
      (!machineFilters.status || row.status === machineFilters.status)
  )
);
const pagedMachines = computed(() =>
  filteredMachines.value.slice(
    (machinePage.value - 1) * machinePageSize,
    machinePage.value * machinePageSize
  )
);
const selectableMachines = computed(() =>
  snapshot.value.machines.filter(
    row => row.labId === faultForm.labId && row.status === "可用"
  )
);

const summaryCards = computed(() => [
  {
    label: "实训室",
    value: snapshot.value.summary.labCount,
    suffix: "间",
    icon: "ri:computer-line",
    tone: "blue"
  },
  {
    label: "在室设备",
    value: snapshot.value.summary.machineCount,
    suffix: "台",
    icon: "ri:hard-drive-3-line",
    tone: "cyan"
  },
  {
    label: "当前可用",
    value: snapshot.value.summary.availableCount,
    suffix: "台",
    icon: "ri:checkbox-circle-line",
    tone: "green"
  },
  {
    label: "待处理故障",
    value: snapshot.value.summary.openFaultCount,
    suffix: "单",
    icon: "ri:tools-line",
    tone: "orange"
  }
]);

async function loadData() {
  loading.value = true;
  try {
    const [roomResult, optionResult] = await Promise.allSettled([
      getTrainingRoomSnapshot(),
      getTrainingRoomOptions()
    ] as const);
    if (roomResult.status === "rejected") throw roomResult.reason;
    snapshot.value = roomResult.value.data;
    if (optionResult.status === "fulfilled") {
      educationOptions.value = optionResult.value.data;
    }
  } finally {
    loading.value = false;
  }
}

function resetObject(target: Record<string, any>, values: Record<string, any>) {
  Object.keys(target).forEach(key => delete target[key]);
  Object.assign(target, values);
}

async function openLabForm(row?: Record<string, any>) {
  if (!canManageDevice.value) return;
  const result = await getTrainingRoomOptions();
  if (!result.success) {
    message(result.message || "场地信息加载失败，请重试", { type: "warning" });
    return;
  }
  educationOptions.value = result.data;
  resetObject(labForm, {
    id: row?.id || "",
    orgId: row?.orgId || (educationOptions.value.organizations?.length === 1
      ? educationOptions.value.organizations[0].value : ""),
    code: row?.code || "",
    name: row?.name || "",
    campus: row?.campus || "",
    building: row?.building || "",
    roomNo: row?.roomNo || "",
    roomId: row?.roomId || "",
    roomTypeCode: row?.roomTypeCode || "training_room",
    manager: row?.manager || "",
    capacity: row?.capacity ?? 50,
    plannedMachines: row?.plannedMachines ?? 0,
    status: row?.status || "开放使用",
    remark: row?.remark || ""
  });
  labDialogVisible.value = true;
}

function onLabRoomChange(value: string) {
  const room = educationOptions.value.available_rooms?.find(item => item.value === value);
  Object.assign(labForm, {
    orgId: room?.org_id || labForm.orgId,
    name: room?.label || "",
    roomNo: room?.room_no || "",
    roomTypeCode: room?.room_type_code || "training_room",
    capacity: room?.capacity ?? 50,
    campus: room?.campus || "",
    status: room?.is_active === false ? "暂停使用" : "开放使用"
  });
}

async function submitLab() {
  if (!canManageDevice.value || labSaving.value) return;
  if (!labForm.id && !labForm.orgId) {
    message("请选择实训室或机房的归属机构", { type: "warning" });
    return;
  }
  if (!labForm.name?.trim()) {
    message("请填写实训室名称", { type: "warning" });
    return;
  }
  labSaving.value = true;
  try {
    const result = await saveTrainingLab(labForm);
    if (!result.success) {
      message(result.message || "实训室保存失败", { type: "warning" });
      return;
    }
    message(labForm.id ? "实训室及场地信息已更新" : "实训室及场地已创建", {
      type: "success"
    });
    labDialogVisible.value = false;
    await loadData();
  } finally {
    labSaving.value = false;
  }
}

function openMachineDrawer(row: any) {
  currentLab.value = row;
  resetMachines();
  machineDrawerVisible.value = true;
}

function searchMachines() {
  machineFilters.keyword = machineKeyword.value.trim().toLowerCase();
  machineFilters.status = machineStatus.value;
  machinePage.value = 1;
}

function resetMachines() {
  machineKeyword.value = "";
  machineStatus.value = "";
  searchMachines();
}

function openFaultForm(machine?: any) {
  if (faultSubmitting.value) return;
  resetObject(faultForm, {
    labId: machine?.labId || currentLab.value?.id || "",
    targetType: machine ? "单台机器" : "单台机器",
    deviceId: machine?.id || "",
    deviceName: machine?.deviceName || "",
    faultType: "硬件故障",
    urgency: "一般",
    reporter: "当前教务人员",
    description: "",
    imageName: "",
    existingFaultId: "",
    contact_name: educationOptions.value.reporter_contact?.contact_name || "",
    contact_phone: educationOptions.value.reporter_contact?.contact_phone || ""
  });
  faultFiles.value = [];
  faultDialogVisible.value = true;
}

function onFaultLabChange() {
  faultForm.deviceId = "";
}

function beforeFaultUpload(file: UploadRawFile) {
  if (
    !["image/jpeg", "image/png", "image/webp"].includes(file.type) ||
    file.size > 10 * 1024 * 1024
  ) {
    message("请选择 JPG、PNG 或 WebP 图片，单张不超过 10MB", {
      type: "warning"
    });
    return false;
  }
  return true;
}
function uploadFaultImage(options: UploadRequestOptions) {
  return uploadFile(options.file, "repair_report");
}
async function removeFaultImage(file: UploadUserFile) {
  const id = (file.response as FileItem | undefined)?.id;
  if (id) await discardFile(id).catch(() => undefined);
}
async function submitFault() {
  if (faultSubmitting.value) return;
  if (
    !faultForm.description?.trim() ||
    !faultForm.contact_name?.trim() ||
    !faultForm.contact_phone?.trim()
  ) {
    message("请填写故障描述、联系人和联系电话", { type: "warning" });
    return;
  }
  if (
    !faultFiles.value.length ||
    faultFiles.value.some(file => file.status !== "success")
  ) {
    message("请至少上传一张现场照片，并等待全部上传成功", { type: "warning" });
    return;
  }
  faultSubmitting.value = true;
  try {
    const result = await reportLabFault(
      {
        ...faultForm,
        image_file_ids: faultFiles.value.map(
          file => (file.response as FileItem).id
        )
      },
      faultForm.existingFaultId || undefined
    );
    if (!result.success) {
      message(result.message || "故障上报失败", { type: "warning" });
      return;
    }
    message(`故障已上报，后勤工单 ${result.data.repairOrderNo}`, {
      type: "success"
    });
    faultDialogVisible.value = false;
    faultFiles.value = [];
    await loadData();
  } finally {
    faultSubmitting.value = false;
  }
}

function openFaultDetail(row: any) {
  if (row.canSupplement) {
    openFaultForm();
    Object.assign(faultForm, row, { existingFaultId: row.id });
    return;
  }
  currentFault.value = row;
  faultDrawerVisible.value = true;
}

/**
 * 打开设备登记弹窗。
 * `batch=true` 时台数默认 5（机房常用），系统一次连号出 `SB####`；
 * 传 `row` 为编辑单台（此时锁定为 1 台，改状态即可停用/启用）。
 */
function openDeviceForm(row?: any, batch = false) {
  resetObject(deviceForm, {
    id: row?.id || "",
    labId: row?.labId || currentLab.value?.id || "",
    assetNo: row?.assetNo || "",
    machineNo: row?.machineNo || "",
    deviceTypeCode: row?.deviceTypeCode || "computer",
    position: row?.position || "",
    brandModel: row?.brandModel || "",
    configuration: row?.configuration || "",
    purchaseDate: row?.purchaseDate || "",
    inboundDate: row?.inboundDate || "",
    status: row?.status || "可用",
    allocationStatus: row?.allocationStatus || "已分配",
    remark: row?.remark || "",
    quantity: row ? 1 : batch ? Math.max(1, Math.min(5,
      snapshot.value.labs.find(lab => lab.id === currentLab.value?.id)?.remainingMachineSlots ?? 5)) : 1
  });
  deviceDialogVisible.value = true;
}

async function submitDevice() {
  if (!deviceForm.labId) {
    message("请选择所属实训室", { type: "warning" });
    return;
  }
  if (deviceSaving.value) return;
  if (deviceCapacityWarning.value) {
    message(deviceCapacityWarning.value, { type: "warning" });
    return;
  }
  deviceSaving.value = true;
  try {
    const result = await saveLabDevice(deviceForm);
    if (!result.success) {
      message(result.message || "设备登记失败", { type: "warning" });
      return;
    }
    const count = Number(result.data?.created ?? 1);
    message(
      deviceForm.id
        ? "设备已更新"
        : count > 1
          ? `已批量登记 ${count} 台，编号自 ${result.data?.asset_no ?? ""} 起连号`
          : `设备已登记，编号 ${result.data?.asset_no ?? ""}`,
      { type: "success" }
    );
    deviceDialogVisible.value = false;
    await loadData();
  } finally {
    deviceSaving.value = false;
  }
}

async function removeDevice(row: any) {
  try {
    await ElMessageBox.confirm(
      `确认删除设备 ${row.machineNo || row.assetNo || ""}？`,
      "删除设备",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning",
        confirmButtonText: "确认删除"
      }
    );
  } catch {
    return;
  }
  const result = await deleteLabDevice(row.id);
  if (!result.success) {
    // 仍被引用的设备后端会明确 409（如「该设备仍被故障单引用」），原文提示
    message(result.message || "删除失败", { type: "warning" });
    return;
  }
  message("设备已删除", { type: "success" });
  await loadData();
}

function labName(id: string) {
  return labMap.value[id]?.name || "未分配实训室";
}

function machineName(id: string) {
  return machineMap.value[id]?.machineNo || "公共设备";
}

function statusType(value: string) {
  if (["可用", "开放使用", "已修复", "进行中"].includes(value))
    return "success";
  if (["故障待处理", "停用", "报废", "紧急", "无法修复"].includes(value))
    return "danger";
  if (["维修中", "待配件", "待受理", "已受理", "待使用"].includes(value))
    return "warning";
  return "info";
}

function duration(value?: number | null) {
  return value === null || value === undefined ? "—" : `${value} 小时`;
}

onMounted(loadData);
function searchList() {
  return loadData();
}

function resetList() {
  labKeyword.value = "";
  labStatus.value = "";
  return searchList();
}

function searchList1() {
  schedulePage.value = 1;
  return loadData();
}

function resetList1() {
  scheduleKeyword.value = "";
  scheduleLab.value = "";
  return searchList1();
}

function searchList2() {
  faultPage.value = 1;
  return loadData();
}

function resetList2() {
  faultKeyword.value = "";
  faultStatus.value = "";
  return searchList2();
}
</script>

<template>
  <ReListPresentation>
  <main v-loading="loading" class="training-page list-page list-presentation-container">
    <section class="list-section">
      <ReMenuViews class="list-tabs" v-model="activeTab">
      <ReListHeading />

        <el-alert
          v-if="snapshot.schedules.some((item) => item.impactNote)"
          class="mb-4"
          type="warning"
          :closable="false"
          show-icon
          title="部分使用安排所在实训室存在故障或暂停开放，请确认可用设备和教学安排。"
        >
          <div
            v-for="item in snapshot.schedules
              .filter((value) => value.impactNote)
              .slice(0, 5)"
            :key="item.id"
          >
            {{ labName(item.labId) }} · {{ item.className || item.course }} ·
            {{ item.useDate || `${item.weekday} ${item.sessions}` }}：{{
              item.impactNote
            }}
          </div>
        </el-alert>
        <section class="summary-grid list-page-summary">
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

        <el-tab-pane name="labs">
          <template #label
            ><span class="tab-label"
              ><IconifyIconOnline icon="ri:building-4-line" />实训室概览</span
            ></template
          >

          <section class="list-query-panel">
            <div class="toolbar list-filters">
              <el-input
                v-model="labKeyword"
                clearable
                placeholder="请输入编号、名称、位置或负责人"
                class="filter-input"
              />
              <el-select
                v-model="labStatus"
                clearable
                placeholder="请选择使用状态"
                class="filter-select"
              >
                <el-option
                  v-for="item in ['开放使用', '维护中', '暂停使用']"
                  :key="item"
                  :label="item"
                  :value="item"
                />
              </el-select>
            <div class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="searchList"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetList">重置</el-button>
            </div>
</div>
            <ReListTable
              :list-heading="false"
              list-key="index-0"
              list-title="实训室概览"
              list-local
              :list-refresh="loadData"
              :data="filteredLabs"
              stripe
              class="data-table"
            >
              <el-table-column prop="code" label="实训室编号" width="125" />
              <el-table-column prop="name" label="实训室名称" min-width="175" />
              <el-table-column prop="campus" label="位置" min-width="160">
                <template #default="{ row }"
                  >{{ row.campus }} · {{ row.building }}
                  {{ row.roomNo }}</template
                >
              </el-table-column>
              <el-table-column prop="manager" label="负责人" width="100" />
              <el-table-column prop="capacity" label="容纳人数" width="95" />
              <el-table-column
                prop="availableMachines"
                label="设备可用情况"
                min-width="210"
              >
                <template #default="{ row }">
                  <div class="availability-cell">
                    <div>
                      <strong
                        >{{ row.availableMachines }}/{{
                          row.totalMachines
                        }}</strong
                      ><span>台可用</span>
                    </div>
                    <el-progress
                      :percentage="row.availableRate"
                      :stroke-width="7"
                      :show-text="false"
                      :status="row.availableRate < 90 ? 'warning' : 'success'"
                    />
                    <span v-if="row.occupiedMachines != null" class="machine-capacity-note"
                      :class="{ 'is-exceeded': row.machineCapacityExceeded }">
                      计算机机位 {{ row.occupiedMachines }}/{{ row.plannedMachines }}
                      <template v-if="row.machineCapacityExceeded">，超额 {{ row.occupiedMachines - row.plannedMachines }} 台，请核对</template>
                    </span>
                  </div>
                </template>
              </el-table-column>
              <el-table-column prop="status" label="状态" width="105">
                <template #default="{ row }"
                  ><el-tag :type="statusType(row.status)" effect="plain">{{
                    row.status
                  }}</el-tag></template
                >
              </el-table-column>
              <el-table-column label="操作" fixed="right" width="160">
                <template #default="{ row }">
                  <el-button data-action="view" link type="primary" @click="openMachineDrawer(row)"
                    >机器明细</el-button
                  >
                  <el-button
                    data-list-action="edit"
                    link
                    @click="openLabForm(row)"
                    >编辑</el-button
                  >
                </template>
              </el-table-column>

              <template #list-actions
                ><el-button
                  data-action="neutral"
                  v-if="hasPerms('education:lab:view')"
                  @click="openRepairOrders"
                  >实训室维修工单</el-button
                >
                <el-button
                  data-action="primary"
                  v-if="hasPerms('education:lab:fault')"
                  type="primary"
                  @click="openFaultForm()"
                >
                  <IconifyIconOnline
                    icon="ri:error-warning-line"
                    class="mr-1"
                  />上报故障
                </el-button>
                <el-button
                  data-list-action="create"
                  v-if="canManageDevice"
                  type="primary"
                  @click="openLabForm()"
                  >新增实训室</el-button
                ></template
              >
            </ReListTable>
          </section>
        </el-tab-pane>

        <el-tab-pane name="schedules">
          <template #label
            ><span class="tab-label"
              ><IconifyIconOnline
                icon="ri:calendar-schedule-line"
              />历史使用安排</span
            ></template
          >

          <section class="list-query-panel">
            <div class="toolbar list-filters">
              <el-input
                v-model="scheduleKeyword"
                clearable
                placeholder="请输入班级、课程或教师"
                class="filter-input"
                @input="schedulePage = 1"
              />
              <el-select
                v-model="scheduleLab"
                clearable
                placeholder="请选择实训室"
                class="filter-select"
                @change="schedulePage = 1"
              >
                <el-option
                  v-for="item in snapshot.labs"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id"
                />
              </el-select>
            <div class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="searchList1"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetList1">重置</el-button>
            </div>
</div>
            <el-alert
              title="此处仅保留历史手工使用记录。班级、场地及上课时段请统一在排课中安排，设备需求请在课程资源保障中维护。"
              type="info"
              :closable="false"
              show-icon
              class="notice"
            />
            <ReListTable
              :list-heading="false"
              list-key="index-1"
              list-title="历史使用安排"
              :list-local-data="filteredSchedules"
              :list-page="schedulePage"
              :list-page-size="pageSize"
              @sort-change="schedulePage = 1"
              :list-refresh="loadData"
              :data="pagedSchedules"
              stripe
              class="data-table"
            >
              <el-table-column prop="type" label="类型" width="100"
                ><template #default="{ row }"
                  ><el-tag
                    :type="row.type === '固定教学' ? 'primary' : 'warning'"
                    effect="plain"
                    >{{ row.type }}</el-tag
                  ></template
                ></el-table-column
              >
              <el-table-column prop="labId" label="实训室" min-width="165"
                ><template #default="{ row }">{{
                  labName(row.labId)
                }}</template></el-table-column
              >
              <el-table-column prop="className" label="班级" min-width="150" />
              <el-table-column
                prop="course"
                label="课程/用途"
                min-width="150"
                show-overflow-tooltip
              />
              <el-table-column prop="teacher" label="教师" width="90" />
              <el-table-column prop="weekday" label="使用时段" min-width="210">
                <template #default="{ row }">
                  <span v-if="row.type === '固定教学'"
                    >{{ row.weekday }} {{ row.sessions
                    }}<small class="sub-text"
                      >{{ row.startDate }} 至 {{ row.endDate }}</small
                    ></span
                  >
                  <span v-else
                    >{{ row.useDate }} {{ row.startTime }}-{{ row.endTime }}</span
                  >
                </template>
              </el-table-column>
              <el-table-column prop="status" label="状态" width="95"
                ><template #default="{ row }"
                  ><el-tag :type="statusType(row.status)" effect="plain">{{
                    row.status
                  }}</el-tag></template
                ></el-table-column
              >
              <template #list-actions
                ><el-button
                  data-action="neutral"
                  v-if="hasPerms('education:lab:view')"
                  @click="openRepairOrders"
                  >实训室维修工单</el-button
                >
                <el-button
                  data-action="primary"
                  v-if="hasPerms('education:lab:fault')"
                  type="primary"
                  @click="openFaultForm()"
                >
                  <IconifyIconOnline
                    icon="ri:error-warning-line"
                    class="mr-1"
                  />上报故障
                </el-button></template>

              <template #list-pagination
                ><ReListPagination

                  v-model:current-page="schedulePage"
                  :page-size="pageSize"
                  :total="filteredSchedules.length"
                  class="pagination"
              /></template>
            </ReListTable>
          </section>
        </el-tab-pane>

        <el-tab-pane name="faults">
          <template #label
            ><span class="tab-label"
              ><IconifyIconOnline icon="ri:tools-line" />故障与维修进度</span
            ></template
          >

          <section class="list-query-panel">
            <div class="toolbar list-filters">
              <el-input
                v-model="faultKeyword"
                clearable
                placeholder="请输入故障单、机器或上报人"
                class="filter-input"
                @input="faultPage = 1"
              />
              <el-select
                v-model="faultStatus"
                clearable
                placeholder="请选择维修状态"
                class="filter-select"
                @change="faultPage = 1"
              >
                <el-option
                  v-for="item in [
                    '待受理',
                    '已受理',
                    '维修中',
                    '待验收',
                    '已驳回',
                    '已转报废',
                    '待配件',
                    '已修复',
                    '无法修复',
                  ]"
                  :key="item"
                  :label="item"
                  :value="item"
                />
              </el-select>
            <div class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="searchList2"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetList2">重置</el-button>
            </div>
</div>
            <ReListTable
              :list-heading="false"
              list-key="index-2"
              list-title="故障与维修进度"
              :list-local-data="filteredFaults"
              :list-page="faultPage"
              :list-page-size="pageSize"
              @sort-change="faultPage = 1"
              :list-refresh="loadData"
              :data="pagedFaults"
              stripe
              class="data-table"
            >
              <el-table-column prop="ticketNo" label="故障单号" min-width="150" />
              <el-table-column prop="labId" label="实训室/机器" min-width="200"
                ><template #default="{ row }"
                  ><strong>{{ labName(row.labId) }}</strong
                  ><small class="sub-text">{{
                    machineName(row.deviceId)
                  }}</small></template
                ></el-table-column
              >
              <el-table-column prop="faultType" label="故障类型" width="110" />
              <el-table-column
                prop="description"
                label="故障描述"
                min-width="190"
                show-overflow-tooltip
              />
              <el-table-column prop="urgency" label="紧急程度" width="90"
                ><template #default="{ row }"
                  ><el-tag :type="statusType(row.urgency)" effect="plain">{{
                    row.urgency
                  }}</el-tag></template
                ></el-table-column
              >
              <el-table-column
                prop="reportedAt"
                label="上报时间"
                min-width="145"
              />
              <el-table-column prop="repairHours" label="维修时长" width="105"
                ><template #default="{ row }">{{
                  duration(row.repairHours)
                }}</template></el-table-column
              >
              <el-table-column prop="status" label="状态" width="100"
                ><template #default="{ row }"
                  ><el-tag :type="statusType(row.status)" effect="plain">{{
                    row.status
                  }}</el-tag></template
                ></el-table-column
              >
              <el-table-column label="操作" fixed="right" width="85"
                ><template #default="{ row }"
                  ><el-button data-action="view" link type="primary" @click="openFaultDetail(row)"
                    >查看进度</el-button
                  ></template
                ></el-table-column
              >

              <template #list-actions
                ><el-button
                  data-action="neutral"
                  v-if="hasPerms('education:lab:view')"
                  @click="openRepairOrders"
                  >实训室维修工单</el-button
                >
                <el-button
                  data-action="primary"
                  v-if="hasPerms('education:lab:fault')"
                  type="primary"
                  @click="openFaultForm()"
                >
                  <IconifyIconOnline
                    icon="ri:error-warning-line"
                    class="mr-1"
                  />上报故障
                </el-button>
                </template
              >

              <template #list-pagination
                ><ReListPagination

                  v-model:current-page="faultPage"
                  :page-size="pageSize"
                  :total="filteredFaults.length"
                  class="pagination"
              /></template>
            </ReListTable>
          </section>
        </el-tab-pane>
      </ReMenuViews>
    </section>

    <el-dialog
      v-model="labDialogVisible"
      :title="`${labForm.id ? '编辑' : '新增'}${labTypeLabel}`"
      width="min(720px, calc(100vw - 32px))"
    >
      <el-form label-width="100px" class="form-grid">
        <el-form-item label="归属机构" required class="span-2">
          <el-select v-model="labForm.orgId" :disabled="Boolean(labForm.id || labForm.roomId)"
            placeholder="请选择学校或校区" class="w-full">
            <el-option v-for="item in educationOptions.organizations || []" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="!labForm.id" label="关联场地" class="span-2">
          <el-select
            v-model="labForm.roomId"
            filterable
            :disabled="!labForm.orgId"
            placeholder="同时新建场地，或选择本机构已有场地"
            class="w-full"
            @change="onLabRoomChange"
          >
            <el-option label="同时新建场地" value="" />
            <el-option
              v-for="room in labRoomOptions"
              :key="room.value"
              :value="room.value"
              :label="`${room.label}（${room.room_no}）`"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="场地类型" required>
          <el-select v-model="labForm.roomTypeCode" class="w-full">
            <el-option label="实训室" value="training_room" />
            <el-option label="机房" value="computer_lab" />
          </el-select>
        </el-form-item>
        <el-form-item label="场地名称" required
          ><el-input v-model="labForm.name"
        /></el-form-item>
        <el-form-item label="场地编号"
          ><el-input v-model="labForm.roomNo" :disabled="Boolean(labForm.id || labForm.roomId)" placeholder="留空自动生成，如 CD0001"
        /></el-form-item>
        <el-form-item label="容纳人数"
          ><el-input-number v-model="labForm.capacity" :min="1" class="w-full!"
        /></el-form-item>
        <LabDetailsFields
          v-model="labDetailsForm"
          :room-type="labForm.roomTypeCode"
          :number-locked="Boolean(labForm.id)"
          :columns="2"
          class="span-2"
        />
      </el-form>
      <template #footer
        ><el-button data-action="neutral" @click="labDialogVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="labSaving" @click="submitLab">保存</el-button></template
      >
    </el-dialog>

    <el-dialog
      v-model="faultDialogVisible"
      :title="
        faultForm.existingFaultId ? '为历史故障补建后勤工单' : '上报设备异常'
      "
      width="680px"
      :close-on-click-modal="false"
      :close-on-press-escape="!faultSubmitting"
      :show-close="!faultSubmitting"
    >
      <el-alert
        v-if="faultForm.existingFaultId"
        class="mb-4"
        type="info"
        :closable="false"
        :title="`${faultForm.ticketNo}：${faultForm.description}。补全联系方式并上传现场照片后，将为原故障创建后勤工单。`"
      />
      <el-form label-width="100px" :disabled="faultSubmitting">
        <template v-if="!faultForm.existingFaultId">
          <el-form-item label="实训室" required
            ><el-select
              v-model="faultForm.labId"
              filterable
              class="w-full"
              @change="onFaultLabChange"
              ><el-option
                v-for="item in snapshot.labs"
                :key="item.id"
                :label="item.name"
                :value="item.id" /></el-select
          ></el-form-item>
          <el-form-item label="故障对象"
            ><el-radio-group
              v-model="faultForm.targetType"
              @change="faultForm.deviceId = ''"
              ><el-radio-button value="单台机器">单台机器</el-radio-button
              ><el-radio-button value="公共设备"
                >公共设备</el-radio-button
              ></el-radio-group
            ></el-form-item
          >
          <el-form-item
            v-if="faultForm.targetType === '单台机器'"
            label="机器编号"
            required
            ><el-select
              v-model="faultForm.deviceId"
              filterable
              class="w-full"
              placeholder="仅显示当前可用机器"
              ><el-option
                v-for="item in selectableMachines"
                :key="item.id"
                :label="`${item.machineNo} · ${item.position}`"
                :value="item.id" /></el-select
          ></el-form-item>
          <el-form-item
            v-if="faultForm.targetType === '公共设备'"
            label="设备名称"
            required
            ><el-input
              v-model="faultForm.deviceName"
              placeholder="如：PLC实训台-3号"
              maxlength="128"
          /></el-form-item>
          <el-form-item label="故障类型" required
            ><el-select v-model="faultForm.faultType" class="w-full"
              ><el-option
                v-for="item in [
                  '硬件故障',
                  '软件故障',
                  '网络故障',
                  '供电故障',
                  '场地设施',
                  '其他',
                ]"
                :key="item"
                :label="item"
                :value="item" /></el-select
          ></el-form-item>
          <el-form-item label="紧急程度"
            ><el-radio-group v-model="faultForm.urgency"
              ><el-radio value="一般">一般</el-radio
              ><el-radio value="较急">较急</el-radio
              ><el-radio value="紧急">紧急</el-radio></el-radio-group
            ></el-form-item
          >
          <el-form-item label="故障描述" required
            ><el-input
              v-model="faultForm.description"
              type="textarea"
              :rows="4"
              placeholder="请描述故障现象和已经做过的排查"
          /></el-form-item>
        </template>
        <el-form-item label="联系人" required
          ><el-input v-model="faultForm.contact_name" maxlength="128"
        /></el-form-item>
        <el-form-item label="联系电话" required
          ><el-input v-model="faultForm.contact_phone" maxlength="32"
        /></el-form-item>
        <el-form-item label="现场图片" required>
          <el-upload
            v-model:file-list="faultFiles"
            action="#"
            accept="image/jpeg,image/png,image/webp"
            :limit="6"
            :http-request="uploadFaultImage"
            :before-upload="beforeFaultUpload"
            :on-remove="removeFaultImage"
            :disabled="faultSubmitting"
            list-type="picture"
          >
            <el-button data-action="import">上传现场照片</el-button>
            <template #tip
              ><div class="upload-tip">
                最多 6 张，单张不超过 10MB；照片将同步到后勤工单。
              </div></template
            >
          </el-upload>
        </el-form-item>
      </el-form>
      <template #footer
        ><el-button
          data-action="neutral"
          :disabled="faultSubmitting"
          @click="faultDialogVisible = false"
          >取消</el-button
        ><el-button
          data-action="primary"
          type="primary"
          :loading="faultSubmitting"
          @click="submitFault"
          >提交故障单</el-button
        ></template
      >
    </el-dialog>

    <el-dialog
      v-model="deviceDialogVisible"
      :title="deviceForm.id ? '编辑设备' : '登记设备'"
      class="lab-device-dialog"
      width="min(780px, calc(100vw - 24px))"
      align-center
      append-to-body
      :close-on-click-modal="!deviceSaving"
      :close-on-press-escape="!deviceSaving"
      :show-close="!deviceSaving"
    >
      <el-form label-width="80px" class="device-form" :disabled="deviceSaving" @submit.prevent>
        <el-alert v-if="deviceCapacityWarning" :title="deviceCapacityWarning" type="warning" :closable="false" show-icon />
        <section class="device-form-section" aria-label="设备信息">
          <h3>设备信息</h3>
          <div class="device-form-grid">
            <el-form-item label="所属场地" required class="device-span-all">
              <el-select v-model="deviceForm.labId" filterable placeholder="请选择实训室或机房">
                <el-option v-for="lab in snapshot.labs" :key="lab.id" :label="lab.name" :value="lab.id" />
              </el-select>
            </el-form-item>
            <el-form-item label="设备类型" required class="device-span-all">
              <el-select v-model="deviceForm.deviceTypeCode" placeholder="请选择实际设备类型">
                <el-option v-for="item in educationOptions.device_types || []" :key="item.value" :label="item.label" :value="item.value" />
              </el-select>
            </el-form-item>
            <el-form-item v-if="!deviceForm.id" label="登记台数" class="device-span-all">
              <div class="device-quantity-row">
                <el-input-number v-model="deviceForm.quantity" :min="1" :max="200" :precision="0"
                  controls-position="right" align="left" aria-label="登记台数">
                  <template #suffix><span class="device-quantity-unit">台</span></template>
                </el-input-number>
                <span class="device-field-hint">1 台为单台，2～200 台为批量</span>
                <span v-if="deviceMachineSlots && deviceForm.deviceTypeCode === 'computer'" class="device-field-hint">
                  计算机机位：已占用 {{ deviceMachineSlots.occupied }}/规划 {{ deviceMachineSlots.planned }} 台，剩余 {{ deviceMachineSlots.remaining }} 台
                </span>
                <span v-else-if="deviceForm.deviceTypeCode && deviceForm.deviceTypeCode !== 'computer'" class="device-field-hint">配套设备不占用计算机机位</span>
              </div>
            </el-form-item>
            <el-form-item label="资产编号">
              <el-input v-model="deviceForm.assetNo" disabled placeholder="保存后由系统生成" />
            </el-form-item>
            <el-form-item label="机位编号">
              <div class="device-field-stack">
                <el-input v-model="deviceForm.machineNo" :disabled="Boolean(deviceForm.id)" maxlength="64"
                  :placeholder="Number(deviceForm.quantity) > 1 ? '如 TEST-A，系统自动追加序号' : '如 TEST-A-1，可留空'" />
                <span class="device-field-hint">{{ deviceForm.id ? '创建后固定，不可修改' : '创建后固定；批量登记时作为编号前缀' }}</span>
              </div>
            </el-form-item>
            <el-form-item label="位置">
              <el-input v-model="deviceForm.position" maxlength="64" placeholder="如 第1排1号" />
            </el-form-item>
            <el-form-item label="品牌型号">
              <el-input v-model="deviceForm.brandModel" maxlength="128" placeholder="请输入品牌及型号" />
            </el-form-item>
          </div>
          <el-alert v-if="!deviceForm.id && Number(deviceForm.quantity) > 1" type="info" :closable="false" show-icon
            title="每台设备自动生成独立资产编号，机位编号在前缀后依次追加 -1、-2 等序号。" />
        </section>
        <section class="device-form-section" aria-label="资料与状态">
          <h3>资料与状态</h3>
          <div class="device-form-grid">
            <el-form-item label="采购日期">
              <el-date-picker v-model="deviceForm.purchaseDate" type="date" value-format="YYYY-MM-DD" placeholder="选择采购日期" />
            </el-form-item>
            <el-form-item label="入库日期">
              <el-date-picker v-model="deviceForm.inboundDate" type="date" value-format="YYYY-MM-DD" placeholder="选择入库日期" />
            </el-form-item>
            <el-form-item label="设备状态">
              <el-select v-model="deviceForm.status">
                <el-option v-for="item in ['可用', '故障待处理', '维修中', '待配件', '停用', '报废']" :key="item" :label="item" :value="item" />
              </el-select>
            </el-form-item>
            <el-form-item label="分配状态">
              <el-select v-model="deviceForm.allocationStatus">
                <el-option label="已分配" value="已分配" />
                <el-option label="待分配" value="待分配" />
              </el-select>
            </el-form-item>
            <el-form-item label="配置说明" class="device-span-all">
              <el-input v-model="deviceForm.configuration" type="textarea" :rows="2" maxlength="512" placeholder="如 CPU、内存及硬盘配置" resize="vertical" />
            </el-form-item>
            <el-form-item label="备注" class="device-span-all">
              <el-input v-model="deviceForm.remark" type="textarea" :rows="2" placeholder="补充设备使用或维护说明" resize="vertical" />
            </el-form-item>
          </div>
        </section>
      </el-form>
      <template #footer>
        <div class="device-dialog-actions">
          <el-button data-action="neutral" :disabled="deviceSaving" @click="deviceDialogVisible = false">取消</el-button>
          <el-button data-action="primary" type="primary" :disabled="Boolean(deviceCapacityWarning)" :loading="deviceSaving" @click="submitDevice">{{ deviceForm.id ? "保存修改" : "确认登记" }}</el-button>
        </div>
      </template>
    </el-dialog>

    <el-drawer
      v-model="machineDrawerVisible"
      :title="`${currentLab?.name || ''} · 机器明细`"
      class="lab-machine-drawer"
      size="min(960px, 100vw)"
    >
      <el-form
        inline
        label-width="84px"
        class="erp-query-form machine-query"
        @submit.prevent="searchMachines"
      >
        <el-form-item label="设备搜索">
          <el-input
            v-model="machineKeyword"
            clearable
            placeholder="机器编号、资产编号或位置"
          />
        </el-form-item>
        <el-form-item label="设备状态">
          <el-select v-model="machineStatus" clearable placeholder="全部状态">
            <el-option
              v-for="item in ['可用', '故障待处理', '维修中', '待配件', '停用', '报废']"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
        </el-form-item>
        <el-form-item>
          <div class="machine-query-actions">
            <el-button type="primary" native-type="submit">查询</el-button>
            <el-button @click="resetMachines">重置</el-button>
          </div>
        </el-form-item>
      </el-form>
      <section class="erp-list-panel machine-list-panel">
        <div v-if="canManageDevice" class="machine-list-actions">
          <ActionButton intent="create" @click="openDeviceForm()">新增设备</ActionButton>
          <ActionButton intent="create" @click="openDeviceForm(null, true)">批量登记</ActionButton>
        </div>
        <ReListTable
          list-key="index-3"
          list-compact
          :list-heading="false"
          :list-controls="false"
          :list-refresh="loadData"
          :data="pagedMachines"
          :empty-text="machineFilters.keyword || machineFilters.status ? '未找到符合条件的设备' : '暂无设备'"
          stripe
        >
          <el-table-column prop="machineNo" label="机器编号" min-width="120" show-overflow-tooltip />
          <el-table-column prop="assetNo" label="资产编号" min-width="140" show-overflow-tooltip />
          <el-table-column prop="position" label="位置" min-width="110" show-overflow-tooltip />
          <el-table-column
            prop="brandModel"
            label="品牌型号"
            min-width="150"
            show-overflow-tooltip
          />
          <el-table-column prop="status" label="状态" width="105"
            ><template #default="{ row }"
              ><el-tag :type="statusType(row.status)" effect="plain">{{
                row.status
              }}</el-tag></template
            ></el-table-column
          >
          <el-table-column label="操作" fixed="right" width="170"
            ><template #default="{ row }"
              ><el-button
                data-action="primary"
                v-if="row.status === '可用'"
                link
                type="danger"
                @click="openFaultForm(row)"
                >报故障</el-button
              ><template v-if="canManageDevice"
                ><el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  @click="openDeviceForm(row)"
                  >编辑</el-button
                ><el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  @click="removeDevice(row)"
                  >删除</el-button
                ></template
              ></template
            ></el-table-column
          >
        </ReListTable>
        <ListPagination
          v-model:current-page="machinePage"
          :page-size="machinePageSize"
          :total="filteredMachines.length"
          layout="total, prev, pager, next"
        />
      </section>
    </el-drawer>

    <RepairProgressDrawer
      v-model="faultDrawerVisible"
      :fault="currentFault"
      @updated="loadData"
    />
  </main>

  </ReListPresentation>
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
  background: linear-gradient(120deg, #f1f7ff 0%, #f8fcff 58%, #fff 100%);
  border: 1px solid #dce9f8;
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
  color: #2368b5;
  background: #dcecff;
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
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
}

.summary-card :deep(.el-card__body) {
  display: flex;
  gap: 14px;
  align-items: center;
}

.summary-icon {
  display: grid;
  place-items: center;
  width: 46px;
  height: 46px;
  font-size: 23px;
  color: #3478c7;
  background: #eaf3ff;
  border-radius: 12px;
}

.summary-card.is-cyan .summary-icon {
  color: #16839b;
  background: #e4f7fa;
}

.summary-card.is-green .summary-icon {
  color: #24946b;
  background: #e5f6ee;
}

.summary-card.is-orange .summary-icon {
  color: #d77a24;
  background: #fff0de;
}

.summary-card div {
  display: grid;
  gap: 3px;
}

.summary-card div > span {
  color: var(--el-text-color-secondary);
}

.summary-card strong {
  font-size: 25px;
  line-height: 1;
}

.summary-card small {
  margin-left: 4px;
  font-size: 13px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.content-card :deep(.el-card__body) {
  padding-top: 8px;
}

.tab-label {
  gap: 6px;
}

.toolbar {
  flex-wrap: wrap;
  gap: 10px;
  margin: 10px 0 14px;
}

.training-page .list-filters .filter-input {
  width: 300px !important;
}

.filter-select {
  width: 170px;
}

.data-table {
  margin-top: 6px;
}

.availability-cell {
  min-width: 170px;
}

.availability-cell > div {
  display: flex;
  gap: 5px;
  align-items: baseline;
  margin-bottom: 6px;
}

.availability-cell strong {
  color: var(--el-color-primary);
}

.availability-cell span,
.sub-text {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.sub-text {
  display: block;
  margin-top: 3px;
}

.notice {
  margin-bottom: 12px;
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

.upload-tip {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.image-file-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.machine-query :deep(.el-form-item) {
  max-width: 100%;
}

.machine-query :deep(.el-input),
.machine-query :deep(.el-select) {
  width: 220px;
  max-width: 100%;
}

.machine-query-actions,
.machine-list-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.machine-query-actions :deep(.el-button),
.machine-list-actions :deep(.el-button) {
  margin-left: 0;
}

.machine-list-actions {
  padding: 16px 20px;
}

.machine-list-panel {
  min-width: 0;
}

:global(.lab-machine-drawer .el-drawer__header) {
  padding-bottom: 16px;
  margin-bottom: 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

:global(.lab-machine-drawer .el-drawer__body) {
  min-width: 0;
  padding: 20px;
}

.muted {
  color: var(--el-text-color-placeholder);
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

.repair-timeline {
  margin-top: 28px;
}

.repair-timeline p {
  margin: 5px 0 0;
  color: var(--el-text-color-secondary);
}

@media (width <= 900px) {
  .summary-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .page-hero {
    align-items: flex-start;
  }
}

@media (width <= 560px) {
  .form-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

:global(.lab-device-dialog .el-dialog__header) {
  padding-bottom: 14px;
  margin-right: 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

:global(.lab-device-dialog .el-dialog__body) {
  max-height: calc(90vh - 132px);
  overflow-y: auto;
}

.device-form {
  display: grid;
  gap: 16px;
  padding: 16px 0;
}

.device-form-section {
  min-width: 0;
  padding: 16px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.device-form-section h3 {
  margin: 0 0 16px;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.device-form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 20px;
}

.device-span-all {
  grid-column: 1 / -1;
}

.device-form :deep(.el-form-item__content) {
  min-width: 0;
}

.device-form :deep(.el-input),
.device-form :deep(.el-select),
.device-form :deep(.el-date-editor) {
  width: 100%;
  min-width: 0;
}

.device-field-stack {
  display: grid;
  gap: 4px;
  width: 100%;
}

.device-field-hint {
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.device-quantity-row {
  display: grid;
  gap: 6px;
  width: 100%;
}

.device-quantity-row :deep(.el-input-number) {
  width: calc((100% - 100px) / 2);
  min-width: 160px;
  max-width: 100%;
}

.device-quantity-unit {
  padding: 0 4px;
  color: var(--el-text-color-secondary);
}

.machine-capacity-note {
  display: block;
  margin-top: 6px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.machine-capacity-note.is-exceeded {
  color: var(--el-color-danger);
}

.device-dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.device-dialog-actions :deep(.el-button) {
  margin-left: 0;
}

@media (width <= 640px) {
  .device-form-section {
    padding: 12px;
  }

  .device-form-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .device-quantity-row :deep(.el-input-number) {
    width: 100%;
    min-width: 0;
  }
}
</style>
