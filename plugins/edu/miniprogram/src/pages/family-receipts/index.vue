<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { formatLocalDateTime } from "@/utils/dateTime";
import {
  confirmAction,
  hasPermission,
  showApiError,
} from "@/utils/permissions";
import {
  listFamilyReceipts,
  familyReadingDetails,
  familyHomeCheckins,
  type HomeCheckins,
  type ReadingDetail,
  resendFamilyNotice,
  closeFamilyContact,
  type FamilyReceipt,
} from "@plugins/edu/miniprogram/src/api/familyReceipts";

const rows = ref<FamilyReceipt[]>([]);
const bodyId = ref("");
const detailId = ref("");
const details = ref<ReadingDetail[]>([]);
const detailLoading = ref(false);
const readingAudience = ref("学生本人");
const readingFilter = ref("未读");
const readingAudiences = [{ label: "学生", value: "学生本人" }, { label: "家长", value: "家长" }];
const checkinId = ref("");
const checkins = ref<HomeCheckins>();
const checkinsLoading = ref(false);
const checkinFilter = ref("未打卡");
const checkinFilters = computed(() => {
  const data = checkins.value;
  if (!data) return [];
  const filters = [
    { label: "全部", count: data.total },
    { label: "未打卡", count: data.pending_count },
    { label: "已打卡", count: data.confirmed_count },
  ];
  if (data.no_account_count) filters.push({ label: "无可用账号", count: data.no_account_count });
  return filters;
});
const visibleCheckins = computed(() =>
  (checkins.value?.items || []).filter(person => {
    if (checkinFilter.value === "全部") return true;
    if (checkinFilter.value === "无可用账号") return !person.has_account;
    if (checkinFilter.value === "未打卡") return person.has_account && person.status === "未打卡";
    return person.status === checkinFilter.value;
  }),
);
const readingAudienceRows = computed(() =>
  details.value.filter(person => person.audience_name === readingAudience.value),
);
const readingFilters = computed(() =>
  ["全部", "未读", "已读", "无可用账号"].map(label => ({
    label,
    count: label === "全部"
      ? readingAudienceRows.value.length
      : readingAudienceRows.value.filter(person => person.status === label).length,
  })),
);
const visibleDetails = computed(() =>
  readingAudienceRows.value.filter(person => readingFilter.value === "全部" || person.status === readingFilter.value),
);

function toggleBody(id: string) {
  bodyId.value = bodyId.value === id ? "" : id;
  checkinId.value = "";
  detailId.value = "";
}

async function toggleCheckins(id: string) {
  if (checkinsLoading.value) return;
  if (checkinId.value === id) {
    checkinId.value = "";
    return;
  }
  bodyId.value = "";
  detailId.value = "";
  checkinId.value = id;
  checkins.value = undefined;
  checkinFilter.value = "未打卡";
  checkinsLoading.value = true;
  try {
    checkins.value = await familyHomeCheckins(id);
  } catch (e) {
    showApiError(e);
    checkinId.value = "";
  } finally {
    checkinsLoading.value = false;
  }
}
async function openDetails(id: string) {
  if (detailLoading.value) return;
  if (detailId.value === id) {
    detailId.value = "";
    return;
  }
  bodyId.value = "";
  checkinId.value = "";
  detailId.value = id; details.value = []; detailLoading.value = true;
  readingAudience.value = "学生本人";
  readingFilter.value = "未读";
  try { details.value = (await familyReadingDetails(id)).reading_details; }
  catch (e) { showApiError(e); detailId.value = ""; }
  finally { detailLoading.value = false; }
}
const total = ref(0),
  page = ref(1),
  loading = ref(false),
  saving = ref(false);
const error = ref("");
const selected = ref<FamilyReceipt | null>(null);
const note = ref("");
const sceneKey = ref<string>();
onLoad(options => {
  sceneKey.value = options?.scene === "education.holiday.safety" ? "education.holiday.safety" : undefined;
});
const allowed = () => hasPermission("notification_center:list") || hasPermission("education:safety-notice:view") ||
  hasPermission("education:safety-notice:publish") || hasPermission("education:safety-notice:manage");

