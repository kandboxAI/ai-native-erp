<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import { formatDateTime } from "@/utils/datetime";
import type { TimetablePlan } from "@plugins/edu/web/src/api/education";
import {
  publicationContext,
  scheduleCommand,
  scheduleContext,
  calendarAdjustmentState,
  type CalendarAdjustmentState,
  type PublicationContext,
  type PublicationIssue,
  type TermCalendar,
} from "@plugins/edu/web/src/api/scheduleLifecycle";
const props = defineProps<{ plan?: TimetablePlan; plans: TimetablePlan[] }>();
const emit = defineEmits<{ changed: [] }>();
const router = useRouter();
const org = ref("");
const publishing = ref(false),
  busy = ref(false),
  visible = ref(false),
  history = ref(false),
  calendarVisible = ref(false);
const context = ref<PublicationContext>(),
  date = ref(""),
  error = ref(""),
  confirmSoft = ref(false);
const key = ref("");
const calendar = ref<TermCalendar>({
  revision_no: 0,
  school_timezone: "Asia/Shanghai",
  exceptions: [],
});
const calendarState = ref<CalendarAdjustmentState>();
const calendarKey = ref("");
const calendarTab = ref("edit");
const calendarToday = () =>
  new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
const calendarStatuses: Record<string, string> = {
  pending: "审批中",
  approved: "已批准",
  returned: "已退回",
  cancelled: "已撤销",
};
const labels: Record<string, string> = {
  draft: "草稿",
  pending: "审批中",
  active: "使用中",
  published: "使用中",
  scheduled: "待启用",
  archived: "已归档",
  returned: "已退回",
  cancelled: "已撤销",
  finalized: "已定稿",
};
const versions = computed(() =>
  props.plans.filter((p) => p.term_id === props.plan?.term_id),
);
const hasFormalCalendar = computed(() =>
  versions.value.some(
    (plan) =>
      Boolean(plan.published_at) &&
      ["active", "scheduled", "published"].includes(
        plan.publication_status || plan.status_code,
      ),
  ),
);
const issues = ref<PublicationIssue[]>([]);
const personnelNoticesExpanded = ref(false);
const personnelNotices = computed(
  () => context.value?.validation.personnel_notices || [],
);
const visiblePersonnelNotices = computed(() =>
  personnelNoticesExpanded.value
    ? personnelNotices.value
    : personnelNotices.value.slice(0, 3),
);
async function ensureOrg() {
  if (!org.value) org.value = (await scheduleContext()).data.org_id;
}
function failure(e: unknown) {
  const code = (e as { code?: string })?.code;
  error.value = ["ECONNABORTED", "ETIMEDOUT"].includes(code || "")
    ? "等待超时，结果尚未确认。请关闭窗口并刷新版本记录，确认是否已发布或送审，避免重复提交。"
    : getHttpErrorMessage(e, "操作未完成，请稍后重试；仍失败请联系管理员");
}
async function openPublish() {
  if (!props.plan || busy.value) return;
  visible.value = true;
  error.value = "";
  context.value = undefined;
  issues.value = [];
  personnelNoticesExpanded.value = false;
  confirmSoft.value = false;
  busy.value = true;
  key.value = crypto.randomUUID();
  try {
    await ensureOrg();
    context.value = (await publicationContext(org.value, props.plan.id)).data;
    date.value = context.value.default_start;
    issues.value = context.value.validation.issues;
  } catch (e) {
    failure(e);
  } finally {
    busy.value = false;
  }
}
async function publish() {
  if (!props.plan || !context.value || publishing.value) return;
  publishing.value = true;
  error.value = "";
  try {
    const { data } = await scheduleCommand<{ message: string }>("publish", {
      org_id: org.value,
      plan_id: props.plan.id,
      request_key: key.value,
      valid_from: date.value,
      confirm_soft: confirmSoft.value,
      expected_calendar_revision: context.value.calendar.revision_no,
      expected_updated_at: props.plan.updated_at,
    });
    ElMessage.success(data.message);
    visible.value = false;
    emit("changed");
  } catch (e) {
    const details = (
      e as { response?: { data?: { data?: { issues?: PublicationIssue[] } } } }
    )?.response?.data?.data;
    if (details?.issues?.length) issues.value = details.issues;
    failure(e);
  } finally {
    publishing.value = false;
  }
}
async function openCalendar() {
  if (!props.plan) return;
  if (!hasFormalCalendar.value) {
    ElMessage.warning("本学期尚无正式课表，请先发布课表后再添加日期调整");
    return;
  }
  calendarVisible.value = true;
  busy.value = true;
  error.value = "";
  try {
    await ensureOrg();
    calendarState.value = (
      await calendarAdjustmentState(org.value, props.plan.term_id)
    ).data;
    calendar.value = { ...calendarState.value.configuration, exceptions: [] };
    calendarTab.value = "edit";
    calendarKey.value = crypto.randomUUID();
  } catch (e) {
    failure(e);
  } finally {
    busy.value = false;
  }
}
async function saveCalendar() {
  if (!props.plan || busy.value) return;
  if (
    calendar.value.exceptions.some(
      (row) =>
        !row.occurrence_date ||
        !row.reason.trim() ||
        (row.action_code === "teaching_date" && !row.teaching_date),
    )
  ) {
    error.value = "请填写每条安排的日期和原因；调休还需要指定上哪一天的课。";
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    if (!calendarState.value?.has_published) {
      error.value = "本学期尚无正式课表，不能添加日期调整";
      return;
    }
    if (!calendar.value.exceptions.length) {
      error.value = "请添加需要调整的日期";
      return;
    }
    await scheduleCommand("calendar-adjustments", {
      org_id: org.value,
      term_id: props.plan.term_id,
      request_key: calendarKey.value,
      exceptions: calendar.value.exceptions.map((row) => ({
        ...row,
        action_code:
          row.action_code === "normal" ? "teaching_date" : row.action_code,
        teaching_date:
          row.action_code === "normal"
            ? row.occurrence_date
            : row.action_code === "cancelled"
              ? null
              : row.teaching_date,
      })),
    });
    ElMessage.success(
      "日期安排已提交审批；批准后刷新课表查询即可看到，无需重新发布课表",
    );
    calendarState.value = (
      await calendarAdjustmentState(org.value, props.plan.term_id)
    ).data;
    calendar.value.exceptions = [];
    calendarKey.value = crypto.randomUUID();
    calendarTab.value = "approvals";
    emit("changed");
    return;
  } catch (e) {
    failure(e);
  } finally {
    busy.value = false;
  }
}
async function refreshCalendarHistory() {
  if (!props.plan) return;
  try {
    calendarState.value = (
      await calendarAdjustmentState(org.value, props.plan.term_id)
    ).data;
  } catch (e) {
    failure(e);
  }
}
async function cancelCalendar(id: string) {
  if (!props.plan || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await scheduleCommand(`calendar-adjustments/${id}/cancel`, {
      org_id: org.value,
    });
    calendarState.value = (
      await calendarAdjustmentState(org.value, props.plan.term_id)
    ).data;
    ElMessage.success("日期调整申请已撤销，当前安排保持不变");
  } catch (e) {
    failure(e);
  } finally {
    busy.value = false;
  }
}
async function cancelPublication(releaseId: string) {
  try {
    await ElMessageBox.confirm(
      "撤销后原课表继续使用。需要修改时可点击调整课表。",
      "撤销发布申请", { confirmButtonClass: "app-button-warning" }
    );
    await ensureOrg();
    await scheduleCommand(`publications/${releaseId}/cancel`, {
      org_id: org.value,
    });
    ElMessage.success("发布申请已撤销");
    emit("changed");
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(getHttpErrorMessage(e, "撤销未完成，请刷新状态后重试"));
  }
}
function openHistory() {
  if (props.plan) history.value = true;
}
defineExpose({ openPublish, openHistory, openCalendar, hasFormalCalendar });
</script>
<template>
  <el-dialog
    v-model="visible"
    :title="context?.requires_review ? '发布调整后的课表' : '发布课表'"
    width="min(720px, calc(100vw - 32px))"
    :close-on-click-modal="!publishing"
    :close-on-press-escape="!publishing"
    :show-close="!publishing"
  >
    <div
      v-loading="busy || publishing"
      :element-loading-text="
        publishing ? '正在校验并发布，请稍候…' : '正在检查课表…'
      "
    >
      <el-alert
        v-if="error"
        :title="error"
        type="error"
        :closable="false"
        show-icon
      />
      <template v-if="context"
        ><el-alert
          :title="context.message"
          :type="context.requires_review ? 'warning' : 'info'"
          :closable="false"
          show-icon
        />
        <el-alert
          v-if="context.personnel_notice"
          :title="context.personnel_notice"
          type="info"
          :closable="false"
          show-icon
          class="mt-3"
        />
        <section v-if="personnelNotices.length" class="personnel-notices">
          <div class="personnel-notices__list">
            <el-alert
              v-for="notice in visiblePersonnelNotices"
              :key="notice"
              :title="notice"
              type="warning"
              :closable="false"
              show-icon
            />
          </div>
          <el-button
            v-if="personnelNotices.length > 3"
            link
            type="primary"
            class="personnel-notices__toggle"
            :aria-expanded="personnelNoticesExpanded"
            @click="personnelNoticesExpanded = !personnelNoticesExpanded"
          >
            {{ personnelNoticesExpanded ? '收起' : `显示更多（共 ${personnelNotices.length} 条）` }}
          </el-button>
        </section>
        <el-form label-position="top" class="publish-form"
          ><el-form-item label="从哪一天开始使用？"
            ><el-date-picker
              v-model="date"
              value-format="YYYY-MM-DD"
              type="date"
              :clearable="false" /></el-form-item
        ></el-form>
        <p class="help">
          生效前的日期继续使用原版本。发布将固定本版本内容，需要修改时点击“调整课表”。
        </p>
        <ReListTable list-key="PublicationConsole-0" :list-controls="false" v-if="issues.length" :data="issues" max-height="300"
          ><el-table-column prop="severity" label="检查结果" width="110"
            ><template #default="{ row }"
              ><el-tag :type="row.severity === 'hard' ? 'danger' : 'warning'">{{
                row.severity === "hard" ? "必须处理" : "建议检查"
              }}</el-tag></template
            ></el-table-column
          ><el-table-column prop="message" label="问题与处理说明"
        /></ReListTable>
        <el-space v-if="issues.length || error" wrap class="mt-3"
          ><el-button data-action="view" @click="router.push('/education/course-offerings')"
            >检查开课及任课教师</el-button
          ><el-button data-action="view" @click="router.push('/education/time-slots')"
            >检查作息节次</el-button
          ></el-space
        >
        <el-button
          data-action="view"
          v-if="error && hasPerms('workflow_task:list')"
          class="mt-3"
          @click="router.push('/system/workflow-task/index')"
          >查看审批记录</el-button
        >
        <el-checkbox
          v-if="context.validation.summary.soft"
          v-model="confirmSoft"
          class="mt-3"
          >已查看建议调整项，确认继续发布</el-checkbox
        >
      </template>
    </div>
    <template #footer
      ><el-button data-action="neutral" :disabled="publishing" @click="visible = false"
        >返回修改</el-button
      ><el-button
        :data-action="context?.requires_review ? 'primary' : 'success'"
        type="primary"
        :loading="publishing"
        :disabled="
          !context ||
          busy ||
          !date ||
          context.validation.summary.hard > 0 ||
          (context.validation.summary.soft > 0 && !confirmSoft)
        "
        @click="publish"
        >{{
          context?.requires_review ? "确认并提交审批" : "确认发布"
        }}</el-button
      ></template
    >
  </el-dialog>
  <el-drawer v-model="history" title="版本记录" size="min(960px, 100vw)"
    ><p class="help">
      使用中版本继续服务；审批通过后，按启用日期切换并归档旧版本。
    </p>
    <ReListTable list-key="PublicationConsole-1" :list-controls="false" :data="versions"
      ><el-table-column
        prop="plan_name"
        label="课表版本"
        min-width="180"
      /><el-table-column prop="publication_status" label="状态" width="100"
        ><template #default="{ row }">{{
          labels[row.publication_status || row.status_code] || row.status_code
        }}</template></el-table-column
      ><el-table-column
        prop="effective_from"
        label="启用日期"
      /><el-table-column
        prop="effective_to"
        label="截止日期（不含）"
      /><el-table-column label="操作" width="110"
        ><template #default="{ row }"
          ><el-button
            data-action="warning"
            v-if="row.can_cancel_publication"
            link
            type="danger"
            @click="cancelPublication(String(row.release_id))"
            >撤销申请</el-button
          ></template
        ></el-table-column
      ></ReListTable
    >
    <el-button
      data-action="view"
      v-if="hasPerms('workflow_task:list')"
      class="mt-3"
      @click="router.push('/system/workflow-task/index')"
      >打开审批待办</el-button
    >
  </el-drawer>
  <el-drawer v-model="calendarVisible" title="学期安排" size="min(960px, 100vw)"
    ><div v-loading="busy">
      <p class="help">
        先添加本次需要调整的全部日期，再一次提交审批。一份申请可以跨越新旧课表启用日，系统按日期关联正式版本。批准后刷新课表查询即可看到，无需重新发布课表。
        调休上课时，请把原教学日的停课一并添加，避免同一教学安排重复上课。
      </p>
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <el-tabs v-model="calendarTab">
        <el-tab-pane label="批量新增调整" name="edit">
          <el-alert
            title="请先录完全部日期，再点击下方提交。这里不会逐条保存或发起审批；过去日期不能修改。"
            type="info"
            :closable="false"
          />
          <el-button data-list-action="create"
            @click="
              calendar.exceptions.push({
                occurrence_date: '',
                action_code: 'cancelled',
                teaching_date: null,
                reason: '',
              })
            "
            :disabled="busy || !calendarState?.has_published"
            >添加一个日期</el-button
          >
          <ReListTable list-key="PublicationConsole-2" :list-controls="false" :data="calendar.exceptions"
            ><el-table-column label="日期" width="175"
              ><template #default="{ row }"
                ><el-date-picker
                  v-model="row.occurrence_date"
                  value-format="YYYY-MM-DD"
                  :disabled-date="
                    (value) =>
                      value.toLocaleDateString('sv-SE') < calendarToday()
                  "
                  style="width: 150px" /></template></el-table-column
            ><el-table-column label="安排" width="125"
              ><template #default="{ row }"
                ><el-select v-model="row.action_code"
                  ><el-option value="cancelled" label="停课" /><el-option
                    value="teaching_date"
                    label="调休上课" /><el-option
                    value="normal"
                    label="恢复正常" /></el-select></template></el-table-column
            ><el-table-column label="上哪一天的课" width="175"
              ><template #default="{ row }"
                ><el-date-picker
                  v-if="row.action_code === 'teaching_date'"
                  v-model="row.teaching_date"
                  value-format="YYYY-MM-DD"
                  style="width: 150px" /></template></el-table-column
            ><el-table-column label="原因"
              ><template #default="{ row }"
                ><el-input
                  v-model="row.reason"
                  maxlength="2000" /></template></el-table-column
            ><el-table-column width="70"
              ><template #default="{ $index }"
                ><el-button data-list-action="delete"
                  link
                  type="danger"
                  @click="calendar.exceptions.splice($index, 1)"
                  >删除</el-button
                ></template
              ></el-table-column
            ></ReListTable
          >
          <el-button
            data-action="primary"
            type="primary"
            class="mt-3"
            :loading="busy"
            :disabled="
              busy ||
              !calendar.exceptions.length ||
              !calendarState?.has_published
            "
            @click="saveCalendar"
            >确认并提交一份审批（{{
              calendar.exceptions.length
            }}个日期）</el-button
          >
        </el-tab-pane>
        <el-tab-pane label="审批记录" name="approvals">
          <el-space
            ><el-button data-action="primary" @click="refreshCalendarHistory">刷新审批结果</el-button
            ><el-button
              data-action="view"
              v-if="hasPerms('workflow_task:list')"
              @click="router.push('/system/workflow-task/index')"
              >打开审批待办</el-button
            ></el-space
          >
          <ReListTable list-key="PublicationConsole-3" :list-controls="false"
            :data="calendarState?.requests || []"
            row-key="id"
            empty-text="暂无日期调整申请"
          >
            <el-table-column type="expand"
              ><template #default="{ row: request }">
                <ReListTable list-key="PublicationConsole-4" :list-controls="false" :data="request.days">
                  <el-table-column
                    prop="occurrence_date"
                    label="日期"
                    width="120"
                  />
                  <el-table-column prop="action_code" label="安排" width="110"
                    ><template #default="{ row }">{{
                      row.action_code === "cancelled"
                        ? "停课"
                        : row.teaching_date === row.occurrence_date
                          ? "恢复正常"
                          : "调休上课"
                    }}</template></el-table-column
                  >
                  <el-table-column
                    prop="teaching_date"
                    label="教学日期"
                    width="120"
                  />
                  <el-table-column prop="base_version_no_snapshot" label="对应版本" width="90"
                    ><template #default="{ row }"
                      >V{{ row.base_version_no_snapshot }}</template
                    ></el-table-column
                  >
                  <el-table-column prop="is_current" label="当前安排" width="100"
                    ><template #default="{ row }">{{
                      request.status_code === "approved"
                        ? row.is_current
                          ? "当前有效"
                          : "已被新调整替代"
                        : "尚未生效"
                    }}</template></el-table-column
                  >
                  <el-table-column prop="reason" label="原因" min-width="160" />
                </ReListTable> </template
            ></el-table-column>
            <el-table-column prop="days" label="涉及日期" min-width="180"
              ><template #default="{ row }">{{
                row.days.map((day) => day.occurrence_date).join("、")
              }}</template></el-table-column
            >
            <el-table-column prop="days" label="日期数" width="80"
              ><template #default="{ row }">{{
                row.days.length
              }}</template></el-table-column
            >
            <el-table-column prop="status_code" label="状态" width="100"
              ><template #default="{ row }">{{
                calendarStatuses[row.status_code] || row.status_code
              }}</template></el-table-column
            >
            <el-table-column prop="created_at" label="提交时间" min-width="160"
              ><template #default="{ row }">{{
                formatDateTime(row.created_at, "—")
              }}</template></el-table-column
            >
            <el-table-column prop="decided_at" label="审核时间" min-width="160"
              ><template #default="{ row }">{{
                formatDateTime(row.decided_at, "—")
              }}</template></el-table-column
            >
            <el-table-column label="操作" width="100"
              ><template #default="{ row }"
                ><el-button
                  data-action="warning"
                  v-if="row.can_cancel"
                  link
                  type="danger"
                  @click="cancelCalendar(row.id)"
                  >撤销整份申请</el-button
                ></template
              ></el-table-column
            >
          </ReListTable>
        </el-tab-pane>
      </el-tabs>
    </div>
  </el-drawer>
</template>
<style scoped>
p {
  margin: 0;
  color: var(--el-text-color-secondary);
  line-height: 1.7;
}
.publish-form {
  margin-top: 24px;
}
.personnel-notices {
  margin-top: 12px;
}
.personnel-notices__list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 240px;
  overflow-y: auto;
}
.personnel-notices__toggle {
  margin-top: 8px;
}
.help {
  margin: 12px 0 20px;
}
</style>
