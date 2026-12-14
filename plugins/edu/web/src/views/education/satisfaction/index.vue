<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useUserStoreHook } from "@/store/modules/user";
import { getHttpErrorMessage } from "@/utils/http/index";
import { hasAuth } from "@/router/utils";
import { PICKER_DATETIME_FORMAT } from "@/utils/datetime";
import {
  closeSurvey,
  createSurvey,
  deleteSurvey,
  exportSurvey,
  getMySurveySummary,
  getSurveyOfferingItems,
  getSurveyOptions,
  getSurveyDetail,
  getSurveys,
  publishSurvey,
  remindSurvey,
  updateSurvey,
  type SurveyOptions,
  type SurveyDetail,
  type SurveySummary
} from "@plugins/edu/web/src/api/educationEvaluation";

defineOptions({ name: "EduTeacherSatisfaction" });

const userStore = useUserStoreHook();
const FORCE_DELETE_AUTH = "education:satisfaction:force-delete";
const canForceDelete = computed(
  () =>
    hasAuth(FORCE_DELETE_AUTH) ||
    userStore.permissions.includes(FORCE_DELETE_AUTH)
);
const canManage = computed(() =>
  userStore.permissions.includes("education:satisfaction:manage")
);
const canExport = computed(() =>
  userStore.permissions.includes("education:satisfaction:export")
);
const loading = ref(false);
const rows = ref<SurveySummary[]>([]);
const total = ref(0);
const options = ref<SurveyOptions>({
  classes: [],
  teachers: [],
  courses: [],
  majors: []
});
const query = reactive({
  page: 1,
  page_size: 20,
  month_start_date: "",
  class_id: "",
  major_id: "",
  teacher_id: "",
  status_code: "",
  keyword: ""
});

const formVisible = ref(false);
const formLoading = ref(false);
const editingId = ref("");
const form = reactive({
  month_start_date: "",
  class_id: "",
  title: "",
  deadline_at: "",
  items: [] as Array<{
    course_id: string;
    course_name: string;
    teacher_id: string;
    teacher_name: string;
    sort_no: number;
  }>
});

const detailVisible = ref(false);
const detail = ref<SurveyDetail>();
const detailTeacher = ref("");
const detailItems = computed(() =>
  (detail.value?.items || []).filter(
    item => !detailTeacher.value || item.teacher_id === detailTeacher.value
  )
);

const teacherLoading = ref(false);
const teacherData =
  ref<Awaited<ReturnType<typeof getMySurveySummary>>["data"]>();

const statusText: Record<string, string> = {
  draft: "草稿",
  published: "进行中",
  closed: "已截止",
  cancelled: "已取消"
};
const statusTagTypes: Record<
  string,
  "success" | "warning" | "info" | "danger"
> = {
  draft: "info",
  published: "success",
  closed: "warning",
  cancelled: "danger"
};
const statusType = (
  status: string
): "success" | "warning" | "info" | "danger" =>
  statusTagTypes[status] || "info";

function currentMonth() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

