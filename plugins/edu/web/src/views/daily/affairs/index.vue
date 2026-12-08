<template>
  <ReListPresentation>
  <div class="daily-page logs-page list-page list-presentation-container">
    <PureTableBar
      title="班务日志"
      :columns="columns"
      table-key="student-class-logs"
      @refresh="refresh"
    >
      <template #buttons>
        <el-button v-if="hasPerms('todo:create')" @click="todoVisible = true">创建待办</el-button>
        <el-button
          data-list-action="create"
          v-if="can('create')"
          type="primary"
          @click="openForm()"
          >新增</el-button
        >
      </template>
      <template v-slot="{ size, dynamicColumns }">
        <el-form :inline="true" :model="query" class="search-form list-filters">
          <el-form-item label="关键字">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入标题 / 学生 / 班主任"
              class="w-50!"
              @keyup.enter="onSearch"
            />
          </el-form-item>
          <el-form-item label="班级">
            <el-select
              v-model="query.class_name"
              clearable
              placeholder="请选择班级"
              class="w-45!"
            >
              <el-option
                v-for="item in classOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="日期">
            <el-date-picker
              v-model="dates"
              type="daterange"
              value-format="YYYY-MM-DD"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
            />
          </el-form-item>
          <el-form-item label="类型">
            <el-select
              v-model="query.log_type"
              clearable
              placeholder="请选择类型"
              class="w-32!"
            >
              <el-option
                v-for="item in typeOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-select v-model="query.status_code" clearable placeholder="请选择状态" class="w-40!">
              <el-option label="待约谈 / 待跟进" value="pending" />
              <el-option label="已完成" value="completed" />
              <el-option label="已取消" value="cancelled" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button data-list-query="search" type="primary" @click="onSearch"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetQuery"
              >重置</el-button
            >
          </el-form-item>
        </el-form>

        <ReListTable
          list-key="index-0"
          engine="pure"
          :list-refresh="onSearch"
          stripe
          adaptive
          align-whole="center"
          row-key="id"
          showOverflowTooltip
          :size="size"
          :data="pagedRows"
          :loading="loading"
          :columns="dynamicColumns"
          :pagination="pagination"
          :paginationSmall="size === 'small'"
          :header-cell-style="tableHeaderStyle"
          @page-size-change="onPageSizeChange"
          @page-current-change="onPageCurrentChange"
        >
          <template #status="{ row }">
            <el-tag :type="row.status_code === 'completed' ? 'success' : row.is_overdue ? 'danger' : 'info'" size="small">
              {{ row.status_label || '已完成' }}{{ row.is_overdue ? ' · 已逾期' : '' }}
            </el-tag>
          </template>
          <template #assignees="{ row }">{{ row.assignee_names?.join('、') || '—' }}</template>
          <template #photos="{ row }">
            <el-button
              data-action="view"
              v-if="row.photos?.length && can('detail')"
              link
              type="primary"
              @click="openDetail(row)"
              >查看 {{ row.photos.length }} 张</el-button
            >
            <span v-else-if="row.photos?.length"
              >{{ row.photos.length }} 张</span
            >
            <span v-else>—</span>
          </template>
          <template #parent_visible="{ row }">
            <span v-if="row.row_kind === 'todo'">—</span>
            <el-tag
              v-else
              :type="row.parent_visible ? 'success' : 'info'"
              effect="plain"
              size="small"
            >
              {{ row.parent_visible ? "已发布" : "未发布" }}
            </el-tag>
          </template>
          <template #operation="{ row }">
            <template v-if="row.row_kind === 'todo'">
              <el-button v-if="row.can_handle" link type="primary"
                :loading="openingTodoId === row.todo_id" :disabled="!!openingTodoId"
                @click="openTodo(row)">填写记录</el-button>
              <el-button v-else-if="row.log_id && can('detail')" link type="primary" @click="openTodoRecord(row)">查看记录</el-button>
              <span v-else>{{ row.status_code === 'pending' ? '等待办理人处理' : '暂无可查看记录' }}</span>
            </template>
            <template v-else>
            <el-button
              data-action="view"
              v-if="can('detail')"
              link
              type="primary"
              @click="openDetail(row)"
              >详情</el-button
            >
            <el-button
              :data-action="row.parent_visible ? 'warning' : 'success'"
              v-if="can('publish')"
              link
              :type="row.parent_visible ? 'warning' : 'success'"
              @click="toggleParentPublish(row)"
            >
              {{ row.parent_visible ? "撤回家长" : "发布家长" }}
            </el-button>
            <el-button
              data-list-action="edit"
              v-if="can('update') && can('detail')"
              link
              type="primary"
              @click="openForm(row)"
              >编辑</el-button
            >
            <el-button
              data-list-action="delete"
              v-if="can('delete')"
              link
              type="danger"
              @click="removeLog(row)"
              >删除</el-button
            >
            </template>
          </template>
        </ReListTable>
      </template>
    </PureTableBar>

    <el-dialog
      v-model="formVisible"
      :title="form.id ? '编辑班务日志' : '新增班务日志'"
      width="640px"
      destroy-on-close
    >
      <el-form label-width="96px">
        <el-form-item label="日期" required>
          <el-date-picker
            v-model="form.date"
            value-format="YYYY-MM-DD"
            class="w-full!"
            @change="loadStudents()"
          />
        </el-form-item>
        <el-form-item label="类型" required>
          <el-select v-model="form.log_type" class="w-full">
            <el-option
              v-for="item in typeOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="标题" required>
          <el-input v-model="form.title" placeholder="如：个别谈话、周末家访" />
        </el-form-item>
        <el-form-item label="班级" required>
          <el-select
            v-model="form.class_name"
            class="w-full"
            @change="loadStudents()"
          >
            <el-option
              v-for="item in classOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="学生" :required="['访谈', '团委谈心谈话'].includes(form.log_type)">
          <el-select
            v-model="form.student_name"
            clearable
            filterable
            class="w-full"
            :placeholder="['访谈', '团委谈心谈话'].includes(form.log_type) ? '请选择访谈学生' : '班级活动可不选'"
          >
            <el-option
              v-for="item in studentOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="记录人" required>
          <el-input v-model="form.teacher" readonly />
        </el-form-item>
        <el-form-item label="内容" required>
          <el-input
            v-model="form.content"
            type="textarea"
            :rows="4"
            placeholder="经过、谈话要点、家长反馈"
          />
        </el-form-item>
        <el-form-item label="发布家长">
          <el-switch
            v-model="form.parent_visible"
            :disabled="!can('publish')"
            active-text="发布给家长"
            inactive-text="仅内部"
          />
          <p class="publish-hint">
            发布后由接口发一条消息：绑定了学生就发给该生家长，没有绑定学生就发给本班家长。
          </p>
        </el-form-item>
        <el-form-item v-if="['访谈', '团委谈心谈话'].includes(form.log_type)" label="画像">
          <el-checkbox v-model="form.can_use_in_portrait">纳入学生画像</el-checkbox>
        </el-form-item>
        <el-form-item v-if="form.parent_visible" label="家长摘要">
          <el-input
            v-model="form.parent_summary"
            type="textarea"
            :rows="3"
            placeholder="家长可见内容"
          />
        </el-form-item>
        <el-form-item label="现场照片（选填）">
          <el-upload
            v-model:file-list="uploadFiles"
            action="#"
            list-type="picture-card"
            :auto-upload="false"
            :limit="6"
            :on-exceed="
              () =>
                message('最多上传 6 张照片，每张不超过 10 MB', {
                  type: 'warning',
                })
            "
            multiple
            accept="image/jpeg,image/png,image/webp,image/jpg"
          >
            <span>拍照/上传</span>
          </el-upload>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="formVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" @click="submitForm"
          >保存</el-button
        >
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" title="班务日志详情" size="520px">
      <template v-if="current">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="编号">{{
            current.id
          }}</el-descriptions-item>
          <el-descriptions-item label="日期">{{
            current.date
          }}</el-descriptions-item>
          <el-descriptions-item label="类型">{{
            current.log_type
          }}</el-descriptions-item>
          <el-descriptions-item label="标题">{{
            current.title
          }}</el-descriptions-item>
          <el-descriptions-item label="班级">{{
            current.class_name
          }}</el-descriptions-item>
          <el-descriptions-item label="学生">{{
            current.student_name || "—"
          }}</el-descriptions-item>
          <el-descriptions-item label="记录人">{{
            current.teacher
          }}</el-descriptions-item>
          <el-descriptions-item v-if="!['访谈', '团委谈心谈话'].includes(current.log_type) || current.content" label="内容">{{
            current.content
          }}</el-descriptions-item>
          <el-descriptions-item label="家长可见">{{
            current.parent_visible ? "已发布" : "未发布"
          }}</el-descriptions-item>
          <el-descriptions-item
            v-if="current.parent_visible"
            label="家长摘要"
            >{{
              current.parent_summary || current.content
            }}</el-descriptions-item
          >
          <el-descriptions-item
            v-if="current.parent_visible"
            label="发布时间"
            >{{ current.published_at || "—" }}</el-descriptions-item
          >
          <el-descriptions-item label="照片">
            <div v-if="current.photos?.length" class="detail-photos">
              <el-image
                v-for="(photo, index) in current.photos"
                :key="`${current.id}-d-${index}`"
                :src="photo.url"
                :preview-src-list="current.photos.map((item) => item.url)"
                :initial-index="Number(index)"
                fit="cover"
                preview-teleported
                class="detail-thumb"
              />
            </div>
            <span v-else>暂无</span>
          </el-descriptions-item>
        </el-descriptions>
      </template>
      <template #footer>
        <el-button
          :data-action="current.parent_visible ? 'warning' : 'success'"
          v-if="current && can('publish')"
          :type="current.parent_visible ? 'warning' : 'primary'"
          @click="toggleParentPublish(current)"
        >
          {{ current.parent_visible ? "撤回家长可见" : "发布给家长" }}
        </el-button>
      </template>
      <InterviewPortraitSummary
        v-if="current && ['访谈', '团委谈心谈话'].includes(current.log_type)"
        :log-id="current.id"
        :active="detailVisible"
        :offer="offerPortrait"
        @loaded="current = $event"
      />
    </el-drawer>
  </div>

  <ClassTodoDialog v-model="todoVisible" @created="todoCreated" />
  </ReListPresentation>
