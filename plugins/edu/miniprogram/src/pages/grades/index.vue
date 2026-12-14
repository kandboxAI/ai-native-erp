<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onPullDownRefresh } from "@dcloudio/uni-app";
import { appStore } from "@/store/app";
import {
  publishedExams,
  studentResults,
  type Exam,
  type StudentResult,
} from "@plugins/edu/miniprogram/src/api/eduExamRegister";
const teacherView = computed(() =>
  (appStore.state.account?.permissions || []).includes("education:grade:view"),
);
const loading = ref(false),
  error = ref("");
const exams = ref<Exam[]>([]);
const students = ref<{ id: string; name: string }[]>([]);
const studentId = ref("");
const results = ref<StudentResult[]>([]);
const selected = ref<StudentResult>();
let sequence = 0;
const studentIndex = computed(() =>
  Math.max(
    0,
    students.value.findIndex((s) => s.id === studentId.value),
  ),
);
async function load() {
  const request = ++sequence;
  loading.value = true;
  error.value = "";
  selected.value = undefined;
  try {
    if (teacherView.value) {
      const rows = await publishedExams();
      if (request === sequence) exams.value = rows;
    } else {
      const data = await studentResults(studentId.value || undefined);
      if (request === sequence) {
        students.value = data.students;
        studentId.value = data.current_student_id || "";
        results.value = data.results;
      }
    }
  } catch (e) {
    if (request === sequence)
      error.value = e instanceof Error ? e.message : "读取失败，请重试";
  } finally {
    if (request === sequence) loading.value = false;
    uni.stopPullDownRefresh();
  }
}
function changeStudent(e: { detail: { value: string } }) {
  studentId.value = students.value[Number(e.detail.value)]?.id || "";
  void load();
}
function openExam(row: Exam) {
  uni.navigateTo({
    url: `/pages/grade-sheet-detail/index?id=${encodeURIComponent(row.id)}`,
  });
}
onLoad(() => void load());
onPullDownRefresh(() => void load());
</script>
<template>
  <view class="page"
    ><view class="hero"
      ><text class="eyebrow">考试成绩</text
      ><text class="title">{{ teacherView ? "班级成绩" : "我的成绩" }}</text
      ><text class="sub">按考试查看各科成绩</text
      ><picker
        v-if="!teacherView && students.length > 1"
        :range="students"
        range-key="name"
        :value="studentIndex"
        @change="changeStudent"
        ><view class="child-picker"
          >{{ students[studentIndex]?.name }}<text>切换学生 ›</text></view
        ></picker
      ></view
    >
    <view v-if="loading" class="state">正在读取成绩…</view
    ><view v-else-if="error" class="state" @tap="load"
      >{{ error }} · 点击重试</view
    >
    <template v-else-if="teacherView"
      ><view v-for="e in exams" :key="e.id" class="exam-card" @tap="openExam(e)"
        ><view class="card-heading"
          ><text class="card-title">{{ e.exam_name }}</text
          ><text class="status">已发布</text></view
        ><text class="sub">{{ e.start_date }} 至 {{ e.end_date }}</text
        ><view class="card-bottom"
          ><text>{{ e.class_count }} 个授权班级</text
          ><text class="link">查看成绩 ›</text></view
        ></view
      ><view v-if="!exams.length" class="state"
        >暂无已发布考试成绩</view
      ></template
    >
    <template v-else
      ><view
        v-for="r in results"
        :key="r.exam_id"
        class="exam-card"
        @tap="selected = r"
        ><view class="card-heading"
          ><text class="card-title">{{ r.exam_name }}</text
          ><text class="status">已发布</text></view
        ><text class="sub">{{ r.class_name }} · {{ r.start_date }}</text
        ><view class="score-grid"
          ><view v-for="s in r.subjects" :key="s.id" class="score-cell"
            ><text class="subject">{{ s.name }}</text
            ><text class="score">{{
              r.scores[s.id]?.is_absent
                ? "缺考"
                : (r.scores[s.id]?.score_value ?? "—")
            }}</text
            ><text v-if="r.scores[s.id]?.followups.length" class="follow-label"
              >有补考 / 重修记录</text
            ></view
          ></view
        ><view class="card-bottom"
          ><text
            >总分 <text class="total">{{ r.total_score ?? "—" }}</text></text
          ><text class="link">分项与后续记录 ›</text></view
        ></view
      ><view v-if="!results.length" class="state"
        >暂无已发布成绩</view
      ></template
    >
    <view v-if="selected" class="modal-mask" @tap="selected = undefined"
      ><view class="modal" @tap.stop
        ><view class="modal-heading"
          ><text>{{ selected.exam_name }}</text
          ><text @tap="selected = undefined">关闭</text></view
        ><scroll-view scroll-y class="modal-scroll"
          ><view
            v-for="s in selected.subjects"
            :key="s.id"
            class="detail-subject"
            ><view class="card-heading"
              ><text class="card-title">{{ s.name }}</text
              ><text class="total">{{
                selected.scores[s.id]?.is_absent
                  ? "原考缺考"
                  : (selected.scores[s.id]?.score_value ?? "—")
              }}</text></view
            ><view
              v-for="i in selected.scores[s.id]?.items"
              :key="i.id"
              class="item"
              ><view
                ><text>{{ i.item_name }}</text
                ><text class="sub"
                  >满分{{ i.full_score }} · 占{{ i.weight_ratio }}%</text
                ></view
              ><text>{{
                selected.scores[s.id]?.is_absent ? "—" : (i.score_value ?? "—")
              }}</text></view
            ><view
              v-for="f in selected.scores[s.id]?.followups"
              :key="f.id"
              class="follow"
              ><view class="card-heading"
                ><text
                  >{{ f.kind_key === "makeup" ? "补考" : "重修" }} ·
                  {{ f.attempt_date }}</text
                ><text class="total"
                  >{{ f.score_value }} / {{ f.full_score }} 分</text
                ></view
              ><text class="sub">{{ f.explanation }}</text></view
            ></view
          ></scroll-view
        ></view
      ></view
    >
  </view>
