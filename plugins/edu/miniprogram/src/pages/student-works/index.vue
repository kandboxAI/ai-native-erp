<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { onShow, onReachBottom, onPullDownRefresh } from "@dcloudio/uni-app";
import {
  createWork,
  listWorks,
  workOptions,
  type StudentWork,
  type WorkOptions,
} from "@plugins/edu/miniprogram/src/api/eduStudentWorks";
import { uploadPhoto, discardFile } from "@/api/systemFile";
const options = ref<WorkOptions>();
const works = ref<StudentWork[]>([]);
const loading = ref(false),
  saving = ref(false),
  total = ref(0),
  page = ref(1),
  failed = ref("");
const classId = ref(""),
  studentId = ref(""),
  formClassId = ref(""),
  showForm = ref(false),
  photos = ref<string[]>([]);
const form = reactive({
  title: "",
  student_id: "",
  description: "",
  instructor_id: "",
});
const students = computed(() =>
  (options.value?.students || []).filter(
    (s) => !classId.value || s.classId === classId.value,
  ),
);
const formStudents = computed(() => (options.value?.students || []).filter((student) => student.classId === formClassId.value));
const selectedFormStudent = computed(() => formStudents.value.find((student) => student.id === form.student_id));
let generation = 0;
const tip = (error: unknown) =>
  uni.showToast({
    title: error instanceof Error ? error.message : "操作失败",
    icon: "none",
  });
async function load(reset = false) {
  if (loading.value && !reset) return;
  const current = ++generation;
  if (reset) {
    page.value = 1;
    works.value = [];
  }
  loading.value = true;
  failed.value = "";
  try {
    const result = await listWorks({
      page: page.value,
      page_size: 20,
      class_id: classId.value || undefined,
      student_id: studentId.value || undefined,
    });
    if (current !== generation) return;
    works.value = reset ? result.list : [...works.value, ...result.list];
    total.value = result.total;
  } catch (error) {
    if (current === generation) {
      failed.value = error instanceof Error ? error.message : "读取失败";
      tip(error);
    }
  } finally {
    if (current === generation) loading.value = false;
    uni.stopPullDownRefresh();
  }
}
async function initialize() {
  try {
    options.value = await workOptions();
    if (!form.instructor_id)
      form.instructor_id = options.value.currentTeacherId;
    await load(true);
  } catch (error) {
    works.value = [];
    options.value = undefined;
    failed.value = error instanceof Error ? error.message : "读取作品选项失败";
    tip(error);
  }
}
function chooseClass(event: any) {
  classId.value = Number(event.detail.value)
    ? options.value?.classes[Number(event.detail.value) - 1]?.id || ""
    : "";
  studentId.value = "";
  load(true);
}
function chooseStudent(event: any) {
  studentId.value = Number(event.detail.value)
    ? students.value[Number(event.detail.value) - 1]?.id || ""
    : "";
  load(true);
}
function openForm() {
  if (!options.value?.canManage) return;
  formClassId.value = students.value.find((student) => student.id === studentId.value)?.classId || classId.value || (options.value.classes.length === 1 ? options.value.classes[0]!.id : "");
  form.student_id = formStudents.value.find((student) => student.id === studentId.value)?.id || "";
  showForm.value = true;
  uni.pageScrollTo({ scrollTop: 0, duration: 0 });
}
function closeForm() {
  if (saving.value) return;
  showForm.value = false;
  photos.value = [];
  Object.assign(form, { title: "", student_id: "", description: "", instructor_id: options.value?.currentTeacherId || "" });
}
function chooseFormClass(index: number) {
  formClassId.value = options.value?.classes[index]?.id || "";
  form.student_id = "";
}
function choosePhotos() {
  if (!selectedFormStudent.value || saving.value) return;
  uni.chooseImage({
    count: 9,
    sizeType: ["compressed"],
    sourceType: ["camera", "album"],
    success: (result) => {
      photos.value = Array.isArray(result.tempFilePaths)
        ? result.tempFilePaths
        : [result.tempFilePaths];
    },
  });
}
function previewPhoto(photo: string) {
  uni.previewImage({ current: photo, urls: photos.value });
}
async function save() {
  if (saving.value || !options.value?.canManage) return;
  if (
    !form.title.trim() ||
    !form.description.trim() ||
    !selectedFormStudent.value ||
    !form.instructor_id ||
    !photos.value.length
  ) {
    tip(new Error("请填写标题、学生和说明，并拍照或选择图片"));
    return;
  }
  const uploaded: string[] = [];
  saving.value = true;
  try {
    const cover = await uploadPhoto(
      photos.value[0]!,
      "edu_student_work_cover",
      undefined,
      10 * 1024 * 1024,
    );
    uploaded.push(cover);
    const materials: string[] = [];
    for (const photo of photos.value.slice(1)) {
      const id = await uploadPhoto(
        photo,
        "edu_student_work_material",
        undefined,
        20 * 1024 * 1024,
      );
      materials.push(id);
      uploaded.push(id);
    }
    const work = await createWork({
      ...form,
      instructor_id: form.instructor_id,
      cover_file_id: cover,
      material_file_ids: materials,
    });
    showForm.value = false;
    photos.value = [];
    Object.assign(form, { title: "", student_id: "", description: "" });
    uni.showToast({ title: "上传成功，请评分后发布", icon: "none" });
    uni.navigateTo({
      url: `/pages/student-work-detail/index?id=${encodeURIComponent(work.id)}`,
    });
  } catch (error) {
    await Promise.allSettled(uploaded.map((id) => discardFile(id)));
    tip(error);
  } finally {
    saving.value = false;
  }
}
function openWork(id: string) {
  uni.navigateTo({
    url: `/pages/student-work-detail/index?id=${encodeURIComponent(id)}`,
  });
}
onShow(() => { if (!showForm.value) void initialize(); });
onPullDownRefresh(() => { if (showForm.value) uni.stopPullDownRefresh(); else void load(true); });
onReachBottom(() => {
  if (!showForm.value && !loading.value && !failed.value && works.value.length < total.value) {
    page.value++;
    load();
  }
});
</script>

