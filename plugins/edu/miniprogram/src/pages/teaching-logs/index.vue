<script setup lang="ts">
import { ref, reactive } from "vue";
import { onShow } from "@dcloudio/uni-app";
import { requestApi } from "@/api/client";
const base = "/api/education/teaching-logs";
const clock = (value?: string) =>
  value
    ? new Date(value).toLocaleTimeString("zh-CN", {
        timeZone: "Asia/Shanghai",
        hour12: false,
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
const stamp = (value?: string) =>
  value
    ? new Date(value).toLocaleString("sv-SE", {
        timeZone: "Asia/Shanghai",
        hour12: false,
      })
    : "—";
const today = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
const rows = ref<any[]>([]),
  total = ref(0),
  page = ref(1),
  loading = ref(false),
  error = ref("");
const canWrite = ref(false);
const show = ref(false),
  readonly = ref(false),
  saving = ref(false),
  id = ref(""),
  detail = ref<any>(),
  history = ref(false);
const lessons = ref<any[]>([]),
  lessonIndex = ref(-1),
  lessonLoading = ref(false),
  lessonError = ref("");
const form = reactive<Record<string, any>>({});
const counts: [string, string][] = [
  ["expected_count", "应到人数"],
  ["actual_count", "实到人数"],
  ["leave_count", "请假人数"],
  ["absent_count", "缺勤人数"],
];
const sections: [string, string][] = [
  ["teaching_content", "实际授课内容"],
  ["teaching_situation", "授课情况与完成情况"],
  ["leave_details", "学生请假情况"],
  ["absence_details", "学生缺勤情况"],
  ["classroom_incidents", "课堂异常情况"],
  ["equipment_usage", "设备使用情况"],
];
let request = 0,
  listRequest = 0,
  detailRequest = 0;
async function load() {
  const current = ++listRequest;
  loading.value = true;
  error.value = "";
  try {
    const data = await requestApi<{
      list: any[];
      total: number;
      can_write: boolean;
    }>({ path: base, data: { page: page.value, page_size: 20 } });
    if (current !== listRequest) return;
    rows.value = data.list;
    total.value = data.total;
    canWrite.value = data.can_write;
  } catch (e) {
    if (current === listRequest) {
      rows.value = [];
      error.value = (e as Error).message || "加载失败";
    }
  } finally {
    if (current === listRequest) loading.value = false;
  }
}
async function loadLessons() {
  const current = ++request;
  lessons.value = [];
  lessonIndex.value = -1;
  lessonError.value = "";
  lessonLoading.value = true;
  try {
    const data = await requestApi<{ list: any[] }>({
      path: `${base}/lessons`,
      data: { day: form.lesson_date },
      timeout: 120000,
    });
    if (current === request) lessons.value = data.list;
  } catch (e) {
    if (current === request)
      lessonError.value = (e as Error).message || "课次加载失败";
  } finally {
    if (current === request) lessonLoading.value = false;
  }
}
function create() {
  ++detailRequest;
  id.value = "";
  readonly.value = false;
  detail.value = undefined;
  history.value = false;
  show.value = true;
  Object.assign(form, {
    lesson_date: today(),
    teaching_content: "",
    teaching_situation: "",
    leave_details: "",
    absence_details: "",
    classroom_incidents: "",
    equipment_usage: "",
    change_reason: "",
    expected_count: 0,
    actual_count: 0,
    leave_count: 0,
    absent_count: 0,
  });
  void loadLessons();
}
async function open(row: any, edit = false) {
  const current = ++detailRequest;
  try {
    const data = await requestApi<any>({ path: `${base}/${row.id}` });
    if (current !== detailRequest) return;
    detail.value = data;
    id.value = row.id;
    readonly.value = !edit || !data.can_edit;
    Object.assign(form, data, {
      expected_version_no: data.version_no,
      change_reason: "",
    });
    history.value = false;
    show.value = true;
  } catch (e) {
    if (current === detailRequest)
      uni.showToast({
        title: (e as Error).message || "读取失败",
        icon: "none",
      });
  }
}
async function save() {
  if (saving.value || readonly.value) return;
  const lesson = lessons.value[lessonIndex.value];
  if (!id.value && !lesson) {
    uni.showToast({ title: "请选择本人已结束课次", icon: "none" });
    return;
  }
  if (!form.teaching_content.trim() || !form.teaching_situation.trim()) {
    uni.showToast({ title: "请填写授课内容及授课情况", icon: "none" });
    return;
  }
  const content = Object.fromEntries(
    [...counts, ...sections].map(([key]) => [
      key,
      counts.some(([n]) => n === key) ? Number(form[key]) : form[key],
    ]),
  );
  if (
    counts.some(
      ([key]) =>
        form[key] === "" ||
        !Number.isInteger(content[key]) ||
        Number(content[key]) < 0,
    )
  ) {
    uni.showToast({ title: "请填写完整的非负整数人数", icon: "none" });
    return;
  }
  if (
    content.expected_count !==
    Number(content.actual_count) +
      Number(content.leave_count) +
      Number(content.absent_count)
  ) {
    uni.showToast({ title: "应到须等于实到、请假及缺勤之和", icon: "none" });
    return;
  }
  if (id.value && !form.change_reason.trim()) {
    uni.showToast({ title: "请填写修改原因", icon: "none" });
    return;
  }
  if (
    (Number(form.leave_count) > 0 && !String(form.leave_details || "").trim()) ||
    (Number(form.absent_count) > 0 && !String(form.absence_details || "").trim())
  ) {
    uni.showToast({ title: "请填写对应的请假或缺勤情况", icon: "none" });
    return;
  }
  saving.value = true;
  try {
    await requestApi({
      path: id.value ? `${base}/${id.value}` : base,
      method: id.value ? "PUT" : "POST",
      timeout: 120000,
      data: {
        ...content,
        ...(id.value
          ? {
              expected_version_no: form.expected_version_no,
              change_reason: form.change_reason,
            }
          : { lesson_date: form.lesson_date, lesson_key: lesson.lesson_key }),
      },
    });
    show.value = false;
    uni.showToast({ title: "已保存", icon: "success" });
    await load();
  } catch (e) {
    uni.showToast({ title: (e as Error).message || "保存失败", icon: "none" });
  } finally {
    saving.value = false;
  }
}
onShow(load);
</script>
<template>
  <view class="page">
    <view class="hero">
      <text class="hero-title">{{ show ? (readonly ? '日志详情' : id ? '修改日志' : '填写课堂日志') : '课堂教学日志' }}</text>
      <text class="hero-note">{{ show ? '记录本课次的授课内容、到课人数和课堂情况。' : '查看授课记录，按已结束的课次填写课堂情况。' }}</text>
      <button v-if="show" class="hero-button" :disabled="saving" @tap="show = false">返回列表</button>
      <button v-else-if="canWrite" class="hero-button" @tap="create">＋ 填写课堂日志</button>
    </view>

    <template v-if="show">
      <view class="card">
        <text class="section-title">课次信息</text>
        <template v-if="!id">
          <text class="label">上课日期</text>
          <picker mode="date" :value="form.lesson_date" :end="today()" :disabled="saving"
            @change="form.lesson_date = $event.detail.value; loadLessons()">
            <view class="control">{{ form.lesson_date }} <text>▾</text></view>
          </picker>
          <text class="label">本人已结束课次</text>
          <picker :range="lessons" range-key="label" :value="lessonIndex < 0 ? 0 : lessonIndex"
            :disabled="lessonLoading || saving || !lessons.length" @change="lessonIndex = Number($event.detail.value)">
            <view class="control">{{ lessonLoading ? '正在读取课次…' : lessons[lessonIndex]?.label || (lessons.length ? '选择课次' : '当天暂无可填课次') }} <text>▾</text></view>
          </picker>
          <view v-if="lessonError" class="error" @tap="loadLessons">{{ lessonError }} · 点击重试</view>
        </template>
        <template v-else>
          <text class="course-title">{{ detail?.course_name }} · {{ detail?.class_name }}</text>
          <text class="muted">{{ detail?.lesson_date }} · {{ clock(detail?.starts_at) }}–{{ clock(detail?.ends_at) }} · 第 {{ detail?.version_no }} 版</text>
        </template>
      </view>

      <view class="card">
        <text class="section-title">到课情况</text>
        <view class="count-grid">
          <view v-for="[key, label] in counts" :key="key" class="count-cell">
            <text class="label">{{ label }}</text>
            <text v-if="readonly" class="count-value">{{ form[key] }}</text>
            <input v-else v-model="form[key]" class="control count-input" type="number" :disabled="saving" />
          </view>
        </view>
        <text v-if="!readonly" class="muted">应到 = 实到 + 请假 + 缺勤。迟到但到课计入实到。</text>
      </view>

      <view class="card">
        <text class="section-title">授课记录</text>
        <view v-for="[key, label] in sections" :key="key" class="form-field">
          <text class="label">{{ label }}<text v-if="!readonly && key.startsWith('teaching_')" class="required"> *</text></text>
          <text v-if="readonly" class="read-value">{{ form[key] || '—' }}</text>
          <textarea v-else v-model="form[key]" class="control input-area" :disabled="saving"
            :maxlength="key.startsWith('teaching_') ? 5000 : 4000"
            :placeholder="key.startsWith('teaching_') ? '请填写本课次实际情况' : '无相关情况可留空'" />
        </view>
        <view v-if="id && !readonly" class="form-field">
          <text class="label">修改原因<text class="required"> *</text></text>
          <textarea v-model="form.change_reason" class="control input-area" :disabled="saving" :maxlength="2000" placeholder="请填写本次修改原因" />
        </view>
      </view>
      <button v-if="!readonly" class="primary-button" type="primary" :loading="saving" :disabled="saving" @tap="save">保存日志</button>

      <view v-if="id" class="card">
        <view class="row">
          <text class="section-title">修改历史</text>
          <button size="mini" class="ghost-button" @tap="history = !history">{{ history ? '收起' : '查看' }}</button>
        </view>
        <view v-if="history">
          <view v-for="revision in detail?.history || []" :key="revision.revision_no" class="revision">
            <text class="course-title">第 {{ revision.revision_no }} 版 · {{ stamp(revision.created_at) }}</text>
            <text class="muted">修改原因：{{ revision.change_reason || '首次录入' }}</text>
            <text v-for="[key, label] in [...counts, ...sections]" :key="key" class="read-value">{{ label }}：{{ revision[key] ?? '—' }}</text>
          </view>
        </view>
      </view>
    </template>

    <template v-else>
      <view v-if="error" class="card error" @tap="load">{{ error }} · 点击重试</view>
      <view v-else-if="loading" class="card empty">正在读取课堂日志…</view>
      <view v-else-if="!rows.length" class="card empty">暂无课堂教学日志</view>
      <template v-else>
        <view v-for="row in rows" :key="row.id" class="card log">
          <text class="course-title">{{ row.course_name }} · {{ row.class_name }}</text>
          <text class="muted">{{ row.lesson_date }} · {{ clock(row.starts_at) }}–{{ clock(row.ends_at) }}</text>
          <view class="numbers">
            <text>应到 {{ row.expected_count }}</text><text>实到 {{ row.actual_count }}</text>
            <text>请假 {{ row.leave_count }}</text><text>缺勤 {{ row.absent_count }}</text>
          </view>
          <view class="row actions">
            <button size="mini" class="ghost-button" @tap="open(row)">查看详情</button>
            <button v-if="row.can_edit" size="mini" type="primary" @tap="open(row, true)">修改日志</button>
          </view>
        </view>
        <view v-if="total > 20" class="row pager">
          <button size="mini" :disabled="page <= 1" @tap="page--; load()">上一页</button>
          <text>第 {{ page }} 页 · 共 {{ total }} 条</text>
          <button size="mini" :disabled="page * 20 >= total" @tap="page++; load()">下一页</button>
        </view>
      </template>
    </template>
  </view>
</template>

<style scoped>
.page { min-height: 100vh; box-sizing: border-box; padding: 24rpx 24rpx calc(48rpx + env(safe-area-inset-bottom)); background: #f4f7fc; color: #22374e; }
.hero { padding: 32rpx 28rpx; color: #fff; border-radius: 24rpx; background: linear-gradient(135deg,#164c91,#2578cd); }
.hero-title,.hero-note,.section-title,.label,.course-title,.muted,.read-value { display: block; }
.hero-title { font-size: 40rpx; font-weight: 700; }
.hero-note { margin-top: 10rpx; font-size: 26rpx; line-height: 1.6; }
.hero-button { margin: 20rpx 0 0; background: #fff; color: #175da9; font-size: 28rpx; }
.card { margin-top: 20rpx; padding: 24rpx; border-radius: 20rpx; background: #fff; box-shadow: 0 6rpx 20rpx #1733570b; }
.section-title,.course-title { font-size: 30rpx; font-weight: 650; overflow-wrap: anywhere; }
.label { font-size: 26rpx; font-weight: 600; margin: 12rpx 0 8rpx; }
.required,.error { color: #ad3526; }
.control { width: 100%; min-height: 80rpx; height: auto; box-sizing: border-box; padding: 16rpx 18rpx; border: 1rpx solid #dbe6f4; border-radius: 12rpx; background: #f6f9fd; font-size: 28rpx; line-height: 1.5; }
picker .control { display: flex; justify-content: space-between; align-items: center; gap: 12rpx; }
.count-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 14rpx; margin: 16rpx 0; }
.count-cell { padding: 12rpx; border-radius: 12rpx; background: #f6f9fd; }
.count-cell .label { margin-top: 0; }
.count-input { background: #fff; text-align: center; font-weight: 650; }
.count-value { display: block; font-size: 32rpx; }
.muted { margin-top: 10rpx; color: #60748a; font-size: 24rpx; line-height: 1.6; }
.form-field { margin-top: 20rpx; }
.input-area { height: 160rpx; }
.read-value { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 27rpx; line-height: 1.65; margin-top: 8rpx; }
.row { display: flex; align-items: center; justify-content: space-between; gap: 14rpx; }
.actions { justify-content: flex-end; }
.actions button,.row button { margin: 0; }
.numbers { display: flex; flex-wrap: wrap; gap: 10rpx; margin: 16rpx 0; }
.numbers text { padding: 7rpx 12rpx; border-radius: 10rpx; background: #f0f5fc; font-size: 24rpx; }
.ghost-button { color: #1769c7; background: #edf5ff; }
.primary-button { margin: 20rpx 0; }
.pager { margin-top: 22rpx; color: #60748a; font-size: 24rpx; }
.revision { padding-top: 16rpx; margin-top: 14rpx; border-top: 1rpx solid #e0eaf5; }
.empty { padding: 52rpx 20rpx; color: #60748a; text-align: center; }
.error { margin-top: 12rpx; font-size: 25rpx; overflow-wrap: anywhere; }
</style>
