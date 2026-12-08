<script setup lang="ts">
import { useRouter } from "vue-router";
import {
  ChartRadar,
  ChartRound,
  ChartTrend
} from "@plugins/edu/web/src/views/welcome/components/charts/index";
import StudentPortraitPanel from "@/views/welcome/components/StudentPortraitPanel.vue";

defineOptions({
  name: "PlatformWorkbench"
});

const router = useRouter();
const branding = __PRODUCT_BRANDING__;

const monthCategories = ["4月", "5月", "6月", "7月", "8月", "9月"];
const teacherMetrics = [
  {
    label: "高级职称",
    value: "64",
    unit: "人",
    note: "占师资 29.4%",
    icon: "ri:award-line",
    tone: "blue"
  },
  {
    label: "双师型教师",
    value: "148",
    unit: "人",
    note: "占师资 67.9%",
    icon: "ri:medal-line",
    tone: "violet"
  },
  {
    label: "培训完成率",
    value: "82",
    unit: "%",
    note: "本学期",
    icon: "ri:book-open-line",
    tone: "teal"
  },
  {
    label: "成长任务完成率",
    value: "76",
    unit: "%",
    note: "本学期",
    icon: "ri:task-line",
    tone: "orange"
  }
];
type TeacherStructureItem = {
  label: string;
  value: number;
  color: string;
};
type TeacherStructureGroup = {
  title: string;
  items: TeacherStructureItem[];
};

const teacherStructureTotal = 218;
const teacherStructureGroups: TeacherStructureGroup[] = [
  {
    title: "职称构成",
    items: [
      { label: "高级", value: 64, color: "#3178d4" },
      { label: "中级", value: 98, color: "#8064dc" },
      { label: "初级及其他", value: 56, color: "#9eb0c4" }
    ]
  },
  {
    title: "年龄结构",
    items: [
      { label: "30岁及以下", value: 42, color: "#36a985" },
      { label: "31—50岁", value: 126, color: "#3178d4" },
      { label: "51岁及以上", value: 50, color: "#e5962d" }
    ]
  },
  {
    title: "专业构成",
    items: [
      { label: "信息技术", value: 52, color: "#3178d4" },
      { label: "智能制造", value: 46, color: "#36a985" },
      { label: "商贸服务", value: 64, color: "#8064dc" },
      { label: "公共基础课", value: 56, color: "#e5962d" }
    ]
  }
];
const safetyTrend = {
  discovered: [18, 15, 17, 12, 9, 7],
  closed: [15, 14, 15, 11, 9, 6]
};
const financeItems = [
  { label: "学费收缴", value: 86, amount: 86.4, color: "#3178d4" },
  { label: "住宿收费", value: 74, amount: 21.6, color: "#36a985" },
  { label: "代收费", value: 69, amount: 12.8, color: "#8064dc" }
];
const financeTotal = financeItems
  .reduce((sum, item) => sum + item.amount, 0)
  .toFixed(1);
const latestSafetyIndex = safetyTrend.discovered.length - 1;
const currentSafetyDiscovered = safetyTrend.discovered[latestSafetyIndex];
const currentSafetyClosed = safetyTrend.closed[latestSafetyIndex];
const currentSafetyPending = Math.max(
  currentSafetyDiscovered - currentSafetyClosed,
  0
);
const currentSafetyRate = (
  (currentSafetyClosed / currentSafetyDiscovered) *
  100
).toFixed(1);
const operationMetrics = [
  { label: "学生到课", value: 96.8, target: 95, color: "#3178d4" },
  { label: "宿舍巡检", value: 92, target: 95, color: "#36a985" },
  { label: "请假审批", value: 88, target: 90, color: "#8064dc" },
  { label: "风险闭环", value: 85.7, target: 90, color: "#e5962d" }
];
const operationMetCount = operationMetrics.filter(
  item => item.value >= item.target
).length;