<template>
  <view class="works-page">
    <view class="hero">
      <text class="title">{{ showForm ? "上传学生作品" : "学生作品" }}</text>
      <text class="hero-copy">{{ showForm ? "先确认作品归属，再拍照或从相册选择。" : options?.canManage ? "查找已上传的作品，或新增作品进行评分。" : "查看本人或所监护学生的已发布作品" }}</text>
      <button v-if="showForm" size="mini" :disabled="saving" @tap="closeForm">返回作品列表</button>
      <button v-else-if="options?.canManage" size="mini" @tap="openForm">＋ 新增作品</button>
    </view>

    <template v-if="showForm && options?.canManage">
      <view class="panel form">
        <text class="section-title">1. 作品归属</text>
        <view class="filter-grid">
          <picker :range="options.classes" range-key="name" :value="Math.max(0, options.classes.findIndex((row) => row.id === formClassId))" :disabled="saving" @change="chooseFormClass(Number($event.detail.value))">
            <text class="label">班级</text><view class="field">{{ options.classes.find((row) => row.id === formClassId)?.name || "选择班级" }} <text>▾</text></view>
          </picker>
          <picker :range="formStudents" range-key="name" :value="Math.max(0, formStudents.findIndex((row) => row.id === form.student_id))" :disabled="saving || !formStudents.length" @change="form.student_id = formStudents[Number($event.detail.value)]?.id || ''">
            <text class="label">学生</text><view class="field">{{ selectedFormStudent?.name || (formClassId ? (formStudents.length ? "选择学生" : "该班暂无可选学生") : "请先选班级") }} <text>▾</text></view>
          </picker>
        </view>
        <picker :range="options.teachers" range-key="name" :value="Math.max(0, options.teachers.findIndex((row) => row.id === form.instructor_id))" :disabled="saving" @change="form.instructor_id = options.teachers[Number($event.detail.value)]?.id || ''">
          <text class="label">指导教师</text><view class="field">{{ options.teachers.find((row) => row.id === form.instructor_id)?.name || "选择指导教师" }} <text>▾</text></view>
        </picker>
      </view>
      <view class="panel form">
        <text class="section-title">2. 作品资料</text>
        <view><text class="label">标题</text><input v-model="form.title" class="field" maxlength="160" :disabled="saving" placeholder="填写作品标题" /></view>
        <view><text class="label">说明</text><textarea v-model="form.description" class="field description" maxlength="5000" :disabled="saving" placeholder="填写作品内容或创作过程" /></view>
        <button :disabled="saving || !selectedFormStudent" @tap="choosePhotos">{{ photos.length ? "重新选择图片" : "拍照或从相册选择" }}</button>
        <text class="muted">{{ photos.length ? `已选 ${photos.length} 张 · 第一张为封面` : "最多选择 9 张，第一张为封面" }}</text>
        <view v-if="photos.length" class="photos">
          <image v-for="photo in photos" :key="photo" :src="photo" mode="aspectFill" @tap="previewPhoto(photo)" />
        </view>
        <button class="primary" :loading="saving" :disabled="saving || !selectedFormStudent || !photos.length" @tap="save">保存作品并前往评分</button>
      </view>
    </template>

    <template v-else>
      <view class="panel">
        <view class="filter-heading"><text class="section-title">作品列表</text><text class="muted">共 {{ total }} 件</text></view>
        <view v-if="options?.canManage" class="filter-grid">
          <picker :range="['全部班级', ...(options?.classes || []).map((row) => row.name)]" :value="Math.max(0, (options?.classes.findIndex((row) => row.id === classId) ?? -1) + 1)" @change="chooseClass">
            <text class="label">按班级筛选</text><view class="field">{{ options?.classes.find((row) => row.id === classId)?.name || "全部班级" }} <text>▾</text></view>
          </picker>
          <picker :range="['全部学生', ...students.map((row) => row.name)]" :value="Math.max(0, students.findIndex((row) => row.id === studentId) + 1)" @change="chooseStudent">
            <text class="label">按学生筛选</text><view class="field">{{ students.find((row) => row.id === studentId)?.name || "全部学生" }} <text>▾</text></view>
          </picker>
        </view>
      </view>
      <view v-if="failed" class="panel empty" @tap="initialize">{{ failed }} · 点击重试</view>
      <view v-for="work in works" :key="work.id" class="panel work" @tap="openWork(work.id)">
        <view class="filter-heading"><text class="section-title">{{ work.title }}</text><text class="badge">{{ work.statusLabel }}</text></view>
        <text class="muted">{{ work.studentName }} · {{ work.className }}</text>
        <view class="work-footer"><text>指导教师 {{ work.instructor }}</text><text>{{ work.score == null ? "待评分" : `${work.score} 分` }} ›</text></view>
      </view>
      <view v-if="!loading && !works.length && !failed" class="panel empty">{{ options?.canManage ? "暂无符合条件的作品" : "暂无已发布作品" }}</view>
      <text v-if="loading" class="muted list-state">正在读取…</text>
      <text v-else-if="works.length" class="muted list-state">已显示 {{ works.length }} / {{ total }} 件</text>
    </template>
  </view>
