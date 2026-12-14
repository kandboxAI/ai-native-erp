<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import { hasPermission, showApiError } from "@/utils/permissions";
import {
  listStudentWarnings,
  studentWarningDetail,
  actStudentWarning,
  saveStudentHelpPlan,
  type WarningTicket,
  type WarningDetail,
} from "@plugins/edu/miniprogram/src/api/eduStudentWarning";
const rows = ref<WarningTicket[]>([]),
  total = ref(0),
  page = ref(1),
  loading = ref(false),
  saving = ref(false);
const current = ref<WarningDetail | null>(null),
  onlyMine = ref(true),
  onlyOverdue = ref(false),
  onlyUnassigned = ref(false),
  keyword = ref("");
const statusIndex = ref(0),
  categoryIndex = ref(0);
const statuses = [
  { value: "", label: "全部状态" },
  { value: "open", label: "待核实" },
  { value: "following", label: "帮扶中" },
  { value: "reviewing", label: "待结案" },
  { value: "closed", label: "已关闭" },
];
const categories = ["全部类型", "出勤", "学业", "作业"];
const kinds = [
  { value: "talk", label: "学生谈话" },
  { value: "parent", label: "家长沟通" },
  { value: "tutoring", label: "学习辅导" },
  { value: "homework", label: "作业督促" },
  { value: "other", label: "其他" },
];
const form = reactive({
  note: "",
  assigneeIndex: 0,
  kindIndex: 0,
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
function dateText(value?: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (number: number) => String(number).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
const eventValue = (event: unknown): string =>
  String((event as { detail: { value: unknown } }).detail.value);
const eventChecked = (event: unknown): boolean =>
  Boolean((event as { detail: { value: unknown } }).detail.value);
const pickerIndex = (event: { detail: { value: string | number } }) =>
  Number(event.detail.value);
async function load(more = false) {
  if (loading.value || !hasPermission("student_warning:list")) return;
  loading.value = true;
  const nextPage = more ? page.value + 1 : 1;
  try {
    const data = await listStudentWarnings({
      keyword: keyword.value,
      status: statuses[statusIndex.value]?.value || "",
      category: categoryIndex.value ? categories[categoryIndex.value] : "",
      only_mine: onlyMine.value,
      only_overdue: onlyOverdue.value,
      only_unassigned: onlyUnassigned.value,
      page: nextPage,
      page_size: 20,
    });
    rows.value = more ? [...rows.value, ...data.list] : data.list;
    total.value = data.total;
    page.value = nextPage;
  } catch (error) {
    showApiError(error);
  } finally {
    loading.value = false;
  }
}
function recordText(content: string) {
  const labels: Record<string, string> = { assign: "分派/转派", verify: "核实问题", follow: "记录跟进", review: "阶段复查", close: "达标结案", exception_close: "主管特殊结案", invalidate: "误报作废", complete_measure: "登记措施执行" };
  return content.replace(/^(assign|verify|follow|review|close|exception_close|invalidate|complete_measure)(?=：|:|（)/, key => labels[key] || key);
}
async function open(id: string, preserveScoreSelections = false, preservePlan = preserveScoreSelections) {
  // 同单操作刷新时保留未提交计划；保存计划成功后才接受服务端版本。
  const draft = preservePlan && current.value?.id === id ? JSON.parse(JSON.stringify(plan)) : null;
  const selected: Record<string, string> = preserveScoreSelections && current.value?.id === id ? { ...resolutions } : {};
  try {
    const data = await studentWarningDetail(id);
    current.value = data;
    assignmentNote.value = "";
    verificationNote.value = "";
    form.note = "";
    form.is_goal_met = Boolean(data.latest_review_is_current && data.reviews[data.reviews.length - 1]?.is_goal_met);
    form.notify_parent = false;
    form.parent_message = "";
    form.assigneeIndex = Math.max(
      0,
      data.assignees.findIndex((item) => item.value === data.assignee_user_id),
    );
    const date = new Date(),
      later = new Date();
    later.setDate(later.getDate() + (data.rule_snapshot.review_days || 14));
    const day = (value: Date) =>
      `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`;
    Object.assign(
      plan,
      data.plan || {
        goal: "",
        criteria: "",
        start_date: day(date),
        review_date: day(later),
      },
      { measures: [] },
      ...(draft ? [draft] : []),
    );
    Object.keys(resolutions).forEach((key) => delete resolutions[key]);
    data.bases.forEach((item) => {
      const selectedId = selected[item.id];
      if (selectedId && item.score_options?.some(option => option.value === selectedId))
        resolutions[item.id] = selectedId;
      else if (item.resolution_score_id)
        resolutions[item.id] = item.resolution_score_id;
    });
  } catch (error) {
    showApiError(error);
  }
}
async function act(action: string, measure_id?: string) {
  if (!current.value || saving.value) return;
  if (action === "rejudge" && pendingScoreCount.value)
    return uni.showToast({ title: "新选成绩尚未保存，请点击“达标结案”或“保存成绩并复查”", icon: "none" });
  const note = action === "assign" ? assignmentNote.value : action === "verify" ? verificationNote.value : action === "complete_measure" ? (measureNotes[measure_id || ""] || "") : form.note;
  if (action !== "rejudge" && !note.trim())
    return uni.showToast({ title: "请填写本次处理说明", icon: "none" });
  saving.value = true;
  try {
    const data = await actStudentWarning({
      name: current.value.name,
      action,
      note,
      assignee_user_id:
        action === "assign"
          ? current.value.assignees[form.assigneeIndex]?.value
          : undefined,
      measure_id,
      kind_code: kinds[form.kindIndex]?.value || "other",
      is_goal_met: form.is_goal_met,
      review_before_close: action === "close" && reviewBeforeClose.value,
      notify_parent: action === "follow" && form.notify_parent,
      parent_message: form.parent_message,
      resolutions:
        action === "review" || action === "close" && reviewBeforeClose.value
          ? Object.entries(resolutions)
              .filter(([, score]) => score)
              .map(([basis_id, score_id]) => ({ basis_id, score_id }))
          : [],
    });
    const passed = data.status_code === "reviewing";
    uni.showToast({ title: action === "review"
      ? (passed ? "复查已通过，可达标结案" : "复查已保存，尚未通过") : (action === "close" ? "已达标结案" : "已保存"),
      icon: action === "review" && !passed ? "none" : "success" });
    await open(current.value.id, action !== "review" && action !== "close");
    await load();
  } catch (error) {
    showApiError(error);
  } finally {
    saving.value = false;
  }
}
function addMeasure() {
  if (current.value)
    plan.measures.push({
      content: "",
      executor_user_id: current.value.assignee_user_id || "",
      due_date: plan.review_date,
      is_required: true,
    });
}
async function savePlan() {
  if (!current.value || saving.value) return;
  if (!current.value.measures.length && !plan.measures.length)
    return uni.showToast({ title: "计划至少需要一条帮扶措施，请先新增措施", icon: "none" });
  saving.value = true;
  try {
    await saveStudentHelpPlan(current.value.id, { ...plan });
    uni.showToast({ title: "计划已保存", icon: "success" });
    await open(current.value.id, true, false);
    await load();
  } catch (error) {
    showApiError(error);
  } finally {
    saving.value = false;
  }
}
function selectScore(
  id: string,
  event: { detail: { value: string | number } },
) {
  resolutions[id] =
    current.value?.bases.find((basis) => basis.id === id)?.score_options?.[pickerIndex(event)]?.value || "";
}
onLoad(async (options) => {
  await load();
  if (options?.ticket_id && hasPermission("student_warning:list"))
    await open(String(options.ticket_id));
});
</script>
<template>
  <view class="page">
    <view class="hero"
      ><text class="title">学业预警与帮扶</text
      ><text>核实问题 · 落实措施 · 复查结案</text></view
    >
    <text v-if="!hasPermission('student_warning:list')"
      >暂无预警帮扶查询权限</text
    >
    <template v-else>
      <view class="card"
        ><input
          v-model="keyword"
          class="field"
          placeholder="学生、班级或单号"
        /><view class="filters"
          ><picker
            :range="statuses.map((item) => item.label)"
            :value="statusIndex"
            @change="statusIndex = pickerIndex($event)"
            ><view
              >{{ statuses[statusIndex]?.label || "全部状态" }} ▾</view
            ></picker
          ><picker
            :range="categories"
            :value="categoryIndex"
            @change="categoryIndex = pickerIndex($event)"
            ><view>{{ categories[categoryIndex] }} ▾</view></picker
          ></view
        ><view class="toggle"
          ><text>我负责的</text
          ><switch
            :checked="onlyMine"
            @change="onlyMine = eventChecked($event)" /></view
        ><view class="toggle"
          ><text>只看超期</text
          ><switch
            :checked="onlyOverdue"
            @change="onlyOverdue = eventChecked($event)" /></view
        ><view class="toggle"
          ><text>只看待分派</text
          ><switch
            :checked="onlyUnassigned"
            @change="
              onlyUnassigned = eventChecked($event);
              if (onlyUnassigned) onlyMine = false;
            " /></view
        ><button :loading="loading" @tap="load()">查询</button></view
      >
      <view v-for="row in rows" :key="row.id" class="card" @tap="open(row.id)"
        ><text class="title">{{ row.student_name }} · {{ row.rule_title }}</text
        ><text
          >{{ row.student_group }} · {{ row.level }} · {{ row.status }}</text
        ><text>责任人：{{ row.assignee_user_id ? row.owner_name : '待分派' }}</text
        ><text :class="{ overdue: row.is_overdue }"
          >截止：{{ dateText(row.deadline)
          }}{{ row.is_overdue ? " · 已超期" : "" }}</text
        ></view
      >
      <text v-if="!rows.length && !loading">暂无符合条件的预警</text
      ><button v-if="rows.length < total" :loading="loading" @tap="load(true)">
        加载更多
      </button>
    </template>
    <view v-if="current" class="mask"
      ><scroll-view scroll-y class="detail">
        <text>核实 → 计划与措施 → 跟进执行 → 达标结案；结案时自动保存新成绩并复查，也可单独登记阶段复查。</text>
        <view class="filters"
          ><text class="title"
            >{{ current.student_name }} · {{ current.status }}</text
          ><button size="mini" @tap="current = null">返回列表</button></view
        >
        <text
          >{{ current.student_group }} · {{ current.rule_title }} ·
          {{ current.assignee_user_id ? current.owner_name : '待分派' }}</text
        >
        <text v-if="!current.assignee_user_id && current.owner_name && current.owner_name !== '待分派'">
          原记录负责人：{{ current.owner_name }}（尚未关联账号，请重新分派）。
        </text>
        <view class="section">触发依据</view
        ><text>{{ current.ai.summary }}</text>
        <text v-if="pendingScoreCount">已选择 {{ pendingScoreCount }} 条新成绩，尚未保存。确认目标已达成后可直接“达标结案”，一次保存成绩、复查并结案；也可单独保存成绩并复查。</text>
        <view v-for="basis in current.bases" :key="basis.id" class="record"
          ><text
            >{{ basis.description_snapshot }} ·
            {{ resolutions[basis.id] && resolutions[basis.id] !== basis.resolution_score_id ? '新选择待保存' : (basis.is_resolved ? "已消除" : "待处理") }}</text
          ><picker
            v-if="editable && basis.score_id"
            :range="(basis.score_options || []).map((item) => item.label)"
            @change="selectScore(basis.id, $event)"
            ><view class="field"
              >{{
                basis.score_options?.find(
                  (item) => item.value === resolutions[basis.id],
                )?.label || "选择后续同课程及格成绩（可跨学期）"
              }}
              ▾</view
            ></picker
          ></view
        >
        <text>核实说明：{{ current.verified_note || "尚未核实" }}</text>
        <template v-if="active && current.can_assign"
          ><textarea v-model="assignmentNote" placeholder="分派或转派原因（必填，不代表核实）" /><picker
            :disabled="!current.assignees.length"
            :range="current.assignees.map((item) => item.label)"
            :value="form.assigneeIndex"
            @change="form.assigneeIndex = pickerIndex($event)"
            ><view class="field"
              >责任人：{{
                current.assignees[form.assigneeIndex]?.label ||
                "无符合权限的账号"
              }}
              ▾</view
            ></picker
          ><button
            :disabled="saving || !current.assignees.length"
            @tap="act('assign')"
          >
            分派 / 转派
          </button>
          <text v-if="!current.assignees.length">本组织暂无可分派账号。请在角色管理配置教师的学业预警查询、帮扶处理权限及组织或关联数据范围，并确认账号已启用。</text>
          </template
        >
        <view v-if="active && !current.verified_note">
          <view class="section">第一步：核实问题</view>
          <template v-if="editable"><textarea v-model="verificationNote" placeholder="核实结果与说明（必填）" /><button :disabled="saving" @tap="act('verify')">确认问题，进入帮扶</button></template>
          <text v-else>下一步：由 {{ current.owner_name || '待分派责任人' }} 核实问题；分派不代表已核实。</text>
        </view>
        <view class="section">帮扶计划</view>
        <textarea
          v-model="plan.goal"
          class="field"
          :disabled="!editable || !current.verified_note"
          maxlength="2000"
          placeholder="帮扶目标"
        /><textarea
          v-model="plan.criteria"
          class="field"
          :disabled="!editable || !current.verified_note"
          maxlength="2000"
          placeholder="可验证的达标条件"
        />
        <picker
          mode="date"
          :value="plan.start_date"
          :disabled="!editable || !current.verified_note"
          @change="plan.start_date = eventValue($event)"
          ><view class="field">开始：{{ plan.start_date }}</view></picker
        ><picker
          mode="date"
          :value="plan.review_date"
          :disabled="!editable || !current.verified_note"
          @change="plan.review_date = eventValue($event)"
          ><view class="field">复查：{{ plan.review_date }}</view></picker
        >
        <view
          v-for="(measure, index) in plan.measures"
          :key="index"
          class="record"
        >
          <textarea
            v-model="measure.content"
            class="field"
            maxlength="1000"
            placeholder="新增措施内容"
          /><picker
            :range="current.assignees.map((item) => item.label)"
            @change="
              measure.executor_user_id =
                current!.assignees[pickerIndex($event)]?.value || ''
            "
            ><view class="field"
              >执行人：{{
                current.assignees.find(
                  (item) => item.value === measure.executor_user_id,
                )?.label || "请选择"
              }}</view
            ></picker
          ><picker
            mode="date"
            :value="measure.due_date"
            @change="measure.due_date = eventValue($event)"
            ><view class="field">完成日期：{{ measure.due_date }}</view></picker
          ><view class="toggle"
            ><text>计划必需措施</text
            ><switch
              :checked="measure.is_required"
              @change="measure.is_required = eventChecked($event)" /></view
          ><button @tap="plan.measures.splice(index, 1)">
            移除新增措施
          </button></view
        >
        <view v-if="editable && current.verified_note" class="actions"
          ><button :disabled="saving" @tap="addMeasure">新增措施</button
          ><button :disabled="saving" class="primary" @tap="savePlan">
            保存计划及新增措施
          </button></view
        >
        <view v-if="unfinishedMeasureCount" class="record">
          <text>尚有 {{ unfinishedMeasureCount }} 条措施未完成。</text>
          <text>{{ active ? '成绩及目标达标即可结案；未完成措施保留原状态，无须补做或登记为已完成。' : '本单已结案，未完成措施保留原状态，未自动登记为已完成。' }}</text>
        </view>
        <view
          v-for="measure in current.measures"
          :key="measure.id"
          class="record"
          ><text>{{ measure.content }}</text
          ><text
            >{{ measure.executor_name }} · {{ measure.due_date }} ·
            {{ measure.is_required ? "计划必需" : "可选" }} ·
            {{ measure.completed_at ? "已完成" : "未完成" }}</text
          ><text>{{ measure.result_note }}</text
          ><textarea v-if="active && !measure.completed_at && measure.can_complete" v-model="measureNotes[measure.id]" placeholder="本条措施的执行结果（必填）" /><button
            v-if="active && !measure.completed_at && measure.can_complete"
            :disabled="saving"
            @tap="act('complete_measure', measure.id)"
          >
            登记本条措施完成
          </button></view
        >
        <view class="section">操作与跟进记录</view
        ><view
          v-for="(item, index) in current.followups"
          :key="index"
          class="record"
          ><text>{{ dateText(item.date) }} · {{ item.visitor }}</text
          ><text>{{ recordText(item.content) }}</text></view
        ><view v-for="item in current.reviews" :key="item.id" class="record"
          ><text>复查：{{ item.note }}</text
          ><text
            >目标{{ item.is_goal_met ? "已达成" : "未达成" }} · 条件{{
              item.is_source_resolved ? "已消除" : "未消除"
            }}</text
          ></view
        >
        <view v-if="active && current.verified_note && current.plan" class="record">
          <text>{{ closeBlockers.length ? '达标结案还需完成：' : (reviewBeforeClose ? '可直接达标结案，提交时自动保存成绩并复查。' : '复查已通过，可办理结案。') }}</text>
          <text v-for="blocker in closeBlockers" :key="blocker">· {{ blocker }}</text>
          <text v-if="!closeBlockers.length && current.level === '高'">高等级预警须由具备复核权限的主管结案。</text>
          <text v-if="latestReview">最近已保存复查：{{ latestReview.is_goal_met ? '目标已达成' : '目标未达成' }}，{{ latestReview.is_source_resolved ? '风险已消除' : '风险未消除' }}；{{ current.latest_review_is_current ? '记录未过期' : '需要重新复查' }}</text>
          <text v-if="pendingScoreCount">最近复查不含本次新选成绩，结案时将按新成绩重新核验。</text>
          <text v-if="current.can_review">主管特殊结案可豁免目标和风险条件，仍需计划、必需措施、有效复查及特殊原因。</text>
        </view>
        <template
          v-if="
            active &&
            (editable ||
              current.can_assign ||
              current.can_review ||
              current.can_execute)
          "
          ><view class="section">本次处理</view
          ><textarea
            v-model="form.note"
            class="field"
            maxlength="2000"
            placeholder="核实、执行、跟进或复查说明（必填）"
          /><template v-if="editable"
            ><picker
              :range="kinds.map((item) => item.label)"
              :value="form.kindIndex"
              @change="form.kindIndex = pickerIndex($event)"
              ><view class="field"
                >{{ kinds[form.kindIndex]?.label || "学生谈话" }} ▾</view
              ></picker
            ><view class="toggle"
              ><text>确认帮扶目标已达成（复查或达标结案时使用）</text
              ><switch
                :checked="form.is_goal_met"
                @change="form.is_goal_met = eventChecked($event)" /></view
            ><view class="toggle"
              ><text>保存跟进时通知家长</text
              ><switch
                :checked="form.notify_parent"
                @change="form.notify_parent = eventChecked($event)" /></view
            ><textarea
              v-if="form.notify_parent"
              v-model="form.parent_message"
              class="field"
              maxlength="1000"
              placeholder="单独填写确认可向家长公开的内容"
            /><view class="actions"
              ><button :disabled="saving || !current.verified_note" @tap="act('follow')">保存跟进</button
              ><button :disabled="saving" @tap="act('rejudge')">重新核验</button
              ><button :disabled="saving || !canRecordReview" @tap="act('review')">{{ pendingScoreCount ? '保存成绩并复查' : '登记复查' }}</button
              ></view
            ></template
          ><view v-if="canClose" class="actions">
            <button :disabled="saving || closeBlockers.length > 0 || (!editable && pendingScoreCount > 0)" class="primary" @tap="act('close')">达标结案</button>
          </view><view v-if="current.can_review" class="actions"
            ><button :disabled="saving || Boolean(current.exception_close_blockers?.length) || pendingScoreCount > 0" @tap="act('exception_close')">
              主管特殊结案</button
            ><button :disabled="saving" @tap="act('invalidate')">
              误报作废
            </button></view
          ></template
        >
        <text v-if="current.close_note"
          >结案说明：{{ current.close_note }}</text
        >
      </scroll-view></view
    >
  </view>
</template>
<style scoped>
.page {
  min-height: 100vh;
  background: #f4f6fa;
  padding: 16px;
  color: #243447;
}
.hero {
  padding: 22px;
  border-radius: 14px;
  background: #184e88;
  color: white;
  margin-bottom: 16px;
}
.hero text,
.card > text,
.detail > text,
.record text {
  display: block;
  margin: 8px 0;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.title {
  font-size: 18px;
  font-weight: 600;
}
.card {
  padding: 16px;
  border-radius: 12px;
  background: white;
  margin-bottom: 12px;
}
.filters,
.toggle,
.actions {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin: 12px 0;
}
.actions {
  flex-wrap: wrap;
  justify-content: flex-start;
}
.actions button {
  font-size: 14px;
  margin: 0;
}
.field {
  width: 100%;
  box-sizing: border-box;
  padding: 12px;
  border: 1px solid #dae0e8;
  border-radius: 8px;
  margin: 12px 0;
  font-size: 14px;
}
textarea.field {
  min-height: 90px;
}
input.field {
  height: 44px;
}
.overdue {
  color: #b42318;
}
.mask {
  position: fixed;
  inset: 0;
  background: #0006;
  display: flex;
  align-items: flex-end;
  z-index: 120;
}
.detail {
  height: 92vh;
  background: white;
  padding: 20px;
  box-sizing: border-box;
  padding-bottom: calc(32px + env(safe-area-inset-bottom));
}
.primary {
  background: #184e88;
  color: #fff;
}
.section {
  font-size: 17px;
  font-weight: 600;
  margin: 24px 0 12px;
}
.record {
  padding: 12px 0;
  border-bottom: 1px solid #e5e7eb;
}
</style>
