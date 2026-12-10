<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import {
  ArrowRight,
  MagicStick,
  TrendCharts,
  UserFilled
} from "@element-plus/icons-vue";
import { teacherPeriodContext } from "../teacher-config/mock";
import { hydratePortrait, portraitState } from "./store";

const assistantName = __PRODUCT_BRANDING__.assistant_name;

defineOptions({ name: "TeacherPortraitOverview" });

const router = useRouter();

/** 分布图配色：后端只下发 `{ code, label, value }`，颜色在前端按下标取。 */
const DISTRIBUTION_PALETTE = [
  "#173f72",
  "#3178d4",
  "#5d9fe5",
  "#36a985",
  "#8064dc",
  "#e5962d",
  "#7fb9eb",
  "#b8c6d8"
];

type DistributionItem = { label: string; value: number; color: string };

function paint(
  rows: Array<{ code: string; label: string; value: number }> | undefined,
  fallback: DistributionItem[]
): DistributionItem[] {
  if (!rows?.length) return fallback;
  return rows.map((item, index) => ({
    label: item.label || item.code || "未填写",
    value: Number(item.value ?? 0),
    color: DISTRIBUTION_PALETTE[index % DISTRIBUTION_PALETTE.length]
  }));
}

/** 后端 `/portrait/summary` 是否已就绪；未就绪时用下方演示常量兜底。 */
const summaryReady = computed(
  () => portraitState.source === "server" && Boolean(portraitState.summary)
);

const totalTeachers = computed(
  () => portraitState.summary?.structure?.total ?? 218
);

const overviewStats = computed(() => {
  const structure = portraitState.summary?.structure;
  const senior = structure
    ? structure.title_distribution
        .filter(
          item => item.code === "senior" || item.code === "associate_senior"
        )
        .reduce((sum, item) => sum + Number(item.value ?? 0), 0)
    : 64;
  const total = structure?.total ?? totalTeachers.value;
  const headTeachers = structure?.head_teacher_count ?? 0;
  return [
    {
      label: "在岗教师",
      value: total,
      unit: "人",
      note: structure ? `班主任 ${headTeachers} 人` : "本学期新增 6 人",
      icon: "ri:team-line",
      tone: "blue"
    },
    {
      label: "高级职称",
      value: senior,
      unit: "人",
      note: `占教师总数 ${total ? ((senior / total) * 100).toFixed(1) : "0.0"}%`,
      icon: "ri:award-line",
      tone: "violet"
    },
    {
      label: "画像已覆盖",
      value: portraitState.summary?.snapshot_count ?? 0,
      unit: "人",
      note: `未覆盖 ${portraitState.summary?.uncovered_teachers?.length ?? 0} 人`,
      icon: "ri:radar-line",
      tone: "green"
    },
    {
      label: "平均教龄",
      value: structure?.average_teaching_age ?? 9.6,
      unit: "年",
      note: `平均年龄 ${structure?.average_age ?? "—"} 岁`,
      icon: "ri:time-line",
      tone: "orange"
    }
  ];
});

const titleDistribution = computed<DistributionItem[]>(() =>
  paint(portraitState.summary?.structure?.title_distribution, [
    { label: "正高级", value: 8, color: "#173f72" },
    { label: "副高级", value: 56, color: "#3178d4" },
    { label: "中级", value: 92, color: "#5d9fe5" },
    { label: "初级", value: 48, color: "#36a985" },
    { label: "未定级", value: 14, color: "#b8c6d8" }
  ])
);

const ageDistribution = computed<DistributionItem[]>(() =>
  paint(portraitState.summary?.structure?.age_distribution, [
    { label: "30岁及以下", value: 38, color: "#7fb9eb" },
    { label: "31—40岁", value: 76, color: "#3178d4" },
    { label: "41—50岁", value: 65, color: "#8064dc" },
    { label: "51岁及以上", value: 39, color: "#36a985" }
  ])
);

const educationDistribution = computed<DistributionItem[]>(() =>
  paint(portraitState.summary?.structure?.education_distribution, [
    { label: "硕士及以上", value: 76, color: "#3178d4" },
    { label: "本科", value: 132, color: "#36a985" },
    { label: "专科及其他", value: 10, color: "#e5a13b" }
  ])
);

