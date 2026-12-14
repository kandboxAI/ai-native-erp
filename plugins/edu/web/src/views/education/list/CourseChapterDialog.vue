<script setup lang="ts">
import { reactive, ref } from "vue";
import { ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import {
  createCourseChapter,
  deleteCourseChapter,
  getCourseChapters,
  updateCourseChapter,
  type CourseChapter
} from "@plugins/edu/web/src/api/education";

const emit = defineEmits<{ changed: [courseId: string] }>();
const visible = ref(false);
const loading = ref(false);
const course = ref<{ id: string; name: string }>({ id: "", name: "" });
const rows = ref<CourseChapter[]>([]);
const editingId = ref("");
const form = reactive({
  chapter_no: "",
  chapter_name: "",
  sort_no: 0,
  is_active: true
});
async function load() {
  loading.value = true;
  try {
    rows.value = (await getCourseChapters(course.value.id)).data;
  } finally {
    loading.value = false;
  }
}
function reset() {
  editingId.value = "";
  Object.assign(form, {
    chapter_no: "",
    chapter_name: "",
    sort_no: rows.value.length + 1,
    is_active: true
  });
}
async function open(row: Record<string, any>) {
  course.value = {
    id: row.id,
    name: row.course_name || row.name || row.course_no
  };
  visible.value = true;
  reset();
  await load();
}
function edit(row: any) {
  editingId.value = row.id;
  Object.assign(form, {
    chapter_no: row.chapter_no,
    chapter_name: row.chapter_name,
    sort_no: row.sort_no,
    is_active: row.is_active
  });
}
async function save() {
  if (!form.chapter_no.trim() || !form.chapter_name.trim())
    return message("请填写章节编号和名称", { type: "warning" });
  if (editingId.value)
    await updateCourseChapter(course.value.id, editingId.value, { ...form });
  else await createCourseChapter(course.value.id, { ...form });
  message("章节已保存", { type: "success" });
  reset();
  await load();
  emit("changed", course.value.id);
}
async function remove(row: any) {
  await ElMessageBox.confirm(`确认删除章节“${row.chapter_name}”？`, "提示", {
    confirmButtonClass: "app-button-danger",
    type: "warning"
  });
  await deleteCourseChapter(course.value.id, row.id);
  message("章节已删除", { type: "success" });
  await load();
  emit("changed", course.value.id);
}
defineExpose({ open });
</script>
<template>
  <el-dialog
    v-model="visible"
    :title="`${course.name} · 章节管理`"
    width="760px"
  >
    <el-form :inline="true" :model="form" class="mb-3">
      <el-form-item label="章节编号"
        ><el-input v-model="form.chapter_no" class="w-32!"
      /></el-form-item>
      <el-form-item label="章节名称"
        ><el-input v-model="form.chapter_name" class="w-52!"
      /></el-form-item>
      <el-form-item label="排序"
        ><el-input-number v-model="form.sort_no" :min="0" class="w-24!"
      /></el-form-item>
      <el-form-item
        ><el-switch v-model="form.is_active" active-text="启用"
      /></el-form-item>
      <el-form-item
        ><el-button data-action="primary" type="primary" @click="save">{{
          editingId ? "更新" : "新增"
        }}</el-button
        ><el-button data-action="neutral" v-if="editingId" @click="reset"
          >取消</el-button
        ></el-form-item
      >
    </el-form>
    <ReListTable list-key="CourseChapterDialog-0" :list-controls="false" :list-refresh="load" v-loading="loading" :data="rows" border>
      <el-table-column prop="chapter_no" label="章节编号" width="130" />
      <el-table-column prop="chapter_name" label="章节名称" min-width="220" />
      <el-table-column prop="sort_no" label="排序" width="80" />
      <el-table-column prop="is_active" label="状态" width="90"
        ><template #default="{ row }"
          ><el-tag :type="row.is_active ? 'success' : 'info'">{{
            row.is_active ? "启用" : "停用"
          }}</el-tag></template
        ></el-table-column
      >
      <el-table-column label="操作" width="130"
        ><template #default="{ row }"
          ><el-button data-list-action="edit" link type="primary" @click="edit(row)">编辑</el-button
          ><el-button data-list-action="delete" v-if="hasPerms('education:delete') || hasPerms('education:course-chapter:manage')" link type="danger" @click="remove(row)"
            >删除</el-button
          ></template
        ></el-table-column
      >
    </ReListTable>
  </el-dialog>
</template>