type TeacherRatioStatus = "正常" | "需关注";
type TeacherRatioItem = {
  major: string;
  grade: string;
  students: number;
  teachers: number;
  standard: number;
  trend: number;
  ratio: number;
  status: TeacherRatioStatus;
};

// 生师比阈值先使用演示口径，正式标准确认后只需替换 standard 字段。
const teacherRatioRows: TeacherRatioItem[] = [
  {
    major: "信息技术",
    grade: "一年级",
    students: 920,
    teachers: 52,
    standard: 18,
    trend: -0.6
  },
  {
    major: "智能制造",
    grade: "二年级",
    students: 760,
    teachers: 42,
    standard: 18,
    trend: 0.9
  },
  {
    major: "商贸服务",
    grade: "三年级",
    students: 852,
    teachers: 58,
    standard: 20,
    trend: 0.2
  },
  {
    major: "幼儿保育",
    grade: "一年级",
    students: 754,
    teachers: 66,
    standard: 16,
    trend: -0.4
  }
].map(item => {
  const ratio = item.students / item.teachers;
  return {
    ...item,
    ratio,
    status: ratio <= item.standard ? "正常" : "需关注"
  };
});
const teacherRatioStudentTotal = teacherRatioRows.reduce(
  (sum, item) => sum + item.students,
  0
);
const teacherRatioTeacherTotal = teacherRatioRows.reduce(
  (sum, item) => sum + item.teachers,
  0
);
const teacherRatioOverall = (
  teacherRatioStudentTotal / teacherRatioTeacherTotal
).toFixed(1);
const teacherRatioAttentionCount = teacherRatioRows.filter(
  item => item.status === "需关注"
).length;
const teacherRatioHealthyRate = Math.round(
  ((teacherRatioRows.length - teacherRatioAttentionCount) /
    teacherRatioRows.length) *
    100
);

function operationGap(value: number, target: number) {
  if (value >= target) return `超出 ${(value - target).toFixed(1)}%`;
  return `差 ${(target - value).toFixed(1)}%`;
}

function teacherStructureShare(value: number) {
  return `${((value / teacherStructureTotal) * 100).toFixed(1)}%`;
}

function ratioDisplay(value: number) {
  return `${value.toFixed(1)}:1`;
}
</script>

