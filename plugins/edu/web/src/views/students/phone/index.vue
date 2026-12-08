<template>
  <ReListPresentation>
  <div class="daily-page phone-page list-page list-presentation-container">
    <PureTableBar
      title="手机收发"
      :columns="columns"
      table-key="student-phone-handover"
      @refresh="refresh"
    >
      <template #buttons>
        <el-button type="primary" @click="openClassDialog(false)">班级二维码</el-button>
        <el-button v-if="hasPerms('system_setting:update')" @click="openClassDialog(true)">时间窗口配置</el-button>
      </template>
      <template v-slot="{ size, dynamicColumns }">
        <el-form :inline="true" :model="query" class="search-form list-filters">
          <el-form-item label="关键字">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入批次 / 班级 / 班主任"
              class="w-50!"
              @keyup.enter="onSearch"
            />
          </el-form-item>
          <el-form-item label="班级">
            <el-select
              v-model="query.class_id"
              clearable
              placeholder="请选择班级"
              class="w-45!"
            >
              <el-option
                v-for="item in classOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="日期">
            <el-date-picker
              v-model="query.date"
              value-format="YYYY-MM-DD"
              placeholder="请选择日期"
              class="w-40!"
            />
          </el-form-item>
          <el-form-item label="时段">
            <el-select
              v-model="query.session"
              clearable
              placeholder="请选择收缴时段"
              class="w-32!"
            >
              <el-option
                v-for="item in sessionOptions"
                :key="item.value"
                :label="`${item.label}`"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="状态">
            <el-select
              v-model="query.status"
              clearable
              placeholder="请选择状态"
              class="w-32!"
            >
              <el-option
                v-for="item in statusOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button data-list-query="search" type="primary" @click="onSearch"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetQuery"
              >重置</el-button
            >
          </el-form-item>
        </el-form>

        <ReListTable
          list-key="index-0"
          engine="pure"
          :list-refresh="refresh"
          stripe
          adaptive
          align-whole="center"
          row-key="id"
          showOverflowTooltip
          :size="size"
          :data="rows"
          :loading="loading"
          :columns="dynamicColumns"
          :pagination="pagination"
          :paginationSmall="size === 'small'"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)',
          }"
          @page-size-change="onPageSizeChange"
          @page-current-change="onPageCurrentChange"
        >
          <template #session="{ row }">
            {{ sessionLabel(row.session) }}
          </template>
          <template #progress="{ row }">
            {{ row.is_empty ? "0 人" : progressText(row) }}
          </template>
          <template #pending="{ row }">
            <el-tag v-if="row.pending_count" type="danger" effect="plain">
              {{ row.pending_count }} 人
            </el-tag>
            <span v-else class="muted">{{ row.is_empty ? "—" : "齐" }}</span>
          </template>
          <template #status="{ row }">
            <el-tag
              :type="row.status === 'active' ? 'primary' : 'info'"
              effect="plain"
            >
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
          <template #operation="{ row }">
            <el-button v-if="!row.is_empty && can('detail')" link type="primary" @click="openDetail(row)">详情</el-button>
            <span v-else-if="row.is_empty" class="muted">暂无扫码</span>
          </template>
        </ReListTable>
      </template>
    </PureTableBar>

    <el-dialog v-model="classDialog" :title="configMode ? '时间窗口配置' : '班级二维码'" width="480px" destroy-on-close>
      <el-form label-width="84px" v-loading="codeLoading">
        <el-form-item label="班级">
          <el-select v-model="selectedClass" filterable class="w-full" :disabled="saving" @change="loadCode">
            <el-option v-for="item in classOptions" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <template v-if="classCode">
          <template v-if="configMode">
            <p class="form-hint">所选班级所属学校共用此配置。每个窗口固定开放 30 分钟，按北京时间计算。</p>
            <el-form-item v-for="slot in sessionOptions" :key="slot.value" :label="slot.label">
              <el-time-picker v-model="windows[slot.value]" format="HH:mm" value-format="HH:mm" :clearable="false" :disabled="saving" />
              <span class="muted">至 {{ endTime(windows[slot.value]) }}</span>
            </el-form-item>
          </template>
          <div v-else class="qr-box">
            <strong>{{ classCode.class_name }}</strong>
            <ReQrcode :text="classCode.token" :width="220" />
            <span class="muted">学生在小程序「手机上交」内扫码。三个时段共用同一个码。</span>
            <span v-for="slot in sessionOptions" :key="slot.value" class="muted">
              {{ slot.label }} {{ windows[slot.value] }}–{{ endTime(windows[slot.value]) }}
            </span>
          </div>
        </template>
      </el-form>
      <template v-if="configMode" #footer>
        <el-button :disabled="saving" @click="classDialog = false">取消</el-button>
        <el-button type="primary" :disabled="!classCode || codeLoading" :loading="saving" @click="saveWindows">保存</el-button>
      </template>
    </el-dialog>
    <el-drawer v-model="detailVisible" title="手机收发明细" size="760px">
      <template v-if="current">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="批次">{{
            current.batch_no
          }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag
              :type="current.status === 'active' ? 'primary' : 'info'"
              effect="plain"
            >
              {{ statusLabel(current.status) }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="班级">{{
            current.class_name
          }}</el-descriptions-item>
          <el-descriptions-item label="时段"
            >{{ sessionLabel(current.session) }}
          </el-descriptions-item>
          <el-descriptions-item label="进度">{{
            progressText(current)
          }}</el-descriptions-item>
          <el-descriptions-item label="班主任">{{
            current.teacher
          }}</el-descriptions-item>
          <el-descriptions-item label="备注">{{
            current.remark || "—"
          }}</el-descriptions-item>
        </el-descriptions>

        <div class="section-head">未交名单</div>
        <ReListTable
          list-key="index-1"
          :list-controls="false"
          :data="pendingStudents(current)"
          size="small"
          stripe
          empty-text="已全部确认"
        >
          <el-table-column prop="student_name" label="学生" width="100" />
          <el-table-column prop="student_no" label="学号" />
        </ReListTable>

        <div class="section-head">
          <span>已收记录</span>
        </div>
        <ReListTable
          list-key="index-2"
          :list-controls="false"
          :list-refresh="refresh"
          :data="current.scans"
          size="small"
          stripe
          empty-text="暂无收取记录"
        >
          <el-table-column prop="student_name" label="学生" width="100" />
          <el-table-column
            prop="collected_at"
            label="收取时间"
            min-width="150"
          />
          <el-table-column prop="source" label="方式" width="90">
            <template #default="{ row }">
              {{ row.source === "manual" ? "补录" : "扫码" }}
            </template>
          </el-table-column>
        </ReListTable>
      </template>
    </el-drawer>


  </div>

  </ReListPresentation>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { useDutyReviewSource } from "@plugins/edu/web/src/utils/dutyReviewSource";

import { PureTableBar } from "@/components/RePureTableBar/index";
import ReQrcode from "@/components/ReQrcode/index";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http/index";
import { hasPerms } from "@/utils/auth";
import {
  phoneOptions,
  listPhoneBatches,
  getPhoneBatch,
  getPhoneClassCode,
  updatePhoneWindows,
  type PhoneClassCode,
  type PhoneWindows,
  sessionLabel,
  sessionOptions,
  statusLabel,
  statusOptions,
  pendingStudents,
  progressText,
  type PhoneBatch,
  type PhoneClass,
  type PhoneSession,
  type PhoneBatchStatus
} from "@plugins/edu/web/src/api/eduStudentPhone";

defineOptions({ name: "StuPhoneHandover" });
const can = (action: string) => hasPerms(`phone:${action}`);
const rows = ref<PhoneBatch[]>([]);
const classOptions = ref<PhoneClass[]>([]);
const loading = ref(false),
  saving = ref(false);
const classDialog = ref(false);
const detailVisible = ref(false);
const configMode = ref(false);
const codeLoading = ref(false);
const selectedClass = ref("");
const classCode = ref<PhoneClassCode | null>(null);
const windows = reactive<PhoneWindows>({ morning: "", noon: "", evening: "" });
let codeRequest = 0;
const current = ref<PhoneBatch | null>(null);
const query = reactive({
  keyword: "",
  class_id: "",
  date: "",
  session: "" as "" | PhoneSession,
  status: "" as "" | PhoneBatchStatus
});
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});
const columns: TableColumnList = [
  { prop: "batch_no", label: "批次", minWidth: 190 },
  { prop: "date", label: "日期", width: 120 },
  { prop: "class_name", label: "班级", minWidth: 160 },
  { label: "时段", width: 90, slot: "session" },
  { label: "已收 / 应收", width: 100, slot: "progress" },
  { label: "未交", width: 80, slot: "pending" },
  { prop: "teacher", label: "班主任", minWidth: 110 },
  { label: "状态", width: 90, slot: "status" },
  { label: "操作", width: 200, fixed: "right", slot: "operation" }
];
async function searchClasses(keyword = "") {
  classOptions.value = (await phoneOptions(keyword)).data;
}
async function refresh() {
  loading.value = true;
  try {
    const { data } = await listPhoneBatches({
      ...query,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    rows.value = data.items;
    pagination.total = data.total;
    if (current.value && detailVisible.value)
      current.value = (await getPhoneBatch(current.value.id)).data;
  } catch (error) {
    message(getHttpErrorMessage(error, "查询手机批次失败"), { type: "error" });
  } finally {
    loading.value = false;
  }
}
function onSearch() {
  pagination.currentPage = 1;
  refresh();
}
function resetQuery() {
  Object.assign(query, {
    keyword: "",
    class_id: "",
    date: "",
    session: "",
    status: ""
  });
  onSearch();
}
function onPageSizeChange(value: number) {
  pagination.pageSize = value;
  onSearch();
}
function onPageCurrentChange(value: number) {
  pagination.currentPage = value;
  refresh();
}
function openClassDialog(config: boolean) {
  configMode.value = config;
  selectedClass.value = query.class_id || (classOptions.value.length === 1 ? classOptions.value[0].value : "");
  classDialog.value = true;
  void loadCode();
}
async function loadCode() {
  const request = ++codeRequest;
  classCode.value = null;
  codeLoading.value = !!selectedClass.value;
  if (!selectedClass.value) return;
  try {
    const { data } = await getPhoneClassCode(selectedClass.value);
    if (request !== codeRequest) return;
    classCode.value = data;
    for (const slot of sessionOptions) windows[slot.value] = data.windows[slot.value].slice(0, 5);
  } catch (error) {
    if (request === codeRequest) message(getHttpErrorMessage(error, "读取班级配置失败"), { type: "error" });
  } finally {
    if (request === codeRequest) codeLoading.value = false;
  }
}
function endTime(value: string) {
  if (!value) return "—";
  const [hours = 0, minutes = 0] = value.split(":").map(Number);
  const end = hours * 60 + minutes + 30;
  return Number.isFinite(end) ? `${String(Math.floor(end / 60)).padStart(2, "0")}:${String(end % 60).padStart(2, "0")}` : "—";
}
async function saveWindows() {
  const starts = sessionOptions.map(({ value }) => {
    const [hours = NaN, minutes = NaN] = windows[value].split(":").map(Number);
    return hours * 60 + minutes;
  });
  if (starts.some((start, index) => !Number.isFinite(start) || start > 23 * 60 + 30
    || (index > 0 && start - (starts[index - 1] ?? 0) < 30))) {
    message("请按早、中、晚设置开始时间，每段间隔至少 30 分钟，且不能跨日。", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    await updatePhoneWindows(selectedClass.value, { ...windows });
    classDialog.value = false;
    message("时间窗口已保存", { type: "success" });
    await refresh();
  } catch (error) {
    message(getHttpErrorMessage(error, "保存时间窗口失败"), { type: "error" });
  } finally {
    saving.value = false;
  }
}
async function openDetail(row: PhoneBatch) {
  current.value = (await getPhoneBatch(row.id)).data;
  detailVisible.value = true;
}
useDutyReviewSource(params => {
  Object.assign(query, { class_id: params.class_id || "", date: params.date || "", keyword: "", session: "", status: "" });
  pagination.currentPage = 1;


}, refresh);
onMounted(async () => {
  await Promise.all([searchClasses(), refresh()]);

});
</script>

<style scoped>
.daily-page {
  padding: 18px;
}

.search-form {
  margin-bottom: 4px;
}

.w-full {
  width: 100%;
}

.muted {
  margin-left: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.form-hint {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

.qr-box {
  display: flex;
  flex-direction: column;
  gap: 12px;
  align-items: center;
  text-align: center;
}

.qr-meta {
  font-weight: 600;
}

.qr-token {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 18px 0 8px;
  font-weight: 600;
}
</style>
