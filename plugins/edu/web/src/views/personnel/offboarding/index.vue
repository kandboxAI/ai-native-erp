<script setup lang="ts">
import { getHttpErrorMessage } from "@/utils/http/index";
import { computed, onActivated, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import OffboardingApplicationDialog from "./OffboardingApplicationDialog.vue";
import {
  createOffboarding,
  deleteOffboarding,
  getOffboardingOptions,
  loadOffboardings,
  progressOf,
  type OffboardingRecord,
  type OffboardingStatus,
  type TeacherOption
} from "@plugins/edu/web/src/api/eduOffboarding";

defineOptions({ name: "PersonnelOffboardingList" });

const router = useRouter();
const rows = ref<OffboardingRecord[]>([]);
const drawerVisible = ref(false);
const applicationVisible = ref(false);
const keyword = ref("");
const status = ref<OffboardingStatus | "">("");
const teacherOptions = ref<TeacherOption[]>([]);
const receiverOptions = ref<TeacherOption[]>([]);
const canManage = ref(false);
const canApply = ref(false);
const deletingId = ref("");

const form = reactive({
  teacherId: "",
  department: "",
  leaveDate: "",
  receiverId: ""
});

const statusOptions: OffboardingStatus[] = [
  "待交接",
  "交接中",
  "待接收",
  "已完成"
];

const filteredRows = computed(() => {
  const query = keyword.value.trim().toLowerCase();
  return rows.value.filter(row => {
    const matchesKeyword =
      !query ||
      [
        row.offboardingNo,
        row.id,
        row.teacherName,
        row.department,
        row.receiverName
      ]
        .join(" ")
        .toLowerCase()
        .includes(query);
    return matchesKeyword && (!status.value || row.status === status.value);
  });
});

const summary = computed(() => ({
  total: rows.value.length,
  pending: rows.value.filter(item => item.status === "待交接").length,
  processing: rows.value.filter(item => item.status === "交接中").length,
  receiving: rows.value.filter(item => item.status === "待接收").length,
  completed: rows.value.filter(item => item.status === "已完成").length
}));

function defaultLeaveDate() {
  const date = new Date();
  date.setDate(date.getDate() + 30);
  return date.toISOString().slice(0, 10);
}

async function removeRecord(value: unknown) {
  const row = value as OffboardingRecord;
  if (!row.can_delete || deletingId.value) return;
  try {
    await ElMessageBox.confirm(
      `确认删除离职交接单“${row.offboardingNo}”（${row.teacherName}）？删除后将从列表移除，系统保留原始记录及删除人、删除时间。若只是补登记了资产，可保留此单并在办理页点击“核对名下资产”。`,
      "删除离职交接单",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning",
        confirmButtonText: "确认删除",
        cancelButtonText: "取消"
      }
    );
  } catch {
    return;
  }
  if (deletingId.value) return;
  deletingId.value = row.id;
  try {
    await deleteOffboarding(row.id);
    message("离职交接单已删除", { type: "success" });
    await refreshRows();
  } catch (error) {
    message(getHttpErrorMessage(error, "删除失败，请刷新后核对单据状态"), {
      type: "error"
    });
    await refreshRows();
  } finally {
    deletingId.value = "";
  }
}

async function refreshRows() {
  try {
    rows.value = await loadOffboardings();
  } catch (error) {
    message(getHttpErrorMessage(error, "加载离职交接列表失败"), {
      type: "error"
    });
  }
}

async function loadOptions() {
  try {
    const data = await getOffboardingOptions();
    teacherOptions.value = data.teachers;
    receiverOptions.value = data.teachers;
    canManage.value = data.canManage;
    canApply.value = data.canApply;
  } catch (error) {
    message(getHttpErrorMessage(error, "加载教师选项失败"), { type: "error" });
  }
}

function resetQuery() {
  keyword.value = "";
  status.value = "";
}

function openCreate() {
  Object.assign(form, {
    teacherId: "",
    department: "",
    leaveDate: defaultLeaveDate(),
    receiverId: ""
  });
  drawerVisible.value = true;
}

function openPrimaryAction() {
  if (canManage.value) openCreate();
  else if (canApply.value) applicationVisible.value = true;
}

function onTeacherChange(teacherId: string) {
  form.department =
    teacherOptions.value.find(item => item.id === teacherId)?.department || "";
}