const departmentDistribution = computed<DistributionItem[]>(() =>
  paint(portraitState.summary?.structure?.department_distribution, [
    { label: "信息工程系", value: 62, color: "#3178d4" },
    { label: "智能制造系", value: 48, color: "#36a985" },
    { label: "商贸服务系", value: 40, color: "#8064dc" },
    { label: "学前教育系", value: 36, color: "#e5962d" },
    { label: "公共基础部", value: 32, color: "#5d9fe5" }
  ])
);

/** 维度均分（后端画像口径，缺失维度为 null）。 */
const dimensionAverages = computed(() =>
  (portraitState.summary?.dimension_averages ?? []).map(item => ({
    ...item,
    color: item.color || "#3178d4"
  }))
);

/** 本期优秀 / 需关注教师名单（来自真实聚合结果）。 */
const topTeachers = computed(() => portraitState.summary?.top_teachers ?? []);
const watchTeachers = computed(
  () => portraitState.summary?.watch_teachers ?? []
);

const teacherRows = [
  {
    id: "INS-001",
    name: "招生教师演示",
    department: "信息工程系",
    title: "讲师",
    age: 34,
    teachingAge: "7年",
    level: "骨干教师",
    score: 89
  },
  {
    id: "INS-002",
    name: "演示人员22",
    department: "信息工程系",
    title: "高级讲师",
    age: 38,
    teachingAge: "10年",
    level: "学科带头人",
    score: 93
  },
  {
    id: "INS-003",
    name: "演示人员49",
    department: "智能制造系",
    title: "高级技师",
    age: 44,
    teachingAge: "13年",
    level: "双师型教师",
    score: 86
  }
];

const teacherKeyword = ref("");
const filteredTeacherRows = computed(() => {
  const keyword = teacherKeyword.value.trim().toLowerCase();
  if (!keyword) return teacherRows;
  return teacherRows.filter(item =>
    [item.name, item.id, item.department, item.title, item.level].some(value =>
      String(value).toLowerCase().includes(keyword)
    )
  );
});
const maxAgeCount = computed(() =>
  Math.max(1, ...ageDistribution.value.map(item => item.value))
);
const maxDepartmentCount = computed(() =>
  Math.max(1, ...departmentDistribution.value.map(item => item.value))
);
const seniorTitleRate = computed(() => {
  const senior = titleDistribution.value
    .filter(item => item.label.includes("高级") || item.label.includes("正高"))
    .reduce((sum, item) => sum + item.value, 0);
  return totalTeachers.value
    ? ((senior / totalTeachers.value) * 100).toFixed(1)
    : "0.0";
});
/** 本科及以上占比（学历层次卡片的环形中心文案）。 */
const bachelorPlusRate = computed(() => {
  const plus = educationDistribution.value
    .filter(item => item.label.includes("本科") || item.label.includes("硕士"))
    .reduce((sum, item) => sum + item.value, 0);
  return totalTeachers.value
    ? ((plus / totalTeachers.value) * 100).toFixed(1)
    : "0.0";
});
const bachelorPlusCount = computed(() =>
  educationDistribution.value
    .filter(item => item.label.includes("本科") || item.label.includes("硕士"))
    .reduce((sum, item) => sum + item.value, 0)
);

const aiDecisionAdvice = computed(() => [
  {
    label: "结构洞察",
    value: `高级职称占比 ${seniorTitleRate.value}%、本科学历以上 ${bachelorPlusRate.value}%`,
    detail: summaryReady.value
      ? `数据取自「${portraitState.summary?.period_label ?? ""}」画像汇总，覆盖 ${portraitState.summary?.snapshot_count ?? 0} 位教师。`
      : "当前队伍以中坚教师为主，骨干梯队基础稳定。",
    tone: "blue"
  },
  {
    label: "关注提醒",
    value: watchTeachers.value.length
      ? `${watchTeachers.value.length} 位教师低于关注线 ${portraitState.watchScore} 分`
      : "暂无低于关注线的教师",
    detail: watchTeachers.value.length
      ? watchTeachers.value
          .slice(0, 3)
          .map(item => `${item.teacher_name}(${item.total_score ?? "缺数据"})`)
          .join("、")
      : "所有已聚合教师均达到关注线以上。",
    tone: "orange"
  },
  {
    label: "培养建议",
    value: `待处理成长任务 ${portraitState.summary?.pending_growth_count ?? 0} 项`,
    detail: "低于关注线的维度会自动产出成长任务，可在教师画像详情页跟进。",
    tone: "green"
  }
]);