</template>

<style scoped>
.works-page { min-height: 100vh; padding: 24rpx 24rpx 48rpx; box-sizing: border-box; background: #f4f7fb; color: #1e334a; }
.hero { display: flex; flex-direction: column; align-items: flex-start; gap: 14rpx; padding: 30rpx 28rpx; border-radius: 24rpx; margin-bottom: 24rpx; color: #fff; background: linear-gradient(130deg, #16438e, #287ae0); }
.hero button { margin: 8rpx 0 0; color: #174b96; }
.title { font-size: 42rpx; font-weight: 700; }
.hero-copy, .muted, .work-footer, .empty { font-size: 25rpx; line-height: 1.55; }
.muted, .empty { color: #64748b; }
.panel { padding: 24rpx; background: #fff; border-radius: 20rpx; margin-bottom: 20rpx; }
.section-title { font-size: 30rpx; font-weight: 650; overflow-wrap: anywhere; }
.form, .work { display: flex; flex-direction: column; gap: 18rpx; }
.form button { margin: 0; }
.filter-heading, .work-footer { display: flex; align-items: center; justify-content: space-between; gap: 14rpx; }
.filter-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16rpx; }
.filter-heading + .filter-grid { margin-top: 18rpx; }
.label { display: block; font-size: 24rpx; color: #52647b; margin-bottom: 8rpx; }
.field { display: flex; align-items: center; justify-content: space-between; min-height: 72rpx; padding: 14rpx 16rpx; background: #f1f5fb; border-radius: 12rpx; width: 100%; box-sizing: border-box; font-size: 26rpx; overflow-wrap: anywhere; }
.description { height: 156rpx; }
.photos { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12rpx; }
.photos image { width: 100%; height: 158rpx; border-radius: 12rpx; }
.badge { flex-shrink: 0; background: #eaf2ff; color: #235eaf; border-radius: 20rpx; font-size: 22rpx; padding: 6rpx 14rpx; }
.work-footer { border-top: 1rpx solid #edf0f5; padding-top: 16rpx; }
.work-footer text:last-child { color: #1769e0; }
.primary { background: #2563eb; color: #fff; }
.empty, .list-state { text-align: center; }
.list-state { display: block; }
</style>