async function submitCreate() {
  if (!form.teacherId || !form.leaveDate || !form.receiverId) {
    message("请完整填写离职教师、离职日期和接任教师", { type: "warning" });
    return;
  }
  const duplicated = rows.value.some(
    item => item.teacherId === form.teacherId && item.status !== "已完成"
  );
  if (duplicated) {
    message("该教师已有未完成的离职交接单", { type: "warning" });
    return;
  }
  try {
    const record = await createOffboarding(form);
    drawerVisible.value = false;
    await refreshRows();
    message("离职交接单已创建，请继续办理交接", { type: "success" });
    router.push(`/education/offboarding/${record.id}`);
  } catch (error) {
    message(getHttpErrorMessage(error, "创建离职交接单失败"), {
      type: "error"
    });
  }
}

function recordProgress(row: unknown) {
  return progressOf(row as OffboardingRecord);
}

function openRecord(row: unknown) {
  const record = row as OffboardingRecord;
  router.push(`/education/offboarding/${record.id}`);
}

function statusTagType(value: OffboardingStatus) {
  if (value === "已完成") return "success";
  if (value === "待接收") return "warning";
  if (value === "交接中") return "primary";
  return "info";
}

onActivated(() => {
  refreshRows();
  loadOptions();
});
refreshRows();
loadOptions();
function searchList() {
  return refreshRows();
}

