<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { isStudentAffairs } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";

type SafetyReport = {
  id: string;
  location: string;
  description: string;
  severity: string;
  status: string;
  reporter: string;
  reportedAt: string;
};

const type = ref("class");
const submitted = ref(false);
const showSafetyForm = ref(false);
const severity = ref("较急");
const severityOptions = ["一般", "较急", "紧急"];
const safetyLocation = ref("实训楼一层东侧走廊");
const safetyDescription = ref("消防通道堆放杂物，影响正常通行。");
const submittedRecord = ref<SafetyReport | null>(null);
const safetyReports = ref<SafetyReport[]>([]);
const SAFETY_STORAGE_KEY = "edu-safety-reports-v1";

bootstrapStore();

const affairsView = computed(() => isStudentAffairs());

function seedSafetyReports(): SafetyReport[] {
  return [
    {
      id: "AQ-260927-001",
      location: "实训楼一层东侧走廊",
      description: "消防通道堆放杂物，影响正常通行。",
      severity: "较急",
      status: "待核实",
      reporter: "班主任演示",
      reportedAt: "2026-09-27 18:20"
    },
    {
      id: "AQ-260926-002",
      location: "男生宿舍1栋楼梯口",
      description: "应急灯不亮。",
      severity: "一般",
      status: "处理中",
      reporter: "宿管值班",
      reportedAt: "2026-09-26 21:05"
    }
  ];
}

function loadSafetyReports() {
  try {
    const cached = uni.getStorageSync(SAFETY_STORAGE_KEY);
    safetyReports.value =
      Array.isArray(cached) && cached.length
        ? (cached as SafetyReport[])
        : seedSafetyReports();
  } catch {
    safetyReports.value = seedSafetyReports();
  }
}

onLoad(options => {
  const next = String(options?.type || "class");
  if (next === "dorm") {
    uni.redirectTo({ url: "/pages/dorm-check/index" });
    return;
  }
  type.value = next;
  const titles: Record<string, string> = {
    class: "班级事务",
    safety: "安全隐患上报"
  };
  uni.setNavigationBarTitle({ title: titles[type.value] || "校园服务" });
});

onShow(() => {
  bootstrapStore();
  if (type.value === "safety") loadSafetyReports();
});

const config = computed(
  () =>
    (
      ({
        class: {
          kicker: "移动班务协同",
          title: "2024级跨境电子商务1班",
          desc: "记录、分派并跟进日常班级事项",
          icon: "班",
          color: "blue"
        },
        safety: {
          kicker: "随手拍",
          title: affairsView.value ? "全校隐患上报" : "发现隐患，立即上报",
          desc: affairsView.value
            ? "查看现场上报并跟进处理"
            : "支持现场拍照、定位和紧急程度标记",
          icon: "安",
          color: "orange"
        }
      }) as Record<string, any>
    )[type.value] || {
      kicker: "",
      title: "",
      desc: "",
      icon: "",
      color: "blue"
    }
);

function submitDemo() {
  if (type.value === "safety") {
    if (!safetyLocation.value.trim() || !safetyDescription.value.trim()) {
      uni.showToast({ title: "请填写位置和隐患描述", icon: "none" });
      return;
    }
    const record: SafetyReport = {
      id: `AQ-${Date.now()}`,
      location: safetyLocation.value.trim(),
      description: safetyDescription.value.trim(),
      severity: severity.value,
      status: "待核实",
      reporter: affairsView.value ? "学生科" : "现场上报",
      reportedAt: new Date().toLocaleString()
    };
    try {
      const next = [record, ...safetyReports.value].slice(0, 20);
      uni.setStorageSync(SAFETY_STORAGE_KEY, next);
      safetyReports.value = next;
    } catch {
      uni.showToast({ title: "本地留痕失败，请重试", icon: "none" });
      return;
    }
    submittedRecord.value = record;
    showSafetyForm.value = false;
  }
  submitted.value = true;
  uni.showModal({
    title: "提交成功",
    content:
      type.value === "safety"
        ? `上报编号：${submittedRecord.value?.id}`
        : "班级事项已创建并进入待办。",
    showCancel: false
  });
}

function safetyTone(status: string) {
  if (status === "已办结") return "ok";
  if (status === "处理中") return "warn";
  return "info";
}
</script>

