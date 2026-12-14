<template>
  <ReListPresentation>
  <div class="daily-page incident-page list-page list-presentation-container">
    <PureTableBar
      :title="pageTitle"
      :columns="columns"
      table-key="student-safety-incidents"
      @refresh="refresh"
    >
      <template #buttons>
        <el-button data-action="primary" v-if="can('create')" type="primary" @click="openForm()"
          >{{ hazard ? "登记隐患" : "登记事件" }}</el-button
        >
      </template>
      <template v-slot="{ size, dynamicColumns }">
        <el-form :inline="true" :model="query" class="search-form list-filters">
          <el-form-item label="关键字">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入标题 / 学生 / 地点"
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
          <el-form-item label="类型">
            <el-select
              v-model="query.category"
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
          <el-form-item label="状态">
            <el-select
              v-model="query.status"
              clearable
              placeholder="请选择状态"
              class="w-32!"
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
          <template #students="{ row }">
            {{ row.student_names.join("、") || "—" }}
          </template>
          <template #status="{ row }">
            <el-tag :type="statusType(row.status)" effect="plain">{{
              row.status
            }}</el-tag>
          </template>
          <template #operation="{ row }">
            <el-button
              data-action="view"
              v-if="can('detail')"
              link
              type="primary"
              @click="openDetail(row)"
              >详情</el-button
            >
            <el-button
              data-action="primary"
              v-if="canProcess(row)"
              link
              type="success"
              @click="openProcess(row)"
              >处理</el-button
            >
          </template>
        </ReListTable>
      </template>
    </PureTableBar>

    <el-dialog
      v-model="formVisible"
      :title="`登记${pageTitle}`"
      width="640px"
      destroy-on-close
    >
      <el-form label-width="96px">
        <el-form-item label="发生时间" required>
          <el-date-picker
            v-model="form.happened_at"
            type="datetime"
            value-format="YYYY-MM-DD HH:mm"
            class="w-full!"
            @change="loadStudents()"
          />
        </el-form-item>
        <el-form-item label="事件类型" required>
          <el-select v-model="form.category" class="w-full">
            <el-option
              v-for="item in typeOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="标题" required>
          <el-input v-model="form.title" :placeholder="hazard ? '如：实训楼安全通道堆放杂物' : '如：实训楼学生打架'" />
        </el-form-item>
        <el-form-item label="班级" :required="!hazard">
          <el-select
            v-model="form.class_name"
            :clearable="hazard"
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
        <el-form-item v-if="!hazard || form.class_name" label="涉及学生" :required="!hazard">
          <el-select
            v-model="form.student_names"
            multiple
            filterable
            class="w-full"
            placeholder="可多选"
          >
            <el-option
              v-for="item in studentOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="地点" required>
          <el-input
            v-model="form.location"
            placeholder="校区 / 楼栋 / 具体位置"
          />
        </el-form-item>
        <el-form-item label="经过" required>
          <el-input v-model="form.description" type="textarea" :rows="4" />
        </el-form-item>
        <el-form-item label="上报人" required>
          <el-input v-model="form.reporter" readonly />
        </el-form-item>
        <el-form-item v-if="!hazard" label="画像"><el-checkbox v-model="form.can_use_in_portrait">纳入学生画像</el-checkbox></el-form-item>
        <el-form-item label="现场照片">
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
          >提交上报</el-button
        >
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" :title="`${pageTitle}详情`" size="560px">
      <template v-if="current">
        <el-steps
          :active="statusIndex(current.status)"
          finish-status="success"
          align-center
          class="mb-5"
        >
          <el-step title="已上报" />
          <el-step title="处置中" />
          <el-step title="待验收" />
          <el-step title="已处置" />
        </el-steps>
        <el-descriptions :column="1" border>
          <el-descriptions-item label="编号">{{
            current.id
          }}</el-descriptions-item>
          <el-descriptions-item label="发生时间">{{
            current.happened_at
          }}</el-descriptions-item>
          <el-descriptions-item label="类型">{{
            current.category
          }}</el-descriptions-item>
          <el-descriptions-item label="标题">{{
            current.title
          }}</el-descriptions-item>
          <el-descriptions-item label="班级">{{
            current.class_name || "—"
          }}</el-descriptions-item>
          <el-descriptions-item label="学生">{{
            current.student_names.join("、")
          }}</el-descriptions-item>
          <el-descriptions-item label="地点">{{
            current.location
          }}</el-descriptions-item>
          <el-descriptions-item label="经过">{{
            current.description
          }}</el-descriptions-item>
          <el-descriptions-item label="上报人">{{
            current.reporter
          }}</el-descriptions-item>
          <el-descriptions-item label="处理记录">{{
            current.process_note || "—"
          }}</el-descriptions-item>
          <el-descriptions-item v-if="!hazard" label="已通知家长">{{
            current.parent_contacted ? "是" : "否"
          }}</el-descriptions-item>
          <el-descriptions-item label="处置结果">{{
            current.result || "—"
          }}</el-descriptions-item>
          <el-descriptions-item label="照片">
            <div v-if="current.photos?.length" class="detail-photos">
              <el-image
                v-for="(photo, index) in current.photos"
                :key="`${current.id}-${index}`"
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
        <h4 class="mt-4 mb-3">办理记录</h4>
        <ReListTable
          list-key="index-1"
          :list-controls="false"
          :data="current.actions || []"
          size="small"
        >
          <el-table-column prop="created_at" label="时间" min-width="155" />
          <el-table-column prop="to_status" label="状态" width="85" />
          <el-table-column prop="actor_name" label="办理人" width="85" />
          <el-table-column prop="note" label="处理说明" min-width="150" />
          <el-table-column prop="result" label="处置结果" min-width="150" />
        </ReListTable>
      </template>
      <template #footer>
        <el-button
          data-action="view"
          v-if="!hazard && (current && (can('process') || can('accept')))"
          @click="tellParent(current)"
          >通知家长</el-button
        >
        <el-button
          data-action="primary"
          v-if="current && canProcess(current)"
          type="primary"
          @click="openProcess(current)"
          >处理至{{ nextStatus[current.status] }}</el-button
        >
      </template>
    </el-drawer>

    <el-dialog
      v-model="processVisible"
      :title="processTitle"
      width="560px"
      destroy-on-close
    >
      <el-form v-if="processTarget" label-width="108px">
        <el-form-item label="处理说明" required>
          <el-input
            v-model="processForm.note"
            type="textarea"
            :rows="4"
            :placeholder="hazard ? '填写整改措施' : '约谈、告知家长、处分意见等'"
          />
        </el-form-item>
        <el-form-item v-if="!hazard" label="画像"><el-checkbox v-model="processForm.can_use_in_portrait">纳入学生画像</el-checkbox></el-form-item>
        <el-form-item v-if="!hazard" label="联系家长">
          <el-switch v-model="processForm.parent_contacted" />
          <div class="form-tip">
            勾选后，确认处置时会把处理说明发给涉事学生家长
          </div>
        </el-form-item>
        <el-form-item
          v-if="nextStatus[processTarget.status] === '已处置'"
          label="处置结果"
          required
        >
          <el-input v-model="processForm.result" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="processVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" @click="submitProcess"
          >确认</el-button
        >
      </template>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessageBox, type UploadUserFile } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import type { Option } from "@plugins/edu/web/src/api/eduClassLog";