</template>
<style scoped>
.page {
  min-height: 100vh;
  padding: 28rpx;
  background: #f5f7fb;
  box-sizing: border-box;
  color: #23344a;
}
.hero {
  padding: 34rpx;
  border-radius: 24rpx;
  background: linear-gradient(130deg, #e9f1ff, #f0f5fd);
  margin-bottom: 24rpx;
}
.eyebrow {
  display: block;
  font-size: 22rpx;
  letter-spacing: 3rpx;
  color: #597495;
}
.title {
  display: block;
  font-size: 44rpx;
  font-weight: 700;
  margin: 12rpx 0;
}
.sub {
  display: block;
  font-size: 24rpx;
  color: #8190a2;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.exam-card {
  background: #fff;
  border: 1rpx solid #e9edf3;
  padding: 28rpx;
  border-radius: 22rpx;
  margin-bottom: 22rpx;
}
.card-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 18rpx;
}
.card-title {
  font-size: 30rpx;
  font-weight: 600;
  min-width: 0;
  overflow-wrap: anywhere;
}
.status {
  color: #257857;
  background: #edf8f1;
  padding: 6rpx 14rpx;
  border-radius: 10rpx;
  font-size: 22rpx;
  flex-shrink: 0;
}
.card-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-top: 1rpx solid #edf0f5;
  padding-top: 22rpx;
  margin-top: 22rpx;
  font-size: 24rpx;
  color: #8190a2;
}
.link {
  color: #4373c9;
}
.score-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20rpx;
  margin-top: 24rpx;
}
.score-cell {
  padding: 18rpx;
  background: #f7f9fc;
  border-radius: 14rpx;
}
.subject {
  display: block;
  color: #8190a2;
  font-size: 24rpx;
}
.score {
  display: block;
  font-size: 42rpx;
  font-weight: 600;
  margin-top: 8rpx;
}
.total {
  font-size: 32rpx;
  font-weight: 600;
  color: #2e5d9f;
}
.follow-label {
  display: block;
  font-size: 20rpx;
  color: #a3792e;
  margin-top: 8rpx;
}
.state {
  text-align: center;
  padding: 80rpx 24rpx;
  font-size: 26rpx;
  color: #8190a2;
}
.child-picker {
  display: flex;
  justify-content: space-between;
  margin-top: 24rpx;
  padding: 20rpx;
  background: #fff;
  border-radius: 12rpx;
  font-size: 26rpx;
}
.modal-mask {
  position: fixed;
  inset: 0;
  background: #10243e80;
  display: flex;
  align-items: flex-end;
  z-index: 50;
}
.modal {
  background: #fff;
  border-radius: 28rpx 28rpx 0 0;
  width: 100%;
  padding-bottom: env(safe-area-inset-bottom);
}
.modal-heading {
  display: flex;
  justify-content: space-between;
  padding: 30rpx;
  font-size: 30rpx;
  font-weight: 600;
  border-bottom: 1rpx solid #edf0f5;
}
.modal-scroll {
  max-height: 70vh;
  height: 70vh;
}
.detail-subject {
  padding: 28rpx;
  border-bottom: 12rpx solid #f5f7fb;
}
.item {
  display: flex;
  justify-content: space-between;
  padding: 18rpx 0;
  font-size: 26rpx;
}
.follow {
  padding: 20rpx;
  background: #f7f9fc;
  border-radius: 12rpx;
  margin-top: 18rpx;
}
</style>
