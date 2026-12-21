<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { projectLocation } from "./projectNavigation";
import { ElMessage, ElMessageBox } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  useSampleApi,
  type Milestone,
  type MilestoneAction,
  type MilestoneInput,
} from "@plugins/mini/web/src/api/mini";

const props = defineProps<{
  projectId: string;
  canManage: boolean;
  statuses: { value: string; label: string }[];
}>();
const router = useRouter();
const { milestones, listTasks } = useSampleApi();
const api = milestones(props.projectId);
const rows = ref<Milestone[]>([]);
const busy = ref(false);
const failed = ref(false);
const labels = { active: "进行中", submitted: "待验收", accepted: "已验收" };
const statusFilter = ref("");
const visibleRows = computed(() =>
  statusFilter.value
    ? rows.value.filter((row) => row.status_code === statusFilter.value)
    : rows.value,
);
const accepted = computed(
  () => rows.value.filter((row) => row.status_code === "accepted").length,
);
const late = computed(
  () =>
    rows.value.filter((row) => row.status_code === "active" && row.late_days)
      .length,
);
const dialog = ref(false);
const editing = ref<string>();
const form = ref<MilestoneInput>({
  title: "",
  due_date: "",
  acceptance_criteria: "",
  task_ids: [],
});
const choices = ref<Milestone["tasks"]>([]);
const names = ref(new Map<string, string>());
const keyword = ref("");
const page = ref(1);
const total = ref(0);
const searching = ref(false);
let searchId = 0;
function status(code: string) {
  return props.statuses.find((item) => item.value === code)?.label ?? code;
}
function mark(row: unknown) {
  return row as Milestone;
}
function displayTime(value: string) {
  return new Date(value).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    hour12: false,
  });
}
async function load() {
  busy.value = true;
  try {
    const response = await api.list();
    if (response.code !== 0) throw new Error(response.message);
    rows.value = response.data;
    failed.value = false;
  } catch {
    failed.value = true;
  } finally {
    busy.value = false;
  }
}
onMounted(load);
function resetQuery() {
  statusFilter.value = "";
  void load();
}

async function search(next = 1) {
  const request = ++searchId;
  searching.value = true;
  try {
    const response = await listTasks({
      project_id: props.projectId,
      page: next,
      page_size: 10,
      keyword: keyword.value.trim() || undefined,
    });
    if (request !== searchId) return;
    if (response.code !== 0) throw new Error(response.message);
    choices.value = response.data.items;
    for (const item of choices.value) names.value.set(item.id, item.task_name);
    total.value = response.data.total;
    page.value = next;
  } catch {
    if (request !== searchId) return;
    choices.value = [];
    total.value = 0;
    ElMessage.error("任务加载失败，请重新查询");
  } finally {
    if (request === searchId) searching.value = false;
  }
}
function open(row?: Milestone) {
  editing.value = row?.id;
  form.value = {
    title: row?.title ?? "",
    due_date: row?.due_date ?? "",
    acceptance_criteria: row?.acceptance_criteria ?? "",
    task_ids: row?.tasks.map((item) => item.id) ?? [],
    updated_at: row?.updated_at,
  };
  names.value = new Map(row?.tasks.map((item) => [item.id, item.task_name]));
  keyword.value = "";
  choices.value = [];
  total.value = 0;
  dialog.value = true;
  void search();
}
async function change(
  action: () => Promise<{ code: number; message: string }>,
  success: string,
) {
  if (busy.value) return;
  busy.value = true;
  try {
    const result = await action();
    if (result.code !== 0) throw new Error(result.message);
    dialog.value = false;
    ElMessage.success(success);
    await load();
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "操作失败，请刷新后重试",
    );
  } finally {
    busy.value = false;
  }
}
function save() {
  if (
    !form.value.title.trim() ||
    !form.value.due_date ||
    !form.value.acceptance_criteria.trim()
  ) {
    ElMessage.warning("请完整填写名称、计划完成日期和验收标准");
    return;
  }
  void change(() => api.save(form.value, editing.value), "里程碑已保存");
}
async function review(row: Milestone, action: MilestoneAction) {
  const label = { submit: "提交验收", accept: "验收通过", reject: "退回修改" }[
    action
  ];
  let note: string | undefined;
  try {
    if (action === "submit") {
      await ElMessageBox.confirm(
        "确认已达到验收标准并提交「" + row.title + "」？",
        label,
      );
    } else {
      const result = await ElMessageBox.prompt(row.title, label, {
        inputType: "textarea",
        inputPlaceholder:
          action === "reject"
            ? "请填写退回原因"
            : "验收意见（可选），通过后锁定里程碑",
        inputValidator: (value) => {
          if (action === "reject" && !value?.trim()) return "请填写退回原因";
          return (value?.length ?? 0) <= 1000 || "意见最多 1000 字";
        },
        confirmButtonText: label,
      });
      note = result.value?.trim();
    }
  } catch {
    return;
  }
  await change(() => api.review(row, action, note), label + "成功");
}
async function remove(row: Milestone) {
  try {
    await ElMessageBox.confirm(
      "删除里程碑「" + row.title + "」？关联的项目任务将保留。",
      "删除里程碑",
      { type: "warning" },
    );
  } catch {
    return;
  }
  await change(() => api.remove(row), "已删除里程碑");
}
</script>