import { uploadSelectedFiles } from "@plugins/edu/web/src/api/eduFile";
import {
  INCIDENT_TYPES,
  HAZARD_TYPES,
  INCIDENT_STATUSES,
  nextStatus,
  incidentOptions,
  incidentStudents,
  listIncidents,
  getIncident,
  createIncident,
  notifyIncidentParent,
  processIncident,
  type SafetyIncident,
  type IncidentStatus,
  type CreateIncident
} from "@plugins/edu/web/src/api/eduSafetyIncident";
defineOptions({ name: "StuSafetyIncidents" });
const { hazard = false } = defineProps<{ hazard?: boolean }>();
const pageTitle = hazard ? "隐患上报" : "安全事件";
const can = (action: string) => hasPerms(`${hazard ? "student_hazard" : "safety_incident"}:${action}`);
const canProcess = (row: SafetyIncident) =>
  Boolean(nextStatus[row.status]) &&
  can(row.status === "待验收" ? "accept" : "process");
const typeOptions = (hazard ? HAZARD_TYPES : INCIDENT_TYPES).map(value => ({ label: value, value }));
const statusOptions = INCIDENT_STATUSES.map(value => ({ label: value, value }));
const classOptions = ref<Option[]>([]),
  studentOptions = ref<Option[]>([]);