<template>
  <main class="student-workbench">
    <section class="workbench-banner">
      <div class="banner-copy">
        <p class="eyebrow">
          <IconifyIconOnline icon="ri:compass-3-line" /> {{ branding.title }}
        </p>
        <h1>工作台</h1>
        <p class="banner-description">
          {{ branding.description }}
        </p>
      </div>
      <div class="banner-decoration" aria-hidden="true">
        <div class="orbit orbit-one" />
        <div class="orbit orbit-two" />
        <div class="orbit-core">
          <IconifyIconOnline icon="ri:graduation-cap-line" />
        </div>
      </div>
    </section>

    <section class="panel teacher-ratio-panel">
      <div class="analytics-heading ratio-heading">
        <div>
          <span class="analytics-kicker">STAFFING MONITOR</span>
          <h2>生师比动态监控</h2>
          <p>按专业与年级查看学生和教师配置结构</p>
        </div>
        <span class="ratio-standard-badge"><i />参考标准待调研</span>
      </div>

      <div class="teacher-ratio-content">
        <div class="ratio-summary">
          <div class="ratio-overview-card">
            <span class="ratio-summary-label">监测范围整体生师比</span>
            <strong>{{ teacherRatioOverall }}<small>:1</small></strong>
            <span class="ratio-summary-note"
              >学生 {{ teacherRatioStudentTotal.toLocaleString() }} 人 · 教师
              {{ teacherRatioTeacherTotal }} 人</span
            >
          </div>
          <div class="ratio-health-card">
            <div class="ratio-health-head">
              <span>参考口径内</span>
              <strong>{{ teacherRatioHealthyRate }}%</strong>
            </div>
            <div class="ratio-health-track">
              <span :style="{ width: `${teacherRatioHealthyRate}%` }" />
            </div>
            <span class="ratio-summary-note"
              >{{ teacherRatioAttentionCount }} 个专业年级需要关注</span
            >
          </div>
        </div>

        <div class="ratio-table" role="table" aria-label="专业年级生师比监控">
          <div class="ratio-table-head" role="row">
            <span>专业 / 年级</span>
            <span>学生 / 教师</span>
            <span>当前生师比</span>
            <span>参考标准</span>
            <span>状态</span>
          </div>
          <div
            v-for="item in teacherRatioRows"
            :key="`${item.major}-${item.grade}`"
            class="ratio-table-row"
            role="row"
          >
            <div class="ratio-major">
              <strong>{{ item.major }}</strong>
              <small>{{ item.grade }}</small>
            </div>
            <span class="ratio-student-teacher"
              >{{ item.students.toLocaleString() }} / {{ item.teachers }}</span
            >
            <div class="ratio-current">
              <strong>{{ ratioDisplay(item.ratio) }}</strong>
              <small
                :class="[
                  'ratio-trend',
                  item.trend <= 0 ? 'trend-down' : 'trend-up'
                ]"
              >
                <IconifyIconOnline
                  :icon="
                    item.trend <= 0 ? 'ri:arrow-down-line' : 'ri:arrow-up-line'
                  "
                />
                {{ Math.abs(item.trend).toFixed(1) }} 较上月
              </small>
            </div>
            <span class="ratio-standard"
              >≤ {{ ratioDisplay(item.standard) }}</span
            >
            <span
              :class="[
                'ratio-status',
                item.status === '正常' ? 'is-normal' : 'is-attention'
              ]"
            >
              <i />{{ item.status }}
            </span>
          </div>
        </div>
      </div>
    </section>

    <section class="analytics-grid">
      <article class="panel analytics-card teacher-analysis">
        <div class="analytics-heading">
          <div>
            <span class="analytics-kicker">TEACHER DEVELOPMENT</span>
            <h2>师资发展</h2>
            <p>教师队伍结构与本学期成长情况</p>
          </div>
          <el-button
            data-action="view"
            text
            class="analytics-link"
            @click="router.push('/education/teacher-portrait')"
          >
            查看教师画像
            <IconifyIconOnline icon="ri:arrow-right-line" />
          </el-button>
        </div>
        <div class="teacher-content">
          <div class="teacher-total">
            <span class="teacher-total-icon">
              <IconifyIconOnline icon="ri:presentation-line" />
            </span>
            <div>
              <strong>218<small>人</small></strong>
              <span>在岗教师</span>
            </div>
            <em>本学期新增 +6 人</em>
          </div>
          <div class="teacher-metric-grid">
            <div
              v-for="item in teacherMetrics"
              :key="item.label"
              class="teacher-metric"
            >
              <span :class="['teacher-metric-icon', `tone-${item.tone}`]">
                <IconifyIconOnline :icon="item.icon" />
              </span>
              <div>
                <span>{{ item.label }}</span>
                <strong
                  >{{ item.value }}<small>{{ item.unit }}</small></strong
                >
                <em>{{ item.note }}</em>
              </div>
            </div>
          </div>
        </div>
        <div class="teacher-structure-summary">
          <div class="teacher-structure-heading">
            <span>师资结构</span>
            <small>共 {{ teacherStructureTotal }} 人</small>
          </div>
          <div class="teacher-structure-grid">
            <div
              v-for="group in teacherStructureGroups"
              :key="group.title"
              class="teacher-structure-group"
            >
              <div class="structure-group-title">
                <span>{{ group.title }}</span>
                <IconifyIconOnline icon="ri:bar-chart-grouped-line" />
              </div>
              <div class="structure-track" :aria-label="group.title">
                <span
                  v-for="item in group.items"
                  :key="item.label"
                  :style="{
                    width: teacherStructureShare(item.value),
                    backgroundColor: item.color
                  }"
                />
              </div>
              <div class="structure-legend">
                <span v-for="item in group.items" :key="item.label">
                  <i :style="{ backgroundColor: item.color }" />
                  {{ item.label }} {{ teacherStructureShare(item.value) }}
                </span>
              </div>
            </div>
          </div>
        </div>
      </article>

      <article class="panel analytics-card finance-card">
        <div class="analytics-heading">
          <div>
            <span class="analytics-kicker">FINANCE SUPERVISION</span>
            <h2>财务监管</h2>
            <p>本学期收费进度与资金执行情况</p>
          </div>
          <span class="data-badge"><i /> 数据正常</span>
        </div>
        <div class="finance-content">
          <div class="finance-round">
            <ChartRound
              :percentage="78"
              label="预算执行"
              color="#3178d4"
              :height="158"
            />
            <span
              >本学期实收 <strong>{{ financeTotal }} 万元</strong></span
            >
          </div>
          <div class="finance-list">
            <div v-for="item in financeItems" :key="item.label">
              <div class="finance-meta">
                <span>{{ item.label }}</span>
                <strong>{{ item.amount.toFixed(1) }} 万元</strong>
              </div>
              <el-progress
                :percentage="item.value"
                :show-text="false"
                :stroke-width="7"
                :color="item.color"
              />
            </div>
          </div>
        </div>
      </article>

      <article class="panel analytics-card safety-analysis">
        <div class="analytics-heading">
          <div>
            <span class="analytics-kicker">SAFETY MANAGEMENT</span>
            <h2>安全风险预警</h2>
            <p>隐患萌芽识别与及时处置情况按月对比</p>
          </div>
          <span class="safe-summary"
            >本月待复核 <b>{{ currentSafetyPending }}</b> 起</span
          >
        </div>
        <div class="safety-visual">
          <div class="safety-rate-card">
            <ChartRound
              :percentage="Number(currentSafetyRate)"
              label="萌芽期化解率"
              color="#36a985"
              :height="154"
            />
            <div class="safety-overview">
              <span
                >早期发现 <b>{{ currentSafetyDiscovered }}</b> 起</span
              >
              <span
                >完成化解 <b>{{ currentSafetyClosed }}</b> 起</span
              >
            </div>
          </div>
          <ChartTrend
            :categories="monthCategories"
            :primary-data="safetyTrend.discovered"
            :secondary-data="safetyTrend.closed"
            primary-name="早期发现"
            secondary-name="完成化解"
            unit=" 起"
            :colors="['#e5962d', '#36a985']"
            :height="238"
          />
        </div>
      </article>

      <article class="panel analytics-card operation-card">
        <div class="analytics-heading">
          <div>
            <span class="analytics-kicker">DAILY OPERATION</span>
            <h2>学生日常管理</h2>
            <p>出勤、宿舍、请假与异常事项实时概览</p>
          </div>
          <span class="health-score"
            >指标达标
            <b>{{ operationMetCount }}/{{ operationMetrics.length }}</b>
            项</span
          >
        </div>
        <div class="operation-visual">
          <ChartRadar :data="operationMetrics" :height="252" />
          <div class="operation-summary">
            <div v-for="item in operationMetrics" :key="item.label">
              <div class="operation-summary-main">
                <i :style="{ backgroundColor: item.color }" />
                <span>{{ item.label }}</span>
                <strong>{{ item.value }}%</strong>
              </div>
              <div class="operation-target">
                <span>目标 {{ item.target }}%</span>
                <em :class="{ met: item.value >= item.target }">
                  {{ operationGap(item.value, item.target) }}
                </em>
              </div>
            </div>
          </div>
        </div>
      </article>
    </section>
  </main>
