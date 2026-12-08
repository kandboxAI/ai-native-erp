<script setup lang="ts">
import { getHttpErrorMessage } from "@/utils/http/index";
import { computed, onActivated, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import {
  receiveAssetHandoverLine,
  rejectAssetHandoverLine
} from "@plugins/inv/web/src/api/invAssetHandover";
import {
  changeOffboardingReceiver,
  excludeOffboardingLegacyAsset,
  confirmOffboardingNoAssets,
  getOffboardingAssetOptions,
  getOffboardingOptions,
  reconcileOffboardingAssets,
  type OffboardingAssetOption,
  type TeacherOption,
  findOffboarding,
  offboardingReadyToSubmit,
  progressOf,
  receiveOffboarding,
  saveOffboarding,
  submitOffboarding,
  syncOffboardingStatus,
  withdrawOffboarding,
  type AssetItem,
  type AssetStatus,
  type HandoverDataStatus,
  type OffboardingRecord,
  type OffboardingStatus,
  type ProcedureItem
} from "@plugins/edu/web/src/api/eduOffboarding";

defineOptions({ name: "PersonnelOffboardingProcess" });

const route = useRoute();
const router = useRouter();
const record = ref<OffboardingRecord | null>(null);
const assetHandovers = computed(
  () =>
    record.value?.asset_handovers ??
    (record.value?.assetHandover ? [record.value.assetHandover] : [])
);
const assetGroups = computed(() => {
  const byHandover = new Map<string, AssetItem[]>();
  for (const asset of record.value?.assets || []) {
    const id =
      asset.asset_handover_id ||
      (assetHandovers.value.length === 1 ? assetHandovers.value[0].id : "");
    if (!byHandover.has(id)) byHandover.set(id, []);
    byHandover.get(id)!.push(asset);
  }
  return assetHandovers.value.map(handover => ({
    handover,
    assets: byHandover.get(handover.id) || []
  }));
});
function shortHandoverNo(value: string) {
  return value.length > 30 ? `${value.slice(0, 14)}…${value.slice(-8)}` : value;
}
// 首次进入时先展示骨架屏，避免 record 仍为 null 时先闪出"交接单不存在"结果页
const loading = ref(true);
// 各手续备注的"已保存值"，用于判断备注是否有改动（决定"保存"按钮是否可点）
const remarkBaseline = ref<Record<string, string>>({});
const procedureSaving = ref(false);
const accountStateLabels = {
  active: "账号已启用",
  disabled: "账号已停用",
  missing: "未关联账号"
};

const activeStep = computed(() => {
  const value = record.value?.status;
  if (value === "交接中") return 1;
  if (value === "待接收") return 2;
  if (value === "已完成") return 4;
  return 0;
});

const editable = computed(
  () =>
    Boolean(record.value?.canManage) &&
    (record.value?.status === "待交接" || record.value?.status === "交接中")
);
const assetBusy = ref(false);
const assetGuide = computed(() => {
  if (record.value?.status === "已完成")
    return "全部资产已接收，交接记录仅供查看。";
  if (record.value?.status === "待接收")
    return "已提交，等待指定接收人或后勤确认；如有拒收，请处理后重新发起。";
  return "请设置各项资产交接去向并保存，再从本页统一提交。";
});
const assetEntryLabel = computed(() => {
  if (record.value?.status === "已完成") return "查看资产交接";
  if (record.value?.status === "待接收") return "查看交接进度";
  return "办理资产交接";
});
const matchingVisible = ref(false);
const assetOptions = ref<OffboardingAssetOption[]>([]);
const legacyMatches = ref<Record<string, string>>({});
const unresolvedLegacy = computed(
  () =>
    record.value?.legacy_assets.filter(
      item =>
        !item.asset_handover_line_id &&
        !item.excluded_at &&
        !["received", "returned"].includes(item.status_code)
    ) || []
);
const receiverVisible = ref(false);
const receiverOptions = ref<TeacherOption[]>([]);
const selectedReceiver = ref("");
const receiverAction = computed(() => record.value?.receiverUuid ? "更换接任教师" : "选择接任教师");
const progress = computed(() =>
  record.value
    ? progressOf(record.value)
    : {
        procedures: 0,
        procedureTotal: 0,
        data: 0,
        dataTotal: 0,
        assets: 0,
        assetTotal: 0
      }
);
const waitingDataCount = computed(
  () =>
    record.value?.dataItems.filter(item => item.status === "待接收").length || 0
);
const waitingTeacherAssetCount = computed(
  () =>
    record.value?.assets.filter(
      item =>
        item.status === "待接收" &&
        (!item.dispositionCode || item.dispositionCode === "transfer_teacher")
    ).length || 0
);
const waitingLogisticsAssetCount = computed(
  () =>
    record.value?.assets.filter(
      item =>
        item.status === "待接收" && item.dispositionCode === "return_logistics"
    ).length || 0
);
// 三类交接是否全部办理完毕（能否"提交交接"）
const allSectionsDone = computed(() =>
  record.value ? offboardingReadyToSubmit(record.value) : false
);
// 尚未办结的事项提示，方便用户知道差在哪
const pendingHint = computed(() => {
  if (!record.value) return "";
  const parts: string[] = [];
  const procedurePending = record.value.procedures.filter(
    item => item.name !== "资产处理" && item.status !== "已完成"
  ).length;
  const dataPending = record.value.dataItems.filter(
    item => item.status === "待移交"
  ).length;
  if (procedurePending) parts.push(`${procedurePending} 项离职手续`);
  if (dataPending) parts.push(`${dataPending} 类数据交接`);
  if (!record.value.asset_ready_to_submit)
    parts.push("资产清单核对或无资产核实");
  return parts.length ? `待完成：${parts.join("、")}。` : "";
});
const receiptTitle = computed(() => {
  const status = record.value?.status;
  if (status === "已完成") return "交接闭环完成";
  if (status === "待接收") return "接任教师确认";
  return "办理交接并提交";
});

/** 记录各手续备注的"已保存值"，用于备注改动判断。 */
function rememberRemarks() {
  const map: Record<string, string> = {};
  record.value?.procedures.forEach(item => {
    map[item.id] = item.remark ?? "";
  });
  remarkBaseline.value = map;
}

function remarkDirty(row: unknown) {
  const item = row as ProcedureItem;
  return (remarkBaseline.value[item.id] ?? "") !== (item.remark ?? "");
}

async function loadRecord() {
  try {
    record.value = await findOffboarding(String(route.params.id));
    rememberRemarks();
  } finally {
    loading.value = false;
  }
}

async function persist(
  successMessage = "",
  accountProcedureStatus?: "pending" | "done"
): Promise<boolean> {
  if (!record.value) return false;
  try {
    syncOffboardingStatus(record.value);
    const saved = await saveOffboarding(record.value, accountProcedureStatus);
    // 只回写标量字段，保留本地明细数组：整体替换对象会让表格重渲染，导致正在编辑的输入框失焦
    const current = record.value;
    current.status = saved.status;
    current.updatedAt = saved.updatedAt;
    current.submittedAt = saved.submittedAt;
    current.completedAt = saved.completedAt;
    current.asset_ready_to_submit = saved.asset_ready_to_submit;
    current.procedures.forEach(item => {
      const updated = saved.procedures.find(value => value.name === item.name);
      if (updated) {
        item.status = updated.status;
        item.account_state = updated.account_state;
      }
    });
    current.leaveDate = saved.leaveDate || current.leaveDate;
    current.reason = saved.reason;
    if (successMessage) message(successMessage, { type: "success" });
    return true;
  } catch (error) {
    message(getHttpErrorMessage(error, "保存失败"), { type: "error" });
    return false;
  }
}

function goBack() {
  router.push("/education/offboarding");
}

async function toggleProcedure(row: unknown) {
  if (!editable.value || procedureSaving.value) return;
  const item = row as ProcedureItem;
  if (item.name === "资产处理") return;
  if (item.account_state) {
    if (item.account_state === "missing") return;
    const complete = item.status !== "已完成";
    if (complete && !(await confirmAccountDisable(item))) return;
    procedureSaving.value = true;
    try {
      await persist(
        complete ? "账号停用手续已完成" : "手续已恢复待办，账号状态不变",
        complete ? "done" : "pending"
      );
    } finally {
      procedureSaving.value = false;
    }
    return;
  }
  item.status = item.status === "已完成" ? "待办理" : "已完成";
  await persist(
    item.status === "已完成" ? "手续已标记完成" : "手续已恢复为待办理"
  );
}

async function confirmAccountDisable(item: ProcedureItem) {
  if (item.account_state !== "active") return true;
  try {
    await ElMessageBox.confirm(
      "完成账号停用手续后，该教师将无法再登录本校系统。确定继续吗？",
      "确认停用教师账号",
      { type: "warning", confirmButtonText: "停用账号" }
    );
    return true;
  } catch {
    return false;
  }
}

async function completeAllProcedures() {
  if (!record.value || !editable.value || procedureSaving.value) return;
  const procedures = record.value.procedures;
  const account = procedures.find(
    item => item.account_state && item.status !== "已完成"
  );
  if (account && !(await confirmAccountDisable(account))) return;
  const pending = procedures.filter(
    item => item.name !== "资产处理" && !item.account_state && item.status !== "已完成"
  );
  procedureSaving.value = true;
  try {
    pending.forEach(item => (item.status = "已完成"));
    const saved = await persist(
      "人工手续已标记完成，资产处理随实际接收自动更新",
      account ? "done" : undefined
    );
    if (!saved) pending.forEach(item => (item.status = "待办理"));
  } finally {
    procedureSaving.value = false;
  }
}

async function saveProcedureRemark(row: unknown) {
  if (!editable.value) return;
  const item = row as ProcedureItem;
  if (await persist("备注已保存")) {
    remarkBaseline.value[item.id] = item.remark ?? "";
  }
}

async function transferAllData() {
  if (!record.value || !editable.value) return;
  const pending = record.value.dataItems.filter(
    item => item.status === "待移交"
  );
  if (!pending.length) {
    message("当前没有待移交的数据", { type: "info" });
    return;
  }
  try {
    await ElMessageBox.confirm(
      `登记将 ${pending.length} 类业务数据移交给 ${record.value.receiverName}，是否继续？`,
      "一键移交数据",
      { type: "warning", confirmButtonText: "确认移交" }
    );
    pending.forEach(item => {
      item.receiver = record.value!.receiverName;
      item.status = "待接收";
    });
    await persist("业务数据移交已登记，等待接任教师确认");
  } catch {
    // 用户取消，无需处理
  }
}

async function checkAssets() {
  if (!record.value || assetBusy.value) return;
  if (unresolvedLegacy.value.length) {
    try {
      assetBusy.value = true;
      assetOptions.value = await getOffboardingAssetOptions(record.value.id);
      legacyMatches.value = {};
      matchingVisible.value = true;
    } catch (error) {
      message(getHttpErrorMessage(error, "资产清单加载失败"), {
        type: "error"
      });
    } finally {
      assetBusy.value = false;
    }
    return;
  }
  await reconcileAssets();
}
async function reconcileAssets() {
  if (!record.value || assetBusy.value) return;
  const matches = unresolvedLegacy.value.map(item => ({
    legacy_item_id: item.id,
    asset_id: legacyMatches.value[item.id]
  }));
  if (matches.some(item => !item.asset_id)) {
    message("请为每项历史资产选择对应台账", { type: "warning" });
    return;
  }
  assetBusy.value = true;
  try {
    record.value = await reconcileOffboardingAssets(record.value.id, matches);
    rememberRemarks();
    matchingVisible.value = false;
    message(
      assetHandovers.value.length
        ? `核对完成，共 ${record.value.assets.length} 项资产，请办理交接去向`
        : "未找到已确认的可交接资产，请由后勤核实台账",
      { type: "success" }
    );
  } catch (error) {
    message(getHttpErrorMessage(error, "资产核对失败"), { type: "error" });
  } finally {
    assetBusy.value = false;
  }
}
async function confirmNoAssets() {
  if (!record.value || assetBusy.value) return;
  try {
    await ElMessageBox.confirm(
      "请确认已核对台账及实物，该教师无待交接资产。系统将再次检查台账并记录核实人。",
      "后勤核实无资产",
      {
        confirmButtonClass: "app-button-success",
        type: "warning",
        confirmButtonText: "确认核实"
      }
    );
    assetBusy.value = true;
    record.value = await confirmOffboardingNoAssets(record.value.id);
    rememberRemarks();
    message("已记录无资产核实结果", { type: "success" });
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    message(getHttpErrorMessage(error, "核实失败"), { type: "error" });
  } finally {
    assetBusy.value = false;
  }
}

async function excludeLegacyAsset(value: unknown) {
  const item = value as OffboardingRecord["legacy_assets"][number];
  if (!record.value || assetBusy.value) return;
  try {
    const { value } = await ElMessageBox.prompt(
      "请填写核实为误登记或重复登记的原因。原记录和原状态会保留。",
      "核实历史资产误登记",
      {
        confirmButtonClass: "app-button-warning",
        inputValidator: value => Boolean(value?.trim()) || "核实原因不能为空",
        inputPattern: /^[\s\S]{1,500}$/,
        inputErrorMessage: "原因不能超过500字"
      }
    );
    assetBusy.value = true;
    record.value = await excludeOffboardingLegacyAsset(
      record.value.id,
      item.id,
      value.trim()
    );
    rememberRemarks();
    message("已保留原记录并登记误登记核实结果", { type: "success" });
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    message(getHttpErrorMessage(error, "核实失败"), { type: "error" });
  } finally {
    assetBusy.value = false;
  }
}
async function openReceiverChange() {
  if (!record.value) return;
  try {
    const { teachers } = await getOffboardingOptions();
    receiverOptions.value = record.value.receiverUuid ? teachers : teachers.filter(item =>
      item.id !== record.value?.teacherUuid && item.is_active && item.has_account
    );
    selectedReceiver.value = record.value.receiverUuid;
    receiverVisible.value = true;
  } catch (error) {
    message(getHttpErrorMessage(error, "教师选项加载失败"), { type: "error" });
  }
}
async function changeReceiver() {
  if (!record.value || !selectedReceiver.value || assetBusy.value) return;
  const firstAssignment = !record.value.receiverUuid;
  assetBusy.value = true;
  try {
    record.value = await changeOffboardingReceiver(
      record.value.id,
      selectedReceiver.value
    );
    rememberRemarks();
    receiverVisible.value = false;
    message(firstAssignment ? "已选择接任教师" : "接任教师已更新，资产草稿中原接任人的转交项已同步调整", {
      type: "success"
    });
  } catch (error) {
    message(getHttpErrorMessage(error, "变更失败"), { type: "error" });
  } finally {
    assetBusy.value = false;
  }
}

/** 显式提交：三类交接办理完毕后进入"待接收"。 */
async function submitForReceipt() {
  if (!record.value || !allSectionsDone.value) return;
  try {
    await ElMessageBox.confirm(
      `确认手续与数据移交已登记、资产清单和去向已核对？提交后由 ${record.value.receiverName} 及后勤分别确认接收。`,
      "提交交接",
      { type: "warning", confirmButtonText: "确认提交" }
    );
  } catch {
    return;
  }
  try {
    record.value = await submitOffboarding(record.value.id);
    rememberRemarks();
    message("已提交，等待接任教师确认接收", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "提交失败"), { type: "error" });
  }
}