</template>

<script setup lang="ts">
import {
  toUploadFiles,
  uploadSelectedFiles,
} from "@plugins/edu/web/src/api/eduFile";
import InterviewPortraitSummary from "./InterviewPortraitSummary.vue";
import ClassTodoDialog from "./ClassTodoDialog.vue";
import { useRoute } from "vue-router";
import { getTodo } from "@/api/todo";
import { reactive, ref, onMounted, watch } from "vue";
import { useDutyReviewSource } from "@plugins/edu/web/src/utils/dutyReviewSource";
import { ElMessageBox, type UploadUserFile } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar/index";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import {
  logOptions,
  logStudents,
  listLogs,
  getLog,
  saveLog,
  publishLog,
  deleteLog,
  type ClassLog,
  type ClassLogType,
  type Option,
  type Photo,
} from "@plugins/edu/web/src/api/eduClassLog";

defineOptions({ name: "DailyClassAffairs" });
const todoVisible = ref(false);
function todoCreated() {
  resetQuery();
}
const openingTodoId = ref("");
async function openTodo(row: ClassLog) {
  if (!row.todo_id || openingTodoId.value) return;
  openingTodoId.value = row.todo_id;
  try {
    const { data } = await getTodo(row.todo_id);
    const target = data.targets?.web || data.path;
    if (!target) {
      message(data.web_unavailable_reason || "待办已结束或当前无权查看", { type: "warning" });
      return;
    }
    const url = new URL(target, window.location.origin);
    if (url.origin !== window.location.origin || url.pathname !== "/students/tasks") {
      message("待办办理地址无效", { type: "warning" });
      return;
    }
    await openTodoEntry(Object.fromEntries(url.searchParams));
  } catch (error) {
    report(error);
  } finally {
    openingTodoId.value = "";
  }
}
function openTodoRecord(row: ClassLog) {
  if (row.log_id) return openDetail({ id: row.log_id } as ClassLog);
}
const todoRoute = useRoute();
const activeTodoId = ref("");
const can = (action: string) => hasPerms(`class_log:${action}`);
const todayText = () => new Date().toLocaleDateString("sv-SE");
const typeOptions = [
  "访谈",
  "团委谈心谈话",
  "催促缴费",
  "家访",
  "主题班会",
  "催促早起",
  "陪同跑操",
  "带领早读",
  "自习课守堂",
  "管理午休",
  "校园安全巡查",
  "寝室卫生检查",
  "违禁物品清查",
  "安全教育",
  "安全隐患排查",
  "其他",
].filter(value => value !== "团委谈心谈话" || hasPerms("class_log:league_interview")).map((value) => ({
  value,
  label: value,
}));
const classOptions = ref<Option[]>([]),
  studentOptions = ref<Option[]>([]);