</template>

<style lang="scss" scoped>
.student-workbench {
  --workbench-navy: #173b68;
  --workbench-blue: #3178d4;
  --workbench-muted: #728198;

  display: grid;
  gap: 22px;
  max-width: none;
  padding: 0;
  margin: 0;
  color: #183456;
}

.workbench-banner {
  position: relative;
  display: flex;
  align-items: center;
  min-height: 142px;
  padding: 25px 34px;
  overflow: hidden;
  color: #fff;
  background:
    radial-gradient(circle at 84% 10%, rgb(130 196 255 / 42%), transparent 25%),
    linear-gradient(115deg, #14365e 0%, #1e5b9f 54%, #2a78c9 100%);
  border-radius: 18px;
  box-shadow: 0 14px 35px rgb(25 77 135 / 20%);
}

.banner-copy {
  position: relative;
  z-index: 1;
  max-width: 620px;
}

.eyebrow {
  display: flex;
  gap: 7px;
  align-items: center;
  margin: 0 0 7px;
  font-size: 13px;
  font-weight: 600;
  color: rgb(227 242 255 / 88%);
  letter-spacing: 0.08em;
}

.eyebrow :deep(svg) {
  font-size: 16px;
}

h1,
h2,
h3,
p {
  margin: 0;
}

h1 {
  font-size: clamp(26px, 2.6vw, 31px);
  font-weight: 700;
  letter-spacing: 0.02em;
}

.banner-description {
  max-width: 520px;
  margin-top: 8px;
  font-size: 14px;
  line-height: 1.6;
  color: rgb(239 248 255 / 88%);
}

.banner-decoration {
  position: absolute;
  top: 50%;
  right: 7%;
  width: 132px;
  height: 132px;
  transform: translateY(-50%);
}

.orbit {
  position: absolute;
  border: 1px solid rgb(255 255 255 / 27%);
  border-radius: 50%;
}

.orbit-one {
  inset: 0;
}

.orbit-two {
  inset: 18px;
  border-style: dashed;
}

.orbit-core {
  position: absolute;
  top: 50%;
  left: 50%;
  display: grid;
  place-items: center;
  width: 50px;
  height: 50px;
  font-size: 25px;
  background: rgb(255 255 255 / 15%);
  border: 1px solid rgb(255 255 255 / 32%);
  border-radius: 17px;
  box-shadow: 0 12px 26px rgb(5 40 83 / 20%);
  transform: translate(-50%, -50%) rotate(-7deg);
}

.analytics-heading,
.finance-meta,
.operation-summary-main,
.operation-target {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.analytics-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 18px;
}

.analytics-card {
  min-width: 0;
  padding-bottom: 18px;
}

.safety-analysis {
  grid-column: span 7;
}

.teacher-analysis {
  grid-column: span 7;
}

.finance-card,
.operation-card {
  grid-column: span 5;
}

.analytics-heading {
  gap: 14px;
  margin-bottom: 8px;
}

.analytics-heading h2 {
  margin-top: 4px;
  font-size: 18px;
  color: var(--workbench-navy);
}

.analytics-heading p {
  margin-top: 6px;
  font-size: 12px;
  color: var(--workbench-muted);
}

.analytics-kicker {
  font-size: 10px;
  font-weight: 700;
  color: #4f87bf;
  letter-spacing: 0.12em;
}

.data-badge,
.safe-summary,
.health-score {
  flex: none;
  font-size: 11px;
  color: #658096;
}

.data-badge {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 5px 8px;
  color: #408167;
  background: #eff8f3;
  border-radius: 14px;
}

.data-badge i {
  width: 6px;
  height: 6px;
  background: #35aa77;
  border-radius: 50%;
}

.safe-summary b {
  margin-left: 4px;
  font-size: 14px;
  color: #2d9a77;
}

.health-score b {
  margin-left: 4px;
  font-size: 15px;
  color: #3178d4;
}

.analytics-link {
  flex: none;
  gap: 4px;
  padding-right: 0;
  color: #3978bf;
}

.teacher-content {
  display: grid;
  grid-template-columns: minmax(160px, 0.8fr) minmax(250px, 1.7fr);
  gap: 16px;
  min-height: 258px;
}

.teacher-total {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  min-width: 0;
  padding: 20px;
  background: linear-gradient(145deg, #eef6ff, #f7faff);
  border: 1px solid #e1edf9;
  border-radius: 14px;
}

.teacher-total-icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  font-size: 22px;
  color: #3178d4;
  background: #fff;
  border-radius: 13px;
  box-shadow: 0 7px 18px rgb(49 120 212 / 12%);
}

.teacher-total > div {
  display: grid;
  gap: 5px;
  margin-top: 19px;
}

.teacher-total strong {
  font-size: 32px;
  line-height: 1;
  color: #224b75;
}

.teacher-total strong small {
  margin-left: 4px;
  font-size: 12px;
  font-weight: 500;
  color: #7b8fa7;
}

.teacher-total > div > span {
  font-size: 12px;
  color: #6c819a;
}

.teacher-total em {
  margin-top: 18px;
  font-size: 11px;
  font-style: normal;
  color: #2c9876;
}

.teacher-metric-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.teacher-metric {
  display: flex;
  gap: 11px;
  align-items: center;
  min-width: 0;
  padding: 15px;
  background: #fbfdff;
  border: 1px solid #eaf0f6;
  border-radius: 13px;
}

.teacher-metric-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 37px;
  height: 37px;
  font-size: 18px;
  border-radius: 11px;
}

