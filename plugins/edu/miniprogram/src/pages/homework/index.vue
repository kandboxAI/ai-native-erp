<script setup lang="ts">
import { computed, ref } from "vue";
import { onPullDownRefresh, onShow } from "@dcloudio/uni-app";
import {
  listHomeworkTasks,
  homeworkOptions,
  createHomework,
  homeworkLessons,
  type HomeworkLesson,
  type HomeworkTask,
} from "@plugins/edu/miniprogram/src/api/eduHomeworkCollection";

const loading = ref(true);
const capabilities = ref({
  can_manage: false,
  can_review: false,
  can_submit: false,
  offerings: [] as { id: string; label: string }[],
});
const teacherView = computed(
  () => capabilities.value.can_manage || capabilities.value.can_review,
);
const publishing = ref(false);
const showPublish = ref(false);
const offeringIndex = ref(-1);
const keyword = ref("");
const lessonDate=ref(new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Shanghai'}));
const lessons=ref<HomeworkLesson[]>([]),lessonError=ref(''),lessonLoading=ref(false);
let lessonRequest=0;
async function loadLessons(){
  const request=++lessonRequest;lessons.value=[];offeringIndex.value=-1;lessonError.value='';lessonLoading.value=true;
  try{const data=await homeworkLessons(lessonDate.value);if(request===lessonRequest){lessons.value=data.list;offeringIndex.value=data.list.length===1?0:-1;}}
  catch(e){if(request===lessonRequest)lessonError.value=(e as Error).message || '课次加载失败，请重试';}
  finally{if(request===lessonRequest)lessonLoading.value=false;}
}
function togglePublish(){
  if (publishing.value) return;
  showPublish.value = !showPublish.value;
  if (showPublish.value) void loadLessons();
}
const title = ref("");
const description = ref("");
const defaultDeadline = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000);
const deadlineDate = ref(`${defaultDeadline.getFullYear()}-${String(defaultDeadline.getMonth()+1).padStart(2,"0")}-${String(defaultDeadline.getDate()).padStart(2,"0")}`);
const deadlineTime = ref("23:59");
const loadError = ref("");
async function publish() {
  const offering = lessons.value[offeringIndex.value];
  if (publishing.value) return;
  if (
    !offering ||
    !title.value.trim() ||
    !description.value.trim() ||
    !deadlineDate.value
  ) {
    uni.showToast({ title: "请填写课程、标题、要求及截止日期", icon: "none" });
    return;
  }
  publishing.value = true;
  try {
    await createHomework({
      offering_id: offering.offering_id,
      lesson_date:offering.lesson_date,lesson_key:offering.lesson_key,
      title: title.value.trim(),
      description: description.value.trim(),
      deadline_at: `${deadlineDate.value}T${deadlineTime.value}:00+08:00`,
      correction_enabled: true, correction_hours: 48,
    });
    showPublish.value = false;
    title.value = "";
    description.value = "";
    uni.showToast({ title: "发布成功", icon: "success" });
    await load();
  } catch (error) {
    uni.showToast({
      title: (error as Error).message || "发布失败",
      icon: "none",
    });
  } finally {
    publishing.value = false;
  }
}
const tasks = ref<HomeworkTask[]>([]);
const tab = ref<"todo" | "done" | "all">("todo");

const tabs = [
  { key: "todo", label: "待提交" },
  { key: "done", label: "已提交" },
  { key: "all", label: "全部" },
] as const;

const visible = computed(() => {
  if (teacherView.value) {
    const query = keyword.value.trim().toLowerCase();
    return query ? tasks.value.filter(row =>
      [row.title, row.class_name, row.course_name].some(value => value?.toLowerCase().includes(query))
    ) : tasks.value;
  }
  const rows = tasks.value.filter((row) => row.my_recipient_id);
  if (tab.value === "todo")
    return rows.filter(
      (row) =>
        row.my_status_code !== "reviewed" && row.my_status_code !== "submitted",
    );
  if (tab.value === "done")
    return rows.filter(
      (row) =>
        row.my_status_code === "submitted" || row.my_status_code === "reviewed",
    );
  return rows;
});

const todoCount = computed(
  () =>
    tasks.value.filter(
      (row) =>
        row.my_recipient_id &&
        row.my_status_code !== "submitted" &&
        row.my_status_code !== "reviewed",
    ).length,
);

function deadlineText(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("sv-SE", { timeZone: "Asia/Shanghai", hour12: false }).slice(0,16);
}

function statusTone(row: HomeworkTask) {
  if (row.my_status_code === "reviewed") return "reviewed";
  if (row.my_status_code === "submitted") return "submitted";
  return row.status_code === "closed" ? "closed" : "pending";
}

function statusText(row: HomeworkTask) {
  const tone = statusTone(row);
  return {
    reviewed: "已批阅",
    submitted: "已提交",
    closed: "已截止",
    pending: "待提交",
  }[tone];
}