async function load(targetPage = page.value) {
  if (!allowed() || loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const data = await listFamilyReceipts(targetPage, sceneKey.value);
    if (targetPage !== page.value) {
      bodyId.value = "";
      checkinId.value = "";
      detailId.value = "";
    }
    rows.value = data.items;
    total.value = data.total;
    page.value = targetPage;
  } catch (e) {
    error.value = e instanceof Error ? e.message : "回执加载失败";
  } finally {
    loading.value = false;
  }
}

onShow(() => {
  void load();
});

async function resend(row: FamilyReceipt) {
  if (
    saving.value ||
    !(await confirmAction(
      "补发 / 重试",
      row.has_home_checkin
        ? "补发通知并重试失败投递？原名单中已绑定账号的学生可收到待办。"
        : "给新增绑定家长补发，并将失败的外部投递重新排队？已成功消息不会重复发送。",
    ))
  )
    return;
  saving.value = true;
  try {
    const result = await resendFamilyNotice(row.id);
    uni.showModal({
      title: "处理结果",
      showCancel: false,
      content: result.bound
        ? `新增收件人 ${result.added} 人，重试排队 ${result.retried} 条`
        : "暂无可接收消息的家长账号，请核对绑定或电话联系。",
    });
    await load();
  } catch (e) {
    showApiError(e);
  } finally {
    saving.value = false;
  }
}

function record(row: FamilyReceipt) {
  selected.value = row;
  note.value = "";
}

async function saveContact() {
  if (saving.value || !selected.value?.task_id) return;
  if (!note.value.trim()) {
    uni.showToast({ title: "请填写联系结果", icon: "none" });
    return;
  }
  if (
    !(await confirmAction(
      "完成电话联系",
      "确认保存本次电话联系结果并关闭联系任务？",
    ))
  )
    return;
  saving.value = true;
  try {
    await closeFamilyContact(selected.value.task_id, note.value.trim());
    selected.value = null;
    uni.showToast({ title: "已记录联系结果", icon: "success" });
    await load();
  } catch (e) {
    showApiError(e);
  } finally {
    saving.value = false;
  }
}

const time = (value: string) => value.replace("T", " ").slice(0, 16);
</script>