function percentage(value: number) {
  if (!totalTeachers.value) return "0.0";
  return ((value / totalTeachers.value) * 100).toFixed(1);
}

function openTeacher(id: string) {
  void router.push(`/education/teacher-portrait/${id}`);
}

onMounted(async () => {
  await hydratePortrait();
});

</script>

<template>
  <div class="teacher-overview">
    <section class="overview-hero">
      <div>
        <div class="hero-eyebrow">TEACHER TALENT OVERVIEW</div>
        <h1>教师总体画像</h1>
        <p>
          从职称、年龄、学历和专业分布观察教师人才结构，支持师资规划与教师发展。
        </p>
      </div>
      <div class="hero-meta">
        <el-tag effect="dark">{{
          portraitState.period.period_label || teacherPeriodContext.term.label
        }}</el-tag>
        <span>统计范围：全院在岗教师</span>
      </div>
    </section>

    <section class="overview-stat-grid">
      <article
        v-for="item in overviewStats"
        :key="item.label"
        class="overview-stat-card"
      >
        <span :class="['stat-icon', `tone-${item.tone}`]">
          <IconifyIconOnline :icon="item.icon" />
        </span>
        <div>
          <span>{{ item.label }}</span>
          <strong
            >{{ item.value }}<small>{{ item.unit }}</small></strong
          >
          <p>{{ item.note }}</p>
        </div>
      </article>
    </section>

    <section class="talent-chart-grid">
      <article class="overview-surface title-structure">
        <div class="card-heading">
          <div>
            <h2>职称结构</h2>
            <p>高级职称占比 {{ seniorTitleRate }}%</p>
          </div>
          <span class="heading-icon"><TrendCharts /></span>
        </div>
        <div class="stacked-track" aria-label="教师职称比例">
          <span
            v-for="item in titleDistribution"
            :key="item.label"
            :style="{
              width: `${percentage(item.value)}%`,
              backgroundColor: item.color
            }"
          />
        </div>
        <div class="structure-list">
          <div v-for="item in titleDistribution" :key="item.label">
            <span
              ><i :style="{ backgroundColor: item.color }" />{{
                item.label
              }}</span
            >
            <strong>{{ item.value }} 人</strong>
            <em>{{ percentage(item.value) }}%</em>
          </div>
        </div>
      </article>

      <article class="overview-surface age-structure">
        <div class="card-heading">
          <div>
            <h2>年龄结构</h2>
            <p>31—50 岁教师是当前师资主体</p>
          </div>
          <span class="heading-icon"><UserFilled /></span>
        </div>
        <div class="age-chart">
          <div v-for="item in ageDistribution" :key="item.label">
            <strong>{{ item.value }}</strong>
            <span class="age-bar-shell">
              <i
                :style="{
                  height: `${(item.value / maxAgeCount) * 100}%`,
                  backgroundColor: item.color
                }"
              />
            </span>
            <span>{{ item.label }}</span>
            <em>{{ percentage(item.value) }}%</em>
          </div>
        </div>
      </article>

      <article class="overview-surface education-structure">
        <div class="card-heading">
          <div>
            <h2>学历层次</h2>
            <p>本科及以上教师 {{ bachelorPlusCount }} 人</p>
          </div>
          <span class="heading-icon"
            ><IconifyIconOnline icon="ri:graduation-cap-line"
          /></span>
        </div>
        <div class="education-main">
          <div class="education-ring">
            <strong>{{ bachelorPlusRate }}%</strong>
            <span>本科及以上</span>
          </div>
          <div class="education-list">
            <div v-for="item in educationDistribution" :key="item.label">
              <span
                ><i :style="{ backgroundColor: item.color }" />{{
                  item.label
                }}</span
              >
              <strong>{{ item.value }} 人</strong>
              <em>{{ percentage(item.value) }}%</em>
            </div>
          </div>
        </div>
      </article>
    </section>

    <section class="overview-surface department-card">
      <div class="card-heading">
        <div>
          <h2>院系师资分布</h2>
          <p>查看各教学单位教师配置规模</p>
        </div>
        <span class="department-total">共 {{ totalTeachers }} 人</span>
      </div>
      <div class="department-grid">
        <div v-for="item in departmentDistribution" :key="item.label">
          <div class="department-meta">
            <span
              ><i :style="{ backgroundColor: item.color }" />{{
                item.label
              }}</span
            >
            <strong>{{ item.value }} 人</strong>
          </div>
          <span class="department-track">
            <i
              :style="{
                width: `${(item.value / maxDepartmentCount) * 100}%`,
                backgroundColor: item.color
              }"
            />
          </span>
        </div>
      </div>
    </section>

    <!-- 画像维度均分 + 优秀/关注名单：数据来自 `/portrait/summary` 的真实聚合结果 -->
    <section class="overview-surface department-card">
      <div class="card-heading">
        <div>
          <h2>画像维度均分</h2>
          <p>
            按后端画像口径聚合，本期已覆盖
            {{ portraitState.summary?.snapshot_count ?? 0 }} 位教师（关注线
            {{ portraitState.watchScore }} 分）
          </p>
        </div>
        <span class="department-total"
          >共 {{ dimensionAverages.length }} 个维度</span
        >
      </div>
      <div class="department-grid">
        <div v-for="item in dimensionAverages" :key="item.key">
          <div class="department-meta">
            <span
              ><i :style="{ backgroundColor: item.color }" />{{
                item.name
              }}</span
            >
            <strong>{{ item.average ?? "缺数据" }}</strong>
          </div>
          <span class="department-track">
            <i
              :style="{
                width: `${Math.min(100, Number(item.average ?? 0))}%`,
                backgroundColor: item.color
              }"
            />
          </span>
          <em style="font-size: 12px; color: var(--el-text-color-secondary)"
            >权重 {{ item.weight }}% · 有效样本 {{ item.sample_size }} 人</em
          >
        </div>
      </div>
    </section>

    <section class="talent-chart-grid">
      <article class="overview-surface">
        <div class="card-heading">
          <div>
            <h2>本期优秀教师</h2>
            <p>画像综合分排名前五</p>
          </div>
        </div>
        <div class="structure-list">
          <div v-for="item in topTeachers" :key="item.teacher_id">
            <span
              ><i style="background-color: #3178d4" />{{
                item.teacher_name
              }}（{{ item.department_name || "未分部门" }}）</span
            >
            <strong>{{ item.total_score }}</strong>
            <em>{{ item.level_code || "—" }}</em>
          </div>
          <el-empty
            v-if="!topTeachers.length"
            description="本期暂无已聚合的画像快照"
            :image-size="60"
          />
        </div>
      </article>

      <article class="overview-surface">
        <div class="card-heading">
          <div>
            <h2>低于关注线教师</h2>
            <p>低于 {{ portraitState.watchScore }} 分，将自动产出成长任务</p>
          </div>
        </div>
        <div class="structure-list">
          <div v-for="item in watchTeachers" :key="item.teacher_id">
            <span
              ><i style="background-color: #e5962d" />{{
                item.teacher_name
              }}（{{ item.department_name || "未分部门" }}）</span
            >
            <strong>{{ item.total_score ?? "缺数据" }}</strong>
            <em>{{ item.risks?.[0]?.name || "—" }}</em>
          </div>
          <el-empty
            v-if="!watchTeachers.length"
            description="暂无低于关注线的教师"
            :image-size="60"
          />
        </div>
      </article>
    </section>

    <section class="overview-surface ai-decision-card">
      <div class="card-heading ai-decision-heading">
        <div>
          <div class="ai-heading-title">
            <span class="ai-heading-icon"><MagicStick /></span>
            <h2>{{ assistantName }} AI 师资决策建议</h2>
            <el-tag size="small" effect="plain">AI 决策支持</el-tag>
          </div>
          <p>基于职称、年龄、学历与院系分布，生成师资规划参考。</p>
        </div>
        <span class="ai-update-label"
          >已更新 · {{ teacherPeriodContext.term.label }}</span
        >
      </div>
      <div class="ai-decision-grid">
        <article
          v-for="item in aiDecisionAdvice"
          :key="item.label"
          :class="['ai-decision-item', item.tone]"
        >
          <span>{{ item.label }}</span>
          <strong>{{ item.value }}</strong>
          <p>{{ item.detail }}</p>
        </article>
      </div>
      <div class="ai-decision-footer">
        <MagicStick />
        <span
          >建议将结构洞察同步到招聘计划与教师培养任务，由管理人员确认后执行。</span
        >
      </div>
    </section>

    <section class="overview-surface teacher-list-card">
      <div class="card-heading">
        <div>
          <h2>教师画像档案</h2>
          <p>选择教师查看个人履职、能力结构与成长任务</p>
        </div>
        <el-input
          v-model="teacherKeyword"
          class="teacher-search"
          placeholder="搜索教师姓名或部门"
          clearable
        >
          <template #prefix>
            <IconifyIconOnline icon="ri:search-line" />
          </template>
        </el-input>
      </div>
      <el-table
        :data="filteredTeacherRows"
        class="teacher-overview-table"
        size="large"
        @row-click="row => openTeacher(row.id)"
      >
        <el-table-column label="教师" min-width="160">
          <template #default="{ row }">
            <div class="teacher-cell">
              <el-avatar :size="38">{{ row.name.slice(-2) }}</el-avatar>
              <div>
                <strong>{{ row.name }}</strong>
                <span>{{ row.id }}</span>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="department" label="所属院系" min-width="145" />
        <el-table-column prop="title" label="职称" min-width="110" />
        <el-table-column prop="age" label="年龄" min-width="85">
          <template #default="{ row }">{{ row.age }} 岁</template>
        </el-table-column>
        <el-table-column prop="teachingAge" label="教龄" min-width="85" />
        <el-table-column prop="level" label="人才层次" min-width="130">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ row.level }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="发展指数" min-width="110">
          <template #default="{ row }">
            <strong class="portrait-score">{{ row.score }}</strong>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="130" fixed="right">
          <template #default="{ row }">
            <el-button data-action="view" link type="primary" @click.stop="openTeacher(row.id)">
              个人画像 <ArrowRight />
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>
  </div>