<template>
  <view class="page-shell feature-page">
    <view class="feature-hero" :class="`hero--${config.color}`">
      <view class="feature-icon">{{ config.icon }}</view
      ><view
        ><text class="feature-kicker">{{ config.kicker }}</text
        ><text class="feature-title">{{ config.title }}</text
        ><text class="feature-desc">{{ config.desc }}</text></view
      >
    </view>

    <view v-if="type === 'class'" class="card feature-card">
      <text class="card-heading">今日班级事项</text>
      <view
        v-for="item in [
          { title: '安全教育主题班会', tag: '待完成', time: '今日 15:10' },
          { title: '技能比赛报名确认', tag: '进行中', time: '明日截止' },
          { title: '教室卫生检查', tag: '已完成', time: '今日 12:30' }
        ]"
        :key="item.title"
        class="task-row"
      >
        <view class="task-check" :class="{ done: item.tag === '已完成' }">{{
          item.tag === "已完成" ? "✓" : ""
        }}</view
        ><view class="grow"
          ><text>{{ item.title }}</text
          ><text class="task-time">{{ item.time }}</text></view
        ><text class="task-tag">{{ item.tag }}</text>
      </view>
    </view>

    <view v-else-if="type === 'safety' && affairsView && !showSafetyForm">
      <view
        v-for="row in safetyReports"
        :key="row.id"
        class="card feature-card"
      >
        <view class="row between">
          <text class="card-heading">{{ row.location }}</text>
          <text class="status-tag" :class="safetyTone(row.status)">{{
            row.status
          }}</text>
        </view>
        <text class="report-desc">{{ row.description }}</text>
        <text class="exception-hint"
          >{{ row.severity }} · {{ row.reporter }} · {{ row.reportedAt }}</text
        >
      </view>
      <view v-if="!safetyReports.length" class="empty muted">暂无隐患上报</view>
    </view>

    <view v-else-if="type === 'safety'" class="card feature-card">
      <text class="card-heading">隐患信息</text>
      <view class="upload-area"
        ><text>＋</text><view>拍照或从相册选择</view
        ></view
      >
      <view class="field"
        ><text class="field-label">发现位置</text
        ><input v-model="safetyLocation" class="picker-field"
      /></view>
      <view class="field"
        ><text class="field-label">隐患描述</text
        ><textarea v-model="safetyDescription" class="textarea" />
      </view>
      <view class="severity">
        <text
          v-for="item in severityOptions"
          :key="item"
          :class="{ active: severity === item }"
          @click="severity = item"
          >{{ item }}</text
        >
      </view>
    </view>

    <button
      v-if="type === 'safety' && affairsView && !showSafetyForm"
      class="btn-primary feature-submit"
      @click="showSafetyForm = true"
    >
      上报隐患
    </button>
    <button
      v-else
      class="btn-primary feature-submit"
      :disabled="submitted && type !== 'safety'"
      @click="submitDemo"
    >
      {{
        submitted && type !== "safety"
          ? "已提交"
          : type === "class"
            ? "新建班级事项"
            : "提交隐患上报"
      }}
    </button>
    <view v-if="submittedRecord" class="submitted-card">
      <view class="row between">
        <text>上报编号 {{ submittedRecord.id }}</text>
        <text class="submitted-status">{{ submittedRecord.status }}</text>
      </view>
      <text
        >{{ submittedRecord.reportedAt }} · {{ submittedRecord.severity }}</text
      >
    </view>
  </view>
</template>

