<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getPortraitOptions,
  getPortraitSummary,
  type PortraitOptions,
  type PortraitSummary
} from "@plugins/edu/web/src/api/educationPortrait";

defineOptions({ name: "EduTeacherPortraitSummary" });

const router = useRouter();
const canView = computed(() => hasPerms("education:portrait:summary"));
const loading = ref(false);
const errorText = ref("");
const options = ref<PortraitOptions | null>(null);
const summary = ref<PortraitSummary | null>(null);
const period = ref("");
const departmentId = ref("");
let requestSequence = 0;

const periodOptions = computed(() =>
  (options.value?.periods ?? []).map(item => ({
    label: item.period_label,
    value: JSON.stringify([item.period_type_code, item.period_label])
  }))
);
const departments = computed(() => options.value?.departments ?? []);
const teacherTotal = computed(() => summary.value?.teacher_count ?? 0);
const overviewStats = computed(() => [
  { label: "范围内教师", value: summary.value?.teacher_count ?? 0, unit: "人" },
  {
    label: "画像已覆盖",
    value: summary.value?.snapshot_count ?? 0,
    unit: "人"
  },
  {
    label: "进行中成长任务",
    value: summary.value?.pending_growth_count ?? 0,
    unit: "项"
  },
  {
    label: "平均教龄",
    value: summary.value?.structure.average_teaching_age ?? "—",
    unit: "年"
  }
]);
const rankingRows = computed(() => summary.value?.top_teachers ?? []);
const abilityDimensions = computed(
  () => summary.value?.dimension_averages ?? []
);
const distributions = computed(() => [
  {
    title: "职称结构",
    rows: summary.value?.structure.title_distribution ?? []
  },
  { title: "年龄结构", rows: summary.value?.structure.age_distribution ?? [] },
  {
    title: "学历层次",
    rows: summary.value?.structure.education_distribution ?? []
  },
  {
    title: "院系师资分布",
    rows: summary.value?.structure.department_distribution ?? []
  }
]);
function percentage(count: number) {
  return teacherTotal.value
    ? Number(((count / teacherTotal.value) * 100).toFixed(1))
    : 0;
}