function tomorrowEnd() {
  const date = new Date();
  date.setDate(date.getDate() + 7);
  date.setHours(23, 59, 0, 0);
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:00`;
}

async function loadList() {
  loading.value = true;
  try {
    const { data } = await getSurveys(
      Object.fromEntries(
        Object.entries(query).filter(([, value]) => value !== "")
      )
    );
    rows.value = data.list;
    total.value = data.total;
  } finally {
    loading.value = false;
  }
}

async function loadTeacherSummary() {
  teacherLoading.value = true;
  try {
    const { data } = await getMySurveySummary();
    teacherData.value = data;
  } finally {
    teacherLoading.value = false;
  }
}

async function openCreate() {
  editingId.value = "";
  Object.assign(form, {
    month_start_date: currentMonth(),
    class_id: "",
    title: "",
    deadline_at: tomorrowEnd(),
    items: []
  });
  formVisible.value = true;
}

async function loadClassItems() {
  if (!form.class_id) {
    form.items = [];
    return;
  }
  formLoading.value = true;
  try {
    const { data } = await getSurveyOfferingItems(form.class_id);
    form.items = data.map((item, index) => ({
      course_id: item.course_id,
      course_name: item.course_name,
      teacher_id: item.teacher_id,
      teacher_name: item.teacher_name || "",
      sort_no: index + 1
    }));
  } finally {
    formLoading.value = false;
  }
}

function addItem() {
  form.items.push({
    course_id: "",
    course_name: "",
    teacher_id: "",
    teacher_name: "",
    sort_no: form.items.length + 1
  });
}

function syncItemLabel(item: any) {
  item.course_name =
    options.value.courses.find(row => row.value === item.course_id)?.label ||
    "";
  item.teacher_name =
    options.value.teachers.find(row => row.value === item.teacher_id)?.label ||
    "";
}

async function editSurvey(row: any) {
  const { data } = await getSurveyDetail(row.id);
  editingId.value = row.id;
  Object.assign(form, {
    month_start_date: data.month,
    class_id: data.class_id,
    title: data.title,
    deadline_at: data.deadline_at_value || "",
    items: data.items.map((item, index) => ({
      course_id: item.course_id,
      course_name: item.course_name || "",
      teacher_id: item.teacher_id,
      teacher_name: item.teacher_name || "",
      sort_no: item.sort_no ?? index + 1
    }))
  });
  formVisible.value = true;
}

async function saveSurvey() {
  if (!form.month_start_date || !form.class_id || !form.deadline_at) {
    ElMessage.warning("请选择调查月份、班级和截止时间");
    return;
  }
  if (
    !form.items.length ||
    form.items.some(item => !item.course_id || !item.teacher_id)
  ) {
    ElMessage.warning("请配置完整的课程和教师");
    return;
  }
  const seenPairs = new Map<string, number>();
  for (const [index, item] of form.items.entries()) {
    const key = `${item.course_id}:${item.teacher_id}`;
    const previousIndex = seenPairs.get(key);
    if (previousIndex !== undefined) {
      await ElMessageBox.alert(
        `第 ${index + 1} 行“${item.course_name} / ${item.teacher_name}”与第 ${previousIndex + 1} 行重复。同一课程和教师只能添加一次，请删除或调整其中一行。`,
        "课程教师重复",
        {
          type: "warning",
          confirmButtonText: "知道了"
        }
      );
      return;
    }
    seenPairs.set(key, index);
  }
  formLoading.value = true;
  try {
    const payload = {
      month_start_date: form.month_start_date,
      class_id: form.class_id,
      title: form.title || undefined,
      deadline_at: form.deadline_at,
      items: form.items.map((item, index) => ({
        course_id: item.course_id,
        teacher_id: item.teacher_id,
        sort_no: index + 1
      }))
    };
    if (editingId.value) await updateSurvey(editingId.value, payload);
    else await createSurvey(payload);
    ElMessage.success("调查草稿已保存");
    formVisible.value = false;
    await loadList();
  } catch (error) {
    await ElMessageBox.alert(
      getHttpErrorMessage(error, "调查草稿保存失败，请稍后重试"),
      "保存失败",
      {
        type: "warning",
        confirmButtonText: "知道了"
      }
    );
  } finally {
    formLoading.value = false;
  }
}

async function openDetail(row: any) {
  const { data } = await getSurveyDetail(row.id);
  detail.value = data;
  detailTeacher.value = "";
  detailVisible.value = true;
}

async function publishRow(row: any) {
  await ElMessageBox.confirm(
    `发布后学生即可填写，且不能再调整课程教师名单。确认发布“${row.title}”？`,
    "发布调查",
    {
      confirmButtonClass: "app-button-success",
      type: "warning"
    }
  );
  await publishSurvey(row.id);
  ElMessage.success("调查已发布");
  await loadList();
}

async function closeRow(row: any) {
  await ElMessageBox.confirm(
    "截止后学生不能再提交，确认立即截止？",
    "截止调查",
    {
      confirmButtonClass: "app-button-warning",
      type: "warning"
    }
  );
  await closeSurvey(row.id);
  ElMessage.success("调查已截止");
  await loadList();
}

async function deleteRow(row: any) {
  try {
    await ElMessageBox.confirm(
      `确认删除草稿“${row.title}”？删除后无法恢复。`,
      "删除调查",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning",
        confirmButtonText: "确认删除",
        cancelButtonText: "取消"
      }
    );
    await deleteSurvey(row.id);
    if (rows.value.length === 1 && query.page > 1) query.page -= 1;
    ElMessage.success("调查草稿已删除");
    await loadList();
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    await ElMessageBox.alert(
      getHttpErrorMessage(error, "调查删除失败，请稍后重试"),
      "删除失败",
      {
        type: "error",
        confirmButtonText: "知道了"
      }
    );
  }
}

async function forceDeleteRow(row: any) {
  try {
    await ElMessageBox.prompt(
      `该调查已有 ${row.submitted_count} 份答卷。强制删除将永久清除调查、答卷、评价结果及相关通知，且无法恢复。请输入调查名称“${row.title}”确认。`,
      "强制删除历史调查",
      {
        confirmButtonClass: "app-button-danger",
        type: "error",
        confirmButtonText: "永久删除",
        cancelButtonText: "取消",
        inputPlaceholder: "请输入完整调查名称",
        inputValidator: value => value === row.title,
        inputErrorMessage: "输入的调查名称不一致"
      }
    );
    await deleteSurvey(row.id, true);
    if (rows.value.length === 1 && query.page > 1) query.page -= 1;
    ElMessage.success("历史调查及关联数据已永久删除");
    await loadList();
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    await ElMessageBox.alert(
      getHttpErrorMessage(error, "历史调查强制删除失败，请稍后重试"),
      "强制删除失败",
      {
        type: "error",
        confirmButtonText: "知道了"
      }
    );
  }
}

async function remindRow(row: any) {
  const { data } = await remindSurvey(row.id);
  ElMessage.success(
    data.recipient_count
      ? `已向 ${data.recipient_count} 名未提交学生发送催办`
      : "暂无已领取但未提交的学生"
  );
  await loadList();
}

async function exportRow(row: any) {
  const blob = await exportSurvey(row.id);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `${row.month}-${row.class_name}-教师满意度调查.xlsx`;
  link.click();
  URL.revokeObjectURL(link.href);
}

onMounted(async () => {
  if (canManage.value) {
    const { data } = await getSurveyOptions();
    options.value = data;
    await loadList();
  } else {
    await loadTeacherSummary();
  }
});
function searchList() {
  query.page = 1;
  return loadList();
}

function resetList() {
  Object.assign(query, {
    keyword: "",
    month_start_date: "",
    class_id: "",
    major_id: "",
    teacher_id: "",
    status_code: ""
  });
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <div class="satisfaction-page list-page list-presentation-container">
    <template v-if="canManage">
      <section class="panel list-section">
        <ReListHeading data-list-key="index-0">
          <template #title>教师满意度调查</template>
        </ReListHeading>
        <section class="list-query-panel">
          <el-form :inline="true" class="filters list-filters">
            <el-form-item label="关键字">
              <el-input
                v-model="query.keyword"
                clearable
                placeholder="请输入调查名称/班级"
                @keyup.enter="searchList"
              />
            </el-form-item>
            <el-form-item label="月份">
              <el-date-picker
                v-model="query.month_start_date"
                type="month"
                value-format="YYYY-MM"
                clearable
              />
            </el-form-item>
            <el-form-item label="班级">
              <el-select v-model="query.class_id" clearable filterable>
                <el-option
                  v-for="item in options.classes"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="专业">
              <el-select v-model="query.major_id" clearable filterable>
                <el-option
                  v-for="item in options.majors"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="教师">
              <el-select v-model="query.teacher_id" clearable filterable>
                <el-option
                  v-for="item in options.teachers"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="状态">
              <el-select v-model="query.status_code" clearable>
                <el-option label="草稿" value="draft" />
                <el-option label="进行中" value="published" />
                <el-option label="已截止" value="closed" />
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

          <ReListTable
            :list-heading="false"
            list-key="index-0"
            :list-refresh="loadList"
            v-loading="loading"
            :data="rows"
            stripe
          >
            <el-table-column prop="month" label="月份" width="100" />
            <el-table-column prop="class_name" label="班级" min-width="180" />
            <el-table-column prop="title" label="调查名称" min-width="240" />
            <el-table-column prop="submitted_count" label="进度" width="160">
              <template #default="{ row }">
                {{ row.submitted_count }}/{{ row.student_count }}（{{
                  row.completion_rate
                }}%）
              </template>
            </el-table-column>
            <el-table-column prop="deadline_at" label="截止时间" width="175" />
            <el-table-column prop="status_label" label="状态" width="95">
              <template #default="{ row }"
                ><el-tag :type="statusType(row.status_code)">{{
                  row.status_label || statusText[row.status_code]
                }}</el-tag></template
              >
            </el-table-column>
            <el-table-column label="操作" fixed="right" min-width="420">
              <template #default="{ row }">
                <el-button data-action="view" link type="primary" @click="openDetail(row)"
                  >结果</el-button
                >
                <el-button
                  data-list-action="edit"
                  v-if="row.status_code === 'draft'"
                  link
                  @click="editSurvey(row)"
                  >编辑</el-button
                >
                <el-button
                  data-action="success"
                  v-if="row.status_code === 'draft'"
                  link
                  type="success"
                  @click="publishRow(row)"
                  >发布</el-button
                >
                <el-button
                  data-list-action="delete"
                  v-if="row.status_code === 'draft'"
                  link
                  type="danger"
                  @click="deleteRow(row)"
                  >删除</el-button
                >
                <el-button
                  data-action="primary"
                  v-if="row.status_code === 'published'"
                  link
                  type="warning"
                  @click="remindRow(row)"
                  >催办</el-button
                >
                <el-button
                  data-action="warning"
                  v-if="row.status_code === 'published'"
                  link
                  type="danger"
                  @click="closeRow(row)"
                  >截止</el-button
                >
                <el-button
                  data-list-action="export"
                  v-if="canExport"
                  link
                  @click="exportRow(row)"
                  >导出调查结果</el-button
                >
                <el-button
                  data-action="danger"
                  v-if="
                    canForceDelete &&
                    ['closed', 'cancelled'].includes(row.status_code)
                  "
                  link
                  type="danger"
                  @click="forceDeleteRow(row)"
                  >强制删除</el-button
                >
              </template>
            </el-table-column>

            <template #list-actions
              ><el-button
                data-list-action="create"
                type="primary"
                @click="openCreate"
                >新建调查</el-button
              ></template
            >

            <template #list-pagination
              ><ReListPagination
                v-model:current-page="query.page"
                v-model:page-size="query.page_size"
                class="pagination"
                :total="total"
                @change="loadList"
            /></template>
          </ReListTable>
        </section>
      </section>
    </template>

    <template v-else>
      <section v-loading="teacherLoading" class="teacher-results">
        <el-empty
          v-if="!teacherData?.list.length"
          description="暂无已截止的满意度调查"
        />
        <article
          v-for="survey in teacherData?.list"
          :key="survey.survey_id"
          class="result-card list-section"
        >
          <ReListTable
            list-key="index-1"
            list-local
            :list-refresh="loadList"
            :data="survey.items"
          >
            <el-table-column prop="course_name" label="课程" min-width="180" />
            <el-table-column prop="total" label="有效评价" width="110" />
            <el-table-column prop="counts" label="非常满意/满意" width="170">
              <template #default="{ row }"
                >{{ row.counts.very_satisfied }} /
                {{ row.counts.satisfied }}</template
              >
            </el-table-column>
            <el-table-column
              prop="counts"
              label="不满意/非常不满意"
              width="190"
            >
              <template #default="{ row }"
                >{{ row.counts.dissatisfied }} /
                {{ row.counts.very_dissatisfied }}</template
              >
            </el-table-column>
            <el-table-column
              prop="satisfaction_rate"
              label="满意率"
              width="120"
            >
              <template #default="{ row }"
                ><strong>{{ row.satisfaction_rate }}%</strong></template
              >
            </el-table-column>

            <template #list-title>{{ survey.title }}</template>
            <template #list-description
              ><header>
                <div>
                  <p>{{ survey.month }} · {{ survey.class_name }}</p>
                </div>
                <el-tag type="warning">已截止</el-tag>
              </header>
              </template
            >
          </ReListTable>
        </article>
      </section>
    </template>

    <el-dialog
      v-model="formVisible"
      :title="editingId ? '编辑调查草稿' : '新建满意度调查'"
      width="900px"
      destroy-on-close
    >
      <el-form v-loading="formLoading" label-width="92px">
        <div class="form-grid">
          <el-form-item label="调查月份" required
            ><el-date-picker
              v-model="form.month_start_date"
              type="month"
              value-format="YYYY-MM"
          /></el-form-item>
          <el-form-item label="调查班级" required>
            <el-select
              v-model="form.class_id"
              filterable
              @change="loadClassItems"
            >
              <el-option
                v-for="item in options.classes"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="截止时间" required
            ><el-date-picker
              v-model="form.deadline_at"
              type="datetime"
              :value-format="PICKER_DATETIME_FORMAT"
          /></el-form-item>
          <el-form-item label="调查名称"
            ><el-input v-model="form.title" placeholder="留空则按班级自动生成"
          /></el-form-item>
        </div>
        <div class="item-title">
          <strong>课程—教师名单</strong
          ><el-button
            data-list-action="create"
            link
            type="primary"
            @click="addItem"
            >添加一行</el-button
          >
        </div>
        <ReListTable
          list-key="index-2"
          :list-controls="false"
          :data="form.items"
          border
          max-height="390"
        >
          <el-table-column label="课程" min-width="220">
            <template #default="{ row }"
              ><el-select
                v-model="row.course_id"
                filterable
                @change="syncItemLabel(row)"
                ><el-option
                  v-for="item in options.courses"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value" /></el-select
            ></template>
          </el-table-column>
          <el-table-column label="教师" min-width="190">
            <template #default="{ row }"
              ><el-select
                v-model="row.teacher_id"
                filterable
                @change="syncItemLabel(row)"
                ><el-option
                  v-for="item in options.teachers"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value" /></el-select
            ></template>
          </el-table-column>
          <el-table-column label="操作" width="80"
            ><template #default="{ $index }"
              ><el-button
                data-list-action="delete"
                link
                type="danger"
                @click="form.items.splice($index, 1)"
                >删除</el-button
              ></template
            ></el-table-column
          >
        </ReListTable>
      </el-form>
      <template #footer
        ><el-button data-action="neutral" @click="formVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="formLoading" @click="saveSurvey"
          >保存草稿</el-button
        ></template
      >
    </el-dialog>

    <el-drawer v-model="detailVisible" title="调查结果" size="82%">
      <template v-if="detail">
        <el-descriptions :column="4" border>
          <el-descriptions-item label="月份">{{
            detail.month
          }}</el-descriptions-item>
          <el-descriptions-item label="班级">{{
            detail.class_name
          }}</el-descriptions-item>
          <el-descriptions-item label="提交进度"
            >{{ detail.submitted_count }}/{{
              detail.student_count
            }}</el-descriptions-item
          >
          <el-descriptions-item label="状态">{{
            detail.status_label
          }}</el-descriptions-item>
        </el-descriptions>
        <div class="detail-filter">
          <el-select v-model="detailTeacher" clearable placeholder="筛选教师"
            ><el-option
              v-for="item in options.teachers"
              :key="item.value"
              :label="item.label"
              :value="item.value"
          /></el-select>
        </div>
        <ReListTable
          list-key="index-3"
          :list-controls="false"
          :data="detailItems"
          border
        >
          <el-table-column prop="course_name" label="课程" min-width="160" />
          <el-table-column prop="teacher_name" label="教师" width="130" />
          <el-table-column prop="counts" label="非常满意" width="100"
            ><template #default="{ row }">{{
              row.counts.very_satisfied
            }}</template></el-table-column
          >
          <el-table-column prop="counts" label="满意" width="90"
            ><template #default="{ row }">{{
              row.counts.satisfied
            }}</template></el-table-column
          >
          <el-table-column prop="counts" label="不满意" width="90"
            ><template #default="{ row }">{{
              row.counts.dissatisfied
            }}</template></el-table-column
          >
          <el-table-column prop="counts" label="非常不满意" width="120"
            ><template #default="{ row }">{{
              row.counts.very_dissatisfied
            }}</template></el-table-column
          >
          <el-table-column prop="satisfaction_rate" label="满意率" width="100"
            ><template #default="{ row }"
              ><strong>{{ row.satisfaction_rate }}%</strong></template
            ></el-table-column
          >
        </ReListTable>
        <h3 class="response-title">答卷明细（调查管理授权人员可查看提交人）</h3>
        <ReListTable
          list-key="index-4"
          :list-controls="false"
          :data="detail.responses"
          stripe
        >
          <el-table-column prop="student_no" label="学号" width="130" />
          <el-table-column prop="student_name" label="学生姓名" width="120" />
          <el-table-column label="提交选择" width="100"
            ><template #default="{ row }"
              ><el-tag>{{
                row.identity_mode_label ||
                (row.identity_mode_code === "anonymous" ? "匿名" : "实名")
              }}</el-tag></template
            ></el-table-column
          >
          <el-table-column prop="submitted_at" label="提交时间" width="180" />
          <el-table-column label="评价内容" min-width="360"
            ><template #default="{ row }"
              ><div
                v-for="answer in row.answers"
                :key="answer.item_id"
                class="answer-line"
              >
                {{ answer.course_name }} / {{ answer.teacher_name }}：{{
                  answer.rating_label
                }}<span v-if="answer.explanation"
                  >（{{ answer.explanation }}）</span
                >
              </div></template
            ></el-table-column
          >
        </ReListTable>
      </template>
    </el-drawer>
  </div>

  </ReListPresentation>
</template>

<style scoped lang="scss">
.satisfaction-page {
  color: var(--el-text-color-primary);
}

.page-heading,
.panel,
.result-card {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 14px;
}

.page-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 22px 24px;
  margin-bottom: 16px;
}

.page-heading h2 {
  margin: 0;
  font-size: 20px;
}

.page-heading p,
.result-card p {
  margin: 7px 0 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.panel {
  padding: 20px;
}

.filters :deep(.el-select),
.filters :deep(.el-input),
.filters :deep(.el-date-editor) {
  width: 170px;
}

.pagination {
  justify-content: flex-end;
  margin-top: 18px;
}

.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 18px;
}

.form-grid :deep(.el-select),
.form-grid :deep(.el-date-editor) {
  width: 100%;
}

.item-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 8px 0 12px;
}

.detail-filter {
  display: flex;
  justify-content: flex-end;
  margin: 18px 0 10px;
}

.detail-filter .el-select {
  width: 220px;
}

.response-title {
  margin: 24px 0 12px;
  font-size: 16px;
}

.answer-line {
  margin: 3px 0;
  line-height: 1.5;
}

.teacher-results {
  min-height: 220px;
}

.result-card {
  padding: 20px;
  margin-bottom: 16px;
}

.result-card header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 14px;
}

@media (width <= 760px) {
  .form-grid {
    grid-template-columns: 1fr;
  }

  .page-heading {
    flex-direction: column;
    gap: 14px;
    align-items: flex-start;
  }
}
</style>