async function load() {
  loading.value = true;
  try {
    loadError.value = "";
    capabilities.value = await homeworkOptions();
    const rows: HomeworkTask[] = [];
    for (let page = 1; ; page++) {
      const data = await listHomeworkTasks({ page, page_size: 100 });
      rows.push(...data.list);
      if (rows.length >= data.total || data.list.length < 100) break;
    }
    tasks.value = rows;
  } catch (error) {
    loadError.value = (error as Error).message || "作业加载失败";
    uni.showToast({
      title: (error as Error).message || "作业加载失败",
      icon: "none",
    });
  } finally {
    loading.value = false;
    uni.stopPullDownRefresh();
  }
}

function openTask(id: string) {
  uni.navigateTo({ url: `/pages/homework-detail/index?id=${id}` });
}

onShow(() => load());
onPullDownRefresh(() => load());
</script>

<template>
  <view class="hw-page">
    <view class="hw-hero">
      <text class="hero-title">{{ showPublish ? '发布作业' : '作业收集' }}</text>
      <text class="hero-desc">{{ showPublish ? '选课次，填写作业要求，再设置提交截止时间。' : teacherView ? '管理作业任务，跟进提交和批阅。' : '查看待提交和已完成的作业。' }}</text>
      <text v-if="!teacherView && !loading" class="hero-stat">{{ todoCount }} 项待提交</text>
      <button v-if="capabilities.can_manage" class="hero-button" :disabled="publishing" @tap="togglePublish">
        {{ showPublish ? '返回作业列表' : '＋ 发布作业' }}
      </button>
    </view>

    <template v-if="showPublish">
      <view class="form-card">
        <text class="section-title">课次信息</text>
        <text class="field-label">上课日期</text>
        <picker mode="date" :value="lessonDate" :end="new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Shanghai'})" :disabled="publishing"
          @change="lessonDate = $event.detail.value; loadLessons()">
          <view class="field picker-field">{{ lessonDate }} <text>▾</text></view>
        </picker>
        <text class="field-label">本人已结束课次</text>
        <picker :range="lessons" range-key="label" :value="offeringIndex < 0 ? 0 : offeringIndex"
          :disabled="lessonLoading || publishing || !lessons.length" @change="offeringIndex = Number($event.detail.value)">
          <view class="field picker-field">{{ lessonLoading ? '正在加载课次…' : lessons[offeringIndex]?.label || (lessons.length ? '请选择课次' : '当天暂无可选课次') }} <text>▾</text></view>
        </picker>
        <text v-if="lessonError" class="form-error" @tap="loadLessons">{{ lessonError }} · 点击重试</text>
      </view>
      <view class="form-card">
        <text class="section-title">作业内容</text>
        <text class="field-label">作业标题</text>
        <input v-model="title" class="field" :disabled="publishing" :maxlength="160" placeholder="请输入作业标题" />
        <text class="field-label">作业要求</text>
        <textarea v-model="description" class="field input-area" :disabled="publishing" :maxlength="5000" placeholder="请说明作业内容和提交要求" />
        <view class="deadline-grid">
          <view>
            <text class="field-label">截止日期</text>
            <picker mode="date" :value="deadlineDate" :disabled="publishing" @change="deadlineDate = $event.detail.value">
              <view class="field">{{ deadlineDate || '请选择' }}</view>
            </picker>
          </view>
          <view>
            <text class="field-label">截止时间</text>
            <picker mode="time" :value="deadlineTime" :disabled="publishing" @change="deadlineTime = $event.detail.value">
              <view class="field">{{ deadlineTime }}</view>
            </picker>
          </view>
        </view>
      </view>
      <button class="publish-button" type="primary" :loading="publishing" :disabled="publishing || !lessons[offeringIndex]" @tap="publish">
        确认发布
      </button>
    </template>

    <template v-else>
      <view v-if="teacherView" class="task-search">
        <input v-model="keyword" placeholder="搜索作业、班级或课程" />
        <button v-if="keyword" size="mini" @tap="keyword = ''">清空</button>
      </view>
      <view v-else class="hw-tabs">
        <view v-for="item in tabs" :key="item.key" class="hw-tab" :class="{ active: tab === item.key }" @tap="tab = item.key">
          <text>{{ item.label }}</text>
        </view>
      </view>
      <view v-if="loadError" class="hw-empty form-error" @tap="load">{{ loadError }} · 点击重试</view>
      <view v-else-if="loading" class="hw-empty">正在加载作业…</view>
      <view v-else-if="!visible.length" class="hw-empty">{{ keyword ? '未找到匹配的作业' : '暂无相关作业' }}</view>
      <template v-else>
        <view v-for="row in visible" :key="row.id" class="hw-card" @tap="openTask(row.id)">
          <view class="card-head">
            <text class="card-title">{{ row.title }}</text>
            <text class="card-badge" :class="statusTone(row)">{{ teacherView ? row.status_label : statusText(row) }}</text>
          </view>
          <text class="card-meta">{{ row.course_name }} · {{ row.class_name }}<text v-if="!teacherView && row.teacher_name"> · {{ row.teacher_name }}</text></text>
          <view v-if="teacherView" class="task-progress">
            <text>已提交 {{ row.submitted_count }}/{{ row.student_count }}</text>
            <text>已批阅 {{ row.reviewed_count }}</text>
          </view>
          <text class="card-meta">截止 {{ deadlineText(row.deadline_at) }}</text>
          <text v-if="!teacherView && row.status_code === 'closed'" class="card-meta">
            {{ row.late_first_allowed ? '原截止已到，可首次迟交或按要求订正' : '已截止，不可提交' }}
          </text>
          <view class="card-foot">
            <text v-if="row.lesson_date">课次 {{ row.lesson_date }}</text>
            <text>{{ teacherView ? '查看与批阅' : '查看作业' }} ›</text>
          </view>
        </view>
      </template>
    </template>
  </view>