</template>

<style lang="scss" scoped>
.teacher-overview {
  display: grid;
  gap: 18px;
  min-width: 0;
  color: #1d3557;
}

.overview-hero {
  display: flex;
  gap: 24px;
  align-items: center;
  justify-content: space-between;
  min-height: 154px;
  padding: 28px 36px;
  overflow: hidden;
  color: #fff;
  background:
    radial-gradient(circle at 88% 22%, rgb(121 190 255 / 38%), transparent 25%),
    linear-gradient(118deg, #163f72, #2468a8 62%, #4a91d2);
  border-radius: 16px;
  box-shadow: 0 14px 28px rgb(27 78 130 / 16%);
}

.hero-eyebrow {
  margin-bottom: 6px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 1.7px;
  opacity: 0.76;
}

.overview-hero h1,
.overview-hero p,
.card-heading h2,
.card-heading p {
  margin: 0;
}

.overview-hero h1 {
  font-size: 30px;
}

.overview-hero p {
  margin-top: 9px;
  font-size: 14px;
  opacity: 0.86;
}

.hero-meta {
  display: grid;
  gap: 9px;
  justify-items: end;
  font-size: 12px;
  color: rgb(255 255 255 / 80%);
}

.hero-meta :deep(.el-tag) {
  --el-tag-bg-color: rgb(255 255 255 / 14%);
  --el-tag-border-color: rgb(255 255 255 / 30%);
  --el-tag-text-color: #fff;
}

.overview-stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 15px;
}

