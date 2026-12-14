<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import { ElMessage } from "element-plus";
import ListPagination from "@/components/ListPagination/index.vue";
import { formatDateTime } from "@/utils/datetime";
import { getHttpErrorMessage } from "@/utils/http";
import * as api from "@plugins/edu/web/src/api/educationExamRegister";
const props = defineProps<{
  examId: string;
  classId: string;
  className: string;
}>();
function openStudent(input: unknown) {
  student.value = input as api.Row;
}
const data = ref<api.Detail>(),
  loading = ref(false),
  keyword = ref(""),
  page = ref(1),
  pageSize = ref(20),
  student = ref<api.Row>();
const studentSubjects = computed(
  () => data.value?.subjects.filter((s) => student.value?.scores[s.id]) || [],
);
let sequence = 0;
async function load() {
  const request = ++sequence;
  loading.value = true;
  try {
    const result = (
      await api.reviewClass(props.examId, props.classId, {
        page: page.value,
        page_size: pageSize.value,
        keyword: keyword.value,
      })
    ).data;
    if (request === sequence) data.value = result;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "读取班级成绩失败"));
  } finally {
    if (request === sequence) loading.value = false;
  }
}
function search() {
  page.value = 1;
  void load();
}
const historyVisible = ref(false),
  historyPage = ref(1),
  historyRows = ref<api.MarkHistory[]>([]),
  historyTotal = ref(0),
  historyMark = ref(""),
  historyLoading = ref(false);