</template>

<style scoped>
.hw-page { min-height: 100vh; box-sizing: border-box; padding: 24rpx 24rpx calc(48rpx + env(safe-area-inset-bottom)); background: #f4f7fc; color: #23374d; }
.hw-hero { padding: 32rpx 28rpx; border-radius: 24rpx; color: #fff; background: linear-gradient(135deg,#164c91,#277adc); }
.hero-title,.hero-desc,.hero-stat,.section-title,.field-label,.form-error,.card-meta { display: block; }
.hero-title { font-size: 40rpx; font-weight: 700; }
.hero-desc { margin-top: 10rpx; font-size: 26rpx; line-height: 1.6; }
.hero-stat { margin-top: 12rpx; font-size: 28rpx; font-weight: 600; }
.hero-button { margin: 20rpx 0 0; background: #fff; color: #155db1; font-size: 28rpx; }
.hw-card,.form-card,.hw-empty,.task-search,.hw-tabs { margin-top: 20rpx; border-radius: 20rpx; background: #fff; box-shadow: 0 6rpx 18rpx #17335709; }
.hw-card,.form-card { padding: 24rpx; }
.section-title { font-size: 30rpx; font-weight: 650; margin-bottom: 8rpx; }
.field-label { margin: 18rpx 0 8rpx; color: #344b65; font-size: 26rpx; font-weight: 600; }
.field { box-sizing: border-box; width: 100%; min-height: 82rpx; height: auto; padding: 16rpx; font-size: 28rpx; line-height: 1.55; border: 1rpx solid #dce7f5; border-radius: 12rpx; background: #f6f9fd; }
.picker-field { display: flex; justify-content: space-between; gap: 12rpx; align-items: center; }
.input-area { height: 190rpx; }
.deadline-grid { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr); gap: 14rpx; }
.form-error { margin-top: 12rpx; color: #a93627; font-size: 25rpx; overflow-wrap: anywhere; }
.publish-button { margin-top: 20rpx; }
.task-search { display: flex; align-items: center; gap: 12rpx; padding: 12rpx 18rpx; }
.task-search input { flex: 1; min-width: 0; min-height: 64rpx; font-size: 27rpx; }
.task-search button { margin: 0; }
.hw-tabs { display: flex; }
.hw-tab { flex: 1; padding: 20rpx 0; text-align: center; color: #5d7288; font-size: 27rpx; }
.hw-tab.active { color: #1769cb; font-weight: 700; border-bottom: 4rpx solid #1769cb; }
.hw-empty { padding: 48rpx 18rpx; text-align: center; color: #60768d; }
.card-head,.card-foot { display: flex; align-items: flex-start; justify-content: space-between; gap: 12rpx; }
.card-title { min-width: 0; font-size: 30rpx; font-weight: 650; overflow-wrap: anywhere; }
.card-badge { flex-shrink: 0; padding: 5rpx 12rpx; border-radius: 99rpx; font-size: 22rpx; color: #1664bb; background: #edf4ff; }
.card-badge.closed { color: #566d85; background: #eef1f6; }
.card-badge.reviewed { color: #16734c; background: #eaf8f0; }
.card-meta,.card-foot { margin-top: 10rpx; color: #60748a; font-size: 25rpx; line-height: 1.55; }
.task-progress { display: flex; flex-wrap: wrap; gap: 10rpx; margin-top: 14rpx; }
.task-progress text { padding: 7rpx 12rpx; color: #245e9f; font-size: 24rpx; background: #edf5ff; border-radius: 8rpx; }
.card-foot { justify-content: flex-end; border-top: 1rpx solid #e4ecf5; padding-top: 12rpx; margin-top: 16rpx; }
.card-foot text:first-child:not(:last-child) { margin-right: auto; }
.card-foot text:last-child { color: #1769cb; }
</style>