/** 撤回提交：恢复为"交接中"，可继续编辑。 */
async function withdrawSubmit() {
  if (!record.value || record.value.status !== "待接收") return;
  try {
    await ElMessageBox.confirm(
      "撤回提交后本页将恢复可编辑，接任教师需等待重新提交后才能接收，是否继续？",
      "撤回提交",
      {
        confirmButtonClass: "app-button-warning",
        type: "warning",
        confirmButtonText: "确认撤回"
      }
    );
  } catch {
    return;
  }
  try {
    record.value = await withdrawOffboarding(record.value.id);
    rememberRemarks();
    message("已撤回提交，可继续办理", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "撤回失败"), { type: "error" });
  }
}

async function confirmReceipt() {
  if (!record.value || record.value.status !== "待接收") return;
  try {
    await ElMessageBox.confirm(
      assetHandovers.value.length
        ? `确认由 ${record.value.receiverName} 接收全部业务数据吗？固定资产需在资产明细中逐项确认。`
        : `确认由 ${record.value.receiverName} 接收全部数据及转交资产吗？确认后交接单将完成。`,
      "接任教师确认接收",
      {
        confirmButtonClass: "app-button-success",
        type: "success",
        confirmButtonText: "确认全部接收"
      }
    );
    record.value = await receiveOffboarding(record.value.id);
    rememberRemarks();
    message(
      assetHandovers.value.length ? "业务数据已确认接收" : "交接已全部完成",
      { type: "success" }
    );
  } catch (error: any) {
    if (error === "cancel" || error === "close") return;
    message(getHttpErrorMessage(error, "确认接收失败"), { type: "error" });
  }
}