.teacher-metric > div {
  display: grid;
  gap: 3px;
  min-width: 0;
}

.teacher-metric span,
.teacher-metric em {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 10px;
  color: #8190a3;
  white-space: nowrap;
}

.teacher-metric strong {
  font-size: 19px;
  color: #274b6f;
}

.teacher-metric strong small {
  margin-left: 3px;
  font-size: 10px;
  font-weight: 500;
}

.teacher-metric em {
  font-style: normal;
  color: #4b9a7e;
}

.teacher-structure-summary {
  padding-top: 15px;
  margin-top: 16px;
  border-top: 1px solid #edf2f7;
}

.teacher-structure-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: #5d7590;
}

.teacher-structure-heading small {
  font-size: 10px;
  color: #94a2b2;
}

.teacher-structure-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-top: 10px;
}

.teacher-structure-group {
  min-width: 0;
  padding: 11px 12px;
  background: #fbfdff;
  border: 1px solid #edf2f7;
  border-radius: 11px;
}

.structure-group-title {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  color: #52708f;
}

.structure-group-title :deep(svg) {
  font-size: 14px;
  color: #79a5d2;
}

.structure-track {
  display: flex;
  gap: 2px;
  height: 7px;
  margin-top: 9px;
  overflow: hidden;
  background: #edf2f7;
  border-radius: 7px;
}

