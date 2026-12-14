<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import {
  getMobileSatisfactionSurvey,
  getMobileSatisfactionSurveys,
  submitMobileSatisfactionSurvey,
} from "@plugins/edu/miniprogram/src/api/eduMobile";
import {
  appStore,
  bootstrapStore,
  refreshEducationContext,
} from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import type {
  SatisfactionRating,
  SatisfactionSurveyDetail,
  SatisfactionSurveyListItem,
} from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";

bootstrapStore();

const loading = ref(false);
const surveys = ref<SatisfactionSurveyListItem[]>([]);
const current = ref<SatisfactionSurveyDetail>();
const identityMode = ref<"real_name" | "anonymous" | "">("");
const submitting = ref(false);
const answers = reactive<
  Record<string, { rating?: SatisfactionRating; explanation: string }>
>({});

const classCode = computed(
  () =>
    appStore.state.account?.classCode ||
    appStore.currentProfile.value.classCode ||
    appStore.profiles.student.classCode ||
    "",
);
const ratingOptions: Array<{ value: SatisfactionRating; label: string }> = [
  { value: "very_satisfied", label: "非常满意" },
  { value: "satisfied", label: "满意" },
  { value: "dissatisfied", label: "不满意" },
  { value: "very_dissatisfied", label: "非常不满意" },
];
const pendingCount = computed(
  () => surveys.value.filter((item) => !item.submitted && item.status === "published").length,
);

async function loadList() {
  try {
    await refreshEducationContext();
  } catch (error) {
    uni.showToast({
      title: (error as Error).message || "学生身份加载失败",
      icon: "none",
    });
    return;
  }
  if (appStore.state.currentRole !== "student") {
    uni.showToast({ title: "仅学生本人可以填写", icon: "none" });
    return;
  }
  if (!classCode.value) {
    uni.showToast({ title: "当前账号未绑定班级", icon: "none" });
    return;
  }
  loading.value = true;
  try {
    const data = await getMobileSatisfactionSurveys(classCode.value);
    surveys.value = data.list;
  } catch (error) {
    uni.showToast({ title: (error as Error).message || "加载失败", icon: "none" });
  } finally {
    loading.value = false;
  }
}

async function openSurvey(item: SatisfactionSurveyListItem) {
  if (item.submitted) {
    uni.showModal({
      title: "已提交",
      content: `你已于 ${item.submittedAt || "此前"} 完成提交，答案不能查看或修改。`,
      showCancel: false,
    });
    return;
  }
  if (item.status !== "published") {
    uni.showToast({ title: "该调查已截止", icon: "none" });
    return;
  }
  loading.value = true;
  try {
    const data = await getMobileSatisfactionSurvey(item.id, classCode.value);
    current.value = data;
    identityMode.value = "";
    Object.keys(answers).forEach((key) => delete answers[key]);
    data.items.forEach((row) => {
      answers[row.id] = { explanation: "" };
    });
  } catch (error) {
    uni.showToast({ title: (error as Error).message || "加载失败", icon: "none" });
  } finally {
    loading.value = false;
  }
}

function chooseRating(itemId: string, rating: SatisfactionRating) {
  const answer = answers[itemId];
  if (!answer) return;
  answer.rating = rating;
  if (!["dissatisfied", "very_dissatisfied"].includes(rating)) {
    answer.explanation = "";
  }
}

async function submitSurvey() {
  if (!current.value || submitting.value) return;
  const mode = identityMode.value;
  if (!mode) {
    uni.showToast({ title: "请选择实名或匿名提交", icon: "none" });
    return;
  }
  for (const item of current.value.items) {
    const answer = answers[item.id];
    if (!answer?.rating) {
      uni.showToast({ title: `请评价《${item.courseName}》`, icon: "none" });
      return;
    }
    if (
      ["dissatisfied", "very_dissatisfied"].includes(answer.rating) &&
      !answer.explanation.trim()
    ) {
      uni.showToast({ title: `请填写《${item.courseName}》的说明`, icon: "none" });
      return;
    }
  }
  const confirmed = await new Promise<boolean>((resolve) => {
    uni.showModal({
      title: "确认提交",
      content: "每月只能提交一次，提交后不能查看、修改或重新提交。是否确认？",
      confirmText: "确认提交",
      success: (result) => resolve(Boolean(result.confirm)),
      fail: () => resolve(false),
    });
  });
  if (!confirmed) return;
  submitting.value = true;
  try {
    await submitMobileSatisfactionSurvey(current.value.id, classCode.value, {
      identity_mode: mode,
      answers: current.value.items.map((item) => {
        const answer = answers[item.id]!;
        return {
          item_id: item.id,
          rating: answer.rating!,
          explanation: answer.explanation.trim() || undefined,
        };
      }),
    });
    uni.showToast({ title: "提交成功", icon: "success" });
    current.value = undefined;
    await loadList();
  } catch (error) {
    uni.showToast({ title: (error as Error).message || "提交失败", icon: "none" });
  } finally {
    submitting.value = false;
  }
}