async function loadSummary() {
  if (!canView.value) return;
  const sequence = ++requestSequence;
  loading.value = true;
  errorText.value = "";
  summary.value = null;
  try {
    const selected: string[] = period.value ? JSON.parse(period.value) : [];
    const response = await getPortraitSummary({
      period_type_code: selected[0] || undefined,
      period_label: selected[1] || undefined,
      department_id: departmentId.value || undefined
    });
    if (sequence === requestSequence) summary.value = response.data;
  } catch (error) {
    if (sequence === requestSequence)
      errorText.value = getHttpErrorMessage(error, "汇总画像加载失败");
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

async function initialize() {
  if (!canView.value) return;
  loading.value = true;
  errorText.value = "";
  try {
    options.value = (await getPortraitOptions()).data;
    period.value = periodOptions.value[0]?.value || "";
  } catch (error) {
    loading.value = false;
    errorText.value = getHttpErrorMessage(error, "画像筛选选项加载失败");
    return;
  }
  await loadSummary();
}
function retry() {
  return options.value ? loadSummary() : initialize();
}
function resetFilters() {
  period.value = periodOptions.value[0]?.value || "";
  departmentId.value = "";
  return loadSummary();
}
function openPortrait(teacherId: string) {
  void router.push(`/education/teacher-portrait/${teacherId}`);
}
onMounted(initialize);
function searchList() {
  return loadSummary();
}

function resetList() {
  return resetFilters();
}
</script>

<template>
  <ReListPresentation>
  <div v-loading="loading" class="summary-page list-page list-presentation-container">
    <ReListHeading title="教务科汇总画像">
        <p>数据周期：{{ summary?.period_label || "暂无画像周期" }}</p>
    </ReListHeading>
    <el-result v-if="!canView" icon="warning" title="缺少查看汇总画像权限" />
    <template v-else>
      <section class="filter-card surface-card">
        <el-form class="list-filters" :inline="true">
          <el-form-item label="画像周期">
            <el-select
              v-model="period"
              clearable
              placeholder="请选择周期（默认最新）"
              class="filter-select"
              @change="loadSummary"
            >
              <el-option
                v-for="item in periodOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="院系">
            <el-select
              v-model="departmentId"
              clearable
              placeholder="请选择院系"
              class="filter-select"
              @change="loadSummary"
            >
              <el-option
                v-for="item in departments"
                :key="item.id"
                :label="item.department_name"
                :value="item.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item
            ><div class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="searchList"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetList">重置</el-button>
            </div></el-form-item
          >
        </el-form>
      </section>
      <el-alert
        v-if="errorText"
        :title="errorText"
        type="error"
        :closable="false"
        show-icon
        class="mb-4"
      >
        <el-button data-action="primary" link type="primary" @click="retry">重试</el-button>
      </el-alert>
      <template v-if="summary && !errorText">
        <section class="stat-grid">
          <article
            v-for="item in overviewStats"
            :key="item.label"
            class="stat-card surface-card"
          >
            <div>
              <p>{{ item.label }}</p>
              <strong
                >{{ item.value }}<small>{{ item.unit }}</small></strong
              >
            </div>
          </article>
        </section>
        <el-empty v-if="!teacherTotal" description="当前范围暂无教师数据" />
        <section class="section-block">
          <div class="section-heading"><h2>教师发展与能力分布</h2></div>
          <div class="development-grid">
            <article class="surface-card panel-card">
              <div class="card-heading"><h3>能力维度均值</h3></div>
              <el-empty
                v-if="!abilityDimensions.length"
                description="暂无能力统计"
              />
              <div v-else class="ability-list">
                <div v-for="item in abilityDimensions" :key="item.key">
                  <div>
                    <span>{{ item.short_name || item.name }}</span
                    ><strong>{{ item.average ?? "未出分" }}</strong>
                  </div>
                  <el-progress
                    v-if="item.average !== null"
                    :percentage="item.average"
                    :show-text="false"
                    :color="item.color || '#397fbd'"
                  />
                  <small>有效样本 {{ item.sample_size }} 人</small>
                </div>
              </div>
            </article>
            <article class="surface-card panel-card list-section">
              <div class="card-heading"><h3>教师综合评价</h3></div>
              <ReListTable
                list-compact
                list-key="TeacherPortraitSummary-0"
                list-local
                :list-refresh="loadSummary"
                :data="rankingRows"
                empty-text="当前周期暂无已出分的画像"
              >
                <el-table-column type="index" label="#" width="48" />
                <el-table-column prop="teacher_name" label="教师" />
                <el-table-column prop="department_name" label="院系" />
                <el-table-column prop="total_score" label="综合分" />
                <el-table-column label="操作" width="74">
                  <template #default="{ row }"
                    ><el-button
                      data-action="view"
                      link
                      type="primary"
                      @click="openPortrait(row.teacher_id)"
                      >画像</el-button
                    ></template
                  >
                </el-table-column>
              </ReListTable>
            </article>
          </div>
        </section>
        <section class="section-block structure-section">
          <div class="section-heading">
            <h2>教师结构信息</h2>
            <p>
              平均年龄 {{ summary.structure.average_age ?? "—" }} 岁，班主任
              {{ summary.structure.head_teacher_count }} 人
            </p>
          </div>
          <div class="structure-grid">
            <article
              v-for="distribution in distributions"
              :key="distribution.title"
              class="surface-card panel-card"
            >
              <div class="card-heading">
                <h3>{{ distribution.title }}</h3>
              </div>
              <el-empty
                v-if="!distribution.rows.length"
                description="暂无结构数据"
              />
              <div v-else class="legend-list">
                <div v-for="item in distribution.rows" :key="item.code">
                  <span>{{ item.label }}</span
                  ><strong>{{ item.value }} 人</strong
                  ><em>{{ percentage(item.value) }}%</em>
                </div>
              </div>
            </article>
          </div>
        </section>
      </template>
    </template>
  </div>

  </ReListPresentation>
</template>

<style lang="scss" scoped>
.summary-page {
  min-width: 0;
  color: #203a5c;
}

.surface-card {
  background: var(--el-bg-color);
  border: 1px solid #e5edf6;
  border-radius: 14px;
  box-shadow: 0 7px 22px rgb(38 76 117 / 6%);
}

.summary-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 152px;
  padding: 28px 34px;
  margin-bottom: 16px;
  overflow: hidden;
  color: #fff;
  background:
    radial-gradient(circle at 88% 18%, rgb(121 204 255 / 35%), transparent 27%),
    linear-gradient(120deg, #163f72, #286fae 60%, #4a91d2);
  border-radius: 16px;
  box-shadow: 0 14px 28px rgb(27 78 130 / 16%);
}

.hero-eyebrow {
  margin-bottom: 7px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 1.7px;
  opacity: 0.72;
}

.summary-hero h1 {
  margin: 0;
  font-size: 29px;
}

.summary-hero p {
  margin: 10px 0 0;
  font-size: 14px;
  opacity: 0.86;
}

.hero-badge {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 13px 16px;
  background: rgb(255 255 255 / 12%);
  border: 1px solid rgb(255 255 255 / 22%);
  border-radius: 12px;
}

.hero-badge > svg {
  width: 25px;
}

.hero-badge span,
.hero-badge strong {
  display: block;
}

.hero-badge span {
  margin-bottom: 3px;
  font-size: 11px;
  opacity: 0.72;
}

.hero-badge strong {
  font-size: 13px;
  white-space: nowrap;
}

.filter-card {
  display: flex;
  gap: 24px;
  align-items: center;
  justify-content: space-between;
  padding: 16px 20px 0;
  margin-bottom: 16px;
}

.filter-title {
  padding-bottom: 16px;
}

.filter-title strong,
.filter-title span {
  display: block;
  white-space: nowrap;
}

.filter-title strong {
  font-size: 15px;
}

.filter-title span {
  margin-top: 5px;
  font-size: 11px;
  color: #8a9bb0;
}

.filter-form {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.filter-select {
  width: 155px;
}

.term-select {
  width: 120px;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 24px;
}

.stat-card {
  display: flex;
  gap: 14px;
  align-items: flex-start;
  min-width: 0;
  padding: 18px;
}

.stat-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 12px;
}

.stat-icon svg {
  width: 20px;
  height: 20px;
}

.stat-icon.blue {
  color: #3175b4;
  background: #eaf4fd;
}

.stat-icon.cyan {
  color: #258ca2;
  background: #e8f7f8;
}

.stat-icon.green {
  color: #278b6e;
  background: #e9f7f1;
}

.stat-icon.orange {
  color: #c58129;
  background: #fff4e5;
}

.stat-icon.purple {
  color: #7560bd;
  background: #f2effc;
}

.stat-card p,
.stat-card em {
  margin: 0;
  font-style: normal;
}

.stat-card p {
  font-size: 12px;
  color: #8292a7;
}

.stat-card strong {
  display: block;
  margin: 5px 0 4px;
  font-size: 25px;
  line-height: 1;
  color: #254d78;
}

.stat-card strong small {
  margin-left: 3px;
  font-size: 11px;
  font-weight: 500;
  color: #8494a8;
}

.stat-card em {
  font-size: 10px;
  color: #8da0b5;
}

.section-block {
  margin-bottom: 24px;
}

.section-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  margin: 0 2px 12px;
}

.section-heading > div {
  display: flex;
  gap: 10px;
  align-items: center;
}

.section-heading h2 {
  margin: 0;
  font-size: 19px;
}

.section-heading p {
  margin: 0;
  font-size: 12px;
  color: #8798ac;
}

.priority-mark {
  display: grid;
  place-items: center;
  width: 30px;
  height: 24px;
  font-size: 10px;
  font-weight: 700;
  color: #fff;
  background: #3479b8;
  border-radius: 7px;
}

.priority-mark.muted {
  background: #8296ab;
}

.work-grid,
.quality-grid,
.development-grid {
  display: grid;
  grid-template-columns: 1.18fr 0.82fr;
  gap: 15px;
}

.quality-grid {
  grid-template-columns: 0.92fr 1.08fr;
}

.development-grid {
  grid-template-columns: 1fr 1fr;
}

.panel-card {
  min-width: 0;
  padding: 21px 23px;
}

.card-heading {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18px;
}

.card-heading h3 {
  margin: 0;
  font-size: 16px;
}

.card-heading p {
  margin: 5px 0 0;
  font-size: 11px;
  color: #8a9bb0;
}

.card-heading > svg {
  width: 22px;
  color: #4b86bb;
}

.workload-list {
  display: grid;
  gap: 17px;
}

.workload-row {
  display: grid;
  grid-template-columns: 100px minmax(130px, 1fr) 62px 112px;
  gap: 11px;
  align-items: center;
  font-size: 12px;
}

.workload-row > span {
  color: #526d89;
}

.workload-row strong {
  color: #2b5d8b;
  text-align: right;
}

.workload-row small {
  color: #93a2b4;
  text-align: right;
}

.bar-shell {
  height: 9px;
  overflow: hidden;
  background: #edf2f7;
  border-radius: 9px;
}

.bar-shell i {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, #3c80bd, #70afd8);
  border-radius: inherit;
  transition: width 0.25s ease;
}

.trend-summary {
  display: flex;
  gap: 10px;
  align-items: baseline;
}

.trend-summary strong {
  font-size: 36px;
  color: #2d6fa9;
}

.trend-summary span {
  font-size: 12px;
  color: #7e90a6;
}

.trend-summary em {
  margin-left: auto;
  font-size: 12px;
  font-style: normal;
  color: #299174;
}

.trend-chart {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 12px;
  align-items: end;
  height: 178px;
  margin-top: 4px;
  border-bottom: 1px solid #dce6f0;
}

.trend-chart > div {
  display: grid;
  place-items: end center;
}

.trend-chart strong {
  margin-bottom: 5px;
  font-size: 11px;
  color: #52708f;
}

.trend-bar {
  display: flex;
  align-items: flex-end;
  width: 24px;
  height: 112px;
}

.trend-bar i {
  display: block;
  width: 100%;
  background: linear-gradient(#54a3d4, #3277b3);
  border-radius: 6px 6px 2px 2px;
}

.trend-chart small {
  margin: 7px 0 -20px;
  font-size: 10px;
  color: #8b9aac;
}

.score-value {
  color: #2c6fa9;
}

.positive {
  color: #259274;
}

.ability-list {
  display: grid;
  gap: 15px;
}

.ability-list > div > div {
  display: flex;
  justify-content: space-between;
  margin-bottom: 6px;
  font-size: 12px;
}

.ability-list span {
  color: #607892;
}

.ability-list strong {
  color: #294f77;
}

.growth-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.growth-grid > div {
  padding: 15px;
  background: #f7fafd;
  border: 1px solid #e7eef6;
  border-radius: 11px;
}

.growth-grid span {
  font-size: 11px;
  color: #8294aa;
}

.growth-grid strong {
  display: block;
  margin: 7px 0 4px;
  font-size: 23px;
  color: #315f8b;
}

.growth-grid strong small {
  margin-left: 3px;
  font-size: 11px;
}

.growth-grid p {
  margin: 0;
  font-size: 10px;
  color: #95a4b5;
}

.ai-card {
  padding: 22px 24px;
  margin-bottom: 24px;
  background: linear-gradient(120deg, #f2f8fe, #fbfdff);
  border-color: #d5e6f5;
}

.ai-title {
  display: flex;
  gap: 11px;
  align-items: center;
}

.ai-title > span {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  color: #397db8;
  background: #e2f1fe;
  border-radius: 11px;
}

.ai-title svg {
  width: 20px;
}

.ai-title h3 {
  margin: 0;
  font-size: 16px;
}

.ai-title p {
  margin: 4px 0 0;
  font-size: 11px;
  color: #8194aa;
}

.ai-title .el-tag {
  margin-left: auto;
}

.ai-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 13px;
  margin-top: 17px;
}

.ai-grid > div {
  padding: 14px 16px;
  background: rgb(255 255 255 / 80%);
  border: 1px solid #dce9f5;
  border-radius: 11px;
}

.ai-grid strong {
  font-size: 13px;
  color: #315e89;
}

.ai-grid p {
  margin: 7px 0 0;
  font-size: 11px;
  line-height: 1.7;
  color: #687e96;
}

.structure-section {
  padding-top: 3px;
}

.structure-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 15px;
}

.stacked-track {
  display: flex;
  height: 12px;
  margin: 7px 0 18px;
  overflow: hidden;
  border-radius: 10px;
}

.stacked-track i {
  height: 100%;
}

.legend-list,
.education-list {
  display: grid;
  gap: 11px;
}

.legend-list > div,
.education-list > div {
  display: grid;
  grid-template-columns: 1fr auto auto;
  gap: 9px;
  align-items: center;
  font-size: 12px;
}

.legend-list span,
.education-list span {
  display: flex;
  gap: 7px;
  align-items: center;
  color: #647b93;
}

.legend-list i,
.education-list i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.legend-list strong,
.education-list strong {
  color: #355a7d;
}

.education-list em {
  min-width: 40px;
  font-style: normal;
  color: #95a4b5;
  text-align: right;
}

.age-chart {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 11px;
  align-items: end;
  height: 190px;
}

.age-chart > div {
  display: grid;
  place-items: end center;
}

.age-chart strong {
  margin-bottom: 5px;
  font-size: 12px;
  color: #456887;
}

.age-chart > div > span {
  display: flex;
  align-items: flex-end;
  width: 25px;
  height: 105px;
  background: #edf2f7;
  border-radius: 6px 6px 2px 2px;
}

.age-chart i {
  display: block;
  width: 100%;
  background: linear-gradient(#69add6, #3e7eb9);
  border-radius: inherit;
}

.age-chart small {
  margin-top: 7px;
  font-size: 9px;
  color: #7f91a5;
  text-align: center;
}

.department-card {
  margin-top: 15px;
}

.department-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 22px;
}

.department-grid > div {
  min-width: 0;
}

.department-grid span,
.department-grid strong {
  display: block;
}

.department-grid span {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: #72879e;
  white-space: nowrap;
}

.department-grid strong {
  margin: 5px 0 8px;
  font-size: 17px;
  color: #315b83;
}

@media (width <= 1280px) {
  .stat-grid {
    grid-template-columns: repeat(3, 1fr);
  }

  .work-grid,
  .quality-grid,
  .development-grid {
    grid-template-columns: 1fr;
  }

  .structure-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .structure-grid > article:last-child {
    grid-column: 1 / -1;
  }

  .filter-card {
    align-items: flex-start;
  }

  .filter-title {
    display: none;
  }
}

@media (width <= 820px) {
  .summary-hero,
  .section-heading {
    flex-direction: column;
    gap: 14px;
    align-items: flex-start;
  }

  .filter-card {
    overflow-x: auto;
  }

  .filter-form {
    flex-wrap: nowrap;
    justify-content: flex-start;
  }

  .stat-grid,
  .structure-grid,
  .ai-grid {
    grid-template-columns: 1fr;
  }

  .structure-grid > article:last-child {
    grid-column: auto;
  }

  .department-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .workload-row {
    grid-template-columns: 88px 1fr 58px;
  }

  .workload-row small {
    display: none;
  }
}
</style>
