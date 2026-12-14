<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import type {
  FormInstance,
  FormRules,
  UploadProps,
  UploadUserFile
} from "element-plus";
import {
  addStudentWorkAttachments,
  createStudentWork,
  deleteStudentWork,
  fetchStudentWorkCover,
  getStudentWorkOptions,
  listStudentWorks,
  publishStudentWork,
  removeStudentWorkAttachment,
  scoreStudentWork,
  updateStudentWork,
  type StudentWorkItem,
  type StudentWorkOptions,
  type StudentWorkStatus
} from "@plugins/edu/web/src/api/eduStudentWorks";
import { getHttpErrorMessage } from "@/utils/http";

const statusMeta: Record<
  StudentWorkStatus,
  { label: string; type: "warning" | "primary" | "success" }
> = {
  pending: { label: "待评分", type: "warning" },
  scored: { label: "已评分", type: "primary" },
  published: { label: "已发布", type: "success" }
};

const emptyOptions: StudentWorkOptions = {
  students: [],
  teachers: [],
  classes: [],
  currentTeacherId: "",
  canManage: false,
  canPublish: false
};

const options = ref<StudentWorkOptions>({ ...emptyOptions });
const records = ref<StudentWorkItem[]>([]);
const loading = ref(false);
const submitting = ref(false);
const pagination = reactive({ page: 1, pageSize: 20, total: 0 });
const filters = reactive({ keyword: "", classId: "", status: "" });

const formDialogVisible = ref(false);
const scoreDialogVisible = ref(false);
const previewDialogVisible = ref(false);
const editing = ref(false);
const formRef = ref<FormInstance>();
const editingId = ref("");
const workForm = reactive({
  title: "",
  studentId: "",
  className: "",
  major: "",
  instructorId: "",
  description: ""
});
const coverFile = ref<File | null>(null);
const coverPreview = ref("");
const coverFiles = ref<UploadUserFile[]>([]);
const materialFiles = ref<UploadUserFile[]>([]);
const existingMaterials = ref<StudentWorkItem["materials"]>([]);
const removedAttachmentIds = ref<string[]>([]);
const previewWork = ref<StudentWorkItem | null>(null);
const scoreForm = reactive({ id: "", title: "", score: 90, comment: "" });

const coverUrls = reactive<Record<string, string>>({});

const formRules: FormRules = {
  title: [{ required: true, message: "请输入作品名称", trigger: "blur" }],
  studentId: [{ required: true, message: "请选择学生", trigger: "change" }],
  instructorId: [
    { required: true, message: "请选择指导教师", trigger: "change" }
  ],
  description: [{ required: true, message: "请输入作品说明", trigger: "blur" }]
};

const statusOptions = [
  { label: "待评分", value: "pending" },
  { label: "已评分", value: "scored" },
  { label: "已发布", value: "published" }
];

function revokeCover(id: string) {
  const url = coverUrls[id];
  if (url) {
    URL.revokeObjectURL(url);
    delete coverUrls[id];
  }
}

async function ensureCover(row: StudentWorkItem) {
  if (!row.coverUrl || coverUrls[row.id]) return;
  try {
    const blob = await fetchStudentWorkCover(row.id);
    coverUrls[row.id] = URL.createObjectURL(blob);
  } catch {
    coverUrls[row.id] = "";
  }
}

async function loadList() {
  loading.value = true;
  try {
    const res = await listStudentWorks({
      page: pagination.page,
      page_size: pagination.pageSize,
      keyword: filters.keyword.trim() || undefined,
      class_id: filters.classId || undefined,
      status: filters.status || undefined
    });
    records.value = res.data.list;
    pagination.total = res.data.total;
    records.value.forEach(row => {
      void ensureCover(row);
    });
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "学生作品加载失败"));
  } finally {
    loading.value = false;
  }
}

async function loadOptions() {
  try {
    const res = await getStudentWorkOptions();
    options.value = res.data;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "选项加载失败"));
  }
}

function resetFilters() {
  filters.keyword = "";
  filters.classId = "";
  filters.status = "";
  pagination.page = 1;
  void loadList();
}

function handleSearch() {
  pagination.page = 1;
  void loadList();
}

function handlePageChange(page: number) {
  pagination.page = page;
  void loadList();
}

function handleSizeChange(size: number) {
  pagination.pageSize = size;
  pagination.page = 1;
  void loadList();
}