.overview-stat-card,
.overview-surface {
  background: var(--el-bg-color);
  border: 1px solid #e8eef6;
  border-radius: 14px;
  box-shadow: 0 6px 20px rgb(33 70 115 / 5%);
}

.overview-stat-card {
  display: flex;
  gap: 14px;
  align-items: center;
  min-width: 0;
  padding: 19px 20px;
}

.stat-icon,
.heading-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 42px;
  height: 42px;
  font-size: 21px;
  border-radius: 12px;
}

.stat-icon.tone-blue,
.heading-icon {
  color: #2468a8;
  background: #e9f3ff;
}

.stat-icon.tone-violet {
  color: #7659cc;
  background: #f0ebff;
}

.stat-icon.tone-green {
  color: #249d78;
  background: #e8f8f1;
}

.stat-icon.tone-orange {
  color: #db8714;
  background: #fff3df;
}

.overview-stat-card > div {
  display: grid;
  gap: 3px;
  min-width: 0;
}

.overview-stat-card span,
.overview-stat-card p {
  margin: 0;
  font-size: 12px;
  color: #7b8da4;
}

.overview-stat-card strong {
  font-size: 25px;
  color: #254d76;
}

.overview-stat-card small {
  margin-left: 4px;
  font-size: 11px;
  font-weight: 500;
}