async function loadHistory() {
  historyLoading.value = true;
  try {
    const result = (
      await api.reviewHistory(
        props.examId,
        props.classId,
        historyMark.value,
        historyPage.value,
      )
    ).data;
    historyRows.value = result.items;
    historyTotal.value = result.total;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "读取修改历史失败"));
  } finally {
    historyLoading.value = false;
  }
}
async function showHistory(mark: api.Mark) {
  historyMark.value = mark.mark_id;
  historyPage.value = 1;
  historyVisible.value = true;
  await loadHistory();
}
onMounted(load);
</script>
<template>
  <div v-loading="loading" class="review-class">
    <div class="class-heading">
      <div>
        <h3>{{ className }}</h3>
        <span>{{ data?.exam.exam_name }}</span>
      </div>
      <el-tag type="info">成绩抽查 · 只读</el-tag>
    </div>
    <el-form inline class="erp-query-form" @submit.prevent="search"
      ><el-form-item label="学生"
        ><el-input
          v-model="keyword"
          clearable
          placeholder="姓名或学号"
          style="width: 230px" /></el-form-item
      ><el-form-item
        ><el-button type="primary" native-type="submit"
          >查询</el-button
        ></el-form-item
      ></el-form
    >
    <div class="erp-list-panel">
      <el-table :data="data?.rows || []" empty-text="暂无符合条件的学生成绩"
        ><el-table-column
          prop="student_no"
          label="学号"
          width="180"
        /><el-table-column
          prop="student_name"
          label="学生姓名"
          width="140"
          fixed="left"
        /><el-table-column
          v-for="s in data?.subjects"
          :key="s.id"
          :label="s.name"
          min-width="120"
          ><template #default="{ row }">{{
            row.scores[s.id]?.is_absent
              ? "缺考"
              : (row.scores[s.id]?.score_value ?? "未录入")
          }}</template></el-table-column
        ><el-table-column prop="total_score" label="总分" width="100"
          ><template #default="{ row }"
            ><strong>{{ row.total_score ?? "—" }}</strong></template
          ></el-table-column
        ><el-table-column label="操作" width="100" fixed="right"
          ><template #default="{ row }"
            ><el-button link type="primary" @click="openStudent(row)"
              >查看分项</el-button
            ></template
          ></el-table-column
        ></el-table
      ><ListPagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :total="data?.total || 0"
        @current-change="load"
        @size-change="search"
      />
    </div>
    <el-dialog
      :model-value="!!student"
      :title="`${student?.student_name || ''} · 分项成绩`"
      append-to-body
      width="min(720px,94vw)"
      @update:model-value="student = undefined"
      ><div v-if="student" class="subject-list">
        <section v-for="s in studentSubjects" :key="s.id" class="subject-card">
          <header>
            <strong>{{ s.name }}</strong
            ><span>{{
              student.scores[s.id].is_absent
                ? "缺考"
                : `${student.scores[s.id].score_value ?? "未录入"} / ${student.scores[s.id].full_score}`
            }}</span
            ><el-button
              link
              type="primary"
              @click="showHistory(student.scores[s.id])"
              >修改历史</el-button
            >
          </header>
          <div
            v-for="item in student.scores[s.id].items"
            :key="item.id"
            class="item-line"
          >
            <span
              >{{ item.item_name
              }}<small
                >满分{{ item.full_score }} · 占比{{ item.weight_ratio }}%</small
              ></span
            ><strong>{{
              student.scores[s.id].is_absent
                ? "缺考"
                : (item.score_value ?? "未录入")
            }}</strong>
          </div>
          <div
            v-for="f in student.scores[s.id].followups"
            :key="f.id"
            class="follow"
          >
            <el-tag size="small">{{
              f.kind_key === "makeup" ? "补考" : "重修"
            }}</el-tag>
            {{ f.attempt_date }} · {{ f.score_value }} / {{ f.full_score }}分
            <p>{{ f.explanation }}</p>
          </div>
        </section>
      </div>
      <template #footer
        ><div class="erp-form-actions">
          <el-button @click="student = undefined">关闭</el-button>
        </div></template
      ></el-dialog
    >
    <el-dialog
      v-model="historyVisible"
      title="成绩修改历史"
      append-to-body
      width="min(820px,94vw)"
      ><div class="erp-list-panel">
        <el-table v-loading="historyLoading" :data="historyRows"
          ><el-table-column label="时间" width="175"
            ><template #default="{ row }">{{
              formatDateTime(row.created_at)
            }}</template></el-table-column
          ><el-table-column
            prop="reason"
            label="事项"
            min-width="160"
          /><el-table-column label="修改前" min-width="160"
            ><template #default="{ row }"
              >{{
                row.before.is_absent
                  ? "缺考"
                  : (row.before.score_value ?? "未录入")
              }}
              <div v-if="row.before.level_label" class="secondary">
                等级：{{ row.before.level_label }}
              </div>
              <div
                v-for="i in row.before.items"
                :key="i.name"
                class="secondary"
              >
                {{ i.name }}：{{ i.value ?? "—" }}
              </div></template
            ></el-table-column
          ><el-table-column label="修改后" min-width="160"
            ><template #default="{ row }"
              >{{
                row.after.is_absent
                  ? "缺考"
                  : (row.after.score_value ?? "未录入")
              }}
              <div v-if="row.after.level_label" class="secondary">
                等级：{{ row.after.level_label }}
              </div>
              <div v-for="i in row.after.items" :key="i.name" class="secondary">
                {{ i.name }}：{{ i.value ?? "—" }}
              </div></template
            ></el-table-column
          ></el-table
        ><ListPagination
          v-model:current-page="historyPage"
          :page-size="20"
          :total="historyTotal"
          layout="total,prev,pager,next"
          @current-change="loadHistory"
        /></div
    ></el-dialog>
  </div>
</template>
<style scoped>
.class-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  margin-bottom: 24px;
  padding: 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  background: var(--el-fill-color-extra-light);
}
.class-heading h3 {
  margin: 0 0 8px;
}
.class-heading span,
.secondary,
small {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.subject-list {
  display: grid;
  gap: 16px;
  max-height: 64vh;
  overflow: auto;
}
.subject-card {
  padding: 18px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}
.subject-card header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.item-line {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 0;
}
small {
  display: block;
  margin-top: 5px;
}
.follow {
  padding: 12px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
  margin-top: 12px;
}
.follow p {
  margin: 8px 0 0;
  white-space: pre-wrap;
}
</style>