function resetList() {
  resetQuery();
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <main class="offboarding-list-page list-page list-presentation-container">
    <section class="list-section">
      <ReListHeading data-list-key="index-0">
        <template #title>离职交接</template>
        <template #default>
          <section>
            <div class="list-heading-metrics">
              <div>
                <strong>{{ summary.total }}</strong>
                <span>全部交接单</span>
              </div>
              <div>
                <strong>{{ summary.processing + summary.receiving }}</strong>
                <span>办理中</span>
              </div>
              <div>
                <strong>{{ summary.completed }}</strong>
                <span>已完成</span>
              </div>
            </div>
          </section>
        </template>
      </ReListHeading>
      <section class="list-query-panel">
        <div class="toolbar list-filters">
          <el-input
            v-model="keyword"
            clearable
            placeholder="请输入单号、教师、部门或接任教师"
            class="keyword-input"
          >
            <template #prefix>
              <IconifyIconOnline icon="ep:search" />
            </template>
          </el-input>
          <el-select
            v-model="status"
            clearable
            placeholder="请选择总体状态"
            class="status-select"
          >
            <el-option
              v-for="item in statusOptions"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>

          <div class="toolbar-spacer" />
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
          :list-refresh="refreshRows"
          :data="filteredRows"
          stripe
          row-key="id"
          class="mt-4"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)',
          }"
        >
          <el-table-column
            prop="offboardingNo"
            label="交接单号"
            min-width="165"
          />
          <el-table-column prop="teacherName" label="离职教师" width="100" />
          <el-table-column
            prop="department"
            label="所属部门"
            min-width="130"
            show-overflow-tooltip
          />
          <el-table-column prop="leaveDate" label="离职日期" width="115" />
          <el-table-column prop="receiverName" label="接任教师" width="100" />
          <el-table-column label="手续进度" width="106" align="center">
            <template #default="{ row }">
              <span class="progress-text">
                {{ recordProgress(row).procedures }}/{{
                  recordProgress(row).procedureTotal
                }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="数据进度" width="106" align="center">
            <template #default="{ row }">
              <span class="progress-text">
                {{ recordProgress(row).data }}/{{ recordProgress(row).dataTotal }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="资产进度" width="106" align="center">
            <template #default="{ row }">
              <span class="progress-text">
                {{ recordProgress(row).assets }}/{{
                  recordProgress(row).assetTotal
                }}
              </span>
            </template>
          </el-table-column>
          <el-table-column
            prop="status"
            label="总体状态"
            width="105"
            align="center"
          >
            <template #default="{ row }">
              <el-tag :type="statusTagType(row.status)" effect="light">
                {{ row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="createdAt" label="创建时间" width="150" />
          <el-table-column label="操作" width="175" fixed="right" align="center">
            <template #default="{ row }">
              <el-button data-action="primary" link type="primary" @click="openRecord(row)">
                {{ row.status === "已完成" || (!row.canManage && !row.canReceive) ? "查看" : "继续办理" }}
              </el-button>
              <el-tooltip
                v-if="row.canManage"
                :disabled="row.can_delete"
                :content="row.delete_block_reason || '当前交接单不可删除'"
              >
                <el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  :disabled="!row.can_delete || Boolean(deletingId)"
                  :loading="deletingId === row.id"
                  @click="removeRecord(row)"
                  >删除</el-button
                >
              </el-tooltip>
            </template>
          </el-table-column>
          <template #empty>
            <el-empty description="暂无符合条件的离职交接单" />
          </template>

          <template #list-actions
            ><el-button data-action="neutral" @click="resetQuery">重置查询</el-button>

            <el-button
              v-if="canManage || canApply"
              data-list-action="create"
              type="primary"
              @click="openPrimaryAction"
            >
              <IconifyIconOnline icon="ep:plus" class="mr-1" />
              {{ canManage ? "新建离职交接" : "发起离职申请" }}
            </el-button></template
          >
        </ReListTable>
      </section>
    </section>

    <OffboardingApplicationDialog v-if="applicationVisible" v-model="applicationVisible" @submitted="refreshRows" />

    <el-drawer
      v-model="drawerVisible"
      title="新建离职交接"
      size="520px"
      destroy-on-close
    >
      <div class="drawer-tip">
        创建交接单后，系统将自动生成固定离职手续、待移交业务数据和资产清单。
      </div>
      <el-form :model="form" label-width="96px" class="create-form">
        <el-form-item label="离职教师" required>
          <el-select
            v-model="form.teacherId"
            filterable
            placeholder="请选择离职教师"
            class="w-full"
            @change="onTeacherChange"
          >
            <el-option
              v-for="item in teacherOptions"
              :key="item.id"
              :label="`${item.name}（${item.id}）`"
              :value="item.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="所属部门">
          <el-input v-model="form.department" disabled placeholder="自动带出" />
        </el-form-item>
        <el-form-item label="离职日期" required>
          <el-date-picker
            v-model="form.leaveDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="请选择离职日期"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="接任教师" required>
          <el-select
            v-model="form.receiverId"
            filterable
            placeholder="请选择统一接任教师"
            class="w-full"
          >
            <el-option
              v-for="item in receiverOptions"
              :key="item.id"
              :label="`${item.name}（${item.department}）`"
              :value="item.id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="drawerVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" @click="submitCreate">创建并办理</el-button>
      </template>
    </el-drawer>
  </main>

  </ReListPresentation>
</template>

<style scoped>
.offboarding-list-page {
  display: grid;
  gap: 16px;
  padding: 18px;
}

.page-hero {
  display: flex;
  gap: 16px;
  align-items: center;
  padding: 22px 26px;
  background: linear-gradient(120deg, #f3f8ff 0%, #fff 72%);
  border: 1px solid #dfeaf9;
  border-radius: 14px;
}

.hero-icon {
  display: grid;
  place-items: center;
  width: 52px;
  height: 52px;
  font-size: 27px;
  color: #2d68b2;
  background: #e4effd;
  border-radius: 14px;
}

.hero-copy h1,
.hero-copy p {
  margin: 0;
}

.hero-copy h1 {
  font-size: 21px;
}

.hero-copy p {
  margin-top: 5px;
  color: var(--el-text-color-secondary);
}

.hero-summary {
  display: flex;
  gap: 24px;
  margin-left: auto;
}

.summary-item {
  display: grid;
  min-width: 82px;
  text-align: center;
}

.summary-item strong {
  font-size: 26px;
  line-height: 1.1;
  color: var(--el-color-primary);
}

.summary-item span {
  margin-top: 5px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.summary-item.warning strong {
  color: var(--el-color-warning);
}

.summary-item.success strong {
  color: var(--el-color-success);
}

.table-card {
  min-width: 0;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.keyword-input {
  width: 300px;
}

.status-select {
  width: 140px;
}

.toolbar-spacer {
  flex: 1;
}

.progress-text {
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-regular);
}

.drawer-tip {
  padding: 12px 14px;
  margin-bottom: 24px;
  font-size: 13px;
  line-height: 1.7;
  color: #4f647d;
  background: #f3f7fc;
  border-radius: 8px;
}

.create-form {
  padding-right: 16px;
}

@media (width <= 900px) {
  .page-hero {
    align-items: flex-start;
  }

  .hero-summary {
    display: none;
  }

  .toolbar-spacer {
    display: none;
  }
}
</style>
