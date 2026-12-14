<script setup lang="ts">
import { useMenuView } from "@/utils/menuView";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox, type UploadUserFile } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import { formatDateTime } from "@/utils/datetime";
import { uploadFile, getFileUrl, discardFile } from "@/api/systemFile";
import {
  deleteCheckBatch,
  checkOptions,
  checkBatches,
  generateCheck,
  checkBatch,
  checkItems,
  rectificationTasks,
  createRectification,
  rectification,
  actRectification,
  type CheckItem,
  type CheckRow,
  type CheckOptions,
} from "@plugins/edu/web/src/api/eduTeachingCheck";

defineOptions({ name: "EduTeachingChecks" });
const router = useRouter();
const prefix = "education:teaching-check:";
const canStats = hasPerms(prefix + "stats");
const canManage = hasPerms(prefix + "manage");
const tab = useMenuView(canStats ? "statistics" : "tasks", ["statistics","tasks"]);
const options = ref<CheckOptions>({
  org_id: "",
  organizations: [],
  users: [],
  reviewer_ids: [],
  owner_ids: [],
  sources: [],
});
const org = ref("");
const yesterday = () => {
  const d = new Date();
  d.setDate(d.getDate() - 1);
  return d.toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
};
const period = ref("week"),
  day = ref(yesterday());
const generateVisible = ref(false);
const generationOrg = ref("");
const filterMonth = ref("");
const filterPeriod = ref("");
const generationRange = computed(() => {
  if (!day.value) return "";
  const start = new Date(`${day.value}T00:00:00Z`);
  if (Number.isNaN(start.getTime())) return "";
  if (period.value === "month") start.setUTCDate(1);
  else start.setUTCDate(start.getUTCDate() - (start.getUTCDay() + 6) % 7);
  const end = new Date(start);
  if (period.value === "month") end.setUTCMonth(end.getUTCMonth() + 1, 0);
  else end.setUTCDate(end.getUTCDate() + 6);
  return `${start.toISOString().slice(0, 10)} — ${end.toISOString().slice(0, 10)}`;
});
function openGenerate() {
  generationOrg.value = org.value;
  error.value = "";
  generateVisible.value = true;
}
function searchBatches() {
  batchPage.value = 1;
  return load();
}
function resetBatchFilters() {
  filterMonth.value = filterPeriod.value = "";
  return searchBatches();
}
const loading = ref(false),
  generating = ref(false),
  saving = ref(false),
  error = ref("");
const batches = ref<CheckRow[]>([]),
  batchTotal = ref(0),
  batchPage = ref(1),
  selected = ref("");
const batch = ref<CheckRow>(),
  tasks = ref<CheckRow[]>([]),
  taskTotal = ref(0),
  taskPage = ref(1),
  status = ref("");
const batchVisible = ref(false);
const refreshingId = ref("");
const isVisibleSource = (key: string) => !["schedule", "exam"].includes(key);
const checkSources = computed(() => options.value.sources.filter(item => isVisibleSource(item.key)));
const visibleBatchSources = computed(() => (batch.value?.sources || []).filter(item => isVisibleSource(item.source_key)));
function sourceCount(row: Record<string, any>, key: string, field: "expected_count" | "completed_count") {
  const summary = row.source_summary?.[key];
  if (!summary) return "—";
  if (summary.status_code !== "ready") return summary.status_code === "failed" ? "—" : "不适用";
  return summary[field];
}
const source = ref<CheckRow>(),
  itemRows = ref<CheckItem[]>([]),
  itemTotal = ref(0),
  itemPage = ref(1);
const missingOnly = ref(true),
  itemsVisible = ref(false),
  itemLoading = ref(false);
const assignVisible = ref(false),
  actionVisible = ref(false),
  taskVisible = ref(false),
  reading = ref(false);
const detail = ref<CheckRow>(),
  formError = ref("");
const assignedItem = ref<CheckItem>();
const assign = reactive({
  item_id: "",
  owner_user_id: "",
  reviewer_user_id: "",
  due_date: "",
  reason: "",
});
const action = reactive({ action: "submit", note: "", due_date: "" });
const uploadFiles = ref<UploadUserFile[]>([]);
const uploaded = new Map<number, string>();
let request = 0,
  itemRequest = 0,
  detailRequest = 0;
