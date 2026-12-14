<script setup lang="ts">
/**
 * 教师请假与代课安排（需求 4 / B-4）。
 *
 * - 教师侧：发起请假（受影响课次由后端按已发布课表自动展开）、撤回、为每节课指定代课或改自习；
 * - 教务科侧：审批（通过后后端同事务逐节生成调代课单）、代课推荐。
 *
 * 代课推荐是**可解释的规则打分**而非黑盒：候选带「为什么推荐他」，
 * 被排除的教师也带原因，教务科能直接看懂「为什么没推荐他」。
 */
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { hasPerms } from "@/utils/auth";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import Plus from "~icons/ri/add-circle-line";
import Magic from "~icons/ep/magic-stick";
import {
  arrangeTeacherLeaveItems,
  createTeacherLeave,
  getTeacherLeave,
  getTeacherLeaveList,
  getTeacherLeaveOptions,
  recommendSubstitute,
  resubmitTeacherLeave,
  reviewTeacherLeave,
  withdrawTeacherLeave,
  type LeaveArrangeCode,
  type Option,
  type SubstituteRecommendation,
  type SubstituteCandidate,
  type TeacherLeave,
  type TeacherLeaveItem,
  type TeacherLeaveOptions,
  type TeacherLeaveStatus,
} from "@plugins/edu/web/src/api/educationTeacherLeave";

defineOptions({ name: "EduTeacherLeaves" });

const statusOptions: { value: TeacherLeaveStatus; label: string }[] = [
  { value: "submitted", label: "待审批" },
  { value: "approved", label: "已批准" },
  { value: "rejected", label: "已驳回" },
  { value: "withdrawn", label: "已撤回" },
  { value: "draft", label: "草稿" },
];

type StatusTagType = "success" | "warning" | "danger" | "info";

const statusTag: Record<TeacherLeaveStatus, StatusTagType> = {
  draft: "info",
  submitted: "warning",
  approved: "success",
  rejected: "danger",
  withdrawn: "info",
};

const weekdayNames = [
  "",
  "周一",
  "周二",
  "周三",
  "周四",
  "周五",
  "周六",
  "周日",
];

const loading = ref(false);
const saving = ref(false);
const rows = ref<TeacherLeave[]>([]);
const total = ref(0);
const options = ref<TeacherLeaveOptions>();

const canApply = computed(() => hasPerms("education:teacher-leave:apply"));
const canApprove = computed(() => hasPerms("education:teacher-leave:approve"));

const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  status_code: "" as "" | TeacherLeaveStatus,
  leave_type_code: "",
  from_date: "",
  to_date: "",
  mine: !hasPerms("education:teacher-leave:approve"),
});

/* ───────── 发起请假 ───────── */
const createVisible = ref(false);
const revisingId = ref("");
const createForm = reactive({
  leave_type_code: "personal",
  range: [] as string[],
  reason: "",
});
/** 提交前预览：后端会按课表自动展开，这里提示用户「将影响 N 节课」 */
const affectedPreview = ref<TeacherLeaveItem[]>([]);

function onRangeChange() {
  if (createForm.range.length !== 2) {
    affectedPreview.value = [];
    return;
  }
  affectedPreview.value = [];
}
function pastLeaveDate(value: Date) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return value < today;
}

async function openCreate() {
  revisingId.value = "";
  createForm.leave_type_code = "personal";
  createForm.range = [];
  createForm.reason = "";
  affectedPreview.value = [];
  createVisible.value = true;
}

function openRevision(leave: TeacherLeave) {
  revisingId.value = leave.id;
  createForm.leave_type_code = leave.leave_type_code;
  createForm.range = [leave.from_at, leave.to_at].map(value =>
    value.replace(" ", "T").slice(0, 19),
  );
  createForm.reason = leave.reason || "";
  createVisible.value = true;
}