async function receiveAsset(value: unknown) {
  const row = value as AssetItem;
  if (!row.asset_handover_id) return;
  try {
    await ElMessageBox.confirm(
      `确认已实际接收资产“${row.name}”？`,
      "确认接收资产",
      {
        confirmButtonClass: "app-button-success",
        type: "success",
        confirmButtonText: "确认接收"
      }
    );
    await receiveAssetHandoverLine(row.asset_handover_id, row.id);
    await loadRecord();
    message("资产已确认接收", { type: "success" });
  } catch (error: any) {
    if (error === "cancel" || error === "close") return;
    message(getHttpErrorMessage(error, "资产接收失败"), { type: "error" });
  }
}

async function rejectAsset(value: unknown) {
  const row = value as AssetItem;
  if (!row.asset_handover_id) return;
  try {
    const { value } = await ElMessageBox.prompt("请填写拒收原因", "拒收资产", {
      confirmButtonClass: "app-button-warning",
      inputValidator: value => Boolean(value?.trim()) || "拒收原因不能为空"
    });
    await rejectAssetHandoverLine(row.asset_handover_id, row.id, value.trim());
    await loadRecord();
    message("已记录拒收原因", { type: "success" });
  } catch (error: any) {
    if (error === "cancel" || error === "close") return;
    message(getHttpErrorMessage(error, "资产拒收失败"), { type: "error" });
  }
}

