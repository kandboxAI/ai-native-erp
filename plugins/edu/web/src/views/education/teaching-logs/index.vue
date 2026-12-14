<script setup lang="ts">
import { ref, reactive, onMounted } from "vue";
import { ElMessage } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import { formatDateTime } from "@/utils/datetime";
import {
  teachingLessons,
  teachingLogOptions,
  type TeachingActorOptions,
  teachingLogs,
  teachingLog,
  saveTeachingLog,
  type TeachingLog,
  type TeachingLesson,
} from "@plugins/edu/web/src/api/teachingLog";
defineOptions({ name: "EduTeachingLogs" });
const today = () =>
  new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
const query = reactive({ day: "", keyword: "", page: 1, page_size: 20 });
const rows = ref<TeachingLog[]>([]),
  total = ref(0),
  loading = ref(false),
  error = ref("");
const visible = ref(false),
  saving = ref(false),
  reading = ref(false),
  readonly = ref(false),
  id = ref(""),
  formError = ref("");
const lessons = ref<TeachingLesson[]>([]),
  lessonLoading = ref(false),
  lessonError = ref("");
const record = ref<TeachingLog>(),
  historyVisible = ref(false);
const form = reactive<Record<string, any>>({});
const actorOptions = ref<TeachingActorOptions>({ can_select_teacher: false, teachers: [] });
const actorLoading = ref(false);
const counts: [string, string][] = [
  ["expected_count", "应到人数"],
  ["actual_count", "实到人数"],
  ["leave_count", "请假人数"],
  ["absent_count", "缺勤人数"],
];
const sections: [string, string][] = [
  ["teaching_content", "实际授课内容"],
  ["teaching_situation", "授课情况与完成情况"],
  ["leave_details", "学生请假情况"],
  ["absence_details", "学生缺勤情况"],
  ["classroom_incidents", "课堂异常情况"],
  ["equipment_usage", "设备使用情况"],
];
let listRequest = 0,
  lessonRequest = 0,
  detailRequest = 0;