const reporter = ref("");
const rows = ref<SafetyIncident[]>([]),
  pagedRows = rows;
const formVisible = ref(false),
  detailVisible = ref(false),
  processVisible = ref(false),
  loading = ref(false),
  saving = ref(false);
const current = ref<SafetyIncident | null>(null),
  processTarget = ref<SafetyIncident | null>(null);
const uploadFiles = ref<UploadUserFile[]>([]);
const query = reactive({
  keyword: "",
  class_name: "",
  category: "",
  status: ""
});
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});
function nowText() {
  const now = new Date();
  return `${now.toLocaleDateString("sv-SE")} ${now.toTimeString().slice(0, 5)}`;
}
const form = reactive({
  can_use_in_portrait: true,
  happened_at: nowText(),
  category: (hazard ? "设施隐患" : "打架") as CreateIncident["category"],
  title: "",
  class_name: "",
  student_names: [] as string[],
  location: "",
  description: "",
  reporter: ""
});
const processForm = reactive({
  can_use_in_portrait: true,
  note: "",
  parent_contacted: false,

  result: ""
});
const processTitle = computed(() =>
  processTarget.value
    ? `处理至${nextStatus[processTarget.value.status]}`
    : `处理${pageTitle}`
);
const tableHeaderStyle = {
  background: "var(--el-fill-color-light)",
  color: "var(--el-text-color-primary)"
};
const columns: TableColumnList = [
  { prop: "happened_at", label: "发生时间", minWidth: 160 },
  { prop: "category", label: "类型", width: 100 },
  { prop: "title", label: "事件", minWidth: 200 },
  { prop: "class_name", label: "班级", minWidth: 150 },
  { label: "学生", minWidth: 140, slot: "students" },
  { prop: "location", label: "地点", minWidth: 140 },
  { prop: "reporter", label: "上报人", width: 90 },
  { label: "状态", width: 100, slot: "status" },
  { label: "操作", width: 150, fixed: "right", slot: "operation" }
];
const report = (error: unknown) =>
  message(getHttpErrorMessage(error, `${pageTitle}操作失败`), { type: "error" });