const recorder = ref("");
const rows = ref<ClassLog[]>([]);
const pagedRows = rows;
const loading = ref(false),
  saving = ref(false);
const formVisible = ref(false),
  detailVisible = ref(false);
const current = ref<ClassLog | null>(null);
const offerPortrait = ref(false);
const uploadFiles = ref<UploadUserFile[]>([]);
const query = reactive({ keyword: "", class_name: "", log_type: "", status_code: "" });
const dates = ref<string[]>([]);
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true,
});
const blankForm = () => ({
  id: "",
  version: 1,
  date: todayText(),
  log_type: "访谈" as ClassLogType,
  title: "",
  class_name: "",
  student_name: "",
  teacher: recorder.value,
  content: "",
  parent_summary: "",
  parent_visible: false,
  can_use_in_portrait: true,
});
const form = reactive(blankForm());
const tableHeaderStyle = {
  background: "var(--el-fill-color-light)",
  color: "var(--el-text-color-primary)",
};
const columns: TableColumnList = [
  { prop: "date", label: "日期", width: 110 },
  { prop: "log_type", label: "类型", width: 100 },
  { prop: "title", label: "标题", minWidth: 200 },
  { prop: "class_name", label: "班级", minWidth: 150 },
  { prop: "student_name", label: "学生", width: 100 },
  { label: "状态", width: 130, slot: "status" },
  { prop: "source_label", label: "来源", width: 100 },
  { label: "办理人", minWidth: 110, slot: "assignees" },
  { prop: "due_at", label: "截止时间", minWidth: 160 },
  { prop: "teacher", label: "记录人", width: 90 },
  { label: "家长可见", width: 100, slot: "parent_visible" },
  { label: "照片", width: 100, slot: "photos" },
  { prop: "created_at", label: "记录时间", minWidth: 150 },
  { label: "操作", width: 260, fixed: "right", slot: "operation" },
];
const report = (error: unknown) =>
  message(getHttpErrorMessage(error, "班务日志操作失败"), { type: "error" });