async function submitCreate() {
  if (saving.value) return;
  if (!createForm.reason.trim()) {
    ElMessage.warning("请填写请假事由");
    return;
  }
  if (createForm.range.length !== 2) {
    ElMessage.warning("请选择请假的开始与结束时间");
    return;
  }
  saving.value = true;
  try {
    const payload = {
      leave_type_code: createForm.leave_type_code,
      from_at: createForm.range[0],
      to_at: createForm.range[1],
      reason: createForm.reason.trim(),
    };
    const { data } = revisingId.value
      ? await resubmitTeacherLeave(revisingId.value, payload)
      : await createTeacherLeave(payload);
    createVisible.value = false;
    ElMessage.success(
      data?.item_count
        ? `已提交，受影响 ${data.item_count} 节课待安排代课`
        : "已提交，教务科将尽快审批",
    );
    await loadData();
    if (data?.id) await openDetail(data.id);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "请假提交失败"));
  } finally {
    saving.value = false;
  }
}

/* ───────── 详情 + 代课安排 ───────── */
const detailVisible = ref(false);
const detail = ref<TeacherLeave>();
const detailLoading = ref(false);
/** 本地可编辑的课次安排；保存时才提交后端 */
const draftItems = ref<TeacherLeaveItem[]>([]);

async function openDetail(id: string) {
  detailVisible.value = true;
  detailLoading.value = true;
  try {
    const { data } = await getTeacherLeave(id);
    detail.value = data;
    draftItems.value = (data?.items || []).map((item) => ({ ...item }));
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "请假详情加载失败"));
  } finally {
    detailLoading.value = false;
  }
}

const arrangedCount = computed(
  () =>
    draftItems.value.filter((item) => item.arrange_code !== "pending").length,
);
const pendingRequired = computed(
  () =>
    draftItems.value.filter(
      (item) => item.is_required && item.arrange_code === "pending",
    ).length,
);
/** 详情可编辑：未审批且不是只读角色 */
const canArrange = computed(() => {
  if (detail.value?.status_code !== "submitted") return false;
  return detail.value?.can_arrange === true;
});

function arrangementChanged(item: TeacherLeaveItem) {
  if (item.arrange_code !== "substitute") {
    item.substitute_teacher_id = null;
    item.substitute_teacher_name = "";
  }
}

async function saveItems() {
  if (!detail.value) return;
  const bad = draftItems.value.find(
    (item) => item.arrange_code === "substitute" && !item.substitute_teacher_id,
  );
  if (bad) {
    ElMessage.warning("选择「代课」的课次必须指定代课教师");
    return;
  }
  saving.value = true;
  try {
    const { data } = await arrangeTeacherLeaveItems(
      detail.value.id,
      draftItems.value.map((item) => ({
        schedule_entry_id: item.schedule_entry_id,
        occurrence_date: item.occurrence_date,
        arrange_code: item.arrange_code,
        substitute_teacher_id: item.arrange_code === "substitute"
          ? item.substitute_teacher_id || null : null,
        is_required: item.is_required,
        remark: item.remark || null,
      })),
    );
    detail.value = data;
    draftItems.value = (data?.items || []).map((item) => ({ ...item }));
    ElMessage.success("代课安排已保存");
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "代课安排保存失败"));
  } finally {
    saving.value = false;
  }
}

/* ───────── 代课教师下拉 ───────── */
/**
 * 请假人本人不能当自己的代课教师（后端 `substitute_exclude_ids` 也会兜底拒绝）。
 * 另外推荐代课可能选中「没有关联登录账号」的教师，这类教师在 `options.teachers`
 * 里必须同样可选 —— 否则 el-select 找不到对应 option，显示成一串 UUID。
 */
const substituteTeacherOptions = computed<Option[]>(() => {
  const excluded = new Set(detail.value?.substitute_exclude_ids || []);
  const rows = options.value?.teachers || [];
  // 推荐选中的代课人若恰好不在列表里（历史数据/口径差异），补一条进去，避免显示成 ID
  const extra: Option[] = [];
  draftItems.value.forEach((item) => {
    const id = item.substitute_teacher_id;
    if (!id || excluded.has(id) || rows.some((t) => t.value === id)) return;
    extra.push({ value: id, label: item.substitute_teacher_name || id });
  });
  return [...rows.filter((t) => !excluded.has(t.value)), ...extra];
});