<template>
  <view class="page-shell receipt-page">
    <view v-if="!allowed()" class="card">暂无家校回执查看权限</view>
    <template v-else>
      <view v-if="sceneKey" class="row between receipt-toolbar">
        <text class="title-md">已发通知</text>
        <button class="btn-ghost btn-sm" :disabled="loading || saving" @tap="load()">刷新</button>
      </view>
      <view v-else class="card hint">
        <text>查看已发通知、阅读回执和电话联系任务。</text>
        <text
          >站内送达表示进入收件箱；外部投递成功不等于已读。缺勤、预警和安全事件需在原业务页面通知家长。</text
        >
        <text>已读按全部收件人统计，请假和成绩也可能包含学生或教职工。</text>
        <button class="btn-ghost btn-sm" :disabled="loading || saving" @tap="load()">
          刷新
        </button>
      </view>
      <view v-if="error" class="card error"
        >{{ error }}<button size="mini" @tap="load()">重试</button></view
      >
      <view v-if="loading" class="card">加载中…</view>
      <view v-if="!rows.length && !loading && !error" class="card"
        >暂无家校通知</view
      >
      <view v-for="row in rows" :key="row.id" class="card">
        <view class="title-md">{{ row.title }}</view>
        <view class="muted text-sm">
          {{ time(row.occurred_at) }} · {{ row.class_name || row.scene_name }}
          <text v-if="row.student_name"> · {{ row.student_name }}</text>
        </view>
        <view class="actions">
          <button class="btn-sm" :class="bodyId === row.id ? 'btn-secondary' : 'btn-ghost'" @tap="toggleBody(row.id)">
            {{ bodyId === row.id ? "收起正文" : "展开正文" }}
          </button>
          <button
            v-if="row.has_home_checkin"
            class="btn-sm"
            :class="checkinId === row.id ? 'btn-secondary' : 'btn-ghost'"
            :disabled="checkinsLoading"
            @tap="toggleCheckins(row.id)"
          >到家情况</button>
          <button
            v-if="row.has_reading_details"
            class="btn-sm"
            :class="detailId === row.id ? 'btn-secondary' : 'btn-ghost'"
            :disabled="detailLoading"
            @tap="openDetails(row.id)"
          >阅读统计</button>
        </view>
        <view v-if="checkinId === row.id" class="checkin-panel">
          <view v-if="checkinsLoading" class="muted text-sm">到家情况加载中…</view>
          <template v-else-if="checkins">
            <view class="checkin-stats">
              <button
                v-for="{ label, count } in checkinFilters"
                :key="label"
                class="checkin-stat"
                :class="{ active: checkinFilter === label }"
                @tap="checkinFilter = label"
              >
                <text class="title-md" :class="{ success: label === '已打卡', warning: label === '未打卡' }">{{ count }}</text>
                <text class="text-xs">{{ label }}</text>
              </button>
            </view>
            <view v-if="!visibleCheckins.length" class="checkin-empty muted text-sm">
              暂无符合条件的学生
            </view>
            <view
              v-for="person in visibleCheckins"
              :key="person.student_id"
              class="row between checkin-row"
            >
              <view class="grow">
                <view class="checkin-name">{{ person.student_name }}</view>
                <view v-if="!person.has_account" class="muted text-xs">无可用账号</view>
                <view v-if="person.checked_in_at" class="muted text-xs">
                  {{ formatLocalDateTime(person.checked_in_at) }}
                </view>
              </view>
              <text
                class="checkin-status"
                :class="person.status === '已打卡' ? 'checkin-status--ok' : 'checkin-status--warn'"
              >{{ person.status }}</text>
            </view>
          </template>
        </view>
        <view v-if="detailId === row.id" class="contact-form">
          <view v-if="detailLoading" class="muted text-sm">阅读统计加载中…</view>
          <template v-else>
            <view class="checkin-filters">
              <button
                v-for="{ label, value } in readingAudiences"
                :key="value"
                class="checkin-chip"
                :class="{ active: readingAudience === value }"
                @tap="readingAudience = value; readingFilter = '未读'"
              >{{ label }}</button>
            </view>
            <view class="checkin-stats">
              <button
                v-for="{ label, count } in readingFilters"
                :key="label"
                class="checkin-stat"
                :class="{ active: readingFilter === label }"
                @tap="readingFilter = label"
              >
                <text class="title-md" :class="{ success: label === '已读', warning: label === '未读' }">{{ count }}</text>
                <text class="text-xs">{{ label }}</text>
              </button>
            </view>
            <view v-if="!visibleDetails.length" class="checkin-empty muted text-sm">暂无符合条件的阅读明细</view>
            <view v-for="(person, index) in visibleDetails" :key="index" class="row between checkin-row">
              <view class="grow">
                <view class="checkin-name">{{ person.recipient_name }}</view>
                <view v-if="readingAudience === '家长'" class="muted text-xs">{{ person.context_name }}</view>
                <view v-if="person.read_at" class="muted text-xs">{{ formatLocalDateTime(person.read_at) }}</view>
              </view>
              <text class="checkin-status" :class="{ 'checkin-status--ok': !!person.read_at }">{{ person.status }}</text>
            </view>
          </template>
        </view>
        <view v-if="bodyId === row.id" class="contact-form receipt-body">
          <view v-if="row.content" class="content">{{ row.content }}</view>
          <view>{{ row.delivery }} · 已读 {{ row.read_count }}/{{ row.recipient_count }}</view>
          <view v-if="row.requires_confirmation"
            >家长确认 {{ row.confirmed_count }}/{{ row.recipient_count }}</view
          >
          <view class="muted text-sm"
            >外部投递：成功 {{ row.external_sent_count }} / 待发
            {{ row.external_pending_count }} / 失败
            {{ row.external_failed_count }}</view
          >
          <view v-if="row.task_status === 'open'" class="pending"
            >待电话联系：{{
              row.task_reason === "unbound"
                ? "未绑定家长或无可用账号"
                : "逾期未确认"
            }}</view
          >
          <view v-if="row.task_status === 'closed'"
            >联系已完成：{{ row.task_result }}</view
          >
          <view v-if="row.can_resend || row.can_close_task" class="actions">
            <button
              v-if="row.can_resend"
              class="btn-ghost btn-sm"
              :disabled="saving"
              @tap="resend(row)"
            >
              补发 / 重试
            </button>
            <button
              v-if="row.can_close_task"
              class="btn-ghost btn-sm"
              :disabled="saving"
              @tap="record(row)"
            >
              记录联系
            </button>
          </view>
          <view v-if="selected?.id === row.id" class="contact-form">
            <textarea
              v-model="note"
              maxlength="2000"
              placeholder="填写电话沟通结果（最多 2000 字）"
              :disabled="saving"
            />
            <view class="actions">
              <button class="btn-secondary btn-sm" :disabled="saving" @tap="saveContact">保存结果</button>
              <button class="btn-ghost btn-sm" :disabled="saving" @tap="selected = null">取消</button>
            </view>
          </view>
        </view>
      </view>
      <view v-if="total > 20" class="pagination">
        <button
          class="btn-ghost btn-sm"
          :disabled="page <= 1 || loading || saving"
          @tap="load(page - 1)"
        >
          上一页
        </button>
        <text>第 {{ page }} 页 · 共 {{ total }} 条</text>
        <button
          class="btn-ghost btn-sm"
          :disabled="page * 20 >= total || loading || saving"
          @tap="load(page + 1)"
        >
          下一页
        </button>
      </view>
    </template>
  </view>
