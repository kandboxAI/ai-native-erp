<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ElMessageBox } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import type { MatrixRecord } from "../../../api/educationOfferingMatrix";
import { assignmentRows, assignmentLoads, applyAssignment } from "./assignment";
const props = defineProps<{
  document: MatrixRecord;
  choices: MatrixRecord;
  canEditScope?: boolean;
}>();
const emit = defineEmits(["change"]);
const view = ref("course"),
  activeTeacher = ref(""),
  teacherSearch = ref(""),
  teacherPage = ref(1);
const search = ref(""),
  activeCourse = ref(""),
  onlyPending = ref(false),
  dialog = ref(false);
const teacher = ref(""),
  editing = ref(""),
  selected = ref<string[]>([]),
  keyword = ref(""),
  grade = ref<number>(),
  page = ref(1),
  includeAssigned = ref(false);
const rows = computed(() => assignmentRows(props.document, props.choices));
const assignedCount = computed(
  () => rows.value.filter((r) => r.cell.teacher_id).length,
);
const loads = computed(() => assignmentLoads(props.document, props.choices));
const names = computed(
  () =>
    new Map<string, string>(
      (props.choices.teachers || []).map((t: MatrixRecord) => [t.id, t.name]),
    ),
);
const teacherList = computed(() =>
  (props.choices.teachers || []).filter(
    (t: MatrixRecord) =>
      !teacherSearch.value || `${t.name} ${t.no}`.includes(teacherSearch.value),
  ),
);
const chosenTeacher = computed(() =>
  (props.choices.teachers || []).find(
    (t: MatrixRecord) => t.id === activeTeacher.value,
  ),
);
watch(
  teacherList,
  (list) => {
    if (!list.some((t: MatrixRecord) => t.id === activeTeacher.value))
      activeTeacher.value = list[0]?.id || "";
  },
  { immediate: true },
);
watch(teacherSearch, () => {
  teacherPage.value = 1;
});
const courses = computed(() =>
  (props.choices.courses || [])
    .map((c: MatrixRecord) => {
      const items = rows.value.filter((r) => r.cell.course_id === c.id);
      return {
        ...c,
        total: items.length,
        assigned: items.filter((r) => r.cell.teacher_id).length,
      };
    })
    .filter(
      (c: MatrixRecord) =>
        c.total &&
        (view.value === "teacher"
          ? (props.choices.capabilities || []).some(
              (a: MatrixRecord) =>
                a.teacher_id === activeTeacher.value && a.course_id === c.id,
            ) ||
            rows.value.some(
              (r) =>
                r.cell.course_id === c.id &&
                r.cell.teacher_id === activeTeacher.value,
            )
          : (!onlyPending.value || c.assigned < c.total) &&
            (!search.value || c.name.includes(search.value))),
    ),
);
watch(
  courses,
  (list) => {
    if (!list.some((c: MatrixRecord) => c.id === activeCourse.value))
      activeCourse.value = list[0]?.id || "";
  },
  { immediate: true },
);
const course = computed(() =>
  (props.choices.courses || []).find(
    (c: MatrixRecord) => c.id === activeCourse.value,
  ),
);
const current = computed(() =>
  rows.value.filter((r) => r.cell.course_id === activeCourse.value),
);
const pending = computed(() => current.value.filter((r) => !r.cell.teacher_id));
const partitions = computed(() =>
  Array.from(
    new Set<string>(
      current.value.map((r) => r.cell.teacher_id).filter(Boolean),
    ),
  )
    .filter((id) => view.value !== "teacher" || id === activeTeacher.value)
    .map((id) => {
      const items = current.value.filter((r) => r.cell.teacher_id === id);
      return {
        id,
        name: names.value.get(id) || "原任课教师",
        items,
        periods: items.reduce((s, r) => s + Number(r.cell.weekly_periods), 0),
        total: loads.value.get(id) || 0,
        max: limit(id),
      };
    }),
);
const filtered = computed(() =>
  current.value.filter(
    (r) =>
      (!keyword.value || r.class_name.includes(keyword.value)) &&
      (!grade.value || r.grade_level === grade.value),
  ),
);
const teacherOptions = computed(() => {
  const abilityNames:Record<string,string>={primary:'主讲',qualified:'可讲',substitute:'可代课'};
  const abilities=new Map((props.choices.capabilities||[]).filter((c:MatrixRecord)=>c.course_id===activeCourse.value).map((c:MatrixRecord)=>[c.teacher_id,abilityNames[c.capability_code]||'已登记授课能力']));
  const qualified = new Set(
    (props.choices.capabilities || [])
      .filter((c: MatrixRecord) => c.course_id === activeCourse.value)
      .map((c: MatrixRecord) => c.teacher_id),
  );
  return [...(props.choices.teachers || [])]
    .sort(
      (a: MatrixRecord, b: MatrixRecord) =>
        Number(qualified.has(b.id)) - Number(qualified.has(a.id)) ||
        a.name.localeCompare(b.name),
    )
    .map((t: MatrixRecord) => ({
      value: t.id,
      label: `${t.name}（${abilities.get(t.id)||'未登记本课程'}） · ${t.no} · ${loads.value.get(t.id) || 0}/${limit(t.id)}节`,
    }));
});
const selectedItems = computed(() =>
  current.value.filter((r) => selected.value.includes(r.key)),
);
const selectedPeriods = computed(() =>
  selectedItems.value.reduce((s, r) => s + Number(r.cell.weekly_periods), 0),
);
const projected = computed(() => {
  const removing = current.value
    .filter(
      (r) =>
        r.cell.teacher_id === teacher.value &&
        (editing.value === teacher.value || selected.value.includes(r.key)),
    )
    .reduce((s, r) => s + Number(r.cell.weekly_periods), 0);
  return (
    (loads.value.get(teacher.value) || 0) - removing + selectedPeriods.value
  );
});
const workloads = computed(() =>
  Array.from(loads.value, ([id, total]) => ({
    id,
    name: names.value.get(id) || "原任课教师",
    total,
    max: limit(id),
  })).sort((a, b) => b.total - a.total),
);
const workloadVisible = ref(false);
const scopeVisible = ref(false);
const groupPage = ref(1);
watch(activeCourse, () => {
  groupPage.value = 1;
});
watch(partitions, (list) => {
  if ((groupPage.value - 1) * 10 >= list.length) groupPage.value = 1;
});
function changeScope(item: MatrixRecord, value: string) {
  item.cell.target_scope_code =
    value === "whole_class" ? "whole_class" : "major_group";
  item.cell.class_major_id = value === "whole_class" ? null : value;
  item.cell.teacher_id = null;
  emit("change");
}
function limit(id: string) {
  return (
    props.choices.profiles?.find((p: MatrixRecord) => p.teacher_id === id)
      ?.max_weekly_periods ?? 40
  );
}
function direction(item: MatrixRecord) {
  return item.cell.target_scope_code === "whole_class"
    ? "整班"
    : props.choices.groups?.find(
        (g: MatrixRecord) => g.id === item.cell.class_major_id,
      )?.name || "方向待确认";
}
function open(id = "") {
  if (view.value === "teacher") id = activeTeacher.value;
  editing.value = id;
  teacher.value = id;
  selected.value = current.value
    .filter((r) => r.cell.teacher_id === id && id)
    .map((r) => r.key);
  keyword.value = "";
  grade.value = undefined;
  page.value = 1;
  includeAssigned.value = false;
  dialog.value = true;
}
function disabled(item: MatrixRecord) {
  return Boolean(
    item.cell.teacher_id &&
    item.cell.teacher_id !== editing.value &&
    !includeAssigned.value,
  );
}
function selectVisible() {
  selected.value = Array.from(
    new Set([
      ...selected.value,
      ...filtered.value.filter((r) => !disabled(r)).map((r) => r.key),
    ]),
  );
}
async function save() {
  if (!teacher.value) return;
  const transfers = selectedItems.value.filter(
    (r) =>
      r.cell.teacher_id &&
      r.cell.teacher_id !== editing.value &&
      r.cell.teacher_id !== teacher.value,
  );
  if (transfers.length) {
    try {
      await ElMessageBox.confirm(
        `选中的${transfers.length}项已有其他教师，将改由${names.value.get(teacher.value)}负责。`,
        "确认调整任课教师",
        { type: "warning" },
      );
    } catch {
      return;
    }
  }
  applyAssignment(current.value, teacher.value, selected.value, editing.value);
  dialog.value = false;
  emit("change");
}
function remove(id: string) {
  applyAssignment(current.value, id, [], id);
  emit("change");
}
watch([keyword, grade], () => {
  page.value = 1;
});
</script>
<template>
  <div class="assignment-board">
    <div class="assignment-view-switch">
      <el-radio-group v-model="view" aria-label="分配方式">
        <el-radio-button value="course">按课程分配</el-radio-button>
        <el-radio-button value="teacher">按教师分配</el-radio-button>
      </el-radio-group>
      <div class="assignment-progress">
        <span
          >安排进度 <strong>{{ assignedCount }}</strong> /
          {{ rows.length }} 项</span
        >
        <el-progress
          :percentage="
            rows.length ? Math.round((assignedCount / rows.length) * 100) : 0
          "
          :show-text="false"
          :stroke-width="6"
        />
      </div>
    </div>
    <aside class="course-sidebar">
      <div class="sidebar-heading">
        <strong>{{ view === "teacher" ? "教师名单" : "课程目录" }}</strong
        ><span
          >{{ view === "teacher" ? teacherList.length : courses.length
          }}{{ view === "teacher" ? "人" : "门" }}</span
        >
      </div>
      <template v-if="view === 'teacher'">
        <el-input
          v-model="teacherSearch"
          clearable
          placeholder="搜索教师姓名或工号"
        />
        <div class="course-nav">
          <button
            v-for="t in teacherList.slice(
              (teacherPage - 1) * 10,
              teacherPage * 10,
            )"
            :key="t.id"
            type="button"
            :class="{ active: t.id === activeTeacher }"
            @click="activeTeacher = t.id"
          >
            <strong>{{ t.name }}</strong
            ><span
              >{{ t.no }} · {{ loads.get(t.id) || 0 }} /
              {{ limit(t.id) }}节／周</span
            >
          </button>
          <el-empty
            v-if="!teacherList.length"
            description="没有符合条件的教师"
            :image-size="65"
          />
        </div>
        <ListPagination
          v-model:current-page="teacherPage"
          :total="teacherList.length"
          :page-size="10"
          layout="total,prev,next"
        />
      </template>
      <template v-else>
        <el-input v-model="search" clearable placeholder="搜索课程" />
        <el-checkbox v-model="onlyPending">只看未分配完成</el-checkbox>
        <div class="course-nav">
          <button
            v-for="c in courses"
            :key="c.id"
            type="button"
            :class="{ active: c.id === activeCourse }"
            @click="activeCourse = c.id"
          >
            <strong>{{ c.name }}</strong
            ><span>{{ c.assigned }} / {{ c.total }} 已安排</span>
            <el-progress
              :percentage="Math.round((c.assigned / c.total) * 100)"
              :show-text="false"
              :stroke-width="4"
            />
          </button>
          <el-empty
            v-if="!courses.length"
            description="没有符合条件的课程"
            :image-size="65"
          />
        </div>
      </template>
    </aside>
    <section class="course-workspace">
      <div
        v-if="view === 'teacher' && chosenTeacher"
        class="teacher-course-selection"
      >
        <span class="teacher-avatar">{{ chosenTeacher.name?.slice(0, 1) }}</span
        ><strong>{{ chosenTeacher.name }}</strong>
        <el-tag
          :type="
            (loads.get(activeTeacher) || 0) > limit(activeTeacher)
              ? 'danger'
              : 'info'
          "
          >本学期总周课时 {{ loads.get(activeTeacher) || 0 }} /
          {{ limit(activeTeacher) }}节</el-tag
        >
        <el-select
          v-model="activeCourse"
          filterable
          placeholder="选择任教课程"
          style="width: 240px"
        >
          <el-option
            v-for="c in courses"
            :key="c.id"
            :value="c.id"
            :label="c.name"
          />
        </el-select>
      </div>
      <template v-if="course">
        <header class="course-header">
          <div>
            <h3>{{ course.name }}</h3>
            <span
              >{{ current.length }}项授课安排 · 待分配
              {{ pending.length }}项</span
            >
          </div>
          <div>
            <el-button v-if="canEditScope" @click="scopeVisible = true"
              >授课对象</el-button
            ><el-button @click="workloadVisible = true">教师工作量</el-button
            ><ActionButton intent="create" @click="open()"
              >分配班级</ActionButton
            >
          </div>
        </header>
        <div v-if="pending.length" class="pending-panel">
          <strong>待分配班级</strong>
          <div>
            <el-tag v-for="r in pending.slice(0, 8)" :key="r.key" type="info"
              >{{ r.class_name
              }}<span v-if="r.cell.target_scope_code !== 'whole_class'"
                >（{{ direction(r) }}）</span
              >
              · {{ r.cell.weekly_periods }}节</el-tag
            >
            <el-button
              v-if="pending.length > 8"
              link
              type="primary"
              @click="open()"
              >另有{{ pending.length - 8 }}项待分配</el-button
            >
          </div>
        </div>
        <div class="erp-list-panel">
          <el-table
            :data="partitions.slice((groupPage - 1) * 10, groupPage * 10)"
            :empty-text="
              view === 'teacher'
                ? '该教师尚未分配本课程班级，点击“分配班级”进行安排'
                : '点击“分配班级”，选择教师并批量勾选班级'
            "
          >
            <el-table-column prop="name" label="任课教师" min-width="130"
              ><template #default="{ row }"
                ><div class="teacher-name">
                  <span class="teacher-avatar">{{ row.name?.slice(0, 1) }}</span
                  ><strong>{{ row.name }}</strong>
                </div></template
              ></el-table-column
            >
            <el-table-column label="负责班级" min-width="260"
              ><template #default="{ row }"
                ><div class="class-tags">
                  <el-tag
                    v-for="r in row.items.slice(0, 4)"
                    :key="r.key"
                    type="info"
                    >{{ r.class_name
                    }}{{
                      r.cell.target_scope_code === "whole_class"
                        ? ""
                        : `（${direction(r)}）`
                    }}
                    · {{ r.cell.weekly_periods }}节</el-tag
                  >
                  <el-button
                    v-if="row.items.length > 4"
                    link
                    type="primary"
                    @click="open(row.id)"
                    >查看全部{{ row.items.length }}项</el-button
                  >
                </div></template
              ></el-table-column
            >
            <el-table-column label="本课程周课时" width="125"
              ><template #default="{ row }"
                ><strong>{{ row.periods }}节</strong></template
              ></el-table-column
            >
            <el-table-column label="本学期总周课时" width="150"
              ><template #default="{ row }"
                ><el-tag :type="row.total > row.max ? 'danger' : 'success'"
                  >{{ row.total }} / {{ row.max }}节</el-tag
                ></template
              ></el-table-column
            >
            <el-table-column label="操作" width="135"
              ><template #default="{ row }"
                ><el-button link type="primary" @click="open(row.id)"
                  >调整</el-button
                ><el-button link type="danger" @click="remove(row.id)"
                  >取消分工</el-button
                ></template
              ></el-table-column
            >
          </el-table>
          <ListPagination
            v-model:current-page="groupPage"
            :total="partitions.length"
            :page-size="10"
            layout="total,prev,pager,next"
          />
        </div>
      </template>
      <el-empty
        v-else
        :description="
          view === 'teacher'
            ? '该教师暂无可分配的课程，请先维护授课能力或本学期开课计划'
            : '请选择需要安排教师的课程'
        "
      />
    </section>
    <el-dialog
      v-model="dialog"
      class="assignment-dialog"
      :title="`${course?.name || ''} · ${editing ? '调整分工' : '分配班级'}`"
      width="min(920px,94vw)"
      append-to-body
    >
      <el-form label-position="top"
        ><el-form-item label="任课教师" required
          ><el-select-v2
            v-model="teacher"
            :disabled="view === 'teacher'"
            :options="teacherOptions"
            filterable
            clearable
            placeholder="输入教师姓名或工号"
            style="width: 100%" /></el-form-item
      ></el-form>
      <div class="picker-summary">
        <span
          >已选 <strong>{{ selected.length }}</strong> 项，共
          <strong>{{ selectedPeriods }}</strong> 节／周</span
        ><el-tag
          v-if="teacher"
          :type="projected > limit(teacher) ? 'danger' : 'info'"
          >分配后教师总周课时 {{ projected }} / {{ limit(teacher) }}节</el-tag
        >
      </div>
      <el-form inline class="erp-query-form"
        ><el-form-item label="年级"
          ><el-select
            v-model="grade"
            clearable
            placeholder="全部年级"
            style="width: 130px"
            ><el-option
              v-for="g in [1, 2, 3]"
              :key="g"
              :value="g"
              :label="`${g}年级`" /></el-select></el-form-item
        ><el-form-item label="班级"
          ><el-input
            v-model="keyword"
            clearable
            placeholder="搜索班级" /></el-form-item
        ><el-form-item
          ><el-checkbox v-model="includeAssigned"
            >允许调整其他教师的班级</el-checkbox
          ></el-form-item
        ></el-form
      >
      <div class="selection-tools">
        <el-button @click="selectVisible">选中筛选结果</el-button
        ><el-button @click="selected = []">清空选择</el-button>
      </div>
      <div class="erp-list-panel">
        <el-checkbox-group v-model="selected" class="class-picker">
          <el-checkbox
            v-for="r in filtered.slice((page - 1) * 12, page * 12)"
            :key="r.key"
            :value="r.key"
            :disabled="disabled(r)"
            ><strong>{{ r.class_name }}</strong
            ><span>{{ direction(r) }} · {{ r.cell.weekly_periods }}节／周</span
            ><small>{{
              r.cell.teacher_id
                ? `当前：${names.get(r.cell.teacher_id) || "原任课教师"}`
                : "尚未分配"
            }}</small></el-checkbox
          > </el-checkbox-group
        ><el-empty
          v-if="!filtered.length"
          description="没有符合条件的班级"
          :image-size="55"
        />
        <ListPagination
          v-model:current-page="page"
          :total="filtered.length"
          :page-size="12"
          layout="total, prev, pager, next"
        />
      </div>
      <template #footer
        ><div class="erp-form-actions">
          <el-button @click="dialog = false">取消</el-button
          ><el-button
            type="primary"
            :disabled="!teacher || (!editing && !selected.length)"
            @click="save"
            >应用分工</el-button
          >
        </div></template
      >
    </el-dialog>
    <el-dialog
      v-model="workloadVisible"
      title="本学期教师工作量"
      width="min(720px,94vw)"
      append-to-body
      ><el-table :data="workloads" max-height="500"
        ><el-table-column prop="name" label="教师" /><el-table-column
          label="总周课时"
          ><template #default="{ row }"
            ><el-tag :type="row.total > row.max ? 'danger' : 'success'"
              >{{ row.total }} / {{ row.max }}节</el-tag
            ></template
          ></el-table-column
        ></el-table
      ><template #footer
        ><el-button @click="workloadVisible = false">关闭</el-button></template
      ></el-dialog
    >
    <el-dialog
      v-model="scopeVisible"
      :title="`${course?.name || ''} · 授课对象`"
      width="min(720px,94vw)"
      append-to-body
      ><el-table :data="current" max-height="450"
        ><el-table-column prop="class_name" label="班级" /><el-table-column
          label="授课对象"
          ><template #default="{ row }"
            ><el-select
              :model-value="
                row.cell.target_scope_code === 'whole_class'
                  ? 'whole_class'
                  : row.cell.class_major_id
              "
              placeholder="选择整班或专业方向"
              @change="changeScope(row, $event)"
              ><el-option label="整班" value="whole_class" /><el-option
                v-for="g in choices.groups.filter(
                  (g: MatrixRecord) => g.class_id === row.row.class_id,
                )"
                :key="g.id"
                :label="g.name"
                :value="g.id" /></el-select></template
        ></el-table-column>
        <el-table-column label="参考人数" width="155"
          ><template #default="{ row }"
            ><el-input-number
              v-model="row.cell.expected_student_count"
              :min="0"
              :max="10000"
              :precision="0"
              :controls="false"
              placeholder="班级人数"
              style="width: 120px"
              @change="emit('change')" /></template
        ></el-table-column> </el-table
      ><template #footer
        ><el-button @click="scopeVisible = false">完成</el-button></template
      ></el-dialog
    >
  </div>
