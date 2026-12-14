<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import { ElMessage } from "element-plus";
import ListPagination from "@/components/ListPagination/index.vue";
import { getHttpErrorMessage } from "@/utils/http";
import { examOptions } from "@plugins/edu/web/src/api/educationExamRegister";
import * as api from "@plugins/edu/web/src/api/educationExamStatistics";
defineOptions({ name: "EduExamGradeStatistics" });
const terms = ref<{ id: string; name: string }[]>([]),
  exams = ref<api.Exam[]>([]),
  data = ref<api.Summary>();
const term = ref(""),
  exam = ref(""),
  grade = ref<number>(),
  klass = ref(""),
  subject = ref(""),
  loading = ref(false);
const subjectPage = ref(1),
  subjectSize = ref(20),
  classPage = ref(1),
  classSize = ref(20);
const classes = computed(
  () =>
    data.value?.classes.filter(
      (c) => !grade.value || c.grade_level === grade.value,
    ) || [],
);
const subjectRows = computed(
  () =>
    data.value?.subject_rows.slice(
      (subjectPage.value - 1) * subjectSize.value,
      subjectPage.value * subjectSize.value,
    ) || [],
);
const classRows = computed(
  () =>
    data.value?.class_rows.slice(
      (classPage.value - 1) * classSize.value,
      classPage.value * classSize.value,
    ) || [],
);
const distribution: { key: Exclude<api.Kind, "all">; name: string }[] = [
  { key: "excellent", name: "优秀" },
  { key: "good", name: "良好" },
  { key: "pass", name: "及格" },
  { key: "fail", name: "不及格" },
  { key: "absent", name: "缺考" },
  { key: "missing", name: "未录入" },
  { key: "unclassified", name: "未匹配等级" },
];
const kindNames: Record<api.Kind, string> = {
  all: "全部成绩",
  excellent: "优秀",
  good: "良好",
  pass: "及格",
  fail: "不及格",
  absent: "缺考",
  missing: "未录入",
  unclassified: "未匹配等级",
};
const percent = (v: number | null | undefined) => (v == null ? "—" : `${v}%`);
const points = (v: number | null | undefined) => (v == null ? "—" : v);
const filter = (): api.Filter => ({
  grade_level: grade.value,
  class_id: klass.value || undefined,
  subject_id: subject.value || undefined,
});
let sequence = 0;
const loadedFilter = ref<api.Filter>({});
async function load() {
  const seq = ++sequence;
  loading.value = true;
  detailVisible.value = false;
  configVisible.value = false;
  try {
    const applied = filter();
    const result = exam.value
      ? (await api.summary(exam.value, applied)).data
      : undefined;
    if (seq === sequence) {
      data.value = result;
      loadedFilter.value = applied;
    }
  } catch (e) {
    if (seq === sequence) {
      data.value = undefined;
      ElMessage.error(getHttpErrorMessage(e, "读取考试统计失败"));
    }
  } finally {
    if (seq === sequence) loading.value = false;
  }
}
async function query() {
  subjectPage.value = 1;
  classPage.value = 1;
  await load();
}
async function termChanged() {
  loading.value = true;
  try {
    exams.value = (await api.exams(term.value || undefined)).data;
    exam.value = exams.value[0]?.id || "";
    grade.value = undefined;
    klass.value = "";
    subject.value = "";
    await query();
  } catch (e) {
    data.value = undefined;
    ElMessage.error(getHttpErrorMessage(e, "读取考试失败"));
  } finally {
    loading.value = false;
  }
}
async function examChanged() {
  grade.value = undefined;
  klass.value = "";
  subject.value = "";
  await query();
}
onMounted(async () => {
  try {
    const options = (await examOptions()).data;
    terms.value = options.terms;
    term.value =
      options.terms.find((t) => t.is_current)?.id || options.terms[0]?.id || "";
    await termChanged();
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "读取学期失败"));
  }
});
const detailVisible = ref(false),
  detailLoading = ref(false),
  detailKind = ref<api.Kind>("fail"),
  keyword = ref(""),
  detailPage = ref(1),
  detailSize = ref(20),
  detailTotal = ref(0),
  detailRows = ref<api.Student[]>([]),
  detailFilter = ref<api.Filter>({}),
  selected = ref<api.Student>();