onShow(() => {
  void loadList();
});
</script>

<template>
  <view class="page">
    <view class="hero">
      <text class="hero-kicker">教学反馈</text>
      <text class="hero-title">教师满意度调查</text>
      <text class="hero-desc">本着真实、公平原则完成评价。提交后不可修改。</text>
      <view class="hero-meta">
        <text>{{ appStore.currentProfile.value.name }}</text>
        <text>{{ appStore.currentStudent.value.className }}</text>
        <text>待填写 {{ pendingCount }}</text>
      </view>
    </view>

    <view v-if="!current" class="survey-list">
      <view v-if="loading" class="state-card">正在加载调查…</view>
      <view v-else-if="!surveys.length" class="state-card">暂无需要填写的满意度调查</view>
      <view
        v-for="item in surveys"
        :key="item.id"
        class="survey-card"
        :class="{ disabled: item.submitted || item.status !== 'published' }"
        @click="openSurvey(item)"
      >
        <view class="survey-head">
          <view>
            <text class="month">{{ item.month }}</text>
            <text class="survey-title">{{ item.title }}</text>
          </view>
          <text class="badge" :class="item.submitted ? 'done' : item.status">
            {{ item.submitted ? "已提交" : item.status === "published" ? "待填写" : "已截止" }}
          </text>
        </view>
        <view class="survey-info">
          <text>{{ item.itemCount }} 门课程</text>
          <text>截止 {{ item.deadline }}</text>
        </view>
        <text v-if="item.submitted" class="submitted-tip">答案不可查看或修改</text>
      </view>
    </view>

    <view v-else class="form-card">
      <view class="form-heading">
        <text class="form-title">{{ current.title }}</text>
        <text class="form-subtitle">{{ current.month }} · {{ current.className }}</text>
      </view>

      <view class="identity-section">
        <text class="section-title">提交方式（必选）</text>
        <view class="identity-options">
          <view class="identity-option" :class="{ active: identityMode === 'real_name' }" @click="identityMode = 'real_name'">
            <text class="identity-name">实名提交</text>
            <text>教务科可查看身份</text>
          </view>
          <view class="identity-option" :class="{ active: identityMode === 'anonymous' }" @click="identityMode = 'anonymous'">
            <text class="identity-name">匿名提交</text>
            <text>教师仅查看汇总</text>
          </view>
        </view>
        <text class="privacy-tip">无论选择实名或匿名，教务科和管理员均可追溯提交人。</text>
      </view>

      <view v-for="(item, index) in current.items" :key="item.id" class="question-card">
        <view class="question-title">
          <text class="question-index">{{ index + 1 }}</text>
          <view><text class="course-name">{{ item.courseName }}</text><text class="teacher-name">任课教师：{{ item.instructorName }}</text></view>
        </view>
        <view class="rating-grid">
          <view
            v-for="option in ratingOptions"
            :key="option.value"
            class="rating-option"
            :class="{ active: answers[item.id]?.rating === option.value }"
            @click="chooseRating(item.id, option.value)"
          >{{ option.label }}</view>
        </view>
        <textarea
          v-if="['dissatisfied', 'very_dissatisfied'].includes(answers[item.id]?.rating || '')"
          v-model="answers[item.id]!.explanation"
          class="reason-input"
          maxlength="1000"
          placeholder="请简要说明不满意的原因（必填）"
        />
      </view>

      <view class="submit-bar">
        <button class="back-button" @click="current = undefined">返回</button>
        <button class="submit-button" :loading="submitting" @click="submitSurvey">确认提交</button>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.page { min-height: 100vh; padding: 28rpx; color: #18324a; background: #f4f7fb; box-sizing: border-box; }
.hero { padding: 36rpx; color: #fff; background: linear-gradient(135deg, #1769e0, #42a5f5); border-radius: 28rpx; box-shadow: 0 16rpx 38rpx rgba(23, 105, 224, .2); }
.hero-kicker { display: block; font-size: 22rpx; opacity: .8; }
.hero-title { display: block; margin-top: 8rpx; font-size: 40rpx; font-weight: 700; }
.hero-desc { display: block; margin-top: 12rpx; font-size: 25rpx; line-height: 1.6; opacity: .9; }
.hero-meta { display: flex; flex-wrap: wrap; gap: 12rpx; margin-top: 22rpx; }
.hero-meta text { padding: 8rpx 15rpx; font-size: 22rpx; background: rgba(255,255,255,.16); border-radius: 999rpx; }
.survey-list, .form-card { margin-top: 24rpx; }
.state-card, .survey-card, .form-card, .question-card { background: #fff; border: 1rpx solid #e7edf5; border-radius: 24rpx; }
.state-card { padding: 70rpx 30rpx; color: #8a98aa; text-align: center; }
.survey-card { padding: 28rpx; margin-bottom: 20rpx; }
.survey-card.disabled { opacity: .72; }
.survey-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 20rpx; }
.month { display: block; color: #1769e0; font-size: 22rpx; font-weight: 600; }
.survey-title { display: block; margin-top: 8rpx; font-size: 30rpx; font-weight: 650; }
.badge { flex: none; padding: 8rpx 14rpx; color: #1769e0; font-size: 21rpx; background: #eaf3ff; border-radius: 999rpx; }
.badge.done { color: #1c8b61; background: #e8f8f1; }
.badge.closed { color: #7f8b9a; background: #eef1f5; }
.survey-info { display: flex; justify-content: space-between; margin-top: 22rpx; color: #718096; font-size: 23rpx; }
.submitted-tip { display: block; margin-top: 16rpx; color: #9aa6b5; font-size: 22rpx; }
.form-card { padding: 28rpx; }
.form-title { display: block; font-size: 32rpx; font-weight: 700; }
.form-subtitle, .teacher-name { display: block; margin-top: 8rpx; color: #7d8da1; font-size: 23rpx; }
.identity-section { padding: 26rpx 0; border-bottom: 1rpx solid #edf1f6; }
.section-title { font-size: 27rpx; font-weight: 650; }
.identity-options { display: grid; grid-template-columns: 1fr 1fr; gap: 16rpx; margin-top: 18rpx; }
.identity-option { padding: 22rpx; color: #7d8da1; font-size: 22rpx; border: 2rpx solid #e3e9f1; border-radius: 18rpx; }
.identity-option.active { color: #1769e0; background: #eef6ff; border-color: #1769e0; }
.identity-name { display: block; margin-bottom: 8rpx; color: #2b465f; font-size: 26rpx; font-weight: 650; }
.privacy-tip { display: block; margin-top: 16rpx; color: #8c99a9; font-size: 21rpx; line-height: 1.5; }
.question-card { padding: 26rpx; margin-top: 22rpx; background: #fbfdff; }
.question-title { display: flex; align-items: flex-start; gap: 16rpx; }
.question-index { display: grid; width: 42rpx; height: 42rpx; color: #fff; font-size: 22rpx; place-items: center; background: #1769e0; border-radius: 50%; }
.course-name { display: block; font-size: 28rpx; font-weight: 650; }
.rating-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14rpx; margin-top: 22rpx; }
.rating-option { padding: 19rpx 10rpx; color: #61758b; font-size: 24rpx; text-align: center; background: #f3f6fa; border: 2rpx solid transparent; border-radius: 16rpx; }
.rating-option.active { color: #1769e0; background: #eaf3ff; border-color: #1769e0; }
.reason-input { width: 100%; height: 150rpx; padding: 20rpx; margin-top: 18rpx; font-size: 24rpx; background: #fff; border: 1rpx solid #dfe6ef; border-radius: 16rpx; box-sizing: border-box; }
.submit-bar {
  position: sticky;
  bottom: 0;
  z-index: 8;
  display: grid;
  grid-template-columns: 1fr 2fr;
  gap: 18rpx;
  margin: 32rpx -28rpx -28rpx;
  padding: 20rpx 28rpx calc(20rpx + env(safe-area-inset-bottom));
  background: rgba(255, 255, 255, .98);
  border-top: 1rpx solid #e7edf5;
  border-radius: 0 0 24rpx 24rpx;
  box-shadow: 0 -10rpx 30rpx rgba(23, 47, 81, .07);
}
.back-button, .submit-button {
  display: flex;
  width: 100%;
  height: 88rpx;
  align-items: center;
  justify-content: center;
  padding: 0 20rpx;
  margin: 0;
  font-size: 28rpx;
  line-height: 1;
  border-radius: 18rpx;
  box-sizing: border-box;
}
.back-button::after, .submit-button::after { border: 0; }
.back-button { color: #52677d; background: #fff; border: 2rpx solid #dbe4ee; }
.submit-button { color: #fff; background: #1769e0; box-shadow: 0 10rpx 22rpx rgba(23, 105, 224, .2); }
.back-button:active { background: #f3f6fa; }
.submit-button:active { background: #125ac1; }
</style>