function openAssetHandover(handoverId: string) {
  if (!record.value) return;
  router.push({
    path: `/education/offboarding/${record.value.id}/assets`,
    query: { id: handoverId }
  });
}

function statusTagType(value: OffboardingStatus) {
  if (value === "已完成") return "success";
  if (value === "待接收") return "warning";
  if (value === "交接中") return "primary";
  return "info";
}

function procedureTagType(value: ProcedureItem["status"]) {
  return value === "已完成" ? "success" : "info";
}

function dataTagType(value: HandoverDataStatus) {
  if (value === "已接收") return "success";
  if (value === "待接收") return "warning";
  return "info";
}

function assetTagType(value: AssetStatus) {
  if (["已接收", "已归还"].includes(value)) return "success";
  if (value === "已拒收") return "danger";
  if (value === "待接收") return "warning";
  return "info";
}

watch(
  () => route.params.id,
  () => {
    loading.value = true;
    loadRecord();
  }
);
onActivated(loadRecord);
loadRecord();
</script>

<template>
  <main class="process-page list-page">
    <el-skeleton v-if="loading" :rows="8" animated class="process-skeleton" />
    <template v-else-if="record">
      <section class="process-header">
        <el-button data-action="neutral" circle plain @click="goBack">
          <IconifyIconOnline icon="ep:arrow-left" />
        </el-button>
        <div class="header-title">
          <div class="title-line">
            <h1>离职交接办理</h1>
            <el-tag :type="statusTagType(record.status)" effect="light">
              {{ record.status }}
            </el-tag>
          </div>
          <p>
            {{ record.offboardingNo }} · {{ record.teacherName }} ·
            {{ record.department }}
          </p>
        </div>
        <div class="header-side">
          <span>计划离职日期</span>
          <strong>{{ record.leaveDate }}</strong>
        </div>
      </section>

      <el-card shadow="never" class="workflow-card">
        <el-steps :active="activeStep" align-center finish-status="success">
          <el-step title="待交接" description="创建交接单" />
          <el-step title="交接中" description="办理三类交接" />
          <el-step title="待接收" description="接任教师确认" />
          <el-step title="已完成" description="交接闭环" />
        </el-steps>
      </el-card>

      <el-alert
        v-if="record.status === '待接收'"
        type="warning"
        :closable="false"
        show-icon
        title="已提交，等待接任教师确认数据、指定接收人或后勤确认实物资产。"
      />
      <el-alert
        v-else-if="record.status === '已完成'"
        type="success"
        :closable="false"
        show-icon
        title="该离职交接单已完成，页面内容仅供查看。"
      />

      <el-card shadow="never">
        <template #header>
          <div class="card-header">
            <div>
              <h2>基本信息</h2>
              <p>离职教师与统一接任教师</p>
            </div>
            <el-button data-action="edit" v-if="editable" plain @click="openReceiverChange"
              >{{ receiverAction }}</el-button
            >
          </div>
        </template>
        <el-descriptions :column="4" border>
          <el-descriptions-item label="交接单号">{{
            record.offboardingNo
          }}</el-descriptions-item>
          <el-descriptions-item label="离职教师">
            {{ record.teacherName }}（{{ record.teacherId }}）
          </el-descriptions-item>
          <el-descriptions-item label="所属部门">{{
            record.department
          }}</el-descriptions-item>
          <el-descriptions-item label="离职日期">{{
            record.leaveDate
          }}</el-descriptions-item>
          <el-descriptions-item label="接任教师">
            {{ record.receiverUuid ? `${record.receiverName}（${record.receiverId}）` : "待选择" }}
          </el-descriptions-item>
          <el-descriptions-item label="创建时间">{{
            record.createdAt
          }}</el-descriptions-item>
          <el-descriptions-item label="更新时间">{{
            record.updatedAt
          }}</el-descriptions-item>
          <el-descriptions-item label="总体状态">
            <el-tag :type="statusTagType(record.status)" effect="plain">
              {{ record.status }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item v-if="record.reason && (record.canManage || record.application_asset_checked_at)" label="离职原因" :span="4">
            <span class="whitespace-pre-wrap break-words">{{ record.reason }}</span>
          </el-descriptions-item>
        </el-descriptions>
      </el-card>

      <el-card shadow="never">
        <template #header>
          <div class="card-header">
            <div>
              <h2>1. 离职手续</h2>
              <p>固定手续清单，逐项登记办理结果</p>
            </div>
            <div class="header-actions">
              <el-tag type="info" effect="plain">
                {{ progress.procedures }}/{{ progress.procedureTotal }} 已完成
              </el-tag>
              <el-button
                data-action="success"
                v-if="editable"
                type="primary"
                plain
                :disabled="procedureSaving || progress.procedures === progress.procedureTotal"
                @click="completeAllProcedures"
              >
                完成人工手续
              </el-button>
            </div>
          </div>
        </template>
        <ReListTable
          list-key="process-0"
          :list-controls="false"
          :list-refresh="loadRecord"
          :data="record.procedures"
          row-key="id"
          border
        >
          <el-table-column type="index" label="#" width="55" align="center" />
          <el-table-column prop="name" label="手续事项" min-width="150" />
          <el-table-column prop="owner" label="办理部门" min-width="130" />
          <el-table-column
            prop="status"
            label="状态"
            width="110"
            align="center"
          >
            <template #default="{ row }">
              <el-tag :type="procedureTagType(row.status)" effect="plain">
                {{ row.status }}
              </el-tag>
              <div v-if="row.account_state" class="muted">
                {{ accountStateLabels[row.account_state as keyof typeof accountStateLabels] }}
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="remark" label="备注" min-width="280">
            <template #default="{ row }">
              <div v-if="editable" class="remark-cell">
                <el-input
                  v-model="row.remark"
                  maxlength="100"
                  placeholder="可填写凭证或说明，填完点右侧保存"
                />
                <el-button
                  data-action="primary"
                  link
                  type="primary"
                  :disabled="!remarkDirty(row)"
                  @click="saveProcedureRemark(row)"
                >
                  保存
                </el-button>
              </div>
              <span v-else>{{ row.remark || "—" }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="120" align="center">
            <template #default="{ row }">
              <el-button
                v-if="editable && row.name !== '资产处理' && row.account_state !== 'missing'"
                link
                :disabled="procedureSaving"
                :type="row.status === '已完成' ? 'warning' : 'success'"
                @click="toggleProcedure(row)"
              >
                {{ row.status === "已完成" ? "恢复待办" : "标记完成" }}
              </el-button>
              <span v-else class="muted">{{
                row.name === "资产处理"
                  ? "随资产接收自动更新"
                  : row.account_state === "missing"
                    ? "自动完成"
                    : "已锁定"
              }}</span>
            </template>
          </el-table-column>
        </ReListTable>
      </el-card>

      <el-card shadow="never">
        <template #header>
          <div class="card-header">
            <div>
              <h2>2. 数据交接</h2>
              <p>
                登记业务数据移交与接收情况，当前操作不变更原业务责任关系。数量尚未全部接入，0
                不代表无业务。
              </p>
            </div>
            <div class="header-actions">
              <el-tag type="info" effect="plain">
                {{ progress.data }}/{{ progress.dataTotal }} 已移交
              </el-tag>
              <el-button
                data-action="success"
                v-if="editable"
                type="primary"
                :disabled="!record.receiverUuid || progress.data === progress.dataTotal"
                @click="transferAllData"
              >
                <IconifyIconOnline icon="ep:switch" class="mr-1" />
                登记全部数据移交
              </el-button>
            </div>
          </div>
        </template>
        <ReListTable
          list-compact
          list-key="process-1"
          list-local
          :list-refresh="loadRecord"
          :data="record.dataItems"
          row-key="id"
          border
        >
          <el-table-column prop="type" label="数据类型" width="120" />
          <el-table-column prop="name" label="数据名称" min-width="220" />
          <el-table-column prop="count" label="数量" width="100" align="center">
            <template #default="{ row }"
              >{{ row.count }} {{ row.unit }}</template
            >
          </el-table-column>
          <el-table-column prop="receiver" label="接任教师" width="130">
            <template #default="{ row }">{{ row.receiver || "—" }}</template>
          </el-table-column>
          <el-table-column
            prop="status"
            label="交接状态"
            width="110"
            align="center"
          >
            <template #default="{ row }">
              <el-tag :type="dataTagType(row.status)" effect="plain">
                {{ row.status }}
              </el-tag>
            </template>
          </el-table-column>
        </ReListTable>
      </el-card>

      <el-card shadow="never">
        <template #header
          ><div class="card-header">
            <div>
              <h2>3. 资产交接</h2>
              <p>
                核对同一学校及所属校区的教师名下资产，按资产所属组织分别办理。补登记后再次核对即可，无需重建离职单。
              </p>
            </div>
            <div class="header-actions">
              <el-tag type="info" effect="plain"
                >{{ progress.assets }}/{{ progress.assetTotal }} 已接收</el-tag
              >
              <el-button
                data-action="primary"
                v-if="editable && record.receiverUuid"
                :loading="assetBusy"
                @click="checkAssets"
                >{{ assetBusy ? "正在核对…" : "核对名下资产" }}</el-button
              >
              <el-button
                data-action="success"
                v-if="
                  editable &&
                  !assetHandovers.length &&
                  record.can_confirm_no_assets &&
                  !record.no_assets_confirmed_at
                "
                :loading="assetBusy"
                @click="confirmNoAssets"
                >后勤核实无资产</el-button
              >
            </div>
          </div></template
        >
        <el-alert
          v-if="record.no_assets_confirmed_at"
          type="success"
          :closable="false"
          show-icon
          :title="`后勤已核实无待交接资产 · ${record.no_assets_confirmed_at}`"
        />
        <el-alert
          v-else-if="!assetHandovers.length"
          type="warning"
          :closable="false"
          show-icon
          :title="record.receiverUuid ? record.asset_check_hint : '请选择接任教师后办理资产交接。'"
        />
        <section v-if="record.application_asset_checked_at" class="asset-group">
          <div class="asset-group-header"><strong>教师提交的资产核对 · {{ record.application_asset_checked_at }}</strong></div>
          <el-table :data="record.application_assets || []" row-key="asset_id" size="small" empty-text="教师提交时已核对，名下无资产">
            <el-table-column prop="asset_no" label="资产编号" min-width="120" />
            <el-table-column prop="name" label="资产名称" min-width="160" />
            <el-table-column prop="specification" label="规格型号" min-width="120" />
            <el-table-column prop="quantity" label="核对数量" width="90" />
            <el-table-column prop="remark" label="教师说明" min-width="220" show-overflow-tooltip />
          </el-table>
        </section>
        <p
          v-if="assetBusy"
          class="asset-loading"
          role="status"
          aria-live="polite"
        >
          正在核对教师名下资产并更新交接清单，请稍候…
        </p>
        <p v-if="assetHandovers.length" class="asset-guide">
          {{ assetGuide }}
        </p>
        <section
          v-for="group in assetGroups"
          :key="group.handover.id"
          class="asset-group"
          :aria-busy="assetBusy"
        >
          <div class="asset-group-header">
            <div class="asset-group-title">
              <strong>{{ group.handover.org_name || "资产交接" }}</strong>
              <el-tag effect="plain" type="info"
                >{{ group.handover.received_count }}/{{
                  group.handover.line_count
                }}
                已接收</el-tag
              >
              <el-tooltip :content="group.handover.handover_no" placement="top">
                <span
                  class="asset-document-no"
                  tabindex="0"
                  :aria-label="group.handover.handover_no"
                  >{{ shortHandoverNo(group.handover.handover_no) }}</span
                >
              </el-tooltip>
            </div>
            <el-button
              data-action="primary"
              type="primary"
              plain
              :disabled="assetBusy"
              @click="openAssetHandover(group.handover.id)"
              >{{ assetEntryLabel }}</el-button
            >
          </div>
          <div class="asset-grid-heading" aria-hidden="true">
            <span>资产信息</span><span>交接去向 / 接收人</span><span>数量</span
            ><span>状态 / 操作</span>
          </div>
          <ul class="asset-list">
            <li v-for="asset in group.assets" :key="asset.id" class="asset-row">
              <div class="asset-information">
                <div class="asset-name">
                  {{ asset.name }}
                  <span class="asset-mode">{{ asset.type }}</span>
                </div>
                <div class="asset-code">
                  {{ asset.assetNo || "批量资产（无独立编号）" }}
                </div>
                <div class="asset-specification">
                  {{ asset.model || "未填写规格型号" }}
                </div>
              </div>
              <div class="asset-destination">
                <span>{{ asset.disposition || "待设置去向" }}</span>
                <span class="muted">{{
                  asset.receiver || "待指定接收人或部门"
                }}</span>
              </div>
              <div class="asset-quantity">
                <span class="asset-mobile-label">数量：</span
                >{{ asset.quantity }}
              </div>
              <div class="asset-result">
                <el-tag :type="assetTagType(asset.status)" effect="light">{{
                  asset.status
                }}</el-tag>
                <span
                  v-if="asset.remark && asset.statusCode === 'rejected'"
                  class="asset-rejection"
                  >拒收原因：{{ asset.remark }}</span
                >
                <details
                  v-else-if="asset.remark"
                  :key="`${asset.id}-${asset.statusCode}`"
                  class="asset-rejection-history"
                >
                  <summary>查看拒收记录</summary>
                  <p>历史拒收原因：{{ asset.remark }}</p>
                </details>
                <div
                  v-if="
                    asset.asset_handover_status_code === 'awaiting_receipt' &&
                    asset.canReceive &&
                    asset.statusCode === 'pending'
                  "
                  class="asset-receipt-actions"
                >
                  <el-button
                    data-action="success"
                    link
                    type="success"
                    :disabled="assetBusy"
                    @click="receiveAsset(asset)"
                    >接收</el-button
                  >
                  <el-button
                    data-action="warning"
                    link
                    type="danger"
                    :disabled="assetBusy"
                    @click="rejectAsset(asset)"
                    >拒收</el-button
                  >
                </div>
              </div>
            </li>
          </ul>
        </section>
        <el-empty
          v-if="!assetHandovers.length && !assetBusy"
          description="暂无待交接资产，请先核对名下资产"
          :image-size="64"
        />
        <template v-if="record.legacy_assets.length">
          <h3>历史手工资产记录</h3>
          <el-alert
            type="warning"
            :closable="false"
            title="原记录保留供核对。未办结记录须人工匹配台账；未入账资产请先在资产台账登记并确认。"
          />
          <ReListTable
            list-compact
            list-key="process-2"
            list-local
            :list-refresh="loadRecord"
            :data="record.legacy_assets"
            row-key="id"
            border
          >
            <el-table-column
              prop="asset_no"
              label="原资产编号"
            /><el-table-column prop="name" label="原资产名称" />
            <el-table-column
              prop="quantity"
              label="数量"
              width="80"
            /><el-table-column prop="status" label="原登记状态" />
            <el-table-column prop="excluded_at" label="核对结果"
              ><template #default="{ row }">{{
                row.excluded_at
                  ? "已核实误登记"
                  : row.asset_handover_line_id
                    ? "已匹配台账交接"
                    : ["received", "returned"].includes(row.status_code)
                      ? "历史办结记录"
                      : "待匹配台账"
              }}</template></el-table-column
            >
            <el-table-column prop="exclusion_reason" label="核实说明" />
            <el-table-column
              v-if="editable && record.can_confirm_no_assets"
              label="操作"
              width="140"
            >
              <template #default="{ row }">
                <el-button
                  data-action="warning"
                  v-if="
                    !row.excluded_at &&
                    !row.asset_handover_line_id &&
                    !['received', 'returned'].includes(row.status_code)
                  "
                  link
                  type="warning"
                  :loading="assetBusy"
                  @click="excludeLegacyAsset(row)"
                  >核实误登记</el-button
                >
              </template>
            </el-table-column>
          </ReListTable>
        </template>
      </el-card>
      <el-dialog
        v-model="matchingVisible"
        title="匹配历史资产台账"
        width="760px"
        append-to-body
      >
        <el-alert
          type="info"
          :closable="false"
          title="选择当前由离职教师保管的台账，数量须与原记录一致。缺少台账时请先补录并确认登记。"
        />
        <ReListTable
          list-key="process-3"
          :list-controls="false"
          :list-refresh="loadRecord"
          :data="unresolvedLegacy"
          row-key="id"
        >
          <el-table-column
            prop="asset_no"
            label="原编号"
            width="130"
          /><el-table-column
            prop="name"
            label="原名称"
            width="140"
          /><el-table-column prop="quantity" label="数量" width="70" />
          <el-table-column label="对应台账"
            ><template #default="{ row }"
              ><el-select
                v-model="legacyMatches[row.id]"
                filterable
                style="width: 100%"
                ><el-option
                  v-for="item in assetOptions"
                  :key="item.asset_id"
                  :value="item.asset_id"
                  :label="`${item.asset_no || '批量资产'} · ${item.name} · 数量 ${item.quantity}`"
                  :disabled="
                    item.registration_status_code !== 'confirmed'
                  " /></el-select></template
          ></el-table-column>
        </ReListTable>
        <template #footer
          ><el-button data-action="neutral" @click="matchingVisible = false">取消</el-button
          ><el-button
            data-action="primary"
            type="primary"
            :loading="assetBusy"
            @click="reconcileAssets"
            >确认匹配并生成交接清单</el-button
          ></template
        >
      </el-dialog>
      <el-dialog
        v-model="receiverVisible"
        :title="receiverAction"
        width="500px"
        append-to-body
      >
        <p v-if="record.receiverUuid">
          资产草稿中原接任人的转交项将同步调整。已有接收记录时不能直接变更。
        </p>
        <p v-else>选择负责接收业务数据和转交资产的教师。</p>
        <el-select v-model="selectedReceiver" filterable style="width: 100%"
          ><el-option
            v-for="item in receiverOptions"
            :key="item.id"
            :value="item.id"
            :label="`${item.name} · ${item.department}`"
        /></el-select>
        <template #footer
          ><el-button data-action="neutral" @click="receiverVisible = false">取消</el-button
          ><el-button
            data-action="primary"
            type="primary"
            :loading="assetBusy"
            @click="changeReceiver"
            >保存变更</el-button
          ></template
        >
      </el-dialog>

      <el-card shadow="never" class="receipt-card">
        <div class="receipt-content">
          <div
            class="receipt-icon"
            :class="{ done: record.status === '已完成' }"
          >
            <IconifyIconOnline
              :icon="
                record.status === '已完成'
                  ? 'ep:circle-check-filled'
                  : 'ep:user-filled'
              "
            />
          </div>
          <div class="receipt-copy">
            <h2>{{ receiptTitle }}</h2>
            <p v-if="record.status === '待接收'">
              {{ record.receiverName }}需确认接收
              {{ waitingDataCount }} 类数据和
              {{ waitingTeacherAssetCount }} 项转交资产；后勤科需确认
              {{ waitingLogisticsAssetCount }} 项退回资产。
            </p>
            <p v-else-if="record.status === '已完成'">
              数据与转交资产均已确认接收，退回后勤的资产已确认接收。
            </p>
            <p v-else>
              {{
                pendingHint
              }}手续与数据登记完成、资产清单核对后，点击"提交交接"进入接收确认环节。
            </p>
          </div>
          <div class="receipt-actions">
            <template v-if="record.status === '待接收'">
              <el-button data-action="warning" v-if="record.canManage" @click="withdrawSubmit">
                撤回提交
              </el-button>
              <el-button
                data-action="success"
                v-if="record.canReceive && waitingDataCount > 0"
                type="success"
                size="large"
                @click="confirmReceipt"
              >
                {{ assetHandovers.length ? "确认数据接收" : "确认全部接收" }}
              </el-button>
              <el-tag v-else type="warning" size="large">
                {{
                  record.canReceive
                    ? "待资产逐项接收"
                    : `等待${record.receiverName}确认接收`
                }}
              </el-tag>
            </template>
            <el-tag
              v-else-if="record.status === '已完成'"
              type="success"
              size="large"
            >
              已完成
            </el-tag>
            <el-button
              data-action="primary"
              v-else-if="record.canManage"
              type="primary"
              size="large"
              :disabled="!allSectionsDone"
              @click="submitForReceipt"
            >
              提交交接
            </el-button>
          </div>
        </div>
      </el-card>
    </template>

    <el-result
      v-else
      icon="warning"
      title="交接单不存在"
      sub-title="该交接单可能已被删除或无权查看"
    >
      <template #extra>
        <el-button data-action="neutral" type="primary" @click="goBack">返回离职交接列表</el-button>
      </template>
    </el-result>
  </main>
