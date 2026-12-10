<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import {
  actStudentWarning,
  listStudentWarnings,
  saveStudentHelpPlan,
  studentWarningDetail,
  studentWarningOptions,
  type WarningDetail,
  type WarningTicket,
  type WarningPage,
} from "@plugins/edu/web/src/api/eduStudentWarning";

defineOptions({ name: "StudentWarningHelp" });
const route = useRoute(), router = useRouter();
const canList = computed(() => hasPerms("student_warning:list"));
// 业务通知统一传 id，预警列表和顶部摘要传 ticket_id。
const ticketId = computed(() => route.query.ticket_id || route.query.id);
const loading = ref(false),
  saving = ref(false),
  visible = ref(false);
const errorMessage = ref("");
const rows = ref<WarningTicket[]>([]),
  total = ref(0),
  current = ref<WarningDetail | null>(null);
const summary = ref<WarningPage["summary"]>({
  total: 0,
  pending: 0,
  following: 0,
  reviewing: 0,
  closed: 0,
});
const query = reactive({
  keyword: "",
  status: "",
  category: "",
  level: "",
  only_mine: false,
  only_overdue: false,
  only_unassigned: false,
  assignee_user_id: "",
  class_id: "",
  page: 1,
  page_size: 20,
});
const form = reactive({
  note: "",
  kind_code: "talk",
  assignee_user_id: "",
  is_goal_met: false,
  notify_parent: false,
  parent_message: "",
});
const plan = reactive({
  goal: "",
  criteria: "",
  start_date: "",
  review_date: "",
  measures: [] as {
    content: string;
    executor_user_id: string;
    due_date: string;
    is_required: boolean;
  }[],
});
const options = ref<{
  classes: { value: string; label: string }[];
  assignees: { value: string; label: string }[];
}>({ classes: [], assignees: [] });
const measureNotes = reactive<Record<string, string>>({});
const assignmentNote = ref("");
const verificationNote = ref("");
const resolutions = reactive<Record<string, string>>({});
const active = computed(() => current.value?.status_code !== "closed");
const editable = computed(() => active.value && current.value?.can_handle);
const canClose = computed(() => active.value && (current.value?.level === "高"
  ? current.value.can_review : current.value?.can_handle));
