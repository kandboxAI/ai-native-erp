<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { hasPermission, showApiError } from "@/utils/permissions";
import {
  attendanceReviewOptions, listAttendanceReviews, attendanceReviewDetail,
  actAttendanceReview, notifyReviewParent, attendanceLabel,
  type AttendanceReview, type AttendanceReviewDetail, type AttendanceReviewAction, type ReviewOptions
} from "@plugins/edu/miniprogram/src/api/eduStudentAttendance";

const props = defineProps<{ reviewId?: string }>();
const rows = ref<AttendanceReview[]>([]), total = ref(0), page = ref(1);
const loading = ref(false), saving = ref(false), onlyMine = ref(true), onlyOverdue = ref(false), onlyUnassigned = ref(false);
const stateIndex = ref(0);
const current = ref<AttendanceReviewDetail | null>(null);
const options = ref<ReviewOptions>({ classes: [], statuses: [], issues: [], conclusions: [], sources: [], actions: [], attendance_statuses: [] });
const statusOptions = computed(() => [{ value: "", label: "全部状态" }, ...options.value.statuses]);
const conclusions = computed(() => options.value.conclusions.filter(item => item.value !== "source_resolved"));
const form = reactive({ note: "", student_location: "", is_location_confirmed: false, needs_parent_contact: false, contact_result: "", is_parent_contact_completed: false, conclusionIndex: 0, assigneeIndex: 0 });
const editable = computed(() => current.value?.can_handle && current.value.review_status_code !== "closed");
const nameOf = (key: keyof ReviewOptions, value: string | null) => options.value[key].find(item => item.value === value)?.label || value || "—";
const pickerIndex = (event: { detail: { value: string | number } }) => Number(event.detail.value);

async function load(more = false) {
  if (loading.value) return;
  loading.value = true;
  const nextPage = more ? page.value + 1 : 1;
  try {
    const data = await listAttendanceReviews({ only_mine: onlyMine.value, only_overdue: onlyOverdue.value, only_unassigned: onlyUnassigned.value,
      review_status_code: statusOptions.value[stateIndex.value]?.value, page: nextPage, page_size: 20 });
    rows.value = more ? [...rows.value, ...data.items] : data.items;
    total.value = data.total;
    page.value = nextPage;
  } catch (error) { showApiError(error, "核验任务加载失败"); }
  finally { loading.value = false; }
}
async function open(id: string) {
  try {
    const data = await attendanceReviewDetail(id);
    current.value = data;
    Object.assign(form, { note: "", student_location: data.student_location || "", is_location_confirmed: data.is_location_confirmed,
      needs_parent_contact: data.needs_parent_contact, contact_result: data.contact_result || "",
      is_parent_contact_completed: data.is_parent_contact_completed,
      conclusionIndex: Math.max(0, conclusions.value.findIndex(item => item.value === data.conclusion_code)),
      assigneeIndex: Math.max(0, data.assignees.findIndex(item => item.value === data.assignee_user_id)) });
  } catch (error) { showApiError(error, "核验详情加载失败"); }
}
function confirmAction(content: string): Promise<boolean> {
  return new Promise(resolve => uni.showModal({ title: "确认操作", content, success: result => resolve(result.confirm), fail: () => resolve(false) }));
}
async function act(action: AttendanceReviewAction["action"]) {
  if (!current.value || saving.value) return;
  if (!form.note.trim()) { uni.showToast({ title: "请填写处理说明", icon: "none" }); return; }
  if (["close", "reopen"].includes(action) && !await confirmAction(action === "close" ? "确认关闭核验任务？原考勤结果继续保留。" : "确认重开并重新核实？")) return;
  const id = current.value.review_id;
  saving.value = true;
  try {
    await actAttendanceReview(id, {
      action, expected_version_no: current.value.version_no, note: form.note,
      ...(action === "assign" ? { assignee_user_id: current.value.assignees[form.assigneeIndex]?.value } : {}),
      ...(["followup", "contact", "close"].includes(action) ? { student_location: form.student_location, is_location_confirmed: form.is_location_confirmed, needs_parent_contact: form.needs_parent_contact } : {}),
      ...(action === "contact" ? { contact_result: form.contact_result, is_parent_contact_completed: form.is_parent_contact_completed } : {}),
      ...(action === "close" ? { conclusion_code: conclusions.value[form.conclusionIndex]?.value as AttendanceReviewAction["conclusion_code"] } : {})
    });
    uni.showToast({ title: "核验任务已更新", icon: "success" });
    await open(id);
    await load();
  } catch (error) { showApiError(error); await open(id); }
  finally { saving.value = false; }
}
async function notifyParent() {
  if (!current.value || saving.value || !await confirmAction("通过已有家校通知发送此考勤异常？通知确认后仍需核实。")) return;
  saving.value = true;
  try {
    const data = await notifyReviewParent(current.value.review_id);
    const labels: Record<string, string> = { sent: "已发送站内通知", duplicate: "此前已发送，请查看回执", unbound: "家长未绑定，请电话联系", no_account: "家长无可用账号，请电话联系", unavailable: "通知场景未启用" };
    uni.showToast({ title: labels[data.notice] || "本次未发送", icon: "none" });
    await open(current.value.review_id);
  } catch (error) { showApiError(error); }
  finally { saving.value = false; }
}
watch(() => props.reviewId, id => { if (id) void open(id); });
function correctRecord() {
  if (current.value) uni.navigateTo({ url: `/pages/attendance-form/index?id=${current.value.session_id}` });
}
defineExpose({ async refresh() { await load(); if (current.value) await open(current.value.review_id); } });
onMounted(async () => {
  try { options.value = await attendanceReviewOptions(); await load(); if (props.reviewId) await open(props.reviewId); }
  catch (error) { showApiError(error); }
});
</script>