.structure-track span {
  min-width: 0;
}

.structure-track span:first-child {
  border-radius: 7px 0 0 7px;
}

.structure-track span:last-child {
  border-radius: 0 7px 7px 0;
}

.structure-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 8px;
  margin-top: 8px;
  font-size: 9px;
  line-height: 1.35;
  color: #8293a6;
}

.structure-legend span {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  white-space: nowrap;
}

.structure-legend i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.safety-overview {
  display: flex;
  gap: 6px;
  justify-content: center;
  margin-top: 2px;
}

.safety-overview span {
  padding: 6px 9px;
  font-size: 10px;
  color: #76899f;
  background: #f5f8fc;
  border-radius: 8px;
}

.safety-overview b {
  margin: 0 2px;
  color: #315b82;
}

.safety-visual {
  display: grid;
  grid-template-columns: 174px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  min-height: 258px;
}

.safety-rate-card {
  min-width: 0;
  padding: 9px 8px 12px;
  background: linear-gradient(145deg, #f7fcfa, #fbfdfd);
  border: 1px solid #e6f2ed;
  border-radius: 14px;
}

.finance-content {
  display: grid;
  grid-template-columns: minmax(130px, 0.8fr) minmax(190px, 1.2fr);
  gap: 22px;
  align-items: center;
  min-height: 258px;
}

.finance-round {
  min-width: 0;
  text-align: center;
}

.finance-round > span {
  display: block;
  margin-top: 5px;
  font-size: 11px;
  color: #8b9aac;
}

.finance-round > span strong {
  display: block;
  margin-top: 4px;
  font-size: 14px;
  color: #2b4d6d;
}

.finance-list {
  display: grid;
  gap: 23px;
}

.finance-meta {
  gap: 10px;
  margin-bottom: 8px;
  font-size: 12px;
  color: #687d96;
}

.finance-meta strong {
  color: #31516f;
}

.operation-visual {
  display: grid;
  grid-template-columns: minmax(220px, 1fr) minmax(180px, 0.9fr);
  gap: 16px;
  align-items: center;
  min-height: 258px;
}

.operation-summary {
  min-width: 0;
}

.operation-summary > div {
  padding: 10px 0;
  border-bottom: 1px dashed #e4ebf2;
}

.operation-summary > div:last-child {
  border-bottom: 0;
}

.operation-summary-main {
  gap: 7px;
}

.operation-summary-main i {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.operation-summary-main span {
  flex: 1;
  font-size: 12px;
  color: #637b95;
}

.operation-summary-main strong {
  font-size: 13px;
  color: #264b70;
}

.operation-target {
  gap: 8px;
  padding-left: 14px;
  margin-top: 4px;
  font-size: 10px;
  color: #98a6b7;
}

.operation-target em {
  font-style: normal;
  color: #db8b24;
}

.operation-target em.met {
  color: #299674;
}

.panel {
  padding: 25px 27px 28px;
  background: var(--el-bg-color);
  border: 1px solid rgb(33 76 123 / 7%);
  border-radius: 18px;
  box-shadow: 0 8px 28px rgb(33 76 123 / 6%);
}

.teacher-ratio-panel {
  display: grid;
  gap: 16px;
}

.ratio-heading {
  margin-bottom: 0;
}

.ratio-standard-badge {
  display: inline-flex;
  flex: none;
  gap: 6px;
  align-items: center;
  padding: 5px 9px;
  font-size: 11px;
  color: #9a702b;
  background: #fff7e9;
  border: 1px solid #f6e7c9;
  border-radius: 14px;
}

.ratio-standard-badge i {
  width: 6px;
  height: 6px;
  background: #e3a12e;
  border-radius: 50%;
}

.teacher-ratio-content {
  display: grid;
  grid-template-columns: 250px minmax(0, 1fr);
  gap: 20px;
  align-items: stretch;
}

.ratio-summary {
  display: grid;
  grid-template-rows: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.ratio-overview-card,
.ratio-health-card {
  display: grid;
  gap: 7px;
  min-width: 0;
  padding: 16px;
  border: 1px solid #e5edf5;
  border-radius: 13px;
}

.ratio-overview-card {
  background: linear-gradient(145deg, #eef6ff, #f8fbff);
}

.ratio-health-card {
  align-content: center;
  background: #fbfdff;
}

.ratio-summary-label,
.ratio-summary-note {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: #7a8ea6;
  white-space: nowrap;
}

.ratio-overview-card > strong {
  font-size: 30px;
  line-height: 1;
  color: #245a91;
}

.ratio-overview-card > strong small {
  margin-left: 3px;
  font-size: 12px;
  font-weight: 500;
  color: #7188a2;
}

.ratio-health-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  color: #71869e;
}

.ratio-health-head strong {
  font-size: 21px;
  color: #2e9a78;
}

.ratio-health-track {
  height: 7px;
  overflow: hidden;
  background: #e8eef4;
  border-radius: 7px;
}

.ratio-health-track span {
  display: block;
  height: 100%;
  background: #36a985;
  border-radius: inherit;
}

.ratio-table {
  display: grid;
  gap: 8px;
  min-width: 0;
}

.ratio-table-head,
.ratio-table-row {
  display: grid;
  grid-template-columns: 1.25fr 0.9fr 1.1fr 0.9fr 0.72fr;
  gap: 12px;
  align-items: center;
}

.ratio-table-head {
  padding: 0 14px 2px;
  font-size: 11px;
  color: #7b8fa7;
}

.ratio-table-row {
  min-height: 56px;
  padding: 9px 14px;
  background: #fbfdff;
  border: 1px solid #eaf0f6;
  border-radius: 11px;
}

.ratio-major,
.ratio-current {
  display: grid;
  gap: 3px;
  min-width: 0;
}

.ratio-major strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  color: #2b5277;
  white-space: nowrap;
}

.ratio-major small,
.ratio-current small {
  font-size: 10px;
  color: #91a0b0;
}

.ratio-student-teacher,
.ratio-standard {
  font-size: 12px;
  color: #5f7690;
  white-space: nowrap;
}

.ratio-current strong {
  font-size: 15px;
  color: #285a87;
}

.ratio-trend {
  display: inline-flex;
  gap: 2px;
  align-items: center;
  white-space: nowrap;
}

.ratio-trend :deep(svg) {
  font-size: 11px;
}

.ratio-trend.trend-down {
  color: #309875;
}

.ratio-trend.trend-up {
  color: #d38b27;
}

.ratio-status {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  justify-self: start;
  padding: 4px 8px;
  font-size: 11px;
  border-radius: 10px;
}

.ratio-status i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.ratio-status.is-normal {
  color: #2c9472;
  background: #edf8f3;
}

.ratio-status.is-normal i {
  background: #36a985;
}

.ratio-status.is-attention {
  color: #c9831f;
  background: #fff6e8;
}

.ratio-status.is-attention i {
  background: #e6a12e;
}

.tone-blue {
  color: #2477d6;
  background: #eaf4ff;
}

.tone-violet {
  color: #7456d9;
  background: #f0ecff;
}

.tone-teal {
  color: #139b8a;
  background: #e5f8f4;
}

.tone-orange {
  color: #df8122;
  background: #fff1e3;
}

@media (width <= 1180px) {
  .teacher-analysis,
  .safety-analysis,
  .finance-card,
  .operation-card {
    grid-column: span 6;
  }
}

@media (width <= 900px) {
  .teacher-analysis,
  .safety-analysis,
  .finance-card,
  .operation-card {
    grid-column: 1 / -1;
  }

  .teacher-ratio-content {
    grid-template-columns: 1fr;
  }
}

@media (width <= 680px) {
  .student-workbench {
    gap: 16px;
  }

  .workbench-banner {
    min-height: 136px;
    padding: 22px 20px;
  }

  .banner-decoration {
    right: -36px;
    width: 110px;
    height: 110px;
    opacity: 0.45;
  }

  .banner-copy {
    max-width: 82%;
  }

  .panel {
    padding: 20px 17px;
    border-radius: 14px;
  }

  .analytics-heading {
    align-items: flex-start;
  }

  .finance-content {
    grid-template-columns: 1fr;
    gap: 8px;
  }

  .teacher-content {
    grid-template-columns: 1fr;
    min-height: 0;
  }

  .teacher-structure-grid {
    grid-template-columns: 1fr;
  }

  .operation-visual {
    grid-template-columns: 1fr;
    gap: 6px;
  }

  .safety-visual {
    grid-template-columns: 1fr;
  }

  .safety-rate-card {
    max-width: 210px;
    margin: 0 auto;
  }

  .ratio-table-head {
    display: none;
  }

  .ratio-table-row {
    grid-template-columns: 1.2fr 1fr;
    gap: 9px 12px;
  }

  .ratio-major {
    grid-column: 1 / -1;
  }

  .ratio-status {
    justify-self: start;
  }
}
</style>