<template>
  <section v-loading="busy" class="list-page milestones">
    <el-form :inline="true" class="list-filters" @submit.prevent="load">
      <el-form-item label="状态：">
        <el-select v-model="statusFilter" clearable placeholder="全部状态" style="width: 140px">
          <el-option value="active" label="进行中" />
          <el-option value="submitted" label="待验收" />
          <el-option value="accepted" label="已验收" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-button data-list-query="search" type="primary" :icon="useRenderIcon('ri/search-line')" :loading="busy" @click="load">搜索</el-button>
        <el-button data-list-query="reset" :icon="useRenderIcon('ri/refresh-line')" :disabled="busy" @click="resetQuery">重置</el-button>
      </el-form-item>
    </el-form>
    <div class="list-card-toolbar list-card-toolbar-compact">
      <div class="list-card-actions">
        <ActionButton
          v-if="canManage"
          intent="create"
          :disabled="busy"
          @click="open()"
          >新建里程碑</ActionButton
        >
      </div>
      <span v-if="!failed" class="milestone-progress">已验收 {{ accepted }} / {{ rows.length }}</span>
      <el-tag v-if="late" type="danger">{{ late }} 个节点延期</el-tag>
    </div>
    <el-alert
      v-if="failed"
      type="error"
      title="里程碑加载失败，请重新加载"
      :closable="false"
    />
    <el-table
      v-else
      :data="visibleRows"
      row-key="id"
      :empty-text="busy ? '加载中' : '暂无里程碑'"
      :header-cell-style="{
        background: 'var(--el-fill-color-light)',
        color: 'var(--el-text-color-primary)',
      }"
    >
      <el-table-column type="expand">
        <template #default="{ row }">
          <strong>验收标准</strong>
          <p>{{ row.acceptance_criteria }}</p>
          <template v-if="row.tasks.length">
            <el-progress
              :percentage="Math.round((100 * row.done) / row.tasks.length)"
              :stroke-width="7"
            />
            <button
              v-for="task in row.tasks"
              :key="task.id"
              class="task"
              @click="
                router.push(projectLocation(router, projectId, 'list', { task_id: task.id }))
              "
            >
              <span>{{ task.task_name }}</span
              ><el-tag size="small" type="info">{{
                status(task.status_code)
              }}</el-tag>
            </button>
          </template>
          <small v-else>未关联任务，按验收标准人工确认</small>
          <p v-if="row.submitted_at">
            提交验收 · {{ displayTime(row.submitted_at) }}
          </p>
          <p v-if="row.reviewed_at">
            {{ row.status_code === "accepted" ? "验收通过" : "上次退回" }} ·
            {{ displayTime(row.reviewed_at) }} {{ row.review_note }}
          </p>
        </template>
      </el-table-column>
      <el-table-column prop="title" label="里程碑" min-width="180" show-overflow-tooltip />
      <el-table-column prop="due_date" label="计划完成" width="130" />
      <el-table-column label="状态" width="110">
        <template #default="{ row }">
          <el-tag
            :type="
              row.status_code === 'accepted'
                ? 'success'
                : row.status_code === 'submitted'
                  ? 'warning'
                  : 'primary'
            "
            >{{ labels[row.status_code] }}</el-tag
          >
        </template>
      </el-table-column>
      <el-table-column label="延期" width="120">
        <template #default="{ row }">
          <el-tag v-if="row.late_days" type="danger" effect="plain"
            >{{ row.submitted_at ? "逾期提交" : "已延期" }}
            {{ row.late_days }} 天</el-tag
          >
          <span v-else>—</span>
        </template>
      </el-table-column>
      <el-table-column label="任务进度" width="120">
        <template #default="{ row }">{{
          row.tasks.length ? row.done + " / " + row.tasks.length : "未关联"
        }}</template>
      </el-table-column>
      <el-table-column v-if="canManage" label="操作" width="260" fixed="right" align="center">
        <template #default="{ row }">
          <template v-if="row.status_code === 'active'">
            <el-button link type="danger" @click="remove(mark(row))">删除</el-button>
            <el-button link type="primary" @click="open(mark(row))">编辑</el-button>
            <el-button
              link
              type="primary"
              :disabled="row.done !== row.tasks.length"
              @click="review(mark(row), 'submit')"
              >提交验收</el-button
            >
          </template>
          <template v-if="row.status_code === 'submitted'">
            <el-button link @click="review(mark(row), 'reject')">退回修改</el-button>
            <el-button
              link
              type="primary"
              :disabled="row.done !== row.tasks.length"
              @click="review(mark(row), 'accept')"
              >验收通过</el-button
            >
          </template>
        </template>
      </el-table-column>
    </el-table>
    <el-dialog
      v-model="dialog"
      :title="editing ? '编辑里程碑' : '新建里程碑'"
      width="min(660px,96vw)"
      top="6vh"
      :close-on-click-modal="false"
      :show-close="!busy"
      :close-on-press-escape="!busy"
      destroy-on-close
    >
      <el-form label-position="top" :disabled="busy">
        <el-form-item label="里程碑名称" required
          ><el-input v-model="form.title" maxlength="128"
        /></el-form-item>
        <el-form-item label="计划完成日期" required
          ><el-date-picker v-model="form.due_date" value-format="YYYY-MM-DD"
        /></el-form-item>
        <el-form-item label="验收标准" required
          ><el-input
            v-model="form.acceptance_criteria"
            type="textarea"
            :rows="3"
            maxlength="2000"
            show-word-limit
        /></el-form-item>
        <el-form-item :label="'关联任务（' + form.task_ids.length + '）'">
          <div class="selected">
            <el-tag
              v-for="id in form.task_ids"
              :key="id"
              closable
              @close="
                form.task_ids = form.task_ids.filter((item) => item !== id)
              "
              >{{ names.get(id) }}</el-tag
            >
          </div>
          <el-input
            v-model="keyword"
            placeholder="搜索当前项目的任务"
            clearable
            @keyup.enter.prevent="search()"
            @clear="search()"
          >
            <template #append
              ><el-button @click="search()">搜索</el-button></template
            >
          </el-input>
        </el-form-item>
        <el-checkbox-group
          v-model="form.task_ids"
          v-loading="searching"
          :max="500"
          class="choices"
        >
          <el-checkbox v-for="task in choices" :key="task.id" :value="task.id">
            {{ task.task_name }} · {{ status(task.status_code) }}
          </el-checkbox>
        </el-checkbox-group>
        <p v-if="!searching && !choices.length">暂无匹配任务</p>
        <ListPagination
          v-if="total > 10"
          :current-page="page"
          :page-size="10"
          :total="total"
          layout="total, prev, pager, next"
          @current-change="search"
        />
      </el-form>
      <div class="erp-form-actions">
        <el-button :disabled="busy" @click="dialog = false">取消</el-button>
        <el-button type="primary" :loading="busy" @click="save">保存</el-button>
      </div>
    </el-dialog>
  </section>
</template>
<style scoped>
.selected,
.task {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
p {
  white-space: pre-wrap;
  line-height: 1.7;
  margin: 6px 0 12px;
}
small,
p {
  color: var(--el-text-color-regular);
}
summary {
  margin-top: 10px;
  cursor: pointer;
  color: var(--el-color-primary);
}
.task {
  width: 100%;
  justify-content: space-between;
  text-align: left;
  padding: 10px 0;
  cursor: pointer;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.task:hover {
  color: var(--el-color-primary);
}
.choices {
  display: grid;
  max-height: 210px;
  overflow: auto;
  min-height: 32px;
}
.choices :deep(.el-checkbox) {
  height: auto;
  min-height: 32px;
  white-space: normal;
  overflow-wrap: anywhere;
}
.selected {
  max-height: 110px;
  overflow: auto;
  margin-bottom: 8px;
}
.selected :deep(.el-tag) {
  max-width: 100%;
}
.selected :deep(.el-tag__content) {
  overflow: hidden;
  text-overflow: ellipsis;
}
.milestone-progress {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
:deep(.el-table) {
  width: 100%;
}
</style>