.overview-stat-card p {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: #4b9a7e;
  white-space: nowrap;
}

.talent-chart-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 15px;
}

.talent-chart-grid > article,
.department-card,
.teacher-list-card {
  min-width: 0;
  padding: 22px 24px;
}

.card-heading {
  display: flex;
  gap: 16px;
  align-items: flex-start;
  justify-content: space-between;
}

.card-heading h2 {
  font-size: 17px;
  color: #234564;
}

.card-heading p {
  margin-top: 5px;
  font-size: 12px;
  color: #8999ac;
}

.heading-icon svg {
  width: 19px;
  height: 19px;
}

.stacked-track {
  display: flex;
  gap: 2px;
  height: 12px;
  margin: 24px 0 17px;
  overflow: hidden;
  background: #edf2f7;
  border-radius: 8px;
}

.stacked-track span {
  min-width: 3px;
  border-radius: 8px;
}

.structure-list,
.education-list {
  display: grid;
  gap: 11px;
}

.structure-list > div,
.education-list > div,
.department-meta {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto 42px;
  gap: 10px;
  align-items: center;
  font-size: 12px;
}

.structure-list span,
.education-list span,
.department-meta span {
  display: flex;
  gap: 7px;
  align-items: center;
  color: #617a94;
}

.structure-list i,
.education-list i,
.department-meta i {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.structure-list strong,
.education-list strong,
.department-meta strong {
  color: #365675;
}

.structure-list em,
.education-list em {
  font-style: normal;
  color: #94a3b5;
  text-align: right;
}

.age-chart {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  align-items: end;
  height: 202px;
  margin-top: 17px;
}

.age-chart > div {
  display: grid;
  justify-items: center;
  min-width: 0;
}

.age-chart strong {
  margin-bottom: 6px;
  font-size: 13px;
  color: #385a7c;
}

.age-bar-shell {
  position: relative;
  width: 27px;
  height: 112px;
  overflow: hidden;
  background: #edf2f7;
  border-radius: 8px 8px 3px 3px;
}

.age-bar-shell i {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  min-height: 5px;
  border-radius: 8px 8px 3px 3px;
}

.age-chart > div > span:nth-child(3) {
  margin-top: 8px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 10px;
  color: #72869d;
  white-space: nowrap;
}

.age-chart em {
  margin-top: 3px;
  font-size: 10px;
  font-style: normal;
  color: #9aa8b8;
}

.education-main {
  display: grid;
  grid-template-columns: 116px minmax(0, 1fr);
  gap: 20px;
  align-items: center;
  min-height: 204px;
}

.education-ring {
  display: grid;
  place-content: center;
  width: 112px;
  height: 112px;
  text-align: center;
  background:
    radial-gradient(circle, var(--el-bg-color) 57%, transparent 59%),
    conic-gradient(#3178d4 0 95.4%, #e8eef5 95.4%);
  border-radius: 50%;
}

.education-ring strong {
  font-size: 21px;
  color: #2468a8;
}

.education-ring span {
  margin-top: 3px;
  font-size: 10px;
  color: #8293a7;
}

.department-card {
  display: grid;
  gap: 18px;
}

.department-total {
  font-size: 12px;
  color: #6f849b;
}

.department-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 18px;
}

.department-meta {
  display: flex;
  justify-content: space-between;
  margin-bottom: 8px;
}

.department-track {
  display: block;
  height: 7px;
  overflow: hidden;
  background: #edf2f7;
  border-radius: 7px;
}

.department-track i {
  display: block;
  height: 100%;
  border-radius: 7px;
}

.ai-decision-card {
  padding: 22px 24px;
}

.ai-decision-heading {
  align-items: center;
}

.ai-heading-title {
  display: flex;
  gap: 9px;
  align-items: center;
}

.ai-heading-title h2 {
  margin: 0;
}

.ai-heading-icon {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  color: #286da9;
  background: #eaf4ff;
  border-radius: 8px;
}

.ai-heading-icon svg {
  width: 15px;
  height: 15px;
}

.ai-heading-title :deep(.el-tag) {
  color: #286da9;
  background: #f2f8ff;
  border-color: #d6e7f7;
}

.ai-update-label {
  font-size: 11px;
  color: #91a1b2;
}

.ai-decision-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-top: 18px;
}