const labels: Record<string, string> = {
  week: "周检查",
  month: "月检查",
  ready: "已统计",
  not_applicable: "不适用",
  failed: "取数失败",
  open: "待整改",
  submitted: "待复核",
  returned: "已退回",
  closed: "已关闭",
  assign: "派单",
  submit: "提交整改",
  close: "复核关闭",
  return: "复核退回",
  reopen: "重开任务",
};
const reviewers = computed(() =>
  options.value.users.filter(
    (u) =>
      options.value.reviewer_ids.includes(u.id) &&
      u.id !== assign.owner_user_id,
  ),
);
const sourceName = (key: string) =>
  options.value.sources.find((s) => s.key === key)?.name || key;

function writeError(error: unknown, fallback: string) {
  const message = getHttpErrorMessage(error, fallback);
  return /timeout|超时/i.test(message)
    ? "等待结果超时，操作可能已经完成。请先关闭窗口并刷新检查记录或整改任务，确认状态后再处理，避免重复提交。"
    : message;
}

async function load() {
  if (!org.value) return;
  const nonce = ++request;
  loading.value = true;
  error.value = "";
  try {
    if (tab.value === "statistics" && canStats) {
      const { data } = await checkBatches({
        org_id: org.value,
        page: batchPage.value,
        page_size: 10,
        year_month: filterMonth.value || undefined,
        period: filterPeriod.value || undefined,
      });
      if (nonce !== request) return;
      batches.value = data.list;
      batchTotal.value = data.total;
    } else {
      const { data } = await rectificationTasks({
        org_id: org.value,
        page: taskPage.value,
        page_size: 20,
        status: status.value,
      });
      if (nonce !== request) return;
      tasks.value = data.list;
      taskTotal.value = data.total;
    }
  } catch (e) {
    if (nonce === request)
      error.value = getHttpErrorMessage(e, "加载失败，请重试");
  } finally {
    if (nonce === request) loading.value = false;
  }
}
async function refreshSelectedBatch() {
  if (!canManage || !batch.value) return selectBatch();
  const row = batch.value;
  await generate(row);
  await selectBatch();
}
async function deleteBatch(row: Record<string, any>) {
  if (typeof row.id !== "string") return;
  try {
    await ElMessageBox.confirm(`删除 ${row.date_from} 至 ${row.date_to} 的${row.period_code === "week" ? "周" : "月"}检查及本周期历史刷新记录？已派发整改的周期不能删除。`, "删除检查记录", { type: "warning", confirmButtonText: "删除", cancelButtonText: "取消" });
  } catch { return; }
  try {
    await deleteCheckBatch(row.id);
    if (selected.value === row.id) { batchVisible.value = false; batch.value = undefined; selected.value = ""; }
    batchPage.value = 1;
    await load();
    ElMessage.success("检查记录已删除");
  } catch (e) { ElMessage.error(getHttpErrorMessage(e, "删除失败")); }
}
async function selectBatch(row?: Record<string, any>) {
  if (row && typeof row.id !== "string") return;
  if (row) selected.value = row.id;
  batchVisible.value = true;
  const nonce = ++request;
  batch.value = undefined;
  loading.value = true;
  error.value = "";
  try {
    const result = await checkBatch(selected.value);
    if (nonce === request) batch.value = result.data;
  } catch (e) {
    if (nonce === request)
      error.value = getHttpErrorMessage(e, "检查详情加载失败");
  } finally {
    if (nonce === request) loading.value = false;
  }
}
async function changeOrg() {
  const nonce = ++request;
  ++itemRequest;
  ++detailRequest;
  batch.value = undefined;
  batchVisible.value = false;
  batches.value = [];
  tasks.value = [];
  selected.value = "";
  batchPage.value = taskPage.value = 1;
  itemsVisible.value = taskVisible.value = assignVisible.value = false;
  detail.value = undefined;
  source.value = undefined;
  try {
    const { data } = await checkOptions(org.value);
    if (nonce !== request) return;
    options.value = data;
    await load();
  } catch (e) {
    if (nonce === request)
      error.value = getHttpErrorMessage(e, "学校信息加载失败");
  }
}
async function generate(row?: Record<string, any>) {
  if (generating.value) return;
  if (row && (!['week', 'month'].includes(row.period_code) || typeof row.date_from !== 'string')) return;
  const targetOrg = row ? org.value : generationOrg.value;
  if (!targetOrg || (!row && !day.value)) {
    ElMessage.warning("请选择学校和检查日期");
    return;
  }
  generating.value = true;
  refreshingId.value = row?.id || "";
  error.value = "";
  try {
    const { data } = await generateCheck({
      org_id: targetOrg,
      period: row?.period_code || period.value,
      day: row?.date_from || day.value,
    });
    selected.value = data.id;
    batchPage.value = 1;
    if (!row) {
      filterMonth.value = day.value.slice(0, 7);
      filterPeriod.value = period.value;
    }
    if (org.value !== targetOrg) {
      org.value = targetOrg;
      await changeOrg();
    } else await load();
    generateVisible.value = false;
    ElMessage.success("检查记录已更新");
  } catch (e) {
    error.value = writeError(
      e,
      "生成失败。如请求超时，请先刷新检查记录确认结果，再决定是否重新生成。",
    );
  } finally {
    generating.value = false;
    refreshingId.value = "";
  }
}
async function showItems(row: Record<string, any>) {
  source.value = row as CheckRow;
  itemPage.value = 1;
  missingOnly.value = row.source_key !== "evaluation";
  itemRows.value = [];
  itemsVisible.value = true;
  await loadItems();
}
async function loadItems() {
  if (!source.value) return;
  const nonce = ++itemRequest;
  itemLoading.value = true;
  try {
    const { data } = await checkItems(source.value.id, {
      page: itemPage.value,
      page_size: 20,
      missing_only: missingOnly.value,
    });
    if (nonce === itemRequest) {
      itemRows.value = data.list;
      itemTotal.value = data.total;
    }
  } catch (e) {
    if (nonce === itemRequest)
      ElMessage.error(getHttpErrorMessage(e, "检查明细读取失败"));
  } finally {
    if (nonce === itemRequest) itemLoading.value = false;
  }
}
function openAssign(row: CheckItem) {
  if (!row.owner_user_id || row.owner_error) return;
  assignedItem.value = row;
  Object.assign(assign, {
    item_id: row.id,
    owner_user_id: row.owner_user_id,
    reviewer_user_id: "",
    due_date: "",
    reason: row.reason + "，请核实并补齐。",
  });
  formError.value = "";
  assignVisible.value = true;
}
async function saveAssign() {
  if (
    !assign.owner_user_id ||
    !assign.reviewer_user_id ||
    !assign.reason.trim()
  ) {
    formError.value = "请确认责任人、选择独立复核人并填写整改要求";
    return;
  }
  saving.value = true;
  formError.value = "";
  try {
    const { data } = await createRectification({
      ...assign,
      due_date: assign.due_date || null,
    });
    ElMessage.success(
      data.already_exists
        ? "该缺项已有整改任务，可到整改任务页查看"
        : "整改任务已派发",
    );
    assignVisible.value = false;
    await loadItems();
  } catch (e) {
    formError.value = writeError(e, "派单失败，请重试");
  } finally {
    saving.value = false;
  }
}
async function showTask(id: string) {
  const nonce = ++detailRequest;
  detail.value = undefined;
  taskVisible.value = true;
  reading.value = true;
  try {
    const { data } = await rectification(id);
    if (nonce === detailRequest) detail.value = data;
  } catch (e) {
    if (nonce === detailRequest)
      ElMessage.error(getHttpErrorMessage(e, "整改任务读取失败"));
  } finally {
    if (nonce === detailRequest) reading.value = false;
  }
}
function openAction(kind: string) {
  Object.assign(action, { action: kind, note: "", due_date: "" });
  uploadFiles.value = [];
  uploaded.clear();
  formError.value = "";
  actionVisible.value = true;
}
async function cleanupUploads() {
  await Promise.allSettled([...uploaded.values()].map((id) => discardFile(id)));
  uploaded.clear();
}
async function saveAction() {
  if (!detail.value || !action.note.trim()) {
    formError.value = "请填写处理说明或复核意见";
    return;
  }
  saving.value = true;
  formError.value = "";
  try {
    const ids: string[] = [];
    if (action.action === "submit")
      for (const file of uploadFiles.value) {
        let id = uploaded.get(file.uid!);
        if (!id && file.raw) {
          id = (await uploadFile(file.raw, "teaching_rectification_evidence"))
            .id;
          uploaded.set(file.uid!, id);
        }
        if (id) ids.push(id);
      }
    const { data } = await actRectification(detail.value.id, {
      ...action,
      due_date: action.due_date || null,
      expected_version_no: detail.value.version_no,
      attachment_ids: ids,
    });
    // 已绑定附件不删除；移除后未提交的临时文件仍由关闭清理。
    for (const [uid, id] of uploaded)
      if (ids.includes(id)) uploaded.delete(uid);
    detail.value = data;
    actionVisible.value = false;
    await load();
    ElMessage.success("处理成功");
  } catch (e) {
    formError.value = writeError(e, "处理失败。请确认任务最新状态后重试。");
  } finally {
    saving.value = false;
  }
}
async function download(id: string) {
  try {
    const { data } = await getFileUrl(id);
    window.open(data.url, "_blank", "noopener,noreferrer");
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "附件打开失败"));
  }
}
const todoRoute = useRoute();
watch(() => todoRoute.path === "/education/teaching-checks" ? todoRoute.query.record_id : undefined, id => {
  if (typeof id === "string" && id) {
    tab.value = "tasks";
    void showTask(id);
  }
}, { immediate: true });

