<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import { useUserStoreHook } from "@/store/modules/user";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import {
  actAttendanceReview, attendanceReviewDetail, attendanceReviewOptions,
  listAttendanceReviews, notifyReviewParent,
  type AttendanceReview, type AttendanceReviewAction, type AttendanceReviewDetail,
  type ReviewOptions, type ReviewSummary
} from "@plugins/edu/web/src/api/eduStudentAttendance";

const props = defineProps<{ sessionId?: string }>();
const emit = defineEmits<{ corrected: []; correctRecord: [row: AttendanceReviewDetail] }>();
const canCorrect = computed(() => useUserStoreHook().permissions.includes("attendance:update"));
const route = useRoute();
const rows = ref<AttendanceReview[]>([]), total = ref(0), loading = ref(false), saving = ref(false);
const current = ref<AttendanceReviewDetail | null>(null);
const summary = ref<ReviewSummary>({ pending_count: 0, overdue_count: 0, closed_count: 0, student_count: 0 });
const options = ref<ReviewOptions>({ classes: [], statuses: [], issues: [], conclusions: [], sources: [], actions: [], attendance_statuses: [] });
const query = reactive({ keyword: "", class_id: "", review_status_code: "", only_mine: false, only_overdue: false, only_unassigned: false, page: 1, page_size: 20 });
const dates = ref<string[]>([]);
const form = reactive({ note: "", student_location: "", is_location_confirmed: false, needs_parent_contact: false, contact_result: "", is_parent_contact_completed: false, conclusion_code: "verified" as "verified" | "corrected" | "leave" | "other", assignee_user_id: "" });
const nameOf = (key: keyof ReviewOptions, value: string | null) => options.value[key].find(item => item.value === value)?.label || value || "—";
const editable = computed(() => current.value?.can_handle && current.value.review_status_code !== "closed");

async function load() {
  loading.value = true;
  try {
    const { data } = await listAttendanceReviews({ ...query, session_id: props.sessionId || undefined, date_from: dates.value?.[0], date_to: dates.value?.[1] });
    rows.value = data.items;
    total.value = data.total;
    summary.value = data.summary;
  } finally { loading.value = false; }
}
async function open(id: string) {
  const { data } = await attendanceReviewDetail(id);
  current.value = data;
  Object.assign(form, { note: "", student_location: data.student_location || "", is_location_confirmed: data.is_location_confirmed,
    needs_parent_contact: data.needs_parent_contact, contact_result: data.contact_result || "",
    is_parent_contact_completed: data.is_parent_contact_completed,
    conclusion_code: ["verified", "corrected", "leave", "other"].includes(data.conclusion_code || "") ? data.conclusion_code : "verified",
    assignee_user_id: data.assignee_user_id || "" });
}
async function act(action: AttendanceReviewAction["action"]) {
  if (!current.value || saving.value) return;
  if (!form.note.trim()) { message("请填写本次处理说明", { type: "warning" }); return; }
  if (action === "close" || action === "reopen") {
    try { await ElMessageBox.confirm(action === "close" ? "确认关闭此核验任务？原考勤结果继续保留。" : "确认重开此任务并重新核实？", "确认操作", {
      confirmButtonClass: action === "close" ? "app-button-warning" : ""
    }); }
    catch { return; }
  }
  const id = current.value.review_id;
  saving.value = true;
  try {
    await actAttendanceReview(id, {
      action, expected_version_no: current.value.version_no, note: form.note,
      ...(action === "assign" ? { assignee_user_id: form.assignee_user_id } : {}),
      ...(["followup", "contact", "close"].includes(action) ? {
        student_location: form.student_location, is_location_confirmed: form.is_location_confirmed,
        needs_parent_contact: form.needs_parent_contact
      } : {}),
      ...(action === "contact" ? { contact_result: form.contact_result, is_parent_contact_completed: form.is_parent_contact_completed } : {}),
      ...(action === "close" ? { conclusion_code: form.conclusion_code } : {})
    });
    message("核验任务已更新", { type: "success" });
    await open(id);
    await load();
    emit("corrected");
  } catch (error) {
    // 冲突后必须重新取版本，避免用户反复提交旧表单。
    await open(id);
    throw error;
  } finally { saving.value = false; }
}
async function notifyParent() {
  if (!current.value || saving.value) return;
  try { await ElMessageBox.confirm("通过已有家校通知发送本条考勤异常，确认后仍需记录核实结果。", "通知家长"); }
  catch { return; }
  saving.value = true;
  try {
    const { data } = await notifyReviewParent(current.value.review_id);
    const labels = { sent: "已发送家长站内通知", duplicate: "此前已发送，请查看家长回执", unbound: "未绑定家长，请电话联系", no_account: "家长无可用登录账号，请电话联系", unavailable: "通知场景未启用", skipped: "本次未发送" };
    message(labels[data.notice], { type: data.notice === "sent" || data.notice === "duplicate" ? "success" : "warning" });
    await open(current.value.review_id);
  } finally { saving.value = false; }
}
onMounted(async () => {
  options.value = (await attendanceReviewOptions()).data;
  await load();
  if (route.query.review_id) await open(String(route.query.review_id));
});
defineExpose({ async refresh() { await load(); if (current.value) await open(current.value.review_id); } });
function searchList() {
  query.page = 1;
  return load();
}