<template>
  <view class="review-panel">
    <view class="review-head"><text class="title">缺勤核验</text><button size="mini" @tap="load()">刷新</button></view>
    <view class="filters">
      <view @tap="onlyMine = !onlyMine; load()">{{ onlyMine ? '☑' : '□' }} 待我核实</view>
      <view @tap="onlyOverdue = !onlyOverdue; load()">{{ onlyOverdue ? '☑' : '□' }} 仅超期</view>
      <view @tap="onlyUnassigned = !onlyUnassigned; onlyMine = false; load()">{{ onlyUnassigned ? '☑' : '□' }} 待分派</view>
      <picker :range="statusOptions.map(item => item.label)" :value="stateIndex" @change="stateIndex = pickerIndex($event); load()"><view>{{ statusOptions[stateIndex]?.label }} ▾</view></picker>
    </view>
    <text v-if="loading">正在加载…</text>
    <text v-else-if="!rows.length">当前条件下暂无核验任务</text>
    <view v-for="row in rows" :key="row.review_id" class="review-row" @tap="open(row.review_id)">
      <view class="review-head"><text>{{ row.student_name }} · {{ row.class_name }}</text><text>{{ nameOf('statuses', row.review_status_code) }}</text></view>
      <text>{{ row.checked_at }} · {{ nameOf('issues', row.issue_code) }}</text>
      <text :class="{ overdue: row.is_overdue }">负责人：{{ row.assignee_name || '待分派' }} · {{ row.is_overdue ? '已超期' : `截止 ${row.due_at}` }}</text>
    </view>
    <button v-if="rows.length < total" :disabled="loading" @tap="load(true)">加载更多（{{ rows.length }}/{{ total }}）</button>
    <view v-if="current" class="detail-mask"><scroll-view scroll-y class="detail">
      <view class="review-head"><text class="title">{{ current.student_name }} · 缺勤核验</text><button size="mini" @tap="current = null">收起</button></view>
      <text>{{ current.class_name }} · {{ current.checked_at }}</text>
      <text>当前考勤：{{ attendanceLabel(current.attendance_status_code) }} · {{ nameOf('statuses', current.review_status_code) }}</text>
      <text>负责人：{{ current.assignee_name || '待分派' }}</text>
      <button v-if="hasPermission('attendance:update') && hasPermission('attendance:detail')" @tap="correctRecord">修正考勤</button>
      <view class="section-title">登记依据</view>
      <view v-for="item in current.histories" :key="item.id" class="evidence"><text>{{ nameOf('sources', item.source_code) }} · {{ item.actor_name || '历史登记人' }} · {{ attendanceLabel(item.attendance_status_code) }}</text><text>{{ item.created_at }} {{ item.remark || '' }}</text></view>
      <view class="section-title">关联请假</view>
      <text v-if="!current.leaves.length">考勤时间内没有请假申请</text>
      <text v-for="leave in current.leaves" :key="leave.id">{{ leave.request_no }} · {{ leave.from_at }} 至 {{ leave.to_at }} · {{ ({ draft: '草稿', submitted: '审批中', approved: '已批准', returned: '已销假', rejected: '已驳回', cancelled: '已撤销' })[leave.status_code] || '未批准' }}{{ leave.returned_at ? `，销假 ${leave.returned_at}` : '' }}</text>
      <view class="section-title">家校联系</view>
      <text>收件人 {{ current.family.recipient_count }} 人，已确认 {{ current.family.confirmed_count }} 人。回执不代表核验完成。</text>
      <text v-for="task in current.family.contact_tasks" :key="task.id">{{ task.status_code === 'closed' ? '联系任务已关闭' : '待联系' }}：{{ task.result_note || (task.reason_code === 'unbound' ? '家长未绑定' : '家长未确认') }}</text>
      <text v-if="current.contact_result">本单联系结果：{{ current.contact_result }}</text>
      <button v-if="editable && ['absent', 'late', 'early_leave'].includes(current.attendance_status_code)" :disabled="saving" @tap="notifyParent">通知家长</button>
      <view class="section-title">处理记录</view>
      <view v-for="(item, index) in current.logs" :key="index" class="evidence"><text>{{ item.created_at }} · {{ item.actor_name }} · {{ nameOf('actions', item.action_code) }}</text><text>{{ item.note }}</text></view>
      <text v-if="current.close_note">关闭结论：{{ nameOf('conclusions', current.conclusion_code) }}；{{ current.close_note }}</text>
      <template v-if="editable">
        <view class="section-title">本次核实</view>
        <input v-model="form.student_location" class="field" maxlength="500" placeholder="学生去向" />
        <view class="toggle"><text>已核实学生去向与安全情况</text><switch :checked="form.is_location_confirmed" @change="form.is_location_confirmed = $event.detail.value" /></view>
        <view class="toggle"><text>需要联系家长</text><switch :checked="form.needs_parent_contact" @change="form.needs_parent_contact = $event.detail.value" /></view>
        <textarea v-model="form.contact_result" class="field" maxlength="1000" placeholder="完成联系后填写并点击“记录联系”；未接通请保存跟进" />
        <view class="toggle"><text>已完成与家长沟通（未接通不勾选）</text><switch :checked="form.is_parent_contact_completed" @change="form.is_parent_contact_completed = $event.detail.value" /></view>
        <picker :range="conclusions.map(item => item.label)" :value="form.conclusionIndex" @change="form.conclusionIndex = pickerIndex($event)"><view class="field">关闭结论：{{ conclusions[form.conclusionIndex]?.label }} ▾</view></picker>
      </template>
      <template v-if="editable || current.can_assign || current.can_reopen">
        <textarea v-model="form.note" class="field" maxlength="2000" placeholder="本次处理说明（必填）" />
        <view v-if="editable" class="actions"><button :disabled="saving" @tap="act('followup')">保存跟进</button><button :disabled="saving" @tap="act('contact')">记录联系</button><button type="primary" :disabled="saving" @tap="act('close')">关闭任务</button></view>
        <template v-if="current.can_assign && current.review_status_code !== 'closed'">
          <picker :range="current.assignees.map(item => item.label)" :value="form.assigneeIndex" @change="form.assigneeIndex = pickerIndex($event)"><view class="field">负责人：{{ current.assignees[form.assigneeIndex]?.label || '请选择' }} ▾</view></picker>
          <button :disabled="saving || !current.assignees.length" @tap="act('assign')">分派 / 转派</button>
        </template>
        <button v-if="current.can_reopen && current.review_status_code === 'closed'" :disabled="saving" @tap="act('reopen')">重开任务</button>
      </template>
    </scroll-view></view>
  </view>