onMounted(async () => {
  try {
    options.value = (await checkOptions()).data;
    org.value = options.value.org_id;
    await load();
  } catch (e) {
    error.value = getHttpErrorMessage(e, "教学检查初始化失败");
  }
});
function searchList3() {
  taskPage.value = 1;
  return load();
}

function resetList3() {
  status.value = "";
  return searchList3();
}
</script>

<template>
  <ReListPresentation>
  <div class="teaching-checks list-page list-presentation-container">
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      :closable="false"
      show-icon
      class="mb-4"
    />

    <ReMenuViews class="list-tabs" v-model="tab" @tab-change="load">
      <template #heading>
        <ReListHeading v-if="tab === 'statistics'" title="周月教学检查" />
        <ReListHeading v-if="tab === 'tasks'" data-list-key="index-1">
          <template #title>整改任务</template>
        </ReListHeading>
      </template>
      <template #filters>
        <el-form v-if="tab === 'tasks'" :inline="true" class="list-filters check-controls" size="default" @submit.prevent data-list-context="school-context">
          <el-form-item label="学校">
            <el-select
              v-model="org"
              placeholder="请选择学校"
              :disabled="generating || saving"
              @change="changeOrg"
            >
              <el-option
                v-for="o in options.organizations"
                :key="o.id"
                :label="o.name"
                :value="o.id"
              />
            </el-select>
          </el-form-item>

        </el-form>
      </template>

      <el-tab-pane label="检查记录" name="statistics" :disabled="!canStats">
        <el-form :inline="true" class="list-filters check-controls" size="default" @submit.prevent data-list-context="school-context">
          <el-form-item label="学校">
            <el-select
              v-model="org"
              placeholder="请选择学校"
              :disabled="generating || saving"
              @change="changeOrg"
            >
              <el-option
                v-for="o in options.organizations"
                :key="o.id"
                :label="o.name"
                :value="o.id"
              />
            </el-select>
          </el-form-item>
          <template v-if="tab === 'statistics'">
            <el-form-item label="年月">
              <el-date-picker v-model="filterMonth" type="month" value-format="YYYY-MM"
                placeholder="请选择年月" clearable />
            </el-form-item>
            <el-form-item label="检查周期">
              <el-select v-model="filterPeriod" placeholder="请选择周期" clearable>
                <el-option label="周检查" value="week" />
                <el-option label="月检查" value="month" />
              </el-select>
            </el-form-item>
            <el-form-item class="list-query-actions">
              <el-button data-list-query="search" type="primary" :disabled="loading || generating || !org" @click="searchBatches">查询</el-button>
              <el-button data-list-query="reset" :disabled="loading || generating" @click="resetBatchFilters">重置</el-button>
            </el-form-item>
          </template>
        </el-form>
        <ReListTable :list-heading="false" list-key="teaching-check-batches" :data="batches" v-loading="loading"
          :list-refresh="load" stripe row-key="id" empty-text="暂无检查记录，请选择周期后生成检查">
          <el-table-column label="周期" width="95">
            <template #default="{ row }">{{ labels[row.period_code] }}</template>
          </el-table-column>
          <el-table-column label="检查日期范围" min-width="210">
            <template #default="{ row }">{{ row.date_from }} — {{ row.date_to }}</template>
          </el-table-column>
          <el-table-column prop="cutoff_date" label="统计截止日期" width="125" />
          <el-table-column v-for="source in checkSources" :key="source.key" :label="source.name" align="center">
            <el-table-column :column-key="`${source.key}-expected`" label="应完成" width="95" align="center">
              <template #default="{ row }">
                <el-tooltip v-if="row.source_summary?.[source.key]?.status_code === 'failed'"
                  content="该项数据暂时无法读取，本次未计入统计。点击本行“查看”可了解具体原因。" placement="top">
                  <span class="check-count-unavailable" tabindex="0" aria-label="暂未统计，可查看详情了解原因">—</span>
                </el-tooltip>
                <template v-else>{{ sourceCount(row, source.key, 'expected_count') }}</template>
              </template>
            </el-table-column>
            <el-table-column :column-key="`${source.key}-completed`" label="已完成" width="95" align="center">
              <template #default="{ row }">
                <el-tooltip v-if="row.source_summary?.[source.key]?.status_code === 'failed'"
                  content="该项数据暂时无法读取，本次未计入统计。点击本行“查看”可了解具体原因。" placement="top">
                  <span class="check-count-unavailable" tabindex="0" aria-label="暂未统计，可查看详情了解原因">—</span>
                </el-tooltip>
                <template v-else>{{ sourceCount(row, source.key, 'completed_count') }}</template>
              </template>
            </el-table-column>
          </el-table-column>
          <el-table-column label="最近检查时间" min-width="175">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="210" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" :disabled="loading || generating" @click="selectBatch(row)">查看</el-button>
              <el-button v-if="canManage" link type="primary" :loading="refreshingId === row.id"
                :disabled="loading || generating" @click="generate(row)">刷新</el-button>
              <el-button v-if="canManage" link type="danger" :disabled="loading || generating" @click="deleteBatch(row)">删除</el-button>
            </template>
          </el-table-column>
          <template #list-title>检查记录</template>
          <template #list-actions>
            <el-button v-if="canManage" type="primary" :disabled="loading || generating || !options.organizations.length"
              @click="openGenerate">生成检查</el-button>
          </template>
          <template #list-pagination>
            <ReListPagination v-model:current-page="batchPage" :total="batchTotal" :page-size="10"
               @current-change="load" />
          </template>
        </ReListTable>
      </el-tab-pane>
      <el-tab-pane label="整改任务" name="tasks">

        <section class="list-query-panel">
          <div class="toolbar list-filters">
            <el-select
              v-model="status"
              clearable
              placeholder="请选择状态"
              @change="
                taskPage = 1;
                load();
              "
              ><el-option
                v-for="s in ['open', 'submitted', 'returned', 'closed']"
                :key="s"
                :label="labels[s]"
                :value="s" /></el-select
            ><span>普通教师仅查看本人负责或复核的任务，逾期任务仍可提交。</span>
          <div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchList3"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetList3">重置</el-button>
          </div>
