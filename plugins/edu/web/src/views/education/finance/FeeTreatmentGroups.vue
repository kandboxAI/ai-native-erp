<script setup lang="ts">
import { onMounted, reactive, ref, watch } from "vue";
import { ElMessageBox } from "element-plus";
import {
  feeOptions,
  getFeeTreatmentGroups,
  saveFeeTreatmentGroup,
  renameTreatmentGroup,
  getTreatmentStudents,
  changeTreatmentMembers,
  importTreatmentMembers,
  downloadTreatmentTemplate,
  type FeeTreatmentGroup,
  type TreatmentStudent,
} from "@plugins/edu/web/src/api/educationFeeManagement";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http/index";

const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ changed: [] }>();
type Option = { value: string; label: string };
const orgId = ref("");
const orgs = ref<Option[]>([]),
  classes = ref<Option[]>([]),
  majors = ref<Option[]>([]);
const groups = ref<FeeTreatmentGroup[]>([]),
  students = ref<TreatmentStudent[]>([]);
const group = ref<FeeTreatmentGroup>();
const view = ref<"groups" | "member" | "available">("groups");
const loading = ref(false),
  busy = ref(false);
const total = ref(0),
  selected = ref<string[]>([]);
const groupQuery = reactive({ keyword: "", page: 1, page_size: 20 });
const studentQuery = reactive({
  keyword: "",
  class_id: "",
  major_id: "",
  cohort: undefined as number | undefined,
  grade_level: undefined as number | undefined,
  page: 1,
  page_size: 20,
});
const editing = ref(false),
  editingId = ref(""),
  groupName = ref("");
const groupRemark = ref("");
const importVisible = ref(false);
const importMode = ref<"add" | "replace">("add");
const importErrors = ref<{ row: number; message: string }[]>([]);
const fileInput = ref<HTMLInputElement>();
let requestVersion = 0,
  optionVersion = 0;