function statusType(status: IncidentStatus) {
  return status === "已处置"
    ? "success"
    : status === "已上报"
      ? "info"
      : "warning";
}
function statusIndex(status: IncidentStatus) {
  return INCIDENT_STATUSES.indexOf(status);
}
let requestNo = 0;
async function refresh() {
  const request = ++requestNo;
  loading.value = true;
  try {
    const { data } = await listIncidents({
      keyword: query.keyword,
      class_id: query.class_name,
      category: query.category,
      status: query.status,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    }, hazard);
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
  Object.assign(query, {
    keyword: "",
    class_name: "",
    category: "",
    status: ""
  });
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
async function loadStudents() {
  const request = ++rosterRequest;
  form.student_names = [];
  studentOptions.value = [];
  if (!form.class_name || !form.happened_at) return;
  try {
    const { data } = await incidentStudents(
      form.class_name,
      form.happened_at.slice(0, 10), hazard
    );
    if (request === rosterRequest) studentOptions.value = data;
  } catch (error) {
    report(error);
  }
}
async function openForm() {
  Object.assign(form, {
    can_use_in_portrait: true,
    happened_at: nowText(),
    category: hazard ? "设施隐患" : "打架",
    title: "",
    class_name: hazard ? "" : query.class_name || classOptions.value[0]?.value || "",
    student_names: [],
    location: "",
    description: "",
    reporter: reporter.value
  });
  uploadFiles.value = [];
  formVisible.value = true;
  await loadStudents();
}
async function submitForm() {
  if (saving.value) return;
  const missing = [
    !form.happened_at && "发生时间",
    !form.title.trim() && "标题",
    !hazard && !form.class_name && "班级",
    !hazard && !form.student_names.length && "涉及学生",
    !form.location.trim() && "地点",
    !form.description.trim() && "经过"
  ].filter(Boolean);
  if (missing.length) {
    message(`请填写必填字段：${missing.join("、")}`, { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const photo_ids = await uploadSelectedFiles(
      uploadFiles.value,
      "safety_incident_photo"
    );
    await createIncident({
      happened_at: form.happened_at,
      category: form.category,
      title: form.title,
      class_id: form.class_name || null,
      student_ids: form.student_names,
      location: form.location,
      description: form.description,
      can_use_in_portrait: form.can_use_in_portrait,
      photo_ids
    }, hazard);
    formVisible.value = false;
    await refresh();
    message(`${pageTitle}已上报`, { type: "success" });
  } catch (error) {
    report(error);
  } finally {
    saving.value = false;
  }
}
async function openDetail(row: SafetyIncident) {
  try {
    current.value = (await getIncident(row.id, hazard)).data;
    detailVisible.value = true;
  } catch (error) {
    report(error);
  }
}
async function tellParent(row: SafetyIncident) {
  if (hazard) return;
  let note = "";
  try {
    const result = await ElMessageBox.prompt(
      "发给家长的说明只写需要家长知道的事实",
      "通知家长",
      {
        inputType: "textarea",
        inputValidator: value => Boolean(value?.trim()) || "必须填写说明"
      }
    );
    note = result.value;
  } catch {
    return;
  }
  try {
    const { data } = await notifyIncidentParent(row.id, note.trim());
    message(
      data.sent
        ? `已写入 ${data.sent} 位家长的小程序消息`
        : "家长尚未绑定，已交给班主任电话联系",
      { type: "success" }
    );
  } catch (error) {
    report(error);
  }
}
function openProcess(row: SafetyIncident) {
  processTarget.value = row;
  Object.assign(processForm, {
    can_use_in_portrait: row.can_use_in_portrait ?? true,
    note: "",
    parent_contacted: false,
    result: ""
  });
  processVisible.value = true;
}
async function submitProcess() {
  const row = processTarget.value,
    next = row ? nextStatus[row.status] : undefined;
  if (!row || !next || saving.value) return;
  if (!processForm.note.trim()) {
    message("请填写处理说明", { type: "warning" });
    return;
  }
  if (next === "已处置" && !processForm.result.trim()) {
    message("请填写处置结果", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const { data } = await processIncident(row.id, {
      to_status: next,
      expected_version: row.version,
      note: processForm.note,
      can_use_in_portrait: processForm.can_use_in_portrait,
      parent_contacted: processForm.parent_contacted,
      ...(next === "已处置" ? { result: processForm.result } : {})
    }, hazard);
    current.value = data;
    processVisible.value = false;
    await refresh();
    const sent = Number(data.parent_notice_sent || 0);
    if (processForm.parent_contacted) {
      message(
        sent
          ? `已进入「${data.status}」，并通知 ${sent} 位家长`
          : `已进入「${data.status}」；家长尚未绑定账号时，通知已记入待联系`,
        { type: "success" }
      );
    } else {
      message(`已进入「${data.status}」`, { type: "success" });
    }
  } catch (error) {
    report(error);
  } finally {
    saving.value = false;
  }
}
onMounted(async () => {
  try {
    const { data } = await incidentOptions(hazard);
    classOptions.value = data.classes;
    reporter.value = data.reporter;
  } catch (error) {
    report(error);
  }
  await refresh();
});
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

.mb-5 {
  margin-bottom: 20px;
}

.detail-photos {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.detail-thumb {
  width: 72px;
  height: 72px;
  border-radius: 4px;
}

.form-tip {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.4;
  color: var(--el-text-color-secondary);
}
</style>