</template>
<style scoped>
.assignment-view-switch {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
  padding: 16px 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  background: var(--el-fill-color-extra-light);
}
.assignment-progress {
  display: flex;
  align-items: center;
  gap: 16px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.assignment-progress strong {
  color: var(--el-color-primary);
  font-size: 18px;
  margin-left: 8px;
}
.assignment-progress :deep(.el-progress) {
  width: 140px;
}
.sidebar-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.sidebar-heading strong {
  font-size: 15px;
}
.sidebar-heading > span {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  background: var(--el-bg-color);
  padding: 3px 9px;
  border-radius: 6px;
}
.teacher-name {
  display: flex;
  align-items: center;
  gap: 10px;
}
.teacher-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  border-radius: 10px;
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  font-weight: 600;
}
.course-workspace {
  min-width: 0;
  border: 1px solid var(--el-border-color-lighter);
  padding: 22px;
  border-radius: 12px;
  background: var(--el-bg-color);
  align-self: start;
  box-shadow: var(--el-box-shadow-lighter);
}
.course-workspace :deep(.el-table th.el-table__cell) {
  background: var(--el-fill-color-extra-light);
  height: 44px;
}
.course-workspace :deep(.el-table .el-table__cell) {
  padding: 14px 0;
}
.course-workspace :deep(.erp-list-panel) {
  overflow: hidden;
  border-radius: 10px;
}
.assignment-dialog :deep(.el-dialog__body) {
  max-height: 68vh;
  overflow: auto;
  padding-right: 8px;
}
.assignment-dialog :deep(.el-dialog__header) {
  padding-bottom: 18px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  margin-bottom: 20px;
}
.teacher-course-selection {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 20px;
}
.assignment-board {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 20px;
}
.course-sidebar {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  padding: 18px;
  align-self: start;
  background: var(--el-fill-color-extra-light);
}
.course-nav {
  max-height: 65vh;
  overflow: auto;
  display: grid;
  gap: 10px;
  margin-top: 14px;
}
.course-nav button {
  text-align: left;
  border: 1px solid transparent;
  background: var(--el-bg-color);
  padding: 14px;
  border-radius: 8px;
  cursor: pointer;
  color: var(--el-text-color-primary);
  transition:
    background 0.18s,
    border-color 0.18s;
  width: 100%;
}
.course-nav button:hover {
  border-color: var(--el-color-primary-light-7);
  background: var(--el-color-primary-light-9);
}
.course-nav button:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}
.course-nav button.active {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  box-shadow: inset 3px 0 0 var(--el-color-primary);
}
.course-nav button strong,
.course-nav button span {
  display: block;
  margin-bottom: 8px;
}
.course-nav button span,
.course-header span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.course-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 14px;
  margin-bottom: 20px;
  flex-wrap: wrap;
}
.course-header h3 {
  margin: 0 0 10px;
  font-size: 20px;
}
.pending-panel {
  padding: 16px 18px;
  border-radius: 8px;
  background: var(--el-fill-color-light);
  border: 1px dashed var(--el-border-color);
  margin-bottom: 20px;
}
.pending-panel > div,
.class-tags {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 10px;
}
.picker-summary {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 14px 16px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
  margin-bottom: 20px;
}
.selection-tools {
  display: flex;
  gap: 8px;
  margin-bottom: 14px;
}
.class-picker {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  padding: 12px;
}
.class-picker .el-checkbox {
  height: auto;
  min-height: 88px;
  margin: 0;
  padding: 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  align-items: flex-start;
  transition:
    background 0.15s,
    border-color 0.15s;
}
.class-picker .el-checkbox.is-checked {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-5);
}
.class-picker .el-checkbox:not(.is-disabled):hover {
  border-color: var(--el-color-primary-light-5);
}
.class-picker .el-checkbox.is-disabled {
  background: var(--el-fill-color-extra-light);
}
.class-picker :deep(.el-checkbox__input) {
  margin-top: 4px;
}
.class-picker :deep(.el-checkbox__label) {
  white-space: normal;
  line-height: 1.6;
}
.class-picker strong,
.class-picker span,
.class-picker small {
  display: block;
}
.class-picker small {
  color: var(--el-text-color-secondary);
}
@media (max-width: 900px) {
  .course-workspace {
    padding: 16px;
  }
  .assignment-progress :deep(.el-progress) {
    width: 90px;
  }
  .assignment-board {
    grid-template-columns: 1fr;
  }
  .course-nav {
    max-height: 220px;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .class-picker {
    grid-template-columns: 1fr;
  }
}
</style>