// ───────── 表单 ─────────
function resetForm() {
  editingId.value = "";
  coverFile.value = null;
  coverPreview.value = "";
  coverFiles.value = [];
  materialFiles.value = [];
  existingMaterials.value = [];
  removedAttachmentIds.value = [];
  Object.assign(workForm, {
    title: "",
    studentId: "",
    className: "",
    major: "",
    instructorId: options.value.currentTeacherId || "",
    description: ""
  });
  formRef.value?.clearValidate();
}

function openCreate() {
  editing.value = false;
  resetForm();
  formDialogVisible.value = true;
}

function openEdit(source: unknown) {
  const row = source as StudentWorkItem;
  editing.value = true;
  resetForm();
  editingId.value = row.id;
  Object.assign(workForm, {
    title: row.title,
    studentId: row.studentId,
    className: row.className,
    major: row.major,
    instructorId: row.instructorId,
    description: row.description
  });
  existingMaterials.value = row.materials.map(item => ({ ...item }));
  const current = coverUrls[row.id];
  coverPreview.value = current || "";
  if (current) {
    coverFiles.value = [{ name: row.coverName || "作品封面", url: current }];
  }
  formDialogVisible.value = true;
}

function onStudentChange(studentId: string) {
  const student = options.value.students.find(item => item.id === studentId);
  if (!student) return;
  workForm.className = student.className;
  workForm.major = student.major;
}

function handleCoverChange(file: UploadUserFile, files: UploadUserFile[]) {
  if (!file.raw) return;
  if (!file.raw.type.startsWith("image/")) {
    coverFiles.value = files.filter(item => item.uid !== file.uid);
    ElMessage.warning("作品图片仅支持图片文件");
    return;
  }
  if (file.raw.size > 5 * 1024 * 1024) {
    coverFiles.value = files.filter(item => item.uid !== file.uid);
    ElMessage.warning("单张作品图片不能超过 5 MB");
    return;
  }
  coverFile.value = file.raw;
  coverPreview.value = URL.createObjectURL(file.raw);
  formRef.value?.clearValidate("cover");
}

function handleCoverRemove() {
  coverFile.value = null;
  coverPreview.value = "";
}