let detailSequence = 0;
async function loadStudents(reset = false) {
  if (reset) detailPage.value = 1;
  const seq = ++detailSequence;
  detailLoading.value = true;
  try {
    const result = (
      await api.students(exam.value, {
        ...detailFilter.value,
        kind: detailKind.value,
        keyword: keyword.value,
        page: detailPage.value,
        page_size: detailSize.value,
      })
    ).data;
    if (seq === detailSequence) {
      detailRows.value = result.rows;
      detailTotal.value = result.total;
    }
  } catch (e) {
    if (seq === detailSequence) {
      detailRows.value = [];
      detailTotal.value = 0;
      ElMessage.error(getHttpErrorMessage(e, "读取学生明细失败"));
    }
  } finally {
    if (seq === detailSequence) detailLoading.value = false;
  }
}
async function showStudents(kind: api.Kind = "all", extra: api.Filter = {}) {
  detailKind.value = kind;
  keyword.value = "";
  detailFilter.value = { ...loadedFilter.value, ...extra };
  detailVisible.value = true;
  await loadStudents(true);
}
const configVisible = ref(false),
  configRows = ref<api.Configuration[]>([]),
  configPage = ref(1);
function showConfigs(input: unknown) {
  const row = input as api.SubjectRow;
  configRows.value =
    data.value?.configurations.filter(
      (c) =>
        c.subject_id === row.subject_id &&
        c.grade_level === row.grade_level &&
        c.full_score === row.full_score,
    ) || [];
  configPage.value = 1;
  configVisible.value = true;
}
function selectStudent(row: unknown) {
  selected.value = row as api.Student;
}
const labels: Record<string, string> = {
  draft: "待提交",
  returned: "已退回",
  pending_review: "已提交",
};
</script>
<template>
  <ReListPresentation
    ><div class="statistics-page">
      <ReListHeading title="考试成绩统计" />
      <section class="statistics-panel" v-loading="loading">
        <el-form
          inline
          class="erp-query-form"
          @submit.prevent="query"
          :disabled="loading"
        >
          <el-form-item label="学期"
            ><el-select
              v-model="term"
              style="width: 220px"
              @change="termChanged"
              ><el-option
                v-for="t in terms"
                :key="t.id"
                :value="t.id"
                :label="t.name" /></el-select
          ></el-form-item>
          <el-form-item label="考试"
            ><el-select
              v-model="exam"
              style="width: 240px"
              @change="examChanged"
              ><el-option
                v-for="e in exams"
                :key="e.id"
                :value="e.id"
                :label="e.exam_name" /></el-select
          ></el-form-item>
          <el-form-item label="年级"
            ><el-select
              v-model="grade"
              clearable
              placeholder="全部年级"
              style="width: 135px"
              @change="
                klass = '';
                subject = '';
              "
              ><el-option
                v-for="g in data?.grade_levels"
                :key="g"
                :value="g"
                :label="`${g}年级`" /></el-select
          ></el-form-item>
          <el-form-item label="班级"
            ><el-select
              v-model="klass"
              clearable
              placeholder="全部可查看班级"
              style="width: 220px"
              @change="subject = ''"
              ><el-option
                v-for="c in classes"
                :key="c.id"
                :value="c.id"
                :label="c.name" /></el-select
          ></el-form-item>
          <el-form-item label="科目"
            ><el-select
              v-model="subject"
              clearable
              placeholder="全部科目"
              style="width: 140px"
              ><el-option
                v-for="s in data?.subjects"
                :key="s.id"
                :value="s.id"
                :label="s.name" /></el-select
          ></el-form-item>
          <el-form-item
            ><el-button type="primary" native-type="submit"
              >查询</el-button
            ></el-form-item
          >
        </el-form>
        <template v-if="data">
          <div class="section-heading">
            <div>
              <strong>{{ data.exam.exam_name }}</strong
              ><el-tag
                :type="
                  data.exam.status_code === 'published' ? 'success' : 'info'
                "
                >{{
                  data.exam.status_code === "published" ? "已发布" : "未发布"
                }}</el-tag
              >
            </div>
            <el-button @click="showStudents()">学生明细</el-button>
          </div>
          <div class="metric-grid">
            <div class="metric-card">
              <span>参考学生</span
              ><strong>{{ data.summary.student_count }}<small>人</small></strong
              ><small
                >{{ data.summary.class_count }}个班级 ·
                {{ data.summary.submitted_count }}个班已提交</small
              >
            </div>
            <div class="metric-card">
              <span>录分进度</span
              ><strong
                >{{ data.summary.completed_count
                }}<small>/ {{ data.summary.expected_count }}科次</small></strong
              ><small>含已登记缺考</small>
            </div>
            <div class="metric-card">
              <span>平均得分率</span
              ><strong>{{ percent(data.summary.average_rate) }}</strong
              ><small>按各科满分折算 · 仅已录实考</small>
            </div>
            <button
              class="metric-card clickable danger"
              @click="showStudents('fail')"
            >
              <span>不及格学生</span
              ><strong
                >{{ data.summary.failed_students }}<small>人</small></strong
              ><small
                >{{ data.summary.distribution.fail }}科次 · 查看名单 →</small
              >
            </button>
            <button
              class="metric-card clickable warning"
              @click="showStudents('absent')"
            >
              <span>缺考</span
              ><strong
                >{{ data.summary.distribution.absent
                }}<small>科次</small></strong
              ><small>{{ data.summary.absent_students }}人 · 查看名单 →</small>
            </button>
            <button
              class="metric-card clickable"
              @click="showStudents('missing')"
            >
              <span>未录入</span
              ><strong
                >{{ data.summary.distribution.missing
                }}<small>科次</small></strong
              ><small>{{ data.summary.missing_students }}人 · 查看名单 →</small>
            </button>
          </div>
          <section class="stat-section">
            <div class="section-heading">
              <div>
                <strong>各科成绩分布</strong
                ><span class="secondary">按年级、科目和满分分组</span>
              </div>
            </div>
            <div class="legend">
              <span v-for="d in distribution" :key="d.key"
                ><i :class="d.key" />{{ d.name }}</span
              >
            </div>
            <div class="erp-list-panel">
              <el-table :data="subjectRows" row-key="key">
                <el-table-column label="年级" width="85"
                  ><template #default="{ row }"
                    >{{ row.grade_level }}年级</template
                  ></el-table-column
                ><el-table-column
                  prop="subject_name"
                  label="科目"
                  min-width="120"
                /><el-table-column prop="full_score" label="满分" width="80" />
                <el-table-column
                  prop="student_count"
                  label="应考人数"
                  width="100"
                /><el-table-column
                  prop="actual_count"
                  label="已录实考"
                  width="100"
                />
                <el-table-column label="平均分" width="90"
                  ><template #default="{ row }">{{
                    points(row.average)
                  }}</template></el-table-column
                ><el-table-column label="最高 / 最低" width="115"
                  ><template #default="{ row }"
                    >{{ points(row.highest) }} /
                    {{ points(row.lowest) }}</template
                  ></el-table-column
                >
                <el-table-column label="及格率" width="90"
                  ><template #default="{ row }">{{
                    percent(row.pass_rate)
                  }}</template></el-table-column
                ><el-table-column label="优秀率" width="90"
                  ><template #default="{ row }">{{
                    percent(row.excellent_rate)
                  }}</template></el-table-column
                >
                <el-table-column label="成绩分布" min-width="210"
                  ><template #default="{ row }"
                    ><div class="distribution-bar">
                      <template v-for="d in distribution" :key="d.key"
                        ><span
                          v-if="row.distribution[d.key]"
                          :class="d.key"
                          :style="{
                            width: `${(row.distribution[d.key] / row.expected_count) * 100}%`,
                          }"
                          :title="`${d.name}：${row.distribution[d.key]}科次`"
                      /></template>
                    </div>
                    <small class="secondary"
                      >不及格 {{ row.distribution.fail }} · 缺考
                      {{ row.distribution.absent }} · 未录
                      {{ row.distribution.missing }}</small
                    ></template
                  ></el-table-column
                >
                <el-table-column label="操作" width="150" fixed="right"
                  ><template #default="{ row }"
                    ><el-button
                      link
                      type="primary"
                      @click="
                        showStudents('all', {
                          grade_level: row.grade_level,
                          subject_id: row.subject_id,
                          full_score: row.full_score,
                        })
                      "
                      >明细</el-button
                    ><el-button link type="primary" @click="showConfigs(row)"
                      >评分构成</el-button
                    ></template
                  ></el-table-column
                > </el-table
              ><ListPagination
                v-model:current-page="subjectPage"
                v-model:page-size="subjectSize"
                :total="data.subject_rows.length"
                @size-change="subjectPage = 1"
              />
            </div>
            <p class="secondary calculation-note">
              均分、及格率和优秀率仅统计已录入的实考成绩，缺考与未录入单列；等级按各班本科目的评分设置判定。
            </p>
          </section>
          <section class="stat-section">
            <div class="section-heading">
              <strong>班级概况</strong
              ><span class="secondary">按年级排列，不进行跨年级总分排名</span>
            </div>
            <div class="erp-list-panel">
              <el-table :data="classRows" row-key="class_id"
                ><el-table-column label="年级" width="85"
                  ><template #default="{ row }"
                    >{{ row.grade_level }}年级</template
                  ></el-table-column
                ><el-table-column
                  prop="class_name"
                  label="班级"
                  min-width="190"
                /><el-table-column label="提交状态" width="105"
                  ><template #default="{ row }"
                    ><el-tag
                      :type="
                        row.status_code === 'pending_review'
                          ? 'success'
                          : 'info'
                      "
                      >{{ labels[row.status_code] || row.status_code }}</el-tag
                    ></template
                  ></el-table-column
                ><el-table-column
                  prop="student_count"
                  label="参考人数"
                  width="95"
                /><el-table-column label="录分进度" width="125"
                  ><template #default="{ row }"
                    >{{ row.completed_count }} /
                    {{ row.expected_count }}</template
                  ></el-table-column
                ><el-table-column label="平均得分率" width="110"
                  ><template #default="{ row }">{{
                    percent(row.average_rate)
                  }}</template></el-table-column
                ><el-table-column label="科次及格率" width="110"
                  ><template #default="{ row }">{{
                    percent(row.pass_rate)
                  }}</template></el-table-column
                ><el-table-column
                  prop="failed_students"
                  label="不及格人数"
                  width="110"
                /><el-table-column label="缺考科次" width="100"
                  ><template #default="{ row }">{{
                    row.distribution.absent
                  }}</template></el-table-column
                ><el-table-column label="操作" width="90" fixed="right"
                  ><template #default="{ row }"
                    ><el-button
                      link
                      type="primary"
                      @click="showStudents('all', { class_id: row.class_id })"
                      >明细</el-button
                    ></template
                  ></el-table-column
                ></el-table
              ><ListPagination
                v-model:current-page="classPage"
                v-model:page-size="classSize"
                :total="data.class_rows.length"
                @size-change="classPage = 1"
              />
            </div>
          </section>
        </template>
        <div v-else class="erp-list-panel">
          <el-table :data="[]" empty-text="暂无可统计的考试成绩"
            ><el-table-column label="年级" width="100" /><el-table-column
              label="科目"
              min-width="180" /><el-table-column
              label="参考人数" /><el-table-column
              label="平均分" /><el-table-column label="及格率" /></el-table
          ><ListPagination :total="0" :current-page="1" :page-size="20" />
        </div>
      </section>
      <el-drawer
        v-model="detailVisible"
        title="学生成绩明细"
        size="min(1100px,96vw)"
        destroy-on-close
      >
        <div v-loading="detailLoading">
          <el-form
            inline
            class="erp-query-form"
            @submit.prevent="loadStudents(true)"
            ><el-form-item label="成绩情况"
              ><el-select
                v-model="detailKind"
                style="width: 160px"
                @change="loadStudents(true)"
                ><el-option
                  v-for="(name, key) in kindNames"
                  :key="key"
                  :value="key"
                  :label="name" /></el-select></el-form-item
            ><el-form-item label="学生"
              ><el-input
                v-model="keyword"
                clearable
                placeholder="姓名或学号" /></el-form-item
            ><el-form-item
              ><el-button type="primary" native-type="submit"
                >查询</el-button
              ></el-form-item
            ></el-form
          >
          <div class="erp-list-panel">
            <el-table :data="detailRows" row-key="mark_id"
              ><el-table-column
                prop="student_name"
                label="姓名"
                width="100"
              /><el-table-column
                prop="student_no"
                label="学号"
                min-width="150"
              /><el-table-column
                prop="class_name"
                label="班级"
                min-width="180"
              /><el-table-column
                prop="subject_name"
                label="科目"
                width="100"
              /><el-table-column label="成绩 / 满分" width="130"
                ><template #default="{ row }"
                  >{{ points(row.score_value) }} /
                  {{ row.full_score }}</template
                ></el-table-column
              ><el-table-column label="成绩情况" width="115"
                ><template #default="{ row }"
                  ><el-tag :type="row.status === 'fail' ? 'danger' : 'info'">{{
                    row.level_label || kindNames[row.status as api.Kind]
                  }}</el-tag></template
                ></el-table-column
              ><el-table-column label="操作" width="90" fixed="right"
                ><template #default="{ row }"
                  ><el-button link type="primary" @click="selectStudent(row)"
                    >详情</el-button
                  ></template
                ></el-table-column
              ></el-table
            ><ListPagination
              v-model:current-page="detailPage"
              v-model:page-size="detailSize"
              :total="detailTotal"
              :disabled="detailLoading"
              @current-change="loadStudents()"
              @size-change="loadStudents(true)"
            />
          </div>
          <p class="secondary">
            每行对应一名学生的一门科目，共
            {{ detailTotal }} 科次；补考、重修保留独立记录，统计以原考成绩为准。
          </p>
        </div>
      </el-drawer>
      <el-dialog
        :model-value="!!selected"
        :title="`${selected?.student_name || ''} · ${selected?.subject_name || ''}`"
        width="min(650px,94vw)"
        @close="selected = undefined"
        ><template v-if="selected"
          ><div class="section-heading">
            <strong
              >{{ points(selected.score_value) }} /
              {{ selected.full_score }} 分</strong
            ><el-tag>{{
              selected.level_label || kindNames[selected.status]
            }}</el-tag>
          </div>
          <el-table :data="selected.items"
            ><el-table-column prop="item_name" label="评分项" /><el-table-column
              prop="full_score"
              label="满分"
            /><el-table-column label="占比"
              ><template #default="{ row }"
                >{{ row.weight_ratio }}%</template
              ></el-table-column
            ><el-table-column label="得分"
              ><template #default="{ row }">{{
                points(row.score_value)
              }}</template></el-table-column
            ></el-table
          >
          <div v-for="(f, i) in selected.followups" :key="i" class="followup">
            <el-tag>{{ f.kind_key === "makeup" ? "补考" : "重修" }}</el-tag
            ><strong>{{ f.score_value }} / {{ f.full_score }}</strong
            ><span>{{ f.attempt_date }}</span>
            <p>{{ f.explanation }}</p>
          </div></template
        ></el-dialog
      >
      <el-drawer
        v-model="configVisible"
        title="各班评分构成"
        size="min(800px,96vw)"
        destroy-on-close
        ><section
          v-for="c in configRows.slice((configPage - 1) * 10, configPage * 10)"
          :key="c.id"
          class="configuration-card"
        >
          <div class="section-heading">
            <strong>{{ c.class_name }} · {{ c.subject_name }}</strong
            ><el-tag>满分 {{ c.full_score }}</el-tag>
          </div>
          <el-table :data="c.items"
            ><el-table-column prop="item_name" label="评分项" /><el-table-column
              prop="full_score"
              label="分项满分"
            /><el-table-column label="占比"
              ><template #default="{ row }"
                >{{ row.weight_ratio }}%</template
              ></el-table-column
            ></el-table
          >
          <div class="grade-ranges">
            <span v-for="r in c.level_rules" :key="r.level_code"
              ><strong>{{ r.level_label }}</strong
              >{{ r.min_score }}—{{ r.max_score }}分</span
            >
          </div>
        </section>
        <ListPagination
          v-model:current-page="configPage"
          :page-size="10"
          :total="configRows.length"
          layout="total,prev,pager,next"
      /></el-drawer></div
  ></ReListPresentation>