.ai-decision-item {
  position: relative;
  min-width: 0;
  padding: 14px 16px 13px 18px;
  overflow: hidden;
  background: #fbfcfe;
  border: 1px solid #e5edf6;
  border-radius: 10px;
}

.ai-decision-item::before {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 3px;
  content: "";
  background: #3d83c6;
}

.ai-decision-item.orange::before {
  background: #e49a36;
}

.ai-decision-item.green::before {
  background: #35a780;
}

.ai-decision-item > span {
  display: block;
  margin-bottom: 7px;
  font-size: 11px;
  color: #8397ae;
}

.ai-decision-item strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  color: #355675;
  white-space: nowrap;
}

.ai-decision-item p {
  margin: 8px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: #8d9db0;
}

.ai-decision-footer {
  display: flex;
  gap: 7px;
  align-items: center;
  padding: 10px 12px;
  margin-top: 14px;
  font-size: 11px;
  color: #5b7a9c;
  background: #f2f8fd;
  border-radius: 8px;
}

.ai-decision-footer svg {
  flex: none;
  width: 14px;
  height: 14px;
  color: #3478b6;
}

.teacher-search {
  width: 250px;
}

.teacher-overview-table {
  margin-top: 18px;
}

.teacher-overview-table :deep(.el-table__row) {
  cursor: pointer;
}

.teacher-overview-table :deep(th.el-table__cell) {
  color: #7890aa;
  background: #f7f9fc;
}

.teacher-cell {
  display: flex;
  gap: 10px;
  align-items: center;
}

.teacher-cell :deep(.el-avatar) {
  color: #fff;
  background: linear-gradient(135deg, #2468a8, #65a7e2);
}

.teacher-cell > div {
  display: grid;
  gap: 3px;
}

.teacher-cell strong {
  color: #355675;
}

.teacher-cell span {
  font-size: 11px;
  color: #96a5b6;
}

.portrait-score {
  font-size: 17px;
  color: #2468a8;
}

@media (width <= 1180px) {
  .overview-stat-grid,
  .talent-chart-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .talent-chart-grid > article:last-child {
    grid-column: 1 / -1;
  }

  .department-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (width <= 760px) {
  .overview-hero,
  .hero-meta {
    align-items: flex-start;
  }

  .overview-hero {
    flex-direction: column;
    padding: 25px 21px;
  }

  .hero-meta {
    justify-items: start;
  }

  .overview-stat-grid,
  .talent-chart-grid,
  .department-grid,
  .ai-decision-grid {
    grid-template-columns: 1fr;
  }

  .talent-chart-grid > article:last-child {
    grid-column: auto;
  }

  .card-heading {
    flex-wrap: wrap;
  }

  .teacher-search {
    width: 100%;
  }
}

@media (width <= 480px) {
  .education-main {
    grid-template-columns: 1fr;
    justify-items: center;
  }

  .education-list {
    width: 100%;
  }
}
</style>