function reset() {
  ++lessonRequest;
  lessonLoading.value = false;
  actorLoading.value = false;
  actorOptions.value = { can_select_teacher: false, teachers: [] };
  Object.assign(form, {
    lesson_date: today(),
    teacher_id: "",
    lesson_key: "",
    expected_count: 0,
    actual_count: 0,
    leave_count: 0,
    absent_count: 0,
    teaching_content: "",
    teaching_situation: "",
    leave_details: "",
    absence_details: "",
    classroom_incidents: "",
    equipment_usage: "",
    change_reason: "",
    expected_version_no: 1,
  });
  lessons.value = [];
  formError.value = "";
  lessonError.value = "";
  record.value = undefined;
}
async function load() {
  const request = ++listRequest;
  loading.value = true;
  error.value = "";
  try {
    const { data } = await teachingLogs({
      ...query,
      day: query.day || undefined,
    });
    if (request === listRequest) {
      rows.value = data.list;
      total.value = data.total;
    }
  } catch (e) {
    if (request === listRequest) {
      rows.value = [];
      error.value = getHttpErrorMessage(e, "课堂日志加载失败，请重试");
    }
  } finally {
    if (request === listRequest) loading.value = false;
  }
}
async function loadLessons() {
  const request = ++lessonRequest;
  lessons.value = [];
  form.lesson_key = "";
  lessonError.value = "";
  lessonLoading.value = true;
  if (!form.lesson_date || (actorOptions.value.can_select_teacher && !form.teacher_id)) {
    lessonLoading.value = false;
    return;
  }
  try {
    const { data } = await teachingLessons(form.lesson_date, form.teacher_id || undefined);
    if (request === lessonRequest) lessons.value = data.list;
  } catch (e) {
    if (request === lessonRequest)
      lessonError.value = getHttpErrorMessage(e, "课次加载失败，请重试");
  } finally {
    if (request === lessonRequest) lessonLoading.value = false;
  }
}
async function create() {
  const request = ++detailRequest;
  reset();
  reading.value = false;
  historyVisible.value = false;
  id.value = "";
  readonly.value = false;
  visible.value = true;
  actorLoading.value = true;
  try {
    const { data } = await teachingLogOptions();
    if (request !== detailRequest) return;
    actorOptions.value = data;
    await loadLessons();
  } catch (e) {
    if (request === detailRequest) formError.value = getHttpErrorMessage(e, "教师选项加载失败，请关闭后重试");
  } finally {
    if (request === detailRequest) actorLoading.value = false;
  }
}
async function open(row: any, edit = false) {
  const request = ++detailRequest;
  ++lessonRequest;
  reset();
  id.value = row.id;
  readonly.value = !edit;
  visible.value = true;
  reading.value = true;
  try {
    const { data } = await teachingLog(row.id);
    if (request !== detailRequest) return;
    record.value = data;
    Object.assign(form, data, {
      expected_version_no: data.version_no,
      change_reason: "",
    });
    readonly.value = !edit || !data.can_edit;
  } catch (e) {
    if (request === detailRequest)
      formError.value = getHttpErrorMessage(
        e,
        "课堂日志读取失败，请关闭后重试",
      );
  } finally {
    if (request === detailRequest) reading.value = false;
  }
}
async function save() {
  if (saving.value || reading.value || actorLoading.value || readonly.value) return;
  if (!id.value && actorOptions.value.can_select_teacher && !form.teacher_id) {
    formError.value = "请选择教师";
    return;
  }
  if (!id.value && !form.lesson_key) {
    formError.value = "请选择教师已结束的课次";
    return;
  }
  if (!form.teaching_content?.trim() || !form.teaching_situation?.trim()) {
    formError.value = "请填写实际授课内容和授课情况";
    return;
  }
  if (
    form.expected_count !==
    form.actual_count + form.leave_count + form.absent_count
  ) {
    formError.value = "应到人数应等于实到、请假和缺勤人数之和";
    return;
  }
  if (
    (form.leave_count && !form.leave_details.trim()) ||
    (form.absent_count && !form.absence_details.trim())
  ) {
    formError.value = "有请假或缺勤学生时，请填写对应情况说明";
    return;
  }
  if (id.value && !form.change_reason.trim()) {
    formError.value = "修改已保存日志时，请填写修改原因";
    return;
  }
  const content = Object.fromEntries(
    [...counts, ...sections].map(([key]) => [key, form[key]]),
  );
  saving.value = true;
  formError.value = "";
  try {
    await saveTeachingLog(
      {
        ...content,
        ...(id.value
          ? {
              expected_version_no: form.expected_version_no,
              change_reason: form.change_reason,
            }
          : { lesson_date: form.lesson_date, lesson_key: form.lesson_key,
              ...(actorOptions.value.can_select_teacher ? { teacher_id: form.teacher_id } : {}) }),
      },
      id.value || undefined,
    );
    visible.value = false;
    ElMessage.success("课堂教学日志已保存");
    await load();
  } catch (e) {
    formError.value = getHttpErrorMessage(e, "保存失败，请核对提示后重试");
  } finally {
    saving.value = false;
  }
}
function search() {
  query.page = 1;
  void load();
}
onMounted(load);
function searchList() {
  return search();
}