let requestNo = 0;
async function refresh() {
  const request = ++requestNo;
  loading.value = true;
  try {
    const { data } = await listLogs({
      keyword: query.keyword,
      class_id: query.class_name,
      date_from: dates.value?.[0],
      date_to: dates.value?.[1],
      log_type: query.log_type,
      status_code: query.status_code,
      include_todos: true,
      page: pagination.currentPage,
      page_size: pagination.pageSize,
    });
    if (request === requestNo) {
      rows.value = data.items;
      pagination.total = data.total;
    }
  } catch (error) {
    report(error);
  } finally {
    if (request === requestNo) loading.value = false;
  }
}
function onSearch() {
  pagination.currentPage = 1;
  refresh();
}
function resetQuery() {
  Object.assign(query, { keyword: "", class_name: "", log_type: "", status_code: "" });
  dates.value = [];
  onSearch();
}
function onPageSizeChange(value: number) {
  pagination.pageSize = value;
  onSearch();
}
function onPageCurrentChange(value: number) {
  pagination.currentPage = value;
  refresh();
}
let rosterRequest = 0;
async function loadStudents(clear = true) {
  const request = ++rosterRequest;
  if (clear) form.student_name = "";
  studentOptions.value = [];
  if (!form.class_name || !form.date) return;
  try {
    const { data } = await logStudents(form.class_name, form.date);
    if (request === rosterRequest) studentOptions.value = data;
  } catch (error) {
    report(error);
  }
}
async function openForm(
  row?: ClassLog,
  preset: Partial<ReturnType<typeof blankForm>> = {},
  todoId = "",
) {
  try {
    activeTodoId.value = "";
    if (row) {
      const { data } = await getLog(row.id);
      Object.assign(form, data, {
        class_name: data.class_id,
        student_name: data.student_id || "",
      });
      uploadFiles.value = toUploadFiles(data.photos as any);
      if (!classOptions.value.some((c) => c.value === data.class_id))
        classOptions.value.push({
          value: data.class_id,
          label: data.class_name,
        });
    } else {
      Object.assign(form, blankForm(), {
        class_name: query.class_name || classOptions.value[0]?.value || "",
        ...preset,
      });
      uploadFiles.value = [];
    }
    await loadStudents(false);
    activeTodoId.value = todoId;
    formVisible.value = true;
  } catch (error) {
    report(error);
  }
}
async function submitForm() {
  if (saving.value) return;
  const missing = [
    !form.date && "日期",
    !form.log_type && "类型",
    !form.title.trim() && "标题",
    !form.class_name && "班级",
    ["访谈", "团委谈心谈话"].includes(form.log_type) && !form.student_name && "访谈学生",
    !form.content.trim() && "内容",
  ].filter(Boolean);
  if (missing.length) {
    message(`请填写必填字段：${missing.join("、")}`, { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    // 照片先直传到文件中心（场景 class_log_photo），日志只提交文件 ID
    const photo_ids = await uploadSelectedFiles(
      uploadFiles.value,
      "class_log_photo",
    );
    const saved = await saveLog(
      {
        class_id: form.class_name,
        student_id: form.student_name || null,
        date: form.date,
        log_type: form.log_type,
        title: form.title,
        content: form.content,
        parent_summary: form.parent_summary,
        parent_visible: form.parent_visible,
        can_use_in_portrait: form.can_use_in_portrait,
        photo_ids,
        ...(activeTodoId.value ? { todo_id: activeTodoId.value } : {}),
        ...(form.id ? { expected_version: form.version } : {}),
      },
      form.id,
    );
    formVisible.value = false;
    activeTodoId.value = "";
    if (
      ["访谈", "团委谈心谈话"].includes(saved.data.log_type) &&
      saved.data.student_id &&
      can("detail")
    ) {
      current.value = saved.data;
      offerPortrait.value = true;
      detailVisible.value = true;
    }
    message(saved.data.notice ? householdText(saved.data) : "班务日志已保存", {
      type: "success",
    });
    await refresh();
  } catch (error) {
    report(error);
  } finally {
    saving.value = false;
  }
}
async function openDetail(row: ClassLog) {
  offerPortrait.value = false;
  try {
    current.value = (await getLog(row.id)).data;
    detailVisible.value = true;
  } catch (error) {
    report(error);
  }
}
function householdText(row: ClassLog) {
  if (!row.parent_visible)
    return "已撤回家校动态，已经发出的消息仍留在家长消息里";
  if (row.notice === "sent") return `已发送给 ${row.recipients || 0} 位家长`;
  if (row.notice === "duplicate") return "这条日志此前已通知过家长";
  if (row.notice === "no_account")
    return "已关联家长，但家长暂无可用登录账号，站内消息无法送达";
  if (row.notice === "unbound") return "没有已绑定的家长";
  if (row.notice === "unavailable") return "班务通知尚未启用";
  return "已发布给家长";
}
async function toggleParentPublish(row: ClassLog) {
  if (saving.value) return;
  saving.value = true;
  try {
    const { data } = await publishLog(row);
    if (current.value?.id === row.id) current.value = data;
    message(householdText(data), { type: "success" });
    await refresh();
  } catch (error) {
    report(error);
  } finally {
    saving.value = false;
  }
}
async function removeLog(row: ClassLog) {
  try {
    await ElMessageBox.confirm(`确定删除“${row.title}”？`, "删除班务日志", {
      confirmButtonClass: "app-button-danger",
      type: "warning"
    });
    await deleteLog(row);
    if (rows.value.length === 1 && pagination.currentPage > 1)
      pagination.currentPage--;
    await refresh();
    message("已删除班务日志", { type: "success" });
  } catch (error) {
    if (error !== "cancel" && error !== "close") report(error);
  }
}
let reviewEntry: Record<string, string> | null = null;
async function openReviewEntry() {
  const entry = reviewEntry;
  reviewEntry = null;
  if (!entry) return;
  if (!can("create")) {
    message("当前账号没有填写班务日志的权限，请联系管理员分配权限", {
      type: "warning",
    });
    return;
  }
  const type = typeOptions.find((item) => item.value === entry.log_type)
    ?.value as ClassLogType | undefined;
  if (!type) return;
  await openForm(undefined, {
    date: entry.entry_date || entry.date || todayText(),
    log_type: type,
    class_name: entry.class_id || "",
    title: entry.entry_title || `${type}工作记录`,
  });
}
useDutyReviewSource(
  (params) => {
    Object.assign(query, {
      class_name: params.class_id || "",
      log_type: params.log_type || "",
      keyword: "",
    });
    dates.value = [params.date_from || "", params.date_to || ""];
    pagination.currentPage = 1;
    reviewEntry = params.open_create === "1" ? params : null;
  },
  async () => {
    await refresh();
    await openReviewEntry();
  },
);
onMounted(async () => {
  try {
    const { data } = await logOptions();
    classOptions.value = data.classes;
    recorder.value = data.recorder;
  } catch (error) {
    report(error);
  }
  await refresh();
  await openReviewEntry();
  await openTodoEntry();
});
watch([() => todoRoute.query.todo_id, () => todoRoute.query.log_id], () => void openTodoEntry());
async function openTodoEntry(entry = todoRoute.query) {
  if (typeof entry.log_id === "string") {
    activeTodoId.value = "";
    formVisible.value = false;
    await openDetail({ id: entry.log_id } as ClassLog);
    return;
  }
  if (typeof entry.todo_id !== "string" || entry.open_create !== "1") return;
  if (!can("create")) return;
  detailVisible.value = false;
  await openForm(undefined, {
    date: typeof entry.date === "string" ? entry.date : todayText(),
    class_name: String(entry.class_id || ""),
    student_name: String(entry.student_id || ""),
    log_type: entry.log_type === "催促缴费" ? "催促缴费" : entry.log_type === "家访" ? "家访" : entry.log_type === "团委谈心谈话" ? "团委谈心谈话" : "访谈",
    title: typeof entry.title === "string" ? entry.title
      : entry.log_type === "催促缴费" ? "学费催缴跟进" : "本月约谈记录"
  }, entry.log_type === "访谈" || entry.log_type === "家访" || entry.log_type === "团委谈心谈话" ? entry.todo_id : "");
  // 保留待办地址，避免 fullPath 变化重建页面并销毁刚打开的表单。
}
</script>

<style scoped>
.daily-page {
  padding: 18px;
}

.search-form {
  margin-bottom: 4px;
}

.w-full {
  width: 100%;
}

.photo-cell,
.detail-photos {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  justify-content: center;
}

.thumb,
.detail-thumb {
  width: 40px;
  height: 40px;
  border-radius: 4px;
}

.detail-thumb {
  width: 72px;
  height: 72px;
}

.publish-hint {
  width: 100%;
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
</style>