</template>

<style scoped>
.asset-guide,
.asset-loading {
  margin: 0 0 14px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.asset-loading {
  color: var(--el-color-primary);
}
.asset-group {
  container-type: inline-size;
  margin-top: 14px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  overflow: hidden;
}
.asset-group-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  background: var(--el-fill-color-light);
}
.asset-group-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.asset-document-no {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
  cursor: help;
}
.asset-grid-heading,
.asset-row {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1.25fr) 60px minmax(
      100px,
      0.8fr
    );
  gap: 18px;
  padding: 14px 16px;
  align-items: start;
}
.asset-grid-heading {
  padding-top: 10px;
  padding-bottom: 10px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.asset-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.asset-row + .asset-row {
  border-top: 1px solid var(--el-border-color-lighter);
}
.asset-information,
.asset-destination,
.asset-result {
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
  overflow-wrap: anywhere;
}
.asset-name {
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.asset-mode {
  display: inline-block;
  margin-left: 6px;
  font-size: 11px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}
.asset-code,
.asset-specification {
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
  word-break: normal;
}
.asset-code {
  font-variant-numeric: tabular-nums;
}
.asset-quantity {
  font-variant-numeric: tabular-nums;
}
.asset-rejection {
  font-size: 12px;
  color: var(--el-color-danger);
}
.asset-rejection-history {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
}
.asset-rejection-history summary {
  cursor: pointer;
}
.asset-rejection-history p {
  margin: 6px 0 0;
  white-space: pre-wrap;
}
.asset-mobile-label {
  display: none;
}
.asset-receipt-actions {
  display: flex;
  gap: 8px;
}
.asset-receipt-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
@container (max-width: 600px) {
  .asset-grid-heading {
    display: none;
  }
  .asset-row {
    grid-template-columns: minmax(0, 1fr) minmax(100px, 0.65fr);
    gap: 12px;
  }
  .asset-mobile-label {
    display: inline;
  }
  .asset-destination {
    font-size: 13px;
  }
}

.process-page {
  display: grid;
  gap: 16px;
  padding: 18px;
}

.process-header {
  display: flex;
  gap: 15px;
  align-items: center;
  padding: 20px 24px;
  background: linear-gradient(120deg, #f3f8ff 0%, #fff 72%);
  border: 1px solid #dfeaf9;
  border-radius: 14px;
}

.header-title {
  min-width: 0;
}

.title-line {
  display: flex;
  gap: 10px;
  align-items: center;
}

.title-line h1,
.header-title p {
  margin: 0;
}

.title-line h1 {
  font-size: 21px;
}

.header-title p {
  margin-top: 5px;
  color: var(--el-text-color-secondary);
}

.header-side {
  display: grid;
  gap: 4px;
  margin-left: auto;
  text-align: right;
}

.header-side span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.header-side strong {
  font-size: 17px;
}

.workflow-card :deep(.el-card__body) {
  padding: 24px 30px 20px;
}

.card-header {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
}

.card-header h2,
.card-header p {
  margin: 0;
}

.card-header h2 {
  font-size: 17px;
}

.card-header p {
  margin-top: 4px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.header-actions {
  display: flex;
  gap: 10px;
  align-items: center;
}

.muted {
  color: var(--el-text-color-secondary);
}

.quantity-input {
  width: 55px !important;
}

.remark-cell {
  display: flex;
  gap: 8px;
  align-items: center;
}

.process-skeleton {
  padding: 24px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 14px;
}

.receipt-actions {
  display: flex;
  flex: 0 0 auto;
  gap: 10px;
  align-items: center;
}

.receipt-card {
  border-color: #d8e8dd;
}

.receipt-content {
  display: flex;
  gap: 16px;
  align-items: center;
  padding: 4px 2px;
}

.receipt-icon {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  width: 50px;
  height: 50px;
  font-size: 25px;
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
  border-radius: 50%;
}

.receipt-icon.done {
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
}

.receipt-copy {
  flex: 1;
}

.receipt-copy h2,
.receipt-copy p {
  margin: 0;
}

.receipt-copy h2 {
  font-size: 17px;
}

.receipt-copy p {
  margin-top: 5px;
  color: var(--el-text-color-secondary);
}

@media (width <= 900px) {
  .header-side {
    display: none;
  }

  .card-header,
  .receipt-content {
    align-items: flex-start;
  }

  .card-header,
  .receipt-content,
  .header-actions,
  .receipt-actions {
    flex-wrap: wrap;
  }
}
</style>