function resetList() {
  query.day = "";
  query.keyword = "";
  return searchList();
}
</script>
<template>
  <ReListPresentation>
  <main class="teaching-page list-page list-presentation-container">
    <section class="list-section">
      <ReListHeading data-list-key="index-0">
        <template #title>课堂教学日志</template>
      </ReListHeading>
      <section class="list-query-panel">
        <el-space wrap class="filters list-filters"
          ><el-date-picker
            v-model="query.day"
            value-format="YYYY-MM-DD"
            placeholder="请选择上课日期"
            clearable
            @change="search"
          /><el-input
            v-model="query.keyword"
            placeholder="请输入课程、班级或教师"
            clearable
            @keyup.enter="searchList"
          /><div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchList"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetList">重置</el-button>
          </div></el-space
        >
        <el-alert v-if="error" :title="error" type="error" :closable="false"
          ><el-button data-action="primary" link @click="load">重新加载</el-button></el-alert
        >
        <ReListTable
          :list-heading="false"
          list-key="index-0"
          :list-refresh="load"
          v-loading="loading"
          :data="rows"
          empty-text="暂无课堂教学日志"
          ><el-table-column
            prop="lesson_date"
            label="上课日期"
            width="120"
          /><el-table-column prop="starts_at" label="上课时间" width="130"
            ><template #default="{ row }"
              >{{ formatDateTime(row.starts_at).slice(11, 16) }}–{{
                formatDateTime(row.ends_at).slice(11, 16)
              }}</template
            ></el-table-column
          ><el-table-column
            prop="class_name"
            label="班级"
            min-width="140"
          /><el-table-column
            prop="course_name"
            label="课程"
            min-width="160"
          /><el-table-column prop="teacher_name" label="记录教师" width="110" />
          <el-table-column
            v-for="[key, label] in counts"
            :key="key"
            :prop="key"
            :label="label"
            width="90"
          />
          <el-table-column prop="updated_at" label="最后记录时间" min-width="170"
            ><template #default="{ row }">{{
              formatDateTime(row.updated_at, "—")
            }}</template></el-table-column
          >
          <el-table-column label="操作" width="160" fixed="right"
            ><template #default="{ row }"
              ><el-button data-action="view" link type="primary" @click="open(row)">查看</el-button
              ><el-button
                data-list-action="edit"
                v-if="row.can_edit"
                link
                type="primary"
                @click="open(row, true)"
                >修改</el-button
              ></template
            ></el-table-column
          >

          <template #list-actions
            ><el-button
              data-action="edit"
              v-if="hasPerms('teaching_log:write')"
              type="primary"
              @click="create"
              >填写课堂日志</el-button
            ></template
          >

          <template #list-pagination
            ><ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              :total="total"
              @current-change="load"
          /></template>
        </ReListTable>
      </section>
    </section>
    <el-drawer
      v-model="visible"
      :title="
        readonly
          ? '查看课堂教学日志'
          : id
            ? '修改课堂教学日志'
            : '填写课堂教学日志'
      "
      size="min(820px, 100vw)"
      :close-on-click-modal="!saving"
      :close-on-press-escape="!saving"
      :show-close="!saving"
    >
      <div v-loading="reading">
        <el-alert
          v-if="formError"
          :title="formError"
          type="error"
          :closable="false"
        />
        <el-form
          label-position="top"
          :disabled="readonly || saving || reading || actorLoading || Boolean(id && !record)"
        >
          <template v-if="!id">
            <el-form-item v-if="actorOptions.can_select_teacher" label="教师" required>
              <el-select v-model="form.teacher_id" filterable clearable class="wide"
                placeholder="请选择需要代录入的教师" @change="loadLessons">
                <el-option v-for="teacher in actorOptions.teachers" :key="teacher.value"
                  :label="teacher.label" :value="teacher.value" />
              </el-select>
            </el-form-item>
            <el-form-item label="上课日期" required
              ><el-date-picker
                v-model="form.lesson_date"
                value-format="YYYY-MM-DD"
                :disabled-date="
                  (day) => day.toLocaleDateString('sv-SE') > today()
                "
                @change="loadLessons"
            /></el-form-item>
            <el-alert
              v-if="lessonError"
              :title="lessonError"
              type="error"
              :closable="false"
              ><el-button data-action="primary" link @click="loadLessons"
                >重新加载课次</el-button
              ></el-alert
            >
            <el-form-item :label="actorOptions.can_select_teacher ? '所选教师已结束的课次' : '本人已结束的课次'" required
              ><el-select
                v-model="form.lesson_key"
                :loading="lessonLoading"
                :disabled="lessonLoading || (actorOptions.can_select_teacher && !form.teacher_id)"
                placeholder="请选择具体课次"
                no-data-text="当天没有已结束课次，可选择其他日期"
                class="wide"
                ><el-option
                  v-for="lesson in lessons"
                  :key="lesson.lesson_key"
                  :value="lesson.lesson_key"
                  :label="lesson.label" /></el-select></el-form-item
          ></template>
          <el-alert
            v-else-if="record"
            type="info"
            :closable="false"
            :title="`${record.lesson_date} · ${record.class_name} · ${record.course_name}`"
            :description="`${formatDateTime(record.starts_at)} 至 ${formatDateTime(record.ends_at)} · 第${record.version_no}版记录`"
          />
          <div class="counts">
            <el-form-item
              v-for="[key, label] in counts"
              :key="key"
              :label="label"
              required
              ><el-input-number
                v-model="form[key]"
                :min="0"
                :max="10000"
                :precision="0"
            /></el-form-item>
          </div>
          <p class="help">
            应到 = 实到 + 请假 +
            缺勤。迟到但到课的学生计入实到，具体情况可写在课堂异常中。
          </p>
          <el-form-item
            v-for="[key, label] in sections"
            :key="key"
            :label="label"
            :required="['teaching_content', 'teaching_situation'].includes(key)"
            ><el-input
              v-model="form[key]"
              type="textarea"
              :rows="3"
              :maxlength="key.startsWith('teaching_') ? 5000 : 4000"
              show-word-limit
              :placeholder="
                ['teaching_content', 'teaching_situation'].includes(key)
                  ? '请填写本课次实际情况'
                  : '没有相关情况可留空'
              "
          /></el-form-item>
          <el-form-item v-if="id && !readonly" label="修改原因" required
            ><el-input
              v-model="form.change_reason"
              type="textarea"
              maxlength="2000"
              placeholder="说明本次修改内容及原因，原记录会保留"
          /></el-form-item>
        </el-form>
      </div>
      <template #footer
        ><el-button data-action="view" v-if="record" @click="historyVisible = true"
          >查看修改历史</el-button
        ><el-button data-action="neutral" :disabled="saving" @click="visible = false">关闭</el-button
        ><el-button
          data-action="primary"
          v-if="!readonly"
          type="primary"
          :loading="saving"
          :disabled="reading || Boolean(id && !record)"
          @click="save"
          >保存日志</el-button
        ></template
      >
    </el-drawer>
    <el-drawer
      v-model="historyVisible"
      title="课堂日志修改历史"
      size="min(780px,100vw)"
      ><el-collapse
        ><el-collapse-item
          v-for="revision in record?.history || []"
          :key="revision.revision_no"
          :title="`第${revision.revision_no}版 · ${formatDateTime(revision.created_at)}`"
          ><p>修改原因：{{ revision.change_reason || "首次录入" }}</p>
          <p
            v-for="[key, label] in [...counts, ...sections]"
            :key="key"
            class="history-line"
          >
            <b>{{ label }}：</b
            >{{
              revision[key] || (typeof revision[key] === "number" ? 0 : "无")
            }}
          </p></el-collapse-item
        ></el-collapse
      ></el-drawer
    >
  </main>

  </ReListPresentation>
</template>
<style scoped>
.teaching-page {
  padding: 20px;
}
header {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: center;
  margin-bottom: 20px;
}
header p,
.help {
  color: var(--el-text-color-secondary);
  line-height: 1.7;
}
.filters {
  margin-bottom: 18px;
}
.counts {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  margin-top: 18px;
}
.wide {
  width: 100%;
}
.history-line {
  white-space: pre-wrap;
  line-height: 1.8;
}
.el-pagination {
  margin-top: 18px;
}
@media (max-width: 700px) {
  header {
    align-items: flex-start;
    flex-direction: column;
  }
  .teaching-page {
    padding: 10px;
  }
}
</style>