<style scoped lang="scss">
.feature-hero {
  display: flex;
  align-items: center;
  gap: 22rpx;
  padding: 31rpx;
  color: #fff;
  border-radius: 28rpx;
}
.hero--blue {
  background: linear-gradient(135deg, #1769e0, #0b50b2);
}
.hero--purple {
  background: linear-gradient(135deg, #7654cc, #5031a3);
}
.hero--orange {
  background: linear-gradient(135deg, #e98a22, #c65d13);
}
.feature-icon {
  display: flex;
  width: 72rpx;
  height: 72rpx;
  align-items: center;
  justify-content: center;
  background: rgba(255, 255, 255, 0.15);
  border-radius: 21rpx;
  font-size: 28rpx;
  font-weight: 700;
}
.feature-kicker {
  display: block;
  font-size: 18rpx;
  opacity: 0.68;
}
.feature-title {
  display: block;
  margin-top: 6rpx;
  font-size: 29rpx;
  font-weight: 700;
}
.feature-desc {
  display: block;
  margin-top: 5rpx;
  font-size: 18rpx;
  opacity: 0.7;
}
.feature-card {
  margin-top: 21rpx;
}
.card-heading {
  display: block;
  margin-bottom: 22rpx;
  font-size: 29rpx;
  font-weight: 700;
}
.task-row {
  display: flex;
  align-items: center;
  gap: 15rpx;
  padding: 20rpx 0;
  border-bottom: 1rpx solid #edf0f4;
}
.task-row:last-child {
  border-bottom: 0;
}
.task-check {
  display: flex;
  width: 35rpx;
  height: 35rpx;
  align-items: center;
  justify-content: center;
  border: 2rpx solid #ccd5e0;
  border-radius: 11rpx;
  font-size: 18rpx;
}
.task-check.done {
  color: #fff;
  background: #18a66a;
  border-color: #18a66a;
}
.task-row text {
  display: block;
  font-size: 23rpx;
  font-weight: 600;
}
.task-row small {
  display: block;
  margin-top: 5rpx;
  color: #979fac;
  font-size: 17rpx;
}
.task-tag {
  color: #1769e0 !important;
  font-size: 19rpx !important;
  font-weight: 500 !important;
}
.dorm-stats {
  display: flex;
  justify-content: space-around;
  margin: 22rpx 0;
  padding: 20rpx;
  background: #f6f8fb;
  border-radius: 17rpx;
}
.dorm-stats view {
  display: flex;
  flex-direction: column;
  align-items: center;
  color: #8b95a4;
  font-size: 18rpx;
}
.dorm-stats b {
  margin-bottom: 5rpx;
  font-size: 31rpx;
}
.dorm-stats b.green {
  color: #15945f;
}
.dorm-stats b.orange {
  color: #d37b0c;
}
.exception-row {
  display: flex;
  align-items: center;
  gap: 14rpx;
  padding: 18rpx;
  background: #fff6e7;
  border-radius: 17rpx;
}
.room {
  display: flex;
  width: 50rpx;
  height: 50rpx;
  align-items: center;
  justify-content: center;
  color: #b56a0d;
  background: #ffe5bd;
  border-radius: 14rpx;
  font-size: 19rpx;
  font-weight: 700;
}
.exception-row text {
  font-size: 22rpx;
}
.exception-row small {
  display: block;
  margin-top: 5rpx;
  color: #9b8568;
  font-size: 17rpx;
}
.upload-area {
  display: flex;
  height: 170rpx;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  margin-bottom: 25rpx;
  color: #6e7d91;
  background: #f7f9fc;
  border: 2rpx dashed #ccd6e2;
  border-radius: 19rpx;
  font-size: 21rpx;
}
.upload-area > text {
  color: #1769e0;
  font-size: 39rpx;
}
.upload-area small {
  margin-top: 5rpx;
  color: #a0a8b3;
  font-size: 17rpx;
}
.severity {
  display: flex;
  gap: 12rpx;
}
.severity text {
  flex: 1;
  padding: 15rpx 0;
  color: #778397;
  background: #eef1f5;
  border-radius: 14rpx;
  font-size: 21rpx;
  text-align: center;
}
.severity text.active {
  color: #c46e07;
  background: #fff0d6;
  font-weight: 650;
}
.feature-submit {
  margin-top: 24rpx;
}
.scope-note {
  display: block;
  margin-top: 18rpx;
  color: #9ca5b1;
  font-size: 18rpx;
  text-align: center;
}
.submitted-card {
  padding: 20rpx 22rpx;
  margin-top: 18rpx;
  color: #607086;
  background: #eef6ff;
  border: 1rpx solid #cfe2fa;
  border-radius: 18rpx;
  font-size: 20rpx;
}
.submitted-card > text {
  display: block;
  margin-top: 8rpx;
}
.submitted-status {
  color: #1769d2;
  font-weight: 650;
}
.task-row .task-time {
  display: block;
  margin-top: 5rpx;
  color: #979fac;
  font-size: 17rpx;
  font-weight: 400;
}
.dorm-stats .dorm-value {
  margin-bottom: 5rpx;
  color: #18253a;
  font-size: 31rpx;
  font-weight: 700;
}
.dorm-stats .dorm-value.green {
  color: #15945f;
}
.dorm-stats .dorm-value.orange {
  color: #d37b0c;
}
.exception-row .exception-hint,
.exception-hint {
  display: block;
  margin-top: 5rpx;
  color: #9b8568;
  font-size: 17rpx;
}
.report-desc {
  display: block;
  margin-top: 8rpx;
  color: #334155;
  font-size: 24rpx;
  line-height: 1.5;
}
.status-tag {
  font-size: 22rpx;
}
.status-tag.ok {
  color: #15945f;
}
.status-tag.warn {
  color: #d37b0c;
}
.status-tag.info {
  color: #1769e0;
}
.empty {
  padding: 48rpx 0;
  text-align: center;
}
.upload-area .upload-hint {
  margin-top: 5rpx;
  color: #a0a8b3;
  font-size: 17rpx;
}
</style>
