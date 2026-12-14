<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessageBox, type FormInstance, type UploadUserFile } from "element-plus";
import dayjs from "dayjs";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { PureTableBar } from "@/components/RePureTableBar";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { toUploadFiles, uploadSelectedFiles } from "@/api/systemFile";
import {
  deleteLeagueRecord, getLeagueRecord, getLeagueRecords, getLeagueRecordStudents, saveLeagueRecord,
  type LeagueRecordPayload, type LeagueWorkRecord
} from "@plugins/edu/web/src/api/eduLeagueRecord";

defineOptions({ name: "StuLeagueRecord" });
const types = [{ value: "league_lesson", label: "团课学习" }, { value: "league_activity", label: "团组织活动" }];
const typeLabel = (value: string) => types.find(item => item.value === value)?.label || value;
const canManage = computed(() => hasPerms("student_league_record:manage"));
const query = reactive({ keyword: "", record_type_code: "", page: 1, page_size: 20 });
const dates = ref<string[]>([]);
const rows = ref<LeagueWorkRecord[]>([]);
const total = ref(0);
const loading = ref(false);
let listRequest = 0;
const columns: TableColumnList = [
  { prop: "record_date", label: "日期", width: 120 },
  { prop: "record_type_code", label: "类型", width: 120, slot: "type" },
  { prop: "title", label: "标题", minWidth: 220, showOverflowTooltip: true },
  { prop: "location", label: "地点", minWidth: 140, showOverflowTooltip: true },
  { prop: "participant_count", label: "参与学生", width: 100 },
  { prop: "recorder_name", label: "记录人", width: 110 },
  { label: "操作", fixed: "right", width: 185, slot: "operation" }
];
async function load() {
  const request = ++listRequest;
  loading.value = true;
  try {
    const { data } = await getLeagueRecords({ ...query, record_type_code: query.record_type_code || undefined,
      date_from: dates.value?.[0], date_to: dates.value?.[1] });
    if (request !== listRequest) return;
    rows.value = data.items;
    total.value = data.total;
    if (!rows.value.length && total.value && query.page > 1) {
      query.page = Math.ceil(total.value / query.page_size);
      await load();
    }
  } catch (error) {
    if (request === listRequest) message(getHttpErrorMessage(error, "记录加载失败"), { type: "error" });
  } finally {
    if (request === listRequest) loading.value = false;
  }
}
function search() { query.page = 1; void load(); }
function reset() { query.keyword = ""; query.record_type_code = ""; dates.value = []; search(); }

const detailVisible = ref(false);
const detailLoading = ref(false);
const detail = ref<LeagueWorkRecord | null>(null);
let detailRequest = 0;
async function showDetail(row: LeagueWorkRecord) {
  const request = ++detailRequest;
  detail.value = null;
  detailVisible.value = true;
  detailLoading.value = true;
  try {
    const { data } = await getLeagueRecord(row.id);
    if (request === detailRequest) detail.value = data;
  } catch (error) {
    if (request === detailRequest) message(getHttpErrorMessage(error, "详情加载失败"), { type: "error" });
  } finally {
    if (request === detailRequest) detailLoading.value = false;
  }
}
const editorVisible = ref(false);
const editorLoading = ref(false);
const saving = ref(false);
const editId = ref("");
const editOrg = ref<string>();
const formRef = ref<FormInstance>();
const blank = (): LeagueRecordPayload => ({ record_type_code: "league_lesson", title: "",
  record_date: dayjs().format("YYYY-MM-DD"), location: "", content: "", student_ids: [], photo_ids: [], attachment_ids: [] });