</template>

<style scoped>
.review-panel { margin: 16px 0; padding: 16px; background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; }
.review-head, .filters, .toggle { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.title, .section-title { font-weight: 600; font-size: 17px; }
.filters { justify-content: flex-start; flex-wrap: wrap; margin: 16px 0; font-size: 14px; }
.review-row, .evidence { padding: 12px 0; border-bottom: 1px solid #e5e7eb; }
.review-row text, .detail > text, .evidence text { display: block; margin: 6px 0; overflow-wrap: anywhere; white-space: pre-wrap; }
.overdue { color: #b42318; }
.detail-mask { position: fixed; inset: 0; z-index: 120; background: rgb(0 0 0 / 35%); display: flex; align-items: flex-end; }
.detail { height: 88vh; background: #fff; padding: 20px; box-sizing: border-box; padding-bottom: calc(30px + env(safe-area-inset-bottom)); }
.section-title { margin: 24px 0 10px; }
.field { width: 100%; box-sizing: border-box; padding: 12px; margin: 12px 0; border: 1px solid #d1d5db; border-radius: 6px; font-size: 14px; }
textarea.field { min-height: 90px; }
.actions { display: flex; gap: 8px; flex-wrap: wrap; margin: 16px 0; }
.actions button { font-size: 14px; margin: 0; }
</style>