async function options() {
  const version = ++optionVersion;
  try {
    const { data } = await feeOptions({
      purpose: "standard",
      org_id: orgId.value || undefined,
    });
    if (version !== optionVersion) return;
    orgs.value = data.orgs;
    classes.value = data.classes;
    majors.value = data.majors;
    if (!orgId.value && orgs.value.length === 1)
      orgId.value = orgs.value[0].value;
  } catch (error) {
    message(getHttpErrorMessage(error, "筛选选项加载失败"), { type: "error" });
  }
}
async function load() {
  const version = ++requestVersion;
  selected.value = [];
  students.value = [];
  groups.value = [];
  if (!orgId.value) {
    total.value = 0;
    return;
  }
  loading.value = true;
  try {
    if (view.value === "groups") {
      const { data } = await getFeeTreatmentGroups(orgId.value, {
        ...groupQuery,
      });
      if (version === requestVersion) {
        groups.value = data.items;
        total.value = data.total;
      }
    } else if (group.value) {
      const params = Object.fromEntries(
        Object.entries(studentQuery).filter(([, v]) => v !== "" && v != null),
      );
      const { data } = await getTreatmentStudents(group.value.id, {
        ...params,
        membership_key: view.value,
      });
      if (version === requestVersion) {
        students.value = data.items;
        total.value = data.total;
      }
    }
  } catch (error) {
    if (version === requestVersion)
      message(getHttpErrorMessage(error, "列表加载失败"), { type: "error" });
  } finally {
    if (version === requestVersion) loading.value = false;
  }
}
function search() {
  (view.value === "groups" ? groupQuery : studentQuery).page = 1;
  void load();
}
function resetStudentFilters() {
  Object.assign(studentQuery, {
    keyword: "",
    class_id: "",
    major_id: "",
    cohort: undefined,
    grade_level: undefined,
    page: 1,
  });
}
function enter(row: FeeTreatmentGroup) {
  group.value = row;
  view.value = "member";
  editing.value = false;
  importErrors.value = [];
  resetStudentFilters();
  void load();
}
function back() {
  if (view.value === "groups") {
    visible.value = false;
    return;
  }
  view.value = view.value === "available" ? "member" : "groups";
  resetStudentFilters();
  importErrors.value = [];
  void load();
}
function addStudents() {
  view.value = "available";
  resetStudentFilters();
  importErrors.value = [];
  void load();
}
function editName(row?: FeeTreatmentGroup) {
  editingId.value = row?.id || "";
  groupName.value = row?.group_name || "";
  groupRemark.value = row?.remark || "";
  editing.value = true;
}
async function saveName() {
  if (!orgId.value || !groupName.value.trim()) {
    message("请选择机构并填写待遇名单名称", { type: "warning" });
    return;
  }
  busy.value = true;
  try {
    if (editingId.value)
      await renameTreatmentGroup(
        editingId.value,
        groupName.value.trim(),
        groupRemark.value,
      );
    else
      await saveFeeTreatmentGroup({
        org_id: orgId.value,
        group_name: groupName.value.trim(),
        student_ids: [],
        remark: groupRemark.value,
      });
    editing.value = false;
    emit("changed");
    await load();
    message("已保存", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "保存失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
function selectRows(rows: TreatmentStudent[]) {
  selected.value = rows.map((row) => row.id);
}
async function changeMembers(action: "add" | "remove", ids = selected.value) {
  if (!group.value || !ids.length || busy.value) return;
  if (action === "remove") {
    try {
      await ElMessageBox.confirm(
        `将 ${ids.length} 名学生移出本待遇名单，历史安排及账单金额保留。是否继续？`,
        "移出名单",
        { type: "warning" },
      );
    } catch {
      return;
    }
  }
  busy.value = true;
  try {
    const { data } = await changeTreatmentMembers(group.value.id, action, ids);
    message(`已新增 ${data.added_count} 人，移出 ${data.removed_count} 人`, {
      type: "success",
    });
    emit("changed");
    await load();
  } catch (error) {
    message(getHttpErrorMessage(error, "名单维护失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
async function template() {
  try {
    const blob = await downloadTreatmentTemplate();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "收费待遇名单-导入模板.xlsx";
    link.click();
    URL.revokeObjectURL(url);
  } catch (error) {
    message(getHttpErrorMessage(error, "模板下载失败"), { type: "error" });
  }
}
async function importFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || !group.value || busy.value) return;
  if (
    !file.name.toLowerCase().endsWith(".xlsx") ||
    file.size > 5 * 1024 * 1024
  ) {
    message("请选择不超过 5MB 的 .xlsx 文件", { type: "warning" });
    return;
  }
  if (importMode.value === "replace") {
    try {
      await ElMessageBox.confirm(
        "覆盖仅替换当前待遇名单的完整学生名单：文件外的原成员将被移出。文件有任何错误则整次不更改，历史收费金额保留。是否继续？",
        "覆盖本名单名单",
        { type: "warning" },
      );
    } catch {
      return;
    }
  }
  busy.value = true;
  importErrors.value = [];
  try {
    const { data } = await importTreatmentMembers(
      group.value.id,
      file,
      importMode.value,
    );
    importErrors.value = data.errors;
    if (!data.is_applied)
      message("导入未应用，请修正下方错误后重试，原名单保留", {
        type: "warning",
      });
    else {
      importVisible.value = false;
      message(
        `导入完成：新增 ${data.added_count} 人，移出 ${data.removed_count} 人`,
        { type: "success" },
      );
      emit("changed");
      await load();
    }
  } catch (error) {
    message(getHttpErrorMessage(error, "导入失败，名单未更改"), {
      type: "error",
    });
  } finally {
    busy.value = false;
  }
}
watch(orgId, () => {
  view.value = "groups";
  group.value = undefined;
  editing.value = false;
  groupQuery.page = 1;
  importErrors.value = [];
  void options();
  void load();
});
onMounted(options);
</script>

<template>
  <section class="treatments-page" v-loading="busy">
    <header class="page-header">
      <div>
        <el-button :disabled="busy" @click="back">{{
          view === "groups"
            ? "返回收费"
            : view === "available"
              ? "返回本名单名单"
              : "返回待遇名单列表"
        }}</el-button>
        <h2>
          {{
            view === "groups"
              ? "特殊待遇名单"
              : `${group?.group_name} · ${view === "member" ? "学生名单" : "添加学生"}`
          }}
        </h2>
      </div>
      <el-button
        v-if="view === 'groups'"
        type="primary"
        :disabled="!orgId"
        @click="editName()"
        >新增待遇名单</el-button
      >
    </header>

    <el-form
      v-if="view === 'groups'"
      class="filters"
      label-position="top"
      @submit.prevent="search"
    >
      <el-form-item label="学校／校区"
        ><el-select v-model="orgId" filterable style="width: 220px"
          ><el-option v-for="o in orgs" :key="o.value" v-bind="o" /></el-select
      ></el-form-item>
      <el-form-item label="名称"
        ><el-input
          v-model="groupQuery.keyword"
          clearable
          maxlength="128"
          placeholder="搜索待遇名单名称"
          @keyup.enter="search"
      /></el-form-item>
      <el-form-item class="filter-actions"
        ><el-button type="primary" @click="search"
          >查询</el-button
        ></el-form-item
      >
    </el-form>
    <el-form
      v-else
      class="filters"
      label-position="top"
      @submit.prevent="search"
    >
      <el-form-item label="学生"
        ><el-input
          v-model="studentQuery.keyword"
          clearable
          placeholder="学号／姓名"
          maxlength="128"
          @keyup.enter="search"
      /></el-form-item>
      <el-form-item label="班级"
        ><el-select
          v-model="studentQuery.class_id"
          clearable
          filterable
          style="width: 180px"
          ><el-option
            v-for="o in classes"
            :key="o.value"
            v-bind="o" /></el-select
      ></el-form-item>
      <el-form-item label="专业"
        ><el-select
          v-model="studentQuery.major_id"
          clearable
          filterable
          style="width: 180px"
          ><el-option
            v-for="o in majors"
            :key="o.value"
            v-bind="o" /></el-select
      ></el-form-item>
      <el-form-item label="入学年份"
        ><el-input-number
          v-model="studentQuery.cohort"
          :min="1900"
          :max="2200"
          controls-position="right"
      /></el-form-item>
      <el-form-item label="当前年级"
        ><el-input-number
          v-model="studentQuery.grade_level"
          :min="1"
          :max="20"
          controls-position="right"
      /></el-form-item>
      <el-form-item class="filter-actions"
        ><el-button type="primary" @click="search">查询</el-button
        ><el-button
          @click="
            resetStudentFilters();
            load();
          "
          >重置</el-button
        ></el-form-item
      >
    </el-form>
    <el-dialog
      v-model="editing"
      :title="editingId ? '修改特殊待遇名单' : '新增特殊待遇名单'"
      width="600px"
      append-to-body
      :close-on-click-modal="!busy"
      :show-close="!busy"
    >
      <el-form label-width="100px" :disabled="busy" @submit.prevent="saveName">
        <el-form-item label="名称" required
          ><el-input
            v-model="groupName"
            maxlength="128"
            placeholder="填写名单名称"
        /></el-form-item>
        <el-form-item label="备注"
          ><el-input
            v-model="groupRemark"
            type="textarea"
            :rows="3"
            maxlength="1000"
            show-word-limit
        /></el-form-item>
      </el-form>
      <template #footer
        ><el-button :disabled="busy" @click="editing = false">取消</el-button
        ><el-button type="primary" :loading="busy" @click="saveName"
          >保存</el-button
        ></template
      >
    </el-dialog>
    <div v-if="view !== 'groups'" class="list-toolbar">
      <template v-if="view === 'member'">
        <el-button type="primary" @click="addStudents">添加学生</el-button
        ><el-button
          :disabled="!selected.length"
          @click="changeMembers('remove')"
          >移出本页所选 {{ selected.length }} 人</el-button
        >
        <el-button @click="template">下载导入模板</el-button>
        <el-button
          @click="
            importMode = 'add';
            importVisible = true;
            importErrors = [];
          "
          >导入名单</el-button
        >
      </template>
      <template v-else
        ><el-button
          type="primary"
          :disabled="!selected.length"
          @click="changeMembers('add')"
          >加入本页所选 {{ selected.length }} 人</el-button
        ></template
      >
    </div>
    <el-table
      v-if="view === 'groups'"
      :data="groups"
      v-loading="loading"
      row-key="id"
    >
      <el-table-column prop="group_name" label="待遇名单名称" min-width="240" />
      <el-table-column
        prop="remark"
        label="备注"
        min-width="200"
        show-overflow-tooltip
      /><el-table-column prop="member_count" label="可见学生数" width="150" />
      <el-table-column label="操作" width="240"
        ><template #default="{ $index }"
          ><el-button link type="primary" @click="enter(groups[$index])"
            >维护名单</el-button
          ><el-button link type="primary" @click="editName(groups[$index])"
            >修改</el-button
          ></template
        ></el-table-column
      >
    </el-table>
    <el-table
      v-else
      :key="view"
      :data="students"
      row-key="id"
      v-loading="loading"
      @selection-change="selectRows"
    >
      <el-table-column type="selection" width="48" /><el-table-column
        prop="student_no"
        label="学号"
        min-width="140"
      />
      <el-table-column
        prop="student_name"
        label="姓名"
        min-width="100"
      /><el-table-column prop="class_name" label="当前班级" min-width="150" />
      <el-table-column
        prop="major_name"
        label="专业"
        min-width="160"
      /><el-table-column prop="cohort" label="入学年份（届别）" width="150" />
      <el-table-column prop="grade_level" label="当前年级" width="110" />
      <el-table-column label="操作" width="110"
        ><template #default="{ row }"
          ><el-button
            link
            type="primary"
            @click="
              changeMembers(view === 'member' ? 'remove' : 'add', [row.id])
            "
            >{{ view === "member" ? "移出本名单" : "加入本名单" }}</el-button
          ></template
        ></el-table-column
      >
    </el-table>
    <el-pagination
      v-if="view === 'groups'"
      v-model:current-page="groupQuery.page"
      v-model:page-size="groupQuery.page_size"
      :total="total"
      :page-sizes="[20, 50, 100]"
      layout="total, sizes, prev, pager, next"
      class="pagination"
      @current-change="load"
      @size-change="search"
    />
    <el-pagination
      v-else
      v-model:current-page="studentQuery.page"
      v-model:page-size="studentQuery.page_size"
      :total="total"
      :page-sizes="[20, 50, 100]"
      layout="total, sizes, prev, pager, next"
      class="pagination"
      @current-change="load"
      @size-change="search"
    />
    <el-dialog
      v-model="importVisible"
      title="导入名单"
      width="560px"
      append-to-body
      :close-on-click-modal="!busy"
      :close-on-press-escape="!busy"
      :show-close="!busy"
    >
      <el-form label-position="top" :disabled="busy"
        ><el-form-item label="导入方式"
          ><el-radio-group v-model="importMode"
            ><el-radio value="add">仅新增，保留原名单</el-radio
            ><el-radio value="replace">覆盖完整名单</el-radio></el-radio-group
          ></el-form-item
        ></el-form
      >
      <el-alert
        v-if="importMode === 'replace'"
        type="warning"
        :closable="false"
        title="文件外的原成员将移出，历史账单保留。"
      />
      <template v-if="importErrors.length"
        ><el-alert
          type="error"
          :closable="false"
          class="mt-4"
          title="导入未应用，原名单保留。请修正以下行后重新导入。" /><el-table
          :data="importErrors"
          max-height="320"
          ><el-table-column
            prop="row"
            label="Excel 行号"
            width="120" /><el-table-column
            prop="message"
            label="错误原因" /></el-table
      ></template>
      <template #footer
        ><el-button :disabled="busy" @click="importVisible = false"
          >取消</el-button
        ><el-button type="primary" :loading="busy" @click="fileInput?.click()"
          >选择文件并导入</el-button
        ></template
      >
    </el-dialog>
    <input
      ref="fileInput"
      type="file"
      accept=".xlsx"
      hidden
      @change="importFile"
    />
  </section>
</template>
<style scoped>
.treatments-page {
  padding: 20px;
  background: var(--el-bg-color);
  min-height: 70vh;
}
.page-header,
.page-header > div,
.list-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.page-header {
  justify-content: space-between;
}
.page-header h2 {
  margin: 0;
  font-size: 20px;
}
.page-hint {
  color: var(--el-text-color-secondary);
  margin: 16px 0 24px;
}
.list-toolbar {
  margin: 12px 0 16px;
}
.pagination {
  justify-content: flex-end;
  margin-top: 20px;
}
.name-editor {
  padding: 16px;
  background: var(--el-fill-color-light);
  margin-bottom: 16px;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 16px;
  padding: 18px;
  margin: 20px 0;
  background: var(--el-fill-color-light);
  border-radius: 10px;
}
.filters :deep(.el-form-item) {
  margin: 0;
}
.filters :deep(.el-form-item__content) {
  min-height: 32px;
}
.filters :deep(.el-input),
.filters :deep(.el-select) {
  width: 180px;
}
:deep(.el-dialog .el-select) {
  width: 100%;
}
</style>
