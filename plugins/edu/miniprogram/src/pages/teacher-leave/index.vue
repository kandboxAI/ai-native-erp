<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import SubstituteTeacherList from "@plugins/edu/miniprogram/src/components/SubstituteTeacherList.vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { appStore, bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { createTeacherLeave, getTeacherLeave, getTeacherLeaveOptions, listMyTeacherLeaves, listTeacherLeaveReviews, recommendLeaveSubstitutes, reviewTeacherLeave, saveLeaveArrangement, withdrawTeacherLeave } from "@plugins/edu/miniprogram/src/api/teacherLeave";
import { requestReviewOpinion } from "@plugins/edu/miniprogram/src/api/reviewOpinion";
import type { LeaveArrangement, LeaveOption, SubstituteRecommendation, TeacherLeaveItem, TeacherLeaveLesson } from "@plugins/edu/miniprogram/src/api/teacherLeave";
bootstrapStore();
const canView = computed(() => appStore.state.account?.permissions.includes("education:teacher-leave:view"));
const canApply = computed(() => appStore.state.account?.permissions.includes("education:teacher-leave:apply"));
const canStartLeave = computed(() => canApply.value && Boolean(appStore.currentProfile.value.teacherCode));
const canApprove = computed(() => appStore.state.account?.permissions.includes("education:teacher-leave:approve"));
const listMode = ref<"review" | "mine">("mine");
const view = ref<"list" | "create" | "detail">("list");
const loading = ref(false), submitting = ref(false), errorText = ref("");
const rows = ref<TeacherLeaveItem[]>([]), detail = ref<TeacherLeaveItem>();
const canReview = computed(() => canApprove.value && detail.value?.status_code === "submitted");
const teachers = ref<LeaveOption[]>([]);
const canArrange = computed(() => (canApply.value || canApprove.value) && detail.value?.can_arrange === true);
const substituteOptions = computed(() => teachers.value.filter(t => !detail.value?.substitute_exclude_ids?.includes(t.value)));
const recommendLesson = ref("");
const recommendation = ref<SubstituteRecommendation>();
const recommendLoading = ref(false), lessonSaving = ref("");
const arrangementError = ref("");
const leaveTypes = ref<LeaveOption[]>([]), statuses = ref<LeaveOption[]>([]);
const page = ref(1), total = ref(0), status = ref("");
const statusOptions = computed(() => [{ value: "", label: "全部状态" }, ...statuses.value]);
const statusIndex = computed(() => Math.max(0, statusOptions.value.findIndex(item => item.value === status.value)));
let initialized = false;
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`; };
const form = reactive({ typeIndex: 0, startDate: today(), startTime: "08:00", endDate: today(), endTime: "18:00", reason: "" });
let detailId = "", requestId = 0;
const formatTime = (value?: string) => value ? value.replace("T", " ").slice(0,16) : "—";
function showError(error: unknown, fallback: string) { errorText.value = error instanceof Error ? error.message : fallback; }
async function loadOptions() {
  try { const data = await getTeacherLeaveOptions(); leaveTypes.value = data.leave_types; statuses.value = data.statuses; teachers.value = data.teachers; }
  catch (error) { showError(error, "读取请假选项失败"); }
}
async function loadList() {
  const id = ++requestId; loading.value = true; errorText.value = ""; rows.value = [];
  try {
    const list = listMode.value === "review" && canApprove.value ? listTeacherLeaveReviews : listMyTeacherLeaves;
    const data = await list(page.value, status.value);
    if (id === requestId) {
      rows.value = data.items;
      total.value = data.total;
      if (page.value > 1 && !data.items.length) {
        page.value--;
        await loadList();
      }
    }
  }
  catch (error) { if (id === requestId) showError(error, "读取请假记录失败"); }
  finally { if (id === requestId) loading.value = false; }
}
function backToList() { view.value = "list"; void loadList(); }
function selectMode(mode: "review" | "mine") {
  listMode.value = mode;
  status.value = mode === "review" ? "submitted" : "";
  page.value = 1;
  void loadList();
}
async function openDetail(id: string) {
  recommendLesson.value = ""; recommendation.value = undefined;
  const request = ++requestId; detailId = id; view.value = "detail"; detail.value = undefined; loading.value = true; errorText.value = "";
  try { const data = await getTeacherLeave(id); if (request === requestId) detail.value = data; }
  catch (error) { if (request === requestId) showError(error, "读取请假详情失败"); }
  finally { if (request === requestId) loading.value = false; }
}
function openCreate() {
  requestId++; loading.value = false; errorText.value = "";
  Object.assign(form, { typeIndex:0, startDate:today(), startTime:"08:00", endDate:today(), endTime:"18:00", reason:"" });
  view.value = "create";
  if (!leaveTypes.value.length) void loadOptions();
}
function changeStatus(event: { detail: { value: string | number } }) { status.value = statusOptions.value[Number(event.detail.value)]?.value || ""; page.value = 1; void loadList(); }
async function submit() {
  if (!canApply.value || submitting.value) return;
  const from = `${form.startDate}T${form.startTime}:00+08:00`, to = `${form.endDate}T${form.endTime}:00+08:00`;
  const leaveType = leaveTypes.value[form.typeIndex];
  if (!leaveType) { uni.showToast({ title:"请选择请假类型", icon:"none" }); return; }
  if (form.startDate < today() || new Date(to).getTime() <= new Date(from).getTime()) { uni.showToast({ title:"请选择有效的请假起止时间", icon:"none" }); return; }
  if (!form.reason.trim()) { uni.showToast({ title:"请填写请假原因", icon:"none" }); return; }
  submitting.value = true; errorText.value = "";
  try { const data = await createTeacherLeave({ leave_type_code:leaveType.value, from_at:from, to_at:to, reason:form.reason.trim() }); uni.showToast({ title:"已提交教务审批", icon:"success" }); await openDetail(data.id); }
  catch (error) { showError(error, "提交请假失败"); }
  finally { submitting.value = false; }
}
async function recommend(lesson: TeacherLeaveLesson) {
  if (!canArrange.value || !detail.value || recommendLoading.value || lessonSaving.value) return;
  const request = requestId;
  recommendLesson.value = lesson.id;
  recommendation.value = undefined;
  arrangementError.value = "";
  recommendLoading.value = true;
  try {
    const data = await recommendLeaveSubstitutes(detail.value.id, lesson);
    if (request === requestId) recommendation.value = data;
  } catch (error) {
    if (request === requestId) arrangementError.value = error instanceof Error ? error.message : "读取代课推荐失败";
  } finally {
    recommendLoading.value = false;
  }
}
async function arrange(lesson: TeacherLeaveLesson, code: LeaveArrangement, teacherId?: string) {
  if (!canArrange.value || !detail.value || lessonSaving.value || recommendLoading.value || submitting.value) return;
  if (code === "substitute" && !teacherId) return;
  const request = requestId;
  lessonSaving.value = lesson.id;
  if (recommendLesson.value !== lesson.id) recommendation.value = undefined;
  recommendLesson.value = lesson.id;
  arrangementError.value = "";
  try {
    const data = await saveLeaveArrangement(detail.value.id, lesson, code, teacherId);
    if (request === requestId) {
      detail.value = data;
      recommendation.value = undefined;
      recommendLesson.value = "";
      uni.showToast({ title: "课次安排已保存", icon: "success" });
    }
  } catch (error) {
    if (request === requestId) arrangementError.value = error instanceof Error ? error.message : "保存课次安排失败";
  } finally {
    lessonSaving.value = "";
  }
}
function chooseSubstitute(lesson: TeacherLeaveLesson, event: { detail: { value: string | number } }) {
  const teacher = substituteOptions.value[Number(event.detail.value)];
  if (teacher) void arrange(lesson, "substitute", teacher.value);
}
async function withdraw() {
  if (!detail.value?.can_withdraw || !canApply.value || submitting.value || lessonSaving.value) return;
  const confirmed = await new Promise<boolean>(resolve => uni.showModal({ title:"撤回请假", content:"确认撤回这条待审批的请假申请？", success:r => resolve(r.confirm), fail:() => resolve(false) }));
  if (!confirmed) return;
  submitting.value = true; errorText.value = "";
  try { await withdrawTeacherLeave(detail.value.id); uni.showToast({ title:"已撤回", icon:"success" }); await openDetail(detailId); }
  catch (error) { showError(error, "撤回失败"); }
  finally { submitting.value = false; }
}
async function review(approved: boolean) {
  if (!detail.value || !canReview.value || submitting.value || lessonSaving.value || recommendLoading.value) return;
  const leaveId = detail.value.id;
  submitting.value = true;
  errorText.value = "";
  try {
    const opinion = await requestReviewOpinion(approved, "教师请假");
    if (opinion === null) return;
    detail.value = await reviewTeacherLeave(leaveId, approved, opinion);
    uni.showToast({ title: approved ? "已通过" : "已驳回", icon: "success" });
  } catch (error) {
    showError(error, "审批失败");
    if (errorText.value) uni.showToast({ title: errorText.value, icon: "none" });
  } finally {
    submitting.value = false;
  }
}
onLoad(query => { if (query?.id) { detailId = String(query.id); view.value = "detail"; } });
onShow(async () => {
  if (!canView.value) return;
  if (!initialized) {
    listMode.value = canApprove.value ? "review" : "mine";
    status.value = canApprove.value ? "submitted" : "";
    initialized = true;
  }
  await loadOptions();
  if (view.value === "detail" && detailId) await openDetail(detailId);
  else if (view.value === "list") await loadList();
});
</script>

<template>
  <view class="page">
    <view v-if="!canView" class="card empty">当前账号无教师请假权限，请联系管理员。</view>
    <template v-else>
      <view class="heading"><text class="title">{{ view === 'list' ? (listMode === 'review' ? '教师请假审批' : '我的请假') : view === 'create' ? '发起请假' : '请假详情' }}</text>
        <button v-if="view !== 'list'" size="mini" :disabled="submitting || Boolean(lessonSaving)" @click="backToList">返回记录</button>
        <button v-else-if="canStartLeave" size="mini" type="primary" @click="openCreate">发起请假</button>
      </view>
      <view v-if="errorText" class="error">{{ errorText }}</view>
      <template v-if="view === 'list'">
        <view v-if="canStartLeave && canApprove" class="mode-tabs">
          <button size="mini" :type="listMode === 'review' ? 'primary' : 'default'" @tap="selectMode('review')">教务审批</button>
          <button size="mini" :type="listMode === 'mine' ? 'primary' : 'default'" @tap="selectMode('mine')">我的请假</button>
        </view>
        <view class="card filter"><picker :range="statusOptions" range-key="label" :value="statusIndex" @change="changeStatus"><view>状态：{{ statusOptions[statusIndex]?.label }} ▾</view></picker><button size="mini" :disabled="loading" @click="loadList">查询</button></view>
        <view v-if="loading" class="empty">正在读取请假记录…</view>
        <view v-else-if="!rows.length" class="card empty">{{ errorText ? '请重试查询' : '暂无请假记录' }}</view>
        <view v-for="row in rows" :key="row.id" class="card record" @click="openDetail(row.id)">
          <view class="line"><text class="strong">{{ listMode === 'review' && row.teacher_name ? row.teacher_name + ' · ' : '' }}{{ row.leave_type_label }}</text><text class="status">{{ row.status_label }}</text></view>
          <text class="muted">{{ row.leave_no }}</text><text>{{ formatTime(row.from_at) }} 至 {{ formatTime(row.to_at) }}</text>
          <text class="reason">{{ row.reason || '未填写原因' }}</text><text class="muted">受影响课次 {{ row.item_count }} 节 · 已安排 {{ row.arranged_count }} 节</text>
        </view>
        <view class="pagination"><button size="mini" :disabled="page <= 1 || loading" @click="page--; loadList()">上一页</button><text>第 {{ page }} 页 · 共 {{ total }} 条</text><button size="mini" :disabled="page * 20 >= total || loading" @click="page++; loadList()">下一页</button></view>
      </template>
      <view v-else-if="view === 'create'" class="card form">
        <text class="label">请假类型</text><picker :range="leaveTypes" range-key="label" :value="form.typeIndex" @change="form.typeIndex = Number($event.detail.value)"><view class="field">{{ leaveTypes[form.typeIndex]?.label || '读取选项中' }} ▾</view></picker>
        <text class="label">开始时间</text><view class="time-fields"><picker mode="date" :start="today()" :value="form.startDate" @change="form.startDate = $event.detail.value"><view class="field">{{ form.startDate }}</view></picker><picker mode="time" :value="form.startTime" @change="form.startTime = $event.detail.value"><view class="field">{{ form.startTime }}</view></picker></view>
        <text class="label">结束时间</text><view class="time-fields"><picker mode="date" :start="form.startDate" :value="form.endDate" @change="form.endDate = $event.detail.value"><view class="field">{{ form.endDate }}</view></picker><picker mode="time" :value="form.endTime" @change="form.endTime = $event.detail.value"><view class="field">{{ form.endTime }}</view></picker></view>
        <text class="label">请假原因</text><textarea v-model="form.reason" :maxlength="1000" class="textarea" placeholder="请填写请假原因" />
        <text class="muted">提交后由教务处审批，系统按正式课表识别受影响课次，提交后可在详情中安排代课或改自习，由教务处统一审批。</text>
        <button type="primary" :loading="submitting" :disabled="submitting || !canApply || !leaveTypes.length" @click="submit">提交请假</button>
      </view>
      <template v-else>
        <view v-if="loading" class="empty">正在读取请假详情…</view>
        <button v-else-if="!detail" @click="openDetail(detailId)">重新读取</button>
        <template v-if="detail">
          <view class="card info"><view class="line"><text class="strong">{{ detail.leave_type_label }}</text><text class="status">{{ detail.status_label }}</text></view>
            <text v-if="detail.teacher_name">申请教师：{{ detail.teacher_name }}</text><text>申请编号：{{ detail.leave_no }}</text><text>开始时间：{{ formatTime(detail.from_at) }}</text><text>结束时间：{{ formatTime(detail.to_at) }}</text><text>请假天数：{{ detail.leave_days }} 天</text><text class="reason">请假原因：{{ detail.reason || '—' }}</text>
            <text v-if="detail.reviewed_at">审批时间：{{ formatTime(detail.reviewed_at) }}</text><text v-if="detail.review_note" class="reason">审批意见：{{ detail.review_note }}</text>
          </view>
          <view class="card info"><text class="strong">受影响课次与安排（{{ detail.item_count }} 节）</text><text v-if="!detail.items?.length" class="muted">本次请假没有受影响课次</text>
            <view v-for="item in detail.items" :key="item.id" class="lesson">
              <text>{{ item.occurrence_date }} · {{ item.class_name || '—' }}</text>
              <text>{{ item.course_name || '—' }} · {{ item.period_count }} 课时</text>
              <text>{{ item.arrange_label }}{{ item.substitute_teacher_name ? `：${item.substitute_teacher_name}` : '' }}</text>
              <text v-if="item.remark" class="muted">{{ item.remark }}</text>
              <view v-if="canArrange" class="lesson-actions">
                <button size="mini" type="primary" :disabled="recommendLoading || Boolean(lessonSaving)" @click="recommend(item)">推荐代课</button>
                <button size="mini" :disabled="item.arrange_code === 'self_study' || recommendLoading || Boolean(lessonSaving)" @click="arrange(item, 'self_study')">改自习</button>
                <button size="mini" :disabled="item.arrange_code === 'pending' || recommendLoading || Boolean(lessonSaving)" @click="arrange(item, 'pending')">听从安排</button>
              </view>
              <view v-if="canArrange && recommendLesson === item.id" class="candidate-list">
                <text v-if="lessonSaving === item.id" class="muted">正在保存课次安排…</text>
                <text v-else-if="recommendLoading" class="muted">正在查找可代课教师…</text>
                <text v-if="arrangementError" class="error">{{ arrangementError }}</text>
                <template v-if="recommendation">
                  <text v-if="!recommendation.candidates.length" class="muted">{{ recommendation.suggestion || '没有可代课教师，可改自习。' }}</text>
                  <SubstituteTeacherList :candidates="recommendation.candidates" :disabled="Boolean(lessonSaving)" :context-key="item.id"
                    @select="arrange(item, 'substitute', $event.teacher_id)" />
                </template>
              </view>
            </view>
          </view>
          <button v-if="detail.can_withdraw && canApply" :loading="submitting" :disabled="submitting || Boolean(lessonSaving)" @click="withdraw">撤回请假</button>
          <view v-if="canReview" class="review-actions">
            <button :disabled="submitting || Boolean(lessonSaving) || recommendLoading" @tap="review(false)">驳回请假</button>
            <button type="primary" :disabled="submitting || Boolean(lessonSaving) || recommendLoading" @tap="review(true)">审批通过</button>
          </view>
        </template>
      </template>
    </template>
  </view>
</template>

<style scoped>
.page { min-height:100vh; padding:28rpx; box-sizing:border-box; background:#f5f7fb; color:#25334b; }
.heading,.line,.filter,.pagination,.time-fields { display:flex; align-items:center; justify-content:space-between; gap:18rpx; }
.heading { margin-bottom:24rpx; } .title { font-size:38rpx; font-weight:600; } .heading button,.filter button,.pagination button { margin:0; flex-shrink:0; }
.card { background:#fff; border-radius:20rpx; padding:26rpx; margin-bottom:22rpx; }
.record,.info { display:flex; flex-direction:column; gap:16rpx; font-size:28rpx; line-height:1.65; }
.strong { font-weight:600; font-size:30rpx; } .status { color:#2563eb; font-size:26rpx; } .muted { color:#738094; font-size:25rpx; }
.reason { white-space:pre-wrap; overflow-wrap:anywhere; } .empty { padding:50rpx 20rpx; text-align:center; color:#738094; }
.error { color:#b42318; background:#fff0ed; border-radius:14rpx; padding:22rpx; margin-bottom:20rpx; white-space:pre-wrap; }
.form { display:flex; flex-direction:column; gap:20rpx; } .label { font-size:28rpx; font-weight:600; } .field,.textarea { background:#f5f7fb; border:1rpx solid #dbe1eb; border-radius:12rpx; padding:20rpx; font-size:28rpx; }
.time-fields picker:first-child { flex:1; } .textarea { width:100%; min-height:200rpx; box-sizing:border-box; } .pagination { font-size:24rpx; padding:20rpx 0; }
.lesson { display:flex; flex-direction:column; gap:8rpx; border-top:1rpx solid #e7ebf2; padding-top:20rpx; }
.lesson-actions,.candidate { display:flex; align-items:center; gap:12rpx; flex-wrap:wrap; }
.lesson-actions button,.candidate button { margin:0; }
.manual-picker { background:#f5f7fb; border-radius:10rpx; padding:8rpx 14rpx; font-size:24rpx; }
.candidate-list { display:flex; flex-direction:column; gap:12rpx; }
.candidate { justify-content:space-between; background:#f5f7fb; border-radius:12rpx; padding:14rpx; }
.mode-tabs,.review-actions { display:flex; gap:16rpx; margin-bottom:22rpx; }
.mode-tabs button,.review-actions button { flex:1; margin:0; }
</style>