/* ───────── 代课推荐 ───────── */
const recVisible = ref(false);
const recLoading = ref(false);
const recTarget = ref<TeacherLeaveItem>();
const rec = ref<SubstituteRecommendation>();
const recKeyword = ref("");
const recPage = ref(1), recPageSize = ref(10);
const filteredCandidates = computed(() => {
  const key = recKeyword.value.trim().toLocaleLowerCase();
  return (rec.value?.candidates || []).filter(row => !key || [row.teacher_name, ...row.tags].join(" ").toLocaleLowerCase().includes(key));
});
const visibleCandidates = computed(() => filteredCandidates.value.slice((recPage.value - 1) * recPageSize.value, recPage.value * recPageSize.value));
watch(recKeyword, () => { recPage.value = 1; });
function resetCandidateSearch() { recKeyword.value = ""; recPage.value = 1; }

const lessonCandidates = ref<Record<string, SubstituteCandidate[]>>({});
async function loadLessonCandidates(item: TeacherLeaveItem) {
  if (!detail.value) return;
  try {
    const { data } = await recommendSubstitute(detail.value.id, {
      schedule_entry_id: item.schedule_entry_id,
      occurrence_date: item.occurrence_date,
    });
    lessonCandidates.value[item.id] = data.candidates;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "读取空闲教师失败"));
  }
}
function rowCandidates(row: unknown) {
  return lessonCandidates.value[(row as TeacherLeaveItem).id] || [];
}

async function openRecommend(item: any) {
  if (!detail.value) return;
  recTarget.value = item;
  rec.value = undefined;
  resetCandidateSearch();
  recVisible.value = true;
  recLoading.value = true;
  try {
    const { data } = await recommendSubstitute(detail.value.id, {
      schedule_entry_id: item.schedule_entry_id,
      occurrence_date: item.occurrence_date,
    });
    rec.value = data;
    lessonCandidates.value[item.id] = data.candidates;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "代课推荐失败"));
  } finally {
    recLoading.value = false;
  }
}

function applyCandidate(teacherId: string, teacherName: string) {
  if (!recTarget.value) return;
  recTarget.value.arrange_code = "substitute";
  recTarget.value.substitute_teacher_id = teacherId;
  recTarget.value.substitute_teacher_name = teacherName;
  recVisible.value = false;
  ElMessage.success(`已指定 ${teacherName} 代课，记得保存`);
}

function applySelfStudy() {
  if (!recTarget.value) return;
  recTarget.value.arrange_code = "self_study";
  recTarget.value.substitute_teacher_id = null;
  recTarget.value.substitute_teacher_name = null;
  recVisible.value = false;
  ElMessage.success("已设为改自习，记得保存");
}

/* ───────── 审批 ───────── */
async function approve() {
  if (!detail.value) return;
  await ElMessageBox.confirm(
    "批准后将按当前代课安排逐节生成调代课单，并通知相关人员。确认继续？",
    "批准请假",
    {
      confirmButtonClass: "app-button-success",
      type: "warning"
    },
  );
  saving.value = true;
  try {
    const { data } = await reviewTeacherLeave(detail.value.id, {
      approved: true,
      review_note: null,
    });
    detail.value = data;
    draftItems.value = (data?.items || []).map((item) => ({ ...item }));
    ElMessage.success("已批准，调代课单已生成");
    await loadData();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "审批失败"));
  } finally {
    saving.value = false;
  }
}

async function reject() {
  if (!detail.value) return;
  const { value } = await ElMessageBox.prompt(
    "驳回时请填写原因，教师会收到通知",
    "驳回请假",
    {
      confirmButtonClass: "app-button-warning",
      inputPlaceholder: "请输入驳回原因",
      inputValidator: (v: string) => !!v?.trim() || "请填写原因"
    },
  );
  saving.value = true;
  try {
    const { data } = await reviewTeacherLeave(detail.value.id, {
      approved: false,
      review_note: value,
    });
    detail.value = data;
    ElMessage.success("已驳回");
    await loadData();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "驳回失败"));
  } finally {
    saving.value = false;
  }
}