function resetList() {
  Object.assign(query, {
    keyword: "",
    class_id: "",
    review_status_code: "",
    only_mine: false,
    only_overdue: false,
    only_unassigned: false
  });
  dates.value = [];
  return searchList();
}
</script>

<template>
  <div class="list-page" v-loading="loading">
    <ReListHeading data-list-key="ReviewPanel-0" title="缺勤核验" />
    <section class="list-query-panel">
      <div class="review-toolbar list-filters">
        <el-input
          v-model="query.keyword"
          placeholder="请输入姓名 / 学号 / 备注"
          clearable
          class="filter"
        />
        <el-select
          v-model="query.class_id"
          placeholder="请选择班级"
          clearable
          filterable
          class="filter"
          ><el-option
            v-for="item in options.classes"
            :key="item.value"
            :label="item.label"
            :value="item.value"
        /></el-select>
        <el-select
          v-model="query.review_status_code"
          placeholder="请选择核验状态"
          clearable
          class="filter"
          ><el-option
            v-for="item in options.statuses"
            :key="item.value"
            :label="item.label"
            :value="item.value"
        /></el-select>
        <el-date-picker
          v-model="dates"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
        />
        <el-checkbox v-model="query.only_mine">待我核实</el-checkbox>
        <el-checkbox v-model="query.only_overdue">仅超期</el-checkbox>
        <el-checkbox v-model="query.only_unassigned">待分派</el-checkbox>
        <div class="list-query-actions">
          <el-button data-list-query="search" type="primary" @click="searchList"
            >查询</el-button
          >
          <el-button data-list-query="reset" @click="resetList">重置</el-button>
        </div>
      </div>
      <p>
        当前筛选：{{ summary.student_count }} 名学生，{{
          total
        }}
        个核验任务；待处理 {{ summary.pending_count }}，超期
        {{ summary.overdue_count }}，已关闭 {{ summary.closed_count }}，关闭率
        {{ total ? Math.round((summary.closed_count / total) * 100) : 0 }}%。
      </p>
      <ReListTable
        :list-heading="false"
        list-key="ReviewPanel-0"

        :list-refresh="load"
        :data="rows"
        row-key="review_id"
        stripe
      >
        <el-table-column prop="checked_at" label="考勤时间" min-width="165" />
        <el-table-column prop="class_name" label="班级" min-width="120" />
        <el-table-column prop="student_name" label="学生" width="100" />
        <el-table-column prop="issue_code" label="异常" min-width="120"
          ><template #default="{ row }">{{
            nameOf("issues", row.issue_code)
          }}</template></el-table-column
        >
        <el-table-column
          prop="attendance_status_code"
          label="当前考勤"
          width="100"
          ><template #default="{ row }">{{
            nameOf("attendance_statuses", row.attendance_status_code)
          }}</template></el-table-column
        >
        <el-table-column prop="assignee_name" label="负责人" min-width="110"
          ><template #default="{ row }">{{
            row.assignee_name || "待分派"
          }}</template></el-table-column
        >
        <el-table-column prop="review_status_code" label="核验状态" width="100"
          ><template #default="{ row }">{{
            nameOf("statuses", row.review_status_code)
          }}</template></el-table-column
        >
        <el-table-column prop="due_at" label="截止时间" min-width="165"
          ><template #default="{ row }"
            ><span :class="{ overdue: row.is_overdue }"
              >{{ row.due_at }}{{ row.is_overdue ? "（超期）" : "" }}</span
            ></template
          ></el-table-column
        >
        <el-table-column label="操作" width="100" fixed="right"
          ><template #default="{ row }"
            ><el-button data-action="view" type="primary" link @click="open(row.review_id)"
              >查看 / 核实</el-button
            ></template
          ></el-table-column
        >

        <template #list-pagination
          ><ReListPagination
            v-model:current-page="query.page"
            v-model:page-size="query.page_size"
            :total="total"
            class="pagination"
            @current-change="load"
        /></template>
      </ReListTable>
    </section>

    <el-drawer
      :model-value="!!current"
      title="缺勤核验详情"
      size="min(900px, 95vw)"
      @close="current = null"
    >
      <template v-if="current">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="学生"
            >{{ current.student_name }} /
            {{ current.student_no }}</el-descriptions-item
          >
          <el-descriptions-item label="班级">{{
            current.class_name
          }}</el-descriptions-item>
          <el-descriptions-item label="考勤时间">{{
            current.checked_at
          }}</el-descriptions-item>
          <el-descriptions-item label="当前考勤">{{
            nameOf("attendance_statuses", current.attendance_status_code)
          }}</el-descriptions-item>
          <el-descriptions-item label="负责人">{{
            current.assignee_name || "待分派"
          }}</el-descriptions-item>
          <el-descriptions-item label="核验状态">{{
            nameOf("statuses", current.review_status_code)
          }}</el-descriptions-item>
        </el-descriptions>
        <el-button
          data-action="edit"
          v-if="canCorrect"
          class="correct-button"
          @click="emit('correctRecord', current)"
          >修正考勤</el-button
        >
        <h3>登记依据</h3>
        <ReListTable
          list-key="ReviewPanel-1"
          :list-controls="false"
          :data="current.histories"
          size="small"
        >
          <el-table-column prop="created_at" label="登记时间" min-width="155" />
          <el-table-column prop="source_code" label="来源" width="105"
            ><template #default="{ row }">{{
              nameOf("sources", row.source_code)
            }}</template></el-table-column
          >
          <el-table-column prop="actor_name" label="登记人" width="90" />
          <el-table-column prop="attendance_status_code" label="结果" width="90"
            ><template #default="{ row }">{{
              nameOf("attendance_statuses", row.attendance_status_code)
            }}</template></el-table-column
          >
          <el-table-column prop="remark" label="备注" min-width="120" />
        </ReListTable>
        <h3>关联请假</h3>
        <p v-if="!current.leaves.length">考勤时间内没有请假申请。</p>
        <p v-for="leave in current.leaves" :key="leave.id">
          {{ leave.request_no }}：{{ leave.from_at }} 至 {{ leave.to_at }}，{{
            {
              draft: "草稿",
              submitted: "审批中",
              approved: "已批准",
              returned: "已销假",
              rejected: "已驳回",
              cancelled: "已撤销",
            }[leave.status_code] || "未批准"
          }}{{ leave.returned_at ? `，销假时间 ${leave.returned_at}` : "" }}
        </p>
        <h3>家校联系</h3>
        <p>
          通知收件人 {{ current.family.recipient_count }} 人，已确认
          {{ current.family.confirmed_count }} 人。回执不代表核验完成。
        </p>
        <p v-for="task in current.family.contact_tasks" :key="task.id">
          {{ task.status_code === "closed" ? "联系任务已关闭" : "待联系" }}：{{
            task.result_note ||
            (task.reason_code === "unbound" ? "家长未绑定" : "家长未确认")
          }}
        </p>
        <p v-if="current.contact_result">
          本单联系结果：{{ current.contact_result }}
        </p>
        <el-button
          data-action="view"
          v-if="
            editable &&
            ['absent', 'late', 'early_leave'].includes(
              current.attendance_status_code,
            )
          "
          :loading="saving"
          @click="notifyParent"
          >通知家长</el-button
        >
        <h3>处理记录</h3>
        <el-timeline
          ><el-timeline-item
            v-for="(item, index) in current.logs"
            :key="index"
            :timestamp="`${item.created_at} · ${item.actor_name} · ${nameOf('actions', item.action_code)}`"
            ><span class="note">{{ item.note }}</span></el-timeline-item
          ></el-timeline
        >
        <p v-if="current.close_note">
          关闭结论：{{ nameOf("conclusions", current.conclusion_code) }}；{{
            current.close_note
          }}
        </p>
        <el-form
          v-if="editable || current.can_assign || current.can_reopen"
          label-position="top"
        >
          <template v-if="editable">
            <el-form-item label="学生去向"
              ><el-input v-model="form.student_location" maxlength="500"
            /></el-form-item>
            <el-checkbox v-model="form.is_location_confirmed"
              >已核实学生去向与安全情况</el-checkbox
            >
            <el-checkbox v-model="form.needs_parent_contact"
              >本任务需要联系家长</el-checkbox
            >
            <el-form-item label="联系家长结果"
              ><el-input
                v-model="form.contact_result"
                type="textarea"
                maxlength="1000"
                placeholder="完成联系后填写并点击“记录联系”；未接通请保存跟进"
            /></el-form-item>
            <el-checkbox v-model="form.is_parent_contact_completed"
              >已完成与家长沟通（未接通不勾选，点击“记录联系”保存）</el-checkbox
            >
            <el-form-item label="关闭结论"
              ><el-select v-model="form.conclusion_code"
                ><el-option
                  v-for="item in options.conclusions.filter(
                    (item) => item.value !== 'source_resolved',
                  )"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value" /></el-select
            ></el-form-item>
          </template>
          <el-form-item label="本次处理说明（必填）"
            ><el-input
              v-model="form.note"
              type="textarea"
              maxlength="2000"
              show-word-limit
          /></el-form-item>
          <div class="review-toolbar">
            <template v-if="editable">
              <el-button data-action="primary" :loading="saving" @click="act('followup')"
                >保存跟进</el-button
              >
              <el-button data-action="primary" :loading="saving" @click="act('contact')"
                >记录联系</el-button
              >
              <el-button data-action="warning" type="primary" :loading="saving" @click="act('close')"
                >关闭任务</el-button
              >
            </template>
            <template
              v-if="
                current.can_assign && current.review_status_code !== 'closed'
              "
            >
              <el-select
                v-model="form.assignee_user_id"
                filterable
                placeholder="选择负责人"
                class="filter"
                ><el-option
                  v-for="item in current.assignees"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
              /></el-select>
              <el-button data-action="edit" :loading="saving" @click="act('assign')"
                >分派 / 转派</el-button
              >
            </template>
            <el-button
              data-action="warning"
              v-if="
                current.can_reopen && current.review_status_code === 'closed'
              "
              :loading="saving"
              @click="act('reopen')"
              >重开任务</el-button
            >
          </div>
        </el-form>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.review-toolbar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 16px; }
.filter { width: 180px; }
.pagination { margin-top: 16px; justify-content: flex-end; }
.overdue { color: var(--el-color-danger); }
h3 { margin: 24px 0 12px; font-size: 16px; }
p { margin: 10px 0; }
.note { white-space: pre-wrap; overflow-wrap: anywhere; }
.correct-button { margin-top: 12px; }
</style>