const form = reactive<LeagueRecordPayload>(blank());
const photos = ref<UploadUserFile[]>([]);
const attachments = ref<UploadUserFile[]>([]);
const studentOptions = ref<{ id: string; label: string }[]>([]);
const selectedLabels = ref<{ id: string; label: string }[]>([]);
const studentsLoading = ref(false);
let studentRequest = 0;
const rules = {
  title: [{ required: true, whitespace: true, message: "请填写标题", trigger: "blur" }],
  record_date: [{ required: true, message: "请选择日期", trigger: "change" }],
  record_type_code: [{ required: true, message: "请选择类型", trigger: "change" }]
};
async function searchStudents(keyword = "") {
  const request = ++studentRequest;
  studentsLoading.value = true;
  try {
    const { data } = await getLeagueRecordStudents(keyword, editOrg.value);
    if (request === studentRequest) {
      const options = new Map([...selectedLabels.value, ...studentOptions.value.filter(item => form.student_ids.includes(item.id)), ...data.items]
        .map(item => [item.id, item]));
      studentOptions.value = [...options.values()];
    }
  } catch (error) {
    if (request === studentRequest) message(getHttpErrorMessage(error, "学生选项加载失败"), { type: "error" });
  } finally {
    if (request === studentRequest) studentsLoading.value = false;
  }
}
async function openEditor(row?: LeagueWorkRecord) {
  if (editorLoading.value) return;
  ++studentRequest;
  Object.assign(form, blank());
  formRef.value?.clearValidate();
  photos.value = []; attachments.value = []; studentOptions.value = []; selectedLabels.value = [];
  editId.value = row?.id || "";
  editOrg.value = row?.org_id;
  editorVisible.value = true;
  editorLoading.value = true;
  try {
    if (row) {
      const { data } = await getLeagueRecord(row.id);
      if (!data.can_manage) throw new Error("无权修改这条记录");
      Object.assign(form, { record_type_code: data.record_type_code, title: data.title, record_date: data.record_date,
        location: data.location, content: data.content, student_ids: (data.students || []).map(item => item.id) });
      photos.value = toUploadFiles(data.photos);
      attachments.value = toUploadFiles(data.attachments);
      selectedLabels.value = (data.students || []).map(item => ({ id: item.id, label: item.student_name }));
      studentOptions.value = [...selectedLabels.value];
    }
    await searchStudents();
  } catch (error) {
    editorVisible.value = false;
    message(getHttpErrorMessage(error, "记录加载失败"), { type: "error" });
  } finally { editorLoading.value = false; }
}
async function save() {
  if (saving.value || editorLoading.value || !await formRef.value?.validate().catch(() => false)) return;
  saving.value = true;
  try {
    const photoIds = await uploadSelectedFiles(photos.value, "edu_league_record_photo");
    photos.value.forEach((file, index) => { file.response = { id: photoIds[index] }; });
    const documentIds = await uploadSelectedFiles(attachments.value, "edu_league_record_document", {
      maxBytes: 20 * 1024 * 1024,
      types: ["application/pdf", "application/msword", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-powerpoint", "application/vnd.openxmlformats-officedocument.presentationml.presentation"]
    });
    attachments.value.forEach((file, index) => { file.response = { id: documentIds[index] }; });
    await saveLeagueRecord({ ...form, photo_ids: photoIds, attachment_ids: documentIds }, editId.value || undefined);
    editorVisible.value = false;
    message("记录已保存", { type: "success" });
    await load();
  } catch (error) { message(getHttpErrorMessage(error, "保存失败"), { type: "error" }); }
  finally { saving.value = false; }
}
async function remove(row: LeagueWorkRecord) {
  try { await ElMessageBox.confirm(`确认删除「${row.title}」？`, "删除记录", { type: "warning" }); }
  catch { return; }
  try { await deleteLeagueRecord(row.id); message("记录已删除", { type: "success" }); await load(); }
  catch (error) { message(getHttpErrorMessage(error, "删除失败"), { type: "error" }); }
}
const exceed = () => message("已达到文件数量上限", { type: "warning" });
onMounted(load);
</script>

<template>
  <ReListPresentation>
    <div class="list-page list-presentation-container">
      <PureTableBar title="团委工作记录" :columns="columns" table-key="league-work-record" @refresh="load">
        <template #buttons><ActionButton v-if="canManage" intent="create" @click="openEditor()">新增记录</ActionButton></template>
        <template #default="{ size, dynamicColumns }">
          <el-form inline :model="query" class="erp-query-form list-filters" @submit.prevent="search">
            <el-form-item label="关键词"><el-input v-model="query.keyword" clearable placeholder="标题 / 记录人" class="w-50!" /></el-form-item>
            <el-form-item label="类型"><el-select v-model="query.record_type_code" clearable placeholder="全部类型" class="w-40!"><el-option v-for="item in types" :key="item.value" v-bind="item" /></el-select></el-form-item>
            <el-form-item label="日期"><el-date-picker v-model="dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" /></el-form-item>
            <el-form-item><el-button data-list-query="search" type="primary" native-type="submit" :loading="loading">查询</el-button><el-button data-list-query="reset" :disabled="loading" @click="reset">重置</el-button></el-form-item>
          </el-form>
          <div class="erp-list-panel">
            <ReListTable
              engine="pure"
              list-key="league-work-record"
              :list-heading="false"
              :list-refresh="load"
              :data="rows"
              :columns="dynamicColumns"
              :size="size"
              :loading="loading"
              row-key="id"
              align-whole="center"
              show-overflow-tooltip
              :header-cell-style="{ background: 'var(--el-fill-color-light)', color: 'var(--el-text-color-primary)' }"
            >
              <template #type="{ row }"><el-tag :type="row.record_type_code === 'league_lesson' ? 'primary' : 'success'" effect="plain">{{ typeLabel(row.record_type_code) }}</el-tag></template>
              <template #operation="{ row }">
                <el-button link type="primary" @click="showDetail(row)">详情</el-button>
                <el-button v-if="canManage && row.can_manage" link type="primary" @click="openEditor(row)">编辑</el-button>
                <el-button v-if="canManage && row.can_manage" link type="danger" @click="remove(row)">删除</el-button>
              </template>
            </ReListTable>
            <ListPagination v-model:current-page="query.page" v-model:page-size="query.page_size" :total="total" :disabled="loading" @current-change="load" @size-change="search" />
          </div>
        </template>
      </PureTableBar>
      <el-dialog v-model="editorVisible" :title="editId ? '编辑团委工作记录' : '新增团委工作记录'" width="min(800px, 94vw)" :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" :before-close="done => { if (!saving) done(); }">
        <el-form ref="formRef" v-loading="editorLoading" class="record-editor" :model="form" :rules="rules" label-position="top" :disabled="saving || editorLoading">
          <div class="form-grid"><el-form-item label="类型" prop="record_type_code"><el-select v-model="form.record_type_code"><el-option v-for="item in types" :key="item.value" v-bind="item" /></el-select></el-form-item><el-form-item label="日期" prop="record_date"><el-date-picker v-model="form.record_date" type="date" value-format="YYYY-MM-DD" /></el-form-item></div>
          <el-form-item label="标题" prop="title"><el-input v-model="form.title" maxlength="200" show-word-limit /></el-form-item>
          <el-form-item label="地点"><el-input v-model="form.location" maxlength="200" placeholder="选填" /></el-form-item>
          <el-form-item label="参与学生"><el-select v-model="form.student_ids" multiple filterable remote reserve-keyword :remote-method="searchStudents" :loading="studentsLoading" collapse-tags collapse-tags-tooltip :max-collapse-tags="5" placeholder="输入姓名或学号搜索，可多选"><el-option v-for="student in studentOptions" :key="student.id" :value="student.id" :label="student.label" /></el-select></el-form-item>
          <el-form-item label="内容记录"><el-input v-model="form.content" type="textarea" :rows="6" maxlength="20000" show-word-limit placeholder="填写学习内容、活动情况等" /></el-form-item>
          <el-form-item label="现场照片"><el-upload v-model:file-list="photos" :auto-upload="false" accept="image/jpeg,image/png,image/webp" multiple :limit="9" list-type="picture" :on-exceed="exceed"><ActionButton intent="upload">选择照片</ActionButton><template #tip><div class="el-upload__tip">最多9张，支持JPG、PNG、WebP，每张不超过 10 MB。</div></template></el-upload></el-form-item>
          <el-form-item label="相关附件"><el-upload v-model:file-list="attachments" :auto-upload="false" accept=".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx" multiple :limit="10" :on-exceed="exceed"><ActionButton intent="upload">选择附件</ActionButton><template #tip><div class="el-upload__tip">最多10份，支持PDF、Word、Excel、PPT，每份不超过20MB。</div></template></el-upload></el-form-item>
        </el-form>
        <template #footer><div class="erp-form-actions"><el-button :disabled="saving" @click="editorVisible = false">取消</el-button><el-button type="primary" :loading="saving" :disabled="editorLoading" @click="save">保存</el-button></div></template>
      </el-dialog>
      <el-dialog v-model="detailVisible" title="团委工作记录" width="min(900px, 94vw)">
        <div v-loading="detailLoading" class="record-detail">
          <template v-if="detail">
            <h2>{{ detail.title }}</h2>
            <el-descriptions :column="2" border><el-descriptions-item label="类型">{{ typeLabel(detail.record_type_code) }}</el-descriptions-item><el-descriptions-item label="日期">{{ detail.record_date }}</el-descriptions-item><el-descriptions-item label="地点" :span="2">{{ detail.location || '—' }}</el-descriptions-item><el-descriptions-item label="记录人">{{ detail.recorder_name }}</el-descriptions-item><el-descriptions-item label="记录时间">{{ dayjs(detail.created_at).format('YYYY-MM-DD HH:mm') }}</el-descriptions-item></el-descriptions>
            <section><h3>参与学生（{{ detail.students?.length || 0 }}人）</h3><div class="student-tags"><el-tag v-for="student in detail.students" :key="student.id">{{ student.student_name }}</el-tag><span v-if="!detail.students?.length">未登记</span></div></section>
            <section><h3>内容记录</h3><p class="record-content">{{ detail.content || '暂无内容' }}</p></section>
            <section><h3>现场照片</h3><div class="photo-grid"><el-image v-for="(photo, index) in detail.photos" :key="photo.id" :src="photo.url" fit="cover" :preview-src-list="detail.photos?.map(item => item.url)" :initial-index="index" preview-teleported /></div><el-empty v-if="!detail.photos?.length" description="暂无照片" :image-size="50" /></section>
            <section><h3>相关附件</h3><div v-for="file in detail.attachments" :key="file.id" class="attachment-item"><a :href="file.url" target="_blank" rel="noopener noreferrer">{{ file.file_name || file.name }}</a></div><span v-if="!detail.attachments?.length">暂无附件</span></section>
          </template>
          <el-empty v-else-if="!detailLoading" description="未能加载记录" />
        </div>
        <template #footer><div class="erp-form-actions"><el-button @click="detailVisible = false">关闭</el-button></div></template>
      </el-dialog>
    </div>
  </ReListPresentation>
</template>

<style scoped>
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
.record-editor :deep(.el-date-editor), .record-editor :deep(.el-select) { width: 100%; }
.record-detail { min-height: 140px; }
.record-detail h2 { margin: 0 0 20px; font-size: 20px; }
.record-detail section { margin-top: 24px; }
.record-detail h3 { margin: 0 0 12px; font-size: 15px; }
.student-tags { display: flex; flex-wrap: wrap; gap: 8px; }
.record-content { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.8; }
.photo-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 12px; }
.photo-grid .el-image { width: 100%; height: 150px; border-radius: 8px; }
.attachment-item { padding: 8px 0; overflow-wrap: anywhere; }
@media (max-width: 600px) { .form-grid { grid-template-columns: 1fr; gap: 0; } }
</style>