function sampleCoverFile(title: string) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="640" viewBox="0 0 960 640">
    <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#1769e0"/><stop offset="1" stop-color="#6b8df1"/>
    </linearGradient></defs>
    <rect width="960" height="640" rx="36" fill="url(#g)"/>
    <text x="76" y="340" fill="#ffffff" font-size="52" font-weight="700" font-family="sans-serif">${title || "学生作品"}</text>
    <text x="78" y="396" fill="#ffffff" fill-opacity=".82" font-size="25" font-family="sans-serif">作品封面预览</text>
  </svg>`;
  return new File([svg], "示例作品封面.svg", { type: "image/svg+xml" });
}

function useSampleCover() {
  const file = sampleCoverFile(workForm.title);
  coverFile.value = file;
  if (coverPreview.value) URL.revokeObjectURL(coverPreview.value);
  coverPreview.value = URL.createObjectURL(file);
  coverFiles.value = [{ name: file.name, url: coverPreview.value }];
  formRef.value?.clearValidate("cover");
}

const handleMaterialChange: UploadProps["onChange"] = (_file, files) => {
  materialFiles.value = files;
};

const handleMaterialRemove: UploadProps["onRemove"] = (_file, files) => {
  materialFiles.value = files;
};

function dropExistingMaterial(id: string) {
  existingMaterials.value = existingMaterials.value.filter(
    item => item.id !== id
  );
  removedAttachmentIds.value = [...removedAttachmentIds.value, id];
}

async function saveWork() {
  const valid = await formRef.value?.validate().catch(() => false);
  if (!valid) return;
  if (!editing.value && !coverFile.value) {
    ElMessage.warning("请上传作品图片");
    return;
  }
  const payload = new FormData();
  payload.append("title", workForm.title.trim());
  payload.append("student_id", workForm.studentId);
  payload.append("instructor_id", workForm.instructorId);
  payload.append("description", workForm.description.trim());
  if (coverFile.value) payload.append("cover", coverFile.value);
  materialFiles.value.forEach(item => {
    if (item.raw) payload.append("materials", item.raw);
  });

  submitting.value = true;
  try {
    if (editing.value) {
      await updateStudentWork(editingId.value, payload);
      if (removedAttachmentIds.value.length) {
        for (const attachmentId of removedAttachmentIds.value) {
          await removeStudentWorkAttachment(editingId.value, attachmentId);
        }
      }
      ElMessage.success("作品信息已更新");
    } else {
      await createStudentWork(payload);
      ElMessage.success("作品已保存，等待评分");
    }
    formDialogVisible.value = false;
    await loadList();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "保存失败"));
  } finally {
    submitting.value = false;
  }
}

// ───────── 评分 / 发布 ─────────
function openScore(source: unknown) {
  const row = source as StudentWorkItem;
  scoreForm.id = row.id;
  scoreForm.title = row.title;
  scoreForm.score = row.score ?? 90;
  scoreForm.comment = row.comment;
  scoreDialogVisible.value = true;
}

async function submitScore() {
  if (scoreForm.score < 0 || scoreForm.score > 100) {
    ElMessage.warning("评分应在 0～100 分之间");
    return;
  }
  if (!scoreForm.comment.trim()) {
    ElMessage.warning("请输入教师评语");
    return;
  }
  submitting.value = true;
  try {
    await scoreStudentWork(scoreForm.id, {
      score: scoreForm.score,
      comment: scoreForm.comment.trim()
    });
    scoreDialogVisible.value = false;
    ElMessage.success("评分已写入作品记录");
    await loadList();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "评分失败"));
  } finally {
    submitting.value = false;
  }
}

async function publishWork(source: unknown) {
  const row = source as StudentWorkItem;
  if (row.score === null) {
    ElMessage.warning("请先完成作品评分");
    return;
  }
  const confirmed = await ElMessageBox.confirm(
    `发布后，家长可在手机端查看“${row.title}”。确认发布吗？`,
    "发布作品",
    {
      confirmButtonClass: "app-button-success",
      type: "warning",
      confirmButtonText: "确认发布",
      cancelButtonText: "取消"
    }
  )
    .then(() => true)
    .catch(() => false);
  if (!confirmed) return;
  try {
    await publishStudentWork(row.id);
    ElMessage.success("作品已发布，家长端可查看");
    await loadList();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "发布失败"));
  }
}

async function removeWork(source: unknown) {
  const row = source as StudentWorkItem;
  const confirmed = await ElMessageBox.confirm(
    `确认删除作品“${row.title}”吗？`,
    "删除作品",
    {
      confirmButtonClass: "app-button-danger",
      type: "warning",
      confirmButtonText: "删除",
      cancelButtonText: "取消"
    }
  )
    .then(() => true)
    .catch(() => false);
  if (!confirmed) return;
  try {
    await deleteStudentWork(row.id);
    revokeCover(row.id);
    ElMessage.success("作品已删除");
    await loadList();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "删除失败"));
  }
}

async function openParentPreview(source: unknown) {
  const row = source as StudentWorkItem;
  if (row.status !== "published") {
    ElMessage.warning("仅已发布作品可进行家长预览");
    return;
  }
  previewWork.value = row;
  await ensureCover(row);
  previewDialogVisible.value = true;
}

function coverOf(source: unknown) {
  const row = source as StudentWorkItem;
  return coverUrls[row.id] || "";
}

function attachmentCount(source: unknown) {
  const row = source as StudentWorkItem;
  return row.materials.length;
}

const classOptions = computed(() => options.value.classes);

onMounted(async () => {
  await loadOptions();
  await loadList();
});

onBeforeUnmount(() => {
  Object.values(coverUrls).forEach(url => {
    if (url) URL.revokeObjectURL(url);
  });
});
</script>

<template>
  <ReListPresentation>
  <div class="student-works-page list-page list-presentation-container">
    <section class="list-section">
      <ReListHeading data-list-key="index-0" />
      <section class="list-query-panel">
        <el-form :model="filters" inline class="filter-form list-filters">
          <el-form-item label="关键词">
            <el-input
              v-model="filters.keyword"
              clearable
              placeholder="请输入作品、学生或教师"
              style="width: 220px"
              @keyup.enter="handleSearch"
            />
          </el-form-item>
          <el-form-item label="班级">
            <el-select
              v-model="filters.classId"
              clearable
              placeholder="请选择班级"
              style="width: 220px"
            >
              <el-option
                v-for="item in classOptions"
                :key="item.id"
                :label="item.name"
                :value="item.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="状态">
            <el-select
              v-model="filters.status"
              clearable
              placeholder="请选择状态"
              style="width: 150px"
            >
              <el-option
                v-for="item in statusOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button
              data-list-query="search"
              type="primary"
              @click="handleSearch"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetFilters"
              >重置</el-button
            >
          </el-form-item>
        </el-form>

        <ReListTable
          :list-heading="false"
          empty-text="暂无符合条件的作品"
          list-key="index-0"
          :list-refresh="loadList"
          v-loading="loading"
          :data="records"
          border
          row-key="id"
          class="works-table"
        >
          <el-table-column label="作品图片" width="104" align="center">
            <template #default="{ row }">
              <el-image
                v-if="coverOf(row)"
                class="work-thumb"
                :src="coverOf(row)"
                :preview-src-list="[coverOf(row)]"
                preview-teleported
                fit="cover"
              />
              <span v-else class="muted-text">无封面</span>
            </template>
          </el-table-column>
          <el-table-column
            prop="title"
            label="作品名称"
            min-width="190"
            show-overflow-tooltip />
          <el-table-column prop="studentName" label="学生姓名" width="100" />
          <el-table-column
            prop="className"
            label="班级"
            min-width="190"
            show-overflow-tooltip />
          <el-table-column prop="major" label="专业" width="130" />
          <el-table-column prop="instructor" label="指导教师" width="100" />
          <el-table-column prop="uploadedAt" label="上传时间" width="170" />
          <el-table-column
            prop="score"
            label="作品评分"
            width="100"
            align="center"
          >
            <template #default="{ row }">
              <span v-if="row.score !== null" class="score-text"
                >{{ row.score }} 分</span
              >
              <span v-else class="muted-text">未评分</span>
            </template>
          </el-table-column>
          <el-table-column
            prop="status"
            label="发布状态"
            width="100"
            align="center"
          >
            <template #default="{ row }">
              <el-tag :type="statusMeta[row.status].type" effect="light">
                {{ statusMeta[row.status].label }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="作品资料" width="118" align="center">
            <template #default="{ row }">
              <div v-if="attachmentCount(row)" class="cloud-cell">
                <span>{{ attachmentCount(row) }} 个附件</span>
                <small>云端已存储</small>
              </div>
              <span v-else class="muted-text">暂无资料</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" fixed="right" width="300" align="center">
            <template #default="{ row }">
              <el-button
                data-list-action="edit"
                v-if="options.canManage"
                link
                type="primary"
                @click="openEdit(row)"
              >
                编辑
              </el-button>
              <el-button
                data-action="primary"
                v-if="options.canManage"
                link
                type="primary"
                @click="openScore(row)"
              >
                评分
              </el-button>
              <el-button
                data-action="success"
                v-if="options.canPublish && row.status === 'scored'"
                link
                type="success"
                @click="publishWork(row)"
              >
                发布
              </el-button>
              <el-button
                data-action="view"
                v-if="row.status === 'published'"
                link
                type="success"
                @click="openParentPreview(row)"
              >
                家长预览
              </el-button>
              <el-button
                data-list-action="delete"
                v-if="options.canManage"
                link
                type="danger"
                @click="removeWork(row)"
              >
                删除
              </el-button>
            </template>
          </el-table-column>

          <template #list-actions
            ><div class="heading-actions">
              <el-button
                data-list-action="create"
                v-if="options.canManage"
                type="primary"
                @click="openCreate"
              >
                新增作品
              </el-button>
            </div></template
          >
          <template #list-pagination
            ><ReListPagination

              class="works-pagination"
              :total="pagination.total"
              :current-page="pagination.page"
              :page-size="pagination.pageSize"
              @current-change="handlePageChange"
              @size-change="handleSizeChange" /></template
        ></ReListTable>
      </section>
    </section>

    <el-dialog
      v-model="formDialogVisible"
      :title="editing ? '编辑作品' : '新增作品'"
      width="760px"
      destroy-on-close
    >
      <el-form
        ref="formRef"
        :model="workForm"
        :rules="formRules"
        label-width="100px"
        class="work-form"
      >
        <el-row :gutter="18">
          <el-col :span="12">
            <el-form-item label="作品名称" prop="title">
              <el-input
                v-model="workForm.title"
                maxlength="50"
                show-word-limit
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="学生" prop="studentId">
              <el-select
                v-model="workForm.studentId"
                filterable
                placeholder="请选择学生"
                style="width: 100%"
                @change="onStudentChange"
              >
                <el-option
                  v-for="student in options.students"
                  :key="student.id"
                  :label="`${student.name} · ${student.className}`"
                  :value="student.id"
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="班级">
              <el-input v-model="workForm.className" disabled />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="专业">
              <el-input v-model="workForm.major" disabled />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="指导教师" prop="instructorId">
              <el-select
                v-model="workForm.instructorId"
                filterable
                placeholder="请选择指导教师"
                style="width: 100%"
              >
                <el-option
                  v-for="teacher in options.teachers"
                  :key="teacher.id"
                  :label="`${teacher.name} · ${teacher.teacherCode} · ${teacher.department}`"
                  :value="teacher.id"
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="作品图片">
              <div class="upload-block">
                <el-upload
                  v-model:file-list="coverFiles"
                  action="#"
                  list-type="picture-card"
                  accept=".jpg,.jpeg,.png,.webp"
                  :auto-upload="false"
                  :limit="1"
                  :on-change="handleCoverChange"
                  :on-remove="handleCoverRemove"
                >
                  <div class="upload-trigger">
                    <strong>＋</strong>
                    <span>拍照/上传</span>
                  </div>
                </el-upload>
                <div class="upload-note">
                  <span>支持 JPG、PNG、WEBP，单张不超过 5 MB</span>
                  <el-button data-action="edit" link type="primary" @click="useSampleCover">
                    使用示例封面
                  </el-button>
                </div>
              </div>
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="作品说明" prop="description">
              <el-input
                v-model="workForm.description"
                type="textarea"
                :rows="3"
                maxlength="300"
                show-word-limit
              />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="作品资料">
              <div class="material-upload">
                <div v-if="existingMaterials.length" class="material-list">
                  <div
                    v-for="item in existingMaterials"
                    :key="item.id"
                    class="material-item"
                  >
                    <span>{{ item.name }}</span>
                    <small>{{ item.type }} · {{ item.sizeLabel }}</small>
                    <el-button
                      data-list-action="delete"
                      link
                      type="danger"
                      @click="dropExistingMaterial(item.id)"
                    >
                      移除
                    </el-button>
                  </div>
                </div>
                <el-upload
                  v-model:file-list="materialFiles"
                  action="#"
                  multiple
                  :auto-upload="false"
                  :on-change="handleMaterialChange"
                  :on-remove="handleMaterialRemove"
                >
                  <el-button data-action="neutral">选择附件</el-button>
                  <template #tip>
                    <div class="el-upload__tip">
                      可上传商品图片、视频、表格、文档等资料；保存时一并上传
                    </div>
                  </template>
                </el-upload>
              </div>
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="formDialogVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="submitting" @click="saveWork">
          保存作品
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="scoreDialogVisible" title="作品评分" width="520px">
      <div class="score-dialog">
        <div class="score-work-title">{{ scoreForm.title }}</div>
        <el-form label-width="90px">
          <el-form-item label="综合评分" required>
            <el-input-number
              v-model="scoreForm.score"
              :min="0"
              :max="100"
              :step="1"
            />
            <span class="score-unit">分</span>
          </el-form-item>
          <el-form-item label="教师评语" required>
            <el-input
              v-model="scoreForm.comment"
              type="textarea"
              :rows="5"
              maxlength="300"
              show-word-limit
              placeholder="请输入对作品的评价与改进建议"
            />
          </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button data-action="neutral" @click="scoreDialogVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="submitting" @click="submitScore">
          提交评分
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="previewDialogVisible"
      title="家长端预览"
      width="520px"
      class="parent-preview-dialog"
    >
      <div v-if="previewWork" class="phone-preview">
        <div class="phone-status">
          <span>9:41</span><span>家长端 · 学生作品</span>
        </div>
        <el-image
          v-if="coverOf(previewWork)"
          class="preview-cover"
          :src="coverOf(previewWork)"
          fit="cover"
        />
        <div v-else class="preview-cover preview-cover-empty">暂无封面</div>
        <div class="preview-body">
          <div class="preview-title-row">
            <div>
              <h3>{{ previewWork.title }}</h3>
              <p>{{ previewWork.studentName }} · {{ previewWork.className }}</p>
            </div>
            <div class="preview-score">
              <strong>{{ previewWork.score }}</strong
              ><span>分</span>
            </div>
          </div>
          <div class="preview-section">
            <b>作品说明</b>
            <p>{{ previewWork.description }}</p>
          </div>
          <div class="preview-section comment-section">
            <b>教师评语</b>
            <p>{{ previewWork.comment }}</p>
            <small>指导教师：{{ previewWork.instructor }}</small>
          </div>
          <div v-if="previewWork.materials.length" class="preview-section">
            <b>作品资料</b>
            <div
              v-for="material in previewWork.materials"
              :key="material.id"
              class="preview-file"
            >
              <span>{{ material.name }}</span>
              <small>{{ material.type }} · {{ material.sizeLabel }}</small>
            </div>
          </div>
        </div>
      </div>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<style scoped lang="scss">
.student-works-page {
  padding: 16px;
}

.page-card {
  border: 0;
}

.page-heading {
  display: flex;
  gap: 20px;
  align-items: flex-start;
  justify-content: space-between;

  h2 {
    margin: 0;
    font-size: 21px;
    color: var(--el-text-color-primary);
  }

  p {
    margin: 8px 0 0;
    font-size: 14px;
    color: var(--el-text-color-secondary);
  }
}

.heading-actions {
  display: flex;
  gap: 12px;
  align-items: center;
}

.filter-form {
  padding: 18px 18px 0;
  margin-top: 20px;
  background: var(--el-fill-color-lighter);
  border-radius: 8px;
}

.works-table {
  width: 100%;
  margin-top: 18px;
}

.works-pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.work-thumb {
  width: 70px;
  height: 48px;
  border-radius: 6px;
}

.score-text {
  font-weight: 700;
  color: var(--el-color-primary);
}

.muted-text {
  color: var(--el-text-color-placeholder);
}

.cloud-cell {
  display: flex;
  flex-direction: column;
  line-height: 1.45;

  small {
    font-size: 11px;
    color: var(--el-color-success);
  }
}

.work-form {
  padding-right: 10px;
}

.upload-block,
.material-upload {
  width: 100%;
}

.upload-trigger {
  display: flex;
  flex-direction: column;
  align-items: center;
  font-size: 12px;
  color: var(--el-text-color-secondary);

  strong {
    font-size: 28px;
    font-weight: 400;
    line-height: 1;
    color: var(--el-color-primary);
  }
}

.upload-note {
  display: flex;
  gap: 14px;
  align-items: center;
  margin-top: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.material-list {
  margin-bottom: 10px;
}

.material-item {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 8px 10px;
  font-size: 13px;
  background: var(--el-fill-color-lighter);
  border-radius: 6px;

  & + .material-item {
    margin-top: 8px;
  }

  small {
    color: var(--el-text-color-secondary);
  }
}

.score-work-title {
  padding: 12px 14px;
  margin-bottom: 20px;
  font-weight: 600;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 6px;
}

.score-unit {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
}

.phone-preview {
  max-width: 390px;
  margin: 0 auto;
  overflow: hidden;
  background: #f4f7fb;
  border: 8px solid #1f2937;
  border-radius: 28px;
  box-shadow: 0 16px 50px rgb(31 41 55 / 18%);
}

.phone-status {
  display: flex;
  justify-content: space-between;
  padding: 11px 18px;
  font-size: 11px;
  color: #64748b;
  background: #fff;
}

.preview-cover {
  display: block;
  width: 100%;
  height: 230px;
}

.preview-cover-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  color: #94a3b8;
  background: #e2e8f0;
}

.preview-body {
  padding: 18px;
}

.preview-title-row {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
  padding: 16px;
  background: #fff;
  border-radius: 14px;

  h3 {
    margin: 0;
    font-size: 18px;
    color: #1e293b;
  }

  p {
    margin: 7px 0 0;
    font-size: 12px;
    color: #94a3b8;
  }
}

.preview-score {
  display: flex;
  align-items: baseline;
  color: #1769e0;

  strong {
    font-size: 30px;
  }

  span {
    font-size: 12px;
  }
}

.preview-section {
  padding: 16px;
  margin-top: 12px;
  background: #fff;
  border-radius: 14px;

  b {
    font-size: 14px;
    color: #334155;
  }

  p {
    margin: 9px 0 0;
    font-size: 13px;
    line-height: 1.7;
    color: #64748b;
  }

  > small {
    display: block;
    margin-top: 8px;
    color: #94a3b8;
  }
}

.comment-section {
  border-left: 3px solid #1769e0;
}

.preview-file {
  display: flex;
  gap: 10px;
  justify-content: space-between;
  padding: 10px 0;
  font-size: 12px;
  color: #475569;
  border-bottom: 1px solid #eef2f7;

  &:last-child {
    border-bottom: 0;
  }

  small {
    color: #94a3b8;
  }
}

@media (width <= 900px) {
  .student-works-page {
    padding: 10px;
  }

  .page-heading {
    flex-direction: column;
  }
}
</style>