async function withdraw() {
  if (!detail.value) return;
  await ElMessageBox.confirm("撤回后将停止本轮审批，可以修订并重新提交。确认撤回？", "撤回请假", {
    confirmButtonClass: "app-button-warning",
    type: "warning"
  });
  try {
    await withdrawTeacherLeave(detail.value.id);
    ElMessage.success("已撤回");
    detailVisible.value = false;
    await loadData();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "撤回失败"));
  }
}

/* ───────── 列表 ───────── */
async function loadData() {
  loading.value = true;
  try {
    const params: Record<string, any> = {
      page: query.page,
      page_size: query.page_size,
    };
    if (query.keyword.trim()) params.keyword = query.keyword.trim();
    if (query.status_code) params.status_code = query.status_code;
    if (query.leave_type_code) params.leave_type_code = query.leave_type_code;
    if (query.from_date) params.from_date = query.from_date;
    if (query.to_date) params.to_date = query.to_date;
    if (query.mine || !canApprove.value) params.mine = true;
    const { data } = await getTeacherLeaveList(params);
    rows.value = (data?.items || []) as TeacherLeave[];
    total.value = Number(data?.total || 0);
  } catch (error) {
    rows.value = [];
    total.value = 0;
    ElMessage.error(getHttpErrorMessage(error, "请假列表加载失败"));
  } finally {
    loading.value = false;
  }
}

function onSearch() {
  query.page = 1;
  loadData();
}

function resetQuery() {
  query.keyword = "";
  query.status_code = "" as "" | TeacherLeaveStatus;
  query.leave_type_code = "";
  query.from_date = "";
  query.to_date = "";
  query.mine = !canApprove.value;
  onSearch();
}

const fmtDateTime = (value?: string | null) =>
  value ? value.replace("T", " ").slice(0, 16) : "—";

const todoRoute = useRoute();
watch(() => todoRoute.path === "/education/teacher-leaves" ? todoRoute.query.record_id : undefined, id => {
  if (typeof id === "string" && id) void openDetail(id);
}, { immediate: true });

onMounted(async () => {
  try {
    const { data } = await getTeacherLeaveOptions();
    options.value = data;
  } catch (error) {
    message(getHttpErrorMessage(error, "读取教师请假选项失败"), {
      type: "error",
    });
  }
  await loadData();
});
</script>

