<script setup lang="ts">
import { ref, reactive, onMounted } from "vue";
import dayjs from "dayjs";
import { ElMessage } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import { listTeachingAssessments, type AssessmentListRow, type AssessmentScoreKey } from "@plugins/edu/web/src/api/educationTeachingAssessment";
import { getPortraitOverviewTeachers } from "@plugins/edu/web/src/api/educationPortrait";
import TeachingAssessmentDialog from "../teacher-portrait/TeachingAssessmentDialog.vue";

defineOptions({ name: "EduTeachingAssessments" });
const query = reactive({ evaluation_month: dayjs().format("YYYY-MM-01"), teacher_id: "", min_score: undefined as number | undefined, max_score: undefined as number | undefined, page: 1, page_size: 20 });
const rows = ref<AssessmentListRow[]>([]);
const total = ref(0);
const loading = ref(false);
const error = ref("");
const teachers = ref<{ id: string; full_name: string }[]>([]);
const selectedTeacher = ref<{ id: string; full_name: string }>();
const dialogOpen = ref(false);
const assessmentMonth = ref(query.evaluation_month);
const columns: { key: AssessmentScoreKey; label: string }[] = [
  { key: "ethics_score", label: "师德师风（5）" }, { key: "moral_education_score", label: "德育工作（5）" },
  { key: "attendance_score", label: "出勤（10）" }, { key: "planning_score", label: "教学计划与总结（2）" },
  { key: "preparation_score", label: "备课（5）" }, { key: "classroom_score", label: "上课实训（10）" },
  { key: "assignment_score", label: "作业批改（5）" }, { key: "research_score", label: "教研活动（3）" },
  { key: "feedback_score", label: "教学反馈（10）" }
];
let sequence = 0;
async function load() {
  if (query.min_score != null && query.max_score != null && query.min_score > query.max_score) {
    ElMessage.warning("最低分不能高于最高分"); return;
  }
  const current = ++sequence;
  loading.value = true;
  error.value = "";
  try {
    const { data } = await listTeachingAssessments({ ...query, teacher_id: query.teacher_id || undefined });
    if (current === sequence) { rows.value = data.items; total.value = data.total; }
  } catch (err) {
    if (current === sequence) { rows.value = []; total.value = 0; error.value = getHttpErrorMessage(err, "考核记录加载失败"); }
  } finally { if (current === sequence) loading.value = false; }
}
function search() { query.page = 1; void load(); }
function openAssessment(row?: AssessmentListRow) {
  selectedTeacher.value = row ? { id: row.teacher_id, full_name: row.teacher_name } : undefined;
  assessmentMonth.value = row?.evaluation_month || query.evaluation_month;
  dialogOpen.value = true;
}
function selectAssessmentTeacher(id: string) {
  selectedTeacher.value = teachers.value.find(teacher => teacher.id === id);
}
onMounted(async () => {
  void load();
  try { const { data } = await getPortraitOverviewTeachers(); teachers.value = data.items; }
  catch (err) { ElMessage.error(getHttpErrorMessage(err, "教师选项加载失败")); }
});
</script>

<template>
  <ReListPresentation>
    <div class="list-page list-presentation-container">
      <ReListHeading title="教学常规考核" />
      <section class="list-section">
        <section class="list-query-panel">
          <el-form inline class="list-filters" @submit.prevent="search">
            <el-form-item label="考核月份"><el-date-picker v-model="query.evaluation_month" type="month" value-format="YYYY-MM-01" :clearable="false" style="width: 150px" /></el-form-item>
            <el-form-item label="教师"><el-select v-model="query.teacher_id" clearable filterable placeholder="全部教师" style="width: 180px"><el-option v-for="teacher in teachers" :key="teacher.id" :value="teacher.id" :label="teacher.full_name" /></el-select></el-form-item>
            <el-form-item label="总分"><el-input-number v-model="query.min_score" :min="0" :max="55" :controls="false" placeholder="最低分" style="width: 100px" /><span class="score-separator">至</span><el-input-number v-model="query.max_score" :min="0" :max="55" :controls="false" placeholder="最高分" style="width: 100px" /></el-form-item>
            <el-form-item><el-button type="primary" native-type="submit">查询</el-button><el-button @click="query.evaluation_month = dayjs().format('YYYY-MM-01'); query.teacher_id = ''; query.min_score = undefined; query.max_score = undefined; search()">重置</el-button></el-form-item>
          </el-form>
        </section>
        <div class="assessment-actions"><el-button type="primary" @click="openAssessment()">考核打分</el-button></div>
        <el-alert v-if="error" :title="error" type="error" :closable="false" />
        <el-table v-loading="loading" :data="rows" row-key="teacher_id" empty-text="所选条件下暂无已保存的考核记录">
          <el-table-column prop="teacher_name" label="教师名称" fixed min-width="110" />
          <el-table-column label="考核月份" min-width="110"><template #default="{ row }">{{ row.evaluation_month.slice(0, 7) }}</template></el-table-column>
          <el-table-column v-for="column in columns" :key="column.key" :label="column.label" min-width="130"><template #default="{ row }">{{ row.scores[column.key] }}</template></el-table-column>
          <el-table-column prop="total_score" label="总分（55）" width="110" fixed="right" />
          <el-table-column label="操作" width="90" fixed="right"><template #default="{ row }"><el-button link type="primary" @click="openAssessment(row as AssessmentListRow)">查看/打分</el-button></template></el-table-column>
        </el-table>
        <el-pagination v-model:current-page="query.page" v-model:page-size="query.page_size" :total="total" :page-sizes="[10, 20, 50]" layout="total, sizes, prev, pager, next" class="assessment-pagination" @current-change="load" @size-change="search" />
      </section>
      <TeachingAssessmentDialog v-if="dialogOpen" v-model="dialogOpen" :teacher-id="selectedTeacher?.id || ''" :teacher-name="selectedTeacher?.full_name || ''" :teacher-options="teachers" :initial-month="assessmentMonth" @select-teacher="selectAssessmentTeacher" @saved="load" />
    </div>
  </ReListPresentation>
</template>

<style scoped>
.score-separator { margin: 0 8px; }
.assessment-actions { padding: 16px 0; }
.assessment-pagination { margin-top: 16px; justify-content: flex-end; }
</style>