</template>
<style scoped>
.statistics-page {
  display: grid;
  gap: 20px;
}
.statistics-panel {
  padding: 24px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  box-shadow: var(--el-box-shadow-lighter);
}
.section-heading,
.section-heading > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.section-heading {
  margin-bottom: 20px;
}
.section-heading strong {
  font-size: 16px;
}
.secondary {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.metric-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 28px;
}
.metric-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  padding: 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-fill-color-extra-light);
  color: var(--el-text-color-primary);
  font: inherit;
  text-align: left;
}
.metric-card > span,
.metric-card > small {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.metric-card strong {
  font-size: 26px;
  line-height: 1.3;
}
.metric-card strong small {
  font-size: 13px;
  font-weight: 400;
  margin-left: 6px;
  color: var(--el-text-color-secondary);
}
.clickable {
  cursor: pointer;
}
.clickable:hover {
  border-color: var(--el-color-primary);
}
.danger strong {
  color: var(--el-color-danger);
}
.warning strong {
  color: var(--el-color-warning);
}
.stat-section + .stat-section {
  margin-top: 28px;
}
.legend {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 16px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.legend span {
  display: flex;
  align-items: center;
  gap: 6px;
}
.legend i {
  width: 10px;
  height: 10px;
  border-radius: 3px;
}
.distribution-bar {
  display: flex;
  height: 10px;
  border-radius: 5px;
  overflow: hidden;
  background: var(--el-fill-color-light);
  margin: 8px 0;
}
.distribution-bar span {
  display: block;
  min-width: 1px;
}
.excellent {
  background: var(--el-color-success);
}
.good {
  background: var(--el-color-primary);
}
.pass {
  background: var(--el-color-primary-light-5);
}
.fail {
  background: var(--el-color-danger);
}
.absent {
  background: var(--el-color-warning);
}
.missing {
  background: var(--el-color-info-light-5);
}
.unclassified {
  background: var(--el-color-info);
}
.calculation-note {
  margin: 14px 0 0;
  line-height: 1.6;
}
.configuration-card {
  padding: 18px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  margin-bottom: 20px;
}
.grade-ranges {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 16px;
  font-size: 12px;
}
.grade-ranges span {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
.followup {
  padding: 16px;
  margin-top: 16px;
  background: var(--el-fill-color-extra-light);
  border-radius: 8px;
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
}
.followup p {
  width: 100%;
  margin: 0;
  color: var(--el-text-color-secondary);
}
@media (max-width: 900px) {
  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .statistics-panel {
    padding: 16px;
  }
}
@media (max-width: 500px) {
  .metric-grid {
    grid-template-columns: 1fr;
  }
  .grade-ranges {
    grid-template-columns: 1fr;
  }
}
</style>