</div>
          <ReListTable
            :list-heading="false"
            list-key="index-1"
            :list-refresh="load"
            v-loading="loading"
            :data="tasks"
            stripe
          >
            <el-table-column prop="source_key" label="检查内容" width="130"
              ><template #default="{ row }">{{
                sourceName(row.source_key)
              }}</template></el-table-column
            >
            <el-table-column
              prop="title_snapshot"
              label="整改事项"
              min-width="260"
            />
            <el-table-column prop="owner_name" label="责任人" width="120"
              ><template #default="{ row }">{{
                row.owner_name
              }}</template></el-table-column
            >
            <el-table-column prop="due_date" label="期限" width="160"
              ><template #default="{ row }"
                >{{ row.due_date }}
                <el-tag v-if="row.is_overdue" type="danger" size="small"
                  >逾期</el-tag
                ></template
              ></el-table-column
            >
            <el-table-column prop="status_code" label="状态" width="100"
              ><template #default="{ row }">{{
                labels[row.status_code]
              }}</template></el-table-column
            >
            <el-table-column prop="created_at" label="派单时间" width="170"
              ><template #default="{ row }">{{
                formatDateTime(row.created_at)
              }}</template></el-table-column
            >
            <el-table-column label="操作" width="130"
              ><template #default="{ row }"
                ><el-button data-action="view" type="primary" link @click="showTask(row.id)"
                  >查看 / 处理</el-button
                ></template
              ></el-table-column
            >

            <template #list-actions
              ><el-button data-action="primary" @click="load">刷新任务</el-button></template
            >

            <template #list-pagination
              ><ReListPagination
                v-model:current-page="taskPage"
                :total="taskTotal"
                :page-size="20"
                class="pagination"
                @current-change="load"
            /></template>
          </ReListTable>
        </section>
      </el-tab-pane>
    </ReMenuViews>
    <el-dialog v-model="generateVisible" title="生成教学检查" width="min(560px, calc(100vw - 32px))"
      :close-on-click-modal="!generating" :close-on-press-escape="!generating" :show-close="!generating">
      <el-alert v-if="error" :title="error" type="error" :closable="false" class="mb-4" />
      <el-form label-width="90px" :disabled="generating" @submit.prevent>
        <el-form-item label="学校" required>
          <el-select v-model="generationOrg" filterable placeholder="请选择学校">
            <el-option v-for="school in options.organizations" :key="school.id" :label="school.name" :value="school.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="检查周期" required>
          <el-radio-group v-model="period">
            <el-radio-button value="week">周检查</el-radio-button>
            <el-radio-button value="month">月检查</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item :label="period === 'week' ? '选择周' : '选择月'" required>
          <el-date-picker :key="period" v-model="day" :type="period === 'week' ? 'week' : 'month'"
            :format="period === 'week' ? 'YYYY年 第 ww 周' : 'YYYY年MM月'" value-format="YYYY-MM-DD"
            :placeholder="period === 'week' ? '选择检查周' : '选择检查月'" :clearable="false" />
        </el-form-item>
        <el-form-item label="检查范围"><span>{{ generationRange || '请选择检查周或月份' }}</span></el-form-item>
      </el-form>
      <p class="check-hint">周检查按周一至周日，月检查按自然月，最多统计到昨日。同一周期再次检查将刷新列表结果。</p>
      <template #footer>
        <el-button :disabled="generating" @click="generateVisible = false">取消</el-button>
        <el-button type="primary" :loading="generating" :disabled="!generationOrg || !day" @click="generate()">确定</el-button>
      </template>
    </el-dialog>
    <el-drawer v-model="batchVisible" title="教学检查详情" size="min(100%, 1180px)">
      <el-alert v-if="error" :title="error" type="error" :closable="false" class="mb-4" />
          <section class="list-section" v-if="batch" v-loading="loading">
            <ReListTable
              list-key="index-0"
              list-local
              :list-refresh="refreshSelectedBatch"
              :data="visibleBatchSources"
              stripe
            >
              <el-table-column prop="source_name" label="检查内容" width="130" />
              <el-table-column prop="status_code" label="取数结果" width="115"
                ><template #default="{ row }"
                  ><el-tag
                    :type="
                      row.status_code === 'failed'
                        ? 'danger'
                        : row.status_code === 'ready'
                          ? 'success'
                          : 'info'
                    "
                    >{{ labels[row.status_code] }}</el-tag
                  ></template
                ></el-table-column
              >
              <el-table-column
                prop="status_code"
                label="应完成 / 已完成"
                width="145"
                ><template #default="{ row }">{{
                  row.status_code === "ready"
                    ? `${row.expected_count} / ${row.completed_count}`
                    : "不计分母"
                }}</template></el-table-column
              >
              <el-table-column prop="completion_rate" label="完成率" width="120"
                ><template #default="{ row }">{{
                  row.completion_rate == null ? "—" : `${row.completion_rate}%`
                }}</template></el-table-column
              >
              <el-table-column label="口径及原因" prop="reason" min-width="290" />
              <el-table-column label="操作" width="235"
                ><template #default="{ row }"
                  ><el-button
                    data-action="view"
                    v-if="row.status_code === 'ready'"
                    link
                    type="primary"
                    @click="showItems(row)"
                    >查看明细（{{ row.missing_count }} 缺项{{ row.pending_count ? ` · ${row.pending_count} 待听课` : "" }}）</el-button
                  ></template
                ></el-table-column
              >

              <template #list-title
                >{{ labels[batch.period_code] }}：{{ batch.date_from }} —
                {{ batch.date_to }}</template
              >
              <template #list-description>
                <div>
                  <span>
                    已完成事项统计至 {{ batch.cutoff_date }}，听评课安排展示整个周期 · 生成于
                    {{ formatDateTime(batch.created_at) }}
                  </span>
                </div>
                <p>先查看完成情况，确认缺项后派发整改；提交证据，再由独立复核人关闭。</p>
              </template>

            </ReListTable>
          </section>
      <el-empty v-if="!batch" :description="loading ? '正在加载检查详情' : '暂无检查详情'" />
    </el-drawer>


    <el-drawer
      v-model="itemsVisible"
      :title="`${source?.source_name || ''}检查明细`"
      size="min(100%, 980px)"
    >
      <el-alert :title="source?.reason || ''" :closable="false" type="info" />
      <div class="toolbar">
        <el-switch
          v-model="missingOnly"
          active-text="只看缺项"
          @change="
            itemPage = 1;
            loadItems();
          "
        />
      </div>
      <ReListTable
        list-key="index-2"
        :list-controls="false"
        :list-refresh="loadItems"
        v-loading="itemLoading"
        :data="itemRows"
        ><el-table-column
          prop="display_title"
          label="事项"
          min-width="270"
        /><el-table-column prop="reason" label="检查结论" min-width="160" />
        <el-table-column label="整改责任人" min-width="145">
          <template #default="{ row }">
            <span>{{ row.owner_name || "—" }}</span>
            <p v-if="row.owner_error" class="text-sm text-[var(--el-text-color-secondary)]">
              {{ row.owner_error }}
            </p>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="175"
          ><template #default="{ row }"
            ><el-button
              data-action="view"
              v-if="row.task_id"
              type="primary"
              link
              @click="showTask(row.task_id)"
              >查看整改</el-button
            ><el-button
              data-action="primary"
              v-else-if="!row.is_completed && !row.is_pending && canManage"
              type="primary"
              link
              :disabled="Boolean(row.owner_error) || !row.owner_user_id"
              @click="openAssign(row as CheckItem)"
              >确认缺项并派单</el-button
            ><el-button data-action="view" link @click="router.push(row.source_path)"
              >原业务</el-button
            ></template
          ></el-table-column
        >
      </ReListTable>
      <ReListPagination
        v-model:current-page="itemPage"
        :total="itemTotal"
        :page-size="20"
        class="pagination"
        @current-change="loadItems"
      />
    </el-drawer>
    <el-dialog
      v-model="assignVisible"
      title="确认缺项并派发整改"
      width="560px"
      :close-on-click-modal="!saving"
      :show-close="!saving"
      :close-on-press-escape="!saving"
    >
      <el-alert
        title="请先核对原业务，确认确实缺项后再派单；同一事项重复检查不会重复派单。"
        :closable="false"
        class="mb-4"
      />
      <el-alert
        v-if="formError"
        :title="formError"
        type="error"
        :closable="false"
        class="mb-4"
      />
      <el-form label-position="top" :disabled="saving">
        <el-form-item label="整改事项">{{ assignedItem?.display_title }}</el-form-item>
        <el-form-item label="责任人">
          <span>{{ assignedItem?.owner_name }}</span>
          <el-tag type="info" effect="plain" class="ml-2">由原业务确定</el-tag>
        </el-form-item>
        <el-form-item label="独立复核人" required
          ><el-select
            v-model="assign.reviewer_user_id"
            filterable
            placeholder="具有复核权限，且与责任人不同"
            ><el-option
              v-for="u in reviewers"
              :key="u.id"
              :label="u.name"
              :value="u.id" /></el-select
        ></el-form-item>
        <el-form-item label="整改期限（不填默认 7 天）"
          ><el-date-picker
            v-model="assign.due_date"
            type="date"
            value-format="YYYY-MM-DD"
        /></el-form-item>
        <el-form-item label="人工核对结论及整改要求" required
          ><el-input
            v-model="assign.reason"
            type="textarea"
            :rows="4"
            maxlength="2000"
            show-word-limit
        /></el-form-item> </el-form
      ><template #footer
        ><el-button data-action="neutral" :disabled="saving" @click="assignVisible = false"
          >取消</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="saveAssign"
          >确认派单</el-button
        ></template
      >
    </el-dialog>
    <el-drawer v-model="taskVisible" title="整改任务" size="min(100%, 760px)">
      <div v-loading="reading">
        <template v-if="detail">
          <h3>{{ detail.title_snapshot }}</h3>
          <p>{{ labels[detail.status_code] }} · 截止 {{ detail.due_date }}</p>
          <p>
            责任人：{{ detail.owner_name }}　复核人：{{ detail.reviewer_name }}
          </p>
          <div class="toolbar">
            <el-button
              data-action="primary"
              v-if="detail.can_submit"
              type="primary"
              @click="openAction('submit')"
              >提交整改</el-button
            ><el-button
              data-action="success"
              v-if="detail.can_review"
              type="success"
              @click="openAction('close')"
              >复核通过并关闭</el-button
            ><el-button data-action="warning" v-if="detail.can_review" @click="openAction('return')"
              >退回整改</el-button
            ><el-button data-action="warning" v-if="detail.can_reopen" @click="openAction('reopen')"
              >重开任务</el-button
            >
          </div>
          <el-divider>处理记录与证据</el-divider>
          <el-timeline
            ><el-timeline-item
              v-for="e in detail.events"
              :key="e.id"
              :timestamp="formatDateTime(e.created_at)"
              ><strong>{{ labels[e.action_code] }} · {{ e.actor_name }}</strong>
              <p class="note">{{ e.note }}</p>
              <p>当时整改期限：{{ e.due_date_snapshot }}</p>
              <el-button
                data-action="view"
                v-for="f in e.attachments"
                :key="f.id"
                link
                type="primary"
                @click="download(f.id)"
                >{{ f.file_name || f.name }}</el-button
              ></el-timeline-item
            ></el-timeline
          > </template
        ><el-empty v-else description="正在读取任务，读取失败可关闭后重试" />
      </div>
    </el-drawer>
    <el-dialog
      v-model="actionVisible"
      :title="labels[action.action]"
      width="560px"
      :close-on-click-modal="!saving"
      :show-close="!saving"
      :close-on-press-escape="!saving"
      @closed="cleanupUploads"
    >
      <el-alert
        v-if="formError"
        :title="formError"
        type="error"
        :closable="false"
        class="mb-4"
      />
      <el-form label-position="top" :disabled="saving">
        <el-form-item
          :label="
            action.action === 'submit' ? '整改结果与证据说明' : '复核意见'
          "
          required
          ><el-input
            v-model="action.note"
            type="textarea"
            :rows="5"
            maxlength="4000"
            show-word-limit
        /></el-form-item>
        <el-form-item
          v-if="['return', 'reopen'].includes(action.action)"
          label="新期限（退回默认 3 天，重开默认 7 天）"
          ><el-date-picker
            v-model="action.due_date"
            type="date"
            value-format="YYYY-MM-DD"
        /></el-form-item>
        <el-form-item
          v-if="action.action === 'submit'"
          label="证据附件（图片或文档，最多 10 个）"
          ><el-upload
            v-model:file-list="uploadFiles"
            :auto-upload="false"
            :limit="10"
            :disabled="saving"
            action="#"
            ><el-button data-action="neutral">选择附件</el-button></el-upload
          ></el-form-item
        > </el-form
      ><template #footer
        ><el-button data-action="neutral" :disabled="saving" @click="actionVisible = false"
          >取消</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="saveAction"
          >确认{{ labels[action.action] }}</el-button
        ></template
      >
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<style scoped>
.teaching-checks {
  padding: 20px;
  background: var(--el-bg-color);
  border-radius: 8px;
}
.check-hint {
  margin: 0;
  color: var(--el-text-color-secondary);
  line-height: 1.7;
  font-size: 13px;
}
.check-count-unavailable {
  display: inline-block;
  padding: 0 8px;
  color: var(--el-text-color-placeholder);
  cursor: help;
}
.heading,
.snapshot-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}
h2 {
  margin: 0;
  font-size: 22px;
}
h3 {
  line-height: 1.6;
}
.heading p,
.toolbar span,
.snapshot-header span {
  color: var(--el-text-color-secondary);
}
.heading .el-select {
  width: 220px;
}
.toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin: 16px 0;
}
.toolbar .el-select {
  width: 190px;
}
.toolbar .batch-select {
  width: min(100%, 540px);
}
.pagination {
  margin-top: 18px;
  justify-content: flex-end;
}
.note {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.el-form .el-select {
  width: 100%;
}
</style>