</template>

<style scoped>
.receipt-page {
  font-size: 27rpx;
  line-height: 1.8;
}
.receipt-toolbar {
  margin-bottom: 20rpx;
}
.receipt-toolbar button {
  margin: 0;
}
.hint text {
  display: block;
  margin-bottom: 12rpx;
}
.hint {
  color: var(--hq-body);
  font-size: 24rpx;
}
.hint button {
  margin: 0;
}
.checkin-panel {
  margin-top: 20rpx;
  padding-top: 20rpx;
  border-top: 1rpx solid var(--hq-line);
}
.checkin-stats {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  gap: 4rpx;
  margin-bottom: 12rpx;
  padding: 4rpx;
  border-radius: 20rpx;
  background: var(--hq-bg);
}
.checkin-stat {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6rpx;
  margin: 0;
  padding: 12rpx 4rpx;
  border-radius: 16rpx;
  background: transparent;
  color: var(--hq-body);
  line-height: 1.4;
}
.checkin-stat.active {
  background: var(--hq-primary-soft);
  color: var(--hq-primary);
  font-weight: 600;
}
.checkin-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
  margin: 20rpx 0 12rpx;
}
.checkin-chip {
  margin: 0;
  padding: 0 24rpx;
  border-radius: 999rpx;
  background: var(--hq-bg);
  color: var(--hq-body);
  font-size: 24rpx;
  line-height: 60rpx;
}
.checkin-chip.active {
  background: var(--hq-primary-soft);
  color: var(--hq-primary);
  font-weight: 600;
}
.checkin-row,
.checkin-empty {
  padding: 16rpx 0;
  border-top: 1rpx solid var(--hq-line);
}
.checkin-row {
  gap: 16rpx;
}
.checkin-name {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.checkin-status {
  flex-shrink: 0;
  padding: 4rpx 16rpx;
  border-radius: 999rpx;
  background: var(--hq-bg);
  color: var(--hq-body);
  font-size: 22rpx;
}
.checkin-status--ok {
  color: #168059;
  background: #e9f8f0;
}
.checkin-status--warn {
  color: #9c5d08;
  background: #fff5e5;
}
.content {
  margin: 0 0 16rpx;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.pending {
  color: #a5650a;
}
.error {
  color: #b42318;
}
.actions,
.pagination {
  display: flex;
  align-items: center;
  gap: 16rpx;
  margin-top: 18rpx;
}
.actions {
  flex-wrap: wrap;
}
.actions button,
.pagination button {
  margin: 0;
}
.pagination {
  justify-content: space-between;
  font-size: 24rpx;
}
.contact-form {
  border-top: 1rpx solid #e6ebf2;
  margin-top: 20rpx;
  padding-top: 20rpx;
}
textarea {
  box-sizing: border-box;
  width: 100%;
  height: 180rpx;
  padding: 14rpx;
  border: 1rpx solid #d8e0ec;
  border-radius: 8rpx;
}
</style>