const closureBlockers = computed(() => current.value?.closure_blockers || []);
const unfinishedMeasureCount = computed(() => (current.value?.measures || []).filter(measure => !measure.completed_at).length);
const canRecordReview = computed(() => editable.value && current.value?.verified_note && current.value?.plan && current.value.measures.length);
const pendingScoreCount = computed(() => (current.value?.bases || []).filter(
  basis => resolutions[basis.id] && resolutions[basis.id] !== basis.resolution_score_id,
).length);
const reviewBeforeClose = computed(() => Boolean(editable.value && (pendingScoreCount.value || closureBlockers.value.length)));
const closeBlockers = computed(() => {
  if (!reviewBeforeClose.value) return closureBlockers.value;
  const blockers = [...(current.value?.review_close_blockers || [])];
  if (!form.is_goal_met) blockers.push("请确认本次帮扶目标已达成");
  if (!current.value?.is_ready_to_close && !pendingScoreCount.value)
    blockers.push("风险条件尚未消除，请关联后续及格成绩或等待补交、考勤恢复");
  return blockers;
});
const latestReview = computed(() => {
  const reviews = current.value?.reviews || [];
  return reviews[reviews.length - 1];
});
const kinds = [
  { value: "talk", label: "学生谈话" },
  { value: "parent", label: "家长沟通" },
  { value: "tutoring", label: "学习辅导" },
  { value: "homework", label: "作业督促" },
  { value: "other", label: "其他" },
];
function dateText(value?: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (number: number) => String(number).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
function report(error: unknown) {
  errorMessage.value = getHttpErrorMessage(error, "操作失败，请重试");
  message(errorMessage.value, {
    type: "error",
    duration: 5000,
    showClose: true,
  });
}
async function load(reset = false) {
  if (reset) query.page = 1;
  loading.value = true;
  try {
    const params = Object.fromEntries(
      Object.entries(query).filter(([, value]) => value !== ""),
    );
    const { data } = await listStudentWarnings(params);
    rows.value = data.list;
    total.value = data.total;
    summary.value = data.summary;
  } catch (error) {
    report(error);
  } finally {
    loading.value = false;
  }
}
function recordText(content: string) {
  const labels: Record<string, string> = { assign: "分派/转派", verify: "核实问题", follow: "记录跟进", review: "阶段复查", close: "达标结案", exception_close: "主管特殊结案", invalidate: "误报作废", complete_measure: "登记措施执行" };
  return content.replace(/^(assign|verify|follow|review|close|exception_close|invalidate|complete_measure)(?=：|:|（)/, key => labels[key]);
}
async function open(id: string, preserveScoreSelections = false, preservePlan = preserveScoreSelections) {
  errorMessage.value = "";
  // 同单操作刷新时保留未提交计划；保存计划成功后才接受服务端版本。
  const draft = preservePlan && current.value?.id === id ? JSON.parse(JSON.stringify(plan)) : null;
  const selected: Record<string, string> = preserveScoreSelections && current.value?.id === id ? { ...resolutions } : {};
  try {
    const { data } = await studentWarningDetail(id);
    current.value = data;
    assignmentNote.value = "";
    verificationNote.value = "";
    visible.value = true;
    form.note = "";
    form.assignee_user_id = data.assignee_user_id || "";
    form.is_goal_met = Boolean(data.latest_review_is_current && data.reviews[data.reviews.length - 1]?.is_goal_met);
    form.notify_parent = false;
    form.parent_message = "";
    Object.keys(resolutions).forEach((key) => delete resolutions[key]);
    data.bases.forEach((item) => {
      if (selected[item.id] && item.score_options?.some(option => option.value === selected[item.id]))
        resolutions[item.id] = selected[item.id];
      else if (item.resolution_score_id)
        resolutions[item.id] = item.resolution_score_id;
    });
    const today = new Date(),
      review = new Date();
    review.setDate(review.getDate() + (data.rule_snapshot.review_days || 14));
    const day = (date: Date) =>
      `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
    Object.assign(
      plan,
      data.plan || {
        goal: "",
        criteria: "",
        start_date: day(today),
        review_date: day(review),
      },
      { measures: [] },
      ...(draft ? [draft] : []),
    );
  } catch (error) {
    report(error);
  }
}
async function act(action: string, measure_id?: string) {
  if (!current.value) return;
  errorMessage.value = "";
  if (action === "rejudge" && pendingScoreCount.value)
    return message("新选成绩尚未保存，请点击“达标结案”或“保存成绩并复查”；重新核验只检查已保存数据", { type: "warning" });
  const note = action === "assign" ? assignmentNote.value : action === "verify" ? verificationNote.value : action === "complete_measure" ? (measureNotes[measure_id || ""] || "") : form.note;
  if (action !== "rejudge" && !note.trim())
    return message("请填写本次处理说明", { type: "warning" });
  saving.value = true;
  try {
    const { data } = await actStudentWarning({
      name: current.value.name,
      action,
      note,
      kind_code: form.kind_code,
      assignee_user_id: form.assignee_user_id || undefined,
      measure_id,
      is_goal_met: form.is_goal_met,
      review_before_close: action === "close" && reviewBeforeClose.value,
      notify_parent: action === "follow" && form.notify_parent,
      parent_message: form.parent_message,
      resolutions:
        action === "review" || action === "close" && reviewBeforeClose.value
          ? Object.entries(resolutions)
              .filter(([, value]) => value)
              .map(([basis_id, score_id]) => ({ basis_id, score_id }))
          : [],
    });
    const passed = data.status_code === "reviewing";
    message(action === "review"
      ? (passed ? "复查已通过，可办理达标结案" : "复查已保存，尚未通过，请查看结案缺项")
      : (action === "close" ? "已达标结案" : "已保存"), { type: action === "review" && !passed ? "warning" : "success" });
    await open(current.value.id, action !== "review" && action !== "close");
    await load();
  } catch (error) {
    report(error);
  } finally {
    saving.value = false;
  }
}
async function savePlan() {
  if (!current.value) return;
  errorMessage.value = "";
  if (!current.value.measures.length && !plan.measures.length)
    return report(new Error("计划至少需要一条帮扶措施，请点击“新增措施”填写内容、执行人和完成期限"));
  saving.value = true;
  try {
    await saveStudentHelpPlan(current.value.id, { ...plan });
    message("计划已保存", { type: "success" });
    await open(current.value.id, true, false);
    await load();
  } catch (error) {
    report(error);
  } finally {
    saving.value = false;
  }
}
function addMeasure() {
  plan.measures.push({
    content: "",
    executor_user_id: current.value?.assignee_user_id || "",
    due_date: plan.review_date,
    is_required: true,
  });
}
onMounted(async () => {
  if (!canList.value) return;
  try {
    options.value = (await studentWarningOptions()).data;
  } catch (error) {
    report(error);
  }
  await load();
  if (ticketId.value) await open(String(ticketId.value));
});
// 从顶部预警或总览打开另一张单时，路由可能复用当前页面。
watch(ticketId, (id) => {
  if (canList.value && id && String(id) !== current.value?.id) open(String(id));
});
function searchList() {
  return load(true);
}

function resetList() {
  Object.assign(query, {
    keyword: "",
    status: "",
    category: "",
    level: "",
    only_mine: false,
    only_overdue: false,
    only_unassigned: false,
    assignee_user_id: "",
    class_id: ""
  });
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <main v-if="canList" v-loading="loading" class="warning-page list-page list-presentation-container">
    <div class="stats">
      <el-card
        v-for="item in [
          { label: '待核实', value: summary.pending },
          { label: '帮扶中', value: summary.following },
          { label: '待结案', value: summary.reviewing },
          { label: '已关闭', value: summary.closed },
        ]"
        :key="item.label"
        shadow="never"
        >{{ item.label }} <strong>{{ item.value }}</strong></el-card
      >
    </div>
    <section class="list-section">
      <ReListHeading data-list-key="index-0">
        <template #title>学业预警与帮扶</template>
      </ReListHeading>
      <section class="list-query-panel">
        <div class="filters list-filters">
          <el-input
            v-model="query.keyword"
            clearable
            placeholder="请输入学生、班级或单号"
            style="width: 220px"
            @keyup.enter="searchList"
          />
          <el-select
            v-model="query.status"
            clearable
            placeholder="请选择状态"
            style="width: 130px"
            ><el-option
              v-for="(label, code) in {
                open: '待核实',
                following: '帮扶中',
                reviewing: '待结案',
                closed: '已关闭',
              }"
              :key="code"
              :label="label"
              :value="code"
          /></el-select>
          <el-select
            v-model="query.category"
            clearable
            placeholder="请选择预警类型"
            style="width: 130px"
            ><el-option
              v-for="label in ['出勤', '学业', '作业']"
              :key="label"
              :label="label"
              :value="label"
          /></el-select>
          <el-select
            v-model="query.level"
            clearable
            placeholder="请选择等级"
            style="width: 100px"
            ><el-option
              v-for="label in ['高', '中']"
              :key="label"
              :label="label"
              :value="label"
          /></el-select>
          <el-select
            v-model="query.class_id"
            clearable
            placeholder="请选择班级"
            style="width: 150px"
            ><el-option
              v-for="option in options.classes"
              :key="option.value"
              :value="option.value"
              :label="option.label"
          /></el-select>
          <el-select
            v-model="query.assignee_user_id"
            clearable
            placeholder="请选择责任人"
            style="width: 130px"
            ><el-option
              v-for="option in options.assignees"
              :key="option.value"
              :value="option.value"
              :label="option.label"
          /></el-select>
          <el-checkbox v-model="query.only_mine">我负责的</el-checkbox
          ><el-checkbox v-model="query.only_overdue">已超期</el-checkbox
          ><el-checkbox v-model="query.only_unassigned">待分派</el-checkbox>
          <div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchList"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetList">重置</el-button>
          </div>
        </div>
        <ReListTable :list-heading="false" list-key="index-0" :list-refresh="load" :data="rows" stripe
          ><el-table-column
            prop="student_name"
            label="学生"
            min-width="100"
          /><el-table-column
            prop="student_group"
            label="班级"
            min-width="120"
          /><el-table-column
            prop="rule_title"
            label="规则"
            min-width="130"
          /><el-table-column
            prop="level"
            label="等级"
            width="65"
          /><el-table-column
            prop="status"
            label="状态"
            width="100"
          /><el-table-column prop="owner_name" label="责任人" min-width="100"
            ><template #default="{ row }">{{
              row.assignee_user_id ? row.owner_name : "待分派"
            }}</template> </el-table-column
          ><el-table-column prop="deadline" label="截止时间" min-width="160"
            ><template #default="{ row }"
              ><span :class="{ overdue: row.is_overdue }"
                >{{ dateText(row.deadline)
                }}{{ row.is_overdue ? " · 超期" : "" }}</span
              ></template
            ></el-table-column
          ><el-table-column label="操作" width="100"
            ><template #default="{ row }"
              ><el-button data-action="view" link type="primary" @click="open(row.id)"
                >查看帮扶</el-button
              ></template
            ></el-table-column
          >

          <template #list-actions
            ><el-button
              data-action="neutral"
              @click="router.push('/risk-warning/rules?domain=education')"
              >预警规则</el-button
            ></template
          >

          <template #list-pagination
            ><ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              :total="total"
              @current-change="load()"
          /></template>
        </ReListTable>
      </section>
    </section>
    <el-drawer v-model="visible" title="预警帮扶详情" size="min(900px, 96vw)">
      <template v-if="current">
        <el-alert
          v-if="errorMessage"
          :title="errorMessage"
          type="error"
          :closable="false"
          show-icon
          class="mb-3"
        />
        <el-alert
          title="核实问题 → 制定计划和措施 → 跟进、执行 → 达标结案"
          description="达标结案会同时保存新成绩和复查记录，无须先单独登记复查。也可单独复查，未通过时继续帮扶。"
          type="info"
          :closable="false"
          class="mb-3"
        />
        <el-descriptions :column="2" border
          ><el-descriptions-item label="学生"
            >{{ current.student_name }} ·
            {{ current.student_group }}</el-descriptions-item
          ><el-descriptions-item label="状态">{{
            current.status
          }}</el-descriptions-item
          ><el-descriptions-item label="规则">{{
            current.rule_title
          }}</el-descriptions-item
          ><el-descriptions-item label="责任人">{{
            current.assignee_user_id ? current.owner_name : "待分派"
          }}</el-descriptions-item></el-descriptions
        >
        <p
          v-if="
            !current.assignee_user_id &&
            current.owner_name &&
            current.owner_name !== '待分派'
          "
        >
          原记录负责人：{{ current.owner_name }}（尚未关联账号，请重新分派）。
        </p>
        <h3>触发依据</h3>
        <el-alert
          :closable="false"
          :title="current.ai.summary"
          :type="current.is_ready_to_close ? 'success' : 'warning'"
        />
        <el-alert
          v-if="pendingScoreCount"
          type="info"
          :closable="false"
          show-icon
          class="mt-3"
          :title="`已选择 ${pendingScoreCount} 条新成绩，尚未保存`"
          description="确认目标已达成后可直接点击“达标结案”，一次保存成绩、复查并结案；也可单独保存成绩并复查。"
        />
        <div v-for="basis in current.bases" :key="basis.id" class="basis">
          <span
            >{{ basis.description_snapshot }} ·
            {{
              resolutions[basis.id] &&
              resolutions[basis.id] !== basis.resolution_score_id
                ? "新选择待保存"
                : basis.is_resolved
                  ? "已消除"
                  : "待处理"
            }}</span
          ><el-select
            v-if="editable && basis.score_id"
            v-model="resolutions[basis.id]"
            :clearable="!basis.resolution_score_id"
            placeholder="选择后续同课程及格成绩（可跨学期）"
            style="width: 100%"
            ><el-option
              v-for="option in basis.score_options || []"
              :key="option.value"
              :label="option.label"
              :value="option.value"
          /></el-select>
        </div>
        <p v-if="!current.bases.length">
          旧预警尚未补齐来源，请重新核验；无法恢复来源时由主管核实后处理。
        </p>
        <p>核实说明：{{ current.verified_note || "尚未核实" }}</p>
        <h3 v-if="active && current.can_assign">责任分派</h3>
        <div v-if="active && current.can_assign" class="filters">
          <el-input
            v-model="assignmentNote"
            placeholder="分派或转派原因（必填，不代表完成核实）"
          />
          <el-select
            v-model="form.assignee_user_id"
            placeholder="选择主责任人"
            filterable
            empty-text="暂无符合条件的账号"
            style="width: 240px"
            ><el-option
              v-for="option in current.assignees"
              :key="option.value"
              :label="option.label"
              :value="option.value" /></el-select
          ><el-button
            data-action="edit"
            :loading="saving"
            :disabled="!current.assignees.length || !form.assignee_user_id"
            @click="act('assign')"
            >分派 / 转派</el-button
          >
        </div>
        <el-alert
          v-if="active && current.can_assign && !current.assignees.length"
          title="本组织暂无可分派账号。请在角色管理配置教师的学业预警查询、帮扶处理权限及组织或关联数据范围，并确认账号已启用。"
          type="warning"
          :closable="false"
          class="mb-3"
        />
        <section v-if="active && !current.verified_note">
          <h3>第一步：核实问题</h3>
          <template v-if="editable">
            <el-input
              v-model="verificationNote"
              type="textarea"
              placeholder="核实结果与说明（必填）"
            />
            <el-button data-action="primary" type="primary" :loading="saving" @click="act('verify')"
              >确认问题，进入帮扶</el-button
            >
          </template>
          <p v-else>
            下一步：{{
              current.assignee_user_id
                ? `由 ${current.owner_name} 登录并核实问题；分派不代表已核实。`
                : "请先分派主责任人。"
            }}
          </p>
        </section>
        <h3>帮扶计划</h3>
        <el-alert
          v-if="active && !editable"
          :closable="false"
          type="info"
          :title="
            current.assignee_user_id
              ? '由当前主责任人维护帮扶计划；措施执行人可登记本人措施的执行结果。'
              : '请先分派主责任人，再由责任人核实问题、制定帮扶计划。'
          "
          class="mb-3"
        />
        <p v-else-if="active && !current.verified_note">
          请先在上方填写核实说明并点击“确认问题”，再保存帮扶计划。
        </p>
        <el-form
          label-position="top"
          :disabled="!editable || !current.verified_note || saving"
          ><el-form-item label="帮扶目标"
            ><el-input
              v-model="plan.goal"
              type="textarea"
              maxlength="2000" /></el-form-item
          ><el-form-item label="达标条件"
            ><el-input v-model="plan.criteria" type="textarea" maxlength="2000"
          /></el-form-item>
          <div class="filters">
            <el-form-item label="开始日期"
              ><el-date-picker
                v-model="plan.start_date"
                value-format="YYYY-MM-DD" /></el-form-item
            ><el-form-item label="复查日期"
              ><el-date-picker
                v-model="plan.review_date"
                value-format="YYYY-MM-DD"
            /></el-form-item>
          </div>
          <div
            v-for="(measure, index) in plan.measures"
            :key="index"
            class="basis"
          >
            <el-input
              v-model="measure.content"
              placeholder="新增措施内容"
              maxlength="1000"
            />
            <div class="filters">
              <el-select v-model="measure.executor_user_id" placeholder="执行人"
                ><el-option
                  v-for="option in current.assignees"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value" /></el-select
              ><el-date-picker
                v-model="measure.due_date"
                value-format="YYYY-MM-DD"
              /><el-checkbox v-model="measure.is_required">计划必需</el-checkbox
              ><el-button
                data-list-action="delete"
                @click="plan.measures.splice(index, 1)"
                >移除新增项</el-button
              >
            </div>
          </div>
          <div v-if="editable && current.verified_note" class="filters">
            <el-button data-list-action="create" @click="addMeasure"
              >新增措施</el-button
            ><el-button data-action="primary" type="primary" @click="savePlan"
              >保存目标及新增措施</el-button
            >
          </div>
        </el-form>
        <el-alert
          v-if="unfinishedMeasureCount"
          :closable="false"
          type="info"
          class="mt-3"
          :title="`尚有 ${unfinishedMeasureCount} 条措施未完成`"
          :description="
            active
              ? '成绩及帮扶目标达标后即可结案；未完成措施保留原状态，不要求补做或登记为已完成。'
              : '本单已结案；以下未完成措施保留原状态，未自动登记为已完成。'
          "
        />
        <div
          v-for="measure in current.measures"
          :key="measure.id"
          class="basis"
        >
          <strong>{{ measure.content }}</strong>
          <p>
            {{ measure.executor_name }} · {{ measure.due_date }} ·
            {{ measure.is_required ? "计划必需" : "可选" }} ·
            {{ measure.completed_at ? "已完成" : "未完成" }}
          </p>
          <p v-if="measure.result_note">执行结果：{{ measure.result_note }}</p>
          <el-input
            v-if="active && !measure.completed_at && measure.can_complete"
            v-model="measureNotes[measure.id]"
            type="textarea"
            placeholder="本条措施的执行结果（必填）"
          />
          <el-button
            data-action="primary"
            v-if="active && !measure.completed_at && measure.can_complete"
            :loading="saving"
            @click="act('complete_measure', measure.id)"
            >登记本条措施完成</el-button
          >
        </div>
        <h3>操作与跟进记录</h3>
        <el-timeline
          ><el-timeline-item
            v-for="(item, index) in current.followups"
            :key="index"
            :timestamp="dateText(item.date)"
            >{{ item.visitor }}：{{
              recordText(item.content)
            }}</el-timeline-item
          ></el-timeline
        >
        <div v-for="item in current.reviews" :key="item.id" class="basis">
          复查 {{ dateText(item.created_at) }}：{{ item.note }}
          <p>
            目标{{ item.is_goal_met ? "已达成" : "未达成" }} · 风险条件{{
              item.is_source_resolved ? "已消除" : "未消除"
            }}
          </p>
        </div>
        <div
          v-if="active && current.verified_note && current.plan"
          class="basis"
        >
          <strong>{{
            closeBlockers.length
              ? "达标结案还需完成"
              : reviewBeforeClose
                ? "可直接达标结案，提交时自动保存成绩并复查"
                : "复查已通过，可办理结案"
          }}</strong>
          <ul v-if="closeBlockers.length">
            <li v-for="blocker in closeBlockers" :key="blocker">
              {{ blocker }}
            </li>
          </ul>
          <p v-else-if="current.level === '高'">
            高等级预警须由具备复核权限的主管结案。
          </p>
          <p v-if="latestReview">
            最近已保存复查：{{
              latestReview.is_goal_met ? "目标已达成" : "目标未达成"
            }}，{{
              latestReview.is_source_resolved ? "风险已消除" : "风险未消除"
            }}；{{
              current.latest_review_is_current
                ? "记录未过期"
                : "业务内容已更新，需要重新复查"
            }}
          </p>
          <p v-if="pendingScoreCount">
            最近复查不含本次新选成绩；点击“达标结案”时将按新成绩重新核验，条件全部满足后结案。
          </p>
          <p v-if="current.can_review">
            主管特殊结案可豁免目标达成和风险消除，仍须完成计划、必需措施及有效复查，并说明特殊原因。
          </p>
        </div>
        <template
          v-if="
            active &&
            (editable ||
              current.can_assign ||
              current.can_review ||
              current.can_execute)
          "
        >
          <h3>本次处理</h3>
          <el-input
            v-model="form.note"
            type="textarea"
            :rows="3"
            maxlength="2000"
            placeholder="本次核实、执行结果、跟进或复查说明（必填）"
          />
          <template v-if="editable"
            ><div class="filters">
              <el-select v-model="form.kind_code"
                ><el-option
                  v-for="kind in kinds"
                  :key="kind.value"
                  :label="kind.label"
                  :value="kind.value" /></el-select
              ><el-checkbox v-model="form.is_goal_met"
                >确认帮扶目标已达成（复查或达标结案时使用）</el-checkbox
              >
            </div>
            <el-checkbox v-model="form.notify_parent"
              >保存跟进时通知家长</el-checkbox
            ><el-input
              v-if="form.notify_parent"
              v-model="form.parent_message"
              type="textarea"
              maxlength="1000"
              placeholder="单独填写确认可向家长公开的沟通内容，内部记录不会直接发送"
          /></template>
          <div class="filters">
            <template v-if="editable"
              ><el-button
                data-action="primary"
                :disabled="!current.verified_note"
                :loading="saving"
                @click="act('follow')"
                >保存跟进</el-button
              ><el-button data-action="primary" :loading="saving" @click="act('rejudge')"
                >重新核验</el-button
              ><el-button
                data-action="primary"
                type="primary"
                :loading="saving"
                :disabled="!canRecordReview"
                @click="act('review')"
                >{{
                  pendingScoreCount ? "保存成绩并复查" : "登记复查"
                }}</el-button
              ></template
            ><el-button
              data-action="success"
              v-if="canClose"
              type="success"
              :loading="saving"
              :disabled="
                closeBlockers.length > 0 || (!editable && pendingScoreCount > 0)
              "
              @click="act('close')"
              >达标结案</el-button
            ><template v-if="current.can_review"
              ><el-button
                data-action="success"
                :loading="saving"
                :disabled="
                  Boolean(current.exception_close_blockers?.length) ||
                  pendingScoreCount > 0
                "
                @click="act('exception_close')"
                >主管特殊结案</el-button
              ><el-button
                data-action="danger"
                type="danger"
                plain
                :loading="saving"
                @click="act('invalidate')"
                >核实误报作废</el-button
              ></template
            >
          </div>
        </template>
        <el-alert
          v-if="current.close_note"
          :closable="false"
          :title="`结案说明：${current.close_note}`"
          type="info"
        />
      </template>
    </el-drawer>
  </main>
  <el-empty
    v-else
    description="暂无学业预警与帮扶查询权限，请联系管理员授权后重新登录"
  />

  </ReListPresentation>
</template>
<style scoped>
.warning-page {
  padding: 20px;
  display: grid;
  gap: 18px;
}
.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.header h2 {
  margin: 0;
}
.header p {
  color: var(--el-text-color-secondary);
}
.stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
}
.stats strong {
  font-size: 26px;
  margin-left: 16px;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin: 14px 0;
}
.basis {
  padding: 12px 0;
  border-bottom: 1px solid var(--el-border-color-light);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.overdue {
  color: var(--el-color-danger);
}
h3 {
  margin-top: 26px;
}
.el-pagination {
  margin-top: 18px;
}
@media (max-width: 700px) {
  .stats {
    grid-template-columns: repeat(2, 1fr);
  }
  .warning-page {
    padding: 10px;
  }
  .header {
    align-items: flex-start;
  }
}
</style>