<template>
  <ReListPresentation>
  <main class="leave-page list-page list-presentation-container">
    <el-alert
      v-if="!canApply && !canApprove"
      type="warning"
      :closable="false"
      show-icon
      class="mb-3"
      title="没有教师请假权限"
      description="教师需要「发起与撤回本人请假」，教务科需要「审批教师请假并安排代课」。"
    />

    <section class="list-section">
      <ReListHeading data-list-key="index-0" />
      <section class="list-query-panel">
        <el-form class="list-filters" :inline="true" @submit.prevent>
          <el-form-item label="关键字">
            <el-input
              v-model="query.keyword"
              placeholder="请输入请假单号"
              clearable
              style="width: 180px"
              @change="onSearch"
            />
          </el-form-item>
          <el-form-item label="状态">
            <el-select
              v-model="query.status_code"
              placeholder="请选择状态"
              clearable
              style="width: 140px"
              @change="onSearch"
            >
              <el-option
                v-for="item in statusOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="类型">
            <el-select
              v-model="query.leave_type_code"
              placeholder="请选择类型"
              clearable
              style="width: 140px"
              @change="onSearch"
            >
              <el-option
                v-for="item in options?.leave_types || []"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="起始日">
            <el-date-picker
              v-model="query.from_date"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="请选择开始日期"
              style="width: 150px"
              @change="onSearch"
            />
          </el-form-item>
          <el-form-item label="截止日">
            <el-date-picker
              v-model="query.to_date"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="请选择结束日期"
              style="width: 150px"
              @change="onSearch"
            />
          </el-form-item>
          <el-form-item>
            <el-checkbox
              v-if="canApprove"
              v-model="query.mine"
              :disabled="!canApply"
              @change="onSearch"
            >
              只看本人
            </el-checkbox>
          </el-form-item>
          <el-form-item>
            <el-button data-list-query="search" @click="onSearch">查询</el-button>
            <el-button data-list-query="reset" @click="resetQuery"
              >重置</el-button
            >
          </el-form-item>
        </el-form>

        <ReListTable
          :list-heading="false"
          list-key="index-0"
          :list-refresh="loadData"
          v-loading="loading"
          :data="rows"
          border
          stripe
        >
          <el-table-column prop="leave_no" label="请假单号" min-width="150" />
          <el-table-column prop="teacher_name" label="请假人" min-width="110">
            <template #default="{ row }">
              {{ row.teacher_name || row.teacher_no || "—" }}
            </template>
          </el-table-column>
          <el-table-column prop="leave_type_label" label="类型" width="100">
            <template #default="{ row }">
              <span>{{ row.leave_type_label }}</span>
              <el-tag
                v-if="row.is_paid_leave"
                size="small"
                type="info"
                class="ml-1"
              >
                不扣薪
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="from_at" label="起止时间" min-width="240">
            <template #default="{ row }">
              {{ fmtDateTime(row.from_at) }} → {{ fmtDateTime(row.to_at) }}
            </template>
          </el-table-column>
          <el-table-column
            label="天数"
            width="80"
            align="right"
            prop="leave_days"
          />
          <el-table-column
            prop="item_count"
            label="受影响课次"
            width="120"
            align="center"
          >
            <template #default="{ row }">
              <span>{{ row.item_count }} 次</span>
            </template>
          </el-table-column>
          <el-table-column
            prop="arranged_count"
            label="已安排课次"
            width="120"
            align="center"
          >
            <template #header>
              <el-tooltip
                content="已指定代课、改自习或取消的课次数量；不代表调代课审批已通过。"
                placement="top"
              >
                <span>已安排课次</span>
              </el-tooltip>
            </template>
            <template #default="{ row }">
              <el-tag
                :type="
                  !row.item_count
                    ? 'info'
                    : row.arranged_count === row.item_count
                      ? 'success'
                      : 'warning'
                "
                size="small"
                >{{ row.arranged_count }} 次</el-tag
              >
            </template>
          </el-table-column>
          <el-table-column
            prop="status_label"
            label="状态"
            width="90"
            align="center"
          >
            <template #default="{ row }">
              <el-tag :type="statusTag[row.status_code]" size="small">
                {{ row.status_label }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="110" align="center">
            <template #default="{ row }">
              <el-button data-action="view" link type="primary" @click="openDetail(row.id)"
                >详情</el-button
              >
              <el-button
                data-action="view"
                v-if="canApprove && row.status_code === 'submitted'"
                link
                type="success"
                @click="openDetail(row.id)"
              >
                审批
              </el-button>
            </template>
          </el-table-column>
          <template #empty>
            <el-empty description="暂无教师请假记录" />
          </template>

          <template #list-actions
            ><el-button
              data-action="primary"
              v-if="canApply"
              type="primary"
              :icon="useRenderIcon(Plus)"
              @click="openCreate"
            >
              发起请假
            </el-button></template
          >

          <template #list-pagination
            ><ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              :total="total"
              class="mt-3"
              @current-change="loadData"
              @size-change="onSearch"
          /></template>
        </ReListTable>
      </section>
    </section>

    <!-- 发起请假 -->
    <el-dialog v-model="createVisible" :title="revisingId ? '修订请假' : '发起请假'" width="560px">
      <el-form label-width="90px">
        <el-form-item label="请假类型" required>
          <el-select v-model="createForm.leave_type_code" style="width: 100%">
            <el-option
              v-for="item in options?.leave_types || []"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="起止时间" required>
          <el-date-picker
            v-model="createForm.range"
            type="datetimerange"
            :disabled-date="pastLeaveDate"
            value-format="YYYY-MM-DDTHH:mm:ss"
            start-placeholder="开始时间"
            end-placeholder="结束时间"
            style="width: 100%"
            @change="onRangeChange"
          />
        </el-form-item>
        <el-form-item label="请假事由" required>
          <el-input
            v-model="createForm.reason"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            placeholder="如：外出参加继续教育"
          />
        </el-form-item>
      </el-form>
      <el-alert
        type="info"
        :closable="false"
        show-icon
        :title="revisingId
          ? '重新提交后交教务科审批，受影响课次将按当前课表重新计算，代课安排需重新填写。'
          : '提交后系统会按已发布课表列出受影响课次，并交教务科审批。'"
      />
      <template #footer>
        <el-button data-action="neutral" @click="createVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" @click="submitCreate">
          {{ revisingId ? "重新提交审批" : "提交审批" }}
        </el-button>
      </template>
    </el-dialog>

    <!-- 详情 + 代课安排 -->
    <el-drawer
      v-model="detailVisible"
      title="请假详情与代课安排"
      size="72%"
      append-to-body
    >
      <div v-loading="detailLoading" class="detail-body">
        <template v-if="detail">
          <el-descriptions :column="3" border>
            <el-descriptions-item label="请假单号">
              {{ detail.leave_no }}
            </el-descriptions-item>
            <el-descriptions-item label="请假人">
              {{ detail.teacher_name || detail.teacher_no }}
            </el-descriptions-item>
            <el-descriptions-item label="类型">
              {{ detail.leave_type_label }}
              <el-tag
                v-if="detail.is_paid_leave"
                size="small"
                type="info"
                class="ml-1"
              >
                不扣薪
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="起止时间" :span="2">
              {{ fmtDateTime(detail.from_at) }} →
              {{ fmtDateTime(detail.to_at) }}
            </el-descriptions-item>
            <el-descriptions-item label="天数">
              {{ detail.leave_days }} 天（按工作日计）
            </el-descriptions-item>
            <el-descriptions-item label="事由" :span="3">
              {{ detail.reason || "—" }}
            </el-descriptions-item>
            <el-descriptions-item label="状态">
              <el-tag :type="statusTag[detail.status_code]" size="small">
                {{ detail.status_label }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="审批意见" :span="2">
              {{ detail.review_note || "—" }}
            </el-descriptions-item>
          </el-descriptions>

          <section class="approval-progress">
            <h3>审批进度</h3>
            <el-timeline>
              <el-timeline-item v-if="detail.submitted_at" type="primary"
                :timestamp="fmtDateTime(detail.submitted_at)">
                {{ detail.teacher_name || "申请人" }}提交请假申请
              </el-timeline-item>
              <el-timeline-item
                :type="detail.status_code === 'approved' ? 'success' : detail.status_code === 'rejected' ? 'danger' : 'info'"
                :timestamp="detail.reviewed_at ? fmtDateTime(detail.reviewed_at)
                  : detail.status_code === 'withdrawn' && detail.updated_at ? fmtDateTime(detail.updated_at) : undefined">
                {{ detail.status_code === "submitted" ? "等待教务科审批"
                  : detail.status_code === "approved" ? "教务科已批准"
                  : detail.status_code === "rejected" ? "教务科已驳回"
                  : detail.status_code === "withdrawn" ? "申请人已撤回" : detail.status_label }}
              </el-timeline-item>
            </el-timeline>
          </section>

          <div class="section-heading">
            <h3>受影响课次与代课安排</h3>
            <span>
              共 {{ draftItems.length }} 节，已安排
              {{ arrangedCount }} 节<template v-if="pendingRequired > 0">
                ，<strong class="pending-text"
                  >{{ pendingRequired }} 节必须安排</strong
                ></template
              >
            </span>
          </div>

          <ReListTable
            list-key="index-1"
            :list-controls="false"
            :data="draftItems"
            border
            size="small"
            max-height="360"
          >
            <el-table-column
              prop="occurrence_date"
              label="上课日期"
              width="110"
            >
              <template #default="{ row }">{{ row.occurrence_date }}</template>
            </el-table-column>
            <el-table-column prop="weekday" label="星期" width="70">
              <template #default="{ row }">
                {{ weekdayNames[row.weekday || 1] }}
              </template>
            </el-table-column>
            <el-table-column prop="course_name" label="课程" min-width="140" />
            <el-table-column prop="class_name" label="班级" min-width="110" />
            <el-table-column
              prop="period_count"
              label="课时"
              width="70"
              align="center"
            >
              <template #default="{ row }">{{ row.period_count }}</template>
            </el-table-column>
            <el-table-column prop="arrange_label" label="处置方式" width="190">
              <template #default="{ row }">
                <el-select
                  v-if="canArrange"
                  v-model="row.arrange_code"
                  @change="arrangementChanged(row as TeacherLeaveItem)"
                  size="small"
                  style="width: 130px"
                >
                  <el-option label="听从安排" value="pending" />
                  <el-option label="代课" value="substitute" />
                  <el-option label="改自习" value="self_study" />
                  <el-option label="取消本节" value="cancel" />
                </el-select>
                <span v-else>{{ row.arrange_label }}</span>
              </template>
            </el-table-column>
            <el-table-column
              prop="substitute_teacher_name"
              label="代课教师"
              min-width="150"
            >
              <template #default="{ row }">
                <el-select
                    v-if="canArrange && row.arrange_code === 'substitute'"
                    v-model="row.substitute_teacher_id"
                    size="small"
                    filterable
                    placeholder="选择代课教师"
                    style="width: 100%"
                    @visible-change="
                      (visible) =>
                        visible && loadLessonCandidates(row as TeacherLeaveItem)
                    "
                  >
                      <el-option v-if="row.substitute_teacher_id && !rowCandidates(row).some(t => t.teacher_id === row.substitute_teacher_id)"
                        :value="row.substitute_teacher_id" :label="row.substitute_teacher_name || '当前安排'" disabled />
                      <el-option
                        v-for="t in rowCandidates(row)"
                      :key="t.teacher_id"
                      :label="`${t.teacher_name} · ${t.tags.join(' / ')}`"
                      :value="t.teacher_id"
                      ><span>{{ t.teacher_name }}</span
                      ><el-tag
                        v-for="tag in t.tags"
                        :key="tag"
                        size="small"
                        class="ml-1"
                        >{{ tag }}</el-tag
                      ></el-option
                    >
                  </el-select>
                <span v-else>{{ row.substitute_teacher_name || "—" }}</span>
              </template>
            </el-table-column>
            <el-table-column label="推荐" width="96" align="center">
              <template #default="{ row }">
                <el-button
                  data-action="primary"
                  v-if="canArrange && row.arrange_code !== 'cancel'"
                  link
                  type="primary"
                  :icon="useRenderIcon(Magic)"
                  @click="openRecommend(row)"
                >
                  推荐代课
                </el-button>
                <span v-else class="empty-value">—</span>
              </template>
            </el-table-column>
            <template #empty>
              <el-empty description="这段时间没有课次（未发布课表或无排课）" />
            </template>
          </ReListTable>

          <div class="drawer-footer erp-form-actions">
            <el-button v-if="detail.can_resubmit" type="primary" :disabled="saving" @click="openRevision(detail)">
              修订并重新提交
            </el-button>
            <el-button data-action="primary" v-if="canArrange" :loading="saving" @click="saveItems">
              保存代课安排
            </el-button>
            <el-button
              data-action="warning"
              v-if="canApprove && detail.status_code === 'submitted'"
              type="danger"
              plain
              :loading="saving"
              @click="reject"
            >
              驳回
            </el-button>
            <el-button
              data-action="success"
              v-if="canApprove && detail.status_code === 'submitted'"
              type="primary"
              :loading="saving"
              @click="approve"
            >
              批准并生成调代课单
            </el-button>
            <el-button
              data-action="warning"
              v-if="detail.can_withdraw"
              :loading="saving"
              @click="withdraw"
            >
              撤回
            </el-button>
          </div>
        </template>
      </div>
    </el-drawer>

    <!-- 代课推荐 -->
    <el-dialog
      v-model="recVisible"
      title="代课教师推荐"
      width="760px"
      append-to-body
    >
      <div v-loading="recLoading">
        <el-alert
          v-if="rec"
          type="info"
          :closable="false"
          show-icon
          class="mb-3"
          :title="`${rec.entry_label || ''}：同班同课程 → 同班 → 同年级同课程 → 其他同课程 → 同年级 → 其他空闲教师`"
        />

        <template v-if="rec && rec.candidates.length">
          <div class="section-heading">
            <h3>候选代课教师</h3>
            <span>共 {{ filteredCandidates.length }} 人可安排</span>
          </div>
          <el-form inline class="list-filters" @submit.prevent="recPage = 1">
            <el-form-item label="教师"><el-input v-model="recKeyword" placeholder="教师姓名或标签" clearable /></el-form-item>
            <el-form-item><el-button type="primary" native-type="submit">查询</el-button><el-button @click="resetCandidateSearch">重置</el-button></el-form-item>
          </el-form>
          <ReListTable
            list-key="index-2"
            :list-controls="false"
            :data="visibleCandidates"
            border
            size="small"
          >
            <el-table-column prop="teacher_name" label="教师" min-width="140" />
            <el-table-column label="推荐理由" min-width="260">
              <template #default="{ row }">
                <el-tag
                  v-for="(reason, index) in row.reasons"
                  :key="index"
                  size="small"
                  class="mr-1 mb-1"
                >
                  {{ reason }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column
              prop="busy_period_count"
              label="当天负载"
              width="90"
              align="center"
            >
              <template #default="{ row }">
                {{ row.busy_period_count }} 节
              </template>
            </el-table-column>
            <el-table-column label="操作" width="110" align="center">
              <template #default="{ row }">
                <el-button
                  data-action="primary"
                  link
                  type="primary"
                  @click="applyCandidate(row.teacher_id, row.teacher_name)"
                >
                  选他代课
                </el-button>
              </template>
            </el-table-column>
            <template #list-pagination>
              <ReListPagination v-model:current-page="recPage" v-model:page-size="recPageSize" :total="filteredCandidates.length"
                :page-sizes="[10, 20, 50, 100]" @size-change="recPage = 1" />
            </template>
          </ReListTable>
        </template>

        <el-empty
          v-else-if="rec && !recLoading"
          :description="rec?.suggestion || '没有可代课教师，建议改自习'"
        />

        <template v-if="rec && rec.excluded.length">
          <div class="section-heading">
            <h3>未进入候选的教师</h3>
            <span>说明为什么没推荐，便于核对</span>
          </div>
          <ReListTable
            list-key="index-3"
            :list-controls="false"
            :data="rec.excluded"
            border
            size="small"
            max-height="200"
          >
            <el-table-column prop="teacher_name" label="教师" width="140" />
            <el-table-column prop="reason" label="排除原因" min-width="200" />
          </ReListTable>
        </template>
      </div>
      <template #footer>
        <el-button
          data-action="primary"
          v-if="rec && (!rec.candidates.length || !recTarget?.arrange_code)"
          type="warning"
          @click="applySelfStudy"
        >
          无合适人选，改为自习
        </el-button>
        <el-button data-action="neutral" @click="recVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </main>

  </ReListPresentation>
</template>

<style scoped>
.leave-page {
  padding: 16px;
}

.detail-body {
  min-height: 200px;
}

.section-heading {
  display: flex;
  gap: 12px;
  align-items: baseline;
  justify-content: space-between;
  margin: 18px 0 8px;
}

.section-heading h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}

.section-heading span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.pending-text {
  color: var(--el-color-danger);
}

.approval-progress {
  margin: 20px 0;
}
.approval-progress h3 {
  margin: 0 0 14px;
  font-size: 15px;
}
.drawer-footer {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
  padding-top: 16px;
  margin-top: 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.score {
  color: var(--el-color-primary);
  font-size: 15px;
}

.empty-value {
  color: var(--el-text-color-placeholder);
}
</style>
